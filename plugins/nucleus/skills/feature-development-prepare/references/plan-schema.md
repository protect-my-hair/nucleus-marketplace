# Plan Schema

`feature-development-plan.md` is the human review surface for the implementation plan.
`feature-development-plan.json` is the machine fact source for schema validation and downstream workflow input.

The Markdown file must be reviewed first. The JSON file is used to verify that the human surface is bound to the same `workflowRunId`, `featurePath`, evidence paths, development specs discovery, UI design source discovery, TDD order, and verification commands.

Required semantics:

- `reviewRequired` is always `true`.
- `humanReviewSurfacePath` points to `.nucleus/runs/<workflowRunId>/feature-development-plan.md`.
- `featurePath` binds the plan to the single primary feature from context.
- `specAnchor` is always explicit. It points to `.nucleus/runs/<workflowRunId>/spec-anchor.json`, records `factsManifestHash`, `ruleCatalogHash`, `uiDesignHash`, `sourceEvidencePaths`, `requiredEvidence`, reload policy, pre-edit gate, completion gate, blocking rules, and review checklist. It is the disk-backed anchor that downstream implementation and review must reload after context compaction, resume, or stage transitions.
- `development` holds scope, planned changes, and implementation steps.
- `test` holds the test strategy, test cases, and coverage gaps.
- `uiDesign` is always explicit. When `docs/ui-design/**/*.pen`, `ui-prototype.md`, or user-provided UI design is explicitly bound to the current feature or automatically matched to the current feature / requirement terms, it records the design source evidence path, frame / UI-state mappings, shared component and style contract, visual evidence, blocking rules, and review checklist. When repository design files exist but cannot be matched, it records `candidate-found` and requires human relevance confirmation. When no design source is found, it records `no-design-source` and still requires UI implementation to follow existing public components and styles.
- `developmentSpecs` is always explicit. It records the `docs/specs/**` scan evidence, applicable rules, default required rule paths, blocking rules, and review checklist. Missing specs are a setup gap that must be reviewed before implementation; they are not permission to ignore rules.
- `tddFirstOrder` must record red evidence before implementation and green evidence after implementation.
- `verificationCommands` must name the commands whose reports are expected under `.nucleus/tests/<workflowRunId>/**`.
- `failureRecoveryActions` must say how to block and return to review when red/green verification is missing.
- The Markdown plan focuses on how to implement and verify; it must not restate product scope that belongs in `prd.md`, `feature.md`, or design docs.
- The JSON plan is not the primary human review surface.
- The plan is not executed development facts.
- The planned test cases are not executed test reports.
- UI design evidence in the plan is not a substitute for later Pencil frame export, browser screenshots, or human visual review evidence when UI design sources exist.
- `specAnchor` evidence is not a substitute for reading the referenced specs or UI design source during implementation. It is a manifest that tells the agent exactly what to reload and how to detect stale evidence.
