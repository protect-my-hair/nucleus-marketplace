# 宿主工具安装依据

本 reference 是 `host-tool-setup` 的安装知识入口。AI 先用 runtime 脚本读取本机状态，再根据这里的官方来源引导用户安装、配置和验证。脚本只负责探测和写证据，不负责把安装流程硬编码成自动安装器。

发现缺失工具后，先读 `host-tool-install-session.md` 决定本轮会话怎么继续；再读本文件生成具体安装候选动作。`summary.md`、`result.json` 和 guidance-only report 都不是终态，当前 agent 要先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再继续发起安装确认和执行。

## 执行边界

- 先运行 `inspect` 获取 GitNexus、Serena、Context7 的本机状态和配置线索。
- 工具缺失时，不把 setup 判成失败；向用户说明缺失项，并按本文件选择安装方式。
- 需要写 `~/.codex/config.toml`、`~/.claude.json`、`~/.claude/mcp.json` 或其他用户级配置前，先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再让用户确认。
- 安装完成后，再运行 `verify`；只有 verify 通过才说工具可用。
- 不把 GitHub README 里的命令搬进 runtime 脚本。命令可以作为人读引导，或作为 `host-tool-plan-review.subagentPreReview` 确认材料可提交人工审查且用户确认后的执行步骤。
- 用户确认后由当前 agent 执行安装、配置、初始化、激活、索引和验证；该用户确认前必须已完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，不要把内部 Python runtime 命令交给用户。
- MCP 配置按客户端隔离；写 Codex 不会让 Claude Code 可用，写 Claude Code 也不会让 Codex 可用。默认引导应分别确认 Codex 与 Claude Code 的 MCP 配置。

## GitNexus

官方来源：

- GitHub: https://github.com/abhigyanpatwari/GitNexus
- npm package: https://www.npmjs.com/package/gitnexus

官方 README 说明 GitNexus 的 CLI + MCP 用法：可以用 `npx gitnexus analyze` 索引仓库；也可以全局安装 `gitnexus` 后运行 `gitnexus setup` 或 `gitnexus analyze`。README 还给出了 Claude Code 和 Codex 的 MCP 配置方式，并说明 Codex 可以通过 `codex mcp add gitnexus -- npx -y gitnexus@latest mcp`，或在 `~/.codex/config.toml` / 项目 `.codex/config.toml` 中配置 `mcp_servers.gitnexus`。

AI 引导规则：

- 如果 `gitnexus` 命令缺失，先告诉用户 GitNexus 未在 PATH 中发现。
- 询问用户偏好：使用 `npx` 临时运行、全局安装 npm 包，还是按公司内部镜像/离线包安装。
- 安装或配置后，引导用户在目标仓库根运行 GitNexus 索引命令。
- Codex / Claude MCP 配置属于不同客户端的用户级配置，必须分别确认。

默认候选动作：

- 不需要持久安装时，优先确认是否允许在目标仓库根使用 `npx gitnexus analyze --skip-agents-md --skip-skills` 或等价 `.gitnexusrc` 安全配置建立索引，避免改写当前仓库的 AGENTS.md / CLAUDE.md / skills。若用户只想建立索引且不写上下文文件，优先使用 GitNexus README 中的 `indexOnly` / `skipContextFiles` / `skipSkills` 配置语义。
- 需要稳定 MCP 启动时，确认是否允许使用 `npx -y gitnexus@latest mcp` 作为 Codex / Claude Code MCP 命令，或先全局安装后使用本机 `gitnexus mcp`。
- 写 Codex MCP 配置前，先读取现有 `~/.codex/config.toml` 或项目 `.codex/config.toml`，说明将新增的 `mcp_servers.gitnexus` 片段。
- 写 Claude Code MCP 配置前，先读取现有 Claude Code MCP 配置，说明将新增 GitNexus MCP server。

## Serena

官方来源：

- GitHub: https://github.com/oraios/serena
- 用户文档: https://oraios.github.io/serena/
- 客户端配置: https://oraios.github.io/serena/02-usage/030_clients.html

官方 README 明确提醒不要通过 MCP 或插件 marketplace 安装 Serena，因为那些安装命令可能过时；应使用 Quick Start。README 说明 Serena 由 `uv` 管理，先安装 uv，然后用 `uv tool install -p 3.13 serena-agent` 安装，成功后应有 `serena` 命令；再运行 `serena init` 初始化。Serena 通过 MCP 接入 Claude Code、Codex 等客户端，具体客户端配置以官方客户端配置文档为准。

