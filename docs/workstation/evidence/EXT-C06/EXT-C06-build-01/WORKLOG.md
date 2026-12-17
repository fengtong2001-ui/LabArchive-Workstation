# EXT-C06-build-01 施工记录（WORKLOG）

工单：EXT-C06「Prism 多图布局与 SVG 导出（C06 扩展）」（phase EXT，role 统计，depends MOD-C/EXT-C04/GAP-01；scope「editors/prism、SVG 布局导出（从 GAP-01 子卡 GAP-EXT-prism-C06-macos-arm64 立卡）」；accept「C06 通过：组合多图、误差线、显著性标记，输出 SVG；坐标与误差定义一致，放大后矢量清晰」；resume「在 editors/prism 增量实现多图组合布局、误差线、显著性标记与确定性纯矢量 SVG 导出（保持 Column/Grouped/XY 与 C01–C04/Q01 回归与 tests/prism 50/0、tests/ext_c04 25/0）」）
负责人：叮咚鸡 DeepSeek V4.1 Flash 1214；日期：2026-12-17；状态：REVIEW（待独立复核，非 DONE）。

## 1. 开工、读取与边界

1. 读取 `docs/workstation/tasks.json` EXT-C06 卡（开工时 TODO，owner/evidence 空，current=EXT-C06；38 任务/DONE 33/TODO 5）、GAP-01 子卡 `GAP-EXT-prism-C06-macos-arm64`（P1，weight 3，catalogId C06，capability 布局导出，operation「组合多图、误差线、显著性标记，输出 SVG」，passCondition「坐标与误差定义一致，放大后矢量清晰」）、`catalog.tsv` C06 行、`contracts/` 1.0.0、既有 `editors/prism`（含 C04 `layouts.py`）与 README、`tests/prism` 50 断言、`tests/ext_c04` 25 断言、`tools/prism`/`tools/ext_c04`、`demo/s1–s3`；确认既有 `graph.py`/`table.py`/`layouts.py`/`envelope.py` 与 `workers/stats` 不应修改。
2. 边界决定：新增 `editors/prism/figure.py`；仅最小修改既有 `editors/prism/{__init__.py,README.md,session.py}`（EXT-C04 守卫已授权的 3 文件）；不改 `graph.py`/`table.py`/`layouts.py`/`envelope.py`/`workers/stats`/既有 `tests/prism`/`tests/ext_c04`/`tools/prism`/`tools/ext_c04`/16 守卫 runner/契约/夹具/旧证据/其他 37 任务；无需修改守卫 runner（`ext_c04_scope` 仍覆盖 3 个既有文件且要求相对各自旧 prestate 已变更，C06 继续改这 3 文件满足）。
3. 修改代码前捕获 `00-pre-state.json`（先建证据目录，先写 00）：
   - `protectedTreeFileCount=1490`（排除任务文档 `tasks.json`/`HANDOFF.md`/`STATUS.md`、新证据 `evidence/EXT-C06`、3 个允许既有文件 `editors/prism/{__init__.py,README.md,session.py}`；包含 16 守卫 runner、旧证据/模块/测试/契约/夹具/catalog；新文件 `editors/prism/figure.py`/`tests/ext_c06`/`tools/ext_c06` 尚不存在）。
   - `allowedScopeOriginalHashes` 记录 3 个既有文件 C04 后原散列；`authorizedRegressionGuardOriginalHashes={}` 并附说明本轮不改守卫 runner；`contractsFrozenCheck` 56 文件 0 差异；`referenceHashes` 7；`catalogInfo` SHA `0ece6bac364cbaa1ed3ee106a9a810125a55022dfc4ba1029d6c9259456e88fe`/104 行；`gapCard` C06；`tasksState` EXT-C06 TODO/current=EXT-C06/38/DONE 33/TODO 5；`check.py`/`--baseline` 前置快照。
4. 置 EXT-C06 ACTIVE（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-C06-build-01，2026-12-17）），current 保持 EXT-C06；`check.py --sync`/`check.py`/`--baseline` 均 0（OK 38 tasks, 104 cases, current EXT-C06；BASELINE MATCH 122）。

## 2. 实现与设计要点

