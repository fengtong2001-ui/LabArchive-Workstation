# EXT-A05-build-01 施工记录（WORKLOG）

工单：EXT-A05「Excel 样式、冻结窗格与分页打印（A05 扩展）」（phase EXT，role 表格，depends MOD-A/EXT-A04/EXT-A06/GAP-01；scope「editors/grid、样式与打印视图模型（从 GAP-01 子卡 GAP-EXT-excel-A05-macos-arm64 立卡）」；accept「A05 通过：调整边框、数值格式、冻结窗格及分页；重开后样式、视图与打印区域一致」；resume「在 editors/grid 增量实现单元格边框/数值格式、冻结窗格、分页与打印区域/打印设置模型及快照兼容（保持 A01–A04/A06/Q05 与 tests/grid 56/0、tests/ext_a04 20/0、tests/ext_a06 23/0）」）
负责人：叮咚鸡 DeepSeek V4.1 Flash 1214；日期：2026-12-17；状态：REVIEW（待独立复核，非 DONE）。

## 1. 开工、读取与边界

1. 读取 `docs/workstation/tasks.json` EXT-A05 卡（开工时 TODO，owner/evidence 空，current=EXT-A05；41 任务/DONE 36/TODO 5）、GAP-01 子卡 `GAP-EXT-excel-A05-macos-arm64`（P1，weight 3，catalogId A05，capability 样式与打印，operation「调整边框、数值格式、冻结窗格及分页」，passCondition「重开后样式、视图与打印区域一致」）、`catalog.tsv` A05 行、`PLAN.md` A05 行、`contracts/` 1.0.0、`editors/grid/{README,editor,workbook,views,pivot,address,envelope,formula,hub,__init__}.py`、既有 `tests/grid` 56/0、`tests/ext_a04` 20/0、`tests/ext_a06` 23/0、`tools/grid`/`tools/ext_a04`/`tools/ext_a06` 静态与守卫、`adapters/grid_formats` 只读能力限制（样式/冻结/打印均不支持写盘）、demo/s1–s3 使用 GridSession 方式。
2. 边界决定：新增 `editors/grid/style.py`；最小修改既有 `editors/grid/{workbook.py,editor.py,README.md}`（这 3 文件被 16 个既有主守卫的 `ext_a04_scope` 覆盖）；不改 `__init__.py`/`address.py`/`envelope.py`/`formula.py`/`hub.py`/`views.py`/`pivot.py`、`adapters/grid_formats`、`workers/`、C04/C06/A06 守卫 runner 逻辑、其他既有 tests/tools、契约/夹具/旧证据/其他 40 任务；按先例仅透明同步 `tools/ext_c05/run_ext_c05_tests.py` 的 B03 守卫豁免段（`ext_a05_scope`，见 §3.4）；无第三方库/下载/安装/联网/GUI/Excel/WPS/Office/真实打印设备/外部桌面软件；不提交/推送。
3. 修改代码/守卫前捕获 `00-pre-state.json`（先建证据目录）：
   - `protectedTreeFileCount=1549`（排除任务文档 `tasks.json`/`HANDOFF.md`/`STATUS.md`、新证据 `evidence/EXT-A05`、3 个允许修改的既有 `editors/grid/{README.md,editor.py,workbook.py}`、1 个授权守卫 runner `tools/ext_c05/run_ext_c05_tests.py`；包含 16 个既有主守卫、C04/C06/A06 守卫、`adapters/grid_formats`、`editors/grid` 其他既有文件、`workers`、旧证据、契约、夹具、catalog）。
   - `allowedScopeOriginalHashes` 3 文件原散列；`authorizedRegressionGuardOriginalHashes={"tools/ext_c05/run_ext_c05_tests.py": "72fdbd5f02c31c8e365493d1cd761350d6edcf2fddaf883f4b8a8e769eb97987"}` 并附说明；`contractsFrozenCheck` 56 文件 0 差异；`referenceHashes` 7；`catalogInfo` SHA `0ece6bac364cbaa1ed3ee106a9a810125a55022dfc4ba1029d6c9259456e88fe`/104 行；`gapCard` A05；`tasksState` EXT-A05 TODO/current=EXT-A05/41/DONE 36/TODO 5；新路径 `editors/grid/style.py`/`tools/ext_a05`/`tests/ext_a05` existenceBefore=false。
   - 00 捕获后未修改；C05 旧 prestate/旧证据未改。
