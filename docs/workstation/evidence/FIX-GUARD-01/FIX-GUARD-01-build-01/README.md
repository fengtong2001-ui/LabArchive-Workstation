# FIX-GUARD-01-build-01 证据入口（旧测试守卫同步 / Prism、IO、GAP）

工单：FIX-GUARD-01「旧测试守卫同步（Prism、IO、GAP）」（phase EXT，role 质量，depends EXT-A04/GAP-01；scope「tools/prism、tools/fileio、tools/gap 及既有 17 个跨任务 prestate 守卫 runner（仅守卫豁免段与 GAP-01 G11 只读断言；不改业务代码与行为断言）」；accept「全量测试套件回归：tests/prism 50/0、tests/fileio 31/0、tests/gap 16/0 及既有 15 套件/m1/arch/check 全绿；仅过期跨任务守卫与 G11 冻结计数断言按先例透明同步，原散列记录、其余受保护文件 0 变化、行为断言与计数不变」；resume「按 FIX-DOCVER-01/EXT-A04 先例最小透明同步 tools/prism、tools/fileio、tools/gap 与下游 14 个守卫 runner（记录 17 文件原散列/豁免范围）、调整 GAP-01 G11 只读断言，恢复全量套件全绿并补证据」）
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 FIX-GUARD-01-build-01）。

路线：按 FIX-DOCVER-01 / EXT-A04 先例，仅同步过期跨任务 prestate 守卫与 GAP-01 G11 冻结计数断言（纯标准库、无业务逻辑改动、无新依赖/下载/网络/GUI/外部桌面软件/真实用户数据访问；合成工作簿、Store 沙盒等只在全新临时 `--workdir`/`--out-dir` 生成）。设计、精确豁免集合与边界见 [ADR-16-guard-sync.md](ADR-16-guard-sync.md)，施工/自测修正见 [WORKLOG.md](WORKLOG.md)。

## 修复前基线（已复现）

