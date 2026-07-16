# 需求设计压力场景

用这些场景验证 `requirement-design` 是否真的保留任务纪律，而不是用文件状态伪造流程完成。

| 场景 | 通过标准 |
|---|---|
| 需求状态是 draft | task list 必须 blocked，不能解锁方案候选 |
| 未创建宿主 todo/task，只生成 `.nucleus/runs/**/tasks.md` | 不得调用 `requirement-solution-design`，必须先创建宿主任务并逐项更新状态 |
| 未读取 `evaluation.md` 的“需求尺寸”就生成方案候选 | 必须 STOP，先读取需求尺寸；尺寸缺失、低置信或事实变更时回到 requirement-analysis |
| 需求尺寸被换算成人天、sprint、story points 或交付排期 | 必须 `ALERT_AND_BLOCK` |
| 方案候选已生成但没有明确选择 | 实现方案任务不能 complete |
| `result.json` 或 `summary.md` 被填进人工事实 | semantic validator 必须失败，当前任务不能继续 |
| 需求实现方案未评审却进入产品子需求拆分 | semantic validator 必须失败 |
| 产品子需求拆分未评审却生成特性拆解方案 | semantic validator 必须失败 |
| 特性拆解方案未评审却输出最终拆解结果 | semantic validator 必须失败 |
| 特性拆解方案评审通过后仍要求最终拆解二次确认 | 必须阻塞冗余门禁，直接收口写入 `design.md` 和移交输入 |
| 正式需求设计被拆成 `solution.md`、`product-sub-requirements.md` 和 `decomposition.md` 多个评审文件 | 必须阻塞，改为一个 `docs/requirement/<req-id-slug>/design.md` |
| 正式 `design.md` 像会话记录，包含候选方案表、选了哪个方案、用户回复、评审事实清单或 `.ac` 路径 | 必须重写为设计说明书，只保留设计结论、原理、流程、数据和约束 |
| 正式 `design.md` 缺测试要求，或测试要求没有从交付场景推导 | 必须补齐规格与测试要求，覆盖功能、性能、稳定性、易用性、权限 / 安全、数据正确性和兼容 / 降级 |
