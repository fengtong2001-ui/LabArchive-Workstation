# IO-01-build-01 证据入口

工单：IO-01 原件安全与文件事务（M2，2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
交付位置：
- `hosts/fileio/`：平台文件安全端口与单/多目标文件事务（纯标准库、显式授权根、私有备份与校验链意图日志、崩溃恢复、冲突/符号链接/权限守卫、备份恢复）
- `tests/fileio/`：薄入口 `run_tests.py` + `crash_child.py`（真实子进程 T04 崩溃辅助）+ `README.md`
- `tools/fileio/run_fileio_tests.py`：测试套件（31 断言）
- 本证据目录 `docs/workstation/evidence/IO-01/IO-01-build-01/`（13 个文件）

复验命令（仓库根，全新临时目录；仅 Python 3.9 标准库，无网络、无 GUI；写入只在 `--workdir` 下临时测试根）：
- `python3 tests/fileio/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（回归 QA-01 M1）
- `python3 tools/arch/check_deps.py`

## 验收映射

| 验收项 | 交付/行为 | 验证证据 |
|---|---|---|
| **单点写入（先验证一处）** | `FileTransactionManager.write_file`：只读校验/冲突检查（`expected_fingerprint`/`expected_stat`）→ 权限/硬链接/备份目录私有检查 → 私有备份（旧字节、原模式、O_EXCL 不覆盖、回读校验、fsync）→ 同目录临时候选（O_EXCL + fsync + 回读校验 + 模式保留）→ 可选 `coordinator(path, rel, op)` 协调注入缝 → `os.replace` 原子替换 + 目录 fsync → 回读校验新指纹 → journal `intent → item → confirm`（校验链 + 撕裂尾隔离）→ 回执含旧/新指纹、模式、inodeBefore/After、备份路径、txId、journal 路径。目标权限保留、inode 变化、写前备份逐字节旧内容且模式与原件一致、备份目录 0700、无临时残留。 | 02/03 的 `S01–S03`、`S15`；`03-single-write-restore.json` |
| **冲突与控制** | 外部改写后旧指纹提交 → `fingerprint_mismatch`（recoverable=true，actions `["compare","reload","saveAs"]`，目标外部字节/inode 不变、无新增备份/日志）；同字节原子替换导致 inode/mtime 变化 → `expected_stat` 提交 `version_conflict`（同可恢复动作、目标不变、无状态/备份目录）；`after_backup` 钩子模拟暂存期外部改写 → 中止并清理临时/备份、目标外部字节保留；`cancel_before` 取消 → `run_cancelled`（recoverable=true，actions `["retry"]`），目标字节/inode 不变且无状态/备份目录。全部错误为 PACT 1.0.0 ErrorResponse Schema 合法。 | `S04–S07`；`04-conflicts-and-guards.json` |
| **符号链接/路径/权限** | 目标为符号链接、父目录为符号链接 → `permission_denied/symlink_not_allowed`，链接与原根外目标不变；`../` 与绝对路径 → `permission_denied/out_of_root`；目标 0444 → `permission_denied/target_not_writable`；父目录 0500 → `permission_denied/directory_not_writable`；多硬链接 → `permission_denied/hardlink_not_allowed`（两链接不变）；备份目录为符号链接 → `backup_dir_symlink`；备份目录 0755 → `backup_dir_not_private`；均无状态/备份/临时残留。 | `S08–S13`；`04-conflicts-and-guards.json` |
| **备份与恢复** | 写前备份保存在目标同目录 `.labarchive_backups`（0700，备份文件模式随原件）；`restore_from_backup(rel, backup, expected_current_fingerprint)`：当前指纹匹配时原子恢复备份字节并返回 `restoredFromBackup`/`restoredFingerprint`，原备份文件字节不变；当前版本不符或目标被外部改写 → `fingerprint_mismatch` 停止覆盖，保留外部字节与原备份。 | `S02`、`S13`、`S14`；`03-single-write-restore.json` |
| **多目标补偿与持久化意图** | `commit_batch`：两目标一次提交均新内容、旧备份、2 项回执、journal `intent,item,item,confirm`、无关文件散列不变、无临时；新 manager 实例同幂等键同 payload 回放返回同 txId/回执且不新增日志/备份，同键换 payload → `idempotency_conflict`；准备阶段任一项冲突整批拒绝（item1 也不改、无状态/备份）；`before_replace` 第二项注入 OSError → 第一项从备份补偿回旧字节/模式、第二项 untouched、错误 `internal_error` recoverable/retry、`details.items` 标明 `rolled_back`/`untouched`、journal `intent,item,rollback`、无临时；子进程在首项替换后 `os._exit(17)` 形成部分替换 → `recover_pending` 回滚第一项、第二项保持旧/inode、无临时、备份保留，同幂等键重试成功提交两项。 | `M01–M05`；`05-multitarget-compensation.json`、`07-journal-and-receipts.json` |
| **T04 三点故障注入** | 真实子进程 `tests/fileio/crash_child.py` 在 `prepare`/`replace`/`log_confirm` 各 `os._exit(17)` **10 轮**：prepare → 目标旧字节/inode 不变、无 `.labarchive_txn`/备份/临时，恢复无待处理，同键重试成功；replace → 目标已换新字节，恢复按备份回滚旧字节/模式、备份保留旧字节、无临时、journal 有 `rollback`，同键重试成功并最终确认；log_confirm → 目标新内容、备份旧字节、重开 `recover_pending` 无待处理/冲突，同键重试 `idempotentReplay=true` 同 txId 且仅一条 confirm。**T04_04 不安全恢复**：replace 崩溃后父进程外部改写目标，恢复报告 `external_modified_after_crash`，保留外部字节/inode 与旧备份、journal 追加 `conflict`，不盲覆盖。 | `T04_01–04`；`06-t04-crash-stages.json`（含 3×10 轮逐次明细） |
| **MAC-01/STORE-01 对照与安全边界** | 对照 MAC-01 独立复核项（原子替换 inode 变化、备份逐字节+模式、0700 备份夹、暂存冲突不覆盖、取消无残留、符号链接/越界/0444/0500/多硬链接/备份夹 0755 拒绝、恢复）；差异：无头 Python 平台端口，未实现真实 `NSFileCoordinator`/Windows 协调器，仅提供 `coordinator` 注入缝并验证调用（S15）；对照 STORE-01 T04 三阶段子进程崩溃语义但独立 journal（不改 `core/project/`）。`GLOBAL_ORIGINAL_WRITE_ENABLED=False`，全局应用原件写入仍关闭，等 DEMO-01 接线；所有测试只操作 `--workdir` 下临时测试根/副本。 | `08-mac-store-notes.txt`；`B01–B07` |
| **边界与回归** | `hosts/fileio` 仅标准库白名单（copy/hashlib/json/os）+同目录，无 core/shell/editors/adapters/workers 导入、无 GUI/网络/子进程/个人路径 token；冻结 `contracts/` 56 文件 0 差异；IO-01 前 700 个受保护既有文件（含 MOD-A/C/F 产物、旧证据、MAC/STORE）散列 0 变化；`check.py --sync`/无参/`--baseline` 均 0；ARCH check 0 违规（147 文件/72 py/1 JS/TS、332 imports、92 解析边、无环；hosts=10、tests=31 等）；M1 回归 6/6、215 断言全绿。 | `B01–B07`；`09-final-check.txt` |

## 文件清单

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手时 git 状态/HEAD/分支、check.py、MOD-F DONE / IO-01 TODO、冻结 contracts 56 文件核对、700 个受保护既有文件散列、`hosts/fileio`/`tests/fileio`/`tools/fileio` 起始不存在、工具环境 |
| `01-env-and-files.txt` | 平台/Python、`hosts/fileio/`、`tests/fileio/`、`tools/fileio/` 交付文件 SHA-256/字节 |
| `02-fileio-tests.txt` / `02-fileio-tests.json` | 全新 workdir/out-dir 运行 `tests/fileio/run_tests.py` 完整输出与脱敏结构化结果（**31 PASS / 0 FAIL**） |
| `03-single-write-restore.json` | 单点写入回执/备份/模式/inode/日志与备份恢复结果 |
| `04-conflicts-and-guards.json` | 指纹/staged 冲突错误信封与边界结果 |
| `05-multitarget-compensation.json` | 多目标成功/失败补偿/部分崩溃恢复结果 |
| `06-t04-crash-stages.json` | T04 三阶段各 10 轮子进程崩溃恢复明细 + T04_04 不安全恢复 |
| `07-journal-and-receipts.json` | journal 记录类型、回执与失败补偿状态 |
| `08-mac-store-notes.txt` | MAC-01/STORE-01 逐项对照、T04 汇总、平台协调差异与未验声明 |
| `09-final-check.txt` | 收尾校验：复跑 A/B 与确定性、M1 回归、ARCH 检查、check.py 三模式、git 状态/索引、冻结契约/受保护散列、01 哈希一致、证据散列、脱敏与 __pycache__ 扫描 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（含自测失败与修正） |

## 关键结果（2026-12-16 实测）

- `python3 tests/fileio/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out` 退出 0：`SUMMARY IO-01 pass=31 fail=0 contractVersion=1.0.0`。
- 单点/多目标：单文件原子替换保留 0640 模式、inode 变化、备份目录 0700/备份文件 0640 且备份字节为旧内容；冲突保留外部字节/inode 不覆盖；多目标写入逐项回执、失败补偿回旧内容、部分崩溃恢复回滚。
- T04：`prepare` 10/10、`replace` 10/10、`log_confirm` 10/10 全部通过（30 次真实 `os._exit(17)` 子进程），不安全恢复 1 项通过。
- M1 回归：退出 0，`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0)`。
- ARCH：退出 0，0 违规；147 文件（72 py、1 JS/TS）、332 imports、92 解析边、无环；layers hosts=10、tests=31、editors=21、adapters=10、workers=6、contracts=51、core=11、shell=7。
- `check.py --sync`/无参/`--baseline` 均 0（`OK 33 tasks, 104 cases, current IO-01`、`BASELINE MATCH 122`）；冻结 contracts 56 与 700 受保护文件散列 0 变化；证据脱敏、无 `__pycache__`。

## 未验与边界

- **平台协调器未验**：未实现真实 macOS `NSFileCoordinator` 或 Windows 协调 API；仅提供 `coordinator(path, rel, op)` 注入缝并用自定义回调验证 replace 被包裹。MAC-01 已记录 NSFileCoordinator 在本机未进入回调，本卡不声称平台协调器/iCloud/Windows 通过。
- **并发/极端故障未验**：无跨进程并发写者锁/租约；未做真实磁盘满、断电硬件、不同文件系统、大文件性能测试（以注入 OSError、权限位与真实子进程 `os._exit(17)` 模拟）；未跑 PLAN 第 27 节性能门槛。
- 备份/状态目录（`.labarchive_backups`、`.labarchive_txn`）不自动清理；恢复后旧备份保留供审计；未接入正式应用原件保存（`GLOBAL_ORIGINAL_WRITE_ENABLED=False`，待 DEMO-01 在合成项目接线）。
- 未触碰 `core/project`、`core/links`、`shell`、`hosts/headless`、`editors`、`adapters`、`workers`、旧证据、正式应用源码、分支/索引；未提交/推送。

## 交接与下一步

- `tasks.json`：IO-01 置 **REVIEW**（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，evidence 13 项，reviewer 空）；`current` 保持 IO-01；未置 DONE。
- 复核建议：全新临时目录运行 `python3 tests/fileio/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 31 PASS / 0 FAIL，exit 0）、`python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 6/6、215 断言、exit 0）、`python3 tools/arch/check_deps.py`（0 违规）与 `check.py`/`--baseline`；抽查 02–08/09 证据与 MAC/STORE 对照；通过后置 DONE，再排下一张（STAB-01 留 backlog）。
- 回退：删除新增 `hosts/fileio/`、`tests/fileio/`、`tools/fileio/` 与 `docs/workstation/evidence/IO-01/IO-01-build-01/`；把 IO-01 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、原 `resume`，删除 HANDOFF 顶端 IO-01 条目并运行 `python3 docs/workstation/check.py --sync`；既有契约/核心/网格/统计/文档/旧证据未改，回退后 M1 既有 6 步仍可运行。
