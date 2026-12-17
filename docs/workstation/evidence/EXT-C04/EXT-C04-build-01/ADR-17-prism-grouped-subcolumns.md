# ADR-17 Prism 分组/XY/重复值子列与配对错位拒绝（EXT-C04）

- 决策编号：ADR-17
- 日期：2026-12-17
- 关联任务：EXT-C04「Prism 分组数据与子列（C04 扩展）」（phase EXT，role 统计，depends MOD-C/GAP-01；scope「editors/prism、统计计算包（从 GAP-01 子卡 GAP-EXT-prism-C04-macos-arm64 立卡）」；accept「C04 通过：建立 Grouped、XY、重复值子列，组与子列映射明确，配对错位时拒绝计算」；resume「在 editors/prism 增量实现 Grouped/XY/重复值子列与组-子列映射、配对错位拒绝计算（含快照/撤销/错误信封/兼容守卫透明同步），保持 Column 表与 C01–C03/Q01 既有回归与 tests/prism 50/0」）。
- 状态：已实现并交付复核（REVIEW，待独立复核）；不修改业务外围模块/worker 数值算法/行为契约/旧证据。
- 依据：GAP-01 子卡 `GAP-EXT-prism-C04-macos-arm64`；`docs/workstation/catalog.tsv` C04 行；`editors/prism` MOD-C 实现与 README；`tools/prism/run_prism_tests.py` 50 条既有断言；`workers/stats` Q01 独立双样本 t 检验；FIX-DOCVER-01/EXT-A04/FIX-GUARD-01 守卫透明同步先例；`docs/workstation/evidence/EXT-C04/EXT-C04-build-01/00-pre-state.json`。

## 1. 背景与范围

GAP-01 评估 C04（Prism 分组数据）为 macOS P1 缺口：现有 `editors/prism` 只有 Column 表、独立双样本 t 检验（等方差/Welch）、图/冻结与 STORE hooks；没有 Grouped、XY、重复值子列、组/子列映射或配对错位拒绝。真实 Prism 的分组/XY/子列表 GUI、原生 `.pzfx/.pzf`、配对统计算法/数值对拍不在本卡内部无头范围内，不得冒充。

本卡仅在 `editors/prism/` 增量扩展（新增 `layouts.py`，最小修改 `session.py`/`__init__.py`/`README.md`；既有 `table.py`/`graph.py`/`envelope.py` 与 `workers/stats` 零改动），新增独立 `tests/ext_c04`/`tools/ext_c04` 套件与 15 项证据；按先例透明更新 16 个既有 prestate 守卫 runner（仅守卫豁免段 `ext_c04_scope`，不改断言/计数/ID）。

## 2. 决策

### 2.1 表类型与稳定映射模型

- 保留既有 `ColumnTable`（`prism.column-table.v1`）逐字段形状/行为不变；新增 `GroupedTable`（`prism.grouped-table.v1`）与 `XYTable`（`prism.xy-table.v1`），通过 `table_from_snapshot` 按 schema 分发，`PrismSession.from_snapshot`/`undo`/`redo` 与旧 Column 快照兼容。
- **表类型 API**：
  - `PrismSession.create_table(kind="column"|"grouped"|"xy", name=None, table_id=None, groups=None, x_column=None, y_columns=None)`：校验后替换当前表并记录到撤销栈（`before`/`after` 快照），递增 `documentVersion`，清空旧分析状态/结果并同步图；非法参数返回 PACT `ErrorResponse` 且不改状态/版本/撤销栈。
  - `table_layout()` 返回完整纯 JSON 映射（顶层字段与 `layout` 同内容）；`group_subcolumn_map()` 返回组/子列映射（Grouped 完整组表、XY 的 X→Y 与行配对）；`xy_mapping()` 为 `table_layout()` 别名。