4. 置 EXT-A05 ACTIVE（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-A05-build-01，2026-12-17）），current 保持 EXT-A05；`check.py --sync`/`check.py`/`--baseline` 均 0（OK 41 tasks, 104 cases, current EXT-A05；BASELINE MATCH 122）。

## 2. 实现与设计要点

1. **`editors/grid/style.py`（新增）**：
   - `StyleError` 稳定 code/reason/details；边框常量/校验（`normalize_range` 严格拒绝空/格式/反序/越界/超 20k 格；`normalize_border_style`/`normalize_border_color`/`normalize_border_edges`/`edges_for_cell`/`effective_border`/`apply_border_state`），范围 `all/outline/单边/边列表`，只存显式非 none 边并剪枝。
   - 数值格式：`NUMBER_FORMATS` 11 码；`normalize_number_format`；`effective_record`/`format_value`/`format_record`；基于精确 `as_integer_ratio()` 的 half-away-from-zero 定点/千分位/百分比/科学计数（含归一化/进位/负零省略/非有限 `#NUM!`），文本/日期/布尔/错误/空规则。
   - 冻结/打印：`normalize_freeze_counts`/`freeze_payload`（`MAX_FREEZE_ROWS=10000`、`MAX_FREEZE_COLS=500`、`scrollableStartCell`）；`normalize_page_setup`（默认 20×8 portrait，1..1000×1..200）；`normalize_breaks`/`validate_breaks_in_area`；`compute_print_plan`（空/显式/自动已用区域、显式断点优先强制带 + 自动分页、行列带、阅读顺序页列表、每页范围/起止/`usedRange`/`usedCellCount`、`MAX_PRINT_PAGES=1000`、`sourceDigest`（cells+styles+设置）与 `planDigest`）。
   - 快照：`validate_styles_state`/`validate_print_view_state` 严格校验结构与值；`styles_to_snapshot`/`print_view_to_snapshot` 仅非空时输出确定排序结构；`STYLES_SCHEMA`/`PRINT_VIEW_SCHEMA` 等。
   - 能力：`A05_PROFILE`、`A05_CAPABILITIES`（8 项：supported 4/limited 1/unsupported 1/unverified_external 2）、`A05_UNVERIFIED_EXTERNAL`（verified=false 全 8 features false）、`a05_profile_info`/`a05_capability_report`/`a05_unverified_external_report`。仅导入 `copy`/`math` + 同目录 `.address`/`.envelope`。
2. **`editors/grid/workbook.py`**：`__init__` 增加 `borders`/`number_formats`/`freeze_panes`/`page_setup`/`print_areas`/`page_breaks` 稀疏字典；`from_snapshot` 可选读取校验 `styles`/`printView`（非法抛 ValueError）；`to_snapshot` 仅非空时追加可选顶层 `styles`/`printView`（无状态旧形状保持）；`remove_sheet` 清理新状态。
3. **`editors/grid/editor.py`**：新增 `_style_error`/`_a05_sheet`/`_a05_no_change`/`_a05_commit`/`_a05_effective_area`/`_area_payload`；边框 `set_border/clear_border/get_style/get_cell_style/get_range_style/style_snapshot`；数字格式 `set_number_format/clear_number_format/get_formatted_text`；冻结 `freeze_panes/set_freeze_panes/clear_freeze_panes/get_freeze_panes`；打印 `set_print_area/clear_print_area/get_print_area`、`set_page_setup(...,**extra)/reset_page_setup/get_page_setup`、`set_page_breaks/clear_page_breaks/get_page_breaks`、`compute_print_pages/print_plan`。所有修改先校验后 clone，`new_wb` 快照等于旧快照时走合法 ApplyResult `noChange`（不改 revision/撤销栈）；否则 `_commit_workbook` 单事务入撤销栈；`set_page_setup` 未知字段走 `invalid_page_setup` 错误；读取/计划只读不写状态。
4. **`editors/grid/README.md`**：标题/模块表增加 A05 与 `style.py`；新增 A05 边框/数值格式/冻结/打印/快照撤销/能力/守卫同步/限制章节；更新边界与未实现说明（A05 元数据被 xlsx 适配器忽略，不写盘）。
5. **测试/证据**：`tests/ext_a05/run_tests.py` 纯标准库薄入口；`tools/ext_a05/run_ext_a05_tests.py` 23 断言（B01–B05、S01–S02、F01–F03、Z01–Z02、P01–P04、R01–R02、U01–U02、A01–A02、E01）+ 场景 02–09；`tests/ext_a05/README.md`/`tools/ext_a05/README.md`；ADR-21/README/WORKLOG/最终证据。

