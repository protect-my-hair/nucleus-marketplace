#!/usr/bin/env python3
"""baseline result package builder for packaged Nucleus Skills."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import asset_boundary, context, paths, result, run_id, schemas, session_binding  # noqa: E402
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
                impact="无法确认 result package 写入边界，runtime 不写入目标仓库文件。",
                evidence=evidence,
                recovery="确认 repo root、AGENTS.md 和 context 后重新运行。",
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


def load_json_object(path: Path) -> dict[str, Any]:
    data = schemas.load_json(path)
    if not isinstance(data, dict):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"JSON root 必须是 object: {path}")
    return data


def local_diagnostic_run_id(raw: dict[str, Any], source: Path) -> str:
    seed = json.dumps(raw, sort_keys=True, ensure_ascii=False) + str(source)
    workflow = raw.get("workflow") if isinstance(raw.get("workflow"), dict) else {}
    workflow_id = workflow.get("workflowId") if isinstance(workflow.get("workflowId"), str) else None
    return run_id.generate_diagnostic_run_id(seed, workflow_id)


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


def write_missing_workflow_run_id_result(repo_root: Path, raw: dict[str, Any], context_rel: str, current_step: str, context_path: Path) -> None:
    workflow_run_id = local_diagnostic_run_id(raw, context_path)
    now = result.now_iso()
    blocker = make_schema_blocker(
        "原 context 缺 workflowRunId，不能绑定 PMS run，不能恢复为正式 workflow run。",
        [context_rel],
    )
    quality_gate = {
        "name": "result-package-build",
        "status": "blocked",
        "command": None,
        "reportPath": paths.relative_run_path(workflow_run_id, "result.json"),
        "summary": "本地诊断已阻塞：原 context 缺 workflowRunId，不能作为正式 workflow run。",
        "blocking": True,
        "critical": True,
        "approvalFactId": None,
    }
    package = result.make_result(
        context=context_for_result(raw, repo_root, workflow_run_id, current_step),
        context_path=None,
        status="FAILED_BLOCKED",
        started_at=now,
        finished_at=now,
        quality_gates=[quality_gate],
        blockers=[blocker],
        current_step=current_step,
        artifact_status={"result-package": "written", "result-package-build": "blocked"},
        blocked_history=result.make_blocked_history(current_step, blocker["code"], now),
        resume_policy="not-resumable-local-diagnostic",
        summary="本地诊断已阻塞：原 context 缺 workflowRunId，不能作为正式 workflow run。",
        next_actions=["回到 PMS 或人工 context 生成入口，补齐正式 workflowRunId 后重新运行。"],
        human_review_reason="原 context 缺 workflowRunId，不能绑定 PMS run，不能恢复为正式 workflow run。",
        human_review_type="context-fix",
    )
    schemas.write_json(paths.resolve_result_path(repo_root, workflow_run_id), package)


def normalize_gate(data: dict[str, Any], fallback_path: str) -> dict[str, Any]:
    if {"name", "status", "command", "reportPath", "summary", "blocking", "critical", "approvalFactId"}.issubset(data):
        return data
    return {
        "name": str(data.get("name") or data.get("step") or "quality-gate"),
        "status": str(data.get("status") or "blocked"),
        "command": data.get("command") if isinstance(data.get("command"), str) else None,
        "reportPath": data.get("reportPath") if isinstance(data.get("reportPath"), str) else fallback_path,
        "summary": str(data.get("summary") or "gate report imported"),
        "blocking": bool(data.get("blocking", True)),
        "critical": bool(data.get("critical", True)),
        "approvalFactId": data.get("approvalFactId") if isinstance(data.get("approvalFactId"), str) else None,
    }


def collect_human_approval_facts(data: dict[str, Any]) -> list[dict[str, Any]]:
    facts = data.get("humanApprovalFacts")
    if not isinstance(facts, list):
        return []
    return [item for item in facts if isinstance(item, dict)]


def dedupe_human_approval_facts(facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for fact in facts:
        fact_id = fact.get("id")
        if isinstance(fact_id, str) and fact_id in seen:
            continue
        if isinstance(fact_id, str):
            seen.add(fact_id)
        deduped.append(fact)
    return deduped


def load_gates(repo_root: Path, paths_in: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    gates: list[dict[str, Any]] = []
    human_approval_facts: list[dict[str, Any]] = []
    for value in paths_in:
        path = Path(value)
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        fallback = relative_to_repo(repo_root, path)
        data = load_json_object(path)
        human_approval_facts.extend(collect_human_approval_facts(data))
        if isinstance(data.get("qualityGates"), list):
            for item in data["qualityGates"]:
                if isinstance(item, dict):
                    gates.append(normalize_gate(item, fallback))
            continue
        if isinstance(data.get("gate"), dict):
            gates.append(normalize_gate(data["gate"], fallback))
            continue
        if isinstance(data.get("qualityGate"), dict):
            gates.append(normalize_gate(data["qualityGate"], fallback))
            continue
        gates.append(normalize_gate(data, fallback))
    return gates, dedupe_human_approval_facts(human_approval_facts)


def load_blockers(paths_in: list[str]) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    for value in paths_in:
        path = Path(value)
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        data = schemas.load_json(path)
        items = data.get("blockers") if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise RunnerError("SCHEMA_VALIDATION_FAILED", f"blocker-json 必须是 list 或包含 blockers: {path}")
        for item in items:
            if not isinstance(item, dict):
                blockers.append(make_schema_blocker("blocker item 必须是 object", [str(path)]))
                continue
            code = item.get("code")
            if not isinstance(code, str):
                blockers.append(make_schema_blocker("blocker.code 必须是 string", [str(path)]))
                continue
            blockers.append(
                make_blocker(
                    code=code,
                    severity=str(item.get("severity") or "critical"),
                    message=str(item.get("message") or code),
                    impact=str(item.get("impact") or "workflow blocked"),
                    evidence=[str(e) for e in item.get("evidence", []) if isinstance(e, str)] if isinstance(item.get("evidence"), list) else [str(path)],
                    recovery=str(item.get("recovery") or "fix blocker and rerun"),
                    owner_role=str(item.get("ownerRole") or "developer"),
                )
            )
    return blockers


def sanitize_blocker(item: dict[str, Any], evidence: str) -> dict[str, Any]:
    code = item.get("code")
    if not isinstance(code, str) or not code:
        return make_schema_blocker("session-binding blocker.code 必须是 string", [evidence])
    raw_evidence = item.get("evidence")
    return make_blocker(
        code=code,
        severity=str(item.get("severity") or "critical"),
        message=str(item.get("message") or code),
        impact=str(item.get("impact") or "workflow blocked"),
        evidence=[str(value) for value in raw_evidence if isinstance(value, str)] if isinstance(raw_evidence, list) else [evidence],
        recovery=str(item.get("recovery") or "fix blocker and rerun"),
        owner_role=str(item.get("ownerRole") or "developer"),
    )


SESSION_BINDING_FIELDS = {
    "provider",
    "nativeSessionId",
    "nativeSessionKind",
    "nativeVersion",
    "nativeSessionIdSource",
    "nativeSessionIdEvidenceLevel",
    "transcriptPath",
    "transcriptPathSource",
    "transcriptSha256",
    "eventFormatVersion",
    "workflowStep",
    "isCompleted",
    "frozenAt",
}


def load_session_binding_reports(repo_root: Path, paths_in: list[str]) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[dict[str, Any]]]:
    merged_binding: dict[str, Any] | None = None
    gates: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    for value in paths_in:
        path = Path(value)
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        fallback = relative_to_repo(repo_root, path)
        data = load_json_object(path)
        session_binding.validate_report(data)
        raw_binding = data.get("sessionBinding") if isinstance(data.get("sessionBinding"), dict) else {}
        merged_binding = {key: raw_binding.get(key) for key in SESSION_BINDING_FIELDS if key in raw_binding}
        gate = data.get("qualityGate")
        if isinstance(gate, dict):
            gates.append(normalize_gate(gate, fallback))
        for item in data.get("blockers", []):
            if isinstance(item, dict):
                blockers.append(sanitize_blocker(item, fallback))
            else:
                blockers.append(make_schema_blocker("session-binding blockers item 必须是 object", [fallback]))
    return merged_binding, gates, blockers


def build_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    context_path = Path(args.context)
    if not context_path.is_absolute():
        context_path = (Path.cwd() / context_path).resolve()
    try:
        context_rel = relative_to_repo(repo_root, context_path)
        raw_context = load_json_object(context_path)
        workflow_run_id = raw_context.get("workflowRunId")
        if not isinstance(workflow_run_id, str) or not workflow_run_id.strip():
            write_missing_workflow_run_id_result(repo_root, raw_context, context_rel, args.current_step, context_path)
            return 1
        loaded = context.load_context(context_path)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [str(context_path)])

    quality_gates, human_approval_facts = load_gates(repo_root, args.gate_report)
    blockers = load_blockers(args.blocker_json)
    session_binding_data, session_gates, session_blockers = load_session_binding_reports(repo_root, args.session_binding_report)
    quality_gates.extend(session_gates)
    blockers.extend(session_blockers)
    asset_gate, asset_blockers, asset_report = asset_boundary.evaluate_planned_writes(loaded)
    if asset_gate["status"] == "blocked":
        report_path = repo_root / asset_gate["reportPath"]
        schemas.write_json(report_path, asset_report)
        quality_gates.append(asset_gate)
        blockers.extend(asset_blockers)

    now = result.now_iso()
    status = args.status
    blocking_failed = any(
        gate.get("blocking") is True and gate.get("status") in {"failed", "blocked"}
        for gate in quality_gates
        if isinstance(gate, dict)
    )
    if (blockers or blocking_failed) and status == "SUCCEEDED":
        status = "FAILED_BLOCKED"
    artifact_status = {"result-package": "written"}
    for gate in quality_gates:
        name = str(gate.get("name") or "quality-gate")
        artifact_status[name] = str(gate.get("status") or "unknown")
    blocked_history = result.make_blocked_history(args.current_step, blockers[0]["code"], now) if blockers else []
    package = result.make_result(
        context=loaded,
        context_path=Path(context_rel),
        status=status,
        started_at=args.started_at or now,
        finished_at=args.finished_at or now,
        quality_gates=quality_gates,
        blockers=blockers,
        current_step=args.current_step,
        artifact_status=artifact_status,
        blocked_history=blocked_history,
        resume_policy=args.resume_policy,
        summary=args.summary or ("workflow blocked; see blockers" if blockers else "result package built"),
        next_actions=args.next_action or (["fix blockers and rerun"] if blockers else ["submit result package for review"]),
        human_review_reason=args.human_review_reason or ("需要人工处理 blockers。" if blockers else "需要人工 review result package。"),
        human_review_type=args.human_review_type,
        human_approval_facts=human_approval_facts,
    )
    if session_binding_data is not None:
        package["sessionBinding"] = {**package["sessionBinding"], **session_binding_data}
        schemas.validate_schema(schemas.RESULT_SCHEMA, package, "result")
    result_path = paths.resolve_result_path(repo_root, str(loaded["workflowRunId"]))
    schemas.write_json(result_path, package)
    print(json.dumps({"status": status, "resultPath": result_path.relative_to(repo_root).as_posix()}, ensure_ascii=False))
    return 1 if status == "FAILED_BLOCKED" or blockers else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nucleus result package baseline runtime")
    subcommands = parser.add_subparsers(dest="command", required=True)
    build = subcommands.add_parser("build")
    build.add_argument("--repo-root", required=True)
    build.add_argument("--context", required=True)
    build.add_argument("--status", choices=("SUCCEEDED", "NEEDS_HUMAN_REVIEW", "FAILED_BLOCKED", "CANCELLED"), required=True)
    build.add_argument("--current-step", required=True)
    build.add_argument("--gate-report", action="append", default=[])
    build.add_argument("--blocker-json", action="append", default=[])
    build.add_argument("--session-binding-report", action="append", default=[])
    build.add_argument("--started-at")
    build.add_argument("--finished-at")
    build.add_argument("--resume-policy", default="manual-review-required")
    build.add_argument("--summary")
    build.add_argument("--next-action", action="append")
    build.add_argument("--human-review-reason")
    build.add_argument("--human-review-type", default="context-fix")
    build.set_defaults(func=build_command)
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
