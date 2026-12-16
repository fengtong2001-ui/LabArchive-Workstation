# STORE-01-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：STORE-01 会话、版本与恢复（依赖 PACT-01 已 DONE；接手时 `current=STORE-01`）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214
- 范围：新增 `core/project/`、`tests/store/` 与本证据目录 `docs/workstation/evidence/STORE-01/STORE-01-build-01/`；按工单更新 `tasks.json`、`HANDOFF.md`、`STATUS.md`。未改正式应用源码、旧证据、夹具、校验器、冻结的 `contracts/`、分支与索引；未提交/推送/发布；仅 Python 3.9 标准库，未联网/未安装依赖；未启动任何 GUI 窗口/应用。

## 1. 接手与设计

1. SHELL-01 已由肥鱼复核置 DONE（reviewer「肥鱼独立复跑 tests/shell/run_tests.py：新 workdir/out-dir exit 0，46 PASS / 0 FAIL；边界与冻结契约核对通过」），`current` 切到 STORE-01 后置 ACTIVE（owner 我，工单 STORE-01-build-01），`check.py --sync` 退出 0。
2. 读任务卡（scope `core/project/，限项目沙盒`；accept「并发写入拒绝过期版本，T04 草稿重启和幂等用例通过」；resume「先定义事务日志及内存存储，原件写入保持关闭」）、PLAN 第 07/08/09/11/12/27（T04）/29/30 节、PACT-01 `contracts/` 1.0.0 与 SHELL-01 边界。
3. 设计：`core/project/` 纯标准库实现（不依赖 shell/hosts/UI/引擎）；持久化仅限显式项目沙盒目录下 `tx/` 日志与 `blobs/` 内容寻址存储；原件写入开关恒关；日志带校验链与撕裂尾隔离；`ProjectStore` 进程内 `RLock` 串行化状态+日志写，提供乐观并发（过期 baseRev 拒绝）、幂等（commandId/idempotencyKey 重放）与 T04 崩溃钩子（prepare/replace/log_confirm）；测试用真实子进程 `os._exit(17)` 模拟强退并在新实例/T4 重开恢复，原件哨兵只读核对。

## 2. 实现内容

- `core/project/envelope.py`：`ok`/`error_response`（PACT-01 1.0.0 统一错误字段，code 复用冻结错误目录，reason/details 附加）、`canonical_json`、`sha256_hex`。
- `core/project/log.py`：`TransactionLog` 打开时读取逐行校验（完整行、JSON、字段齐全、seq 递增、prevHash 链接、checksum = sha256(prevHash + "|" + canonical(seq/txId/type/record/prevHash))）；首个无效行起尾部字节写入 `log.jsonl.torn.<offset>` 并 fsync，随后把日志截断回最后有效字节并 fsync；`append(tx_id, type, record)` 追加一行、flush、fsync、返回 entry。
- `core/project/store.py`：`ProjectStore`：
  - 沙盒：`_path()` 解析并拒绝逃逸沙盒；`tx/`、`blobs/`；`ORIGINAL_WRITE_ENABLED=False`；`attempt_original_write` 恒返回 `read_only`/`original_write_disabled`，不打开原件。
  - blob：`_write_blob` 临时文件 + fsync + `os.replace`；`_read_blob` 校验 SHA-256；重复内容复用。
  - 记录类型：`project.init`、`asset.register`、`session.open`、`draft.edit`、`revision.commit`、`session.dispose`；`_replay()` 逐条 `_apply_record` 重建状态（资产、修订、当前修订、会话草稿/暂存/处置、幂等索引、草稿命令回执）。
  - API：`register_asset`、`get_asset`、`get_revision`、`open_session`、`session_info`、`list_sessions`、`apply_edit`（`appendText`/`setText`，持久化草稿 + baseRev 检查 + commandId 幂等/冲突）、`stage_tentative_edit`/`discard_tentative`（仅内存）、`commit_session`（revision.commit + idempotencyKey 幂等/冲突 + 基线检查 + crash hooks）、`dispose_session`、`attempt_original_write`、`recovery_report`、`close`。
  - 崩溃钩子：`commit_session(..., crash_at, crash_cb)` 在 `prepare`（写 blob 前）、`replace`（写 blob 后、日志追加前）、`log_confirm`（日志 append+fsync 后、内存应用/返回前）触发；测试子进程回调 `os._exit(17)`。
- `tests/store/crash_child.py`：独立子进程；`draft_restart` 模式追加两条确认草稿 + 一条暂存草稿后 `os._exit(17)`；`commit_crash` 模式在指定阶段注入崩溃。
- `tests/store/run_tests.py`：边界/契约（S0x 7 条）、T04 草稿重启 10 轮（3 条）、并发与幂等（C0x 11 条）、T04 三崩溃点各 10 次（4 条）、撕裂日志恢复（2 条），共 27 条断言。

## 3. 自测失败与修正（保留记录）

1. 首次运行 `AttributeError: TransactionLog has no attribute GENESIS`：测试从模块常量 `GENESIS` 取初值而非类属性；修正测试导入 `core.project.log.GENESIS`。
2. 首轮 C05/C07/C08 失败：测试期望文本写成 `"初始\nA\nC"`，而 `appendText` 是直接追加（`"初始\nA" + "C" = "初始\nAC"`）；修正测试期望字符串与胜者文本断言，实现语义未变。
3. 首轮 `T04_crash_log_confirm_10x` 全部失败：测试共享初始条件里对所有阶段都断言恢复后 `draftRev==1`，但 `log_confirm` 已完整提交并把草稿基线重置为 `r2`/`draftRev=0`；修正为仅 `prepare`/`replace` 断言 `draftRev==1`，`log_confirm` 分支显式断言 `baseRev=r2,draftRev=0`。实现未改，断言未放宽（反而补齐）。
4. 以上均只改本卡自写测试；核心存储逻辑在首轮即通过其余断言，修正后 27/27。

