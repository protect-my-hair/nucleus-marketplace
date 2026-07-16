# Test Asset Candidate

- Workflow run: `<workflowRunId>`
- Feature: `docs/features/<feature>/feature.md`
- Candidate only: true
- Review required: true

## Planned Tests

- `tests/unit/test_<feature>.py`

## Review Checklist

- Confirm `test-asset-write-approval.json` covers every planned test path.
- Confirm each generated or updated test file contains `Nucleus.featurePath`.
- Confirm no defect artifact or `docs/requirement/**` write is planned.
