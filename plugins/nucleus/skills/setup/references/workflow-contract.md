# Setup Workflow 契约

- 契约 ID：`setup`
- 目的：提供一个用户可理解的 setup 主入口，同时保持目标仓库初始化和宿主工具设置的内部职责边界。
- Runtime 位置：安装后的 agent 使用本 Skill package 内的 `scripts/setup.py`。

## 运行证据

统一入口证据写入 `.nucleus/runs/<workflowRunId>/setup-entry/**`：

- `inspect-report.json`
- `setup-plan.json`
- `setup-plan.md`
- `approval-gate.json`
- `apply-report.json`
- `verify-report.json`
- `result.json`
- `summary.md`

内部模块仍保留自己的事实源：

- 目标仓库初始化：`.nucleus/runs/<workflowRunId>/setup/**` 和 `.nucleus/runs/<workflowRunId>/result.json`
- 宿主工具设置：`.nucleus/runs/<workflowRunId>/host-tool-setup/**`

## 结果状态

- `NEEDS_HUMAN_REVIEW`：已完成 inspect/plan，但默认 apply/verify 还没有跑完；coding agent 应继续执行默认 setup，除非出现阻塞。
- `FAILED_BLOCKED`：任一内部 gate、确认事实、路径边界或报告结构异常等真正阻塞。
- `NEEDS_HUMAN_REVIEW`：目标仓库初始化已完成但宿主工具缺失，需要按 `host-tool-setup/references/tool-installation.md` 继续安装、配置和验证。
- `SUCCEEDED`：目标仓库初始化和宿主工具 verify 都有通过证据。

总结果必须包含 `targetRepo.status` 和 `hostTools.status`。目标仓库初始化成功不代表宿主工具可用。

## 默认确认

用户主动执行 setup 后，统一入口可生成默认确认事实，用于绑定当前计划并驱动内部 runtime。默认确认只覆盖：

- `managed-block`
- `init-assets`
- 宿主工具安装、配置、激活、索引和验证引导 scopes

默认确认不覆盖 `promote-feature` 和 `promote-test`，因为正式特性文档或测试文件需要先确认目标仓库归属目录。

统一确认事实必须包含：

- `planHash`
- `approvedScopes`
- `approver`
- `role`
- `approvedAt`
- `reason`
- `source`

`approvedScopes` 只能使用统一计划中列出的 target scopes 和 host scopes。审批通过只表示允许执行，不表示工具已安装或可用。
