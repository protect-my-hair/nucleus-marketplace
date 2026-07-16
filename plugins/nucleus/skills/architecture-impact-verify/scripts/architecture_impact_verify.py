#!/usr/bin/env python3
"""Architecture impact approved-write candidate runtime for packaged Nucleus Skills."""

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

from _shared.nucleus_runtime import context as context_helpers, impact_evidence, result, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError, make_blocker  # noqa: E402
from _shared.nucleus_runtime.paths import resolve_report_path, resolve_result_path, safe_repo_root  # noqa: E402


CANDIDATE_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-architecture-impact-candidate.schema.json"


def blocker(code: str, message: str, evidence: list[str]) -> dict[str, Any]:
    return make_blocker(
        code=code,
        message=message,
        impact="architecture impact candidate 证据不完整，不能声明代码影响已确认。",
        evidence=evidence,
        recovery="补齐同 run code-facts/adapter evidence，或只保留 docs-only candidate；先按 `architecture-impact-human-review.subagentPreReview` 预审并确认材料可提交人工审查后，再请求人工 review。",
        owner_role="developer",
    )


def stdout_blocked_payload(code: str, message: str, evidence: list[str]) -> int:
    print(json.dumps({"schemaVersion": "nucleus.blocked.v1", "status": "FAILED_BLOCKED", "errorPolicy": "ALERT_AND_BLOCK", "blockers": [blocker(code, message, evidence)]}, ensure_ascii=False, indent=2))
    return 2


def repo_rel(repo_root: Path, path: Path) -> str:
    return path.resolve().relative_to(repo_root.resolve()).as_posix()


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def workflow_step(context: dict[str, Any]) -> str:
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    return str(workflow.get("workflowStep") or "architecture-impact-verify")


def planned_write_blockers(context: dict[str, Any], workflow_run_id: str) -> list[dict[str, Any]]:
    allowed_prefix = f".nucleus/runs/{workflow_run_id}/architecture/"
    allowed_result = f".nucleus/runs/{workflow_run_id}/result.json"
    blockers: list[dict[str, Any]] = []
    for item in context.get("plannedWrites", []):
        if not isinstance(item, dict) or item.get("operation") == "read-only":
            continue
        path = str(item.get("path") or "").removeprefix("./")
        if not (path == allowed_result or path.startswith(allowed_prefix)):
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "architecture impact runtime 不能写 production docs/tests/source/requirements", [path]))
    return blockers


def impacted_features(context: dict[str, Any]) -> set[str]:
    return {
        str(item.get("featurePath"))
        for item in context.get("features", [])
        if isinstance(item, dict) and item.get("role") == "impacted" and isinstance(item.get("featurePath"), str)
    }


def needs_code_evidence(context: dict[str, Any], scope: str) -> bool:
    constraints = context.get("constraints") if isinstance(context.get("constraints"), dict) else {}
    if constraints.get("requireImpactEvidence") is True:
        return True
    if scope in {"code-impact", "test-impact", "cross-feature", "cross-system"}:
        return True
    for item in context.get("plannedWrites", []):
        if not isinstance(item, dict):
            continue
        path = str(item.get("path") or "")
        if path.startswith(("src/", "app/", "lib/", "tests/", "docs/features/")):
            return True
    return False


