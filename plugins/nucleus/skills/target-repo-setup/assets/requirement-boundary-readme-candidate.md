version: target-repo-setup-requirement-boundary-candidate.v0
purpose: 受保护需求边界说明候选；在专门 workflow 审批前，只能留在运行候选目录。

# 需求事实源边界候选

需求资产是受保护事实源。目标仓库初始化和普通开发可以读取需求上下文，但不得创建或更新正式需求产物。

只有获得授权的需求分析、需求分解、PMS 服务端 worktree，或 PMS 批准的人工兜底 workflow，才能在具备明确上下文、写入策略、评审检查项和运行结果证据后修改需求资产。
