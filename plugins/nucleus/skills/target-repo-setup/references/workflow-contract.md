# Workflow 契约

- 契约 ID：`target-repo-setup`
- 目的：描述初始化产物关系、人工审批点、命令策略和运行结果包要求。
- Runtime 位置：安装后的 agent 必须使用本 Skill package 内的 runtime 资源；仓库根目录 `workflows/` 只保留声明式契约。

进入人工审批点前，必须先按 `setup-plan-review.subagentPreReview` 调度独立 reviewer 子代理，并取得“材料可提交人工审查”结论；预审前不得请求人工审批。

## 运行证据

- 读取目标仓库外部的只读检查报告（preflight）。
- 在 `.nucleus/runs/<workflowRunId>/setup/**` 下生成归一化检查项、初始化计划、管理规则块候选差异、候选产物索引、初始化结果和运行结果包。
- 未审批的初始化路径不得修改 `AGENTS.md`、`CLAUDE.md`、`docs/features/**`、`docs/specs/**`、`tests/**`、用户级配置或受保护需求资产。

## 宿主工具边界

本 workflow 不检查、不安装、不配置 GitNexus、Serena、Context7、MCP 或其他宿主工具。需要宿主工具时，使用独立的 `host-tool-setup` workflow，并读取 `.nucleus/runs/<workflowRunId>/host-tool-setup/**` 证据。

## 审批后初始化写入

写入步骤只有在 `setup-plan-review.subagentPreReview` 确认材料可提交人工审查，且后续有效人工审批通过后才允许执行。它们必须保持为明确 workflow 能力，不能被 hooks 或宿主隐式行为替代。

`init-assets` 审批后可以创建 `docs/specs/**` 并写入缺失的默认规范模板。已有规范文件不得由初始化静默覆盖；后续补充和调整必须走目标仓库评审。
