# Requirement Design Task Orchestration

`requirement-design` 是编排入口，核心对象是一个已接纳或条件接纳的需求。

它只负责：

- 读取上下文和接纳事实。
- 生成宿主 task / todo 清单。
- 读取 `evaluation.md` 的需求尺寸，并用设计规模和设计深度决定交流深度和候选数量。
- 规定任务顺序、停点和证据要求。
- 校验人工事实和评审事实没有被文件伪造。
- 在每个需要人工审查 / 评审 / 复核的停点前，先按 `subagentPreReview` 调度独立 reviewer 子代理；只有预审结论明确“材料可提交人工审查后”，才能把材料交给人，预审前不得请求人工评审。
- 把领域工作路由给 `requirement-solution-design`、`requirement-decomposition`、`multi-review` 和 `feature-doc-design`。
- 在方案、产品子需求和特性拆解方案评审事实齐全后，把需求设计收敛到一个 `docs/requirement/<req-id-slug>/design.md`。
- 确保正式 `design.md` 是需求设计说明书，覆盖背景目标、交付场景、概要设计、业务流程、数据流、特性拆解和测试要求，不写成候选方案或评审流水。

它不负责：

- 生成方案候选。
- 生成产品子需求或特性拆解。
- 执行评审或替人评审。
- 写正式 `docs/features/**`。
- 把需求尺寸、设计规模或设计深度换算成人天、story points、sprint 或交付排期。
- 生成开发计划、测试计划、源码或 PR。

任务顺序由宿主 agent 的 todo / task 执行纪律保证。脚本只生成和校验证据，不推进完整流程。
