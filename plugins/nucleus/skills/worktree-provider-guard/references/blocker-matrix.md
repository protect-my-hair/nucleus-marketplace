# Blocker Matrix

| 场景 | blocker |
|---|---|
| dirty planned write / non-git write | `QUALITY_GATE_FAILED` |
| high-risk write missing linked worktree | `HUMAN_APPROVAL_REQUIRED` |
| protected requirement write / path escape | `COMMAND_POLICY_VIOLATION` |
| legacy path | `LEGACY_PATH_RISK` |
| missing provider evidence | `PROVIDER_HEALTH_UNAVAILABLE` |
| missing session binding | `SESSION_BINDING_MISSING` |
| unsafe output symlink | `RUNNER_WRITE_BOUNDARY_VIOLATION` |
