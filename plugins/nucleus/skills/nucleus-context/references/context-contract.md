# Nucleus Context Contract baseline

baseline context 必须符合 `Nucleus.context.v1`，关键字段包括：

- `workflowRunId`
- `mode`
- `provider`
- `workspace.projectRoot`
- `workspace.cwd`
- `workflow.workflowId`
- `workflow.workflowStep`
- `features`
- `inputArtifacts`
- `outputExpectations`
- `plannedWrites`
- `constraints.errorPolicy=ALERT_AND_BLOCK`

`mode=pms-driven` 必须携带 `product`。`standalone-assistant` 不得伪造 PMS `productId`、`repoId` 或 PMS run。

开发、测试和缺陷修复类 workflow 必须有 `features[].role=primary`。缺失时只能生成 candidate 和 blocked result。