- **确定性 ID/顺序**：Grouped `group-0001…`（按组定义顺序）、`sub-0001…`（跨组全局按顺序）；XY `x-0001`、`y-0001…`。同一布局重复创建得到相同 ID/顺序；名称去除首尾空白并保留 Unicode/中文原文，名称重复检测按 casefold 大小写不敏感（组内子列名重复、组名重复、XY series 名重复/空名/非法类型均拒绝）。
- **Grouped 布局**：`groups=[{"name": str, "subcolumns":[{"name": str, "valueType": "number"|"text"}, ...]}]`（子列也接受字符串简写）；≥1 组、每组 ≥1 子列；映射包含 `groups`（每组 `groupId/name/order/subcolumns` 每个 `subcolumnId/name/order/valueType`）、`groupToSubcolumns`、`subcolumnToGroup`、`subcolumns`、`rows`、`columns`、`cells`（每行×每组×每个子列的 `state/value`）与 `rowPairing`，可唯一还原每个单元格属于哪个组、哪个子列、哪一行/顺序。
- **XY 布局**：`x_column={"name": str, "valueType": "number"|"text"}`（明确单 X 列），`y_columns=[{"name": str, "valueType": ...}, ...]`（≥1 Y series）；映射含 `xColumn`、`ySeries`（`seriesId/columnId/name/order/valueType`）、`xToY={xColumnId:[ySeriesId...]}`、`rows`、`columns`、`cells` 与逐行 `rowPairing`（`row/xColumnId/xState/xValue/ySeries states+values/paired`）。`xToY` 是明确的 X→Y 映射。
- **单元格三态与类型**：布局表沿用 `value`/`excluded`/`empty`；所有写/排除/恢复/清空/失效操作在变更前校验，错误不产生部分变更。声明 `valueType` 强制：`number` 列只接受数字/数值字符串（`value_type="number"` 要求实际 int/float，非 bool；不接受文本），`text` 列只接受字符串并保留文本（不会被解析成数字）；`None` 清空为空态。

### 2.2 编辑 API 与错误信封

- Grouped：`set_subcolumn_value(groupId, subcolumnId, row, value, valueType=None)`、`set_subcolumn_text`、`exclude_subcolumn_cell`、`include_subcolumn_cell`、`clear_subcolumn_cell`、`subcolumn_cell_state`、`subcolumn_cell_value`；也可用通用 `set_cell`/`exclude_cell`/`include_cell`/`clear_cell`（子列 ID 为列 ID）。
- XY：`set_x_value(row, value, valueType=None)`、`set_y_value(seriesId, row, value, valueType=None)`、`set_xy_value(columnId, row, value, valueType=None)`、`exclude_xy_cell`/`include_xy_cell`/`clear_xy_cell`、`xy_cell_state`/`xy_cell_value`；通用 `set_cell` 等同样可用。
- 稳定错误（PACT 1.0.0 `ErrorResponse`，`validation_failed` 或 `invalid_command`）：`invalid_table_kind`/`invalid_table_id`/`invalid_table_name`；Grouped `empty_groups`/`invalid_layout`/`invalid_group`/`invalid_group_name`/`duplicate_group_name`/`invalid_subcolumns`/`missing_replicate_subcolumn`/`invalid_subcolumn`/`invalid_subcolumn_name`/`duplicate_subcolumn_name`/`invalid_subcolumn_type`；XY `invalid_x_column`/`invalid_y_series`/`invalid_series_name`/`invalid_series_type`/`duplicate_series_name`；单元格 `unknown_group`/`unknown_subcolumn`/`unknown_series`/`unknown_xy_column`/`unknown_column`/`invalid_row`/`invalid_cell_value`/`cell_empty`；布局操作误用在 Column 表返回 `grouped_table_required`/`xy_table_required`。
- **XY 空 X 行语义**：允许在 X 为空的行写 Y 值并保留/查询其状态值；`rowPairing` 标 `paired=false` 且 X 状态 `empty`/`excluded` 或任一 Y 非 `value` 均为未配对；`validate_paired_mapping()` 对这类行报错并拒绝计算；补齐可用 X（且 Y 均为 `value`）后通过。X/Y 任一 `excluded`/`empty` 都不算可用于配对。

### 2.3 配对映射校验与拒绝计算

