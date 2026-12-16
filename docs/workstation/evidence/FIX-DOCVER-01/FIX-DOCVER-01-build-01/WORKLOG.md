# FIX-DOCVER-01-build-01 施工记录（WORKLOG）

- 日期：2026-12-16
- 任务：FIX-DOCVER-01「文档重开版本计数单调」（M2，role 文档，depends MOD-F / DEMO-01）
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 FIX-DOCVER-01-build-01）
- 前置：按肥鱼独立复核将 DEMO-01 置 DONE（limited，reviewer 原文与 13 项证据保留），新增 FIX-DOCVER-01 卡（resume「从 from_snapshot 后 version_counter=1 的最小复现开始」），`current=FIX-DOCVER-01`、ACTIVE，`check.py --sync` 确认 34 任务一致后记录 `00-pre-state.json`。
- 范围：只修 `editors/document/session.py` 的 `from_snapshot`；在 `tools/document/run_document_tests.py` 增加回归断言并更新 `tests/document/README.md`；因授权修复修改 DEMO-01 保护散列与版本期望，仅更新 `tools/demo01/run_demo01_tests.py` 的 B03 授权范围与 T02_03 单调期望及 `tests/demo01/README.md`，不修改任何其他模块、contracts、其他既有 tests、tools/arch、旧证据（含 DEMO-01 全部 13 文件）、正式应用源码、分支/索引；未提交/推送；新证据放 `docs/workstation/evidence/FIX-DOCVER-01/FIX-DOCVER-01-build-01/`。

## 1. 接手与修复前复现

1. `check.py --sync` 后将 DEMO-01 置 DONE（limited），reviewer 照抄「肥鱼独立复跑 tests/demo01/run_tests.py：新 workdir/out-dir exit 0，35 PASS / 0 FAIL；S1 主流程、IO-01 确认写入/冲突、导出核实与 T01–T06 无头子集通过；真实 Office 引擎、GUI 录屏、外部 Word/WPS/Excel 重开未验已登记；已知文档版本计数缺陷另开 FIX-DOCVER-01」，保留 13 项证据；新增 FIX-DOCVER-01 任务卡（phase M2、role 文档、depends ["MOD-F","DEMO-01"]、scope `editors/document/session.py、tests/document、tools/document`、accept 照工单）置 ACTIVE，owner 写自己；`current=FIX-DOCVER-01`；`check.py --sync`/无参/`--baseline` 通过（`OK 34 tasks, 104 cases, current FIX-DOCVER-01`、`BASELINE MATCH 122`）。
2. 记录 `00-pre-state.json`：时间/平台、git 状态/HEAD/分支、check.py、任务状态（DEMO-01 DONE、FIX-DOCVER-01 ACTIVE、current FIX-DOCVER-01、tasks 34）、冻结 contracts 56 文件 0 差异、1083 个受保护文件散列（排除本卡授权 scope 文件与任务/证据目录）、scope 文件初始散列（`editors/document/session.py`、`tests/document/README.md`、`tests/document/run_tests.py`、`tools/document/run_document_tests.py`）、证据目录起始不存在。
3. 最小复现（`01-reproduction-before.txt`）：3 段文档 `document_version=r4`、`version_counter=4`；`to_snapshot()`→`from_snapshot()` 后 `document_version=r4` 但 `version_counter=1`；`publish_source` 得 `r2`、`refresh_dynamic` 得 `r3`，序列 `[4,3,2,3]` 非单调。修复前 `tests/document` 基线 44 PASS / 0 FAIL（`02-document-tests-before.txt`）。

## 2. 修复实现

- 文件 `editors/document/session.py`，仅改 `DocumentSession.from_snapshot`：
  - 保留 `raw_version = data.get("version") or "r1"`、`sess.document_version = raw_version`；
  - 从 `raw_version` 解析 `r<N>`：`version_seq = max(1, int(raw_version[1:]))`；若 `raw_version` 非字符串/不以 `r` 开头/后缀非纯数字则 `version_seq=1`；
  - `sess.version_counter = version_seq`（替换原先构造器默认 1 未恢复的行为）。
  - 未改 `to_snapshot` 结构、其他方法、契约或任何其他模块；旧快照无 `version` 时保持原 `r1` 且计数器≥1，不引入新必填字段。
