#!/usr/bin/env python3
"""approved-write session binding runtime for packaged Nucleus Skills."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


SKILLS_ROOT = Path(__file__).resolve().parents[2]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import context as context_helpers, schemas, session_binding  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError  # noqa: E402
from _shared.nucleus_runtime.paths import safe_repo_root  # noqa: E402


def print_json(data: dict) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def stdout_blocked(code: str, message: str, evidence: list[str]) -> int:
    print_json(session_binding.stdout_blocked_payload(code, message, evidence))
    return 2


def safe_context(path_value: str) -> tuple[dict | None, Path | None, int | None]:
    path = Path(path_value)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    try:
        return context_helpers.load_context(path), path, None
    except (OSError, json.JSONDecodeError, RunnerError) as error:
        return None, path, stdout_blocked("SCHEMA_VALIDATION_FAILED", f"context 无法读取或校验: {error}", [str(path)])


def collect_command(args: argparse.Namespace) -> int:
    try:
        repo_root = safe_repo_root(args.repo_root)
    except RunnerError as error:
        return stdout_blocked(error.code, error.message, [args.repo_root])
    context, _context_path, exit_code = safe_context(args.context)
    if context is None:
        return int(exit_code)
    try:
        report, path = session_binding.collect_report(
            repo_root=repo_root,
            context=context,
            provider_policy=args.provider_policy,
            explicit_session_json=args.explicit_session_json,
            codex_json_event=args.codex_json_event,
            host_event_json=args.host_event_json,
            env=os.environ,
        )
        schemas.write_json(path, report)
        print_json({"status": report["bindingStatus"], "reportPath": path.relative_to(repo_root).as_posix()})
        return 1 if report.get("blockers") else 0
    except RunnerError as error:
        return stdout_blocked(error.code, error.message, [str(context.get("workflowRunId", ""))])
    except OSError as error:
        return stdout_blocked(
            "RUNNER_WRITE_BOUNDARY_VIOLATION",
            f"session-binding report 写入失败: {error}",
            [str(context.get("workflowRunId", ""))],
        )


def freeze_command(args: argparse.Namespace) -> int:
    try:
        repo_root = safe_repo_root(args.repo_root)
    except RunnerError as error:
        return stdout_blocked(error.code, error.message, [args.repo_root])
    context, _context_path, exit_code = safe_context(args.context)
    if context is None:
        return int(exit_code)
    report_path = Path(args.session_binding_report)
    if not report_path.is_absolute():
        report_path = (Path.cwd() / report_path).resolve()
    try:
        expected = session_binding.report_path(repo_root, str(context["workflowRunId"]))
        if report_path.resolve() != expected.resolve():
            raise RunnerError("SCHEMA_VALIDATION_FAILED", f"session-binding report path 必须是 {expected}")
        report = session_binding.load_json_object(report_path)
        report = session_binding.freeze_report(report=report, reason=args.reason)
        schemas.write_json(report_path, report)
        print_json({"status": report["bindingStatus"], "reportPath": report_path.relative_to(repo_root).as_posix()})
        return 1 if report.get("blockers") else 0
    except (OSError, json.JSONDecodeError, RunnerError) as error:
        return stdout_blocked("SESSION_TRANSCRIPT_HASH_UNAVAILABLE", f"freeze 失败: {error}", [str(report_path)])


def validate_report_command(args: argparse.Namespace) -> int:
    report_path = Path(args.report)
    if not report_path.is_absolute():
        report_path = (Path.cwd() / report_path).resolve()
    try:
        report = session_binding.load_json_object(report_path)
        session_binding.validate_report(report)
        print_json({"status": "passed", "report": str(report_path)})
        return 0
    except (OSError, json.JSONDecodeError, RunnerError) as error:
        return stdout_blocked("SCHEMA_VALIDATION_FAILED", f"session-binding report 无效: {error}", [str(report_path)])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Nucleus session binding approved-write runtime")
    subcommands = parser.add_subparsers(dest="command", required=True)

    collect = subcommands.add_parser("collect")
    collect.add_argument("--repo-root", required=True)
    collect.add_argument("--context", required=True)
    collect.add_argument("--provider-policy", choices=("auto", "codex", "claude-code"), default="auto")
    collect.add_argument("--host-event-json")
    collect.add_argument("--codex-json-event")
    collect.add_argument("--explicit-session-json")
    collect.set_defaults(func=collect_command)

    freeze = subcommands.add_parser("freeze")
    freeze.add_argument("--repo-root", required=True)
    freeze.add_argument("--context", required=True)
    freeze.add_argument("--session-binding-report", required=True)
    freeze.add_argument("--reason", choices=("completed", "cancelled", "pms-freeze-requested"), required=True)
    freeze.set_defaults(func=freeze_command)

    validate_report = subcommands.add_parser("validate-report")
    validate_report.add_argument("--report", required=True)
    validate_report.set_defaults(func=validate_report_command)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
