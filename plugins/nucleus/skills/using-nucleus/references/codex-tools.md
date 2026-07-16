# Codex 工具映射

Nucleus Skill 可能沿用 Claude Code 工具名。Codex 中按下表执行等价动作。

| Skill / Claude Code 语义 | Codex 等价 |
|---|---|
| `Skill` tool | 使用当前已加载的 Skills / plugin skill 入口，读取并遵循对应 Skill |
| `TodoWrite` | `update_plan` |
| `Task` / 子代理 | `spawn_agent`、`wait_agent`、`close_agent` |
| `Bash` | `exec_command` |
| `Read` | shell 只读命令或可用的文件读取工具 |
| `Edit` / `Write` | `apply_patch`；格式化或生成型脚本除外 |
| 人工选择 / 评审 | 用户对话、PMS 审批事实或明确 review gate；不得用 `result.json` / `summary.md` 代替 |

Codex 执行 Nucleus workflow 时，仍以目标 Skill 的 HARD-GATE、STOP、Checklist、写入边界和验证要求为准。
