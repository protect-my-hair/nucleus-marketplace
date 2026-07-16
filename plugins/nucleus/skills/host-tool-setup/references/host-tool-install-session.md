# 宿主工具安装会话闭环

本 reference 规定当前 coding agent 在发现 GitNexus、Serena、Context7 缺失或未验证时如何继续。它不是脚本安装器；脚本只检测本机状态、写 evidence 和 verify。真实安装、配置和验证由当前 agent 读取 `references/tool-installation.md` 后，先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再向用户确认并执行。

## 触发条件

满足任一条件时，当前 agent 不得结束本轮 setup 回复：

- `setup-entry/result.json` 中 `hostTools.status` 不是 `SUCCEEDED`。
- `host-tool-setup/result.json` 中 `status` 不是 `SUCCEEDED`，且 `missingTools` 非空。
- `verify-report.json` 显示 GitNexus、Serena、Context7、Codex MCP、Claude MCP 任一项缺少真实证据。
- 只生成了 install / configure-mcp / activate / index guidance report。

这些 result 和 summary 只是中间证据，不是 setup 终态。当前 agent 必须先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再继续发起安装确认和执行，直到 verify 通过，或用户明确拒绝安装 / 配置，或出现需要外部权限解决的真实阻塞。

## 必须执行的顺序

1. 读取当前 run 的 host 结果：
   - `.nucleus/runs/<workflowRunId>/host-tool-setup/result.json`
   - `.nucleus/runs/<workflowRunId>/host-tool-setup/verify-report.json`
   - `.nucleus/runs/<workflowRunId>/host-tool-setup/summary.md`
2. 读取安装依据：`skills/host-tool-setup/references/tool-installation.md`。
3. 按缺失工具生成最小安装计划，区分：
   - 本机命令缺失。
   - Codex / Claude Code MCP 配置分别缺失；MCP 配置按客户端隔离，不能跨客户端共享。
   - Context7 只有配置线索但没有可用验证。
   - Serena 未初始化或未激活项目。
   - GitNexus 未索引当前目标仓库。
4. 先按 `host-tool-plan-review.subagentPreReview` 调度子代理预审安装计划、配置候选和验证路径；只有结论为“材料可提交人工审查”后，才向用户说明将写哪里、执行什么、为什么需要这一步，并等待确认。
5. 用户确认后，由当前 agent 执行安装命令、配置写入、初始化、激活或索引。
6. 安装或配置后重新运行 host-tool-setup `verify`，再运行 `build-result`。
7. 只有 verify 通过后，才能说对应工具真实可用。verify 未通过时，继续按本文件恢复，不能只汇报 summary。

## 确认问题格式

每次最多问 1 到 3 个短问题，优先把同一工具的安装、配置和验证打包成一个可执行确认项。问题必须说明影响范围，例如会写 `~/.codex/config.toml`、`~/.claude.json`、安装 npm/uv 工具、或在目标仓库建立索引。

推荐确认项：

- GitNexus：允许使用 `npx` 临时运行，还是全局安装 npm 包；是否分别写 Codex 和 Claude Code MCP 配置；是否在目标仓库建立索引。
- Serena：本机是否允许安装 `uv`；是否用 `uv` 安装 Serena；是否运行 Serena 初始化；是否分别写 Codex 和 Claude Code MCP 配置；默认写入 `web_dashboard_open_on_launch: false`，并在 Codex / Claude Code Serena MCP 参数中加入 `--open-web-dashboard false`，不自动打开 Dashboard；是否激活当前项目。
- Context7：选择 CLI + Skills 还是 MCP；是否允许 OAuth / API key；是否分别写 Codex 和 Claude Code MCP 配置。

用户明确拒绝某项时，记录为未执行，并继续处理其他已确认项。用户要求稍后处理时，当前 setup 结果必须说明工具尚未验证可用，不能说 setup 全部完成。

## 禁止事项

- 不得把 `NEEDS_HUMAN_REVIEW`、guidance report 或 summary 当作终态交付。
- 不得要求用户手动运行 Nucleus 内部 Python runtime 命令。
- 不得在未确认前写用户级 Codex、Claude Code、MCP、npm、uv 或系统工具配置。
- 不得把安装命令硬编码进 runtime 脚本。
- 不得因为目标仓库初始化成功就跳过宿主工具 `host-tool-plan-review.subagentPreReview`、材料可提交人工审查结论、安装确认和 verify。
