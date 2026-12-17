# EXT-C04-build-01 证据入口（Prism 分组数据与子列 / C04 扩展）

工单：EXT-C04「Prism 分组数据与子列（C04 扩展）」（phase EXT，role 统计，depends MOD-C/GAP-01；scope「editors/prism、统计计算包（从 GAP-01 子卡 GAP-EXT-prism-C04-macos-arm64 立卡）」；accept「C04 通过：建立 Grouped、XY、重复值子列，组与子列映射明确，配对错位时拒绝计算」；resume「在 editors/prism 增量实现 Grouped/XY/重复值子列与组-子列映射、配对错位拒绝计算（含快照/撤销/错误信封/兼容守卫透明同步），保持 Column 表与 C01–C03/Q01 既有回归与 tests/prism 50/0」）
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-C04-build-01）。

路线：在既有无头 `editors/prism/` 增量实现 C04：新增 `editors/prism/layouts.py`（GroupedTable/XYTable、映射、三态、配对校验、能力 profile/外部未验报告），最小修改 `session.py`（`create_table`/`table_layout`/`group_subcolumn_map`/`xy_mapping`、布局单元格 API、`validate_paired_mapping`/`run_analysis(pairing=...)`、快照分发）、`__init__.py`、`README.md`；既有 `table.py`/`graph.py`/`envelope.py`、`workers/stats`、既有 `tests/prism`/`tools/prism`、契约/夹具/旧证据未改。设计、稳定 reason/issue 码与回退见 [ADR-17-prism-grouped-subcolumns.md](ADR-17-prism-grouped-subcolumns.md)，施工/自测失败与修正见 [WORKLOG.md](WORKLOG.md)。纯标准库/公开 API，无新依赖/下载/网络/GUI/外部桌面软件；不读写真实用户数据/工程/配置。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c04/run_tests.py --workdir "$TMP/w-c04" --out-dir "$TMP/o-c04"       # 预期 25/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/prism/run_tests.py --workdir "$TMP/w-prism" --out-dir "$TMP/o-prism"     # 既有 50/0 未改
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"        # 56/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/contracts/run_tests.py --out-dir "$TMP/o-contracts"                      # 97/0 (仅 --out-dir)
PYTHONDONTWRITEBYTECODE=1 python3 tests/links/run_tests.py --out-dir "$TMP/o-links"                              # 25/0 (仅 --out-dir)
PYTHONDONTWRITEBYTECODE=1 python3 tests/shell/run_tests.py --workdir "$TMP/w-shell" --out-dir "$TMP/o-shell"     # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/store/run_tests.py --workdir "$TMP/w-store" --out-dir "$TMP/o-store"     # 27/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/w-m1" --out-dir "$TMP/o-m1"                 # 6/6, 215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a04/run_tests.py --workdir "$TMP/w-ea" --out-dir "$TMP/o-ea"         # 20/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"      # 47/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"          # 57/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"         # 30/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"           # 44/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref"    # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/w-plots" --out-dir "$TMP/o-plots"     # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/w-ev" --out-dir "$TMP/o-ev"          # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/statistics/run_tests.py --workdir "$TMP/w-st" --out-dir "$TMP/o-st"      # 24/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/vector/run_tests.py --workdir "$TMP/w-vec" --out-dir "$TMP/o-vec"        # 22/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"          # 35/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"          # 43/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo03/run_tests.py --workdir "$TMP/w-d3" --out-dir "$TMP/o-d3"          # 16/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/migrate/run_tests.py --workdir "$TMP/w-mig" --out-dir "$TMP/o-mig"       # 17/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/gap/run_tests.py --workdir "$TMP/w-gap" --out-dir "$TMP/o-gap"           # 16/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/fileio/run_tests.py --workdir "$TMP/w-fio" --out-dir "$TMP/o-fio"        # 31/0
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py                                                       # 0 违规
PYTHONDONTWRITEBYTECODE=1 python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/imagej/`（隔离 JRE/JAR/helper 资产）保持存在（仅既有 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。EXT-C04 未下载/安装依赖、未联网、未启动任何 GUI/Office/外部桌面软件、未读写真实用户数据/库/配置；合成数据只在全新临时内存/`--workdir`，测试输出只写全新 `--out-dir`。

## 交付位置与验收映射

- 扩展实现：`editors/prism/layouts.py`（新增）、`editors/prism/session.py`、`editors/prism/__init__.py`、`editors/prism/README.md`。既有 `table.py`/`graph.py`/`envelope.py`、`workers/stats` 未改（prestate 受保护 0 差异）。
- 测试：`tests/ext_c04/run_tests.py`（仅标准库薄入口）+ `tests/ext_c04/README.md`；`tools/ext_c04/run_ext_c04_tests.py`（25 断言：B01–B05、G01–G04、X01–X03、R01–R02、P01–P05、C01–C03、U01–U02、A01）+ `tools/ext_c04/README.md`。
- 守卫同步：16 个既有 prestate 守卫 runner 仅新增 `ext_c04_scope`（= 各自 prestate ∩ 3 个允许既有 editors/prism 文件，全部为 3 文件）并要求实际变更、其余受保护文件 0 差异；检查 ID/计数/既有 scope 逻辑不变；`tools/prism` 未改。
- 交接：`tasks.json` EXT-C04 置 REVIEW（owner 我、evidence 15 项、reviewer/blocker 空、current 保持 EXT-C04；37 任务，DONE 32、REVIEW 1、TODO 4；其余 36 项任务未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 1. 表类型/布局、公开 API 与纯 JSON 映射 | `create_table("grouped"/"xy"/"column")`、`table_layout()`、`group_subcolumn_map()`、`xy_mapping()`；稳定 `group-0001`/`sub-0001`/`x-0001`/`y-0001`、名称/顺序/组→子列、X→Y、行/配对映射；建表替换可撤销/重做 | `03-c04-grouped.json`、`04-c04-xy-replicates.json`、`05-c04-mapping-pairing-reject.json`、G01/X01/R01 |
| 2. Grouped + 重复值子列三态与错误原子性 | 两组×两重复子列；写值/排除/恢复/清空/三态查询；重复/空名、非法类型、未知组/子列、非法行、空单元格排除/恢复均 PACT `validation_failed` 稳定 reason，快照/版本/撤销栈不变；建表 8 类坏布局拒绝 | `03-c04-grouped.json`、G02–G04、B05 |
| 3. XY 表、空 X 行语义与三态 | X+2 Y series；`xToY`/rowPairing；空 X 写 Y 保留可查、`paired=false`、校验/`run_analysis(pairing=...)` 拒绝，补齐 X 后对齐；排除/清空/恢复与未知 series/列/行/类型/布局错误原子性 | `04-c04-xy-replicates.json`、X01–X03 |
| 4. 映射明确可重建、快照重开、旧 Column 兼容 | `cells` 8 项唯一 `(row,group,subcolumn)` 可逐项还原直接查询值/状态；编辑/撤销/重做后 ID/映射稳定；Grouped/XY 快照重开 exact 且重开后撤销/重做可用；旧 Column 表快照键严格为 `cells/columns/name/rows/schema/tableId`，session 13 键不变，独立 t 检验 smoke 通过 | `05-c04-mapping-pairing-reject.json`、`06-c04-snapshot-undo-errors.json`、R02/C01–C03 |
| 5. 配对错位拒绝计算（无引擎调用/无部分结果/对齐返回映射） | Grouped 子列数不一致、缺失子列、索引越界/重复、类型不兼容；XY X/Y 行缺失/空/排除/行数不一致、行索引越界/重复；全部 `validation_failed/paired_alignment_mismatch`（issue 码明确），SpyStatsEngine 调用 0、快照/版本/撤销栈/结果不变；对齐返回完整 pairing/mapping；对齐 `run_analysis(pairing=...)` 返回 `unsupported_operation/paired_statistics_unverified` 不伪造统计；既有 Column 结果在配对请求被拒时保留 | `05-c04-mapping-pairing-reject.json`、P01–P05 |
| 6. 能力差异/外部未验 | C04 能力 7 项：supported=3（内部无头 Grouped/XY/配对拒绝）、unsupported=2（原生 pzfx/导出、GUI/拖拽/输入法/剪贴板）、unverified_external=2（真实 Prism 桌面对拍、配对统计数值对拍）；外部报告 `verified=false` 全功能 false + 不启动声明 | `08-c04-capabilities-external.json`、A01 |
| 7. Unicode/边界/错误 Schema | 中文/Unicode 组名子列名、单组/多组、空表、大行号、文本子列、非法行/值类型/表 ID/未知子列；声明类型强制；所有 90+ 记录错误均通过 PACT 1.0.0 ErrorResponse Schema | `03/04/06/07`、U01–U02、G03–G04、X03、B05 |
| 8. 守卫透明同步/边界/全量回归 | 00-pre-state 1454 受保护旧文件 0 差异；3 个允许既有 editors/prism 文件实际变更；16 个守卫 runner 实际变更且各有 `ext_c04_scope` 3 文件实际变更；参考夹具 7、contracts 56、catalog SHA/104 行 0 变化；旧证据 0 变化；新增/修改仅授权范围；无 `__pycache__`/残留进程/提交推送 | `00-pre-state.json`、`09-boundary-guard-sync.json`、`10-final-check.txt` |

## 证据文件（15 个）

`00-pre-state.json`（修改前捕获：protectedTree 1454 个旧文件散列、allowedScopeOriginalHashes 3 文件、authorizedRegressionGuardOriginalHashes 16 runner、参考夹具 7、contracts 56 核对、catalog SHA `0ece6bac…`/104 行、C04 卡片、37 任务/DONE 32/TODO 5/current=EXT-C04/EXT-C04 TODO）；`01-env-and-files.txt`；`02-ext-c04-tests.json/.txt`；`03-c04-grouped.json`；`04-c04-xy-replicates.json`；`05-c04-mapping-pairing-reject.json`；`06-c04-snapshot-undo-errors.json`；`07-c04-unicode-boundary-static.json`；`08-c04-capabilities-external.json`；`09-boundary-guard-sync.json`（允许 scope、新散列与 16 守卫 runner 原/新散列、逐 runner prestate 交集、静态边界核验）；`10-final-check.txt`（A/B、全量套件、m1、arch、check 三模式、git/残留/进程与证据散列）；`ADR-17-prism-grouped-subcolumns.md`；`README.md`；`WORKLOG.md`。

## 未验、限制与交接

- 未验范围：真实 Prism 桌面分组/XY/重复值子列创建与拖拽、GUI/输入法/剪贴板、原生 `.pzfx/.pzf` 读写/导出、配对统计算法/数值与真实 Prism 对拍、其他未实现的 C05–C08 能力；未启动任何外部桌面软件/GUI，未下载/安装依赖，未读写真实用户工程/数据/配置。既有未验项（真实 Office/WPS/FlowJo/SPSS/Illustrator/Origin/ImageJ 桌面、Windows 实机、PLAN 26–30 性能门槛等）保持原状。
- 限制：`validate_paired_mapping()` 仅校验配对映射，不计算配对统计；`run_analysis(pairing=...)` 对齐返回 `paired_statistics_unverified` 是刻意不冒充；声明 `valueType` 为内部模型约定；未来任务若再改这些 runner/编辑器文件，须按先例记录原/新散列并透明更新守卫。
- 交接/独立复核：`tasks.json` EXT-C04 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-C04-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current=EXT-C04；37 任务，DONE 32、REVIEW 1、TODO 4）；`HANDOFF.md` 顶部追加条目；`STATUS.md` 已由 `check.py --sync` 重建。复核请按上方命令在全新临时目录串行运行，抽查 02–10、ADR-17、README/WORKLOG，重点核对配对拒绝不调用引擎/不改已有结果、声明类型与空 X 语义、守卫 16 runner 仅 `ext_c04_scope` 增量、prestate 1454/参考夹具 7/contracts 56/catalog 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/prism/layouts.py`、`tests/ext_c04/`、`tools/ext_c04/`、`docs/workstation/evidence/EXT-C04/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/prism/{__init__.py,README.md,session.py}`；按 `authorizedRegressionGuardOriginalHashes` 还原 16 个守卫 runner 原稿（等价移除 `ext_c04_scope`/`ext_c04_changed`/新详情与条件）；恢复 `tasks.json` EXT-C04 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部 EXT-C04 条目并运行 `check.py --sync`；旧证据/业务模块/契约/夹具未改，既有 `tests/prism` 50/0 与旧回归不受影响。
