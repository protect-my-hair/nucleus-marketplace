#!/usr/bin/env python3
"""Requirement analysis runtime for packaged Nucleus Skills."""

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


CANDIDATE_SCHEMA = SKILL_ROOT / "assets" / "Nucleus-requirement-analysis-package.schema.json"
LEGACY_PREFIXES = (".autocode/", ".claude/notepads/", "docs/bugfix/")
FORMAL_FILES = {
    "prd": "prd.md",
    "evaluation": "evaluation.md",
}
FORMAL_CANDIDATES = {
    "prd": "prd-candidate.md",
    "evaluation": "evaluation-candidate.md",
}
CLARIFICATION_OUTPUT_FILENAMES = (
    "input-evidence.json",
    "product-context-evidence.json",
    "feature-coverage-evidence.json",
    "architecture-context-evidence.json",
    "implementation-scan-evidence.json",
    "asset-boundary-gate.json",
    "understanding.md",
    "clarification-questions.json",
    "clarification-transcript.md",
    "clarification-candidate.md",
    "clarification-gate.json",
    "blockers.json",
)
ANALYZE_OUTPUT_FILENAMES = (
    *CLARIFICATION_OUTPUT_FILENAMES,
    "clarification-answers.json",
    "prd-candidate.md",
    "evaluation-candidate.md",
    "workload-estimate.json",
    "acceptance-recommendation.json",
    "analysis-package.json",
    "artifact-generation-gate.json",
    "write-plan.json",
)
POST_CLARIFICATION_OUTPUT_FILENAMES = tuple(
    filename
    for filename in ANALYZE_OUTPUT_FILENAMES
    if filename
    not in {
        *CLARIFICATION_OUTPUT_FILENAMES,
        "clarification-answers.json",
    }
)
DRAFT_DOCS_OUTPUT_FILENAMES = (
    "write-plan.json",
    "draft-docs-gate.json",
    "review-gate.json",
    "blockers.json",
)
REQUIRED_APPROVAL_FIELDS = ("id", "factType", "approver", "role", "approvedAt", "reason", "evidencePath", "source")
APPROVAL_POLICIES_BY_MODE = {
    "pms-driven": {
        "writePolicy": "pms-authorized-write",
        "boundary": "pms-authorized-write",
        "sources": {"pms"},
        "roles": {"product-manager", "pms-operator", "requirement-owner"},
    },
}
DRAFT_POLICIES_BY_MODE = {
    "pms-driven": {
        "writePolicy": "draft-review-write",
        "boundary": "draft-review-write",
    },
    "standalone-assistant": {
        "writePolicy": "draft-review-write",
        "boundary": "draft-review-write",
    },
}
WORKLOAD_ITEM_NAMES = [
    "需求继续澄清",
    "技术穿刺",
    "产品设计",
    "技术设计",
    "前端编码调测",
    "后端编码调测",
    "数据迁移",
    "外部系统联调",
    "权限配置与部署",
    "开发自测",
    "验证测试",
    "回归测试",
    "发布与观察",
]
DRAFT_STATUS_BODY_MARKERS = ("待评审草稿", "本草稿", "等待人工评审")
AUDIT_DIMENSIONS = [
    {
        "id": "problem",
        "label": "需求本质",
        "question": "这个需求想解决什么问题？",
        "impact": "high",
        "pushUntil": "说清真实痛点、受影响对象和不解决时的后果。",
        "redFlags": ["提升效率", "方便管理", "体验更好", "看情况"],
        "goodEnoughCriteria": "能写出具体问题、当前影响和需求成立原因。",
        "followUpPrompt": "请说清具体痛点：谁现在因为这个问题受影响，不做会造成什么后果？",
    },
    {
        "id": "users-scenarios",
        "label": "用户和场景",
        "question": "这个需求面向谁、在哪些场景下使用？",
        "impact": "high",
        "pushUntil": "说清具体角色、触发时机、操作前后状态和看完后要做的决策。",
        "redFlags": ["所有人", "管理者", "支持查看", "提升效率", "方便管理"],
        "goodEnoughCriteria": "能写出至少一个具体用户故事和使用场景。",
        "followUpPrompt": "请具体到角色和场景：谁在什么时候打开它，看完后要做什么决策？",
    },
    {
        "id": "status-quo",
        "label": "现状替代方案",
        "question": "现在用户怎么解决这个问题，哪怕是手工、表格或临时流程？",
        "impact": "high",
        "pushUntil": "说清当前替代流程、耗时或风险，以及为什么现状不可接受。",
        "redFlags": ["现在没有", "没人处理", "不清楚", "以后再看"],
        "goodEnoughCriteria": "能说明当前 workaround、成本和痛感。",
        "followUpPrompt": "请补充现状做法：现在靠什么绕过去，这个做法消耗多少时间或带来什么风险？",
    },
    {
        "id": "first-scope",
        "label": "首版范围",
        "question": "首版必须包含哪些能力，哪些可以后续补齐？",
        "impact": "high",
        "pushUntil": "说清首版必须项、可后置项和最窄可验收切口。",
        "redFlags": ["都要", "完整支持", "首版简单做", "先都放上"],
        "goodEnoughCriteria": "能区分 must-have、later 和首版验收切口。",
        "followUpPrompt": "请把首版压到最小：哪些必须本轮交付，哪些明确后续再做？",
    },
    {
        "id": "boundaries",
        "label": "边界",
        "question": "哪些内容本轮明确不做？",
        "impact": "high",
        "pushUntil": "说清非目标、不会改变的流程、不会接入的系统和不会承诺的能力。",
        "redFlags": ["看情况", "先不确定", "都可以", "后面再说"],
        "goodEnoughCriteria": "能列出明确不做项，防止范围默认放大。",
        "followUpPrompt": "请明确排除项：本轮哪些能力、数据源或流程一定不做？",
    },
    {
        "id": "data-source",
        "label": "数据来源",
        "question": "首版涉及的关键指标或数据从哪里来，哪些必须真实接入，哪些可以先显示暂无或后续补齐？",
        "impact": "high",
        "pushUntil": "说清每类关键数据的事实源、缺失处理和是否真实接入。",
        "redFlags": ["数据准确", "系统里有", "支持查看", "先展示"],
        "goodEnoughCriteria": "能把关键数据映射到已有来源、外部来源或后续范围。",
        "followUpPrompt": "请逐类说明关键数据来源：哪些来自现有系统，哪些需要外部接入，缺失时怎么展示？",
    },
    {
        "id": "freshness-accuracy",
        "label": "时效和准确性",
        "question": "数据需要实时、准实时、离线统计还是手工刷新？",
        "impact": "medium",
        "pushUntil": "说清刷新频率、准确性口径、延迟容忍度和对账标准。",
        "redFlags": ["实时最好", "越准越好", "数据准确", "看情况"],
        "goodEnoughCriteria": "能写出可验证的刷新和准确性口径。",
        "followUpPrompt": "请给出可验收口径：刷新频率是多少，允许多大延迟，和哪个事实源对账？",
    },
    {
        "id": "acceptance-criteria",
        "label": "验收标准",
        "question": "做到什么程度算满足需求？",
        "impact": "high",
        "pushUntil": "说清可观察结果、通过条件、异常空态和用户确认方式。",
        "redFlags": ["能看到", "可以用", "满足需求", "体验好"],
        "goodEnoughCriteria": "能转成 PRD 验收标准和测试验证场景。",
        "followUpPrompt": "请补充交付标准：用户看到什么结果算通过，空态、异常和权限不满足时怎么处理？",
    },
    {
        "id": "product-fit",
        "label": "产品契合",
        "question": "需求是否符合产品定位和当前能力方向？",
        "impact": "medium",
        "pushUntil": "说清它归属的产品能力、服务对象和与现有特性的关系。",
        "redFlags": ["顺便加一下", "以后可能有用", "领导想看"],
        "goodEnoughCriteria": "能关联到产品能力或明确为新能力候选。",
        "followUpPrompt": "请说明它属于哪个产品能力，还是一个需要单独接纳的新能力？",
    },
    {
        "id": "existing-coverage",
        "label": "已有满足度",
        "question": "已有特性、架构、实现能满足多少？",
        "impact": "high",
        "pushUntil": "说清已有能力能覆盖什么，缺口是什么。",
        "redFlags": ["应该有", "可能支持", "差不多"],
        "goodEnoughCriteria": "能区分已有覆盖、明确缺口和未知项。",
        "followUpPrompt": "请对照已有功能说明：哪些已经满足，哪些是本次新增缺口？",
    },
    {
        "id": "permission-entry",
        "label": "权限和入口影响",
        "question": "谁能看，是否改变默认首页或核心路径？",
        "impact": "medium",
        "pushUntil": "说清可见角色、入口位置、默认页影响和权限沿用或新增规则。",
        "redFlags": ["管理者都能看", "后台能看", "先放首页", "权限沿用"],
        "goodEnoughCriteria": "能写出入口和权限口径。",
        "followUpPrompt": "请明确权限和入口：哪些角色可见，入口在哪里，是否改变默认首页？",
    },
    {
        "id": "external-dependency",
        "label": "外部依赖",
        "question": "是否涉及外部系统、第三方服务、监控栈或跨系统联调？",
        "impact": "high",
        "pushUntil": "说清外部依赖是否纳入首版、联调责任和失败降级。",
        "redFlags": ["可能要接", "后续看看", "先预留", "数据准确"],
        "goodEnoughCriteria": "能判断首版是否需要外部联调，以及不接入时的范围表述。",
        "followUpPrompt": "请确认外部依赖：首版是否真实接入，失败或缺失时怎么降级？",
    },
    {
        "id": "premise-challenge",
        "label": "前提挑战",
        "question": "当前分析成立依赖哪些前提，哪些事实会推翻或降级本需求？",
        "impact": "high",
        "pushUntil": "说清 2-3 条需求成立前提、反证条件和需要 discovery/spike 的不确定项。",
        "redFlags": ["应该可以", "先按这个做", "以后再验证", "问题不大"],
        "goodEnoughCriteria": "能判断继续完整需求分析、最小接纳、替代流程或暂缓 discovery。",
        "followUpPrompt": "请挑战当前前提：哪些事实如果不成立，本需求就应该缩小范围、改走替代流程或暂缓 discovery？",
    },
]

RISK_DETAIL_DEFAULTS = {
    "riskDimensions": ["business-scope", "review-risk"],
    "designInputNeeded": "后续需求设计需要明确该维度的产品边界和首版取舍。",
    "testInputNeeded": "后续测试方案需要明确该维度的可观察结果和失败判断。",
    "minimumFactSlots": ["边界事实", "设计输入", "测试输入"],
    "challengePrompt": "如果回答仍是泛泛目标，请追问可验证事实和最小首版切口。",
    "disconfirmingEvidence": "如果该事实无法确认或与仓库证据冲突，需要回退继续澄清。",
    "alternativePathPrompt": "请比较最小接纳、替代流程、完整范围和暂缓 discovery 的差异。",
    "stopDepthGuidance": "低风险说清最小可验收事实即可；中风险补齐边界和验收；高风险必须补齐数据、权限、依赖、降级和评审前提。",
}

RISK_DETAIL_BY_DIMENSION = {
    "problem": {
        "riskDimensions": ["business-scope", "review-risk"],
        "designInputNeeded": "需求设计需要知道真实痛点、受影响对象和不做的后果。",
        "testInputNeeded": "测试方案需要知道用户最终要确认的问题是否被解决。",
        "minimumFactSlots": ["具体问题", "受影响对象", "不做后果"],
        "challengePrompt": "如果回答只是“提升效率”或“方便管理”，请追问具体痛点和可观察影响。",
        "disconfirmingEvidence": "如果没有明确痛点或用户影响，本需求可能只是展示偏好而非可接纳需求。",
    },
    "users-scenarios": {
        "riskDimensions": ["business-scope", "review-risk"],
        "designInputNeeded": "需求设计需要具体角色、触发时机和看完后的决策动作。",
        "testInputNeeded": "测试方案需要按具体角色和触发场景设计验收路径。",
        "minimumFactSlots": ["具体角色", "触发时机", "决策动作"],
        "challengePrompt": "如果回答只说“管理者”或“用户”，请引用原话追问具体角色、触发时机和决策动作。",
        "disconfirmingEvidence": "如果没有真实触发场景或决策动作，首页或报表类需求可能缺少接纳价值。",
    },
    "status-quo": {
        "riskDimensions": ["business-scope", "solution-unknowns"],
        "designInputNeeded": "需求设计需要知道现状替代流程、成本和不可接受原因。",
        "testInputNeeded": "测试方案需要对照现状痛点验证新流程是否减少风险或成本。",
        "minimumFactSlots": ["当前做法", "成本或风险", "不可接受原因"],
        "challengePrompt": "如果回答说“现在没有”或“不清楚”，请追问用户现在如何绕过去以及痛感在哪里。",
        "disconfirmingEvidence": "如果现状替代方案成本很低，本需求可能应降级为更小切口或暂缓。",
        "alternativePathPrompt": "可追问继续手工流程、最小信息聚合或暂缓 discovery 的差异。",
    },
    "first-scope": {
        "riskDimensions": ["business-scope", "solution-unknowns", "review-risk"],
        "designInputNeeded": "需求设计需要首版 must-have、later 和明确不做项。",
        "testInputNeeded": "测试方案需要知道首版必须覆盖哪些路径，哪些不测或后续再测。",
        "minimumFactSlots": ["必须项", "后置项", "明确不做"],
        "challengePrompt": "如果回答说“都要”或“首版简单做”，请要求压到最小可验收切口。",
        "disconfirmingEvidence": "如果首版范围无法收窄，需求可能需要拆分或先做 discovery。",
        "alternativePathPrompt": "请比较最小接纳、完整范围和暂缓 discovery 三种路径。",
    },
    "boundaries": {
        "riskDimensions": ["business-scope", "review-risk"],
        "designInputNeeded": "需求设计需要明确非目标和不会改变的流程。",
        "testInputNeeded": "测试方案需要知道哪些能力不属于本次验证范围。",
        "minimumFactSlots": ["不做能力", "不改流程", "不接入对象"],
        "challengePrompt": "如果回答是“看情况”或“后面再说”，请要求列出本轮明确排除项。",
        "disconfirmingEvidence": "如果没有排除项，范围会默认放大并影响评审可信度。",
    },
    "data-source": {
        "riskDimensions": ["data-impact", "dependency-surface"],
        "designInputNeeded": "需求设计需要每类数据项、事实源和缺失处理。",
        "testInputNeeded": "测试方案需要按数据源、空态、取数失败和缺失项设计用例。",
        "minimumFactSlots": ["数据项", "事实源", "缺失处理"],
        "challengePrompt": "如果回答只说“现有数据”或“数据准确”，请逐项追问数据项、事实源和缺失处理。",
        "disconfirmingEvidence": "如果关键数据没有事实源，需求应收窄、替代展示或暂缓真实接入。",
        "alternativePathPrompt": "可选择分钟级快照、现有日志统计、完整真实接入或暂缓真实计费接入。",
    },
    "freshness-accuracy": {
        "riskDimensions": ["data-impact", "permission-stability"],
        "designInputNeeded": "需求设计需要刷新频率、延迟容忍和对账事实源。",
        "testInputNeeded": "测试方案需要验证刷新、延迟、对账和异常展示。",
        "minimumFactSlots": ["刷新频率", "延迟容忍", "对账事实源"],
        "challengePrompt": "如果回答是“实时最好”或“越准越好”，请要求给出可验收时效。",
        "disconfirmingEvidence": "如果不能定义对账事实源，准确性承诺不能进入首版。",
    },
    "acceptance-criteria": {
        "riskDimensions": ["review-risk", "permission-stability"],
        "designInputNeeded": "需求设计需要可观察结果、通过条件和异常空态。",
        "testInputNeeded": "测试方案需要把验收标准转成正常、空态、异常和权限用例。",
        "minimumFactSlots": ["可观察结果", "通过条件", "异常空态"],
        "challengePrompt": "如果回答只说“能看到”或“可以用”，请追问看到什么、怎样算通过、异常怎么处理。",
        "disconfirmingEvidence": "如果无法定义通过条件，需求不能进入接纳建议。",
    },
    "product-fit": {
        "riskDimensions": ["business-scope", "review-risk"],
        "designInputNeeded": "需求设计需要能力归属或新能力候选边界。",
        "testInputNeeded": "测试方案需要知道应按哪个产品能力验证。",
        "minimumFactSlots": ["产品能力", "服务对象", "现有特性关系"],
    },
    "existing-coverage": {
        "riskDimensions": ["solution-unknowns", "review-risk"],
        "designInputNeeded": "需求设计需要已有覆盖、明确缺口和未知项。",
        "testInputNeeded": "测试方案需要区分回归已有能力和新增验证范围。",
        "minimumFactSlots": ["已有覆盖", "明确缺口", "未知项"],
    },
    "permission-entry": {
        "riskDimensions": ["permission-stability", "review-risk"],
        "designInputNeeded": "需求设计需要可见角色、入口位置和默认路径影响。",
        "testInputNeeded": "测试方案需要验证授权、无权限、入口可见和默认路径。",
        "minimumFactSlots": ["可见角色", "入口位置", "默认路径影响"],
        "challengePrompt": "如果回答只说“管理员可见”或“权限沿用”，请追问具体角色、入口和是否改变默认首页。",
        "disconfirmingEvidence": "如果会改变默认首页或扩大可见范围，必须进入更高评审强度。",
    },
    "external-dependency": {
        "riskDimensions": ["dependency-surface", "solution-unknowns", "review-risk"],
        "designInputNeeded": "需求设计需要依赖对象、首版是否接入和失败降级。",
        "testInputNeeded": "测试方案需要验证联调成功、依赖失败、缺失和降级路径。",
        "minimumFactSlots": ["依赖对象", "首版是否接入", "失败降级"],
        "challengePrompt": "如果回答是“可能要接”或“先预留”，请确认首版是否真实接入以及失败怎么降级。",
        "disconfirmingEvidence": "如果外部依赖不可用或没有联调责任人，需求应改为替代流程或暂缓 discovery/spike。",
        "alternativePathPrompt": "请比较首版不接、只读接入、完整联调和暂缓 discovery/spike。",
    },
    "premise-challenge": {
        "riskDimensions": ["review-risk", "solution-unknowns", "dependency-surface"],
        "designInputNeeded": "需求设计需要 2-3 条成立前提、反证条件和降级路径。",
        "testInputNeeded": "测试方案需要知道哪些前提必须验证，哪些失败时走降级或暂缓。",
        "minimumFactSlots": ["成立前提", "反证条件", "降级路径"],
        "challengePrompt": "请列出当前分析成立的前提；如果前提缺证据，改走最小接纳、替代流程或 discovery/spike。",
        "disconfirmingEvidence": "跨系统事实源、权限或联调责任任一不成立，都可能推翻完整范围。",
        "alternativePathPrompt": "可选择最小接纳、替代流程、完整范围或暂缓 discovery/spike。",
    },
}


