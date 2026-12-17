# EXT-A06-build-01 施工记录（WORKLOG）

工单：EXT-A06「Excel 透视表与关联图表（A06 扩展）」（phase EXT，role 表格，depends MOD-A/EXT-A04/GAP-01；scope「editors/grid、表格适配器（从 GAP-01 子卡 GAP-EXT-excel-A06-macos-arm64 立卡）」；accept「A06 通过：按组汇总，追加样本并刷新关联图；总数、分组标签和系列引用一致」；resume「在 editors/grid 增量实现按组汇总透视表、关联图表系列引用、追加样本后显式刷新与快照兼容（保持 A01–A04/Q05 既有断言与 tests/grid 56/0、tests/ext_c04 20/0）」）
负责人：叮咚鸡 DeepSeek V4.1 Flash 1214；日期：2026-12-17；状态：REVIEW（待独立复核，非 DONE）。

## 1. 开工、读取与边界

1. 读取 `docs/workstation/tasks.json` EXT-A06 卡（开工时 TODO，owner/evidence 空，current=EXT-A06；39 任务/DONE 34/TODO 5）、GAP-01 子卡 `GAP-EXT-excel-A06-macos-arm64`（P1，weight 3，catalogId A06，capability 透视与图表，operation「按组汇总，追加样本并刷新关联图」，passCondition「总数、分组标签和系列引用一致」）、`catalog.tsv` A06 行、`contracts/` 1.0.0、`editors/grid/{README,editor,workbook,views,formula,hub,address,envelope,__init__}.py`、`tests/grid` 56 断言、`tools/grid` 静态约束（B03–B06）、EXT-A04 证据/ADR-15/测试 20 断言（`ext_a04_scope` 先例）、adapters/grid_formats 不改约束、demo/s1–s3 使用 GridSession 的方式。
2. 边界决定：新增 `editors/grid/pivot.py`；最小修改既有 `editors/grid/{README.md,workbook.py,editor.py}`（均为现有守卫 `ext_a04_scope` 覆盖的 3 个既有文件）；不改 `__init__.py`/`address.py`/`envelope.py`/`formula.py`/`hub.py`/`views.py`、`adapters/grid_formats`、16 个既有守卫 runner（demo01…wps）、既有 `tests/grid`/`tools/grid`/`tests/ext_a04`/`tools/ext_a04` 断言与业务测试；仅按先例透明同步 2 个历史守卫 runner（`tools/ext_c04/run_ext_c04_tests.py`、`tools/ext_c06/run_ext_c06_tests.py`）的 B03 豁免段 `ext_a06_scope`（不改行为断言/ID/计数）；不改契约/夹具/旧证据/其他 38 任务；无依赖/下载/安装/网络/GUI/Excel/WPS/外部桌面软件；不提交/推送。
3. 修改代码前捕获 `00-pre-state.json`（先建证据目录，先写 00）：
   - 初始 `protectedTreeFileCount=1510`（排除任务文档 `tasks.json`/`HANDOFF.md`/`STATUS.md`、新证据 `evidence/EXT-A06`、3 个允许既有文件 `editors/grid/{README.md,editor.py,workbook.py}`；包含 16 个既有守卫 runner 与 2 个历史守卫 runner、`editors/grid` 其他既有文件、`adapters/grid_formats`、旧证据/模块/测试/契约/夹具/catalog；新路径 `pivot.py`/`tests/ext_a06`/`tools/ext_a06` 尚不存在，不进 prestate）。
   - `allowedScopeOriginalHashes` 3 文件原散列；`contractsFrozenCheck` 56 文件 0 差异；`referenceHashes` 7；`catalogInfo` SHA `0ece6bac364cbaa1ed3ee106a9a810125a55022dfc4ba1029d6c9259456e88fe`/104 行；`gapCard` A06；`tasksState` EXT-A06 TODO/current=EXT-A06/39/DONE 34/TODO 5；`check.py`/`--baseline` 前置快照。
   - 全量回归发现 `tools/ext_c04`、`tools/ext_c06` 的历史 B03 也保护 grid3 后，在**编辑任何守卫 runner 前**将这两个 runner 原散列从 `protectedTreeHashes` 移入 `authorizedRegressionGuardOriginalHashes`、`protectedTreeFileCount` 更正为 1508，并加入 `prestateCorrection`/`authorizedRegressionGuardNote`；其余 1508 个旧文件散列与 3 个 allowed grid 原散列未变，未新增任何新文件进 prestate。
4. 置 EXT-A06 ACTIVE（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-A06-build-01，2026-12-17）），current 保持 EXT-A06；`check.py --sync`/`check.py`/`--baseline` 均 0（OK 39 tasks, 104 cases, current EXT-A06；BASELINE MATCH 122）。

