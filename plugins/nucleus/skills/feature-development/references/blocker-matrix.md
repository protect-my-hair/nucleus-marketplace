# Feature Development Blocker Matrix

| 情况 | 状态 | 行为 |
|---|---|---|
| 缺少需求设计产物 | `ALERT_AND_BLOCK` | 不生成任务清单 |
| 缺少特性拆解输入 | `ALERT_AND_BLOCK` | 不生成任务清单 |
| 当前不在需求分支 | `ALERT_AND_BLOCK` | 请求创建或切换授权 |
| 特性设计未完成 | `ALERT_AND_BLOCK` | 不生成实施计划 |
| 本阶段设计评审事实缺失 | `ALERT_AND_BLOCK` | 计划输出或源码写入前先完成对应人工事实 |
| 实施计划未确认 | `ALERT_AND_BLOCK` | 不写源码或测试 |
| 计划不成立或 scope 变化 | `ALERT_AND_BLOCK` | 回到计划或设计评审 |
| 缺少 code-review | `ALERT_AND_BLOCK` | 不进入下一个特性 |
| 缺少方案一致性评审 | `ALERT_AND_BLOCK` | 不进入下一个特性 |
| 缺少计划满足度评审 | `ALERT_AND_BLOCK` | 不进入下一个特性 |
| 评审意见未整改复核 | `ALERT_AND_BLOCK` | 不进入下一个特性 |
| 全部特性未完成 | `ALERT_AND_BLOCK` | 不准备 MR/PR |
