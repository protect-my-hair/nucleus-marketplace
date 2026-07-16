#!/usr/bin/env python3
"""Task-list evidence generator for Nucleus requirement design."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any


SKILLS_ROOT = Path(__file__).resolve().parents[2]
SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILLS_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILLS_ROOT))

from _shared.nucleus_runtime import paths, result, schemas  # noqa: E402
from _shared.nucleus_runtime.blockers import RunnerError  # noqa: E402


TASK_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-requirement-design-task-list.schema.json"
ACCEPTED_STATES = {"accepted", "conditional-accepted"}
FORBIDDEN_HUMAN_FACT_TOKENS = (
    "summary.md",
    "result.json",
    "solution-candidates.json",
    "implementation-solution-candidate.md",
    "decomposition-candidate.json",
    "decomposition-candidate.md",
    "multi-review-report.json",
    "review-report.json",
)
STANDARD_TASKS = [
    ("accepted-requirement-read", "accepted-requirement-read", "读取 PRD、需求分析、接纳事实和需求目录。", False),
    ("design-size-classification", "design-size-classification", "读取 evaluation.md 的需求尺寸，说明设计规模和初始设计深度。", False),
    ("solution-options", "solution-options", "调用 requirement-solution-design 生成方案候选。", False),
    ("solution-option-selection", "solution-option-selection", "在对话中呈现方案候选，等待明确选择。", True),
    ("implementation-solution", "implementation-solution", "基于已选方案生成需求实现方案。", False),
    (
        "implementation-solution-review",
        "implementation-solution-review",
        "先按 `implementation-solution-review.subagentPreReview` 调度子代理预审；材料可提交人工审查后，再完成需求实现方案人工评审。",
        True,
    ),
    ("product-sub-requirements", "product-sub-requirements", "判断并生成产品子需求拆分。", False),
    ("product-sub-requirements-review", "product-sub-requirements-review", "完成产品子需求拆分评审或记录非跨产品跳过事实。", True),
    ("feature-decomposition-plan", "feature-decomposition-plan", "生成当前产品特性拆解方案和计划。", False),
    (
        "feature-decomposition-plan-review",
        "feature-decomposition-plan-review",
        "先按 `feature-decomposition-plan-review.subagentPreReview` 调度子代理预审；材料可提交人工审查后，再完成特性拆解方案和计划人工评审。",
        True,
    ),
    ("decomposition-candidate", "decomposition-candidate", "输出需求到特性的拆解结果。", False),
    ("formal-design-handoff", "formal-design-handoff", "写入正式需求设计文档，生成 feature-doc-design 输入并移交。", False),
]
STANDARD_TASK_KINDS = [item[1] for item in STANDARD_TASKS]
DESIGN_PROFILES = {
    "XS": {
        "displaySize": "XS / 极小型需求",
        "designScale": "轻量设计",
        "designDepth": "压缩设计，只说明变更点、影响范围、特性归属和验收边界",
        "formalTemplate": "skills/requirement-design/assets/xs-design-template.md",
        "candidatePolicy": "不伪造多个候选，只说明直接方案和被拒绝替代思路",
        "gatePolicy": "减少门禁；保留方案边界确认和轻量设计复核，非跨产品子需求用跳过事实记录",
        "featureBreakdownDepth": "压缩特性归属和压缩四段式输入",
        "downstreamMode": "full-design",
    },
    "S": {
        "displaySize": "S / 小型需求",
        "designScale": "简版设计",
        "designDepth": "简版设计，覆盖单场景、影响范围、特性归属、压缩四段式输入和验收规格",
        "formalTemplate": "skills/requirement-design/assets/s-design-template.md",
        "candidatePolicy": "以主方案为主，必要时列一个轻量替代，不为凑数量伪造候选",
        "gatePolicy": "减少门禁；保留主方案确认和方案复核，产品子需求按非跨产品跳过事实处理",
        "featureBreakdownDepth": "压缩四段式输入，特性边界必须清楚",
        "downstreamMode": "full-design",
    },
    "M": {
        "displaySize": "M / 中等规模需求",
        "designScale": "标准需求设计",
        "designDepth": "标准需求设计，覆盖业务流程、数据流、实现原理、特性拆解和测试规格",
        "formalTemplate": "skills/requirement-design/assets/m-design-template.md",
        "candidatePolicy": "强制 2 到 3 个真实可比较候选；确无其他方案时说明不成立原因",
        "gatePolicy": "保持方案评审和特性拆解评审",
        "featureBreakdownDepth": "完整四段式输入",
        "downstreamMode": "full-design",
    },
    "L": {
        "displaySize": "L / 大型需求",
        "designScale": "深设计",
        "designDepth": "深设计，增加子需求拆分、架构风险、风险矩阵、回退口径和多方评审",
        "formalTemplate": "skills/requirement-design/assets/l-design-template.md",
        "candidatePolicy": "强制 2 到 3 个真实可比较候选，必须带权衡矩阵和风险说明",
        "gatePolicy": "增加子需求评审和架构风险评审",
        "featureBreakdownDepth": "完整四段式输入，并标注风险、依赖和协作方",
        "downstreamMode": "full-design",
    },
    "XL": {
        "displaySize": "XL / 超大型或待拆分需求",
        "designScale": "拆分 / 探索优先",
        "designDepth": "不直接产出完整实现设计，只产出能力域、拆分计划、spike 计划和重估条件",
        "formalTemplate": "skills/requirement-design/assets/xl-discovery-template.md",
        "candidatePolicy": "产出方向和验证计划，不承诺完整方案",
        "gatePolicy": "停在拆分或 spike 评审，不得直接进入开发准备",
        "featureBreakdownDepth": "只到能力域和后续拆分计划",
        "downstreamMode": "discovery-only",
    },
}

SIZE_ALIASES = {
    "XS": "XS",
    "极小型": "XS",
    "极小型需求": "XS",
    "S": "S",
    "小型": "S",
    "小型需求": "S",
    "M": "M",
    "中等": "M",
    "中等规模": "M",
    "中等规模需求": "M",
    "L": "L",
    "大型": "L",
    "大型需求": "L",
    "XL": "XL",
    "超大型": "XL",
    "超大型需求": "XL",
    "待拆分": "XL",
}

TASK_TITLE_OVERRIDES = {
    "XS": {
        "solution-options": "确认单点直接方案和被拒绝替代思路，不伪造多个候选。",
        "solution-option-selection": "在对话中确认直接方案、边界和验收，不等待虚假的多方案选择。",
        "implementation-solution-review": "完成轻量设计复核。",
        "product-sub-requirements-review": "记录非跨产品 / 无子需求拆分的跳过事实。",
        "feature-decomposition-plan": "生成压缩特性归属和压缩四段式输入。",
        "feature-decomposition-plan-review": "完成特性归属轻量复核。",
        "formal-design-handoff": "按 XS 模板写入正式需求设计说明书并移交。",
    },
    "S": {
        "solution-options": "生成主方案，必要时说明轻量替代方案为什么不采用。",
        "solution-option-selection": "在对话中确认主方案、限制和验收边界。",
        "implementation-solution-review": "完成简版设计方案复核。",
        "product-sub-requirements-review": "记录非跨产品跳过事实或轻量子需求复核事实。",
        "feature-decomposition-plan": "生成压缩特性拆解和四段式输入摘要。",
        "feature-decomposition-plan-review": "完成特性拆解轻量复核。",
        "formal-design-handoff": "按 S 模板写入正式需求设计说明书并移交。",
    },
    "M": {
        "formal-design-handoff": "按 M 模板写入正式需求设计说明书并移交。",
    },
    "L": {
        "solution-options": "生成 2 到 3 个候选，带权衡矩阵、架构风险和验证策略。",
        "implementation-solution-review": "先按 `implementation-solution-review.subagentPreReview` 调度子代理预审；材料可提交人工审查后，再完成需求实现方案和架构风险人工评审。",
        "product-sub-requirements-review": "完成产品子需求拆分和跨域协作评审。",
        "feature-decomposition-plan-review": "完成特性拆解方案、依赖和风险矩阵评审。",
        "formal-design-handoff": "按 L 模板写入深设计说明书并移交。",
    },
    "XL": {
        "solution-options": "生成候选方向、discovery / spike 计划和拆分方向，不承诺完整方案。",
        "solution-option-selection": "在对话中确认探索方向、拆分边界和验证目标。",
        "implementation-solution": "输出探索型方案，不写可直接实施的完整实现方案。",
        "implementation-solution-review": "完成 discovery / spike 计划评审。",
        "product-sub-requirements": "输出能力域和后续子需求拆分计划。",
        "product-sub-requirements-review": "完成能力域拆分和 spike 评审后 STOP。",
        "feature-decomposition-plan": "只输出能力域到 feature path 的归属建议和拆分计划。",
        "feature-decomposition-plan-review": "记录不得直接进入 feature-doc-design 的阻塞事实。",
        "decomposition-candidate": "输出探索型拆分结果，不生成完整四段式特性设计。",
        "formal-design-handoff": "按 XL discovery 模板写入探索设计说明书，不移交开发准备。",
    },
}

HUMAN_FACT_OVERRIDES = {
    "XS": {
        "product-sub-requirements-review": False,
        "feature-decomposition-plan-review": False,
    },
    "S": {
        "product-sub-requirements-review": False,
        "feature-decomposition-plan-review": False,
    },
}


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


def resolve_expected_report_path(repo_root: Path, workflow_run_id: str, value: str, expected: str) -> Path:
    rel_path, resolved = paths.resolve_report_path(repo_root, workflow_run_id, value)
    expected_rel = f".nucleus/runs/{workflow_run_id}/requirement-design/{expected}"
    if rel_path != expected_rel:
        raise RunnerError(
            "RUNNER_WRITE_BOUNDARY_VIOLATION",
            f"requirement-design runtime 只能写 {expected_rel}，不得写入下游资产或任意路径: {rel_path}",
        )
    return resolved


def context_requirement(context: dict[str, Any]) -> dict[str, Any]:
    requirement = context.get("requirement")
    return requirement if isinstance(requirement, dict) else {}


def requirement_id(context: dict[str, Any]) -> str | None:
    requirement = context_requirement(context)
    value = requirement.get("id") or requirement.get("requirementId")
    return str(value) if value else None


def requirement_dir(context: dict[str, Any], req_id: str | None) -> str:
    requirement = context_requirement(context)
    value = requirement.get("dir") or requirement.get("requirementDir")
    if isinstance(value, str) and value.strip():
        return value.rstrip("/") + "/"
    slug = req_id or "local-requirement"
    return f"docs/requirement/{slug}/"


def acceptance_state(context: dict[str, Any]) -> str:
    requirement = context_requirement(context)
    value = requirement.get("acceptanceState") or requirement.get("status")
    if isinstance(value, str) and value:
        return value
    return "unknown"


def requirement_fact_refs(context: dict[str, Any]) -> list[str]:
    refs: list[str] = []
    for item in context.get("inputArtifacts", []):
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        if isinstance(path, str) and path.startswith("docs/requirement/"):
            refs.append(path)
    return refs


def normalize_requirement_size(value: Any) -> str | None:
    if isinstance(value, dict):
        for key in ("size", "requirementSize", "需求尺寸"):
            normalized = normalize_requirement_size(value.get(key))
            if normalized:
                return normalized
        return None
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    upper = text.upper()
    if upper in DESIGN_PROFILES:
        return upper
    marker_match = re.search(r"(?<![A-Z])(?:XS|XL|S|M|L)(?![A-Z])", upper)
    if marker_match:
        return marker_match.group(0)
    for token, size in SIZE_ALIASES.items():
        if token in DESIGN_PROFILES:
            continue
        if token in text:
            return size
    return None


def extract_size_from_evaluation(text: str) -> str | None:
    section_match = re.search(r"需求尺寸[\s\S]{0,500}", text)
    haystack = section_match.group(0) if section_match else text
    return normalize_requirement_size(haystack)


def size_from_context(context: dict[str, Any], repo_root: Path, req_dir: str) -> tuple[str, str]:
    requirement = context_requirement(context)
    for key in ("requirementSize", "size", "designSize", "需求尺寸"):
        normalized = normalize_requirement_size(requirement.get(key))
        if normalized:
            return normalized, f"context.requirement.{key}"
    sizing = context.get("requirementSizing")
    normalized = normalize_requirement_size(sizing)
    if normalized:
        return normalized, "context.requirementSizing"
    evaluation_path = repo_root / req_dir / "evaluation.md"
    if evaluation_path.is_file():
        normalized = extract_size_from_evaluation(evaluation_path.read_text(encoding="utf-8"))
        if normalized:
            return normalized, f"{req_dir}evaluation.md"
    return "M", "default:M"


def design_profile(context: dict[str, Any], repo_root: Path, req_dir: str) -> dict[str, Any]:
    size, source = size_from_context(context, repo_root, req_dir)
    profile = dict(DESIGN_PROFILES[size])
    profile["size"] = size
    profile["source"] = source
    return profile


def task_title(kind: str, default: str, size: str) -> str:
    return TASK_TITLE_OVERRIDES.get(size, {}).get(kind, default)


def task_requires_human(kind: str, default: bool, size: str) -> bool:
    return HUMAN_FACT_OVERRIDES.get(size, {}).get(kind, default)


def make_tasks(accepted: bool, requirement_dir_value: str, profile: dict[str, Any]) -> list[dict[str, Any]]:
    tasks: list[dict[str, Any]] = []
    size = str(profile["size"])
    for index, (task_id, kind, title, requires_human) in enumerate(STANDARD_TASKS):
        tasks.append(
            {
                "id": task_id,
                "title": task_title(kind, title, size),
                "kind": kind,
                "status": "pending" if index == 0 and accepted else "locked",
                "requiresHumanFact": task_requires_human(kind, requires_human, size),
                "humanFactId": None,
                "evidenceRefs": [requirement_dir_value] if index == 0 else [],
            }
        )
    return tasks


def render_markdown(task_list: dict[str, Any]) -> str:
    lines = [
        "# 需求设计任务清单",
        "",
        f"Workflow run: `{task_list['workflowRunId']}`",
        f"Requirement: `{task_list['requirement']['requirementId']}`",
        f"需求尺寸: `{task_list['designProfile']['displaySize']}`",
        f"正式模板: `{task_list['designProfile']['formalTemplate']}`",
        "",
        "这些任务必须同步到宿主 todo / task 中逐项执行。候选文件和 result 只能记录事实，不能制造人工选择或评审事实。",
        "",
    ]
    for task in task_list["tasks"]:
        checked = "x" if task["status"] == "complete" else " "
        lines.append(f"- [{checked}] {task['title']}")
    return "\n".join(lines).rstrip() + "\n"


def ordered_tasks_by_kind(task_list: dict[str, Any]) -> dict[str, dict[str, Any]]:
    tasks = task_list.get("tasks", [])
    if not isinstance(tasks, list):
        raise SemanticError("requirement design tasks must be an array")
    actual = [task.get("kind") for task in tasks if isinstance(task, dict)]
    if actual != STANDARD_TASK_KINDS:
        raise SemanticError("requirement design tasks must use the standard task order exactly once")
    by_kind: dict[str, dict[str, Any]] = {}
    for task in tasks:
        if not isinstance(task, dict):
            raise SemanticError("requirement design task must be an object")
        kind = str(task.get("kind"))
        if kind in by_kind:
            raise SemanticError("requirement design task kind cannot be duplicated")
        by_kind[kind] = task
    return by_kind


def task_is_complete(task: dict[str, Any]) -> bool:
    return task.get("status") == "complete"


def human_fact_is_forbidden(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return True
    normalized = value.strip()
    return result.is_forbidden_human_fact_ref(normalized) or any(
        token in normalized for token in FORBIDDEN_HUMAN_FACT_TOKENS
    )


def evidence_refs_include_forbidden_human_fact_source(task: dict[str, Any]) -> bool:
    refs = task.get("evidenceRefs")
    if not isinstance(refs, list):
        return True
    for ref in refs:
        if not isinstance(ref, str) or human_fact_is_forbidden(ref):
            return True
    return False


def validate_task_order_and_evidence(task_list: dict[str, Any]) -> bool:
    tasks = list(ordered_tasks_by_kind(task_list).values())
    human_facts = task_list.get("humanApprovalFacts", [])
    human_fact_ids = {
        item.get("id")
        for item in human_facts
        if isinstance(item, dict) and isinstance(item.get("id"), str)
    } if isinstance(human_facts, list) else set()
    for index, fact in enumerate(human_facts if isinstance(human_facts, list) else []):
        if isinstance(fact, dict) and human_fact_is_forbidden(fact.get("evidencePath")):
            raise SemanticError(
                f"humanApprovalFacts[{index}].evidencePath cannot use summary/result/candidate/review reports as human facts"
            )
    found_incomplete = False
    for task in tasks:
        status = task.get("status")
        if status == "complete":
            if found_incomplete:
                raise SemanticError("requirement design tasks cannot complete out of order")
            if not task.get("evidenceRefs"):
                raise SemanticError("completed requirement design task must include evidenceRefs")
            if task.get("requiresHumanFact") is True:
                if human_fact_is_forbidden(task.get("humanFactId")):
                    raise SemanticError("completed human task must include a real humanFactId")
                if task.get("humanFactId") not in human_fact_ids:
                    raise SemanticError("completed human task humanFactId must reference humanApprovalFacts")
                if evidence_refs_include_forbidden_human_fact_source(task):
                    raise SemanticError("completed human task evidenceRefs cannot use summary/result/candidate/review reports as human facts")
            continue
        found_incomplete = True
    return all(task_is_complete(task) for task in tasks)


def validate_semantics(task_list: dict[str, Any]) -> None:
    if task_list.get("humanApprovalClaimed") is not False:
        raise SemanticError("task list cannot claim approval fact")
    input_evidence = task_list["inputEvidence"]
    accepted = input_evidence["acceptanceState"] in ACCEPTED_STATES
    if not accepted:
        if task_list.get("status") != "blocked":
            raise SemanticError("unaccepted requirement requires blocked task list")
        if any(task.get("status") != "locked" for task in task_list["tasks"]):
            raise SemanticError("tasks cannot unlock before requirement is accepted")

    readiness = task_list["featureDocDesignReadiness"]
    if (
        readiness["pmsStateClaimed"]
        or readiness["humanPrReviewClaimed"]
        or readiness["mergeApprovalClaimed"]
        or readiness["releaseApprovalClaimed"]
    ):
        raise SemanticError("task list cannot claim PMS, PR review, merge, or release approval")

    tasks_complete = validate_task_order_and_evidence(task_list)
    if readiness["allDesignTasksComplete"] != tasks_complete:
        raise SemanticError("featureDocDesignReadiness.allDesignTasksComplete must match task completion")
    if readiness["status"] == "ready" and not tasks_complete:
        raise SemanticError("feature-doc-design readiness requires all requirement design tasks complete")
    design_profile_value = task_list.get("designProfile")
    if isinstance(design_profile_value, dict) and design_profile_value.get("downstreamMode") == "discovery-only":
        if readiness["status"] == "ready":
            raise SemanticError("XL discovery-only design cannot mark feature-doc-design readiness as ready")
    if task_list.get("status") == "complete" and not tasks_complete:
        raise SemanticError("task list cannot be complete before all requirement design tasks complete")
    if tasks_complete and task_list.get("status") != "complete":
        raise SemanticError("task list status must match completed requirement design tasks")

    by_kind = ordered_tasks_by_kind(task_list)
    if task_is_complete(by_kind["implementation-solution"]) and not task_is_complete(by_kind["solution-option-selection"]):
        raise SemanticError("implementation solution cannot complete before solution option selection")
    if task_is_complete(by_kind["product-sub-requirements"]) and not task_is_complete(by_kind["implementation-solution-review"]):
        raise SemanticError("product sub-requirements cannot start before implementation solution review")
    if task_is_complete(by_kind["feature-decomposition-plan"]) and not task_is_complete(by_kind["product-sub-requirements-review"]):
        raise SemanticError("feature decomposition plan cannot start before product sub-requirements review")
    if task_is_complete(by_kind["decomposition-candidate"]) and not task_is_complete(by_kind["feature-decomposition-plan-review"]):
        raise SemanticError("decomposition candidate cannot complete before feature decomposition plan review")
    if task_is_complete(by_kind["formal-design-handoff"]) and not task_is_complete(by_kind["decomposition-candidate"]):
        raise SemanticError("formal design handoff cannot complete before decomposition candidate")


def build_task_list(args: argparse.Namespace) -> int:
    repo_root = paths.safe_repo_root(args.repo_root)
    context_path = safe_path(args.context)
    context = load_json(context_path)
    workflow_run_id = str(context["workflowRunId"])
    req_id = requirement_id(context)
    req_dir = requirement_dir(context, req_id)
    state = acceptance_state(context)
    accepted = state in ACCEPTED_STATES
    profile = design_profile(context, repo_root, req_dir)
    task_list = {
        "schemaVersion": "nucleus.requirement-design-task-list.v1",
        "workflowRunId": workflow_run_id,
        "status": "ready" if accepted else "blocked",
        "inputEvidence": {
            "contextPath": f".nucleus/context/{workflow_run_id}.json",
            "requirementFactsRead": True,
            "acceptanceState": state,
            "requirementFactRefs": requirement_fact_refs(context),
        },
        "requirement": {
            "requirementId": req_id,
            "requirementDir": req_dir,
        },
        "designProfile": profile,
        "tasks": make_tasks(accepted, req_dir, profile),
        "featureDocDesignReadiness": {
            "status": "blocked",
            "allDesignTasksComplete": False,
            "pmsStateClaimed": False,
            "humanPrReviewClaimed": False,
            "mergeApprovalClaimed": False,
            "releaseApprovalClaimed": False,
        },
        "humanApprovalFacts": [],
        "humanApprovalClaimed": False,
        "blockers": [],
    }
    schemas.validate_schema(TASK_SCHEMA, task_list, "requirement design task list")
    validate_semantics(task_list)
    output_path = resolve_expected_report_path(repo_root, workflow_run_id, args.output, "tasks.json")
    summary_path = resolve_expected_report_path(repo_root, workflow_run_id, args.summary, "tasks.md")
    write_json(output_path, task_list)
    write_text(summary_path, render_markdown(task_list))
    return 0


def validate_task_list(args: argparse.Namespace) -> int:
    paths.safe_repo_root(args.repo_root)
    data = load_json(safe_path(args.task_list))
    schemas.validate_schema(TASK_SCHEMA, data, "requirement design task list")
    validate_semantics(data)
    print("OK: requirement design task list is valid")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    build = sub.add_parser("build-task-list")
    build.add_argument("--repo-root", required=True)
    build.add_argument("--context", required=True)
    build.add_argument("--output", required=True)
    build.add_argument("--summary", required=True)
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
