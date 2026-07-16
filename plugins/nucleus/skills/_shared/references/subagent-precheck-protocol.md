# 人审前子代理预审协议

本文件是 Nucleus 所有人审前子代理预审（subagentPreReview）的唯一规程。各 SKILL.md 不再各自展开预审说明，只引用本文件一句即可。

## 何时触发

到达任何人工审查 / 人工评审 / 人工复核点之前，也就是向用户或 PMS 请求“是否评审通过”“是否批准”之前，必须先完成本协议描述的预审，并取得“材料可提交人工审查”结论。未预审不得请求人工评审。

## 如何调度

- 用宿主支持的最高分析能力调度一个独立 reviewer 子代理：Codex 用 `xhigh` 或等价最高 reasoning effort；Claude Code 用 `max` 或等价高分析模式。
- 宿主不暴露模型 / effort 字段时，prompt 仍必须显式要求“使用当前平台可用的最高分析能力”，不得伪造已设置字段。
- 子代理 prompt 必须基于 `skills/multi-review/references/subagent-review-prompt.md` 组织，并且自包含，至少覆盖：
  - Nucleus V2 背景，PMS / coding agent / Nucleus 边界，V1 只读参考边界。
  - 本次 reviewDomain、人工审查点 id、被评审产物、必读 workflow / Skill / reference 文件。
  - 已知踩坑、好经验与本轮风险（例如“推荐不是授权”“review report 不能制造人工批准事实”“blocking / important 必须整改复核”）。
  - 禁止事项：不改文件、不提交 / 推送 / 创建 PR/MR / 合入 / 发布、不引用主会话历史、不把 review 写成人工批准。
  - 输出格式。
- 子代理没有主会话上下文，必须只依据 prompt 和列出的文件审查；不得交给它“参考上文”“按主会话讨论”这类历史引用。

## 输出与处理

子代理输出固定包含：结论、findings（按 severity）、必须整改项、可选改进、复核建议，以及“材料是否可提交人工审查”。

- 子代理只能写“材料可提交人工审查”或“材料不可提交人工审查”，不得输出“已批准”“已接纳”“可合入”“可发布”。
- 发现 `blocking` 或 `important` 时：先整改，再用一个新的独立 reviewer 复核；复核通过前不得把下游 task 标记完成，不得请求人工评审。

## subagentPreReview 元数据字段

人工审查点必须声明以下机器契约字段，名称保持英文稳定：

- `skill: multi-review`
- `reviewerProfile: high-analysis-independent-reviewer`
- `promptTemplate: skills/multi-review/references/subagent-review-prompt.md`
- `reviewDomain`
- `reviewId`
- `reviewedArtifacts`
- `reviewReportPath`

人工审查点缺少 `subagentPreReview.required=true` 的前置元数据时，不得进入该人工审查点。

## 边界

预审结论与 review report 只记录审查发现、风险、整改建议和复核证据，不能制造人工批准、PMS 状态、PR 审查通过、合入或发布事实。
