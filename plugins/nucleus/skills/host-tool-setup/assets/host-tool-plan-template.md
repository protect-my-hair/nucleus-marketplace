# Host Tool Setup Plan

计划已生成，不代表工具已安装。

- inspectReport: `<inspect-report>`
- planPath: `<plan-path>`
- planHash: `<plan-hash>`
- approvalRequired: true

## 确认说明

确认事实必须包含匹配的 `planHash` 和精确的 `approvedScopes`。安装、配置、激活和索引类子命令只写 guidance-only 报告，不会写用户级配置或执行安装。AI 应读取 `references/host-tool-install-session.md` 和 `references/tool-installation.md`，先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再引导用户确认并执行缺失工具安装和验证。
