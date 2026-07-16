"""Context helpers for packaged Nucleus Skill runtime."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import schemas
from . import run_id
from .blockers import make_blocker, make_schema_blocker


FEATURE_WORKFLOW_IDS = (
    "feature-development",
    "feature-development-prepare",
    "feature-test",
    "defect-fix",
)


def load_context(path: Path) -> dict[str, Any]:
    data = schemas.load_json(path)
    schemas.validate_schema(schemas.CONTEXT_SCHEMA, data, "context")
    return data


def has_primary_feature(context: dict[str, Any]) -> bool:
    return any(
        isinstance(feature, dict) and feature.get("role") == "primary"
        for feature in context.get("features", [])
    )


def get_single_primary_feature(context: dict[str, Any]) -> dict[str, Any]:
    primary_features = [
        feature
        for feature in context.get("features", [])
        if isinstance(feature, dict) and feature.get("role") == "primary"
    ]
    if not primary_features:
        raise make_context_error("MISSING_PRIMARY_FEATURE", "features 中没有 role=primary 的特性")
    if len(primary_features) > 1:
        raise make_context_error("SCHEMA_VALIDATION_FAILED", "features 中只能有一个 role=primary 的特性")
    return primary_features[0]


def make_context_error(code: str, message: str) -> Exception:
    from .blockers import RunnerError

    return RunnerError(code, message)


def requirement_artifacts_read(context: dict[str, Any]) -> list[str]:
    paths: list[str] = []
    for artifact in context.get("inputArtifacts", []):
        if not isinstance(artifact, dict):
            continue
        path = artifact.get("path")
        kind = str(artifact.get("kind", ""))
        if isinstance(path, str) and (path.startswith("docs/requirement/") or kind.startswith("requirement-")):
            paths.append(path)
    return paths


def planned_write_paths(context: dict[str, Any]) -> list[str]:
    paths: list[str] = []
    for item in context.get("plannedWrites", []):
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        if isinstance(path, str):
            paths.append(path)
    return paths


def workflow_needs_primary_feature(context: dict[str, Any]) -> bool:
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    workflow_id = str(workflow.get("workflowId") or "")
    return any(marker in workflow_id for marker in FEATURE_WORKFLOW_IDS)


def required_context_blockers(context: dict[str, Any], evidence: str) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    if context.get("mode") == "pms-driven" and not context.get("product"):
        blockers.append(make_schema_blocker("mode=pms-driven 时 product 必填，不能用本地猜测覆盖 PMS context。", [evidence]))
    if workflow_needs_primary_feature(context) and not has_primary_feature(context):
        blockers.append(
            make_blocker(
                code="MISSING_PRIMARY_FEATURE",
                message="features 中没有 role=primary 的特性",
                impact="无法生成特性开发计划，也无法建立测试归属。",
                evidence=[evidence],
                recovery="在 PMS 中完成需求分解，或在本地 context 中补充 role=primary 的 featurePath。",
                owner_role="developer",
            )
        )
    defect = context.get("defect") if isinstance(context.get("defect"), dict) else None
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    workflow_id = str(workflow.get("workflowId") or "")
    if "defect" in workflow_id and (not defect or not defect.get("defectId") or not defect.get("stage")):
        blockers.append(make_schema_blocker("缺陷类 workflow 必须包含 defect.defectId 和 defect.stage。", [evidence]))
    return blockers


def context_path_for_run(workflow_run_id: str) -> str:
    run_id.validate_formal_workflow_run_id(workflow_run_id)
    return f".nucleus/context/{workflow_run_id}.json"