def load_guard_blockers(repo_root: Path, workflow_run_id: str, value: str | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not value:
        return [], []
    path = Path(value)
    if not path.is_absolute():
        path = repo_root / path
    try:
        rel = repo_rel(repo_root, path)
    except ValueError:
        return [], [blocker("COMMAND_POLICY_VIOLATION", "guard report 必须位于 repo root 内", [value])]
    if not rel.startswith(f".nucleus/runs/{workflow_run_id}/guards/"):
        return [], [blocker("TOOL_READINESS_GAP", "guard report 必须位于当前 run", [rel])]
    if not path.is_file():
        return [], [blocker("TOOL_READINESS_GAP", "guard report 文件不存在", [rel])]
    try:
        data = schemas.load_json(path)
    except json.JSONDecodeError as exc:
        return [], [blocker("SCHEMA_VALIDATION_FAILED", f"guard report JSON 不可解析: {exc}", [rel])]
    if not isinstance(data, dict):
        return [], [blocker("SCHEMA_VALIDATION_FAILED", "guard report root 必须是 object", [rel])]
    return [item for item in data.get("blockers", []) if isinstance(item, dict)], []


def load_knowledge_blockers(repo_root: Path, workflow_run_id: str, value: str | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not value:
        return [], []
    path = Path(value)
    if not path.is_absolute():
        path = repo_root / path
    try:
        rel = repo_rel(repo_root, path)
    except ValueError:
        return [], [blocker("COMMAND_POLICY_VIOLATION", "knowledge verify report 必须位于 repo root 内", [value])]
    if not rel.startswith(f".nucleus/runs/{workflow_run_id}/knowledge/"):
        return [], [blocker("TOOL_READINESS_GAP", "knowledge verify report 必须位于当前 run", [rel])]
    if not path.is_file():
        return [], [blocker("TOOL_READINESS_GAP", "knowledge verify report 文件不存在", [rel])]
    try:
        data = schemas.load_json(path)
    except json.JSONDecodeError as exc:
        return [], [blocker("SCHEMA_VALIDATION_FAILED", f"knowledge verify report JSON 不可解析: {exc}", [rel])]
    if not isinstance(data, dict):
        return [], [blocker("SCHEMA_VALIDATION_FAILED", "knowledge verify report root 必须是 object", [rel])]
    inherited = []
    if data.get("workflowRunId") != workflow_run_id:
        inherited.append(blocker("TOOL_READINESS_GAP", "knowledge verify report workflowRunId 不匹配", [rel]))
    for item in data.get("blockers", []):
        if isinstance(item, dict):
            inherited.append(item)
    return inherited, []


def make_gate(name: str, blockers: list[dict[str, Any]], report_path: str, *, blocking: bool = True, status: str | None = None, summary: str | None = None) -> dict[str, Any]:
    gate_status = status or ("blocked" if blockers and blocking else "passed")
    return {"name": name, "status": gate_status, "command": None, "reportPath": report_path, "summary": summary or gate_status, "blocking": blocking, "critical": blocking, "approvalFactId": None}


def assess(args: argparse.Namespace) -> int:
    started_at = result.now_iso()
    try:
        repo_root = safe_repo_root(args.repo_root)
        context_path = Path(args.context)
        if not context_path.is_absolute():
            context_path = repo_root / context_path
        context_rel = repo_rel(repo_root, context_path)
        context = context_helpers.load_context(context_path)
        workflow_run_id = str(context["workflowRunId"])
        current_rel, current_path = resolve_report_path(repo_root, workflow_run_id, ".nucleus/runs/<workflowRunId>/architecture/current-state.md")
        candidate_rel, candidate_path = resolve_report_path(repo_root, workflow_run_id, ".nucleus/runs/<workflowRunId>/architecture/impact-assessment.json")
        summary_rel, summary_path = resolve_report_path(repo_root, workflow_run_id, ".nucleus/runs/<workflowRunId>/architecture/impact-assessment.md")
        checklist_rel, checklist_path = resolve_report_path(repo_root, workflow_run_id, ".nucleus/runs/<workflowRunId>/architecture/review-checklist.md")
        result_path = resolve_result_path(repo_root, workflow_run_id)
    except (RunnerError, ValueError, json.JSONDecodeError) as error:
        code = error.code if isinstance(error, RunnerError) else "SCHEMA_VALIDATION_FAILED"
        return stdout_blocked_payload(code, str(error), [args.context])

    blockers: list[dict[str, Any]] = []
    try:
        primary = context_helpers.get_single_primary_feature(context)
        feature_path = str(primary["featurePath"])
    except RunnerError as error:
        feature_path = "docs/features/unknown/feature.md"
        blockers.append(blocker(error.code, error.message, ["features"]))

    blockers.extend(planned_write_blockers(context, workflow_run_id))
    guard_blockers, guard_errors = load_guard_blockers(repo_root, workflow_run_id, args.guard_report)
    knowledge_blockers, knowledge_errors = load_knowledge_blockers(repo_root, workflow_run_id, args.knowledge_verify_report)
    blockers.extend(guard_errors)
    blockers.extend(knowledge_errors)
    blockers.extend(guard_blockers)
    blockers.extend(knowledge_blockers)

    scope = args.scope
    accepted_evidence, evidence_blockers = impact_evidence.load_code_facts_evidence(
        repo_root,
        workflow_run_id,
        feature_path,
        impacted_features(context),
        [*(args.code_facts_evidence or []), *(args.impact_evidence or [])],
    )
    blockers.extend(evidence_blockers)
    require_evidence = needs_code_evidence(context, scope)
    if require_evidence and not accepted_evidence:
        blockers.append(blocker("CODE_FACTS_TOOL_SOURCE_MISSING", "源码/tests/cross-feature 影响需要同 run code-facts/adapter evidence", [feature_path]))

    refs = [impact_evidence.evidence_ref(item) for item in accepted_evidence]
    completeness = "verifiedByEvidence" if refs and not evidence_blockers else "candidateByDocsOnly"
    if require_evidence and not refs:
        completeness = "blockedMissingEvidence"
    high_risk = scope in {"cross-feature", "cross-system"} or args.risk_level in {"high", "critical"}
    if high_risk and not any(item.get("code") == "HUMAN_APPROVAL_REQUIRED" for item in blockers):
        blockers.append(
            blocker(
                "HUMAN_APPROVAL_REQUIRED",
                "high risk architecture impact 必须先按 `architecture-impact-human-review.subagentPreReview` 预审，材料可提交人工审查后再请求人工 review。",
                [scope, args.risk_level],
            )
        )

    impacted = [
        {
            "featurePath": feature_path,
            "evidenceRefs": refs,
            "confidence": "high" if refs else "low",
            "reviewOwner": "architect",
        }
    ]
    impacted_code = []
    for item in accepted_evidence:
        ref = impact_evidence.evidence_ref(item)
        for fact in item.get("facts", []):
            if isinstance(fact, dict):
                impacted_code.append(
                    {
                        "sourcePath": str(fact.get("sourcePath") or "unknown"),
                        "symbol": fact.get("symbol"),
                        "evidenceRefs": [ref],
                        "impactType": str(fact.get("kind") or "code-fact"),
                    }
                )
    candidate = {
        "schemaVersion": "nucleus.architecture-impact-candidate.v1",
        "workflowRunId": workflow_run_id,
        "candidateOnly": True,
        "reviewRequired": True,
        "featurePath": feature_path,
        "scope": scope,
        "impactCompleteness": completeness,
        "sourceEvidenceRefs": refs,
        "impactedFeatures": impacted,
        "impactedCode": impacted_code,
        "testStrategy": [
            {
                "featurePath": feature_path,
                "testPath": "tests/architecture/impact_review.md",
                "strategy": "先按 `architecture-impact-human-review.subagentPreReview` 预审候选影响范围；材料可提交人工审查后再请求人工 review，并基于 featurePath 补充回归测试。",
                "required": True,
            }
        ],
        "riskLevel": args.risk_level,
        "reviewChecklist": [
            {
                "reviewerRole": "architect",
                "focus": "确认架构影响 candidate、代码事实证据和测试策略。",
                "mustConfirm": ["evidence 同 run", "无 prompt-only code impact", "candidateOnly=true"],
            }
        ],
        "blockers": blockers,
        "decision": {
            "status": "FAILED_BLOCKED" if any(item.get("code") != "HUMAN_APPROVAL_REQUIRED" for item in blockers) else "NEEDS_HUMAN_REVIEW",
            "humanReviewRequired": True,
            "nextActions": ["修复 blockers 后重试。"]
            if blockers
            else [
                "先按 `architecture-impact-human-review.subagentPreReview` 调度子代理预审 impact candidate；材料可提交人工审查后，再请求人工 review。"
            ],
        },
    }
    if blockers and candidate["decision"]["status"] != "NEEDS_HUMAN_REVIEW":
        candidate["decision"]["status"] = "FAILED_BLOCKED"
    status = candidate["decision"]["status"]
    try:
        schemas.validate_schema(CANDIDATE_SCHEMA, candidate, "architecture-impact candidate")
        write_text(current_path, f"# Current State\n\n- contextPath: {context_rel}\n- featurePath: {feature_path}\n- candidateOnly: true\n")
        write_json(candidate_path, candidate)
        write_text(summary_path, f"# Architecture Impact Assessment\n\n- scope: {scope}\n- completeness: {completeness}\n- decision: {status}\n")
        write_text(checklist_path, "# Review Checklist\n\n- evidence 同 run\n- 无 prompt-only code impact\n- candidateOnly=true\n")
        gates = [
            make_gate("impact-evidence", evidence_blockers, candidate_rel),
            make_gate(
                "architecture-impact-review",
                [],
                checklist_rel,
                blocking=False,
                status="pending",
                summary="pending `architecture-impact-human-review.subagentPreReview`; 材料可提交人工审查后再请求 human review",
            ),
        ]
        package = result.make_result(
            context=context,
            context_path=context_path,
            status=status,
            started_at=started_at,
            finished_at=result.now_iso(),
            quality_gates=gates,
            blockers=blockers,
            current_step=workflow_step(context),
            artifact_status={"current-state": "written", "impact-candidate": "written", "review-checklist": "written"},
            blocked_history=[result.make_blocked_history(workflow_step(context), blockers[0]["code"], result.now_iso())[0]] if status == "FAILED_BLOCKED" and blockers else [],
            resume_policy="resume-after-blockers-cleared" if status == "FAILED_BLOCKED" else "subagent-pre-review-before-manual-review",
            summary="architecture impact blocked"
            if status == "FAILED_BLOCKED"
            else "architecture impact candidate requires `architecture-impact-human-review.subagentPreReview` before human review",
            next_actions=["修复 architecture impact blockers。"]
            if status == "FAILED_BLOCKED"
            else [
                "先按 `architecture-impact-human-review.subagentPreReview` 调度子代理预审 architecture impact candidate；材料可提交人工审查后，再请求人工 review。"
            ],
            human_review_reason="architecture impact candidate 需要先完成 `architecture-impact-human-review.subagentPreReview`，材料可提交人工审查后再请求人工 review。",
            human_review_type="architecture-impact",
            changed_files=[],
        )
        write_json(result_path, package)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [candidate_rel])
    return 0 if status == "NEEDS_HUMAN_REVIEW" else 2


def main() -> int:
    parser = argparse.ArgumentParser(description="Assess Nucleus architecture impact candidate.")
    sub = parser.add_subparsers(dest="command", required=True)
    assess_parser = sub.add_parser("assess")
    assess_parser.add_argument("--repo-root", required=True)
    assess_parser.add_argument("--context", required=True)
    assess_parser.add_argument("--guard-report")
    assess_parser.add_argument("--knowledge-verify-report")
    assess_parser.add_argument("--code-facts-evidence", action="append")
    assess_parser.add_argument("--impact-evidence", action="append")
    assess_parser.add_argument("--scope", choices=("docs-only", "code-impact", "test-impact", "cross-feature", "cross-system"), default="docs-only")
    assess_parser.add_argument("--risk-level", choices=("low", "medium", "high", "critical"), default="medium")
    args = parser.parse_args()
    if args.command == "assess":
        return assess(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