def stdout_blocked_payload(code: str, message: str, evidence: list[str]) -> int:
    payload = {
        "schemaVersion": "nucleus.blocked.v1",
        "status": "FAILED_BLOCKED",
        "errorPolicy": "ALERT_AND_BLOCK",
        "blockers": [
            make_blocker(
                code=code,
                message=message,
                impact="无法确认需求分析上下文，runtime 不写入正式需求事实源。",
                evidence=evidence,
                recovery="修复 repo root、context 或输入产物后重新运行 requirement-analysis。",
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


def load_context_without_schema(path: Path) -> dict[str, Any]:
    data = schemas.load_json(path)
    if not isinstance(data, dict) or not data.get("workflowRunId"):
        raise RunnerError("SCHEMA_VALIDATION_FAILED", "context 缺少 workflowRunId，无法写入阻塞结果")
    return data


def write_dependency_blocked_result(repo_root: Path, context: dict[str, Any], context_rel: str) -> None:
    workflow_run_id = str(context["workflowRunId"])
    mapped = blocker(
        "RUNTIME_DEPENDENCY_MISSING",
        "缺少 Python 依赖 jsonschema，需求分析 runtime 已阻塞，未生成候选分析包。",
        ["jsonschema"],
    )
    now = result.now_iso()
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    workspace = context.get("workspace") if isinstance(context.get("workspace"), dict) else {}
    package = {
        "schemaVersion": "nucleus.result.v1",
        "workflowRunId": workflow_run_id,
        "contextPath": context_rel,
        "status": "FAILED_BLOCKED",
        "errorPolicy": "ALERT_AND_BLOCK",
        "startedAt": now,
        "finishedAt": now,
        "workflow": {
            "workflowId": workflow.get("workflowId", ""),
            "workflowStep": "dependency-preflight",
            "pmsState": workflow.get("pmsState"),
        },
        "workspace": {
            "projectRoot": workspace.get("projectRoot", ""),
            "worktreeRoot": workspace.get("worktreeRoot"),
            "branch": workspace.get("branch"),
            "baseBranch": workspace.get("baseBranch"),
        },
        "sessionBinding": {
            "provider": context.get("provider", "unknown"),
            "nativeSessionId": None,
            "nativeVersion": None,
            "transcriptPath": None,
            "transcriptSha256": None,
            "eventFormatVersion": None,
            "workflowStep": "dependency-preflight",
            "isCompleted": True,
        },
        "changedFiles": [
            {
                "path": paths.relative_run_path(workflow_run_id, "result.json"),
                "kind": "run-artifact",
                "operation": "create",
                "requiresReview": False,
            }
        ],
        "featureChanges": [],
        "requirementArtifactsRead": [],
        "requirementArtifactsWritten": [],
        "defectArtifacts": [],
        "testReports": [],
        "qualityGates": [],
        "humanApprovalFacts": [],
        "commits": [],
        "pullRequest": None,
        "humanReview": {
            "required": True,
            "reviewType": "requirement-analysis-dependency-preflight",
            "reviewerRoles": ["developer"],
            "reason": "runtime 依赖缺失，需要先修复运行环境。",
        },
        "blockers": [mapped],
        "runState": {
            "currentStep": "dependency-preflight",
            "artifactStatus": {"result-package": "written"},
            "blockedHistory": result.make_blocked_history("dependency-preflight", mapped["code"], now),
            "resumePolicy": "install-jsonschema-and-rerun",
            "resultPath": paths.relative_run_path(workflow_run_id, "result.json"),
            "previousRunRefs": [],
        },
        "summaryForPms": "需求分析 runtime 缺少 jsonschema，未生成候选产物。",
        "nextActions": ["安装 jsonschema 或使用打包内置依赖后重新运行需求分析。"],
    }
    schemas.write_json(paths.resolve_result_path(repo_root, workflow_run_id), package)


def dependency_preflight_exit(repo_root: Path, context_rel: str, context_path: Path, original_context_arg: str) -> int | None:
    if schemas.validation_available():
        return None
    try:
        data = load_context_without_schema(context_path)
        write_dependency_blocked_result(repo_root, data, context_rel)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [original_context_arg])
    return 1


def canonical_relative_path(path_value: str) -> PurePosixPath:
    relative = PurePosixPath(path_value)
    if relative.is_absolute() or ".." in relative.parts:
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径必须是安全相对路径: {path_value}")
    canonical = PurePosixPath(*relative.parts)
    text = canonical.as_posix()
    if any(text == prefix.rstrip("/") or text.startswith(prefix) for prefix in LEGACY_PREFIXES):
        raise RunnerError("LEGACY_PATH_RISK", f"路径命中 legacy risk path: {text}")
    return canonical


def resolve_safe_relative(repo_root: Path, path_value: str) -> Path:
    relative = canonical_relative_path(path_value)
    resolved = repo_root.joinpath(*relative.parts).resolve()
    if not resolved.is_relative_to(repo_root.resolve()):
        raise RunnerError("COMMAND_POLICY_VIOLATION", f"路径解析后越界 repo root: {path_value}")
    return repo_root.joinpath(*relative.parts)


def run_report_path(repo_root: Path, workflow_run_id: str, filename: str) -> tuple[str, Path]:
    return paths.resolve_report_path(
        repo_root,
        workflow_run_id,
        paths.relative_run_path(workflow_run_id, f"requirement-analysis/{filename}"),
    )


def root_run_path(repo_root: Path, workflow_run_id: str, filename: str) -> tuple[str, Path]:
    return paths.resolve_report_path(repo_root, workflow_run_id, paths.relative_run_path(workflow_run_id, filename))


def run_artifact_paths(workflow_run_id: str, filenames: tuple[str, ...] | list[str]) -> list[str]:
    return [paths.relative_run_path(workflow_run_id, f"requirement-analysis/{filename}") for filename in filenames]


def root_artifact_paths(workflow_run_id: str, filenames: tuple[str, ...] | list[str]) -> list[str]:
    return [paths.relative_run_path(workflow_run_id, filename) for filename in filenames]


def remove_post_clarification_outputs(repo_root: Path, workflow_run_id: str) -> None:
    for filename in POST_CLARIFICATION_OUTPUT_FILENAMES:
        _, path = run_report_path(repo_root, workflow_run_id, filename)
        if path.is_file():
            path.unlink()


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
    return "-".join(tokens[:6]) or "local-requirement-analysis"


def normalized_mode(context: dict[str, Any]) -> str:
    mode = str(context.get("mode", "standalone-assistant"))
    return "standalone-assistant" if mode == "local-manual" else mode


def requirement_slug(context: dict[str, Any], title: str) -> str:
    requirement = context.get("requirement") if isinstance(context.get("requirement"), dict) else {}
    directory = requirement.get("dir")
    if isinstance(directory, str) and directory.strip():
        clean = directory.strip("/").split("/")[-1]
        if clean:
            return clean
    req_id = requirement.get("requirementId")
    if isinstance(req_id, str) and req_id.strip():
        return req_id.strip()
    return slug(title)


def requirement_dir(context: dict[str, Any], title: str) -> str:
    requirement = context.get("requirement") if isinstance(context.get("requirement"), dict) else {}
    directory = requirement.get("dir")
    if isinstance(directory, str) and directory.startswith("docs/requirement/"):
        return directory.rstrip("/") + "/"
    return f"docs/requirement/{requirement_slug(context, title)}/"


def requirement_artifacts(context: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in context.get("inputArtifacts", []):
        if not isinstance(item, dict):
            continue
        path = item.get("path")
        kind = str(item.get("kind", ""))
        if isinstance(path, str) and (path.startswith("docs/requirement/") or kind.startswith("requirement-")):
            items.append(item)
    return items


def standalone_statement(context: dict[str, Any]) -> str | None:
    standalone = context.get("standalone") if isinstance(context.get("standalone"), dict) else {}
    value = standalone.get("problemStatement") or context.get("problemStatement")
    return value if isinstance(value, str) and value.strip() else None


def blocker(code: str, message: str, evidence: list[str]) -> dict[str, Any]:
    return make_blocker(
        code=code,
        message=message,
        impact="需求分析缺少可信输入、越过写入边界，或不能形成可审查的接纳判断。",
        evidence=evidence,
        recovery="补齐需求输入、授权事实或修复路径后重新运行 requirement-analysis。",
        owner_role="developer",
    )


def read_requirement_input(repo_root: Path, context: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any], list[dict[str, Any]]]:
    workflow_run_id = str(context["workflowRunId"])
    mode = normalized_mode(context)
    evidence: dict[str, Any] = {
        "workflowRunId": workflow_run_id,
        "mode": mode,
        "status": "blocked",
        "artifacts": [],
        "standaloneProblemStatement": False,
    }
    blockers: list[dict[str, Any]] = []
    artifacts = requirement_artifacts(context)

    if artifacts:
        item = artifacts[0]
        path_value = item.get("path")
        read_policy = item.get("readPolicy")
        if not isinstance(path_value, str) or not path_value.startswith("docs/requirement/"):
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "需求输入必须位于 docs/requirement/**", [str(path_value)]))
            return None, evidence, blockers
        if read_policy != "read-only":
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "需求输入 readPolicy 必须是 read-only", [path_value]))
            return None, evidence, blockers
        path = resolve_safe_relative(repo_root, path_value)
        if not path.is_file():
            blockers.append(blocker("RELATED_ASSET_MISSING", "声明的需求输入不存在", [path_value]))
            return None, evidence, blockers
        text = path.read_text(encoding="utf-8", errors="replace")
        input_item = {
            "kind": str(item.get("kind", "requirement-artifact")),
            "source": path_value,
            "readPolicy": "read-only",
            **hash_file(path),
        }
        evidence["artifacts"].append(input_item)
        evidence["status"] = "passed"
        return {"input": input_item, "text": text}, evidence, blockers

    statement = standalone_statement(context)
    if mode == "standalone-assistant" and statement:
        input_item = {
            "kind": "standalone-problem-statement",
            "source": "context.standalone.problemStatement",
            "readPolicy": "read-only",
            "sha256": hash_text(statement),
            "bytes": len(statement.encode("utf-8")),
        }
        evidence["standaloneProblemStatement"] = True
        evidence["status"] = "passed"
        return {"input": input_item, "text": statement}, evidence, blockers

    blockers.append(
        blocker(
            "RELATED_ASSET_MISSING",
            "缺少需求输入，且 standalone problem statement 不存在",
            ["inputArtifacts", "standalone.problemStatement"],
        )
    )
    return None, evidence, blockers


def scan_paths(repo_root: Path, pattern_root: str, filename: str | None = None, limit: int = 30) -> list[str]:
    root = repo_root / pattern_root
    if not root.is_dir():
        return []
    paths_found: list[str] = []
    iterator = root.rglob(filename) if filename else root.rglob("*")
    for path in sorted(iterator):
        if len(paths_found) >= limit:
            break
        if not path.is_file():
            continue
        relative = relative_to_repo(repo_root, path)
        if any(relative.startswith(prefix) for prefix in LEGACY_PREFIXES):
            continue
        paths_found.append(relative)
    return paths_found


