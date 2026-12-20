# PACT v1 契约变更记录

## 1.0.0 — 2026-12-16（PACT-01，首次冻结）

- 首次冻结第一版公共接口契约（`contractId: labarchive.workstation.contracts`，版本 `1.0.0`）。
- 定义第 07 节核心数据结构：`ObjectRef`、`Asset`、`Revision`、`DatasetField`、`Link`、`AnalysisRun`、`ChangeSet`、`PatchOperation`、`Event`。
- 定义第 08 节七类接口（12 个 intent）：`capabilities.open`、`selection.resolve`、`apply`、`undo`、`link.create`、`link.unlink`、`run.start`、`run.cancel`、`prepare`、`commit`、`snapshot`、`dispose`。
- 定义稳定错误目录 `errors.json`（25 个错误码、8 个可恢复动作）与统一错误结构（code / message / scope / recoverable / actions / traceId / details）。
- 定义事件包络（`eventId`、`seq`、`type`、`sessionId`、`transactionId`、`changedRange`、`nextRev`、`versionVector`），覆盖重连补领、缺口取快照、`eventId` 去重。
- 提供 v1.0.0 示例 37 个（含 ObjectRef + apply 成功/冲突、冻结拒绝、类型不匹配、undo、link/unlink 与环路径、run 成功/过期结果/cancel、prepare/commit 幂等、snapshot/dispose）与 v1.1.0 仅新增可选字段的前向兼容夹具 4 个。
- 兼容策略：同主版本接受；次版本只增可选字段；未知必填能力返回 `unsupported_capability`（Unsupported）；破坏性变更需新主版本 + ADR + 双读/迁移/回放。无任何引擎 SDK 私有类型进入契约。
