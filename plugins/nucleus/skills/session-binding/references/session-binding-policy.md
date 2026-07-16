# Session Binding Policy

Nucleus V2 是安装在 Claude Code、Codex 等 coding agent 内部的插件和脚手架。Session binding 的目标是让 PMS 和开发者能审计一次 Nucleus workflow 对应哪个原生 coding agent 会话，而不是复制或接管原生 transcript。

## 固定产物

- Report 固定写入 `.nucleus/runs/<workflowRunId>/session-binding/session-binding-report.json`。
- Report 记录 `nativeSessionId`、证据来源、显式 `transcriptPath`、`transcriptSha256` 和 gate/blocker。
- Claude/Codex transcript 或 JSONL 正文不得复制进 `.nucleus/runs/**`。

## strict 规则

- `mode=pms-driven` 或 `constraints.sessionBindingRequired=true` 缺可靠绑定时必须阻塞。
- `standalone-assistant` 可以 explicit unknown，但必须保留 report 和 evidence gap。
- 兼容读取旧别名 `constraints.requireSessionBinding`，但新产物和 fixtures 使用 `constraints.sessionBindingRequired`。

## Host 规则

- Codex JSON event 中明确 session/thread id 可作为 event evidence。
- `CODEX_THREAD_ID` 只能作为 local verified env candidate，不能作为稳定 nativeSessionId。
- Claude Code 只接受 hook JSON、SDK/CLI 明确输出、explicit metadata 或 PMS connector 提供的 transcript path。
- 禁止按目录模板、mtime、latest、only file 等方式猜 transcript。