def build_context_evidence(repo_root: Path, workflow_run_id: str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    feature_paths = scan_paths(repo_root, "docs/features", "feature.md")
    architecture_paths = scan_paths(repo_root, "docs/architecture", None)
    implementation_candidates = [
        path for path in scan_paths(repo_root, ".", None, limit=80)
        if path.split("/", 1)[0] in {"src", "app", "packages", "services", "lib"} and path.endswith((".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".go"))
    ][:30]
    product_context = {
        "workflowRunId": workflow_run_id,
        "status": "passed",
        "productDocs": scan_paths(repo_root, "docs", None, limit=20),
    }
    feature_coverage = {
        "workflowRunId": workflow_run_id,
        "status": "passed",
        "scannedPaths": feature_paths,
        "candidateCount": len(feature_paths),
    }
    architecture_context = {
        "workflowRunId": workflow_run_id,
        "status": "passed",
        "scannedPaths": architecture_paths,
        "candidateCount": len(architecture_paths),
    }
    implementation_scan = {
        "workflowRunId": workflow_run_id,
        "status": "passed",
        "scannedPaths": implementation_candidates,
        "candidateCount": len(implementation_candidates),
    }
    return product_context, feature_coverage, architecture_context, implementation_scan


def build_requirement_evaluation(
    *,
    audit: dict[str, Any],
    feature_coverage: dict[str, Any],
    architecture_context: dict[str, Any],
    implementation_scan: dict[str, Any],
) -> dict[str, Any]:
    dimensions = {
        str(item.get("id")): item
        for item in audit.get("dimensions", [])
        if isinstance(item, dict) and item.get("id")
    }
    has_features = bool(feature_coverage.get("candidateCount"))
    has_architecture = bool(architecture_context.get("candidateCount"))
    has_impl = bool(implementation_scan.get("candidateCount"))
    data_resolved = dimensions.get("data-source", {}).get("status") != "pending"
    external_basis = str(dimensions.get("external-dependency", {}).get("basis") or "")
    external_excluded = any(marker in external_basis for marker in ("不接入", "不涉及", "不做外部", "不强制接入"))
    external_unknown = dimensions.get("external-dependency", {}).get("status") == "pending"
    product_fit = "partial-fit" if has_features else "unknown"
    coverage_level = "medium" if has_features or has_impl else "unknown"
    existing_coverage = [
        f"已扫描 {feature_coverage.get('candidateCount', 0)} 个特性文档。",
        f"已扫描 {architecture_context.get('candidateCount', 0)} 个架构文档。",
        f"已扫描 {implementation_scan.get('candidateCount', 0)} 个实现线索。",
    ]
    gaps = [
        "gap: 需要确认已有特性和实现是否真的满足该需求的核心场景。",
        "gap: 需要把澄清后的首版范围转成可评审的产品表达和验收口径。",
    ]
    if not has_architecture:
        gaps.append("gap: 未发现架构文档，轻量技术路径和技术设计成本需要保留缓冲。")
    if not has_impl:
        gaps.append("gap: 未发现实现线索，后端支撑和联调成本需要保留缓冲。")
    if not data_resolved:
        gaps.append("gap: 关键数据来源未闭合，影响后端支撑、验证和技术穿刺成本。")
    if external_unknown:
        gaps.append("gap: 外部依赖边界未闭合，可能放大跨系统联调成本。")

    fulfillment_path = [
        "基于已澄清需求事实，补齐 PRD 中的需求标题、背景、用户、场景、边界和验收口径。",
        "对照已有特性、架构和实现线索，确认哪些能力可复用、哪些能力需要补齐。",
        "围绕数据来源补齐展示、聚合、权限入口和验证活动，形成可接纳成本判断。",
    ]
    if external_excluded:
        fulfillment_path.append("首版按已澄清边界排除外部系统或第三方监控栈，只保留后续扩展风险说明。")
    else:
        fulfillment_path.append("外部依赖未明确排除时，先把跨系统数据和联调风险纳入评估成本。")

    lightweight_path = [
        (
            f"轻量实现口径: 优先复用已有特性 {feature_coverage.get('candidateCount', 0)} 个、"
            f"架构线索 {architecture_context.get('candidateCount', 0)} 个、实现线索 {implementation_scan.get('candidateCount', 0)} 个。"
        ),
        "轻量实现口径: 按已澄清数据来源做只读展示、聚合或投影，不在需求分析阶段定义接口、表结构或权限码。",
    ]
    if external_excluded:
        lightweight_path.append("轻量实现口径: 首版不接入外部系统或第三方监控栈，外部联调只保留悲观缓冲。")
    else:
        lightweight_path.append("轻量实现口径: 外部依赖未排除时，需要把数据对接、联调和验证作为成本风险。")

    confidence_level = "medium" if has_features or has_impl else "low"
    confidence_reason = (
        "基于已澄清需求范围、数据来源、验收标准、已有特性/架构/实现线索和外部依赖边界形成候选评估。"
        if confidence_level == "medium"
        else "产品和实现证据不足，只能形成低可信候选评估。"
    )
    evaluation: dict[str, Any] = {
        "satisfaction": {
            "productFit": product_fit,
            "coverageLevel": coverage_level,
            "existingCoverage": existing_coverage,
            "gaps": gaps,
        },
        "gaps": gaps,
        "fulfillmentPath": fulfillment_path,
        "lightweightTechnicalPath": lightweight_path,
        "risks": [
            "外部系统接入会显著放大联调成本。" if not external_excluded else "外部依赖已按首版排除，后续若重新纳入需重估。",
            "现有实现满足度需要先按 `requirement-analysis-review.subagentPreReview` 预审，材料可提交人工审查后再请求人工 review 确认。",
        ],
        "confidence": {
            "level": confidence_level,
            "reason": confidence_reason,
        },
    }
    evaluation["workload"] = build_workload(evaluation=evaluation)
    return evaluation


def build_workload(*, evaluation: dict[str, Any]) -> dict[str, Any]:
    gaps = [str(item) for item in evaluation.get("gaps", []) if str(item).strip()]
    fulfillment_path = [str(item) for item in evaluation.get("fulfillmentPath", []) if str(item).strip()]
    lightweight_path = [str(item) for item in evaluation.get("lightweightTechnicalPath", []) if str(item).strip()]
    confidence = evaluation.get("confidence") if isinstance(evaluation.get("confidence"), dict) else {}
    joined = "\n".join([*gaps, *fulfillment_path, *lightweight_path])
    gap_basis = gaps[0] if gaps else "gap: 未发现显著缺口。"
    path_basis = fulfillment_path[0] if fulfillment_path else "满足路径: 已按澄清范围形成满足动作。"
    technical_basis = lightweight_path[0] if lightweight_path else "轻量实现口径: 仅用于估算。"
    data_unresolved = "数据来源未闭合" in joined
    external_excluded = any(marker in joined for marker in ("首版不接入外部", "排除外部系统", "第三方监控栈"))
    external_unknown = "外部依赖未明确排除" in joined or "外部依赖未闭合" in joined
    missing_architecture = "未发现架构文档" in joined or "架构线索 0" in joined
    missing_impl = "未发现实现线索" in joined or "实现线索 0" in joined
    implementation_basis = (
        f"引用 {gap_basis}；引用满足路径：{path_basis}；引用轻量实现口径：{technical_basis}"
    )
    weights = {
        "需求继续澄清": (0.5, 1, 2, "medium", "medium"),
        "技术穿刺": (1, 2, 4, "medium", "high"),
        "产品设计": (1, 1.5, 2, "medium", "medium"),
        "技术设计": (0.5, 1, 2, "medium", "medium"),
        "前端编码调测": (1, 2, 3, "medium", "medium"),
        "后端编码调测": (1, 2, 4, "medium", "high"),
        "数据迁移": (0, 0, 1, "low", "low"),
        "外部系统联调": (0, 1, 3, "unknown", "high"),
        "权限配置与部署": (0.5, 1, 1, "low", "low"),
        "开发自测": (1, 1.5, 2, "medium", "medium"),
        "验证测试": (1, 1.5, 2, "medium", "medium"),
        "回归测试": (0.5, 1, 1, "low", "medium"),
        "发布与观察": (0.5, 0.5, 1, "low", "low"),
    }
    if not missing_impl and not missing_architecture and not data_unresolved:
        weights["技术穿刺"] = (0.5, 1, 2, "medium", "medium")
    if data_unresolved:
        weights["技术穿刺"] = (1, 2, 4, "medium", "high")
    if external_excluded:
        weights["外部系统联调"] = (0, 0, 0.5, "low", "low")
    elif external_unknown:
        weights["外部系统联调"] = (0.5, 1.5, 4, "unknown", "high")
    if missing_architecture:
        weights["技术设计"] = (1, 1.5, 2.5, "medium", "medium")
    if missing_impl:
        weights["后端编码调测"] = (1.5, 2.5, 4.5, "medium", "high")

    basis_by_name = {
        "需求继续澄清": "基于已闭合澄清结论保留少量评审修订，不把成本项再交给用户确认。",
        "技术穿刺": (
            "基于数据来源、已有架构和实现线索判断是否需要验证关键数据与扩展点。"
            if not external_excluded
            else "基于外部依赖已降级或排除，仅保留轻量数据与扩展点核验。"
        ),
        "产品设计": "基于 PRD 的用户、场景、边界和验收标准，需要形成可评审的信息结构和交互表达。",
        "技术设计": "基于满足度 gap、架构线索和轻量实现口径估算，不进入正式需求设计。",
        "前端编码调测": "基于首版范围、入口影响和验收标准，需要完成界面展示与前端联调。",
        "后端编码调测": "基于数据来源、权限入口和实现线索，需要补齐聚合查询或后端支撑能力。",
        "数据迁移": "基于需求分析阶段的数据来源判断；未发现必须迁移的数据结构时仅保留悲观缓冲。",
        "外部系统联调": (
            "基于澄清结论已排除外部监控栈或第三方系统，首版不安排重联调。"
            if external_excluded
            else "基于外部依赖边界估算；若接入第三方或跨系统数据，联调成本会上升。"
        ),
        "权限配置与部署": "基于权限和入口影响，需要确认可见角色、默认首页或后台入口配置。",
        "开发自测": "基于前后端改动范围，需要覆盖主要展示、聚合和异常空态。",
        "验证测试": "基于验收标准、数据准确性和首版边界，需要人工或自动化验证。",
        "回归测试": "基于入口、权限和已有能力影响，需要回归后台核心路径。",
        "发布与观察": "基于上线后需要观察数据展示、权限入口和统计准确性。",
    }
    items: list[dict[str, Any]] = []
    for name in WORKLOAD_ITEM_NAMES:
        optimistic, likely, pessimistic, complexity, risk = weights[name]
        items.append(
            {
                "name": name,
                "needed": name not in {"数据迁移"} or pessimistic > 0,
                "optimistic": optimistic,
                "likely": likely,
                "pessimistic": pessimistic,
                "complexity": complexity,
                "risk": risk,
                "basis": f"{basis_by_name[name]} {implementation_basis}。",
            }
        )
    spike_needed = bool(weights["技术穿刺"][1] > 0)
    return {
        "unit": "person-day",
        "optimistic": sum(item["optimistic"] for item in items),
        "likely": sum(item["likely"] for item in items),
        "pessimistic": sum(item["pessimistic"] for item in items),
        "confidence": "medium",
        "confidenceReason": (
            f"{confidence.get('reason') or '基于满足度 gap、满足路径和轻量实现口径形成候选估算。'}"
            "subagentPreReview 只判断材料可提交人工审查与否；后续人工 review 只校准判断，不替代需求分析阶段的成本推导。"
        ),
        "technicalSpike": {
            "needed": spike_needed,
            "reason": "基于满足度 gap、数据来源和实现线索判断，需要在接纳后核验关键数据、扩展点或外部依赖边界。",
        },
        "items": items,
        "risks": [str(item) for item in evaluation.get("risks", [])],
    }


def build_acceptance_recommendation(
    *,
    evaluation: dict[str, Any],
    missing: list[str],
) -> dict[str, Any]:
    if missing:
        return {
            "recommendation": "needs-more-clarification",
            "rationale": "仍有影响接纳判断和工作量可信度的关键输入未闭合，不能给出接纳建议。",
            "preconditions": [f"补充澄清：{item}" for item in missing],
            "decisionRisks": ["在关键输入未闭合前给出接纳建议，会低估真实成本或误判产品边界。"],
        }

    confidence = evaluation.get("confidence") if isinstance(evaluation.get("confidence"), dict) else {}
    confidence_level = str(confidence.get("level") or "low")
    risks = [str(item) for item in evaluation.get("risks", []) if str(item).strip()]
    if confidence_level == "low":
        return {
            "recommendation": "defer",
            "rationale": "需求澄清已闭合，但产品、架构或实现证据不足，当前只能形成低可信接纳成本判断。",
            "preconditions": ["补充产品特性、架构或实现证据后重新评估。"],
            "decisionRisks": risks or ["证据不足会导致工作量和满足度判断偏差。"],
        }

    return {
        "recommendation": "conditional-accept",
        "rationale": "需求方向与当前产品分析不冲突，澄清信息已闭合，工作量已基于满足度 gap、满足路径和轻量实现口径推导；接纳前仍需先按 `requirement-analysis-review.subagentPreReview` 预审候选 PRD 和需求评估，材料可提交人工审查后再请求人工 review。",
        "preconditions": ["先按 `requirement-analysis-review.subagentPreReview` 预审 PRD 和需求评估草稿；材料可提交人工审查后再请求人工 review。"],
        "decisionRisks": risks or ["subagentPreReview 或人工 review 若发现产品边界或实现证据不成立，需要回退重新评估。"],
    }


def infer_answered_dimension_ids(answer: str) -> set[str]:
    answered: set[str] = set()
    if any(word in answer for word in ("需求本质", "解决", "问题", "痛点", "为什么")):
        answered.add("problem")
    if any(word in answer for word in ("面向", "用户", "角色", "场景", "产品经理", "研发负责人", "系统管理员", "运营管理员", "项目管理员", "组织管理员")):
        answered.add("users-scenarios")
    if any(word in answer for word in ("现状", "当前", "现在", "手工", "表格", "临时", "耗时", "风险", "替代")):
        answered.add("status-quo")
    if any(word in answer for word in ("轻量", "首版", "范围", "新需求", "必须", "后续", "最小")):
        answered.add("first-scope")
    if any(word in answer for word in ("边界", "不沿用", "不做", "不自动", "不生成", "不修改", "排除")):
        answered.add("boundaries")
    if any(word in answer for word in ("数据", "指标", "token", "请求", "会话", "资源", "统计", "已有数据")):
        answered.add("data-source")
    if any(word in answer for word in ("实时", "准实时", "离线", "刷新", "时效", "准确")):
        answered.add("freshness-accuracy")
    if any(word in answer for word in ("验收", "满足", "做到", "成功标准", "采纳")):
        answered.add("acceptance-criteria")
    if any(word in answer for word in ("权限", "首页", "入口", "谁能看", "后台")):
        answered.add("permission-entry")
    if any(word in answer for word in ("外部", "第三方", "监控", "Prometheus", "Grafana", "Sentry", "OpenTelemetry", "不接入", "Jira", "GitLab", "跨系统", "联调")):
        answered.add("external-dependency")
    if any(word in answer for word in ("前提", "推翻", "反证", "降级", "暂缓", "discovery", "spike")):
        answered.add("premise-challenge")
    return answered


def audit_dimension_by_id(dimension_id: str) -> dict[str, Any] | None:
    for dimension in AUDIT_DIMENSIONS:
        if dimension["id"] == dimension_id:
            return dimension
    return None


def risk_details_for_dimension(dimension_id: str) -> dict[str, Any]:
    details = dict(RISK_DETAIL_DEFAULTS)
    details.update(RISK_DETAIL_BY_DIMENSION.get(dimension_id, {}))
    return details


def risk_signal_ids(text: str) -> set[str]:
    normalized = text.lower()
    signals: set[str] = set()
    if any(marker in text for marker in ("后台", "首页", "控制台", "指标", "统计", "看板", "概览")):
        signals.update({"dashboard", "data", "permission"})
    if any(marker in normalized for marker in ("token", "tokens")) or any(marker in text for marker in ("请求次数", "计费", "消耗")):
        signals.update({"data", "token"})
    if any(marker in text for marker in ("实时", "准实时", "分钟", "秒级")):
        signals.update({"data", "freshness"})
    if any(marker in text for marker in ("外部", "第三方", "跨系统", "联调", "监控栈", "Jira", "GitLab", "Prometheus", "Grafana", "Sentry", "OpenTelemetry")):
        signals.add("dependency")
    if any(marker in text for marker in ("第三方", "跨系统", "联调", "监控栈", "Jira", "GitLab", "Prometheus", "Grafana", "Sentry", "OpenTelemetry")):
        signals.add("premise")
    if any(marker in text for marker in ("文案", "按钮", "字段", "改成", "重命名")) and not signals.intersection({"data", "dependency", "freshness"}):
        signals.add("low-risk-copy")
    return signals


def is_low_risk_copy_requirement(text: str) -> bool:
    signals = risk_signal_ids(text)
    return "low-risk-copy" in signals and not signals.intersection({"data", "dependency", "freshness", "dashboard"})


def answer_fact_slot_hits(answer: str, dimension_id: str) -> set[str]:
    text = answer.strip()
    hits: set[str] = set()
    if dimension_id == "problem":
        if any(marker in text for marker in ("问题", "痛点", "误解", "缺少", "不清楚", "异常", "不一致")):
            hits.add("具体问题")
        if any(marker in text for marker in ("面向", "用户", "管理员", "产品经理", "负责人", "团队", "项目")):
            hits.add("受影响对象")
        if any(marker in text for marker in ("导致", "避免", "影响", "风险", "后果", "反复", "误解")):
            hits.add("不做后果")
    elif dimension_id == "users-scenarios":
        if any(marker in text for marker in ("系统管理员", "运营管理员", "运营负责人", "项目管理员", "组织管理员", "产品经理", "研发负责人", "团队负责人", "具备")):
            hits.add("具体角色")
        if any(marker in text for marker in ("每天", "每周", "进入", "打开", "创建", "巡检", "查看", "评审", "使用", "点击", "当")):
            hits.add("触发时机")
        if any(marker in text for marker in ("决定", "判断", "排查", "通知", "处理", "校正", "联系", "采纳", "保存", "确认")):
            hits.add("决策动作")
    elif dimension_id == "status-quo":
        if any(marker in text for marker in ("现状", "当前", "现在", "手工", "表格", "分别打开", "临时", "靠")):
            hits.add("当前做法")
        if any(marker in text for marker in ("耗时", "风险", "成本", "漏掉", "反复", "误解", "容易")):
            hits.add("成本或风险")
        if any(marker in text for marker in ("不可接受", "缺少", "需要", "不确定", "容易", "风险")):
            hits.add("不可接受原因")
    elif dimension_id == "first-scope":
        if any(marker in text for marker in ("首版", "本轮", "必须", "只", "包含", "展示", "改为", "改成")):
            hits.add("必须项")
        if any(marker in text for marker in ("后续", "暂缓", "以后", "再做", "补齐")):
            hits.add("后置项")
        if any(marker in text for marker in ("不做", "不改", "不接入", "不自动", "不生成", "不修改", "不改变")):
            hits.add("明确不做")
    elif dimension_id == "boundaries":
        if any(marker in text for marker in ("不做", "不改", "不自动", "不生成", "不修改", "排除")):
            hits.add("不做能力")
        if any(marker in text for marker in ("不改流程", "流程不变", "行为不变", "不改变")):
            hits.add("不改流程")
        if any(marker in text for marker in ("不接入", "不新增", "不改变外部", "不做双向", "不修改外部")):
            hits.add("不接入对象")
    elif dimension_id == "data-source":
        if any(marker in text for marker in ("排期数据", "项目状态", "仓库状态", "任务状态", "token", "请求次数", "会话", "资源", "团队", "用户", "产品")):
            hits.add("数据项")
        if any(marker in text for marker in ("来自", "来源", "事实源", "当前系统", "现有", "日志", "PMS", "Jira", "GitLab", "数据库")) and "现有数据" not in text:
            hits.add("事实源")
        if any(marker in text for marker in ("缺失", "暂无", "取数失败", "不接入", "后续", "无法取数", "空态")):
            hits.add("缺失处理")
    elif dimension_id == "freshness-accuracy":
        if any(marker in text for marker in ("实时", "准实时", "分钟", "小时", "每天", "手动", "刷新")):
            hits.add("刷新频率")
        if any(marker in text for marker in ("允许", "延迟", "容忍", "即可", "不要求实时")):
            hits.add("延迟容忍")
        if any(marker in text for marker in ("对账", "事实源", "当前状态", "当前排期", "PMS", "日志")):
            hits.add("对账事实源")
    elif dimension_id == "acceptance-criteria":
        if any(marker in text for marker in ("看到", "展示", "打开", "按钮", "文案", "状态差异", "结果")):
            hits.add("可观察结果")
        if any(marker in text for marker in ("算通过", "通过", "判断", "行为不变", "完成", "能判断")):
            hits.add("通过条件")
        if any(marker in text for marker in ("空态", "异常", "失败", "无权限", "取数失败", "暂无")):
            hits.add("异常空态")
    elif dimension_id == "product-fit":
        if any(marker in text for marker in ("产品能力", "能力", "特性", "后台", "版本", "团队")):
            hits.add("产品能力")
        if any(marker in text for marker in ("面向", "用户", "管理员", "产品经理", "负责人")):
            hits.add("服务对象")
        if any(marker in text for marker in ("已有", "新增", "现有", "当前")):
            hits.add("现有特性关系")
    elif dimension_id == "existing-coverage":
        if any(marker in text for marker in ("已有", "现有", "当前系统", "当前能力")):
            hits.add("已有覆盖")
        if any(marker in text for marker in ("缺口", "新增", "需要", "不满足")):
            hits.add("明确缺口")
        if any(marker in text for marker in ("未知", "不确定", "待确认", "可能")):
            hits.add("未知项")
    elif dimension_id == "permission-entry":
        if any(marker in text for marker in ("管理员", "产品经理", "负责人", "角色", "可见", "权限")):
            hits.add("可见角色")
        if any(marker in text for marker in ("入口", "首页", "后台", "弹窗", "版本", "页面")):
            hits.add("入口位置")
        if any(marker in text for marker in ("默认", "沿用", "不改变", "不新增", "不改", "原")):
            hits.add("默认路径影响")
    elif dimension_id == "external-dependency":
        if any(marker in text for marker in ("外部", "第三方", "Jira", "GitLab", "Prometheus", "Grafana", "Sentry", "OpenTelemetry", "工时系统")):
            hits.add("依赖对象")
        if any(marker in text for marker in ("首版", "本轮", "不接入", "接入", "只读", "包含", "后续")):
            hits.add("首版是否接入")
        if any(marker in text for marker in ("失败", "缺失", "降级", "暂无", "取数失败", "不接入")):
            hits.add("失败降级")
    elif dimension_id == "premise-challenge":
        if any(marker in text for marker in ("前提", "依赖", "成立", "必须")):
            hits.add("成立前提")
        if any(marker in text for marker in ("推翻", "不成立", "反证", "缺证据", "无法")):
            hits.add("反证条件")
        if any(marker in text for marker in ("降级", "替代", "暂缓", "discovery", "spike", "最小接纳")):
            hits.add("降级路径")
    return hits


def required_fact_slots_for_dimension(dimension_id: str) -> list[str]:
    details = risk_details_for_dimension(dimension_id)
    slots = details.get("minimumFactSlots")
    return [str(item) for item in slots if str(item).strip()] if isinstance(slots, list) else []


def answer_satisfies_minimum_slots(answer: str, dimension_id: str) -> bool:
    required = required_fact_slots_for_dimension(dimension_id)
    if not required:
        return True
    hits = answer_fact_slot_hits(answer, dimension_id)
    if dimension_id in {"acceptance-criteria", "external-dependency", "first-scope", "freshness-accuracy"}:
        return len(hits.intersection(required)) >= 2
    if dimension_id == "boundaries":
        return len(hits.intersection(required)) >= 1
    if dimension_id in {"problem", "status-quo", "permission-entry", "data-source", "users-scenarios", "premise-challenge"}:
        return set(required).issubset(hits)
    return len(hits.intersection(required)) >= max(1, min(2, len(required)))


def evidence_backed_dimension_ids(
    feature_coverage: dict[str, Any],
    architecture_context: dict[str, Any],
    implementation_scan: dict[str, Any],
) -> set[str]:
    backed: set[str] = set()
    if feature_coverage.get("candidateCount"):
        backed.add("product-fit")
        backed.add("existing-coverage")
    if architecture_context.get("candidateCount") or implementation_scan.get("candidateCount"):
        backed.add("existing-coverage")
    return backed


def dimension_id_for_question(question: str) -> str | None:
    normalized = question.strip()
    if not normalized:
        return None
    for dimension in AUDIT_DIMENSIONS:
        dimension_id = str(dimension["id"])
        label = str(dimension["label"])
        audit_question = str(dimension["question"])
        if normalized == audit_question or audit_question in normalized or label in normalized:
            return dimension_id
    return None


def answer_is_substantive(answer: str) -> bool:
    normalized = answer.strip()
    if not normalized:
        return False
    vague_markers = ("不知道", "不清楚", "没想清楚", "没想好", "待定", "无法确认", "不确定")
    return not any(marker in normalized for marker in vague_markers)


def answer_is_substantive_for_dimension(answer: str, dimension_id: str) -> bool:
    if not answer_is_substantive(answer):
        return False
    normalized = answer.strip()
    if len(normalized) < 8 or "就是" in normalized:
        return False
    dimension = audit_dimension_by_id(dimension_id)
    if dimension is not None:
        red_flags = [str(item) for item in dimension.get("redFlags", [])]
        specificity_markers = tuple(required_fact_slots_for_dimension(dimension_id)) + (
            "具体",
            "例如",
            "每天",
            "每周",
            "当前",
            "现状",
            "来源",
            "角色",
            "场景",
            "本轮",
            "必须",
            "只",
            "不做",
            "不接入",
            "入口",
            "权限",
            "验收",
            "已有",
            "展示",
            "来自",
            "分钟",
            "小时",
        )
        if any(flag in normalized for flag in red_flags) and not any(mark in normalized for mark in specificity_markers):
            return False
    return answer_satisfies_minimum_slots(normalized, dimension_id)


def clarification_options(dimension_id: str, label: str) -> list[dict[str, Any]]:
    if dimension_id == "data-source":
        return [
            {
                "id": "A",
                "label": "分钟级快照或现有日志统计",
                "description": "首版基于当前系统、分钟级快照或现有日志统计闭环，缺失数据明确为空态或后续范围。",
                "recommended": True,
            },
            {
                "id": "B",
                "label": "首版接入完整真实数据",
                "description": "首版要求接入完整真实数据源，例如真实计费明细，接纳成本和外部依赖风险会明显上升。",
                "recommended": False,
            },
            {
                "id": "C",
                "label": "暂缓真实计费接入",
                "description": "数据源未定时，本轮先不承诺真实计费接入，接纳判断按范围收窄处理。",
                "recommended": False,
            },
        ]
    if dimension_id == "external-dependency":
        return [
            {
                "id": "A",
                "label": "首版不接外部系统",
                "description": "首版只做产品内自管理或已有系统能力，外部系统对接作为后续扩展。",
                "recommended": True,
            },
            {
                "id": "B",
                "label": "首版包含外部系统对接",
                "description": "首版纳入第三方或跨系统联调，工作量、排期和验收风险都会增加。",
                "recommended": False,
            },
            {
                "id": "C",
                "label": "先预留接口语义",
                "description": "首版不真实对接，但需求边界保留后续接入的来源和覆盖规则。",
                "recommended": False,
            },
        ]
    if dimension_id == "freshness-accuracy":
        return [
            {
                "id": "A",
                "label": "分钟级或手动刷新可接受",
                "description": "首版优先保证可验证闭环，不要求实时链路。",
                "recommended": True,
            },
            {
                "id": "B",
                "label": "必须实时或准实时",
                "description": "需要更强数据链路和验证策略，工作量和风险上升。",
                "recommended": False,
            },
            {
                "id": "C",
                "label": "时效要求后续再定",
                "description": "本轮不承诺准确时效，接纳建议会保留关键不确定性。",
                "recommended": False,
            },
        ]
    return [
        {
            "id": "A",
            "label": "首版最小可验证范围",
            "description": f"只纳入当前接纳判断必需的{label}，不能确认的内容明确降级为后续范围。",
            "recommended": True,
        },
        {
            "id": "B",
            "label": f"首版完整覆盖{label}",
            "description": "本轮按完整诉求评估，工作量、依赖和评审风险通常会更高。",
            "recommended": False,
        },
        {
            "id": "C",
            "label": f"暂缓{label}",
            "description": "本轮先不纳入该范围，后续需求或设计阶段再单独确认。",
            "recommended": False,
        },
    ]


def recommended_answer_from_options(options: list[dict[str, Any]]) -> str:
    for option in options:
        if option.get("recommended") is True:
            return f"{option['id']}. {option['label']}：{option['description']}"
    first = options[0]
    return f"{first['id']}. {first['label']}：{first['description']}"


def answer_basis_by_dimension(answers: list[dict[str, Any]]) -> dict[str, str]:
    basis: dict[str, str] = {}
    for answer_fact in answers:
        answer = str(answer_fact.get("answer") or "").strip()
        if not answer_is_substantive(answer):
            continue
        question_dimension_id = dimension_id_for_question(str(answer_fact.get("question") or ""))
        if question_dimension_id and answer_is_substantive_for_dimension(answer, question_dimension_id):
            basis[question_dimension_id] = answer
        for dimension_id in infer_answered_dimension_ids(answer):
            if answer_is_substantive_for_dimension(answer, dimension_id):
                basis[dimension_id] = answer
    return basis


def weak_answer_by_dimension(answers: list[dict[str, Any]]) -> dict[str, str]:
    weak: dict[str, str] = {}
    for answer_fact in answers:
        answer = str(answer_fact.get("answer") or "").strip()
        if not answer:
            continue
        question_dimension_id = dimension_id_for_question(str(answer_fact.get("question") or ""))
        if question_dimension_id and not answer_is_substantive_for_dimension(answer, question_dimension_id):
            weak[question_dimension_id] = answer
    return weak


def build_clarification_audit(
    *,
    requirement: dict[str, Any],
    feature_coverage: dict[str, Any],
    architecture_context: dict[str, Any],
    implementation_scan: dict[str, Any],
    answers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    text = str(requirement["text"])
    answer_text = "\n".join(str(item.get("answer") or "") for item in answers or [] if isinstance(item, dict))
    risk_source_text = f"{text}\n{answer_text}"
    risk_signals = risk_signal_ids(risk_source_text)
    low_risk_copy = is_low_risk_copy_requirement(risk_source_text)
    basis_by_id = answer_basis_by_dimension(answers or [])
    weak_by_id = weak_answer_by_dimension(answers or [])
    if first_content_line(text):
        basis_by_id.setdefault("problem", "原始需求输入已说明需求主题和主要问题。")

    evidence_by_id: dict[str, str] = {}
    backed_ids = evidence_backed_dimension_ids(feature_coverage, architecture_context, implementation_scan)
    if "product-fit" in backed_ids:
        evidence_by_id["product-fit"] = f"已扫描 {feature_coverage.get('candidateCount', 0)} 个特性文档。"
    if "existing-coverage" in backed_ids:
        evidence_by_id["existing-coverage"] = (
            f"已扫描 {feature_coverage.get('candidateCount', 0)} 个特性文档、"
            f"{architecture_context.get('candidateCount', 0)} 个架构文档、"
            f"{implementation_scan.get('candidateCount', 0)} 个实现线索。"
        )

    dimensions: list[dict[str, Any]] = []
    for dimension in AUDIT_DIMENSIONS:
        dimension_id = str(dimension["id"])
        details = risk_details_for_dimension(dimension_id)
        weak_answer = weak_by_id.get(dimension_id)
        if dimension_id == "premise-challenge":
            if "premise" in risk_signals and "external-dependency" in basis_by_id and dimension_id not in basis_by_id:
                status = "pending"
                basis = "跨系统或高依赖需求需要在评估前挑战成立前提、反证和降级路径。"
            elif dimension_id in basis_by_id:
                status = "answered"
                basis = basis_by_id[dimension_id]
            else:
                status = "scoped-out"
                basis = "未发现跨系统、高依赖或前提缺证据风险，前提挑战不作为本轮阻塞项。"
        elif low_risk_copy and dimension_id in {"data-source", "freshness-accuracy", "permission-entry", "external-dependency"}:
            status = "scoped-out"
            basis = "原始需求是低风险文案或字段调整，且未出现数据流、权限矩阵或外部依赖信号，本维度不深追。"
        elif dimension_id in basis_by_id:
            status = "answered"
            basis = basis_by_id[dimension_id]
        elif dimension_id in evidence_by_id:
            status = "evidence-backed"
            basis = evidence_by_id[dimension_id]
        else:
            status = "pending"
            basis = "缺少会影响接纳判断和工作量估算的明确输入。"
        dimensions.append(
            {
                "id": dimension_id,
                "label": str(dimension["label"]),
                "question": str(dimension["question"]),
                "status": status,
                "basis": basis,
                "impact": str(dimension["impact"]),
                "pushUntil": str(dimension["pushUntil"]),
                "redFlags": [str(item) for item in dimension.get("redFlags", [])],
                "goodEnoughCriteria": str(dimension["goodEnoughCriteria"]),
                "followUpPrompt": str(dimension["followUpPrompt"]),
                "riskDimensions": [str(item) for item in details.get("riskDimensions", [])],
                "designInputNeeded": str(details.get("designInputNeeded") or ""),
                "testInputNeeded": str(details.get("testInputNeeded") or ""),
                "minimumFactSlots": [str(item) for item in details.get("minimumFactSlots", [])],
                "challengePrompt": str(details.get("challengePrompt") or ""),
                "disconfirmingEvidence": str(details.get("disconfirmingEvidence") or ""),
                "alternativePathPrompt": str(details.get("alternativePathPrompt") or ""),
                "stopDepthGuidance": str(details.get("stopDepthGuidance") or ""),
                **({"weakAnswer": weak_answer} if weak_answer else {}),
            }
        )
    return {
        "status": "complete" if all(item["status"] != "pending" for item in dimensions) else "needs-more-input",
        "dimensions": dimensions,
        "riskSignals": sorted(risk_signals),
    }


def risk_score_for_dimension(item: dict[str, Any], risk_signals: set[str]) -> int:
    dimension_id = str(item.get("id") or "")
    impact = str(item.get("impact") or "")
    score = {"high": 40, "medium": 20, "low": 10}.get(impact, 0)
    if item.get("weakAnswer"):
        score += 100
    risk_dimensions = {str(value) for value in item.get("riskDimensions", []) if str(value).strip()}
    if "data-impact" in risk_dimensions:
        score += 20
    if "dependency-surface" in risk_dimensions:
        score += 18
    if "permission-stability" in risk_dimensions:
        score += 12
    if "review-risk" in risk_dimensions:
        score += 10
    if dimension_id == "users-scenarios":
        score += 70
    if dimension_id == "status-quo":
        score += 18
    if dimension_id == "data-source" and ("data" in risk_signals or "token" in risk_signals or "dashboard" in risk_signals):
        score += 35
    if dimension_id == "freshness-accuracy" and "freshness" in risk_signals:
        score += 28
    if dimension_id == "permission-entry" and "permission" in risk_signals:
        score += 24
    if dimension_id == "external-dependency" and "dependency" in risk_signals:
        score += 35
    if dimension_id == "premise-challenge" and "premise" in risk_signals:
        score += 30
    return score


def challenge_prompt_for_question(item: dict[str, Any]) -> str:
    prompt = str(item.get("challengePrompt") or item.get("followUpPrompt") or item.get("question") or "请补充具体事实。")
    weak_answer = str(item.get("weakAnswer") or "").strip()
    slots = [str(slot) for slot in item.get("minimumFactSlots", []) if str(slot).strip()]
    if weak_answer and slots:
        return f"你刚才说“{weak_answer}”，但还缺少{'、'.join(slots)}。{prompt}"
    if weak_answer:
        return f"你刚才说“{weak_answer}”，但回答还不够具体。{prompt}"
    return prompt


def next_audit_question(audit: dict[str, Any]) -> dict[str, Any] | None:
    dimensions = audit.get("dimensions") if isinstance(audit, dict) else None
    if not isinstance(dimensions, list):
        return None
    risk_signals = {str(value) for value in audit.get("riskSignals", []) if str(value).strip()} if isinstance(audit.get("riskSignals"), list) else set()
    pending = [item for item in dimensions if isinstance(item, dict) and item.get("status") == "pending"]
    if not pending:
        return None
    item = max(pending, key=lambda candidate: risk_score_for_dimension(candidate, risk_signals))
    dimension_id = str(item.get("id") or "")
    label = str(item.get("label") or "关键问题")
    options = clarification_options(dimension_id, label)
    follow_up = challenge_prompt_for_question(item)
    return {
        "dimensionId": dimension_id,
        "question": str(item.get("question") or item.get("label") or "请补充关键澄清。"),
        "why": f"{item.get('label')}会直接影响需求边界、设计输入、测试输入和接纳风险。",
        "recommendedAnswer": recommended_answer_from_options(options),
        "options": options,
        "recommendationRationale": "推荐首版最小可验证范围，因为需求分析阶段要先形成可信边界、设计输入和测试输入，不能把未确认范围直接放大。",
        "pushUntil": str(item.get("pushUntil") or ""),
        "redFlags": [str(flag) for flag in item.get("redFlags", []) if str(flag).strip()],
        "goodEnoughCriteria": str(item.get("goodEnoughCriteria") or ""),
        "followUpPrompt": follow_up,
        "riskDimensions": [str(value) for value in item.get("riskDimensions", []) if str(value).strip()],
        "designInputNeeded": str(item.get("designInputNeeded") or ""),
        "testInputNeeded": str(item.get("testInputNeeded") or ""),
        "minimumFactSlots": [str(value) for value in item.get("minimumFactSlots", []) if str(value).strip()],
        "challengePrompt": follow_up,
        "disconfirmingEvidence": str(item.get("disconfirmingEvidence") or ""),
        "alternativePathPrompt": str(item.get("alternativePathPrompt") or ""),
        "stopDepthGuidance": str(item.get("stopDepthGuidance") or ""),
        "answerMode": "single-choice-or-freeform",
        "answer": None,
        "status": "pending",
    }
    return None


def closed_clarification_audit(audit: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "complete",
        "dimensions": [
            {
                "id": str(item["id"]),
                "label": str(item["label"]),
                "status": str(item["status"]),
                "basis": str(item["basis"]),
                "impact": str(item["impact"]),
            }
            for item in audit.get("dimensions", [])
            if isinstance(item, dict) and item.get("status") != "pending"
        ],
    }


def refresh_clarification_state(package: dict[str, Any], answers: list[dict[str, Any]]) -> None:
    audit = package.get("clarificationAudit")
    if not isinstance(audit, dict):
        return
    basis_by_id = answer_basis_by_dimension(answers)
    for item in audit.get("dimensions", []):
        if not isinstance(item, dict):
            continue
        dimension_id = str(item.get("id") or "")
        if dimension_id in basis_by_id:
            item["status"] = "answered"
            item["basis"] = basis_by_id[dimension_id]
    audit["status"] = "complete" if all(item.get("status") != "pending" for item in audit.get("dimensions", []) if isinstance(item, dict)) else "needs-more-input"

    answered_questions = [
        {
            "question": str(answer.get("question") or "人工澄清"),
            "why": "人工回答用于闭合需求分析关键缺口。",
            "recommendedAnswer": "以人工回答为准。",
            **({"options": answer["options"]} if isinstance(answer.get("options"), list) else {}),
            **({"recommendationRationale": str(answer["recommendationRationale"])} if answer.get("recommendationRationale") else {}),
            **({"answerMode": str(answer["answerMode"])} if answer.get("answerMode") else {}),
            **({"dimensionId": str(answer["dimensionId"])} if answer.get("dimensionId") else {}),
            **({"pushUntil": str(answer["pushUntil"])} if answer.get("pushUntil") else {}),
            **({"redFlags": answer["redFlags"]} if isinstance(answer.get("redFlags"), list) else {}),
            **({"goodEnoughCriteria": str(answer["goodEnoughCriteria"])} if answer.get("goodEnoughCriteria") else {}),
            **({"followUpPrompt": str(answer["followUpPrompt"])} if answer.get("followUpPrompt") else {}),
            **({"riskDimensions": answer["riskDimensions"]} if isinstance(answer.get("riskDimensions"), list) else {}),
            **({"designInputNeeded": str(answer["designInputNeeded"])} if answer.get("designInputNeeded") else {}),
            **({"testInputNeeded": str(answer["testInputNeeded"])} if answer.get("testInputNeeded") else {}),
            **({"minimumFactSlots": answer["minimumFactSlots"]} if isinstance(answer.get("minimumFactSlots"), list) else {}),
            **({"challengePrompt": str(answer["challengePrompt"])} if answer.get("challengePrompt") else {}),
            **({"disconfirmingEvidence": str(answer["disconfirmingEvidence"])} if answer.get("disconfirmingEvidence") else {}),
            **({"alternativePathPrompt": str(answer["alternativePathPrompt"])} if answer.get("alternativePathPrompt") else {}),
            **({"stopDepthGuidance": str(answer["stopDepthGuidance"])} if answer.get("stopDepthGuidance") else {}),
            "answer": str(answer.get("answer") or ""),
            "status": "answered",
        }
        for answer in answers
        if str(answer.get("answer") or "").strip()
    ]
    next_question = next_audit_question(audit)
    if next_question is not None:
        package["clarification"]["status"] = "needs-more-input"
        package["clarification"]["questions"] = [*answered_questions, next_question]
    else:
        package["clarification"]["status"] = "complete"
        package["clarification"]["questions"] = answered_questions or package["clarification"]["questions"]

    missing = [
        str(item.get("question") or item.get("label") or "").strip()
        for item in audit.get("dimensions", [])
        if isinstance(item, dict) and item.get("status") == "pending" and str(item.get("question") or item.get("label") or "").strip()
    ]
    scope = package.get("prd", {}).get("scope")
    if isinstance(scope, dict) and isinstance(scope.get("unknowns"), list):
        scope["unknowns"] = missing
    package["informationSufficiency"] = {
        "status": "sufficient" if not missing else "needs-more-input",
        "missingDecisionInputs": missing,
    }
    evaluation = package.get("evaluation")
    if isinstance(evaluation, dict):
        package["acceptanceRecommendation"] = build_acceptance_recommendation(
            evaluation=evaluation,
            missing=missing,
        )


def build_clarification_package(
    *,
    context: dict[str, Any],
    context_rel: str,
    requirement: dict[str, Any],
    feature_coverage: dict[str, Any],
    architecture_context: dict[str, Any],
    implementation_scan: dict[str, Any],
    answers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    text = str(requirement["text"])
    title = first_content_line(text) or "本地需求分析"
    audit = build_clarification_audit(
        requirement=requirement,
        feature_coverage=feature_coverage,
        architecture_context=architecture_context,
        implementation_scan=implementation_scan,
        answers=answers,
    )
    current_question = next_audit_question(audit)
    missing = [
        str(item.get("question") or item.get("label") or "").strip()
        for item in audit["dimensions"]
        if item.get("status") == "pending"
    ]
    return {
        "workflowRunId": workflow_run_id,
        "mode": normalized_mode(context),
        "sourceContextPath": context_rel,
        "requirementId": (context.get("requirement") or {}).get("requirementId") if isinstance(context.get("requirement"), dict) else None,
        "requirementSlug": requirement_slug(context, title),
        "prd": {
            "title": title,
            "summary": f"需要围绕“{title}”先澄清关键范围，再判断是否接纳。",
            "targetUsers": ["产品经理", "研发负责人"],
            "problem": first_content_line(text) or "原始需求需要进一步澄清。",
            "scenarios": ["用户或 PMS 提出需求后，需要先澄清关键范围。"],
            "scope": {
                "inScope": ["需求澄清", "PRD 表达", "需求评估"],
                "outOfScope": ["需求设计", "特性正式拆解", "开发计划", "测试计划", "源码修改"],
                "unknowns": missing,
            },
            "acceptanceCriteria": ["关键澄清回答后再形成 PRD 和需求评估。"],
        },
        "clarification": {
            "status": "needs-more-input",
            "questions": [current_question] if current_question is not None else [],
            "selfResolvedFacts": ["本阶段目标是接纳判断和成本估算，不进入需求设计或开发计划。"],
        },
        "clarificationAudit": audit,
        "satisfaction": {
            "productFit": "partial-fit" if feature_coverage.get("candidateCount") else "unknown",
            "coverageLevel": "medium" if feature_coverage.get("candidateCount") or implementation_scan.get("candidateCount") else "unknown",
            "existingCoverage": [
                f"已扫描 {feature_coverage.get('candidateCount', 0)} 个特性文档。",
                f"已扫描 {architecture_context.get('candidateCount', 0)} 个架构文档。",
                f"已扫描 {implementation_scan.get('candidateCount', 0)} 个实现线索。",
            ],
            "gaps": ["需要先完成 requirement-analysis-review.subagentPreReview 并确认材料可提交人工审查，再由人工确认已有特性和实现是否真的满足该需求。"],
        },
        "informationSufficiency": {
            "status": "needs-more-input",
            "missingDecisionInputs": missing,
        },
    }


def build_full_analysis_package(
    *,
    context: dict[str, Any],
    context_rel: str,
    requirement: dict[str, Any],
    feature_coverage: dict[str, Any],
    architecture_context: dict[str, Any],
    implementation_scan: dict[str, Any],
    answers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    text = str(requirement["text"])
    title = first_content_line(text) or "本地需求分析"
    audit = build_clarification_audit(
        requirement=requirement,
        feature_coverage=feature_coverage,
        architecture_context=architecture_context,
        implementation_scan=implementation_scan,
        answers=answers,
    )
    current_question = next_audit_question(audit)
    missing = [
        str(item.get("question") or item.get("label") or "").strip()
        for item in audit["dimensions"]
        if item.get("status") == "pending"
    ]
    evaluation = build_requirement_evaluation(
        audit=audit,
        feature_coverage=feature_coverage,
        architecture_context=architecture_context,
        implementation_scan=implementation_scan,
    )
    workload = evaluation["workload"]
    satisfaction = evaluation["satisfaction"]
    package = {
        "schemaVersion": "nucleus.requirement-analysis-package.v1",
        "workflowRunId": workflow_run_id,
        "mode": normalized_mode(context),
        "candidateOnly": True,
        "reviewRequired": True,
        "sourceContextPath": context_rel,
        "requirementId": (context.get("requirement") or {}).get("requirementId") if isinstance(context.get("requirement"), dict) else None,
        "requirementSlug": requirement_slug(context, title),
        "prd": {
            "title": title,
            "summary": f"需要围绕“{title}”形成可接纳性判断和成本估算。",
            "targetUsers": ["产品经理", "研发负责人"],
            "problem": first_content_line(text) or "原始需求需要进一步澄清。",
            "scenarios": ["用户或 PMS 提出需求后，需要判断是否接纳以及接纳成本。"],
            "scope": {
                "inScope": ["需求澄清", "PRD 表达", "满足度分析", "工作量评估", "接纳建议"],
                "outOfScope": ["需求设计", "特性正式拆解", "开发计划", "测试计划", "源码修改"],
                "unknowns": missing,
            },
            "acceptanceCriteria": ["先按 `requirement-analysis-review.subagentPreReview` 预审并确认材料可提交人工审查，再形成人工评审可用的 PRD、满足度、工作量和接纳建议。"],
        },
        "clarification": {
            "status": "needs-more-input",
            "questions": [current_question] if current_question is not None else [],
            "selfResolvedFacts": ["本阶段目标是接纳判断和成本估算，不进入需求设计或开发计划。"],
        },
        "clarificationAudit": audit,
        "evaluation": evaluation,
        "satisfaction": satisfaction,
        "workload": workload,
        "acceptanceRecommendation": build_acceptance_recommendation(evaluation=evaluation, missing=missing),
        "informationSufficiency": {
            "status": "needs-more-input",
            "missingDecisionInputs": missing,
        },
        "evidenceRefs": [
            f".nucleus/runs/{workflow_run_id}/requirement-analysis/input-evidence.json",
            f".nucleus/runs/{workflow_run_id}/requirement-analysis/product-context-evidence.json",
            f".nucleus/runs/{workflow_run_id}/requirement-analysis/feature-coverage-evidence.json",
            f".nucleus/runs/{workflow_run_id}/requirement-analysis/architecture-context-evidence.json",
            f".nucleus/runs/{workflow_run_id}/requirement-analysis/implementation-scan-evidence.json",
        ],
        "nonFacts": ["这是需求分析候选包，不是需求设计、特性拆解、开发计划或测试计划。"],
    }
    return package


def answer_store_path(repo_root: Path, workflow_run_id: str) -> Path:
    return run_report_path(repo_root, workflow_run_id, "clarification-answers.json")[1]


def read_recorded_answers(repo_root: Path, workflow_run_id: str) -> list[dict[str, Any]]:
    path = answer_store_path(repo_root, workflow_run_id)
    if not path.is_file():
        return []
    data = schemas.load_json(path)
    answers = data.get("answers") if isinstance(data, dict) else None
    return [item for item in answers if isinstance(item, dict)] if isinstance(answers, list) else []


def current_pending_question(repo_root: Path, workflow_run_id: str) -> str:
    item = current_pending_question_item(repo_root, workflow_run_id)
    if item is not None:
        question = str(item.get("question") or "").strip()
        if question:
            return question
    return "人工澄清"


def current_pending_question_item(repo_root: Path, workflow_run_id: str) -> dict[str, Any] | None:
    _, questions_path = run_report_path(repo_root, workflow_run_id, "clarification-questions.json")
    if questions_path.is_file():
        data = schemas.load_json(questions_path)
        questions = data.get("questions") if isinstance(data, dict) else None
        if isinstance(questions, list):
            for item in questions:
                if isinstance(item, dict) and item.get("status") == "pending":
                    return item
            for item in reversed(questions):
                if isinstance(item, dict):
                    return item
    return None


def resolve_option_answer(question: dict[str, Any] | None, raw_answer: str) -> str:
    answer = raw_answer.strip()
    if not answer or question is None:
        return raw_answer
    normalized = answer.upper()
    if len(normalized) > 1 and normalized[1] in {".", ":", "：", "、", " "}:
        normalized = normalized[0]
    options = question.get("options")
    if normalized in {"A", "B", "C"} and isinstance(options, list):
        for option in options:
            if isinstance(option, dict) and option.get("id") == normalized:
                return f"{option.get('id')}. {option.get('label')}：{option.get('description')}"
    return raw_answer


def apply_recorded_answers(package: dict[str, Any], answers: list[dict[str, Any]]) -> None:
    if not answers:
        return
    if not any(str(item.get("answer", "")).strip() for item in answers):
        return
    refresh_clarification_state(package, answers)
    if package.get("informationSufficiency", {}).get("status") == "sufficient":
        package["clarificationAudit"] = closed_clarification_audit(package["clarificationAudit"])
    if package.get("schemaVersion") == "nucleus.requirement-analysis-package.v1" and package.get("informationSufficiency", {}).get("status") == "sufficient":
        schemas.validate_schema(CANDIDATE_SCHEMA, package, "requirement-analysis-package")


def list_md(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else "- 无"


def render_question_options(question: dict[str, Any]) -> str:
    options = question.get("options")
    if not isinstance(options, list) or not options:
        return "- 无结构化选项；请用自由回答补充。\n"
    lines = ["| 选项 | 说明 | 推荐 |", "|---|---|---|"]
    for option in options:
        if not isinstance(option, dict):
            continue
        recommended = "是" if option.get("recommended") is True else "否"
        lines.append(f"| {option.get('id')}. {option.get('label')} | {option.get('description')} | {recommended} |")
    return "\n".join(lines) + "\n"


def render_question_diagnostics(question: dict[str, Any]) -> str:
    red_flags = question.get("redFlags")
    red_flag_lines = [str(item) for item in red_flags if str(item).strip()] if isinstance(red_flags, list) else []
    risk_dimensions = question.get("riskDimensions")
    risk_lines = [str(item) for item in risk_dimensions if str(item).strip()] if isinstance(risk_dimensions, list) else []
    fact_slots = question.get("minimumFactSlots")
    slot_lines = [str(item) for item in fact_slots if str(item).strip()] if isinstance(fact_slots, list) else []
    return (
        "- 风险维度："
        f"{'、'.join(risk_lines) if risk_lines else '未声明'}\n"
        "- 设计输入："
        f"{question.get('designInputNeeded') or '后续需求设计需要明确边界和取舍。'}\n"
        "- 测试输入："
        f"{question.get('testInputNeeded') or '后续测试方案需要明确验收和失败判断。'}\n"
        "- 最小事实槽位："
        f"{'、'.join(slot_lines) if slot_lines else '边界事实、设计输入、测试输入'}\n"
        "- 要追问到什么程度："
        f"{question.get('pushUntil') or '说清影响接纳判断和工作量估算的具体事实。'}\n"
        "- 哪些回答不够："
        f"{'；'.join(red_flag_lines) if red_flag_lines else '泛泛表述、无法验证的形容词或没有场景的回答。'}\n"
        "- 什么算达标："
        f"{question.get('goodEnoughCriteria') or '能写入 PRD 和评估依据。'}\n"
        "- 继续追问提示："
        f"{question.get('followUpPrompt') or question.get('question') or '请补充具体事实。'}\n"
        "- 挑战提示："
        f"{question.get('challengePrompt') or '请挑战当前回答是否足以支撑边界、设计和测试。'}\n"
        "- 反证条件："
        f"{question.get('disconfirmingEvidence') or '如果事实不成立，需要回退继续澄清。'}\n"
        "- 替代路径："
        f"{question.get('alternativePathPrompt') or '比较最小接纳、替代流程、完整范围和暂缓 discovery。'}\n"
        "- 停止深度："
        f"{question.get('stopDepthGuidance') or '按风险高低决定追问深度，低风险不做过度追问。'}\n"
    )


def option_summary(question: dict[str, Any]) -> str:
    options = question.get("options")
    if not isinstance(options, list) or not options:
        return "自由回答"
    parts = []
    for option in options:
        if isinstance(option, dict):
            marker = "（推荐）" if option.get("recommended") is True else ""
            parts.append(f"{option.get('id')}. {option.get('label')}{marker}")
    return "；".join(parts) if parts else "自由回答"


def current_display_question(questions: list[Any]) -> dict[str, Any] | None:
    for status in ("pending", "self-resolved"):
        for item in questions:
            if isinstance(item, dict) and item.get("status") == status:
                return item
    for item in questions:
        if isinstance(item, dict):
            return item
    return None


def zh_enum(value: Any) -> str:
    mapping = {
        "pms-driven": "PMS 驱动",
        "standalone-assistant": "独立助手",
        "complete": "已完成",
        "blocked": "已阻塞",
        "answered": "已回答",
        "pending": "待回答",
        "self-resolved": "自行确认",
        "evidence-backed": "有证据支撑",
        "scoped-out": "已排除",
        "fit": "匹配",
        "partial-fit": "部分匹配",
        "misfit": "不匹配",
        "unknown": "待确认",
        "high": "高",
        "medium": "中等",
        "low": "低",
        "sufficient": "信息充分",
        "needs-more-input": "需要补充输入",
        "conditional-accept": "条件接纳",
        "accept": "接纳",
        "defer": "暂缓",
        "reject": "拒绝",
        "needs-more-clarification": "需要继续澄清",
        "person-day": "人日",
        "story-point": "故事点",
        True: "是",
        False: "否",
    }
    return mapping.get(value, str(value))


def source_label(source: str) -> str:
    if source == "context.standalone.problemStatement":
        return "本轮需求分析对话输入"
    if source.startswith("docs/requirement/"):
        return f"目标仓库需求文档：{source}"
    return source


def combined_requirement_text(package: dict[str, Any]) -> str:
    prd = package.get("prd") if isinstance(package.get("prd"), dict) else {}
    scope = prd.get("scope") if isinstance(prd.get("scope"), dict) else {}
    parts = [
        str(prd.get("title") or ""),
        str(prd.get("summary") or ""),
        str(prd.get("problem") or ""),
        " ".join(str(item) for item in prd.get("targetUsers", []) if isinstance(item, str)),
        " ".join(str(item) for item in prd.get("scenarios", []) if isinstance(item, str)),
        " ".join(str(item) for item in scope.get("inScope", []) if isinstance(item, str)),
        " ".join(str(item) for item in scope.get("outOfScope", []) if isinstance(item, str)),
    ]
    audit = package.get("clarificationAudit") if isinstance(package.get("clarificationAudit"), dict) else {}
    for item in audit.get("dimensions", []):
        if isinstance(item, dict):
            parts.append(str(item.get("basis") or ""))
    return "\n".join(parts)


def package_target_users(package: dict[str, Any]) -> list[str]:
    users = package.get("prd", {}).get("targetUsers") if isinstance(package.get("prd"), dict) else []
    return [str(item).strip() for item in users if isinstance(item, str) and str(item).strip()]


def is_default_target_users(users: list[str]) -> bool:
    return set(users) == {"产品经理", "研发负责人"}


def is_admin_console_requirement(package: dict[str, Any]) -> bool:
    text = combined_requirement_text(package)
    has_admin_scope = any(marker in text for marker in ("后台", "管理后台", "后台管理", "系统管理员", "安全审计"))
    has_console_surface = any(marker in text for marker in ("控制台", "首页"))
    has_console_metrics = any(
        marker in text
        for marker in (
            "服务器",
            "资源使用率",
            "系统负载",
            "请求成功率",
            "token",
            "请求次数",
            "运行中会话",
            "agent 个数",
            "业务对象",
            "产品、用户、团队",
        )
    )
    return has_admin_scope and (has_console_surface or has_console_metrics)


def display_target_users(package: dict[str, Any]) -> list[str]:
    target_users = package_target_users(package)
    if is_admin_console_requirement(package) and is_default_target_users(target_users):
        return ["系统管理员", "具备后台管理访问权限的管理员"]
    return target_users or ["待产品评审确认的目标用户"]


def normalize_out_of_scope(items: list[str]) -> list[str]:
    normalized: list[str] = []
    monitor_terms = ("Prometheus", "Grafana", "Sentry", "OpenTelemetry")
    for item in items:
        text = str(item)
        if any(term in text for term in monitor_terms) and "外部监控" not in text:
            text = f"{text}（外部监控、追踪、告警和错误聚合系统）"
        normalized.append(text)
    return normalized


def clarification_fact_lines(package: dict[str, Any]) -> list[str]:
    audit = package.get("clarificationAudit") if isinstance(package.get("clarificationAudit"), dict) else {}
    lines: list[str] = []
    for item in audit.get("dimensions", []):
        if not isinstance(item, dict) or item.get("status") == "pending":
            continue
        basis = str(item.get("basis") or "").strip()
        if not basis or basis in {"是", "对", "采纳推荐答案"}:
            continue
        label = str(item.get("label") or item.get("id") or "澄清结论")
        lines.append(f"{label}：{basis}")
    return lines or ["需求关键事实已闭合，后续以确认后的范围、指标口径和待确认事项作为分析依据。"]


def metric_scope_lines(package: dict[str, Any]) -> list[str]:
    if is_admin_console_requirement(package):
        return [
            "系统运行概览：展示服务器资源使用率、系统负载和运行状态；首版只做只读概览，不替代外部监控告警。",
            "AI 使用概览：展示 AI 请求成功率、token 消耗、请求次数、运行中会话数和 agent 数量；统计口径按当前系统可获取数据落地，缺失项显示暂无数据。",
            "业务对象统计：展示产品、用户、团队等后台业务对象数量；按后台管理权限可见范围统计。",
            "刷新与空态：进入页面时加载最新可用统计；支持手动刷新或按设计阶段确认的轻量刷新策略更新；无数据、取数失败或权限不足时展示明确空态。",
        ]
    prd = package.get("prd") if isinstance(package.get("prd"), dict) else {}
    scope = prd.get("scope") if isinstance(prd.get("scope"), dict) else {}
    declared_scope = [str(item) for item in scope.get("inScope", []) if isinstance(item, str) and str(item).strip()]
    return [
        f"指标清单：{('；'.join(declared_scope) if declared_scope else '本需求未声明固定指标项，待产品评审校准是否量化展示。')}",
        "分类口径：按本次功能范围、目标用户和验收标准定义，不默认套用后台首页、系统监控或 AI token 分类。",
        "数据口径：优先使用已澄清的数据来源；缺失、延迟或不可取数的数据项不得静默伪造。",
        "刷新与空态：所有展示项必须定义无数据、取数失败和权限不足时的人读提示。",
    ]


def permission_entry_lines(package: dict[str, Any]) -> list[str]:
    users = "、".join(display_target_users(package))
    if is_admin_console_requirement(package):
        return [f"权限入口：默认面向{users}，不新增未确认的运维角色；入口是否作为后台首页由产品负责人评审确认。"]
    return [f"权限入口：默认面向{users}；具体入口、可见范围和是否改变核心路径需产品负责人评审确认。"]


def refresh_empty_state_lines(package: dict[str, Any]) -> list[str]:
    text = combined_requirement_text(package)
    refresh = "页面进入时加载最新可用统计，支持手动刷新；自动刷新频率在设计阶段结合性能成本确认。"
    if "实时" in text or "准实时" in text:
        refresh = "按已澄清时效要求提供实时或准实时刷新；刷新频率和性能上限在设计阶段确认。"
    return [
        f"刷新规则：{refresh}",
        "空态规则：无数据展示暂无数据，取数失败展示失败提示并保留重试入口，权限不足展示无权限访问。",
    ]


def refresh_permission_lines(package: dict[str, Any]) -> list[str]:
    return [*permission_entry_lines(package), *refresh_empty_state_lines(package)]


def workload_bucket_rows(workload: dict[str, Any]) -> str:
    groups = {
        "产品与交互": {"产品设计", "需求继续澄清"},
        "前端展示": {"前端编码调测"},
        "后端聚合": {"后端编码调测", "技术穿刺", "技术设计", "数据迁移", "外部系统联调"},
        "权限与部署": {"权限配置与部署", "发布与观察"},
        "验证与回归": {"开发自测", "验证测试", "回归测试"},
    }
    items = [item for item in workload.get("items", []) if isinstance(item, dict)]
    rows: list[str] = []
    for label, names in groups.items():
        selected = [item for item in items if item.get("name") in names]
        likely = sum(float(item.get("likely", 0)) for item in selected)
        pessimistic = sum(float(item.get("pessimistic", 0)) for item in selected)
        basis = "；".join(str(item.get("basis") or "").split("。", 1)[0] for item in selected[:2])
        rows.append(f"| {label} | {likely:g} | {pessimistic:g} | {basis or '按需求范围和评审结论估算'} |")
    return "\n".join(rows)


def render_prd(package: dict[str, Any], requirement_input: dict[str, Any]) -> str:
    prd = package["prd"]
    scope = prd["scope"]
    target_users = display_target_users(package)
    return (
        f"# {prd['title']}\n\n"
        "## 背景与问题\n\n"
        f"- 一句话描述：{prd['summary']}\n"
        f"- 需求来源：{source_label(str(requirement_input['input']['source']))}\n"
        f"- 目标用户：{'、'.join(target_users)}\n"
        f"- 当前问题：{prd['problem']}\n"
        "- 期望结果：形成可判断是否接纳的需求事实和成本估算。\n\n"
        "## 目标用户\n\n"
        "| 角色 | 诉求 | 当前痛点 | 决策影响 |\n|---|---|---|---|\n"
        f"| {'、'.join(target_users)} | 快速理解需求对象的关键状态 | 信息分散，缺少统一入口和清晰口径 | 判断首版范围、入口权限和是否进入需求设计 |\n\n"
        "## 用户场景\n\n"
        f"{list_md(prd['scenarios'])}\n\n"
        "## 功能范围\n\n"
        "### 本次包含\n\n"
        f"{list_md(scope['inScope'])}\n\n"
        "### 本次不包含\n\n"
        f"{list_md(normalize_out_of_scope(scope['outOfScope']))}\n\n"
        "### 仍不明确\n\n"
        f"{list_md(scope['unknowns'])}\n\n"
        "### 关键澄清结论\n\n"
        f"{list_md(clarification_fact_lines(package))}\n\n"
        "## 功能范围与指标口径\n\n"
        f"{list_md(metric_scope_lines(package))}\n\n"
        "## 权限入口\n\n"
        f"{list_md(permission_entry_lines(package))}\n\n"
        "## 刷新、空态与异常规则\n\n"
        f"{list_md(refresh_empty_state_lines(package))}\n\n"
        "## 验收标准\n\n"
        f"{list_md(prd['acceptanceCriteria'])}\n\n"
        "## 待确认事项\n\n"
        f"{list_md(scope['unknowns'])}\n"
    )


def render_understanding(package: dict[str, Any]) -> str:
    prd = package["prd"]
    satisfaction = package["satisfaction"]
    missing = package["informationSufficiency"]["missingDecisionInputs"]
    return (
        "# 当前理解\n\n"
        "## 需求想解决的问题\n\n"
        f"{prd['problem']}\n\n"
        "## 产品能力归属\n\n"
        "- 该需求仍处于需求分析阶段，需要结合产品定位、已有特性和实现线索判断能力归属。\n\n"
        "## 已有满足度初判\n\n"
        f"- 产品匹配：{satisfaction['productFit']}\n"
        f"- 覆盖程度：{satisfaction['coverageLevel']}\n"
        f"{list_md(satisfaction['existingCoverage'])}\n\n"
        "## 当前最大不确定点\n\n"
        f"{list_md(missing)}\n\n"
        "## 下一步\n\n"
        "等待用户或 PMS 回答关键澄清问题。\n"
    )


def render_clarification(package: dict[str, Any]) -> str:
    clarification = package["clarification"]
    rows = "\n".join(
        f"| {item['question']} | {item['why']} | {option_summary(item)} | {item['recommendedAnswer']} | {item.get('answer') or ''} | {item['status']} |"
        for item in clarification["questions"]
    )
    current_question = current_display_question(clarification["questions"])
    return (
        "# 需求澄清记录\n\n"
        "## 1. 澄清状态\n\n"
        f"- 状态：{clarification['status']}\n"
        f"- 当前最关键问题：{current_question['question'] if current_question else '无'}\n\n"
        "## 2. 问题记录\n\n"
        "| 问题 | 为什么要问 | 可选回答 | 推荐答案 | 用户回答 | 状态 |\n|---|---|---|---|---|---|\n"
        f"{rows}\n\n"
        "## 3. 当前问题可选回答\n\n"
        f"{render_question_options(current_question) if isinstance(current_question, dict) else '- 无'}\n"
        "- 推荐选项不能替代用户或 PMS 的明确回复；用户可以选择 A/B/C，也可以补充自由回答。\n\n"
        "## 4. 当前问题诊断追问卡\n\n"
        f"{render_question_diagnostics(current_question) if isinstance(current_question, dict) else '- 无'}\n"
        "## 5. Nucleus 已自行确认的事实\n\n"
        f"{list_md(clarification['selfResolvedFacts'])}\n\n"
        "## 6. 剩余疑问\n\n"
        f"{list_md(package['informationSufficiency']['missingDecisionInputs'])}\n"
    )


def render_evaluation(package: dict[str, Any]) -> str:
    evaluation = package["evaluation"]
    satisfaction = package["satisfaction"]
    workload = package["workload"]
    recommendation = package["acceptanceRecommendation"]
    sufficiency = package["informationSufficiency"]
    return (
        "# 需求评估\n\n"
        "## 当前产品与系统差距\n\n"
        f"- 匹配结论：{zh_enum(satisfaction['productFit'])}\n"
        f"{list_md(satisfaction['existingCoverage'])}\n\n"
        f"{list_md(evaluation['gaps'])}\n\n"
        "## 产品化结论\n\n"
        "- 该评估是候选结论，用于产品负责人评审需求是否接纳；不会直接形成 PMS 已接纳事实。\n\n"
        "## 满足需求需要做哪些事\n\n"
        f"{list_md(evaluation['fulfillmentPath'])}\n\n"
        "## 功能范围与指标口径\n\n"
        f"{list_md(metric_scope_lines(package))}\n\n"
        "## 刷新、空态与权限入口\n\n"
        f"{list_md(refresh_permission_lines(package))}\n\n"
        "## 工作量评估\n\n"
        f"- 单位：{zh_enum(workload['unit'])}\n"
        f"- 乐观：{workload['optimistic']}\n"
        f"- 常规：{workload['likely']}\n"
        f"- 悲观：{workload['pessimistic']}\n"
        f"- 可信度：{zh_enum(workload['confidence'])}\n"
        f"- 可信度依据：{workload['confidenceReason']}\n\n"
        "### 是否需要技术穿刺\n\n"
        f"- 是否需要：{zh_enum(workload['technicalSpike']['needed'])}\n"
        f"- 原因：{workload['technicalSpike']['reason']}\n\n"
        "### 成本摘要\n\n"
        "| 类别 | 常规估算 | 悲观估算 | 主要依据 |\n|---|---:|---:|---|\n"
        f"{workload_bucket_rows(workload)}\n\n"
        "## 需求价值\n\n"
        "- 帮助产品经理和研发负责人在进入需求设计前判断需求是否值得接纳。\n\n"
        "## 产品契合度\n\n"
        f"- {zh_enum(satisfaction['productFit'])}\n\n"
        "## 满足度\n\n"
        f"- {zh_enum(satisfaction['coverageLevel'])}\n\n"
        "## 风险与依赖\n\n"
        f"{list_md([*evaluation['risks'], *recommendation['decisionRisks']])}\n\n"
        "## 接纳建议\n\n"
        f"- 候选建议：{zh_enum(recommendation['recommendation'])}，需产品负责人评审确认后生效。\n"
        f"- 理由：{recommendation['rationale']}\n\n"
        "### 接纳前置条件\n\n"
        f"{list_md(recommendation['preconditions'])}\n\n"
        "### 信息充分性\n\n"
        f"- 状态：{zh_enum(sufficiency['status'])}\n"
        f"- 缺失的决策输入：{', '.join(sufficiency['missingDecisionInputs']) or '无'}\n\n"
        "## 证据附录\n\n"
        "- 结构化依据见同一 workflow run 的 analysis-package.json、workload-estimate.json、acceptance-recommendation.json 和上下文扫描证据；这些证据只能支撑候选评估，不能替代人工接纳。\n"
    )


def render_transcript(package: dict[str, Any]) -> str:
    questions = package["clarification"]["questions"]
    if not questions:
        return "# 澄清对话记录\n\n- 暂无问题。\n"
    question = questions[0]
    return (
        "# 澄清对话记录\n\n"
        f"- 问题：{question['question']}\n"
        f"- 为什么要问：{question['why']}\n"
        f"- 推荐答案：{question['recommendedAnswer']}\n"
        f"- 推荐理由：{question.get('recommendationRationale') or '基于当前证据选择最小可验证范围。'}\n\n"
        "## 可选回答\n\n"
        f"{render_question_options(question)}\n"
        f"- 当前回答：{question.get('answer') or '未回答'}\n"
    )


def candidate_documents(package: dict[str, Any], requirement_input: dict[str, Any]) -> dict[str, str]:
    return {
        "prd-candidate.md": render_prd(package, requirement_input),
        "evaluation-candidate.md": render_evaluation(package),
    }


def quality_gate(name: str, status: str, report_path_value: str, summary: str, *, blocking: bool = True) -> dict[str, Any]:
    return {
        "name": name,
        "status": status,
        "command": None,
        "reportPath": report_path_value,
        "summary": summary,
        "blocking": blocking,
        "critical": blocking,
        "approvalFactId": None,
    }


def context_approval_facts(context: dict[str, Any]) -> list[dict[str, Any]]:
    facts = context.get("humanApprovalFacts")
    return [item for item in facts if isinstance(item, dict)] if isinstance(facts, list) else []


def review_gate_passed(repo_root: Path, evidence_path: str) -> bool:
    path = resolve_safe_relative(repo_root, evidence_path)
    if not path.is_file():
        return False
    data = schemas.load_json(path)
    gate = data.get("gate") if isinstance(data, dict) else None
    return isinstance(gate, dict) and gate.get("name") == "requirement-analysis-review" and gate.get("status") == "passed"


def approval_fact_blockers(
    *,
    context: dict[str, Any],
    repo_root: Path,
    workflow_run_id: str,
    facts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    mode = normalized_mode(context)
    policy = APPROVAL_POLICIES_BY_MODE.get(mode)
    if policy is None:
        return [
            blocker(
                "HUMAN_APPROVAL_REQUIRED",
                "standalone-assistant 不能把待评审草稿提升为终稿；docs/requirement/** 草稿写入应走 draft-docs。",
                ["mode"],
            )
        ]
    if not facts:
        return [blocker("HUMAN_APPROVAL_REQUIRED", "缺少人工或 PMS 审批事实", ["humanApprovalFacts"])]

    blockers: list[dict[str, Any]] = []
    expected_gate_path = f".nucleus/runs/{workflow_run_id}/requirement-analysis/review-gate.json"
    valid_fact_seen = False
    for index, fact in enumerate(facts):
        missing = [field for field in REQUIRED_APPROVAL_FIELDS if not str(fact.get(field, "")).strip()]
        if missing:
            blockers.append(
                blocker(
                    "HUMAN_APPROVAL_REQUIRED",
                    "审批事实字段不完整",
                    [f"humanApprovalFacts[{index}].{field}" for field in missing],
                )
            )
            continue
        role = str(fact["role"])
        source = str(fact["source"])
        evidence_path = str(fact["evidencePath"])
        if fact.get("factType") != "human-approval":
            blockers.append(
                blocker(
                    "HUMAN_APPROVAL_REQUIRED",
                    "审批事实 factType 必须是 human-approval",
                    [f"humanApprovalFacts[{index}].factType"],
                )
            )
        if role not in policy["roles"]:
            blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", f"审批角色不允许: {role}", [f"humanApprovalFacts[{index}].role"]))
        if source not in policy["sources"]:
            blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", f"审批来源不允许: {source}", [f"humanApprovalFacts[{index}].source"]))
        if evidence_path != expected_gate_path:
            blockers.append(
                blocker(
                    "HUMAN_APPROVAL_REQUIRED",
                    "审批证据必须指向当前 workflowRunId 的 requirement-analysis review gate",
                    [evidence_path],
                )
            )
        elif not review_gate_passed(repo_root, evidence_path):
            blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", "审批证据不存在或 review gate 未通过", [evidence_path]))
        else:
            valid_fact_seen = fact.get("factType") == "human-approval" and role in policy["roles"] and source in policy["sources"]
    if not valid_fact_seen:
        blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", "缺少可用于正式写入的有效审批事实", ["humanApprovalFacts"]))
    return blockers


def make_result(
    *,
    repo_root: Path,
    context: dict[str, Any],
    context_rel: str,
    status: str,
    gates: list[dict[str, Any]],
    blockers: list[dict[str, Any]],
    artifact_status: dict[str, str],
    summary: str,
    current_step: str,
    next_actions: list[str],
    requirement_artifacts_written: list[str] | None = None,
    human_approval_facts: list[dict[str, Any]] | None = None,
    generated_files: list[str] | None = None,
    write: bool = True,
) -> dict[str, Any]:
    workflow_run_id = str(context["workflowRunId"])
    now = result.now_iso()
    package = result.make_result(
        context={**context, "mode": normalized_mode(context)},
        context_path=Path(context_rel),
        status=status,
        started_at=now,
        finished_at=now,
        quality_gates=gates,
        blockers=blockers,
        current_step=current_step,
        artifact_status=result.with_result_written(artifact_status),
        blocked_history=result.make_blocked_history(current_step, blockers[0]["code"], now) if blockers else [],
        resume_policy="rerun-requirement-analysis-after-fix" if blockers else "resume-after-requirement-analysis-review",
        summary=summary,
        next_actions=next_actions,
        human_review_reason=summary,
        human_review_type="requirement-analysis-review",
        human_approval_facts=human_approval_facts,
    )
    package["requirementArtifactsWritten"] = requirement_artifacts_written or []
    package["humanApprovalFacts"] = human_approval_facts or []
    package["commits"] = []
    package["pullRequest"] = None
    package["changedFiles"] = [
        {
            "path": path,
            "kind": "run-artifact",
            "operation": "create",
            "requiresReview": path.endswith(".md") or path.endswith("review-gate.json"),
        }
        for path in (generated_files or [])
    ]
    mode = normalized_mode(context)
    package["humanReview"]["reviewerRoles"] = (
        ["product-manager", "pms-operator"] if mode == "pms-driven" else ["product-manager", "local-human-reviewer"]
    )
    schemas.validate_schema(schemas.RESULT_SCHEMA, package, "result")
    if write:
        schemas.write_json(paths.resolve_result_path(repo_root, workflow_run_id), package)
    return package


def pending_critical_questions(package: dict[str, Any]) -> list[dict[str, Any]]:
    questions = package.get("clarification", {}).get("questions")
    if not isinstance(questions, list):
        return []
    return [
        item for item in questions
        if isinstance(item, dict) and item.get("status") != "answered" and not str(item.get("answer") or "").strip()
    ]


def missing_decision_inputs(package: dict[str, Any]) -> list[str]:
    sufficiency = package.get("informationSufficiency")
    if not isinstance(sufficiency, dict):
        return ["信息充分性未生成"]
    missing = [
        str(item).strip()
        for item in sufficiency.get("missingDecisionInputs", [])
        if str(item).strip()
    ]
    if sufficiency.get("status") != "sufficient" and not missing:
        return ["信息充分性未达成"]
    return missing


def write_summary(repo_root: Path, workflow_run_id: str, package: dict[str, Any], status: str) -> None:
    _, summary_path = root_run_path(repo_root, workflow_run_id, "summary.md")
    recommendation = package.get("acceptanceRecommendation", {}).get("recommendation", "等待关键澄清")
    write_text(
        summary_path,
        "# 需求分析运行摘要\n\n"
        f"- 状态：`{status}`\n"
        f"- 需求：{package['prd']['title']}\n"
        f"- 接纳建议：`{recommendation}`\n"
        "- 摘要来源：由运行结果证据生成，不能替代正式需求分析产物。\n",
    )


def write_clarification_artifacts(
    repo_root: Path,
    workflow_run_id: str,
    package: dict[str, Any],
) -> dict[str, str]:
    artifact_status: dict[str, str] = {}
    for filename, content in (
        ("understanding.md", render_understanding(package)),
        ("clarification-candidate.md", render_clarification(package)),
        ("clarification-transcript.md", render_transcript(package)),
    ):
        _, path = run_report_path(repo_root, workflow_run_id, filename)
        write_text(path, content)
        artifact_status[filename.removesuffix(".md")] = "written"

    _, questions_path = run_report_path(repo_root, workflow_run_id, "clarification-questions.json")
    schemas.write_json(questions_path, {"questions": package["clarification"]["questions"]})
    artifact_status["clarification-questions"] = "written"
    return artifact_status


def write_full_analysis_artifacts(
    repo_root: Path,
    workflow_run_id: str,
    package: dict[str, Any],
    requirement_input: dict[str, Any],
) -> dict[str, str]:
    artifact_status: dict[str, str] = {}
    docs = candidate_documents(package, requirement_input)
    for filename, content in docs.items():
        _, path = run_report_path(repo_root, workflow_run_id, filename)
        write_text(path, content)
        artifact_status[filename.removesuffix(".md")] = "written"
    extra_json = {
        "clarification-questions.json": {"questions": package["clarification"]["questions"]},
        "workload-estimate.json": package["workload"],
        "acceptance-recommendation.json": package["acceptanceRecommendation"],
        "analysis-package.json": package,
    }
    for filename, data in extra_json.items():
        _, path = run_report_path(repo_root, workflow_run_id, filename)
        schemas.write_json(path, data)
        artifact_status[filename.removesuffix(".json")] = "written"
    _, transcript_path = run_report_path(repo_root, workflow_run_id, "clarification-transcript.md")
    write_text(transcript_path, render_transcript(package))
    artifact_status["clarification-transcript"] = "written"
    _, clarification_path = run_report_path(repo_root, workflow_run_id, "clarification-candidate.md")
    write_text(clarification_path, render_clarification(package))
    artifact_status["clarification-candidate"] = "written"
    _, understanding_path = run_report_path(repo_root, workflow_run_id, "understanding.md")
    write_text(understanding_path, render_understanding(package))
    artifact_status["understanding"] = "written"
    return artifact_status


def analyze_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    try:
        context_rel, context_path = resolve_context_path(repo_root, args.context)
        dependency_exit = dependency_preflight_exit(repo_root, context_rel, context_path, args.context)
        if dependency_exit is not None:
            return dependency_exit
        data = context_helpers.load_context(context_path)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [args.context])

    workflow_run_id = str(data["workflowRunId"])
    blockers: list[dict[str, Any]] = []
    gates: list[dict[str, Any]] = []
    artifact_status: dict[str, str] = {}

    try:
        command_name = getattr(args, "command", "")
        declaration_blockers = (
            understand_declaration_blockers(data, workflow_run_id)
            if command_name == "understand"
            else analyze_declaration_blockers(data, workflow_run_id)
        )
        if declaration_blockers:
            make_result(
                repo_root=repo_root,
                context=data,
                context_rel=context_rel,
                status="FAILED_BLOCKED",
                gates=[],
                blockers=declaration_blockers,
                artifact_status={},
                summary="需求分析写入声明不完整，未生成产物。",
                current_step="context-validation",
                next_actions=["补齐 outputExpectations 和 plannedWrites 后重新运行需求分析或澄清。"],
                generated_files=root_artifact_paths(workflow_run_id, ["result.json"]),
            )
            return 1

        requirement_input, input_evidence, input_blockers = read_requirement_input(repo_root, data)
        blockers.extend(input_blockers)
        _, input_path = run_report_path(repo_root, workflow_run_id, "input-evidence.json")
        schemas.write_json(input_path, input_evidence)
        artifact_status["input-evidence"] = "written"

        product_context, feature_coverage, architecture_context, implementation_scan = build_context_evidence(repo_root, workflow_run_id)
        for filename, payload in (
            ("product-context-evidence.json", product_context),
            ("feature-coverage-evidence.json", feature_coverage),
            ("architecture-context-evidence.json", architecture_context),
            ("implementation-scan-evidence.json", implementation_scan),
        ):
            _, path = run_report_path(repo_root, workflow_run_id, filename)
            schemas.write_json(path, payload)
            artifact_status[filename.removesuffix(".json")] = "written"

        asset_gate, asset_blockers, asset_report = asset_boundary.evaluate_planned_writes(
            data,
            allow_requirement_write_override=False,
        )
        asset_rel, asset_path = run_report_path(repo_root, workflow_run_id, "asset-boundary-gate.json")
        asset_gate["reportPath"] = asset_rel
        schemas.write_json(asset_path, asset_report)
        gates.append(asset_gate)
        blockers.extend(asset_blockers)

        if blockers or requirement_input is None:
            gate_rel, gate_path = run_report_path(repo_root, workflow_run_id, "artifact-generation-gate.json")
            gate = quality_gate("requirement-analysis-artifact-generation", "blocked", gate_rel, "需求分析候选产物生成被阻塞。")
            schemas.write_json(gate_path, {"gate": gate, "blockers": blockers})
            gates.append(gate)
            _, blockers_path = run_report_path(repo_root, workflow_run_id, "blockers.json")
            schemas.write_json(blockers_path, {"blockers": blockers})
            make_result(
                repo_root=repo_root,
                context=data,
                context_rel=context_rel,
                status="FAILED_BLOCKED",
                gates=gates,
                blockers=blockers,
                artifact_status={**artifact_status, "artifact-generation-gate": "blocked"},
                summary="需求分析被阻塞，无法形成可信接纳判断。",
                current_step="requirement-analysis",
                next_actions=["补齐需求输入或修复写入边界后重跑需求分析。"],
                generated_files=[
                    *run_artifact_paths(
                        workflow_run_id,
                        [
                            "input-evidence.json",
                            "product-context-evidence.json",
                            "feature-coverage-evidence.json",
                            "architecture-context-evidence.json",
                            "implementation-scan-evidence.json",
                            "asset-boundary-gate.json",
                            "artifact-generation-gate.json",
                            "blockers.json",
                        ],
                    ),
                    *root_artifact_paths(workflow_run_id, ["result.json"]),
                ],
            )
            return 1

        recorded_answers = read_recorded_answers(repo_root, workflow_run_id)
        clarification_package = build_clarification_package(
            context=data,
            context_rel=context_rel,
            requirement=requirement_input,
            feature_coverage=feature_coverage,
            architecture_context=architecture_context,
            implementation_scan=implementation_scan,
            answers=recorded_answers,
        )
        apply_recorded_answers(clarification_package, recorded_answers)
        artifact_status.update(write_clarification_artifacts(repo_root, workflow_run_id, clarification_package))

        pending_questions = pending_critical_questions(clarification_package)
        missing_inputs = missing_decision_inputs(clarification_package)
        understand_only = getattr(args, "command", "") == "understand"
        if pending_questions or missing_inputs or understand_only:
            if pending_questions or missing_inputs:
                remove_post_clarification_outputs(repo_root, workflow_run_id)
            gate_rel, gate_path = run_report_path(repo_root, workflow_run_id, "clarification-gate.json")
            gate_status = "blocked" if pending_questions or missing_inputs else "pending"
            gate_summary = (
                "存在影响接纳和成本判断的关键澄清问题，完整需求分析已暂停。"
                if pending_questions or missing_inputs
                else "已生成当前理解；understand 命令不生成完整需求分析候选。"
            )
            gate = quality_gate(
                "requirement-analysis-clarification",
                gate_status,
                gate_rel,
                gate_summary,
                blocking=False,
            )
            schemas.write_json(
                gate_path,
                {
                    "gate": gate,
                    "pendingQuestions": pending_questions,
                    "missingDecisionInputs": missing_inputs,
                    "clarificationAudit": clarification_package.get("clarificationAudit"),
                },
            )
            gates.append(gate)
            artifact_status["clarification-gate"] = gate_status
            _, blockers_path = run_report_path(repo_root, workflow_run_id, "blockers.json")
            schemas.write_json(blockers_path, {"blockers": []})
            write_summary(repo_root, workflow_run_id, clarification_package, "NEEDS_HUMAN_REVIEW")
            artifact_status["human-summary"] = "written"
            next_action = (
                pending_questions[0]["question"]
                if pending_questions
                else (missing_inputs[0] if missing_inputs else "运行 analyze 生成完整需求分析候选。")
            )
            result_summary = (
                "需求分析停在关键澄清阶段，等待用户或 PMS 回答后再生成 PRD、需求评估、工作量和接纳建议。"
                if pending_questions or missing_inputs
                else "已生成当前理解；如需完整需求分析候选，请运行 analyze。"
            )
            make_result(
                repo_root=repo_root,
                context=data,
                context_rel=context_rel,
                status="NEEDS_HUMAN_REVIEW",
                gates=gates,
                blockers=[],
                artifact_status=artifact_status,
                summary=result_summary,
                current_step="clarification-gate",
                next_actions=[next_action],
                generated_files=[
                    *run_artifact_paths(workflow_run_id, list(CLARIFICATION_OUTPUT_FILENAMES)),
                    *root_artifact_paths(workflow_run_id, ["summary.md", "result.json"]),
                ],
            )
            return 0

        clarification_gate_rel, clarification_gate_path = run_report_path(repo_root, workflow_run_id, "clarification-gate.json")
        clarification_gate = quality_gate(
            "requirement-analysis-clarification",
            "passed",
            clarification_gate_rel,
            "关键澄清已回答，可以生成完整需求分析候选。",
        )
        schemas.write_json(clarification_gate_path, {"gate": clarification_gate, "pendingQuestions": []})
        gates.append(clarification_gate)
        artifact_status["clarification-gate"] = "passed"

        recorded_answers = read_recorded_answers(repo_root, workflow_run_id)
        package = build_full_analysis_package(
            context=data,
            context_rel=context_rel,
            requirement=requirement_input,
            feature_coverage=feature_coverage,
            architecture_context=architecture_context,
            implementation_scan=implementation_scan,
            answers=recorded_answers,
        )
        apply_recorded_answers(package, recorded_answers)
        artifact_status.update(write_full_analysis_artifacts(repo_root, workflow_run_id, package, requirement_input))

        artifact_gate_rel, artifact_gate_path = run_report_path(repo_root, workflow_run_id, "artifact-generation-gate.json")
        artifact_gate = quality_gate(
            "requirement-analysis-artifact-generation",
            "passed",
            artifact_gate_rel,
            "完整需求分析候选产物已生成。",
        )
        schemas.write_json(artifact_gate_path, {"gate": artifact_gate, "candidateSources": FORMAL_CANDIDATES})
        gates.append(artifact_gate)
        artifact_status["artifact-generation-gate"] = "passed"

        write_plan = {
            "workflowRunId": workflow_run_id,
            "candidateOnly": True,
            "formalWritesAllowed": False,
            "candidateSources": FORMAL_CANDIDATES,
        }
        _, write_plan_path = run_report_path(repo_root, workflow_run_id, "write-plan.json")
        schemas.write_json(write_plan_path, write_plan)
        artifact_status["write-plan"] = "written"

        _, blockers_path = run_report_path(repo_root, workflow_run_id, "blockers.json")
        schemas.write_json(blockers_path, {"blockers": []})
        write_summary(repo_root, workflow_run_id, package, "NEEDS_HUMAN_REVIEW")
        artifact_status["human-summary"] = "written"

        make_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="NEEDS_HUMAN_REVIEW",
            gates=gates,
            blockers=[],
            artifact_status=artifact_status,
            summary="需求分析候选产物已生成，但本轮还没有写入 docs/requirement 草稿；如果目标是给用户或 PMS 评审 PRD 和评估文档，当前 agent 必须继续执行 draft-docs。",
            current_step="analysis-candidate-build",
            next_actions=[
                "继续生成 docs/requirement/<slug>/prd.md 和 evaluation.md 待评审草稿；如果当前 context 仍是 analysis/read-only，先把同一 workflowRunId 的 context 调整为 draft-docs 草稿写入上下文，补齐 draft-review-write、allowRequirementDraftWrite=true、docs 草稿边界和两个 docs 草稿写入清单，再运行 draft-docs。"
            ],
            generated_files=[
                *run_artifact_paths(workflow_run_id, list(ANALYZE_OUTPUT_FILENAMES)),
                *root_artifact_paths(workflow_run_id, ["summary.md", "result.json"]),
            ],
        )
        return 0
    except RunnerError as error:
        mapped = blocker(error.code, error.message, [context_rel])
        gate_rel, gate_path = run_report_path(repo_root, workflow_run_id, "artifact-generation-gate.json")
        gate = quality_gate("requirement-analysis-artifact-generation", "blocked", gate_rel, error.message)
        schemas.write_json(gate_path, {"gate": gate, "blockers": [mapped]})
        make_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="FAILED_BLOCKED",
            gates=[*gates, gate],
            blockers=[mapped],
            artifact_status={**artifact_status, "artifact-generation-gate": "blocked"},
            summary="需求分析 runtime 校验被阻塞。",
            current_step="requirement-analysis",
            next_actions=["修复阻塞项后重跑需求分析。"],
            generated_files=[
                *run_artifact_paths(workflow_run_id, ["artifact-generation-gate.json"]),
                *root_artifact_paths(workflow_run_id, ["result.json"]),
            ],
        )
        return 1


def candidate_path(repo_root: Path, workflow_run_id: str, name: str) -> Path:
    _, path = run_report_path(repo_root, workflow_run_id, name)
    return path


def candidate_sources_exist(repo_root: Path, workflow_run_id: str) -> list[str]:
    missing: list[str] = []
    for filename in FORMAL_CANDIDATES.values():
        if not candidate_path(repo_root, workflow_run_id, filename).is_file():
            missing.append(filename)
    return missing


def output_paths(context: dict[str, Any]) -> set[str]:
    paths_found: set[str] = set()
    for item in context.get("outputExpectations", []):
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            paths_found.add(item["path"].removeprefix("./"))
    return paths_found


def planned_write_paths(context: dict[str, Any]) -> set[str]:
    paths_found: set[str] = set()
    for item in context.get("plannedWrites", []):
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            paths_found.add(item["path"].removeprefix("./"))
    return paths_found


def planned_write_operations(context: dict[str, Any]) -> dict[str, str]:
    operations: dict[str, str] = {}
    for item in context.get("plannedWrites", []):
        if isinstance(item, dict) and isinstance(item.get("path"), str):
            operations[item["path"].removeprefix("./")] = str(item.get("operation", ""))
    return operations


def expected_analyze_paths(workflow_run_id: str) -> set[str]:
    base = f".nucleus/runs/{workflow_run_id}/requirement-analysis"
    return {
        *(f"{base}/{filename}" for filename in ANALYZE_OUTPUT_FILENAMES),
        f".nucleus/runs/{workflow_run_id}/summary.md",
        f".nucleus/runs/{workflow_run_id}/result.json",
    }


def expected_understand_paths(workflow_run_id: str) -> set[str]:
    base = f".nucleus/runs/{workflow_run_id}/requirement-analysis"
    return {
        *(f"{base}/{filename}" for filename in CLARIFICATION_OUTPUT_FILENAMES),
        f".nucleus/runs/{workflow_run_id}/summary.md",
        f".nucleus/runs/{workflow_run_id}/result.json",
    }


def analyze_declaration_blockers(context: dict[str, Any], workflow_run_id: str) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    if workflow.get("workflowId") != "requirement-analysis":
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "只有 requirement-analysis workflow 可以运行需求分析", ["workflow.workflowId"]))
    expected = expected_analyze_paths(workflow_run_id)
    outputs = output_paths(context)
    writes = planned_write_paths(context)
    if not expected.issubset(outputs):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "outputExpectations 未列齐需求分析候选阶段实际写入产物", sorted(expected - outputs)))
    if not expected.issubset(writes):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "plannedWrites 未列齐需求分析候选阶段实际写入产物", sorted(expected - writes)))
    return blockers


