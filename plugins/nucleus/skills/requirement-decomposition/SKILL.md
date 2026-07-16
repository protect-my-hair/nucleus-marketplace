---
name: requirement-decomposition
description: Use when 已选需求实现方案需要拆成产品子需求和当前产品特性拆解输入。
---

# 需求分解

## 核心原则

需求分解 input 只校验已选方案和需求实现方案 artifact 是否存在且完成；产品子需求拆分和当前产品特性拆解方案的评审属于本阶段 output gate，未通过时不能输出正式特性拆解结果；特性拆解方案评审通过后，不得追加最终拆解二次确认。

本 Skill 是 `requirement-design` 的内部阶段能力，只负责把已选方案和需求实现方案分解成产品子需求、当前产品特性影响和 `feature-doc-design` 输入。它不写正式特性文档，不开发，不测试，不提交，不创建 PR，也不推进 PMS 状态。

<HARD-GATE>
未读取已选方案和需求实现方案 artifact，不得进入需求分解，必须 ALERT_AND_BLOCK。

未读取现有 `docs/features/**/feature.md`，不得声明新增、修改、删除或不变的特性影响。

跨产品需求未完成产品子需求拆分评审，不得拆当前产品特性。

产品子需求拆分评审或特性拆解方案评审请求发给人之前，必须先按对应 `subagentPreReview` 调度独立 reviewer 子代理；未取得“材料可提交人工审查”预审结论时，不得请求人工评审通过。

当前产品特性拆解方案和计划未评审通过，不得输出正式特性拆解结果。

特性拆解结果不得写 `docs/features/**`，不得进入开发准备。

新增或修改特性缺少特性四段式设计输入时，不得移交 `feature-doc-design`。四段式输入必须覆盖 `feature.md`、`technical-design.md`、`data-model.md` 和 `business-flow.md`。

本阶段不得生成开发计划、测试计划、源码变更、测试代码、提交、推送、PR 或 PMS 状态推进。
</HARD-GATE>

## 什么时候使用

当需求实现方案已经被选定，并且需要拆成产品子需求和当前产品特性拆解输入时使用。

不要在以下情况使用：

- 方案还只是思路候选，或用户仍在比较方案。
- 已选方案或需求实现方案 artifact 缺失。
- 用户要求写正式 `feature.md`、研发计划、测试计划或代码。
- 用户要求 Nucleus 作为 PMS 后端、PMS 下游工具或独立 Agent 服务推进状态。

## 本阶段只做什么

- 验证已选方案和需求实现方案 artifact。
- 读取 `docs/features/**/feature.md` 和必要的特性上下文。
- 判断需求是否跨产品；跨产品时先拆产品子需求并等待评审。
- 输出当前产品特性拆解方案和计划，并等待评审。
- 在特性拆解方案评审通过后，输出正式特性拆解结果和 `feature-doc-design` 输入。
- 按需调用 `multi-review` 检查完整性、一致性、越界和证据风险。

## 本阶段不做什么

- 不重新选择方案，不重新判断需求是否接纳。
- 不替 `requirement-design` 编排整个需求设计任务包。
- 不替人评审产品子需求拆分或特性拆解方案。
- 不把按钮、字段、表、接口或操作步骤当成 feature。
- 不把四段式设计输入当作正式 `docs/features/**` 文档写入。
- 不写正式 `docs/requirement/**`。

## 行为步骤

1. 验证入口事实。
   - 读取 `.nucleus/context/<workflowRunId>.json`、已选方案和需求实现方案 artifact。
   - 记录后续 output gate 需要引用的人工事实字段，但不把上游评审是否文件化作为本阶段 input 阻塞。
   - 缺少真实依赖时必须 `ALERT_AND_BLOCK`。

2. 读取产品和特性事实。
   - 读取相关 `docs/features/**/feature.md`。
   - 必要时读取 feature group 的 `technical-design.md`、`data-model.md`、`business-flow.md`。
   - 能从仓库事实判断的特性放置，不得问用户。

3. 处理跨产品子需求。
   - 跨产品时，输出产品子需求拆分候选，说明每个产品承担的子需求、边界、依赖、协作点和风险。
   - 输出后必须停在产品子需求拆分评审；评审通过前不得拆当前产品特性。
   - 不跨产品时，记录跳过原因和证据，不能静默跳过。

