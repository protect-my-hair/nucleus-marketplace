# Defect Boundary

defect intake workflow baseline only assesses defect intake quality and builds an RCA candidate for human review.

Allowed writes:

- `.nucleus/runs/<workflowRunId>/defects/**`
- `.nucleus/runs/<workflowRunId>/result.json`

Forbidden writes:

- `docs/requirement/**`, including `docs/requirement/**/defects/**`
- `docs/features/**`
- `tests/**`
- `.nucleus/tests/**`
- source code
- PR/MR, branch, commit, push, or defect close/update state

`docs/requirement/**/defects/**` can be a read-only source when it appears in structured `context.inputArtifacts[]`. It is not a defect intake workflow baseline output path.
