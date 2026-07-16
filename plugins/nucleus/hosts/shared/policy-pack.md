# Nucleus V2 Shared Policy Pack

本文件是 Claude Code / Codex 分发入口共享的最小策略包，只描述 Distribution Foundation baseline 需要的宿主无关规则，不实现业务 workflow。

## 事实源

- 先读取目标仓库 `AGENTS.md`。
- PMS context 或本地 context 使用 `.nucleus/context/**`。
- 运行结果使用 `.nucleus/runs/<workflowRunId>/**`。
- 测试过程证据统一使用 `.nucleus/tests/**`。
- 产品特性事实源是 `docs/features/**/feature.md`。
- `docs/requirement/**` 默认只读。

## Legacy Risk Path

以下路径只能只读探测和风险登记，不作为 V2 事实源、兼容路径或 fallback：

- `.autocode/**`
- `.claude/notepads/**`
- `docs/bugfix/**`

## 宿主入口

- Claude Code 首批入口通过 `.claude-plugin/plugin.json` 和 V2 `skills/*/SKILL.md`；`commands/ac/*.md` 只有在 V2 新增并通过宿主验证后才能作为入口。
- Codex 首批入口优先使用 plugin / Skill discovery 和 `using-nucleus`。
- Codex 不依赖未验证的 `/ac:*` command。
- hooks 只能增强 gate；关键 gate 必须能由 workflow step 显式执行。

## 失败策略

- 关键输入、写入权限、测试、review、provider health、session binding 或 result package 缺失时，默认 `ALERT_AND_BLOCK`。
- 不静默降级，不跳过关键产物，不用自然语言总结替代 result package。
