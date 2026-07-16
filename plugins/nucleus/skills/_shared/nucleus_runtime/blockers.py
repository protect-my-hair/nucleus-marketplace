"""Blocker registry and constructors for packaged Nucleus Skills."""

from __future__ import annotations

from typing import Any


REGISTERED_BLOCKER_CODES = {
    "MISSING_PRIMARY_FEATURE",
    "QUALITY_GATE_FAILED",
    "HUMAN_APPROVAL_REQUIRED",
    "COMMAND_POLICY_VIOLATION",
    "LEGACY_PATH_RISK",
    "SCHEMA_VALIDATION_FAILED",
    "PROVIDER_HEALTH_UNAVAILABLE",
    "SESSION_BINDING_MISSING",
    "SESSION_TRANSCRIPT_UNKNOWN",
    "SESSION_TRANSCRIPT_HASH_UNAVAILABLE",
    "KNOWLEDGE_INDEX_STALE",
    "CODE_FACTS_TOOL_SOURCE_MISSING",
    "RELATED_ASSET_MISSING",
    "TOOL_READINESS_GAP",
    "RUNNER_WRITE_BOUNDARY_VIOLATION",
}


class RunnerError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def make_blocker(
    *,
    code: str,
    message: str,
    impact: str,
    evidence: list[str],
    recovery: str,
    owner_role: str,
    severity: str = "critical",
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "impact": impact,
        "evidence": evidence,
        "recovery": recovery,
        "ownerRole": owner_role,
    }


def make_schema_blocker(message: str, evidence: list[str]) -> dict[str, Any]:
    return make_blocker(
        code="SCHEMA_VALIDATION_FAILED",
        message=message,
        impact="context 或 result package 无法可信消费，workflow 必须阻塞。",
        evidence=evidence,
        recovery="修复输入文件或显式补齐 context 字段后重新运行。",
        owner_role="developer",
    )
