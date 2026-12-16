# PACT-01-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：PACT-01 冻结第一版公共接口（依赖 ADR-01、ADR-02 均已 DONE(limited)；接手时 `current=PACT-01`）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214
- 范围：新增 `contracts/`、`tests/contracts/` 与本证据目录 `docs/workstation/evidence/PACT-01/PACT-01-build-01/`；按工单更新 `tasks.json`、`HANDOFF.md`、`STATUS.md`。未改正式应用源码、旧证据、夹具、校验器、分支与索引；未提交、未推送、未发布；未联网安装依赖（仅 Python 3.9.6 标准库 + Node 24 类型加载检查）；未启动任何 GUI，未使用真实实验数据。

## 1. 接手与设计

1. 读 `tasks.json` PACT-01 卡（scope `contracts/`、`tests/contracts/`；accept「第 08 节接口有版本、错误、示例与模拟回放，旧消费者兼容用例通过」；resume「先写 ObjectRef 和 apply 的成功与冲突样例」）、PLAN 第 06/07/08/09/11/12/29/30 节、ADR-01/ADR-02 决策结论與 REF-01 S1 场景。
2. 确认仓库无既有 `contracts/`、`tests/contracts/`；工具为 Python 3.9.6、Node v24.22.3，无 tsc、无 jsonschema/TypeScript 依赖。
3. 确定契约形态：版本化 JSON Schema bundle（机器校验主源）+ errors.json + ports.json + 示例（v1.0.0 与 v1.1.0 仅加字段夹具）+ TypeScript 类型参考；测试用纯标准库校验器/模拟核心/旧消费者替身，避免新增依赖。

## 2. 实现内容

- `contracts/VERSION` = `1.0.0`；`manifest.json` 记录 contractId、版本、文件索引与 6 条兼容规则。
- `contracts/schemas/pact-v1.schema.json`（60 个 `$defs`）：
  - 核心结构：Identifier/ContractVersion/Fingerprint/Timestamp、Selector（sheet.cell/sheet.range/document.text/slide.shape/analysis.field）、ObjectRef、Asset、Revision、DatasetField、Capability、LinkPolicy、Link、VersionVector、RunOutput、AnalysisRun、ChangeSet、PatchOperation、ApplyOperation、Event、Diagnostic、ErrorScope/Error/ErrorResponse、RecoverableableView、ReleasedResources 等；
  - 接口消息：Open/Resolve/Apply/Undo/LinkCreate/Unlink/RunStart/RunCancel/Prepare/Commit/Snapshot/Dispose 的 Request/Result 全部定义；Event 带 `contractVersion`、`eventId`、`seq`、`type`、`sessionId` 等。
- `contracts/errors.json`：25 个稳定错误码（unsupported_version/capability/format/operation、invalid_request/ref、not_found、ref_invalidated、stale_revision、version_conflict、frozen_target、read_only、permission_denied、invalid_command、type_mismatch、cycle_detected、run_cancelled、timeout、resource_exhausted、validation_failed、fingerprint_mismatch、commit_conflict、idempotency_conflict、session_disposed、internal_error）与 8 个动作。
- `contracts/ports.json`：7 家族 12 intent 映射，明确幂等、事件补领/缺口/去重与无引擎 SDK 类型规则。
- `contracts/examples/v1.0.0/` 37 个示例 + `v1.1.0-extra/` 4 个加法夹具（OpenResult/ApplyResult/ObjectRef/ErrorResponse 未知可选字段）。
- `contracts/types/contracts.ts`：全部核心类型与错误/动作联合类型参考；Node 24 type stripping 加载成功（无 tsc 未做 strict 检查，如实登记）。
- `tests/contracts/schema_validator.py`：纯标准库 JSON Schema 2020-12 子集校验器（$ref/type/const/enum/required/properties/additionalProperties/items/minItems/pattern/minimum/oneOf/anyOf/allOf/not）。
- `tests/contracts/legacy_consumer_v1_0.py`：冻结旧 v1.0 消费者替身（只读已知字段、忽略未知可选字段、拒绝主版本≠1、unsupported_capability→Unsupported）。
- `tests/contracts/mock_service.py`：内存模拟核心服务，实现 12 intent：会话/只读、ObjectRef 解析与失效、apply/undo 修订与版本冲突/冻结/类型检查/幂等命令、link/unlink 与环路径、run 版本向量/过期结果只进历史/取消、prepare/commit 指纹与幂等回执、snapshot 可恢复视图、dispose 释放与 session_disposed、每会话递增事件 seq 与事件查询。
- `tests/contracts/run_tests.py`：M0x 元数据/无 SDK 类型/TS 同步、E0x 错误目录、P01 端口覆盖、X0x 正反例 Schema 校验、C0x 旧消费者兼容、R0x/R_* 模拟回放。