## 3. 自测失败与修正（保留记录）

1. **分页计划范围/已用范围坐标顺序错误（实现缺陷，已修）**：初稿 `compute_print_plan` 调用 `bounds_to_a1(cs, rs, ce, re)` 将列/行参数顺序写反（`bounds_to_a1` 签名为 `(r0,c0,r1,c1)`），导致页 `range` 出现 `A1:E2` 等错误、`usedRange` 出现 `B3`/`T4` 等错误；测试 P02/P03 捕获后修正为 `bounds_to_a1(rs, cs, re, ce)` 与 `bounds_to_a1(min(used_rows),min(used_cols),max(used_rows),max(used_cols))`，重跑页范围/已用范围全部与手算一致。
2. **测试脚本初稿错误与修正（非实现缺陷）**：
   - 首次运行 `GridSession` 无 `to_snapshot()`（grid 使用 `snapshot()`），修正测试 helper `snapshot_copy` 后运行。
   - S01/F02/Z01/P01/P03/P04 多次捕获 revision/撤销栈快照的时机早于后续成功提交/清除操作，误把后续事务当幂等变化；改为在幂等调用后立即捕获并单独断言，或先记录 `readonly_ok`/`rid_ok` 再继续变更；F02 清理后 session 已新增 C1=0.125，旧 `legacy_snap` 包含旧值不能直接整体比较，改为断言清除后键集合与 cells 值/格式；F02 初稿重复赋值块清理。
   - F01 `EXTRAS` 样本解包按 3 元组解包 4 元组导致 `ValueError`，修正为 4 元组解包。
   - P02 单格页 `A1..:E7..` 的规范 range 经 `bounds_to_a1` 为单格 `"E7"`（非 `"E7:E7"`），修正期望。
   - P03 读只读断言在数据编辑后才比较旧快照，修正为编辑前 `readonly_ok` 捕获。
   - P04 初稿误把 `clear_page_breaks()` 当冲突错误（清除分页符应允许），且残存未定义 `e4` 变量/旧 `EXTRAS` 引用；重写为冲突错误 `e1/e2/e3/e5` + 合法部分更新/清除验证。
   - R01 原期望公式 `=A1*A1` 科学显示 `"1.93E+06"` 错（正确 `"1.52E+06"`），且重开样式查询响应含不同 `sessionId` 导致整体 dict 比较失败、分页计划响应含不同 `sessionId` 导致计划整体比较失败；改为排除 `sessionId` 比较样式核心/计划核心并同时校验 `planDigest` 相同。
   - R02 额外空栈撤销测试误在仍有原始数据编辑的撤销栈上调用，导致多撤销了原数据并打乱 redo 期望；改用全新空 session 测试空 undo/redo 错误并记录，恢复 6 步 undo/redo 快照链通过。
   - U01 误用 `hiddenRowIds` 键（`hidden_row_ids()` 返回 `rowIds`/`rows`，应为 `[3,4,5,6]` 隐藏 4 行含 Total/空行），清除筛选后可见行应为 `[1..6]`；排序撤销后 C4 值为 7 → 格式显示 `"7.00"`（非排序时的 `"2.00"`），修正断言。U01 同时验证排序标记 pivot/chart stale、撤销恢复 fresh 且样式/冻结/打印视图保留。
