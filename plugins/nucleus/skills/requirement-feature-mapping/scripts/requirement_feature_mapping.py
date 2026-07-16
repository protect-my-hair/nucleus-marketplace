#!/usr/bin/env python3
"""baseline requirement-feature-mapping runtime for packaged Nucleus Skills."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import asset_boundary, context as context_helpers, paths, result, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError, make_blocker  # noqa: E402


CANDIDATE_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-requirement-feature-mapping-candidate.schema.json"
LEGACY_PREFIXES = (".autocode/", ".claude/notepads/", "docs/bugfix/")


def stdout_blocked_payload(code: str, message: str, evidence: list[str]) -> int:
    payload = {
        "schemaVersion": "nucleus.blocked.v1",
        "status": "FAILED_BLOCKED",
        "errorPolicy": "ALERT_AND_BLOCK",
        "blockers": [
            make_blocker(
                code=code,
                message=message,
                impact="无法确认目标仓库边界，runtime 不写入任何目标仓库文件。",
                evidence=evidence,
                recovery="确认 repo root、AGENTS.md 和显式 context 后重新运行。",
                owner_role="developer",
            )
        ],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 2


def safe_repo_or_stdout(repo_root_value: str) -> tuple[Path | None, int | None]:
    try:
        return paths.safe_repo_root(repo_root_value), None
    except RunnerError as error:
        return None, stdout_blocked_payload(error.code, error.message, [repo_root_value])


def relative_to_repo(repo_root: Path, path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径不在 repo root 内: {path}") from None


def resolve_context_path(repo_root: Path, value: str) -> tuple[str, Path]:
    path = Path(value)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    relative = relative_to_repo(repo_root, path)
    return relative, path


def safe_relative_path(path_value: str) -> PurePosixPath:
    relative = PurePosixPath(path_value)
    if relative.is_absolute() or ".." in relative.parts:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径必须是安全相对路径: {path_value}")
    canonical = PurePosixPath(*relative.parts)
    text = canonical.as_posix()
    if any(text == prefix.rstrip("/") or text.startswith(prefix) for prefix in LEGACY_PREFIXES):
        raise RunnerError("LEGACY_PATH_RISK", f"路径命中 legacy risk path: {text}")
    return canonical


def resolve_safe_relative(repo_root: Path, path_value: str) -> Path:
    relative = safe_relative_path(path_value)
    resolved_repo = repo_root.resolve()
    resolved = repo_root.joinpath(*relative.parts).resolve()
    if not resolved.is_relative_to(resolved_repo):
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径解析后越界 repo root: {path_value}")
    return repo_root.joinpath(*relative.parts)


def report_path(repo_root: Path, workflow_run_id: str, filename: str) -> tuple[str, Path]:
    return paths.resolve_report_path(repo_root, workflow_run_id, paths.relative_run_path(workflow_run_id, filename))


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def hash_file(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    text = data.decode("utf-8", errors="replace")
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "summary": first_content_line(text),
    }


def first_content_line(text: str) -> str:
    return next((line.strip().lstrip("# ").strip() for line in text.splitlines() if line.strip()), "")[:180]


def slug(value: str) -> str:
    tokens = re.findall(r"[a-zA-Z0-9]+", value.lower())
    return "-".join(tokens[:5]) or "candidate-feature"


def requirement_artifacts(context: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in context.get("inputArtifacts", []):
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        kind = str(item.get("kind", ""))
        if isinstance(path, str) and (path.startswith("docs/requirement/") or kind.startswith("requirement-")):
            items.append(item)
    requirement = context.get("requirement") if isinstance(context.get("requirement"), dict) else {}
    artifacts = requirement.get("artifacts") if isinstance(requirement.get("artifacts"), dict) else {}
    solution_path = artifacts.get("solution")
    if not items and isinstance(solution_path, str):
        items.append(
            {
                "kind": "requirement-solution",
                "path": solution_path,
                "required": True,
                "readPolicy": "read-only",
            }
        )
    return items


def standalone_statement(context: dict[str, Any]) -> str | None:
    standalone = context.get("standalone") if isinstance(context.get("standalone"), dict) else {}
    value = standalone.get("problemStatement") or context.get("problemStatement")
    return value if isinstance(value, str) and value.strip() else None


def read_requirement_input(repo_root: Path, context: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any], list[dict[str, Any]]]:
    blockers: list[dict[str, Any]] = []
    mode = context.get("mode")
    artifacts = requirement_artifacts(context)
    evidence: dict[str, Any] = {
        "workflowRunId": context["workflowRunId"],
        "mode": mode,
        "status": "blocked",
        "artifacts": [],
        "standaloneProblemStatement": False,
    }

    if artifacts:
        artifact = artifacts[0]
        path_value = artifact.get("path")
        read_policy = artifact.get("readPolicy")
        if not isinstance(path_value, str) or not path_value.startswith("docs/requirement/"):
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "requirement artifact 必须位于 docs/requirement/**", [str(path_value)]))
            return None, evidence, blockers
        if read_policy != "read-only":
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "requirement artifact readPolicy 必须是 read-only", [path_value]))
            return None, evidence, blockers
        path = resolve_safe_relative(repo_root, path_value)
        if not path.is_file():
            blockers.append(blocker("RELATED_ASSET_MISSING", "required requirement artifact 不存在", [path_value]))
            return None, evidence, blockers
        text = path.read_text(encoding="utf-8", errors="replace")
        item = {
            "kind": str(artifact.get("kind", "requirement-artifact")),
            "source": path_value,
            "readPolicy": "read-only",
            **hash_file(path),
        }
        evidence["artifacts"].append(item)
        evidence["status"] = "passed"
        return {"input": item, "text": text}, evidence, blockers

    statement = standalone_statement(context)
    if mode == "standalone-assistant" and statement:
        item = {
            "kind": "standalone-problem-statement",
            "source": "context.standalone.problemStatement",
            "readPolicy": "read-only",
            "sha256": hash_text(statement),
            "bytes": len(statement.encode("utf-8")),
        }
        evidence["standaloneProblemStatement"] = True
        evidence["status"] = "passed"
        return {"input": item, "text": statement}, evidence, blockers

    blockers.append(
        blocker(
            "RELATED_ASSET_MISSING",
            "缺 requirement artifact，且 standalone problem statement 不存在",
            ["inputArtifacts", "requirement.artifacts.solution", "standalone.problemStatement"],
        )
    )
    return None, evidence, blockers


def scan_features(repo_root: Path, workflow_run_id: str) -> dict[str, Any]:
    paths_found: list[str] = []
    features_root = repo_root / "docs" / "features"
    if features_root.is_dir():
        for path in sorted(features_root.rglob("feature.md")):
            relative = relative_to_repo(repo_root, path)
            if relative.startswith("docs/features/") and not any(relative.startswith(prefix) for prefix in LEGACY_PREFIXES):
                paths_found.append(relative)
    return {
        "workflowRunId": workflow_run_id,
        "status": "passed",
        "scannedPaths": paths_found,
        "candidateCount": len(paths_found),
    }


def build_candidate(context: dict[str, Any], context_rel: str, requirement: dict[str, Any], feature_scan: dict[str, Any]) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    text = str(requirement["text"])
    title = first_content_line(text) or "Requirement candidate"
    scanned = feature_scan["scannedPaths"]
    first_feature = scanned[0] if scanned else f"docs/features/candidate/{slug(title)}/feature.md"
    action = "extend-existing" if scanned else "create-candidate-feature"
    match_type = "partial" if scanned else "none"
    matches = [
        {
            "featurePath": first_feature,
            "matchType": match_type,
            "reason": "baseline uses deterministic scan evidence only; `mapping-candidate-review.subagentPreReview` must conclude 材料可提交人工审查 before human review confirms semantic fit.",
        }
    ]
    return {
        "schemaVersion": "nucleus.requirement-feature-mapping-candidate.v1",
        "workflowRunId": workflow_run_id,
        "candidateOnly": True,
        "reviewRequired": True,
        "sourceContextPath": context_rel,
        "requirementInput": requirement["input"],
        "requirementSummary": {
            "title": title,
            "problem": first_content_line(text) or "Explicit requirement input requires feature mapping.",
            "desiredOutcome": "Generate a candidate-only mapping for subagentPreReview; 材料可提交人工审查后再进入 human review.",
        },
        "featureScan": {
            "scannedPaths": scanned,
            "candidateCount": len(scanned),
        },
        "featureMatches": matches,
        "featureGaps": ["subagentPreReview must conclude 材料可提交人工审查 before a human reviewer confirms whether the candidate maps to an existing or new feature leaf."],
        "featureDeltaProposal": {
            "action": action,
            "candidateFeaturePath": first_feature,
            "rationale": "baseline does not create formal feature docs; it proposes the safest review target.",
        },
        "candidateFeaturePath": first_feature,
        "clarificationQuestions": ["Does the requirement introduce a new product capability or extend an existing feature leaf?"],
        "reviewChecklist": [
            "Confirm candidateFeaturePath before any docs/features/** write.",
            "Confirm no docs/requirement/** write is planned by this workflow.",
        ],
        "nonFacts": ["This is a candidate mapping, not a formal feature tree update."],
    }


def build_markdown(candidate: dict[str, Any]) -> str:
    matches = "\n".join(f"- `{item['featurePath']}`: {item['reason']}" for item in candidate["featureMatches"])
    return (
        "# Requirement Feature Mapping Candidate\n\n"
        f"- Workflow run: `{candidate['workflowRunId']}`\n"
        f"- Candidate feature path: `{candidate['candidateFeaturePath']}`\n"
        "- Candidate only: true\n"
        "- Review required: true\n\n"
        "## Feature Matches\n\n"
        f"{matches or '- No existing feature matched.'}\n\n"
        "This candidate does not write `docs/features/**` or `docs/requirement/**`.\n"
    )


def quality_gate(name: str, status: str, report_path_value: str, summary: str) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "command": None,
        "reportPath": report_path_value,
        "summary": summary,
        "blocking": True,
        "critical": True,
        "approvalFactId": None,
    }


def blocker(code: str, message: str, evidence: list[str]) -> dict[str, Any]:
    return make_blocker(
        code=code,
        message=message,
        impact="需求特性化候选缺少可信输入或越过写入边界，workflow 必须阻塞。",
        evidence=evidence,
        recovery="修复 context、路径或输入产物后重新运行 mapping。",
        owner_role="developer",
    )


def write_result(
    *,
    repo_root: Path,
    context: dict[str, Any],
    context_rel: str,
    status: str,
    gates: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
    artifact_status: dict[str, str],
    summary: str,
) -> None:
    workflow_run_id = str(context["workflowRunId"])
    now = result.now_iso()
    package = result.make_result(
        context=context,
        context_path=Path(context_rel),
        status=status,
        started_at=now,
        finished_at=now,
        quality_gates=gates,
        blockers=blockers,
        current_step="requirement-feature-mapping",
        artifact_status=result.with_result_written(artifact_status),
        blocked_history=result.make_blocked_history("requirement-feature-mapping", blockers[0]["code"], now) if blockers else [],
        resume_policy="rerun-requirement-feature-mapping-after-fix" if blockers else "resume-after-subagent-pre-review-and-human-review",
        summary=summary,
        next_actions=[
            "先按 `mapping-candidate-review.subagentPreReview` 调度子代理预审 requirement-feature-mapping-candidate；材料可提交人工审查后，再请求人工评审；评审通过前不得提升正式特性。"
        ] if not blockers else ["Fix blockers and rerun mapping."],
        human_review_reason=(
            f"{summary} 先按 `mapping-candidate-review.subagentPreReview` 预审，材料可提交人工审查后再请求人工评审。"
            if not blockers
            else summary
        ),
        human_review_type="requirement-feature-mapping-review",
    )
    schemas.write_json(paths.resolve_result_path(repo_root, workflow_run_id), package)


def map_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    try:
        context_rel, context_path = resolve_context_path(repo_root, args.context)
        data = context_helpers.load_context(context_path)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [args.context])

    workflow_run_id = str(data["workflowRunId"])
    blockers: list[dict[str, Any]] = []
    gates: list[dict[str, Any]] = []
    artifact_status: dict[str, str] = {}

    try:
        requirement, requirement_evidence, requirement_blockers = read_requirement_input(repo_root, data)
        blockers.extend(requirement_blockers)
        requirement_rel, requirement_path = report_path(repo_root, workflow_run_id, "requirement-read-evidence.json")
        schemas.write_json(requirement_path, requirement_evidence)
        artifact_status["requirement-read-evidence"] = "written"

        feature_scan = scan_features(repo_root, workflow_run_id)
        feature_scan_rel, feature_scan_path = report_path(repo_root, workflow_run_id, "feature-scan-evidence.json")
        schemas.write_json(feature_scan_path, feature_scan)
        artifact_status["feature-scan-evidence"] = "written"

        asset_gate, asset_blockers, asset_report = asset_boundary.evaluate_planned_writes(
            data,
            allow_requirement_write_override=False,
        )
        blockers.extend(asset_blockers)
        asset_rel, asset_path = report_path(repo_root, workflow_run_id, "asset-boundary-gate.json")
        asset_gate["reportPath"] = asset_rel
        schemas.write_json(asset_path, asset_report)
        gates.append(asset_gate)

        if blockers or requirement is None:
            gate_rel, gate_path = report_path(repo_root, workflow_run_id, "mapping-review-gate.json")
            gate = quality_gate("mapping-review", "blocked", gate_rel, "mapping blocked before candidate generation")
            schemas.write_json(gate_path, {"gate": gate, "blockers": blockers})
            gates.append(gate)
            artifact_status["mapping-review-gate"] = "blocked"
            _, blockers_path = report_path(repo_root, workflow_run_id, "blockers.json")
            schemas.write_json(blockers_path, {"blockers": blockers})
            write_result(
                repo_root=repo_root,
                context=data,
                context_rel=context_rel,
                status="FAILED_BLOCKED",
                gates=gates,
                blockers=blockers,
                artifact_status=artifact_status,
                summary="requirement-feature-mapping blocked; candidate was not safe to generate.",
            )
            return 1

        candidate = build_candidate(data, context_rel, requirement, feature_scan)
        schemas.validate_schema(CANDIDATE_SCHEMA, candidate, "requirement-feature-mapping-candidate")
        candidate_rel, candidate_path = report_path(repo_root, workflow_run_id, "requirement-feature-mapping-candidate.json")
        schemas.write_json(candidate_path, candidate)
        md_rel, md_path = report_path(repo_root, workflow_run_id, "requirement-feature-mapping-candidate.md")
        write_text(md_path, build_markdown(candidate))
        artifact_status["requirement-feature-mapping-candidate-json"] = "written"
        artifact_status["requirement-feature-mapping-candidate-md"] = "written"

        gate_rel, gate_path = report_path(repo_root, workflow_run_id, "mapping-review-gate.json")
        gate = quality_gate(
            "mapping-review",
            "pending",
            gate_rel,
            "mapping candidate schema passed; subagentPreReview must conclude 材料可提交人工审查 before human review",
        )
        schemas.write_json(gate_path, {"gate": gate, "artifacts": [requirement_rel, feature_scan_rel, candidate_rel, md_rel]})
        gates.append(gate)
        artifact_status["mapping-review-gate"] = "pending"
        write_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="NEEDS_HUMAN_REVIEW",
            gates=gates,
            blockers=[],
            artifact_status=artifact_status,
            summary="requirement-feature-mapping generated candidate-only output; `mapping-candidate-review.subagentPreReview` must conclude 材料可提交人工审查 before human review.",
        )
        return 0
    except RunnerError as error:
        mapped = blocker(error.code, error.message, [context_rel])
        gate_rel, gate_path = report_path(repo_root, workflow_run_id, "mapping-review-gate.json")
        gate = quality_gate("mapping-review", "blocked", gate_rel, error.message)
        schemas.write_json(gate_path, {"gate": gate, "blockers": [mapped]})
        write_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="FAILED_BLOCKED",
            gates=[*gates, gate],
            blockers=[mapped],
            artifact_status={**artifact_status, "mapping-review-gate": "blocked"},
            summary="requirement-feature-mapping blocked by runtime validation.",
        )
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate candidate-only requirement feature mapping artifacts.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    map_parser = subparsers.add_parser("map", help="Generate mapping candidate and result package.")
    map_parser.add_argument("--repo-root", required=True)
    map_parser.add_argument("--context", required=True)
    map_parser.set_defaults(func=map_command)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