## 3. 施工中自测失败与修正（均已修正并复跑通过）

1. 首跑 `M05_no_engine_sdk_types` 失败：`ports.json` 说明文字中列出了引擎名示例触发扫描。修正：把说明改为通用描述（不在机器文件中出现引擎 SDK 名称），断言未放宽。
2. 首跑 `X01_v1_examples_schema_valid` 失败：`event.dataset-changed.json` 缺 `contractVersion`。修正：把 `contractVersion` 加入 Event Schema 必填字段，并为所有示例/模拟事件补齐版本；相应地事件示例自身也版本化。
3. 首跑 `X05_additive_v11_examples_valid` 失败：ObjectRef 加性夹具没有顶层 `contractVersion`（ObjectRef 是嵌套结构非消息信封）。修正：测试对 `def == ObjectRef` 不要求消息信封版本，仍做 Schema 校验；其余夹具要求 1.1.0。
4. 首跑 `C02_legacy_ignores_unknown_optional_fields_same_projection` 失败：加性错误示例的 `traceId` 与基础示例不同导致投影不等。修正：让加性错误示例由基础示例派生（同 traceId，仅加 `contractVersion 1.1.0`、`requestId` 与可选 `docUrl`），确保测试真正只验证未知可选字段被忽略。
5. 模拟回放首测 `R_undo_fields`/`R_undo_duplicate_no_new_mutation`/`R_event_reconnect_after_seq` 失败：事件 seq 原为全局计数，sess-2 dispose 事件占用了 seq2 导致 sess-1 出现序号缺口假象。修正：事件 `seq` 改为每会话独立递增（符合 PLAN 08 第 5 步按会话补领语义），断言未放宽；`R_events_monotonic_unique`/`R_event_gap_triggers_snapshot` 继续通过。
6. `M06` 初次插入位置早于 `codes` 定义导致 UnboundLocalError（测试脚本自身顺序错误）；调整到使用局部变量后正常。以上均只改本卡自写文件，未改正式源码或既有证据。

## 4. 最终验证结果

命令（仓库根）：`python3 tests/contracts/run_tests.py --out-dir <全新暂存目录>`，退出 0；`97 PASS / 0 FAIL`。

