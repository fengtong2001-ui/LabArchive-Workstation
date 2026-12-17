# EXT-A06-build-01 证据入口（Excel 透视表与关联图表 / A06 扩展）

工单：EXT-A06「Excel 透视表与关联图表（A06 扩展）」（phase EXT，role 表格，depends MOD-A/EXT-A04/GAP-01；scope「editors/grid、表格适配器（从 GAP-01 子卡 GAP-EXT-excel-A06-macos-arm64 立卡）」；accept「A06 通过：按组汇总，追加样本并刷新关联图；总数、分组标签和系列引用一致」；resume「在 editors/grid 增量实现按组汇总透视表、关联图表系列引用、追加样本后显式刷新与快照兼容（保持 A01–A04/Q05 既有断言与 tests/grid 56/0、tests/ext_c04 20/0）」）。
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-A06-build-01）。

路线：在既有 `editors/grid/` 增量实现 A06 内部无头范围：新增 `editors/grid/pivot.py`（规范化/按组汇总/totals/摘要/图表系列引用/stale 标记/能力与外部未验报告）；最小修改 `workbook.py`（可选 `pivots`/`charts` 快照键，旧无 pivot 快照逐字段兼容）、`editor.py`（`create_pivot`/`get_pivot`/`list_pivots`/`create_chart`/`get_chart`/`list_charts`/`append_pivot_samples`/`refresh_pivot`/`refresh_chart`，`_commit_workbook` 源数据变更 stale 标记，noChange ApplyResult 信封）、`README.md`。既有 `editors/grid/{__init__,address,envelope,formula,hub,views}.py`、`adapters/grid_formats`、16 个既有守卫 runner（demo01…wps）、既有 `tests/grid`/`tools/grid`/`tests/ext_a04`/`tools/ext_a04` 断言与 `tests/ext_c04`/`tests/ext_c06` 行为断言/ID/计数、契约/夹具/旧证据/其余 38 项任务未改；仅透明同步 2 个历史守卫 runner（`tools/ext_c04`、`tools/ext_c06`）的 `ext_a06_scope` 守卫豁免段。设计、公式/排序/标签/错误 reason 与守卫简化说明见 [ADR-19-grid-pivot-chart.md](ADR-19-grid-pivot-chart.md)，施工/自测失败与修正见 [WORKLOG.md](WORKLOG.md)。纯标准库/公开 API，无新依赖/下载/安装/网络/GUI/Excel/WPS/外部桌面软件；不读写真实用户工作簿/配置。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a06/run_tests.py --workdir "$TMP/w-a06" --out-dir "$TMP/o-a06"       # 预期 23/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"        # 56/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a04/run_tests.py --workdir "$TMP/w-ea" --out-dir "$TMP/o-ea"         # 20/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/prism/run_tests.py --workdir "$TMP/w-prism" --out-dir "$TMP/o-prism"     # 50/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c04/run_tests.py --workdir "$TMP/w-c04" --out-dir "$TMP/o-c04"       # 25/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c06/run_tests.py --workdir "$TMP/w-c06" --out-dir "$TMP/o-c06"       # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/contracts/run_tests.py --out-dir "$TMP/o-contracts"                      # 97/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/links/run_tests.py --out-dir "$TMP/o-links"                              # 25/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/shell/run_tests.py --workdir "$TMP/w-shell" --out-dir "$TMP/o-shell"     # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/store/run_tests.py --workdir "$TMP/w-store" --out-dir "$TMP/o-store"     # 27/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/w-m1" --out-dir "$TMP/o-m1"                 # 6/6, 215 断言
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

前置：`构建/imagej/`（隔离 JRE/JAR/helper 资产）保持存在（仅既有 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。EXT-A06 未下载/安装依赖、未联网、未启动任何 GUI/Excel/WPS/Office/外部桌面软件、未读写真实用户工作簿/数据/配置；合成数据只在全新内存/临时 `--workdir`，测试输出只写全新 `--out-dir`。

## 交付位置与验收映射

