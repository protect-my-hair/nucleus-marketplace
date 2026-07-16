"""Packaged dirty worktree inspector for Nucleus Skill runtime."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from .asset_boundary import canonical_relative_path


@dataclass(frozen=True)
class DirtyInspection:
    git_available: bool
    checked_paths: list[str]
    dirty_tracked_paths: list[str]


def _run_git(repo_root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo_root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )


def inspect_tracked_dirty_paths(repo_root: Path, planned_paths: list[str]) -> DirtyInspection:
    inside = _run_git(repo_root, ["rev-parse", "--is-inside-work-tree"])
    checked = [canonical_relative_path(path) for path in planned_paths]
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        return DirtyInspection(git_available=False, checked_paths=checked, dirty_tracked_paths=[])

    dirty: list[str] = []
    for path in checked:
        status = _run_git(repo_root, ["status", "--porcelain=v1", "--", path])
        if status.returncode != 0:
            continue
        for line in status.stdout.splitlines():
            if not line or line.startswith("??"):
                continue
            dirty.append(path)
            break
    return DirtyInspection(git_available=True, checked_paths=checked, dirty_tracked_paths=sorted(set(dirty)))
