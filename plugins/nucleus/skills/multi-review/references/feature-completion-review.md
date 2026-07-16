# Feature Completion Review

用于当前特性完成后的多维评审。评审目标不是让实现机械贴合原方案，而是确认当前实现是否客观满足特性设计和实施计划，且没有遗漏或越界。

必须同时覆盖：

- code-review：实现质量、架构一致性、测试有效性、无关改动。
- 方案一致性：实现是否满足特性设计承诺的产品能力、数据、接口、权限、外部依赖、风险和用户可见边界。
- 计划满足度：实现是否覆盖实施计划列出的改动区域、验证方式和风险处理。
- Spec anchor 一致性：实现、测试、截图和评审证据是否绑定同一个 `specAnchor.factsManifestHash`；上下文压缩、恢复、阶段切换后是否重读 spec anchor 及其 source evidence。
- 开发规范一致性：实现和验证是否遵循实施计划 `developmentSpecs` 及适用的 `docs/specs/rules/**`；缺失规范是否已有人工计划豁免或补齐证据。
- UI 设计一致性：当实施计划 `uiDesign.applicability=required` 时，必须对照 UI 设计源、Pencil frame / 用户设计状态、公共组件 / 公共样式契约和截图 / 人工视觉证据；当 `candidate-found` 且 diff 修改 UI 时，必须先确认人工计划已判定候选源无关或已回到计划补齐 required 映射；当 `no-design-source` 但 diff 修改 UI 时，必须确认实现遵循现有公共组件和既有样式。

评审报告的 `reviewedArtifacts` 必须实际列出 `spec-anchor.json`、`development-specs-evidence.json`、`ui-design-evidence.json` 和 `feature-development/spec-compliance-evidence.json`；只填写 `requiredDomainsCovered` 不能证明评审发生过。

判断差异时：

- 如果实现与方案不同但更简单、更稳健、更符合现有架构，且不改变 scope、接口、数据、权限、外部依赖或用户可见行为，应保留实现，并记录需要同步更新的设计 / 计划证据。
- 如果实现改变了 scope、接口、数据、权限、外部依赖、风险假设或用户可见行为，必须标记为阻塞，要求回到实施计划或特性设计评审节点。
- 如果实现遗漏计划项，必须标记为阻塞或重要问题，并列出缺失证据。
- 如果缺少 `specAnchor`、factsManifestHash stale、未执行 completion gate，或没有按 changed files 重新计算 applicable rules -> evidence coverage，应标记为阻塞。
- 如果缺少 `developmentSpecs`、未读取适用 `docs/specs/rules/**`，或规范缺失但没有人工计划处理结论，应标记为阻塞。
- 如果 UI 设计源存在但缺 frame 映射、截图 / 人工视觉证据、公共组件契约复核，或页面视觉明显偏离设计源，应标记为阻塞，要求回到实施计划或 UI 实现整改。
- 如果存在候选 UI 设计源但缺少人工相关性确认，且实现修改 UI，应标记为阻塞。
- 如果实现使用不存在的 CSS 类、跳过公共页面布局模式，导致页面退化为原生排版，应标记为阻塞。
- 如果当前证据无法判断，应标记为 `unverifiable`，不得用猜测结论放行。

评审报告不得声称人工已批准 PR、已同意合入或已批准发布。
