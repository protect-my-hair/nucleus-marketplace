"""Planned write asset boundary checks for packaged Nucleus Skill runtime."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from .blockers import make_blocker
from .paths import relative_run_path


LEGACY_PREFIXES = (".autocode/", ".claude/notepads/", "docs/bugfix/")


def make_gate(
    *,
    name: str,
    status: str,
    command: str | None,
    report_path_value: str | None,
    summary: str,
    blocking: bool,
    critical: bool,
) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "command": command,
        "reportPath": report_path_value,
        "summary": summary,
        "blocking": blocking,
        "critical": critical,
        "approvalFactId": None,
    }


def canonical_relative_path(path: str) -> str:
    relative = PurePosixPath(path)
    if relative.is_absolute() or ".." in relative.parts:
        return path
    return PurePosixPath(*relative.parts).as_posix()


def _path_violation(path: str, allow_requirement_write: bool) -> tuple[str, str] | None:
    relative = PurePosixPath(path)
    if relative.is_absolute() or ".." in relative.parts:
        return "COMMAND_POLICY_VIOLATION", f"plannedWrites path 必须是安全相对路径: {path}"
    canonical = canonical_relative_path(path)
    for prefix in LEGACY_PREFIXES:
        if canonical == prefix.rstrip("/") or canonical.startswith(prefix):
            return "LEGACY_PATH_RISK", f"plannedWrites 命中 legacy risk path: {canonical}"
    if canonical.startswith("docs/requirement/") and not allow_requirement_write:
        return "COMMAND_POLICY_VIOLATION", f"普通 workflow 未授权写 docs/requirement/**: {canonical}"
    return None


def evaluate_planned_writes(
    context: dict[str, Any],
    *,
    allow_requirement_write_override: bool | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Any]]:
    workflow_run_id = str(context["workflowRunId"])
    constraints = context.get("constraints") if isinstance(context.get("constraints"), dict) else {}
    allow_requirement_write = (
        constraints.get("allowRequirementWrite") is True
        if allow_requirement_write_override is None
        else allow_requirement_write_override
    )
    blockers: list[dict[str, Any]] = []
    checked: list[str] = []

    for item in context.get("plannedWrites", []):
        if not isinstance(item, dict):
            blockers.append(
                make_blocker(
                    code="COMMAND_POLICY_VIOLATION",
                    message="plannedWrites item 必须是 object",
                    impact="无法确认写入边界，workflow 必须阻塞。",
                    evidence=["plannedWrites"],
                    recovery="修复 context plannedWrites 后重新运行 workflow。",
                    owner_role="developer",
                )
            )
            continue
        path = item.get("path")
        if not isinstance(path, str) or not path.strip():
            blockers.append(
                make_blocker(
                    code="COMMAND_POLICY_VIOLATION",
                    message="plannedWrites.path 必须是非空 string",
                    impact="无法确认写入边界，workflow 必须阻塞。",
                    evidence=["plannedWrites"],
                    recovery="修复 context plannedWrites.path 后重新运行 workflow。",
                    owner_role="developer",
                )
            )
            continue
        canonical_path = canonical_relative_path(path)
        checked.append(canonical_path)
        violation = _path_violation(path, allow_requirement_write)
        if violation is None:
            continue
        code, message = violation
        blockers.append(
            make_blocker(
                code=code,
                message=message,
                impact="Nucleus V2 不能把未授权或 legacy 路径作为正式写入目标。",
                evidence=[canonical_path],
                recovery="调整 plannedWrites 到 .nucleus/**、.nucleus/tests/**、docs/features/** 或授权路径后重新运行。",
                owner_role="developer",
            )
        )

    status = "blocked" if blockers else "passed"
    report_path = relative_run_path(workflow_run_id, "asset-boundary-gate.json")
    gate = make_gate(
        name="asset-boundary",
        status=status,
        command=None,
        report_path_value=report_path,
        summary="plannedWrites 写入边界通过。" if status == "passed" else "plannedWrites 写入边界被阻塞。",
        blocking=True,
        critical=True,
    )
    report = {
        "step": "asset-boundary",
        "status": status,
        "checkedPlannedWrites": checked,
        "blockers": blockers,
    }
    return gate, blockers, report