## 2. 实现与设计要点

1. **`editors/grid/pivot.py`（新增）**：
   - `PivotError` 稳定 code/reason/details；`normalize_pivot_spec`（name/sheet/group_by 1+ 列含 AA/values sum|count/label/valueId 校验、重复/spec/值标签校验）；`compute_pivot_data`/`make_pivot_record`（扫描行有效列非空贡献行；类型保持分组键 `(valueType, 规范值)`、公式缓存 `record_effective`、空键 `(empty)`；类型化组排序 number<date<text(casefold,原串)<boolean<error<null；标签碰撞确定性 `#1/#2`；sum 有限数值计入、空/文本/布尔/日期/错误/NaN/Inf 忽略计数、无有效数值 0；count=贡献行；grand sum 按组序累计=分组和、grand count=rowCount=分组 count 和；`sourceDigest`/`summaryDigest`；stale/refreshStatus/staleReason/refreshCount/lastRefresh）。
   - `normalize_chart_spec`（chartType bar|column|line；series=None 全部 pivot values；按 valueId 或 valueColumn+aggregate 引用、未知/歧义/不匹配/重复 seriesId/标签校验）；`make_chart_record`（categories/groupLabels/series/source/values/total/pointCount/totals/pivotSummaryDigest/sourceDigest/chartDigest）；`rebase_chart_record`（保留 chartId/name/type/seriesId/label/source 引用顺序，刷新 categories/values/totals/摘要，`lastRefresh.previousDigest/newDigest` 为真实前后 chartDigest）；`mark_pivots_stale`（pivot/chart stale 标记保留旧摘要）；`validate_pivot_record`/`validate_chart_record`。
   - 能力 profile/外部未验：`A06_PROFILE`、`A06_CAPABILITIES`（8 项：supported 4/limited_degradation 1/unsupported 1/unverified_external 2）、`A06_UNVERIFIED_EXTERNAL`（verified=false 全 features false）；`a06_profile_info`/`a06_capability_report`/`a06_unverified_external_report`。仅导入 `copy/hashlib/math` + 同目录 `.address`/`.envelope`/`.views`。
2. **`editors/grid/workbook.py`**：`Workbook.__init__` 增加 `pivots=[]`/`charts=[]`；`from_snapshot` 可选 `pivots`/`charts` 列表校验并恢复；`to_snapshot` 仅在非空时追加 `pivots`/`charts`（旧无 pivot/chart 快照保持原顶层形状）。
3. **`editors/grid/editor.py`**：
   - `_commit_workbook` 在 `mode=="apply"` 且 `new_wb.sheets != old_workbook.sheets` 时 `mark_pivots_stale(new_wb)`；undo/redo 不重新标 stale 以恢复历史快照的 fresh/stale 状态。
   - 新增 A06 API：`create_pivot`/`get_pivot`/`list_pivots`；`create_chart`/`get_chart`/`list_charts`；`append_pivot_samples`；`refresh_pivot`/`refresh_chart`；`_a06_no_change` 为幂等 noChange 返回补齐 ApplyResult 字段（commandId/transactionId/baseRev/nextRev/changedRange/inverse 安全锚点）；所有创建/追加/刷新经 `_commit_workbook` 单事务入撤销栈；错误全部在 clone/commit 前返回。
   - 重名/重 ID 幂等语义：同名同 spec `noChange=True` 同 ID，不新增事务/不改 revision；同名不同 spec `duplicate_pivot_name`/`duplicate_chart_name`；重复 `pivot_id`/`chart_id` 错误。
4. **`editors/grid/README.md`**：增加 `pivot.py` 模块行与 A06 章节（API/扫描与分组语义/聚合与总计/关联图表/stale 与显式刷新/快照撤销错误/能力与外部未验/边界限制），修正笔误。
5. **测试/证据**：`tests/ext_a06/run_tests.py` 薄入口；`tools/ext_a06/run_ext_a06_tests.py` 23 断言（B01–B05、P01–P05、C01–C03、R01–R03、S01–S03、U01–U02、A01–A02）+ 场景输出 02–09；`tools/ext_a06/README.md`/`tests/ext_a06/README.md`；ADR-19/README/WORKLOG/最终证据。

## 3. 自测失败与修正（保留记录）

