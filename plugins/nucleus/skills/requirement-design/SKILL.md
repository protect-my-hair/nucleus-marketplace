---
name: requirement-design
description: Use when 已接纳或条件接纳的需求需要进入需求设计编排。
---

# 需求设计

> 前置：使用本 Skill 前，先按 `using-nucleus` 完成 Nucleus 入口识别（Claude Code 会话由插件 SessionStart hook 自动注入该纪律）。

## 核心原则

需求设计是已接纳需求的编排 Skill：它保留任务纪律、人工门禁和写入边界，具体设计深度、写作方法和压力场景下沉到 references / assets。

<HARD-GATE>
- 未证明需求已接纳 / 条件接纳、未读取 PRD / 需求分析 / 接纳事实、或当前任务缺少人工选择 / 人工评审 / 复核事实时，不得解锁下游任务。
- 未创建宿主 todo/task 任务列表，不得调用 `requirement-solution-design`、`requirement-decomposition`、`multi-review` 或 `feature-doc-design`。
- 未读取 `docs/requirement/<req-id-slug>/evaluation.md` 的"需求尺寸"，不得选择 XS/S/M/L/XL 设计模板或生成方案候选；需求尺寸只决定设计规模、设计深度、方案交流深度、候选数量和人工门禁强度，不得换算成人天、sprint、story points 或交付排期。
- 方案候选未在对话中呈现并被明确选定，不得生成需求实现方案。
- 需求实现方案未按需求尺寸要求完成评审或复核，不得进入产品子需求拆分、当前产品特性拆解、`feature-doc-design` 或开发准备。
- 所有人工评审请求发出前，必须先完成 `_shared/references/subagent-precheck-protocol.md` 规定的 `subagentPreReview` 子代理预审；未取得"材料可提交人工审查"结论时，不得询问用户"是否评审通过"。
- 产品子需求拆分、架构风险或特性拆解方案缺少对应尺寸要求的评审 / 复核 / 跳过事实时，不得进入下游任务。
- 特性拆解方案评审通过后，不得再追加"最终拆解结果"二次人工确认；最终拆解结果、`feature-doc-design` 输入和正式 `design.md` 是已评审方案的收口产物。
- 正式 `design.md` 必须是需求设计说明书，不得写成会话记录、候选方案流水账、评审事实清单或 `.ac` 过程证据汇编。
- 本阶段不得写源码、测试、开发计划、PR/MR，不得直接写 `docs/features/**`，不得推进 PMS 状态。
</HARD-GATE>

## Checklist

启动本 Skill 后，必须先为以下每一项创建宿主 todo/task，并按顺序执行；Codex 使用计划 / 任务工具，Claude Code 使用 TodoWrite 或等价宿主 todo。每完成、阻塞或等待一项都必须逐项更新状态。`.nucleus/runs/<workflowRunId>/requirement-design/tasks.json` 和 `tasks.md` 只是镜像证据，不能替代宿主任务、人工选择、人工评审或 PMS 状态。

1. **读取需求事实**：读取 PRD、需求分析、`evaluation.md`、接纳事实和需求目录；缺接纳事实时 `ALERT_AND_BLOCK`。
2. **建立宿主任务列表**：把本 Checklist 同步成当前会话的宿主 todo/task；未同步前不得调用下游 Skill。
3. **读取需求尺寸并选择模板**：读取 `evaluation.md` 的"需求尺寸"，按 `references/design-depth-by-size.md` 选择对应尺寸模板；缺尺寸、低置信或事实变更时 STOP。
4. **生成方案候选**：调用 `requirement-solution-design` 按需求尺寸和设计深度生成；XS 不伪造候选，S 以主方案为主，M/L 强制 2-3 个候选，XL 只产出方向和验证计划。
5. **呈现方案并等待选择**：在对话中呈现候选、取舍和推荐理由，遵循 `_shared/references/interaction-format.md` 的选择型格式（含完整度评分和选错代价）；缺明确选择时 STOP。
6. **生成需求实现方案**：只基于已选方案生成；方案选定后只复核设计深度，不重算需求尺寸。
7. **完成人审前预审和尺寸化方案评审**：按 `_shared/references/subagent-precheck-protocol.md` 调度独立 reviewer 子代理并记录 `subagentPreReview`；确认材料可提交人工审查后，再按尺寸等待轻量复核、人工评审、架构风险评审或 discovery / spike 评审。
8. **生成产品子需求拆分**：仅在方案评审通过后执行；非跨产品必须记录跳过事实。
9. **完成尺寸化子需求评审**：XS/S 可记录非跨产品跳过事实，M 保持子需求复核，L 必须覆盖子需求和架构风险评审，XL 停在能力域拆分或 spike 评审。
10. **生成特性拆解方案和计划**：所有尺寸都必须有特性归属 / 特性拆解；XS/S 可压缩，M/L 必须完整四段式，XL 只到能力域和拆分计划。
11. **完成尺寸化特性拆解评审**：XS/S 做轻量复核，M/L 做特性拆解方案评审，XL 记录不得直接进入 feature-doc-design 的阻塞事实；缺事实时 STOP。
12. **输出最终拆解结果**：基于已评审方案输出需求到特性的拆解结果和 `feature-doc-design` 输入，不再发起同口径二次确认。
13. **写入设计文档并移交**：按 `references/design-writing-method.md` 和选定尺寸模板写入正式 `docs/requirement/<req-id-slug>/design.md`；XL 只移交 discovery / spike / 子需求拆分输入，不得移交开发准备。

## 什么时候使用

