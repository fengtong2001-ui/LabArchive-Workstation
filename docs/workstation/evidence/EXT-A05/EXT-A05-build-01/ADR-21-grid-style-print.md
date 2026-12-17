# ADR-21 表格样式、数值格式、冻结窗格与分页打印（EXT-A05）

- 决策编号：ADR-21
- 日期：2026-12-17
- 关联任务：EXT-A05「Excel 样式、冻结窗格与分页打印（A05 扩展）」（phase EXT，role 表格，depends MOD-A/EXT-A04/EXT-A06/GAP-01；scope「editors/grid、样式与打印视图模型（从 GAP-01 子卡 GAP-EXT-excel-A05-macos-arm64 立卡）」；accept「A05 通过：调整边框、数值格式、冻结窗格及分页；重开后样式、视图与打印区域一致」；resume「在 editors/grid 增量实现单元格边框/数值格式、冻结窗格、分页与打印区域/打印设置模型及快照兼容（保持 A01–A04/A06/Q05 与 tests/grid 56/0、tests/ext_a04 20/0、tests/ext_a06 23/0）」）。
- 状态：已实现并交付复核（REVIEW，待独立复核）；不修改外围模块/契约/夹具/旧证据。
- 依据：GAP-01 子卡 `GAP-EXT-excel-A05-macos-arm64`；`docs/workstation/catalog.tsv` A05 行；`docs/workstation/PLAN.md` A05 行；`editors/grid/{editor,workbook,views,pivot,address,envelope,formula,hub,__init__}.py` 与 README；`adapters/grid_formats` 只读了解 xlsx 限制；`docs/workstation/evidence/EXT-A05/EXT-A05-build-01/00-pre-state.json`。

## 1. 背景与范围

现有 `editors/grid` 覆盖 A01 选区/编辑/公式/撤销、A02 公式、A03 跨文件引用、A04 筛选/排序/整行身份、A06 透视/关联图表；没有单元格边框、数值格式显示、冻结窗格、打印区域/页面设置/分页符/分页计划。`adapters/grid_formats` 的 xlsx 子集明确不支持样式/冻结/打印元数据写盘；本卡**不修改**该适配器，不实现真实 xlsx 样式/冻结/打印写盘、真实打印/GUI/Excel/WPS 桌面验收，也不实现字体/填充/对齐/换行/合并/条件格式/图表打印/富文本等。

本卡新增 `editors/grid/style.py`；最小修改既有 `editors/grid/{workbook.py,editor.py,README.md}`（这 3 个文件已被 16 个主守卫的 `ext_a04_scope` 覆盖）；新增 `tests/ext_a05/`、`tools/ext_a05/`、15 项证据。未修改 `editors/grid/{__init__,address,envelope,formula,hub,views,pivot}.py`、`adapters/grid_formats`、`workers/`、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据/旧 prestate、其他 40 项任务；无第三方依赖/下载/安装/联网/GUI/Excel/WPS/Office/打印设备/外部桌面软件；未读写真实用户工作簿/配置；未提交/推送。

### 守卫透明同步

- 16 个既有主守卫 runner（demo01…wps）及 C04/C06/A06 守卫 runner 未改且相对各自历史 prestate 0 差异（`ext_a04_scope` 覆盖并验证 grid3 实际变更；A06 守卫 pin 既有 `ext_c04_scope` 只校验 prism 3 文件并允许 grid3 继续变更）。
- `tools/ext_c05/run_ext_c05_tests.py` 的 C05 历史 B03 prestate 捕获于 A06 之后，把旧 `editors/grid/{README.md,editor.py,workbook.py}` 列为受保护旧文件；A05 修改这 3 文件会触发其 diff。按先例仅在该 runner 的 B03 守卫豁免段新增 `ext_a05_scope = {"editors/grid/README.md","editors/grid/editor.py","editors/grid/workbook.py"}`，将其从 `protected_diffs` 排除并单独累计 `ext_a05_changed`，断言 `sorted(ext_a05_changed)==sorted(ext_a05_scope)`；其余 C05 prestate 受保护文件仍要求 0 差异，C05 断言 ID/个数 24 与所有行为断言不变；`editors/grid/style.py` 为本轮新文件，未进入 C05 prestate，无需豁免。
- 修改该 runner 前捕获 A05 `00-pre-state.json`：`authorizedRegressionGuardOriginalHashes={"tools/ext_c05/run_ext_c05_tests.py": "72fdbd5f02c31c8e365493d1cd761350d6edcf2fddaf883f4b8a8e769eb97987"}`，该 runner 从 C05 protectedTree 排除（避免自矛盾）；`protectedTreeFileCount=1549`（排除任务文档、`evidence/EXT-A05`、3 个允许 grid 文件、1 个授权守卫 runner；包含其余 16 个既有主守卫、C04/C06/A06 守卫、`adapters/grid_formats`、`editors/grid` 其他既有文件、`tools/ext_a04`/`tools/ext_a06`、旧证据、契约、夹具、catalog）。`00-pre-state.json` 捕获后未修改；新文件 `style.py`、`tests/ext_a05`、`tools/ext_a05` 不进 prestate；C05 旧 prestate/旧证据未修改；同步后的 ext_c05 runner 新散列与 3 个 grid 文件新旧散列记入 `09-boundary-guard.json`/`10-final-check.txt`/`01-env-and-files.txt`。

