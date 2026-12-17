# FIX-GUARD-01-build-01 施工记录（WORKLOG）

工单：FIX-GUARD-01「旧测试守卫同步（Prism、IO、GAP）」（phase EXT，role 质量，depends EXT-A04/GAP-01；scope「tools/prism、tools/fileio、tools/gap 及既有 17 个跨任务 prestate 守卫 runner（仅守卫豁免段与 GAP-01 G11 只读断言；不改业务代码与行为断言）」；accept「全量测试套件回归：tests/prism 50/0、tests/fileio 31/0、tests/gap 16/0 及既有 15 套件/m1/arch/check 全绿；仅过期跨任务守卫与 G11 冻结计数断言按先例透明同步，原散列记录、其余受保护文件 0 变化、行为断言与计数不变」；resume「按 FIX-DOCVER-01/EXT-A04 先例最小透明同步 tools/prism、tools/fileio、tools/gap 与下游 14 个守卫 runner（记录 17 文件原散列/豁免范围）、调整 GAP-01 G11 只读断言，恢复全量套件全绿并补证据」）
负责人：叮咚鸡 DeepSeek V4.1 Flash 1214；日期：2026-12-17；状态：REVIEW（待独立复核，非 DONE）。

## 1. 施工范围与步骤

1. 读取 `docs/workstation/tasks.json` FIX-GUARD-01 卡、`docs/workstation/evidence/GAP-01/GAP-01-build-01/06-p1p2-extension-cards.json` 来源子卡与 EXT-A04/FIX-DOCVER-01 证据（先例授权范围与守卫更新方式）、全部 17 个目标的 prestate runner 与对应历史 prestate JSON、`contracts/` 1.0.0、ARCH-01、`PLAN.md` 26–30；确认当前未修改代码前失败基线：tests/prism 49/1（B03 grid 3）、tests/fileio 30/1（B03 6 项含 FIX-DOCVER-01/EXT-A04 scope）、tests/gap 14/2（B02 16 项 + G11 冻结计数 34/GAP-01/29 vs 36/FIX-GUARD-01/31）；其余 19 套件/m1/arch 基线全绿。
2. 捕获 `00-pre-state.json` 与置 ACTIVE：
   - `protectedTreeHashes` 1441 个文件（排除任务文档 `tasks.json`/`HANDOFF.md`/`STATUS.md`、新证据 `evidence/FIX-GUARD-01` 与 17 个授权改动 runner；包含 contracts/tests/tools/editors/adapters/workers/demo/core/shell/hosts/mac/旧证据/参考夹具/`catalog.tsv`）。
   - `authorizedGuardSyncOriginalHashes` 记录 17 个授权 runner 原散列；`referenceHashes` 7 项；`contractsFrozenCheck` 56 文件 0 diff；`catalogInfo` SHA `0ece6bac…`/104 行；`tasksState` 改动前 FIX-GUARD-01 TODO/current=FIX-GUARD-01/36 任务/DONE 31；`beforeSuiteResults` 修复前全量套件结果（prism 49/1、fileio 30/1、gap 14/2、其余全 0 失败/m1 6/6、215 断言）。
   - 随后 FIX-GUARD-01 置 ACTIVE（owner 我，current 保持 FIX-GUARD-01，其余 35 项任务不变），`check.py --sync`/`check.py` 0。
3. 用脚本对每个 runner 的对应历史 prestate 的 `protectedTreeHashes` 与 17 个 runner 路径集合求交集，得到每文件 `fix_guard_scope`（结果写入证据 `06-guard-sync-original-and-new-hashes.json`，代码中逐 runner 精确列出，未硬编码漏项）：
   - prism 空集；fileio = {document runner, prism runner}；gap = 15 个既有 runner；ext_a04 = {fileio, gap, prism}；其余 13 runner 分别为 prestate 中已存在的早先 runner 子集（document={prism}；slides={demo01,document,fileio,image,prism}；image={demo01,document,fileio,prism}；wps={demo01,document,fileio,image,prism,slides}；references={demo01,document,fileio,image,prism,slides,wps}；plots={demo01,demo02,document,fileio,image,prism,references,slides,wps}；events={demo01,demo02,document,fileio,image,plots,prism,references,slides,wps}；statistics={demo01,demo02,document,events,fileio,image,plots,prism,references,slides,wps}；vector={demo01,demo02,document,events,fileio,image,plots,prism,references,slides,statistics,wps}；demo01={document,fileio,prism}；demo02={demo01,document,fileio,image,prism,references,slides,wps}；demo03={demo01,demo02,document,events,fileio,image,plots,prism,references,slides,statistics,vector,wps}；migrate={demo01,demo02,demo03,document,events,fileio,image,plots,prism,references,slides,statistics,vector,wps}）。