- 扩展实现：`editors/grid/pivot.py`（新增）、`editors/grid/workbook.py`、`editors/grid/editor.py`、`editors/grid/README.md`；`editors/grid/{__init__,address,envelope,formula,hub,views}.py`、`adapters/grid_formats` 未改（prestate 受保护 0 差异）。
- 测试：`tests/ext_a06/run_tests.py`（仅标准库薄入口）+ `tests/ext_a06/README.md`；`tools/ext_a06/run_ext_a06_tests.py`（23 断言：B01–B05、P01–P05、C01–C03、R01–R03、S01–S03、U01–U02、A01–A02）+ `tools/ext_a06/README.md`。
- 守卫透明同步：16 个既有守卫 runner（demo01…wps）保持未改且相对各自历史 prestate 0 差异（`ext_a04_scope` 已覆盖并验证 grid3 实际变更）。2 个历史守卫 runner `tools/ext_c04/run_ext_c04_tests.py`、`tools/ext_c06/run_ext_c06_tests.py` 的 B03 也把 grid3（C06 还含 ext_c04 runner）列为历史 prestate 受保护文件，故仅在两者 B03 守卫豁免段新增 `ext_a06_scope`：要求这些授权文件相对各自历史 prestate 实际变更，其余受保护旧文件仍 0 差异，不改行为断言/检查 ID/计数。2 个 runner 的原 pre-edit 散列存于 `00-pre-state.json` `authorizedRegressionGuardOriginalHashes`（`prestateCorrection` 说明从初始 1510 捕获中移出并更正 `protectedTreeFileCount=1508`），新散列/变更记录在 `09-boundary-guard.json`、`10-final-check.txt`、`01-env-and-files.txt`。
- 交接：`tasks.json` EXT-A06 置 REVIEW（owner 我、evidence 15 项、reviewer/blocker 空、current 保持 EXT-A06；39 任务，DONE 34、REVIEW 1、TODO 4；其余 38 项任务未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 1. 按组汇总透视表（多键、sum/count、标签/顺序/总计/公式缓存/非数值规则） | 主数据 2 键 3 组：标签 `Apple \| East` 等按类型排序；`sum` 忽略文本 `0007`/空/非数值并记录 numeric/ignored；公式缓存数值计入 sum；`count`=每组贡献行数；grand sum 13 = 分组 sum 10-2+5，grand count 5 = 分组 count 之和；AA 多字母、混合类型键排序 `-1 < 2 < date < "10" < TRUE < (empty)`、负值/浮点/NaN·Inf 忽略、空源/无关列 `empty_pivot_source`；类型化分组标签精确保持 | `03-a06-pivot-group-totals.json`、P01–P03、U01–U02 |
| 2. 透视定义校验/幂等/并存/查询 | 同名同 spec `noChange=True` 同 ID 不改版本/撤销栈；同名校验不同 spec `duplicate_pivot_name`；非法名/空 group_by/重复列/非法列/空 values/非法聚合/非法标签/重复标签/重复 spec/坏 sheet 全部 PACT 错误且原子；多 pivot 并存 `pivot-0001…`/显式自定义 ID/重复 ID 拒绝；list/get 查询 | `03-a06-pivot-group-totals.json`、P04–P05 |
| 3. 关联图表系列引用一致与校验 | 系列按 `valueColumn/aggregate`、`valueId` 引用，`seriesId`/label 稳定；`categories`/`categoryGroupLabels`/`series[].values`/`total`/`totals.rowCount` 与 pivot 分组/总计逐项一致；默认 `series=None` 引用全部聚合列；`chartId`/名称唯一、同名同 spec 幂等、空系列/非法类型/未知值/歧义/重复 seriesId/坏 label 等全部稳定错误且原子；多图并存/查询/refresh_chart | `04-a06-chart-series-refs.json`、C01–C03 |
| 4. 追加样本 → stale → 显式刷新 | `append_pivot_samples` 追加新行（返回 appendedRows）或任何既有单元格编辑使 pivot/chart `stale=true, refreshStatus=stale, staleReason=...`，旧 groups/categories/values/totals/digest 保留；`refresh_pivot` 重算分组/总计/计数/标签/摘要，同步全部关联 chart 的 categories/values/totals/sourceDigest 且系列 `source` 引用/ID 保持不变；新组按排序插入（Apricot 位于 Apple/Banana 间）；重复刷新幂等 `noChange=True`；刷新记录 previous/current source/summary digests、refreshCount、chart lastRefresh；独立相同操作序列 JSON 逐字段一致；无效 append/refresh 错误原子 | `05-a06-append-refresh-stale.json`、R01–R03、U02 |
| 5. 快照可选键/旧形状/重开/撤销/错误 Schema | 无 pivot/chart 快照精确 `schema/displayName/sheets` 旧形状；有 pivot 仅追加 `pivots`，有 chart 再追加 `charts`；重开保留全部记录/stale/摘要/系列引用并可继续刷新；创建/追加/刷新/刷新图表入撤销栈，逐次 undo/redo 恢复精确快照（含 stale/fresh/旧值切换）；失败操作不改快照/revision/历史；ApplyResult（含 noChange/redo）、UndoResult、ErrorResponse 全部 PACT Schema 合法（测试 92+ 记录错误） | `06-a06-snapshot-undo-errors.json`、S01–S03、B05 |
| 6. Unicode/边界/能力/外部未验/守卫静态 | `0007` 文本 vs 数字 7、日期/布尔/null 标签、中文/Unicode 分组与聚合标签、数字 1 与文本 "1" 标签碰撞确定性 `#1/#2` 去重；长名/自定义 ID/非有限数值忽略/浮点总计；A06 能力 8 项 summary supported=4/limited=1/unsupported=1/unverified_external=2 + 外部报告 `verified=false` 全 features false；静态扫描 editors/grid 仅标准库+同目录导入/无禁用 token/文件系统导入，薄入口标准库；prestate 1508 个其余受保护旧文件/16 既有守卫 0 变化、2 历史守卫仅守卫豁免段透明同步且原/新散列留档、参考夹具 7/contracts 56/catalog 104 行 0 变化 | `07-a06-unicode-boundary-static.json`、`08-a06-capabilities-external.json`、`09-boundary-guard.json`、`10-final-check.txt`、U01–U02、A01–A02、B03–B05 |

