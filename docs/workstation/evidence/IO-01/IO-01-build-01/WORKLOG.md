# IO-01-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：IO-01 原件安全与文件事务（M2，前置 MAC-01/STORE-01 DONE；接手时 MOD-F 复核通过）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 IO-01-build-01）
- 范围：新增 `hosts/fileio/`（`envelope.py`、`port.py`、`transaction.py`、`__init__.py`、`README.md`）、`tests/fileio/`（薄入口 `run_tests.py`、`crash_child.py`、`README.md`）、`tools/fileio/run_fileio_tests.py` 与本证据目录 `docs/workstation/evidence/IO-01/IO-01-build-01/`；按工单更新 `tasks.json`、`HANDOFF.md`、`STATUS.md`。未修改 `contracts/`、`core/project/`、`core/links/`、`shell/`、`hosts/headless/`、`editors/`、`adapters/`、`workers/`、`tools/arch/`、既有各套 tests、正式应用源码、旧证据（MAC/STORE/REF-01 等）、分支与索引；未提交/推送/发布；仅 Python 3.9 标准库，未联网/安装依赖，未启动任何 GUI；所有测试只写 `--workdir` 下临时测试根/副本。

## 1. 接手与设计

1. 复核通过后先将 MOD-F 置 DONE（reviewer 照抄「肥鱼独立复跑 tests/document/run_tests.py：新 workdir/out-dir exit 0，44 PASS / 0 FAIL；F01–F03/Q06 与 REF-01 基准核对；M1 回归 6/6、215 断言；arch 0 违规；真实 Word/WPS 重开未验已登记」，保留 13 项证据），`current` 改 IO-01。
2. 记录 `00-pre-state.json`：分支/HEAD、check.py、MOD-F DONE / IO-01 TODO、冻结 contracts 56 文件 0 差异、700 个受保护既有文件散列、`hosts/fileio`/`tests/fileio`/`tools/fileio` 起始不存在；再设 IO-01 ACTIVE（owner 我，工单 IO-01-build-01）。
3. 读 IO-01 卡（scope「平台文件端口与测试副本」；accept「T04 三点故障注入、冲突、符号链接、备份恢复通过」；resume「先验证一处单点写入，再验多目标补偿」）、PLAN 第 02/09/11/12/26/27/28/29/30 节、MAC-01 独立复核（`ACCEPTANCE-MATRIX.md` E1–E9 原件保存：原子替换 inode 变化、写前备份逐字节与模式、0700 备份夹、过期/暂存冲突不覆盖、取消无残留、符号链接/根外/0444/0500/多硬链接/备份夹过宽拒绝、恢复）与 MAC-02、STORE-01 证据（T04 prepare/replace/log_confirm 三阶段子进程强退语义、沙盒路径、日志校验链/撕裂隔离、幂等），以及 PACT-01 错误码/动作与 ARCH-01 规则（hosts 层仅允许标准库+`$self`，不得导入 core/editors/adapters/workers；全局标准库白名单含 os/hashlib/json/copy 等，不含 fcntl/errno/stat，因此用 os 位掩码与 os.path 检查，不引入额外模块）。
4. 设计：
   - `GuardedRoot`（`port.py`）只接受显式授权根；逐分量拒绝符号链接/`..`/绝对路径/根外 realpath、读取只读无副作用、写前校验目标/父目录写权限位、多硬链接拒绝、备份目录必须是当前用户 0700 非链接、同目录临时文件 O_EXCL+fsync+回读+chmod、备份文件 O_EXCL+fsync+保留原件模式+回读、原子 `os.replace`+目录 fsync；不扫描用户目录、不定义默认路径。
   - `FileTransactionManager`（`transaction.py`）：`.labarchive_txn/journal.jsonl`（状态目录 0700）带 prevHash/checksum 校验链与撕裂尾隔离；单/多目标共用 `commit_batch`；准备阶段全量只读校验（路径/快照/指纹/stat/权限/硬链接/备份目录）失败或取消时零写入；持久化 `intent`（含备份/临时路径、旧/新指纹、模式、inode）后才创建备份/临时/替换；每项替换后写 `item` 回执；全部完成后写 `confirm`（含完整回执）并支持幂等回放；失败/冲突/崩溃按备份回滚并可检测外部改写；`recover_pending` 安全回滚或报 `commit_conflict`/needs_review；`restore_from_backup` 要求 `expected_current_fingerprint`；`coordinator(path, rel, op)` 协调注入缝包裹最终 replace。
   - T04 故障点：`prepare`（校验后、任何磁盘变更/意图前）、`replace`（首项替换并写 item 后）、`log_confirm`（confirm 持久化后）通过 `crash_at` + `crash_cb` 由 `tests/fileio/crash_child.py` 真实子进程 `os._exit(17)`；多目标任务在 `replace` 点形成首项已替换/次项未替换的部分状态以检查恢复补偿。
   - 安全边界：`GLOBAL_ORIGINAL_WRITE_ENABLED = False` 明确全局应用原件写入未接线（等 DEMO-01 合成项目），本端口只用于显式授权测试根/平台库；测试全部在 workdir 新建临时根/根外对照目录中操作并核对根外文件不变。

