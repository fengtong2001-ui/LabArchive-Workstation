# FIX-DOCVER-01-build-01 证据入口

工单：FIX-DOCVER-01「文档重开版本计数单调」（M2，2026-12-16，负责人 叮咚鸡 DeepSeek V4.1 Flash 1214）
状态：REVIEW，待独立复核；非 DONE。
任务来源：DEMO-01 复核通过（limited）时确认 `T02_03` 暴露的既有缺陷候选 `docVersionBeforePublish r15 → docVersionAfterPublish r3`；按肥鱼安排新建本卡并只修 `DocumentSession.from_snapshot`。

交付范围：

- 代码修复：`editors/document/session.py` 的 `DocumentSession.from_snapshot`（从快照 `version` 恢复 `version_counter`）。
- 回归断言：`tools/document/run_document_tests.py`（`FIXDOC_01–03`，由既有薄入口 `tests/document/run_tests.py` 执行，输出 `08-fix-docver.json`）；`tests/document/README.md` 更新为 47 PASS。
- 必要测试边界/期望修正：`tools/demo01/run_demo01_tests.py`（B03 仅豁免 FIX-DOCVER-01 授权范围 4 个路径并断言修复文件确实变化、其余 1058 个受保护文件逐一比对；T02_03 改为明确断言文档版本从 r15 单调递增至 r17，`docVersionMonotonic=true`）；`tests/demo01/README.md` 同步说明；`04-fix-document-tests` / `06-demo01-regression` 验证既有断言未降低强度。
- 未修改：`contracts/`、其他既有模块、既有其他 tests、tools/arch、旧证据（含 DEMO-01 全部 13 个证据文件）、正式应用源码、分支/索引；未提交/推送。

## 复验命令（仓库根，全新空临时目录）

- `python3 tests/document/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 47 PASS / 0 FAIL，exit 0）
- `python3 tests/demo01/run_tests.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 35 PASS / 0 FAIL，exit 0）
- `python3 tests/m1/run_m1.py --workdir <fresh>/work --out-dir <fresh>/out`（预期 6/6、215 断言，exit 0）
- `python3 tools/arch/check_deps.py`（预期 0 违规）
- `python3 docs/workstation/check.py --sync` / `python3 docs/workstation/check.py` / `python3 docs/workstation/check.py --baseline`（预期 `OK 34 tasks, 104 cases, current FIX-DOCVER-01`、`BASELINE MATCH 122`）

## 验收结果（2026-12-16 实测）

| 验收项 | 结果 | 证据 |
|---|---|---|
| `from_snapshot` 恢复或推高 `version_counter` | 从 `version` 解析序号：r5→5、r15→15；缺省/不可解析旧快照保持 `version_counter≥1`、`document_version` 原逻辑 r1；修复前 `from_snapshot` 后 counter=1 的最小复现已消失（修复后 r4→4）。 | `01-reproduction-before.txt`、`03-change-diff.txt`、`04-fix-document-tests.*`（FIXDOC_01） |
| 重开后 `publish_source`/`refresh_dynamic` 的 `document_version` 单调不回退 | 重开 r5 → `publish_source` r6（返回 r6，动态字段/图 stale，显示 `P = [待刷新：绑定 r1，源 r2]`）→ `refresh_dynamic` r7（返回 r7，字段 `P = 0.28786413473` 绑定 r2、非 stale，图 r2）；序列 `["r5","r6","r7"]` 单调递增。DEMO-01 T02_03 重开后 r15 → r16 → r17，`docVersionMonotonic=true`。 | `05-fix-docver-regression.json`、`04-fix-document-tests.txt`、`06-demo01-regression.*` |
| 新增回归断言 | `tests/document` 断言 44→47：`FIXDOC_01_from_snapshot_restores_version_counter_from_version`、`FIXDOC_02_reopened_publish_source_version_increments_no_regression`、`FIXDOC_03_reopened_refresh_dynamic_version_continues_monotonic`；既有 44 断言原样保留。 | `04-fix-document-tests.txt/.json`、`05-fix-docver-regression.json` |
| `tests/document` 全绿 | `SUMMARY MOD-F pass=47 fail=0 contractVersion=1.0.0`，exit 0。 | `04-fix-document-tests.txt`、`08-final-check.txt` |
| `tests/demo01` 全绿 | `SUMMARY DEMO-01 pass=35 fail=0 contractVersion=1.0.0`，exit 0；B03 其余 1058 项 0 差异且仅 3 个授权范围文件变更为 session.py/tools/document/README，`run_tests.py` 未变；T02_03 期望更新为单调递增 r15→r17。 | `06-demo01-regression.txt/.json`、`03-change-diff.txt` |
| `tests/m1` 全绿 | `RESULT: M1 PASS (6/6 steps PASS, failures=0, envUnavailable=0; assertions passed=215 failed=0) exit=0`。 | `07-m1-arch-check.txt` |
| `tools/arch/check_deps.py` 全绿 | exit 0，0 违规；149 文件（73 py、1 JS/TS）、337 imports、92 解析边、无环；layers adapters=10, contracts=51, core=11, editors=21, hosts=10, shell=7, tests=33, workers=6。 | `07-m1-arch-check.txt`、`08-final-check.txt` |
| `check.py` 全绿 | `--sync`/无参/`--baseline` 均 exit 0；`OK 34 tasks, 104 cases, current FIX-DOCVER-01`；`BASELINE MATCH 122`。 | `08-final-check.txt` |
| 边界/未改旧证据 | 冻结 contracts 56 文件 0 差异；FIX prestate 1083 个受保护文件中除既有 `tests/demo01` 说明/套件 2 个授权更新路径外全部 0 变化（实际保护 1081 项 + scope 文件单独记录）；DEMO-01 13 个旧证据文件与旧 reviewer 均未改；无 `__pycache__`/仓库残留状态目录；未提交/推送。 | `00-pre-state.json`、`03-change-diff.txt`、`08-final-check.txt` |