1. **`rebase_chart_record` 的 lastRefresh.newDigest 初版为占位摘要**：初稿用临时字典计算，与真实新 `chartDigest` 不一致；改为先 `make_chart_record` 得到新记录，再用新 `chartDigest` 回填 `lastRefresh.previousDigest/newDigest/refreshCount`；使刷新记录的新旧摘要与 chart 真实 digest 一致。
2. **A06 noChange 响应 Schema 完备性**：初稿幂等 `create_pivot`/`create_chart`/`refresh_pivot` noChange 响应缺少 ApplyResult 必需字段；新增 `_a06_no_change` 统一补齐 commandId/transactionId/baseRev/nextRev/changedRange/inverse 安全锚点，使 noChange 也可通过 ApplyResult PACT Schema，同时不新增事务/不改 revision/撤销栈。
3. **测试脚本初稿口径/时序修正（非实现缺陷）**：
   - P03 公式单元格 `cell_type()` 返回公式有效缓存类型 `number`（原始记录 `valueType` 才是 `formulaText`）；修正断言同时核对缓存值与原始公式记录。
   - P05 幂等断言在后续创建其他 pivot 之后再比较 revision 导致误报；改为幂等调用后立即捕获 `idem_state_unchanged`。
   - R01 误加无关恒等式条件 `13 == sum([13,-2,5,7])`（应为总计 23）；移除错误断言，改由 `totals.values[0] == sum(分组值)` 核对。
   - R03 Apricot 新组只追加 1 行，初稿按 2 行计算 rowCounts/totals；修正为 `[4,1,1,1,1]`、rowCount 8、count total 8（sum 25 不变）。
   - S01/S02 追加仅 Cherry 7 时 Apple|East 仍为 10（非 13）；修正期望系列值 `[10,-2,5,7]`；S02 在 reopen 清空历史后验证空 undo/redo 错误，并修正先撤销再重做后 `stale` 标志求值时机（在每步立即捕获）；移除了对空 undo 栈后再 undo 的错误假设。
   - S03 redo 响应按既有约定应为 ApplyResult（含 redoneTransactionId），不是 UndoResult；修正测试对 redo 校验 `ApplyResult` schema（undo 用 `UndoResult`），错误信封全量校验通过。
   - U01 期望标签顺序修正为类型排序实际规则 `number < date < text < boolean < null`（TRUE 在文本之后）；并验证数字 1 与文本 "1" 碰撞标签 `1 #1`/`1 #2`。
   - B04 静态网格文件数期望值由 11 修正为现有 9 个 `.py`（含新增 `pivot.py`），待 README 更新后 B03 允许范围 3 文件全部在磁盘变更。
4. **历史守卫 runner 与 A06 交叉保护**：首次全量回归发现 `tests/ext_c04` 24/1、`tests/ext_c06` 22/1：各自 B03 的历史 prestate 将 grid3（C06 还含 `tools/ext_c04/run_ext_c04_tests.py`）列为受保护旧文件，与 A06 授权修改 grid3 冲突。按 FIX-DOCVER-01/EXT-A04/FIX-GUARD-01/EXT-C04 先例透明同步：仅在这 2 个 runner 的 B03 守卫豁免段新增 `ext_a06_scope`（= grid3，C06 加 ext_c04 runner），要求这些文件相对各自历史 prestate 实际变更、其余受保护旧文件仍 0 差异；不改任何业务/行为断言、检查 ID 或计数。原 pre-edit 散列存 `00-pre-state.json` `authorizedRegressionGuardOriginalHashes`；A06 自身 B03 检查 2 守卫均实际变更，新散列写入 09/10/01；复跑 `tests/ext_c04` 25/0、`tests/ext_c06` 23/0。
5. **README 笔误**：删除初稿中的占位句，确保 `editors/grid/README.md` 与证据说明清晰无绝对临时路径；B03 初测未过仅因 README 尚未补 A06 章节，补 README 后通过。

## 4. 验证结果（以 `10-final-check.txt` 为准）

