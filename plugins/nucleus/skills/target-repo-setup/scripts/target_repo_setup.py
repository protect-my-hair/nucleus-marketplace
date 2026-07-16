#!/usr/bin/env python3
"""Deterministic local runtime for the target-repo-setup Skill package."""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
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

REPO_ROOT = Path(__file__).resolve().parents[3]
RESULT_SCHEMA = REPO_ROOT / "docs" / "schemas" / "Nucleus-result.schema.json"
PACKAGED_RESULT_SCHEMA = SKILL_DIR / "references" / "Nucleus-result.schema.json"
ASSETS_DIR = SKILL_DIR / "assets"
MANAGED_BLOCK_ASSET = ASSETS_DIR / "managed-block-agents.md"
FEATURE_TEMPLATE = ASSETS_DIR / "feature-leaf-template.md"
TEST_TEMPLATE = ASSETS_DIR / "test-attribution-template.md"
SPEC_TEMPLATES = [
    {
        "source": ASSETS_DIR / "docs-specs-readme-template.md",
        "target": "docs/specs/README.md",
        "assetKind": "spec-index",
    },
    {
        "source": ASSETS_DIR / "spec-rule-ui-design-conformance.md",
        "target": "docs/specs/rules/ui-design-conformance.md",
        "assetKind": "spec-rule",
    },
    {
        "source": ASSETS_DIR / "spec-rule-design-system-style.md",
        "target": "docs/specs/rules/design-system-style.md",
        "assetKind": "spec-rule",
    },
    {
        "source": ASSETS_DIR / "spec-rule-verification-evidence.md",
        "target": "docs/specs/rules/verification-evidence.md",
        "assetKind": "spec-rule",
    },
]
BEGIN_MARKER = "<!-- BEGIN Nucleus MANAGED BLOCK: target-repo-setup -->"
END_MARKER = "<!-- END Nucleus MANAGED BLOCK: target-repo-setup -->"

IMPLEMENTED_SUBCOMMANDS = [
    "list-subcommands",
    "run-preflight",
    "normalize-preflight",
    "build-plan",
    "check-boundary",
    "build-candidates",
    "build-result",
    "resolve-approval",
    "write-managed-block",
    "init-assets",
    "promote-feature-skeleton",
    "promote-test-skeleton",
]
LEGACY_PREFIXES = (".autocode", ".autocode/", ".claude/notepads", ".claude/notepads/", "docs/bugfix", "docs/bugfix/")
LEGACY_RISK_PATHS = (".autocode", ".claude/notepads", "docs/bugfix")
AC_SYMLINK_PATHS = (".nucleus", ".nucleus/runs", ".nucleus/tests", ".nucleus/context")
USER_CONFIG_PREFIXES = (
    ".codex/",
    ".claude/",
    "mcp.json",
    ".mcp.json",
    "mcp-servers/",
)
APPROVED_SETUP_DIRS = [".nucleus/context", ".nucleus/runs", ".nucleus/tests", "docs/features", "docs/specs", "docs/specs/rules", "tests"]


class SetupError(Exception):
    def __init__(self, code: str, message: str, evidence: list[str] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.evidence = evidence or []


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def emit(payload: dict[str, Any]) -> None:
    status = str(payload.get("status", "OK"))
    payload.setdefault(
        "displayStatus",
        {
            "OK": "已完成",
            "BLOCKED": "已阻塞",
            "FAILED_BLOCKED": "已阻塞",
            "NEEDS_HUMAN_REVIEW": "等待 subagentPreReview 预审确认材料可提交人工审查，再进入后续人工确认",
            "SUCCEEDED": "已完成",
        }.get(status, status),
    )
    payload.setdefault("displayMessage", "步骤已执行；请按输出中的机器路径字段查看对应结果。")
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def read_json_or_setup_error(path: Path, code: str, message: str) -> Any:
    try:
        return read_json(path)
    except (OSError, json.JSONDecodeError) as error:
        raise SetupError(code, f"{message}: {error}", [str(path)]) from error


def write_json(path: Path, data: dict[str, Any]) -> None:
    ensure_parent(path)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_text(path: Path, text: str) -> None:
    ensure_parent(path)
    path.write_text(text, encoding="utf-8")


def rel_text(path: Path, repo_root: Path) -> str:
    return path.relative_to(repo_root).as_posix()


def normalize_rel(path: str) -> str:
    raw = path.replace("\\", "/").strip()
    if not raw:
        raise SetupError("COMMAND_POLICY_VIOLATION", "empty path is not allowed", [path])
    if raw.startswith("~/") or raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        raise SetupError("COMMAND_POLICY_VIOLATION", "absolute or user-home paths are not allowed", [path])
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if any(part == ".." for part in parts):
        raise SetupError("COMMAND_POLICY_VIOLATION", "path traversal is not allowed", [path])
    return "/".join(parts)


def path_has_prefix(path: str, prefix: str) -> bool:
    normalized = path.removeprefix("./")
    prefix = prefix.removeprefix("./")
    return normalized == prefix.rstrip("/") or normalized.startswith(prefix.rstrip("/") + "/")


def reject_forbidden_path(path: str) -> str:
    normalized = normalize_rel(path)
    if any(path_has_prefix(normalized, prefix) for prefix in LEGACY_PREFIXES):
        raise SetupError("LEGACY_PATH_RISK", "legacy risk path is read-only", [normalized])
    if path_has_prefix(normalized, "docs/requirement"):
        raise SetupError("COMMAND_POLICY_VIOLATION", "target-repo-setup must not write docs/requirement", [normalized])
    if any(path_has_prefix(normalized, prefix) for prefix in USER_CONFIG_PREFIXES):
        raise SetupError("COMMAND_POLICY_VIOLATION", "user or MCP config writes are not allowed", [normalized])
    return normalized


def resolve_repo_root(repo_root_arg: str) -> Path:
    root = Path(repo_root_arg).expanduser()
    if not root.exists() or not root.is_dir():
        raise SetupError("QUALITY_GATE_FAILED", "repo root 必须是已存在目录", [repo_root_arg])
    if root.is_symlink():
        raise SetupError("COMMAND_POLICY_VIOLATION", "repo root symlink is not allowed", [repo_root_arg])
    return root.resolve()


def check_existing_symlink_boundaries(repo_root: Path, relative: str) -> None:
    current = repo_root
    parts = Path(relative).parts
    for part in parts:
        current = current / part
        if current.exists() and current.is_symlink():
            raise SetupError("COMMAND_POLICY_VIOLATION", "symlink path boundary is not allowed", [relative])


def repo_path(repo_root: Path, relative: str) -> Path:
    normalized = reject_forbidden_path(relative)
    check_existing_symlink_boundaries(repo_root, normalized)
    candidate = repo_root / normalized
    resolved_parent = candidate.parent.resolve() if candidate.parent.exists() else candidate.parent
    if candidate.exists():
        resolved = candidate.resolve()
        if not resolved.is_relative_to(repo_root):
            raise SetupError("COMMAND_POLICY_VIOLATION", "路径解析后位于仓库根目录外", [normalized])
    elif resolved_parent.exists() and not resolved_parent.is_relative_to(repo_root):
        raise SetupError("COMMAND_POLICY_VIOLATION", "父目录解析后位于仓库根目录外", [normalized])
    return candidate


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def setup_dir(repo_root: Path, workflow_run_id: str) -> Path:
    validate_run_id(workflow_run_id)
    ac = repo_root / ".nucleus"
    if ac.exists() and (not ac.is_dir() or ac.is_symlink()):
        raise SetupError("COMMAND_POLICY_VIOLATION", ".ac 如果存在，必须是普通目录", [".nucleus"])
    path = repo_path(repo_root, f".nucleus/runs/{workflow_run_id}/setup")
    path.mkdir(parents=True, exist_ok=True)
    return path


def run_dir(repo_root: Path, workflow_run_id: str) -> Path:
    setup_dir(repo_root, workflow_run_id)
    return repo_root / ".nucleus" / "runs" / workflow_run_id


def validate_run_id(value: str) -> None:
    try:
        run_id.validate_formal_workflow_run_id(value)
    except RunnerError as error:
        raise SetupError(error.code, error.message, [value]) from error


def blocker(code: str, message: str, evidence: list[str] | None = None, owner_role: str = "developer") -> dict[str, Any]:
    return {
        "code": code,
        "severity": "critical",
        "message": message,
        "impact": "目标仓库初始化无法安全继续。",
        "evidence": evidence or [],
        "recovery": "先处理阻塞项，再重新运行明确的初始化步骤。",
        "ownerRole": owner_role,
    }


def gate(
    name: str,
    status: str,
    report_path: str | None,
    summary: str,
    blocking: bool = True,
    critical: bool = True,
    approval_fact_id: str | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "command": None,
        "reportPath": report_path,
        "summary": summary,
        "blocking": blocking,
        "critical": critical,
        "approvalFactId": approval_fact_id,
    }


def write_blocked_report(repo_root: Path, workflow_run_id: str, report_name: str, err: SetupError) -> None:
    path = setup_dir(repo_root, workflow_run_id) / report_name
    write_json(
        path,
        {
            "status": "blocked",
            "workflowRunId": workflow_run_id,
            "blockers": [blocker(err.code, str(err), err.evidence)],
        },
    )


def make_check(name: str, status: str, summary: str, evidence: list[str] | None = None) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "summary": summary,
        "evidence": evidence or [],
    }