def understand_declaration_blockers(context: dict[str, Any], workflow_run_id: str) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    if workflow.get("workflowId") != "requirement-analysis":
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "只有 requirement-analysis workflow 可以运行需求澄清", ["workflow.workflowId"]))
    expected = expected_understand_paths(workflow_run_id)
    outputs = output_paths(context)
    writes = planned_write_paths(context)
    if not expected.issubset(outputs):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "outputExpectations 未列齐需求澄清阶段实际写入产物", sorted(expected - outputs)))
    if not expected.issubset(writes):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "plannedWrites 未列齐需求澄清阶段实际写入产物", sorted(expected - writes)))
    return blockers


def record_answer_declaration_blockers(context: dict[str, Any], workflow_run_id: str) -> list[dict[str, Any]]:
    base = f".nucleus/runs/{workflow_run_id}/requirement-analysis"
    expected = {
        f"{base}/clarification-answers.json",
        f"{base}/clarification-transcript.md",
        f"{base}/clarification-questions.json",
        f"{base}/clarification-candidate.md",
        f"{base}/analysis-package.json",
    }
    outputs = output_paths(context)
    writes = planned_write_paths(context)
    blockers: list[dict[str, Any]] = []
    if not expected.issubset(outputs):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "outputExpectations 未列齐澄清回答实际写入产物", sorted(expected - outputs)))
    if not expected.issubset(writes):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "plannedWrites 未列齐澄清回答实际写入产物", sorted(expected - writes)))
    return blockers


