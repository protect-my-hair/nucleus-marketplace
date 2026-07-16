# PMS 与 standalone 协作语义

PMS 与 Nucleus 是协作关系。PMS 可以发起或恢复 coding agent 会话，并让 Nucleus 的 `requirement-analysis` workflow / Skill 完成需求分析。Nucleus 也可以在本地 standalone 场景独立运行同一套流程。

两种模式共享产物结构、模板、门禁和 result package。区别只在上下文来源、授权事实来源和后续 PMS 是否绑定本地运行。

`local-manual` 只允许作为历史输入兼容标记。任何输出产物、候选包、result package 和正式需求文档中都必须使用 `standalone-assistant`。