## 2. 决策

### 2.1 数据模型/模块划分

- `style.py` 为纯标准库（仅 `copy`、`math` 与同目录 `address`/`envelope`）+ 纯数据模型，不导入文件系统/网络/GUI/适配器/worker；`workbook.py` 持有可选 A05 状态并负责快照验证/序列化；`editor.py` 的 `GridSession` 暴露事务性 API，所有变更复用既有 `_commit_workbook`（revision 递增、逆补丁/inverse、事件、撤销/重做栈、公式重算）。`__init__.py` 保持不改，能力/纯辅助从 `editors.grid.style` 导入。
- 新状态按工作簿/表维度稀疏存储：
  - `Workbook.borders`: `{sheet: {addr: {edge: {"style": str, "color": "#RRGGBB"}}}}`（只存显式非 none 边；全清后空表/空格剪枝）；
  - `Workbook.number_formats`: `{sheet: {addr: code}}`（只存非 `General` 显式格式）；
  - `Workbook.freeze_panes`: `{sheet: {"rowCount": int, "colCount": int}}`（仅非 (0,0)）；
  - `Workbook.page_setup`: `{sheet: {"rowsPerPage": int, "colsPerPage": int, "orientation": str}}`（仅非默认）；
  - `Workbook.print_areas`: `{sheet: "A1:D20"}`；`Workbook.page_breaks`: `{sheet: {"rowBreaks": [int...], "colBreaks": [int...]}}`（仅非空）。
- 所有 A05 修改在 clone 后的 `Workbook` 上完成并预检；**失败在任何 clone/commit 前或比较前返回 PACT `ErrorResponse`**，不改变 revision/撤销栈/快照/数据。幂等操作（重复设同一边框/格式/冻结/打印设置等）返回 `noChange=True` 但补全合法 PACT `ApplyResult` 字段（`commandId/transactionId/baseRev/nextRev/changedRange/inverse` 安全锚点），不新增事务/不改 revision/撤销栈。成功变更返回 `ApplyResult`（`undo` 返回 `UndoResult`、`redo` 返回 `ApplyResult`）均通过冻结 PACT 1.0.0 Schema；`changedRange` 对纯样式/视图事务使用安全锚点（A1）而实际完整快照由撤销栈条目恢复。

### 2.2 边框模型与范围语义

