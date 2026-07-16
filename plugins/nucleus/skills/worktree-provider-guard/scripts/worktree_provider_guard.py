#!/usr/bin/env python3
"""Worktree / provider approved-write guard runtime for packaged Nucleus Skills."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import context as context_helpers, provider_health, result, schemas, worktree  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError, make_blocker  # noqa: E402
from _shared.nucleus_runtime.paths import resolve_report_path, resolve_result_path, safe_repo_root  # noqa: E402


GUARD_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-worktree-provider-guard-report.schema.json"
PROVIDER_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-provider-health-report.schema.json"
SESSION_SCHEMA = SKILLS_ROOT / "_shared" / "nucleus_runtime" / "embedded_schemas" / "Nucleus-session-binding-report.schema.json"
LEGACY_PREFIXES = (".autocode/", ".claude/notepads/", "docs/bugfix/")


def blocker(code: str, message: str, evidence: list[str]) -> dict[str, Any]:
    return make_blocker(
        code=code,
        message=message,
        impact="写操作前置 guard 未通过，workflow 必须阻塞；若进入人工 review，必须先按 `guard-human-review.subagentPreReview` 预审并确认材料可提交人工审查。",
        evidence=evidence,
        recovery="修复 context、worktree、dirty baseline、session binding 或 provider evidence 后重新运行。",
        owner_role="developer",
    )


def stdout_blocked_payload(code: str, message: str, evidence: list[str]) -> int:
    print(json.dumps({"schemaVersion": "nucleus.blocked.v1", "status": "FAILED_BLOCKED", "errorPolicy": "ALERT_AND_BLOCK", "blockers": [blocker(code, message, evidence)]}, ensure_ascii=False, indent=2))
    return 2


def workflow_step(context: dict[str, Any]) -> str:
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    return str(workflow.get("workflowStep") or "worktree-provider-guard")


def context_path(repo_root: Path, value: str) -> tuple[str, Path]:
    path = Path(value)
    if not path.is_absolute():
        path = repo_root / path
    rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
    return rel, path


def planned_paths(context: dict[str, Any]) -> list[str]:
    return [worktree.safe_relative_path(path) for path in context_helpers.planned_write_paths(context)]


def path_boundary_blockers(repo_root: Path, workflow_run_id: str, paths: list[str]) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    for path in paths:
        if any(path == prefix.rstrip("/") or path.startswith(prefix) for prefix in LEGACY_PREFIXES):
            blockers.append(blocker("LEGACY_PATH_RISK", f"plannedWrites 命中 legacy risk path: {path}", [path]))
        if path.startswith("docs/requirement/"):
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", f"普通写操作未授权 docs/requirement/**: {path}", [path]))
        candidate = repo_root / path
        try:
            if not candidate.resolve().is_relative_to(repo_root.resolve()):
                blockers.append(blocker("COMMAND_POLICY_VIOLATION", f"plannedWrites 解析后越界 repo: {path}", [path]))
        except FileNotFoundError:
            if not candidate.parent.resolve().is_relative_to(repo_root.resolve()):
                blockers.append(blocker("COMMAND_POLICY_VIOLATION", f"plannedWrites parent 解析后越界 repo: {path}", [path]))
    for label in (".nucleus", ".nucleus/runs", f".nucleus/runs/{workflow_run_id}", f".nucleus/runs/{workflow_run_id}/guards"):
        if (repo_root / label).is_symlink():
            blockers.append(blocker("RUNNER_WRITE_BOUNDARY_VIOLATION", f"{label} 不能是 symlink", [label]))
    return blockers


def strict_provider_required(context: dict[str, Any], write_intent: str) -> bool:
    constraints = context.get("constraints") if isinstance(context.get("constraints"), dict) else {}
    return context.get("mode") == "pms-driven" or constraints.get("requireProviderHealth") is True or worktree.is_business_write_intent(write_intent)


def strict_session_required(context: dict[str, Any]) -> bool:
    constraints = context.get("constraints") if isinstance(context.get("constraints"), dict) else {}
    return context.get("mode") == "pms-driven" or constraints.get("sessionBindingRequired") is True or constraints.get("requireSessionBinding") is True


def load_session_report(repo_root: Path, workflow_run_id: str, value: str | None) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    if not value:
        return None, [blocker("SESSION_BINDING_MISSING", "strict session binding 缺少 session-binding-report", ["--session-binding-report"])]
    path = Path(value)
    if not path.is_absolute():
        path = repo_root / path
    try:
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return None, [blocker("COMMAND_POLICY_VIOLATION", "session binding report 必须位于 repo root 内", [value])]
    if not rel.startswith(f".nucleus/runs/{workflow_run_id}/session-binding/"):
        return None, [blocker("SESSION_BINDING_MISSING", "session binding report 必须位于当前 run", [rel])]
    if not path.is_file():
        return None, [blocker("SESSION_BINDING_MISSING", "session binding report 文件不存在", [rel])]
    try:
        data = schemas.load_json(path)
    except json.JSONDecodeError as exc:
        return None, [blocker("SCHEMA_VALIDATION_FAILED", f"session binding report JSON 不可解析: {exc}", [rel])]
    if not isinstance(data, dict):
        return None, [blocker("SCHEMA_VALIDATION_FAILED", "session binding report root 必须是 object", [rel])]
    try:
        schemas.validate_schema(SESSION_SCHEMA, data, "session binding report")
    except RunnerError as error:
        return None, [blocker(error.code, error.message, [rel])]
    binding = data.get("sessionBinding") if isinstance(data.get("sessionBinding"), dict) else {}
    if data.get("workflowRunId") != workflow_run_id or data.get("bindingStatus") != "bound" or not binding.get("nativeSessionId"):
        return None, [blocker("SESSION_BINDING_MISSING", "session binding report 必须同 run 且 bindingStatus=bound", [rel])]
    return {"reportPath": rel, "provider": binding.get("provider"), "nativeSessionId": binding.get("nativeSessionId")}, []


def git_policy_blockers(repo_root: Path, repo: dict[str, Any], branch: dict[str, Any], dirty: dict[str, Any], trees: list[dict[str, Any]], write_intent: str, context: dict[str, Any]) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    if not worktree.is_business_write_intent(write_intent):
        return blockers
    if not repo.get("isGitWorktree"):
        blockers.append(blocker("QUALITY_GATE_FAILED", "非 git repo 执行业务写操作被阻塞。", [str(repo_root)]))
        return blockers
    if branch.get("detached") is True:
        blockers.append(blocker("QUALITY_GATE_FAILED", "detached HEAD 不能执行业务写操作。", [str(repo_root)]))
    workspace = context.get("workspace") if isinstance(context.get("workspace"), dict) else {}
    expected_base = workspace.get("baseBranch")
    if not expected_base:
        blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", "业务写操作缺少 workspace.baseBranch；必须先完成 guard-human-review.subagentPreReview 并确认材料可提交人工审查后，再进入人工确认。", ["workspace.baseBranch"]))
    elif expected_base == branch.get("current"):
        blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", "当前分支等于 baseBranch；必须先完成 guard-human-review.subagentPreReview 并确认材料可提交人工审查后，再进入人工审批或切换独立分支。", [str(expected_base)]))
    if dirty.get("plannedWriteHits"):
        blockers.append(blocker("QUALITY_GATE_FAILED", "dirty/untracked 命中 plannedWrites。", dirty["plannedWriteHits"]))
    elif dirty.get("tracked") or dirty.get("untracked"):
        blockers.append(blocker("QUALITY_GATE_FAILED", "业务写操作存在未解释 dirty baseline。", dirty.get("samples") or []))
    if not repo.get("isLinkedWorktree"):
        blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", "业务写操作未在 linked worktree 中执行；必须先完成 guard-human-review.subagentPreReview 并确认材料可提交人工审查后，再进入人工审批。", [str(repo_root)]))
    current = branch.get("current")
    same_branch = [item for item in trees if current and item.get("branch") == current]
    if len(same_branch) > 1:
        blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", "同一 branch 存在多个 worktree；必须先完成 guard-human-review.subagentPreReview 并确认材料可提交人工审查后，再进入人工确认。", [str(item.get("path")) for item in same_branch]))
    return blockers


def make_gate(name: str, status: str, report_path: str, summary: str) -> dict[str, Any]:
    return {"name": name, "status": status, "command": None, "reportPath": report_path, "summary": summary, "blocking": True, "critical": True, "approvalFactId": None}


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check(args: argparse.Namespace) -> int:
    started_at = result.now_iso()
    try:
        repo_root = safe_repo_root(args.repo_root)
        context_rel, context_file = context_path(repo_root, args.context)
        context = context_helpers.load_context(context_file)
        workflow_run_id = str(context["workflowRunId"])
        guard_rel, guard_file = resolve_report_path(repo_root, workflow_run_id, ".nucleus/runs/<workflowRunId>/guards/worktree-provider-guard-report.json")
        provider_rel, provider_file = resolve_report_path(repo_root, workflow_run_id, ".nucleus/runs/<workflowRunId>/guards/provider-health-report.json")
        result_file = resolve_result_path(repo_root, workflow_run_id)
    except (RunnerError, ValueError, json.JSONDecodeError) as error:
        code = error.code if isinstance(error, RunnerError) else "SCHEMA_VALIDATION_FAILED"
        return stdout_blocked_payload(code, str(error), [args.context])

    blockers: list[dict[str, Any]] = []
    try:
        paths = planned_paths(context)
    except RunnerError as error:
        paths = []
        blockers.append(blocker(error.code, error.message, ["plannedWrites"]))
    write_intent = worktree.classify_write_intent(paths, args.write_intent)

    repo, repo_blockers = worktree.inspect_git(repo_root)
    if write_intent != "run-artifacts-only":
        blockers.extend(repo_blockers)
    current_branch, detached = worktree.current_branch(repo_root) if repo.get("isGitWorktree") else (None, False)
    workspace = context.get("workspace") if isinstance(context.get("workspace"), dict) else {}
    branch = {"current": current_branch, "baseBranch": workspace.get("baseBranch"), "detached": detached, "upstream": None}
    trees = worktree.worktrees(repo_root) if repo.get("isGitWorktree") else []
    dirty = worktree.dirty_state(repo_root, paths) if repo.get("isGitWorktree") else {"tracked": [], "untracked": [], "plannedWriteHits": [], "samples": []}
    submodules = worktree.submodule_state(repo_root) if repo.get("isGitWorktree") else {"status": "unavailable", "dirty": []}

    blockers.extend(path_boundary_blockers(repo_root, workflow_run_id, paths))
    blockers.extend(git_policy_blockers(repo_root, repo, branch, dirty, trees, write_intent, context))
    session_ref = None
    if strict_session_required(context):
        session_ref, session_blockers = load_session_report(repo_root, workflow_run_id, args.session_binding_report)
        blockers.extend(session_blockers)

    provider_ref = None
    provider_blockers: list[dict[str, Any]] = []
    if strict_provider_required(context, write_intent):
        provider_ref, provider_blockers = provider_health.validate_provider_evidence(repo_root, workflow_run_id, args.provider_evidence)
        blockers.extend(provider_blockers)
    provider_report = provider_health.make_provider_report(workflow_run_id, result.now_iso(), provider_ref, provider_blockers, provider_rel)

    status = "FAILED_BLOCKED" if blockers else "NEEDS_HUMAN_REVIEW"
    gate_status = "blocked" if blockers else "passed"
    guard_report = {
        "schemaVersion": "nucleus.worktree-provider-guard-report.v1",
        "workflowRunId": workflow_run_id,
        "contextPath": context_rel,
        "workflowStep": workflow_step(context),
        "writeIntent": write_intent if write_intent != "auto" else "none",
        "repo": repo,
        "branch": branch,
        "worktrees": trees,
        "dirty": dirty,
        "submodules": submodules,
        "pathBoundary": {
            "status": "blocked" if any(item["code"] in {"COMMAND_POLICY_VIOLATION", "LEGACY_PATH_RISK", "RUNNER_WRITE_BOUNDARY_VIOLATION"} for item in blockers) else "passed",
            "checkedPlannedWrites": paths,
            "outputRoot": f".nucleus/runs/{workflow_run_id}",
        },
        "sessionBindingRef": session_ref,
        "providerHealthRef": {"reportPath": provider_rel} if provider_ref else None,
        "qualityGate": {"name": "worktree-provider-guard", "status": gate_status, "blocking": True, "reportPath": guard_rel},
        "blockers": blockers,
        "decision": {
            "status": status,
            "humanReviewRequired": True,
            "nextActions": ["修复 blockers 后重试。"]
            if blockers
            else [
                "先按 `guard-human-review.subagentPreReview` 调度子代理预审 guard report 和 provider health report；材料可提交人工审查后，再请求人工复核。"
            ],
        },
    }
    try:
        schemas.validate_schema(GUARD_SCHEMA, guard_report, "worktree-provider-guard report")
        schemas.validate_schema(PROVIDER_SCHEMA, provider_report, "provider-health report")
        write_json(guard_file, guard_report)
        write_json(provider_file, provider_report)
        gates = [
            make_gate("worktree-provider-guard", gate_status, guard_rel, "guard blocked" if blockers else "guard passed"),
            make_gate("provider-health", provider_report["qualityGate"]["status"], provider_rel, "provider health checked"),
        ]
        package = result.make_result(
            context=context,
            context_path=context_file,
            status=status,
            started_at=started_at,
            finished_at=result.now_iso(),
            quality_gates=gates,
            blockers=blockers,
            current_step=workflow_step(context),
            artifact_status={"worktree-provider-guard-report": "written", "provider-health-report": "written"},
            blocked_history=[result.make_blocked_history(workflow_step(context), blockers[0]["code"], result.now_iso())[0]] if blockers else [],
            resume_policy="resume-after-blockers-cleared" if blockers else "manual-review-required",
            summary="worktree/provider guard blocked"
            if blockers
            else "worktree/provider guard requires `guard-human-review.subagentPreReview` before human review",
            next_actions=["补齐或修复 guard blockers。"]
            if blockers
            else [
                "先按 `guard-human-review.subagentPreReview` 调度子代理预审 guard report 和 provider health report；材料可提交人工审查后，再请求人工复核。"
            ],
            human_review_reason="worktree provider guard 需要先完成 `guard-human-review.subagentPreReview`，材料可提交人工审查后再请求人工复核。",
            human_review_type="worktree-provider-guard",
            changed_files=[],
        )
        write_json(result_file, package)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [guard_rel, provider_rel])
    return 0 if not blockers else 2


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Nucleus worktree/provider guard.")
    sub = parser.add_subparsers(dest="command", required=True)
    check_parser = sub.add_parser("check")
    check_parser.add_argument("--repo-root", required=True)
    check_parser.add_argument("--context", required=True)
    check_parser.add_argument("--session-binding-report")
    check_parser.add_argument("--provider-evidence")
    check_parser.add_argument("--write-intent", choices=("auto", "none", "run-artifacts-only", "docs-features", "tests", "source", "mixed"), default="auto")
    args = parser.parse_args()
    if args.command == "check":
        return check(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
