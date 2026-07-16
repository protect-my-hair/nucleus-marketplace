#!/usr/bin/env python3
"""baseline feature development prepare runtime for packaged Nucleus Skills."""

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

from _shared.nucleus_runtime import asset_boundary, context as context_helpers, dirty, paths, result, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError, make_blocker  # noqa: E402


PLAN_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-feature-development-plan.schema.json"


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


def resolve_safe_relative(repo_root: Path, relative_path: str) -> Path:
    posix = PurePosixPath(relative_path)
    if posix.is_absolute() or ".." in posix.parts:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径必须是安全相对路径: {relative_path}")
    resolved_repo = repo_root.resolve()
    resolved_path = repo_root.joinpath(*posix.parts).resolve()
    if not resolved_path.is_relative_to(resolved_repo):
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径解析后越界 repo root: {relative_path}")
    return repo_root.joinpath(*posix.parts)


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def report_path(repo_root: Path, workflow_run_id: str, filename: str) -> tuple[str, Path]:
    return paths.resolve_report_path(repo_root, workflow_run_id, paths.relative_run_path(workflow_run_id, filename))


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


def hash_file(path: Path) -> dict[str, Any]:
    data = path.read_bytes()
    text = data.decode("utf-8", errors="replace")
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "summary": first_line[:160],
    }


def stable_json_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def blocker_from_error(error: RunnerError, evidence: list[str]) -> dict[str, Any]:
    return make_blocker(
        code=error.code,
        message=error.message,
        impact="特性开发准备缺少可信输入或越过仓库边界，workflow 必须阻塞。",
        evidence=evidence,
        recovery="修复 context、路径或工作区状态后重新运行 prepare。",
        owner_role="developer",
    )


def feature_path_is_valid(path: str) -> bool:
    return path.startswith("docs/features/") and path.endswith("/feature.md") and ".." not in PurePosixPath(path).parts


