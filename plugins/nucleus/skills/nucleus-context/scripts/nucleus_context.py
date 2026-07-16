#!/usr/bin/env python3
"""baseline context validation/discovery helper for packaged Nucleus Skills."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import asset_boundary, context, paths, result, run_id, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError, make_blocker, make_schema_blocker  # noqa: E402


def stdout_blocked_payload(code: str, message: str, evidence: list[str]) -> int:
    payload = {
        "schemaVersion": "nucleus.blocked.v1",
        "status": "FAILED_BLOCKED",
        "errorPolicy": "ALERT_AND_BLOCK",
        "blockers": [
            make_blocker(
                code=code,
                message=message,
                impact="无法确认目标仓库边界，runtime 不写入任何目标仓库文件。",
                evidence=evidence,
                recovery="确认 repo root、AGENTS.md 和显式 context 后重新运行。",
                owner_role="developer",
            )
        ],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2


def safe_repo_or_stdout(repo_root_value: str) -> tuple[Path | None, int | None]:
    try:
        return paths.safe_repo_root(repo_root_value), None
    except RunnerError as error:
        return None, stdout_blocked_payload(error.code, error.message, [repo_root_value])


def relative_to_repo(repo_root: Path, path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径不在 repo root 内: {path}") from None


def read_json_object(path: Path) -> dict[str, Any]:
    data = schemas.load_json(path)
    if not isinstance(data, dict):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"JSON root 必须是 object: {path}")
    return data


def gate(name: str, status: str, summary: str, report_path: str | None, command: str | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "command": command,
        "reportPath": report_path,
        "summary": summary,
        "blocking": True,
        "critical": True,
        "approvalFactId": None,
    }


def context_for_result(raw: dict[str, Any], repo_root: Path, workflow_run_id: str, current_step: str) -> dict[str, Any]:
    workflow = raw.get("workflow") if isinstance(raw.get("workflow"), dict) else {}
    workspace = raw.get("workspace") if isinstance(raw.get("workspace"), dict) else {}
    return {
        "workflowRunId": workflow_run_id,
        "provider": raw.get("provider") if isinstance(raw.get("provider"), str) else "unknown",
        "workflow": {
            "workflowId": workflow.get("workflowId") if isinstance(workflow.get("workflowId"), str) else "unknown",
            "workflowStep": current_step,
            "pmsState": workflow.get("pmsState"),
        },
        "workspace": {
            "projectRoot": workspace.get("projectRoot") if isinstance(workspace.get("projectRoot"), str) else str(repo_root),
            "worktreeRoot": workspace.get("worktreeRoot"),
            "branch": workspace.get("branch"),
            "baseBranch": workspace.get("baseBranch"),
        },
        "inputArtifacts": raw.get("inputArtifacts") if isinstance(raw.get("inputArtifacts"), list) else [],
    }


def blocked_result(
    *,
    repo_root: Path,
    raw_context: dict[str, Any],
    workflow_run_id: str,
    context_path: str | None,
    current_step: str,
    blockers: list[dict[str, Any]],
    summary: str,
    next_actions: list[str],
    artifact_status: dict[str, str] | None = None,
    resume_policy: str = "rerun-context-validation-after-context-fix",
) -> dict[str, Any]:
    now = result.now_iso()
    result_context = context_for_result(raw_context, repo_root, workflow_run_id, current_step)
    quality_gate = gate(
        "context-validation",
        "blocked",
        summary,
        paths.relative_run_path(workflow_run_id, "context-validation-gate.json"),
    )
    blocked_history = result.make_blocked_history(current_step, blockers[0]["code"], now) if blockers else []
    package = result.make_result(
        context=result_context,
        context_path=Path(context_path) if context_path is not None else None,
        status="FAILED_BLOCKED",
        started_at=now,
        finished_at=now,
        quality_gates=[quality_gate],
        blockers=blockers,
        current_step=current_step,
        artifact_status=result.with_result_written(artifact_status or {"context-validation-gate": "blocked"}),
        blocked_history=blocked_history,
        resume_policy=resume_policy,
        summary=summary,
        next_actions=next_actions,
        human_review_reason=summary,
        human_review_type="context-fix",
    )
    result_path = paths.resolve_result_path(repo_root, workflow_run_id)
    schemas.write_json(result_path, package)
    gate_path = result_path.parent / "context-validation-gate.json"
    schemas.write_json(gate_path, quality_gate)
    return package


def local_diagnostic_run_id(raw: dict[str, Any], source: Path) -> str:
    seed = json.dumps(raw, sort_keys=True, ensure_ascii=False) + str(source)
    workflow = raw.get("workflow") if isinstance(raw.get("workflow"), dict) else {}
    workflow_id = workflow.get("workflowId") if isinstance(workflow.get("workflowId"), str) else None
    return run_id.generate_diagnostic_run_id(seed, workflow_id)


def validate_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)

    context_path = Path(args.context)
    if not context_path.is_absolute():
        context_path = (Path.cwd() / context_path).resolve()
    try:
        context_rel = relative_to_repo(repo_root, context_path)
        raw = read_json_object(context_path)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [str(context_path)])

    workflow_run_id = raw.get("workflowRunId")
    workflow = raw.get("workflow") if isinstance(raw.get("workflow"), dict) else {}
    current_step = str(workflow.get("workflowStep") or args.current_step)
    if not isinstance(workflow_run_id, str) or not workflow_run_id.strip():
        diagnostic_run_id = local_diagnostic_run_id(raw, context_path)
        blocker = make_schema_blocker(
            "原 context 缺 workflowRunId，不能绑定 PMS run，不能恢复为正式 workflow run。",
            [context_rel],
        )
        blocked_result(
            repo_root=repo_root,
            raw_context=raw,
            workflow_run_id=diagnostic_run_id,
            context_path=None,
            current_step=current_step,
            blockers=[blocker],
            summary="本地诊断已阻塞：原 context 缺 workflowRunId，不能作为正式 workflow run。",
            next_actions=["回到 PMS 或人工 context 生成入口，补齐正式 workflowRunId 后重新运行。"],
            resume_policy="not-resumable-local-diagnostic",
        )
        return 1

    try:
        loaded = context.load_context(context_path)
    except RunnerError as error:
        blocker = make_schema_blocker(error.message, [context_rel])
        blocked_result(
            repo_root=repo_root,
            raw_context=raw,
            workflow_run_id=workflow_run_id,
            context_path=context_rel,
            current_step=current_step,
            blockers=[blocker],
            summary="context schema 校验失败，workflow 被阻塞。",
            next_actions=["修复 context schema 后重新运行 validate。"],
        )
        return 1

    blockers = context.required_context_blockers(loaded, context_rel)
    asset_gate, asset_blockers, asset_report = asset_boundary.evaluate_planned_writes(loaded)
    if asset_gate["status"] == "blocked":
        schemas.write_json(repo_root / asset_gate["reportPath"], asset_report)
    blockers.extend(asset_blockers)
    if blockers:
        blocked_result(
            repo_root=repo_root,
            raw_context=loaded,
            workflow_run_id=workflow_run_id,
            context_path=context_rel,
            current_step=current_step,
            blockers=blockers,
            summary="context validation 被阻塞。",
            next_actions=["根据 blockers 修复 context 或 plannedWrites 后重新运行 validate。"],
        )
        return 1

    report_path = paths.resolve_report_path(repo_root, workflow_run_id, paths.relative_run_path(workflow_run_id, "context-validation-gate.json"))[1]
    schemas.write_json(
        report_path,
        gate(
            "context-validation",
            "passed",
            "context schema、必需字段和 plannedWrites 边界通过。",
            paths.relative_run_path(workflow_run_id, "context-validation-gate.json"),
        ),
    )
    print(json.dumps({"status": "passed", "contextPath": context_rel, "workflowRunId": workflow_run_id}, ensure_ascii=False))
    return 0


def discover_context(args: argparse.Namespace, repo_root: Path) -> dict[str, Any]:
    run_id = args.workflow_run_id
    primary_feature = args.primary_feature
    input_artifacts: list[dict[str, Any]] = []
    if args.requirement_solution:
        input_artifacts.append(
            {
                "kind": "requirement-solution",
                "path": args.requirement_solution,
                "required": True,
                "readPolicy": "read-only",
            }
        )
    return {
        "schemaVersion": "nucleus.context.v1",
        "workflowRunId": run_id,
        "mode": args.mode,
        "provider": args.provider,
        "product": None,
        "workspace": {
            "projectRoot": str(repo_root),
            "worktreeRoot": None,
            "branch": None,
            "baseBranch": None,
            "cwd": str(repo_root),
        },
        "actor": {
            "userId": None,
            "displayName": "Developer",
            "roles": ["developer"],
            "humanApprovalRequired": True,
        },
        "workflow": {
            "workflowId": args.workflow_id,
            "workflowStep": args.workflow_step,
            "pmsState": None,
            "allowedActions": ["read-requirement-artifacts", "write-run-artifacts"],
            "forbiddenActions": ["write-requirement-artifacts", "push-branch"],
        },
        "requirement": None,
        "defect": None,
        "version": None,
        "features": [
            {
                "featurePath": primary_feature,
                "featureId": None,
                "name": Path(primary_feature).parent.name or "primary feature",
                "role": "primary",
            }
        ]
        if primary_feature
        else [],
        "inputArtifacts": input_artifacts,
        "outputExpectations": [
            {
                "kind": "context-discovery-report",
                "path": paths.relative_run_path(run_id, "context-discovery-report.json"),
                "required": True,
                "reviewRequired": False,
            },
            {
                "kind": "result-package",
                "path": paths.relative_run_path(run_id, "result.json"),
                "required": True,
                "reviewRequired": False,
            },
        ],
        "plannedWrites": [
            {
                "path": paths.relative_run_path(run_id, "context-discovery-report.json"),
                "kind": "run-artifact",
                "operation": "create",
                "featurePath": primary_feature,
                "sourceWorkflowStep": args.workflow_step,
                "canonicalPath": paths.relative_run_path(run_id, "context-discovery-report.json"),
                "legacyPath": None,
                "physicalPath": paths.relative_run_path(run_id, "context-discovery-report.json"),
                "submitPolicy": "project-policy",
                "sensitiveDataPolicy": "unknown",
            },
            {
                "path": paths.relative_run_path(run_id, "result.json"),
                "kind": "result-package",
                "operation": "create",
                "featurePath": None,
                "sourceWorkflowStep": "result-package",
                "canonicalPath": paths.relative_run_path(run_id, "result.json"),
                "legacyPath": None,
                "physicalPath": paths.relative_run_path(run_id, "result.json"),
                "submitPolicy": "project-policy",
                "sensitiveDataPolicy": "unknown",
            },
        ],
        "constraints": {
            "writeBoundaries": {
                "docs/requirement/**": "read-only",
                ".nucleus/runs/**": "allowed",
                ".nucleus/tests/**": "allowed",
            },
            "qualityGates": ["context-validation", "result-package-schema"],
            "errorPolicy": "ALERT_AND_BLOCK",
            "allowRequirementWrite": False,
            "allowDefectCreation": False,
            "allowPrCreation": False,
            "manualApprovalPoints": ["context-fix"],
        },
    }


def discover_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    if not args.workflow_run_id:
        raw = {
            "provider": args.provider,
            "workflow": {"workflowId": args.workflow_id, "workflowStep": args.workflow_step},
            "workspace": {"projectRoot": str(repo_root), "cwd": str(repo_root)},
        }
        diagnostic_run_id = local_diagnostic_run_id(raw, repo_root)
        blocker = make_schema_blocker(
            "discover 缺 workflowRunId，不能绑定 PMS run，不能恢复为正式 workflow run。",
            [str(repo_root)],
        )
        blocked_result(
            repo_root=repo_root,
            raw_context=raw,
            workflow_run_id=diagnostic_run_id,
            context_path=None,
            current_step=args.workflow_step,
            blockers=[blocker],
            summary="本地诊断已阻塞：discover 缺 workflowRunId，不能作为正式 workflow run。",
            next_actions=["显式传入 --workflow-run-id 后重新运行 discover。"],
            resume_policy="not-resumable-local-diagnostic",
        )
        return 1

    candidate = discover_context(args, repo_root)
    context_rel = context.context_path_for_run(args.workflow_run_id)
    if not args.primary_feature:
        candidate_path = repo_root / ".nucleus" / "runs" / args.workflow_run_id / "context-candidate.json"
        schemas.write_json(
            candidate_path,
            {
                "schemaVersion": "nucleus.context-candidate.v1",
                "workflowRunId": args.workflow_run_id,
                "candidateOnly": True,
                "mode": args.mode,
                "missingFields": ["features[role=primary]"],
                "notes": ["baseline discover 不做自然语言自由解析；请显式提供 --primary-feature。"],
                "contextDraft": candidate,
            },
        )
        blocker = make_blocker(
            code="MISSING_PRIMARY_FEATURE",
            message="standalone discover 缺少 --primary-feature",
            impact="不能生成正式 context，也不能进入后续 workflow。",
            evidence=[candidate_path.relative_to(repo_root).as_posix()],
            recovery="显式传入 docs/features/**/feature.md 后重新运行 discover。",
            owner_role="developer",
        )
        blocked_result(
            repo_root=repo_root,
            raw_context=candidate,
            workflow_run_id=args.workflow_run_id,
            context_path=None,
            current_step=args.workflow_step,
            blockers=[blocker],
            summary="context discovery 被阻塞：缺少 primary feature。",
            next_actions=["补齐 --primary-feature 后重新运行 discover。"],
            artifact_status={"context-candidate": "written", "context-validation-gate": "blocked"},
        )
        return 1

    try:
        schemas.validate_schema(schemas.CONTEXT_SCHEMA, candidate, "context")
        blockers = context.required_context_blockers(candidate, context_rel)
        _, asset_blockers, _ = asset_boundary.evaluate_planned_writes(candidate)
        blockers.extend(asset_blockers)
    except RunnerError as error:
        blockers = [make_schema_blocker(error.message, [context_rel])]
    if blockers:
        blocked_result(
            repo_root=repo_root,
            raw_context=candidate,
            workflow_run_id=args.workflow_run_id,
            context_path=None,
            current_step=args.workflow_step,
            blockers=blockers,
            summary="context discovery 生成的候选 context 不满足 baseline 契约。",
            next_actions=["根据 blockers 修复显式输入后重新运行 discover。"],
        )
        return 1

    schemas.write_json(paths.resolve_context_path(repo_root, args.workflow_run_id), candidate)
    report_path = repo_root / paths.relative_run_path(args.workflow_run_id, "context-discovery-report.json")
    schemas.write_json(
        report_path,
        {
            "schemaVersion": "nucleus.context-discovery-report.v1",
            "workflowRunId": args.workflow_run_id,
            "status": "passed",
            "mode": args.mode,
            "contextPath": context_rel,
            "candidateOnly": False,
            "notes": ["baseline discover only accepted explicit input; no natural language deep scan was performed."],
        },
    )
    print(json.dumps({"status": "passed", "contextPath": context_rel, "workflowRunId": args.workflow_run_id}, ensure_ascii=False))
    return 0


def build_blocked_result_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    is_local_diagnostic = not args.workflow_run_id
    workflow_run_id = args.workflow_run_id or local_diagnostic_run_id({}, repo_root)
    raw = {
        "workflowRunId": workflow_run_id,
        "provider": args.provider,
        "workflow": {"workflowId": args.workflow_id, "workflowStep": args.workflow_step},
        "workspace": {"projectRoot": str(repo_root), "cwd": str(repo_root)},
    }
    blocker = make_blocker(
        code=args.blocker_code,
        message=args.message,
        impact=args.impact,
        evidence=args.evidence,
        recovery=args.recovery,
        owner_role=args.owner_role,
    )
    context_path = args.context_path
    summary = args.summary
    next_actions = args.next_action
    resume_policy = "rerun-context-validation-after-context-fix"
    if is_local_diagnostic:
        context_path = None
        summary = f"本地诊断已阻塞：{args.message}；缺 workflowRunId，不能绑定 PMS run，不能恢复为正式 workflow run。"
        next_actions = ["显式传入正式 --workflow-run-id 后重新运行；不要把本地诊断 run 当作正式 workflow run。"]
        resume_policy = "not-resumable-local-diagnostic"
    blocked_result(
        repo_root=repo_root,
        raw_context=raw,
        workflow_run_id=workflow_run_id,
        context_path=context_path,
        current_step=args.workflow_step,
        blockers=[blocker],
        summary=summary,
        next_actions=next_actions,
        resume_policy=resume_policy,
    )
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nucleus context baseline runtime")
    subcommands = parser.add_subparsers(dest="command", required=True)

    validate = subcommands.add_parser("validate")
    validate.add_argument("--repo-root", required=True)
    validate.add_argument("--context", required=True)
    validate.add_argument("--current-step", default="context-validation")
    validate.set_defaults(func=validate_command)

    discover = subcommands.add_parser("discover")
    discover.add_argument("--repo-root", required=True)
    discover.add_argument("--mode", choices=("pms-driven", "standalone-assistant", "local-manual"), required=True)
    discover.add_argument("--workflow-run-id")
    discover.add_argument("--workflow-id", required=True)
    discover.add_argument("--workflow-step", required=True)
    discover.add_argument("--provider", required=True)
    discover.add_argument("--primary-feature")
    discover.add_argument("--requirement-solution")
    discover.set_defaults(func=discover_command)

    blocked = subcommands.add_parser("build-blocked-result")
    blocked.add_argument("--repo-root", required=True)
    blocked.add_argument("--workflow-run-id")
    blocked.add_argument("--workflow-id", default="unknown")
    blocked.add_argument("--workflow-step", default="context-validation")
    blocked.add_argument("--provider", default="unknown")
    blocked.add_argument("--context-path")
    blocked.add_argument("--blocker-code", default="SCHEMA_VALIDATION_FAILED")
    blocked.add_argument("--message", default="context validation blocked")
    blocked.add_argument("--impact", default="workflow must stop until a human fixes context")
    blocked.add_argument("--evidence", action="append", default=["manual"])
    blocked.add_argument("--recovery", default="fix context and rerun")
    blocked.add_argument("--owner-role", default="developer")
    blocked.add_argument("--summary", default="context validation blocked")
    blocked.add_argument("--next-action", action="append", default=["fix context and rerun"])
    blocked.set_defaults(func=build_blocked_result_command)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [])


if __name__ == "__main__":
    raise SystemExit(main())