def ask_next_declaration_blockers(context: dict[str, Any], workflow_run_id: str) -> list[dict[str, Any]]:
    expected = {
        f".nucleus/runs/{workflow_run_id}/requirement-analysis/clarification-questions.json",
        f".nucleus/runs/{workflow_run_id}/result.json",
    }
    outputs = output_paths(context)
    writes = planned_write_paths(context)
    blockers: list[dict[str, Any]] = []
    if not expected.issubset(outputs):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "outputExpectations 未列齐下一轮澄清问题产物", sorted(expected - outputs)))
    if not expected.issubset(writes):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "plannedWrites 未列齐下一轮澄清问题产物", sorted(expected - writes)))
    return blockers


def formal_paths(context: dict[str, Any], package: dict[str, Any] | None = None) -> dict[str, str]:
    title = package["prd"]["title"] if package else "requirement-analysis"
    directory = requirement_dir(context, title)
    return {key: f"{directory}{filename}" for key, filename in FORMAL_FILES.items()}


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---\n"):
        return {}, text
    marker = "\n---\n"
    end = text.find(marker, 4)
    if end < 0:
        return {}, text
    metadata: dict[str, str] = {}
    for line in text[4:end].splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        metadata[key.strip()] = value.strip()
    return metadata, text[end + len(marker):]


