---
name: requirement-solution-design
description: Use when 已接纳或条件接纳的需求需要分析实现思路并形成评审后的需求实现方案。
---

# 需求方案设计

## 核心原则

方案思路被人明确选定前，只能提出方案候选；需求实现方案被评审通过前，不得进入 `requirement-decomposition`、特性拆解或开发准备。

<HARD-GATE>
未证明需求已 `accepted` 或 `conditional-accepted`，不得进入方案设计，必须 ALERT_AND_BLOCK。

未读取 PRD、`evaluation.md`、现有特性树、架构文档和可用代码事实，不得生成方案候选。

未读取 `evaluation.md` 的"需求尺寸"及父级 `requirement-design` 的设计深度，不得生成方案候选；需求尺寸和设计深度只决定方案交流深度，不代表人天、sprint、story points 或交付排期。

本阶段三个人审前 `subagentPreReview` 预审点统一按 `_shared/references/subagent-precheck-protocol.md` 执行：`requirement-solution-review`（呈现候选请求选择前）、`selected-approach-confirmation`（写选择事实前）、`implementation-solution-review`（请求实现方案评审通过前）。任一预审未取得"材料可提交人工审查"结论前，不得进入对应人审/确认点。

不得请求人工选择方案，除非 `requirement-solution-review.subagentPreReview` 已确认材料可提交人工审查。不得请求人工评审通过，除非 `implementation-solution-review.subagentPreReview` 已确认材料可提交人工审查。

缺少明确选定事实时，不得写 `selected-approach-evidence.json` 或 `implementation-solution-candidate.md`；推荐倾向不是授权，候选文件不是选择事实。

需求实现方案未评审通过时，不得进入产品子需求拆分、特性拆解、`feature-doc-design` 或开发准备。

本阶段只写 `.nucleus/runs/**/requirement-solution-design/**` 候选证据，不写正式 `docs/requirement/**`、`docs/features/**`、源码、测试、提交、推送、PR 或 PMS 状态。
</HARD-GATE>

## 使用边界

使用：需求已接纳或条件接纳，需要回答"怎么满足"；父级 `requirement-design` 编排方案设计阶段。
不使用：需求还在澄清/评估/接纳阶段；已进入拆分、开发准备、测试或代码实现；用户要求直接写研发计划、源码、PR 或推进 PMS。
只解决：产品能力和承载范围、方案未知数/依赖/影响/取舍/风险/验证策略、方案候选对话呈现与选定事实读取、需求实现方案候选和评审门禁。
不解决：不重新判断是否接纳、不替人选择方案、不做拆分或特性拆解、不把 Nucleus 写成 PMS 后端或独立服务。

## 启动后先做三个判断

1. **能否生成方案候选**：接纳事实、PRD、`evaluation.md`、需求尺寸、设计深度、特性树、架构和代码事实都已读取。
2. **能否写需求实现方案候选**：候选已通过 `requirement-solution-review` 预审并对话呈现，人的选择回复已通过 `selected-approach-confirmation` 预审。
3. **能否进入下游**：需求实现方案候选已评审通过，父级解锁 `requirement-decomposition`；本 Skill 自己不进入下游。

任何判断缺事实都停在当前节点并说明缺口；不得用 `.ac` 文件、review report、summary 或 `result.json` 制造人工选择、人工评审或 PMS 状态事实。

## Checklist

独立启动时，先为以下每项创建宿主 todo/task 并按顺序执行；由 `requirement-design` 编排调用时，以下项作为父级任务包的当前阶段子任务执行。`.ac` 文件只是镜像证据，不能替代宿主任务、人工选择、人工评审或 PMS 状态。

