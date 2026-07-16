# Boundary

- 只读 git 命令：`rev-parse`、`branch --show-current`、`status --porcelain=v1 -z`、`worktree list --porcelain`、`submodule status --recursive`。
- 只允许写 `.nucleus/runs/<workflowRunId>/guards/**` 与 `.nucleus/runs/<workflowRunId>/result.json`。
- `run-artifacts-only` 不因业务 dirty 阻塞。
- `docs/features/**`、`tests/**`、源码和 mixed 写操作必须通过 path、dirty、worktree、session、provider gate。