## 证据文件（15 个）

`00-pre-state.json`（改代码前捕获初始 1510 个旧文件散列；识别 2 个历史守卫交叉保护后、在编辑守卫前将 `tools/ext_c04/run_ext_c04_tests.py`/`tools/ext_c06/run_ext_c06_tests.py` 原散列移入 `authorizedRegressionGuardOriginalHashes` 并记 `prestateCorrection`，其余 protectedTree 1508 个旧文件散列、allowedScopeOriginalHashes 3 文件、16 既有守卫未改说明、参考夹具 7、contracts 56 核对、catalog SHA `0ece6bac…`/104 行、A06 子卡、39 任务/DONE 34/TODO 5/current=EXT-A06/EXT-A06 TODO）；`01-env-and-files.txt`；`02-ext-a06-tests.json/.txt`；`03-a06-pivot-group-totals.json`；`04-a06-chart-series-refs.json`；`05-a06-append-refresh-stale.json`；`06-a06-snapshot-undo-errors.json`；`07-a06-unicode-boundary-static.json`；`08-a06-capabilities-external.json`；`09-boundary-guard.json`；`10-final-check.txt`（A/B、全部既有套件、m1、arch、check 三模式、git/残留/进程、边界与证据散列）；`ADR-19-grid-pivot-chart.md`；`README.md`；`WORKLOG.md`。

## 未验、限制与交接

- 未验范围：真实 Excel/WPS 桌面透视表/PivotChart 创建与追加刷新对拍、自动重算/刷新、原生 PivotTable/PivotChart 对象/Slicer、真实工作簿读写、GUI/快捷键/拖拽/渲染/导出/打印/目视验收；未启动任何外部桌面软件/GUI，未下载/安装依赖，未读写真实用户工作簿/数据/配置。既有未验项（真实 Office/WPS/FlowJo/SPSS/Illustrator/Origin/ImageJ 桌面、Windows 实机、PLAN 26–30 性能门槛等）保持原状。
- 限制：A06 仅内部无头行记录单级分组、sum/count、显式刷新；不检测表头/命名表/多区域/合并单元格/多级列/计算字段/筛选后可见行/自动刷新；`count` 定义=每组贡献行；`sum` 只累加有限数值、非数值/空/NaN/Inf 忽略计数；pivot/chart 为纯 JSON，chart 无真实渲染；`refresh_pivot`/`refresh_chart` 只更新当前会话状态，不触碰磁盘。
- 交接/独立复核：`tasks.json` EXT-A06 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-A06-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current=EXT-A06；39 任务，DONE 34、REVIEW 1、TODO 4）；`HANDOFF.md` 顶部追加条目；`STATUS.md` 已由 `check.py --sync` 重建。复核请按上方命令在全新临时目录串行运行，抽查 02–10、ADR-19、README/WORKLOG；重点核对分组标签/类型/排序/总计恒等（sum 分组和=总计、count 分组和=有效行、标签/系列逐项一致）、stale 时旧值保留与显式 refresh 新旧摘要/引用保持不变、快照可选键与旧形状/undo-redo/错误原子、16 既有守卫零修改、2 历史守卫仅 `ext_a06_scope` 透明同步且原/新散列留档、prestate 1508 其余受保护旧文件/夹具 7/contracts 56/catalog 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/grid/pivot.py`、`tests/ext_a06/`、`tools/ext_a06/`、`docs/workstation/evidence/EXT-A06/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/grid/{README.md,editor.py,workbook.py}`，按 `authorizedRegressionGuardOriginalHashes` 还原 `tools/ext_c04/run_ext_c04_tests.py`、`tools/ext_c06/run_ext_c06_tests.py`；恢复 `tasks.json` EXT-A06 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「在 editors/grid 增量实现按组汇总透视表、关联图表系列引用、追加样本后显式刷新与快照兼容（保持 A01–A04/Q05 既有断言与 tests/grid 56/0、tests/ext_c04 20/0）」），删除 `HANDOFF.md` 顶部 EXT-A06 条目并运行 `check.py --sync`；16 既有守卫/旧证据/业务/契约/夹具未改，2 同步守卫按原散列还原，既有 `tests/grid` 56/0、`tests/ext_a04` 20/0、`tests/ext_c04` 25/0、`tests/ext_c06` 23/0 不受影响。