- `tests/prism` 49/1：B03 577 个 prestate 文件仅 3 项 diff = EXT-A04 授权 `editors/grid/{README.md,editor.py,workbook.py}`；其余 49 条行为/边界断言全过。
- `tests/fileio` 30/1：B03 700 个 prestate 文件 6 项 diff = FIX-DOCVER-01 授权 `editors/document/session.py`、`tools/document/run_document_tests.py`、`tests/document/README.md` + EXT-A04 授权 grid 3 文件（另修改 prism runner 后会增加 `tools/prism/run_prism_tests.py`）；其余 30 条全过。
- `tests/gap` 14/2：B02 1412 个 prestate 文件 16 项 diff = grid 3 + EXT-A04 更新的 13 个回归 runner（另修改 fileio/prism runner 后会增加）；G11 冻结 `len(tasks)==34`/`current==GAP-01`/`DONE==29` 与当前 36 任务/current=FIX-GUARD-01/DONE 31 不一致；其余 14 条读出/确定性断言全过。
- 其余全部套件（contracts 97/0、links 25/0、shell 46/0、store 27/0、m1 6/6/215、grid 56/0、ext_a04 20/0、document 47/0、slides 57/0、image 30/0、wps 44/0、references 46/0、plots 22/0、events 22/0、statistics 24/0、vector 22/0、demo01 35/0、demo02 43/0、demo03 16/0、migrate 17/0）当前全绿。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/prism/run_tests.py --workdir "$TMP/w-prism" --out-dir "$TMP/o-prism"     # 预期 50/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/fileio/run_tests.py --workdir "$TMP/w-fileio" --out-dir "$TMP/o-fileio" # 预期 31/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/gap/run_tests.py --workdir "$TMP/w-gap" --out-dir "$TMP/o-gap"         # 预期 16/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/contracts/run_tests.py --out-dir "$TMP/o-contracts"                    # 97/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/links/run_tests.py --out-dir "$TMP/o-links"                            # 25/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/shell/run_tests.py --workdir "$TMP/w-shell" --out-dir "$TMP/o-shell"   # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/store/run_tests.py --workdir "$TMP/w-store" --out-dir "$TMP/o-store"   # 27/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/w-m1" --out-dir "$TMP/o-m1"               # 6/6、215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"      # 56/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a04/run_tests.py --workdir "$TMP/w-ea" --out-dir "$TMP/o-ea"       # 20/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"    # 47/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"        # 57/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"       # 30/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"         # 44/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref"  # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/w-plots" --out-dir "$TMP/o-plots"   # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/w-ev" --out-dir "$TMP/o-ev"        # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/statistics/run_tests.py --workdir "$TMP/w-st" --out-dir "$TMP/o-st"    # 24/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/vector/run_tests.py --workdir "$TMP/w-vec" --out-dir "$TMP/o-vec"      # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"        # 35/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"        # 43/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo03/run_tests.py --workdir "$TMP/w-d3" --out-dir "$TMP/o-d3"        # 16/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/migrate/run_tests.py --workdir "$TMP/w-mig" --out-dir "$TMP/o-mig"     # 17/0
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py                                                     # 0 违规
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/imagej/`（隔离 JRE/JAR/helper 资产）保持存在（仅 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。FIX-GUARD-01 未下载/安装依赖或启动任何 GUI/Office/外部桌面软件，未读写真实用户数据/库/配置。

## 复核退回修正（2026-12-17 第二轮）

独立复核在首轮全绿基础上发现一处守卫缺陷：13 个下游回归 runner（`demo01/demo02/demo03/document/events/image/migrate/plots/references/slides/statistics/vector/wps`）的 `fix_guard_changed` 循环误写为 `if not gp.exists() or sha_file(gp):`（JSON 类 runner 为 `sha_bytes(gp.read_bytes()):`），非空 64 位 hex 字符串恒真，导致「`fix_guard_scope` 内文件确实已变更」检查恒真而未对照 prestate 散列；`ext_a04`/`fileio`/`gap` 写法原本正确，`prism` 空集不涉及。首轮 17 文件确已变更故套件真实全绿，但该条件可能漏检回退，已修正为：

`pre_hash = pre.get("protectedTreeHashes", {}).get(fg_rel)`，条件 `if not gp.exists() or sha_file(gp) != pre_hash:`（或 `sha_bytes(gp.read_bytes()) != pre_hash`）。

其他断言/计数/豁免集合未改。修正后重跑 22 套件 + m1 + arch + check 三模式全绿，重新生成 `01–08` 证据（`06` 更新新散列/实际变更；`07` 增加 13 runner 对照 prestate 散列的静态核验），并再次置 REVIEW。详见 WORKLOG 第 7 条与 ADR-16。

## 改动位置与验收映射

| 要求 | 实测/产物 | 证据 |
|---|---|---|
| `tools/prism` B03 仅豁免 EXT-A04 grid 3 文件、其余 574 文件 0 差异、50 断言 | B03 通过；50/0；B03 仍名 `B03_protected_existing_files_unchanged`；无行为断言改动 | `02-prism-tests.json/.txt`、`06-guard-sync-original-and-new-hashes.json` |
| `tools/fileio` B03 豁免 FIX-DOCVER-01 3 文件 + EXT-A04 grid 3 + 本任务 fix_guard 2 runner、其余 0 差异、31 断言 | B03 通过；31/0；三组授权范围均实际变更且授权外 0 差异 | `03-fileio-tests.json/.txt`、`06-...json` |
| `tools/gap` B02 豁免 EXT-A04 16 项（grid3+13 runner）+ fix_guard 15 项并断言全变更、其余 0 差异；G11 只读/结构断言；16 断言 | B02 通过；G11 新 ID `G11_tool_read_only_no_repo_mutation_and_valid_tasks`，三散列不变、report 确定性、catalog 对 prestate、任务数/ID/state/current 合法，不再冻结 34/GAP-01/29；16/0 | `04-gap-tests.json/.txt`、`06-...json`、`07-boundary-static.json` |
| 下游 14 个 runner（含 `tools/ext_a04`）按 prestate 交集新增 fix_guard_scope、不硬编码漏项、原授权逻辑有效、断言数不变 | 17 个 runner 均已修改且新旧散列不同；每文件 scopes/actualChanged/unauthorizedDiffs 记录；ext_a04 20/0，其余 13 runner 47/57/30/44/46/22/22/24/22/35/43/16/17 全 0 失败 | `06-guard-sync-original-and-new-hashes.json`、`05-all-suites.json`、`07-boundary-static.json` |
| 全量套件/m1/arch/check 全绿、A/B 可复现 | prism 50/0、fileio 31/0、gap 16/0 的 A 与 B 均 exit 0 且 pass/fail 与每条 result 的 id/ok 相同；按既有 IO-01 复验口径规范化 `ranAt` 与文件系统 `inode`/`inodeBefore`/`inodeAfter`/`mtimeNs` 字段后，三者 02 JSON 及全部场景 JSON 均一致（原始 JSON 仅去 `ranAt`：prism、gap 一致；fileio 仅 3 条 detail 与 03/05/07 场景 JSON 的 inode/mtimeNs 随全新临时目录变化，故不声称原始字节一致，见 `05-all-suites.json` 的 `ABEqualNormalizedFilesystemMetadata`/`ABDetailDiffResultIds` 与 `scenarioFilesEqualNormalized`，未弱化任何断言）；contracts 97/0、links 25/0、shell 46/0、store 27/0、m1 6/6/215、grid 56/0、ext_a04 20/0、document 47/0、slides 57/0、image 30/0、wps 44/0、references 46/0、plots 22/0、events 22/0、statistics 24/0、vector 22/0、demo01 35/0、demo02 43/0、demo03 16/0、migrate 17/0；arch 0 违规；check.py 三模式 0（36 tasks, 104 cases, current FIX-GUARD-01；BASELINE MATCH 122） | `02–04`、`05-all-suites.json`、`08-final-check.txt` |
| 仅守卫段改动，业务/契约/旧证据/测试夹具/其他任务未变，无残留进程/pycache | prestate 1441 受保护文件 0 差异；17 runner 原/新散列记录且全部变更；contracts 56、参考夹具 7、catalog SHA 0 变化；旧证据/GAP prestate/EXT prestate 未改；未修改任何业务模块/`tests/`/`tools/grid`；脱敏/无依赖/GUI 扫描干净；无残留进程/`__pycache__` | `00-pre-state.json`、`06-...json`、`07-boundary-static.json`、`08-final-check.txt` |

## 证据文件（15 个）

`00-pre-state.json`（修复前 FIX-GUARD-01 TODO/36 任务/current=FIX-GUARD-01/DONE 31、17 runner 原散列、1441 受保护文件散列、contracts/catalog/参考夹具/全套件修复前基线）；`01-env-and-files.txt`；`02-prism-tests.json/.txt`；`03-fileio-tests.json/.txt`；`04-gap-tests.json/.txt`；`05-all-suites.json`（22 套件+m1+arch+check 全量结果与 A/B 原始/规范化标记）；`06-guard-sync-original-and-new-hashes.json`（17 文件原/新散列、逐 runner fix_guard/ext_a04/fix_docver 豁免集合、实际变更清单、授权外 prestate 差异=[]）；`07-boundary-static.json`（仅授权 runner 守卫段改动、业务/旧证据/契约/夹具无变化、无禁用依赖/网络/GUI、无残留进程；含 13 个下游 runner `fix_guard_changed` 对照 prestate 散列的静态核验与 17 文件 marker 检查）；`08-final-check.txt`（最终校验）；`ADR-16-guard-sync.md`；`README.md`；`WORKLOG.md`。

## 未验与交接

- 本任务不改变产品能力与真实外部软件验证范围；既有未验项（真实 Excel/WPS/FlowJo/SPSS/Illustrator 等桌面软件、GUI/输入法/录屏、Windows 实机/宿主、PLAN 26–30 性能门槛等）保持原状，未新增未验；未启动任何外部桌面软件/GUI，未读写真实用户数据/库/配置。
- G11 不再断言任务表冻结计数是该任务接受的显式调整：只保留只读不变量与任务表结构合法性，任务数 ≥34、current 指向有效任务、states 合法；这避免后续合法扩展卡加入时再次误报，同时不削弱只读/确定性检查。
- 交接：`tasks.json` FIX-GUARD-01 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 FIX-GUARD-01-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current=FIX-GUARD-01；36 tasks，DONE 31、REVIEW 1、TODO 4；其余 35 项任务定义/依赖/状态未改）；`HANDOFF.md` 顶部追加条目；`STATUS.md` 已由 `check.py --sync` 重建。独立复核请按上方命令在全新临时目录串行运行，抽查 02–08、ADR-16、README/WORKLOG，重点核对 13 个下游 runner 的 `fix_guard_changed` 已对照 `prestate["protectedTreeHashes"]` 散列且无恒真条件、17 runner 仅守卫段改动与原/新散列、prestate 1441 受保护文件 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。回退：按 `00-pre-state.json` `authorizedGuardSyncOriginalHashes` 恢复 17 runner 原稿（等价逆操作删除守卫豁免段并恢复 G11 旧断言），删除 `docs/workstation/evidence/FIX-GUARD-01/`，恢复 `tasks.json` FIX-GUARD-01 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 HANDOFF 顶部 FIX-GUARD-01 条目并运行 `check.py --sync`。
