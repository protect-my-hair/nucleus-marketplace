# Review Gate

architecture impact output 始终是 candidate：

- `candidateOnly=true`
- `reviewRequired=true`
- result status 为 `NEEDS_HUMAN_REVIEW` 或 `FAILED_BLOCKED`

high risk、cross-feature、cross-system 或 guard blockers 不能自动通过。