## 2. 实现内容

- **`hosts/fileio/envelope.py`**：PACT 1.0.0 `ok`/`error_response`、canonical JSON、sha256 text/bytes。
- **`hosts/fileio/port.py`**：`PortError`、`GuardedRoot`（`normalize_rel`/`resolve` 路径栈检查、`snapshot`/`snapshot_full` 只读元数据+sha256、`read_bytes` 读后校验、`validate_writable_target` 目标模式/写权限/父目录写权限/硬链接/备份目录私有校验、`validate_backup_dir`/`ensure_backup_dir` 0700+owner、`create_temp_candidate`、`replace_temp`、`create_backup`、`unlink_if_safe`、`remove_empty_dir`、`fsync_dir`）。
- **`hosts/fileio/transaction.py`**：`TransactionCancelled`、`SimulatedCrash`、`_Journal`（校验链、撕裂尾隔离、append+fsync+目录 fsync）、`FileTransactionManager`（`read_snapshot`/`read_file`/`list_transactions`/`write_file`/`commit_batch`/`restore_from_backup`/`recover_pending`、`_atomic_replace_data`、`_replay`/`_reload`、`_tx_seq`/幂等 confirmed map 跨重开加载）；错误映射为冻结契约码：`fingerprint_mismatch`/`version_conflict`/`commit_conflict`（recoverable=true, actions compare/reload/saveAs）、`permission_denied`（symlink_not_allowed/out_of_root/target_not_writable/directory_not_writable/hardlink_not_allowed/backup_dir_symlink/backup_dir_not_private/not_regular_file 等 reason）、`run_cancelled`（retry）、`idempotency_conflict`、`internal_error`（补偿详情 items 状态）、`invalid_request`/`validation_failed`/`not_found`。
- **`hosts/fileio/__init__.py`**：导出与 `GLOBAL_ORIGINAL_WRITE_ENABLED=False`。
- **`tests/fileio/` + `tools/fileio/`**：`tests/fileio/run_tests.py` 薄入口；`tests/fileio/crash_child.py` 子进程辅助（单/多目标、三阶段 `os._exit(17)`）；`tools/fileio/run_fileio_tests.py` 31 断言（B01–B07、S01–S15、M01–M05、T04_01–04），输出 02–07 场景 JSON；测试仅操作 workdir 下新临时目录/副本并保留根外对照文件。

## 3. 自测失败与修正

1. 事务日志 `item` 记录初稿误写成 `{"txId":txid,"**":item_receipt,...}`（无效展开），修正为 `item_record={"txId":txid}; item_record.update(item_receipt)`；同时把临时文件列表删除语句从条件表达式改为显式 `if ... in ...: remove`。
2. `tests/fileio/crash_child.py` 初稿 `ROOT = HERE.parents[2]` 指向仓库上级目录导致 `ModuleNotFoundError: No module named 'hosts'`、子进程 rc=1；改为 `HERE.parents[1]` 后 30 次崩溃子进程均按预期 `os._exit(17)`。
3. `S14` 测试用 `snap14["sha"]` 但快照字段为 `sha256`，KeyError；修正为 `snap14["sha256"]`。
4. `M05` 测试期望子进程写入 `b"NEW-CONTENT\n"`，而 `crash_child.py` 默认 content 为无换行 `NEW-CONTENT`；统一期望为 `b"NEW-CONTENT"`（重试阶段仍写带换行新内容）并保留恢复后目标旧字节/指数断言。
5. `T04 prepare` 测试最初在重试成功后检查 `.labarchive_txn` 不存在（重试本身应创建），改为在重试前记录 `pre_retry_state` 检查 prepare 崩溃后无状态目录/备份/临时，再做同键重试；未放宽断言。
6. 证据脱敏：递归替换仓库根/临时路径/主目录为 `<REPO>`/`<TMP>`/`<HOME>`，grep 校验干净。

