# Delivery Closure Boundary

- Closure output is review input only.
- PR/MR draft text is not a created PR/MR.
- Missing evidence must be explicit in `missingEvidenceBlockers`.
- Feature delivery evidence must include spec anchor and non-empty spec compliance body coverage; stale facts manifests block closure.
- Spec compliance body coverage must prove applicable rules, required evidence, UI design coverage, visual evidence, and public component / style evidence when they apply; a passed quality gate without this body is not enough.
- Required UI design coverage blocks closure when any frame mapping remains `pending-export`, when screenshots / visual review are missing, or when public component / style contract evidence is absent.
- Blocking gates or missing test reports produce `FAILED_BLOCKED`, but the closure candidate should still be written when prior result is trustworthy.
- Protected `docs/requirement/**` and legacy paths block the run.
