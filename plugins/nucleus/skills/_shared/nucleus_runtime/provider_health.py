"""Provider health evidence validation for packaged Nucleus Skills."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from . import schemas
from .blockers import make_blocker


ALLOWED_SOURCE_TYPES = {"session-binding-report", "codex-hook-json", "claude-hook-json", "pms-connector", "adapter-health"}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def blocker(code: str, message: str, evidence: list[str]) -> dict[str, Any]:
    return make_blocker(
        code=code,
        message=message,
        impact="provider health evidence 不可信或缺失，strict workflow 不能继续写操作。",
        evidence=evidence,
        recovery="提供同 run 的 session-binding report、Codex/Claude hook JSON、PMS connector JSON 或 adapter-health JSON。",
        owner_role="developer",
    )


def validate_provider_evidence(repo_root: Path, workflow_run_id: str, value: str | None) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    if not value:
        return None, [blocker("PROVIDER_HEALTH_UNAVAILABLE", "strict provider health 缺少显式结构化 evidence", ["--provider-evidence"])]
    path = Path(value)
    if not path.is_absolute():
        path = repo_root / path
    try:
        rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return None, [blocker("COMMAND_POLICY_VIOLATION", "provider evidence 必须位于 repo root 内", [value])]
    if not rel.startswith(f".nucleus/runs/{workflow_run_id}/"):
        return None, [blocker("PROVIDER_HEALTH_UNAVAILABLE", "provider evidence 必须位于当前 run", [rel])]
    if not path.is_file():
        return None, [blocker("PROVIDER_HEALTH_UNAVAILABLE", "provider evidence 文件不存在", [rel])]
    try:
        data = schemas.load_json(path)
    except json.JSONDecodeError as exc:
        return None, [blocker("SCHEMA_VALIDATION_FAILED", f"provider evidence JSON 不可解析: {exc}", [rel])]
    if not isinstance(data, dict):
        return None, [blocker("SCHEMA_VALIDATION_FAILED", "provider evidence root 必须是 object", [rel])]
    if any(key in data for key in ("events", "jsonlEvents", "messages", "transcriptBody", "transcriptText")):
        return None, [blocker("SCHEMA_VALIDATION_FAILED", "provider evidence 不得包含 transcript 正文或 raw event array", [rel])]
    source_type = str(data.get("sourceType") or data.get("kind") or "")
    if source_type not in ALLOWED_SOURCE_TYPES:
        return None, [blocker("PROVIDER_HEALTH_UNAVAILABLE", "provider evidence sourceType 不在 approved-write 允许集合", [rel, source_type])]
    if data.get("workflowRunId") != workflow_run_id:
        return None, [blocker("PROVIDER_HEALTH_UNAVAILABLE", "provider evidence workflowRunId 必须等于当前 run", [rel])]
    if data.get("capabilityStatus") != "verified-in-run":
        return None, [blocker("PROVIDER_HEALTH_UNAVAILABLE", "provider evidence capabilityStatus 必须是 verified-in-run", [rel])]
    status = str(data.get("status") or "healthy")
    if status not in {"healthy", "degraded"}:
        return None, [blocker("PROVIDER_HEALTH_UNAVAILABLE", "provider evidence status 不是 healthy/degraded", [rel, status])]
    evidence = {
        "sourceType": source_type,
        "provider": str(data.get("provider") or "unknown"),
        "capabilityStatus": "verified-in-run",
        "reportPath": rel,
        "reportSha256": sha256_file(path),
        "errorCode": data.get("errorCode"),
        "status": status,
    }
    blockers = []
    if status == "degraded":
        blockers.append(blocker("PROVIDER_HEALTH_UNAVAILABLE", "provider evidence status=degraded，strict workflow 不能继续", [rel]))
    return evidence, blockers


def make_provider_report(workflow_run_id: str, generated_at: str, evidence: dict[str, Any] | None, blockers: list[dict[str, Any]], report_path: str) -> dict[str, Any]:
    status = str(evidence.get("status") or "healthy") if evidence else "unavailable"
    return {
        "schemaVersion": "nucleus.provider-health-report.v1",
        "workflowRunId": workflow_run_id,
        "generatedAt": generated_at,
        "status": status,
        "evidenceSource": evidence,
        "evidenceRefs": [
            {
                "sourceType": evidence["sourceType"],
                "reportPath": evidence["reportPath"],
                "reportSha256": evidence["reportSha256"],
            }
        ] if evidence else [],
        "qualityGate": {
            "name": "provider-health",
            "status": "passed" if status == "healthy" and not blockers else "blocked",
            "blocking": True,
            "reportPath": report_path,
        },
        "blockers": blockers,
        "decision": {
            "status": "NEEDS_HUMAN_REVIEW" if status == "healthy" and not blockers else "FAILED_BLOCKED",
            "humanReviewRequired": True,
            "nextActions": [
                "先按调用 workflow 的 provider/guard 审查点执行 subagentPreReview；材料可提交人工审查后，再请求人工复核 provider health evidence。"
            ] if status == "healthy" and not blockers else ["补齐同 run healthy provider health evidence。"],
        },
    }
