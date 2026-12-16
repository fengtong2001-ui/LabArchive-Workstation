# STORE-01-build-01 证据入口

工单：STORE-01 会话、版本与恢复（2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
交付位置：`core/project/`（事务日志 + 内存存储/重放 + 会话草稿/修订/幂等/并发拒绝/崩溃钩子 + 说明）、`tests/store/`（测试与崩溃子进程辅助 + 说明）、本证据目录。
复验命令：`python3 tests/store/run_tests.py --workdir <fresh> --out-dir <fresh>`（仅 Python 3.9 标准库，无网络、无 GUI、无第三方依赖；写入仅限 workdir 下的项目沙盒，原件哨兵只读）。

## 交付摘要

- `core/project/log.py`：`TransactionLog` 沙盒 append-only JSONL：`{seq, txId, type, record, prevHash, checksum}` 校验链，每次 append `flush+fsync`；打开时逐行验证，尾部半行/坏 JSON/断链/坏校验和字节隔离到 `tx/log.jsonl.torn.<offset>` 并截断回最后有效记录（不静默丢弃）。
- `core/project/store.py`：`ProjectStore`：沙盒路径守卫（越界拒绝）、内容寻址 blob（临时文件+fsync+原子替换）、资产/不可变修订（`Asset`/`Revision` 字段符合冻结 PACT-01 Schema）、会话/草稿记录、乐观并发与幂等、处置持久化、T04 崩溃钩子、恢复报告。`ORIGINAL_WRITE_ENABLED=False`；`attempt_original_write` 恒返回 `read_only`/`original_write_disabled`，不触碰任何原件路径。
- `core/project/envelope.py`：PACT-01 1.0.0 兼容结果/错误信封；错误码复用冻结 `contracts/`，未修改 `contracts/`（56 文件对 PACT-01 证据 0 差异）。
- `tests/store/run_tests.py` + `crash_child.py`：**27 PASS / 0 FAIL，exit 0**。

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手时分支/HEAD、check.py、SHELL-01 DONE / STORE-01 TODO、冻结契约 56 文件散列核对、`core/`/`tests/store/` 起始不存在、shell/hosts 散列 |
| `01-env-and-files.txt` | 平台/Python、`core/`、`tests/store/` 文件 SHA-256/字节 |
| `02-store-tests.txt` / `.json` | 完整测试输出（27 PASS / 0 FAIL）与逐条断言结果 |
| `03-t04-draft-restart.json` | T04 草稿重启 10 轮：子进程 `os._exit(17)` 前两条确认草稿 + 一条未确认暂存；重开后仅确认草稿恢复（draftRev=2），提交 r2、旧 r1 可读、重开幂等重放、dispose 持久化 |
| `04-t04-crash-stages.json` | T04 `prepare`/`replace`/`log_confirm` 各 10 次子进程强退结果汇总与恢复后修订状态 |
| `05-concurrency-idempotency.json` | 边界检查、草稿隔离、同 base 8 线程竞争（1 成功/7 version_conflict）、同幂等键 8 线程（1 真实提交/7 重放）、过期冲突详情、原始写入关闭 |
| `06-recovery-torn-log.json` | 尾部半行与坏校验和完整行的隔离文件名/字节数/有效条目数与恢复后状态 |
| `07-boundary-check.txt` | 静态核对：`core/project` 仅标准库导入 0 违规、无 GUI 启动标识、原件写入关闭标记与沙盒路径守卫存在、冻结契约 56 文件 0 差异、shell/hosts 12 文件未变 |
| `08-final-check.txt` | 收尾校验（`check.py --sync`/无参/`--baseline`、git 状态、证据散列、脱敏与范围确认） |
| `README.md` / `WORKLOG.md` | 本入口与施工记录 |

## 关键结果

- **T04 草稿重启（10 轮独立沙盒、10 次真实子进程 `os._exit(17)`）**：确认的草稿编辑（`draft.edit` 已 fsync）完整恢复（`draftRev=2`、文本逐字符一致），未确认暂存草稿不恢复；恢复后可提交为 `r2`（`Revision` Schema 合法、`parent=r1`），旧 `r1` 仍可读；关闭重开后 `r2` 一致；同 `idempotencyKey` 重放 `idempotentReplay=true` 且日志条数不增；`dispose_session` 重启后仍为 disposed，后续编辑返回 `session_disposed`。
- **T04 三阶段进程终止（各 10 次，共 30 个子进程）**：`prepare` → 重开仍 `r1`、无新 blob/日志、已确认草稿保留、重试提交 `r2` 且再次重放幂等；`replace` → 候选 blob 已在 `blobs/` 成为未引用孤儿、状态/日志仍 `r1`、重试后生效；`log_confirm` → 重放得到完整 `r2`（hash/blob/Revision Schema 合法）、旧 `r1` 仍可定位、会话基线更新为 `r2`/草稿归零、同 key 重放同事务不增日志；所有迭代原件哨兵散列不变。
- **并发与幂等**：S1 提交 `r2` 后 S2 过期提交/编辑均返回 `version_conflict`（`recoverable=true`、`actions=["compare","reload","saveAs"]`、`details` 含 expectedBaseRev/sessionBaseRev/currentRev），不新增修订/日志、草稿保持；新会话在 `r2` 可继续提交 `r3`；8 线程同 base 同时提交 → 仅 1 成功、7 个 `version_conflict`、日志只增 1 条、当前 `r4` 等于胜者草稿；8 线程同幂等键 → 1 次真实提交 + 7 次重放同回执/同事务、日志只增 1 条；同 `commandId`/同 `idempotencyKey` 换 payload 返回 `idempotency_conflict` 且状态不变。
- **撕裂日志恢复**：尾部半行（65 字节）或坏校验和完整行（231 字节）均被隔离到 `tx/log.jsonl.torn.<offset>`，状态恢复到 `r2`，后续提交 `r3` 序号连续、校验链完整。
- **原件写入保持关闭**：`ORIGINAL_WRITE_ENABLED=False`；`attempt_original_write` 被 PACT `ErrorResponse` Schema 验证为合法错误（`read_only`/`original_write_disabled`）；哨兵原件文件在全部场景散列与目录不变；所有新建文件仅在 `original/`（只读哨兵）与 `sandbox/` 下。

## 未验 / 边界

- 第一版仅单进程内线程并发（`threading.RLock`）；未实现跨进程文件锁/多写者并发日志。
- 原件写入在核心层关闭；正式原件保存/备份/冲突重载属 IO-01，未实现；未做撤销/重做栈、链接（LINK-01）、正式契约端口绑定与旧库迁移（MIG-01）。
- 模拟逻辑时间为测试注入固定时钟；未验证真实长时间运行/大规模日志/配额与清理；不涉及真实实验文件或 GUI。
