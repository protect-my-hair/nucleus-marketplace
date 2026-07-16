# Code Facts Evidence

每个被 `docIndexLinks` 引用的 `docs/features/**/code-facts.md`，要么自身 frontmatter 包含可解析 `toolSource`，要么有同 `workflowRunId`、同 `featurePath`、同 report hash 的 adapter evidence JSON。

允许的 `toolSource.name`：

- `gitnexus`
- `serena`
- `yog`
- `static-analyzer`

禁止的来源：

- `llm`
- `prompt`
- `manual-summary`

`toolSource.capabilityStatus` 必须是 `verified-in-run`。`reportPath` 必须在 `.nucleus/runs/<workflowRunId>/knowledge/tool-evidence/**`，`reportSha256` 必须匹配实际 report 文件。
