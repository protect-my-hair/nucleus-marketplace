# Requirement Design Task List

Workflow run: `<workflowRunId>`
Requirement: `<requirementId>`

本文件是宿主 todo/task 的镜像证据。启动 `requirement-design` 后，必须先在当前会话创建宿主 todo/task，并逐项更新状态；再把 `.nucleus/runs/**/tasks.json` 和本文件作为证据写入。

候选文件、`summary.md`、`result.json`、review report 和本任务清单只能记录事实，不能替代宿主任务、人工选择、subagentPreReview、材料可提交人工审查、后续人工评审或 PMS 状态。

- [ ] 读取 PRD、需求分析、接纳事实和需求目录。
- [ ] 读取 `evaluation.md` 的需求尺寸，选择 XS/S/M/L/XL 设计模板，说明设计规模和初始设计深度。
- [ ] 调用 `requirement-solution-design` 按需求尺寸生成方案候选、主方案或 discovery / spike 方向。
- [ ] 在对话中呈现方案候选，等待明确选择。
- [ ] 基于已选方案生成需求实现方案。
- [ ] 按需求尺寸完成需求实现方案复核；需要人工评审、架构风险评审或 discovery / spike 评审前，先完成对应 subagentPreReview 并确认材料可提交人工审查。
- [ ] 判断并生成产品子需求拆分。
- [ ] 按需求尺寸完成产品子需求拆分评审、轻量复核或非跨产品跳过事实。
- [ ] 生成当前产品特性拆解方案和计划；XS/S 可压缩，M/L 完整四段式，XL 只到能力域和拆分计划。
- [ ] 按需求尺寸完成特性拆解方案和计划评审或复核。
- [ ] 输出需求到特性的拆解结果。
- [ ] 写入 `docs/requirement/<req-id-slug>/design.md`，生成 `feature-doc-design` 输入并移交。
