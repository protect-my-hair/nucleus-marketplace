# Blocker Matrix

| Scenario | Code | Recovery |
|---|---|---|
| Missing defect id, stage, dir, or invalid stage | `SCHEMA_VALIDATION_FAILED` | Fix `.nucleus/context/<workflowRunId>.json` and rerun. |
| Missing reproduction evidence | `HUMAN_APPROVAL_REQUIRED` | Add structured `context.inputArtifacts[]` reproduction evidence. |
| Missing log, failing test, or failed test report | `HUMAN_APPROVAL_REQUIRED` | Add diagnostic evidence as structured input artifact. |
| Missing feature or feature doc | `RELATED_ASSET_MISSING` | Add a single primary feature and existing `feature.md`. |
| Legacy path | `LEGACY_PATH_RISK` | Replace `.autocode/**`, `.claude/notepads/**`, or `docs/bugfix/**` path. |
| Forbidden write, PR, push, or defect mutation | `COMMAND_POLICY_VIOLATION` | Restrict planned writes/actions to defect intake workflow baseline boundary. |
| PMS mode requires binding but binding unavailable | `SESSION_BINDING_MISSING` | Provide reliable binding or rerun after session binding workflow support. |
