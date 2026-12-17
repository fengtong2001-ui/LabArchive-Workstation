# EXT-A04-build-01 证据入口（Excel 筛选与多列排序 / A04 扩展）

工单：EXT-A04「Excel 筛选与多列排序（A04 扩展）」（phase EXT，role 表格，depends MOD-A/GAP-01；来源 GAP-01 子卡 `GAP-EXT-excel-A04-macos-arm64`；scope「editors/grid、表格适配器」；accept「A04 通过：隐藏部分行后按多列排序，整行记录的身份与公式跟随，筛选可清除」；resume「实现隐藏部分行后的多列稳定排序与筛选清除，保持整行身份/公式引用/既有 A01–A03 与 Q05 回归」）
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-A04-build-01）。

路线：在既有 `editors/grid/` 增量实现无头 Excel 风格 A04 筛选与多列稳定排序扩展（不改既有 `tests/grid`/`tools/grid` 断言与 `adapters/grid_formats`；不新建存储层、不改 `contracts/`/其他模块/`demo/`/`catalog.tsv`/任务表其他 34 项）：新增 `editors/grid/views.py`（列/操作符/值/排序键校验、类型语义、稳定排序键、A04 能力差异与外部未验报告）；`workbook.py` 增加可选 `rowIdentities`/`viewState`（仅扩展操作后写入，旧无扩展 `grid.workbook.v1` 快照保持原顶层形状）；`editor.py` 增加 `apply_filter/clear_filter/get_filter/visible_row_ids/hidden_row_ids/row_identity_map/row_records/sort_rows`，复用既有 `_commit_workbook` 事务/PACT 信封、`translate_formula`、Workbook 重算与 `GridLinkHub` 协调外部引用。设计与完整语义见 [ADR-15-grid-filter-sort.md](ADR-15-grid-filter-sort.md)，施工/自测修正见 [WORKLOG.md](WORKLOG.md)。

