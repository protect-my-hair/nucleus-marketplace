#!/usr/bin/env python3
"""baseline feature-doc-design runtime for packaged Nucleus Skills."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path, PurePosixPath
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import asset_boundary, context as context_helpers, paths, result, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError, make_blocker  # noqa: E402


MANIFEST_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-feature-doc-design-manifest.schema.json"
MAPPING_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-requirement-feature-mapping-candidate.schema.json"
LEGACY_PREFIXES = (".autocode/", ".claude/notepads/", "docs/bugfix/")
MANAGED_BLOCK_START = "<!-- Nucleus:feature-doc-design:start -->"
MANAGED_BLOCK_END = "<!-- Nucleus:feature-doc-design:end -->"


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
    return relative_to_repo(repo_root, path), path


def safe_relative(path_value: str) -> PurePosixPath:
    relative = PurePosixPath(path_value)
    if relative.is_absolute() or ".." in relative.parts:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径必须是安全相对路径: {path_value}")
    text = PurePosixPath(*relative.parts).as_posix()
    if any(text == prefix.rstrip("/") or text.startswith(prefix) for prefix in LEGACY_PREFIXES):
        raise RunnerError("LEGACY_PATH_RISK", f"路径命中 legacy risk path: {text}")
    return PurePosixPath(text)


def resolve_safe_relative(repo_root: Path, path_value: str) -> Path:
    relative = safe_relative(path_value)
    resolved = repo_root.joinpath(*relative.parts).resolve()
    if not resolved.is_relative_to(repo_root.resolve()):
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径解析后越界 repo root: {path_value}")
    return repo_root.joinpath(*relative.parts)


def report_path(repo_root: Path, workflow_run_id: str, filename: str) -> tuple[str, Path]:
    return paths.resolve_report_path(repo_root, workflow_run_id, paths.relative_run_path(workflow_run_id, filename))


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def is_feature_path(path_value: str) -> bool:
    relative = PurePosixPath(path_value)
    return (
        not relative.is_absolute()
        and ".." not in relative.parts
        and path_value.startswith("docs/features/")
        and path_value.endswith("/feature.md")
    )


def mapping_input_artifact(context: dict[str, Any]) -> dict[str, Any] | None:
    for item in context.get("inputArtifacts", []):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind", ""))
        path = item.get("path")
        if kind == "requirement-feature-mapping-candidate" and isinstance(path, str):
            return item
    return None


def load_mapping_candidate(repo_root: Path, context: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None, list[dict[str, Any]]]:
    artifact = mapping_input_artifact(context)
    if artifact is None:
        return None, None, []
    path_value = artifact.get("path")
    if not isinstance(path_value, str) or not path_value.startswith(".nucleus/runs/"):
        return None, None, [blocker("COMMAND_POLICY_VIOLATION", "mapping candidate path 必须位于 .nucleus/runs/**", [str(path_value)])]
    path = resolve_safe_relative(repo_root, path_value)
    if not path.is_file():
        return None, path_value, [blocker("RELATED_ASSET_MISSING", "mapping candidate 不存在", [path_value])]
    data = schemas.load_json(path)
    schemas.validate_schema(MAPPING_SCHEMA, data, "requirement-feature-mapping-candidate")
    return data, path_value, []


def primary_features(context: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        item
        for item in context.get("features", [])
        if isinstance(item, dict) and item.get("role") == "primary"
    ]


def resolve_feature_target(repo_root: Path, context: dict[str, Any]) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    mapping, mapping_path, mapping_blockers = load_mapping_candidate(repo_root, context)
    if mapping_blockers:
        return None, mapping_blockers
    if mapping is not None:
        candidate_path = mapping.get("candidateFeaturePath")
        if not isinstance(candidate_path, str):
            proposal = mapping.get("featureDeltaProposal") if isinstance(mapping.get("featureDeltaProposal"), dict) else {}
            candidate_path = proposal.get("candidateFeaturePath")
        if not isinstance(candidate_path, str) or not is_feature_path(candidate_path):
            return None, [blocker("SCHEMA_VALIDATION_FAILED", "mapping candidate 缺少合法 candidateFeaturePath", [str(mapping_path)])]
        feature_file = resolve_safe_relative(repo_root, candidate_path)
        return {
            "targetType": "mapping-candidate",
            "featurePath": candidate_path,
            "exists": feature_file.is_file(),
            "sourceMappingCandidatePath": mapping_path,
        }, []

    primaries = primary_features(context)
    if not primaries:
        return None, [blocker("MISSING_PRIMARY_FEATURE", "既没有唯一 primary feature，也没有 mapping candidate", ["features", "inputArtifacts"])]
    if len(primaries) > 1:
        return None, [blocker("SCHEMA_VALIDATION_FAILED", "context 中存在多个 primary feature 且没有 mapping candidate", ["features"])]
    feature_path = primaries[0].get("featurePath")
    if not isinstance(feature_path, str) or not is_feature_path(feature_path):
        return None, [blocker("SCHEMA_VALIDATION_FAILED", "primary featurePath 必须指向 docs/features/**/feature.md", [str(feature_path)])]
    feature_file = resolve_safe_relative(repo_root, feature_path)
    if not feature_file.is_file():
        return None, [blocker("RELATED_ASSET_MISSING", "primary feature 文件不存在；新建特性必须由 mapping candidate 提供 candidateFeaturePath", [feature_path])]
    return {
        "targetType": "existing-primary",
        "featurePath": feature_path,
        "exists": True,
        "sourceMappingCandidatePath": None,
    }, []


def design_path_for(feature_path: str) -> str:
    base = feature_path.removesuffix("/feature.md")
    name = PurePosixPath(base).name or "feature"
    return f"{base}/design/{name}-design.md"


def managed_block(context: dict[str, Any], target: dict[str, Any]) -> str:
    requirement = context.get("requirement") if isinstance(context.get("requirement"), dict) else {}
    requirement_title = str(requirement.get("title") or "未提供")
    requirement_id = str(requirement.get("requirementId") or "未提供")
    feature_name = PurePosixPath(str(target["featurePath"])).parent.name
    return (
        f"{MANAGED_BLOCK_START}\n"
        "## Nucleus 待评审特性设计\n\n"
        f"- workflowRunId: `{context['workflowRunId']}`\n"
        f"- 关联需求: `{requirement_id}` {requirement_title}\n"
        "- 写入说明: 本段由 Nucleus 写入 `docs/features/**`，可通过 Git diff、PR/MR 修改后确认；评审状态以本次运行的 write-manifest 与 result 为准。\n\n"
        "### 能力边界\n\n"
        f"- 描述 `{feature_name}` 作为产品特性应提供的用户可见能力。\n"
        "- 不在本节点写实施计划、源码、测试或发布结论。\n\n"
        "### 验收关注点\n\n"
        "- 特性路径和父级分类是否符合现有特性树。\n"
        "- 能力边界是否只描述产品能力，没有混入实现计划。\n"
        "- 缺少事实源的口径是否明确标注为待补充或暂无数据。\n"
        f"{MANAGED_BLOCK_END}\n"
    )


def upsert_managed_block(original: str, block: str) -> str:
    if MANAGED_BLOCK_START in original and MANAGED_BLOCK_END in original:
        before, rest = original.split(MANAGED_BLOCK_START, 1)
        _, after = rest.split(MANAGED_BLOCK_END, 1)
        return before.rstrip() + "\n\n" + block.rstrip() + "\n" + after
    separator = "\n\n" if original.strip() else ""
    return original.rstrip() + separator + block


def new_feature_doc(context: dict[str, Any], target: dict[str, Any]) -> str:
    feature_name = PurePosixPath(str(target["featurePath"])).parent.name.replace("-", " ")
    return f"# {feature_name}\n\n{managed_block(context, target)}"


def design_doc_content(context: dict[str, Any], target: dict[str, Any]) -> str:
    return (
        "# 特性设计说明\n\n"
        f"- workflowRunId: `{context['workflowRunId']}`\n"
        f"- featurePath: `{target['featurePath']}`\n\n"
        "## 设计边界\n\n"
        "本文件记录特性设计判断，不记录实施计划、代码变更计划或测试执行结论。\n\n"
        "## 待评审问题\n\n"
        "- 特性文档是否落在正确的 L1/L2/L3/L4 目录。\n"
        "- 能力边界是否能支撑后续开发计划。\n"
        "- 仍缺失的事实源是否已明确标注。\n"
    )


def write_feature_docs(repo_root: Path, context: dict[str, Any], target: dict[str, Any]) -> list[dict[str, Any]]:
    feature_rel = str(target["featurePath"])
    design_rel = design_path_for(feature_rel)
    feature_path = resolve_safe_relative(repo_root, feature_rel)
    design_path = resolve_safe_relative(repo_root, design_rel)

    feature_existed = feature_path.is_file()
    old_feature = feature_path.read_text(encoding="utf-8") if feature_existed else ""
    new_feature = upsert_managed_block(old_feature, managed_block(context, target)) if feature_existed else new_feature_doc(context, target)
    write_text(feature_path, new_feature)

    design_existed = design_path.is_file()
    if not design_existed:
        write_text(design_path, design_doc_content(context, target))

    return [
        {
            "path": feature_rel,
            "kind": "feature-doc",
            "operation": "update" if feature_existed else "create",
            "reviewRequired": True,
        },
        {
            "path": design_rel,
            "kind": "feature-design-doc",
            "operation": "unchanged" if design_existed else "create",
            "reviewRequired": True,
        },
    ]


def build_manifest(context: dict[str, Any], context_rel: str, target: dict[str, Any], changed_docs: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schemaVersion": "nucleus.feature-doc-design-manifest.v1",
        "workflowRunId": str(context["workflowRunId"]),
        "reviewRequired": True,
        "sourceContextPath": context_rel,
        "featureTarget": target,
        "changedDocs": changed_docs,
        "reviewChecklist": [
            "先按 `feature-doc-design-review.subagentPreReview` 调度子代理预审 changedDocs 中的 docs/features/** 文档 diff；预审结论为材料可提交人工审查后，再用 Git diff 或 PR/MR 请求人工评审。",
            "确认特性设计评审通过前，不生成实施计划、源码或测试。",
        ],
        "nonFacts": [
            "本 manifest 只记录已写入的待评审 docs/features/** 文档；subagentPreReview 结论为材料可提交人工审查前，不代表人工评审已通过。",
            "本阶段不写 docs/requirement/**、源码、测试、提交、推送或 PR/MR。",
        ],
    }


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
        impact="特性文档待评审写入缺少可信输入或越过写入边界，workflow 必须阻塞。",
        evidence=evidence,
        recovery="修复 context、mapping candidate 或路径后重新运行 feature-doc-design。",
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
    changed_docs: list[dict[str, Any]] | None = None,
) -> None:
    workflow_run_id = str(context["workflowRunId"])
    now = result.now_iso()
    primary_feature_path = None
    features = context.get("features")
    if isinstance(features, list) and features and isinstance(features[0], dict):
        value = features[0].get("featurePath")
        primary_feature_path = value if isinstance(value, str) else None
    if primary_feature_path is None:
        for item in changed_docs or []:
            if str(item.get("kind")) == "feature-doc":
                primary_feature_path = str(item.get("path"))
                break
    package = result.make_result(
        context=context,
        context_path=Path(context_rel),
        status=status,
        started_at=now,
        finished_at=now,
        quality_gates=gates,
        blockers=blockers,
        current_step="feature-doc-design",
        artifact_status=result.with_result_written(artifact_status),
        blocked_history=result.make_blocked_history("feature-doc-design", blockers[0]["code"], now) if blockers else [],
        resume_policy="rerun-feature-doc-design-after-fix" if blockers else "resume-after-subagent-pre-review-and-human-review",
        summary=summary,
        next_actions=[
            "先按 `feature-doc-design-review.subagentPreReview` 调度子代理预审 docs/features/** 文档 diff；材料可提交人工审查后，再请求人工评审。"
        ] if not blockers else ["Fix blockers and rerun feature-doc-design."],
        human_review_reason=(
            f"{summary} 先按 `feature-doc-design-review.subagentPreReview` 预审，材料可提交人工审查后再请求人工评审。"
            if not blockers
            else summary
        ),
        human_review_type="feature-doc-design-review",
        changed_files=[
            {
                "path": str(item["path"]),
                "kind": str(item["kind"]),
                "operation": str(item["operation"]),
                "featurePath": primary_feature_path,
                "sourceWorkflowStep": "feature-doc-design",
            }
            for item in (changed_docs or [])
        ],
        feature_changes=[
            {
                "featurePath": str(item["path"]),
                "changeType": str(item["operation"]),
                "summary": "feature-doc-design 写入待评审特性文档。",
            }
            for item in (changed_docs or [])
            if str(item.get("kind")) == "feature-doc"
        ],
    )
    schemas.write_json(paths.resolve_result_path(repo_root, workflow_run_id), package)


def design_command(args: argparse.Namespace) -> int:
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
        target, target_blockers = resolve_feature_target(repo_root, data)
        blockers.extend(target_blockers)
        evidence_rel, evidence_path = report_path(repo_root, workflow_run_id, "feature-input-evidence.json")
        schemas.write_json(
            evidence_path,
            {
                "workflowRunId": workflow_run_id,
                "status": "blocked" if target is None else "passed",
                "target": target,
                "blockers": target_blockers,
            },
        )
        artifact_status["feature-input-evidence"] = "written"
        if target is not None and target.get("sourceMappingCandidatePath"):
            mapping_rel, mapping_evidence_path = report_path(repo_root, workflow_run_id, "mapping-candidate-evidence.json")
            schemas.write_json(
                mapping_evidence_path,
                {
                    "workflowRunId": workflow_run_id,
                    "status": "passed",
                    "mappingCandidatePath": target["sourceMappingCandidatePath"],
                    "candidateFeaturePath": target["featurePath"],
                },
            )
            artifact_status["mapping-candidate-evidence"] = "written"
        else:
            mapping_rel = None

        asset_gate, asset_blockers, asset_report = asset_boundary.evaluate_planned_writes(
            data,
            allow_requirement_write_override=False,
        )
        blockers.extend(asset_blockers)
        asset_rel, asset_path = report_path(repo_root, workflow_run_id, "asset-boundary-gate.json")
        asset_gate["reportPath"] = asset_rel
        schemas.write_json(asset_path, asset_report)
        gates.append(asset_gate)

        if blockers or target is None:
            gate_rel, gate_path = report_path(repo_root, workflow_run_id, "feature-doc-design-review-gate.json")
            gate = quality_gate("feature-doc-design-review", "blocked", gate_rel, "feature doc design blocked before docs/features write")
            schemas.write_json(gate_path, {"gate": gate, "blockers": blockers})
            gates.append(gate)
            artifact_status["feature-doc-design-review-gate"] = "blocked"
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
                summary="feature-doc-design blocked; docs/features 待评审文档未写入。",
            )
            return 1

        changed_docs = write_feature_docs(repo_root, data, target)
        manifest = build_manifest(data, context_rel, target, changed_docs)
        schemas.validate_schema(MANIFEST_SCHEMA, manifest, "feature-doc-design-manifest")
        manifest_rel, manifest_path = report_path(repo_root, workflow_run_id, "feature-doc-design-write-manifest.json")
        schemas.write_json(manifest_path, manifest)
        artifact_status["feature-doc-design-write-manifest"] = "written"
        for doc in changed_docs:
            artifact_status[str(doc["path"])] = str(doc["operation"])

        write_gate_rel, write_gate_path = report_path(repo_root, workflow_run_id, "feature-doc-design-write-gate.json")
        write_gate = quality_gate(
            "feature-doc-design-write",
            "passed",
            write_gate_rel,
            "docs/features 待评审文档已写入，机器写入门禁通过。",
        )
        schemas.write_json(write_gate_path, {"gate": write_gate})
        gates.append(write_gate)
        artifact_status["feature-doc-design-write-gate"] = "passed"

        gate_rel, gate_path = report_path(repo_root, workflow_run_id, "feature-doc-design-review-gate.json")
        gate = quality_gate(
            "feature-doc-design-review",
            "pending",
            gate_rel,
            "docs/features 待评审文档已写入；subagentPreReview must conclude 材料可提交人工审查 before human review",
        )
        artifacts = [evidence_rel, manifest_rel, *[str(item["path"]) for item in changed_docs]]
        if mapping_rel is not None:
            artifacts.append(mapping_rel)
        schemas.write_json(gate_path, {"gate": gate, "artifacts": artifacts})
        gates.append(gate)
        artifact_status["feature-doc-design-review-gate"] = "pending"
        write_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="NEEDS_HUMAN_REVIEW",
            gates=gates,
            blockers=[],
            artifact_status=artifact_status,
            summary="feature-doc-design 已直接写入 docs/features/** 待评审文档；`feature-doc-design-review.subagentPreReview` 必须先确认材料可提交人工审查，然后再请求人工评审。",
            changed_docs=changed_docs,
        )
        return 0
    except RunnerError as error:
        mapped = blocker(error.code, error.message, [context_rel])
        gate_rel, gate_path = report_path(repo_root, workflow_run_id, "feature-doc-design-review-gate.json")
        gate = quality_gate("feature-doc-design-review", "blocked", gate_rel, error.message)
        schemas.write_json(gate_path, {"gate": gate, "blockers": [mapped]})
        write_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="FAILED_BLOCKED",
            gates=[*gates, gate],
            blockers=[mapped],
            artifact_status={**artifact_status, "feature-doc-design-review-gate": "blocked"},
            summary="feature-doc-design blocked by runtime validation.",
        )
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Write reviewable feature docs and design evidence.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    design = subparsers.add_parser("design", help="Write reviewable docs/features documents and result package.")
    design.add_argument("--repo-root", required=True)
    design.add_argument("--context", required=True)
    design.set_defaults(func=design_command)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