## 4. 最终验证结果

命令（仓库根）：`python3 tests/store/run_tests.py --workdir <fresh> --out-dir <fresh>`，退出 0，**27 PASS / 0 FAIL**。

- **S0x（7）**：契约 1.0.0；`core/project` 导入仅标准库（无 shell/hosts/契约/GUI/网络/引擎）；注册资产产出 `Asset`/`Revision` 通过冻结 PACT Schema；`attempt_original_write` 返回 `read_only`/`original_write_disabled` 且通过 `ErrorResponse` Schema，原件散列/目录不变；仅 `original/` 与 `sandbox/` 顶层项；日志 5 条序列 `project.init→asset.register→session.open→draft.edit→revision.commit` 校验链逐条重算通过；过期 apply 错误信封 Schema 合法。
- **T04 草稿重启（3 条，10 轮）**：每轮子进程 rc=17，重开后确认草稿 `基线-NN\n已确认草稿甲\n已确认草稿乙` 完整、`draftRev=2`、`tentative=false`、无撕裂日志、原件不变；提交 `r2` 成功且 `Revision` Schema 合法、`parent=r1`；旧 `r1` 保留；关闭重开后 `r2` 内容一致；同 `idem-draft-NN` 重放 `idempotentReplay=true` 同事务且日志不增；处置后重开仍 disposed、后续编辑 `session_disposed`。
- **C0x（11 条）**：两会话草稿隔离（`初始\nA`/`初始\nB`）；同 `commandId` 重放不增日志、换 payload `idempotency_conflict` 不改草稿；S1 提交 r2 后 S2 过期提交返回 `version_conflict`（recoverable=true、actions 三路径、details expectedBaseRev r1/sessionBaseRev r1/currentRev r2）、不产生修订/日志、草稿保留；S2 过期编辑同样拒绝零写入；新会话在 r2 提交 r3 内容 `初始\nAC`；提交幂等重放在关闭重开前后均成立（tx10、日志 10 条不变）；同 key 换 payload 拒绝、当前修订仍 r3；8 线程同 base r3 提交 → 恰好 1 成功、7 个 version_conflict（actions 三路径）、当前 r4、日志仅 +1、当前内容等于胜者草稿；8 线程同幂等键 → 1 次真实提交 + 7 次重放同事务、当前 r5、日志仅 +1；提交后原件写入仍关闭、哨兵散列不变。
- **T04 三崩溃点（4 条）**：`prepare` 10/10、`replace` 10/10、`log_confirm` 10/10、合计 30/30；结果语义见 README（prepare/replace 保持 r1 并可重试得 r2，replace 留下未引用孤儿 blob；log_confirm 恢复完整 r2、旧 r1 可读、重放幂等不增日志）。
- **撕裂日志（2 条）**：65 字节半行与 231 字节坏校验和行为均被隔离到 `tx/log.jsonl.torn.<offset>`，有效条目 5 条与 r2 状态恢复，后续提交 r3 序号连续；原件与目录不变。

## 5. 未验与边界

- 仅单进程内线程并发（`threading.RLock`）；未实现跨进程文件锁/多写者并发日志（同一沙盒不应被多个进程同时写）。
- 原件写入保持关闭；正式原件保存/备份/协调替换/冲突重载（IO-01）未实现，`attempt_original_write` 恒拒绝。
- 未实现撤销/重做栈（SHELL-01 模拟编辑器自带）、链接/依赖（LINK-01）、正式契约端口封装、旧版导入迁移（MIG-01）、日志压缩/清理/配额。
- 时间为测试注入固定时钟；未验证长期运行/大日志规模/真实文件系统断电，仅用真实子进程强退与撕裂日志文件模拟。

## 6. 交接与回退

- `tasks.json`：STORE-01 置 **REVIEW**（owner「叮咚鸡 DeepSeek V4.1 Flash 1214（工单 STORE-01-build-01，2026-12-16）」），登记本目录 12 个证据文件；`current` 保持 STORE-01；未置 DONE。
- 下一步：独立复核按 `tests/store/README.md` 在全新 `--workdir`/`--out-dir` 复跑 `python3 tests/store/run_tests.py`（预期 27 PASS / 0 FAIL，exit 0），抽查 03/04/05/06/07 证据，核对冻结 `contracts/` 56 文件、shell/hosts 与旧证据未变；通过后置 DONE 解锁 LINK-01（前置 STORE-01 + SHELL-01/ARCH-01/QA-01 等按依赖图）；ARCH-01 也可排期。
- 回退：删除新增 `core/`、`tests/store/` 与 `docs/workstation/evidence/STORE-01/STORE-01-build-01/`；把 `tasks.json` 中 STORE-01 恢复 `state=TODO`、`owner=""`、`evidence=[]`、原 `resume`，删除本条 HANDOFF 追加并运行 `python3 docs/workstation/check.py --sync`；既有应用/旧证据/夹具/契约/shell/hosts 未改。
