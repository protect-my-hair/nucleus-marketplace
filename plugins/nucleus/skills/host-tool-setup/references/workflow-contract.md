# Host Tool Setup Workflow 契约

- 契约 ID：`host-tool-setup`
- 目的：把宿主工具检查、计划、审批、执行器报告、验证和结果摘要从目标仓库初始化中独立出来。
- Runtime 位置：安装后的 agent 使用本 Skill package 内的 `scripts/host_tool_setup.py`。

## 运行证据

所有证据写入 `.nucleus/runs/<workflowRunId>/host-tool-setup/**`：

- `inspect-report.json`
- `host-tool-plan.json`
- `host-tool-plan.md`
- `approval-gate.json`
- executor report
- `verify-report.json`
- `result.json`
- `summary.md`

## Skill 与 runtime 边界

- `SKILL.md` 负责触发条件、最短路径、人读交付口径和资源路由。
- `references/tool-installation.md` 保存 GitNexus、Serena、Context7 的官方安装和配置依据。
- 确定性 runtime 负责生成 `planHash`、校验 `approvedScopes`、写本机状态报告、写 verify report 和构建 `result.json`。
- runtime 不是自动安装器。安装、MCP 配置、激活和索引由 AI 读取 reference 后，先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再引导用户确认并执行。

## 结果状态

- `NEEDS_HUMAN_REVIEW`：已完成 inspect/plan，或发现缺失工具并需要用户按 reference 继续安装、配置和验证。
- `FAILED_BLOCKED`：审批缺失、planHash 不匹配、目标路径或报告结构异常等真正阻塞。
- `SUCCEEDED`：真实 verify 通过且没有阻塞项。

计划已生成不代表工具已安装。确认继续不代表工具可用。缺工具时进入安装引导，不把统一 setup 判成失败。
