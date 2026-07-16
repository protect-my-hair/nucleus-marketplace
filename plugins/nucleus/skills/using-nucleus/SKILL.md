---
name: using-nucleus
description: 会话起步即用。任何 Nucleus V2 任务（需求、设计、特性、缺陷、测试、交付、setup 或 PMS 协作）开始前必先加载，以读取共享规则、识别 context 缺口、阻塞不合规入口，并路由到最具体的 Nucleus Skill。
---

# Using Nucleus

<EXTREMELY-IMPORTANT>
只要有 1% 可能正在做 Nucleus 任务，就必须先完成本 Skill 的入口识别，再加载最具体的 Nucleus Skill 正文。这不是可选项，也不能用“这次很简单”“我已经知道怎么做”来绕过。如果你是被派去执行单一任务的子代理（已注入完整背景），可跳过本 Skill。
</EXTREMELY-IMPORTANT>

## 核心规则

在任何 Nucleus V2 工作开始前使用本 Skill：它只建立入口纪律，不实现具体 workflow，不替代具体 Skill，不调用 V1 命令。Nucleus 是 coding agent 内部插件 / 脚手架，任何 Nucleus 需求、设计、特性、缺陷、测试、交付、setup 或 PMS 协作任务，都必须先进入最具体的 Skill，再按该 Skill 的门禁执行。

<HARD-GATE>
未完成 Nucleus 入口识别前：
- 不得提问、不得写文件、不得运行具体 workflow runtime、不得生成候选产物
- 不得把用户原话直接整理成需求、设计、特性、缺陷、测试或交付结论。
- 不得把 summary、result、候选文件或推荐答案当成人工选择、审批或评审事实。
- 任何人工审查 / 人工评审 / 人工复核请求发给用户或 PMS 前，必须先按目标 workflow 的 `subagentPreReview` 调度独立 reviewer 子代理；未预审不得询问“是否评审通过”。
</HARD-GATE>

## 如何加载 Skill

- 先读目标仓库 `AGENTS.md`，以仓库规则作为最高事实源。
- Claude Code：使用 `Skill` tool 加载 Nucleus Skill；如果通过 `/ac:*` command 进入，也必须继续读取对应 Skill 正文。
- Codex：使用已安装 plugin 暴露的 Skills 加载 Nucleus Skill；没有 `/ac:*` command 时，直接使用 Skill 入口。
- 其他 coding agent：按宿主文档加载已安装的 Nucleus Skill。
- 如果 Skill 提到的工具名和当前宿主工具不一致，读取 `references/<host>-tools.md` 做工具映射。
- 根据用户请求、PMS context 或本地 context 找到最具体的 Nucleus Skill。
- 识别到具体 workflow 后，必须加载对应 Skill，必须读取该 Skill 正文，并按它的 HARD-GATE、STOP、Checklist、写入边界和验证要求执行。
- 当前无法确认具体 Skill 时，只说明缺少哪些上下文并停住；不得猜一个 workflow 继续执行。
- 用户要求“先简单看一下”“先跑一下脚本”“先生成个候选”时，仍然要先完成入口识别和目标 Skill 加载。
- 当用户请求模糊、需要在多个 workflow 间选择时，按 `_shared/references/interaction-format.md` 的选择型格式呈现候选 workflow 和推荐，不要用散文堆问题。

## 宿主任务与预审

- 目标 Skill 含 `## Checklist` 或 Task / Todo 执行纪律时，必须先创建宿主 todo/task 并逐项更新状态；细则见 `references/checklist-discipline.md`。`.nucleus/runs/**`、`.nucleus/tests/**`、`.nucleus/**` 证据、summary、result、candidate、review report 只能记录事实，不能替代宿主任务、人工选择、人工评审或 PMS 状态。
- 到达任何人工审查点前，必须先按 `_shared/references/subagent-precheck-protocol.md` 调度独立 reviewer 子代理执行 `subagentPreReview`；未取得”材料可提交人工审查”结论前，不得询问用户”是否评审通过”。

## 红旗

出现以下想法时必须停住，回到入口识别或目标 Skill 正文：

| 想法 | 必须改成 |
|---|---|
| “先跑 runtime 看看” | 先完成入口识别并加载目标 Skill |
| “先写一个候选文件” | 先确认目标 Skill 允许的候选阶段和 STOP 点 |
| “我知道该怎么做，可以不读目标 Skill” | 读取目标 Skill 正文并按其行为纪律执行 |
| “summary/result 已经生成，可以继续下游” | 检查宿主任务、人工事实和 gate 证据 |
| “候选文件里有推荐答案，就按推荐继续” | 推荐不是授权，等待明确回复或审批事实 |
| “这是简单 Nucleus 任务，不需要建 todo/task” | 只要目标 Skill 有 Checklist 或 Task / Todo 执行纪律，就必须创建宿主任务 |
