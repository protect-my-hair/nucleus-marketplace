# Approval Scopes

审批事实必须是 JSON object，至少包含：

- `id`
- `workflowRunId`
- `approver`
- `role`
- `approvedAt`
- `reason`
- `source`
- `planHash`
- `approvedScopes`

`approvedScopes` 只能使用这些稳定值：

- `host-tool-install:gitnexus`
- `host-tool-install:serena`
- `host-tool-install:context7`
- `host-mcp-config:codex:gitnexus`
- `host-mcp-config:claude:gitnexus`
- `host-mcp-config:codex:serena`
- `host-mcp-config:claude:serena`
- `host-mcp-config:codex:context7`
- `host-mcp-config:claude:context7`
- `host-tool-activate:serena`
- `host-tool-index:gitnexus`
- `host-tool-verify`

确认门控子命令必须校验 `planHash` 与当前 `host-tool-plan.json` 一致。缺审批、scope 不匹配或 hash 不匹配时必须 blocked，并写对应 report。安装、MCP 配置、激活和索引类子命令只写 guidance-only 报告；真实安装步骤由 AI 读取 `references/tool-installation.md` 后，先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再引导用户确认和执行。
