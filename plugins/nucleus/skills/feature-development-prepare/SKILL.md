---
name: feature-development-prepare
description: Use when 当前特性的真实依赖已存在，需要为它准备可评审的实施计划。
---

# 特性开发准备

> 前置：使用本 Skill 前，先按 `using-nucleus` 完成 Nucleus 入口识别（Claude Code 会话由插件 SessionStart hook 自动注入该纪律）。

## 核心原则

实施计划必须绑定当前阶段真实依赖；它不是脱离 primary feature、特性文档、需求输入和已存在 UI 设计源的普通任务清单。

<HARD-GATE>
当前特性没有明确 primary feature、标准 `docs/features/**/feature.md` 或可读的需求 / 拆解输入时，不得生成实施计划，不得写源码、测试、正式文档、提交或 PR/MR。

生成实施计划前必须扫描目标仓库 `docs/specs/**` 规范事实源，并把适用 rules、缺失 rules 或 setup gap 写入 `developmentSpecs`；缺失规范不得被静默当作“无要求”。

生成实施计划前必须把 primary feature、需求输入、`docs/specs/**` 和 UI 设计源发现结果固化为 `.nucleus/runs/<workflowRunId>/spec-anchor.json`；实施计划必须包含 `specAnchor`，声明 facts manifest hash、reload policy、pre-edit gate 和 completion gate，供上下文压缩 / 恢复 / 阶段切换后重读。

发现 `docs/ui-design/**/*.pen`、`docs/ui-design/**/ui-prototype.md` 或用户 / context 明确提供 UI 设计源时，实施计划必须先区分“当前特性相关设计源”和“仓库候选设计源”；相关设计源必须把 UI 设计源、Pencil frame / UI 状态映射、公共组件 / 公共样式契约和视觉证据路径写成阻塞型验收项；候选设计源必须进入人工计划确认，未确认相关性前不得写 UI 源码。

请求开发计划人工评审前，必须先按 `_shared/references/subagent-precheck-protocol.md` 执行 `subagentPreReview` 子代理预审；未取得“材料可提交人工审查”预审结论时，不得请求人工批准计划。
</HARD-GATE>

## 什么时候使用

使用本 Skill：

- 在当前阶段 context 中已有恰好一个 primary feature，且 `docs/features/**/feature.md` 与需求 / 拆解输入可读时，为该特性准备实施计划。
- 生成回链到 primary feature、特性文档和需求 / 拆解输入的可评审实施计划：Markdown 是人工计划主入口，JSON 是机器事实源和下游输入。

不要使用本 Skill：

- 当前特性文档缺失、需求 / 拆解输入缺失、没有明确单一 primary feature 时。
- 改源码、测试、特性文档、需求文档，或提交、推送、创建 PR/MR、关闭缺陷。
- 把计划写成脱离特性文档的独立 coding checklist。

## Checklist

启动本 Skill 后，必须先为每一项创建宿主 todo/task，并按顺序逐项推进、逐项更新状态；Claude Code 用 TodoWrite 或等价宿主 todo，Codex 用计划 / 任务工具。`.nucleus/runs/**`、`summary.md`、`result.json` 只能记录事实，不能替代宿主任务、人工计划确认或人工评审事实。

1. **读取 context 和输入**
   完成证据：已读 `.nucleus/context/<workflowRunId>.json`，以及声明 read-only 的需求方案 artifact。
   STOP：未读 context 或需求拆解输入时，不得生成任何计划。

2. **校验恰好一个 primary feature 且 feature.md 存在**
   完成证据：context 中恰好一个 `features[].role=primary`，且其 `docs/features/**/feature.md` 已存在。
   STOP：缺 primary、多于一个 primary，或 primary feature 文件不存在时，返回 `FAILED_BLOCKED`。

3. **校验需求 / 拆解输入可读**
   完成证据：需求 / 拆解输入 artifact 存在、路径合法、read-only 且已记录 hash。
   STOP：输入缺失、不可读、路径越界或写策略不符合边界时，`ALERT_AND_BLOCK`。

4. **发现 UI 设计源并建立约束**
   完成证据：已扫描 context `inputArtifacts` 和目标仓库 `docs/ui-design/**`，写出 `.nucleus/runs/<workflowRunId>/ui-design-evidence.json`；显式输入或自动匹配当前特性的 Pencil / 用户设计源时，计划包含 frame / 状态映射、公共组件 / 公共样式契约、视觉证据路径和阻塞规则；仅发现仓库候选设计源时，计划标记 `candidate-found` 并要求人工计划确认相关性；未发现时，计划显式声明 `no-design-source`，并要求 UI 改动仍遵循现有公共组件和样式。
   STOP：声明的 UI 设计源缺失、路径越界，或相关设计源没有 UI 验收项，或候选设计源没有人工相关性确认要求时，`ALERT_AND_BLOCK`。

5. **读取开发规范并建立约束**
   完成证据：已扫描目标仓库 `docs/specs/**`，写出 `.nucleus/runs/<workflowRunId>/development-specs-evidence.json`；计划包含 `developmentSpecs`，列出适用 rules、默认必读 rules、缺失状态、阻塞规则和评审检查点。
   STOP：发现 specs 与实施计划、UI 设计源或公共组件事实冲突时，不得继续生成可批准计划，必须把冲突写入评审材料；缺 specs 时必须记录 setup gap，不得静默跳过。

