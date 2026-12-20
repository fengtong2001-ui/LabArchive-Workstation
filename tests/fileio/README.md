# tests/fileio/ — IO-01 原件安全与文件事务测试

仅 Python 3.9 标准库；无 GUI、无网络、无第三方依赖。全部写入只发生在全新 `--workdir` 下的临时测试根目录/副本，不触碰仓库或用户文件。`tests/fileio/run_tests.py` 为薄入口，套件实现位于 `tools/fileio/run_fileio_tests.py`；`tests/fileio/crash_child.py` 为真实子进程崩溃辅助（在指定阶段 `os._exit(17)`）。

## 运行

```sh
cd <仓库根>
TMP=$(mktemp -d)
python3 tests/fileio/run_tests.py --workdir "$TMP/work" --out-dir "$TMP/out"
```

2026-12-16 实测：**31 PASS / 0 FAIL**，退出 0（`SUMMARY IO-01 pass=31 fail=0 contractVersion=1.0.0`）。输出：

- `02-fileio-tests.json`：全部断言结果（脱敏后进证据）
- `03-single-write-restore.json`：单点写入回执、备份模式/目录、日志类型、inode 变化、备份恢复与外部改写停止
- `04-conflicts-and-guards.json`：指纹冲突/staged 外部改写错误与动作、边界检查
- `05-multitarget-compensation.json`：多目标成功/失败补偿/部分崩溃恢复
- `06-t04-crash-stages.json`：T04 prepare/replace/log_confirm 各 10 轮子进程崩溃恢复明细 + 恢复遇外部改写安全检查
- `07-journal-and-receipts.json`：日志记录/回执与失败补偿详情

## 覆盖

- **B01–B07 边界**：版本 1.0.0；冻结 `contracts/` 56 文件 0 差异；IO-01 前 700 个受保护既有文件散列 0 变化；`hosts/fileio` 仅标准库白名单（`copy/hashlib/json/os`）+同目录、无 core/shell/editors/adapters/workers 导入、无 GUI/网络/子进程/个人路径 token；`GLOBAL_ORIGINAL_WRITE_ENABLED is False`；错误码属于冻结集合；PACT ErrorResponse Schema 可用。
- **S01–S15 单点/安全**：只读快照幂等无副作用（不建状态/备份目录）；单点写入：目标新内容、保留原模式 0640、inode 变化、写前备份旧字节且模式 0640、备份目录 0700、回执字段完整、journal `intent→item→confirm` 校验链有效、无临时残留；同请求幂等回放（同 txId/回执/不新增日志备份）与同 key 换 payload `idempotency_conflict`；外部改写后旧指纹写入 → `fingerprint_mismatch`（recoverable=true、actions `compare/reload/saveAs`、目标外部字节/inode 不变、无新增备份）；同字节原子替换使 inode/mtime 变化 → `expected_stat` 写入 `version_conflict`；after_backup 钩子模拟暂存期外部改写 → `fingerprint_mismatch` 中止、目标外部字节保留、备份目录清理无残留；取消钩子 → `run_cancelled`、目标字节/inode 不变、无状态/备份目录；0444 只读文件 → `permission_denied/target_not_writable`；0500 只读目录 → `permission_denied/directory_not_writable`；多硬链接 → `permission_denied/hardlink_not_allowed` 且两链接不变；符号链接目标/父目录 → `symlink_not_allowed` 且根外文件/目录不变；`../` 与绝对路径 → `out_of_root`；备份目录为符号链接或 0755 → `backup_dir_symlink`/`backup_dir_not_private` 且无备份；备份恢复成功（恢复到 V1、原备份文件不变），当前版本不符/外部改写时 `fingerprint_mismatch` 停止并保留外部字节与备份；`coordinator` 注入缝在 replace 时被调用。
- **M01–M05 多目标**：两目标成功（两目标新内容、旧备份、回执两项、journal `intent,item,item,confirm`、无关文件哈希不变、无临时残留）；新 manager 实例同 key 回放且不同 payload 拒绝；批量准备冲突整个批次不写任何目标（无状态/备份目录）；第二项 `before_replace` 注入 OSError → 第一项从备份补偿回旧字节/模式、第二项 untouched、错误 `internal_error` recoverable/retry、journal `intent,item,rollback`、无临时残留；子进程在首项替换后 `os._exit(17)`（部分替换）→ 恢复把第一项回滚旧字节、第二项保持旧/inode 不变、无临时残留，重试成功提交两项。
- **T04（各 10 轮真实子进程崩溃）**：`prepare` → rc=17，目标旧字节/inode 不变，无 `.labarchive_txn`/备份/临时；`recover_pending` 无待恢复；同 key 重试成功。`replace` → rc=17，目标已替换为新字节；恢复回滚旧字节/模式、备份保留旧字节、无临时残留、journal 有 `rollback`；同 key 重试成功并最终确认。`log_confirm` → rc=17，确认已持久化；重开 `recover_pending` 无待恢复/无冲突、目标新内容、备份存在旧字节、同 key 重试返回 `idempotentReplay=true` 同一回执且仅 1 条 confirm。**T04_04 不安全恢复**：子进程在 replace 后崩溃，父进程外部改写目标，`recover_pending` 报告 `external_modified_after_crash`、保留外部字节/inode 与旧备份、journal 追加 `conflict`，不覆盖。
- **STORE-01/MAC-01 核对**：未修改 `core/project/`、`mac/` 或任何旧证据；所有测试根为 workdir 下新临时目录，未访问用户原件。

## 边界与未验

- 未实现真实 macOS `NSFileCoordinator`/Windows 协调 API（仅 `coordinator` 注入缝与原子 replace/冲突重检）；未做跨进程并发写者锁、磁盘满/断电真机实验（以注入 OSError/子进程 `os._exit(17)` 模拟）、不同文件系统/真实大文件测试；备份/状态目录不自动清理；全局应用原件写入保持关闭（`GLOBAL_ORIGINAL_WRITE_ENABLED=False`），正式原件保存接线留待 DEMO-01。
