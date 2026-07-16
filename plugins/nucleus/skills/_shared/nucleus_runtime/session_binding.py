"""Session binding helpers for packaged Nucleus Skills."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import schemas
from .blockers import RunnerError, make_blocker


ROOT = Path(__file__).resolve().parent
SESSION_BINDING_SCHEMA = ROOT / "embedded_schemas" / "Nucleus-session-binding-report.schema.json"
BAD_DISCOVERY_METHODS = {"latest", "mtime", "only-file"}
SENSITIVE_ENV = ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "CODEX_AUTH_TOKEN")
ALLOWED_TRANSCRIPT_SOURCES = {"explicit-metadata", "codex-json-event", "claude-hook-json", "pms-connector", "cli-argument"}
SESSION_REPORT_RELATIVE = ".nucleus/runs/{workflowRunId}/session-binding/session-binding-report.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def blocker(code: str, message: str, evidence: list[str], owner_role: str = "developer") -> dict[str, Any]:
    return make_blocker(
        code=code,
        message=message,
        impact="原生 coding agent 会话无法被可靠绑定，workflow 必须阻塞；若后续需要人工 review，必须先按对应 subagentPreReview 预审并确认材料可提交人工审查。",
        evidence=evidence,
        recovery="通过 PMS context、CLI 参数、Codex JSON event 或 Claude hook JSON 提供明确 session binding 后重试。",
        owner_role=owner_role,
    )


def stdout_blocked_payload(code: str, message: str, evidence: list[str]) -> dict[str, Any]:
    return {
        "schemaVersion": "nucleus.blocked.v1",
        "status": "FAILED_BLOCKED",
        "errorPolicy": "ALERT_AND_BLOCK",
        "blockers": [blocker(code, message, evidence)],
    }


def strict_required(context: dict[str, Any]) -> bool:
    constraints = context.get("constraints") if isinstance(context.get("constraints"), dict) else {}
    return (
        context.get("mode") == "pms-driven"
        or constraints.get("sessionBindingRequired") is True
        or constraints.get("requireSessionBinding") is True
    )


def workflow_step(context: dict[str, Any]) -> str:
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    return str(workflow.get("workflowStep") or "session-binding")


def report_relative_path(workflow_run_id: str) -> str:
    return SESSION_REPORT_RELATIVE.format(workflowRunId=workflow_run_id)


def report_path(repo_root: Path, workflow_run_id: str) -> Path:
    relative = Path(".nucleus") / "runs" / workflow_run_id / "session-binding" / "session-binding-report.json"
    base = repo_root.resolve()
    for path, label in (
        (repo_root / ".nucleus", ".nucleus"),
        (repo_root / ".nucleus" / "runs", ".nucleus/runs"),
        (repo_root / ".nucleus" / "runs" / workflow_run_id, f".nucleus/runs/{workflow_run_id}"),
        (repo_root / ".nucleus" / "runs" / workflow_run_id / "session-binding", f".nucleus/runs/{workflow_run_id}/session-binding"),
    ):
        if path.is_symlink():
            raise RunnerError(
                "RUNNER_WRITE_BOUNDARY_VIOLATION",
                f"{label} 不能是 symlink，session-binding runtime 拒绝写入以避免仓库越界: {path}",
            )
    resolved_parent = (repo_root / relative.parent).resolve()
    if not resolved_parent.is_relative_to(base):
        raise RunnerError("RUNNER_WRITE_BOUNDARY_VIOLATION", f"session-binding report parent 越界: {relative.parent}")
    return repo_root / relative


def load_json_object(path: Path) -> dict[str, Any]:
    data = schemas.load_json(path)
    if not isinstance(data, dict):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"JSON root 必须是 object: {path}")
    return data


def safe_json_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    return path


def hash_value(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def env_evidence(env: dict[str, str]) -> list[dict[str, Any]]:
    evidence: list[dict[str, Any]] = []
    if env.get("CODEX_THREAD_ID"):
        evidence.append({"kind": "env-presence", "name": "CODEX_THREAD_ID", "source": "environment", "value": True})
        evidence.append({"kind": "env-hash", "name": "CODEX_THREAD_ID", "source": "environment", "value": hash_value(env["CODEX_THREAD_ID"])})
    for name in SENSITIVE_ENV:
        if env.get(name):
            evidence.append({"kind": "env-presence", "name": name, "source": "environment", "value": True})
            evidence.append({"kind": "env-hash", "name": name, "source": "environment", "value": hash_value(env[name])})
    return evidence


def reject_unsafe_event(data: dict[str, Any], source_label: str) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    discovery = data.get("discoveryMethod")
    if isinstance(discovery, str) and discovery in BAD_DISCOVERY_METHODS:
        blockers.append(blocker("SESSION_BINDING_MISSING", f"禁止使用 discoveryMethod={discovery} 推测 transcript", [source_label]))
    if isinstance(data.get("events"), list) or isinstance(data.get("jsonlEvents"), list):
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "session binding 证据不得包含 JSONL event array 或 transcript 正文", [source_label]))
    for key in ("transcriptBody", "transcriptText", "messages"):
        if key in data:
            blockers.append(blocker("SCHEMA_VALIDATION_FAILED", f"session binding 证据不得包含 {key}", [source_label]))
    return blockers


def base_binding(provider: str, step: str) -> dict[str, Any]:
    return {
        "provider": provider if provider in {"codex", "claude-code"} else "unknown",
        "nativeSessionId": None,
        "nativeSessionKind": None,
        "nativeVersion": None,
        "nativeSessionIdSource": None,
        "nativeSessionIdEvidenceLevel": "unknown",
        "transcriptPath": None,
        "transcriptPathSource": None,
        "transcriptSha256": None,
        "eventFormatVersion": None,
        "workflowStep": step,
        "isCompleted": False,
        "frozenAt": None,
    }


def apply_explicit(binding: dict[str, Any], data: dict[str, Any], source: str) -> str:
    provider = data.get("provider")
    if provider in {"codex", "claude-code"}:
        binding["provider"] = provider
    native_id = first_string(data, ("nativeSessionId", "session_id", "sessionId", "thread_id", "threadId"))
    if native_id:
        binding["nativeSessionId"] = native_id
        binding["nativeSessionIdSource"] = str(data.get("nativeSessionIdSource") or source)
        binding["nativeSessionIdEvidenceLevel"] = "explicit"
    kind = first_string(data, ("nativeSessionKind", "sessionKind", "kind"))
    if kind:
        binding["nativeSessionKind"] = kind
    version = first_string(data, ("nativeVersion", "version"))
    if version:
        binding["nativeVersion"] = version
    event_format = first_string(data, ("eventFormatVersion",))
    if event_format:
        binding["eventFormatVersion"] = event_format
    transcript_path = first_string(data, ("transcriptPath", "transcript_path"))
    if transcript_path:
        binding["transcriptPath"] = transcript_path
        binding["transcriptPathSource"] = str(data.get("transcriptPathSource") or source)
    return "bound" if binding.get("nativeSessionId") else "unknown"


def apply_codex_event(binding: dict[str, Any], data: dict[str, Any]) -> str:
    if data.get("noPersistence") is True or data.get("persistenceDisabled") is True or data.get("ephemeral") is True:
        binding["provider"] = "codex"
        binding["nativeSessionIdEvidenceLevel"] = "unavailable"
        binding["transcriptPathSource"] = "unavailable"
        return "unavailable"
    native_id = first_string(data, ("nativeSessionId", "session_id", "sessionId", "thread_id", "threadId", "id"))
    if native_id:
        binding["provider"] = "codex"
        binding["nativeSessionId"] = native_id
        binding["nativeSessionKind"] = str(data.get("nativeSessionKind") or "thread")
        binding["nativeSessionIdSource"] = "codex-json-event"
        binding["nativeSessionIdEvidenceLevel"] = "event"
        binding["eventFormatVersion"] = first_string(data, ("eventFormatVersion", "type")) or "codex-json-event"
        transcript_path = first_string(data, ("transcriptPath", "transcript_path"))
        if transcript_path:
            binding["transcriptPath"] = transcript_path
            binding["transcriptPathSource"] = "codex-json-event"
        return "bound"
    return "unknown"


def apply_claude_hook(binding: dict[str, Any], data: dict[str, Any]) -> str:
    if data.get("noPersistence") is True or data.get("persistenceDisabled") is True:
        binding["provider"] = "claude-code"
        binding["nativeSessionIdEvidenceLevel"] = "unavailable"
        binding["transcriptPathSource"] = "unavailable"
        return "unavailable"
    native_id = first_string(data, ("session_id", "nativeSessionId", "sessionId"))
    if native_id:
        binding["provider"] = "claude-code"
        binding["nativeSessionId"] = native_id
        binding["nativeSessionKind"] = "session"
        binding["nativeSessionIdSource"] = "claude-hook-json"
        binding["nativeSessionIdEvidenceLevel"] = "event"
        binding["eventFormatVersion"] = first_string(data, ("hook_event_name", "eventFormatVersion"))
        transcript_path = first_string(data, ("transcript_path", "transcriptPath", "agent_transcript_path"))
        if transcript_path:
            binding["transcriptPath"] = transcript_path
            binding["transcriptPathSource"] = "claude-hook-json"
        return "bound"
    return "unknown"


def apply_env_candidate(binding: dict[str, Any], env: dict[str, str]) -> str:
    thread_id = env.get("CODEX_THREAD_ID")
    if not thread_id:
        return "unknown"
    binding["provider"] = "codex"
    binding["nativeSessionId"] = thread_id
    binding["nativeSessionKind"] = "thread"
    binding["nativeSessionIdSource"] = "CODEX_THREAD_ID"
    binding["nativeSessionIdEvidenceLevel"] = "local-verified-env-candidate"
    return "partial"


def first_string(data: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


def make_report(
    *,
    context: dict[str, Any],
    provider_policy: str,
    explicit_session: dict[str, Any] | None,
    codex_event: dict[str, Any] | None,
    host_event: dict[str, Any] | None,
    env: dict[str, str],
    input_blockers: list[dict[str, Any]],
) -> dict[str, Any]:
    run_id = str(context["workflowRunId"])
    mode = str(context.get("mode") or "standalone-assistant")
    step = workflow_step(context)
    provider = provider_policy if provider_policy in {"codex", "claude-code"} else str(context.get("provider") or "unknown")
    if provider not in {"codex", "claude-code"}:
        provider = "unknown"

    binding = base_binding(provider, step)
    evidence = env_evidence(env)
    blockers = list(input_blockers)
    status = "unknown"

    if explicit_session is not None:
        evidence.append({"kind": "explicit-metadata", "name": "explicit-session-json", "source": "cli", "value": True})
        status = apply_explicit(binding, explicit_session, "explicit-metadata")
    elif codex_event is not None:
        evidence.append({"kind": "host-event", "name": "codex-json-event", "source": "cli", "value": True})
        status = apply_codex_event(binding, codex_event)
    elif host_event is not None:
        evidence.append({"kind": "host-event", "name": "host-event-json", "source": "cli", "value": True})
        if provider_policy == "claude-code" or "session_id" in host_event or "transcript_path" in host_event:
            status = apply_claude_hook(binding, host_event)
        elif provider_policy == "codex":
            status = apply_codex_event(binding, host_event)
        else:
            status = apply_explicit(binding, host_event, "pms-connector")
    else:
        status = apply_env_candidate(binding, env)

    if status == "unknown" and not blockers:
        evidence.append({"kind": "gap", "name": "session-binding", "source": "runtime", "value": "no reliable host session evidence"})

    if strict_required(context) and status != "bound":
        blockers.append(
            blocker(
                "SESSION_BINDING_MISSING",
                "strict/PMS context 要求可靠 session binding，但当前证据不足。",
                [f"workflowRunId={run_id}", f"bindingStatus={status}"],
            )
        )

    gate_status = "blocked" if blockers else "passed"
    report = {
        "schemaVersion": "nucleus.session-binding-report.v1",
        "workflowRunId": run_id,
        "mode": mode,
        "provider": binding["provider"],
        "bindingStatus": status,
        "sessionBinding": binding,
        "healthEvidence": evidence,
        "qualityGate": {
            "name": "session-binding-gate",
            "status": gate_status,
            "command": None,
            "reportPath": report_relative_path(run_id),
            "summary": "session binding blocked; see blockers" if blockers else "session binding evidence collected",
            "blocking": True,
            "critical": strict_required(context),
            "approvalFactId": None,
        },
        "blockers": blockers,
        "warnings": [] if status == "bound" else ["session binding is not fully bound"],
    }
    validate_report(report)
    return report


def load_optional_json(path_value: str | None, label: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    if not path_value:
        return None, []
    path = safe_json_path(path_value)
    try:
        data = load_json_object(path)
    except (OSError, json.JSONDecodeError, RunnerError) as error:
        return None, [blocker("SCHEMA_VALIDATION_FAILED", f"{label} 无法读取为 JSON object: {error}", [str(path)])]
    unsafe = reject_unsafe_event(data, label)
    return data, unsafe


def collect_report(
    *,
    repo_root: Path,
    context: dict[str, Any],
    provider_policy: str,
    explicit_session_json: str | None,
    codex_json_event: str | None,
    host_event_json: str | None,
    env: dict[str, str],
) -> tuple[dict[str, Any], Path]:
    explicit_session, explicit_blockers = load_optional_json(explicit_session_json, "explicit-session-json")
    codex_event, codex_blockers = load_optional_json(codex_json_event, "codex-json-event")
    host_event, host_blockers = load_optional_json(host_event_json, "host-event-json")
    blockers = [*explicit_blockers, *codex_blockers, *host_blockers]
    report = make_report(
        context=context,
        provider_policy=provider_policy,
        explicit_session=explicit_session,
        codex_event=codex_event,
        host_event=host_event,
        env=env,
        input_blockers=blockers,
    )
    return report, report_path(repo_root, str(context["workflowRunId"]))


def validate_report_path(report: dict[str, Any]) -> None:
    run_id = str(report.get("workflowRunId") or "")
    gate = report.get("qualityGate") if isinstance(report.get("qualityGate"), dict) else {}
    expected = report_relative_path(run_id)
    if gate.get("reportPath") != expected:
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"session-binding reportPath 必须固定为 {expected}")


def validate_no_raw_transcript(data: Any, path: str = "$") -> None:
    if isinstance(data, dict):
        for key, value in data.items():
            if key in {"events", "jsonlEvents", "transcriptBody", "transcriptText", "messages"}:
                raise RunnerError("SCHEMA_VALIDATION_FAILED", f"session-binding report 不得包含 transcript 正文或 JSONL events: {path}.{key}")
            if key == "discoveryMethod" and value in BAD_DISCOVERY_METHODS:
                raise RunnerError("SCHEMA_VALIDATION_FAILED", f"禁止 discoveryMethod={value}")
            validate_no_raw_transcript(value, f"{path}.{key}")
    elif isinstance(data, list):
        for index, item in enumerate(data):
            validate_no_raw_transcript(item, f"{path}[{index}]")


def validate_report(report: dict[str, Any]) -> None:
    schemas.validate_schema(SESSION_BINDING_SCHEMA, report, "session-binding report")
    validate_report_path(report)
    validate_no_raw_transcript(report)
    for item in report.get("healthEvidence", []):
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        value = item.get("value")
        if kind == "env-presence" and not isinstance(value, bool):
            raise RunnerError("SCHEMA_VALIDATION_FAILED", "env-presence evidence 只能记录 boolean presence")
        if kind == "env-hash":
            if not isinstance(value, str) or len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
                raise RunnerError("SCHEMA_VALIDATION_FAILED", "env-hash evidence 只能记录 sha256 hash")
    binding = report.get("sessionBinding") if isinstance(report.get("sessionBinding"), dict) else {}
    transcript_path = binding.get("transcriptPath")
    transcript_source = binding.get("transcriptPathSource")
    if transcript_path is not None and transcript_source not in ALLOWED_TRANSCRIPT_SOURCES:
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "transcriptPath 只接受 explicit/event/PMS/CLI 明确来源")
    if binding.get("nativeSessionIdSource") == "CODEX_THREAD_ID" and binding.get("nativeSessionIdEvidenceLevel") != "local-verified-env-candidate":
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "CODEX_THREAD_ID 只能作为 local-verified-env-candidate")


def freeze_report(*, report: dict[str, Any], reason: str) -> dict[str, Any]:
    if reason not in {"completed", "cancelled", "pms-freeze-requested"}:
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"freeze reason 不允许: {reason}")
    binding = report.get("sessionBinding") if isinstance(report.get("sessionBinding"), dict) else {}
    transcript_path = binding.get("transcriptPath")
    transcript_source = binding.get("transcriptPathSource")
    blockers = report.get("blockers") if isinstance(report.get("blockers"), list) else []
    if not isinstance(transcript_path, str) or transcript_source not in ALLOWED_TRANSCRIPT_SOURCES:
        blockers.append(blocker("SESSION_TRANSCRIPT_HASH_UNAVAILABLE", "缺少明确 transcriptPath，不能 freeze hash。", ["sessionBinding.transcriptPath"]))
    else:
        path = Path(transcript_path)
        if not path.is_file() or path.is_symlink():
            blockers.append(blocker("SESSION_TRANSCRIPT_HASH_UNAVAILABLE", "transcriptPath 不存在、不是 regular file 或是 symlink，不能 freeze hash。", [transcript_path]))
        else:
            binding["transcriptSha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            binding["frozenAt"] = now_iso()
            binding["isCompleted"] = reason == "completed"
            report.setdefault("healthEvidence", []).append({"kind": "freeze", "name": reason, "source": "runtime", "value": True})
    report["blockers"] = blockers
    report["qualityGate"]["status"] = "blocked" if blockers else "passed"
    report["qualityGate"]["summary"] = "session binding freeze blocked; see blockers" if blockers else "session binding transcript hash frozen"
    validate_report(report)
    return report