def render_frontmatter(metadata: dict[str, str], body: str) -> str:
    lines = ["---", *(f"{key}: {value}" for key, value in metadata.items()), "---", ""]
    return "\n".join(lines) + body.lstrip()


def strip_draft_status_body_markers(body: str) -> str:
    lines = [
        line
        for line in body.splitlines()
        if not any(marker in line for marker in DRAFT_STATUS_BODY_MARKERS)
    ]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"


def draft_metadata(workflow_run_id: str, source_candidate: str) -> dict[str, str]:
    return {
        "status": "draft",
        "reviewState": "pending_review",
        "workflowRunId": workflow_run_id,
        "sourcePackage": source_candidate,
    }


def final_metadata(existing: dict[str, str], workflow_run_id: str) -> dict[str, str]:
    return {
        **existing,
        "status": "final",
        "reviewState": "accepted",
        "workflowRunId": workflow_run_id,
    }


def expected_draft_doc_paths(context: dict[str, Any], workflow_run_id: str, package: dict[str, Any]) -> set[str]:
    return {
        *formal_paths(context, package).values(),
        *run_artifact_paths(workflow_run_id, list(DRAFT_DOCS_OUTPUT_FILENAMES)),
        *root_artifact_paths(workflow_run_id, ["summary.md", "result.json"]),
    }


