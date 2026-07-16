# Blocker Matrix

| 场景 | blocker |
|---|---|
| 缺 primary feature | `MISSING_PRIMARY_FEATURE` |
| prompt-only 或 summary-only evidence | `CODE_FACTS_TOOL_SOURCE_MISSING` |
| wrong run / stale evidence | `TOOL_READINESS_GAP` |
| plannedWrites 试图写 production docs/source/tests | `COMMAND_POLICY_VIOLATION` |
| guard report 已阻塞 | 继承 guard blockers |
| high risk review | `HUMAN_APPROVAL_REQUIRED` |
