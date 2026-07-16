# Result Merge Policy

finalizer 只白名单合并以下字段，并为每条合并证据加 `sourceStepId` 与 `sourceResultPath`：

- `qualityGates[]`
- `blockers[]`
- `changedFiles[]`
- `featureChanges[]`
- `requirementArtifactsRead[]`
- `defectArtifacts[]`
- `testReports[]`
- `humanApprovalFacts[]`
- `sessionBinding`
- `runState.previousRunRefs`

finalizer 不合并 prior result 的 `status`、`summaryForPms`、`nextActions`、`resultPackagePatch`、PMS callback/status、raw transcript 或 messages。

`qualityGates[]`、`testReports[]`、`changedFiles[]` 等数组使用稳定 JSON key 去重；不同 step 的同形证据会因 provenance 不同而保留。
