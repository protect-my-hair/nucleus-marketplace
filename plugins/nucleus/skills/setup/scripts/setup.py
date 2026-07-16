#!/usr/bin/env python3
"""Unified setup orchestrator for Nucleus V2."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SKILL_DIR = Path(__file__).resolve().parents[1]
SKILLS_DIR = SKILL_DIR.parent
if str(SKILLS_DIR) not in sys.path:
    sys.path.insert(0, str(SKILLS_DIR))

from _shared.nucleus_runtime import run_id  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError  # noqa: E402

TARGET_CLI = SKILLS_DIR / "target-repo-setup" / "scripts" / "target_repo_setup.py"
HOST_CLI = SKILLS_DIR / "host-tool-setup" / "scripts" / "host_tool_setup.py"
SUMMARY_TEMPLATE = SKILL_DIR / "assets" / "setup-summary-template.md"
HOST_INSTALLATION_REFERENCE = "skills/host-tool-setup/references/tool-installation.md"
HOST_INSTALL_SESSION_REFERENCE = "host-tool-setup/references/host-tool-install-session.md"

IMPLEMENTED_SUBCOMMANDS = ["list-subcommands", "inspect", "plan", "approval", "apply", "verify", "build-result"]
TARGET_SCOPES = ["managed-block", "init-assets", "promote-feature", "promote-test"]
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
ALL_SCOPES = TARGET_SCOPES + HOST_SCOPES
DEFAULT_TARGET_SCOPES = ["managed-block", "init-assets"]
DEFAULT_HOST_SCOPES = HOST_SCOPES[:]
DEFAULT_AUTO_SCOPES = DEFAULT_TARGET_SCOPES + DEFAULT_HOST_SCOPES
STATUS_DISPLAY = {
    "passed": "通过",
    "blocked": "未通过",
    "available": "已找到",
    "unknown": "只发现配置线索",
    "missing": "未找到",
    "needs-review": "待预审确认",
    "NEEDS_HUMAN_REVIEW": "待预审确认",
    "FAILED_BLOCKED": "已阻塞",
    "SUCCEEDED": "已完成",
}


class SetupError(Exception):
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


def write_json(path: Path, payload: dict[str, Any]) -> None:
    ensure_parent(path)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_text(path: Path, text: str) -> None:
    ensure_parent(path)
    path.write_text(text, encoding="utf-8")


def validate_run_id(value: str) -> None:
    try:
        run_id.validate_formal_workflow_run_id(value)
    except RunnerError as error:
        raise SetupError(error.code, error.message, [value]) from error


def resolve_repo_root(value: str) -> Path:
    root = Path(value).expanduser()
    if not root.exists() or not root.is_dir():
        raise SetupError("QUALITY_GATE_FAILED", "repo root 必须是已存在目录", [value])
    if root.is_symlink():
        raise SetupError("COMMAND_POLICY_VIOLATION", "repo root symlink is not allowed", [value])
    return root.resolve()


def rel(path: Path, repo_root: Path) -> str:
    return path.relative_to(repo_root).as_posix()


def run_dir(repo_root: Path, workflow_run_id: str) -> Path:
    validate_run_id(workflow_run_id)
    ac = repo_root / ".nucleus"
    if ac.exists() and (not ac.is_dir() or ac.is_symlink()):
        raise SetupError("COMMAND_POLICY_VIOLATION", ".ac 如果存在，必须是普通目录", [".nucleus"])
    path = repo_root / ".nucleus" / "runs" / workflow_run_id / "setup-entry"
    path.mkdir(parents=True, exist_ok=True)
    return path


def blocker(code: str, message: str, evidence: list[str] | None = None) -> dict[str, Any]:
    return {
        "code": code,
        "severity": "critical",
        "message": message,
        "impact": "Nucleus 统一 setup 无法安全继续。",
        "evidence": evidence or [],
        "recovery": "先处理阻塞项，再重新运行明确的 setup 子命令。",
        "ownerRole": "developer",
    }


def parse_stdout_json(text: str) -> dict[str, Any]:
    for line in reversed([item for item in text.splitlines() if item.strip()]):
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            return payload
    return {}


def run_child(script: Path, subcommand: str, repo_root: Path, workflow_run_id: str, extra: list[str] | None = None) -> subprocess.CompletedProcess[str]:
    if not script.is_file():
        raise SetupError("RELATED_ASSET_MISSING", "内部 setup runtime 缺失", [str(script)])
    env = os.environ.copy()
    if script == TARGET_CLI and not env.get("PATH"):
        env["PATH"] = os.defpath
    return subprocess.run(
        [
            sys.executable,
            str(script),
            subcommand,
            "--repo-root",
            str(repo_root),
            "--workflow-run-id",
            workflow_run_id,
            *(extra or []),
        ],
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def run_target_preflight(repo_root: Path) -> tuple[int, dict[str, Any], dict[str, Any]]:
    if not TARGET_CLI.is_file():
        raise SetupError("RELATED_ASSET_MISSING", "target-repo-setup runtime 缺失", [str(TARGET_CLI)])
    with tempfile.NamedTemporaryFile(prefix="Nucleus-target-preflight-", suffix=".json", delete=False) as tmp:
        output = Path(tmp.name)
    env = os.environ.copy()
    if not env.get("PATH"):
        env["PATH"] = os.defpath
    proc = subprocess.run(
        [sys.executable, str(TARGET_CLI), "run-preflight", "--repo-root", str(repo_root), "--output", str(output)],
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    try:
        payload = read_json(output) if output.is_file() and output.stat().st_size > 0 else {}
    except json.JSONDecodeError:
        payload = {}
    try:
        output.unlink()
    except OSError:
        pass
    return proc.returncode, payload if isinstance(payload, dict) else {}, parse_stdout_json(proc.stdout)


def child_json_or_blocker(proc: subprocess.CompletedProcess[str], code: str, message: str) -> dict[str, Any]:
    payload = parse_stdout_json(proc.stdout)
    if proc.returncode != 0 and not payload:
        return {"status": "BLOCKED", "code": code, "message": message, "stderr": proc.stderr.strip()}
    return payload


def compute_plan_hash(plan: dict[str, Any]) -> str:
    payload = {key: value for key, value in plan.items() if key != "planHash"}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def load_plan(repo_root: Path, workflow_run_id: str) -> dict[str, Any]:
    path = run_dir(repo_root, workflow_run_id) / "setup-plan.json"
    if not path.is_file():
        raise SetupError("RELATED_ASSET_MISSING", "缺少统一 setup-plan.json", [rel(path, repo_root)])
    data = read_json(path)
    if not isinstance(data, dict):
        raise SetupError("SCHEMA_VALIDATION_FAILED", "统一 setup-plan.json 必须是对象", [rel(path, repo_root)])
    expected = compute_plan_hash(data)
    if data.get("planHash") != expected:
        raise SetupError("SCHEMA_VALIDATION_FAILED", "统一 setup-plan.json planHash 不匹配", [str(data.get("planHash")), expected])
    return data


def load_approval_gate(repo_root: Path, workflow_run_id: str) -> dict[str, Any]:
    path = run_dir(repo_root, workflow_run_id) / "approval-gate.json"
    if not path.is_file():
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "缺少统一 approval-gate.json", [rel(path, repo_root)])
    data = read_json(path)
    if not isinstance(data, dict) or data.get("status") != "passed":
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "统一 approval-gate.json 未通过", [rel(path, repo_root)])
    return data


def validate_approval_fact(fact: dict[str, Any], workflow_run_id: str, plan: dict[str, Any]) -> list[str]:
    required = ["id", "factType", "approver", "role", "approvedAt", "reason", "source", "planHash"]
    missing = [key for key in required if not isinstance(fact.get(key), str) or not fact.get(key)]
    if missing:
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实缺少必填字段", missing)
    if fact.get("factType") != "human-approval":
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实 factType 必须是 human-approval", [str(fact.get("factType"))])
    if fact.get("workflowRunId") not in (None, workflow_run_id):
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实 workflowRunId 不匹配", [str(fact.get("workflowRunId")), workflow_run_id])
    if fact.get("planHash") != plan.get("planHash"):
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实 planHash 与统一计划不匹配", [str(fact.get("planHash")), str(plan.get("planHash"))])
    scopes = fact.get("approvedScopes")
    if not isinstance(scopes, list) or not scopes or not all(isinstance(item, str) for item in scopes):
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实必须包含 approvedScopes", [])
    unknown = sorted(set(scopes) - set(ALL_SCOPES))
    if unknown:
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实包含未知 setup scope", unknown)
    return list(scopes)


def target_result_path(repo_root: Path, workflow_run_id: str) -> Path:
    return repo_root / ".nucleus" / "runs" / workflow_run_id / "result.json"


def host_result_path(repo_root: Path, workflow_run_id: str) -> Path:
    return repo_root / ".nucleus" / "runs" / workflow_run_id / "host-tool-setup" / "result.json"


def read_status(path: Path) -> str:
    if not path.is_file():
        return "UNKNOWN"
    data = read_json(path)
    return str(data.get("status", "UNKNOWN")) if isinstance(data, dict) else "UNKNOWN"


def inspect(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = run_dir(repo_root, args.workflow_run_id)
    target_code, target_preflight, target_stdout = run_target_preflight(repo_root)
    write_json(out_dir / "target-repo-preflight.json", target_preflight)

    host_proc = run_child(HOST_CLI, "inspect", repo_root, args.workflow_run_id)
    host_payload = child_json_or_blocker(host_proc, "HOST_INSPECT_FAILED", "宿主工具只读检查失败")
    host_report_path = repo_root / ".nucleus" / "runs" / args.workflow_run_id / "host-tool-setup" / "inspect-report.json"
    host_status = read_json(host_report_path).get("status") if host_report_path.is_file() else "blocked"
    blockers: list[dict[str, Any]] = []
    if target_code != 0 or target_preflight.get("status") == "blocked":
        blockers.extend(item for item in target_preflight.get("blockers", []) if isinstance(item, dict))
        if not blockers:
            blockers.append(blocker("QUALITY_GATE_FAILED", "目标仓库只读检查已阻塞", [str(target_stdout)]))
    if host_proc.returncode != 0:
        blockers.append(blocker(str(host_payload.get("code", "HOST_INSPECT_FAILED")), str(host_payload.get("message", "宿主工具检查失败"))))
    report = {
        "status": "blocked" if blockers else "passed",
        "workflowRunId": args.workflow_run_id,
        "createdAt": now_iso(),
        "targetRepo": {
            "preflightStatus": target_preflight.get("status", "unknown"),
            "preflightReportPath": rel(out_dir / "target-repo-preflight.json", repo_root),
        },
        "hostTools": {
            "inspectStatus": host_status,
            "inspectReportPath": f".nucleus/runs/{args.workflow_run_id}/host-tool-setup/inspect-report.json",
        },
        "blockers": blockers,
        "summary": "已同时执行目标仓库只读检查和宿主工具只读检查。",
    }
    write_json(out_dir / "inspect-report.json", report)
    emit({"status": "OK" if not blockers else "BLOCKED", "reportPath": rel(out_dir / "inspect-report.json", repo_root), "displayMessage": "统一 setup inspect 已完成。"})
    return 0 if not blockers else 1


def require_inspect_passed(repo_root: Path, workflow_run_id: str) -> dict[str, Any]:
    path = run_dir(repo_root, workflow_run_id) / "inspect-report.json"
    if not path.is_file():
        raise SetupError("RELATED_ASSET_MISSING", "缺少统一 inspect-report.json", [rel(path, repo_root)])
    data = read_json(path)
    if not isinstance(data, dict) or data.get("status") != "passed":
        raise SetupError("QUALITY_GATE_FAILED", "统一 inspect 未通过", [rel(path, repo_root)])
    return data


def run_required_child(script: Path, subcommand: str, repo_root: Path, workflow_run_id: str, extra: list[str] | None = None) -> dict[str, Any]:
    proc = run_child(script, subcommand, repo_root, workflow_run_id, extra)
    payload = child_json_or_blocker(proc, "INTERNAL_RUNTIME_FAILED", f"{subcommand} 执行失败")
    if proc.returncode != 0:
        raise SetupError(str(payload.get("code", "INTERNAL_RUNTIME_FAILED")), str(payload.get("message", f"{subcommand} 执行失败")), [proc.stderr.strip()])
    return payload


def display_status(value: Any) -> str:
    return STATUS_DISPLAY.get(str(value), str(value or "未知"))


def build_project_review(preflight: dict[str, Any]) -> dict[str, Any]:
    checks = preflight.get("checks", [])
    check_map = {item.get("name"): item for item in checks if isinstance(item, dict)}
    return {
        "status": preflight.get("status", "unknown"),
        "repoRoot": preflight.get("repoRoot"),
        "gitTopLevel": preflight.get("gitTopLevel"),
        "repoRootCheck": check_map.get("repo-root", {}).get("status"),
        "gitWorktreeCheck": check_map.get("git-worktree", {}).get("status"),
        "boundaryCheck": check_map.get("target-repo-boundary", {}).get("status"),
        "legacyRiskCount": len([item for item in checks if isinstance(item, dict) and item.get("status") == "blocked" and item.get("name") in {"legacy-path", "Nucleus-plugin-repo"}]),
    }


def build_tool_review(host_inspect: dict[str, Any]) -> list[dict[str, Any]]:
    tools = host_inspect.get("tools", [])
    result: list[dict[str, Any]] = []
    for item in tools if isinstance(tools, list) else []:
        if not isinstance(item, dict):
            continue
        evidence = item.get("evidence") if isinstance(item.get("evidence"), dict) else {}
        result.append(
            {
                "name": item.get("name"),
                "displayName": item.get("displayName") or item.get("name"),
                "status": item.get("status", "unknown"),
                "evidenceKind": evidence.get("kind"),
                "evidenceValue": evidence.get("value"),
            }
        )
    return result


def build_default_actions() -> list[dict[str, Any]]:
    return [
        {
            "id": "managed-block",
            "action": "写入 AGENTS.md 受控规则区块",
            "scope": "managed-block",
            "mode": "default",
            "stopWhen": "AGENTS.md 已有冲突区块、工作区写入不安全或目标路径越界时停下来确认。",
        },
        {
            "id": "init-assets",
            "action": "初始化 .ac 工作目录",
            "scope": "init-assets",
            "mode": "default",
            "stopWhen": ".ac 不是普通目录、存在符号链接风险或目标仓库边界异常时停下来确认。",
        },
        {
            "id": "host-tools",
            "action": "进入 GitNexus、Serena、Context7 的宿主工具安装和验证引导",
            "scopes": DEFAULT_HOST_SCOPES,
            "mode": "default",
            "stopWhen": "需要写用户级 Codex、Claude Code、MCP 配置，或当前插件还没有真实安装能力时停下来说明。",
        },
    ]


def render_default_action_lines(actions: list[dict[str, Any]]) -> list[str]:
    lines: list[str] = []
    for item in actions:
        if not isinstance(item, dict):
            continue
        lines.append(f"- {item.get('action')}")
        stop_when = item.get("stopWhen")
        if isinstance(stop_when, str) and stop_when:
            lines.append(f"  - 遇到这种情况会停下来：{stop_when}")
    return lines


def render_project_review_lines(project: dict[str, Any]) -> list[str]:
    lines = [
        f"- 项目目录：`{project.get('repoRoot') or '未知'}`",
        f"- Git 仓库边界：`{project.get('gitTopLevel') or '未识别'}`",
        f"- 目录存在检查：{display_status(project.get('repoRootCheck'))}",
        f"- Git 工作区检查：{display_status(project.get('gitWorktreeCheck'))}",
        f"- 目标目录边界检查：{display_status(project.get('boundaryCheck'))}",
    ]
    if project.get("legacyRiskCount"):
        lines.append("- 发现旧版风险路径或不适合初始化的目录，需要先处理。")
    else:
        lines.append("- 未发现需要写入旧版路径的计划。")
    return lines


def render_tool_review_lines(tools: list[dict[str, Any]]) -> list[str]:
    if not tools:
        return ["- 暂无宿主工具检查结果。"]
    lines: list[str] = []
    for item in tools:
        evidence = str(item.get("evidenceValue") or "")
        suffix = f"；线索：`{evidence}`" if evidence and "found no match" not in evidence else ""
        lines.append(f"- {item.get('displayName')}: {display_status(item.get('status'))}{suffix}")
    return lines


def render_plan_summary(workflow_run_id: str, plan: dict[str, Any]) -> str:
    actions = plan.get("reviewSummary", {}).get("defaultActions", build_default_actions())
    return "\n".join(
        [
            "# Setup Plan",
            "",
            "我已经完成 setup 前置检查。你已经主动执行 setup，接下来会直接做默认初始化；只有遇到冲突、越界或宿主工具写配置风险时才停下来确认。",
            "",
            "## 项目目录检查",
            "",
            *render_project_review_lines(plan.get("reviewSummary", {}).get("projectDirectory", {})),
            "",
            "## 宿主工具检查",
            "",
            *render_tool_review_lines(plan.get("reviewSummary", {}).get("hostTools", [])),
            "",
            "## 默认继续执行",
            "",
            *render_default_action_lines(actions if isinstance(actions, list) else build_default_actions()),
            "",
            "## 当前不会自动做的事",
            "",
            "- 不会创建正式特性文档或测试文件；这些需要先确认目标仓库的归属目录。",
            "- 不会擅自修改 Codex、Claude Code、MCP 的用户级配置。",
            "- 宿主工具安装、配置、激活和索引如果当前版本还不能真实执行，会写清楚阻塞原因，不会说成已经安装成功。",
            "",
            "## 什么时候需要你回复",
            "",
            "- 只有出现冲突、路径风险、用户级配置写入风险，或需要你提供已有工具路径时，才需要你补充说明。",
            "",
            "## 详细记录",
            "",
            f"- workflowRunId: `{workflow_run_id}`",
            f"- 计划校验码：`{plan['planHash']}`",
            "- 完整计划：`setup-plan.json`",
            "",
        ]
    )


def plan(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = run_dir(repo_root, args.workflow_run_id)
    require_inspect_passed(repo_root, args.workflow_run_id)
    preflight_path = out_dir / "target-repo-preflight.json"
    run_required_child(TARGET_CLI, "normalize-preflight", repo_root, args.workflow_run_id, ["--preflight-report", str(preflight_path)])
    for subcommand in ("build-plan", "check-boundary", "build-candidates", "build-result"):
        run_required_child(TARGET_CLI, subcommand, repo_root, args.workflow_run_id)
    run_required_child(HOST_CLI, "plan", repo_root, args.workflow_run_id)
    run_required_child(HOST_CLI, "build-result", repo_root, args.workflow_run_id)

    target_preflight = read_json(preflight_path)
    target_setup_plan = read_json(repo_root / ".nucleus" / "runs" / args.workflow_run_id / "setup" / "setup-plan.json")
    host_inspect = read_json(repo_root / ".nucleus" / "runs" / args.workflow_run_id / "host-tool-setup" / "inspect-report.json")
    host_plan = read_json(repo_root / ".nucleus" / "runs" / args.workflow_run_id / "host-tool-setup" / "host-tool-plan.json")
    unified = {
        "status": "ready-to-apply",
        "workflowRunId": args.workflow_run_id,
        "createdAt": now_iso(),
        "approvalRequired": False,
        "confirmationMode": "setup-invocation-default",
        "targetRepo": {
            "status": read_status(target_result_path(repo_root, args.workflow_run_id)),
            "planPath": f".nucleus/runs/{args.workflow_run_id}/setup/setup-plan.json",
            "resultPath": f".nucleus/runs/{args.workflow_run_id}/result.json",
            "approvedScopes": TARGET_SCOPES,
            "acceptedScopes": target_setup_plan.get("humanApproval", {}).get("acceptedScopes", []),
        },
        "hostTools": {
            "status": read_status(host_result_path(repo_root, args.workflow_run_id)),
            "planPath": f".nucleus/runs/{args.workflow_run_id}/host-tool-setup/host-tool-plan.json",
            "resultPath": f".nucleus/runs/{args.workflow_run_id}/host-tool-setup/result.json",
            "planHash": host_plan.get("planHash"),
            "approvedScopes": HOST_SCOPES,
        },
        "approvedScopes": ALL_SCOPES,
        "defaultApprovedScopes": DEFAULT_AUTO_SCOPES,
        "reviewSummary": {
            "projectDirectory": build_project_review(target_preflight if isinstance(target_preflight, dict) else {}),
            "hostTools": build_tool_review(host_inspect if isinstance(host_inspect, dict) else {}),
            "defaultActions": build_default_actions(),
        },
        "summary": "统一计划已生成；setup 入口默认继续执行安全初始化，计划已生成不代表安装成功，工具可用必须由 verify 证明。",
    }
    unified["planHash"] = compute_plan_hash(unified)
    write_json(out_dir / "setup-plan.json", unified)
    write_text(out_dir / "setup-plan.md", render_plan_summary(args.workflow_run_id, unified))
    emit({"status": "READY_TO_APPLY", "planPath": rel(out_dir / "setup-plan.json", repo_root), "planHash": unified["planHash"], "displayMessage": "setup 检查已完成；将直接执行默认初始化，遇到冲突再停下来确认。"})
    return 0


def make_default_approval_fact(workflow_run_id: str, setup_plan: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": f"{workflow_run_id}:setup-default-confirmation",
        "factType": "human-approval",
        "workflowRunId": workflow_run_id,
        "approver": "setup-user",
        "role": "developer",
        "approvedAt": now_iso(),
        "reason": "用户已主动执行 setup，默认写入仓库初始化资产并进入宿主工具安装验证引导；遇到冲突、越界、用户级配置风险或安装动作需要用户确认时暂停确认。",
        "source": "Nucleus-setup-invocation",
        "planHash": str(setup_plan.get("planHash")),
        "approvedScopes": DEFAULT_AUTO_SCOPES,
    }


def make_target_approval(workflow_run_id: str, fact: dict[str, Any], scopes: list[str]) -> dict[str, Any]:
    return {
        "id": f"{fact['id']}:target",
        "factType": "human-approval",
        "workflowRunId": workflow_run_id,
        "approvedPlanPath": f".nucleus/runs/{workflow_run_id}/setup/setup-plan.json",
        "approver": fact["approver"],
        "role": fact["role"],
        "approvedAt": fact["approvedAt"],
        "reason": fact["reason"],
        "evidencePath": f".nucleus/runs/{workflow_run_id}/setup-entry/approval-gate.json",
        "source": fact["source"],
        "approvedScopes": scopes,
        "allowOverwrite": bool(fact.get("allowOverwrite") is True),
    }


def make_host_approval(workflow_run_id: str, fact: dict[str, Any], scopes: list[str], host_plan_hash: str) -> dict[str, Any]:
    return {
        "id": f"{fact['id']}:host",
        "factType": "human-approval",
        "workflowRunId": workflow_run_id,
        "approver": fact["approver"],
        "role": fact["role"],
        "approvedAt": fact["approvedAt"],
        "reason": fact["reason"],
        "source": fact["source"],
        "planHash": host_plan_hash,
        "approvedScopes": scopes,
    }


def approval(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = run_dir(repo_root, args.workflow_run_id)
    setup_plan = load_plan(repo_root, args.workflow_run_id)
    fact = make_default_approval_fact(args.workflow_run_id, setup_plan) if args.auto_defaults else read_json(Path(args.approval))
    if not isinstance(fact, dict):
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实必须是对象", [str(args.approval)])
    scopes = validate_approval_fact(fact, args.workflow_run_id, setup_plan)
    target_scopes = [scope for scope in scopes if scope in TARGET_SCOPES]
    host_scopes = [scope for scope in scopes if scope in HOST_SCOPES]
    report = {
        "status": "passed",
        "workflowRunId": args.workflow_run_id,
        "approvalFact": fact,
        "planHash": setup_plan["planHash"],
        "approvedScopes": scopes,
        "targetScopes": target_scopes,
        "hostScopes": host_scopes,
        "summary": "统一确认事实已接受；执行和验证仍需分别产生证据。",
    }
    write_json(out_dir / "approval-gate.json", report)

    if target_scopes:
        target_path = out_dir / "target-approval.json"
        write_json(target_path, make_target_approval(args.workflow_run_id, fact, target_scopes))
        run_required_child(TARGET_CLI, "resolve-approval", repo_root, args.workflow_run_id, ["--approval", str(target_path)])
    if host_scopes:
        host_path = out_dir / "host-approval.json"
        host_plan_hash = str(setup_plan.get("hostTools", {}).get("planHash"))
        write_json(host_path, make_host_approval(args.workflow_run_id, fact, host_scopes, host_plan_hash))
        run_required_child(HOST_CLI, "approval", repo_root, args.workflow_run_id, ["--approval", str(host_path)])
    emit({"status": "OK", "reportPath": rel(out_dir / "approval-gate.json", repo_root), "displayMessage": "统一确认事实已接受；setup 默认继续不代表工具可用。"})
    return 0


def run_optional_child(script: Path, subcommand: str, repo_root: Path, workflow_run_id: str, extra: list[str] | None = None) -> tuple[int, dict[str, Any]]:
    proc = run_child(script, subcommand, repo_root, workflow_run_id, extra)
    return proc.returncode, child_json_or_blocker(proc, "INTERNAL_RUNTIME_FAILED", f"{subcommand} 执行失败")


def apply_target_scopes(repo_root: Path, workflow_run_id: str, scopes: list[str]) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    blockers: list[dict[str, Any]] = []
    executed: list[dict[str, Any]] = []
    for scope in scopes:
        if scope == "managed-block":
            code, payload = run_optional_child(TARGET_CLI, "write-managed-block", repo_root, workflow_run_id)
            executed.append({"scope": scope, "status": "passed" if code == 0 else "blocked", "payload": payload})
            if code != 0:
                blockers.append(blocker(str(payload.get("code", "TARGET_SCOPE_FAILED")), str(payload.get("message", "managed-block failed"))))
        elif scope == "init-assets":
            code, payload = run_optional_child(TARGET_CLI, "init-assets", repo_root, workflow_run_id)
            executed.append({"scope": scope, "status": "passed" if code == 0 else "blocked", "payload": payload})
            if code != 0:
                blockers.append(blocker(str(payload.get("code", "TARGET_SCOPE_FAILED")), str(payload.get("message", "init-assets failed"))))
        elif scope in {"promote-feature", "promote-test"}:
            blockers.append(
                blocker(
                    "TARGET_PROMOTION_REQUIRES_REVIEWED_TARGET_PATH",
                    f"{scope} 需要先确认 candidate targetPath；统一 setup 不替目标仓库选择正式路径。",
                    [scope],
                )
            )
            executed.append({"scope": scope, "status": "blocked", "reason": "reviewed targetPath required"})
    if blockers:
        return "blocked", executed, blockers
    return "applied" if executed else "skipped", executed, []


def host_command_for_scope(scope: str) -> tuple[str, list[str]] | None:
    mapping = {
        "host-tool-install:gitnexus": ("install", ["--tool", "gitnexus"]),
        "host-tool-install:serena": ("install", ["--tool", "serena"]),
        "host-tool-install:context7": ("install", ["--tool", "context7"]),
        "host-mcp-config:codex:gitnexus": ("configure-mcp", ["--host", "codex", "--tool", "gitnexus"]),
        "host-mcp-config:claude:gitnexus": ("configure-mcp", ["--host", "claude", "--tool", "gitnexus"]),
        "host-mcp-config:codex:serena": ("configure-mcp", ["--host", "codex", "--tool", "serena"]),
        "host-mcp-config:claude:serena": ("configure-mcp", ["--host", "claude", "--tool", "serena"]),
        "host-mcp-config:codex:context7": ("configure-mcp", ["--host", "codex", "--tool", "context7"]),
        "host-mcp-config:claude:context7": ("configure-mcp", ["--host", "claude", "--tool", "context7"]),
        "host-tool-activate:serena": ("activate", ["--tool", "serena"]),
        "host-tool-index:gitnexus": ("index", ["--tool", "gitnexus"]),
        "host-tool-verify": ("verify", []),
    }
    return mapping.get(scope)


def apply_host_scopes(repo_root: Path, workflow_run_id: str, scopes: list[str]) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    blockers: list[dict[str, Any]] = []
    executed: list[dict[str, Any]] = []
    needs_action = False
    for scope in scopes:
        command = host_command_for_scope(scope)
        if not command:
            continue
        subcommand, extra = command
        code, payload = run_optional_child(HOST_CLI, subcommand, repo_root, workflow_run_id, extra)
        payload_status = str(payload.get("status", ""))
        if payload_status == "NEEDS_ACTION" or (code != 0 and subcommand == "verify"):
            item_status = "needs-action"
            needs_action = True
        else:
            item_status = "passed" if code == 0 else "blocked"
        executed.append({"scope": scope, "status": item_status, "payload": payload})
        if code != 0:
            if subcommand == "verify":
                continue
            blockers.append(blocker(str(payload.get("code", "HOST_GUIDANCE_FAILED")), str(payload.get("message", f"{scope} guidance failed")), [scope]))
    if blockers:
        return "blocked", executed, blockers
    if needs_action:
        return "needs-action", executed, []
    return "applied" if executed else "skipped", executed, []


def apply(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = run_dir(repo_root, args.workflow_run_id)
    gate = load_approval_gate(repo_root, args.workflow_run_id)
    target_status, target_executed, target_blockers = apply_target_scopes(repo_root, args.workflow_run_id, gate.get("targetScopes", []))
    host_status, host_executed, host_blockers = apply_host_scopes(repo_root, args.workflow_run_id, gate.get("hostScopes", []))
    blockers = target_blockers + host_blockers
    report = {
        "status": "blocked" if blockers else "passed",
        "workflowRunId": args.workflow_run_id,
        "targetRepo": {"status": target_status, "executedScopes": target_executed},
        "hostTools": {"status": host_status, "executedScopes": host_executed},
        "blockers": blockers,
        "summary": "已按默认范围初始化目标仓库，并为缺失宿主工具生成安装引导；工具可用仍需 verify 证明。",
    }
    write_json(out_dir / "apply-report.json", report)
    run_optional_child(TARGET_CLI, "build-result", repo_root, args.workflow_run_id)
    run_optional_child(HOST_CLI, "build-result", repo_root, args.workflow_run_id)
    emit({"status": "BLOCKED" if blockers else "OK", "reportPath": rel(out_dir / "apply-report.json", repo_root), "displayMessage": "统一 setup apply 已执行；缺失宿主工具请按 reference 安装并重新验证。"})
    return 1 if blockers else 0


def verify(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = run_dir(repo_root, args.workflow_run_id)
    target_code, _target_payload = run_optional_child(TARGET_CLI, "build-result", repo_root, args.workflow_run_id)
    host_verify_code, _host_verify_payload = run_optional_child(HOST_CLI, "verify", repo_root, args.workflow_run_id)
    run_optional_child(HOST_CLI, "build-result", repo_root, args.workflow_run_id)
    target_status = read_status(target_result_path(repo_root, args.workflow_run_id))
    host_status = read_status(host_result_path(repo_root, args.workflow_run_id))
    blockers: list[dict[str, Any]] = []
    if target_code != 0:
        blockers.append(blocker("TARGET_REPO_VERIFY_FAILED", "目标仓库初始化结果被阻塞。", [f".nucleus/runs/{args.workflow_run_id}/result.json"]))
    if host_status == "FAILED_BLOCKED":
        blockers.append(blocker("HOST_TOOL_VERIFY_FAILED", "宿主工具缺少真实可用证据；host 工具真实可用只能由 verify 证据证明。", [f".nucleus/runs/{args.workflow_run_id}/host-tool-setup/verify-report.json"]))
    report = {
        "status": "blocked" if blockers else "passed",
        "workflowRunId": args.workflow_run_id,
        "targetRepo": {"status": target_status, "resultPath": f".nucleus/runs/{args.workflow_run_id}/result.json"},
        "hostTools": {"status": host_status, "resultPath": f".nucleus/runs/{args.workflow_run_id}/host-tool-setup/result.json"},
        "blockers": blockers,
        "summary": "已统一验证目标仓库初始化状态；宿主工具缺失时进入安装引导，不作为 setup 失败。",
    }
    write_json(out_dir / "verify-report.json", report)
    emit({"status": "BLOCKED" if blockers else "OK", "reportPath": rel(out_dir / "verify-report.json", repo_root)})
    return 1 if blockers else 0


def collect_report(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    data = read_json(path)
    return data if isinstance(data, dict) else None


def status_from_reports(repo_root: Path, workflow_run_id: str) -> tuple[str, str, str, list[dict[str, Any]], list[str]]:
    target_status = read_status(target_result_path(repo_root, workflow_run_id))
    host_status = read_status(host_result_path(repo_root, workflow_run_id))
    blockers: list[dict[str, Any]] = []
    out_dir = run_dir(repo_root, workflow_run_id)
    for name in ("inspect-report.json", "approval-gate.json", "apply-report.json", "verify-report.json"):
        report = collect_report(out_dir / name)
        if not report:
            continue
        if report.get("status") == "blocked" and isinstance(report.get("blockers"), list):
            blockers.extend(item for item in report["blockers"] if isinstance(item, dict))
    if blockers or target_status == "FAILED_BLOCKED" or host_status == "FAILED_BLOCKED":
        status = "FAILED_BLOCKED"
        next_actions = ["先处理下面列出的阻塞原因；如果需要继续，我会在你确认后代为恢复执行。"]
    elif target_status == "SUCCEEDED" and host_status == "SUCCEEDED":
        status = "SUCCEEDED"
        next_actions = ["setup 已经有通过证据，可以继续后续开发工作。"]
    elif target_status == "SUCCEEDED" and host_status == "NEEDS_HUMAN_REVIEW":
        status = "NEEDS_HUMAN_REVIEW"
        next_actions = [
            f"目标仓库初始化已完成；当前 agent 必须读取 {HOST_INSTALL_SESSION_REFERENCE} 和 {HOST_INSTALLATION_REFERENCE}，先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再继续宿主工具安装确认和执行，然后重新运行 verify 和 build-result。"
        ]
    else:
        status = "NEEDS_HUMAN_REVIEW"
        next_actions = ["继续执行默认 setup：写入仓库初始化资产，并进入宿主工具安装验证引导；遇到冲突再停下来确认。"]
    return status, target_status, host_status, blockers, next_actions


def render_summary(workflow_run_id: str, result: dict[str, Any], plan_payload: dict[str, Any] | None, approval_payload: dict[str, Any] | None) -> str:
    status = result["status"]
    if status == "SUCCEEDED":
        conclusion = "- setup 已完成，可以继续后续开发工作。"
    elif status == "FAILED_BLOCKED":
        conclusion = "- setup 暂时停住了；需要先处理下面列出的阻塞原因。"
    else:
        conclusion = "- 我已经完成检查；setup 会直接继续默认初始化，只有遇到冲突或写配置风险才需要你补充说明。"
    review_summary = plan_payload.get("reviewSummary", {}) if isinstance(plan_payload, dict) else {}
    project_review = review_summary.get("projectDirectory", {}) if isinstance(review_summary, dict) else {}
    tool_review = review_summary.get("hostTools", []) if isinstance(review_summary, dict) else []
    default_actions = review_summary.get("defaultActions", build_default_actions()) if isinstance(review_summary, dict) else build_default_actions()
    target_summary = [
        "- 已检查目标仓库是否适合初始化 Nucleus 工作区。",
        *render_project_review_lines(project_review if isinstance(project_review, dict) else {}),
        "- AGENTS.md 受控规则区块和 .ac 工作目录会作为 setup 默认初始化动作执行；如发生冲突会停下来说明。",
        "- 不会正式写入 docs/features/** 或 tests/**；这些需要先确认目标仓库的归属目录。",
        f"- 详细证据：`.nucleus/runs/{workflow_run_id}/result.json`。",
    ]
    host_summary = [
        "- 已检查 GitNexus、Serena、Context7 等宿主工具线索。",
        *render_tool_review_lines(tool_review if isinstance(tool_review, list) else []),
        "- 会进入宿主工具安装和验证引导；当前版本不会擅自写 Codex、Claude Code 或 MCP 的用户级配置。",
        f"- 安装依据：`{HOST_INSTALLATION_REFERENCE}`；AI 应按该 reference 引导用户安装、配置和验证。",
        f"- 安装会话：`{HOST_INSTALL_SESSION_REFERENCE}`；当前 agent 不得结束本轮 setup 回复，必须先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再继续安装确认和执行，用户确认后执行真实安装 / 配置 / 初始化 / 索引，并重新运行 verify。",
        f"- 详细证据：`.nucleus/runs/{workflow_run_id}/host-tool-setup/result.json`。",
    ]
    not_done = [
        "- 没有写 `docs/requirement/**`。",
        "- 没有写 `.autocode/**`、`.claude/notepads/**` 或 `docs/bugfix/**`。",
        "- 没有写用户级 Codex、Claude Code 或 MCP 配置。",
        "- GitNexus、Serena、Context7 如果还没有真实安装或验证证据，会进入安装引导，不会说成可用。",
        "- 仓库初始化成功，也不代表宿主工具已经可用；工具可用性需要单独验证。",
        "- 只有用户明确拒绝安装 / 配置，或出现外部权限阻塞，当前 agent 才能停止安装会话并说明原因。",
    ]
    approvals = [
        "setup 由用户主动触发后，会默认继续执行下面的初始化动作；不再逐项询问是或否。",
        "",
        *render_default_action_lines(default_actions if isinstance(default_actions, list) else build_default_actions()),
    ]
    next_actions = [f"- {item}" for item in result.get("nextActions", [])]
    if plan_payload and status == "NEEDS_HUMAN_REVIEW" and not next_actions:
        next_actions.append("- 继续执行默认 setup；不需要再回复是或否。")
    elif approval_payload:
        next_actions.append("- 我会继续验证实际写入和宿主工具状态，并回报结果。")
    evidence = [
        f"- 统一摘要：`.nucleus/runs/{workflow_run_id}/setup-entry/summary.md`",
        f"- 统一详细记录：`.nucleus/runs/{workflow_run_id}/setup-entry/result.json`",
        f"- 统一计划：`.nucleus/runs/{workflow_run_id}/setup-entry/setup-plan.json`",
        f"- 目标仓库结果：`.nucleus/runs/{workflow_run_id}/result.json`",
        f"- 宿主工具结果：`.nucleus/runs/{workflow_run_id}/host-tool-setup/result.json`",
    ]
    template = SUMMARY_TEMPLATE.read_text(encoding="utf-8") if SUMMARY_TEMPLATE.is_file() else "# Setup 运行摘要\n"
    return (
        template.replace("<workflowRunId>", workflow_run_id)
        .replace("<conclusion>", conclusion)
        .replace("<targetRepoSummary>", "\n".join(target_summary))
        .replace("<hostToolsSummary>", "\n".join(host_summary))
        .replace("<notDone>", "\n".join(not_done))
        .replace("<approvalScopes>", "\n".join(approvals))
        .replace("<nextActions>", "\n".join(next_actions or ["- 读取 result.json 决定恢复步骤。"]))
        .replace("<evidencePaths>", "\n".join(evidence))
    )


def build_result(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    out_dir = run_dir(repo_root, args.workflow_run_id)
    run_optional_child(TARGET_CLI, "build-result", repo_root, args.workflow_run_id)
    run_optional_child(HOST_CLI, "build-result", repo_root, args.workflow_run_id)
    status, target_status, host_status, blockers, next_actions = status_from_reports(repo_root, args.workflow_run_id)
    plan_payload = collect_report(out_dir / "setup-plan.json")
    approval_payload = collect_report(out_dir / "approval-gate.json")
    result = {
        "schemaVersion": "nucleus.setup-result.v1",
        "workflowRunId": args.workflow_run_id,
        "status": status,
        "startedAt": now_iso(),
        "finishedAt": now_iso(),
        "targetRepo": {"status": target_status, "resultPath": f".nucleus/runs/{args.workflow_run_id}/result.json"},
        "hostTools": {"status": host_status, "resultPath": f".nucleus/runs/{args.workflow_run_id}/host-tool-setup/result.json"},
        "planHash": plan_payload.get("planHash") if isinstance(plan_payload, dict) else None,
        "approvedScopes": approval_payload.get("approvedScopes", []) if isinstance(approval_payload, dict) else [],
        "changedFiles": [
            {"path": rel(out_dir / "result.json", repo_root), "changeType": "added", "assetKind": "setup-result", "requiresReview": True},
            {"path": rel(out_dir / "summary.md", repo_root), "changeType": "added", "assetKind": "setup-summary", "requiresReview": True},
        ],
        "blockers": blockers,
        "nextActions": next_actions,
        "summary": "总结果分层表达 targetRepo.status 和 hostTools.status；计划或审批不代表安装成功。",
    }
    write_json(out_dir / "result.json", result)
    write_text(out_dir / "summary.md", render_summary(args.workflow_run_id, result, plan_payload, approval_payload))
    emit({"status": status, "resultPath": rel(out_dir / "result.json", repo_root), "summaryPath": rel(out_dir / "summary.md", repo_root), "displayMessage": "统一 setup result 已生成；请先读 summary.md。"})
    return 1 if status == "FAILED_BLOCKED" else 0


def list_subcommands(_args: argparse.Namespace) -> int:
    emit(
        {
            "status": "OK",
            "skill": "setup",
            "implemented": IMPLEMENTED_SUBCOMMANDS,
            "targetScopes": TARGET_SCOPES,
            "hostScopes": HOST_SCOPES,
            "writes": [".nucleus/runs/<workflowRunId>/setup-entry/**"],
        }
    )
    return 0


def write_blocked_report(repo_root: Path, workflow_run_id: str, report_name: str, err: SetupError) -> None:
    out_dir = run_dir(repo_root, workflow_run_id)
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
    parser = argparse.ArgumentParser(description="Nucleus V2 unified setup runtime.")
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    item = subparsers.add_parser("list-subcommands")
    item.set_defaults(func=list_subcommands)

    for name, func in (
        ("inspect", inspect),
        ("plan", plan),
        ("apply", apply),
        ("verify", verify),
        ("build-result", build_result),
    ):
        item = subparsers.add_parser(name)
        add_common(item)
        item.set_defaults(func=func)

    item = subparsers.add_parser("approval")
    add_common(item)
    group = item.add_mutually_exclusive_group(required=True)
    group.add_argument("--approval")
    group.add_argument("--auto-defaults", action="store_true")
    item.set_defaults(func=approval)
    return parser


def report_name_for_subcommand(subcommand: str) -> str:
    return {
        "inspect": "inspect-report.json",
        "plan": "setup-plan.json",
        "approval": "approval-gate.json",
        "apply": "apply-report.json",
        "verify": "verify-report.json",
        "build-result": "result.json",
    }.get(subcommand, "result.json")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except SetupError as err:
        if hasattr(args, "repo_root") and hasattr(args, "workflow_run_id"):
            try:
                repo_root = resolve_repo_root(args.repo_root)
                write_blocked_report(repo_root, args.workflow_run_id, report_name_for_subcommand(args.subcommand), err)
            except Exception:
                pass
        emit({"status": "BLOCKED", "code": err.code, "message": str(err), "evidence": err.evidence})
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