- 支持边 `EDGES = ("top","bottom","left","right")` 独立；样式 `none/thin/medium/thick/dashed/dotted/double`；颜色 `None` 或 `#RRGGBB`（大小写不敏感输入、规范化为大写；非 none 且省略默认 `#000000`；非法字符串/短 hex/非 hex 返回 `validation_failed/invalid_border_color`）。`none` 表示清除边（存储中删除该边，查询有效边框返回 `{"style":"none","color":null}`）。
- 范围：单格 `A1` 或矩形 `A1:B2`（规范化为无 `$`、无多余空白；支持多字母列如 `AA1:AB4`）；严格拒绝空/格式错 `invalid_range`、反序（`start row/col > end`）`reversed_range`、超出工作表边界（XFD/1048576）`range_out_of_bounds`、超过 `MAX_RANGE_CELLS=20000` 格 `range_too_large`。`edges` 支持 `None/"all"`（区域内每格四边）、`"outline"`（仅区域外沿：首行 top/末行 bottom/首列 left/末列 right，单格四边）、单边字符串、或去重边列表（`invalid_border_edges`/`duplicate_border_edge`）。`set_border(cell_range, style="thin", color=None, edges=None, sheet=None, command_id=None)` 逐格独立设置所列边（相邻格共享边不镜像，各自保留）；`clear_border(cell_range, edges=None, ...)` 等价 `style="none"`，清除后该格无边则删格条目、表无边则删表条目。
- 查询：`get_style(cell)`/`get_cell_style(cell)` 返回规范化地址、有效四边（缺省 none/null）、`hasExplicitBorder`、`numberFormat`/`hasExplicitNumberFormat`、当前有效 `value/valueType`、`formattedText`；`get_range_style(range)` 按行优先返回范围内每格有效样式与显示；`style_snapshot(sheet=None)` 返回 `schema="grid.style-snapshot.v1"`、显式格有效边框映射、显式数值格式映射、`formattedCells` 列表。所有查询只读、不改快照/版本/撤销栈；未知 sheet 返回 `not_found/sheet_not_found`，非法单格 `invalid_cell`。
- 地址绑定：边框/数值格式按物理单元格地址存储，**不随 A04 排序/复制/填充移动**（与数据/公式/行身份分层）；单元格清空/数据编辑不清除其边框或格式；筛选仅视图隐藏，不改变样式；透视图表/公式缓存不读取样式。该定义在 README 显式声明并由 U01 测试。

### 2.3 数值格式有限子集与确定性显示

- 支持且仅支持 11 个格式码（大小写敏感，非法返回 `validation_failed/invalid_number_format`）：`General`、`0`、`0.0`、`0.00`、`#,##0`、`#,##0.0`、`#,##0.00`、`0%`、`0.0%`、`0.00%`、`0.00E+00`。`set_number_format(cell_range, format_code, ...)` 对范围内每格设置（空单元格也可设）；`format_code="General"` 或 `clear_number_format(range)` 删除显式格式（空映射/表剪枝）；格式不改原始值/类型/公式。
- `format_value(value, value_type, code)`/`format_record(rec, code)` 规则：
  - **数值类型**（含公式 `cachedType=="number"`）：使用存储值的精确二进制浮点有理数（`float.as_integer_ratio()`，整数 `(abs(v),1)`）做 **round half away from zero（四舍五入半远离零）**；定点小数 `d` 位计算 `q = round_half_away(|x| * multiplier * 10^d)`，负号仅在舍入后 `q != 0` 时添加（`-0.001` 按 `0.00` → `"0.00"`），小数补零；`#,##0` 族整数部分用逗号千分位；百分号格式精确乘 `100` 后按对应小数位格式化并追加 `%`（如 `0.0%` 将 `0.125` → `"12.5%"`、`0.1234` → `"12.3%"`、`-0.5` → `"-50%"`）；`0.00E+00` 用精确整数比较归一化指数 `exp`（`10^exp <= |x| < 10^(exp+1)`），尾数精确舍入到 2 位，进位 `9.999→10.00` 归一为 `1.00E+01`，指数带 `+/-` 且至少两位（`1.23E+03`、`1.23E-04`、`0.00E+00`）；非有限数值（NaN/±Inf）显示 `"#NUM!"`，不抛错/不泄漏非 JSON 值。`General`：整数 `str(int)`，有限浮点 `format(v, ".15g")`（`0.0/-0.0` 归一为 `"0"`；`1.0`→`"1"`）。
  - **非数值类型**：文本/日期保持原字符串（`0007` 不转数字、不丢前导零）；布尔 `TRUE`/`FALSE`；公式 `cachedType=="error"` 保持错误字符串（如 `#VALUE!`）；`null`/空单元格显示 `""`；公式缓存文本/布尔/错误按对应规则，不套数字格式。公式缓存随 `_commit_workbook` 重算实时变化，`formattedText` 查询即时计算、不写入快照缓存（无失效问题）。数值/格式范围与公式重算/撤销测试覆盖。

### 2.4 冻结窗格

