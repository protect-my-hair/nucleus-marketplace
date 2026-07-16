# Test Asset Review

检查重点：

- 测试是否声明 featurePath 或等价归属。
- 测试是否覆盖实施计划要求的验证方式。
- 测试报告是否写入 `.nucleus/tests/**`。
- 测试资产写入是否有明确 approval fact。

阻塞项：

- 测试无法回指特性。
- approval 缺失却写 `tests/**`。
- 测试报告使用 legacy 路径。
- 用测试通过替代设计一致性或计划满足度评审。
