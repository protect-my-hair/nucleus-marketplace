# Setup 编排边界

`setup` 是编排层，不复制 `target-repo-setup` 或 `host-tool-setup` 的大量逻辑。

## 允许

- 调用相邻 Skill package 内的确定性 runtime。
- 读取内部 runtime 生成的机器事实源。
- 生成统一 plan、approval gate、apply report、verify report、result 和 summary。

## 禁止

- 把宿主工具安装、MCP 配置、激活或索引写回 `target-repo-setup`。
- 让目标仓库初始化写用户级 Codex、Claude Code 或 MCP 配置。
- 写 `docs/requirement/**`。
- 写 `.autocode/**`、`.claude/notepads/**`、`docs/bugfix/**`。
- 把计划已生成、确认已通过或 guidance-only 宿主工具 report 表述为工具可用。