- `freeze_panes(row_count=0, col_count=0, sheet=None, command_id=None)`（别名 `set_freeze_panes`）、`clear_freeze_panes`、`get_freeze_panes`。`row_count/col_count` 必须非 bool 非负整数；明确上限 `MAX_FREEZE_ROWS=10000`、`MAX_FREEZE_COLS=500`：负/非整数 `invalid_freeze_row_count`/`invalid_freeze_col_count`，超上限 `freeze_rows_out_of_range`/`freeze_cols_out_of_range`。`(0,0)` 清除冻结并剪枝 `printView.freezePanes`。
- 查询/返回记录：`freezeRowCount`、`freezeColCount`、`frozenRows`（`[1..r]`）、`frozenCols`（`["A"...]`）、`frozen`（是否有冻结）、`scrollableStartCell = format_ref(colCount+1, rowCount+1)`（如 (1,2)→`"C2"`，(0,2)→`"C1"`，(2,0)→`"A3"`，(0,0)→`"A1"`）、`scrollableStartRow/Column`。冻结只改视图状态（不修改 `sheets`/值/公式/行身份/筛选排序/透视图表，不标 stale），经事务入撤销栈。

### 2.5 打印区域、页面设置、分页符与分页计划

- **打印区域**：`set_print_area(cell_range, ...)` 仅接受规范矩形（同一 `normalize_range` 规则/上限 20000 格；拒绝格式错/反序/越界/过大）；`clear_print_area` 清除；`get_print_area` 返回 `printArea`（显式或 null）、`effectivePrintArea`、`printAreaSource`（`explicit`/`auto_used_range`/`empty`）与 `bounds`。有效打印区域：有显式区域 → 它本身；否则以已用单元格（任一存储记录，含公式缓存 null）最大行列生成 `A1:<maxCol><maxRow>`（`auto_used_range`）；无任何单元格 → 空（`empty`）。无显式区域时按已用范围自动变化（数据编辑/清除后重新计算）。
- **页面设置**：`set_page_setup(rows_per_page=None, cols_per_page=None, orientation=None, sheet=None, command_id=None, **extra)`（部分更新，未给字段保留现值；未知额外关键字/字段返回 `validation_failed/invalid_page_setup`）、`reset_page_setup`、`get_page_setup`。默认 `DEFAULT_PAGE_SETUP={"rowsPerPage":20,"colsPerPage":8,"orientation":"portrait"}`；`rowsPerPage` 非 bool 整数 1..1000（否则 `invalid_rows_per_page`）、`colsPerPage` 1..200（`invalid_cols_per_page`）、`orientation` 仅 `portrait/landscape`（`invalid_orientation`）。设回默认值时删除该表覆盖；`isDefault` 返回布尔。
- **显式分页符**：`set_page_breaks(row_breaks=None, col_breaks=None, ...)`（某参数为 None 保留该轴既有值，给出列表则替换该轴，`[]` 清除；两参数均 None 时校验既有状态并返回 noChange/成功）、`clear_page_breaks`、`get_page_breaks`。`row_breaks`/`col_breaks` 必须为列表/tuple（否则 `invalid_page_breaks`），位置为正整数非 bool 且在 `1..MAX_ROW/MAX_COLUMN`（否则 `invalid_page_break`），同轴重复 `duplicate_page_break`，内部自动排序去重后存储；**语义：位置 `R`/`C` 表示从该行/列开始新页**，故必须严格位于有效打印区域内 `start < R <= end` / `start < C <= end`，否则 `page_break_out_of_range`。无有效打印区域时非空 breaks 也返回 `page_break_out_of_range`。`set_print_area` 更改显式区域时校验既有 breaks 仍在新区域内（否则错误且旧区域不变）；`clear_print_area` 后按自动区域/空区域校验既有 breaks，越界则错误且保留原显式区域（不能留下非法组合）。`clear_page_breaks` 永远允许并清空。
- **分页计划** `compute_print_pages(sheet=None)`（别名 `print_plan`）只读，返回 `ok` + `schema="grid.print-plan.v1"`、`sheet`、`printArea`（显式或 null）、`printAreaSource`、`effectivePrintArea`、`pageSetup`（有效完整 setup）、`pageBreaks`（归一 breaks）、`rowBands`/`colBands`、`pageCount`、`pages`、`empty`、`sourceDigest`、`planDigest`：
  - **分页符优先**：先以显式断点把有效区域切为强制带（断点行/列为下一带起点，切点前为 `start..break-1`，带不重复），再在每个强制带内按 `rowsPerPage`/`colsPerPage` 自动切页（每带末尾余数行/列单独成带）；显式断点与自动边界重合时不产生空带。
  - 页面阅读顺序：行带外层（从上到下）、列带内层（每行带内从左到右）编号 `pageIndex=1..`；每页记录 `rowBandIndex`/`colBandIndex`、`range`（规范页矩形，单格可用如 `E7`）、`startRow/endRow/startColumn/endColumn/startCell/endCell`、`rowCount/colCount`、`orientation`、`usedRange`（落入该页的存储单元格包围盒，无则 null；用于表示页内已用范围）、`usedCellCount`。无显式区域且无已用单元格 → `empty=true,pageCount=0,pages=[]`；显式区域即使无单元格也生成页面（`usedRange=null`）；小于一页 1 页；非整除边界产生余数页。页面总数 > `MAX_PRINT_PAGES=1000` 返回 `validation_failed/print_page_limit_exceeded` 且无状态变更；恰好 1000 页允许。
  - `sourceDigest` 对当前有效区域/来源/pageSetup/breaks/sheet 全部单元格记录/该表样式映射做 canonical JSON SHA-256（因此值、公式缓存、边框、数值格式或打印状态变化都会改变摘要），`planDigest` 对完整计划（含 sourceDigest/页列表）再 SHA-256；相同状态重复计算逐字段/digest 相同，重开快照后计划相同（忽略 sessionId/协议字段）。真实打印设备/GUI 不调用。

