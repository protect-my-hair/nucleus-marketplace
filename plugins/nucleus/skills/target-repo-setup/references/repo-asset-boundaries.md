# 仓库资产边界

| 路径 | 初始化含义 | 规则 |
|---|---|---|
| `.nucleus/**` | Nucleus 过程产物 | 允许写运行证据和初始化候选产物 |
| `.nucleus/tests/**` | 测试过程证据 | 允许作为证据路径；它本身不等同于产品测试实现 |
| `docs/features/**` | 产品特性叶子 | 正式写入必须经过评审检查项 |
| `docs/specs/**` | 目标仓库开发规范事实源 | 初始化仅可在 `init-assets` 审批后写缺失的默认规范；后续补充必须评审 |
| `tests/**` | 产品 / API / UI / E2E 测试 | 正式写入必须声明特性归属并经过评审检查项 |
| `docs/requirement/**` | 受保护需求事实源 | 初始化和普通开发只能读取 |
| `.autocode/**` | legacy risk path，只读探测 | 任何计划使用前都必须 `ALERT_AND_BLOCK` |
| `.claude/notepads/**` | legacy risk path，只读探测 | 任何计划使用前都必须 `ALERT_AND_BLOCK` |
| `docs/bugfix/**` | legacy risk path，只读探测 | 任何计划使用前都必须 `ALERT_AND_BLOCK` |

计划写入超出明确 workflow allowlist 时必须阻塞。符号链接或路径穿越带来的边界不确定性也必须阻塞。
