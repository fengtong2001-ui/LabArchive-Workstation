# PACT-01-build-01 证据入口

工单：PACT-01 冻结第一版公共接口（2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
交付位置：`contracts/`（v1.0.0 契约）、`tests/contracts/`（契约测试与模拟回放）、本证据目录。
复验命令：`python3 tests/contracts/run_tests.py`（仅 Python 3 标准库，无网络、无 GUI、无第三方依赖）。

## 交付摘要

- 契约版本 `1.0.0`（`contracts/VERSION`、`contracts/manifest.json`），`contractId: labarchive.workstation.contracts`，状态 `frozen-v1`。
- `contracts/schemas/pact-v1.schema.json`：JSON Schema 2020-12 bundle，60 个 `$defs`（ObjectRef、Asset、Revision、DatasetField、Link、AnalysisRun、ChangeSet、PatchOperation、Event、Error/ErrorResponse、全部请求/响应/结果）；对新增可选字段开放（`additionalProperties: true`），核心必填字段冻结。
- `contracts/errors.json`：25 个稳定错误码 + 8 个统一动作词（none/retry/reload/compare/saveAs/reselect/cancel/reconnect）+ 统一错误字段（code/message/scope/recoverable/actions/traceId，可选 details）。
- `contracts/ports.json`：PLAN 第 08 节七类接口家族（capabilities / open、selection / resolve、apply / undo、link / unlink、run / cancel、prepare / commit、snapshot / dispose）→ 12 个 intent 的请求/结果/错误定义映射、幂等/事件/版本规则。
- `contracts/examples/v1.0.0/`：37 个示例（含 ObjectRef + apply 成功 r7→r8 tx17、apply 冲突 version_conflict、冻结拒绝、type_mismatch、undo、link 环路径、run 成功/过期结果/取消、prepare/commit 幂等、snapshot/dispose、DatasetChanged 事件）与索引；`contracts/examples/v1.1.0-extra/`：4 个仅新增可选字段的前向兼容夹具。
- `contracts/types/contracts.ts`：TypeScript 消费者类型参考（Node 24 type stripping 加载成功；本机无 tsc，未做 strict tsc 类型检查；机器校验以 JSON Schema 为准）。
- `tests/contracts/`：`schema_validator.py`（标准库 Schema 校验器）、`legacy_consumer_v1_0.py`（冻结旧 v1.0 消费者替身）、`mock_service.py`（12 intent 内存模拟核心）、`run_tests.py`（主测试）。当前 **97 PASS / 0 FAIL，exit 0**。

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | PACT-01 修改前分支/HEAD/状态、原任务卡、既有 PACT-01 目录不存在、工具与文档散列 |
| `01-contract-overview.txt` | 契约版本/计数/兼容规则与 `contracts/`、`tests/contracts/` 全部文件 SHA-256/字节 |
| `02-examples-and-errors.txt` | 37+4 示例索引表、25 错误码目录表、7 家族/12 intent 端口映射表 |
| `03-contract-tests.txt` / `.json` | 完整测试输出（97 PASS / 0 FAIL）与结构化结果 |
| `04-legacy-compat.txt` | 旧 v1.0 消费者对 v1.0/v1.1 夹具投影等价、拒绝 v2/未知必填能力、相关断言 |
| `05-replay-s1.json` | 36 步模拟回放请求/响应、每步 Schema 校验、72 条回放断言、11 条事件与最终状态 |
| `06-replay-readable.txt` | 人类可读回放摘要 |
| `07-types-check.txt` | Node 24 加载 `contracts/types/contracts.ts` 输出、文件散列与 tsc 缺失说明 |
| `08-final-check.txt` | 收尾校验（`check.py --sync`/无参/`--baseline`、git 状态、证据散列、脱敏与范围确认） |
| `README.md` / `WORKLOG.md` | 本入口与施工记录 |

## 复验

```sh
cd <仓库根>
python3 tests/contracts/run_tests.py                      # 预期 97 PASS / 0 FAIL，exit 0
TMP=$(mktemp -d)
python3 tests/contracts/run_tests.py --out-dir "$TMP"     # 生成 03-contract-tests.json / 05-replay-s1.json / 06-replay-readable.txt
python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

复核时请抽查：ObjectRef 与 apply 成功/冲突示例字段（`contracts/examples/v1.0.0/apply.success.r7-r8.json`、`apply.conflict.error.json`）；旧消费者忽略未知可选字段且已知字段投影相同的证据（`04-legacy-compat.txt`）；模拟回放中幂等/冲突/冻结/过期结果/取消/事件缺口/释放资源（`05/06`）；负向 Schema 反例（缺必填、类型错、未知错误码、未知 selector、事件缺版本、主版本 2）。模拟器只验证边界，不代表真实引擎、排版、科研数值或正式核心实现。
