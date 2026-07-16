"""Result package builder for packaged Nucleus Skill runtime."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from . import context as context_helpers
from . import schemas
from .blockers import RunnerError
from .paths import relative_run_path


HUMAN_FACT_TYPES = ("human-review", "human-approval", "human-confirmation")
HUMAN_FACT_FORBIDDEN_EVIDENCE_MARKERS = (
    "summary.md",
    "result.json",
    "multi-review-report.json",
    "review-report.json",
)
HUMAN_GATE_NAME_MARKERS = ("review", "approval", "confirmation")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def is_forbidden_human_fact_ref(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    normalized = value.lower()
    filename = PurePosixPath(normalized).name
    if "candidate" in filename and filename.endswith((".json", ".md")):
        return True
    return any(marker in normalized for marker in HUMAN_FACT_FORBIDDEN_EVIDENCE_MARKERS)


def gate_requires_human_fact(gate: dict[str, Any]) -> bool:
    name = str(gate.get("name", "")).lower()
    status = gate.get("status")
    return (
        status == "skipped-with-human-approval"
        or (status == "passed" and any(marker in name for marker in HUMAN_GATE_NAME_MARKERS))
    )


def validate_human_fact_links(package: dict[str, Any]) -> None:
    facts = package.get("humanApprovalFacts", [])
    gates = package.get("qualityGates", [])
    fact_ids = {
        item.get("id")
        for item in facts
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    } if isinstance(facts, list) else set()
    if isinstance(facts, list):
        for index, fact in enumerate(facts):
            if not isinstance(fact, dict):
                continue
            if fact.get("factType") not in HUMAN_FACT_TYPES:
                raise RunnerError(
                    "HUMAN_APPROVAL_REQUIRED",
                    f"humanApprovalFacts[{index}].factType 必须是统一人工事实类型",
                )
            if is_forbidden_human_fact_ref(fact.get("evidencePath")):
                raise RunnerError(
                    "HUMAN_APPROVAL_REQUIRED",
                    f"humanApprovalFacts[{index}].evidencePath 不能引用 summary/result/candidate/review report",
                )
    if not isinstance(gates, list):
        return
    for index, gate in enumerate(gates):
        if not isinstance(gate, dict):
            continue
        approval_fact_id = gate.get("approvalFactId")
        if is_forbidden_human_fact_ref(approval_fact_id):
            raise RunnerError(
                "HUMAN_APPROVAL_REQUIRED",
                f"qualityGates[{index}].approvalFactId 不能引用 summary/result/candidate/review report",
            )
        if approval_fact_id is not None and approval_fact_id not in fact_ids:
            raise RunnerError(
                "HUMAN_APPROVAL_REQUIRED",
                f"qualityGates[{index}].approvalFactId 必须引用 humanApprovalFacts",
            )
        if gate_requires_human_fact(gate) and approval_fact_id not in fact_ids:
            raise RunnerError(
                "HUMAN_APPROVAL_REQUIRED",
                f"qualityGates[{index}] 是已通过的人工语义 gate，必须引用 humanApprovalFacts",
            )


def make_blocked_history(step: str, blocker_code: str, blocked_at: str) -> list[dict[str, Any]]:
    return [
        {
            "step": step,
            "blockerCode": blocker_code,
            "blockedAt": blocked_at,
        }
    ]


def with_result_written(artifact_status: dict[str, str]) -> dict[str, str]:
    return {**artifact_status, "result-package": "written"}


def make_run_state(
    *,
    workflow_run_id: str,
    current_step: str,
    artifact_status: dict[str, str],
    blocked_history: list[dict[str, Any]],
    resume_policy: str,
) -> dict[str, Any]:
    return {
        "currentStep": current_step,
        "artifactStatus": artifact_status,
        "blockedHistory": blocked_history,
        "resumePolicy": resume_policy,
        "resultPath": relative_run_path(workflow_run_id, "result.json"),
        "previousRunRefs": [],
    }


def make_result(
    *,
    context: dict[str, Any],
    context_path: Path | None,
    status: str,
    started_at: str,
    finished_at: str,
    quality_gates: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
    current_step: str,
    artifact_status: dict[str, str],
    blocked_history: list[dict[str, Any]],
    resume_policy: str,
    summary: str,
    next_actions: list[str],
    human_review_reason: str,
    human_review_type: str,
    human_approval_facts: list[dict[str, Any]] | None = None,
    changed_files: list[dict[str, Any]] | None = None,
    test_reports: list[dict[str, Any]] | None = None,
    feature_changes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    workspace = context.get("workspace") if isinstance(context.get("workspace"), dict) else {}

    package = {
        "schemaVersion": "nucleus.result.v1",
        "workflowRunId": workflow_run_id,
        "contextPath": str(context_path) if context_path is not None else None,
        "status": status,
        "errorPolicy": "ALERT_AND_BLOCK",
        "startedAt": started_at,
        "finishedAt": finished_at,
        "workflow": {
            "workflowId": workflow.get("workflowId", ""),
            "workflowStep": current_step,
            "pmsState": workflow.get("pmsState"),
        },
        "workspace": {
            "projectRoot": workspace.get("projectRoot", ""),
            "worktreeRoot": workspace.get("worktreeRoot"),
            "branch": workspace.get("branch"),
            "baseBranch": workspace.get("baseBranch"),
        },
        "sessionBinding": {
            "provider": context.get("provider", "unknown"),
            "nativeSessionId": None,
            "nativeVersion": None,
            "transcriptPath": None,
            "transcriptSha256": None,
            "eventFormatVersion": None,
            "workflowStep": current_step,
            "isCompleted": status != "NEEDS_HUMAN_REVIEW",
        },
        "changedFiles": changed_files or [],
        "featureChanges": feature_changes or [],
        "requirementArtifactsRead": context_helpers.requirement_artifacts_read(context),
        "requirementArtifactsWritten": [],
        "defectArtifacts": [],
        "testReports": test_reports or [],
        "qualityGates": quality_gates,
        "humanApprovalFacts": human_approval_facts or [],
        "commits": [],
        "pullRequest": None,
        "humanReview": {
            "required": True,
            "reviewType": human_review_type,
            "reviewerRoles": ["developer"],
            "reason": human_review_reason,
        },
        "blockers": blockers,
        "runState": make_run_state(
            workflow_run_id=workflow_run_id,
            current_step=current_step,
            artifact_status=artifact_status,
            blocked_history=blocked_history,
            resume_policy=resume_policy,
        ),
        "summaryForPms": summary,
        "nextActions": next_actions,
    }
    schemas.validate_schema(schemas.RESULT_SCHEMA, package, "result")
    validate_human_fact_links(package)
    return package