## 复验命令（仓库根，全新空 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a04/run_tests.py --workdir "$TMP/work-ext" --out-dir "$TMP/out-ext"
# 预期 exit 0；SUMMARY EXT-A04 pass=20 fail=0 contractVersion=1.0.0
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/work-grid" --out-dir "$TMP/out-grid"
# 预期 exit 0；SUMMARY MOD-A pass=56 fail=0 contractVersion=1.0.0（既有断言未改）
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/work-m1" --out-dir "$TMP/out-m1"
# 预期 6/6、215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tests/document/run_tests.py --workdir "$TMP/w-doc" --out-dir "$TMP/o-doc"
PYTHONDONTWRITEBYTECODE=1 python3 tests/slides/run_tests.py --workdir "$TMP/w-sl" --out-dir "$TMP/o-sl"
PYTHONDONTWRITEBYTECODE=1 python3 tests/image/run_tests.py --workdir "$TMP/w-img" --out-dir "$TMP/o-img"
PYTHONDONTWRITEBYTECODE=1 python3 tests/wps/run_tests.py --workdir "$TMP/w-wps" --out-dir "$TMP/o-wps"
PYTHONDONTWRITEBYTECODE=1 python3 tests/references/run_tests.py --workdir "$TMP/w-ref" --out-dir "$TMP/o-ref"
PYTHONDONTWRITEBYTECODE=1 python3 tests/plots/run_tests.py --workdir "$TMP/w-plots" --out-dir "$TMP/o-plots"
PYTHONDONTWRITEBYTECODE=1 python3 tests/events/run_tests.py --workdir "$TMP/w-events" --out-dir "$TMP/o-events"
PYTHONDONTWRITEBYTECODE=1 python3 tests/statistics/run_tests.py --workdir "$TMP/w-stats" --out-dir "$TMP/o-stats"
PYTHONDONTWRITEBYTECODE=1 python3 tests/vector/run_tests.py --workdir "$TMP/w-vector" --out-dir "$TMP/o-vector"
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo01/run_tests.py --workdir "$TMP/w-d1" --out-dir "$TMP/o-d1"
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo02/run_tests.py --workdir "$TMP/w-d2" --out-dir "$TMP/o-d2"
PYTHONDONTWRITEBYTECODE=1 python3 tests/demo03/run_tests.py --workdir "$TMP/w-d3" --out-dir "$TMP/o-d3"
PYTHONDONTWRITEBYTECODE=1 python3 tests/migrate/run_tests.py --workdir "$TMP/w-mig" --out-dir "$TMP/o-mig"
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py
python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/imagej/`（隔离 JRE/JAR/helper 资产）须存在（仅 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。EXT-A04 仅内部无头范围：不启动任何 GUI/Office/Excel/WPS/LibreOffice 或外部桌面软件，不联网/下载/安装依赖/第三方库，不读写真实用户工作簿/配置；合成工作簿、STORE 沙盒与畸形/临时夹具只在全新 `--workdir` 生成，场景输出只在全新 `--out-dir` 生成。

## 交付位置

- 扩展实现：`editors/grid/views.py`（新增）、`editors/grid/workbook.py`、`editors/grid/editor.py`、`editors/grid/README.md`。既有 `editors/grid/{__init__,address,envelope,formula,hub}.py` 与 `adapters/grid_formats` 未改。
- 测试：`tests/ext_a04/run_tests.py`（仅标准库薄入口，无第一方导入）+ `tests/ext_a04/README.md`；`tools/ext_a04/run_ext_a04_tests.py`（20 断言：B01–B04、F01–F04、S01–S05、C01–C05、U01、A01）+ `tools/ext_a04/README.md`。
- 证据：本目录 14 文件（见下表）；交接 `tasks.json` 仅 EXT-A04 字段（REVIEW/owner/evidence 14 项/reviewer 空/current=EXT-A04，其余 34 项任务定义/依赖/状态未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

## 验收映射（A04 + 约束）

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 筛选：按条件/列/值隐藏部分行、不删底层行/值/公式/身份、可见/隐藏查询 | `apply_filter("B","eq","甲")` 隐藏行 2/4/6（`row-0002/0004/0006`），可见 1/3/5；快照前后所有单元格、公式缓存、行身份、选区均不变，行仍全部可访问；`visible_row_ids`/`hidden_row_ids`/`row_records` 精确；ApplyResult Schema 合法。16 个操作符/类型用例覆盖 eq/ne/lt/le/gt/ge/contains/in/not_in/is_empty/not_empty、文本 `0007`（`eq "0007"` 匹配行1、`eq 7` 不匹配且不转数字）、日期/布尔/公式缓存/空值语义。 | `03-a04-filter.json`、F01/F02、ADR-15 §2.1 |
| 筛选清除与错误原子性 | 清除后全部 6 行可见、隐藏为空、公式缓存/行身份/全部单元格与初始一致、ApplyResult Schema 合法，重复清除 `noChange=True/cleared=False`；激活筛选后非法筛选保持原筛选/快照/revision 不变；21 类非法筛选/排序与 5 类坏 sheet 查询均 PACT 1.0.0 `ErrorResponse` Schema 合法（稳定 reason：`invalid_filter_column/operator/value`、`empty_sort_keys`、`invalid_sort_keys/column/direction`、`sheet_not_found`），状态/选区/Sheet 集合不变。 | `03-a04-filter.json`、`05-a04-filter-sort-clear-snapshot-errors.json`、F03/F04、B03、ADR-15 §2.1/§2.4 |
| 隐藏部分行后按多列排序（asc/desc、稳定 tie-break） | 筛选 `F eq "keep"` 隐藏行 2/4 后，`sort_rows([C desc, A asc])`：可见槽位 1/3/5/6 依次为 `row-0003(C30,r3)`、`row-0006(C30,r6)`、`row-0005(C20,"0007")`、`row-0001(C20,r1)`；隐藏行 2/4 槽位与单元格逐字段不变；`rowMapping`/`visibleRowMapping`/`beforeRowIds`/`afterRowIds` 精确（如 `row-0001: 1→6`、`row-0003: 3→1`、`row-0006: 6→3`、`row-0005: 5→5`）。多趟稳定：`asc C`→`asc B`→`desc C` 相等键保留排序前物理顺序；空值 asc/desc 均最后；重复排序 fromRow==toRow 无丢失。 | `04-a04-multisort-identity-formula.json`、S01/S03、ADR-15 §2.2 |
| 整行记录身份与公式跟随、公式/外部引用语义 | 整行所有列随 `rowId` 一起移动：文本 `0007` 保持 text、日期保持 date、数字/布尔保持、公式文本与缓存随行；无拆行/丢行/重复（6 行 ID 各一次）。公式语义：相对行引用按 `toRow-fromRow` 平移并重算（如 `=C2*$B$1`→`=C4*$B$1`、`=C3+C4`→`=C2+C3`、`=C2+C3`→`=C4+C5`），`$` 锁定/绝对引用文本不变（`=$C$2+$B$1` 移动后缓存按物理 C2 重算 12→22），隐藏行 `=C2+C4` 重算 40→30；非法平移 `A1→A0` 返回 `invalid_ref` ErrorResponse 且快照/revision/undo 栈不变。真实 `LinkEngine`+`GridLinkHub`：绝对外部范围 `=SUM([ext-src.xlsx]Sheet1!$B$1:$B$6)` 移动后文本不变、缓存 210；相对 `=[ext-src.xlsx]Sheet1!B3` 随行平移为 `B2`、缓存 20、链接重连；源 B2 20→99 自动一次更新相对目标 99/绝对范围 289（`external_update_count` +2），再次 refresh `up_to_date` 不重复更新。 | `04-a04-multisort-identity-formula.json`、S02/S04/S05、ADR-15 §2.2–2.3 |
| 筛选+排序+清除策略/快照/撤销/交互 | 完整流程后清除：可见行保留排序后物理槽位、原隐藏行留在原槽位，6 行全部可见无丢失/重复（行身份物理顺序 `[row-0003,row-0002,row-0006,row-0004,row-0005,row-0001]`）、公式缓存正确（`H1..H6` 60/40/60/20/40/40）、`filter=None` 且 `sort/lastSort` 保留。筛选+排序快照含 `rowIdentities`/`viewState`，新会话重开 exact 相等且 filter/lastSort/查询一致；经既有 `ProjectStore` `persist_draft`/`resume_from_store` 保持同一视图状态且 `originalWriteEnabled=false`。filter→sort→clear 三次 undo 逐次恢复 exact 快照（含排序前/筛选前/初始旧格式），三次 redo 逐次重放，ApplyResult/UndoResult Schema 全部合法。排序后编辑可见行 `C1 30→50` 使 `H1` 60→100、filter/lastSort 保持，undo 编辑恢复 30/60 且视图状态保留。旧无扩展快照与排序后 xlsx 适配器导出/重开兼容（物理排序后整行/公式缓存/日期/布尔恢复）。 | `05-a04-filter-sort-clear-snapshot-errors.json`、`06-a04-unicode-boundary-static.json`、C01–C04、B04、A01、B01–B03、ADR-15 §2.1–2.4 |
| 字符/边界/能力差异/外部未验 | Unicode/casefold 排序（`0007 < Banana < banana < éclair < 苹果`）、中文 `contains`、日期排序、空值最后、多字母列 `AA` 筛选/排序、混合类型确定顺序 `number < date < text < boolean < error < empty`。A04 能力差异：`excel-filter-sort-v1` 7 项 `supported=4`、`limited_degradation=1`、`unsupported=1`、`unverified_external=1`；外部报告 `verified=false`，声明未启动 Excel/WPS/GUI、不读写真实工作簿/配置。静态边界：`editors/grid` 仅标准库+同目录导入、无文件系统/GUI/网络/第三方 token；薄入口仅标准库；prestate 1423 受保护旧文件/参考夹具 7/catalog 0 变化（另记录 `allowedScopeOriginalHashes` 3 个允许修改的 editors/grid 原稿散列与 `authorizedRegressionGuardOriginalHashes` 13 个既有回归 runner 的 B03 保护检查原稿散列）；`contracts/` 56 文件 0 差异；ARCH 0 违规；`tests/grid` 56/0 断言未改；全回归 exit 0。 | `06-a04-unicode-boundary-static.json`、`07-a04-capabilities-external.json`、`08-boundary-static.json`、`09-final-check.txt`、U01、C05、B01–B03、ADR-15 §2.5 |

## 关键结果、未验与交接

- `tests/ext_a04` **20/0 exit 0**（A/B 新 workdir/out-dir 去 `ranAt` 一致，03–07 五文件字节一致且无绝对临时路径）；`tests/grid` 56/0 exit 0（既有断言未改）；`tests/m1` 6/6、215 断言；既有全部回归（document/slides/image/wps/references/plots/events/statistics/vector/demo01/demo02/demo03/migrate）exit 0；arch 0 违规；check.py 三模式 0；prestate 1423 受保护旧文件/参考夹具 7/catalog 0 变化（另记录 `allowedScopeOriginalHashes` 3 个允许修改的 editors/grid 原稿散列与 `authorizedRegressionGuardOriginalHashes` 13 个既有回归 runner 的 B03 保护检查原稿散列）；无残留进程/`__pycache__`；无提交/推送。
- **未验**：真实 Microsoft Excel/WPS 桌面筛选排序对拍、GUI/窗口/快捷键/筛选下拉/打印/录屏；多条件/自动重筛选/命名表/表头检测/按颜色或自定义列表/自然排序未实现/未验；未启动任何外部桌面软件或 GUI，未读取/写入真实工作簿/配置。
- 交接：`tasks.json` EXT-A04 = REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-A04-build-01，2026-12-17），evidence 14 项，reviewer/blocker 空，current=EXT-A04；35 任务，DONE 30、REVIEW 1、TODO 4）；其余 34 项任务定义/依赖/状态未改；`HANDOFF.md` 顶部追加条目；`STATUS.md` 重建。独立复核请在新临时 workdir/out-dir 串行运行上方命令，抽查 03–09、ADR-15、README/WORKLOG，确认 `tests/grid` 56/0、`tests/ext_a04` 20/0、A/B 一致、prestate/参考夹具/contracts 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。回退：删除 `editors/grid/views.py`、`tests/ext_a04/`、`tools/ext_a04/`、`docs/workstation/evidence/EXT-A04/`，按 00-pre-state.json 的 `allowedScopeOriginalHashes` 还原 `editors/grid/{editor.py,workbook.py,README.md}`；恢复 `tasks.json` EXT-A04 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「实现隐藏部分行后的多列稳定排序与筛选清除，保持整行身份/公式引用/既有 A01–A03 与 Q05 回归」），删除 HANDOFF 顶部 EXT-A04 条目并运行 `check.py --sync`。
