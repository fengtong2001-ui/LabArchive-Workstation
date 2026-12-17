# ADR-15 Excel A04 筛选与多列排序扩展（EXT-A04）

- 决策编号：ADR-15
- 日期：2026-12-17
- 关联任务：EXT-A04「Excel 筛选与多列排序（A04 扩展）」（工单 EXT-A04-build-01；phase EXT，role 表格，depends MOD-A/GAP-01；来自 GAP-01 子卡 `GAP-EXT-excel-A04-macos-arm64`；scope「editors/grid、表格适配器」；accept「A04 通过：隐藏部分行后按多列排序，整行记录的身份与公式跟随，筛选可清除」；resume「实现隐藏部分行后的多列稳定排序与筛选清除，保持整行身份/公式引用/既有 A01–A03 与 Q05 回归」）
- 状态：已实现并交付复核（REVIEW，待独立复核）；A04 仅内部无头范围，真实 Excel/WPS 桌面行为未验。
- 依据：`docs/workstation/catalog.tsv` A04 行（能力「筛选排序」，操作「隐藏部分行后按多列排序」，通过条件「整行记录的身份与公式跟随，筛选可清除」）；`docs/workstation/PLAN.md` 第 04/06–12/15 节 A、第 26–30 节；PACT-01 `contracts/` 1.0.0（冻结未改）；ARCH-01；既有 `editors/grid`、`adapters/grid_formats`、`tests/grid`（56 断言）、`tools/grid` 与 MOD-A 证据；`demo/s1`/`demo/s2`/`demo/s3` 对 `GridSession` 的公开调用方式。

## 1. 背景与约束

1. GAP-01 将 A04 登记为 `not_implemented` 缺口并生成 macOS arm64 独立子卡；主人指示从扩展子卡继续，选择高频 P1 缺口 A04。要求在不解散既有 A01–A03/Q05 语义与断言的前提下，为无头表格编辑器增量提供筛选隐藏/清除与隐藏部分行后的多列稳定排序，整行记录（含文本 `0007`、日期、布尔、公式文本/缓存、行身份）跟随，公式跟随/重算/外部引用语义明确，并提供可追溯的排序前后行身份映射。
2. 边界：只增量修改 `editors/grid/`（新增 `views.py`，扩展 `workbook.py`/`editor.py`/`README.md`）；`adapters/grid_formats` 无需改动且经排序快照兼容验证；不修改 `tests/grid`/`tools/grid` 既有断言、`contracts/`、`core/`、`shell/`、`hosts/`、其他 `editors/`/`adapters/`/`workers/`、`demo/`、`catalog.tsv`、旧证据、正式应用/夹具；`tasks.json` 仅更新 EXT-A04 自身交接字段与 `HANDOFF.md`/`STATUS.md`；纯 Python 3.9 标准库、无第三方/下载/安装/网络/GUI/外部桌面软件、不新建存储层、不读写真实工作簿/配置、不提交/推送。

## 2. 决定

### 2.1 筛选模型（`apply_filter`/`clear_filter`/查询）

- **API**：
  - `GridSession.apply_filter(column, operator, value=None, sheet=None, command_id=None)`
  - `GridSession.clear_filter(sheet=None, command_id=None)`、`get_filter(sheet=None)`
  - `visible_row_ids(sheet=None)`、`hidden_row_ids(sheet=None)`、`row_identity_map(sheet=None)`、`row_records(sheet=None, visible_only=False)`。