1. **`editors/prism/figure.py`（新增）**：
   - 常量/错误：`FIGURE_SCHEMA="prism.figure.v1"`、`FigureError` 稳定 code/reason/details；`nice_axis` 确定性轴范围/刻度；`_fmt_num` 6 位小数去尾零；`_xml_escape`。
   - `build_figure`：校验 2–12 panel、figure 宽高/标题/ID、grid（自动/指定 rows×cols、margin/gap/title band）或 explicit rect（不混用/边界/不重叠/最小 160×120 frame 与 40×30 plotRect）；稳定 `figure-0001`/`panel-0001…`/`point-0001…`/`sig-0001…`；panel 来源 explicit 纯数据或 session（Column columns、Grouped groups、XY ySeries；Grouped 跨重复子列收集 usable 数值样本并求均值，Column/XY 取 usable 均值；记录 source 绑定 documentVersion/inputDigest/dataDigest）；误差线 none/symmetric/asymmetric/sd/sem（SD 分母 n-1、SEM=sd/sqrt(n)、n>=2；explicit 点级 yerr 或 yerrLow/yerrHigh；错误数量/负值/NaN/Inf/未知 kind/非 Grouped sd·sem/样本不足/混用全拒绝）；显著性标记解析（pointId/sourceId/label/1 起始 x 索引、span 左<右、非空≤32 字、唯一 markerId；括号水平线/端点短竖线/标签居中几何）；axis（自动含误差端点+显著性 headroom 或显式 yRange 覆盖校验）；点/误差线/端帽/轴/括号像素几何与线性映射记录。
   - 更新/校验/导出：`update_figure_title`、`update_panel_error_bars`、`update_panel_significance`、`validate_figure_record`；`export_figure_svg(record, width=None)` 纯函数输出完整 XML SVG（xmlns/width/height/viewBox、`<title>`、`<desc>` canonical JSON 元数据、根/面板 `data-*`、仅 `rect/line/circle/text/g` 矢量图元）；可选 width 按 `scale=width/width` 等比缩放所有坐标/线宽/字号/端帽/点半径；重复导出逐字节一致（`svgSha256`）；无 image/base64/外链/脚本/foreignObject。
   - C06 profile/能力：`C06_PROFILE`、`C06_CAPABILITIES`（8 项：supported 5、limited 0、unsupported 1、unverified_external 2）、`C06_UNVERIFIED_EXTERNAL`（verified=false 全 features false）；`c06_profile_info`/`c06_capability_report`/`c06_unverified_external_report`。
   - 仅导入 `copy/hashlib/json/math` 与同目录 `.envelope`；无文件系统/网络/GUI/第三方/跨层导入。
2. **`editors/prism/session.py`**：
   - `self.figure=None`；导入 figure 函数；`_figure_error`/`_figure_context`/`_figure_summary`/`_bump_figure_revision`。
   - `create_figure`（校验→旧 figure 存在时 revision+1、figureId 保持；历史入 `undo_stack` 条目 `kind:"figure"`，清 redo；不改表格数据/结果/documentVersion/图；相同记录 noChange）；`figure_public`；`export_figure_svg`/`render_figure_svg`（只读）；`set_figure_title`/`set_panel_error_bars`/`set_panel_errorbars`/`set_panel_significance`（更新并 revision+1/入撤销栈；错误不改状态）。
   - `undo`/`redo` 识别 `kind=="figure"` 条目恢复 before/after figure（创建撤销后 figure=None，重做恢复），不改变表格/documentVersion/结果；原表格历史条目行为/字段不变。
   - `to_snapshot` 仅在 figure 非 None 时追加可选 `"figure"` 键（旧无 figure 快照精确 13 键旧形状）；`from_snapshot` 读取可选 figure 并 `validate_figure_record`。
3. **`editors/prism/__init__.py`、`README.md`**：导出 figure 新函数/类/常量（含 `nice_axis` 供测试/使用）；README 增加 `figure.py` 行、session 方法说明与完整 C06 章节（布局/来源/误差公式/显著性/轴映射/SVG 规范/快照撤销/能力与未验/限制）。
4. **测试/证据**：`tests/ext_c06/run_tests.py` 标准库薄入口；`tools/ext_c06/run_ext_c06_tests.py` 23 断言（B01–B05、L01–L03、E01–E05、S01–S02、V01–V03、R01–R02、U01–U02、A01）+ 场景输出 02–09；`tools/ext_c06/README.md`/`tests/ext_c06/README.md`；最终检查脚本/证据 10/README/WORKLOG/ADR-18。