def run_git_toplevel(repo_root: Path) -> tuple[int, str, str]:
    completed = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "--show-toplevel"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return completed.returncode, completed.stdout.strip(), completed.stderr.strip()


def add_git_toplevel_boundary(boundaries: set[Path], path: Path) -> None:
    if not path.exists() or not path.is_dir():
        return
    code, stdout, _stderr = run_git_toplevel(path)
    if code == 0 and stdout:
        boundaries.add(Path(stdout).resolve())


def add_parent_git_toplevel_boundaries(boundaries: set[Path], repo_root: Path) -> None:
    current = repo_root.parent
    for parent in (current, *current.parents):
        if parent.exists() and parent.is_dir():
            add_git_toplevel_boundary(boundaries, parent)


def output_would_write_target_repo(repo_root: Path, output: Path) -> bool:
    expanded_root = repo_root.expanduser()
    resolved_root = expanded_root.resolve()
    boundaries: set[Path] = set()

    if expanded_root.exists() and expanded_root.is_dir():
        boundaries.add(resolved_root)
        add_git_toplevel_boundary(boundaries, expanded_root)
        add_git_toplevel_boundary(boundaries, resolved_root)
    elif expanded_root.is_symlink():
        boundaries.add(resolved_root)

    add_parent_git_toplevel_boundaries(boundaries, resolved_root)
    resolved_output = output.expanduser().resolve()
    return any(resolved_output.is_relative_to(boundary) for boundary in boundaries)


def make_preflight_report(
    repo_root: Path,
    git_toplevel: str | None,
    checks: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
    next_actions: list[str],
) -> dict[str, Any]:
    return {
        "status": "blocked" if blockers else "passed",
        "repoRoot": str(repo_root),
        "gitTopLevel": git_toplevel,
        "checks": checks,
        "blockers": blockers,
        "nextActions": next_actions,
    }


def count_markers(text: str) -> tuple[int, int]:
    return text.count(BEGIN_MARKER), text.count(END_MARKER)


def inspect_managed_block(repo_root: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    agents_path = repo_root / "AGENTS.md"
    if not agents_path.exists():
        return (
            make_check(
                "managed-block-integrity",
                "passed",
                "AGENTS.md 不存在；初始化可以先按 `setup-plan-review.subagentPreReview` 预审，材料可提交人工审查并完成后续人工评审后，提出 Nucleus 管理规则块。",
                ["AGENTS.md"],
            ),
            [],
            ["先审查初始化计划，再决定是否把 Nucleus 管理规则块写入 AGENTS.md。"],
        )
    if not agents_path.is_file():
        return (
            make_check("managed-block-integrity", "blocked", "AGENTS.md 不是普通文件。", ["AGENTS.md"]),
            [blocker("QUALITY_GATE_FAILED", "AGENTS.md 不是普通文件", ["AGENTS.md"])],
            ["先处理 AGENTS.md 路径冲突，再重新运行目标仓库只读检查。"],
        )

    text = agents_path.read_text(encoding="utf-8")
    begin_count, end_count = count_markers(text)
    evidence = [f"AGENTS.md beginMarkers={begin_count} endMarkers={end_count}"]
    if begin_count == 0 and end_count == 0:
        return (
            make_check("managed-block-integrity", "passed", "未发现 target-repo-setup 管理规则块边界标记。", evidence),
            [],
            ["先审查初始化计划，再决定是否把 Nucleus 管理规则块写入 AGENTS.md。"],
        )
    if begin_count == 1 and end_count == 1 and text.find(BEGIN_MARKER) < text.find(END_MARKER):
        return (
            make_check("managed-block-integrity", "passed", "target-repo-setup 管理规则块边界标记成对。", evidence),
            [],
            [],
        )

    return (
        make_check("managed-block-integrity", "blocked", "Nucleus 管理规则块边界标记缺失、重复或顺序错误。", evidence),
        [blocker("HUMAN_APPROVAL_REQUIRED", "AGENTS.md 中的 Nucleus 管理规则块边界标记不一致", evidence)],
        ["先人工修复 target-repo-setup 管理规则块边界标记，再重新运行目标仓库只读检查。"],
    )


def inspect_legacy_paths(repo_root: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    hits = [relative for relative in LEGACY_RISK_PATHS if (repo_root / relative).exists()]
    if not hits:
        return make_check("legacy-path-risk", "passed", "未发现 legacy risk path。"), [], []
    return (
        make_check(
            "legacy-path-risk",
            "blocked",
            "发现 legacy risk path，需要先按 `setup-plan-review.subagentPreReview` 预审；材料可提交人工审查后再请求人工评审。",
            hits,
        ),
        [blocker("LEGACY_PATH_RISK", "目标仓库包含 legacy risk path", hits)],
        ["只把 legacy risk path 当作只读参考材料审查；不得迁移，也不得通过这些路径写入。"],
    )


def inspect_ac_symlinks(repo_root: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    hits = [relative for relative in AC_SYMLINK_PATHS if (repo_root / relative).is_symlink()]
    if not hits:
        return make_check("ac-symlink-boundary", "passed", ".ac 关键路径不是符号链接。"), [], []
    return (
        make_check("ac-symlink-boundary", "blocked", ".ac 关键路径包含符号链接。", hits),
        [blocker("QUALITY_GATE_FAILED", ".ac 关键路径包含符号链接", hits)],
        ["在初始化写入证据前，先把 .ac 符号链接路径替换成普通目录。"],
    )


def build_preflight_report(repo_root_arg: Path) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    blockers: list[dict[str, Any]] = []
    next_actions: list[str] = []
    git_toplevel: str | None = None

    repo_root = repo_root_arg.expanduser()
    if not repo_root.exists():
        checks.append(make_check("repo-root", "blocked", "repo-root 不存在。", [str(repo_root_arg)]))
        blockers.append(blocker("QUALITY_GATE_FAILED", "repo-root 不存在", [str(repo_root_arg)]))
        return make_preflight_report(repo_root_arg, None, checks, blockers, ["传入一个已经存在的目标产品仓库路径。"])
    if not repo_root.is_dir():
        checks.append(make_check("repo-root", "blocked", "repo-root 不是目录。", [str(repo_root_arg)]))
        blockers.append(blocker("QUALITY_GATE_FAILED", "repo-root 不是目录", [str(repo_root_arg)]))
        return make_preflight_report(repo_root_arg, None, checks, blockers, ["传入目标产品仓库目录。"])
    if repo_root.is_symlink():
        checks.append(make_check("repo-root", "blocked", "repo-root 是符号链接。", [str(repo_root_arg)]))
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "repo-root 不允许是符号链接", [str(repo_root_arg)]))
        return make_preflight_report(repo_root_arg, None, checks, blockers, ["使用真实的目标仓库目录路径。"])

    resolved_repo_root = repo_root.resolve()
    target_boundary = resolved_repo_root
    checks.append(make_check("repo-root", "passed", "repo-root 存在且是普通目录。", [str(resolved_repo_root)]))

    if resolved_repo_root == REPO_ROOT.resolve():
        checks.append(make_check("Nucleus-plugin-repo", "blocked", "repo-root 指向 Nucleus 插件仓库。", [str(REPO_ROOT)]))
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "repo-root 必须是目标产品仓库，不能是 Nucleus 插件仓库", [str(REPO_ROOT)]))
    else:
        checks.append(make_check("Nucleus-plugin-repo", "passed", "repo-root 不是 Nucleus 插件仓库。", [str(resolved_repo_root)]))

    code, stdout, stderr = run_git_toplevel(resolved_repo_root)
    if code == 0 and stdout:
        target_boundary = Path(stdout).resolve()
        git_toplevel = str(target_boundary)
        checks.append(make_check("git-worktree", "passed", "已识别 Git 仓库顶层目录。", [git_toplevel]))
        if target_boundary == resolved_repo_root:
            checks.append(make_check("target-repo-boundary", "passed", "repo-root 就是 Git 仓库顶层目录。", [str(target_boundary)]))
        else:
            checks.append(
                make_check(
                    "target-repo-boundary",
                    "passed",
                    "repo-root 位于 Git worktree 内；初始化边界使用 Git 仓库顶层目录。",
                    [str(target_boundary), f"repoRoot={resolved_repo_root}"],
                )
            )
        if target_boundary == REPO_ROOT.resolve() and resolved_repo_root != REPO_ROOT.resolve():
            checks.append(
                make_check(
                    "Nucleus-plugin-repo-boundary",
                    "blocked",
                    "repo-root 位于 Nucleus 插件仓库内部。",
                    [str(resolved_repo_root), str(REPO_ROOT)],
                )
            )
            blockers.append(
                blocker(
                    "COMMAND_POLICY_VIOLATION",
                    "repo-root 不得位于 Nucleus 插件仓库内部",
                    [str(resolved_repo_root), str(REPO_ROOT)],
                )
            )
    else:
        checks.append(make_check("git-worktree", "blocked", "无法识别 Git 仓库顶层目录。", [stderr or "git rev-parse returned no output"]))
        blockers.append(blocker("QUALITY_GATE_FAILED", "repo-root 不是可用的 Git worktree/repository", [stderr or "git rev-parse --show-toplevel failed"]))

    for check, new_blockers, actions in (
        inspect_legacy_paths(target_boundary),
        inspect_ac_symlinks(target_boundary),
        inspect_managed_block(target_boundary),
    ):
        checks.append(check)
        blockers.extend(new_blockers)
        next_actions.extend(actions)

    if not blockers and not next_actions:
        next_actions.append(
            "目标仓库只读检查通过；继续生成初始化计划，并先按 `setup-plan-review.subagentPreReview` 预审；材料可提交人工审查后再请求人工评审。"
        )
    elif not blockers:
        next_actions.append("目标仓库只读检查通过；先审查下一步建议，再继续。")

    return make_preflight_report(resolved_repo_root, git_toplevel, checks, blockers, next_actions)