- **`validate_paired_mapping(pairing=None)`**（纯只读）：
  - Grouped：可选 `pairing={"groupIds":[gidA,gidB], "subcolumnPairs":[[leftIndex,rightIndex],...]}`（1 起始子列索引；省略 `groupIds` 取前两组，省略 `subcolumnPairs` 按位置 1:1 配对）。校验组数/未知/重复组、每组至少一个子列（`missing_replicate_subcolumn`）、配对两组子列数相等（`paired_subcolumn_count_mismatch`）、显式索引覆盖/越界/每侧重复（`pairing_index_out_of_range`/`duplicate_pairing_index`/`paired_subcolumn_count_mismatch`）、配对子列声明 `valueType` 兼容（`pairing_subcolumn_type_incompatible`）。通过返回 `paired=true`、`pairing`（配对子列映射与逐行配对状态/值）、完整 `mapping`，`pairedStatisticsSupported=false`、`engineCalled=false`。
  - XY：可选 `pairing={"xColumnId":..., "ySeriesIds":[...], "rowIndices":[...]}`。校验 X/Y 每行可用 `value`、X/Y 存在行集合与数量一致、空表无行、显式行索引越界/重复/未覆盖全部行、X 与 Y 声明 valueType 兼容；issue 码含 `xy_x_value_missing`/`xy_y_value_missing`/`xy_row_pair_missing`/`xy_row_count_mismatch`/`pairing_index_out_of_range`/`duplicate_pairing_index`/`pairing_subcolumn_type_incompatible` 等。通过返回 `paired=true` 与逐行 `rowPairs`/`pairs`。
  - 任何错位统一返回 `validation_failed` + `reason="paired_alignment_mismatch"` + `details={tableKind, issues:[{code,message,...}], pairingSpec}`；不调用 stats 引擎，不更改 `result`/`result_error`/`documentVersion`/快照/撤销栈。
- **`run_analysis(..., pairing=...)`**：先调用同一校验；错位直接返回上述错误；对齐时返回 `unsupported_operation` + `reason="paired_statistics_unverified"`（携带已校验映射），不调用 stats 引擎/不产生部分结果/不改状态；真实配对统计算法/数值未验不冒充。普通 `run_analysis()` 对非 Column 表返回 `unsupported_operation`/`unsupported_table_kind_for_ttest`（独立双样本 t 检验仅支持 Column 表），避免对分组/XY 静默算错。
- **已有 Column 结果保护**：Column 会话上请求配对校验/配对分析返回 `validation_failed`/`paired_table_kind_unsupported`，既有结果/版本/快照/撤销栈不变、引擎调用次数不增加（test P05）。

### 2.4 快照/撤销/兼容与能力登记

- Grouped/XY 快照嵌入既有 `prism.session.v1` 的 `table` 字段（各自 schema 与布局元数据/cells/rows），`PrismSession.from_snapshot`、`to_snapshot`/`snapshot_json`、STORE hooks 沿用原文本封装；重开保留布局映射、ID、顺序、三态值与撤销/重做能力；建表替换与单元格编辑入撤销栈，`undo`/`redo` 恢复对应表类型与数据。
- 旧 Column 表 `snapshot()` 顶层键仍精确为 `cells/columns/name/rows/schema/tableId`，session 顶层 13 键不变，MOD-C 全部 C01–C03/Q01/STORE 断言与 `tests/prism` 50/0 保持；`table.py`/`graph.py`/`envelope.py` 未改。
- C04 profile/能力（`editors/prism/layouts.py` 导出）：`c04_profile_info()`、`c04_capability_report()`（7 项：supported 3＝内部无头 Grouped 子列、XY/行配对、配对校验拒绝；unsupported 2＝原生 `.pzfx/.pzf` 与 GUI/拖拽/输入法/剪贴板/导出；unverified_external 2＝真实 Prism 分组/XY/子列桌面对拍、配对统计算法数值对拍）、`c04_unverified_external_report()`（`verified=false`，全部外部功能 false，声明未启动/下载/安装真实 Prism/GUI/读写真实工程）。

### 2.5 既有跨任务 prestate 守卫透明同步

