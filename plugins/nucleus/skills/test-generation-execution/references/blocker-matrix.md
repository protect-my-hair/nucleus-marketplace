# Blocker Matrix

| Code | Trigger |
|---|---|
| `MISSING_PRIMARY_FEATURE` | Context lacks exactly one primary feature. |
| `SCHEMA_VALIDATION_FAILED` | Context, test plan, approval fact, command fact, candidate, report, or result shape is invalid. |
| `HUMAN_APPROVAL_REQUIRED` | `test-asset-write` or `test-command` approval is missing, false, or not bound to workflow/feature/source. |
| `COMMAND_POLICY_VIOLATION` | Path, planned write, cwd, argv, allowlist, defect creation, or protected requirement boundary is unsafe. |
| `LEGACY_PATH_RISK` | Path touches `.autocode/**`, `.claude/notepads/**`, or `docs/bugfix/**`. |
| `QUALITY_GATE_FAILED` | Test command fails, create target already exists, update target is dirty, or command creates unexpected worktree changes. |
| `RELATED_ASSET_MISSING` | Required update target, cwd, context input, or test asset declaration is missing. |

All blockers use `ALERT_AND_BLOCK`; baseline never silently downgrades missing evidence.
