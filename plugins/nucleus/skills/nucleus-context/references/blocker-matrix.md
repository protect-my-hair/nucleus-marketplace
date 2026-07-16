# Context Blocker Matrix

| Condition | Blocker |
|---|---|
| unsafe repo root or missing AGENTS.md | `SCHEMA_VALIDATION_FAILED` / `COMMAND_POLICY_VIOLATION` |
| missing `workflowRunId` | `SCHEMA_VALIDATION_FAILED` |
| invalid context schema | `SCHEMA_VALIDATION_FAILED` |
| `mode=pms-driven` missing product | `SCHEMA_VALIDATION_FAILED` |
| feature workflow missing primary feature | `MISSING_PRIMARY_FEATURE` |
| plannedWrites under `.autocode/**`, `.claude/notepads/**`, `docs/bugfix/**` | `LEGACY_PATH_RISK` |
| unauthorized planned write to `docs/requirement/**` | `COMMAND_POLICY_VIOLATION` |
| traversal, absolute path, or symlink boundary violation | `COMMAND_POLICY_VIOLATION` |