## 3. 自测失败与修正（保留记录）

1. **`nice_axis` 未从包导出**：首轮 runner import `from editors.prism import nice_axis` 报 ImportError；在 `editors/prism/__init__.py` 导出 `nice_axis`（同时保留所有既有导出）。
2. **显著性按 groupId 引用失败**：smoke 用 Grouped 的 `group-0001` 作显著性 left/right 时返回 `unknown_significance_reference`；原因是 `_resolve_point_ref` 只匹配 pointId/label，未匹配 `sourceId`（C04 group/column/series ID）。增加 sourceId 匹配（依次 pointId→sourceId→label，歧义报错），满足“指定 left/right 组或 x 位置”语义且不放宽未知/歧义校验。
3. **SVG 根尺寸二次缩放**：初版 `export_figure_svg` 对 root width/height/background 使用了 `ns(export_w)`（内部再乘 scale）导致 2× 导出宽高变 4×；改为 `_fmt_num(export_w/export_h)` 直接输出，几何仍全部乘同一 scale。V03 缩放测试逐属性验证通过。
4. **测试脚本初稿修正（非实现缺陷）**：
   - L01 期望 grid 单元宽误算为 `960-32`，修正为 `(960-32-12)/2=458`；
   - L03 的 Grouped samples 顺序按实现“子列顺序外循环、行内循环”为 `[1,3,2,4]`/`[10,14,12,16]`，修正断言期望（均值/SD/SEM 不受顺序影响，E03 仍按公式交叉核对）；
   - R02 撤销建图测试原先只撤销两层就期望 figure=None（实际有 create/title/errorbars/significance 四层），修正为逐层撤销到 `None` 再重做恢复 `f1`；
   - V01 `xmlns` 在 ElementTree 解析后不在 root.attrib，改为检查 root 命名空间标签与原始 SVG 字符串包含 `xmlns="http://www.w3.org/2000/svg"`；
   - 为满足 08 证据“unicode-boundary-static”包含静态边界，将 B03/B04 的 prestate/静态摘要并入 08（`boundaryStatic`），不单独写 extra 文件。
5. **README 笔误**：检查并确保无占位/缺失；ADR-18 回退 resume 文本与任务卡原 resume 一致。

## 4. 验证结果（以 `10-final-check.txt` 为准）

- `tests/ext_c06`：**23 PASS / 0 FAIL** exit 0（`SUMMARY EXT-C06 pass=23 fail=0 contractVersion=1.0.0`）；全新 workdir/out-dir A/B 均 0，02 JSON 去 `ranAt` 逐字段一致，03–09 场景 JSON 逐字节一致且与证据一致、无绝对临时路径。
- 既有套件全部 exit 0：`tests/prism` 50/0（既有 Column 断言/快照形状未改）、`tests/ext_c04` 25/0、`tests/grid` 56/0、`tests/contracts` 97/0（仅 `--out-dir`）、`tests/links` 25/0（仅 `--out-dir`）、`tests/shell` 46/0、`tests/store` 27/0、`tests/ext_a04` 20/0、`tests/document` 47/0、`tests/slides` 57/0、`tests/image` 30/0、`tests/wps` 44/0、`tests/references` 46/0、`tests/plots` 22/0、`tests/events` 22/0、`tests/statistics` 24/0、`tests/vector` 22/0、`tests/demo01` 35/0、`tests/demo02` 43/0、`tests/demo03` 16/0、`tests/migrate` 17/0、`tests/gap` 16/0、`tests/fileio` 31/0。
- `tests/m1/run_m1.py` 6/6（215 断言）；`tools/arch/check_deps.py` 0 违规；`check.py --sync`/无参/`--baseline` 均 0（OK 38 tasks, 104 cases, current EXT-C06；BASELINE MATCH 122）。
- 边界：EXT-C06 prestate 1490 个受保护旧文件 0 差异（含 16 守卫 runner、`graph.py`/`table.py`/`layouts.py`/`envelope.py`、`workers/stats`、`tests/prism`/`tests/ext_c04`/`tools/prism`/`tools/ext_c04`、旧证据/其他模块）；3 个允许既有文件全部实际变更；参考夹具 7 文件 0 变化；contracts 56 文件 0 差异；catalog SHA `0ece6bac…`/104 行未变；其余 37 项任务未改；无 `__pycache__`/仓库状态目录；无残留测试启动 GUI/Office/Prism/外部桌面/JVM 进程（既有 macOS WPS Finder 扩展 appex 自 Dec 16 系统管理，非测试启动）；git index 空、未提交/推送。
- 证据 15 项：`00-pre-state.json`、`01-env-and-files.txt`、`02-ext-c06-tests.json/.txt`、`03-c06-multipanel-layout.json`、`04-c06-errorbars-definition-coords.json`、`05-c06-significance-markers.json`、`06-c06-svg-vector-scale-determinism.json`、`07-c06-snapshot-undo-errors.json`、`08-c06-unicode-boundary-static.json`、`09-c06-capabilities-external.json`、`10-final-check.txt`、`ADR-18-prism-figure-svg.md`、`README.md`、`WORKLOG.md`。

