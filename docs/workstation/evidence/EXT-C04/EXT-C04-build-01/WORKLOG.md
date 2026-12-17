# EXT-C04-build-01 施工记录（WORKLOG）

工单：EXT-C04「Prism 分组数据与子列（C04 扩展）」（phase EXT，role 统计，depends MOD-C/GAP-01；scope「editors/prism、统计计算包（从 GAP-01 子卡 GAP-EXT-prism-C04-macos-arm64 立卡）」；accept「C04 通过：建立 Grouped、XY、重复值子列，组与子列映射明确，配对错位时拒绝计算」；resume「在 editors/prism 增量实现 Grouped/XY/重复值子列与组-子列映射、配对错位拒绝计算（含快照/撤销/错误信封/兼容守卫透明同步），保持 Column 表与 C01–C03/Q01 既有回归与 tests/prism 50/0」）
负责人：叮咚鸡 DeepSeek V4.1 Flash 1214；日期：2026-12-17；状态：REVIEW（待独立复核，非 DONE）。

## 1. 开工、读取与范围确认

1. 读取 `docs/workstation/tasks.json` EXT-C04 卡（state ACTIVE 前为 TODO，owner 空，current=EXT-C04，37 任务/DONE 32/TODO 5）、GAP-01 子卡 `GAP-EXT-prism-C04-macos-arm64`（P1，weight 3，catalogId C04，operation「建立 Grouped、XY、重复值子列」，passCondition「组与子列映射明确，配对错位时拒绝计算」，gapReason「Grouped、XY、重复值子列未实现；无分组/子列映射/配对错位拒绝模型」）、`docs/workstation/catalog.tsv` C04 行、`contracts/` 1.0.0、`editors/prism/{README,__init__,envelope,graph,session,table}.py`、`tools/prism/run_prism_tests.py`（50 断言，B05/B07 静态约束与 C01–C03/Q01/STORE 回归）、`workers/stats`、`demo/s1–s3`/`tools/document`/`tools/slides`/`tools/demo01` 使用 `PrismSession`/`ColumnTable` 的兼容约束、MOD-C 证据，以及 FIX-DOCVER-01/EXT-A04/FIX-GUARD-01 的守卫同步先例。
2. 确定实现边界：新增 `editors/prism/layouts.py`；最小修改既有 `editors/prism/session.py`、`__init__.py`、`README.md`；不改 `editors/prism/{table,graph,envelope}.py` 与 `workers/stats`（Q01 数值/既有行为测试保持）；不改既有 `tests/prism`/`tools/prism`、`contracts/`、夹具、旧证据/旧 prestate、其他模块/测试/任务；新增独立 `tests/ext_c04`/`tools/ext_c04` 与证据目录。
3. 修改代码前捕获 `00-pre-state.json`（先 `mkdir` 证据目录，仅写入此文件）：
   - 平台/时间/git 状态/工具/`check.py` 与 `--baseline` 前置快照；`tasksState` = EXT-C04 TODO 卡、current=EXT-C04、37 任务、DONE 32、TODO 5；`gapCard` C04 卡完整内容。
   - `protectedTreeFileCount=1454`（排除任务文档 `tasks.json`/`HANDOFF.md`/`STATUS.md`、新证据 `evidence/EXT-C04`、3 个允许修改的既有 `editors/prism/{__init__.py,README.md,session.py}`、16 个授权守卫 runner、尚未存在的 `editors/prism/layouts.py`/`tests/ext_c04`/`tools/ext_c04`）；`allowedScopeOriginalHashes` 记录 3 文件原散列；`authorizedRegressionGuardOriginalHashes` 记录 16 个守卫 runner 原散列（demo01/demo02/demo03/document/events/ext_a04/fileio/gap/image/migrate/plots/references/slides/statistics/vector/wps）。
   - `contractsFrozenCheck` 56 文件 diff `[]`；`referenceHashes` 7 夹具；`catalogInfo` SHA `0ece6bac364cbaa1ed3ee106a9a810125a55022dfc4ba1029d6c9259456e88fe`/104 行；`existenceBefore` 标记新路径 false/证据目录 true。
4. 置 EXT-C04 ACTIVE（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-C04-build-01，2026-12-17）），current 保持 EXT-C04；`check.py --sync`/`check.py`/`--baseline` 均 0（OK 37 tasks, 104 cases, current EXT-C04；BASELINE MATCH 122）。

## 2. 实现与设计要点

