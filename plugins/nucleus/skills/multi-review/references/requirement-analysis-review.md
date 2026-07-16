# 需求分析评审

## 评审目标

检查需求分析产物是否足以支撑人工或 PMS 做接纳判断，同时确认它仍停留在需求语言和接纳建议阶段，没有越界到需求设计、特性拆解、开发计划、测试计划、源码或 PR。

## 必读输入

- 需求输入：PMS 需求 artifact、`docs/requirement/**/raw.md` 或 standalone problem statement。
- 主审草稿：`docs/requirement/**/prd.md` 和 `docs/requirement/**/evaluation.md`，这是面向产品 / 业务侧评审的人读正文。
- 过程候选与结构化证据：`understanding.md`、`clarification-candidate.md`、`workload-estimate.json`、`acceptance-recommendation.json`、`analysis-package.json`。`.ac` 下的 candidate 只能作为过程追溯，不是产品 / 业务侧主审正文。
- 上下文证据：`input-evidence.json`、`product-context-evidence.json`、`feature-coverage-evidence.json`、`architecture-context-evidence.json`、`implementation-scan-evidence.json`、`clarification-answers.json`。
- 写入和评审证据：`draft-docs-gate.json`、`review-gate.json`、`result.json`、`summary.md`。这些只能证明过程发生过，不能证明人工接纳或 PMS 状态。

## 检查重点

- 需求语言：PRD 是否描述“为什么做、解决什么问题、面向谁、验收什么”，没有写成技术方案、接口设计、数据表、权限码、开发任务或测试计划。
- 中文产品文档表达质量：PRD 和 evaluation 的 MD 正文不得暴露机器上下文路径、英文状态码、布尔值或枚举值，例如 `context.standalone.problemStatement`、`fit`、`medium`、`false`、`true`、`low`、`conditional-accept`、`sufficient`、`person-day`。这些只能留在 JSON 或 schema 中，面向产品 / 业务侧的正文必须渲染为中文。
- 正式 PRD 模板完整性：PRD 必须固定覆盖背景、目标用户、用户场景、功能范围、非目标、指标口径、权限入口、刷新 / 空态、验收标准和待确认事项；不能把问答过程中的“是”“对”“采纳推荐答案”当成关键澄清结论。
- 澄清质量：关键澄清是否基于仓库事实和用户目标；每次只推动一个会影响接纳、工作量、产品边界或外部依赖的关键问题。
- 上下文依据：满足度是否引用 `docs/features/**`、产品定位、架构文档或实现线索；未发现证据时是否如实记录缺口，而不是假设已有能力。
- 工作量依据：工作量是否覆盖需求继续澄清、技术穿刺、产品设计、技术设计、前后端、数据迁移、外部系统、权限部署、自测、验证、回归、发布观察等基线项，并给出乐观 / 常规 / 悲观估算和依据。
- 接纳建议：`accept`、`conditional-accept`、`defer`、`reject`、`needs-more-clarification` 只能是 JSON 枚举和候选建议 / 待评审结论；MD 正文必须写成“候选建议：条件接纳，需产品负责人评审确认后生效”这类中文表达，并说明理由、前置条件、决策风险和信息充分性，不能写成人工或 PMS 已接纳事实。
- 证据来源：`analysis-package.json` 的 `evidenceRefs` 只能引用当前 run 的事实证据；`summary.md`、`result.json`、候选文档和本 review report 不能作为人工审批、PMS 状态或接纳事实。

## 阻塞项

- 未读需求输入或产品 / 特性上下文。
- 缺关键澄清仍生成完整 PRD、工作量或接纳建议。
- PRD、评估或接纳建议越界到需求设计、特性拆解、开发计划、测试计划、源码或 PR。
- PRD 或 evaluation 正文出现机器上下文路径、英文状态码、英文枚举、布尔值、原始单位枚举，或直接复制问答口吻。
- PRD 缺少功能范围、指标口径、权限入口、刷新 / 空态、验收标准或待确认事项等正式产品评审模板要素。
- 满足度、工作量或接纳建议缺少可追溯依据。
- 用 `result.json`、`summary.md`、candidate、review report 或草稿文件声称人工评审通过、PMS 已批准、需求已接纳、可以进入需求设计。
- standalone 产物伪造 PMS 接纳、PMS 审批、正式写入或后续流程状态。

## 输出纪律

评审报告只能记录发现、风险、整改建议和复核结论。不得写“已接纳”“PMS 已批准”“人工评审通过”“可以进入需求设计”“可以开发”。

如果评审发现某个需求分析结论更准确地改变了接纳建议，应说明证据和影响，并要求回到需求分析候选或人工 / PMS 接纳节点；reviewer 不能直接批准需求进入设计链路。
