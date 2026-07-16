# Nucleus Result Contract baseline

baseline result package 必须符合 `Nucleus.result.v1`，并至少表达：

- `workflowRunId`
- `contextPath`
- `status`
- `errorPolicy=ALERT_AND_BLOCK`
- `workflow.workflowId`
- `workflow.workflowStep`
- `workspace.projectRoot`
- `sessionBinding.provider`
- `qualityGates`
- `blockers`
- `runState.resultPath`
- `summaryForPms`
- `nextActions`

自然语言总结不能替代 result package。`FAILED_BLOCKED` result 必须包含 blockers 和恢复建议。