4. 仅修改守卫段：
   - `tools/prism/run_prism_tests.py` B03：绕过并断言 `ext_a04_scope` 3 个 grid 文件已变更、其余 574 个 MOD-C prestate 文件 0 差异；`fix_guard_scope` 为空；检查名/50 断言与行为逻辑不变。
   - `tools/fileio/run_fileio_tests.py` B03：增加 `fix_docver_scope`（3 文件）、`ext_a04_scope`（grid 3）与 `fix_guard_scope`（document/prism 两 runner），分别断言三组授权范围均已实际变更、其余 prestate 文件 0 差异；检查名/31 断言与行为逻辑不变。
   - `tools/gap/run_gap_tests.py` B02：增加 `ext_a04_scope`（grid 3 + 13 个既有 runner）与 `fix_guard_scope`（15 项），断言两组授权范围实际变更清单等于集合、授权范围外文件 0 差异；G11 更新为 `G11_tool_read_only_no_repo_mutation_and_valid_tasks`：保留 tasks/catalog/GAP prestate 三散列只读不变、`r2["report"]==REPORT`、catalog 与 GAP prestate 一致，删除已过期的 `tasks==34/current==GAP-01/DONE==29` 冻结断言，改为任务表结构合法（任务数 ≥34、id 非空唯一、state 属于 TODO/READY/ACTIVE/REVIEW/BLOCKED/DONE、current 存在于 id 中）；总检查数 16 不变。
   - 下游 13 个（document/slides/image/wps/references/plots/events/statistics/vector/demo01/demo02/demo03/migrate）+ `tools/ext_a04/run_ext_a04_tests.py`：在既有 ext_a04/fix_docver 豁免逻辑旁新增 `fix_guard_scope` 精确子集、`fix_guard_changed` 计算/循环跳过/条件/详情字段；保留原 `ext_a04_scope`/`ext_a04_required`/`authorizedExtA04Scope`/`authorizedExtA04Changed`、demo01 的 `fix_docver_scope` 与 ext_a04 的 `authorizedRegressionGuardOriginalHashes` 13 项原散列/文本 `authorizedExtA04Scope` 校验；不改变任何断言 ID/期望/计数/业务逻辑。
   - 未修改任何业务模块、`contracts/`、`tests/`、`catalog.tsv`、旧证据/旧 prestate、`tools/grid`、其他 `tools`、正式应用/夹具。
5. 逐文件探测/验证：17 个 runner 新散列全部 != 原散列；每个 runner 的 `fix_guard_scope` 内文件实际变更；授权范围外该 runner 的旧 prestate 文件 0 差异；contracts/参考夹具/catalog/旧证据 0 变化。
6. 最终全量校验：tests/prism、tests/fileio、tests/gap 的 A/B 新目录均 exit 0 且 outcome/断言状态一致；prism、gap 原始 JSON 去 `ranAt` 后一致，fileio 仅 3 条 detail（S01/S02/S05）及 03/05/07 场景 JSON 的 inode/mtimeNs 字段随临时目录不同，按既有 IO-01 复验口径规范化（去除 ranAt 与 inode/inodeBefore/inodeAfter/mtimeNs）后 02 与场景 JSON 一致；其余 19 套件 + m1 + arch + check.py 三模式全绿；脱敏/残留进程/pycache/范围确认；更新 `tasks.json` FIX-GUARD-01 为 REVIEW、`HANDOFF.md` 顶部条目、`STATUS.md` 重建；证据 15 文件写入本目录。

## 2. 自测失败与修正（保留记录）

1. **Prestate 基线结果采集脚本双重执行**：首次捕获 `00-pre-state.json` 时基线套件循环里辅助命令被同一条表达式多执行了一次，且前后使用同一 `--out-dir`，第二次因 out-dir 非空退出 1 导致 `beforeSuiteResults` 全为 1/空 summary。发现后在任何 runner 修改前用修正脚本对 22 个套件逐一使用独立全新临时目录重跑并写回 `beforeSuiteResults`（实际值：prism 49/1、fileio 30/1、gap 14/2，其余全部通过，m1 6/6、215 断言），并加 `beforeSuiteResultsNote` 说明采集口径；`tasksState`/受保护散列/原 runner 散列等其余 prestate 内容未受影响。
2. **Runner 补丁脚本中途断言失败（未污染文件）**：
   - 第一轮对 13 个既有 runner 批量插入 fix_guard 时，`document` 在详情字段定位断言处失败：脚本采用文件末尾才写回策略，因此未部分修改任何文件（重新检查确认无 fix_guard 字段）；修正详情字段插入方式（不假定尾随逗号，兼容 `})` 与 `, "referenceCompared"` 两种尾随结构）。
   - 第二轮部分文件（document/slides/image/wps/references）成功写回后，在 `plots` 条件断言处因 plots 的条件行无尾随逗号失败；随后对剩余 8 个文件改用不带逗号的精确子串插入条件，最终 17 个 runner 全部补丁成功并 `py_compile` 通过；失败的是编辑脚本断言，不是测试断言，未丢弃任何检查。
