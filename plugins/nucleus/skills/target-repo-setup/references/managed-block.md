# Nucleus 管理规则块

Nucleus 管理规则块是需要审批的能力。未审批的初始化路径只能生成可审查的候选差异。

## 规则

- 边界标记（marker）名称必须稳定且唯一。
- 重复、残缺、嵌套或 hash 不匹配的边界标记都是阻塞项。
- 若审批事实没有说明明确冲突解决方式，命中未提交变更冲突时必须阻塞。
- `CLAUDE.md` 如果存在，应保持为短入口指针；不得重复维护完整仓库规则。
- hooks 只能增强检查项（gate），不能替代明确的 workflow gate 证据。

当边界标记安全性不确定时，返回 `ALERT_AND_BLOCK`，并把候选差异保留在 `.nucleus/runs/<workflowRunId>/setup/**`。
