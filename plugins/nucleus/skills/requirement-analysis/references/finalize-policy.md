# 终稿确认规则

`finalize` 只能确认已有草稿，不能从候选包直接首次创建 `docs/requirement/**`。

只有同时满足以下条件，才能运行 `finalize`：

- `docs/requirement/<requirementSlug>/prd.md` 和 `evaluation.md` 已存在。
- 两个文件状态都是待评审草稿。
- review gate 已通过。
- 人工或 PMS 审批事实齐全。
- 上下文明确允许正式需求写入。

如果草稿不存在，必须阻塞。不能为了通过流程，从 `.ac` 候选包复制或重新复制一份当成终稿。

如果审批事实不足，必须停在 review gate。`analysis-package.json`、review report、`summary.md`、`result.json` 和候选正文都不能制造审批事实。

如果上下文不允许正式需求写入，必须记录 blocked，并等待 PMS 或人工提供明确授权。不得把待评审草稿自行改成 `final` / `accepted`。
