# 审批与运行结果

目标仓库初始化以“先评审、后写入”为原则。

进入人工审批前，必须先按 `setup-plan-review.subagentPreReview` 调度独立 reviewer 子代理，并取得“材料可提交人工审查”结论。不得在子代理预审前请求人工审批。

## 审批事实

审批事实必须标明本次 workflow run、已审批的初始化计划、审批人、审批时间和已审批写入范围。缺少审批或审批范围不清时，结果状态必须是 `NEEDS_HUMAN_REVIEW`；恢复时仍要先完成 `setup-plan-review.subagentPreReview` 并确认材料可提交人工审查。

## 结果状态

- `FAILED_BLOCKED`：只读检查报告结构错误、检查被阻塞、写入边界违规、规则块标记冲突，或缺少必需证据。
- `NEEDS_HUMAN_REVIEW`：初始化计划有效，但写入仓库前必须先完成 `setup-plan-review.subagentPreReview` 并确认材料可提交人工审查，再进入人工审批。
- `SUCCEEDED`：只有必需产物和检查项都存在时才有效。

任何正式仓库资产变更都必须保持 `changedFiles.requiresReview=true`。运行结果证据必须指向 `.nucleus/runs/<workflowRunId>/**`。