- 修改 3 个既有 `editors/prism` 文件（`__init__.py`、`README.md`、`session.py`；新文件 `layouts.py` 不进入 prestate）会触发 16 个既有 prestate 守卫 B03/B01 检查；按 FIX-DOCVER-01/EXT-A04/FIX-GUARD-01 先例：
  - `00-pre-state.json` 在修改代码前捕获：`protectedTreeFileCount=1454`（排除任务文档、新证据目录、3 个允许既有 scope 文件与 16 个授权守卫 runner）；记录 `allowedScopeOriginalHashes`（3 文件原散列）与 `authorizedRegressionGuardOriginalHashes`（16 个守卫 runner 原散列），并记录参考夹具 7、冻结 contracts 56、`catalog.tsv` SHA `0ece6bac…`/104 行、C04 卡片与修复前任务状态（37 任务、DONE 32、TODO 5、current=EXT-C04、EXT-C04 TODO）。
  - 16 个守卫 runner（demo01/demo02/demo03/document/events/ext_a04/fileio/gap/image/migrate/plots/references/slides/statistics/vector/wps）：仅在其守卫豁免段新增 `ext_c04_scope`，由脚本逐个读取该 runner 自己的历史 prestate `protectedTreeHashes` 与 3 个允许既有文件求交集（全部为 3 文件），用 `pre_hash = pre.get("protectedTreeHashes", {}).get(ec_rel)` 对照当前散列判断实际变更（`ext_c04_changed`），断言 `sorted(ext_c04_changed)==sorted(ext_c04_scope)`，并在 17 个（16 个被改 + prism 未改）中保持既有 `fix_docver_scope`/`ext_a04_scope`/`fix_guard_scope` 逻辑/详情/断言 ID/计数不变；`tools/prism` 未改（其 MOD-C prestate 不含 editors/prism 和 16 runner）。
  - 守卫只做“允许范围并验证确实变更 + 其余受保护文件 0 差异”，不是对非授权文件放水。

## 3. 影响、兼容、限制与回退

- 修改：新增 `editors/prism/layouts.py`、`tests/ext_c04/`、`tools/ext_c04/`、`docs/workstation/evidence/EXT-C04/`；最小修改 `editors/prism/session.py`、`__init__.py`、`README.md`；16 个守卫 runner 仅新增 `ext_c04_scope` 豁免/检查与详情字段。交接 `tasks.json` EXT-C04 字段、`HANDOFF.md` 顶部条目、`STATUS.md`。
- 未修改：`editors/prism/{table,graph,envelope}.py`、`workers/stats/`、既有 `tests/prism`/`tools/prism`/其他既有测试、`contracts/`、`fixtures/`、`catalog.tsv`、业务模块/其他 editors/adapters/workers/demo/demo 文件、旧证据/旧 prestate、其他 36 项任务定义/依赖/状态；无新依赖/下载/安装/网络/GUI/外部桌面软件；未提交/推送。
- 限制：C04 仅内部无头布局/映射/配对拒绝范围；真实 Prism 桌面交互/原生文件/配对统计数值未实现/未验，不冒充；配对校验只读不计算配对统计；声明 `valueType` 严格校验为内部模型选择；未来若他任务再次修改这些 runner/editors/prism 文件，须按同一先例记录原/新散列并透明更新。
- 回退：删除 `editors/prism/layouts.py`、`tests/ext_c04/`、`tools/ext_c04/`、`docs/workstation/evidence/EXT-C04/`；按 `00-pre-state.json` 的 `allowedScopeOriginalHashes` 还原 `editors/prism/{__init__.py,README.md,session.py}`；按 `authorizedRegressionGuardOriginalHashes` 还原 16 个守卫 runner 原稿（等价逆操作移除 `ext_c04_scope`/`ext_c04_changed`/新增详情与条件）；恢复 `tasks.json` EXT-C04 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「在 editors/prism 增量实现 Grouped/XY/重复值子列与组-子列映射、配对错位拒绝计算（含快照/撤销/错误信封/兼容守卫透明同步），保持 Column 表与 C01–C03/Q01 既有回归与 tests/prism 50/0」），删除 `HANDOFF.md` 顶部 EXT-C04 条目并运行 `check.py --sync`；旧证据/业务模块/契约/夹具未改，回退不影响既有回归。
