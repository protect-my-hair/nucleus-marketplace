# 工作量评估兼容说明

需求分析中的工作量评估由 `requirement-evaluation` Skill 提供方法内核。本文件只保留兼容说明，避免旧入口找不到工作量规则。

必须先形成满足度 gap、满足路径和轻量实现口径，再估工作量。不得问用户“工作量是否清楚”“成本项是否清楚”“设计、穿刺、编码、验证、联调等主要成本项是否清楚”。也不得把基线工作项逐条交给用户确认。

## 方法来源

新实现和新文档应读取：

- `skills/requirement-evaluation/SKILL.md`
- `skills/requirement-evaluation/references/evaluation-method.md`
- `skills/requirement-evaluation/references/workload-method.md`