def relative_report(repo_root: Path, workflow_run_id: str, name: str) -> str:
    return f".nucleus/runs/{workflow_run_id}/setup/{name}"


def git_status_short(repo_root: Path, relative: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "status", "--short", "--", relative],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 else ""


def assert_not_dirty_tracked(repo_root: Path, relative: str) -> None:
    status = git_status_short(repo_root, relative)
    if status and not status.startswith("??"):
        raise SetupError("QUALITY_GATE_FAILED", "计划写入命中了已有未提交变更的受跟踪文件", [f"{relative}: {status}"])


def assert_can_write_file(repo_root: Path, relative: str, allow_overwrite: bool) -> Path:
    target = repo_path(repo_root, relative)
    assert_not_dirty_tracked(repo_root, relative)
    if target.exists() and not allow_overwrite:
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "target file already exists and overwrite is not approved", [relative])
    if target.exists() and not target.is_file():
        raise SetupError("COMMAND_POLICY_VIOLATION", "target path exists but is not a file", [relative])
    return target


def load_managed_block_asset() -> str:
    text = MANAGED_BLOCK_ASSET.read_text(encoding="utf-8")
    begin = text.find(BEGIN_MARKER)
    end = text.find(END_MARKER)
    if begin < 0 or end < 0 or begin > end:
        raise SetupError("SCHEMA_VALIDATION_FAILED", "managed block asset marker is invalid", [str(MANAGED_BLOCK_ASSET)])
    return text[begin : end + len(END_MARKER)].strip() + "\n"


def validate_managed_block_markers(text: str) -> tuple[int, int]:
    begin_count = text.count(BEGIN_MARKER)
    end_count = text.count(END_MARKER)
    if begin_count == 0 and end_count == 0:
        return (-1, -1)
    begin = text.find(BEGIN_MARKER)
    end = text.find(END_MARKER)
    if begin_count != 1 or end_count != 1 or begin > end:
        raise SetupError(
            "HUMAN_APPROVAL_REQUIRED",
            "managed block marker is partial, duplicate, or reversed",
            [f"beginMarkers={begin_count} endMarkers={end_count}"],
        )
    return begin, end + len(END_MARKER)


def load_approval_gate(repo_root: Path, workflow_run_id: str) -> dict[str, Any]:
    path = setup_dir(repo_root, workflow_run_id) / "approval-gate.json"
    if not path.is_file():
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "缺少审批检查项", [rel_text(path, repo_root)])
    data = read_json(path)
    if data.get("status") != "passed" or not isinstance(data.get("approvalFact"), dict):
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批检查项未通过", [rel_text(path, repo_root)])
    return data


def require_setup_gates_passed(repo_root: Path, workflow_run_id: str) -> None:
    setup = setup_dir(repo_root, workflow_run_id)
    required = (
        ("target-repo-preflight-gate.json", "target-repo-preflight"),
        ("setup-plan.json", "setup-plan"),
        ("boundary-gate.json", "setup-boundary"),
    )
    for file_name, gate_name in required:
        path = setup / file_name
        if not path.is_file():
            raise SetupError("QUALITY_GATE_FAILED", f"{gate_name} 检查项产物缺失", [rel_text(path, repo_root)])
        data = read_json_or_setup_error(path, "SCHEMA_VALIDATION_FAILED", f"{gate_name} 检查项产物无法读取")
        if file_name != "setup-plan.json" and data.get("status") != "passed":
            raise SetupError("QUALITY_GATE_FAILED", f"{gate_name} 检查项未通过", [rel_text(path, repo_root)])


def approval_allows(repo_root: Path, workflow_run_id: str, scope: str) -> tuple[dict[str, Any], bool]:
    require_setup_gates_passed(repo_root, workflow_run_id)
    gate_data = load_approval_gate(repo_root, workflow_run_id)
    fact = gate_data["approvalFact"]
    scopes = fact.get("approvedScopes", [])
    if scope not in scopes:
        raise SetupError("HUMAN_APPROVAL_REQUIRED", f"审批范围不包含 {scope}", [str(scopes)])
    return fact, bool(fact.get("allowOverwrite") is True or "overwrite" in scopes)


def validate_approval_fact(fact: dict[str, Any], workflow_run_id: str) -> None:
    required = ["id", "factType", "approver", "role", "approvedAt", "reason", "evidencePath", "source"]
    missing = [key for key in required if not isinstance(fact.get(key), str) or not fact.get(key)]
    if missing:
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实缺少必填字段", missing)
    if fact.get("factType") != "human-approval":
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实 factType 必须是 human-approval", [str(fact.get("factType"))])
    fact_run_id = fact.get("workflowRunId")
    if fact_run_id is not None and fact_run_id != workflow_run_id:
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实 workflowRunId 不匹配", [str(fact_run_id), workflow_run_id])
    if not isinstance(fact.get("approvedScopes"), list) or not all(isinstance(item, str) for item in fact["approvedScopes"]):
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实必须包含 approvedScopes", [])


