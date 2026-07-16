"""Workflow run id helpers for packaged Nucleus Skill runtime."""

from __future__ import annotations

import hashlib
import os
import re
import time
from datetime import datetime, timezone
from typing import Literal

from .blockers import RunnerError


# 7 个主 workflow 的类型码，作为 workflowRunId 前缀，赋予 id 语义并便于运维分组。
# 单一事实源：正则、生成、迁移、文档都以此映射为准。
WORKFLOW_TYPE_CODES = ("s", "ra", "rd", "fd", "tge", "dr", "dc")
# 诊断兜底码 x：仅在缺正式 run id 且 workflowId 无法归类时用于诊断 id；正式 id 不会出现 x。
DIAGNOSTIC_FALLBACK_CODE = "x"

# workflowId（含子能力 / 横切能力名）→ 主类型码的归并规则，按顺序匹配，第一条命中即停。
# 命中不到的 workflowId 归到 DIAGNOSTIC_FALLBACK_CODE，保证映射是全函数、不抛错。
_WORKFLOW_TYPE_RULES: tuple[tuple[str, str], ...] = (
    ("setup", "s"),
    ("host-tool-setup", "s"),
    ("target-repo-setup", "s"),
    ("requirement-analysis", "ra"),
    ("requirement-design", "rd"),
    ("requirement-solution-design", "rd"),
    ("requirement-decomposition", "rd"),
    ("requirement-feature-mapping", "rd"),
    ("feature", "fd"),
    # 特性开发域的横切验证 / 公共评审能力（独立运行时产出正式 run，归 fd）
    ("knowledge-index-verify", "fd"),
    ("architecture-impact-verify", "fd"),
    ("multi-review", "fd"),
    # 环境 / 基础设施域横切能力（归 s）
    ("worktree-provider-guard", "s"),
    ("bootstrap-context-result", "s"),
    ("test", "tge"),
    ("defect", "dr"),
    ("delivery", "dc"),
)

_TYPE_CODE_ALT = "|".join(WORKFLOW_TYPE_CODES)
_DIAGNOSTIC_TYPE_CODE_ALT = "|".join(WORKFLOW_TYPE_CODES + (DIAGNOSTIC_FALLBACK_CODE,))

FORMAL_WORKFLOW_RUN_ID_PATTERN = rf"^({_TYPE_CODE_ALT})-[0-9]{{8}}T[0-9]{{6}}Z-[a-f0-9]{{8}}$"
DIAGNOSTIC_WORKFLOW_RUN_ID_PATTERN = rf"^({_DIAGNOSTIC_TYPE_CODE_ALT})-noid-[0-9]{{8}}T[0-9]{{6}}Z-[a-f0-9]{{8}}$"

FORMAL_WORKFLOW_RUN_ID_RE = re.compile(FORMAL_WORKFLOW_RUN_ID_PATTERN)
DIAGNOSTIC_WORKFLOW_RUN_ID_RE = re.compile(DIAGNOSTIC_WORKFLOW_RUN_ID_PATTERN)
WORKFLOW_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

WorkflowRunIdKind = Literal["formal", "local-diagnostic", "invalid"]


def workflow_type_code(workflow_id: str) -> str:
    """把 workflowId（含子能力名）归并到主类型码；无法归类或无法规范化时返回诊断兜底码 x。

    宽容设计：诊断 id 正是在缺字段 / 异常时生成，规范化失败也只回落到兜底码，
    不再抛错，避免诊断路径自身二次失败。正式 id 生成方需另行拦截兜底码。
    """
    try:
        normalized = normalize_workflow_id(workflow_id)
    except RunnerError:
        return DIAGNOSTIC_FALLBACK_CODE
    for marker, code in _WORKFLOW_TYPE_RULES:
        if normalized == marker or normalized.startswith(f"{marker}-"):
            return code
    return DIAGNOSTIC_FALLBACK_CODE


def utc_timestamp(now: datetime | None = None) -> str:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return current.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def normalize_workflow_id(workflow_id: str) -> str:
    value = workflow_id.strip().lower()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = re.sub(r"-+", "-", value).strip("-")
    if not value or not WORKFLOW_ID_RE.fullmatch(value):
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"workflowId 不能生成规范 workflowRunId: {workflow_id}")
    return value


def generate_workflow_run_id(workflow_id: str, seed: str | None = None) -> str:
    normalized = normalize_workflow_id(workflow_id)
    type_code = workflow_type_code(normalized)
    if type_code == DIAGNOSTIC_FALLBACK_CODE:
        raise RunnerError(
            "COMMAND_POLICY_VIOLATION",
            f"workflowId 无法归并到正式类型码，不能生成正式 workflowRunId: {workflow_id}",
        )
    timestamp = utc_timestamp()
    seed_text = seed if seed is not None else f"{normalized}:{timestamp}:{os.getpid()}:{time.time_ns()}"
    digest = hashlib.sha256(seed_text.encode("utf-8")).hexdigest()[:8]
    return f"{type_code}-{timestamp}-{digest}"


def generate_diagnostic_run_id(seed: str, workflow_id: str | None = None) -> str:
    type_code = workflow_type_code(workflow_id) if workflow_id else DIAGNOSTIC_FALLBACK_CODE
    timestamp = utc_timestamp()
    digest = hashlib.sha1(seed.encode("utf-8")).hexdigest()[:8]
    return f"{type_code}-noid-{timestamp}-{digest}"


def classify_workflow_run_id(value: str) -> WorkflowRunIdKind:
    if FORMAL_WORKFLOW_RUN_ID_RE.fullmatch(value):
        return "formal"
    if DIAGNOSTIC_WORKFLOW_RUN_ID_RE.fullmatch(value):
        return "local-diagnostic"
    return "invalid"


def validate_formal_workflow_run_id(value: str) -> str:
    if classify_workflow_run_id(value) != "formal":
        raise RunnerError(
            "COMMAND_POLICY_VIOLATION",
            "workflowRunId 必须使用 <type>-<YYYYMMDDTHHMMSSZ>-<8hex> 格式，type 取值 s/ra/rd/fd/tge/dr/dc",
        )
    return value


def validate_diagnostic_run_id(value: str) -> str:
    if classify_workflow_run_id(value) != "local-diagnostic":
        raise RunnerError(
            "COMMAND_POLICY_VIOLATION",
            "本地诊断 workflowRunId 必须使用 <type>-noid-<YYYYMMDDTHHMMSSZ>-<8hex> 格式，type 取值 s/ra/rd/fd/tge/dr/dc/x",
        )
    return value


def validate_run_or_diagnostic_id(value: str) -> str:
    if classify_workflow_run_id(value) == "invalid":
        raise RunnerError(
            "COMMAND_POLICY_VIOLATION",
            "workflowRunId 必须是正式运行 ID，或缺失正式 ID 时生成的本地诊断 ID",
        )
    return value
