# docs 草稿写入规则

结构化评估生成后，仍然不能直接说“评审通过”。

如果本轮目标包含“生成 PRD / 需求评估供用户或 PMS 评审”，agent 必须直接写 `docs/requirement/<requirementSlug>/prd.md` 和 `docs/requirement/<requirementSlug>/evaluation.md`。这不是终稿授权，只是把澄清结论、满足度、gap、满足路径、轻量实现口径、工作量、需求尺寸和接纳建议整理成用户要评审的两个文档。

`.nucleus/runs/**` 只保存过程证据、澄清记录、结构化评估、质量门禁和结果包。不得把完整 PRD 正文或完整 evaluation 正文先写成 `.ac` candidate，再复制到 docs。需要人工评审的正文只保存在 docs 下。

如果当前 context 仍处于 `analysis`、`read-only` 或没有列出 `docs/requirement/**/prd.md` 与 `evaluation.md`，但用户、PMS 或当前任务已经明确要求“生成 docs 下的 PRD / 需求评估供评审”，这不是缺正式授权，而是缺草稿写入上下文。agent 必须把同一个 `workflowRunId` 的当前 context 调整为草稿写入上下文，然后直接写 docs 草稿。

需要调整的上下文信号包括：

- `workflow.workflowStep` 不是 `draft-docs`
- `requirement.writePolicy` 不是 `draft-review-write`
- `constraints.allowRequirementDraftWrite` 不是 `true`
- `constraints.writeBoundaries["docs/requirement/**"]` 不是 `draft-review-write`
- `outputExpectations` 或 `plannedWrites` 没有列出两个 docs 草稿和 `draft-docs-gate.json` / `review-gate.json`

这一步只允许创建或更新待评审草稿，不是终稿授权。不要向用户说“docs/requirement/** 是正式文档所以不能写”；正确说法是：“我会把澄清结论和评估结论直接写成 docs 下的待评审草稿，评审通过后再 finalize 成终稿。”

只有在以下情况才允许停住并说明原因：

- 目标仓库规则明确禁止需求分析草稿写入。
- 无法安全确定 `docs/requirement/<requirementSlug>/`。
- 目标 `prd.md` 或 `evaluation.md` 已存在且不是 `draft` / `pending_review`。
- 用户 / PMS 明确要求本轮只产出 `.ac` 过程证据。

只有同时满足以下条件，才能写 docs 草稿：

- 关键澄清已完成。
- `requirement-evaluation` 已形成满足度 gap、满足路径、轻量实现口径、工作量和风险可信度。
- `requirement-sizing` 已在工作量评估后形成需求尺寸结论。
- 上下文明确允许需求分析草稿写入；如果用户已明确要求 docs 草稿，agent 已把 context 调整为 `draft-docs` 草稿写入上下文。
- `docs/requirement/**` 写入边界是草稿评审写入。

`draft-docs` 写入的是供产品经理或 PMS 评审的草稿，不是终稿，也不代表需求已接纳。

草稿写入后，`review-gate.json` 只能是 pending。提交人工或 PMS 评审前，必须先按 `requirement-analysis-review.subagentPreReview` 调度独立 reviewer 子代理；未取得“材料可提交人工审查”预审结论时，不得请求人工评审通过。没有人工评审事实时，不得把 review gate 写成 passed。
