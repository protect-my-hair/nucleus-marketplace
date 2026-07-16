# Candidate Schema

`Nucleus.defect-rca-candidate.v1` is candidate-only evidence. It requires:

- `candidateOnly=true`
- `reviewRequired=true`
- `candidatePath=.nucleus/runs/<workflowRunId>/defects/rca-candidate.json`
- `sourceDefectContextArtifacts[]` with read-only evidence paths
- `intakeQuality`
- `rcaHypotheses[]`
- `evidenceGaps[]`
- `reviewChecklist[]`
- `sessionBinding.bindingStatus`
- `nonFacts[]`

Hypotheses are not confirmed root cause facts. Claims should use candidate wording and must point to supporting evidence or explain the missing evidence.
