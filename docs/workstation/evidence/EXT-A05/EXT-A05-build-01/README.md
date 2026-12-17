# EXT-A05-build-01 证据入口（Excel 样式、冻结窗格与分页打印 / A05 扩展）

工单：EXT-A05「Excel 样式、冻结窗格与分页打印（A05 扩展）」（phase EXT，role 表格，depends MOD-A/EXT-A04/EXT-A06/GAP-01；scope「editors/grid、样式与打印视图模型（从 GAP-01 子卡 GAP-EXT-excel-A05-macos-arm64 立卡）」；accept「A05 通过：调整边框、数值格式、冻结窗格及分页；重开后样式、视图与打印区域一致」；resume「在 editors/grid 增量实现单元格边框/数值格式、冻结窗格、分页与打印区域/打印设置模型及快照兼容（保持 A01–A04/A06/Q05 与 tests/grid 56/0、tests/ext_a04 20/0、tests/ext_a06 23/0）」）。
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-A05-build-01）。

路线：在既有 `editors/grid/` 增量实现 A05 内部无头范围：新增 `editors/grid/style.py`（纯模型：边框/有效边框/范围应用、有限数值格式与确定性显示、冻结窗格/页面设置/分页符/打印计划、快照校验与序列化、A05 能力与外部未验报告）；最小修改 `editors/grid/{workbook.py,editor.py,README.md}`。既有 `editors/grid/{__init__,address,envelope,formula,hub,views,pivot}.py`、`adapters/grid_formats`、`workers/`、16 个既有主守卫 runner、C04/C06/A06 守卫 runner、既有 tests/grid/ext_a04/ext_a06/prism/ext_c04/ext_c06 行为断言、契约/夹具/旧证据/其他 40 任务未改；仅按先例在 `tools/ext_c05/run_ext_c05_tests.py` 的 B03 守卫豁免段透明新增 `ext_a05_scope`（不改 C05 断言 ID/计数 24）。设计、公式、格式/打印语义/守卫与回退见 [ADR-21-grid-style-print.md](ADR-21-grid-style-print.md)，施工/自测失败与修正见 [WORKLOG.md](WORKLOG.md)。纯标准库/公开 API，无第三方库/下载/安装/联网/GUI/Excel/WPS/Office/真实打印设备/外部桌面软件；不读写真实用户工作簿/配置。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a05/run_tests.py --workdir "$TMP/w-a05" --out-dir "$TMP/o-a05"       # 23/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/grid/run_tests.py --workdir "$TMP/w-grid" --out-dir "$TMP/o-grid"        # 56/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a04/run_tests.py --workdir "$TMP/w-ea" --out-dir "$TMP/o-ea"         # 20/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_a06/run_tests.py --workdir "$TMP/w-a06" --out-dir "$TMP/o-a06"       # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/prism/run_tests.py --workdir "$TMP/w-prism" --out-dir "$TMP/o-prism"     # 50/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c04/run_tests.py --workdir "$TMP/w-c04" --out-dir "$TMP/o-c04"       # 25/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c05/run_tests.py --workdir "$TMP/w-c05" --out-dir "$TMP/o-c05"       # 24/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c06/run_tests.py --workdir "$TMP/w-c06" --out-dir "$TMP/o-c06"       # 23/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/contracts/run_tests.py --out-dir "$TMP/o-contracts"                      # 97/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/links/run_tests.py --out-dir "$TMP/o-links"                              # 25/0（仅 --out-dir）
PYTHONDONTWRITEBYTECODE=1 python3 tests/shell/run_tests.py --workdir "$TMP/w-shell" --out-dir "$TMP/o-shell"     # 46/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/store/run_tests.py --workdir "$TMP/w-store" --out-dir "$TMP/o-store"     # 27/0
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
PYTHONDONTWRITEBYTECODE=1 python3 tests/m1/run_m1.py --workdir "$TMP/w-m1" --out-dir "$TMP/o-m1"                 # 6/6, 215 断言
PYTHONDONTWRITEBYTECODE=1 python3 tools/arch/check_deps.py                                                       # 0 违规
PYTHONDONTWRITEBYTECODE=1 python3 docs/workstation/check.py --sync && python3 docs/workstation/check.py && python3 docs/workstation/check.py --baseline
```

前置：`构建/imagej/`（隔离 JRE/JAR/helper 资产）保持存在（仅既有 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。EXT-A05 未下载/安装依赖、未联网、未启动任何 GUI/Excel/WPS/Office/真实打印设备/外部桌面软件、未读写真实用户工作簿/配置；合成数据只在全新内存/临时 `--workdir`，测试输出只写全新 `--out-dir`。

## 交付位置与验收映射

- 扩展实现：`editors/grid/style.py`（新增）、`editors/grid/workbook.py`、`editors/grid/editor.py`、`editors/grid/README.md`；`editors/grid/{__init__,address,envelope,formula,hub,views,pivot}.py`、`adapters/grid_formats`、`workers/` 未改（prestate 受保护 0 差异）。
- 测试：`tests/ext_a05/run_tests.py`（仅标准库薄入口）+ `tests/ext_a05/README.md`；`tools/ext_a05/run_ext_a05_tests.py`（23 断言：B01–B05、S01–S02、F01–F03、Z01–Z02、P01–P04、R01–R02、U01–U02、A01–A02、E01）+ `tools/ext_a05/README.md`。
- 守卫透明同步：16 个既有主守卫 runner 及 C04/C06/A06 守卫未改且相对各自历史 prestate 0 差异（`ext_a04_scope` 已覆盖 grid3 并验证变更；A06 守卫允许 grid3 继续变更）；`tools/ext_c05/run_ext_c05_tests.py` 的 C05 prestate 也保护 grid3，仅在其 B03 守卫豁免段新增 `ext_a05_scope`（=3 个 grid 文件），要求 3 文件相对 C05 prestate 实际变更、其余 C05 prestate 受保护旧文件 0 差异，不改 C05 断言 ID/计数 24；原 pre-edit 散列 `72fdbd5f…` 在 `00-pre-state.json` `authorizedRegressionGuardOriginalHashes`，新散列/变更记录在 `09-boundary-guard.json`、`10-final-check.txt`、`01-env-and-files.txt`；C05 旧 prestate/旧证据未改。
- 交接：`tasks.json` EXT-A05 置 REVIEW（owner 我、evidence 15 项、reviewer/blocker 空、current 保持 EXT-A05；41 任务，DONE 36、REVIEW 1、TODO 4；其余 40 项任务未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 1. 边框（四边独立/样式/颜色/范围/部分边/清除/查询） | `set_border` 支持 7 样式、`#RRGGBB` 大写规范化/默认 `#000000`、`all`/`outline`/单边/边列表、单格/矩形/多字母列；A1:B2 全 thin 红→top/left thick 黑保留 bottom/right thin 红→A1 outline double 浅蓝→clear top 保留 left；3×3 outline 只改外沿 8 格角/边，中心 B2 保持 thin 黑；清除全部后 `styles` 键消失；非法 style/color/edges/重复边/空/格式错/反序/越界/超 20000 格/未知 sheet/非法 cell 全部 PACT 错误且原子；相邻格边独立互不镜像 | `03-a05-borders-numberformat.json`、S01–S02 |
| 2. 数值格式（有限码/四舍五入/千分位/百分比/科学计数/类型规则/公式缓存） | 47 项矩阵 0 差异：`2.5→"3"`、`-2.5→"-3"`、`2.675→"2.67"`（精确二进制）、`1234.567 @ #,##0.00→"1,234.57"`、`0.1234 @ 0.0%→"12.3%"`、`0.125 @ 0.0%→"12.5%"`、`999.999 @ 0.00E+00→"1.00E+03"`、`0.0001234→"1.23E-04"`、`-0.001 @ 0.00→"0.00"`、`"0007"` 保持文本、布尔 TRUE/FALSE、日期原文、错误 `#DIV/0!` 原文、null `""`、NaN/Inf `#NUM!`；公式 `=A1*A2` 缓存 6→7.665 显示 `"6.00"→"7.67"`、科学 `"7.67E+00"`，字符串公式 `="0007"` 保持 `"0007"`，错误公式 `#VALUE!` 保持；空单元格设 `0%` 后写 0.125 显示 `"13%"` 且原值 0.125/type number 不变；清除恢复 General 并移除 `styles` 键；非法码/范围/未知 sheet 原子错误 | `03-a05-borders-numberformat.json`、F01–F03 |
| 3. 冻结窗格（组合/记录/上限/只读/错误） | 默认 (0,0) `A1`/frozen false；`(1,2)→C2` frozenRows `[1]` frozenCols `["A","B"]`；`(0,2)→C1`；`(2,0)→A3`；`(1,1)→B2`；边界 `(10000,500)` 接受、`10001`/`501` 明确 out-of-range；负/bool/float/string/未知 sheet 全部稳定错误且原子；重复设同值 `noChange=True` 合法 ApplyResult 不改 revision/撤销栈；清除后 `printView` 键消失恢复旧形状；冻结/样式/打印视图操作不改单元格/公式、不使既有 pivot/chart stale；撤销/重做恢复视图与样式 | `04-a05-freeze-panes.json`、Z01–Z02 |
| 4. 打印区域/页面设置/分页符/分页计划 | 打印区域规范矩形/反序/越界/超 20000 格/未知 sheet 校验；默认 setup 20×8 portrait，landscape 10×4、部分更新 5×4、reset 回默认；分页符正 int/非 bool/不重复/区域内严格 `start<break<=end`，部分更新保留另一轴，清空；区域冲突/break 越界/重复/打印区域与既有 break 冲突/清除区域冲突稳定错误且不改状态；分页计划：空表 0 页 null；显式 A1:D10 按 5 行×2 列→4 页 ranges `A1:B5,C1:D5,A6:B10,C6:D10`、usedRanges `A1,C2,B6,D10`；小于一页 1 页 A1:C3 used A2；5×7 按 3×2 →9 页末页 E7；显式 breaks 优先产生 12 页且 rowBands/colBands 精确；无显式区域自动 A1:D20 source auto_used_range 4 页 used `A1,null,null,D20`；恰好 1000 页接受，1050 页返回 `print_page_limit_exceeded` 原子错误；计划只读且 `sourceDigest` 随值/边框/格式变化、重复调用/重开一致 | `05-a05-print-area-pagination.json`、P01–P04 |
| 5. 快照/重开/旧形状/撤销/错误兼容 | 无 A05 状态旧 `grid.workbook.v1` 顶层精确 `schema/displayName/sheets`；仅样式→加 `styles`；仅冻结→加 `printView`；综合样式+打印→精确加两键；重开逐字段相同（样式/边框/数值格式/格式化文本/冻结/打印区域/设置/分页符/分页计划），重开后改值公式显示实时更新；清空所有 A05 状态恢复旧形状；非法 `styles`/`printView` 结构/样式/格式/设置/冻结/未知字段由 `Workbook.from_snapshot` 抛 `ValueError`；6 步边框→格式→冻结→打印区域→页面设置→分页符全部事务 ApplyResult→撤销 6 步 UndoResult 快照精确回退→重做 6 步 ApplyResult 精确恢复→空栈撤销/重做错误；63 条记录错误（3 code/26 reason）全部 PACT ErrorResponse Schema 合法、JSON `allow_nan=False`、全部原子检查 64 项通过 | `06-a05-snapshot-reopen-undo-errors.json`、R01–R02、E01、B05 |
| 6. 既有功能兼容/Unicode/大范围/守卫/能力 | 筛选隐藏行 3–6 不改样式/冻结/pivot 新鲜，清除后恢复；排序 C 降序 `[10,7,5,2]` 不移动地址绑定格式（C1 仍 `10.00`）、行 6 公式 `=SUM(C1:C4)` 仍 24、pivot/chart 正确标 stale，撤销恢复值/公式/pivot/chart 新鲜与样式/打印视图；Unicode sheet `数据表` 边框/格式/冻结/打印区域/分页计划/重开一致（`1,234.50`、`中文 0007`、`-0.13`、`B2`、4 页）；100×100=10000 格边框接受并全部持久化，AA1:AB2 多字母格式，最大单元格 `XFD1048576` 接受，20200 格 `range_too_large`/反序 `reversed_range` 原子拒绝；A05 能力 8 项 summary 4/1/1/2、profile/task/A05/gapCard 正确；外部报告 `verified=false` 全 8 features false、声明未下载/安装/启动 Excel/WPS/GUI/打印机；静态扫描 10 个 grid py 仅标准库白名单+同目录相对导入/无禁用 token/无文件系统导入，薄入口标准库 | `07-a05-unicode-boundary-static.json`、`08-a05-capabilities-external.json`、`09-boundary-guard.json`、U01–U02、A01–A02、B04 |
| 7. 守卫/边界/全量回归 | prestate 1549 个其余受保护旧文件 0 差异（含 16 主守卫、C04/C06/A06 守卫、adapters/grid_formats、workers、旧证据）；3 个允许 grid 文件实际变更；ext_c05 守卫原散列 `72fdbd5f…` 留档 00、新散列留档 09/10/01、仅 B03 新增 `ext_a05_scope`，C05 24/0；夹具 7/contracts 56/catalog SHA `0ece6bac…` 104 行 0 变化；全量套件/m1/arch/check 三模式见 `10-final-check.txt` | `00-pre-state.json`、`09-boundary-guard.json`、`10-final-check.txt` |