1. **验证入口事实**：读取 `.nucleus/context/<workflowRunId>.json`、需求目录和接纳证据；缺项 ALERT_AND_BLOCK。
2. **读取仓库事实**：PRD、`evaluation.md`、`docs/features/**/feature.md`、架构文档和可用代码事实；能从仓库答的不问用户。
3. **读取需求尺寸和设计深度**：尺寸来自 `evaluation.md`，深度来自父级；缺失或已变更时 STOP。
4. **复述方案问题**：说明要补齐的能力、承载范围、取舍和不可确认事实；猜测写成问题。
5. **必要时只问一个问题**：仍缺影响方案选择的输入时一次只问一个关键问题。
6. **生成方案候选证据**：按需求尺寸裁剪交流深度（参考 `references/solution-method.md`），写候选、取舍、风险、验证策略和推荐倾向。
7. **调度候选评审预审**：按 `_shared/references/subagent-precheck-protocol.md` 对 `requirement-solution-review` 执行预审。
8. **呈现候选并等待选择**：预审通过后按 `references/solution-presentation-format.md` 展示；未明确选定时 STOP。
9. **调度选择确认预审**：按预审协议对 `selected-approach-confirmation` 执行预审，复核选择事实明确、来源有效、在候选范围内。
10. **写需求实现方案候选**：预审通过后写 `selected-approach-evidence.json` 和 `implementation-solution-candidate.md`。
11. **调度实现方案预审**：按预审协议对 `implementation-solution-review` 执行预审。
12. **停在评审门禁**：预审通过后请求需求实现方案人工评审；评审通过前 STOP，通过后交回父级。

## 方案候选方法

生成候选按 `references/solution-method.md`（候选数量、权衡维度、压力场景）；呈现按 `references/solution-presentation-format.md`（结构、完整度评分、裁剪原则）。执行时：尺寸来自 `evaluation.md` 不得重算；小需求少候选大需求暴露真实取舍；只有一个合理思路不伪造多个；每个候选说明覆盖/不覆盖/取舍/影响/验证/风险/未确认事实。

## 选择与评审门禁

- 候选先通过 `requirement-solution-review` 预审，再向人呈现；只问一个明确问题：请选择思路或重做候选。
- 无明确回复前停在候选；推荐、沉默、文件生成、pending gate 或 review 报告都不是选择。
- 收到回复后先按 `selected-approach-confirmation` 预审，确认后才写 `selected-approach-evidence.json`。
- 实现方案输出后先按 `implementation-solution-review` 执行 `subagentPreReview` 预审，并取得"材料可提交人工审查"结论后才请求人工评审；评审通过前不解锁下游。
- standalone 只记录本地确认，不写 PMS 审批；`multi-review` 报告不等于人工选择或评审通过。

## 方案选择输出纪律

选择停点只服务于选择。预审确认后按 `references/solution-presentation-format.md` 输出候选、取舍、评分和选择问题。不展示 `.ac` 路径、JSON 文件名、状态码、校验结果或自证说明；这些只在用户主动要求查看时展示。

## 产物与写入边界

候选证据写入 `.nucleus/runs/<workflowRunId>/requirement-solution-design/`：`accepted-requirement-evidence.json`、`product-context-evidence.json`、`solution-candidates.json`、`solution-candidates.md`、`human-selection-reply.md`、`architecture-impact-candidate.md`、`solution-option-review-gate.json`、`selected-approach-evidence.json`、`implementation-solution-candidate.md`、`implementation-solution-review-gate.json`、`blockers.json`。

正式 `docs/requirement/<req-id-slug>/design.md` 只由父级在所有评审事实齐全后汇总写入。所有候选证据、review report、`summary.md` 和 `result.json` 只记录事实，不制造方案选择、人工评审或 PMS 状态事实。

## STOP 规则

- 需求未接纳、缺 PRD、缺 `evaluation.md`、缺需求尺寸或缺设计深度：STOP / ALERT_AND_BLOCK。
- 未读取特性树、架构文档或代码事实且会影响方案选择：STOP。
- 三个预审点（`requirement-solution-review`、`selected-approach-confirmation`、`implementation-solution-review`）任一未通过：STOP，按预审协议调度 reviewer，不得进入对应人审点或写下游证据。
- 候选已通过预审但未对话呈现：STOP，展示并等待选择。
- 未明确选定方案思路：STOP，不得写选择事实或实现方案。
- 需求实现方案未评审通过：STOP，不得进入拆分、拆解或 `feature-doc-design`。
- 用户要求写研发计划、源码、测试、PR 或 PMS 状态：STOP，属于后续 workflow 或外部流程。

## Runtime

当前 Skill 以 workflow contract、模板、schema 和 validator 约束 agent 行为。若后续补确定性 runtime，只能服务上述门禁和证据生成，不得扩大写入边界。
