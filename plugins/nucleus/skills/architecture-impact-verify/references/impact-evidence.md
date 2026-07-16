# Impact Evidence

允许工具来源：

- `gitnexus`
- `serena`
- `yog`
- `static-analyzer`

硬约束：

- `workflowRunId` 必须等于当前 run。
- 不支持 `previousRunRef`。
- `reportPath` 必须位于当前 `.nucleus/runs/<workflowRunId>/knowledge/tool-evidence/**`、`architecture/evidence/**`、`architecture/**` 或 `guards/**`。
- `reportSha256` 必须匹配实际文件。
- `capabilityStatus` 必须为 `verified-in-run`。
