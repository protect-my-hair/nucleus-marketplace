# Blocker Matrix

| 场景 | blocker |
|---|---|
| 缺必需 step/result/evidence | `RELATED_ASSET_MISSING` |
| schema-invalid manifest/result 或 summary-only step | `SCHEMA_VALIDATION_FAILED` |
| `.autocode/**`、`.claude/notepads/**`、`docs/bugfix/**` | `LEGACY_PATH_RISK` |
| absolute path、`..`、other-run path、step result 覆盖 final result | `COMMAND_POLICY_VIOLATION` |
| PMS writeback attempted / callback hallucination | `COMMAND_POLICY_VIOLATION` |
| output symlink 越界 | `RUNNER_WRITE_BOUNDARY_VIOLATION` |
| required step `FAILED_BLOCKED` 或 blocking gate failed/blocked | 保留原 blocker，缺失时补 `QUALITY_GATE_FAILED` |
