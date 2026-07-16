"""Read-only worktree and dirty-state helpers for packaged Nucleus Skills."""

from __future__ import annotations

import subprocess
from pathlib import Path, PurePosixPath
from typing import Any

from .blockers import RunnerError


def run_git(repo_root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo_root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
        shell=False,
    )


def safe_relative_path(value: str) -> str:
    rel = PurePosixPath(value.removeprefix("./"))
    if rel.is_absolute() or ".." in rel.parts:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径必须是安全相对路径: {value}")
    return PurePosixPath(*rel.parts).as_posix()


def classify_write_intent(paths: list[str], explicit: str) -> str:
    if explicit != "auto":
        return explicit
    categories: set[str] = set()
    for path in paths:
        text = path.removeprefix("./")
        if text.startswith(".nucleus/runs/"):
            categories.add("run-artifacts-only")
        elif text.startswith("docs/features/"):
            categories.add("docs-features")
        elif text.startswith("tests/") or text.startswith(".nucleus/tests/"):
            categories.add("tests")
        elif text:
            categories.add("source")
    if not categories:
        return "none"
    if categories == {"run-artifacts-only"}:
        return "run-artifacts-only"
    business = categories - {"run-artifacts-only"}
    if len(business) == 1:
        return next(iter(business))
    return "mixed"


def is_business_write_intent(write_intent: str) -> bool:
    return write_intent in {"docs-features", "tests", "source", "mixed"}


def inspect_git(repo_root: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from .blockers import make_blocker

    if run_git(repo_root, ["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        return (
            {
                "topLevel": None,
                "isGitWorktree": False,
                "repositoryKind": "not-git",
                "isLinkedWorktree": False,
                "gitDir": None,
                "commonDir": None,
            },
            [
                make_blocker(
                    code="QUALITY_GATE_FAILED",
                    message="repo-root 不是 git worktree，写操作不能继续。",
                    impact="无法确认 dirty baseline、branch 和 linked worktree 状态。",
                    evidence=[str(repo_root)],
                    recovery="在有效 git worktree 中重新运行，或仅执行 run-artifacts-only。",
                    owner_role="developer",
                )
            ],
        )

    top = run_git(repo_root, ["rev-parse", "--show-toplevel"]).stdout.strip()
    git_dir = run_git(repo_root, ["rev-parse", "--git-dir"]).stdout.strip()
    common_dir = run_git(repo_root, ["rev-parse", "--git-common-dir"]).stdout.strip()
    linked = bool(git_dir and common_dir and git_dir != common_dir)
    return (
        {
            "topLevel": top or str(repo_root),
            "isGitWorktree": True,
            "repositoryKind": "linked-worktree" if linked else "regular-or-main-worktree",
            "isLinkedWorktree": linked,
            "gitDir": git_dir or None,
            "commonDir": common_dir or None,
        },
        [],
    )


def current_branch(repo_root: Path) -> tuple[str | None, bool]:
    branch = run_git(repo_root, ["branch", "--show-current"]).stdout.strip()
    return (branch or None, not bool(branch))


def parse_status_z(raw: str) -> tuple[list[str], list[str]]:
    if not raw:
        return [], []
    tracked: list[str] = []
    untracked: list[str] = []
    entries = [entry for entry in raw.split("\0") if entry]
    index = 0
    while index < len(entries):
        item = entries[index]
        if len(item) < 4:
            index += 1
            continue
        code = item[:2]
        path = item[3:]
        if code == "??":
            untracked.append(path)
        else:
            tracked.append(path)
            if code[0] in {"R", "C"}:
                index += 1
        index += 1
    return tracked, untracked


def dirty_state(repo_root: Path, planned_paths: list[str]) -> dict[str, Any]:
    proc = run_git(repo_root, ["status", "--porcelain=v1", "-z"])
    tracked, untracked = parse_status_z(proc.stdout if proc.returncode == 0 else "")
    planned = [path.removeprefix("./") for path in planned_paths]
    planned_hits = sorted(path for path in tracked + untracked if any(path == item or path.startswith(f"{item.rstrip('/')}/") for item in planned))
    samples = sorted((tracked + untracked)[:20])
    return {
        "tracked": sorted(tracked),
        "untracked": sorted(untracked),
        "plannedWriteHits": planned_hits,
        "samples": samples,
    }


def parse_worktree_list(raw: str) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    current: dict[str, Any] = {}
    for line in raw.splitlines():
        if not line.strip():
            if current:
                result.append(current)
                current = {}
            continue
        if line.startswith("worktree "):
            current["path"] = line.removeprefix("worktree ")
        elif line.startswith("HEAD "):
            current["head"] = line.removeprefix("HEAD ")
        elif line.startswith("branch "):
            current["branch"] = line.removeprefix("branch refs/heads/")
        elif line == "detached":
            current["detached"] = True
        elif line.startswith("locked"):
            current["locked"] = True
    if current:
        result.append(current)
    return result


def worktrees(repo_root: Path) -> list[dict[str, Any]]:
    proc = run_git(repo_root, ["worktree", "list", "--porcelain"])
    if proc.returncode != 0:
        return []
    return parse_worktree_list(proc.stdout)


def submodule_state(repo_root: Path) -> dict[str, Any]:
    proc = run_git(repo_root, ["submodule", "status", "--recursive"])
    if proc.returncode != 0:
        return {"status": "unavailable", "dirty": []}
    dirty = [line for line in proc.stdout.splitlines() if line.startswith(("+", "-", "U"))]
    return {"status": "dirty" if dirty else "clean", "dirty": dirty[:20]}
