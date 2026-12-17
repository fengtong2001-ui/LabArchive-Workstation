# EXT-C06-build-01 证据入口（Prism 多图布局与 SVG 导出 / C06 扩展）

工单：EXT-C06「Prism 多图布局与 SVG 导出（C06 扩展）」（phase EXT，role 统计，depends MOD-C/EXT-C04/GAP-01；scope「editors/prism、SVG 布局导出（从 GAP-01 子卡 GAP-EXT-prism-C06-macos-arm64 立卡）」；accept「C06 通过：组合多图、误差线、显著性标记，输出 SVG；坐标与误差定义一致，放大后矢量清晰」；resume「在 editors/prism 增量实现多图组合布局、误差线、显著性标记与确定性纯矢量 SVG 导出（保持 Column/Grouped/XY 与 C01–C04/Q01 回归与 tests/prism 50/0、tests/ext_c04 25/0）」）。
状态：**REVIEW，待独立复核；非 DONE。** 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（2026-12-17，工单 EXT-C06-build-01）。

路线：在既有 `editors/prism/` 增量实现 C06 内部无头范围：新增 `editors/prism/figure.py`（多图布局/来源绑定/显式对称·非对称及 Grouped SD/SEM 误差线/显著性括号/轴与像素几何/确定性纯矢量 SVG/能力 profile 与外部未验报告）；最小修改 `session.py`（`create_figure`/`figure_public`/`export_figure_svg`/`render_figure_svg`/`set_figure_title`/`set_panel_error_bars`/`set_panel_significance`、figure 撤销/重做与可选快照键）、`__init__.py`、`README.md`。既有 `graph.py`/`table.py`/`layouts.py`/`envelope.py`、`workers/stats`、既有 `tests/prism` 50 断言与 `tests/ext_c04` 25 断言、16 个守卫 runner、契约/夹具/旧证据/其余 37 项任务未改。设计、稳定错误、坐标公式与守卫简化说明见 [ADR-18-prism-figure-svg.md](ADR-18-prism-figure-svg.md)，施工/自测失败与修正见 [WORKLOG.md](WORKLOG.md)。纯标准库/公开 API，无新依赖/下载/安装/网络/GUI/Prism/Office/外部桌面软件；不读写真实用户数据/工程/配置。

## 复验命令（仓库根，全新 workdir/out-dir 串行）

