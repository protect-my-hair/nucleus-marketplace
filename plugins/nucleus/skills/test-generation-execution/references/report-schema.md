# Test Run Report

Test execution writes a wrapper report to:

```text
.nucleus/tests/<workflowRunId>/<level>-report.json
```

Required semantics:

- `schemaVersion=Nucleus.test-run-report.v1`
- `level` is `unit`, `api`, or `integration`
- `status` is `passed`, `failed`, or `blocked`
- `command.argv` is the approved JSON argv array
- `generatedOrModifiedTests[]` binds each test path to the primary `featurePath`
- `defectArtifacts=[]`
- `nonDefectPolicy=non-version-test-failure-does-not-create-defect`

The result package must reference the report through `testReports[]`, and any blocking quality gate must use the same `reportPath`.
