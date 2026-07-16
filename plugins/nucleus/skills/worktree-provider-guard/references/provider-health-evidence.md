# Provider Health Evidence

approved-write 只接受当前 run 的显式结构化 JSON evidence：

- `session-binding-report`
- `codex-hook-json`
- `claude-hook-json`
- `pms-connector`
- `adapter-health`

不接受 `doctor.py --host all` stdout、自然语言说明、raw transcript、JSONL event array 或 previous run。
