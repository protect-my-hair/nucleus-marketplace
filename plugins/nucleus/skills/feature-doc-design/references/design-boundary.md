# Feature Doc Design Boundary

- `docs/features/**` output is review input until human review accepts it.
- Existing primary features may be updated through a managed review block.
- Mapping candidates may create `candidateFeaturePath` directly as a reviewable `feature.md` even when the formal feature file does not exist yet.
- `.nucleus/runs/**` stores process evidence, gate reports, write manifest, blockers, and result package; it does not store the primary feature document draft.
- Protected `docs/requirement/**` and legacy paths block the run.