3. **测试临时计数口径**：最终 23 断言（B01–B05、S01–S02、F01–F03、Z01–Z02、P01–P04、R01–R02、U01–U02、A01–A02、E01），与原计划的 24 相差是因为边框/格式/冻结/打印校验合并到 S01/S02/F01–F03/Z01/P01–P04 中；README/WORKLOG/tools README 统一为 23；E01/B05 覆盖 63 条错误记录、3 种 code、26 种 reason、全部 ErrorResponse Schema 合法、64 项原子检查未变化。
4. **历史守卫 `ext_c05` 交叉保护**：修改旧 grid3 后 `tests/ext_c05` B03 会因 C05 prestate 将 grid3 作为受保护旧文件报 diff（其余 16 主守卫及 C04/C06/A06 直接通过）。按先例在**编辑该 runner 前**已将其原散列 `72fdbd5f…` 记录进 A05 00 `authorizedRegressionGuardOriginalHashes` 并从 A05 protectedTree 排除（1549）；仅在该 runner B03 增加 `ext_a05_scope` 并要求 3 文件相对 C05 prestate 实际变更、其余 C05 受保护旧文件 0 差异，不改 C05 断言 ID/计数 24；修改后 `tests/ext_c05` 24/0、`tests/ext_a05` 23/0。
5. **页面设置未知字段**：测试调用 `set_page_setup(unknown_field=1)` 初稿因方法无 `**extra` 抛 TypeError 而非 PACT 错误；为 `GridSession.set_page_setup` 增加 `**extra` 捕获未知字段返回 `validation_failed/invalid_page_setup`，同时保留快照校验未知字段 ValueError。
6. **`formattedText` 非有限值/公式错误**：值类型/非有限/公式缓存错误测试显示 `#NUM!`/`#VALUE!`/`TRUE`/`中文 0007` 规则正确，均无 NaN/Inf 写入快照或证据。

## 4. 验证结果