- **列/操作符/值校验**（`views.py`）：`column` 接受列字母（`A`–`XFD`，大小写/空白归一）或单元格引用解析到列（如 `B2`→`B`），非法列返回 `validation_failed/invalid_filter_column`。支持操作符 `eq/ne/lt/le/gt/ge/contains/in/not_in/is_empty/not_empty`，未知操作符返回 `invalid_filter_operator`；严格校验值类型（数值比较需有限数值且非布尔；`contains` 需字符串；`in/not_in` 需非空标量列表；`is_empty/not_empty` 不接受值；`eq/ne` 需有限标量；NaN/Inf/嵌套结构拒绝）返回 `invalid_filter_value`。
- **类型语义**：按有效单元格值（公式取 `cachedValue/cachedType`，空单元格 `null`）求值。`0007` 文本不转数字，`eq 7` 不匹配文本 `0007`、`eq "0007"` 匹配；数值比较仅对数值单元格生效（非数值为假）；`contains` 对文本/日期字符串做精确子串包含；`in/not_in` 按类型等价匹配；布尔仅与布尔等价；空单元格固定语义：`eq/lt/le/gt/ge/contains/in` 为假，`ne/not_in/is_empty` 为真，`not_empty` 为假。
- **隐藏语义**：`apply_filter` 遍历当前所有物理行（含已有空行记录），对条件不满足的行记录其 `rowId` 到 `viewState.filter.hiddenRowIds`；不删除任何底层行/值/公式/行身份，隐藏行仍可经 `row_records`/`cell_record` 访问。返回 `hiddenRows/visibleRows`（物理行号）与 `hiddenRowIds/visibleRowIds`（稳定身份）、`filter` 规范、`cleared=False`。
- **清除策略（明确）**：`clear_filter()` 清除筛选状态（`viewState.filter=None`），令全部行可见；**已排序的可见行保留其当前物理槽位，此前隐藏行留在原物理槽位（筛选期间隐藏行从不移动），因此全部行按当前物理顺序可见，不回退排序结果**；`sort`/`lastSort` 状态保留，之后可继续排序全部行。`clear_filter` 返回 `cleared=True`（重复清除返回 `noChange=True/cleared=False`）；不丢行、不重复、不丢公式，行身份映射保持。
- **事务**：筛选/清除经既有 `_commit_workbook` 事务：revision 递增；`ApplyResult`/`UndoResult` PACT 1.0.0 Schema 合法；撤销/重做恢复完整前后快照（包括 `rowIdentities`/`viewState`/filter/sort/lastSort）。对仅视图状态变化（无单元格变化）的事务，`inverse` 使用当前锚点单元格的安全占位补丁（`set` 同值或 `unset`）以满足 ApplyResult/UndoResult 的 `minItems:1`；实际撤销还原由会话撤销栈中的完整快照承担，并在 README/ADR 说明。

### 2.2 多列稳定排序（`sort_rows`）

- **API**：`sort_rows(sort_keys, sheet=None, command_id=None)`；`sort_keys` 必须是非空列表，每项 `{"column": "C", "direction": "asc"|"desc"}`（`direction` 缺省 `asc`）；支持任意 ≥1 列（测试覆盖 2 列/多趟）。空列表返回 `validation_failed/empty_sort_keys`；非列表/非对象/缺列返回 `invalid_sort_keys`/`invalid_sort_column`；方向非法返回 `invalid_sort_direction`。
- **只对可见行排序**：筛选隐藏部分行后，排序作用于当前可见行，可见行占据原可见行槽位（按物理行号升序），隐藏行槽位与内容逐字段不变；返回 `beforeRowIds`/`afterRowIds`（全部物理行身份顺序）、`rowMapping`（全部行 `{rowId, fromRow, toRow, visible}` 按 `fromRow`）、`visibleRowMapping`（仅可见行）、`visibleRowIds`/`hiddenRowIds`、`sortKeys`、`stableTieBreak` 与 `formulaSemantics`。
- **稳定/确定性**：从最次要关键字到最主要关键字多趟稳定排序（每趟基于上一趟顺序），相等键保留排序前物理行顺序作为确定性 tie-break；空值在 `asc`/`desc` 均排最后；非空类型顺序 `number < date < text < boolean < error`（`desc` 反转非空顺序）；文本先 `casefold()` 再以原串确定性比较（`Banana` 排在 `banana` 前）；日期按 ISO 字符串；错误值按字符串；相同 keys 重复排序不丢行/不重复（映射为 fromRow==toRow）。
- **整行记录与稳定行身份**：首次扩展操作调用 `Workbook.ensure_row_identities`，为每表已用行 1..maxRow 生成稳定 `row-0001…`（显式 `rowIdentities` 中保存 `counter` 与 `rows` 映射；后续新增行续号；旧无扩展快照按行号推导 `row-NNNN` 而不改旧快照顶层形状）。排序把整行所有列（文本 `0007`、日期、数值、布尔、公式文本与缓存、空列）作为同一记录移动到目标槽位，`rowIdentities.rows[toRow] = 原 rowId`；不拆行、不丢行、不重复；隐藏行不改。

