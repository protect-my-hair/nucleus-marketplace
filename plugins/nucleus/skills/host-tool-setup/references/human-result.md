# Human Result

人读摘要必须说明：

1. 已经完成什么：只读检查、计划、审批检查、验证或 executor report。
2. 还没有做什么：脚本未安装、未配置、未激活、未索引、未写用户级配置。
3. 预审通过后需要用户确认什么：安装方式、用户级配置位置、MCP 接入方式、激活或索引动作。
4. 下一步方向：读取 `references/host-tool-install-session.md` 和 `references/tool-installation.md`，先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再按缺失工具继续安装确认、执行和 verify。
5. 证据路径：列出 `summary.md`、`result.json`、`host-tool-plan.json`、`verify-report.json`。

禁止把“计划已生成”写成“工具已安装”。禁止把 guidance-only report 写成安装成功。缺 GitNexus、Serena 或 Context7 时，应进入安装引导，不把统一 setup 说成失败，也不能把 summary/result 当成终态。当前 agent 必须继续读取安装会话 reference，先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再向用户确认安装 / 配置 / 激活 / 索引动作，确认后执行，并重新运行 verify。
