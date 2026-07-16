---
name: architecture-impact-verify
description: 基于同 run code-facts / adapter evidence 生成 candidate-only 架构影响评估。
---

# Architecture Impact Verify

用于架构变更、跨特性变更或高风险写操作前的影响候选评估。

该 Skill 只消费 code-facts evidence workflow code-facts evidence 或 normalized GitNexus/Serena/Yog/static-analyzer evidence。docs-only 只能生成 candidate，不能声明代码影响已确认。所有输出仅写 `.nucleus/runs/<workflowRunId>/architecture/**` 与 result package。

## 人审前子代理预审

到达 `architecture-impact-human-review` 前，必须按 workflow 的 `subagentPreReview` 调度独立 reviewer 子代理；未取得“材料可提交人工审查”预审结论时，不得请求人工评审通过。

最小命令：

```bash
python3 skills/architecture-impact-verify/scripts/architecture_impact_verify.py assess \
  --repo-root <target-repo> \
  --context <context-json>
```
