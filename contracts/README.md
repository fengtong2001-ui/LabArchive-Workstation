# contracts/ — 第一版公共接口契约（PACT-01，v1.0.0）

本目录是实验档案科研工作站第一版公共接口的版本化数据结构、错误码、接口目录、示例与类型参考；**不含 UI 框架、数据库实现、平台对象或任何引擎 SDK 类型**（openpyxl / python-docx / python-pptx / Univer / Office SDK 等只能留在 `adapters/<engine>/`）。

## 文件

| 文件 | 作用 |
|---|---|
| `VERSION` | 冻结版本 `1.0.0` |
| `manifest.json` | 契约标识、兼容规则、文件索引、旧消费者与加法夹具路径 |
| `schemas/pact-v1.schema.json` | 版本化 JSON Schema（draft 2020-12）bundle，`$defs` 含 60 个数据结构/请求/响应/事件定义；默认对新增可选字段开放（`additionalProperties: true`），v1 核心必填字段冻结 |
| `errors.json` | 25 个稳定错误码（含默认可恢复性、默认动作与说明）和 8 个统一动作词表 |
| `ports.json` | 第 08 节七类接口 → 12 个 intent 的请求/结果/错误定义映射、幂等与版本规则 |
| `examples/v1.0.0/` | 37 个 v1.0.0 成功/错误/事件示例与 `index.json`（文件→`$defs` 映射） |
| `examples/v1.1.0-extra/` | 4 个“仅新增可选字段”的前向兼容夹具（旧 v1.0 消费者必须忽略未知可选字段并保持原行为） |
| `types/contracts.ts` | TypeScript 消费者类型参考（机器校验以 JSON Schema 为准） |
| `CHANGELOG.md` | 1.0.0 首次冻结记录 |

## 版本与兼容规则（摘要，完整见 `manifest.json`）

1. 所有请求/响应/错误/事件都携带 `contractVersion`（`^1\.\d+\.\d+$`）。同主版本（1.x）消费者必须接受；主版本不符返回 `unsupported_version`。
2. 次版本只允许**新增可选字段**或可选能力；现有必填字段、类型与语义不得改变。消费者忽略未知可选字段（不报错、不丢数据）；未知必填能力返回 `unsupported_capability`（Unsupported），不得静默丢数据。
3. 错误码与动作词稳定；新增错误码只做加法并登记 `errors.json`；错误统一包含 `code`、`message`、`scope`、`recoverable`、`actions`、`traceId`，可选 `details`。
4. 破坏性修改必须先有新 ADR、旧消费者测试、双读/迁移/回放，之后才能停用旧版。
5. 幂等：`apply`/`undo` 以会话内 `commandId` 去重，`commit` 以 `idempotencyKey` 去重；重复提交返回同一回执且不产生第二次变更。
6. 事件：单调 `seq`；消费者按最后序号补领，发现缺口取快照，重复 `eventId` 去重。
7. 执行环境不含任何引擎私有类型；平台/格式适配器只在边界把自身对象翻译为本契约结构。

## 示例字段速查

- **ObjectRef**：`assetId`、`objectId`、`kind`、`selector`（可移植 selector：`sheet.cell` / `sheet.range` / `document.text` / `slide.shape` / `analysis.field`）、`revision`；可选 `projectId`、`displayName`。
- **apply 成功**（`apply.success.r7-r8.json`）：`baseRev r7` → `nextRev r8`，`changedRange Raw!B4`，`inverse` 把 B4 设回 3，`transactionId tx17`，`events[0]` 为 `DatasetChanged`（`seq=1`、`nextRev=r8`、`versionVector`）。
- **apply 冲突**（`apply.conflict.error.json`）：`baseRev r6` 对当前 `r7` → `ok:false`、`error.code=version_conflict`、`recoverable:true`、`actions:["compare","reload","saveAs"]`、`details.currentRev`；不改状态、不广播事件。

## 校验与模拟回放

```sh
# 从仓库根运行；仅用 Python 3 标准库，不联网、不启动 GUI
python3 tests/contracts/run_tests.py --out-dir <新证据目录>
```

测试覆盖：清单/版本一致性、错误目录与 Schema 枚举一致、全部 v1.0.0 示例与 v1.1.0 加法夹具的 Schema 校验、旧 v1.0 消费者兼容（忽略新可选字段、拒绝 v2、未知必填能力返回 Unsupported）、模拟核心服务回放（S1 ObjectRef 解析、apply 成功/幂等/冲突/冻结拒绝、undo、事件重连去重与缺口快照、link/unlink 与环检测、run 成功/过期结果/取消、prepare/commit 幂等与指纹冲突、snapshot/dispose）。模拟器只验证边界，不验证排版/视觉/真实 Office 保真或科研数值本身。
