"""Architecture impact evidence validation for packaged Nucleus Skills."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from . import schemas
from .blockers import make_blocker


ALLOWED_TOOLS = {"gitnexus", "serena", "yog", "static-analyzer"}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def blocker(code: str, message: str, evidence: list[str]) -> dict[str, Any]:
    return make_blocker(
        code=code,
        message=message,
        impact="architecture impact 不能基于 prompt-only 或跨 run 代码事实继续。",
        evidence=evidence,
        recovery="提供当前 run、当前 feature 或明确 impacted feature 的 GitNexus/Serena/Yog/static-analyzer evidence。",
        owner_role="developer",
    )


def path_in_current_run(path_text: str, workflow_run_id: str) -> bool:
    prefixes = (
        f".nucleus/runs/{workflow_run_id}/knowledge/tool-evidence/",
        f".nucleus/runs/{workflow_run_id}/architecture/evidence/",
        f".nucleus/runs/{workflow_run_id}/architecture/",
        f".nucleus/runs/{workflow_run_id}/guards/",
    )
    return path_text.startswith(prefixes) and ".." not in path_text.split("/")


def load_code_facts_evidence(repo_root: Path, workflow_run_id: str, primary_feature: str, impacted_features: set[str], values: list[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    accepted: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    valid_features = {primary_feature, *impacted_features}
    for value in values:
        path = Path(value)
        if not path.is_absolute():
            path = repo_root / path
        try:
            rel = path.resolve().relative_to(repo_root.resolve()).as_posix()
        except ValueError:
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "impact evidence 必须位于 repo root 内", [value]))
            continue
        try:
            data = schemas.load_json(path)
        except Exception as exc:
            blockers.append(blocker("SCHEMA_VALIDATION_FAILED", f"impact evidence JSON 不可解析: {exc}", [rel]))
            continue
        if not isinstance(data, dict):
            blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "impact evidence root 必须是 object", [rel]))
            continue
        if data.get("workflowRunId") != workflow_run_id:
            blockers.append(blocker("TOOL_READINESS_GAP", "impact evidence 只接受当前 run，不支持 previousRunRef", [rel]))
            continue
        feature_path = str(data.get("featurePath") or "")
        if feature_path not in valid_features:
            blockers.append(blocker("CODE_FACTS_TOOL_SOURCE_MISSING", "impact evidence featurePath 必须是 primary 或明确 impacted feature", [rel, feature_path]))
            continue
        source = data.get("toolSource") if isinstance(data.get("toolSource"), dict) else {}
        name = str(source.get("name") or "")
        if name not in ALLOWED_TOOLS:
            blockers.append(blocker("CODE_FACTS_TOOL_SOURCE_MISSING", "impact evidence toolSource.name 必须来自已登记工具", [rel, name]))
            continue
        if source.get("capabilityStatus") != "verified-in-run":
            blockers.append(blocker("TOOL_READINESS_GAP", "impact evidence capabilityStatus 必须是 verified-in-run", [rel]))
            continue
        report_path = str(source.get("reportPath") or "")
        report_sha = str(source.get("reportSha256") or "")
        if not report_path or not report_sha:
            blockers.append(blocker("CODE_FACTS_TOOL_SOURCE_MISSING", "impact evidence reportPath/reportSha256 必填", [rel]))
            continue
        if not path_in_current_run(report_path, workflow_run_id):
            blockers.append(blocker("TOOL_READINESS_GAP", "impact evidence reportPath 必须位于当前 run 的允许 evidence 目录", [rel, report_path]))
            continue
        report_file = repo_root / report_path
        if not report_file.is_file():
            blockers.append(blocker("RELATED_ASSET_MISSING", "impact evidence reportPath 文件不存在", [rel, report_path]))
            continue
        if sha256_file(report_file) != report_sha:
            blockers.append(blocker("TOOL_READINESS_GAP", "impact evidence reportSha256 与文件不匹配", [rel, report_path]))
            continue
        if not data.get("facts"):
            blockers.append(blocker("CODE_FACTS_TOOL_SOURCE_MISSING", "impact evidence 必须包含 facts，不能是 summary-only", [rel]))
            continue
        accepted.append(data)
    return accepted, blockers


def evidence_ref(item: dict[str, Any]) -> dict[str, Any]:
    source = item.get("toolSource") if isinstance(item.get("toolSource"), dict) else {}
    name = str(source.get("name"))
    return {
        "kind": "code-facts",
        "toolSource": name,
        "featurePath": str(item.get("featurePath")),
        "reportPath": str(source.get("reportPath")),
        "reportSha256": str(source.get("reportSha256")),
    }
