# Setup 人读结果

`summary.md` 必须面向目标仓库用户说明：

- 仓库初始化完成了什么。
- 宿主工具检查到了什么。
- 哪些还没有做。
- 哪些默认动作已经执行或即将执行。
- AGENTS.md 写入、`.ac` 目录初始化和宿主工具安装引导是 setup 默认动作，不再逐项询问“是 / 否”。
- 只有出现冲突、路径风险、用户级配置写入风险、缺真实执行能力或需要用户提供已有工具路径时，才停下来请求用户补充。
- 宿主工具检查缺失时，当前 agent 必须继续安装引导；当前 setup 不能把“进入引导”表述为“工具已安装”，也不能把 `summary.md` / `result.json` 当成终态。

禁止把计划、确认或 guidance-only 宿主工具 report 表述为安装成功。宿主工具是否可用只看 `verify-report.json` 和 `hostTools.status`。缺 GitNexus、Serena 或 Context7 时，说明安装会话在 `host-tool-setup/references/host-tool-install-session.md`、安装依据在 `host-tool-setup/references/tool-installation.md`，当前 agent 要先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再继续安装确认和执行，用户确认后执行真实安装 / 配置 / 初始化 / 索引，并重新运行 verify。

## 表达要求

- 先写用户能判断的业务动作，再把机器字段放到证据路径里。
- 不要在正文主线使用 `planHash`、`approvedScopes`、`targetPath`、`executor`、`stub` 等内部词。
- 不要给用户 shell / Python 命令作为审批下一步。
- setup 交互结论必须显示项目目录检查和宿主工具检查，不能只显示证据路径。
- 推荐表达：“已准备写入 AGENTS.md 受控规则区块，若检测到冲突会停下来确认。”
- 推荐表达：“已准备初始化 .ac 工作目录，若发现目录边界或符号链接风险会停下来确认。”
- 推荐表达：“已进入 GitNexus、Serena、Context7 的宿主工具安装和验证引导；当前 agent 会继续读取安装会话和安装依据，先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再发起安装确认，确认后执行并重新验证。”