- `tests/ext_a05`：**23 PASS / 0 FAIL** exit 0（`SUMMARY EXT-A05 pass=23 fail=0 contractVersion=1.0.0`）；全新 workdir/out-dir A/B 均 0，02 JSON 去 `ranAt` 逐字段一致，03–09 场景 JSON A/B 逐字节一致且与证据一致、无绝对临时路径；63 条记录错误全部通过冻结 PACT `ErrorResponse` Schema（3 code/26 reason，invalid=[]）。
- 既有全量套件全部 exit 0：grid 56/0、ext_a04 20/0、ext_a06 23/0、prism 50/0、ext_c04 25/0、ext_c05 24/0、ext_c06 23/0、contracts 97/0（仅 `--out-dir`）、links 25/0（仅 `--out-dir`）、shell 46/0、store 27/0、document 47/0、slides 57/0、image 30/0、wps 44/0、references 46/0、plots 22/0、events 22/0、statistics 24/0、vector 22/0、demo01 35/0、demo02 43/0、demo03 16/0、migrate 17/0、gap 16/0、fileio 31/0。（具体以 `10-final-check.txt` 为准。）
- `tests/m1/run_m1.py` 6/6（215 断言）；`tools/arch/check_deps.py` 0 违规；`check.py --sync`/无参/`--baseline` 均 0（OK 41 tasks, 104 cases, current EXT-A05；BASELINE MATCH 122）。
- 边界：A05 prestate 1549 个其余受保护旧文件 0 差异；3 个允许 grid 文件实际变更；1 个授权守卫 ext_c05 原/新散列实际不同、仅 B03 新增 `ext_a05_scope`；参考夹具 7 文件 0 变化；contracts 56 文件 0 差异；catalog SHA `0ece6bac…`/104 行未变；其余 40 项任务未改；git index 空、未提交/推送；无 `__pycache__`/仓库残留目录；无残留测试启动 GUI/Excel/WPS/Office/打印机/外部桌面/JVM 进程（既有 macOS WPS Finder 扩展 appex 自 Dec 16 系统管理，非测试启动）。
- 证据 15 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-ext-a05-tests.json/.txt`、`03-a05-borders-numberformat.json`、`04-a05-freeze-panes.json`、`05-a05-print-area-pagination.json`、`06-a05-snapshot-reopen-undo-errors.json`、`07-a05-unicode-boundary-static.json`、`08-a05-capabilities-external.json`、`09-boundary-guard.json`、`10-final-check.txt`、`ADR-21-grid-style-print.md`、`README.md`、`WORKLOG.md`。

## 5. 未验与限制

- 本卡不启动/不下载/不安装真实 Excel/WPS/Office/Prism/SPSS 或任何 GUI/打印机/外部桌面软件，不读写真实用户工作簿/配置；真实 Excel/WPS 重开样式/冻结/打印区域/页面设置/分页符对拍、原生 xlsx 样式/冻结/打印写盘、真实打印机输出/预览/GUI/输入法/目视验收均未验/未实现；能力报告 `limited_degradation`/`unsupported`/`unverified_external` 如实登记，外部报告 `verified=false` 全 features false。
- 仅内部无头边框/11 码数值格式/冻结/打印区域/页面设置/分页符/逻辑分页计划；无字体/填充/对齐/换行/合并/主题/条件格式/富文本/图表打印/真实排版纸张边距缩放；样式按地址绑定不随排序移动；`adapters/grid_formats` 未改且 xlsx 导出会忽略 A05 元数据；未来若改其他既有 grid 文件或守卫 runner 须按先例记录原/新散列并透明更新。

## 6. 交接与回退

- `tasks.json`：EXT-A05 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-A05-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current 保持 EXT-A05），不置 DONE；其余 40 项任务定义/依赖/状态未改（41 任务，DONE 36、REVIEW 1、TODO 4）。`HANDOFF.md` 顶部追加 EXT-A05 条目；`STATUS.md` 由 `check.py --sync` 重建。
- 独立复核建议：全新临时目录串行运行 README 复验命令，重点核对 `tests/ext_a05` 23/0 与 A/B 一致、`tests/grid` 56/0、`tests/ext_a04` 20/0、`tests/ext_a06` 23/0、`tests/prism` 50/0、`tests/ext_c04` 25/0、`tests/ext_c05` 24/0、`tests/ext_c06` 23/0、全量既有套件/m1/arch/check；抽查 02–10/ADR-21/README/WORKLOG，核对边框/数值格式规则与精确舍入、公式缓存显示、冻结组合/上限、打印区域/分页符/分页计划与 sourceDigest、旧形状/重开/撤销重做/错误原子、筛选排序透视兼容、Unicode/大范围、ext_c05 守卫仅 `ext_a05_scope` 透明同步且 prestate 1549/夹具 7/contracts 56/catalog 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/grid/style.py`、`tests/ext_a05/`、`tools/ext_a05/`、`docs/workstation/evidence/EXT-A05/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/grid/{README.md,editor.py,workbook.py}`，按 `authorizedRegressionGuardOriginalHashes` 还原 `tools/ext_c05/run_ext_c05_tests.py`；恢复 `tasks.json` EXT-A05 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「在 editors/grid 增量实现单元格边框/数值格式、冻结窗格、分页与打印区域/打印设置模型及快照兼容（保持 A01–A04/A06/Q05 与 tests/grid 56/0、tests/ext_a04 20/0、tests/ext_a06 23/0）」），删除 `HANDOFF.md` 顶部 EXT-A05 条目并运行 `check.py --sync`；16 既有主守卫/旧证据/业务/契约/夹具未改，既有 `tests/grid` 56/0、`tests/ext_a04` 20/0、`tests/ext_a06` 23/0、`tests/ext_c05` 24/0 不受影响。
