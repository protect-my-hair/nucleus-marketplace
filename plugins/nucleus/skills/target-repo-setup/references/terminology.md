---
title: Target Repo Setup 术语表
---

# 目标仓库初始化术语表

本 Skill 保持机器契约稳定：CLI 子命令、artifact id、JSON 字段、approval scope 不翻译、不重命名。面向人的说明优先使用中文动作语言，并在首次出现时附上英文稳定标识。

| 机器词 | 中文显示名 | 人读说明 |
|---|---|---|
| `preflight` | 目标仓库只读检查 | 只读取目标仓库边界、Git 状态和风险路径，不写目标仓库资产。 |
| `gate` | 检查项 | 判断某一步是否可以继续；失败时必须写入阻塞项（blockers）并阻塞恢复。 |
| `candidate` | 候选产物 | 放在 `.nucleus/runs/<workflowRunId>/setup/**` 的待评审内容，不是正式产品资产。 |
| `promotion` | 审核后正式写入 | 人工确认目标路径（targetPath）和审批范围后，把候选产物写入 `docs/features/**` 或 `tests/**`。 |
| `managed block` | Nucleus 管理的规则块 | 写入目标仓库 `AGENTS.md` 的受控规则块，必须有边界标记（marker）且需人工审批。 |
| `result package` | 运行结果包 | `.nucleus/runs/<workflowRunId>/result.json`，是 PMS 和自动化系统读取的机器事实源。 |
| `summary.md` | 运行摘要 | 从 `result.json` 派生的人读摘要，帮助人工先理解做了什么和下一步，不替代机器事实。 |
| `approvedScopes` | 已审批范围 | 审批事实里的稳定枚举，决定 runtime 能执行哪些写入动作。 |
## 使用原则

- 人读入口先写中文动作，例如“目标仓库只读检查（preflight）”。
- 机器字段继续使用稳定英文，例如 `workflowRunId`、`status`、`resultPath`。
- 摘要和 stdout 可以增加 `displayMessage`、`displayStatus`、`nextActionText`，但不得删除或重命名机器字段。
- `summary.md` 只能辅助人工阅读；需要判断检查项（quality gates）、阻塞项（blockers）、变更文件（changedFiles）时仍读取 `result.json`。
