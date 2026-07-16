# Context Mode Policy

## pms-driven

- 优先校验 PMS 或授权人工提供的 `.nucleus/context/<workflowRunId>.json`。
- 不覆盖 PMS 字段。
- 缺 `product`、`workflowRunId`、workspace、workflow step 或 primary feature 时阻塞。

## standalone-assistant

- 只用显式输入生成 local context。
- `product` 必须是 `null` 或明确本地占位；baseline 固定为 `null`。
- candidate 不代表 PMS 事实，不得被后续 workflow 当作正式 context。

## local diagnostic

缺 `workflowRunId` 时生成的 `wf-local-blocked-*` 只用于诊断 blocked result。它不能绑定 PMS run，不能恢复为正式 workflow run。