6. **生成 spec anchor**
   完成证据：写出 `.nucleus/runs/<workflowRunId>/spec-anchor.json`，包含 source evidence paths、facts manifest hash、rule catalog hash、UI design hash、reload policy、pre-edit gate、completion gate、blocking rules 和 review checklist。
   STOP：缺 spec anchor、缺 facts hash、或 anchor 没有声明压缩 / 恢复后重读规则时，不得生成可批准实施计划。

7. **创建宿主 todo/task**
   完成证据：本 Checklist 已落为宿主可见任务并逐项更新。
   STOP：未建宿主任务、仅靠 `.ac` 证据推进时，视为未开始。

8. **生成 Markdown 人读计划和 JSON 机器事实源**
   完成证据：`.nucleus/runs/<workflowRunId>/feature-development-plan.md` 作为人工评审主入口，`.nucleus/runs/<workflowRunId>/feature-development-plan.json` 作为机器事实源；二者都回链到 primary feature、特性文档、需求 / 拆解输入、`spec-anchor`、`docs/specs/**` 开发规范和 UI 设计源发现结果，并声明 TDD-first 顺序、验证命令、规范约束、UI 设计约束、预期 `.nucleus/tests/<workflowRunId>/**` 证据、失败恢复动作和人工评审 checklist。
   STOP：计划无法回链到 primary feature、特性文档和需求 / 拆解输入时，`ALERT_AND_BLOCK`；不得把计划写成独立 coding checklist。

9. **按共享协议预审**
   完成证据：针对计划的独立 reviewer 子代理 `subagentPreReview` 预审结论“材料可提交人工审查”，blocking / important 已整改并复核。
   STOP：未完成 `_shared/references/subagent-precheck-protocol.md` 预审前，不得请求人工计划确认。

10. **请求人工计划确认**
   完成证据：已向人请求计划确认并等待明确回复。
   STOP：向人请求计划确认前必须已有 `subagentPreReview` 且材料可提交人工审查；按 `_shared/references/interaction-format.md` 的确认型格式呈现；用户在确认前要求开始实现时，`ALERT_AND_BLOCK`。

11. **写 result package（NEEDS_HUMAN_REVIEW）**
   完成证据：计划生成后返回 `NEEDS_HUMAN_REVIEW`，过程证据写入 `.nucleus/runs/<workflowRunId>/`。
   STOP：用计划文件或 result package 替代人工确认事实时，视为未完成。

## 边界

- 读 `.nucleus/context/<workflowRunId>.json`；要求恰好一个 `features[].role=primary`，且其 `docs/features/**/feature.md` 已存在。
- 需求方案 artifact 声明 read-only 时只读。
- 开发规范只读扫描 `docs/specs/**`；本 Skill 只写规范发现证据和计划约束，不修改规范文件。
- UI 设计源只读扫描 `docs/ui-design/**` 和 context 明确声明的 UI 设计 artifact；本 Skill 只写 UI 设计发现证据和计划约束，不修改设计稿。
- 只写 spec anchor、可评审 Markdown 计划、JSON 机器事实源和过程证据到 `.nucleus/runs/<workflowRunId>/`。
- 计划生成后返回 `NEEDS_HUMAN_REVIEW`。
- 缺输入、多 primary、legacy 路径、受保护路径，或计划写入时工作区脏，返回 `FAILED_BLOCKED`。

本 Skill 不改源码、测试、特性文档、需求文档，不提交、不推送、不创建 PR/MR、不关闭缺陷。

## STOP 点

- primary feature、特性文档或需求 / 拆解输入缺失：`ALERT_AND_BLOCK`。
- 缺 `.nucleus/runs/<workflowRunId>/spec-anchor.json`，或计划缺 `specAnchor`：`ALERT_AND_BLOCK`。
- `docs/specs/**` 缺失但计划没有记录 setup gap，或存在适用规范但计划没有列入 `developmentSpecs`：`ALERT_AND_BLOCK`。
- 当前特性相关 UI 设计源已存在但计划没有 frame / 状态映射、公共组件 / 公共样式契约和视觉证据路径：`ALERT_AND_BLOCK`。
- 仓库存在候选 UI 设计源但计划没有要求人工计划确认相关性：`ALERT_AND_BLOCK`。
- 计划无法回链到 primary feature、特性文档和需求 / 拆解输入：`ALERT_AND_BLOCK`。
- 用户要求计划确认前就开始实现：`ALERT_AND_BLOCK`。

## 禁止

- 把实施计划写成独立 coding checklist。
- 发现当前特性相关 Pencil / UI 设计源后只写“遵循设计”口号，不列具体 frame、页面状态、公共组件契约和证据路径。
- 把 `docs/specs/**` 缺失静默解释为“没有规范要求”，或绕过已有 rules 直接开发。
- 把仓库里任意 `.pen` 都误判成当前特性设计稿，或把候选设计稿静默当作无关设计跳过确认。
- 把 `feature-development-plan.json` 当成人工评审主入口。
- 把上游 review report、summary 或 result package 当成本阶段人工确认事实。
- 在计划确认前写源码或测试。
- 用计划文件或 result package 替代人工确认事实。

## Runtime 边界

runtime 脚本只做确定性辅助：读取 context、校验 primary feature 与输入、生成计划与过程证据。脚本失败、依赖缺失或 context 不满足时必须阻塞并记录原因，不得手工模拟正常产物。runtime 只引用打包的 Skill 资产和 `skills/_shared/nucleus_runtime/`，不引用 root `harness/` 或 root `scripts/`。

```bash
python3 skills/feature-development-prepare/scripts/feature_development_prepare.py prepare \
  --repo-root <target-repo> \
  --context <target-repo>/.nucleus/context/<workflowRunId>.json
```