```sh
TMP=$(mktemp -d)
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c06/run_tests.py --workdir "$TMP/w-c06" --out-dir "$TMP/o-c06"       # 预期 23/0 exit 0
PYTHONDONTWRITEBYTECODE=1 python3 tests/prism/run_tests.py --workdir "$TMP/w-prism" --out-dir "$TMP/o-prism"     # 50/0
PYTHONDONTWRITEBYTECODE=1 python3 tests/ext_c04/run_tests.py --workdir "$TMP/w-c04" --out-dir "$TMP/o-c04"       # 25/0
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

前置：`构建/imagej/`（隔离 JRE/JAR/helper 资产）保持存在（仅既有 `image`/`demo02` 回归使用）；缺失时如实失败，不伪造。EXT-C06 未下载/安装依赖、未联网、未启动任何 GUI/Prism/Office/外部桌面软件、未读写真实用户数据/工程/配置；合成数据只在全新内存/临时 `--workdir`，测试输出只写全新 `--out-dir`。

## 交付位置与验收映射

- 扩展实现：`editors/prism/figure.py`（新增）、`editors/prism/session.py`、`editors/prism/__init__.py`、`editors/prism/README.md`；既有 `graph.py`/`table.py`/`layouts.py`/`envelope.py`、`workers/stats` 未改（prestate 受保护 0 差异）。
- 测试：`tests/ext_c06/run_tests.py`（仅标准库薄入口）+ `tests/ext_c06/README.md`；`tools/ext_c06/run_ext_c06_tests.py`（23 断言：B01–B05、L01–L03、E01–E05、S01–S02、V01–V03、R01–R02、U01–U02、A01）+ `tools/ext_c06/README.md`。
- 守卫：无需修改任何守卫 runner；现有 16 个守卫 runner 的 `ext_c04_scope` 已允许并验证 3 个既有 `editors/prism/{__init__.py,README.md,session.py}` 相对各自历史 prestate 实际变更，C06 继续只改这 3 个既有文件 + 新增 `figure.py`/测试/工具/证据，protectedTree 1490 个旧文件（含 16 守卫 runner）0 差异。
- 交接：`tasks.json` EXT-C06 置 REVIEW（owner 我、evidence 15 项、reviewer/blocker 空、current 保持 EXT-C06；38 任务，DONE 33、REVIEW 1、TODO 4；其余 37 项任务未改）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。

| 要求 | 实测结果 | 证据 |
|---|---|---|
| 1. 多图组合布局（≥2 panel、grid/显式矩形、稳定 ID、位置/尺寸/顺序/来源绑定、坏布局拒绝） | `create_figure` 默认 2×1 grid：`figure-0001`、`panel-0001/0002`、精确 rect/plotRect/标题/顺序；显式 rect 模式；来源 explicit/Column/Grouped/XY（均值+samples+documentVersion/inputDigest 绑定）；panel 数/重复 ID/越界/重叠/过小/混用/未知 series/非有限值/空数据等均 PACT `validation_failed` 稳定 reason 且状态不变 | `03-c06-multipanel-layout.json`、L01–L03 |
| 2. 误差线定义与像素坐标一致（显式对称/非对称、Grouped SD/SEM） | 对称/非对称 explicit 数组与点级错误；Grouped 重复值子列样本 SD（分母 n-1）与 SEM（sd/sqrt(n)）公式/记录/实测值；负值/NaN/Inf/数量不符/未知 kind/非 Grouped 请求 SD·SEM/样本不足均稳定错误且不改状态；`topPx=yPx(y+errHigh)`、`bottomPx=yPx(y-errLow)`、点 `yPx`/x 与端帽 5px 一致 | `04-c06-errorbars-definition-coords.json`、E01–E05 |
| 3. 显著性标记（引用校验/括号线/端点短竖线/标签坐标一致） | 索引/pointId/label/sourceId 引用解析；span/顺序/非空/≤32 字校验；括号左右 x 等于引用点 `xPx`、水平括号/端点竖线/标签居中坐标记录且 SVG 一致；未知/歧义/越界/倒序/空标签/超长/缺失字段错误原子 | `05-c06-significance-markers.json`、S01–S02 |
| 4. 确定性纯矢量 SVG 导出（合法 XML、纯矢量、元数据、宽度等比缩放、重复字节一致） | 默认 960×520 与 1920、1440 导出：XML 合法、`xmlns`/width/height/viewBox/data-* + title/desc 元数据（error 定义、source documentVersion/inputDigest、axis/panels/significance 摘要）；标签仅 `svg/title/desc/g/rect/line/circle/text`；无 image/base64/外链/脚本/foreignObject；所有几何/线宽/字号按 scale 等比缩放；相同输入两次 `svgSha256` 一致；非法 width/未建 figure 错误；只读不改状态 | `06-c06-svg-vector-scale-determinism.json`、V01–V03 |
| 5. 快照/撤销/错误原子/兼容 | 无 figure 快照精确 13 键旧形状；有 figure 可选第 14 键；from_snapshot 重开 figure/导出 sha 一致；create/update title/errorbars/significance 入撤销栈逐次 undo/redo 恢复，撤销建图后 figure 为空、重做恢复；失败操作不入栈/不改 figure/数据版本/结果；表格数据/图/既有分析未受影响 | `07-c06-snapshot-undo-errors.json`、R01–R02、B05 |
| 6. Unicode/边界/能力/外部未验/守卫静态 | 中文/Unicode 标题/面板/点/显著性标签与 XML 特殊字符转义正确解析；12 panel 3×4 边界、13 拒绝、长标题/轴标签、yRange 合法/非法、NaN/Inf/bool/字符串 y 拒绝；C06 能力 8 项 summary supported 5/unsupported 1/unverified_external 2，外部报告 verified=false 全 false；静态扫描 editors/prism 仅标准库+同目录、无禁用 token/文件系统导入，薄入口标准库；prestate 1490 受保护旧文件/16 守卫/参考夹具 7/contracts 56/catalog SHA 0 变化 | `08-c06-unicode-boundary-static.json`、`09-c06-capabilities-external.json`、`10-final-check.txt`、U01–U02、A01、B03–B05 |

## 证据文件（15 个）

`00-pre-state.json`（修改前捕获：protectedTree 1490 个旧文件散列、allowedScopeOriginalHashes 3 文件、守卫未改说明、参考夹具 7、contracts 56 核对、catalog SHA `0ece6bac…`/104 行、C06 子卡、38 任务/DONE 33/TODO 5/current=EXT-C06/EXT-C06 TODO）；`01-env-and-files.txt`；`02-ext-c06-tests.json/.txt`；`03-c06-multipanel-layout.json`；`04-c06-errorbars-definition-coords.json`；`05-c06-significance-markers.json`；`06-c06-svg-vector-scale-determinism.json`；`07-c06-snapshot-undo-errors.json`；`08-c06-unicode-boundary-static.json`；`09-c06-capabilities-external.json`；`10-final-check.txt`（A/B、全部既有套件、m1、arch、check 三模式、git/残留/进程、边界与证据散列）；`ADR-18-prism-figure-svg.md`；`README.md`；`WORKLOG.md`。

## 未验、限制与交接

- 未验范围：真实 Prism 桌面多图版式/导出对拍、精确字体度量/文字渲染、主观“放大后矢量清晰”目视验收、PDF/EPS/原生 `.pzfx/.pzf` 导出、GUI 拖拽/交互面板编辑/输入法/剪贴板、其他未实现能力；未启动任何外部桌面软件/GUI，未下载/安装依赖，未读写真实用户工程/数据/配置。既有未验项（真实 Office/WPS/FlowJo/SPSS/Illustrator/Origin/ImageJ 桌面、Windows 实机、PLAN 26–30 性能门槛等）保持原状。
- 限制：C06 仅内部无头 panel 均值/显式点布局、误差棒、显著性括号与纯矢量 SVG；SVG 文字使用通用 `sans-serif`，不宣称真实字体度量；不实现 PDF/EPS/pzfx；`figureRevision` 与表格 `documentVersion` 独立（figure 变更不改变表格数据版本/既有分析结果）；panel 来源均值为内部定义（Grouped 样本按子列顺序跨行收集，Column/XY 取 usable 数值均值，XY 仅取 X、Y 均为 value 的行）。
- 交接/独立复核：`tasks.json` EXT-C06 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-C06-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current=EXT-C06；38 任务，DONE 33、REVIEW 1、TODO 4）；`HANDOFF.md` 顶部追加条目；`STATUS.md` 已由 `check.py --sync` 重建。复核请按上方命令在全新临时目录串行运行，抽查 02–10、ADR-18、README/WORKLOG；重点核对 SVG 纯矢量/XML 合法/几何缩放/确定性、误差定义与像素坐标一致、显著性括号坐标、快照 13 键兼容与撤销/错误原子、守卫零修改/prestate 1490/夹具 7/contracts 56/catalog 0 变化与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/prism/figure.py`、`tests/ext_c06/`、`tools/ext_c06/`、`docs/workstation/evidence/EXT-C06/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/prism/{__init__.py,README.md,session.py}`；恢复 `tasks.json` EXT-C06 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`，删除 `HANDOFF.md` 顶部 EXT-C06 条目并运行 `check.py --sync`；守卫/旧证据/业务/契约/夹具未改，既有 `tests/prism` 50/0 与 `tests/ext_c04` 25/0 不受影响。