- `tests/ext_a06`：**23 PASS / 0 FAIL** exit 0（`SUMMARY EXT-A06 pass=23 fail=0 contractVersion=1.0.0`）；全新 workdir/out-dir A/B 均 0，02 JSON 去 `ranAt` 逐字段一致，03–09 场景 JSON 逐字节一致且与证据一致、无绝对临时路径。
- 既有套件全部 exit 0：`tests/grid` 56/0（既有断言/快照未改）、`tests/ext_a04` 20/0、`tests/prism` 50/0、`tests/ext_c04` 25/0、`tests/ext_c06` 23/0、`tests/contracts` 97/0（仅 `--out-dir`）、`tests/links` 25/0（仅 `--out-dir`）、`tests/shell` 46/0、`tests/store` 27/0、`tests/document` 47/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/events` 22/0、`tests/statistics` 24/0、`tests/vector` 22/0、`tests/demo01` 35/0、`tests/demo02` 43/0、`tests/demo03` 16/0、`tests/migrate` 17/0、`tests/gap` 16/0、`tests/fileio` 31/0。
- `tests/m1/run_m1.py` 6/6（215 断言）；`tools/arch/check_deps.py` 0 违规；`check.py --sync`/无参/`--baseline` 均 0（OK 39 tasks, 104 cases, current EXT-A06；BASELINE MATCH 122）。
- 边界：EXT-A06 prestate 1508 个其余受保护旧文件 0 差异（含 16 个既有守卫 runner、`editors/grid` 其他既有文件、`adapters/grid_formats`、`tests/grid`/`tools/grid`/`tests/ext_a04`/`tools/ext_a04`、旧证据）；3 个允许既有文件全部实际变更；2 个历史守卫 runner 仅 `ext_a06_scope` 守卫豁免段透明同步且原/新散列实际不同（原散列留档 00、新散列留档 09/10/01，不改行为断言/ID/计数）；参考夹具 7 文件 0 变化；contracts 56 文件 0 差异；catalog SHA `0ece6bac…`/104 行未变；其余 38 项任务未改；git index 空、未提交/推送；无 `__pycache__`/仓库状态目录；无残留测试启动 GUI/Excel/WPS/Office/外部桌面/JVM 进程（既有 macOS WPS Finder 扩展 appex 自 Dec 16 系统管理，非测试启动）。
- 证据 15 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-ext-a06-tests.json/.txt`、`03-a06-pivot-group-totals.json`、`04-a06-chart-series-refs.json`、`05-a06-append-refresh-stale.json`、`06-a06-snapshot-undo-errors.json`、`07-a06-unicode-boundary-static.json`、`08-a06-capabilities-external.json`、`09-boundary-guard.json`、`10-final-check.txt`、`ADR-19-grid-pivot-chart.md`、`README.md`、`WORKLOG.md`。

## 5. 未验与限制

- 本卡不启动/不下载/不安装真实 Excel/WPS 或任何 GUI/外部桌面软件，不读写真实用户工作簿/数据/配置；真实 Excel/WPS 桌面透视表/PivotChart 创建/追加刷新对拍、自动重算刷新、原生 PivotTable/PivotChart/Slicer 对象、GUI/快捷键/拖拽/渲染/导出/打印/目视验收均未验/未实现（能力报告 `limited_degradation`/`unsupported`/`unverified_external` 如实登记）。
- 仅内部无头行记录单级分组 sum/count 与显式刷新；不检测表头/命名表/多区域/合并单元格/多级列/计算字段/筛选后仅可见行/自动刷新；`count` 定义每组贡献行；`sum` 忽略非数值/空/非有限值并计数；chart 仅纯 JSON 引用/类别/数值/摘要无渲染；未来若改其他既有 grid 文件或守卫 runner 须按先例记录原/新散列并透明更新。

## 6. 交接与回退

- `tasks.json`：EXT-A06 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-A06-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current 保持 EXT-A06），不置 DONE；其余 38 项任务定义/依赖/状态未改（39 任务，DONE 34、REVIEW 1、TODO 4）。`HANDOFF.md` 顶部追加 EXT-A06 条目；`STATUS.md` 已由 `check.py --sync` 重建。
- 独立复核建议：全新临时目录串行运行 README 复验命令，重点核对 `tests/ext_a06` 23/0 与 A/B 一致、`tests/grid` 56/0、`tests/ext_a04` 20/0、全量既有套件/m1/arch/check；抽查 02–10、ADR-19、README/WORKLOG，核对分组标签类型/排序/去重、sum 分组和=总计、count 分组和=有效行、chart 类别/数值/系列引用/总计一致、追加编辑→stale 保留旧值→显式刷新更新新旧摘要与引用、快照可选键/旧形状/撤销重做/错误原子、16 既有守卫零修改、2 历史守卫仅 `ext_a06_scope` 透明同步且原/新散列留档、prestate 1508 其余受保护旧文件/夹具 7/contracts 56/catalog 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/grid/pivot.py`、`tests/ext_a06/`、`tools/ext_a06/`、`docs/workstation/evidence/EXT-A06/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/grid/{README.md,editor.py,workbook.py}`，按 `authorizedRegressionGuardOriginalHashes` 还原 `tools/ext_c04/run_ext_c04_tests.py`、`tools/ext_c06/run_ext_c06_tests.py`；恢复 `tasks.json` EXT-A06 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「在 editors/grid 增量实现按组汇总透视表、关联图表系列引用、追加样本后显式刷新与快照兼容（保持 A01–A04/Q05 既有断言与 tests/grid 56/0、tests/ext_c04 20/0）」），删除 `HANDOFF.md` 顶部 EXT-A06 条目并运行 `check.py --sync`；16 既有守卫/旧证据/业务/契约/夹具未改，2 同步守卫按原散列还原，既有 `tests/grid`、`tests/ext_a04`、`tests/ext_c04`、`tests/ext_c06` 不受影响。
