# 需求分解边界

- 起点是已选方案和需求实现方案 artifact 存在且完成；上游评审事实不得作为本阶段 input 硬门禁。
- 跨产品需求必须先拆产品子需求，并先按 `subagentPreReview` 完成子代理预审；材料可提交人工审查后，再完成产品子需求拆分评审。
- 不跨产品时必须记录跳过原因，不能静默跳过产品范围判断。
- 当前产品特性拆解前，必须先输出特性拆解方案和计划，并先按 `subagentPreReview` 完成子代理预审；材料可提交人工审查后，再完成人工评审。
- 分解输出必须使用产品能力和 L1 / L2 / L3 / L4 特性树语言。
- 特性拆解结果只作为后续 `feature-doc-design` 输入，不得直接写正式 `docs/features/**`。
- 由 `requirement-design` 编排调用时，本 Skill 只负责产品子需求拆分、当前产品特性拆解方案、拆解结果候选和 `feature-doc-design` 输入，不负责推进整个需求设计 task list。
- `result.json`、`summary.md`、候选文件和 review report 只能记录事实或发现，不能制造产品子需求拆分评审、特性拆解方案评审或 PMS 状态事实。
- 特性拆解方案评审通过后，不再追加最终拆解二次确认；拆解结果候选和 `feature-doc-design` 输入是本阶段已评审方案的收口产物。
- 可调用 `multi-review` 做需求分解独立审查，但 review report 不替代产品负责人、技术负责人、PMS 或 standalone 用户的人工评审事实。
- 特性拆解方案未被确认前，不得输出正式拆解结果，不得进入代码实现，不得建立正式需求到特性映射，不得计入测试覆盖率。
- 本 Skill 只输出 feature adjustment 输入，不直接写 `docs/features/**`。
- 本 Skill 不写正式 `docs/requirement/**`；正式需求设计文档由父级 `requirement-design` 汇总写入 `docs/requirement/<req-id-slug>/design.md`。
- 开发计划和测试计划属于 `feature-development-prepare`。