def normalize_preflight(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    report_path = setup_dir(repo_root, args.workflow_run_id) / "target-repo-preflight-gate.json"
    try:
        data = read_json(Path(args.preflight_report))
    except OSError as error:
        data = {"status": "malformed", "error": str(error)}
        blockers = [blocker("RELATED_ASSET_MISSING", "目标仓库只读检查报告缺失或无法读取", [str(args.preflight_report)])]
        normalized = {
            "status": "blocked",
            "workflowRunId": args.workflow_run_id,
            "sourcePath": str(args.preflight_report),
            "repoRoot": str(repo_root),
            "preflight": data,
            "blockers": blockers,
        }
        write_json(report_path, normalized)
        emit({"status": "BLOCKED", "reportPath": rel_text(report_path, repo_root)})
        return 1
    except json.JSONDecodeError as error:
        data = {"status": "malformed", "error": str(error)}
        blockers = [blocker("SCHEMA_VALIDATION_FAILED", "目标仓库只读检查报告不是有效 JSON", [str(args.preflight_report)])]
        normalized = {
            "status": "blocked",
            "workflowRunId": args.workflow_run_id,
            "sourcePath": str(args.preflight_report),
            "repoRoot": str(repo_root),
            "preflight": data,
            "blockers": blockers,
        }
        write_json(report_path, normalized)
        emit({"status": "BLOCKED", "reportPath": rel_text(report_path, repo_root)})
        return 1
    blockers = list(data.get("blockers", [])) if isinstance(data, dict) and isinstance(data.get("blockers"), list) else []
    malformed = not isinstance(data, dict) or data.get("status") not in {"passed", "passed-with-setup-needed", "blocked"}
    if malformed:
        blockers.append(blocker("SCHEMA_VALIDATION_FAILED", "目标仓库只读检查报告结构不正确", [str(args.preflight_report)]))
    source_status = data.get("status") if isinstance(data, dict) else None
    status = "blocked" if malformed or source_status == "blocked" or blockers else "passed"
    normalized = {
        "status": status,
        "workflowRunId": args.workflow_run_id,
        "sourcePath": str(args.preflight_report),
        "repoRoot": str(repo_root),
        "preflight": data,
        "blockers": blockers,
    }
    write_json(report_path, normalized)
    emit({"status": "OK" if status == "passed" else "BLOCKED", "reportPath": rel_text(report_path, repo_root)})
    return 0 if status == "passed" else 1


def run_preflight(args: argparse.Namespace) -> int:
    repo_root_arg = Path(args.repo_root)
    output = Path(args.output)
    if output_would_write_target_repo(repo_root_arg, output):
        raise SetupError(
            "COMMAND_POLICY_VIOLATION",
            "目标仓库只读检查报告必须写在目标仓库外部",
            [str(output)],
        )

    report = build_preflight_report(repo_root_arg)
    write_json(output, report)
    emit({"status": "OK" if report["status"] == "passed" else "BLOCKED", "preflightReport": str(output)})
    return 0 if report["status"] == "passed" else 1


def preflight_gate(repo_root: Path, workflow_run_id: str) -> dict[str, Any]:
    path = setup_dir(repo_root, workflow_run_id) / "target-repo-preflight-gate.json"
    if not path.is_file():
        raise SetupError("QUALITY_GATE_FAILED", "缺少目标仓库只读检查结果", [rel_text(path, repo_root)])
    data = read_json(path)
    if data.get("status") != "passed":
        raise SetupError("QUALITY_GATE_FAILED", "目标仓库只读检查结果已阻塞", [rel_text(path, repo_root)])
    return data


def planned_write(path: str, stage: str, operation: str, requires_approval: bool = True) -> dict[str, Any]:
    return {"path": path, "stage": stage, "operation": operation, "requiresApproval": requires_approval}


def build_plan(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    preflight_gate(repo_root, args.workflow_run_id)
    setup = setup_dir(repo_root, args.workflow_run_id)
    block = load_managed_block_asset()
    agents_path = repo_root / "AGENTS.md"
    before = agents_path.read_text(encoding="utf-8") if agents_path.exists() and agents_path.is_file() else ""
    begin, end = validate_managed_block_markers(before)
    after = (before.rstrip() + "\n\n" + block) if begin == -1 else before[:begin] + block.rstrip() + before[end:]
    diff = "".join(
        difflib.unified_diff(
            before.splitlines(keepends=True),
            after.splitlines(keepends=True),
            fromfile="AGENTS.md",
            tofile="AGENTS.md",
        )
    )
    if not diff:
        diff = "Nucleus 管理规则块无需变更。\n"

    plan = {
        "workflowRunId": args.workflow_run_id,
        "stage": "run-artifact-review",
        "status": "NEEDS_HUMAN_REVIEW",
        "approvalRequired": True,
        "plannedWrites": [
            planned_write(f".nucleus/runs/{args.workflow_run_id}/setup/target-repo-preflight-gate.json", "run-artifact", "create", False),
            planned_write(f".nucleus/runs/{args.workflow_run_id}/setup/setup-plan.json", "run-artifact", "create", False),
            planned_write(f".nucleus/runs/{args.workflow_run_id}/setup/managed-block-diff.md", "run-artifact", "create", False),
            planned_write(f".nucleus/runs/{args.workflow_run_id}/setup/template-candidates/index.json", "run-artifact", "create", False),
            planned_write("AGENTS.md", "approved-setup", "managed-block"),
            *[planned_write(path, "approved-setup", "mkdir") for path in APPROVED_SETUP_DIRS],
            *[planned_write(item["target"], "approved-setup", "create-if-missing") for item in SPEC_TEMPLATES],
        ],
        "humanApproval": {
            "required": True,
            "acceptedScopes": ["managed-block", "init-assets"],
        },
        "managedBlockSha256": hashlib.sha256(block.encode("utf-8")).hexdigest(),
    }
    write_json(setup / "setup-plan.json", plan)
    write_text(setup / "managed-block-diff.md", diff)
    emit({"status": "OK", "planPath": rel_text(setup / "setup-plan.json", repo_root)})
    return 0


def classify_planned_path(item: dict[str, Any], workflow_run_id: str) -> None:
    path = reject_forbidden_path(str(item.get("path", "")))
    stage = item.get("stage")
    if path_has_prefix(path, f".nucleus/runs/{workflow_run_id}"):
        return
    if stage == "run-artifact":
        raise SetupError("COMMAND_POLICY_VIOLATION", "运行证据阶段只能写入当前 .nucleus/runs workflow 产物", [path])
    if stage == "approved-setup":
        if path == "AGENTS.md" or any(path_has_prefix(path, allowed) for allowed in APPROVED_SETUP_DIRS):
            return
        raise SetupError("COMMAND_POLICY_VIOLATION", "审批后初始化写入超出允许边界", [path])
    if stage == "formal-promotion":
        if path.startswith("docs/features/") and path.endswith("/feature.md"):
            return
        if path.startswith("tests/"):
            return
        raise SetupError("COMMAND_POLICY_VIOLATION", "正式提升写入超出特性/测试骨架边界", [path])
    raise SetupError("COMMAND_POLICY_VIOLATION", "计划写入包含未知阶段", [path])


def check_boundary(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    setup = setup_dir(repo_root, args.workflow_run_id)
    plan_path = setup / "setup-plan.json"
    if not plan_path.is_file():
        raise SetupError("QUALITY_GATE_FAILED", "缺少 setup-plan.json", [rel_text(plan_path, repo_root)])
    plan = read_json(plan_path)
    errors: list[dict[str, Any]] = []
    for item in plan.get("plannedWrites", []):
        try:
            if not isinstance(item, dict):
                raise SetupError("COMMAND_POLICY_VIOLATION", "计划写入项必须是对象", [str(item)])
            classify_planned_path(item, args.workflow_run_id)
            path = reject_forbidden_path(str(item.get("path", "")))
            repo_path(repo_root, path)
        except SetupError as err:
            errors.append(blocker(err.code, str(err), err.evidence))
    status = "blocked" if errors else "passed"
    report = {"status": status, "workflowRunId": args.workflow_run_id, "blockers": errors}
    write_json(setup / "boundary-gate.json", report)
    emit({"status": "OK" if status == "passed" else "BLOCKED", "reportPath": rel_text(setup / "boundary-gate.json", repo_root)})
    return 0 if status == "passed" else 1


def render_template(path: Path, replacements: dict[str, str]) -> str:
    text = path.read_text(encoding="utf-8")
    for key, value in replacements.items():
        text = text.replace(key, value)
    return text


def build_candidates(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    setup = setup_dir(repo_root, args.workflow_run_id)
    candidates_dir = setup / "template-candidates"
    candidates_dir.mkdir(parents=True, exist_ok=True)
    feature_target = "<reviewed target docs/features/**/feature.md required>"
    test_target = "<reviewed target tests/** path required>"
    feature_text = render_template(
        FEATURE_TEMPLATE,
        {
            "<feature-name>": "Nucleus Setup",
            "<docs/features/path>": feature_target,
            "<parent-feature-path>": "docs/features/",
        },
    )
    test_text = render_template(
        TEST_TEMPLATE,
        {
            "<docs/features/path>": feature_target,
            "<tests/path>": test_target,
            "<api|ui|e2e|unit|integration>": "integration",
            "<verification command>": "setup-plan-review.subagentPreReview must conclude 材料可提交人工审查 before manual review enables this command",
            "<pending|passed|failed>": "pending",
        },
    )
    requirement_text = (ASSETS_DIR / "requirement-boundary-readme-candidate.md").read_text(encoding="utf-8")
    write_text(candidates_dir / "feature-leaf.md", feature_text)
    write_text(candidates_dir / "test-attribution.md", test_text)
    write_text(candidates_dir / "requirement-boundary.md", requirement_text)
    spec_candidates: list[dict[str, Any]] = []
    for item in SPEC_TEMPLATES:
        source = item["source"]
        candidate_path = candidates_dir / item["target"]
        write_text(candidate_path, source.read_text(encoding="utf-8"))
        spec_candidates.append(
            {
                "id": item["target"].replace("/", "-").removesuffix(".md"),
                "kind": item["assetKind"],
                "path": rel_text(candidate_path, repo_root),
                "targetPath": item["target"],
                "reviewRequired": True,
                "promotionPolicy": "审批 init-assets 后由 asset-initializer 写入；若目标文件已存在则不覆盖，后续修改走目标仓库评审。",
            }
        )
    index = {
        "workflowRunId": args.workflow_run_id,
        "status": "candidate-only",
        "candidates": [
            {
                "id": "feature-leaf",
                "kind": "feature",
                "path": rel_text(candidates_dir / "feature-leaf.md", repo_root),
                "targetPath": None,
                "featurePath": None,
                "reviewRequired": True,
                "promotionPolicy": "目标路径必须来自目标仓库特性树评审决定",
            },
            {
                "id": "test-attribution",
                "kind": "test",
                "path": rel_text(candidates_dir / "test-attribution.md", repo_root),
                "targetPath": None,
                "featurePath": None,
                "reviewRequired": True,
                "promotionPolicy": "目标路径和特性归属必须由评审提供",
            },
            {
                "id": "requirement-boundary",
                "kind": "requirement-boundary-candidate",
                "path": rel_text(candidates_dir / "requirement-boundary.md", repo_root),
                "targetPath": None,
                "reviewRequired": True,
            },
            *spec_candidates,
        ],
    }
    write_json(candidates_dir / "index.json", index)
    emit({"status": "OK", "indexPath": rel_text(candidates_dir / "index.json", repo_root)})
    return 0


def resolve_approval(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    require_setup_gates_passed(repo_root, args.workflow_run_id)
    setup = setup_dir(repo_root, args.workflow_run_id)
    fact = read_json_or_setup_error(Path(args.approval), "HUMAN_APPROVAL_REQUIRED", "审批事实无法读取")
    if not isinstance(fact, dict):
        raise SetupError("HUMAN_APPROVAL_REQUIRED", "审批事实必须是对象", [str(args.approval)])
    validate_approval_fact(fact, args.workflow_run_id)
    report = {
        "status": "passed",
        "workflowRunId": args.workflow_run_id,
        "approvalFact": fact,
        "qualityGate": gate(
            "setup-plan-review",
            "skipped-with-human-approval",
            relative_report(repo_root, args.workflow_run_id, "approval-gate.json"),
            "仅接受已完成 setup-plan-review.subagentPreReview 且材料可提交人工审查后的人工审批事实；只允许明确审批范围内的初始化写入。",
            blocking=True,
            critical=False,
            approval_fact_id=fact["id"],
        ),
    }
    write_json(setup / "approval-gate.json", report)
    emit({"status": "OK", "reportPath": rel_text(setup / "approval-gate.json", repo_root)})
    return 0


def write_managed_block(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    fact, allow_overwrite = approval_allows(repo_root, args.workflow_run_id, "managed-block")
    setup = setup_dir(repo_root, args.workflow_run_id)
    target = repo_root / "AGENTS.md"
    assert_not_dirty_tracked(repo_root, "AGENTS.md")
    if target.exists() and not target.is_file():
        raise SetupError("COMMAND_POLICY_VIOLATION", "AGENTS.md exists but is not a file", ["AGENTS.md"])
    before = target.read_text(encoding="utf-8") if target.exists() else ""
    begin, end = validate_managed_block_markers(before)
    block = load_managed_block_asset()
    if begin == -1:
        after = (before.rstrip() + "\n\n" + block) if before.strip() else block
        change_type = "added" if not target.exists() else "modified"
    else:
        after = before[:begin] + block.rstrip() + before[end:]
        change_type = "modified"
    if target.exists() and begin == -1 and not allow_overwrite:
        after = before.rstrip() + "\n\n" + block
    if after != before:
        write_text(target, after if after.endswith("\n") else after + "\n")
    report = {
        "status": "passed",
        "workflowRunId": args.workflow_run_id,
        "approvalFactId": fact["id"],
        "changedFiles": [{"path": "AGENTS.md", "changeType": change_type, "assetKind": "repo-policy", "requiresReview": True}],
    }
    write_json(setup / "managed-block-write-report.json", report)
    emit({"status": "OK", "reportPath": rel_text(setup / "managed-block-write-report.json", repo_root)})
    return 0


def init_assets(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    fact, _allow_overwrite = approval_allows(repo_root, args.workflow_run_id, "init-assets")
    setup = setup_dir(repo_root, args.workflow_run_id)
    changed: list[dict[str, Any]] = []
    for relative in APPROVED_SETUP_DIRS:
        target = repo_path(repo_root, relative)
        if target.exists() and not target.is_dir():
            raise SetupError("COMMAND_POLICY_VIOLATION", "资产路径已存在但不是目录", [relative])
        if not target.exists():
            target.mkdir(parents=True)
            changed.append({"path": relative + "/", "changeType": "added", "assetKind": "setup-directory", "requiresReview": True})
    for item in SPEC_TEMPLATES:
        relative = str(item["target"])
        target = repo_path(repo_root, relative)
        if target.exists() and not target.is_file():
            raise SetupError("COMMAND_POLICY_VIOLATION", "规范资产路径已存在但不是文件", [relative])
        if target.exists():
            continue
        write_text(target, item["source"].read_text(encoding="utf-8"))
        changed.append(
            {
                "path": relative,
                "changeType": "added",
                "assetKind": item["assetKind"],
                "requiresReview": True,
            }
        )
    report = {"status": "passed", "workflowRunId": args.workflow_run_id, "approvalFactId": fact["id"], "changedFiles": changed}
    write_json(setup / "asset-initializer-report.json", report)
    emit({"status": "OK", "reportPath": rel_text(setup / "asset-initializer-report.json", repo_root)})
    return 0


def load_candidate(repo_root: Path, workflow_run_id: str, candidate_id: str | None, candidate_file: str | None) -> dict[str, Any]:
    if candidate_file:
        path = repo_path(repo_root, candidate_file)
        data = read_json(path)
        if not isinstance(data, dict):
            raise SetupError("SCHEMA_VALIDATION_FAILED", "candidate file must contain an object", [candidate_file])
        return data
    index_path = setup_dir(repo_root, workflow_run_id) / "template-candidates" / "index.json"
    if not index_path.is_file():
        raise SetupError("QUALITY_GATE_FAILED", "template candidate index is missing", [rel_text(index_path, repo_root)])
    index = read_json(index_path)
    for item in index.get("candidates", []):
        if isinstance(item, dict) and item.get("id") == candidate_id:
            return item
    raise SetupError("QUALITY_GATE_FAILED", "candidate id not found", [str(candidate_id)])


def promote_candidate(args: argparse.Namespace, expected_kind: str, approval_scope: str, report_name: str) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    fact, allow_overwrite = approval_allows(repo_root, args.workflow_run_id, approval_scope)
    candidate = load_candidate(repo_root, args.workflow_run_id, args.candidate_id, args.candidate_file)
    if candidate.get("kind") != expected_kind:
        raise SetupError("SCHEMA_VALIDATION_FAILED", "candidate kind does not match promotion command", [str(candidate.get("kind"))])
    if candidate.get("reviewRequired") is not True:
        raise SetupError("SCHEMA_VALIDATION_FAILED", "candidate must keep reviewRequired=true", [str(candidate.get("id"))])
    source_rel = reject_forbidden_path(str(candidate.get("path", "")))
    if not path_has_prefix(source_rel, f".nucleus/runs/{args.workflow_run_id}/setup/template-candidates"):
        raise SetupError("COMMAND_POLICY_VIOLATION", "candidate source must stay under current run template-candidates", [source_rel])
    source = repo_path(repo_root, source_rel)
    if not source.is_file():
        raise SetupError("QUALITY_GATE_FAILED", "candidate source file is missing", [source_rel])
    target_rel = reject_forbidden_path(str(candidate.get("targetPath", "")))
    if not candidate.get("targetPath"):
        raise SetupError(
            "HUMAN_APPROVAL_REQUIRED",
            "candidate has no reviewed targetPath; target-repo-setup must not choose a feature-tree path by default",
            [str(candidate.get("id"))],
        )
    if expected_kind == "feature" and not (target_rel.startswith("docs/features/") and target_rel.endswith("/feature.md")):
        raise SetupError("COMMAND_POLICY_VIOLATION", "特性骨架目标路径必须是 docs/features/**/feature.md", [target_rel])
    if expected_kind == "test" and not target_rel.startswith("tests/"):
        raise SetupError("COMMAND_POLICY_VIOLATION", "测试骨架目标路径必须位于 tests/**", [target_rel])
    target = assert_can_write_file(repo_root, target_rel, allow_overwrite)
    text = source.read_text(encoding="utf-8")
    if "reviewRequired: true" not in text:
        text += "\n- reviewRequired: true\n"
    if expected_kind == "test" and "featurePath:" not in text:
        text += f"\n- featurePath: `{candidate.get('featurePath')}`\n"
    write_text(target, text if text.endswith("\n") else text + "\n")
    report = {
        "status": "passed",
        "workflowRunId": args.workflow_run_id,
        "approvalFactId": fact["id"],
        "candidateId": candidate.get("id"),
        "featurePath": candidate.get("featurePath"),
        "changedFiles": [
            {
                "path": target_rel,
                "changeType": "added" if not allow_overwrite else "modified",
                "assetKind": "feature-doc" if expected_kind == "feature" else "test-case",
                "requiresReview": True,
            }
        ],
    }
    write_json(setup_dir(repo_root, args.workflow_run_id) / report_name, report)
    emit({"status": "OK", "targetPath": target_rel, "reportPath": relative_report(repo_root, args.workflow_run_id, report_name)})
    return 0


def collect_report(repo_root: Path, workflow_run_id: str, name: str) -> dict[str, Any] | None:
    path = setup_dir(repo_root, workflow_run_id) / name
    if not path.is_file():
        return None
    data = read_json(path)
    data["_relativePath"] = rel_text(path, repo_root)
    return data


def result_status_and_current_step(reports: dict[str, dict[str, Any] | None]) -> tuple[str, str, list[dict[str, Any]], list[str]]:
    blockers: list[dict[str, Any]] = []
    next_actions: list[str] = []
    preflight = reports.get("target-repo-preflight-gate.json")
    if not preflight or preflight.get("status") != "passed":
        if preflight and isinstance(preflight.get("blockers"), list):
            blockers.extend(preflight["blockers"])
        else:
            blockers.append(blocker("QUALITY_GATE_FAILED", "缺少目标仓库只读检查结果，或检查结果已阻塞"))
        return "FAILED_BLOCKED", "target-repo-preflight", blockers, ["先运行目标仓库只读检查，处理阻塞项后再重新运行初始化。"]

    for name, step in (
        ("boundary-gate.json", "setup-plan"),
        ("managed-block-write-report.json", "managed-block-write"),
        ("asset-initializer-report.json", "asset-initializer"),
        ("feature-promotion-report.json", "template-candidate-review"),
        ("test-promotion-report.json", "template-candidate-review"),
    ):
        report = reports.get(name)
        if report and report.get("status") == "blocked":
            if isinstance(report.get("blockers"), list):
                blockers.extend(report["blockers"])
            else:
                blockers.append(blocker("QUALITY_GATE_FAILED", f"{name} 已阻塞", [report.get("_relativePath", name)]))
            return "FAILED_BLOCKED", step, blockers, [f"先处理 `{name}` 对应的阻塞项，然后重新运行该明确步骤。"]

    changed = collect_changed_files(reports)
    if any(path.get("assetKind") in {"repo-policy", "setup-directory", "spec-index", "spec-rule", "feature-doc", "test-case"} for path in changed):
        return "SUCCEEDED", "setup-result", [], [
            "如需确认已写入的仓库适配资产，先按对应写入结果 subagentPreReview 调度子代理预审；材料可提交人工审查后，再通过 PR 或人工评审确认；确认前不要视为已被目标仓库接受。"
        ]

    return (
        "NEEDS_HUMAN_REVIEW",
        "setup-plan-review",
        [],
        [
            "先按 `setup-plan-review.subagentPreReview` 调度子代理预审 setup-plan.json、managed-block-diff.md 和模板候选产物；材料可提交人工审查后，再提供审批事实。"
        ],
    )


def collect_changed_files(reports: dict[str, dict[str, Any] | None]) -> list[dict[str, Any]]:
    changed: list[dict[str, Any]] = []
    for report in reports.values():
        if not report or not isinstance(report.get("changedFiles"), list):
            continue
        for item in report["changedFiles"]:
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                changed.append(item)
    return changed


def collect_approval_facts(reports: dict[str, dict[str, Any] | None]) -> list[dict[str, Any]]:
    approval = reports.get("approval-gate.json")
    if approval and isinstance(approval.get("approvalFact"), dict):
        return [approval["approvalFact"]]
    return []


def append_run_artifact(changed_files: list[dict[str, Any]], path: str) -> None:
    if any(item.get("path") == path for item in changed_files):
        return
    changed_files.append(
        {
            "path": path,
            "changeType": "added",
            "assetKind": "run-artifact",
            "requiresReview": True,
        }
    )


def human_completed_items(result: dict[str, Any]) -> list[str]:
    status = str(result.get("status"))
    workflow_run_id = str(result.get("workflowRunId"))
    items = [
        f"已生成本次运行证据目录：`.nucleus/runs/{workflow_run_id}/`。",
        "已完成目标仓库只读检查，并把检查结果整理成本次运行的检查项。",
        "已生成初始化计划、Nucleus 管理规则块候选差异、边界检查结果和候选产物索引。",
        "已生成机器事实源 `result.json` 和人读摘要 `summary.md`。",
    ]
    if status == "SUCCEEDED":
        items.append("已按有效审批事实执行允许的仓库适配写入。")
    return items


def human_not_done_items(result: dict[str, Any]) -> list[str]:
    status = str(result.get("status"))
    if status == "FAILED_BLOCKED":
        return [
            "没有继续执行后续 setup 步骤。",
            "没有写入 `AGENTS.md`、正式特性文档、测试骨架或用户级配置。",
            "没有检查、安装、配置或激活任何宿主工具。",
        ]
    if status == "SUCCEEDED":
        return [
            "没有检查、安装、配置或激活 GitNexus、Serena、Context7、MCP 或其他宿主工具。",
            "没有写入用户级 Codex、Claude Code 或 MCP 配置。",
            "没有写入受保护的 `docs/requirement/**`。",
        ]
    return [
        "没有写入 `AGENTS.md` 的 Nucleus 管理规则块。",
        "没有创建审批后才允许的正式仓库适配目录、`docs/specs/**` 规范资产或其他正式资产。",
        "没有把特性/测试候选产物提升到 `docs/features/**` 或 `tests/**`。",
        "没有检查、安装、配置或激活任何宿主工具，也没有写入用户级 Codex、Claude Code 或 MCP 配置。",
        "没有写入受保护的 `docs/requirement/**`。",
    ]


def human_decision_items(result: dict[str, Any]) -> list[str]:
    status = str(result.get("status"))
    blockers = result.get("blockers", [])
    if status == "FAILED_BLOCKED":
        if isinstance(blockers, list) and blockers and isinstance(blockers[0], dict):
            first = blockers[0]
            return [f"先处理阻塞项 `{first.get('code')}`：{first.get('message')}"]
        return ["先处理阻塞项，然后重新运行明确的 setup 子命令。"]
    if status == "SUCCEEDED":
        return [
            "先按对应写入结果 subagentPreReview 调度子代理预审已写入的仓库适配资产；材料可提交人工审查后，再请求人工确认是否接受；需要时通过 PR 或评审流程纳入目标仓库。"
        ]
    return [
        "完成 setup-plan-review.subagentPreReview 并确认材料可提交人工审查后，是否批准 `managed-block`：把 Nucleus 管理规则块写入 `AGENTS.md`。",
        "完成 setup-plan-review.subagentPreReview 并确认材料可提交人工审查后，是否批准 `init-assets`：创建 `.nucleus/context`、`.nucleus/tests`、`docs/features`、`docs/specs`、`tests` 等允许目录，并写入缺失的默认 `docs/specs/**` 规范模板。",
        "完成 template-candidate-review.subagentPreReview 并确认材料可提交人工审查后，是否暂不批准 `promote-feature` / `promote-test`；除非你已经确认候选产物的目标路径（targetPath）符合目标仓库特性树。",
    ]


def write_human_summary(repo_root: Path, workflow_run_id: str, result: dict[str, Any]) -> str:
    summary_rel = f".nucleus/runs/{workflow_run_id}/summary.md"
    changed = result.get("changedFiles", [])
    blockers = result.get("blockers", [])
    next_actions = result.get("nextActions", [])
    status = str(result.get("status"))
    if status == "NEEDS_HUMAN_REVIEW":
        conclusion = "只读初始化已经完成；必须先完成 `subagentPreReview` 子代理预审并确认材料可提交人工审查，再请求人工确认是否允许写入仓库适配资产。"
    elif status == "FAILED_BLOCKED":
        conclusion = "初始化被阻塞；需要先处理阻塞项，再重新运行对应步骤。"
    else:
        conclusion = "已完成审批范围内的目标仓库初始化写入；仍需按目标仓库评审流程接受这些变更。"
    lines = [
        "# 目标仓库初始化运行摘要",
        "",
        f"本摘要由 `.nucleus/runs/{workflow_run_id}/result.json` 派生，便于人工阅读；机器事实源仍是 `result.json`。",
        "它不能替代检查项（`qualityGates`）、阻塞项（`blockers`）、变更文件（`changedFiles`）等机器字段，也不能作为审批事实。",
        "",
        "## 结论",
        "",
        f"- {conclusion}",
        f"- 当前机器状态：`{status}`。",
        f"- 当前步骤：`{result.get('workflow', {}).get('workflowStep')}`。",
        "",
        "## 已经完成",
        "",
        *[f"- {item}" for item in human_completed_items(result)],
        "",
        "## 还没有做",
        "",
        *[f"- {item}" for item in human_not_done_items(result)],
        "",
        "## 预审通过后需要你决定",
        "",
        *[f"- {item}" for item in human_decision_items(result)],
        "",
        "## 宿主工具边界",
        "",
        "- 本 workflow 不检查、不安装、不配置 GitNexus、Serena、Context7、MCP 或其他宿主工具。",
        "- 需要宿主工具时，单独运行 `$host-tool-setup`，并读取 `.nucleus/runs/<workflowRunId>/host-tool-setup/**` 证据。",
        "",
        "## 建议下一步",
        "",
    ]
    if isinstance(next_actions, list) and next_actions:
        lines.extend(f"- {item}" for item in next_actions)
    else:
        lines.append("- 查看 `result.json` 的 `runState` 后决定恢复步骤。")
    lines.extend(
        [
            "",
            "## 证据路径",
            "",
            f"- 人读摘要：`.nucleus/runs/{workflow_run_id}/summary.md`",
            f"- 机器事实源：`.nucleus/runs/{workflow_run_id}/result.json`",
            f"- 初始化计划：`.nucleus/runs/{workflow_run_id}/setup/setup-plan.json`",
            f"- 管理规则块候选差异：`.nucleus/runs/{workflow_run_id}/setup/managed-block-diff.md`",
            f"- 候选产物索引：`.nucleus/runs/{workflow_run_id}/setup/template-candidates/index.json`",
            f"- 写入或记录的文件数量：{len(changed) if isinstance(changed, list) else 0}",
        ]
    )
    if isinstance(blockers, list) and blockers:
        lines.extend(["", "## 阻塞项", ""])
        for item in blockers:
            if isinstance(item, dict):
                lines.append(f"- `{item.get('code')}`：{item.get('message')}")
    write_text(repo_path(repo_root, summary_rel), "\n".join(lines) + "\n")
    return summary_rel


def validate_result_schema(result: dict[str, Any]) -> list[str]:
    schema_path = PACKAGED_RESULT_SCHEMA if PACKAGED_RESULT_SCHEMA.is_file() else RESULT_SCHEMA
    if not schema_path.is_file():
        return ["packaged result schema is missing from Skill references"]
    try:
        from jsonschema import Draft202012Validator  # type: ignore
    except Exception:
        missing = [key for key in json.loads(schema_path.read_text(encoding="utf-8")).get("required", []) if key not in result]
        return [f"missing required key: {key}" for key in missing]
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    return [f"{list(error.path)}: {error.message}" for error in sorted(Draft202012Validator(schema).iter_errors(result), key=lambda item: list(item.path))]


def build_result(args: argparse.Namespace) -> int:
    repo_root = resolve_repo_root(args.repo_root)
    setup = setup_dir(repo_root, args.workflow_run_id)
    reports = {
        name: collect_report(repo_root, args.workflow_run_id, name)
        for name in (
            "target-repo-preflight-gate.json",
            "boundary-gate.json",
            "approval-gate.json",
            "managed-block-write-report.json",
            "asset-initializer-report.json",
            "feature-promotion-report.json",
            "test-promotion-report.json",
        )
    }
    status, current_step, blockers, next_actions = result_status_and_current_step(reports)
    changed_files = collect_changed_files(reports)
    if not changed_files:
        changed_files = [
            {
                "path": f".nucleus/runs/{args.workflow_run_id}/setup/setup-result.json",
                "changeType": "added",
                "assetKind": "run-artifact",
                "requiresReview": True,
            }
        ]
    summary_path = f".nucleus/runs/{args.workflow_run_id}/summary.md"
    append_run_artifact(changed_files, summary_path)
    feature_changes = [
        {"featurePath": item["path"], "changeSummary": "目标仓库初始化已正式写入特性骨架。", "coverageImpact": "pending-review"}
        for item in changed_files
        if item.get("assetKind") == "feature-doc"
    ]
    quality_gates = [
        gate(
            "target-repo-preflight",
            "passed" if reports["target-repo-preflight-gate.json"] and reports["target-repo-preflight-gate.json"].get("status") == "passed" else "blocked",
            relative_report(repo_root, args.workflow_run_id, "target-repo-preflight-gate.json"),
            "目标仓库只读检查结果。",
        )
    ]
    boundary = reports.get("boundary-gate.json")
    if boundary:
        quality_gates.append(
            gate(
                "setup-boundary",
                "passed" if boundary.get("status") == "passed" else "blocked",
                relative_report(repo_root, args.workflow_run_id, "boundary-gate.json"),
                "初始化计划写入保持在允许边界内。",
            )
        )
    approval = reports.get("approval-gate.json")
    if approval and isinstance(approval.get("qualityGate"), dict):
        quality_gates.append(approval["qualityGate"])

    result_path = f".nucleus/runs/{args.workflow_run_id}/result.json"
    result = {
        "schemaVersion": "nucleus.result.v1",
        "workflowRunId": args.workflow_run_id,
        "contextPath": None,
        "status": status,
        "errorPolicy": "ALERT_AND_BLOCK",
        "startedAt": now_iso(),
        "finishedAt": now_iso(),
        "workflow": {"workflowId": "target-repo-setup", "workflowStep": current_step, "pmsState": None},
        "workspace": {"projectRoot": str(repo_root), "worktreeRoot": str(repo_root), "branch": None, "baseBranch": None},
        "sessionBinding": {
            "provider": "codex-or-claude-code",
            "nativeSessionId": None,
            "nativeVersion": None,
            "transcriptPath": None,
            "transcriptSha256": None,
            "eventFormatVersion": None,
            "workflowStep": current_step,
            "isCompleted": status != "FAILED_BLOCKED",
        },
        "changedFiles": changed_files,
        "featureChanges": feature_changes,
        "requirementArtifactsRead": [],
        "requirementArtifactsWritten": [],
        "defectArtifacts": [],
        "testReports": [],
        "qualityGates": quality_gates,
        "humanApprovalFacts": collect_approval_facts(reports),
        "commits": [],
        "pullRequest": None,
        "humanReview": {
            "required": True,
            "reviewType": "repo-setup",
            "reviewerRoles": ["developer", "tech-lead"],
            "reason": "目标仓库初始化变更和候选产物在采纳前需要先完成对应 subagentPreReview；材料可提交人工审查后再请求人工评审。",
        },
        "blockers": blockers,
        "runState": {
            "currentStep": current_step,
            "artifactStatus": {
                name: "written" if report else "pending" for name, report in reports.items()
            },
            "blockedHistory": blockers,
            "resumePolicy": "先处理阻塞项或提供审批事实，再重新运行明确的子命令。",
            "resultPath": result_path,
            "previousRunRefs": [],
        },
        "summaryForPms": "目标仓库初始化已生成本地运行证据；必须先完成 subagentPreReview 并确认材料可提交人工审查后，再进入人工确认。" if status != "FAILED_BLOCKED" else "目标仓库初始化已阻塞。",
        "nextActions": next_actions,
    }
    schema_errors = validate_result_schema(result)
    if schema_errors:
        result["status"] = "FAILED_BLOCKED"
        result["blockers"].append(blocker("SCHEMA_VALIDATION_FAILED", "运行结果包结构校验失败", schema_errors[:5]))
    write_json(run_dir(repo_root, args.workflow_run_id) / "result.json", result)
    summary_path = write_human_summary(repo_root, args.workflow_run_id, result)
    setup_result = {
        "status": result["status"],
        "workflowRunId": args.workflow_run_id,
        "currentStep": current_step,
        "changedFiles": changed_files,
        "blockers": result["blockers"],
        "nextActions": next_actions,
        "summaryPath": summary_path,
    }
    write_json(setup / "setup-result.json", setup_result)
    emit(
        {
            "status": result["status"],
            "resultPath": result_path,
            "summaryPath": summary_path,
            "displayMessage": f"运行结果包已生成：请先阅读 `{summary_path}`，机器事实源仍是 `{result_path}`。",
            "nextActionText": "按 summary.md 的下一步处理；需要机器核验时读取 result.json。",
        }
    )
    return 1 if result["status"] == "FAILED_BLOCKED" else 0


def list_subcommands(_args: argparse.Namespace) -> int:
    emit(
        {
            "status": "OK",
            "skill": "target-repo-setup",
            "implemented": IMPLEMENTED_SUBCOMMANDS,
            "writes": [
                ".nucleus/runs/<workflowRunId>/**",
                "AGENTS.md managed block after approval",
                ".nucleus/context/ .nucleus/runs/ .nucleus/tests/ docs/features/ tests/ after approval",
                "docs/features/**/feature.md and tests/** skeleton after approval",
            ],
        }
    )
    return 0


def add_common(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument("--repo-root", required=True)
    subparser.add_argument("--workflow-run-id", required=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nucleus V2 Target Repo Setup runtime.")
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    item = subparsers.add_parser("list-subcommands", help="列出已实现能力。")
    item.set_defaults(func=list_subcommands)

    item = subparsers.add_parser("run-preflight", help="执行目标仓库只读检查。")
    item.add_argument("--repo-root", required=True)
    item.add_argument("--output", required=True)
    item.set_defaults(func=run_preflight)

    item = subparsers.add_parser("normalize-preflight", help="归一化目标仓库只读检查报告。")
    add_common(item)
    item.add_argument("--preflight-report", required=True)
    item.set_defaults(func=normalize_preflight)

    for name, func in (
        ("build-plan", build_plan),
        ("check-boundary", check_boundary),
        ("build-candidates", build_candidates),
        ("build-result", build_result),
        ("write-managed-block", write_managed_block),
        ("init-assets", init_assets),
    ):
        item = subparsers.add_parser(name)
        add_common(item)
        item.set_defaults(func=func)

    item = subparsers.add_parser("resolve-approval", help="校验已完成 setup-plan-review.subagentPreReview 且材料可提交人工审查后的人工审批事实。")
    add_common(item)
    item.add_argument("--approval", required=True)
    item.set_defaults(func=resolve_approval)

    for name, kind, scope, report_name in (
        ("promote-feature-skeleton", "feature", "promote-feature", "feature-promotion-report.json"),
        ("promote-test-skeleton", "test", "promote-test", "test-promotion-report.json"),
    ):
        item = subparsers.add_parser(name)
        add_common(item)
        item.add_argument("--candidate-id")
        item.add_argument("--candidate-file")
        item.set_defaults(func=lambda args, k=kind, s=scope, r=report_name: promote_candidate(args, k, s, r))

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except SetupError as err:
        if hasattr(args, "repo_root") and hasattr(args, "workflow_run_id"):
            try:
                repo_root = resolve_repo_root(args.repo_root)
                report_name = {
                    "write-managed-block": "managed-block-write-report.json",
                    "init-assets": "asset-initializer-report.json",
                    "promote-feature-skeleton": "feature-promotion-report.json",
                    "promote-test-skeleton": "test-promotion-report.json",
                    "check-boundary": "boundary-gate.json",
                    "resolve-approval": "approval-gate.json",
                }.get(args.subcommand)
                if report_name:
                    write_blocked_report(repo_root, args.workflow_run_id, report_name, err)
            except Exception:
                pass
        emit({"status": "BLOCKED", "code": err.code, "message": str(err), "evidence": err.evidence})
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