官方 Dashboard 文档说明 Serena Dashboard 默认启用，并且默认会在 Serena 启动时自动打开窗口；如果不希望自动打开，可以在全局配置中设置 `web_dashboard_open_on_launch: false`，或在 `start-mcp-server` CLI 参数中传入 `--open-web-dashboard false`。Nucleus setup 的默认引导必须保留 Dashboard 可手动访问，但关闭自动打开，避免 Codex / Claude Code 重启 MCP 时反复弹出浏览器。

AI 引导规则：

- 如果 `serena` 命令缺失，先提示 Serena 未在 PATH 中发现。
- 先确认本机是否已有 `uv`；缺失时引导用户按 uv 官方文档安装。
- 安装 Serena 后先运行初始化，再分别引导用户配置 Codex 和 Claude Code MCP。
- 配置 Serena MCP 时，默认要求关闭自动打开 Dashboard：全局 `~/.serena/serena_config.yml` 写入或确认 `web_dashboard_open_on_launch: false`，Codex 和 Claude Code 的 Serena MCP 启动参数包含 `--open-web-dashboard false`。
- Serena 项目激活属于项目上下文动作，安装和 MCP 配置完成后再做。

默认候选动作：

- 先检查 `uv` 是否可用；不可用时，询问是否允许按 uv 官方安装方式安装。
- `host-tool-plan-review.subagentPreReview` 确认材料可提交人工审查且用户确认后，使用 Serena 官方 Quick Start 安装 Serena，并确认 `serena` 命令可用。
- 初始化成功后，按官方客户端配置文档分别为 Codex 和 Claude Code 配置 MCP；默认在 Serena MCP args 中加入 `--open-web-dashboard false`，写用户级配置前必须再次确认。
- 写 Serena 全局配置时，默认保留 `web_dashboard: true`，只把 `web_dashboard_open_on_launch: false` 作为不自动弹窗配置；如用户明确要求完全禁用 Dashboard，再单独确认。
- MCP 配置可用后，再激活当前项目并重新 verify。

## Context7

官方来源：

- GitHub: https://github.com/upstash/context7
- 文档: https://context7.com/docs
- 客户端配置: https://context7.com/docs/resources/all-clients

官方 README 说明 Context7 支持 CLI + Skills 和 MCP 两种模式。推荐使用 `npx ctx7 setup`，它会认证、生成 API key，并安装对应 Skill；也可以手动使用 MCP server URL `https://mcp.context7.com/mcp`，配合 `CONTEXT7_API_KEY` header 配置客户端。CLI 需要 Node.js 18 或更新版本。

AI 引导规则：

- 如果只发现配置线索但没有可用工具，说明 Context7 状态是 unknown，不说成可用。
- 询问用户选择 CLI + Skills 还是 MCP 模式。
- 需要 API key、OAuth 或用户级 MCP 配置时，先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，再明确暂停等待用户确认。

默认候选动作：

- 优先让用户选择 Context7 官方 `ctx7` CLI + Skills 或 MCP 模式。
- 选择 CLI + Skills 时，确认是否允许运行 `npx ctx7 setup`，并处理 OAuth / API key。
- 选择 MCP 时，分别确认是否允许把 `https://mcp.context7.com/mcp` 写入 Codex 和 Claude Code MCP 配置，并说明 API key header 的来源。
- 完成后重新验证 Context7 是否能由当前 host 调用。

## Codex 配置依据

官方来源：

- Codex 配置参考: https://developers.openai.com/codex/config-reference#configtoml
- Codex 最佳实践: https://developers.openai.com/codex/learn/best-practices#configure-codex-for-consistency

OpenAI 官方文档说明用户级配置在 `~/.codex/config.toml`，项目级配置可放 `.codex/config.toml`；`config.toml` 是定义 MCP servers 等持久偏好的位置。企业或托管配置还可能通过 requirements 限制可启用的 MCP server。

AI 引导规则：

- 写 Codex MCP 配置前，先读现有配置并说明将改哪里。
- 如果存在企业 requirements 或 allowlist 限制，不强行写配置；提示用户联系管理员或提供允许的 MCP server identity。
- 写入后需要重载或重启 Codex MCP 配置，再运行 verify。