1. **`editors/prism/layouts.py`（新增）**：
   - `LayoutError`（稳定 code/reason/details）；`normalize_grouped_groups`（≥1 组、每组 ≥1 子列；空/重复名、非法类型、空子列拒绝；确定性 `group-0001…`/`sub-0001…`）；`normalize_xy_layout`（明确 X + ≥1 Y；`x-0001`/`y-0001…`；重复/空名、非法类型拒绝）。
   - `LayoutTable(ColumnTable)` 公共校验/类型强制/列不可变/禁止 paste；`GroupedTable`（三态、`set_subcolumn_value/...`、`group_subcolumn_map`、`layout_public`、`snapshot/from_snapshot`）；`XYTable`（`set_x_value/set_y_value/set_xy_value`、`x_to_y`、`layout_public`、`snapshot/from_snapshot`）；`column_layout_public`/`layout_public_for_table`/`table_from_snapshot`。
   - 配对校验：`validate_grouped_pairing`（组选择/子列数/覆盖/显式索引越界/重复/类型兼容、缺失子列）；`validate_xy_pairing`（X/Y 行集合/数量/可用 value、显式 rowIndices 越界/重复/覆盖、全部行、空表、类型兼容）；错误统一 `LayoutError("paired_alignment_mismatch", code="validation_failed", details={tableKind, issues, pairingSpec})`。通过返回 pairing 映射（逐行配对状态/值）不调用引擎。
   - C04 profile/能力：`C04_PROFILE`、`C04_CAPABILITIES`（7 项：supported 3 / unsupported 2 / unverified_external 2）、`C04_UNVERIFIED_EXTERNAL`（`verified=false`，全外部功能 false）；函数 `c04_profile_info`/`c04_capability_report`/`c04_unverified_external_report`。
   - 仅导入 `copy` 与同目录 `.table`（`ColumnTable/TABLE_SCHEMA/parse_input_scalar`）及 `__future__`；无文件系统/网络/GUI/第三方/跨层导入。
2. **`editors/prism/session.py`**：
   - 保持全部 Column 行为；`_table_kind`/`_layout_public`/`_layout_error`；`_perform_change` 捕获 `LayoutError` 先返回稳定错误（不改状态/历史）；`_columns` 对非 Column 返回全部布局列。
   - `create_table(kind, name, table_id, groups, x_column, y_columns)`：校验失败返回 ErrorResponse 无改动；成功生成快照 `before/after` 入撤销栈、递增版本、切换表并重置分析状态/图、返回完整 layout/inputDigest；相同快照返回 noChange。`table_layout`/`group_subcolumn_map`/`xy_mapping` 返回纯 JSON 响应（顶层字段 + 嵌套 `layout`）。
   - Grouped/XY 单元格封装（三态、撤销/重做、快照重开）；`undo`/`redo`/`from_snapshot` 使用 `table_from_snapshot` 按 schema 恢复；`_recompute_analysis` 非 Column 拒绝；`run_analysis(..., pairing=None)` 先校验映射，错位原样返回（不改参数/结果/版本/撤销栈），对齐返回 `unsupported_operation/paired_statistics_unverified`（不调用引擎不伪造数值）；非 Column 普通 t 检验返回 `unsupported_table_kind_for_ttest`。
3. **`editors/prism/__init__.py`、`README.md`**：导出新类/函数（`GroupedTable`/`XYTable`/`LayoutError`/schema 常量/`table_from_snapshot`/`layout_public_for_table`/能力报告函数），文档补充 C04 API/三态/映射/空 X 语义/配对 issue/能力与未验；修正首轮测试发现的类型强制说明与文档小笔误。
4. **守卫同步**（脚本逐个读取各 runner 自己 prestate 计算，不硬编码漏项）：16 个 runner 的 prestate 与 3 个允许既有文件交集均为 3 文件；仅新增 `ext_c04_scope`、`ext_c04_changed` 预哈希对照循环（`pre_hash = pre.get("protectedTreeHashes", {}).get(ec_rel)` + `!= pre_hash`，吸取 FIX-GUARD 恒真教训）、保护循环跳过、条件 `sorted(ext_c04_changed)==sorted(ext_c04_scope)` 与详情 `authorizedExtC04Scope`/`authorizedExtC04Changed`；保留所有既有 scope 逻辑/字段/断言 ID/计数/期望。`tools/prism` 不改（MOD-C prestate 无 editors/prism/16 runner）。
5. **测试与证据**：`tests/ext_c04/run_tests.py` 薄入口（标准库 `os/subprocess/sys/pathlib`）；`tools/ext_c04/run_ext_c04_tests.py` 25 断言（B01–B05、G01–G04、X01–X03、R01–R02、P01–P05、C01–C03、U01–U02、A01）+ 场景输出 `02`–`08`；实现/设计/能力/边界记录见 ADR-17、README 与本记录。

