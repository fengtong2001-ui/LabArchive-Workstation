# tests/contracts/ — PACT-01 契约测试与模拟回放

仅使用 Python 3 标准库（无网络、无 GUI、无第三方依赖、无真实实验文件）。`contracts/` 是契约提供方，本目录是消费者/回放测试；模拟器只验证边界（版本、错误、幂等、冲突、事件、旧消费者兼容），不代表真实办公引擎、排版保真或科研数值。

## 运行

```sh
# 从仓库根运行；--out-dir 可选，必须是全新/空目录
python3 tests/contracts/run_tests.py
python3 tests/contracts/run_tests.py --out-dir <全新证据暂存目录>
```

退出码 0 当且仅当所有断言通过（当前 97 PASS / 0 FAIL，含 36 条模拟回放步骤的 Schema 校验与 72 条回放断言）。`--out-dir` 会写出：

- `03-contract-tests.json`：全部断言结果与通过/失败计数
- `05-replay-s1.json`：模拟回放逐步请求/响应、Schema 校验、断言、事件日志与最终状态
- `06-replay-readable.txt`：人类可读回放摘要

## 文件

| 文件 | 作用 |
|---|---|
| `schema_validator.py` | 纯标准库 JSON Schema 2020-12 子集校验器（支持 `$ref`、type/const/enum/required/properties/additionalProperties/items/oneOf/anyOf/allOf/pattern 等契约用到的关键字） |
| `legacy_consumer_v1_0.py` | 冻结的旧 v1.0.0 消费者测试替身：只读取 v1.0.0 已知字段、忽略未知可选字段、拒绝主版本 ≠1、把 `unsupported_capability` 映射为 `Unsupported` |
| `mock_service.py` | 内存模拟核心服务：以 `contracts/` 结构实现 12 个 intent（capabilities.open / selection.resolve / apply / undo / link.create / link.unlink / run.start / run.cancel / prepare / commit / snapshot / dispose），含会话、修订、事件流、链接环检测、过期结果、幂等回执、指纹冲突与 disposure |
| `run_tests.py` | 主测试入口：清单/版本/许可边界、错误目录与 Schema 同步、37 个 v1.0.0 示例与 4 个 v1.1.0 加性夹具校验、旧消费者兼容、S1 风格模拟回放 |

## 断言分组

- `M0x`：版本/清单/必需 `$defs`/无引擎 SDK 类型泄漏/TS 类型参考同步。
- `E0x`：错误码目录唯一性、Schema 枚举同步、统一错误必填字段、timeout/permission_denied 边界码覆盖。
- `P01`：`ports.json` 覆盖 PLAN 第 08 节七类接口家族、12 个 intent，请求/结果/错误定义存在。
- `X0x`：37 个 v1.0.0 示例（含 ObjectRef + apply 成功/冲突/冻结/类型错误、undo、link 环路径、run 过期结果、prepare/commit 幂等）、4 个 v1.1.0 仅加可选字段夹具，以及 6 个负向 Schema 反例（缺必填、类型错、未知错误码、未知 selector、事件缺版本、主版本 2 拒绝）。
- `C0x`：旧 v1.0.0 消费者兼容（忽略新可选字段且已知字段投影相同、拒绝 v2、未知必填能力返回 Unsupported、未知可选能力忽略）。
- `R0x`/`R_*`：模拟回放 S1 契约边界：open/read-only、resolve 成功/失效、apply 成功/幂等/版本冲突/冻结/类型错误、undo 精确恢复、link/unlink 与环路径、run 成功/过期结果只进历史/取消不生效、prepare/commit 幂等与指纹冲突、snapshot 可恢复视图、事件连续序号/补领/去重/缺口取快照、dispose 释放与拒绝后续请求、旧消费者回放响应。

## 边界

- 模拟核心不是 `core/`、`STORE-01`、`LINK-01` 或任何正式实现；它只用于冻结契约与验证消费者兼容。
- `run` 输出为固定边界桩值（打印 P 值/t/df 用于演示版本绑定），不构成统计计算验收；科研数值仍以 REF-01 独立基准为准。
- 未验证真实 Office 排版/视觉、GUI/中文输入法、Windows、性能门槛。