- 修复后最小复现：`before r4 4 → reopen r4 4 → publish r5 → refresh r6`，序列 `[4,4,5,6]` 单调。
- 修复后 `editors/document/session.py` sha256：`f66f094faa7b131dd2d9e93ea56e1fac6e65d4ff76bf03843ce3a8077ccf9bd1`（旧 `92ef82b13322c9da996cd61f7cf61f09e56335ca0c37f292df4023b52fa055ef`）。

## 3. 回归断言与 tests/demo01 必要更新

- `tools/document/run_document_tests.py` 新增 `run_fix_docver(schema)`（3 个断言，既有 44 个断言原样保留）：
  - `FIXDOC_01_from_snapshot_restores_version_counter_from_version`：r5/5 → 重开 r5/5；`version="r15"` → 15；缺省旧快照 → r1/1。
  - `FIXDOC_02_reopened_publish_source_version_increments_no_regression`：重开后源改 B4=6 得 r2，`publish_source` 后文档版本 r5→r6（非 r2），返回 r6，动态字段 stale 显示 `P = [待刷新：绑定 r1，源 r2]`、值为 None，图 stale。
  - `FIXDOC_03_reopened_refresh_dynamic_version_continues_monotonic`：`refresh_dynamic` 后 r6→r7，返回 r7，字段 `P = 0.28786413473` 绑定 r2、非 stale，图 r2；版本序列 `["r5","r6","r7"]` 单调递增。
  - `main()` 调用 `run_fix_docver(schema)` 并输出 `08-fix-docver.json`；总断言数 44→47；`tests/document/README.md` 更新为 47 PASS 并登记 FIX-DOCVER-01 回归。
- `tests/demo01` 必要更新（仅因本次授权修复与版本号变正确，已写入 `03-change-diff.txt`）：
  1. `B03_protected_existing_files_unchanged`：DEMO-01 结项时 1062 个受保护文件包含本次授权修改的文档模块/测试。更新为仅跳过 FIX-DOCVER-01 授权范围 4 个路径（`editors/document/session.py`、`tests/document/run_tests.py`、`tests/document/README.md`、`tools/document/run_document_tests.py`），并断言 `editors/document/session.py` 确实发生预期修复变更；其余 1058 个文件逐一散列比对必须 0 差异；`diffs=[]`、`authorizedScopeChanged` 恰为 session.py/tools/document 测试/文档 README（`tests/document/run_tests.py` 未变）。不是对非授权文件放水。
  2. `T02_03_document_only_latest_legal_result_frozen_unrelated_distractor_untouched`：原检查仅要求文档版本“发生变化”，无法区分 r15→r3 回退与 r15→r17 递增；更新为明确断言 `docVersionBeforePublish=r15 → docVersionAfterPublish=r17`、`docVersionMonotonic=true`（publish+refresh 各 +1）。字段/图/冻结/无关节点/干扰/原件断言强度不变。
  - `tests/demo01/README.md` 同步 B03/T02 说明。
- 第一次改完 `tests/document`/`tests/demo01` 前运行 demo01 复现 `FAIL B03 (diffs=["editors/document/session.py","tools/document/run_document_tests.py"])`，`pass=34 fail=1`；按上述授权范围与单调期望更新后重跑 `35 PASS / 0 FAIL`；未再放宽其他断言。

## 4. 验证结果（最终见 08-final-check.txt）

