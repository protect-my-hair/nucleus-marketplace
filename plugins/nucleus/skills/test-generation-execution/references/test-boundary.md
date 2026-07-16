# Test Boundary

test generation workflow baseline covers only `unit`, `api`, and basic `integration` test generation and execution.

Allowed formal writes:

- `tests/**` when `plannedWrites[]` has `kind=test-asset`, `operation=create|update`, matching primary `featurePath`, and a valid `test-asset-write` approval.
- `.nucleus/tests/<workflowRunId>/**` for test reports.
- `.nucleus/runs/<workflowRunId>/**` for candidates, gates, blockers, and result package.

Blocked writes:

- `docs/requirement/**`
- `docs/requirement/**/defects/**`
- `.autocode/**`
- `.claude/notepads/**`
- `docs/bugfix/**`
- absolute paths, `..`, and symlink escapes.

Failure policy:

- Test failures are quality gate blockers.
- Non-version test failure does not create defects.
- `defectArtifacts` must remain `[]` for failed and blocked reports.