## 3. 自测失败与修正（保留记录）

1. **`_issue` 签名不兼容**：首轮 smoke 在 XY 错位校验触发 `TypeError: _issue() takes 2 positional arguments but 3 were given`（实现中部分调用传位置 dict、部分传关键字）。修正 `_issue(code, message, fields=None, **kw)` 同时兼容两种写法后 smoke 通过；未放宽任何断言。
2. **测试脚本初稿问题**：
   - B04 薄入口检查误写 `"tools" / "ext_c04"`（字符串除法 TypeError）；改为读取 wrapper 文本匹配 `run_ext_c04_tests.py`/`ext_c04` 并通过。
   - P04 的“错误后快照/版本/撤销栈不变”条件写在修复表格之后求值，实际会与 `snap_bad` 比较失败；改为在连续错误调用后立即捕获 `bad_state_kept` 断言，再修复表格测试对齐；信号真实（错误调用期间原子性保持）。
   - C01 建表撤销/重做检查把 `sh._table_kind()=="column"` 写在 redo 之后求值导致恒假；改为撤销后立即记录 `kind_after_undo`、重做后记录 `kind_after_redo` 再断言；非实现缺陷。
3. **声明 valueType 强制补齐**：U02 原计划测试“向数字子列写文本应拒绝”，发现首轮 `LayoutTable` 未按声明类型限制（底层 ColumnTable 允许文本）；在 `LayoutTable._enforce_declared_type` 增加：number 列仅接受数字/数值字符串（显式 `value_type="number"` 拒绝字符串/bool）、text 列仅接受字符串并强制按文本保存，`None` 清空；随后 `textOnNumber`、XY 文本值等按预期返回 `invalid_cell_value`，原有 ColumnTable 不受影响。
4. **测试输出边界**：初稿测试 runner 额外写 `09-boundary-guard-sync.json`；为对齐证据口径，将静态 prestate 摘要并入 `07-c04-unicode-boundary-static.json`，`09-boundary-guard-sync.json` 由最终检查脚本独立生成（含各守卫 runner 原/新散列与逐 runner 交集）；场景 `03`–`08` 无路径/时间，A/B 逐字节一致。
5. **文档**：`editors/prism/README.md` 修正笔误“返回 PACT信封”；最终证据 15 文件/README/WORKLOG/ADR-17 与任务说明保持一致。

6. **全量复核初轮 fileio/gap 重复累计修正**：修正后首次全量复跑发现 `tests/fileio` 30/1、`tests/gap` 15/1：`ext_c04_changed` 已在预哈希对照循环逐文件计算，主保护循环中又对同一 `editors/prism` 文件重复 `append`，导致 `authorizedExtC04Changed` 每项出现两次、集合相等断言失败（并非实现或范围差异）。移除 fileio/gap 主循环中的重复 `append`（保留预哈希对照循环与主循环跳过/排除逻辑）后，`tests/fileio` 31/0、`tests/gap` 16/0 恢复；未改任何断言/豁免集合/行为逻辑，其余 20 套件保持 0 失败，随后重新生成 01–10 证据。

## 4. 验证结果（以 `10-final-check.txt` 为准）