### 2.3 公式/重算/外部引用语义

- **移动行公式平移**：被移动行内公式的文本用既有 `translate_formula(formula, toRow-fromRow, 0)` 平移相对行引用；`$` 锁定/绝对引用文本不变；同记录相对引用（如 `=C2*$B$1`、`=C2+C3`）随移动平移，绝对行引用（如 `=$C$2+$B$1`）保持文本不变。
- **重算与物理语义**：排序提交前 `Workbook.recalculate` 重算全工作簿公式缓存；隐藏/未移动公式文本不变但其缓存按新物理位置内容重算（如隐藏行 `=C2+C4` 随物理 C2/C4 变化更新）；未移动公式对物理地址的引用遵循普通表格语义；若平移产生越界引用（如 `A1→A0`），`translate_formula` 抛出 `invalid_ref`，排序返回 PACT `ErrorResponse`（Schema 合法）且排序前快照/revision/undo 栈完全不变（失败原子回滚）。
- **外部引用**：`[alias]Sheet!...` 的外部引用按同样规则（相对行引用平移、`$` 锁定列/行范围文本不变）；排序提交经 `_commit_workbook` 调用 `GridLinkHub.after_local_change` 协调目标节点链接（移除旧目标地址节点链接、按新公式注册/重连），缓存与本表公式一致；源工作簿修改经既有 hub 自动同步目标缓存一次（`external_update_count` 计数），再次 `refresh_external_refs` 返回 `up_to_date` 不重复更新。测试覆盖绝对外部范围 `=SUM([ext-src.xlsx]Sheet1!$B$1:$B$6)` 移动后文本不变/缓存 210，以及相对外部引用 `=[ext-src.xlsx]Sheet1!B3` 随行平移为 `B2` 并重连、源 B2 改 99 后相对目标 99/绝对范围 289 同步一次。

### 2.4 快照、撤销、兼容与错误

- **快照格式向后兼容**：`grid.workbook.v1` 仅在发生扩展操作后追加可选顶层 `rowIdentities` 与 `viewState`（每表 `filter`/`sort`/`lastSort`）；旧快照无需这些键，`Workbook.from_snapshot` 可读且 `to_snapshot` 在未扩展前输出逐字段等于旧格式（旧测试/哈希不变）。筛选+排序后 `snapshot()`、`GridSession(..., snapshot=snap)`、`persist_draft`/`resume_from_store` 保留 `rowIdentities/viewState/filter/lastSort/查询结果`且重开 exact 相等；`snapshot_json()` 确定性；`xlsx` 适配器对追加键忽略并导出物理排序后的整行值/公式缓存/日期/布尔，重开一致。
- **撤销/重做**：filter→sort→clear 每个操作进入既有撤销栈，逐次 undo 精确恢复前一个快照（clear 后 undo 恢复已排序且带筛选状态；再 undo 恢复 filter 状态；再 undo 恢复初始旧格式快照），逐次 redo 重放；`UndoResult`/`ApplyResult` Schema 合法。排序后编辑可见行会重算公式并保留 filter/lastSort，undo 编辑恢复值且视图状态保留。
- **错误**：新增校验错误全部 PACT `ErrorResponse` Schema 合法（`validation_failed` + 稳定 reason：`invalid_filter_column`、`invalid_filter_operator`、`invalid_filter_value`、`empty_sort_keys`、`invalid_sort_keys`、`invalid_sort_column`、`invalid_sort_direction`）；不存在 sheet 查询返回 `not_found/sheet_not_found`；错误发生在提交前/克隆上，不改变当前快照/revision/undo 栈/选区，不创建新 Sheet。

### 2.5 能力差异与外部未验（`editors/grid/views.py:a04_capability_report`）

