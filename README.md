# ⚛️ Nucleus

> **Engineering Workflow Discipline Plugin · For Claude Code / Codex**

Nucleus is a workflow plugin installed inside an AI coding agent. It does not write more code for you; instead, it ensures that every output the AI produces in your code repository is **structurally verifiable, auditable at its boundaries, and traceable**.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Claude%20Code%20%7C%20Codex-blueviolet)](https://claude.ai/code)
[![Version](https://img.shields.io/badge/Version-1.2.0-green)](plugins/nucleus/.claude-plugin/plugin.json)

---

## 📌 Contents

- [Product Overview](#-product-overview)
- [Installation and Usage](#-installation-and-usage)
- [Skill Landscape](#-skill-landscape)
- [Competitive Analysis](#-competitive-analysis)
- [Under the Hood](#-under-the-hood)
- [Maintenance](#-maintenance)

---

## 🧭 Product Overview

### What problem does it solve?

When using AI for software development, one class of problems is harder to handle than "AI wrote incorrect code":

> **The AI has finished writing, but you do not know what it did, which decisions it based on, or whether the output counts as valid.**

| 🔴 Common pain point | What it looks like |
|---|---|
| Starting to write before requirements are clear | AI treats a vague description as a requirement and generates code without clarification |
| Broken evidence chain | Review passed, but no one knows which version was confirmed by a human |
| AI self-certification | Reviewer and implementer are on the same chain, so the AI approves its own work |
| Decisions cannot be traced | All decisions exist only in conversation history and disappear after compaction |

**Nucleus's answer**: make "output credibility" a first-class citizen of the workflow.

- ✅ Every Skill has a structured JSON Schema input/output contract
- ✅ Write boundaries are enforced at runtime; violations are blocked immediately
- ✅ An independent pre-review subagent must run before a human review request is sent
- ✅ The failure strategy is `ALERT_AND_BLOCK`, with no silent degradation

### Target users

| User type | Why it fits |
|---|---|
| 📋 Engineering teams with a code review process | AI output needs to enter the existing review process and requires an evidence chain |
| 🔍 Engineering teams with quality requirements for AI output | They cannot accept "AI pretending to finish" and need structured verification |
| 🔄 Teams iterating continuously on an existing codebase | GitLab / GitHub projects with an `AGENTS.md` file in the repository |

---

## 🚀 Installation and Usage

### Prerequisites

Before installing Nucleus, confirm the following conditions:

- [ ] [Claude Code](https://claude.ai/code) or Codex is installed
- [ ] `AGENTS.md` exists in the root of the target code repository (Nucleus treats it as the highest source of truth)
- [ ] The target repository has been initialized as a git repository

> ⚠️ **Note**: `AGENTS.md` is a required prerequisite for Nucleus to run. If it is missing, `safe_repo_root()` reports an error and blocks execution.

### Installation steps

**Claude Code**

```bash
# Step 1: Add the Marketplace
/plugin marketplace add git@github.com:protect-my-hair/nucleus-marketplace.git

# Step 2: Install the plugin
/plugin install Nucleus@nucleus-marketplace

# Step 3: Update (later)
/plugin marketplace update && /plugin update Nucleus@nucleus-marketplace
```

**Codex**

```bash
codex plugin marketplace add git@github.com:protect-my-hair/nucleus-marketplace.git
codex plugin add Nucleus@nucleus-marketplace
```

After installation, the Claude Code SessionStart hook automatically injects the `using-nucleus` entry discipline when a session starts; no manual loading is required.

### Typical workflow: from requirements to delivery

Using "adding a CSV export feature to an existing product" as an example, here is the complete core path:

| Step | Skill | AI behavior | Human checkpoint |
|---|---|---|---|
| **1. Start the session** | `using-nucleus` (automatic) | SessionStart hook injects the entry discipline | — |
| **2. Analyze requirements** | `requirement-analysis` | Identifies requirement gaps and generates a PRD for review | ✋ Confirm PRD |
| **3. Establish context** | `nucleus-context` | Generates `workflowRunId` and writes it to `.nucleus/context/` | — |
| **4. Plan implementation** | `feature-development-prepare` | Scans spec anchors, generates a plan containing `plannedWrites`, and performs runtime boundary checks | ✋ Approve plan |
| **5. Develop the feature** | `feature-development` | Runs a 15-step task sequence and multi-review (design compliance + code quality) | ✋ Confirm remediation |
| **6. Test** | `test-generation-execution` | Generates candidate test assets → executes them → writes a structured report | ✋ Approve test assets |
| **7. Deliver** | `delivery-evidence-closure` | Aggregates evidence and generates a PR/MR draft | ✋ Final confirmation |

> 🔒 **Before every ✋ checkpoint**, Nucleus forcibly runs `subagentPreReview`—an independent subagent pre-review—and only allows a human confirmation request after it passes.

After completion, the target repository has this artifact structure:

```
.nucleus/
├── context/
│   └── wfr-20260716-a1b2c3.json       # Task context (requirements, feature definition)
└── runs/
    └── wfr-20260716-a1b2c3/
        ├── result.json                  # Final result package (Nucleus.result.v1 schema)
        ├── asset-boundary-gate.json     # Write-boundary audit record
        ├── architecture/                # Architecture impact assessment (if any)
        └── tests/                       # Test execution report
```

---

## 🗂️ Skill Landscape

Nucleus provides 26 Skills covering the entire software development lifecycle:

### Core workflow Skills

| Skill | Stage | Responsibility | Output Schema |
|---|---|---|---|
| `using-nucleus` | Entry | Session entry discipline and routing to a specific Skill | — |
| `nucleus-context` | Context | Generates/validates context bound to `workflowRunId` | `nucleus-context.v1` |
| `requirement-analysis` | Requirements | PRD generation, requirement feasibility and effort assessment | `nucleus-requirement-analysis-package` |
| `requirement-decomposition` | Requirements | Decomposes requirements into deliverable units | `nucleus-requirement-decomposition-candidate` |
| `feature-development-prepare` | Feature preparation | Implementation plan generation and spec anchor scanning | `nucleus-feature-development-plan` |
| `feature-development` | Feature development | Feature-group execution and multi-review gating | `nucleus-feature-development-task-list` |
| `feature-implementation` | Feature development | Runtime for implementing an individual feature | — |
| `test-generation-execution` | Testing | Test asset generation and execution with structured reporting | `nucleus-test-run-report` |
| `delivery-evidence-closure` | Delivery | Evidence aggregation and PR/MR draft generation | `nucleus-delivery-closure-candidate` |
| `result-package-build` | General | Builds the `Nucleus.result.v1` result package | `nucleus-result.v1` |

### Supporting Skills

| Skill | Responsibility |
|---|---|
| `requirement-analysis` series (5) | Requirement assessment, branching, design, feature mapping, and solution design |
| `architecture-impact-verify` | Architecture impact assessment; required before high-risk write operations |
| `defect-intake-rca` | Defect intake and root-cause analysis |
| `multi-review` | Multi-dimensional code review orchestration |
| `knowledge-index-verify` | Verification of code-fact evidence |
| `session-binding` | Session binding and identity verification |
| `delivery-workflow-integration` | Delivery workflow integration |
| `feature-doc-design` | Feature documentation design |
| `worktree-provider-guard` | Git worktree provider health check |
| `host-tool-setup` | Host tool initialization guidance |
| `target-repo-setup` | Nucleus initialization for the target repository |
| `setup` | Plugin initialization |

---

## ⚖️ Competitive Analysis

The main plugins comparable to Nucleus on the market are **Superpowers** (Prime Radiant) and **Trellis**. All three address the question of "how an AI coding agent can do software development well," but their starting points are fundamentally different.

### Design philosophy

| | 🟡 Superpowers | 🔵 Trellis | ⚛️ Nucleus |
|---|---|---|---|
| **Core identity** | Methodology toolbox | Task state machine | Workflow discipline guard |
| **Fundamental assumption** | If AI follows the right process, the output is good | Conversations disappear but files do not; state must persist | Following the process correctly is not enough; the output itself must be structurally verifiable |
| **Core problem** | AI does not follow the correct process | Long-task state is lost across sessions | AI output is untrustworthy and untraceable |

**The shared blind spot of Superpowers and Trellis**: both assume that "as long as the process is followed correctly, the output is trustworthy."

Nucleus fills exactly this blind spot—**following the process correctly does not mean that every output is structurally correct, within valid boundaries, and independently verified before review**. On top of "how to do it," Nucleus additionally governs "whether what was produced counts as valid."

### Feature comparison

| Capability | 🟡 Superpowers | 🔵 Trellis | ⚛️ Nucleus |
|---|---|---|---|
| **Workflow organization** | Linear stage gating | Three-stage state machine + hook injection | Chained Skill dependencies bound to `workflowRunId` |
| **Artifact structure** | Markdown documents | Markdown documents | Strict JSON Schema validation (26 schemas) |
| **Write-boundary constraints** | Documentation convention, relying on descriptions | Documentation convention, relying on descriptions | Runtime enforcement by `asset_boundary.py` |
| **Review mechanism** | Dispatched by a controller and executed in the main chain | Self-repair by a check agent + Phase rollback | Independent pre-review is mandatory before human review and isolated from the main chain |
| **Cross-session state** | Restored through ledger files + git log | `workflow-state` marker block + hook injection | File binding through `workflowRunId` |
| **Git Worktree** | ✅ Mandatory independent worktree | ❌ None | ⚙️ Optional (`worktree-provider-guard`) |
| **Failure strategy** | 4 states, with partial self-repair | Self-repair + upward rollback, with partial silent tolerance | `ALERT_AND_BLOCK`, with no silent degradation |
| **Legacy path detection** | ❌ None | ❌ None | ✅ Detects `.autocode/`, `.claude/notepads/`, etc. |
| **PMS machine integration** | ❌ Markdown artifacts | ❌ Markdown artifacts | ✅ `result.json` can be consumed directly by automation |
| **Multi-platform support** | Claude Code, Cursor, Codex, Copilot CLI, Kimi | Claude Code, Cursor, Codex | Claude Code, Codex |
| **Learning curve** | 🟡 Medium | 🟡 Medium | 🔴 High (requires `AGENTS.md` + understanding chained dependencies) |

### Selection recommendations

<table>
<tr>
<th>🟡 Choose Superpowers if</th>
<th>🔵 Choose Trellis if</th>
<th>⚛️ Choose Nucleus if</th>
</tr>
<tr>
<td>

- You need a unified methodology across multiple platforms
- You value git worktree branch isolation
- Your team is establishing AI development practices

</td>
<td>

- Task cycles are long and frequently require cross-session recovery
- You need mature task directories and accumulated specs
- You prefer AI self-repair over hard blocking

</td>
<td>

- Your team already has a code review process and needs to integrate AI output
- You require a structured, auditable evidence chain for every task
- You cannot accept "AI pretending to finish" and would rather stop than accept an incomplete result

</td>
</tr>
</table>

---

## 🔬 Under the Hood

### 1️⃣ workflowRunId: the unique identifier for a task

When each development task starts, `nucleus-context` generates a unique `workflowRunId`, and all subsequent Skills bind to this ID. This is not merely a naming convention—before each Skill executes, it verifies that prerequisite artifacts exist; if any are missing, execution is blocked.

```python
# paths.py — all artifact paths are locked through workflowRunId
def relative_run_path(workflow_run_id: str, filename: str) -> str:
    run_id.validate_run_or_diagnostic_id(workflow_run_id)
    return f".nucleus/runs/{workflow_run_id}/{filename}"
```

| Artifact type | Path |
|---|---|
| Task context | `.nucleus/context/<runId>.json` |
| Run result package | `.nucleus/runs/<runId>/result.json` |
| Write-boundary record | `.nucleus/runs/<runId>/asset-boundary-gate.json` |
| Test report | `.nucleus/tests/<runId>/level-report.json` |
| Architecture assessment | `.nucleus/runs/<runId>/architecture/**` |

### 2️⃣ asset_boundary.py: runtime enforcement of write boundaries

Superpowers and Trellis rely on Markdown conventions for write boundaries ("do not write to this directory"). Nucleus enforces them at runtime:

```python
# asset_boundary.py
LEGACY_PREFIXES = (".autocode/", ".claude/notepads/", "docs/bugfix/")

def _path_violation(path: str, allow_requirement_write: bool):
    for prefix in LEGACY_PREFIXES:
        if canonical.startswith(prefix):
            return "LEGACY_PATH_RISK", f"Matched legacy risk path: {canonical}"
    if canonical.startswith("docs/requirement/") and not allow_requirement_write:
        return "COMMAND_POLICY_VIOLATION", f"Regular workflow is not authorized to write docs/requirement/**"
```

| Path type | Handling |
|---|---|
| `.autocode/**`, `.claude/notepads/**`, `docs/bugfix/**` | `LEGACY_PATH_RISK` — read-only probing; writes are prohibited |
| `docs/requirement/**` (unauthorized) | `COMMAND_POLICY_VIOLATION` — blocked |
| Absolute paths or paths containing `..` | `COMMAND_POLICY_VIOLATION` — blocked |
| `.nucleus/**`, `docs/features/**` (authorized) | ✅ Writes allowed |

### 3️⃣ subagentPreReview: a pre-review gate independent of the main chain

Superpowers dispatches its reviewer within the main chain. The reviewer and implementer share the same context chain, creating a risk of self-validation bias.

Nucleus's `subagentPreReview` is a fully independent mandatory gate:

| Property | Description |
|---|---|
| **Trigger timing** | Before any "please review" request is sent to a human |
| **Subagent identity** | A brand-new subagent that does not inherit the main-chain context and receives only the materials to be reviewed |
| **Pass condition** | It must explicitly output "the materials can be submitted for human review" |
| **When missing** | `HARD-GATE` blocks execution; do not ask the user "did the review pass?" |

```markdown
# using-nucleus SKILL.md — HARD-GATE
Before any human review / human assessment / human verification request is sent to the user or PMS,
an independent reviewer subagent must first be scheduled through the target workflow's subagentPreReview;
without pre-review, do not ask "did the review pass?".
```

> ✅ Every "please review" request you receive has already gone through an independent pre-review; it was not approved by the AI talking to itself.

### 4️⃣ JSON Schema data contracts

Nucleus is the only one of the three products with structured data contracts—Superpowers and Trellis produce Markdown and rely on conventions rather than validation.

| Schema | Purpose |
|---|---|
| `nucleus-context.schema.json` | Defines the context input structure |
| `nucleus-result.schema.json` | Result package contract (`Nucleus.result.v1`) |
| `nucleus-test-run-report.schema.json` | Test report structure |
| `nucleus-feature-development-plan.schema.json` | Implementation plan structure |
| `nucleus-delivery-closure-candidate.schema.json` | Delivery evidence structure |
| … 26 in total | Covers all artifacts across the entire workflow |

The `status` field in `result.json` accepts only enum values:

| Status | Meaning |
|---|---|
| `COMPLETED` | The current step is complete and downstream work may continue |
| `NEEDS_HUMAN_REVIEW` | Waiting for human confirmation |
| `FAILED_BLOCKED` | Blocked; must not continue |

Automation systems and PMS integrations can consume `.nucleus/runs/<workflowRunId>/result.json` directly without parsing human language.

### 5️⃣ ALERT_AND_BLOCK: no degradation on failure

When Trellis's `trellis_config.py` encounters missing configuration, it silently returns `{}` and lets the workflow continue. Nucleus takes the opposite approach:

```markdown
# policy-pack.md
When critical inputs, write permissions, tests, review, provider health, session binding,
or the result package is missing, default to ALERT_AND_BLOCK.
Do not silently degrade, skip critical artifacts, or replace the result package with a natural-language summary.
```

| Trigger condition | Behavior |
|---|---|
| Critical input missing | `ALERT_AND_BLOCK` |
| Insufficient write permission | `ALERT_AND_BLOCK` |
| Review incomplete | `ALERT_AND_BLOCK` |
| Result package missing | `ALERT_AND_BLOCK` |
| Configuration read failure | `ALERT_AND_BLOCK` (do not silently return an empty value) |

> A workflow that stops is more valuable than one that "looks complete but has gaps." Engineering teams can handle an explicit block, but it is difficult to discover an artifact that quietly degraded.

---

## 🔧 Maintenance

```bash
# Pre-build distribution check (read-only)
python3 scripts/doctor.py --host all

# Build the marketplace
bash build-marketplace.sh
```

### Reading order for run results

| Object | Purpose | Priority |
|---|---|---|
| `.nucleus/runs/<runId>/summary.md` | Human reading: what was done, what comes next, and which items are candidates | Human first |
| `.nucleus/runs/<runId>/result.json` | Machine consumption: `qualityGates`, `blockers`, `changedFiles` | Automation authority |

> ⚠️ `summary.md` cannot replace the machine fields in `result.json`; the two have different responsibilities.

---

## 📄 License

MIT © [protect-my-hair](https://github.com/protect-my-hair)