## 4. 最终验证结果

（详见 `09-final-check.txt`）
- `python3 tests/fileio/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：退出 0，`SUMMARY IO-01 pass=31 fail=0 contractVersion=1.0.0`。
- 单点：S01 只读无副作用；S02 新内容/模式 0640/inode 变化/备份旧字节模式 0640/备份目录 0700/journal intent-item-confirm 校验链/无临时；S03 幂等回放与 key 冲突；S04 外部改写旧指纹 `fingerprint_mismatch` 保留外部字节/inode；S05 同字节换 inode/mtime `version_conflict`；S06 暂存期外部改写中止且无备份/临时残留；S07 取消 `run_cancelled` 无状态/备份；S08–S13 0444/0500/硬链接/符号链接/路径逃逸/备份目录链接与 0755 全部 `permission_denied` 明确 reason 且无副作用；S14 备份恢复成功、原备份不变、外部/版本不符停止；S15 协调钩子调用。
- 多目标：M01 两目标成功/双向回执/旧备份/无关文件不变；M02 新 manager 重放幂等与冲突；M03 准备冲突整批不写；M04 第二项注入 OSError 后第一项补偿回旧字节/模式、第二项 untouched、journal intent-item-rollback；M05 子进程首项替换后崩溃→恢复回滚第一项、第二项旧/inode 不变、重试两项成功。
- T04：prepare/replace/log_confirm 各 10/10 子进程崩溃恢复全通过；T04_04 恢复遇外部改写保留外部字节/inode 与旧备份、追加 conflict 记录不覆盖。
- 回归：`python3 tests/m1/run_m1.py ...` 退出 0，`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0)`；`python3 tools/arch/check_deps.py` 退出 0，`ARCH CHECK PASS`、0 违规（147 文件/72 py/1 JS/TS、332 imports、92 解析边、无环；layers hosts=10、tests=31、editors=21、adapters=10、workers=6、contracts=51、core=11、shell=7）；冻结 contracts 56 文件与 700 受保护既有文件散列 0 变化；`check.py --sync`/无参/`--baseline` 均 0（`OK 33 tasks, 104 cases, current IO-01`、`BASELINE MATCH 122`）。
- 未提交/推送；git index 空；无 `__pycache__`；证据 13 文件脱敏干净。

## 5. 未验与边界

- 平台协调器：未实现真实 macOS `NSFileCoordinator`/Windows 协调 API（仅 `coordinator` 注入缝+测试回调）；MAC-01 已记录本机 NSFileCoordinator 未进入回调；不声称平台协调/iCloud/Windows 通过。
- 并发/故障：无跨进程并发写者锁/租约；未做真实磁盘满/断电硬件/跨文件系统/大文件测试（用注入 OSError、权限位与真实子进程 `os._exit(17)` 模拟）；未跑 PLAN 第 27 节性能门槛。
- 备份/状态目录不自动清理；全局应用原件写入关闭（`GLOBAL_ORIGINAL_WRITE_ENABLED=False`），正式原件保存接线留待 DEMO-01；未改 core/project/core/links/shell/hosts/headless/editors/adapters/workers/旧证据/正式应用。

## 6. 交接与回退

- `tasks.json`：IO-01 置 **REVIEW**（owner 我，evidence 13 项，reviewer 空）；`current` 保持 IO-01；未置 DONE。
- 复核：按 README 在新临时目录运行 `tests/fileio/run_tests.py`（预期 31/0 exit 0）、`tests/m1/run_m1.py`（6/6 215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 02–08/09 证据与 MAC/STORE 对照；通过后置 DONE，再排下一张（STAB-01 留 backlog）。
- 回退：删除新增 `hosts/fileio/`、`tests/fileio/`、`tools/fileio/` 与 `docs/workstation/evidence/IO-01/IO-01-build-01/`；把 IO-01 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、原 `resume`，删除 HANDOFF 顶端 IO-01 条目并运行 `--sync`；既有应用/契约/核心/旧证据未改。
