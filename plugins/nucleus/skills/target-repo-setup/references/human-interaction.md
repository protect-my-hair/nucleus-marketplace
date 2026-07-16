# 对人交付规范

Target Repo Setup 结束时必须给出面向决策的交接说明，不能只输出原始检查项列表。

## 最终回复结构

最终回复按以下顺序组织：

1. **结论**：一句话说明当前状态。`NEEDS_HUMAN_REVIEW` 表示只读初始化已经完成、正在等待人工确认，不是失败；若当前 approval point 声明 `subagentPreReview`，必须先完成子代理预审，且结论为“材料可提交人工审查”。
2. **已经完成**：说明实际完成的具体工作，并列出 `.nucleus/runs/<workflowRunId>/**` 下的证据路径。
3. **还没有做**：说明哪些内容被刻意保留未写，尤其是 `AGENTS.md`、`docs/features/**`、`tests/**`、用户级配置和受保护需求路径。
4. **需要你决定**：列出需要人工判断或审批的事项。涉及审批范围时保留稳定枚举：`managed-block`、`init-assets`、`promote-feature`、`promote-test`。
5. **建议下一步**：给出下一条命令或评审动作。若已阻塞，先说明阻塞项和恢复动作。
6. **证据路径**：最后列出关键路径，人工先读 `summary.md`，自动化系统读取 `result.json`。

## 不同状态的表述

对于 `NEEDS_HUMAN_REVIEW`：

- 要说：“只读初始化已经完成；已完成 `subagentPreReview` 子代理预审且材料可提交人工审查，现在需要人工确认是否允许写入仓库适配资产。”
- 若子代理预审未完成或未给出“材料可提交人工审查”的结论，不得请求人工审批。
- 要说明审批会允许什么：
  - `managed-block`：把 Nucleus 管理的规则块写入 `AGENTS.md`。
  - `init-assets`：创建允许的初始化目录，例如 `.nucleus/context`、`.nucleus/tests`、`docs/features` 和 `tests`。
  - `init-assets` 还会在缺失时写入默认 `docs/specs/**` 规范模板；已有规范文件不会被覆盖。
- 要说明哪些仍是候选：
  - 特性/测试骨架保留在 `.nucleus/runs/**/setup/template-candidates/**`，先按 `subagentPreReview` 预审 targetPath；材料可提交人工审查后，再等待人工评审并明确批准正式写入。

对于 `FAILED_BLOCKED`：

- 先说明阻塞项，不要先罗列状态字段。
- 用一句话解释用户能理解的原因。
- 列证据路径前，先给出一个恢复动作。

对于 `SUCCEEDED`：

- 说明哪些审批范围内的写入已经发生。
- 提醒目标仓库资产变更仍需走正常评审或 PR 接受。

## 反例

不要写成下面这样：

- "status: NEEDS_HUMAN_REVIEW; target-repo-preflight: passed; setup-boundary: passed."
- "GitNexus unknown, Serena unknown, Playwright unknown..."，这类宿主工具结论不属于 target-repo-setup；需要时单独运行 `$host-tool-setup`。
- "新增未跟踪 .nucleus/ 过程产物"，却不说明这是预期结果，也不说明用户该审查什么。

只有在人读结论和下一步动作已经清楚之后，才能补充原始机器字段。
