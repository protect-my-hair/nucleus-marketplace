# 阻塞项矩阵

涉及人工审批恢复动作时，必须先按 `setup-plan-review.subagentPreReview` 调度独立 reviewer 子代理，并取得“材料可提交人工审查”结论；不得在子代理预审前请求人工审批。

| 阻塞项代码 | 触发条件 | 结果状态 | 恢复动作 |
|---|---|---|---|
| `RELATED_ASSET_MISSING` | 目标仓库只读检查报告缺失或无法读取 | `FAILED_BLOCKED` | 先运行 `run-preflight`，再把报告路径传给 `normalize-preflight` |
| `SCHEMA_VALIDATION_FAILED` | 只读检查报告或初始化产物结构错误 | `FAILED_BLOCKED` | 重新生成结构错误的产物，再重新运行明确步骤 |
| `QUALITY_GATE_FAILED` | 只读检查、边界检查、未提交变更检查或必需检查项失败 | `FAILED_BLOCKED` | 先处理检查项发现的问题，再继续 |
| `COMMAND_POLICY_VIOLATION` | 计划写入超出允许路径，或指向受保护路径 / 用户级配置路径 | `FAILED_BLOCKED` | 只用允许路径重新生成初始化计划 |
| `LEGACY_PATH_RISK` | 只读探测发现计划使用 legacy risk path | `FAILED_BLOCKED` | 移除计划使用；旧内容只能作为只读参考评估 |
| `HUMAN_APPROVAL_REQUIRED` | 审批后初始化写入或正式提升缺少审批事实 | `NEEDS_HUMAN_REVIEW` | 先完成 `setup-plan-review.subagentPreReview` 并确认材料可提交人工审查，再为精确计划和审批范围补充人工审批 |