- `python3 tests/document/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY MOD-F pass=47 fail=0 contractVersion=1.0.0`；新增 FIXDOC_01–03 全 PASS；既有 F01/F02/F03/Q06/STORE 断言 44 项不变。
- `python3 tests/demo01/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`SUMMARY DEMO-01 pass=35 fail=0 contractVersion=1.0.0`；B03 其余 1058 项 0 差异，T02_03 `docVersionBeforePublish r15 → docVersionAfterPublish r17, docVersionMonotonic true`；S1/T01–T06 手头既有断言全部通过。
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`：exit 0，`RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0)`。
- `python3 tools/arch/check_deps.py`：exit 0、`ARCH CHECK PASS`、0 违规（149 文件/73 py/1 JS-TS、337 imports、92 解析边、无环；layers adapters=10, contracts=51, core=11, editors=21, hosts=10, shell=7, tests=33, workers=6）。
- `check.py --sync`/无参/`--baseline`：均 exit 0（`OK 34 tasks, 104 cases, current FIX-DOCVER-01`、`BASELINE MATCH 122`）。
- 冻结 contracts 56 文件 0 差异；FIX prestate 1083 个受保护文件中除 `tools/demo01/run_demo01_tests.py`、`tests/demo01/README.md` 两个授权测试更新路径外全部 0 变化（最终 08 逐项列出）；DEMO-01 旧证据 13 文件未改；git index 空；未提交/推送；无 `__pycache__`/仓库残留状态目录；新代码/证据脱敏干净；A/B 复跑 document/demo01 结果确定一致（去 ranAt）。

## 5. 改动文件与原因（完整前后散列见 03-change-diff.txt）

- `editors/document/session.py`：修复 `from_snapshot` 未恢复 `version_counter`（唯一产品代码改动）。
- `tools/document/run_document_tests.py`：新增 FIXDOC_01–03 回归断言与 `08-fix-docver.json` 输出。
- `tests/document/README.md`：记录 47 PASS 与 FIX-DOCVER-01 回归。
- `tools/demo01/run_demo01_tests.py`、`tests/demo01/README.md`：按工单允许调整 B03 授权范围与 T02_03 版本单调期望/文档。
- `docs/workstation/tasks.json`、`HANDOFF.md`、`STATUS.md`：关闭 DEMO-01 DONE（limited）、新增 FIX-DOCVER-01 并置 REVIEW、重建看板。
- 其他全部文件（含 `tests/document/run_tests.py`、`demo/s1/`、`contracts/`、其他模块/tests/旧证据）未改。

## 6. 未验与边界

- 仅验证内部快照/STORE 重开后的 `DocumentSession` 版本计数与 `publish_source`/`refresh_dynamic` 单调性；未改/未验 DOCX 导出格式或外部 Word/WPS/Excel 重开（仍为 MOD-F 登记的 unverified 限制）。
- 不改 `to_snapshot` 格式；旧快照无/坏 `version` 按原逻辑回退 r1 且计数器≥1；未做破坏性迁移；未新增必填字段。
- 未做 GUI/Office/WPS/Excel/录屏、跨进程并发、磁盘满/断电、跨文件系统、大文件性能/PLAN 第 27 节门槛；这些仍在既有卡边界。
- 所有测试写入只在全新临时目录；仓库仅修改授权范围文件与任务文档/新证据；未提交/推送/发布。

## 7. 交接与回退

- `tasks.json`：FIX-DOCVER-01 置 REVIEW（owner 我，工单 FIX-DOCVER-01-build-01，evidence 13 项，reviewer 空，current 保持 FIX-DOCVER-01），不置 DONE；DEMO-01 保持 DONE（limited）及 13 项证据；MOD-F/IO-01 保持 DONE。HANDOFF 顶部已加 FIX-DOCVER-01 交付条目，STATUS.md 已 `--sync`。
- 复核：新临时目录运行 `tests/document/run_tests.py`（预期 47/0 exit 0）、`tests/demo01/run_tests.py`（35/0 exit 0）、`tests/m1/run_m1.py`（6/6、215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 03–08 与 README/WORKLOG；通过后置 DONE。
- 回退：按 README「回退」段恢复 session.py 旧逻辑（旧散列见 00-pre-state）、撤回 tools/document 新增回归/README 及 tests/demo01 B03/T02 调整（旧散列见 00-pre-state/03）、删除 FIX-DOCVER-01 任务卡与 HANDOFF 顶部条目及 `docs/workstation/evidence/FIX-DOCVER-01/`，运行 `check.py --sync`；DEMO-01 旧证据无需改，回退后 T02_03 会恢复 r15→r3 旧现象。
