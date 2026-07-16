#!/usr/bin/env python3
"""Task-list evidence generator for Nucleus feature development."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import paths, result, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError  # noqa: E402


TASK_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-feature-development-task-list.schema.json"
STANDARD_TASKS = [
    ("read-input", "read-input", "读取当前特性的需求拆解输入、关联需求设计产物和现有 docs/features/** 结构。", False),
    ("branch-check", "branch-check", "确认当前仍在正确需求分支，且工作区没有污染当前特性的无关改动。", False),
    ("feature-design", "feature-design", "执行 feature-doc-design，生成或更新当前特性的 docs/features/** 待评审文档。", False),
    (
        "feature-design-review",
        "feature-design-review",
        "先按 `feature-design-review.subagentPreReview` 调度子代理预审设计材料；材料可提交人工审查后，再等待人工评审通过。",
        True,
    ),
    ("implementation-plan", "implementation-plan", "基于当前特性文档、spec anchor、开发规范和 UI 设计证据生成当前特性的实施计划。", False),
    ("implementation-plan-confirmation", "implementation-plan-confirmation", "呈现实施计划，等待确认。", True),
    ("implementation", "implementation", "按计划执行 pre-edit gate，先补测试或测试资产，再实现当前特性覆盖的代码。", False),
    ("verification", "verification", "运行计划声明的验证命令。", False),
    ("multi-review", "multi-review", "调用 multi-review 做 code-review、方案一致性评审和计划满足度评审。", False),
    ("remediation", "remediation", "按评审意见整改，或写明不采纳的技术理由和证据。", False),
    ("remediation-recheck", "remediation-recheck", "调用 multi-review 或等价独立审查能力复核整改结果。", False),
    ("feature-evidence-closure", "feature-evidence-closure", "执行 completion gate，收口当前特性 spec compliance、测试和评审证据。", False),
]
STANDARD_TASK_KINDS = [item[1] for item in STANDARD_TASKS]
SPEC_ANCHOR_REF = ".nucleus/runs/{workflowRunId}/spec-anchor.json"
DEVELOPMENT_SPECS_REF = ".nucleus/runs/{workflowRunId}/development-specs-evidence.json"
UI_DESIGN_REF = ".nucleus/runs/{workflowRunId}/ui-design-evidence.json"
SPEC_COMPLIANCE_REF = ".nucleus/runs/{workflowRunId}/feature-development/spec-compliance-evidence.json"


class SemanticError(Exception):
    pass


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def safe_path(value: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    return path


def git_branch(repo_root: Path) -> str:
    proc = subprocess.run(
        ["git", "branch", "--show-current"],
        cwd=repo_root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    branch = proc.stdout.strip()
    return branch or "UNKNOWN"


def context_branch(context: dict[str, Any]) -> str:
    workspace = context.get("workspace") if isinstance(context.get("workspace"), dict) else {}
    branch = workspace.get("branch")
    if isinstance(branch, str) and branch.strip():
        return branch.strip()
    requirement = context.get("requirement") if isinstance(context.get("requirement"), dict) else {}
    branch = requirement.get("branch")
    if isinstance(branch, str) and branch.strip():
        return branch.strip()
    return "UNKNOWN"


def feature_paths_from_decomposition(data: dict[str, Any]) -> list[str]:
    candidates: list[str] = []
    for key in ("featureDocDesignInputs", "features", "featureImpacts"):
        value = data.get(key)
        if not isinstance(value, list):
            continue
        for item in value:
            if not isinstance(item, dict):
                continue
            feature_path = item.get("featurePath") or item.get("candidateFeaturePath")
            if isinstance(feature_path, str) and feature_path not in candidates:
                candidates.append(feature_path)
    return candidates


def feature_paths_from_context(context: dict[str, Any]) -> list[str]:
    candidates: list[str] = []
    for item in context.get("features", []):
        if not isinstance(item, dict):
            continue
        feature_path = item.get("featurePath")
        if isinstance(feature_path, str) and feature_path not in candidates:
            candidates.append(feature_path)
    return candidates


def make_tasks(feature_path: str) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    for task_id, kind, title, requires_human in STANDARD_TASKS:
        tasks.append(
            {
                "id": task_id,
                "title": title,
                "kind": kind,
                "status": "pending" if task_id == "read-input" else "locked",
                "requiresHumanFact": requires_human,
                "humanFactId": None,
                "evidenceRefs": [feature_path] if task_id == "read-input" else [],
            }
        )
    return tasks


def render_markdown(task_list: dict[str, Any]) -> str:
    lines = [
        "# Feature Development Task List",
        "",
        f"Workflow run: `{task_list['workflowRunId']}`",
        f"Requirement branch: `{task_list['requirementBranch']['expectedBranch']}`",
        "",
        "本文件是宿主 todo/task 的镜像证据。启动 feature-development 后，必须先在当前会话为每个特性创建宿主任务包，并逐项更新状态。",
        "当前特性未完成前，不得开始下一个特性；本清单不能替代设计评审、计划确认、review、整改复核或 PMS 状态。",
        "",
    ]
    for feature in task_list["features"]:
        lines.append(f"## 特性：`{feature['featurePath']}`")
        lines.append("")
        for task in feature["tasks"]:
            checked = "x" if task["status"] == "complete" else " "
            lines.append(f"- [{checked}] {task['title']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def build_task_list(args: argparse.Namespace) -> int:
    repo_root = paths.safe_repo_root(args.repo_root)
    context_path = safe_path(args.context)
    decomposition_path = safe_path(args.decomposition)
    context = load_json(context_path)
    decomposition = load_json(decomposition_path)
    workflow_run_id = str(context["workflowRunId"])
    expected_branch = args.expected_branch or context_branch(context)
    current_branch = git_branch(repo_root)
    branch_status = "confirmed" if current_branch == expected_branch and current_branch != "UNKNOWN" else "needs-human-authorization"
    feature_paths = feature_paths_from_decomposition(decomposition) or feature_paths_from_context(context)
    if not feature_paths:
        raise RunnerError("RELATED_ASSET_MISSING", "缺少可展开的 featurePath")

    task_list = {
        "schemaVersion": "nucleus.feature-development-task-list.v1",
        "workflowRunId": workflow_run_id,
        "status": "ready-for-current-feature" if branch_status == "confirmed" else "blocked",
        "requirementBranch": {
            "currentBranch": current_branch,
            "expectedBranch": expected_branch,
            "status": branch_status,
            "authorizationFactId": None,
        },
        "inputEvidence": {
            "contextPath": f".nucleus/context/{workflow_run_id}.json",
            "requirementDesignRead": True,
            "featureDecompositionRead": True,
            "specAnchorRead": True,
            "requirementDesignRefs": [item.get("path") for item in context.get("inputArtifacts", []) if isinstance(item, dict) and isinstance(item.get("path"), str)],
            "featureDecompositionRef": str(decomposition_path),
            "specAnchorRef": SPEC_ANCHOR_REF.format(workflowRunId=workflow_run_id),
            "developmentSpecsRef": DEVELOPMENT_SPECS_REF.format(workflowRunId=workflow_run_id),
            "uiDesignRef": UI_DESIGN_REF.format(workflowRunId=workflow_run_id),
        },
        "features": [],
        "mrPrReadiness": {
            "status": "blocked",
            "allFeaturesComplete": False,
            "humanPrReviewClaimed": False,
            "mergeApprovalClaimed": False,
            "releaseApprovalClaimed": False,
        },
        "humanApprovalFacts": [],
        "humanApprovalClaimed": False,
        "blockers": [],
    }
    for index, feature_path in enumerate(feature_paths):
        task_list["features"].append(
            {
                "featurePath": feature_path,
                "status": "ready" if index == 0 and branch_status == "confirmed" else "locked",
                "active": index == 0 and branch_status == "confirmed",
                "tasks": make_tasks(feature_path),
            }
        )
    schemas.validate_schema(TASK_SCHEMA, task_list, "feature development task list")
    validate_semantics(task_list)
    write_json(safe_path(args.output), task_list)
    write_text(safe_path(args.summary), render_markdown(task_list))
    return 0


def task_by_kind(feature: dict[str, Any], kind: str) -> dict[str, Any] | None:
    for task in feature.get("tasks", []):
        if isinstance(task, dict) and task.get("kind") == kind:
            return task
    return None


def ordered_tasks_by_kind(feature: dict[str, Any]) -> dict[str, dict[str, Any]]:
    tasks = feature.get("tasks", [])
    if not isinstance(tasks, list):
        raise SemanticError("feature tasks must be an array")
    actual = [task.get("kind") for task in tasks if isinstance(task, dict)]
    if actual != STANDARD_TASK_KINDS:
        raise SemanticError("feature tasks must use the standard task order exactly once")
    by_kind: dict[str, dict[str, Any]] = {}
    for task in tasks:
        if not isinstance(task, dict):
            raise SemanticError("feature task must be an object")
        kind = str(task.get("kind"))
        if kind in by_kind:
            raise SemanticError("feature task kind cannot be duplicated")
        by_kind[kind] = task
    return by_kind


def task_is_complete(task: dict[str, Any]) -> bool:
    return task.get("status") == "complete"


def task_has_ref(task: dict[str, Any], expected_ref: str) -> bool:
    return expected_ref in [ref for ref in task.get("evidenceRefs", []) if isinstance(ref, str)]


def task_has_ref_suffix(task: dict[str, Any], suffix: str) -> bool:
    return any(isinstance(ref, str) and ref.endswith(suffix) for ref in task.get("evidenceRefs", []))


def feature_tasks_are_complete(feature: dict[str, Any]) -> bool:
    return all(task_is_complete(task) for task in ordered_tasks_by_kind(feature).values())


def validate_task_order_and_evidence(feature: dict[str, Any], human_fact_ids: set[str]) -> bool:
    tasks = list(ordered_tasks_by_kind(feature).values())
    found_incomplete = False
    for task in tasks:
        status = task.get("status")
        if status == "complete":
            if found_incomplete:
                raise SemanticError("feature tasks cannot complete out of order")
            if not task.get("evidenceRefs"):
                raise SemanticError("completed feature task must include evidenceRefs")
            if task.get("requiresHumanFact") is True and not task.get("humanFactId"):
                raise SemanticError("completed human task must include humanFactId")
            if task.get("requiresHumanFact") is True and task.get("humanFactId") not in human_fact_ids:
                raise SemanticError("completed human task humanFactId must reference humanApprovalFacts")
            continue
        found_incomplete = True
    return all(task_is_complete(task) for task in tasks)


def validate_semantics(task_list: dict[str, Any]) -> None:
    if task_list.get("humanApprovalClaimed") is not False:
        raise SemanticError("task list cannot claim approval fact")
    human_facts = task_list.get("humanApprovalFacts", [])
    human_fact_ids = {
        item.get("id")
        for item in human_facts
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    } if isinstance(human_facts, list) else set()
    for index, fact in enumerate(human_facts if isinstance(human_facts, list) else []):
        if isinstance(fact, dict) and result.is_forbidden_human_fact_ref(fact.get("evidencePath")):
            raise SemanticError(
                f"humanApprovalFacts[{index}].evidencePath cannot use summary/result/candidate/review reports as human facts"
            )
    branch = task_list["requirementBranch"]
    input_evidence = task_list.get("inputEvidence", {})
    if input_evidence.get("specAnchorRead") is not True:
        raise SemanticError("feature development task list must record specAnchorRead=true")
    workflow_run_id = str(task_list.get("workflowRunId"))
    expected_spec_anchor = SPEC_ANCHOR_REF.format(workflowRunId=workflow_run_id)
    expected_specs = DEVELOPMENT_SPECS_REF.format(workflowRunId=workflow_run_id)
    expected_ui_design = UI_DESIGN_REF.format(workflowRunId=workflow_run_id)
    expected_spec_compliance = SPEC_COMPLIANCE_REF.format(workflowRunId=workflow_run_id)
    if input_evidence.get("specAnchorRef") != expected_spec_anchor:
        raise SemanticError("feature development task list must bind current-run spec anchor")
    if input_evidence.get("developmentSpecsRef") != expected_specs:
        raise SemanticError("feature development task list must bind current-run development specs evidence")
    if input_evidence.get("uiDesignRef") != expected_ui_design:
        raise SemanticError("feature development task list must bind current-run UI design evidence")
    if branch["status"] == "confirmed" and branch["currentBranch"] != branch["expectedBranch"]:
        raise SemanticError("confirmed requirement branch must match expected branch")
    if branch["status"] != "confirmed":
        if task_list.get("status") != "blocked":
            raise SemanticError("unconfirmed requirement branch requires blocked task list")
        if any(feature.get("active") is True or feature.get("status") != "locked" for feature in task_list["features"]):
            raise SemanticError("features cannot unlock before requirement branch is confirmed")
    mr = task_list["mrPrReadiness"]
    if mr["humanPrReviewClaimed"] or mr["mergeApprovalClaimed"] or mr["releaseApprovalClaimed"]:
        raise SemanticError("task list cannot claim PR review, merge, or release approval")
    features = task_list["features"]
    semantic_complete_by_feature = []
    for feature in features:
        tasks_complete = validate_task_order_and_evidence(feature, human_fact_ids)
        semantic_complete_by_feature.append(tasks_complete)
        if feature["status"] == "complete" and not tasks_complete:
            raise SemanticError("feature cannot be complete before all standard tasks complete")
        if tasks_complete and feature["status"] != "complete":
            raise SemanticError("feature status must match completed standard tasks")
    all_complete = all(semantic_complete_by_feature)
    if mr["allFeaturesComplete"] != all_complete:
        raise SemanticError("mrPrReadiness.allFeaturesComplete must match feature task completion")
    if mr["status"] == "ready-for-draft" and not all_complete:
        raise SemanticError("MR/PR readiness requires all features complete")
    if mr["status"] == "ready-for-draft" and branch["status"] != "confirmed":
        raise SemanticError("MR/PR readiness requires confirmed requirement branch")
    if task_list.get("status") == "complete" and not all_complete:
        raise SemanticError("task list cannot be complete before all feature tasks complete")

    previous_complete = True
    active_count = 0
    for feature in features:
        if feature.get("active") is True:
            active_count += 1
        if not previous_complete and feature["status"] != "locked":
            raise SemanticError("next feature cannot unlock before previous feature completes")
        feature_path = feature["featurePath"]
        for task in feature["tasks"]:
            for ref in task.get("evidenceRefs", []):
                if isinstance(ref, str) and ref.startswith("docs/features/") and ref != feature_path:
                    raise SemanticError("task evidence references another feature")
        implementation = task_by_kind(feature, "implementation")
        design_review = task_by_kind(feature, "feature-design-review")
        implementation_plan = task_by_kind(feature, "implementation-plan")
        plan_confirm = task_by_kind(feature, "implementation-plan-confirmation")
        feature_closure = task_by_kind(feature, "feature-evidence-closure")
        if implementation_plan and implementation_plan["status"] in {"complete"}:
            for expected_ref, label in (
                (expected_spec_anchor, "spec anchor"),
                (expected_specs, "development specs evidence"),
                (expected_ui_design, "UI design evidence"),
            ):
                if not task_has_ref(implementation_plan, expected_ref):
                    raise SemanticError(f"completed implementation-plan task must include {label}")
        if implementation and implementation["status"] in {"in-progress", "complete"}:
            if not design_review or design_review["status"] != "complete" or not design_review.get("humanFactId"):
                raise SemanticError("implementation cannot start before feature design review is complete")
            if not plan_confirm or plan_confirm["status"] != "complete" or not plan_confirm.get("humanFactId"):
                raise SemanticError("implementation cannot start before implementation plan confirmation")
            if not implementation_plan or not task_has_ref(implementation_plan, expected_spec_anchor):
                raise SemanticError("implementation cannot start before implementation plan binds spec anchor")
        if feature_closure and feature_closure["status"] == "complete":
            if not task_has_ref(feature_closure, expected_spec_compliance):
                raise SemanticError("completed feature-evidence-closure task must include spec compliance evidence")
            if not task_has_ref_suffix(feature_closure, "feature-completion-evidence.json"):
                raise SemanticError("completed feature-evidence-closure task must include feature completion evidence")
        previous_complete = feature["status"] == "complete"
    if active_count > 1:
        raise SemanticError("only one feature can be active")


def validate_task_list(args: argparse.Namespace) -> int:
    data = load_json(safe_path(args.task_list))
    schemas.validate_schema(TASK_SCHEMA, data, "feature development task list")
    validate_semantics(data)
    print("OK: feature development task list is valid")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build-task-list")
    build.add_argument("--repo-root", required=True)
    build.add_argument("--context", required=True)
    build.add_argument("--decomposition", required=True)
    build.add_argument("--output", required=True)
    build.add_argument("--summary", required=True)
    build.add_argument("--expected-branch")
    build.set_defaults(func=build_task_list)

    validate = sub.add_parser("validate-task-list")
    validate.add_argument("--repo-root", required=True)
    validate.add_argument("--task-list", required=True)
    validate.set_defaults(func=validate_task_list)
    args = parser.parse_args()
    try:
        return int(args.func(args))
    except (RunnerError, SemanticError) as error:
        print(f"FAILED_BLOCKED: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
