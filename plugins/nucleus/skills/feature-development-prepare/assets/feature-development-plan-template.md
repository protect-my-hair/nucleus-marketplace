# 特性实施计划

状态：等待 `feature-development-plan-review.subagentPreReview`；材料可提交人工审查后，再等待人工计划评审
特性：`<docs/features/.../feature.md>`
工作流运行号：`<workflowRunId>`
机器事实源：`.nucleus/runs/<workflowRunId>/feature-development-plan.json`

> 本计划只说明如何落地。需求范围、产品行为、方案取舍以上游 PRD、feature.md、需求方案和特性设计文档为准。

## 1. 输入锚点

| 输入 | 路径 | 用途 |
|---|---|---|
| 特性文档 | `<feature.md>` | 产品能力与验收行为来源 |
| 运行上下文 | `.nucleus/context/<workflowRunId>.json` | workflow 输入、写入边界和人工门禁来源 |
| 上游输入 | `<requirement-or-decomposition-artifact>` | 需求或拆解输入来源 |
| spec anchor | `.nucleus/runs/<workflowRunId>/spec-anchor.json` | 压缩 / 恢复 / 阶段切换后必须重读的规范锚点 |

## 2. 落地路径

1. 写或选择能先失败的测试，并记录 red 证据。
2. 按任务顺序完成最小实现。
3. 运行验证命令并记录 green / unit 证据。
4. 汇总证据，先完成 `feature-development-plan-review.subagentPreReview`，材料可提交人工审查后再回到人工评审或下游实现 workflow。

## 3. 改动地图

| 区域 | 文件 / 路径 | 动作 | 落地说明 |
|---|---|---|---|
| `<assetKind>` | `<pathHint>` | `<operation>` | `<reason>` |

## 4. TDD 实施任务

### Task `<n>`: `<任务名>`

**目标**：`<description>`

**依赖**：`<dependsOn>`

**预计改动**：
- 测试：`<test target>`
- 实现：`<implementation target>`
- 证据：`<expected evidence>`

**步骤**：
- [ ] 写或选择能先失败的测试，并记录 red 证据。
- [ ] 确认 red 失败原因与当前任务目标一致。
- [ ] 完成最小实现或调整。
- [ ] 运行验证命令并记录 green / unit 证据。
- [ ] 将任务证据写入 `.nucleus/tests/<workflowRunId>/**` 或对应 gate。

## 5. 开发规范约束

Spec anchor：`.nucleus/runs/<workflowRunId>/spec-anchor.json`
Facts manifest：`<factsManifestHash>`
Anchor 状态：`<ready|setup-gap|incomplete>`

必须重读规范的时机：

- workflow-stage-start
- before-source-or-style-edit
- after-context-compact-or-resume
- before-multi-review
- before-delivery-closure

Spec anchor 阻塞规则：

- [ ] 上下文压缩、恢复或阶段切换后，不得依赖摘要继续实现；必须从磁盘重读 spec anchor 和其 source evidence。
- [ ] completion gate 未重新计算 changed files -> applicable rules -> evidence coverage 前，不得声称完成。

状态：`<available|missing>`
证据：`.nucleus/runs/<workflowRunId>/development-specs-evidence.json`

| 规范规则 | 分类 | 状态 |
|---|---|---|
| `docs/specs/rules/ui-design-conformance.md` | ui-design | `<exists|missing>` |
| `docs/specs/rules/design-system-style.md` | design-system | `<exists|missing>` |
| `docs/specs/rules/verification-evidence.md` | verification | `<exists|missing>` |

- [ ] 已读取与当前 diff 相关的 `docs/specs/rules/**`。
- [ ] 如果 `docs/specs/**` 缺失，计划评审已记录 setup gap，并明确实现前补齐或取得人工计划豁免。
- [ ] 规范与 UI 设计源、公共组件或实施计划冲突时，已回到计划评审记录取舍。

## 6. UI 设计约束

状态：`<required|candidate-found|no-design-source>`
证据：`.nucleus/runs/<workflowRunId>/ui-design-evidence.json`

| 设计源 | 状态 | 用途 |
|---|---|---|
| `<docs/ui-design/...>` | `<exists|missing>` | Pencil 设计稿、用户提供设计或 UI 原型说明 |

| 映射状态 | Pencil frame / UI 状态 | 目标页面 / 弹窗 / Tab | 必要证据 |
|---|---|---|---|
| `<pending-export|ready>` | `<frameName>` | `<route-or-state>` | `.nucleus/tests/<workflowRunId>/ui-screenshots/...` |

`pending-export` 不是可实施状态；写 UI 源码前必须导出或读取真实 frame / 状态，把映射补成 `ready`。

公共组件和样式契约：

- [ ] 已读取相邻页面、公共组件、全局样式、设计 token 或既有页面级样式。
- [ ] UI 实现优先复用公共组件和既有后台页面模式；新增样式有明确理由。
- [ ] 没有使用未确认存在的 CSS 类名。
- [ ] 如果状态是 `candidate-found`，计划评审结论已记录候选设计稿是否对应当前特性；相关则已补 frame 映射，不相关则已记录理由。
- [ ] 如果有 Pencil 设计稿，截图或人工视觉证据已对照到每个相关 frame。

## 7. 验证矩阵

| 验证层级 | 命令 | 覆盖内容 | 证据路径 | 阻塞 |
|---|---|---|---|---|
| project | `<command>` | 当前特性实现后的行为与测试证据 | `.nucleus/tests/<workflowRunId>/unit-report.json` | 是 |

## 8. 失败处理

| 失败点 | 判断方式 | 处理动作 | 回到哪一步 |
|---|---|---|---|
| 验证或证据缺失 | 命令失败、red/green 证据缺失或 gate 阻塞 | 记录 blocker 并停止推进 | 计划预审或对应 TDD 任务 |

## 9. 评审检查点

- [ ] Markdown 计划与 JSON 机器事实源指向同一 workflowRunId 和 featurePath。
- [ ] 任务顺序能先测试后实现。
- [ ] 每个任务都有明确文件、命令和证据路径。
- [ ] 计划、实现证据和评审输入绑定同一个 `factsManifestHash`。
- [ ] 计划已列出适用 `docs/specs` 规则；缺失时已有 setup gap 和人工计划处理结论。
- [ ] UI 设计源存在且对应当前特性时，计划已列出 Pencil frame 或用户设计稿映射、公共组件契约和视觉证据路径。
- [ ] 仓库存在候选 UI 设计源但无法自动匹配当前特性时，`feature-development-plan-review.subagentPreReview` 后的计划评审结论已记录相关性判断。
- [ ] 计划通过后，仍必须等 `feature-development-plan-review.subagentPreReview` 结论为材料可提交人工审查，并取得明确人工计划结论，才能开始写源码或测试。
- [ ] 没有把 `result.json`、`summary.md` 或子代理预审报告当成人工批准事实。

## 10. 下一步问题

实施计划是否通过评审，可以进入实现阶段？
