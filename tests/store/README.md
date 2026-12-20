# tests/store/ — STORE-01 存储、并发拒绝、幂等与 T04 恢复用例

仅使用 Python 3.9 标准库（无第三方依赖、无网络、无 GUI）。所有写入仅在 `--workdir` 下的项目沙盒目录内进行；测试中的“原件”是 `original/记录.md` 哨兵文件，只读校验其散列不被修改。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
python3 tests/store/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
```

`--workdir`、`--out-dir` 必须是全新/空目录。退出码 0 当且仅当全部断言通过（2026-12-16 实测 **27 PASS / 0 FAIL**）。`out-dir` 写出：

- `02-store-tests.json`：全部断言结果与通过/失败计数
- `03-t04-draft-restart.json`：T04 草稿重启 10 轮逐次结果（确认草稿恢复、暂存丢失、提交、旧修订、重开幂等重放、dispose 持久化）
- `04-t04-crash-stages.json`：T04 在 prepare / replace / log_confirm 三处进程终止各 10 次的结果与恢复后修订状态
- `05-concurrency-idempotency.json`：草稿隔离、过期版本拒绝、8 线程同 base 竞争、8 线程同幂等键、原始写入关闭
- `06-recovery-torn-log.json`：尾部半行与坏校验和行的隔离/恢复结果

## 文件

| 文件 | 作用 |
|---|---|
| `run_tests.py` | 主测试：S0x 边界/契约/原件写入关闭、T04 草稿重启（10 轮）、C0x 并发与幂等、T04 三崩溃点（各 10 次）、撕裂日志恢复 |
| `crash_child.py` | 子进程辅助：在独立 Python 进程中执行草稿编辑/提交并在指定阶段 `os._exit(17)` 模拟真实进程强退 |

## 覆盖断言

- **S0x**：契约版本 1.0.0；`core/project` 仅导入标准库（无 shell/hosts/契约/GUI/网络/引擎）；注册资产产出的 `Asset`/`Revision` 通过冻结 PACT-01 Schema；`attempt_original_write` 返回 `read_only`/`original_write_disabled` 且通过 `ErrorResponse` Schema，原件散列与目录清单不变，写入只在 `original/` 与 `sandbox/` 内；日志校验链逐条重算通过且记录类型序列为 `project.init → asset.register → session.open → draft.edit → revision.commit`；过期 `apply_edit` 错误信封通过 Schema。
- **T04 草稿重启**（10 轮独立沙盒）：子进程恢复会话后追加两条确认草稿并写一条未确认暂存，随后 `os._exit(17)`；父进程重开 `ProjectStore`：确认草稿与 `draftRev=2` 完整恢复、暂存不存在、无撕裂日志、原件未变；提交得 `r2`（Revision Schema 合法、`parent=r1`），旧 `r1` 仍可读；再次重开：`r2` 内容一致；同 `idempotencyKey` 重放 `idempotentReplay=true` 且日志不增；处置后重开仍为 disposed，后续编辑 `session_disposed`。
- **并发与幂等**：两会话草稿隔离（`初始\nA` vs `初始\nB`）且基线修订不变；同 `commandId` 重放不追加日志、换 payload 返回 `idempotency_conflict`；S1 提交 `r2` 后 S2 过期提交/编辑均返回 `version_conflict`（`recoverable=true`、`actions=["compare","reload","saveAs"]`、`details` 含 expected/session/current 修订），不产生修订/日志、草稿保持；新会话在 `r2` 继续提交 `r3`；提交幂等重放在关闭重开前后均成立；同幂等键换 payload 拒绝且当前修订不变；8 线程同 base `r3` 同时提交 → 恰好 1 成功、7 个 `version_conflict`、仅新增 1 条修订日志；8 线程同幂等键 → 1 次真实提交 + 7 次重放同回执/同事务；提交后原件写入仍关闭且哨兵散列不变。
- **T04 三崩溃点**（每点 10 个独立沙盒，子进程 `os._exit(17)`）：`prepare` → 重开后仍 `r1`、无新 blob/日志、已确认草稿可恢复、重试得 `r2` 且再次重放幂等；`replace` → 候选 blob 存在于 `blobs/` 但被列为孤儿、仍 `r1` 且日志未增、重试后归并生效；`log_confirm` → 重开放出完整 `r2`、旧 `r1` 仍可读、Revision Schema 合法、会话基线 `r2`/草稿归零、重放同回执不增日志；全部迭代原件散列不变。
- **撕裂日志**：追加半截 JSON 行后重开 → 尾部字节隔离到 `tx/log.jsonl.torn.<offset>`、有效条目与 `r2` 状态恢复、后续提交 `r3` 序号连续；追加坏校验和完整行后重开 → 同样隔离恢复、后续提交可用。

## 边界

- 仅第一版内存存储 + 单进程内线程锁 + 日志重放；未实现跨进程并发写锁、正式原件保存/备份（IO-01）、撤销栈、链接、迁移；不涉及真实实验文件或 GUI。
