# Blocker Matrix

| 场景 | blocker |
|---|---|
| feature frontmatter 缺失或不可解析 | `SCHEMA_VALIDATION_FAILED` |
| featurePath 不是 canonical repo-relative 路径 | `SCHEMA_VALIDATION_FAILED` 或 `COMMAND_POLICY_VIOLATION` |
| legacy path 或 symlink escape | `LEGACY_PATH_RISK` / `COMMAND_POLICY_VIOLATION` |
| relatedTests / docIndexLinks 缺失 | `RELATED_ASSET_MISSING` |
| test 文件缺固定 featurePath attribution | `RELATED_ASSET_MISSING` |
| code-facts 缺显式工具证据 | `CODE_FACTS_TOOL_SOURCE_MISSING` |
| capabilityStatus 不是 verified-in-run | `TOOL_READINESS_GAP` |
| plannedWrites 指向生产资产 | `COMMAND_POLICY_VIOLATION` |
| 输出目录 symlink 越界 | `RUNNER_WRITE_BOUNDARY_VIOLATION` |
| 生产 index dirty | `KNOWLEDGE_INDEX_STALE` |
