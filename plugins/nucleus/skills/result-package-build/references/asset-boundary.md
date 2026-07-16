# Result Asset Boundary

Result package 固定写入：

```text
.nucleus/runs/<workflowRunId>/result.json
```

允许引用的报告路径：

- `.nucleus/runs/<workflowRunId>/**`
- `.nucleus/tests/<workflowRunId>/**`

禁止：

- absolute path
- `..` traversal
- symlink 越界
- `.autocode/**`
- `.claude/notepads/**`
- `docs/bugfix/**`
- 未授权写 `docs/requirement/**`