- profile `excel-filter-sort-v1`（内部无头配置，非真实桌面验收）；7 项能力：`supported=4`（筛选隐藏/查询/清除；可见行多列稳定排序；整行身份/公式/外部引用；快照/撤销/原子错误）、`limited_degradation=1`（每表仅单条件筛选、隐藏集合在 apply 时求值且编辑后不自动重筛、无多条件/列筛选下拉，排序覆盖已用行范围无表头/命名表检测）、`unsupported=1`（Excel 原生表对象/自动筛选按钮/按颜色或自定义列表/自然排序/多区域筛选排序）、`unverified_external=1`（真实 Excel/WPS 桌面筛选排序对拍、GUI/快捷键/筛选下拉/打印/录屏未验）。`unverifiedExternal.verified=false`，声明未启动 Excel/WPS/GUI、不读写真实工作簿/配置、需批准的隔离桌面环境。
- 既有 A01–A03/Q05 行为与 `tests/grid` 56 条断言、`tools/grid`、`adapters/grid_formats`、`contracts/` 未改；既有 Q05 文本 `0007`/日期/公式/空单元格/同名隔离/环检测/跨文件语义保持。

## 3. 影响对象、兼容、限制与回退

- 修改/新增：`editors/grid/views.py`（新增，筛选/排序校验、稳定排序键、能力差异/外部未验报告）；`editors/grid/workbook.py`（可选 `rowIdentities`/`viewState` 与旧快照兼容）；`editors/grid/editor.py`（A04 API、事务、公式平移/重算/视图状态快照撤销）；`editors/grid/README.md`（A04 API/语义/限制说明）。`adapters/grid_formats` 未改。
- 兼容性守卫更新（按 FIX-DOCVER-01 授权范围先例）：因 EXT-A04 授权修改既有 `editors/grid/{editor.py,workbook.py,README.md}`，13 个既有回归套件（document/slides/image/wps/references/plots/events/statistics/vector/demo01/demo02/demo03/migrate）的 runner 中 B03 跨任务 prestate 保护检查仅增加 EXT-A04 授权范围豁免（3 个 editors/grid 文件须发生预期变更，以及该 13 个 runner 自身），其余受保护文件仍逐一散列比对、全部行为断言与断言计数/旧证据/`tests/grid`/`tools/grid` 未改；13 个 runner 原稿散列记于 prestate `authorizedRegressionGuardOriginalHashes`。
- 新增测试：`tests/ext_a04/run_tests.py` 仅标准库薄入口（无第一方导入）+ `tests/ext_a04/README.md`；`tools/ext_a04/run_ext_a04_tests.py` 20 断言（B01–B04、F01–F04、S01–S05、C01–C05、U01、A01）+ `tools/ext_a04/README.md`。
- 新增证据：`docs/workstation/evidence/EXT-A04/EXT-A04-build-01/` 14 文件（00 pre-state、01 env/files、02 tests json/txt、03 filter、04 multisort/identity/formula、05 flow/snapshot/errors、06 unicode/boundary/static、07 capabilities/external、08 boundary static、09 final check、ADR-15、README、WORKLOG）。
- 修改交接资料：`docs/workstation/tasks.json` 仅 EXT-A04 字段（state/owner/evidence/resume/reviewer；其余 34 项任务定义/依赖/状态不变）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。
- 未修改：`contracts/`（56 文件 0 差异）、`core/`、`shell/`、`hosts/`、其他 `editors/`/`adapters/`/`workers/`、`demo/`、`tests/grid`/`tools/grid` 既有断言、`catalog.tsv`、旧证据、正式应用/夹具；prestate 1423 个受保护旧文件 0 变化（另 `allowedScopeOriginalHashes` 记录允许修改的 3 个 editors/grid 原稿散列，`authorizedRegressionGuardOriginalHashes` 记录 13 个回归 runner 的 B03 检查原稿散列）、参考夹具 7 文件 0 变化；git index 空、未提交/推送。
- 限制/未验：A04 仅内部无头子集；真实 Excel/WPS 筛选排序对拍、GUI/快捷键/筛选下拉/打印/录屏、多条件自动筛选/命名表/表头检测/按颜色/自定义列表/自然排序未验/未实现；排序公式语义为本文定义的复制式相对行平移 + 全表重算 + 物理引用语义，不声称与 Excel 每种公式场景逐字相同；旧快照无 `rowIdentities` 时按行号推导。
- 回退：删除 `editors/grid/views.py`、`tests/ext_a04/`、`tools/ext_a04/`、`docs/workstation/evidence/EXT-A04/`；将 `editors/grid/editor.py`、`workbook.py`、`README.md` 还原为 prestate `allowedScopeOriginalHashes` 所列原稿（并删除 `views.py` 导入/引用）；恢复 `tasks.json` EXT-A04 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部 EXT-A04 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收。
