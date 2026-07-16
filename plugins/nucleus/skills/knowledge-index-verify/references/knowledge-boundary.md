# Knowledge Boundary

approved-write 只做 verify 和 candidate index。生产 `docs/knowledge-index.json` 的写入必须留给后续显式 sync workflow 和人工 review。

允许读取：

- `.nucleus/context/<workflowRunId>.json`
- `docs/features/**/feature.md`
- `docs/features/**/{technical-design.md,data-model.md,business-flow.md,code-facts.md}`
- `tests/**`
- `.nucleus/tests/**`
- `docs/knowledge-index.json`
- `.nucleus/runs/<workflowRunId>/knowledge/tool-evidence/**`

允许写入：

- `.nucleus/runs/<workflowRunId>/knowledge/**`
- `.nucleus/runs/<workflowRunId>/result.json`

禁止写入：

- `docs/knowledge-index.json`
- `docs/features/**`
- `docs/requirement/**`
- `tests/**`
- `.nucleus/tests/**`
- `.autocode/**`
- `.claude/notepads/**`
- `docs/bugfix/**`