## 证据文件（15 个）

`00-pre-state.json`（改代码/守卫前捕获：protectedTree 1549 个旧文件散列（排除任务文档、`evidence/EXT-A05`、3 个允许 grid 文件、1 个授权守卫 `tools/ext_c05/run_ext_c05_tests.py`）、allowedScopeOriginalHashes 3 文件、authorizedRegressionGuardOriginalHashes 1 守卫原散列、参考夹具 7、contracts 56 核对、catalog SHA `0ece6bac…`/104 行、A05 子卡、41 任务/DONE 36/TODO 5/current=EXT-A05/EXT-A05 TODO、新路径 existenceBefore false）；`01-env-and-files.txt`；`02-ext-a05-tests.json/.txt`；`03-a05-borders-numberformat.json`；`04-a05-freeze-panes.json`；`05-a05-print-area-pagination.json`；`06-a05-snapshot-reopen-undo-errors.json`；`07-a05-unicode-boundary-static.json`；`08-a05-capabilities-external.json`；`09-boundary-guard.json`；`10-final-check.txt`（A/B、全部既有套件、m1、arch、check 三模式、git/残留/进程、边界与证据散列）；`ADR-21-grid-style-print.md`；`README.md`；`WORKLOG.md`。

## 未验、限制与交接

- 未验范围：真实 Microsoft Excel/WPS 桌面重开样式/冻结窗格/打印区域/页面设置/分页符对拍、真实 xlsx 样式/冻结/打印元数据写盘、真实打印机输出/纸张边距/页眉页脚/缩放/打印预览/GUI/输入法/目视验收；未启动任何 GUI/Excel/WPS/Office/打印机/外部桌面软件，未下载/安装依赖，未读写真实用户工作簿/配置。既有未验项（真实 Office/WPS/Prism/SPSS/FlowJo/Illustrator/Origin/ImageJ 桌面、Windows 实机、PLAN 26–30 性能门槛等）保持原状。
- 限制：仅内部无头样式/数值格式/冻结/打印计划模型；有限数值格式 11 码、精确半远离零舍入；无字体/填充/对齐/换行/合并/主题/条件格式/富文本/图表打印；打印计划为确定逻辑行列分页（无纸张/打印机度量）；样式按物理地址绑定不随排序/粘贴/填充移动；`adapters/grid_formats` 未改且不会写样式/冻结/打印元数据（显式限制，不冒充）。
- 交接/独立复核：`tasks.json` EXT-A05 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-A05-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current=EXT-A05；41 任务，DONE 36、REVIEW 1、TODO 4）；`HANDOFF.md` 顶部追加条目；`STATUS.md` 已由 `check.py --sync` 重建。复核请按上方命令在全新临时目录串行运行，抽查 02–10、ADR-21、README/WORKLOG；重点核对边框/数值格式矩阵与精确舍入、公式缓存显示、冻结上限/只读、打印区域/分页符/分页优先与边界、旧/新快照形状与重开、撤销/重做/错误原子、既有筛选/排序/透视/图表兼容、ext_c05 守卫仅 `ext_a05_scope` 透明同步且 prestate 1549/夹具 7/contracts 56/catalog 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/grid/style.py`、`tests/ext_a05/`、`tools/ext_a05/`、`docs/workstation/evidence/EXT-A05/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/grid/{README.md,editor.py,workbook.py}`，按 `authorizedRegressionGuardOriginalHashes` 还原 `tools/ext_c05/run_ext_c05_tests.py`；恢复 `tasks.json` EXT-A05 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部 EXT-A05 条目并运行 `check.py --sync`；16 既有主守卫/旧证据/业务/契约/夹具未改，既有 `tests/grid` 56/0、`tests/ext_a04` 20/0、`tests/ext_a06` 23/0、`tests/ext_c05` 24/0 不受影响。