## 5. 未验与限制

- 本卡不启动/不下载/不安装真实 Prism 或任何 GUI/外部桌面软件，不读写真实用户工程/数据/配置；真实 Prism 桌面多图版式/导出对拍、精确字体度量/文字渲染、主观放大清晰度目视验收、PDF/EPS/原生 `.pzfx/.pzf`、GUI 拖拽/交互面板编辑/输入法/剪贴板均未验/未实现（能力报告 `unverified_external`/`unsupported` 如实登记）；未实现其他 C07–C08 能力。
- figure panel 来源仅内部定义（Grouped 跨重复子列样本均值/SD/SEM，Column/XY 可用值均值，explicit 纯点），不是完整 Prism 图表类型/数据拟合；SVG 字体使用通用 `sans-serif`，不宣称真实字体度量；figure 变更不改变表格 `documentVersion`/既有分析结果；守卫 runner 未改，未来若修改其他既有 editors/prism 文件须按先例记录原/新散列并透明更新。

## 6. 交接与回退

- `tasks.json`：EXT-C06 置 REVIEW（owner 叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-C06-build-01，2026-12-17），evidence 15 项，reviewer/blocker 空，current 保持 EXT-C06），不置 DONE；其余 37 项任务定义/依赖/状态未改（38 任务，DONE 33、REVIEW 1、TODO 4）。`HANDOFF.md` 顶部追加 EXT-C06 条目；`STATUS.md` 已由 `check.py --sync` 重建。
- 独立复核建议：全新临时目录串行运行 README 复验命令，重点核对 `tests/ext_c06` 23/0 与 A/B 一致、`tests/prism` 50/0、`tests/ext_c04` 25/0、全部既有回归/m1/arch/check；抽查 03–09、ADR-18、README/WORKLOG，验证 SVG 纯矢量/XML 合法性/无 image/base64/外链/脚本、宽度缩放全几何与线宽字号等比一致、相同输入导出字节一致、误差定义公式与像素坐标一致（SD n-1、SEM sqrt(n)）、显著性括号 x 与引用点一致、快照 13 键旧形状与撤销/错误原子、prestate 1490/夹具 7/contracts 56/catalog 0 变化、守卫 runner 零改动与无残留进程；通过后置 DONE，失败退回 ACTIVE。
- 回退：删除 `editors/prism/figure.py`、`tests/ext_c06/`、`tools/ext_c06/`、`docs/workstation/evidence/EXT-C06/`；按 `00-pre-state.json` 的 `allowedScopeOriginalHashes` 还原 `editors/prism/{__init__.py,README.md,session.py}`；恢复 `tasks.json` EXT-C06 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「在 editors/prism 增量实现多图组合布局、误差线、显著性标记与确定性纯矢量 SVG 导出（保持 Column/Grouped/XY 与 C01–C04/Q01 回归与 tests/prism 50/0、tests/ext_c04 25/0）」），删除 `HANDOFF.md` 顶部 EXT-C06 条目并运行 `check.py --sync`；守卫/旧证据/业务/契约/夹具未改，既有 `tests/prism`/`tests/ext_c04` 不受影响。