### 2.6 快照、重开、旧形状兼容与撤销

- `Workbook.to_snapshot()` 仅在存在 A05 状态时追加可选顶层键：
  - `"styles"` = `{"schema":"grid.styles.v1","borders":{sheet:{addr:{edge:{"style","color"}}}},"numberFormats":{sheet:{addr:code}}}`（各表/格按行列排序，仅非空表）；
  - `"printView"` = `{"schema":"grid.print-view.v1","freezePanes":{sheet:{"rowCount","colCount"}},"pageSetup":{sheet:{"rowsPerPage","colsPerPage","orientation"}},"printArea":{sheet:"A1:D20"},"pageBreaks":{sheet:{"rowBreaks":[...],"colBreaks":[...]}}}`（各表仅非空/非默认项）。
  - 无任何 A05 状态时两键均**不出现**；无 A04/A06 扩展的旧 `grid.workbook.v1` 快照顶层精确 `schema/displayName/sheets`；A04 `rowIdentities/viewState` 与 A06 `pivots/charts` 可选键逻辑不变，四个扩展可共存。清空全部 A05 状态后两键自动消失，恢复旧形状。
- `Workbook.from_snapshot()` 严格校验 `styles`/`printView`（结构、schema、表存在、规范地址、有效样式/颜色/格式码、冻结/页面设置/区域/断点数值上限、未知字段拒绝；非法抛 `ValueError`，经 `GridSession(..., snapshot=...)` 打开时正常拒绝）；合法快照重开逐项保留边框、数值格式、格式化文本、冻结、打印区域、页面设置、分页符、分页计划与样式快照。
- 所有 A05 变更通过 `_commit_workbook` 事务入既有撤销栈；`undo()` 返回 `UndoResult`、`redo()` 返回 `ApplyResult`，逐步精确恢复 `styles`/`printView` 快照（包括 key 出现/消失/键值），幂等 noChange 不入栈。失败操作不改变快照/revision/undo/redo 栈/事件；样式/冻结/打印修改不改 `sheets`，不触发 A06 pivot/chart stale；数据编辑/排序等既有事务仍按既有规则（重算公式、标 pivot stale）工作，排序不移动按地址绑定的样式，数据编辑不清除格式。A05 不改变既有 C04/A04/A06 快照/返回形状与 STORE draft 文本机制（含额外可选键时可随既有 `persist_draft` 保存）。

### 2.7 能力差异与外部未验报告