3. **GAP G11 检查 ID 调整**：按要求将旧 `G11_tool_read_only_no_repo_mutation_tasks_34_and_catalog_unchanged` 改为 `G11_tool_read_only_no_repo_mutation_and_valid_tasks`；未改 G01–G10 及断言计数（16）；确认 B02 仍校验 GAP prestate 自身记录的旧 tasksState（TODO/34/29）但不再对当前任务表冻结计数，因而对合法新增的 EXT-A04/FIX-GUARD-01 任务不再误报。
4. **FIX-GUARD 运行结果核对**：修复前 prism 49/1、fileio 30/1、gap 14/2 与工单基线一致；修复后 prism 50/0、fileio 31/0、gap 16/0；原 13 个下游 runner 与 ext_a04 全通过且通过计数/断言 ID 无变化（document 47、slides 57、image 30、wps 44、references 46、plots 22、events 22、statistics 24、vector 22、demo01 35、demo02 43、demo03 16、migrate 17、ext_a04 20）。
5. **文档笔误**：ADR-16 表格中 `z 增加` 修正为 `后增加`。
6. **最终 A/B 复现口径核对**：收尾检查初期曾按「三套件去 `ranAt` 后原始 JSON/场景输出均一致」记录；实测发现 `tests/fileio` 的原始 JSON 在 S01/S02/S05 的 detail 及场景 03/05/07 仅因全新临时目录的 `inode`/`inodeBefore`/`inodeAfter`/`mtimeNs` 字段不同（outcome/pass/fail/断言 id 完全一致，且与既有 `IO-01` 证据 `09-final-check.txt` 的复验规范化口径一致）。保留原始比较结果（`ABEqualWithoutRanAt=false`）不掩盖，并在 `05-all-suites.json`/`08-final-check.txt` 同时记录 `ABOutcomeEqual=true`、`ABDetailDiffOnlyFilesystemMetadata=true` 与规范化后一致字段，同步修正 README/WORKLOG/HANDOFF/任务说明；未弱化任何测试断言。

7. **独立复核退回缺陷（首轮守卫条件恒真）**：首轮交付后复核指出 13 个下游 runner（demo01/demo02/demo03/document/events/image/migrate/plots/references/slides/statistics/vector/wps）的 `fix_guard_changed` 循环使用 `if not gp.exists() or sha_file(gp):` 或 `sha_bytes(gp.read_bytes()):`，非空 hex 字符串恒真，未对照 prestate 散列，导致「fix_guard_scope 内文件确已变更」检查恒真并可能漏检未来回退；`ext_a04`/`fileio`/`gap` 原本正确，`prism` 空集不涉及。已逐文件修正为 `pre_hash = pre.get("protectedTreeHashes", {}).get(fg_rel)` 后比较 `sha_file(gp) != pre_hash`（JSON 类 runner 比较 `sha_bytes(gp.read_bytes()) != pre_hash`），未改断言/计数/豁免集合；`py_compile` 通过。修正后重新运行全部 22 套件 + m1 + arch + check 三模式全绿，重新生成 `01–08` 证据（含 17 runner 新散列、实际变更与 `07` 的 13 runner 条件静态核验），README/ADR-16/本记录/HANDOFF/任务说明同步记录本轮修正；再次置 REVIEW。

## 3. 最终结果（以 `08-final-check.txt` 为准）