## 文件清单（13 个）

| 文件 | 内容 |
|---|---|
| `00-pre-state.json` | 接手时时间/平台、git 状态/HEAD/分支、`check.py --sync`、任务状态（|DEMO-01 DONE、FIX-DOCVER-01 ACTIVE、current FIX-DOCVER-01、34 tasks）、冻结 contracts 56 核对、1083 个受保护既有文件散列（排除授权 scope）、scope 文件初始散列、证据目录起始不存在 |
| `01-reproduction-before.txt` | 修复前最小复现纯内存输出（session.py 旧散列；before r4/4 → reopen r4/1 → publish r2 → refresh r3；version_sequence=[4,3,2,3]，单调 False） |
| `02-document-tests-before.txt` | 修复前 `tests/document` 基线输出（44 PASS / 0 FAIL，exit 0） |
| `03-change-diff.txt` | 根因、修复代码前后、行为说明、回归断言说明、tests/demo01 必要更新（授权范围 + 单调期望）、修改文件前后散列、未修改声明 |
| `04-fix-document-tests.txt` / `.json` | 修复后全新 workdir/out-dir 运行 `tests/document/run_tests.py` 完整输出与结构化结果（47 PASS / 0 FAIL） |
| `05-fix-docver-regression.json` | `08-fix-docver.json` 内容：FIXDOC_01–03 结果与版本序列/计数器/字段 stale→fresh 摘要 |
| `06-demo01-regression.txt` / `.json` | 修复后全新 workdir/out-dir 运行 `tests/demo01/run_tests.py` 完整输出与结构化结果（35 PASS / 0 FAIL，含 B03 授权范围与 T02_03 r15→r17） |
| `07-m1-arch-check.txt` | 修复后 M1 回归完整输出（6/6、215 断言、exit 0）与 ARCH 检查输出（0 违规） |
| `08-final-check.txt` | 收尾校验：A/B 复跑（document/demo01）与证据一致性、M1、ARCH、check.py 三模式、git 状态/索引、冻结契约、受保护文件/scope/新旧证据散列、01–07 哈希、脱敏/`__pycache__`/残留扫描、范围确认 |
| `README.md` / `WORKLOG.md` | 本入口与施工记录（修复步骤、失败与调整、验证、未验/边界、交接回退） |

## 未验与边界

- 仅验证内部快照/STORE 重开后的 `DocumentSession` 版本计数与 `publish_source`/`refresh_dynamic` 单调性；未新增/修改任何 DOCX 导出格式或外部 Word/WPS 重开验证（仍继承 MOD-F 的 unverified 限制）。
- 未改 `to_snapshot` 结构/既有快照格式；旧快照若 `version` 字段缺失/不可解析按原逻辑 `r1` 且计数器至少 1，未引入新必填字段；未做破坏性迁移。
- 未验证真实 GUI/Office/WPS/Excel/录屏、跨进程并发、磁盘/断电极端故障、PLAN 第 27 节性能门槛；这些仍由既有卡边界登记。
- 所有写入只在测试临时目录；仓库内仅修改允许范围文件与任务文档/新证据；未提交/推送/发布。

## 交接与回退

- `tasks.json`：FIX-DOCVER-01 置 **REVIEW**（owner 叮咚鸡 DeepSeek V4.1 Flash 1214，工单 FIX-DOCVER-01-build-01，evidence 13 项，reviewer 空），`current` 保持 FIX-DOCVER-01；不置 DONE；DEMO-01 保持 DONE（limited）与 13 项证据；其余任务不变。
- 复核建议：新临时目录运行 `tests/document/run_tests.py`（预期 47/0 exit 0）、`tests/demo01/run_tests.py`（35/0 exit 0）、`tests/m1/run_m1.py`（6/6、215 断言）、`tools/arch/check_deps.py`（0 违规）、`check.py`/`--baseline`；抽查 `03-change-diff.txt`、`04`–`08` 与 `WORKLOG.md`；通过后置 DONE。
- 回退：将 `editors/document/session.py` 的 `from_snapshot` 恢复为 `92ef82b13322c9da996cd61f7cf61f09e56335ca0c37f292df4023b52fa055ef` 对应旧逻辑（删除 `raw_version` 到 `version_counter` 恢复段，恢复 `sess.document_version = data.get("version") or "r1"`）；移除 `tools/document/run_document_tests.py` 的 `run_fix_docver`/调用/`08-fix-docver.json` 输出；恢复 `tests/document/README.md` 与 `tools/demo01/run_demo01_tests.py`、`tests/demo01/README.md` 到 `00-pre-state.json` 记录散列；把 FIX-DOCVER-01 从 `tasks.json` 删除、`current` 改回无待办或指定项并删除 HANDOFF 顶部 FIX 条目，删除 `docs/workstation/evidence/FIX-DOCVER-01/`，运行 `python3 docs/workstation/check.py --sync`；旧证据/DEMO-01 不需改动（T02_03 旧 r3 复现将返回，待另决定）。