- `tests/ext_c04`：**25 PASS / 0 FAIL** exit 0（`SUMMARY EXT-C04 pass=25 fail=0 contractVersion=1.0.0`）；A/B 全新 workdir/out-dir 均 exit 0，02 JSON 去 `ranAt` 逐字段一致，03–08 场景 JSON 逐字节一致且无绝对临时路径；与证据一致。
- 既有套件全部 exit 0 且断言数与先前一致：`tests/prism` 50/0（既有 Column 断言未改）、`tests/grid` 56/0、`tests/contracts` 97/0、`tests/links` 25/0、`tests/shell` 46/0、`tests/store` 27/0、`tests/ext_a04` 20/0、`tests/document` 47/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/events` 22/0、`tests/statistics` 24/0、`tests/vector` 22/0、`tests/demo01` 35/0、`tests/demo02` 43/0、`tests/demo03` 16/0、`tests/migrate` 17/0、`tests/gap` 16/0、`tests/fileio` 31/0；`tests/m1` 6/6（215 断言）exit 0；`tools/arch/check_deps.py` 0 违规；`check.py --sync`/无参/`--baseline` 均 exit 0（OK 37 tasks, 104 cases, current EXT-C04；BASELINE MATCH 122）。
- 边界：EXT-C04 prestate 1454 个受保护旧文件 0 差异；3 个允许既有 editors/prism 文件全部实际变更且新散列记录；16 个守卫 runner 全部实际变更且各自 `ext_c04_scope` 3 文件实际变更、其余受保护 0 差异，守卫检查 ID/计数不变；参考夹具 7 文件 0 变化；冻结 contracts 56 文件 0 差异；`catalog.tsv` SHA `0ece6bac…`/104 行未变；旧证据未改；既有 `tests/prism`/`tools/prism`/`tests/grid`/`tools/grid` 未改；未修改其他 36 项任务定义/依赖/状态；无 `__pycache__`/仓库状态目录/残留测试进程（既有 macOS WPS Finder 扩展 appex 自 Dec 16 系统管理，非测试启动）；git index 空、未提交/推送。
- 证据 15 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-ext-c04-tests.json`、`02-ext-c04-tests.txt`、`03-c04-grouped.json`、`04-c04-xy-replicates.json`、`05-c04-mapping-pairing-reject.json`、`06-c04-snapshot-undo-errors.json`、`07-c04-unicode-boundary-static.json`、`08-c04-capabilities-external.json`、`09-boundary-guard-sync.json`、`10-final-check.txt`、`ADR-17-prism-grouped-subcolumns.md`、`README.md`、`WORKLOG.md`。

## 5. 未验与限制

- 本卡不启动/不下载/不安装真实 Prism 或任何 GUI/外部桌面软件，不读写真实用户工程/数据/配置；真实 Prism 分组/XY/重复值子列桌面交互、原生 `.pzfx/.pzf`、GUI/拖拽/输入法/剪贴板/导出、配对统计算法/数值对拍均未验（在能力矩阵 `unverified_external`/`unsupported` 如实登记）；未实现 C05–C08。
- `validate_paired_mapping()` 仅校验对齐并返回映射；不实现配对 t 检验数值；对齐 `run_analysis(pairing=...)` 返回 `unsupported_operation/paired_statistics_unverified` 明确不冒充；错位拒绝时参数/结果/版本/快照/撤销栈不变。
- 声明 `valueType`（number/text）强制为内部无头模型约定；`fix`/value 文本保留不转数值；未来再次修改这些守卫 runner/编辑器文件需按同一先例记录原/新散列并透明更新。

## 6. 交接与回退

- `tasks.json`：EXT-C04 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-C04-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current 保持 EXT-C04），不置 DONE；其余 36 项任务定义/依赖/状态未改（37 任务，DONE 32、REVIEW 1、TODO 4）。`HANDOFF.md` 顶部追加 EXT-C04 条目；`STATUS.md` 已由 `check.py --sync` 重建。
- 独立复核建议：全新临时目录串行运行 README 复验命令，重点核对 `tests/ext_c04` 25/0 与 A/B 一致、`tests/prism` 50/0 及既有回归、配对错位/对齐的引擎调用与原子性（SpyStatsEngine 0 调用，P01–P05）、Grouped/XY 映射/空 X/声明类型/坏布局错误、快照/撤销/重做/旧 Column 兼容、守卫 16 runner 仅 `ext_c04_scope` 增量与 `09-boundary-guard-sync.json`、prestate 1454/参考夹具 7/contracts 56/catalog 0 变化、无 `__pycache__`/残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：按 `00-pre-state.json` 的 `allowedScopeOriginalHashes` 还原 `editors/prism/{__init__.py,README.md,session.py}`；按 `authorizedRegressionGuardOriginalHashes` 还原 16 守卫 runner 原稿（移除 `ext_c04_scope`/`ext_c04_changed`/新详情与条件）；删除 `editors/prism/layouts.py`、`tests/ext_c04/`、`tools/ext_c04/`、`docs/workstation/evidence/EXT-C04/`；恢复 `tasks.json` EXT-C04 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「在 editors/prism 增量实现 Grouped/XY/重复值子列与组-子列映射、配对错位拒绝计算（含快照/撤销/错误信封/兼容守卫透明同步），保持 Column 表与 C01–C03/Q01 既有回归与 tests/prism 50/0」），删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；旧证据/业务模块/契约/夹具未改，既有 `tests/prism` 50/0 不受影响。