- `a05_profile_info()`：`profileId="excel-style-print-a05-headless"`、`task="EXT-A05"`、`catalogId="A05"`、`gapCardId="GAP-EXT-excel-A05-macos-arm64"`、`referenceKind="internal-headless-profile"`、`notRealDesktopAcceptance=True`。
- `a05_capability_report()` 8 项：supported 4（边框/范围/独立边/清除查询；有限数值格式子集/确定性显示；冻结窗格+打印区域/页面设置/分页符/分页计划；快照重开/撤销原子错误）；limited_degradation 1（有限格式子集/无字体填充对齐换行合并主题条件格式/无真实排版纸张边距缩放/地址绑定样式）；unsupported 1（原生 Excel/WPS xlsx 样式/冻结/打印写盘、条件格式/图表打印/真实打印预览/GUI）；unverified_external 2（真实 Excel/WPS 重开样式/视图/打印区域对拍；真实 GUI/输入法/系统打印/目视验收）。summary=`{"supported":4,"limited_degradation":1,"unsupported":1,"unverified_external":2}`，附 disclaimer/unsupportedCodes。
- `a05_unverified_external_report()`：`verified=False`，全部 features（`excelWpsStyleReopenParity`、`excelWpsFreezePaneParity`、`excelWpsPrintAreaPageSetupParity`、`nativeXlsxStyleWriteBack`、`nativeXlsxFreezePrintWriteBack`、`realPrinterOutputParity`、`guiPrintPreviewInteraction`、`inputMethodVisualExportParity`）均 false；声明未下载/安装/启动 Excel/WPS/GUI/打印机或读写真实工作簿/配置。
- `adapters/grid_formats` 保持未改：xlsx 导出仍会忽略 A05 元数据（样式/冻结/打印等只在 `grid.workbook.v1` 快照/本会话内有效），该未验/限制已在 README/能力报告明确，不冒充真实样式写盘。

## 3. 影响、限制与回退

- 修改/新增：新增 `editors/grid/style.py`、`tests/ext_a05/`、`tools/ext_a05/`、`docs/workstation/evidence/EXT-A05/`；最小修改 `editors/grid/{workbook.py,editor.py,README.md}`；透明同步 `tools/ext_c05/run_ext_c05_tests.py` B03 守卫豁免段 `ext_a05_scope`；交接 `tasks.json` EXT-A05 字段、`HANDOFF.md` 顶部条目、`STATUS.md`。
- 未修改：`editors/grid/{__init__,address,envelope,formula,hub,views,pivot}.py`、`adapters/grid_formats`、16 个既有主守卫 runner、C04/C06/A06 守卫 runner 的其他逻辑、既有 `tests/grid`/`tests/ext_a04`/`tests/ext_a06`/`tests/prism`/`tests/ext_c04`/`tests/ext_c05`/`tests/ext_c06` 行为断言与计数（仅 C05 守卫 B03 豁免段透明新增 `ext_a05_scope`，ID/计数 24 不变）、其他既有 tests/tools 行为断言、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据/旧 prestate、其他 40 项任务定义/依赖/状态；无新依赖/下载/安装/联网/GUI/Excel/WPS/Office/打印设备/外部桌面软件；未提交/推送。
- 限制：A05 是内部无头模型/会话/快照能力，不是真实排版/打印引擎：无字体/填充/对齐/换行/合并/主题/条件格式/富文本/图形图表打印；数值格式仅 11 个有限码，没有货币/会计/日期/自定义颜色/区域格式码；打印计划为逻辑行/列分页（无纸张边距/页眉页脚/缩放/打印标题/真实打印机度量）；样式/边框按地址绑定不随排序移动；xlsx 适配器不写样式/冻结/打印。真实 Excel/WPS 重开与样式/冻结/打印区域对拍、GUI/输入法/系统打印/目视验收未实现/未验。
- 回退：删除 `editors/grid/style.py`、`tests/ext_a05/`、`tools/ext_a05/`、`docs/workstation/evidence/EXT-A05/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/grid/{README.md,editor.py,workbook.py}`；按 `authorizedRegressionGuardOriginalHashes` 还原 `tools/ext_c05/run_ext_c05_tests.py`（等价逆操作移除 B03 的 `ext_a05_scope`/`ext_a05_changed`/新详情字段）；恢复 `tasks.json` EXT-A05 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「在 editors/grid 增量实现单元格边框/数值格式、冻结窗格、分页与打印区域/打印设置模型及快照兼容（保持 A01–A04/A06/Q05 与 tests/grid 56/0、tests/ext_a04 20/0、tests/ext_a06 23/0）」），删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；16 既有主守卫/旧证据/业务/契约/夹具未改，既有 `tests/grid` 56/0、`tests/ext_a04` 20/0、`tests/ext_a06` 23/0、`tests/ext_c05` 24/0 不受影响。
