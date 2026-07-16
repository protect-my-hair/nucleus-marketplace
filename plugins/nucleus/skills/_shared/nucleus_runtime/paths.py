"""Path boundary helpers for packaged Nucleus Skill runtime."""

from __future__ import annotations

from pathlib import Path, PurePosixPath

from .blockers import RunnerError
from . import run_id


def relative_run_path(workflow_run_id: str, filename: str) -> str:
    run_id.validate_run_or_diagnostic_id(workflow_run_id)
    return f".nucleus/runs/{workflow_run_id}/{filename}"


def _reject_symlink_boundary(repo_root: Path, workflow_run_id: str, base: str) -> None:
    labels = (
        (repo_root / ".nucleus", ".nucleus"),
        (repo_root / ".nucleus" / base, f".nucleus/{base}"),
        (repo_root / ".nucleus" / base / workflow_run_id, f".nucleus/{base}/{workflow_run_id}"),
    )
    for path, label in labels:
        if path.is_symlink():
            raise RunnerError(
                "RUNNER_WRITE_BOUNDARY_VIOLATION",
                f"{label} 不能是 symlink，runtime 拒绝写入以避免仓库越界: {path}",
            )


def _resolve_under_repo(repo_root: Path, relative_path: PurePosixPath) -> Path:
    resolved_repo_root = repo_root.resolve()
    path = repo_root.joinpath(*relative_path.parts)
    resolved_path = path.resolve()
    if not resolved_path.is_relative_to(resolved_repo_root):
        raise RunnerError(
            "COMMAND_POLICY_VIOLATION",
            f"路径解析后越界 repo root: {relative_path}",
        )
    return path


def resolve_report_path(repo_root: Path, workflow_run_id: str, path_value: str) -> tuple[str, Path]:
    run_id.validate_run_or_diagnostic_id(workflow_run_id)
    path_text = path_value.replace("<workflowRunId>", workflow_run_id)
    relative_path = PurePosixPath(path_text)
    if relative_path.is_absolute():
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"reportPath 必须是相对路径: {path_text}")
    if ".." in relative_path.parts:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"reportPath 不允许包含 ..: {path_text}")

    allowed_prefixes = (
        PurePosixPath(".nucleus") / "runs" / workflow_run_id,
        PurePosixPath(".nucleus") / "tests" / workflow_run_id,
    )
    matched_prefix: PurePosixPath | None = None
    for prefix in allowed_prefixes:
        if len(relative_path.parts) > len(prefix.parts) and relative_path.parts[: len(prefix.parts)] == prefix.parts:
            matched_prefix = prefix
            break
    if matched_prefix is None:
        raise RunnerError(
            "COMMAND_POLICY_VIOLATION",
            f"reportPath 必须位于 .nucleus/runs/{workflow_run_id}/** 或 .nucleus/tests/{workflow_run_id}/**: {path_text}",
        )

    _reject_symlink_boundary(repo_root, workflow_run_id, matched_prefix.parts[1])
    return path_text, _resolve_under_repo(repo_root, relative_path)


def resolve_result_path(repo_root: Path, workflow_run_id: str) -> Path:
    run_id.validate_run_or_diagnostic_id(workflow_run_id)
    _reject_symlink_boundary(repo_root, workflow_run_id, "runs")
    relative_path = PurePosixPath(".nucleus") / "runs" / workflow_run_id / "result.json"
    return _resolve_under_repo(repo_root, relative_path)


def resolve_context_path(repo_root: Path, workflow_run_id: str) -> Path:
    run_id.validate_formal_workflow_run_id(workflow_run_id)
    relative_path = PurePosixPath(".nucleus") / "context" / f"{workflow_run_id}.json"
    return _resolve_under_repo(repo_root, relative_path)


def safe_repo_root(value: str) -> Path:
    repo_root = Path(value).expanduser().resolve()
    if not repo_root.is_dir():
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"repo root 不存在或不是目录: {value}")
    if not (repo_root / "AGENTS.md").is_file():
        raise RunnerError("SCHEMA_VALIDATION_FAILED", f"repo root 缺少 AGENTS.md，无法确认仓库规则: {repo_root}")
    return repo_root