def is_requirement_or_decomposition_artifact(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return (
        path.startswith("docs/requirement/")
        or (
            len(parts) >= 5
            and parts[0] == ".nucleus"
            and parts[1] == "runs"
            and parts[3] == "requirement-decomposition"
            and parts[-1].endswith((".json", ".md"))
            and ".." not in parts
        )
    )


def collect_requirement_artifacts(context: dict[str, Any]) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    for item in context.get("inputArtifacts", []):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind", ""))
        path = item.get("path")
        if isinstance(path, str) and (
            kind.startswith("requirement-")
            or kind.startswith("feature-decomposition")
            or is_requirement_or_decomposition_artifact(path)
        ):
            artifacts.append(item)
    if artifacts:
        return artifacts

    requirement = context.get("requirement") if isinstance(context.get("requirement"), dict) else {}
    requirement_artifacts = requirement.get("artifacts") if isinstance(requirement.get("artifacts"), dict) else {}
    solution_path = requirement_artifacts.get("solution")
    if isinstance(solution_path, str):
        artifacts.append(
            {
                "kind": "requirement-solution",
                "path": solution_path,
                "required": True,
                "readPolicy": requirement.get("writePolicy", "read-only"),
            }
        )
    return artifacts


def is_ui_design_artifact(kind: str, path: str) -> bool:
    lowered_kind = kind.lower()
    lowered_path = path.lower()
    if lowered_kind.startswith(("ui-", "pencil-")):
        return True
    if lowered_path.startswith("docs/ui-design/"):
        return True
    if lowered_path.startswith("user-provided:") and ("ui" in lowered_path or "design" in lowered_path):
        return True
    return lowered_path.endswith("/ui-prototype.md") or lowered_path.endswith(".pen")


COMMON_UI_DESIGN_TERMS = {
    "ac",
    "assets",
    "design",
    "doc",
    "docs",
    "feature",
    "features",
    "figma",
    "mock",
    "page",
    "pen",
    "pencil",
    "prototype",
    "requirement",
    "ui",
    "ux",
}

DEFAULT_SPEC_RULES = [
    {
        "path": "docs/specs/rules/ui-design-conformance.md",
        "category": "ui-design",
        "requiredFor": ["ui", "frontend"],
    },
    {
        "path": "docs/specs/rules/design-system-style.md",
        "category": "design-system",
        "requiredFor": ["ui", "frontend"],
    },
    {
        "path": "docs/specs/rules/verification-evidence.md",
        "category": "verification",
        "requiredFor": ["feature-development", "review"],
    },
]


def parse_simple_frontmatter(text: str) -> dict[str, Any]:
    if not text.startswith("---\n"):
        return {}
    parts = text.split("---\n", 2)
    if len(parts) < 3:
        return {}
    result: dict[str, Any] = {}
    for raw_line in parts[1].splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        if value.startswith("[") and value.endswith("]"):
            items = [item.strip().strip("'\"") for item in value[1:-1].split(",") if item.strip()]
            result[key] = items
        elif value.lower() == "true":
            result[key] = True
        elif value.lower() == "false":
            result[key] = False
        else:
            result[key] = value
    return result


def infer_spec_category(relative_path: str, frontmatter: dict[str, Any]) -> str:
    category = frontmatter.get("category")
    if isinstance(category, str) and category:
        return category
    lowered = relative_path.lower()
    if "ui" in lowered or "design" in lowered:
        return "ui-design"
    if "style" in lowered or "component" in lowered:
        return "design-system"
    if "test" in lowered or "verification" in lowered or "evidence" in lowered:
        return "verification"
    return "general"


def collect_development_spec_rules(repo_root: Path, context: dict[str, Any]) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    specs_root = repo_root / "docs" / "specs"
    rules: list[dict[str, Any]] = []
    if specs_root.is_dir():
        for path in sorted(specs_root.rglob("*.md")):
            if not path.is_file():
                continue
            relative = relative_to_repo(repo_root, path)
            text = path.read_text(encoding="utf-8", errors="replace")
            metadata = parse_simple_frontmatter(text)
            kind = str(metadata.get("kind") or ("Nucleus-spec-rule" if relative.startswith("docs/specs/rules/") else "Nucleus-spec-note"))
            if kind != "Nucleus-spec-rule" and not relative.startswith("docs/specs/rules/"):
                continue
            file_hash = hash_file(path)
            rules.append(
                {
                    "kind": kind,
                    "id": metadata.get("id", Path(relative).stem),
                    "title": metadata.get("title", file_hash["summary"]),
                    "path": relative,
                    "category": infer_spec_category(relative, metadata),
                    "scope": metadata.get("scope", "target-repo"),
                    "status": metadata.get("status", "unknown"),
                    "owner": metadata.get("owner", "unknown"),
                    "appliesTo": metadata.get("appliesTo", []),
                    "appliesToWorkflows": metadata.get("appliesToWorkflows", []),
                    "severity": metadata.get("severity", "advisory"),
                    "blockOnFailure": metadata.get("blockOnFailure", False),
                    "evidenceRequired": metadata.get("evidenceRequired", []),
                    "globs": metadata.get("globs", []),
                    "reviewState": metadata.get("reviewState", "unknown"),
                    "sha256": file_hash["sha256"],
                    "bytes": file_hash["bytes"],
                    "summary": file_hash["summary"],
                }
            )
    rule_paths = {item["path"] for item in rules}
    required_rules = [
        {
            **item,
            "exists": item["path"] in rule_paths,
        }
        for item in DEFAULT_SPEC_RULES
    ]
    status = "available" if rules else "missing"
    return {
        "workflowRunId": workflow_run_id,
        "status": status,
        "sourceRoot": "docs/specs",
        "rules": rules,
        "requiredRules": required_rules,
        "summary": "已读取 docs/specs/** 规范规则。" if rules else "未发现 docs/specs/** 开发规范；实施计划必须记录 setup gap，后续实现前补齐或取得人工计划豁免。",
    }


def text_terms(value: Any) -> set[str]:
    if not isinstance(value, str):
        return set()
    terms = set()
    for token in re.findall(r"[a-z0-9]+", value.lower()):
        if len(token) < 2 or token in COMMON_UI_DESIGN_TERMS:
            continue
        terms.add(token)
    return terms


def current_feature_terms(context: dict[str, Any]) -> set[str]:
    terms: set[str] = set()
    try:
        primary = context_helpers.get_single_primary_feature(context)
    except RunnerError:
        primary = {}
    if isinstance(primary, dict):
        for key in ("featurePath", "featureId", "name"):
            terms.update(text_terms(primary.get(key)))
    requirement = context.get("requirement") if isinstance(context.get("requirement"), dict) else {}
    for key in ("requirementId", "title", "dir"):
        terms.update(text_terms(requirement.get(key)))
    return terms


def classify_ui_design_relation(relative_path: str, context: dict[str, Any]) -> tuple[bool, list[str], str]:
    feature_terms = current_feature_terms(context)
    design_terms = text_terms(relative_path)
    matched = sorted(feature_terms & design_terms)
    if matched:
        return True, matched, "auto-matched-current-feature"
    return False, [], "repo-candidate-needs-review"


def collect_ui_design_artifacts(repo_root: Path, context: dict[str, Any]) -> list[dict[str, Any]]:
    artifacts: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in context.get("inputArtifacts", []):
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind", ""))
        path = item.get("path")
        if isinstance(path, str) and is_ui_design_artifact(kind, path):
            artifacts.append(item)
            seen.add(path)

    ui_root = repo_root / "docs" / "ui-design"
    if ui_root.is_dir():
        for path in sorted(ui_root.rglob("*")):
            if not path.is_file():
                continue
            relative = relative_to_repo(repo_root, path)
            lowered = relative.lower()
            if not (lowered.endswith(".pen") or lowered.endswith("/ui-prototype.md")):
                continue
            if relative in seen:
                continue
            auto_matched, matched_terms, relation = classify_ui_design_relation(relative, context)
            artifacts.append(
                {
                    "kind": "pencil-design" if lowered.endswith(".pen") else "ui-prototype",
                    "path": relative,
                    "required": auto_matched,
                    "readPolicy": "read-only",
                    "source": "repo-scan",
                    "relation": relation,
                    "matchedTerms": matched_terms,
                }
            )
            seen.add(relative)
    return artifacts


def inspect_ui_design_sources(repo_root: Path, context: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    workflow_run_id = str(context["workflowRunId"])
    blockers: list[dict[str, Any]] = []
    source_items: list[dict[str, Any]] = []
    for artifact in collect_ui_design_artifacts(repo_root, context):
        kind = str(artifact.get("kind", "ui-design"))
        path_value = artifact.get("path")
        required = artifact.get("required") is not False
        item: dict[str, Any] = {
            "kind": kind,
            "path": str(path_value),
            "required": required,
            "readPolicy": artifact.get("readPolicy", "read-only"),
            "source": artifact.get("source", "context"),
            "relation": artifact.get("relation", "explicit-input"),
            "matchedTerms": artifact.get("matchedTerms", []),
            "exists": False,
        }
        if not isinstance(path_value, str) or not path_value.strip():
            blockers.append(
                make_blocker(
                    code="SCHEMA_VALIDATION_FAILED",
                    message="UI 设计 artifact 缺少 path",
                    impact="无法把 UI 设计源绑定到实施计划。",
                    evidence=["inputArtifacts"],
                    recovery="补齐 UI 设计 artifact path 后重新运行。",
                    owner_role="developer",
                )
            )
            source_items.append(item)
            continue

        if path_value.startswith("user-provided:"):
            durable_keys = (
                "content",
                "summary",
                "description",
                "frames",
                "states",
                "attachments",
                "imagePaths",
                "sourceRefs",
                "frameMappings",
            )
            inline_evidence = {
                key: artifact[key]
                for key in durable_keys
                if key in artifact and artifact[key] not in (None, "", [], {})
            }
            if not inline_evidence:
                blockers.append(
                    make_blocker(
                        code="RELATED_ASSET_MISSING",
                        message="用户提供的 UI 设计源缺少可重读的持久化描述",
                        impact="上下文压缩或恢复后无法重新读取用户口头提供的设计事实。",
                        evidence=[str(path_value)],
                        recovery="把设计稿、截图、frame 描述或状态映射固化到 context artifact 字段，或写入 .nucleus/runs/** / docs/ui-design/** 后重新运行。",
                        owner_role="developer",
                    )
                )
                source_items.append(item)
                continue
            item["exists"] = True
            item["inlineEvidence"] = inline_evidence
            item["sha256"] = stable_json_hash(inline_evidence)
            item["bytes"] = len(json.dumps(inline_evidence, ensure_ascii=False).encode("utf-8"))
            item["summary"] = "用户在对话或外部上下文中提供的 UI 设计源；已固化可重读描述，计划评审前必须固化 frame / 状态映射。"
            source_items.append(item)
            continue

        if not path_value.startswith("docs/ui-design/") and not path_value.startswith(".nucleus/runs/"):
            blockers.append(
                make_blocker(
                    code="COMMAND_POLICY_VIOLATION",
                    message="UI 设计 artifact 路径必须位于 docs/ui-design/**、.nucleus/runs/** 或 user-provided:*",
                    impact="无法确认 UI 设计源边界，候选计划不能继续生成。",
                    evidence=[path_value],
                    recovery="移动设计源到 docs/ui-design/**，或用 user-provided:* 明确外部输入。",
                    owner_role="developer",
                )
            )
            source_items.append(item)
            continue

        try:
            source_path = resolve_safe_relative(repo_root, path_value)
        except RunnerError as error:
            blockers.append(blocker_from_error(error, [path_value]))
            source_items.append(item)
            continue
        item["exists"] = source_path.is_file()
        if source_path.is_file():
            item.update(hash_file(source_path))
        elif required:
            blockers.append(
                make_blocker(
                    code="RELATED_ASSET_MISSING",
                    message="声明的 UI 设计源不存在",
                    impact="无法把 Pencil / UI 原型约束绑定到实施计划。",
                    evidence=[path_value],
                    recovery="补齐 UI 设计源或修正 context 后重新运行。",
                    owner_role="developer",
                )
            )
        source_items.append(item)

    has_required_design = any(item.get("exists") and item.get("required") for item in source_items)
    has_candidate_design = any(item.get("exists") for item in source_items)
    if has_required_design:
        status = "required"
    elif has_candidate_design:
        status = "candidate-found"
    else:
        status = "no-design-source"
    return {
        "workflowRunId": workflow_run_id,
        "status": status,
        "sources": source_items,
        "summary": {
            "required": "发现与当前特性显式绑定或自动匹配的 UI 设计源；后续实施计划、实现和评审必须按 frame / 状态映射验收。",
            "candidate-found": "发现仓库 UI 设计候选源，但未能自动确认与当前特性相关；计划评审必须确认相关性，相关则补 frame 映射，不相关则按无设计源处理。",
            "no-design-source": "未发现 docs/ui-design/*.pen、ui-prototype.md 或显式 UI 设计输入；若后续实际修改 UI，仍必须遵循公共组件和既有样式。",
        }[status],
    }, blockers


def inspect_primary_feature(repo_root: Path, context: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any], list[dict[str, Any]]]:
    workflow_run_id = str(context["workflowRunId"])
    blockers: list[dict[str, Any]] = []
    evidence: dict[str, Any] = {
        "workflowRunId": workflow_run_id,
        "status": "blocked",
        "featurePath": None,
        "exists": False,
    }
    try:
        primary = context_helpers.get_single_primary_feature(context)
    except RunnerError as error:
        blockers.append(blocker_from_error(error, ["features"]))
        return None, evidence, blockers

    feature_path = primary.get("featurePath")
    evidence["featurePath"] = feature_path
    evidence["featureName"] = primary.get("name")
    if not isinstance(feature_path, str) or not feature_path_is_valid(feature_path):
        blockers.append(
            make_blocker(
                code="SCHEMA_VALIDATION_FAILED",
                message="primary featurePath 必须指向 docs/features/**/feature.md",
                impact="无法把候选计划绑定到标准特性叶子。",
                evidence=[str(feature_path)],
                recovery="修正 context features[].featurePath 后重新运行。",
                owner_role="developer",
            )
        )
        return None, evidence, blockers

    feature_file = resolve_safe_relative(repo_root, feature_path)
    evidence["exists"] = feature_file.is_file()
    if not feature_file.is_file():
        blockers.append(
            make_blocker(
                code="RELATED_ASSET_MISSING",
                message="primary feature 文件不存在，prepare baseline 不自动创建正式 feature.md",
                impact="无法确认产品特性事实源，候选计划不能继续生成。",
                evidence=[feature_path],
                recovery="先通过特性初始化，或按对应 subagentPreReview 预审并确认材料可提交人工审查后，再请求人工 review 创建 feature.md 并重新运行。",
                owner_role="developer",
            )
        )
        return primary, evidence, blockers

    evidence.update(hash_file(feature_file))
    evidence["status"] = "passed"
    return primary, evidence, blockers


def inspect_requirement_reads(repo_root: Path, context: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    workflow_run_id = str(context["workflowRunId"])
    blockers: list[dict[str, Any]] = []
    evidence_items: list[dict[str, Any]] = []
    requirement = context.get("requirement") if isinstance(context.get("requirement"), dict) else {}
    if requirement and requirement.get("writePolicy") != "read-only":
        blockers.append(
            make_blocker(
                code="COMMAND_POLICY_VIOLATION",
                message="feature-development-prepare 只能消费 read-only requirement context",
                impact="普通开发准备 workflow 不得写或持有需求事实源写策略。",
                evidence=["requirement.writePolicy"],
                recovery="把 requirement.writePolicy 改为 read-only，或改走授权需求 workflow。",
                owner_role="developer",
            )
        )

    artifacts = collect_requirement_artifacts(context)
    if not artifacts:
        blockers.append(
            make_blocker(
                code="RELATED_ASSET_MISSING",
                message="缺少 required requirement solution artifact",
                impact="无法把开发准备候选计划绑定到需求方案输入。",
                evidence=["inputArtifacts", "requirement.artifacts.solution"],
                recovery="在 context inputArtifacts 中声明 required read-only requirement-solution。",
                owner_role="developer",
            )
        )

    for artifact in artifacts:
        kind = str(artifact.get("kind", ""))
        path_value = artifact.get("path")
        required = artifact.get("required") is True
        read_policy = artifact.get("readPolicy")
        item = {
            "kind": kind,
            "path": path_value,
            "required": required,
            "readPolicy": read_policy,
            "exists": False,
            "sha256": None,
            "bytes": 0,
            "summary": "",
        }
        evidence_items.append(item)
        if not isinstance(path_value, str) or not is_requirement_or_decomposition_artifact(path_value):
            blockers.append(
                make_blocker(
                    code="COMMAND_POLICY_VIOLATION",
                    message="requirement/decomposition artifact 必须位于 docs/requirement/** 或 .nucleus/runs/**/requirement-decomposition/**",
                    impact="无法确认开发准备输入来自需求事实源或上游需求拆解证据。",
                    evidence=[str(path_value)],
                    recovery="修正 requirement/decomposition artifact path 后重新运行。",
                    owner_role="developer",
                )
            )
            continue
        if read_policy != "read-only":
            blockers.append(
                make_blocker(
                    code="COMMAND_POLICY_VIOLATION",
                    message="requirement artifact readPolicy 必须是 read-only",
                    impact="普通开发准备 workflow 不得写需求事实源。",
                    evidence=[path_value],
                    recovery="修正 inputArtifacts[].readPolicy 后重新运行。",
                    owner_role="developer",
                )
            )
            continue
        artifact_path = resolve_safe_relative(repo_root, path_value)
        item["exists"] = artifact_path.is_file()
        if not artifact_path.is_file():
            if required:
                blockers.append(
                    make_blocker(
                        code="RELATED_ASSET_MISSING",
                        message="required requirement/decomposition artifact 不存在",
                        impact="缺少需求方案或拆解证据，候选计划不能继续生成。",
                        evidence=[path_value],
                        recovery="补齐 requirement/decomposition artifact 或修正 context 后重新运行。",
                        owner_role="developer",
                    )
                )
            continue
        item.update(hash_file(artifact_path))

    return {
        "workflowRunId": workflow_run_id,
        "status": "blocked" if blockers else "passed",
        "artifacts": evidence_items,
    }, blockers


def evaluate_dirty_gate(repo_root: Path, context: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    workflow_run_id = str(context["workflowRunId"])
    planned = context_helpers.planned_write_paths(context)
    inspection = dirty.inspect_tracked_dirty_paths(repo_root, planned)
    blockers: list[dict[str, Any]] = []
    if inspection.dirty_tracked_paths:
        blockers.append(
            make_blocker(
                code="QUALITY_GATE_FAILED",
                message="plannedWrites 命中 tracked dirty 文件，prepare 不覆盖用户改动",
                impact="继续写入会覆盖或混淆已有未提交改动。",
                evidence=inspection.dirty_tracked_paths,
                recovery="提交、暂存、移动或移除这些本地改动后重新运行。",
                owner_role="developer",
            )
        )
    return {
        "name": "dirty-worktree",
        "status": "blocked" if blockers else "passed",
        "command": None,
        "reportPath": paths.relative_run_path(workflow_run_id, "dirty-worktree-gate.json"),
        "summary": "tracked dirty plannedWrites blocked" if blockers else "tracked dirty plannedWrites clear",
        "blocking": True,
        "critical": True,
        "approvalFactId": None,
        "gitAvailable": inspection.git_available,
        "checkedPaths": inspection.checked_paths,
        "dirtyTrackedPaths": inspection.dirty_tracked_paths,
    }, blockers


def build_ui_design_contract(workflow_run_id: str, ui_evidence: dict[str, Any]) -> dict[str, Any]:
    applicability = str(ui_evidence.get("status") or "no-design-source")
    if applicability not in {"required", "candidate-found", "no-design-source"}:
        applicability = "no-design-source"
    required = applicability == "required"
    candidate_found = applicability == "candidate-found"
    source_evidence_path = paths.relative_run_path(workflow_run_id, "ui-design-evidence.json")
    contract: dict[str, Any] = {
        "applicability": applicability,
        "sourceEvidencePath": source_evidence_path,
        "sources": ui_evidence.get("sources", []),
        "frameMappings": [],
        "componentStyleContract": {
            "mustInspect": [
                "与当前特性同导航、同表格、同弹窗或同表单区域的既有页面。",
                "目标仓库已存在的公共组件、全局 CSS、设计 token、页面级布局样式和空态 / 弹窗 / 表格模式。",
            ],
            "mustUseOrJustify": [
                "UI 实现优先复用公共组件和现有后台页面模式；新增视觉样式必须写明理由。",
                "状态筛选、表格、统计卡片、弹窗、Tab、空态和操作区必须对齐设计源或现有系统模式。",
            ],
            "forbidden": [
                "未确认 CSS 类存在就直接使用类名。",
                "只用 Button、DataTable 等零散控件拼功能骨架，却跳过页面级公共布局和样式契约。",
                "用单元测试通过、接口可用或文字出现替代 Pencil frame 对照、浏览器截图或人工视觉证据。",
            ],
        },
        "visualEvidence": [],
        "blockingRules": [
            "计划评审前必须确认本节状态；没有 UI 设计源时，也必须说明若修改 UI 将按公共组件和既有样式实现。",
        ],
        "reviewChecklist": [
            "确认 UI 设计源发现结果可信；若后续发现设计稿，回到计划评审补充 frame 映射。",
            "确认 UI 实现前会读取相邻页面、公共组件和公共样式。",
        ],
    }
    if candidate_found:
        contract["blockingRules"].extend(
            [
                "仓库存在 UI 设计候选源但未自动匹配当前特性时，计划评审必须确认是否相关。",
                "候选源一旦被确认相关，必须回到实施计划补齐 frame / 状态映射和视觉证据路径后，才能写 UI 源码。",
                "候选源被确认无关前，不得用 no-design-source 结论跳过公共组件 / 公共样式复核。",
            ]
        )
        contract["reviewChecklist"].extend(
            [
                "逐一确认候选 UI 设计源是否对应当前 featurePath、需求或用户给出的特性范围。",
                "若候选源无关，在人工计划评审结论中记录无关理由；若相关，补充 Pencil frame / UI 状态映射。",
            ]
        )
    if required:
        contract["frameMappings"] = [
            {
                "mappingStatus": "pending-export",
                "frameName": "待通过 Pencil CLI 导出确认",
                "targetSurface": "待映射到 route / modal / tab / UI state",
                "routeOrState": "待计划评审前确认",
                "requiredEvidence": paths.relative_run_path(workflow_run_id, "ui-design/pencil-frame-mapping.md"),
                "readyRequiredBeforeImplementation": True,
            }
        ]
        contract["visualEvidence"] = [
            {
                "kind": "pencil-frame-export-report",
                "path": paths.relative_run_path(workflow_run_id, "ui-design/pencil-frame-export-report.json"),
                "required": True,
            },
            {
                "kind": "ui-screenshot-report",
                "path": f".nucleus/tests/{workflow_run_id}/ui-screenshot-report.json",
                "required": True,
            },
        ]
        contract["blockingRules"].extend(
            [
                "发现 docs/ui-design/*.pen 或用户提供 UI 设计时，未导出 Pencil frame、未列 frame 到 route / modal / tab / state 的映射，不得开始 UI 实现。",
                "frameMappings 中仍存在 mappingStatus=pending-export 时，不得写 UI 源码；必须先补齐真实 frameName、targetSurface、routeOrState 并把 mappingStatus 改为 ready。",
                "UI 实现完成后，缺少浏览器截图、人工视觉证据或 Pencil frame 对照时，不得进入特性完成评审。",
                "使用不存在的 CSS 类、绕过公共组件 / 公共样式模式，或与设计源关键布局明显偏离时必须阻塞整改。",
            ]
        )
        contract["reviewChecklist"].extend(
            [
                "确认每个相关 Pencil frame 或用户设计状态都有目标页面、弹窗、Tab 或状态映射。",
                "确认视觉证据路径覆盖列表页、弹窗、详情页、空态、错误态或当前特性涉及的 UI 状态。",
                "确认公共组件 / 公共样式契约不是口号，计划里有具体读取对象或文件线索。",
            ]
        )
    return contract


def build_development_specs_contract(workflow_run_id: str, specs_evidence: dict[str, Any], ui_evidence: dict[str, Any]) -> dict[str, Any]:
    status = str(specs_evidence.get("status") or "missing")
    if status not in {"available", "missing"}:
        status = "missing"
    required_rules = specs_evidence.get("requiredRules", []) if isinstance(specs_evidence.get("requiredRules"), list) else []
    rules = specs_evidence.get("rules", []) if isinstance(specs_evidence.get("rules"), list) else []
    ui_applicability = str(ui_evidence.get("status") or "no-design-source")
    contract: dict[str, Any] = {
        "status": status,
        "sourceEvidencePath": paths.relative_run_path(workflow_run_id, "development-specs-evidence.json"),
        "sourceRoot": "docs/specs",
        "rules": rules,
        "requiredRules": required_rules,
        "blockingRules": [
            "实现和评审前必须读取与当前 diff 相关的 docs/specs/rules/**；计划里的规范证据不能替代实际读取。",
            "规范内容与实施计划、UI 设计源或公共组件事实冲突时，必须回到计划评审记录取舍，不得静默选择。",
        ],
        "reviewChecklist": [
            "确认实施计划列出了适用 docs/specs rules 或明确记录 docs/specs 缺口。",
            "确认后续实现会按 developmentSpecs 和 uiDesign 双重约束读取规范、设计源、公共组件和验证证据要求。",
        ],
    }
    if status == "missing":
        contract["blockingRules"].append(
            "目标仓库缺少 docs/specs/** 时，实施计划评审必须记录 setup gap；开始实现前应运行 target-repo-setup init-assets 补齐，或取得明确人工计划豁免。"
        )
        contract["reviewChecklist"].append("确认 docs/specs 缺口是否允许本次继续；允许继续时必须记录人工理由。")
    if ui_applicability in {"required", "candidate-found"}:
        contract["blockingRules"].append(
            "当前特性存在 UI 设计源或候选源时，必须读取 UI 设计一致性、公共组件样式和验证证据相关规则；缺失时回到计划评审补齐或记录豁免。"
        )
    return contract


def list_rule_evidence(rules: list[dict[str, Any]]) -> list[str]:
    evidence: set[str] = set()
    for rule in rules:
        values = rule.get("evidenceRequired")
        if not isinstance(values, list):
            continue
        for value in values:
            if isinstance(value, str) and value:
                evidence.add(value)
    return sorted(evidence)


def build_spec_anchor(
    context: dict[str, Any],
    feature_path: str,
    context_rel: str,
    primary_evidence: dict[str, Any],
    requirement_evidence: dict[str, Any],
    ui_evidence: dict[str, Any],
    specs_evidence: dict[str, Any],
) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    rules = specs_evidence.get("rules") if isinstance(specs_evidence.get("rules"), list) else []
    required_rules = specs_evidence.get("requiredRules") if isinstance(specs_evidence.get("requiredRules"), list) else []
    ui_sources = ui_evidence.get("sources") if isinstance(ui_evidence.get("sources"), list) else []
    ui_status = str(ui_evidence.get("status") or "no-design-source")
    source_evidence_paths = {
        "context": context_rel,
        "primaryFeature": paths.relative_run_path(workflow_run_id, "primary-feature-evidence.json"),
        "requirementReads": paths.relative_run_path(workflow_run_id, "requirement-read-evidence.json"),
        "uiDesign": paths.relative_run_path(workflow_run_id, "ui-design-evidence.json"),
        "developmentSpecs": paths.relative_run_path(workflow_run_id, "development-specs-evidence.json"),
    }
    facts_manifest = {
        "featurePath": feature_path,
        "sourceEvidencePaths": source_evidence_paths,
        "primaryFeatureSha256": primary_evidence.get("sha256"),
        "requirementArtifacts": [
            {
                "path": item.get("path"),
                "sha256": item.get("sha256"),
                "bytes": item.get("bytes"),
            }
            for item in requirement_evidence.get("artifacts", [])
            if isinstance(item, dict)
        ],
        "specRules": [
            {
                "id": item.get("id"),
                "path": item.get("path"),
                "sha256": item.get("sha256"),
                "severity": item.get("severity"),
                "blockOnFailure": item.get("blockOnFailure"),
            }
            for item in rules
            if isinstance(item, dict)
        ],
        "uiDesignSources": [
            {
                "path": item.get("path"),
                "sha256": item.get("sha256"),
                "relation": item.get("relation"),
                "required": item.get("required"),
            }
            for item in ui_sources
            if isinstance(item, dict)
        ],
    }
    missing_required_rules = [item for item in required_rules if isinstance(item, dict) and not item.get("exists")]
    status = "ready"
    if specs_evidence.get("status") == "missing":
        status = "setup-gap"
    elif missing_required_rules:
        status = "incomplete"
    facts_manifest_hash = stable_json_hash(facts_manifest)
    rule_catalog_hash = stable_json_hash({"rules": rules, "requiredRules": required_rules})
    ui_design_hash = stable_json_hash(ui_evidence)
    required_evidence = set(list_rule_evidence([item for item in rules if isinstance(item, dict)]))
    if ui_status == "required":
        required_evidence.update({"frame-state-mapping", "ui-screenshot-report", "visual-review"})
    elif ui_status == "candidate-found":
        required_evidence.update({"ui-design-relevance-confirmation"})

    return {
        "schemaVersion": "nucleus.spec-anchor.v1",
        "workflowRunId": workflow_run_id,
        "status": status,
        "featurePath": feature_path,
        "sourceEvidencePath": paths.relative_run_path(workflow_run_id, "spec-anchor.json"),
        "factsManifestHash": facts_manifest_hash,
        "ruleCatalogHash": rule_catalog_hash,
        "uiDesignHash": ui_design_hash,
        "sourceEvidencePaths": source_evidence_paths,
        "sourceRoots": {
            "specs": "docs/specs",
            "uiDesign": "docs/ui-design",
            "features": "docs/features",
        },
        "rules": rules,
        "requiredRules": required_rules,
        "missingRequiredRules": missing_required_rules,
        "uiDesign": {
            "applicability": ui_status,
            "sources": ui_sources,
            "sourceEvidencePath": source_evidence_paths["uiDesign"],
            "hash": ui_design_hash,
        },
        "reloadPolicy": [
            "workflow-stage-start",
            "before-source-or-style-edit",
            "before-ui-edit",
            "after-context-compact-or-resume",
            "before-multi-review",
            "before-delivery-closure",
        ],
        "preEditGate": {
            "required": True,
            "checks": [
                "重新读取 spec-anchor.json、development-specs-evidence.json 和 ui-design-evidence.json。",
                "确认当前 task 的 planned files 命中哪些 docs/specs/rules/**。",
                "UI 改动前确认 uiDesign.applicability；required 时必须有 frame / state 映射和视觉证据计划。",
                "factsManifestHash 变化时，必须回到计划评审或重新生成 spec anchor。",
            ],
        },
        "completionGate": {
            "required": True,
            "checks": [
                "按 changed files 重新计算 applicable rules，并逐条绑定 evidence。",
                "UI 改动必须绑定 screenshot / visual review evidence；Pencil 相关 frame 未覆盖时不得完成。",
                "缺少 blocking rule 证据或存在未批准偏离时，必须 ALERT_AND_BLOCK。",
            ],
        },
        "requiredEvidence": sorted(required_evidence),
        "blockingRules": [
            "上下文压缩、恢复或阶段切换后，不得依赖摘要继续实现；必须从磁盘重读 spec-anchor 和其 sourceEvidencePaths。",
            "spec-anchor.status 不是 ready 且没有人工计划明确接受 gap 时，不得写源码、测试或样式。",
            "completion gate 未重新计算 changed files -> applicable rules -> evidence coverage 前，不得声称完成。",
        ],
        "reviewChecklist": [
            "确认 spec anchor 的 factsManifestHash 与计划、实现证据和评审输入一致。",
            "确认所有 blocking rules 都有证据或明确审批事实。",
            "确认 UI 设计源相关 frame/state 没有被模型按个人审美替换。",
        ],
    }


def build_feature_development_plan(
    context: dict[str, Any],
    feature_path: str,
    context_rel: str,
    requirement_evidence: dict[str, Any],
    ui_evidence: dict[str, Any],
    specs_evidence: dict[str, Any],
    spec_anchor: dict[str, Any],
) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    ui_contract = build_ui_design_contract(workflow_run_id, ui_evidence)
    specs_contract = build_development_specs_contract(workflow_run_id, specs_evidence, ui_evidence)
    ui_required = ui_contract["applicability"] == "required"
    expected_test_evidence = [
        {
            "kind": "unit-test-report",
            "path": f".nucleus/tests/{workflow_run_id}/unit-report.json",
            "required": True,
        }
    ]
    if ui_required:
        expected_test_evidence.append(
            {
                "kind": "ui-screenshot-report",
                "path": f".nucleus/tests/{workflow_run_id}/ui-screenshot-report.json",
                "required": True,
            }
        )
    verification_commands = [
        {
            "command": "project-specific test command to be confirmed after subagentPreReview concludes 材料可提交人工审查 and human review follows",
            "expectedReportPath": f".nucleus/tests/{workflow_run_id}/unit-report.json",
            "blocking": True,
        }
    ]
    if ui_required:
        verification_commands.append(
            {
                "command": "pencil frame export and browser screenshot verification command to be confirmed during plan review",
                "expectedReportPath": f".nucleus/tests/{workflow_run_id}/ui-screenshot-report.json",
                "blocking": True,
            }
        )
    return {
        "schemaVersion": "nucleus.feature-development-plan.v1",
        "workflowRunId": workflow_run_id,
        "reviewRequired": True,
        "humanReviewSurfacePath": paths.relative_run_path(workflow_run_id, "feature-development-plan.md"),
        "featurePath": feature_path,
        "sourceContextPath": context_rel,
        "primaryFeatureEvidencePath": paths.relative_run_path(workflow_run_id, "primary-feature-evidence.json"),
        "requirementArtifactsRead": requirement_evidence["artifacts"],
        "specAnchor": {
            "status": spec_anchor.get("status"),
            "sourceEvidencePath": spec_anchor.get("sourceEvidencePath"),
            "factsManifestHash": spec_anchor.get("factsManifestHash"),
            "ruleCatalogHash": spec_anchor.get("ruleCatalogHash"),
            "uiDesignHash": spec_anchor.get("uiDesignHash"),
            "sourceEvidencePaths": spec_anchor.get("sourceEvidencePaths", {}),
            "requiredEvidence": spec_anchor.get("requiredEvidence", []),
            "reloadPolicy": spec_anchor.get("reloadPolicy", []),
            "preEditGate": spec_anchor.get("preEditGate", {}),
            "completionGate": spec_anchor.get("completionGate", {}),
            "blockingRules": spec_anchor.get("blockingRules", []),
            "reviewChecklist": spec_anchor.get("reviewChecklist", []),
        },
        "development": {
            "scope": {
                "inScope": ["Prepare a human-reviewed implementation plan for the primary feature."],
                "outOfScope": ["No source, test, feature doc, requirement doc, commit, push, or PR is executed in prepare baseline."],
            },
            "plannedChanges": [
                {
                    "assetKind": "source-code",
                    "pathHint": "to-be-confirmed-by-human-review",
                    "operation": "planned-review",
                    "reason": "baseline has no code-facts integration; humans must confirm concrete files before execution.",
                }
            ],
            "implementationSteps": [
                {
                    "id": "dev-1",
                    "title": "Confirm feature and requirement scope",
                    "description": "Review primary feature evidence and requirement read evidence before implementation.",
                    "dependsOn": [],
                    "expectedEvidence": [
                        paths.relative_run_path(workflow_run_id, "primary-feature-evidence.json"),
                        paths.relative_run_path(workflow_run_id, "requirement-read-evidence.json"),
                    ],
                },
                {
                    "id": "dev-2",
                    "title": "Implement after feature-development-plan-review.subagentPreReview and explicit plan confirmation",
                    "description": "Run a separate feature development workflow only after feature-development-plan-review.subagentPreReview concludes 材料可提交人工审查 and a subsequent reviewed decision approves this plan.",
                    "dependsOn": ["dev-1"],
                    "expectedEvidence": [f".nucleus/tests/{workflow_run_id}/unit-report.json"],
                },
            ],
        },
        "test": {
            "testStrategy": {
                "levels": ["unit", "ui-visual"] if ui_required else ["unit"],
                "excludedLevels": [
                    {
                        "level": "e2e",
                        "reason": "test-generation-execution baseline does not provision browser environment or credentials; UI visual evidence must be declared separately when design sources exist.",
                    }
                ],
            },
            "testCases": [
                {
                    "id": "test-1",
                    "level": "unit",
                    "title": "Validate primary feature behavior after implementation",
                    "featurePath": feature_path,
                    "candidatePathHint": "tests/to-be-confirmed-by-human-review",
                    "assertion": "Implementation satisfies the reviewed primary feature acceptance conditions.",
                    "requiredEvidence": f".nucleus/tests/{workflow_run_id}/unit-report.json",
                }
            ],
            "coverageGaps": ["No tests are generated or executed by prepare baseline."],
        },
        "uiDesign": ui_contract,
        "developmentSpecs": specs_contract,
        "tddFirstOrder": [
            {
                "order": 1,
                "action": "Write or select the failing test first and store the red report.",
                "expectedEvidence": f".nucleus/tests/{workflow_run_id}/red-report.json",
            },
            {
                "order": 2,
                "action": "Implement the smallest reviewed change after red evidence exists.",
                "expectedEvidence": f".nucleus/tests/{workflow_run_id}/green-report.json",
            },
        ],
        "verificationCommands": verification_commands,
        "expectedTestEvidence": expected_test_evidence,
        "failureRecoveryActions": [
            "If the first test does not fail for the expected reason, revise the test plan before implementation.",
            "If verification fails after implementation, record the blocker and return to subagentPreReview; only after 材料可提交人工审查 may human review continue.",
        ],
        "humanReviewChecklist": [
            "Confirm test-first order before source edits.",
            "Confirm every verification report path is under .nucleus/tests/<workflowRunId>/.",
            "Confirm UI design source discovery and component/style contract before any UI source edit.",
            "Confirm applicable docs/specs rules are read, or record the reviewed setup gap before implementation.",
        ],
        "gatesRequired": [
            {
                "name": "human-review",
                "blocking": True,
                "evidencePath": paths.relative_run_path(workflow_run_id, "feature-development-prepare-gate.json"),
            },
            {
                "name": "unit-test",
                "blocking": True,
                "evidencePath": f".nucleus/tests/{workflow_run_id}/unit-report.json",
            },
            *(
                [
                    {
                        "name": "ui-design-conformance",
                        "blocking": True,
                        "evidencePath": f".nucleus/tests/{workflow_run_id}/ui-screenshot-report.json",
                    }
                ]
                if ui_required
                else []
            ),
        ],
        "risks": ["baseline does not collect code facts or execute tests."],
        "assumptions": ["subagentPreReview must conclude 材料可提交人工审查 before a human reviewer approves or revises this plan before implementation."],
        "nonFacts": ["This is a reviewable development plan, not executed development or test evidence."],
    }


def markdown_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", "<br>")


def markdown_code(value: Any) -> str:
    text = "-" if value in (None, "") else str(value)
    return f"`{text}`"


def markdown_csv(values: list[Any]) -> str:
    if not values:
        return "-"
    return ", ".join(str(value) for value in values)


def render_feature_development_plan_markdown(plan: dict[str, Any]) -> str:
    workflow_run_id = str(plan["workflowRunId"])
    feature_path = str(plan["featurePath"])
    machine_plan_path = paths.relative_run_path(workflow_run_id, "feature-development-plan.json")

    lines: list[str] = [
        "# 特性实施计划",
        "",
        "状态：等待 `feature-development-plan-review.subagentPreReview`；材料可提交人工审查后，再等待人工计划评审",
        f"特性：{markdown_code(feature_path)}",
        f"工作流运行号：{markdown_code(workflow_run_id)}",
        f"机器事实源：{markdown_code(machine_plan_path)}",
        "",
        "> 本计划只说明如何落地。需求范围、产品行为、方案取舍以上游 PRD、feature.md、需求方案和特性设计文档为准。",
        "",
        "## 1. 输入锚点",
        "",
        "| 输入 | 路径 | 用途 |",
        "|---|---|---|",
        f"| 特性文档 | {markdown_code(feature_path)} | 产品能力与验收行为来源 |",
        f"| 运行上下文 | {markdown_code(plan.get('sourceContextPath'))} | workflow 输入、写入边界和人工门禁来源 |",
        f"| primary feature evidence | {markdown_code(plan.get('primaryFeatureEvidencePath'))} | 当前特性绑定证据 |",
        f"| spec anchor | {markdown_code(plan.get('specAnchor', {}).get('sourceEvidencePath'))} | 压缩 / 恢复 / 阶段切换后必须重读的规范锚点 |",
    ]
    for artifact in plan.get("requirementArtifactsRead", []):
        if not isinstance(artifact, dict):
            continue
        lines.append(
            f"| {markdown_cell(artifact.get('kind'))} | {markdown_code(artifact.get('path'))} | 上游需求或拆解输入来源 |"
        )

    lines.extend(["", "## 2. 落地路径", ""])
    for item in plan.get("tddFirstOrder", []):
        if not isinstance(item, dict):
            continue
        lines.append(
            f"{item.get('order', '-')}. {markdown_cell(item.get('action'))} "
            f"证据：{markdown_code(item.get('expectedEvidence'))}"
        )

    lines.extend(
        [
            "",
            "## 3. 改动地图",
            "",
            "| 区域 | 文件 / 路径 | 动作 | 落地说明 |",
            "|---|---|---|---|",
        ]
    )
    planned_changes = [
        change
        for change in plan.get("development", {}).get("plannedChanges", [])
        if isinstance(change, dict)
    ]
    for change in planned_changes:
        lines.append(
            "| "
            + " | ".join(
                [
                    markdown_cell(change.get("assetKind")),
                    markdown_code(change.get("pathHint")),
                    markdown_cell(change.get("operation")),
                    markdown_cell(change.get("reason")),
                ]
            )
            + " |"
        )

    test_cases = [case for case in plan.get("test", {}).get("testCases", []) if isinstance(case, dict)]
    test_targets = markdown_csv([case.get("candidatePathHint") for case in test_cases if case.get("candidatePathHint")])
    change_targets = markdown_csv([change.get("pathHint") for change in planned_changes if change.get("pathHint")])
    lines.extend(["", "## 4. TDD 实施任务", ""])
    for index, step in enumerate(plan.get("development", {}).get("implementationSteps", []), start=1):
        if not isinstance(step, dict):
            continue
        evidence = [markdown_code(path) for path in step.get("expectedEvidence", []) if isinstance(path, str)]
        depends_on = markdown_csv(step.get("dependsOn", []))
        lines.extend(
            [
                f"### Task {index}: {markdown_code(step.get('title'))}",
                "",
                f"**目标**：{markdown_cell(step.get('description'))}",
                "",
                f"**依赖**：{markdown_cell(depends_on)}",
                "",
                "**预计改动**：",
                f"- 测试：{markdown_cell(test_targets)}",
                f"- 实现：{markdown_cell(change_targets)}",
                f"- 证据：{markdown_cell(', '.join(evidence) if evidence else '-')}",
                "",
                "**步骤**：",
                "- [ ] 写或选择能先失败的测试，并记录 red 证据。",
                "- [ ] 确认 red 失败原因与当前任务目标一致。",
                "- [ ] 完成最小实现或调整。",
                "- [ ] 运行验证命令并记录 green / unit 证据。",
                "- [ ] 将任务证据写入 `.nucleus/tests/<workflowRunId>/**` 或对应 gate。",
                "",
            ]
        )

    development_specs = plan.get("developmentSpecs") if isinstance(plan.get("developmentSpecs"), dict) else {}
    spec_anchor = plan.get("specAnchor") if isinstance(plan.get("specAnchor"), dict) else {}
    lines.extend(["## 5. 开发规范约束", ""])
    lines.append(f"Spec anchor：{markdown_code(spec_anchor.get('sourceEvidencePath'))}")
    lines.append(f"Facts manifest：{markdown_code(spec_anchor.get('factsManifestHash'))}")
    lines.append(f"Anchor 状态：{markdown_code(spec_anchor.get('status'))}")
    reload_policy = [item for item in spec_anchor.get("reloadPolicy", []) if isinstance(item, str)]
    if reload_policy:
        lines.extend(["", "必须重读规范的时机："])
        for item in reload_policy:
            lines.append(f"- {markdown_cell(item)}")
    anchor_blocking_rules = [item for item in spec_anchor.get("blockingRules", []) if isinstance(item, str)]
    if anchor_blocking_rules:
        lines.extend(["", "Spec anchor 阻塞规则："])
        for item in anchor_blocking_rules:
            lines.append(f"- {markdown_cell(item)}")
    lines.append("")
    lines.append(f"状态：{markdown_code(development_specs.get('status', 'unknown'))}")
    lines.append(f"证据：{markdown_code(development_specs.get('sourceEvidencePath'))}")
    lines.extend(["", "| 规范规则 | 分类 | 状态 |", "|---|---|---|"])
    spec_rules = [item for item in development_specs.get("rules", []) if isinstance(item, dict)]
    if spec_rules:
        for item in spec_rules:
            lines.append(
                "| "
                + " | ".join(
                    [
                        markdown_code(item.get("path")),
                        markdown_cell(item.get("category")),
                        markdown_cell(item.get("status")),
                    ]
                )
                + " |"
            )
    else:
        lines.append("| `docs/specs/**` | missing | 计划评审必须记录 setup gap，后续实现前补齐或取得人工计划豁免 |")
    required_rules = [item for item in development_specs.get("requiredRules", []) if isinstance(item, dict)]
    if required_rules:
        lines.extend(["", "默认必读规则："])
        for item in required_rules:
            state = "存在" if item.get("exists") else "缺失"
            lines.append(f"- [{ 'x' if item.get('exists') else ' ' }] {markdown_code(item.get('path'))}：{markdown_cell(item.get('category'))}（{state}）")
    spec_blocking_rules = [item for item in development_specs.get("blockingRules", []) if isinstance(item, str)]
    if spec_blocking_rules:
        lines.extend(["", "规范阻塞规则："])
        for item in spec_blocking_rules:
            lines.append(f"- {markdown_cell(item)}")
    lines.append("")

    ui_design = plan.get("uiDesign") if isinstance(plan.get("uiDesign"), dict) else {}
    lines.extend(["## 6. UI 设计约束", ""])
    lines.append(f"状态：{markdown_code(ui_design.get('applicability', 'unknown'))}")
    lines.append(f"证据：{markdown_code(ui_design.get('sourceEvidencePath'))}")
    lines.extend(["", "| 设计源 | 状态 | 用途 |", "|---|---|---|"])
    sources = [item for item in ui_design.get("sources", []) if isinstance(item, dict)]
    if sources:
        for source in sources:
            lines.append(
                "| "
                + " | ".join(
                    [
                        markdown_code(source.get("path")),
                        "存在" if source.get("exists") else "缺失",
                        markdown_cell(source.get("kind")),
                    ]
                )
                + " |"
            )
    else:
        lines.append("| - | 未发现 | 若后续修改 UI，仍必须遵循公共组件和既有样式 |")
    lines.extend(["", "| 映射状态 | Pencil frame / UI 状态 | 目标页面 / 弹窗 / Tab | 必要证据 |", "|---|---|---|---|"])
    frame_mappings = [item for item in ui_design.get("frameMappings", []) if isinstance(item, dict)]
    if frame_mappings:
        for mapping in frame_mappings:
            lines.append(
                "| "
                + " | ".join(
                    [
                        markdown_cell(mapping.get("mappingStatus")),
                        markdown_cell(mapping.get("frameName")),
                        markdown_cell(mapping.get("routeOrState") or mapping.get("targetSurface")),
                        markdown_code(mapping.get("requiredEvidence")),
                    ]
                )
                + " |"
            )
    else:
        lines.append("| - | 未发现设计源或当前计划不需要 frame 映射 | - | - |")
    if any(mapping.get("mappingStatus") == "pending-export" for mapping in frame_mappings):
        lines.append("")
        lines.append("`pending-export` 不是可实施状态；写 UI 源码前必须导出或读取真实 frame / 状态，把映射补成 `ready`。")
    contract = ui_design.get("componentStyleContract") if isinstance(ui_design.get("componentStyleContract"), dict) else {}
    lines.extend(["", "公共组件和样式契约：", ""])
    for item in contract.get("mustInspect", []):
        lines.append(f"- [ ] 已读取：{markdown_cell(item)}")
    for item in contract.get("mustUseOrJustify", []):
        lines.append(f"- [ ] 复用或说明理由：{markdown_cell(item)}")
    for item in contract.get("forbidden", []):
        lines.append(f"- [ ] 禁止：{markdown_cell(item)}")
    visual_evidence = [item for item in ui_design.get("visualEvidence", []) if isinstance(item, dict)]
    if visual_evidence:
        lines.extend(["", "视觉证据："])
        for item in visual_evidence:
            required = "必需" if item.get("required") else "可选"
            lines.append(f"- {markdown_cell(item.get('kind'))}：{markdown_code(item.get('path'))}（{required}）")
    blocking_rules = [item for item in ui_design.get("blockingRules", []) if isinstance(item, str)]
    if blocking_rules:
        lines.extend(["", "阻塞规则："])
        for item in blocking_rules:
            lines.append(f"- {markdown_cell(item)}")
    lines.append("")

    lines.extend(
        [
            "## 7. 验证矩阵",
            "",
            "| 验证层级 | 命令 | 覆盖内容 | 证据路径 | 阻塞 |",
            "|---|---|---|---|---|",
        ]
    )
    for command in plan.get("verificationCommands", []):
        if not isinstance(command, dict):
            continue
        lines.append(
            "| "
            + " | ".join(
                [
                    "project",
                    markdown_code(command.get("command")),
                    "当前特性实现后的行为与测试证据",
                    markdown_code(command.get("expectedReportPath")),
                    "是" if command.get("blocking") else "否",
                ]
            )
            + " |"
        )

    lines.extend(
        [
            "",
            "## 8. 失败处理",
            "",
            "| 失败点 | 判断方式 | 处理动作 | 回到哪一步 |",
            "|---|---|---|---|",
        ]
    )
    for action in plan.get("failureRecoveryActions", []):
        lines.append(
            f"| 验证或证据缺失 | 命令失败、red/green 证据缺失或 gate 阻塞 | "
            f"{markdown_cell(action)} | 计划预审或对应 TDD 任务 |"
        )

    lines.extend(["", "## 9. 评审检查点", ""])
    for item in plan.get("humanReviewChecklist", []):
        lines.append(f"- [ ] {markdown_cell(item)}")
    for item in spec_anchor.get("reviewChecklist", []):
        lines.append(f"- [ ] {markdown_cell(item)}")
    for item in development_specs.get("reviewChecklist", []):
        lines.append(f"- [ ] {markdown_cell(item)}")
    for item in ui_design.get("reviewChecklist", []):
        lines.append(f"- [ ] {markdown_cell(item)}")
    lines.extend(
        [
            "- [ ] Markdown 计划与 JSON 机器事实源指向同一 workflowRunId 和 featurePath。",
            "- [ ] UI 设计源存在时，计划已列出 Pencil frame 或用户设计稿映射、公共组件契约和视觉证据路径。",
            "- [ ] 计划通过后，仍必须等明确人工计划确认才能开始写源码或测试。",
            "- [ ] 没有把 `result.json`、`summary.md` 或 `feature-development-plan-review.subagentPreReview` 报告（即使写有材料可提交人工审查）当成人工批准事实。",
            "",
            "## 10. 下一步问题",
            "",
            "实施计划是否通过评审，可以进入实现阶段？",
            "",
        ]
    )
    return "\n".join(lines)


def build_review_notes(
    workflow_run_id: str,
    feature_path: str,
    requirement_evidence: dict[str, Any],
    ui_evidence: dict[str, Any],
    specs_evidence: dict[str, Any],
) -> str:
    requirement_paths = [
        str(item.get("path"))
        for item in requirement_evidence.get("artifacts", [])
        if isinstance(item, dict)
    ]
    return (
        "# Feature Development Prepare Notes\n\n"
        f"- Workflow run: `{workflow_run_id}`\n"
        f"- Primary feature: `{feature_path}`\n"
        f"- Requirement artifacts read: {', '.join(requirement_paths)}\n"
        f"- UI design applicability: `{ui_evidence.get('status')}`\n"
        f"- UI design evidence: `.nucleus/runs/{workflow_run_id}/ui-design-evidence.json`\n"
        f"- Development specs status: `{specs_evidence.get('status')}`\n"
        f"- Development specs evidence: `.nucleus/runs/{workflow_run_id}/development-specs-evidence.json`\n"
        "- Status: reviewable prepare output; subagentPreReview must conclude 材料可提交人工审查 before human review.\n"
    )


def write_blocked_result(
    *,
    repo_root: Path,
    context: dict[str, Any],
    context_rel: str,
    blockers: list[dict[str, Any]],
    gates: list[dict[str, Any]],
    artifact_status: dict[str, str],
) -> None:
    workflow_run_id = str(context["workflowRunId"])
    now = result.now_iso()
    summary = "feature-development-prepare blocked; no plan is safe to generate."
    package = result.make_result(
        context=context,
        context_path=Path(context_rel),
        status="FAILED_BLOCKED",
        started_at=now,
        finished_at=now,
        quality_gates=gates,
        blockers=blockers,
        current_step="feature-development-prepare",
        artifact_status=result.with_result_written(artifact_status),
        blocked_history=result.make_blocked_history("feature-development-prepare", blockers[0]["code"], now),
        resume_policy="rerun-feature-development-prepare-after-fix",
        summary=summary,
        next_actions=["Fix blockers in context, paths, or worktree state, then rerun prepare."],
        human_review_reason=summary,
        human_review_type="feature-development-prepare-blocker-review",
    )
    _, blockers_path = report_path(repo_root, workflow_run_id, "blockers.json")
    schemas.write_json(blockers_path, {"blockers": blockers})
    schemas.write_json(paths.resolve_result_path(repo_root, workflow_run_id), package)


def write_success_result(
    *,
    repo_root: Path,
    context: dict[str, Any],
    context_rel: str,
    gates: list[dict[str, Any]],
    artifact_status: dict[str, str],
) -> None:
    workflow_run_id = str(context["workflowRunId"])
    now = result.now_iso()
    review_surface_path = paths.relative_run_path(workflow_run_id, "feature-development-plan.md")
    summary = (
        "feature-development-prepare generated a Markdown implementation plan for feature-development-plan-review.subagentPreReview-gated human review after 材料可提交人工审查 "
        "and JSON machine facts for downstream workflows."
    )
    package = result.make_result(
        context=context,
        context_path=Path(context_rel),
        status="NEEDS_HUMAN_REVIEW",
        started_at=now,
        finished_at=now,
        quality_gates=gates,
        blockers=[],
        current_step="feature-development-prepare",
        artifact_status=result.with_result_written(artifact_status),
        blocked_history=[],
        resume_policy="resume-after-subagent-pre-review-and-human-review",
        summary=summary,
        next_actions=[
            f"先审 `{review_surface_path}`，并按 `feature-development-plan-review.subagentPreReview` 调度子代理预审；材料可提交人工审查后，再请求人工评审。"
        ],
        human_review_reason=f"Markdown review surface is ready at {review_surface_path}; it is not approved or executed.",
        human_review_type="feature-development-prepare-plan-review",
    )
    schemas.write_json(paths.resolve_result_path(repo_root, workflow_run_id), package)


def prepare_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)

    try:
        context_rel, context_path = resolve_context_path(repo_root, args.context)
        data = context_helpers.load_context(context_path)
        if not isinstance(data, dict):
            raise RunnerError("SCHEMA_VALIDATION_FAILED", "context JSON root 必须是 object")
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [args.context])

    workflow_run_id = str(data["workflowRunId"])
    blockers: list[dict[str, Any]] = []
    gates: list[dict[str, Any]] = []
    artifact_status: dict[str, str] = {}

    try:
        primary, primary_evidence, primary_blockers = inspect_primary_feature(repo_root, data)
        blockers.extend(primary_blockers)
        primary_rel, primary_path = report_path(repo_root, workflow_run_id, "primary-feature-evidence.json")
        schemas.write_json(primary_path, primary_evidence)
        artifact_status["primary-feature-evidence"] = "written"

        requirement_evidence, requirement_blockers = inspect_requirement_reads(repo_root, data)
        blockers.extend(requirement_blockers)
        requirement_rel, requirement_path = report_path(repo_root, workflow_run_id, "requirement-read-evidence.json")
        schemas.write_json(requirement_path, requirement_evidence)
        artifact_status["requirement-read-evidence"] = "written"

        ui_evidence, ui_blockers = inspect_ui_design_sources(repo_root, data)
        blockers.extend(ui_blockers)
        ui_rel, ui_path = report_path(repo_root, workflow_run_id, "ui-design-evidence.json")
        schemas.write_json(ui_path, ui_evidence)
        artifact_status["ui-design-evidence"] = "written"

        specs_evidence = collect_development_spec_rules(repo_root, data)
        specs_rel, specs_path = report_path(repo_root, workflow_run_id, "development-specs-evidence.json")
        schemas.write_json(specs_path, specs_evidence)
        artifact_status["development-specs-evidence"] = "written"

        asset_gate, asset_blockers, asset_report = asset_boundary.evaluate_planned_writes(
            data,
            allow_requirement_write_override=False,
        )
        blockers.extend(asset_blockers)
        asset_rel, asset_path = report_path(repo_root, workflow_run_id, "asset-boundary-gate.json")
        asset_gate["reportPath"] = asset_rel
        schemas.write_json(asset_path, asset_report)
        gates.append(asset_gate)

        dirty_gate, dirty_blockers = evaluate_dirty_gate(repo_root, data)
        blockers.extend(dirty_blockers)
        dirty_rel, dirty_path = report_path(repo_root, workflow_run_id, "dirty-worktree-gate.json")
        dirty_gate["reportPath"] = dirty_rel
        schemas.write_json(dirty_path, dirty_gate)
        gates.append(dirty_gate)

        if blockers or primary is None:
            prepare_rel, prepare_path = report_path(repo_root, workflow_run_id, "feature-development-prepare-gate.json")
            prepare_gate = quality_gate("feature-development-prepare", "blocked", prepare_rel, "prepare blocked before plan generation")
            schemas.write_json(prepare_path, {"gate": prepare_gate, "blockers": blockers})
            gates.append(prepare_gate)
            artifact_status["feature-development-plan-review-gate"] = "blocked"
            write_blocked_result(
                repo_root=repo_root,
                context=data,
                context_rel=context_rel,
                blockers=blockers,
                gates=gates,
                artifact_status=artifact_status,
            )
            return 1

        feature_path = str(primary["featurePath"])
        spec_anchor = build_spec_anchor(
            data,
            feature_path,
            context_rel,
            primary_evidence,
            requirement_evidence,
            ui_evidence,
            specs_evidence,
        )
        anchor_rel, anchor_path = report_path(repo_root, workflow_run_id, "spec-anchor.json")
        schemas.write_json(anchor_path, spec_anchor)
        artifact_status["spec-anchor"] = "written"

        notes_rel, notes_path = report_path(repo_root, workflow_run_id, "feature-doc-review-notes.md")
        write_text(notes_path, build_review_notes(workflow_run_id, feature_path, requirement_evidence, ui_evidence, specs_evidence))
        artifact_status["feature-doc-review-notes"] = "written"

        dev_plan = build_feature_development_plan(data, feature_path, context_rel, requirement_evidence, ui_evidence, specs_evidence, spec_anchor)
        schemas.validate_schema(PLAN_SCHEMA, dev_plan, "feature-development-plan")

        plan_rel, plan_path = report_path(repo_root, workflow_run_id, "feature-development-plan.json")
        schemas.write_json(plan_path, dev_plan)
        artifact_status["feature-development-plan"] = "written"

        plan_md_rel, plan_md_path = report_path(repo_root, workflow_run_id, "feature-development-plan.md")
        write_text(plan_md_path, render_feature_development_plan_markdown(dev_plan))
        artifact_status["feature-development-plan-md"] = "written"

        schema_rel, schema_path = report_path(repo_root, workflow_run_id, "feature-development-plan-schema-gate.json")
        schema_gate = quality_gate(
            "feature-development-plan-schema",
            "passed",
            schema_rel,
            "feature development plan schema passed.",
        )
        schemas.write_json(
            schema_path,
            {"gate": schema_gate, "artifacts": [plan_rel, plan_md_rel, anchor_rel, ui_rel, specs_rel, notes_rel, primary_rel, requirement_rel]},
        )
        gates.append(schema_gate)
        artifact_status["feature-development-plan-schema-gate"] = "passed"

        prepare_rel, prepare_path = report_path(repo_root, workflow_run_id, "feature-development-prepare-gate.json")
        prepare_gate = quality_gate(
            "feature-development-plan-review",
            "pending",
            prepare_rel,
            "feature development plan schema passed; subagentPreReview must conclude 材料可提交人工审查 before human review",
        )
        schemas.write_json(
            prepare_path,
            {
                "gate": prepare_gate,
                "reviewRequired": True,
                "artifacts": [plan_md_rel, plan_rel, anchor_rel, ui_rel, specs_rel, notes_rel, primary_rel, requirement_rel],
            },
        )
        gates.append(prepare_gate)
        artifact_status["feature-development-plan-review-gate"] = "pending"

        write_success_result(repo_root=repo_root, context=data, context_rel=context_rel, gates=gates, artifact_status=artifact_status)
        return 0
    except RunnerError as error:
        blocker = blocker_from_error(error, [context_rel])
        prepare_rel, prepare_path = report_path(repo_root, workflow_run_id, "feature-development-prepare-gate.json")
        prepare_gate = quality_gate("feature-development-prepare", "blocked", prepare_rel, error.message)
        schemas.write_json(prepare_path, {"gate": prepare_gate, "blockers": [blocker]})
        write_blocked_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            blockers=[blocker],
            gates=[*gates, prepare_gate],
            artifact_status={**artifact_status, "feature-development-plan-review-gate": "blocked"},
        )
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Prepare a reviewable Nucleus feature development plan.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare = subparsers.add_parser("prepare", help="Generate a reviewable feature development plan and result package.")
    prepare.add_argument("--repo-root", required=True)
    prepare.add_argument("--context", required=True)
    prepare.set_defaults(func=prepare_command)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