4. 输出当前产品特性拆解方案和计划。
   - 基于当前产品子需求或非跨产品需求，分析拟新增、修改、删除和保持不变的特性。
   - 每个拟影响特性都必须说明目标 feature path、拆解理由、依赖关系、优先级和后续 `feature-doc-design` 输入。
   - 每个新增或修改特性都必须提供四段式设计输入。
   - 计划只说明特性拆解方案，不写正式特性文档，不写开发任务。

5. 停在特性拆解方案评审。
   - 特性拆解方案和计划输出后，review gate 只能是 pending 或 blocked。
   - 评审通过前不得输出正式特性拆解结果，不得移交 `feature-doc-design`。

6. 输出正式特性拆解结果。
   - 只有特性拆解方案和计划评审通过后，才输出正式特性拆解结果。
   - 按新增、修改、删除、不变分类说明特性影响、feature path、层级、产品能力摘要、放置理由、需要调整的文档和评审责任。
   - 输出依赖、优先级和给 `feature-doc-design` 的四段式输入。
   - 输出后仍不得写 `docs/features/**`；后续正式特性文档由 `feature-doc-design` 处理。

## STOP 规则

- 没有已选方案或需求实现方案 artifact：`ALERT_AND_BLOCK`，不得进入产品子需求或特性拆解。
- 跨产品需求缺产品子需求拆分评审：STOP，不得拆当前产品特性。
- 特性拆解方案和计划未评审通过：STOP，不得输出正式特性拆解结果。
- 目标 feature path 不确定：STOP，只问一个最影响放置的产品能力问题。
- 新增或修改特性缺少四段式设计输入：STOP，不得移交 `feature-doc-design`。
- 用户要求直接写 `feature.md`：STOP，说明正式特性文档由 `feature-doc-design` 处理。
- 用户要求开发计划或测试计划：STOP，说明该内容属于后续开发准备或测试 workflow。
- 特性拆解方案评审通过后，不得再停住要求“最终拆解评审通过”；正式拆解结果是已评审计划的展开和移交输入。

## 反模式

| 反模式 | 为什么错 | 修正 |
|---|---|---|
| “方案候选里推荐 A，所以按 A 分解” | 没有方案选定事实 | 先等待明确方案选择 |
| “跨产品需求先拆当前产品 feature” | 绕过产品子需求边界 | 先拆产品子需求并评审 |
| “特性拆解方案很清楚，直接出最终分解” | 绕过特性拆解方案评审 | 先输出计划并等待评审 |
| “新增一个按钮特性” | 把界面元素当产品能力 | 回到 L4 feature 语言 |
| “直接更新 feature.md 如下” | 越界写特性树 | 输出 `feature-doc-design` 输入 |
| “四段式输入就是正式 feature.md” | 候选输入被偷换成正式特性文档 | 保持候选输入，不直接写 `docs/features/**` |
| `result.json` / `summary.md` 写“已批准” | 机器证据制造审批事实 | 只记录真实对话、PMS 或人工评审事实 |

## 产物与证据

候选证据写入 `.nucleus/runs/<workflowRunId>/requirement-decomposition/`，包括已选方案证据、特性树证据、产品子需求拆分、特性拆解方案、拆解候选、特性影响、`feature-doc-design-input.json`、review gate 和 blockers。

`product-sub-requirements.*`、`feature-decomposition-plan.*`、`decomposition-candidate.*`、`feature-doc-design-input.json`、`result.json`、`summary.md` 和 review report 都只能记录事实或发现，不能制造产品子需求拆分评审、特性拆解方案评审、人工批准或 PMS 状态事实。

正式需求设计文档只由父级 `requirement-design` 在所有评审事实齐全后写入 `docs/requirement/<req-id-slug>/design.md`。正式 `docs/features/**` 调整由 `feature-doc-design` 读取本 Skill 的拆解结果和输入后再生成。

## 方法参考

- `references/decomposition-boundary.md`：阶段边界、评审事实和越界行为。
- `references/decomposition-method.md`：跨产品拆分、feature path 放置、四段式输入规格和压力场景。

## Runtime

当前 Skill 以 workflow contract、模板、schema 和 validator 约束 agent 行为。若后续补确定性 runtime，runtime 只能服务上述门禁和证据生成，不得扩大本阶段写入边界。
