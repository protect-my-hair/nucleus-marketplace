# 需求方案设计边界

本 reference 只说明阶段边界，候选数量、权衡维度、呈现格式和压力场景见 `solution-method.md`。

- 起点是需求已接纳或条件接纳；本阶段不重新判断需求是否接纳。
- 需求尺寸来自 `evaluation.md`，只决定方案交流深度，不代表人天、sprint、story points 或排期。
- 本 Skill 只负责方案候选、方案选择证据读取、需求实现方案候选和评审门禁。
- 方案候选生成后，必须先按 `requirement-solution-review` 的 `subagentPreReview` 调度独立 reviewer 子代理；只有预审结论明确“材料可提交人工审查后”，才能在对话中呈现并请求选择。
- 方案推荐不是授权；只有开发人员、技术负责人、PMS 评审或 standalone 本地用户的明确回复才是选择事实。
- `solution-candidates.json`、`result.json`、`summary.md`、候选文件和 review report 只能记录事实或发现，不能制造方案选择、人工评审或 PMS 状态事实。
- 可调用 `multi-review` 做方案设计独立审查，但 review report 不替代明确选择或评审通过事实。
- 方案思路明确选定后，必须先按 `selected-approach-confirmation` 的 `subagentPreReview` 预审选择事实；只有预审结论明确“材料可提交人工审查后”，才能落地选择证据和 `implementation-solution-candidate.md`。
- 需求实现方案候选落地后，必须先按 `subagentPreReview` 调度独立 reviewer 子代理；只有预审结论明确“材料可提交人工审查后”，才能把材料提交人工审查，预审前不得请求人工评审。
- 需求实现方案评审通过后，父级 `requirement-design` 才能解锁 `requirement-decomposition`。
- 本 Skill 不写正式 `docs/requirement/**`；正式需求设计文档由父级 `requirement-design` 汇总写入 `docs/requirement/<req-id-slug>/design.md`。
- 本 Skill 不写 `docs/features/**`、开发计划、测试计划、源码、测试、提交、推送、PR 或 PMS 状态。
