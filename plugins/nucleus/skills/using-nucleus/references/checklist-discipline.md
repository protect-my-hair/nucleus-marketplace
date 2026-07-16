# 宿主任务同步纪律

目标 Skill 含 `## Checklist` 或 Task / Todo 执行纪律时，必须把执行状态同步到宿主任务系统，不能只靠 `.nucleus/**` 证据自证。

若某项任务会进入人工审查、人工评审、人工复核或人工确认点，必须先按 `subagentPreReview` 调度独立 reviewer 子代理；未取得“材料可提交人工审查”结论前，不得请求人工。

## 同步规则

1. 必须先创建宿主 todo/task：Codex 使用计划 / 任务工具，Claude Code 使用 TodoWrite 或等价宿主 todo。
2. 必须把 Checklist 或 task 包逐项同步到宿主任务中。
3. 每完成、阻塞、等待人工事实或需要修订一项，都必须逐项更新状态；等待人工事实前若触达人审点，必须已有 `subagentPreReview` 且材料可提交人工审查。
4. `.nucleus/runs/**`、`.nucleus/tests/**`、`summary.md`、`result.json`、candidate、review report 和 runtime 输出只能作为证据，不能替代宿主任务、人工选择、人工评审或 PMS 状态。
5. 当前 task 缺完成证据、人工确认或复核事实时，不得创建、解锁或执行下游 task。