def draft_docs_blockers(context: dict[str, Any], repo_root: Path, workflow_run_id: str, package: dict[str, Any] | None) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    constraints = context.get("constraints") if isinstance(context.get("constraints"), dict) else {}
    requirement = context.get("requirement") if isinstance(context.get("requirement"), dict) else {}
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    boundaries = constraints.get("writeBoundaries") if isinstance(constraints.get("writeBoundaries"), dict) else {}
    mode = normalized_mode(context)
    policy = DRAFT_POLICIES_BY_MODE.get(mode)

    if workflow.get("workflowId") != "requirement-analysis":
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "只有 requirement-analysis workflow 可以写入需求分析草稿", ["workflow.workflowId"]))
    if workflow.get("workflowStep") != "draft-docs":
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "草稿写入必须处于 draft-docs 步骤", ["workflow.workflowStep"]))
    if constraints.get("allowRequirementDraftWrite") is not True:
        blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", "缺少 allowRequirementDraftWrite=true", ["constraints.allowRequirementDraftWrite"]))
    if policy is None:
        blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", "当前模式不允许写入需求分析评审草稿", ["mode"]))
    else:
        if requirement.get("writePolicy") != policy["writePolicy"]:
            blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", f"需求写入策略不是 {policy['writePolicy']}", ["requirement.writePolicy"]))
        if boundaries.get("docs/requirement/**") != policy["boundary"]:
            blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", f"docs/requirement/** 写入边界不是 {policy['boundary']}", ["constraints.writeBoundaries.docs/requirement/**"]))
    if package is None:
        blockers.append(blocker("RELATED_ASSET_MISSING", "缺少 analysis-package.json，无法生成需求分析草稿", ["analysis-package.json"]))
        return blockers

    expected = expected_draft_doc_paths(context, workflow_run_id, package)
    outputs = output_paths(context)
    writes = planned_write_paths(context)
    if not expected.issubset(outputs):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "outputExpectations 未列齐需求分析草稿写入产物", sorted(expected - outputs)))
    if not expected.issubset(writes):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "plannedWrites 未列齐需求分析草稿写入产物", sorted(expected - writes)))

    operations = planned_write_operations(context)
    for target in sorted(formal_paths(context, package).values()):
        operation = operations.get(target)
        if operation not in {"create", "update"}:
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "需求分析草稿 plannedWrites.operation 只能是 create 或 update", [target]))
            continue
        target_path = resolve_safe_relative(repo_root, target)
        if operation == "create" and target_path.exists():
            blockers.append(blocker("QUALITY_GATE_FAILED", "需求分析草稿已存在，create 会覆盖待评审内容", [target]))
        if operation == "update" and not target_path.exists():
            blockers.append(blocker("QUALITY_GATE_FAILED", "需求分析草稿不存在，update 缺少可更新对象", [target]))
        if operation == "update" and target_path.exists():
            metadata, _ = parse_frontmatter(target_path.read_text(encoding="utf-8", errors="replace"))
            if metadata.get("status") != "draft" or metadata.get("reviewState") != "pending_review":
                blockers.append(blocker("QUALITY_GATE_FAILED", "草稿写入只能更新 pending_review 草稿，不能覆盖已确认需求产物", [target]))
    return blockers


def finalize_blockers(context: dict[str, Any], repo_root: Path, workflow_run_id: str, package: dict[str, Any] | None) -> list[dict[str, Any]]:
    blockers: list[dict[str, Any]] = []
    constraints = context.get("constraints") if isinstance(context.get("constraints"), dict) else {}
    requirement = context.get("requirement") if isinstance(context.get("requirement"), dict) else {}
    workflow = context.get("workflow") if isinstance(context.get("workflow"), dict) else {}
    boundaries = constraints.get("writeBoundaries") if isinstance(constraints.get("writeBoundaries"), dict) else {}
    mode = normalized_mode(context)
    facts = context_approval_facts(context)
    policy = APPROVAL_POLICIES_BY_MODE.get(mode)
    if workflow.get("workflowId") != "requirement-analysis":
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "只有 requirement-analysis workflow 可以正式写入需求分析产物", ["workflow.workflowId"]))
    if workflow.get("workflowStep") != "finalize":
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "正式写入必须处于 finalize 步骤", ["workflow.workflowStep"]))
    if constraints.get("allowRequirementWrite") is not True:
        blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", "缺少 allowRequirementWrite=true", ["constraints.allowRequirementWrite"]))
    if policy is None:
        blockers.append(
            blocker(
                "HUMAN_APPROVAL_REQUIRED",
                "正式需求事实源写入只接受 PMS 授权；standalone-assistant 请保留候选产物并交由 PMS 或受控需求 workflow 接管。",
                ["mode"],
            )
        )
    else:
        if requirement.get("writePolicy") != policy["writePolicy"]:
            blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", f"需求写入策略不是 {policy['writePolicy']}", ["requirement.writePolicy"]))
        if boundaries.get("docs/requirement/**") != policy["boundary"]:
            blockers.append(blocker("HUMAN_APPROVAL_REQUIRED", f"docs/requirement/** 写入边界不是 {policy['boundary']}", ["constraints.writeBoundaries.docs/requirement/**"]))
    blockers.extend(approval_fact_blockers(context=context, repo_root=repo_root, workflow_run_id=workflow_run_id, facts=facts))
    expected = set(formal_paths(context, package).values()) if package else set()
    outputs = output_paths(context)
    writes = planned_write_paths(context)
    if expected and not expected.issubset(outputs):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "outputExpectations 未列齐正式需求分析产物 prd.md 和 evaluation.md", sorted(expected - outputs)))
    if expected and not expected.issubset(writes):
        blockers.append(blocker("COMMAND_POLICY_VIOLATION", "plannedWrites 未列齐正式需求分析产物 prd.md 和 evaluation.md", sorted(expected - writes)))
    operations = planned_write_operations(context)
    for target in sorted(expected):
        operation = operations.get(target)
        if operation != "update":
            blockers.append(blocker("COMMAND_POLICY_VIOLATION", "终稿确认只能 update 已有需求分析草稿", [target]))
            continue
        target_path = resolve_safe_relative(repo_root, target)
        if not target_path.exists():
            blockers.append(blocker("QUALITY_GATE_FAILED", "终稿确认缺少已有需求分析草稿", [target]))
            continue
        metadata, _ = parse_frontmatter(target_path.read_text(encoding="utf-8", errors="replace"))
        if metadata.get("status") != "draft" or metadata.get("reviewState") != "pending_review":
            blockers.append(blocker("QUALITY_GATE_FAILED", "终稿确认只能基于 pending_review 草稿", [target]))
    return blockers


def load_analysis_package(repo_root: Path, workflow_run_id: str) -> dict[str, Any] | None:
    path = candidate_path(repo_root, workflow_run_id, "analysis-package.json")
    if not path.is_file():
        return None
    data = schemas.load_json(path)
    schemas.validate_schema(CANDIDATE_SCHEMA, data, "requirement-analysis-package")
    return data


def draft_docs_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    try:
        context_rel, context_path = resolve_context_path(repo_root, args.context)
        dependency_exit = dependency_preflight_exit(repo_root, context_rel, context_path, args.context)
        if dependency_exit is not None:
            return dependency_exit
        data = context_helpers.load_context(context_path)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [args.context])

    workflow_run_id = str(data["workflowRunId"])
    gates: list[dict[str, Any]] = []
    package = load_analysis_package(repo_root, workflow_run_id)
    blockers = draft_docs_blockers(data, repo_root, workflow_run_id, package)
    gate_rel, gate_path = run_report_path(repo_root, workflow_run_id, "draft-docs-gate.json")

    if blockers or package is None:
        gate = quality_gate("requirement-analysis-draft-docs", "blocked", gate_rel, "需求分析评审草稿写入被阻塞。")
        schemas.write_json(gate_path, {"gate": gate, "blockers": blockers})
        gates.append(gate)
        _, blockers_path = run_report_path(repo_root, workflow_run_id, "blockers.json")
        schemas.write_json(blockers_path, {"blockers": blockers})
        make_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="FAILED_BLOCKED",
            gates=gates,
            blockers=blockers,
            artifact_status={"draft-docs-gate": "blocked"},
            summary="需求分析评审草稿写入被阻塞。",
            current_step="draft-docs",
            next_actions=["补齐 draft-docs 草稿写入上下文、候选包和写入声明后重新执行 draft-docs。"],
            generated_files=[
                *run_artifact_paths(workflow_run_id, ["draft-docs-gate.json", "blockers.json"]),
                *root_artifact_paths(workflow_run_id, ["result.json"]),
            ],
        )
        return 1

    paths_by_key = formal_paths(data, package)
    written = list(paths_by_key.values())
    requirement_input, _, _ = read_requirement_input(repo_root, data)
    rendered_docs = {
        "prd": render_prd(package, requirement_input or {"input": {"source": "本轮需求分析输入"}}),
        "evaluation": render_evaluation(package),
    }
    for key, target in paths_by_key.items():
        source_rel = paths.relative_run_path(workflow_run_id, "requirement-analysis/analysis-package.json")
        target_path = resolve_safe_relative(repo_root, target)
        write_text(target_path, render_frontmatter(draft_metadata(workflow_run_id, source_rel), rendered_docs[key]))

    write_plan = {
        "workflowRunId": workflow_run_id,
        "candidateOnly": False,
        "draftWritesAllowed": True,
        "formalWritesAllowed": False,
        "plannedWrites": written,
        "sourcePackage": paths.relative_run_path(workflow_run_id, "requirement-analysis/analysis-package.json"),
    }
    _, write_plan_path = run_report_path(repo_root, workflow_run_id, "write-plan.json")
    schemas.write_json(write_plan_path, write_plan)

    gate = quality_gate("requirement-analysis-draft-docs", "passed", gate_rel, "需求分析评审草稿已生成。")
    schemas.write_json(gate_path, {"gate": gate, "requirementDraftsWritten": written})
    gates.append(gate)

    review_rel, review_path = run_report_path(repo_root, workflow_run_id, "review-gate.json")
    review_gate = quality_gate(
        "requirement-analysis-review",
        "pending",
        review_rel,
        "需求分析草稿已生成；先按 `requirement-analysis-review.subagentPreReview` 调度子代理预审，材料可提交人工审查后再请求人工评审。",
        blocking=False,
    )
    schemas.write_json(review_path, {"gate": review_gate, "draftDocs": written})
    gates.append(review_gate)

    _, blockers_path = run_report_path(repo_root, workflow_run_id, "blockers.json")
    schemas.write_json(blockers_path, {"blockers": []})
    write_summary(repo_root, workflow_run_id, package, "NEEDS_HUMAN_REVIEW")

    make_result(
        repo_root=repo_root,
        context=data,
        context_rel=context_rel,
        status="NEEDS_HUMAN_REVIEW",
        gates=gates,
        blockers=[],
        artifact_status={
            "formal-prd": "draft-written",
            "formal-evaluation": "draft-written",
            "write-plan": "written",
            "draft-docs-gate": "passed",
            "review-gate": "pending-human-review",
            "blockers": "written",
            "human-summary": "written",
        },
        summary="需求分析评审草稿已写入 docs/requirement；先按 `requirement-analysis-review.subagentPreReview` 调度子代理预审，材料可提交人工审查后再请求人工评审。",
        current_step="draft-docs",
        next_actions=[
            "先按 `requirement-analysis-review.subagentPreReview` 调度子代理预审 prd.md、evaluation.md 和 analysis-package；材料可提交人工审查后，再请求人工评审结论；评审通过后再执行 finalize。"
        ],
        requirement_artifacts_written=written,
        generated_files=[
            *run_artifact_paths(workflow_run_id, list(DRAFT_DOCS_OUTPUT_FILENAMES)),
            *root_artifact_paths(workflow_run_id, ["summary.md", "result.json"]),
        ],
    )
    return 0


def finalize_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    try:
        context_rel, context_path = resolve_context_path(repo_root, args.context)
        dependency_exit = dependency_preflight_exit(repo_root, context_rel, context_path, args.context)
        if dependency_exit is not None:
            return dependency_exit
        data = context_helpers.load_context(context_path)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [args.context])

    workflow_run_id = str(data["workflowRunId"])
    gates: list[dict[str, Any]] = []
    artifact_status: dict[str, str] = {}
    package = load_analysis_package(repo_root, workflow_run_id)
    blockers = finalize_blockers(data, repo_root, workflow_run_id, package)
    gate_rel, gate_path = run_report_path(repo_root, workflow_run_id, "finalize-gate.json")

    if package is None:
        blockers.append(blocker("RELATED_ASSET_MISSING", "缺少 analysis-package.json，无法正式写入", ["analysis-package.json"]))

    if blockers or package is None:
        gate = quality_gate("requirement-analysis-finalize", "blocked", gate_rel, "正式需求产物写入被阻塞。")
        schemas.write_json(gate_path, {"gate": gate, "blockers": blockers})
        gates.append(gate)
        _, blockers_path = run_report_path(repo_root, workflow_run_id, "blockers.json")
        schemas.write_json(blockers_path, {"blockers": blockers})
        make_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="FAILED_BLOCKED",
                gates=gates,
                blockers=blockers,
                artifact_status={"finalize-gate": "blocked"},
            summary="需求分析正式写入被阻塞。",
            current_step="formal-write-finalize",
            next_actions=["补齐授权、评审和候选产物后重新执行 finalize。"],
            generated_files=[
                *run_artifact_paths(workflow_run_id, ["finalize-gate.json", "blockers.json"]),
                *root_artifact_paths(workflow_run_id, ["result.json"]),
            ],
        )
        return 1

    paths_by_key = formal_paths(data, package)
    written = list(paths_by_key.values())
    prospective_artifact_status = {
        **{f"formal-{key}": "written" for key in paths_by_key},
        "write-plan": "written",
        "finalize-gate": "passed",
        "blockers": "written",
        "human-summary": "written",
    }
    gate = quality_gate("requirement-analysis-finalize", "passed", gate_rel, "需求分析草稿已按授权确认为终稿。")
    try:
        prospective_result = make_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="SUCCEEDED",
            gates=[gate],
            blockers=[],
            artifact_status=prospective_artifact_status,
            summary="需求分析终稿已确认，后续可由产品经理决定是否接纳并进入需求设计。",
            current_step="formal-write-finalize",
            next_actions=["由产品经理或 PMS 做接纳决策；接纳后进入需求设计阶段。"],
            requirement_artifacts_written=written,
            human_approval_facts=context_approval_facts(data),
            generated_files=[
                *run_artifact_paths(workflow_run_id, ["write-plan.json", "finalize-gate.json", "blockers.json"]),
                *root_artifact_paths(workflow_run_id, ["summary.md", "result.json"]),
            ],
            write=False,
        )
    except RunnerError as error:
        mapped = blocker(error.code, error.message, [context_rel])
        gate = quality_gate("requirement-analysis-finalize", "blocked", gate_rel, "最终结果包校验失败，未写入正式需求产物。")
        schemas.write_json(gate_path, {"gate": gate, "blockers": [mapped]})
        make_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="FAILED_BLOCKED",
            gates=[gate],
            blockers=[mapped],
            artifact_status={"finalize-gate": "blocked"},
            summary="需求分析正式写入前的结果包校验失败。",
            current_step="formal-write-finalize",
            next_actions=["修复审批事实或结果包字段后重新执行 finalize。"],
            generated_files=[
                *run_artifact_paths(workflow_run_id, ["finalize-gate.json"]),
                *root_artifact_paths(workflow_run_id, ["result.json"]),
            ],
        )
        return 1

    for key, target in paths_by_key.items():
        target_path = resolve_safe_relative(repo_root, target)
        existing = target_path.read_text(encoding="utf-8")
        metadata, body = parse_frontmatter(existing)
        write_text(
            target_path,
            render_frontmatter(final_metadata(metadata, workflow_run_id), strip_draft_status_body_markers(body)),
        )
        artifact_status[f"formal-{key}"] = "written"

    write_plan = {
        "workflowRunId": workflow_run_id,
        "candidateOnly": False,
        "draftWritesAllowed": False,
        "formalWritesAllowed": True,
        "plannedWrites": written,
        "formalSources": written,
    }
    _, write_plan_path = run_report_path(repo_root, workflow_run_id, "write-plan.json")
    schemas.write_json(write_plan_path, write_plan)
    artifact_status["write-plan"] = "written"

    schemas.write_json(gate_path, {"gate": gate, "requirementArtifactsWritten": written})
    gates.append(gate)
    _, blockers_path = run_report_path(repo_root, workflow_run_id, "blockers.json")
    schemas.write_json(blockers_path, {"blockers": []})
    write_summary(repo_root, workflow_run_id, package, "SUCCEEDED")
    artifact_status["human-summary"] = "written"

    schemas.write_json(paths.resolve_result_path(repo_root, workflow_run_id), prospective_result)
    return 0


def ask_next_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    try:
        context_rel, context_path = resolve_context_path(repo_root, args.context)
        dependency_exit = dependency_preflight_exit(repo_root, context_rel, context_path, args.context)
        if dependency_exit is not None:
            return dependency_exit
        data = context_helpers.load_context(context_path)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [args.context])
    workflow_run_id = str(data["workflowRunId"])
    try:
        declaration_blockers = ask_next_declaration_blockers(data, workflow_run_id)
        if declaration_blockers:
            make_result(
                repo_root=repo_root,
                context=data,
                context_rel=context_rel,
                status="FAILED_BLOCKED",
                gates=[],
                blockers=declaration_blockers,
                artifact_status={},
                summary="下一轮澄清问题写入声明不完整，未生成问题文件。",
                current_step="clarification-gap-analysis",
                next_actions=["补齐 outputExpectations 和 plannedWrites 后重新生成下一轮澄清问题。"],
                generated_files=root_artifact_paths(workflow_run_id, ["result.json"]),
            )
            return 1

        requirement_input, _input_evidence, input_blockers = read_requirement_input(repo_root, data)
        if input_blockers or requirement_input is None:
            raise RunnerError("REQUIREMENT_INPUT_MISSING", "缺少需求输入，无法生成下一轮澄清问题。")
        _product_context, feature_coverage, architecture_context, implementation_scan = build_context_evidence(repo_root, workflow_run_id)
        package = build_clarification_package(
            context=data,
            context_rel=context_rel,
            requirement=requirement_input,
            feature_coverage=feature_coverage,
            architecture_context=architecture_context,
            implementation_scan=implementation_scan,
        )
        apply_recorded_answers(package, read_recorded_answers(repo_root, workflow_run_id))
        pending = pending_critical_questions(package)
        if not pending:
            options = [
                {
                    "id": "A",
                    "label": "继续生成结构化评估",
                    "description": "确认当前回答代表真实需求边界后，进入 analyze 生成满足度、工作量和接纳建议。",
                    "recommended": True,
                },
                {
                    "id": "B",
                    "label": "继续补充澄清",
                    "description": "如果还有未写清的产品事实，先补充回答再进入分析。",
                    "recommended": False,
                },
            ]
            question = {
                "workflowRunId": workflow_run_id,
                "mode": normalized_mode(data),
                "question": "关键澄清已闭合，可以运行 analyze 生成完整需求分析候选。",
                "why": "剩余关键缺口审计未发现待回答问题。",
                "recommendedAnswer": recommended_answer_from_options(options),
                "options": options,
                "recommendationRationale": "已无 pending 关键缺口，推荐继续生成结构化评估证据。",
                "answerMode": "single-choice-or-freeform",
                "sourceContextPath": context_rel,
                "status": "self-resolved",
            }
            questions = [question]
        else:
            question = {
                "workflowRunId": workflow_run_id,
                "mode": normalized_mode(data),
                **pending[0],
                "sourceContextPath": context_rel,
            }
            questions = [question]
        _, path = run_report_path(repo_root, workflow_run_id, "clarification-questions.json")
        schemas.write_json(path, {"questions": questions})
        make_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="NEEDS_HUMAN_REVIEW",
            gates=[],
            blockers=[],
            artifact_status={"clarification-questions": "written"},
            summary="已生成下一轮需求澄清问题，等待用户或 PMS 回答。",
            current_step="clarification-gap-analysis",
            next_actions=[str(question.get("question") or "等待回答下一轮澄清问题。")],
            generated_files=[
                paths.relative_run_path(workflow_run_id, "requirement-analysis/clarification-questions.json"),
                *root_artifact_paths(workflow_run_id, ["result.json"]),
            ],
        )
        print(json.dumps(question, ensure_ascii=False, indent=2))
        return 0
    except RunnerError as error:
        mapped = blocker(error.code, error.message, [context_rel])
        make_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="FAILED_BLOCKED",
            gates=[],
            blockers=[mapped],
            artifact_status={},
            summary="需求澄清问题生成被阻塞。",
            current_step="clarification-gap-analysis",
            next_actions=["修复阻塞项后重新生成澄清问题。"],
            generated_files=root_artifact_paths(workflow_run_id, ["result.json"]),
        )
        return 1


def record_answer_command(args: argparse.Namespace) -> int:
    repo_root, exit_code = safe_repo_or_stdout(args.repo_root)
    if repo_root is None:
        return int(exit_code)
    try:
        context_rel, context_path = resolve_context_path(repo_root, args.context)
        dependency_exit = dependency_preflight_exit(repo_root, context_rel, context_path, args.context)
        if dependency_exit is not None:
            return dependency_exit
        data = context_helpers.load_context(context_path)
    except RunnerError as error:
        return stdout_blocked_payload(error.code, error.message, [args.context])
    workflow_run_id = str(data["workflowRunId"])
    try:
        declaration_blockers = record_answer_declaration_blockers(data, workflow_run_id)
        if declaration_blockers:
            make_result(
                repo_root=repo_root,
                context=data,
                context_rel=context_rel,
                status="FAILED_BLOCKED",
                gates=[],
                blockers=declaration_blockers,
                artifact_status={},
                summary="需求澄清回答写入声明不完整，未记录回答。",
                current_step="clarification-gap-analysis",
                next_actions=["补齐 outputExpectations 和 plannedWrites 后重新记录澄清回答。"],
                generated_files=root_artifact_paths(workflow_run_id, ["result.json"]),
            )
            return 1

        question_item = current_pending_question_item(repo_root, workflow_run_id)
        question = str(question_item.get("question") or "人工澄清") if question_item is not None else "人工澄清"
        resolved_answer = resolve_option_answer(question_item, args.answer)
        answers = read_recorded_answers(repo_root, workflow_run_id)
        answer_fact = {
            "question": question,
            "answer": resolved_answer,
            "rawAnswer": args.answer,
            "source": "human",
            "contextPath": context_rel,
            "recordedAt": result.now_iso(),
        }
        if question_item is not None:
            for key in (
                "options",
                "recommendationRationale",
                "answerMode",
                "dimensionId",
                "pushUntil",
                "redFlags",
                "goodEnoughCriteria",
                "followUpPrompt",
                "riskDimensions",
                "designInputNeeded",
                "testInputNeeded",
                "minimumFactSlots",
                "challengePrompt",
                "disconfirmingEvidence",
                "alternativePathPrompt",
                "stopDepthGuidance",
            ):
                if key in question_item:
                    answer_fact[key] = question_item[key]
        answers.append(answer_fact)
        schemas.write_json(answer_store_path(repo_root, workflow_run_id), {"workflowRunId": workflow_run_id, "answers": answers})

        _, transcript_path = run_report_path(repo_root, workflow_run_id, "clarification-transcript.md")
        previous = transcript_path.read_text(encoding="utf-8") if transcript_path.is_file() else "# 澄清对话记录\n\n"
        write_text(transcript_path, f"{previous.rstrip()}\n\n- 人工回答：{resolved_answer}\n")

        package = load_analysis_package(repo_root, workflow_run_id)
        if package is not None:
            apply_recorded_answers(package, answers)
            if package.get("informationSufficiency", {}).get("status") != "sufficient":
                remove_post_clarification_outputs(repo_root, workflow_run_id)
            _, package_path = run_report_path(repo_root, workflow_run_id, "analysis-package.json")
            if package.get("informationSufficiency", {}).get("status") == "sufficient":
                schemas.write_json(package_path, package)
            _, questions_path = run_report_path(repo_root, workflow_run_id, "clarification-questions.json")
            schemas.write_json(questions_path, {"questions": package["clarification"]["questions"]})
            _, clarification_path = run_report_path(repo_root, workflow_run_id, "clarification-candidate.md")
            write_text(clarification_path, render_clarification(package))
        else:
            artifact_status: dict[str, str] = {"clarification-answers": "written"}
            gates: list[dict[str, Any]] = []
            blockers: list[dict[str, Any]] = []

            requirement_input, input_evidence, input_blockers = read_requirement_input(repo_root, data)
            blockers.extend(input_blockers)
            _, input_path = run_report_path(repo_root, workflow_run_id, "input-evidence.json")
            schemas.write_json(input_path, input_evidence)
            artifact_status["input-evidence"] = "written"

            product_context, feature_coverage, architecture_context, implementation_scan = build_context_evidence(repo_root, workflow_run_id)
            for filename, payload in (
                ("product-context-evidence.json", product_context),
                ("feature-coverage-evidence.json", feature_coverage),
                ("architecture-context-evidence.json", architecture_context),
                ("implementation-scan-evidence.json", implementation_scan),
            ):
                _, path = run_report_path(repo_root, workflow_run_id, filename)
                schemas.write_json(path, payload)
                artifact_status[filename.removesuffix(".json")] = "written"

            asset_gate, asset_blockers, asset_report = asset_boundary.evaluate_planned_writes(
                data,
                allow_requirement_write_override=False,
            )
            asset_rel, asset_path = run_report_path(repo_root, workflow_run_id, "asset-boundary-gate.json")
            asset_gate["reportPath"] = asset_rel
            schemas.write_json(asset_path, asset_report)
            gates.append(asset_gate)
            blockers.extend(asset_blockers)

            if blockers or requirement_input is None:
                _, blockers_path = run_report_path(repo_root, workflow_run_id, "blockers.json")
                schemas.write_json(blockers_path, {"blockers": blockers})
                make_result(
                    repo_root=repo_root,
                    context=data,
                    context_rel=context_rel,
                    status="FAILED_BLOCKED",
                    gates=gates,
                    blockers=blockers,
                    artifact_status=artifact_status,
                    summary="需求澄清回答已记录，但重新审计关键缺口时被阻塞。",
                    current_step="clarification-gap-analysis",
                    next_actions=["修复阻塞项后重新运行需求澄清或分析。"],
                    generated_files=[
                        *run_artifact_paths(
                            workflow_run_id,
                            [
                                "clarification-answers.json",
                                "clarification-transcript.md",
                                "input-evidence.json",
                                "product-context-evidence.json",
                                "feature-coverage-evidence.json",
                                "architecture-context-evidence.json",
                                "implementation-scan-evidence.json",
                                "asset-boundary-gate.json",
                                "blockers.json",
                            ],
                        ),
                        *root_artifact_paths(workflow_run_id, ["result.json"]),
                    ],
                )
                return 1

            package = build_clarification_package(
                context=data,
                context_rel=context_rel,
                requirement=requirement_input,
                feature_coverage=feature_coverage,
                architecture_context=architecture_context,
                implementation_scan=implementation_scan,
                answers=answers,
            )
            apply_recorded_answers(package, answers)
            artifact_status.update(write_clarification_artifacts(repo_root, workflow_run_id, package))

            pending_questions = pending_critical_questions(package)
            missing_inputs = missing_decision_inputs(package)
            gate_rel, gate_path = run_report_path(repo_root, workflow_run_id, "clarification-gate.json")
            gate_status = "blocked" if pending_questions or missing_inputs else "pending"
            gate_summary = (
                "回答已记录，仍存在影响接纳和成本判断的关键澄清问题。"
                if pending_questions or missing_inputs
                else "回答已记录，剩余关键缺口审计已闭合，等待运行 analyze 生成候选包。"
            )
            gate = quality_gate(
                "requirement-analysis-clarification",
                gate_status,
                gate_rel,
                gate_summary,
                blocking=False,
            )
            schemas.write_json(
                gate_path,
            {
                "gate": gate,
                "pendingQuestions": pending_questions,
                "missingDecisionInputs": missing_inputs,
                "clarificationAudit": package.get("clarificationAudit"),
            },
        )
            gates.append(gate)
            artifact_status["clarification-gate"] = gate_status
            _, blockers_path = run_report_path(repo_root, workflow_run_id, "blockers.json")
            schemas.write_json(blockers_path, {"blockers": []})
            write_summary(repo_root, workflow_run_id, package, "NEEDS_HUMAN_REVIEW")
            artifact_status["human-summary"] = "written"
            next_action = (
                pending_questions[0]["question"]
                if pending_questions
                else (missing_inputs[0] if missing_inputs else "运行 analyze 生成完整需求分析候选。")
            )
            result_summary = (
                "需求澄清回答已记录，并已重新审计剩余关键缺口；完整候选包仍未生成。"
                if pending_questions or missing_inputs
                else "需求澄清回答已记录，剩余关键缺口已闭合；下一步可运行 analyze 生成完整候选包。"
            )
            make_result(
                repo_root=repo_root,
                context=data,
                context_rel=context_rel,
                status="NEEDS_HUMAN_REVIEW",
                gates=gates,
                blockers=[],
                artifact_status=artifact_status,
                summary=result_summary,
                current_step="clarification-gate",
                next_actions=[next_action],
                generated_files=[
                    *run_artifact_paths(workflow_run_id, ["clarification-answers.json", *CLARIFICATION_OUTPUT_FILENAMES]),
                    *root_artifact_paths(workflow_run_id, ["summary.md", "result.json"]),
                ],
            )

        print(
            json.dumps(
                {"workflowRunId": workflow_run_id, "contextPath": context_rel, "recorded": True, "answerPath": f".nucleus/runs/{workflow_run_id}/requirement-analysis/clarification-answers.json"},
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    except RunnerError as error:
        mapped = blocker(error.code, error.message, [context_rel])
        make_result(
            repo_root=repo_root,
            context=data,
            context_rel=context_rel,
            status="FAILED_BLOCKED",
            gates=[],
            blockers=[mapped],
            artifact_status={},
            summary="需求澄清回答记录被阻塞。",
            current_step="clarification-gap-analysis",
            next_actions=["修复阻塞项后重新记录澄清回答。"],
            generated_files=root_artifact_paths(workflow_run_id, ["result.json"]),
        )
        return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate requirement analysis candidate and formal artifacts.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("understand", "analyze", "ask-next", "draft-docs", "finalize"):
        sub = subparsers.add_parser(command)
        sub.add_argument("--repo-root", required=True)
        sub.add_argument("--context", required=True)
    answer = subparsers.add_parser("record-answer")
    answer.add_argument("--repo-root", required=True)
    answer.add_argument("--context", required=True)
    answer.add_argument("--answer", required=True)
    subparsers.choices["understand"].set_defaults(func=analyze_command)
    subparsers.choices["analyze"].set_defaults(func=analyze_command)
    subparsers.choices["ask-next"].set_defaults(func=ask_next_command)
    subparsers.choices["draft-docs"].set_defaults(func=draft_docs_command)
    subparsers.choices["finalize"].set_defaults(func=finalize_command)
    answer.set_defaults(func=record_answer_command)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