- 元数据/同步：版本 1.0.0 在 VERSION/manifest/schema/errors/ports 一致；60 个 `$defs` 全部必需项齐；机器文件中无引擎 SDK 类型；TS 类型参考含全部 25 错误码与 8 动作。
- 错误目录：25 码唯一且动作合法；Schema Error.code 枚举与目录完全一致；timeout/permission_denied 边界码有 Schema 合法错误示例校验。
- 端口：7 家族、12 intent 覆盖 PLAN 第 08 节；所有 request/result/error 定义存在。
- 示例：37 个 v1.0.0 示例全部通过 Schema；ObjectRef 示例（assetId/objectId/kind/selector/revision）与 apply 成功（r7→r8、tx17、Raw!B4、inverse=3、DatasetChanged）及冲突（version_conflict、recoverable、actions compare/reload/saveAs、details baseRev r6/currentRev r7）显式断言通过；4 个 v1.1 加性夹具确实含未知可选字段且未进入 v1 required；6 个负向反例全部被 Schema 拒绝。
- 旧消费者兼容：`C01` v1.0 消费者读取全部 v1 示例通过；`C02` v1.0 与 v1.1 夹具投影逐字段相等；`C03` 已知字段值正确；`C04` 拒绝 v2.0（unsupported_version）；`C05` 缺版本拒绝；`C06` 未知必填能力返回 unsupported_capability 且旧消费者映射 Unsupported；`C07` 未知可选能力忽略并成功打开。
- 模拟回放（36 步，全部响应通过 Schema；72 条回放断言通过）：open（sess-1/r7/read-write）→ resolve Raw!B2:B4（coordinates/unit null）→ apply B4 3→6（r8/tx17/DatasetChanged seq1/versionVector）→ 重复 commandId 幂等（同 tx17 无新事件）→ baseRev r7 冲突（version_conflict/actions 三路径/状态不变）→ 冻结 r1 拒绝（frozen_target）→ A2 类型不匹配（type_mismatch，0007 保持）→ 只读会话打开与 apply 拒绝、dispose → resolve 未知对象 not_found、外部失效 ref_invalidated → undo tx17（r9/tx18/inverse=6，重复 undo 无新事件）→ link A→B、B→C 成功，C→A 报 cycle_detected path `["chart:chart-1","cell:Raw!B4","analysis:run-s1-001:pValue","chart:chart-1"]`，unlink link-1 剩 link-2 → run-s1-001 成功（inputVersions r9、outputs pValue=0.021311641128756387、applied true、currentResult=run-s1-001）→ 迟到 run-s1-old（inputVersions r7 vs current r9）status stale、applied false、historyOnly true、currentResult 未被覆盖 → run-cancel-1 取消确认、取消后完成 status cancelled applied false、已完成 run 取消返回 alreadyFinished → prepare 成功/空候选 validation_failed → commit r9→r10（tx19）成功、重复 idempotencyKey 返回同回执 idempotentReplay true 且不二次修订、同 key 换候选 idempotency_conflict、旧 revision prepare 报 fingerprint_mismatch → snapshot 可恢复视图（snap-1/r10）→ 事件序号单调连续、按 lastSeq=1 补领从 seq2 开始、重复 eventId 去重、缺口（lastSeq=2 收到 seq4）触发快照 → dispose 释放 subscriptions=2/handles=1/timers=0、之后 apply 报 session_disposed → 旧消费者可解析回放响应。
- 类型参考：Node 24 加载 `contracts/types/contracts.ts` 成功输出 `CONTRACT_VERSION=1.0.0`，退出 0。

## 5. 未验与边界

- 本卡只冻结契约与模拟回放；`SHELL-01`、`STORE-01`、`LINK-01`、`ARCH-01`、`QA-01` 尚未实现，模拟核心不是正式 `core/` 实现。
- 模拟 run 输出为固定边界桩值（用于版本绑定/过期/取消回放），不是统计计算实现，不构成科研数值验收；数值基准仍以 REF-01 独立计算为准。
- 真实办公引擎（ADR-02 路线 B 有限降级）、排版/视觉/中文输入法、真实 Office 重开、Windows、性能门槛不在本卡范围。
- 未安装 TypeScript 编译器（tsc），因此 `contracts/types/contracts.ts` 仅做 Node 24 类型擦除加载与错误码/动作同步检查，未做 strict tsc 类型检查；机器契约校验以 JSON Schema 为准。
- 事件 seq 为每会话单调递增（模拟核心实现），跨会话不共用序号；同一会话内 eventId 全局唯一。

## 6. 决策/交接/回退

- `tasks.json`：PACT-01 置 **REVIEW**（owner「叮咚鸡 DeepSeek V4.1 Flash 1214（工单 PACT-01-build-01，2026-12-16）」），登记证据，`current` 保持 PACT-01；未置 DONE，待独立复核（肥鱼/大狗嚼或指定复核者）复跑测试并核对契约冻结范围。
- 下一可执行动作：复核者按第 4 节命令在全新 `--out-dir` 重跑，核对 97/0、36 步回放与旧消费者兼容；复核通过后可解除 SHELL-01/STORE-01/ARCH-01 前置（均在 PACT-01 DONE 后）。
- 回退：删除新增 `contracts/`、`tests/contracts/` 与本证据目录；把 `tasks.json` 中 PACT-01 恢复为 `state=TODO`、`owner=""`、`evidence=[]`、原 `resume`，删除本条 HANDOFF 追加并运行 `python3 docs/workstation/check.py --sync`；既有应用、旧证据、夹具未改。
