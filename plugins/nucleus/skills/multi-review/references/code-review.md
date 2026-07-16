# Code Review

检查重点：

- diff 是否只覆盖当前特性计划范围。
- 代码是否符合现有架构和局部模式。
- diff 是否绑定实施计划的 `specAnchor`，并在实现前重读 `.nucleus/runs/<workflowRunId>/spec-anchor.json` 及其 `sourceEvidencePaths`；上下文压缩 / 恢复后不得只依赖摘要继续。
- diff 是否遵循实施计划的 `developmentSpecs`，并已读取适用 `docs/specs/rules/**`；规范缺失时是否存在明确人工计划豁免或补齐证据。
- UI diff 是否按实施计划的 `uiDesign` 约束读取并复用了公共组件、公共样式、设计 token、相邻页面模式；使用的 CSS 类、组件和布局容器是否真实存在。
- 测试是否能证明当前特性行为。
- 是否有越界改动、未解释风险或无关重构。

阻塞项：

- 计划外功能。
- 缺少 spec anchor 读取证据、factsManifestHash stale，或没有执行 pre-edit gate 就写源码 / 样式。
- 计划外接口、数据、权限或外部依赖改动。
- 测试缺失或无法回指 featurePath。
- 忽略 `developmentSpecs` 或 `docs/specs/**` 规则；规范缺失却没有人工计划处理结论。
- 没有按 changed files 重新计算 applicable rules -> evidence coverage，就声称实现符合规范。
- UI 设计源存在时，代码没有对照 Pencil frame / 用户设计稿，或缺少计划要求的浏览器截图、人工视觉证据、frame 导出报告。
- UI 实现绕过公共组件 / 公共页面模式，或使用未定义 CSS 类导致页面退化为原生排版。
- 实施计划为 `candidate-found` 但代码已经修改 UI，且没有人工计划确认候选设计源无关或已补齐相关设计源映射。
- 发现 bug、破坏兼容或安全风险。