- 以下为第二轮修正（13 个 runner 恒真条件改为对照 prestate 散列）后全新临时目录重跑、并重新生成 01–08 证据的结果：
- `tests/prism`：50/0 exit 0（B03 仅 grid3 授权变更、其余 574 文件 0 差异；A/B outcome 一致且去 `ranAt` 原始一致）；`tests/fileio`：31/0 exit 0（FIX-DOCVER-01/EXT-A04/FIX-GUARD 三组授权范围全部实际变更、其余 0 差异；A/B outcome 一致；按既有 IO-01 口径规范化文件系统 inode/mtimeNs 后一致，原始去 `ranAt` 仅 3 条 detail 的元数据不同）；`tests/gap`：16/0 exit 0（B02 两组范围全变更/其余 0 差异；G11 只读/结构断言通过；A/B outcome 一致且去 `ranAt` 原始一致）。
- 其余套件全部 exit 0：contracts 97/0、links 25/0、shell 46/0、store 27/0、m1 6/6（215 断言）、grid 56/0、ext_a04 20/0、document 47/0、slides 57/0、image 30/0、wps 44/0、references 46/0、plots 22/0、events 22/0、statistics 24/0、vector 22/0、demo01 35/0、demo02 43/0、demo03 16/0、migrate 17/0。
- `tools/arch/check_deps.py` 0 违规；`check.py --sync`/无参/`--baseline` 均 0（OK 36 tasks, 104 cases, current FIX-GUARD-01；BASELINE MATCH 122）；`构建/imagej/` 存在且未改；冻结 contracts 56 文件 0 差异；FIX-GUARD prestate 1441 个受保护旧文件 0 变化；参考夹具 7 文件 0 变化；catalog SHA `0ece6bac…` 未变；17 个授权 runner 新旧散列均不同且原散列记录在 prestate `authorizedGuardSyncOriginalHashes`；旧证据 0 变化；git index 空、未提交/推送；无 `__pycache__`/仓库状态残留；新增代码/证据脱敏扫描干净；无残留旧版应用/Office/外部桌面/ImageJHelper/Java 主进程（既有 macOS WPS Finder 扩展 appex 自 Dec 16 系统管理，非测试启动）。
- 证据 15 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-prism-tests.json`、`02-prism-tests.txt`、`03-fileio-tests.json`、`03-fileio-tests.txt`、`04-gap-tests.json`、`04-gap-tests.txt`、`05-all-suites.json`、`06-guard-sync-original-and-new-hashes.json`、`07-boundary-static.json`、`08-final-check.txt`、`ADR-16-guard-sync.md`、`README.md`、`WORKLOG.md`。

## 4. 未验与限制

- 本任务不触及产品能力/真实桌面软件验证范围；真实 Excel/WPS/FlowJo/SPSS/Illustrator/Office/EndNote/Zotero/ImageJ/Fiji/Origin 等桌面软件、GUI/输入法/录屏、Windows 实机、PLAN 26–30 性能门槛等仍未验并维持各自原登记；未下载/安装依赖、未启动任何 GUI/外部桌面软件、未读写真实用户数据/库/配置。
- 守卫同步仅修改跨任务 prestate 保护检查的授权范围与 GAP G11 过期冻结计数断言；不新增/修改任何产品行为断言，不重新验收业务功能；`fix_guard_scope` 为各历史 prestate 的静态交集，未来若再次修改这些 runner 需按先例继续记录原/新散列与透明豁免。

## 5. 交接与回退

- `tasks.json`：FIX-GUARD-01 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 FIX-GUARD-01-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current 保持 FIX-GUARD-01），不置 DONE；其余 35 项任务定义/依赖/状态未改（36 任务，DONE 31、REVIEW 1、TODO 4）。`HANDOFF.md` 顶部追加 FIX-GUARD-01 条目；`check.py --sync` 重建 `STATUS.md`。
- 独立复核建议：全新临时目录串行运行上方复验命令，重点核对 tests/prism 50/0、tests/fileio 31/0、tests/gap 16/0 及其修复前基线（00-pre-state.json）；抽查 `06-guard-sync-original-and-new-hashes.json` 的 17 文件原/新散列与逐 runner 豁免集合、`07-boundary-static.json` 的仅守卫段改动/无业务/旧证据/契约变化、`08-final-check.txt` 和 ADR-16/README/WORKLOG；确认 prestate 1441 受保护文件 0 差异、17 runner 全部实际变更且授权外无变化、无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：按 `00-pre-state.json` 的 `authorizedGuardSyncOriginalHashes` 恢复 17 个 runner 原稿（等价逆操作：移除各 runner 的 fix_guard_scope/变更跳过/条件/详情，恢复 prism/fileio/gap 原 B03、GAP G11 旧 ID 与旧冻结断言，恢复 ext_a04 B01 原条件），删除 `docs/workstation/evidence/FIX-GUARD-01/`，恢复 `tasks.json` FIX-GUARD-01 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部 FIX-GUARD-01 条目并运行 `check.py --sync`；未改业务/旧证据/契约/夹具，回退后已知基线为 prism 49/1、fileio 30/1、gap 14/2。
