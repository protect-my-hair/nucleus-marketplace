#!/usr/bin/env python3
"""Deterministic local runtime for the host-tool-setup Skill package."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SKILL_DIR = Path(__file__).resolve().parents[1]
SKILLS_DIR = SKILL_DIR.parent
if str(SKILLS_DIR) not in sys.path:
    sys.path.insert(0, str(SKILLS_DIR))

from _shared.nucleus_runtime import run_id  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError  # noqa: E402

ASSETS_DIR = SKILL_DIR / "assets"
PLAN_TEMPLATE = ASSETS_DIR / "host-tool-plan-template.md"
INSTALLATION_REFERENCE = "skills/host-tool-setup/references/tool-installation.md"
INSTALL_SESSION_REFERENCE = "host-tool-setup/references/host-tool-install-session.md"

IMPLEMENTED_SUBCOMMANDS = [
    "list-subcommands",
    "inspect",
    "plan",
    "approval",
    "install",
    "configure-mcp",
    "activate",
    "index",
    "verify",
    "rollback",
    "build-result",
]

HOST_SCOPES = [
    "host-tool-install:gitnexus",
    "host-tool-install:serena",
    "host-tool-install:context7",
    "host-mcp-config:codex:gitnexus",
    "host-mcp-config:claude:gitnexus",
    "host-mcp-config:codex:serena",
    "host-mcp-config:claude:serena",
    "host-mcp-config:codex:context7",
    "host-mcp-config:claude:context7",
    "host-tool-activate:serena",
    "host-tool-index:gitnexus",
    "host-tool-verify",
]

TOOL_DEFINITIONS = {
    "gitnexus": {
        "displayName": "GitNexus",
        "commands": ["gitnexus"],
        "markers": ["gitnexus"],
    },
    "serena": {
        "displayName": "Serena",
        "commands": ["serena"],
        "markers": ["serena"],
    },
    "context7": {
        "displayName": "Context7",
        "commands": ["ctx7"],
        "markers": ["context7", "ctx7", "@upstash/context7"],
    },
}

OPERATION_DEFINITIONS = [
    {
        "scope": "host-tool-install:gitnexus",
        "displayName": "安装 GitNexus",
        "executor": "install --tool gitnexus",
        "reportPath": "install-gitnexus-report.json",
        "verify": "verify checks GitNexus command or config evidence",
        "rollback": "rollback --scope host-tool-install:gitnexus",
    },
    {
        "scope": "host-tool-install:serena",
        "displayName": "安装 Serena",
        "executor": "install --tool serena",
        "reportPath": "install-serena-report.json",
        "verify": "verify checks Serena command or config evidence",
        "rollback": "rollback --scope host-tool-install:serena",
    },
    {
        "scope": "host-tool-install:context7",
        "displayName": "安装或设置 Context7",
        "executor": "install --tool context7",
        "reportPath": "install-context7-report.json",
        "verify": "verify checks Context7 CLI command or config evidence",
        "rollback": "rollback --scope host-tool-install:context7",
    },
    {
        "scope": "host-mcp-config:codex:gitnexus",
        "displayName": "配置 Codex GitNexus MCP",
        "executor": "configure-mcp --host codex --tool gitnexus",
        "reportPath": "mcp-codex-gitnexus-report.json",
        "verify": "verify checks Codex config marker for GitNexus",
        "rollback": "rollback --scope host-mcp-config:codex:gitnexus",
    },
    {
        "scope": "host-mcp-config:claude:gitnexus",
        "displayName": "配置 Claude GitNexus MCP",
        "executor": "configure-mcp --host claude --tool gitnexus",
        "reportPath": "mcp-claude-gitnexus-report.json",
        "verify": "verify checks Claude config marker for GitNexus",
        "rollback": "rollback --scope host-mcp-config:claude:gitnexus",
    },
    {
        "scope": "host-mcp-config:codex:serena",
        "displayName": "配置 Codex Serena MCP",
        "executor": "configure-mcp --host codex --tool serena",
        "reportPath": "mcp-codex-serena-report.json",
        "verify": "verify checks Codex config marker for Serena",
        "rollback": "rollback --scope host-mcp-config:codex:serena",
    },
    {
        "scope": "host-mcp-config:claude:serena",
        "displayName": "配置 Claude Serena MCP",
        "executor": "configure-mcp --host claude --tool serena",
        "reportPath": "mcp-claude-serena-report.json",
        "verify": "verify checks Claude config marker for Serena",
        "rollback": "rollback --scope host-mcp-config:claude:serena",
    },
    {
        "scope": "host-mcp-config:codex:context7",
        "displayName": "配置 Codex Context7 MCP",
        "executor": "configure-mcp --host codex --tool context7",
        "reportPath": "mcp-codex-context7-report.json",
        "verify": "verify checks Codex config marker for Context7",
        "rollback": "rollback --scope host-mcp-config:codex:context7",
    },
    {
        "scope": "host-mcp-config:claude:context7",
        "displayName": "配置 Claude Context7 MCP",
        "executor": "configure-mcp --host claude --tool context7",
        "reportPath": "mcp-claude-context7-report.json",
        "verify": "verify checks Claude config marker for Context7",
        "rollback": "rollback --scope host-mcp-config:claude:context7",
    },
    {
        "scope": "host-tool-activate:serena",
        "displayName": "激活 Serena 项目",
        "executor": "activate --tool serena",
        "reportPath": "activate-serena-report.json",
        "verify": "verify checks Serena activation evidence",
        "rollback": "rollback --scope host-tool-activate:serena",
    },
    {
        "scope": "host-tool-index:gitnexus",
        "displayName": "建立 GitNexus 索引",
        "executor": "index --tool gitnexus",
        "reportPath": "index-gitnexus-report.json",
        "verify": "verify checks GitNexus index evidence",
        "rollback": "rollback --scope host-tool-index:gitnexus",
    },
    {
        "scope": "host-tool-verify",
        "displayName": "验证宿主工具",
        "executor": "verify",
        "reportPath": "verify-report.json",
        "verify": "read-only verification",
        "rollback": "none",
    },
]

SCOPE_TO_OPERATION = {item["scope"]: item for item in OPERATION_DEFINITIONS}
REPORT_TO_SCOPE = {item["reportPath"]: item["scope"] for item in OPERATION_DEFINITIONS}
ROLLBACK_REPORT = "rollback-report.json"


class HostSetupError(Exception):
    def __init__(self, code: str, message: str, evidence: list[str] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.evidence = evidence or []


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, data: dict[str, Any]) -> None:
    ensure_parent(path)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path: Path, text: str) -> None:
    ensure_parent(path)
    path.write_text(text, encoding="utf-8")


def validate_run_id(value: str) -> None:
    try:
        run_id.validate_formal_workflow_run_id(value)
    except RunnerError as error:
        raise HostSetupError(error.code, error.message, [value]) from error


def resolve_repo_root(value: str) -> Path:
    root = Path(value).expanduser()
    if not root.exists() or not root.is_dir():
        raise HostSetupError("QUALITY_GATE_FAILED", "repo root 必须是已存在目录", [value])
    if root.is_symlink():
        raise HostSetupError("COMMAND_POLICY_VIOLATION", "repo root symlink is not allowed", [value])
    return root.resolve()


def host_dir(repo_root: Path, workflow_run_id: str) -> Path:
    validate_run_id(workflow_run_id)
    ac = repo_root / ".nucleus"
    if ac.exists() and (not ac.is_dir() or ac.is_symlink()):
        raise HostSetupError("COMMAND_POLICY_VIOLATION", ".ac 如果存在，必须是普通目录", [".nucleus"])
    path = repo_root / ".nucleus" / "runs" / workflow_run_id / "host-tool-setup"
    path.mkdir(parents=True, exist_ok=True)
    return path


def rel(path: Path, repo_root: Path) -> str:
    return path.relative_to(repo_root).as_posix()


def blocker(code: str, message: str, evidence: list[str] | None = None) -> dict[str, Any]:
    return {
        "code": code,
        "severity": "critical",
        "message": message,
        "impact": "宿主工具设置无法安全继续。",
        "evidence": evidence or [],
        "recovery": "先处理阻塞项，再重新运行明确的 host-tool-setup 子命令。",
        "ownerRole": "developer",
    }


def readable_path(path: Path) -> str:
    try:
        return path.expanduser().resolve().as_posix()
    except OSError:
        return path.as_posix()


def config_probe_paths(repo_root: Path) -> list[Path]:
    home_raw = os.environ.get("HOME")
    paths = [
        repo_root / ".mcp.json",
        repo_root / "mcp.json",
        repo_root / ".codex" / "config.toml",
        repo_root / ".claude" / "settings.json",
    ]
    if home_raw:
        home = Path(home_raw).expanduser()
        paths.extend(
            [
                home / ".codex" / "config.toml",
                home / ".claude" / "settings.json",
                home / ".claude" / "mcp.json",
                home / ".claude.json",
            ]
        )
    return paths


def read_probe_text(path: Path) -> str:
    try:
        if not path.is_file() or path.stat().st_size > 1024 * 1024:
            return ""
        return path.read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return ""


def marker_hits(repo_root: Path, markers: list[str], host: str | None = None) -> list[str]:
    normalized = [marker.lower() for marker in markers]
    hits: list[str] = []
    for path in config_probe_paths(repo_root):
        if host == "codex" and ".codex" not in path.as_posix():
            continue
        if host == "claude" and ".claude" not in path.as_posix() and path.name != ".claude.json":
            continue
        text = read_probe_text(path)
        if text and any(marker in text for marker in normalized):
            hits.append(readable_path(path))
    return hits


def has_nonempty_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size > 0
    except OSError:
        return False


def has_nested_file(path: Path) -> bool:
    try:
        return path.is_dir() and any(item.is_file() and item.stat().st_size > 0 for item in path.rglob("*"))
    except OSError:
        return False


def read_json_object(path: Path) -> dict[str, Any] | None:
    try:
        if not path.is_file() or path.stat().st_size > 1024 * 1024:
            return None
        payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def run_read_only_command(repo_root: Path, command: str, args: list[str], timeout_seconds: int = 10) -> str:
    if not shutil.which(command):
        return ""
    try:
        completed = subprocess.run(
            [command, *args],
            cwd=repo_root,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout_seconds,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return completed.stdout.strip()


def gitnexus_index_evidence(repo_root: Path) -> list[str]:
    evidence: list[str] = []
    status_text = run_read_only_command(repo_root, "gitnexus", ["status"])
    normalized_status = status_text.lower()
    if status_text and "not indexed" not in normalized_status and ("status:" in normalized_status or "indexed" in normalized_status):
        evidence.append("gitnexus status: " + " | ".join(status_text.splitlines()[:5]))
    meta_path = repo_root / ".gitnexus" / "meta.json"
    meta = read_json_object(meta_path)
    if meta:
        stats = meta.get("stats")
        if isinstance(stats, dict):
            indexed_counts = [stats.get(key) for key in ("nodes", "edges", "processes")]
            if any(isinstance(value, int) and value > 0 for value in indexed_counts):
                evidence.append(f"{readable_path(meta_path)} stats={json.dumps(stats, ensure_ascii=False, sort_keys=True)}")
        elif meta.get("indexedAt"):
            evidence.append(f"{readable_path(meta_path)} indexedAt={meta.get('indexedAt')}")
    cache_index = repo_root / ".gitnexus" / "parse-cache" / "index.json"
    if has_nonempty_file(cache_index):
        evidence.append(readable_path(cache_index))
    return evidence


def serena_activation_evidence(repo_root: Path) -> list[str]:
    evidence: list[str] = []
    project_files = [
        repo_root / ".serena" / "project.yml",
        repo_root / ".serena" / "project.yaml",
        repo_root / ".serena" / "serena_config.yml",
    ]
    for path in project_files:
        if has_nonempty_file(path):
            evidence.append(readable_path(path))
            break
    for path in [repo_root / ".serena" / "cache", repo_root / ".serena" / "logs"]:
        if has_nested_file(path):
            evidence.append(readable_path(path))
            break
    if len(evidence) >= 2:
        return evidence
    command_text = run_read_only_command(repo_root, "serena", ["project", "health-check"])
    if command_text and any(marker in command_text.lower() for marker in ("health", "passed", "ok", "success")):
        evidence.append("serena health-check: " + " | ".join(command_text.splitlines()[:5]))
    return evidence


def inspect_tool(repo_root: Path, name: str, definition: dict[str, Any]) -> dict[str, Any]:
    commands = [str(item) for item in definition.get("commands", [])]
    command_hits = [shutil.which(command) for command in commands]
    command_hits = [item for item in command_hits if item]
    markers = [str(item) for item in definition.get("markers", [])]
    config_hits = marker_hits(repo_root, markers)
    if command_hits:
        status = "available"
        evidence = {"kind": "PATH", "value": command_hits[0]}
    elif config_hits:
        status = "unknown"
        evidence = {"kind": "config-marker", "value": config_hits[0]}
    else:
        status = "missing"
        evidence = {"kind": "read-only", "value": "PATH and config marker probe found no match"}
    return {
        "name": name,
        "displayName": definition["displayName"],
        "status": status,
        "evidence": evidence,
        "detectedConfigPaths": config_hits,
    }


def build_inspect_report(repo_root: Path, workflow_run_id: str) -> dict[str, Any]:
    tools = [inspect_tool(repo_root, name, definition) for name, definition in TOOL_DEFINITIONS.items()]
    return {
        "status": "passed",
        "workflowRunId": workflow_run_id,
        "checkedAt": now_iso(),
        "tools": tools,
        "configProbePaths": [readable_path(path) for path in config_probe_paths(repo_root)],
        "writesUserConfig": False,
        "executesCommands": False,
        "summary": "只读检查已完成；missing/unknown 只代表当前没有足够宿主工具证据。",
    }


def inspect(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = host_dir(repo_root, args.workflow_run_id)
    report = build_inspect_report(repo_root, args.workflow_run_id)
    write_json(out_dir / "inspect-report.json", report)
    emit({"status": "OK", "reportPath": rel(out_dir / "inspect-report.json", repo_root), "displayMessage": "宿主工具只读检查已完成。"})
    return 0


def load_inspect(repo_root: Path, workflow_run_id: str) -> dict[str, Any]:
    path = host_dir(repo_root, workflow_run_id) / "inspect-report.json"
    if not path.is_file():
        raise HostSetupError("RELATED_ASSET_MISSING", "缺少 inspect-report.json", [rel(path, repo_root)])
    data = read_json(path)
    if not isinstance(data, dict) or data.get("status") != "passed":
        raise HostSetupError("QUALITY_GATE_FAILED", "inspect-report.json 未通过", [rel(path, repo_root)])
    return data


def compute_plan_hash(plan: dict[str, Any]) -> str:
    payload = {key: value for key, value in plan.items() if key != "planHash"}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_plan_payload(repo_root: Path, workflow_run_id: str, inspect_report: dict[str, Any]) -> dict[str, Any]:
    base = f".nucleus/runs/{workflow_run_id}/host-tool-setup"
    operations = []
    for item in OPERATION_DEFINITIONS:
        operations.append(
            {
                **item,
                "status": "approval-required",
                "requiresApproval": item["scope"] != "host-tool-verify",
                "reportPath": f"{base}/{item['reportPath']}",
                "writesUserConfig": item["scope"].startswith("host-mcp-config:"),
                "executesCommands": item["scope"].startswith("host-tool-install:")
                or item["scope"].startswith("host-tool-activate:")
                or item["scope"].startswith("host-tool-index:"),
            }
        )
    plan = {
        "status": "needs-review",
        "workflowRunId": workflow_run_id,
        "createdAt": now_iso(),
        "inspectReportPath": f"{base}/inspect-report.json",
        "approvedScopes": HOST_SCOPES,
        "operations": operations,
        "writesUserConfigByDefault": False,
        "executesCommandsByDefault": False,
        "approvalRequired": True,
        "summary": "计划已生成，不代表工具已安装。",
        "toolSnapshot": inspect_report.get("tools", []),
    }
    plan["planHash"] = compute_plan_hash(plan)
    return plan


def render_plan_summary(repo_root: Path, workflow_run_id: str, plan: dict[str, Any]) -> str:
    plan_path = f".nucleus/runs/{workflow_run_id}/host-tool-setup/host-tool-plan.json"
    inspect_path = str(plan.get("inspectReportPath"))
    template = PLAN_TEMPLATE.read_text(encoding="utf-8") if PLAN_TEMPLATE.is_file() else "# Host Tool Setup Plan\n"
    text = (
        template.replace("<inspect-report>", inspect_path)
        .replace("<plan-path>", plan_path)
        .replace("<plan-hash>", str(plan.get("planHash")))
    )
    operations = plan.get("operations", [])
    text += "\n## Scope 列表\n\n"
    for item in operations if isinstance(operations, list) else []:
        if isinstance(item, dict):
            text += f"- `{item.get('scope')}`：{item.get('displayName')}；引导动作=`{item.get('executor')}`；status=`{item.get('status')}`\n"
    text += f"\n## 证据路径\n\n- `{plan_path}`\n- `{inspect_path}`\n"
    return text


def plan(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = host_dir(repo_root, args.workflow_run_id)
    inspect_report = load_inspect(repo_root, args.workflow_run_id)
    payload = build_plan_payload(repo_root, args.workflow_run_id, inspect_report)
    write_json(out_dir / "host-tool-plan.json", payload)
    write_text(out_dir / "host-tool-plan.md", render_plan_summary(repo_root, args.workflow_run_id, payload))
    emit(
        {
            "status": "NEEDS_HUMAN_REVIEW",
            "planPath": rel(out_dir / "host-tool-plan.json", repo_root),
            "planHash": payload["planHash"],
            "displayMessage": "计划已生成，不代表工具已安装；请审查 planHash 和 approvedScopes。",
        }
    )
    return 0


def load_plan(repo_root: Path, workflow_run_id: str) -> dict[str, Any]:
    path = host_dir(repo_root, workflow_run_id) / "host-tool-plan.json"
    if not path.is_file():
        raise HostSetupError("RELATED_ASSET_MISSING", "缺少 host-tool-plan.json", [rel(path, repo_root)])
    data = read_json(path)
    if not isinstance(data, dict):
        raise HostSetupError("SCHEMA_VALIDATION_FAILED", "host-tool-plan.json 必须是对象", [rel(path, repo_root)])
    expected_hash = compute_plan_hash(data)
    if data.get("planHash") != expected_hash:
        raise HostSetupError("SCHEMA_VALIDATION_FAILED", "host-tool-plan.json planHash 不匹配", [str(data.get("planHash")), expected_hash])
    return data


def validate_approval_fact(fact: dict[str, Any], workflow_run_id: str, plan: dict[str, Any]) -> None:
    required = ["id", "factType", "approver", "role", "approvedAt", "reason", "source", "planHash"]
    missing = [key for key in required if not isinstance(fact.get(key), str) or not fact.get(key)]
    if missing:
        raise HostSetupError("HUMAN_APPROVAL_REQUIRED", "审批事实缺少必填字段", missing)
    if fact.get("factType") != "human-approval":
        raise HostSetupError("HUMAN_APPROVAL_REQUIRED", "审批事实 factType 必须是 human-approval", [str(fact.get("factType"))])
    if fact.get("workflowRunId") not in (None, workflow_run_id):
        raise HostSetupError("HUMAN_APPROVAL_REQUIRED", "审批事实 workflowRunId 不匹配", [str(fact.get("workflowRunId")), workflow_run_id])
    if fact.get("planHash") != plan.get("planHash"):
        raise HostSetupError("HUMAN_APPROVAL_REQUIRED", "审批事实 planHash 与当前计划不匹配", [str(fact.get("planHash")), str(plan.get("planHash"))])
    scopes = fact.get("approvedScopes")
    if not isinstance(scopes, list) or not all(isinstance(item, str) for item in scopes) or not scopes:
        raise HostSetupError("HUMAN_APPROVAL_REQUIRED", "审批事实必须包含 approvedScopes", [])
    unknown = sorted(set(scopes) - set(HOST_SCOPES))
    if unknown:
        raise HostSetupError("HUMAN_APPROVAL_REQUIRED", "审批事实包含未知 host scope", unknown)


def approval(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = host_dir(repo_root, args.workflow_run_id)
    plan_payload = load_plan(repo_root, args.workflow_run_id)
    fact = read_json(Path(args.approval))
    if not isinstance(fact, dict):
        raise HostSetupError("HUMAN_APPROVAL_REQUIRED", "审批事实必须是对象", [str(args.approval)])
    validate_approval_fact(fact, args.workflow_run_id, plan_payload)
    report = {
        "status": "passed",
        "workflowRunId": args.workflow_run_id,
        "approvalFact": fact,
        "planHash": plan_payload["planHash"],
        "approvedScopes": fact["approvedScopes"],
        "summary": "确认事实已接受；安装、配置、激活和索引类动作只会生成引导报告。",
    }
    write_json(out_dir / "approval-gate.json", report)
    emit({"status": "OK", "reportPath": rel(out_dir / "approval-gate.json", repo_root), "displayMessage": "审批事实已接受。"})
    return 0


def load_approval(repo_root: Path, workflow_run_id: str, scope: str) -> dict[str, Any]:
    out_dir = host_dir(repo_root, workflow_run_id)
    plan_payload = load_plan(repo_root, workflow_run_id)
    path = out_dir / "approval-gate.json"
    if not path.is_file():
        raise HostSetupError("HUMAN_APPROVAL_REQUIRED", "缺少 approval-gate.json", [rel(path, repo_root)])
    report = read_json(path)
    if not isinstance(report, dict) or report.get("status") != "passed" or not isinstance(report.get("approvalFact"), dict):
        raise HostSetupError("HUMAN_APPROVAL_REQUIRED", "approval-gate.json 未通过", [rel(path, repo_root)])
    fact = report["approvalFact"]
    validate_approval_fact(fact, workflow_run_id, plan_payload)
    scopes = set(fact.get("approvedScopes", []))
    if scope not in scopes:
        raise HostSetupError("HUMAN_APPROVAL_REQUIRED", f"审批范围不包含 {scope}", sorted(scopes))
    return fact


def guidance_report(args: argparse.Namespace, scope: str, report_name: str, display_name: str) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = host_dir(repo_root, args.workflow_run_id)
    fact = load_approval(repo_root, args.workflow_run_id, scope)
    plan_payload = load_plan(repo_root, args.workflow_run_id)
    inspect_report = build_inspect_report(repo_root, args.workflow_run_id)
    tools = {item.get("name"): item for item in inspect_report.get("tools", []) if isinstance(item, dict)}
    related_tools = []
    for name, definition in TOOL_DEFINITIONS.items():
        if name in scope or name in display_name.lower():
            related_tools.append(
                {
                    "name": name,
                    "displayName": definition["displayName"],
                    "status": tools.get(name, {}).get("status", "missing"),
                    "evidence": tools.get(name, {}).get("evidence", {}),
                }
            )
    report = {
        "status": "needs-action",
        "executorStatus": "guidance-only",
        "workflowRunId": args.workflow_run_id,
        "scope": scope,
        "approvalFactId": fact["id"],
        "planHash": plan_payload["planHash"],
        "displayName": display_name,
        "referencePath": INSTALLATION_REFERENCE,
        "relatedTools": related_tools,
        "changedFiles": [],
        "skippedPaths": ["user-level Codex config", "user-level Claude config", "MCP config", "system tool directories"],
        "rollback": SCOPE_TO_OPERATION.get(scope, {}).get("rollback", "rollback --scope " + scope),
        "verify": SCOPE_TO_OPERATION.get(scope, {}).get("verify", "verify"),
        "blockers": [],
        "nextActions": [
            f"读取 {INSTALLATION_REFERENCE} 中的 {display_name} 安装或配置依据。",
            "由 AI 按 reference 引导；先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再请求用户确认安装方式、用户级配置写入和验证步骤。",
            "完成安装或配置后重新运行 verify。",
        ],
        "summary": "脚本只写本机状态和引导证据；安装、配置、激活、索引由 AI 按 reference 引导用户完成。",
    }
    write_json(out_dir / report_name, report)
    emit(
        {
            "status": "NEEDS_ACTION",
            "reportPath": rel(out_dir / report_name, repo_root),
            "displayMessage": "已写入宿主工具安装引导报告；脚本没有执行安装或写用户级配置。",
        }
    )
    return 0


def install(args: argparse.Namespace) -> int:
    scope = f"host-tool-install:{args.tool}"
    operation = SCOPE_TO_OPERATION.get(scope)
    if not operation:
        raise HostSetupError("COMMAND_POLICY_VIOLATION", "不支持的安装工具", [args.tool])
    report_name = str(operation["reportPath"])
    display = str(operation["displayName"])
    return guidance_report(args, scope, report_name, display)


def configure_mcp(args: argparse.Namespace) -> int:
    scope = f"host-mcp-config:{args.host}:{args.tool}"
    operation = SCOPE_TO_OPERATION.get(scope)
    if not operation:
        raise HostSetupError("COMMAND_POLICY_VIOLATION", "不支持的 MCP 配置组合", [f"{args.host}:{args.tool}"])
    return guidance_report(args, scope, str(operation["reportPath"]), str(operation["displayName"]))


def activate(args: argparse.Namespace) -> int:
    if args.tool != "serena":
        raise HostSetupError("COMMAND_POLICY_VIOLATION", "只支持 Serena activate", [args.tool])
    return guidance_report(args, "host-tool-activate:serena", "activate-serena-report.json", "激活 Serena")


def index(args: argparse.Namespace) -> int:
    if args.tool != "gitnexus":
        raise HostSetupError("COMMAND_POLICY_VIOLATION", "只支持 GitNexus index", [args.tool])
    return guidance_report(args, "host-tool-index:gitnexus", "index-gitnexus-report.json", "建立 GitNexus 索引")


def rollback(args: argparse.Namespace) -> int:
    if args.scope not in HOST_SCOPES or args.scope == "host-tool-verify":
        raise HostSetupError("COMMAND_POLICY_VIOLATION", "不支持的 rollback scope", [args.scope])
    return guidance_report(args, args.scope, ROLLBACK_REPORT, f"回滚 {args.scope}")


def verify_scope(repo_root: Path, scope: str, tools: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if scope == "host-tool-install:gitnexus":
        passed = tools.get("gitnexus", {}).get("status") == "available"
        evidence = [str(tools.get("gitnexus", {}).get("evidence", {}).get("value"))]
    elif scope == "host-tool-install:serena":
        passed = tools.get("serena", {}).get("status") == "available"
        evidence = [str(tools.get("serena", {}).get("evidence", {}).get("value"))]
    elif scope == "host-tool-install:context7":
        tool_status = tools.get("context7", {}).get("status")
        if tool_status == "available":
            passed = True
            evidence = [str(tools.get("context7", {}).get("evidence", {}).get("value"))]
        else:
            hits = marker_hits(repo_root, TOOL_DEFINITIONS["context7"]["markers"])
            passed = bool(hits)
            evidence = hits
    elif scope.startswith("host-mcp-config:"):
        _prefix, host, tool = scope.split(":", 2)
        hits = marker_hits(repo_root, TOOL_DEFINITIONS[tool]["markers"], host)
        passed = bool(hits)
        evidence = hits
    elif scope == "host-tool-activate:serena":
        evidence = serena_activation_evidence(repo_root)
        passed = bool(evidence)
    elif scope == "host-tool-index:gitnexus":
        evidence = gitnexus_index_evidence(repo_root)
        passed = bool(evidence)
    elif scope == "host-tool-verify":
        passed = True
        evidence = ["verify command executed"]
    else:
        passed = False
        evidence = [scope]
    return {
        "scope": scope,
        "status": "passed" if passed else "blocked",
        "evidence": evidence,
    }


def verify(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = host_dir(repo_root, args.workflow_run_id)
    plan_payload = load_plan(repo_root, args.workflow_run_id)
    inspect_report = build_inspect_report(repo_root, args.workflow_run_id)
    tools = {item.get("name"): item for item in inspect_report.get("tools", []) if isinstance(item, dict)}
    scope_results = [verify_scope(repo_root, scope, tools) for scope in HOST_SCOPES]
    blocked = [item for item in scope_results if item["status"] == "blocked"]
    blockers = [
        blocker("HOST_TOOL_VERIFY_FAILED", f"{item['scope']} 缺少真实可用证据", list(item.get("evidence", [])))
        for item in blocked
    ]
    report = {
        "status": "blocked" if blockers else "passed",
        "workflowRunId": args.workflow_run_id,
        "planHash": plan_payload["planHash"],
        "verifiedAt": now_iso(),
        "scopeResults": scope_results,
        "blockers": blockers,
        "summary": "真实只读验证已完成；blocked 表示缺少工具或配置证据。",
    }
    write_json(out_dir / "verify-report.json", report)
    emit({"status": "BLOCKED" if blockers else "OK", "reportPath": rel(out_dir / "verify-report.json", repo_root)})
    return 1 if blockers else 0


def collect_report(out_dir: Path, name: str) -> dict[str, Any] | None:
    path = out_dir / name
    if not path.is_file():
        return None
    data = read_json(path)
    if isinstance(data, dict):
        data["_path"] = name
        return data
    return None


def tool_status_lines(result: dict[str, Any]) -> list[str]:
    missing = result.get("missingTools", [])
    if not isinstance(missing, list) or not missing:
        return ["- 当前没有缺失工具清单；如仍不可用，请读取 verify-report.json。"]
    lines = []
    for item in missing:
        if isinstance(item, dict):
            lines.append(f"- {item.get('displayName') or item.get('name')}：{item.get('status')}；下一步读取 `{INSTALLATION_REFERENCE}`。")
    return lines


def build_human_summary(workflow_run_id: str, result: dict[str, Any]) -> str:
    status = str(result.get("status"))
    plan_hash = str(result.get("planHash") or "")
    if status == "NEEDS_HUMAN_REVIEW":
        conclusion = "宿主工具还需要按安装依据继续处理；这不是仓库 setup 失败。"
    elif status == "SUCCEEDED":
        conclusion = "宿主工具真实验证通过。"
    else:
        conclusion = "宿主工具设置被阻塞；需要先处理 report 中的阻塞项。"
    lines = [
        "# Host Tool Setup 运行摘要",
        "",
        f"本摘要由 `.nucleus/runs/{workflow_run_id}/host-tool-setup/result.json` 派生；机器事实源仍是 `result.json`。",
        "",
        "## 结论",
        "",
        f"- {conclusion}",
        f"- 当前机器状态：`{status}`。",
        f"- planHash：`{plan_hash}`。",
        "",
        "## 已经完成",
        "",
        "- 已完成宿主工具只读检查和计划生成。" if result.get("planHash") else "- 尚未生成完整计划。",
        "- 已生成 host-tool-setup 运行证据目录。",
        "",
        "## 还没有做",
        "",
        "- 没有由脚本安装 GitNexus、Serena 或 Context7。",
        "- 没有写 Codex、Claude Code 或 MCP 用户级配置。",
        "- 没有由脚本激活 Serena 项目，也没有由脚本建立 GitNexus 索引。",
        "",
        "## 缺失或待确认工具",
        "",
        *tool_status_lines(result),
        "",
        "## 安装依据",
        "",
        f"- 请读取 `{INSTALLATION_REFERENCE}`，按 GitNexus、Serena、Context7 的官方来源生成安装和配置候选；先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再请求用户确认安装和配置方式。",
        f"- 请读取 `{INSTALL_SESSION_REFERENCE}`，按安装会话闭环继续处理缺失工具；当前 agent 不得结束本轮 setup 回复。",
        "- 需要写用户级 Codex、Claude Code 或 MCP 配置前，先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再请求用户确认。",
        "",
        "## 预审通过后需要用户确认",
        "",
    ]
    if status == "NEEDS_HUMAN_REVIEW":
        lines.append("- 选择每个缺失工具的安装方式、配置位置和是否允许写用户级配置。")
    elif status == "FAILED_BLOCKED":
        lines.append("- 先处理真正的阻塞项；不要把缺工具引导说成安装成功。")
    else:
        lines.append("- 无待确认工具。")
    lines.extend(
        [
            "",
            "## 建议下一步",
            "",
        ]
    )
    if status == "NEEDS_HUMAN_REVIEW":
        lines.append(
            f"- 读取 `{INSTALL_SESSION_REFERENCE}` 和 `{INSTALLATION_REFERENCE}`；先按 `host-tool-plan-review.subagentPreReview` 调度子代理预审安装计划和配置候选，材料可提交人工审查后，再继续安装确认和执行；用户确认后由当前 agent 执行安装、配置、激活或索引，然后重新运行 verify。"
        )
    elif status == "FAILED_BLOCKED":
        lines.append("- 读取 `verify-report.json` 或对应报告，区分真实阻塞和待安装工具。")
    else:
        lines.append("- 将 verify report 作为后续 workflow 的宿主工具证据。")
    lines.extend(
        [
            "",
            "## 证据路径",
            "",
            f"- 人读摘要：`.nucleus/runs/{workflow_run_id}/host-tool-setup/summary.md`",
            f"- 机器事实源：`.nucleus/runs/{workflow_run_id}/host-tool-setup/result.json`",
            f"- 计划：`.nucleus/runs/{workflow_run_id}/host-tool-setup/host-tool-plan.json`",
            f"- 计划摘要：`.nucleus/runs/{workflow_run_id}/host-tool-setup/host-tool-plan.md`",
            f"- 验证报告：`.nucleus/runs/{workflow_run_id}/host-tool-setup/verify-report.json`",
        ]
    )
    blockers = result.get("blockers", [])
    if isinstance(blockers, list) and blockers:
        lines.extend(["", "## 阻塞项", ""])
        for item in blockers:
            if isinstance(item, dict):
                lines.append(f"- `{item.get('code')}`：{item.get('message')}")
    return "\n".join(lines) + "\n"


def build_result(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = host_dir(repo_root, args.workflow_run_id)
    reports = {
        name: collect_report(out_dir, name)
        for name in [
            "inspect-report.json",
            "host-tool-plan.json",
            "approval-gate.json",
            "install-gitnexus-report.json",
            "install-serena-report.json",
            "install-context7-report.json",
            "mcp-codex-gitnexus-report.json",
            "mcp-claude-gitnexus-report.json",
            "mcp-codex-serena-report.json",
            "mcp-claude-serena-report.json",
            "mcp-codex-context7-report.json",
            "mcp-claude-context7-report.json",
            "activate-serena-report.json",
            "index-gitnexus-report.json",
            "rollback-report.json",
            "verify-report.json",
        ]
    }
    plan_payload = reports.get("host-tool-plan.json")
    blockers: list[dict[str, Any]] = []
    guidance_reports: list[dict[str, Any]] = []
    for report in reports.values():
        if isinstance(report, dict) and report.get("status") == "needs-action":
            guidance_reports.append(report)
        elif isinstance(report, dict) and report.get("status") == "blocked" and report.get("_path") != "verify-report.json":
            report_blockers = report.get("blockers", [])
            if isinstance(report_blockers, list) and report_blockers:
                blockers.extend(item for item in report_blockers if isinstance(item, dict))
            else:
                blockers.append(blocker("QUALITY_GATE_FAILED", f"{report.get('_path')} 已阻塞", [str(report.get("_path"))]))
    verify_report = reports.get("verify-report.json")
    inspect_report = reports.get("inspect-report.json")
    missing_tools: list[dict[str, Any]] = []
    if isinstance(inspect_report, dict):
        for item in inspect_report.get("tools", []):
            if isinstance(item, dict) and item.get("status") in {"missing", "unknown"}:
                missing_tools.append(
                    {
                        "name": item.get("name"),
                        "displayName": item.get("displayName"),
                        "status": item.get("status"),
                        "evidence": item.get("evidence"),
                    }
                )
    if isinstance(verify_report, dict) and verify_report.get("status") == "blocked" and not missing_tools:
        for item in verify_report.get("scopeResults", []):
            if isinstance(item, dict) and item.get("status") == "blocked":
                missing_tools.append({"name": item.get("scope"), "displayName": item.get("scope"), "status": "missing", "evidence": item.get("evidence")})
    if verify_report and verify_report.get("status") == "passed" and not blockers:
        status = "SUCCEEDED"
        next_actions = ["将 verify-report.json 作为后续 workflow 的宿主工具证据。"]
    elif blockers:
        status = "FAILED_BLOCKED"
        next_actions = ["先处理 blocked report 中的阻塞项，再重新运行对应子命令。"]
    elif plan_payload:
        status = "NEEDS_HUMAN_REVIEW"
        next_actions = [
            f"当前 agent 必须读取 {INSTALL_SESSION_REFERENCE} 和 {INSTALLATION_REFERENCE}；先按 `host-tool-plan-review.subagentPreReview` 调度子代理预审缺失工具安装计划和配置候选，材料可提交人工审查后，再逐项发起安装确认和执行，然后重新运行 verify 和 build-result。"
        ]
    else:
        status = "FAILED_BLOCKED"
        blockers.append(blocker("RELATED_ASSET_MISSING", "缺少 host-tool-plan.json", [rel(out_dir / "host-tool-plan.json", repo_root)]))
        next_actions = ["先运行 inspect，再运行 plan。"]

    plan_hash = plan_payload.get("planHash") if isinstance(plan_payload, dict) else None
    result = {
        "schemaVersion": "nucleus.host-tool-result.v1",
        "workflowRunId": args.workflow_run_id,
        "status": status,
        "planHash": plan_hash,
        "startedAt": now_iso(),
        "finishedAt": now_iso(),
        "evidenceRoot": rel(out_dir, repo_root),
        "reports": {name: rel(out_dir / name, repo_root) for name, report in reports.items() if report},
        "approvedScopes": reports.get("approval-gate.json", {}).get("approvedScopes", []) if isinstance(reports.get("approval-gate.json"), dict) else [],
        "missingTools": missing_tools,
        "guidanceReports": [rel(out_dir / str(item.get("_path")), repo_root) for item in guidance_reports if item.get("_path")],
        "referencePath": INSTALLATION_REFERENCE,
        "installSessionReferencePath": INSTALL_SESSION_REFERENCE,
        "changedFiles": [
            {"path": rel(out_dir / "result.json", repo_root), "changeType": "added", "assetKind": "host-tool-result", "requiresReview": True},
            {"path": rel(out_dir / "summary.md", repo_root), "changeType": "added", "assetKind": "host-tool-summary", "requiresReview": True},
        ],
        "blockers": blockers,
        "nextActions": next_actions,
        "summary": "缺失宿主工具时按 reference 引导安装；只有真实 verify 通过才表示宿主工具可用。" if status != "SUCCEEDED" else "宿主工具真实验证通过。",
    }
    write_json(out_dir / "result.json", result)
    write_text(out_dir / "summary.md", build_human_summary(args.workflow_run_id, result))
    emit(
        {
            "status": status,
            "resultPath": rel(out_dir / "result.json", repo_root),
            "summaryPath": rel(out_dir / "summary.md", repo_root),
            "displayMessage": "host-tool-setup result 已生成；缺失工具请按 reference 安装和验证。",
        }
    )
    return 1 if status == "FAILED_BLOCKED" else 0


def list_subcommands(_args: argparse.Namespace) -> int:
    emit(
        {
            "status": "OK",
            "skill": "host-tool-setup",
            "implemented": IMPLEMENTED_SUBCOMMANDS,
            "hostScopes": HOST_SCOPES,
            "writes": [".nucleus/runs/<workflowRunId>/host-tool-setup/**"],
        }
    )
    return 0


def write_blocked_report(repo_root: Path, workflow_run_id: str, report_name: str, err: HostSetupError) -> None:
    out_dir = host_dir(repo_root, workflow_run_id)
    write_json(
        out_dir / report_name,
        {
            "status": "blocked",
            "workflowRunId": workflow_run_id,
            "blockers": [blocker(err.code, str(err), err.evidence)],
        },
    )


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo-root", required=True)
    parser.add_argument("--workflow-run-id", required=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nucleus V2 Host Tool Setup runtime.")
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    item = subparsers.add_parser("list-subcommands")
    item.set_defaults(func=list_subcommands)

    for name, func in (
        ("inspect", inspect),
        ("plan", plan),
        ("verify", verify),
        ("build-result", build_result),
    ):
        item = subparsers.add_parser(name)
        add_common(item)
        item.set_defaults(func=func)

    item = subparsers.add_parser("approval")
    add_common(item)
    item.add_argument("--approval", required=True)
    item.set_defaults(func=approval, report_name="approval-gate.json")

    item = subparsers.add_parser("install")
    add_common(item)
    item.add_argument("--tool", choices=("gitnexus", "serena", "context7"), required=True)
    item.set_defaults(func=install)

    item = subparsers.add_parser("configure-mcp")
    add_common(item)
    item.add_argument("--host", choices=("codex", "claude"), required=True)
    item.add_argument("--tool", choices=("gitnexus", "serena", "context7"), required=True)
    item.set_defaults(func=configure_mcp)

    item = subparsers.add_parser("activate")
    add_common(item)
    item.add_argument("--tool", choices=("serena",), required=True)
    item.set_defaults(func=activate)

    item = subparsers.add_parser("index")
    add_common(item)
    item.add_argument("--tool", choices=("gitnexus",), required=True)
    item.set_defaults(func=index)

    item = subparsers.add_parser("rollback")
    add_common(item)
    item.add_argument("--scope", required=True)
    item.set_defaults(func=rollback, report_name=ROLLBACK_REPORT)

    return parser


def report_name_for_args(args: argparse.Namespace) -> str | None:
    if args.subcommand == "approval":
        return "approval-gate.json"
    if args.subcommand == "install":
        return str(SCOPE_TO_OPERATION.get(f"host-tool-install:{args.tool}", {}).get("reportPath", f"install-{args.tool}-report.json"))
    if args.subcommand == "configure-mcp":
        return str(SCOPE_TO_OPERATION.get(f"host-mcp-config:{args.host}:{args.tool}", {}).get("reportPath", "mcp-config-report.json"))
    if args.subcommand == "activate":
        return "activate-serena-report.json"
    if args.subcommand == "index":
        return "index-gitnexus-report.json"
    if args.subcommand == "verify":
        return "verify-report.json"
    if args.subcommand == "rollback":
        return ROLLBACK_REPORT
    return None


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except HostSetupError as err:
        if hasattr(args, "repo_root") and hasattr(args, "workflow_run_id"):
            try:
                repo_root = resolve_repo_root(args.repo_root)
                report_name = report_name_for_args(args)
                if report_name:
                    write_blocked_report(repo_root, args.workflow_run_id, report_name, err)
            except Exception:
                pass
        emit({"status": "BLOCKED", "code": err.code, "message": str(err), "evidence": err.evidence})
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
