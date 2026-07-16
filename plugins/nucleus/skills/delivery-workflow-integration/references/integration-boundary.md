# Integration Boundary

`delivery-workflow-integration` 是 Nucleus V2 approved-write 本地 evidence finalizer，不是 PMS 后端、独立 agent 服务或 workflow engine。

- 输入只来自目标仓库 `.nucleus/context/**`、`.nucleus/runs/<workflowRunId>/integration/**` 和 `.nucleus/tests/<workflowRunId>/**`。
- 输出只写当前 run 的 final evidence report 和最终 result package。
- 不读取 V1，不迁移 V1 文件，不正式写 `docs/requirement/**`。
- 不创建 PR/MR，不 commit/push，不关闭缺陷，不声明 PMS callback 成功。
- 宿主 provider readiness 只能来自 step result evidence，不来自 doctor stdout。

## Feature Delivery Boundary

For `feature-delivery`, the required feature completion evidence is the `feature-development` step result. That result must point back to the per-feature task packages, including feature design, design review, implementation plan, plan confirmation, implementation, verification, multi-review, remediation, and remediation recheck evidence.

`feature-doc-design`, `feature-development-prepare`, and `test-generation-execution` may still exist as standalone compatible step evidence in older manifests, but they do not replace the required `feature-development` completion evidence and cannot unlock delivery closure by themselves.
