# Claude Code 工具映射

Claude Code 是 Nucleus 的一等宿主。执行 Nucleus Skill 时使用宿主原生工具。

Claude Code 会话由插件自带的 SessionStart hook（`hooks/hooks.json` + `hooks/session-start.py`）自动注入本 Skill 正文，无需手动触发；收到注入的入口纪律后，仍按其指引用 `Skill` tool 加载最具体的 Nucleus Skill 并读取正文。

| Skill 语义 | Claude Code 等价 |
|---|---|
| 加载 Skill | 使用 `Skill` tool |
| Checklist / task 跟踪 | 使用 `TodoWrite` |
| 子代理 | 使用 `Task` tool |
| shell 命令 | 使用 `Bash` |
| 文件读取 / 编辑 | 使用 `Read`、`Edit`、`Write` |
| `/ac:*` command | 只作为入口；不能替代对应 Skill 正文 |

`.nucleus/runs/**`、`.nucleus/tests/**`、`summary.md`、`result.json` 和 review report 只能作为证据，不能制造人工选择、人工评审、PMS 状态、PR 审查、合入或发布事实。
