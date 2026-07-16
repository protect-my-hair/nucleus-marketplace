# Implementation Plan Review

评审顺序：

1. 先读 `feature-development-plan.md`。它是人工计划主评审面。
2. 再抽查 `feature-development-plan.json`。它是机器事实源，用来核对 `workflowRunId`、`featurePath`、TDD 顺序、验证命令和证据路径。
3. Markdown 与 JSON 不一致时，以“不一致”为评审问题，不得任选其一继续。

检查重点：

- Markdown 是否聚焦“如何落地”：输入锚点、落地路径、改动地图、TDD 任务、验证矩阵、失败处理和评审检查点。
- 实施计划是否绑定 primary feature、特性文档和需求 / 拆解输入。
- JSON 是否与 Markdown 指向同一 `workflowRunId`、`featurePath`、人工评审面和证据路径。
- 是否包含 TDD 和 `.nucleus/tests/**` 证据预期。
- 是否显式包含 `specAnchor`：必须指向 `.nucleus/runs/<workflowRunId>/spec-anchor.json`，包含 facts manifest hash、rule catalog hash、UI design hash、reload policy、pre-edit gate、completion gate、blocking rules 和 review checklist；缺少它时，计划无法抵抗上下文压缩后的规范漂移。
- 是否显式包含 `developmentSpecs`：必须列出 `docs/specs/**` 扫描证据、适用 rules、默认必读 rules、缺失状态、阻塞规则和评审检查点；缺少 `docs/specs/**` 时，必须记录 setup gap 和实现前补齐 / 人工豁免要求。
- 是否显式包含 `uiDesign`：发现与当前特性相关的 `docs/ui-design/**/*.pen`、`ui-prototype.md` 或用户提供 UI 设计源时，必须列出设计源证据、Pencil frame / UI 状态到 route / modal / tab 的映射、公共组件 / 公共样式契约和视觉证据路径；仅发现仓库候选设计源时，必须要求人工计划确认相关性；未发现设计源时，必须说明若修改 UI 将按现有公共组件和既有样式实现。

阻塞项：

- 缺少 `feature-development-plan.md`，或只提交 JSON 给人工审。
- Markdown 与 JSON 的 `workflowRunId`、`featurePath`、证据路径或验证命令不一致。
- Markdown 用范围复述替代落地步骤，无法指导实施。
- 计划脱离 primary feature、特性文档或需求 / 拆解输入。
- 计划混入其他特性或无关重构。
- 计划未确认就进入开发。
- 计划缺少 `specAnchor`，或 `specAnchor` 没有 reload policy / pre-edit gate / completion gate。
- 计划缺少 `developmentSpecs`，或发现 `docs/specs/**` 规范但未列入计划；缺少规范时没有 setup gap 和人工处理要求。
- 当前特性存在 UI 设计源，但计划缺少 UI 设计源证据、frame / 状态映射、公共组件 / 公共样式契约或视觉证据路径。
- UI 计划只写“遵循设计”或“视觉 checklist”，没有可核对的 frame、页面状态、截图 / 人工视觉证据路径和阻塞条件。
- 计划把仓库中任意 `.pen` 文件直接当成当前特性设计稿，或在存在候选设计源时没有要求人工确认相关性。

重要但可修订项：

- Markdown 保留过多“本次做 / 不做什么”的范围描述，而不是说明执行顺序、文件区域、测试和证据。
- 改动地图只有抽象区域，没有文件 / 路径线索。
- 失败处理没有说明回到哪个任务或评审点。
- `developmentSpecs` 只列路径，没有说明哪些 rules 对实现、UI 或验证产生阻塞约束。
- `specAnchor` 有 facts hash，但计划没有说明上下文压缩、恢复、写代码前和完成前如何重读 source evidence。
- UI 计划列了设计源，但没有指出需要读取哪些相邻页面、公共组件或公共样式文件。
