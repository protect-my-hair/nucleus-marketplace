#!/usr/bin/env python3
"""Validate Nucleus multi-review report evidence."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import paths, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError  # noqa: E402


REPORT_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-multi-review-report.schema.json"
FEATURE_COMPLETION_DOMAINS = {
    "code-review",
    "design-consistency",
    "plan-satisfaction",
    "spec-compliance",
    "ui-design-conformance",
    "evidence-coverage",
}
FEATURE_COMPLETION_ARTIFACT_SUFFIXES = {
    "spec anchor": "/spec-anchor.json",
    "development specs evidence": "/development-specs-evidence.json",
    "UI design evidence": "/ui-design-evidence.json",
    "spec compliance evidence": "/feature-development/spec-compliance-evidence.json",
}


class SemanticError(Exception):
    pass


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def safe_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    return path


def validate_semantics(report: dict[str, Any]) -> None:
    for key in ("humanApprovalClaimed", "prReviewApprovalClaimed", "mergeApprovalClaimed", "releaseApprovalClaimed"):
        if report.get(key) is not False:
            raise SemanticError(f"review report cannot claim {key}")
    severities = {finding.get("severity") for finding in report.get("findings", []) if isinstance(finding, dict)}
    if "blocking" in severities and report["status"] in {"passed", "passed-with-findings"}:
        raise SemanticError("blocking findings cannot be marked passed")
    if report["reviewDomain"] == "feature-completion":
        covered = set(report.get("requiredDomainsCovered", []))
        missing = FEATURE_COMPLETION_DOMAINS - covered
        if missing:
            raise SemanticError(f"feature-completion review missing domains: {', '.join(sorted(missing))}")
        reviewed_paths = {
            item.get("path")
            for item in report.get("reviewedArtifacts", [])
            if isinstance(item, dict) and isinstance(item.get("path"), str)
        }
        missing_artifacts = [
            label
            for label, suffix in FEATURE_COMPLETION_ARTIFACT_SUFFIXES.items()
            if not any(path.endswith(suffix) for path in reviewed_paths)
        ]
        if missing_artifacts:
            raise SemanticError(f"feature-completion review missing reviewed artifacts: {', '.join(missing_artifacts)}")
    remediation = report["remediation"]
    recheck = report["recheck"]
    if remediation["required"] and remediation["completed"] and not recheck["completed"]:
        raise SemanticError("completed remediation requires completed recheck")


def validate_report(args: argparse.Namespace) -> int:
    repo_root = paths.safe_repo_root(args.repo_root)
    report_path = safe_path(args.report)
    if not report_path.resolve().is_relative_to(repo_root.resolve()):
        raise RunnerError("COMMAND_POLICY_VIOLATION", "review report path must stay under repo root")
    data = load_json(report_path)
    schemas.validate_schema(REPORT_SCHEMA, data, "multi-review report")
    validate_semantics(data)
    print("OK: multi-review report is valid")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    validate = sub.add_parser("validate")
    validate.add_argument("--repo-root", required=True)
    validate.add_argument("--report", required=True)
    validate.set_defaults(func=validate_report)
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except (RunnerError, SemanticError) as error:
        print(f"FAILED_BLOCKED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