需求处于 `accepted` 或 `conditional-accepted`，且需推进方案设计、方案评审、产品子需求拆分和特性拆解时使用。不要用于：需求尚未接纳或仍在澄清 / 满足度评估 / 工作量评估 / 接纳建议阶段；已进入单特性设计、特性开发、测试生成、缺陷修复或交付收口阶段；用户只要求普通 coding task。

## 编排职责

本 Skill 负责：建立需求级宿主 todo/task 列表并逐项更新状态；读取需求分析写入的"需求尺寸"并用它选择设计模板、设计规模、设计深度、方案交流深度、候选数量和人工门禁；路由 `requirement-solution-design`、`requirement-decomposition`、`multi-review`、`feature-doc-design` 但不替它们生成领域内容；在方案选择、需求实现方案评审、产品子需求评审、特性拆解方案评审处真实停住，停点前先按 `_shared/references/subagent-precheck-protocol.md` 完成子代理预审再把材料交给人；对话停点只呈现需人判断的问题、选项、取舍和推荐理由，不把 `.ac` 路径、状态码、校验结果或自证说明拼进问答；将已评审方案、产品子需求和特性拆解收敛为一个正式 `design.md`。

本 Skill 不负责：重新判断需求是否接纳或重算需求尺寸；替人选择方案、评审方案、批准拆解、审查 PR、合并或发布；把需求尺寸 / 设计规模 / 设计深度换算成人天、story points、sprint 或交付排期；把 Nucleus 写成 PMS 后端、PMS 下游工具或独立 Agent 服务。

## 参考资料

- `references/design-depth-by-size.md`：需求尺寸到设计模板、设计规模、设计深度、候选数量和门禁强度的映射。
- `references/design-writing-method.md`：正式 `design.md` 的写作方法、章节职责和禁止写法。
- `references/task-orchestration.md`：编排边界、下游 Skill 路由和 runtime 责任。
- `references/blocker-matrix.md`：常见阻塞项与处理策略。
- `references/pressure-scenarios.md`：验证本 Skill 能否阻止越权、伪造人工事实和流水账正文。
- `references/red-flags.md`：完整红旗清单与处理方式。
- `_shared/references/subagent-precheck-protocol.md`：人审前子代理预审协议。
- `_shared/references/interaction-format.md`：人机交互格式（含选择型完整度评分和选错代价）。
- `assets/{xs,s,m,l}-design-template.md`、`assets/xl-discovery-template.md`：不同需求尺寸的正式 `design.md` 模板。

## STOP 规则

- 需求未接纳 / 条件接纳，或未读取 PRD、需求分析、`evaluation.md`、接纳事实：`ALERT_AND_BLOCK`。
- `evaluation.md` 缺"需求尺寸"，或尺寸低置信无补充事实，或需求分析终稿后事实变化：STOP，回到需求分析补齐 / 复核尺寸，不得生成方案候选。
- 需求尺寸、设计规模或设计深度被换算成人天、sprint、story points 或交付排期：`ALERT_AND_BLOCK`。
- 没有按需求尺寸选择对应模板：STOP，不得写正式 `design.md`。
- 方案候选未在对话中呈现，或方案未明确选定：STOP，不得用文件代替人判断、不得生成需求实现方案。
- 需求实现方案未按尺寸完成评审 / 复核：STOP，不得进入需求分解。
- 跨产品子需求拆分未评审：STOP，不得拆当前产品特性。
- L 需求缺架构风险评审：STOP，不得写深设计终稿。
- XL 需求试图直接进入完整设计、`feature-doc-design`、开发准备或源码实现：STOP，只能收口 discovery / spike / 拆分计划。
- 特性拆解方案和计划未评审：STOP，不得输出最终拆解结果。
- 特性拆解方案已评审通过后又要求"最终拆解结果评审"：STOP，取消二次确认，直接收口写入 `design.md` 和移交输入。
- 正式 `design.md` 出现候选流水、用户回复、评审事实清单或 `.ac` 路径堆砌：STOP，按正式设计说明书重写。
- 正式 `design.md` 缺背景目标、交付场景、概要设计、业务流程、数据流、实现原理、特性拆解、规格或测试要求任一主线：STOP，补齐后才能移交。
- `summary.md`、`result.json`、candidate JSON 或 review report 被当成人工事实：`ALERT_AND_BLOCK`。
- 用户要求直接写开发计划、测试、源码或 PR：STOP，交给后续 workflow。

## 红旗

最关键三条：候选已生成不等于已选定（停住等明确选择）；multi-review 通过不等于人工评审通过（review report 只提供发现和复核证据）；XS/S 不能跳过特性拆解（补压缩特性归属和四段式输入）。完整清单见 `references/red-flags.md`。

## 产物与 Runtime

任务清单写入 `.nucleus/runs/<workflowRunId>/requirement-design/` 下的 `tasks.json`、`tasks.md`、`design-size-evidence.json`；正式需求设计文档只允许写 `docs/requirement/<req-id-slug>/design.md`。

正式写入必须同时满足：方案已选定、需求实现方案已完成对应 `subagentPreReview` 且材料可提交人工审查后的评审事实、产品子需求拆分已完成对应预审后的评审事实或有非跨产品跳过事实、特性拆解方案已完成对应预审后的评审事实、`constraints.allowRequirementWrite=true`、`requirement.writePolicy=pms-authorized-write` 或 standalone 本地用户明确授权。不得把"最终拆解结果评审"作为额外前置条件。

Runtime 只能生成或校验 task list 和尺寸化设计 profile，不得生成方案内容、执行评审、写正式需求文档、写 `docs/features/**`、写源码、写测试、提交、创建 PR/MR 或推进 PMS 状态。
