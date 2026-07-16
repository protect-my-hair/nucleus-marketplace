# Frontmatter Contract

`docs/features/**/feature.md` 必须以严格 frontmatter 子集开头：

```yaml
---
Nucleus:
  kind: feature
  featurePath: docs/features/catalog/search/feature.md
  level: L4
  source: human-reviewed
  relatedTests:
    - tests/catalog/test_search.py
  docIndexLinks:
    - docs/features/catalog/search/code-facts.md
---
```

Runtime 只解析 mapping、string、boolean 和 scalar list。YAML anchor、tag、多文档、复杂对象会阻塞。

`featurePath` 必须等于当前文件的 repo-relative canonical path。`relatedTests` 只允许 `tests/**`，`docIndexLinks` 只允许 feature 目录内的设计、数据、流程和 code-facts 文档。
