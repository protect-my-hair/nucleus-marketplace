# Codex 入口纪律硬前置（可选引导）

本 reference 说明如何在目标仓库为 **Codex** 落地 SessionStart hook，让 Codex 会话自动注入
Nucleus 入口纪律（using-nucleus 正文），达到与 Claude Code 插件 hook 同等的硬前置效果。

这是**可选增强**，不是 setup 默认动作。Claude Code 由插件自带的 `hooks/hooks.json`
（SessionStart）自动注入，无需本引导；Codex 插件 manifest 不支持 hooks 字段，无法随插件
自动注册，只能通过项目级 `.codex/hooks.json` 落地，因此需要本引导。

## 为什么 Codex 需要单独引导

- Codex 插件 manifest（`.codex-plugin/plugin.json`）只认 `skills` / `mcpServers` / `apps`，
  没有 hooks 字段。marketplace 安装的 Codex 插件无法自带自动注册的 hook。
- Codex hook 只在用户级 `~/.codex/hooks.json` 或项目级 `.codex/hooks.json` 生效，且要用户
  在 `~/.codex/config.toml` 开启 `[features] hooks = true`，并通过 `/hooks` 一次性审批。
- 因此 Codex 的零配置软触发主路径仍是：目标仓库 AGENTS.md 管理规则块 + `using-nucleus`
  的 description + 正文 `<EXTREMELY-IMPORTANT>` 语气。本 hook 引导是在此之上的可选硬前置。

## 写入边界与审批

- `.codex/` 属于用户级/项目级配置前缀，写入前必须先完成 `host-tool-plan-review.subagentPreReview`
  并确认材料可提交人工审查，再向用户说明将写哪些文件、将提示开哪个开关，等待用户确认。
- 不替用户改 `~/.codex/config.toml`；只说明需要用户自己开启 `[features] hooks = true` 并 `/hooks` 审批。
- hook 必须自包含：把 `using-nucleus` 正文快照到目标仓库 `.codex/nucleus/using-nucleus.md`，
  hook 脚本读固定路径，不依赖插件安装位置（Codex 插件根路径对项目级 hook 不可见）。

## 落地步骤（先完成 `host-tool-plan-review.subagentPreReview` 并确认材料可提交人工审查，用户确认后由当前 agent 执行）

1. 创建 `.codex/nucleus/` 目录，把当前 `using-nucleus/SKILL.md` 正文快照为
   `.codex/nucleus/using-nucleus.md`（来源见 `assets/codex-session-start-hook.py` 顶部说明）。
2. 写 `.codex/hooks/session-start.py`：内容用 `assets/codex-session-start-hook.py` 模板，
   它读取 `.codex/nucleus/using-nucleus.md`，包进 `<EXTREMELY-IMPORTANT>` 块，按 Codex hook
   协议输出 `{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"..."}}`。
3. 写或合并 `.codex/hooks.json`：注册 `SessionStart`（matcher `startup|resume|clear`）调用上面的脚本。
   若已存在 `.codex/hooks.json`，必须读后合并，不得覆盖用户已有 hook。
4. 提示用户在 `~/.codex/config.toml` 开启 `[features] hooks = true`，重启 Codex 后在 `/hooks`
   审批本 hook；未开启或未审批前 hook 不生效，此时仍依赖软触发主路径。
5. 说明该 hook 的更新方式：using-nucleus 正文变化后需重新执行本引导刷新 `.codex/nucleus/using-nucleus.md`，
   hook 不会自动跟随插件升级。

## 验证

- 在目标仓库运行 `python3 .codex/hooks/session-start.py < /dev/null`，确认 stdout 是合法 JSON 且
  `additionalContext` 含 `<EXTREMELY-IMPORTANT>` 与 using-nucleus 正文片段。
- 提醒用户：Codex 重启后首条回复应体现已读入口纪律；若未体现，检查 `features.hooks` 与 `/hooks` 审批状态。
