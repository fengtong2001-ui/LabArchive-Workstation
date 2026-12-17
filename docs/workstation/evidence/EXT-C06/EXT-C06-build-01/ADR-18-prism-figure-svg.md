# ADR-18 Prism 多图布局、误差线、显著性标记与纯矢量 SVG（EXT-C06）

- 决策编号：ADR-18
- 日期：2026-12-17
- 关联任务：EXT-C06「Prism 多图布局与 SVG 导出（C06 扩展）」（phase EXT，role 统计，depends MOD-C/EXT-C04/GAP-01；scope「editors/prism、SVG 布局导出（从 GAP-01 子卡 GAP-EXT-prism-C06-macos-arm64 立卡）」；accept「C06 通过：组合多图、误差线、显著性标记，输出 SVG；坐标与误差定义一致，放大后矢量清晰」；resume「在 editors/prism 增量实现多图组合布局、误差线、显著性标记与确定性纯矢量 SVG 导出（保持 Column/Grouped/XY 与 C01–C04/Q01 回归与 tests/prism 50/0、tests/ext_c04 25/0）」）。
- 状态：已实现并交付复核（REVIEW，待独立复核）；不修改外围模块/worker 数值算法/契约/夹具/旧证据。
- 依据：GAP-01 子卡 `GAP-EXT-prism-C06-macos-arm64`；`catalog.tsv` C06 行；`editors/prism` MOD-C+C04 实现与 README；`tests/prism` 50/0；`tests/ext_c04` 25/0；EXT-C04/FIX-DOCVER-01 守卫先例；`docs/workstation/evidence/EXT-C06/EXT-C06-build-01/00-pre-state.json`。

## 1. 背景与范围

GAP-01 将 C06（Prism 布局导出）登记为 macOS P1 缺口：现有 `editors/prism` 有 Column/Grouped/XY 表、独立双样本 t 检验、单图 GraphModel/冻结与 SVG 小样，但没有多图组合布局、误差线定义与像素坐标、显著性括号标记或独立纯矢量 SVG 导出。真实 Prism 桌面多图版式/导出对拍、精确字体度量/文字渲染、PDF/EPS/原生 `.pzfx`、GUI 拖拽交互与主观“放大清晰度”目视验收不在本卡内部无头范围，不冒充。

本卡在 `editors/prism/` 增量实现：新增 `figure.py`，最小修改 `session.py`/`__init__.py`/`README.md`；不修改既有 `graph.py`/`table.py`/`layouts.py`/`envelope.py`、`workers/stats`、`tests/prism`/`tools/prism`、`tests/ext_c04`/`tools/ext_c04`、`contracts/`、`fixtures/`、`catalog.tsv`、旧证据/旧 prestate、其他模块/任务。不修改任何守卫 runner：现有 16 个守卫的 `ext_c04_scope` 已允许并验证 3 个既有 `editors/prism/{__init__.py,README.md,session.py}` 相对各自历史 prestate 已变更；C06 仅继续修改这 3 文件并新增 `figure.py`/`tests/ext_c06`/`tools/ext_c06`/证据，故无需新增 `ext_c06_scope`、无需改守卫断言/计数。

## 2. 决策

### 2.1 数据模型与公开 API

- 新增 `editors/prism/figure.py`：`FIGURE_SCHEMA="prism.figure.v1"`；`FigureError` 稳定 reason/code/details；`build_figure`、`update_figure_title`、`update_panel_error_bars`、`update_panel_significance`、`export_figure_svg`、`nice_axis`、`validate_figure_record`、C06 profile/能力/外部未验报告函数。只使用 `copy/hashlib/json/math` + 同目录 `.envelope`，无文件系统/网络/GUI/第三方导入。
- `PrismSession` 增量 API：
  - `create_figure(panels, width=960, height=520, title="Figure", rows=None, cols=None, margin=16, gap=12, figure_id=None)`：校验后建立 figure 并返回 PACT `ok`（figureId/figureRevision/figure/layout/undoDepth）；失败返回 `validation_failed` ErrorResponse 且不改 figure/撤销栈/数据版本/结果。
  - `figure_public()`：返回当前 figure 完整纯 JSON 记录与摘要；未建 figure 返回 `not_found/no_figure`。
  - `export_figure_svg(width=None)` / `render_figure_svg(width=None)`：只读导出，返回 `ok`（width/height/viewBox/scale/svg/svgSha256）；未建 figure 返回 `no_figure`；非法 width 返回 `validation_failed/invalid_export_width`；不改变任何状态。
  - `set_figure_title(title)`、`set_panel_error_bars(panel_id, error_bars)`（别名 `set_panel_errorbars`）、`set_panel_significance(panel_id, significance)`：校验后更新 figure 并入撤销栈，返回新记录；错误不产生部分修改；`figureRevision` 递增（`f1`…`）但不改变表格 `documentVersion`/既有分析结果/图。
- figure 记录结构：`schema/figureId/revision/figureRevision/title/width/height/layoutMode/grid/panels/sourceBindings/errorDefinitions/significanceCount/capabilities`；每个 panel 记录 `panelId/order/title/xLabel/yLabel/rect/plotRect/source/points/axis/errorBars/significanceMarkers/yRangeSpec`；每个 point 记录 `pointId/index/label/value/samples/sampleCount/sourceId/xPx/yPx/errorLow/errorHigh/errorBar`（`topValue/bottomValue/topPx/bottomPx/capHalfPx/capLeftPx/capRightPx`）。
- 稳定 ID：figure 默认 `figure-0001`（可显式 `figure_id` 非空≤64）；panel 默认 `panel-0001…`（可显式 `panelId`/`id` 非空唯一）；point 默认 `point-0001…`；significance 默认 `sig-0001…`；导出/重开保持稳定。

### 2.2 多图组合布局

- 2–12 个 panel；`layoutMode="grid"` 或 `"explicit"`（不可混用，混用 `mixed_panel_rects`）。
  - Grid：自动 `cols=ceil(sqrt(n))`、`rows=ceil(n/cols)` 或显式 rows/cols（正整数，`rows*cols>=n`，否则 `invalid_grid_dimensions`）；外层 `margin`/`gap`/标题带 `28` 计算等大小单元格，行优先排列；每格必须 ≥160×120 否则 `panel_too_small`。
  - Explicit：每个 panel 给 `rect={x,y,width,height}`（或顶层 `x/y/width/height`）；有限非负、宽高>0、在 figure 边界内（`panel_out_of_bounds`）、frame ≥160×120（`panel_too_small`）、两两不重叠（`panel_overlap`）；非法 rect `invalid_panel_rect`；显式布局下 `grid=None`。
  - 每个 panel 内绘图区：`plotRect = rect` 内缩 `left=48,right=18,top=26,bottom=42`，要求宽≥40、高≥30 否则 `panel_too_small`。
- 非法 panel 数（<2 或 >12）`invalid_panel_count`；重复/空/过长 panelId `duplicate_panel_id`/`invalid_panel_id`；非法 figure 宽/高/标题/边界/导出宽度分别 `invalid_figure_size`/`invalid_figure_title`/`invalid_export_width` 等。
- **panel 数据来源**（每个 panel 记录 `source` 绑定与 `dataDigest`）：
  - `source="explicit"`（或提供 `points` 且未指定 source）：纯数据 point 列表，元素为数字或 `{"label","y",可选 "pointId","yerr","yerrLow","yerrHigh"}`；y 必须有限数值（布尔/字符串 `non_numeric_value`，NaN/Inf `non_finite_value`）；label 非空≤60，pointId 唯一。
  - `source="session"`：绑定当前 session table（`sourceBindings` 记录 sessionId/documentVersion/inputDigest/tableId/tableKind；每个 panel 的 `source` 同记录 selector 与 `dataDigest`）：
    - Column：`columns`（或 `series`；省略=全部列）→ 每列可选数值均值一点，记录全部 usable 样本与 `sampleCount`；
    - Grouped：`groups`（或 `series`；省略=全部组）→ 每组跨全部重复值子列收集可用数值（按子列顺序、子列内按行序）求均值一点，保留 `samples`/`sampleCount`/`replicateCount`；
    - XY：`ySeries`（或 `series`；省略=全部 Y series）→ 每个 series 在 X、Y 均 `value` 的行上求 Y 均值一点，保留 samples/count；
    - 未知 selector `unknown_series`；空数据 `empty_panel_data`；非数值/非有限值同样拒绝；不调用 stats 引擎。

### 2.3 误差线

- panel `errorBars` 定义（或 explicit 点级字段，二选一，混用 `ambiguous_error_definition`）：
  - `none`（默认）：无误差棒，记录 `kind/formula=None/values 全 0`；
  - `symmetric`：`yerr`（或 `values`）列表，长度=点数；每点 `yerrLow=yerrHigh=yerr`；公式记录 `"yerrLow = yerrHigh = yerr (per point)"`；
  - `asymmetric`：`yerrLow` 与 `yerrHigh` 列表，长度均=点数；每点上下误差独立；公式记录显式上下定义；
  - `sd`/`sem`：仅允许 `source="session"` 且 `tableKind="grouped"`；用每组样本 `x_i`（跨重复值子列 usable 数值）计算均值与样本标准差 `sample_sd = sqrt(sum((x_i - mean)^2)/(n - 1))`；`sem = sample_sd / sqrt(n)`；要求 `n>=2`（否则 `insufficient_replicate_values`）；非 Grouped 或 explicit 请求返回 `error_requires_grouped_replicates`。`definition` 记录公式、分母说明、`nByPoint` 与配对语义。
  - 点级显式：所有点必须一致地使用 `yerr`（对称）或同时 `yerrLow`+`yerrHigh`（非对称）；混合/部分缺失 `error_definition_mismatch`；同一点混用两种 `invalid_error_spec`。
- 错误校验：未知 kind `unknown_error_kind`；非列表/缺字段 `error_count_mismatch` 或 `invalid_error_spec`；非数值/负值 `invalid_error_value`；NaN/Inf `non_finite_value`；计算端点非有限 `non_finite_value`。所有错误在赋值/撤销栈变更前返回 PACT ErrorResponse。
- **坐标一致性**：每 panel 自动轴（`nice_axis`，包含全部 `y - yerrLow` 与 `y + yerrHigh`，有显著性标记时加 headroom）或可选显式 `yRange=[min,max]`（必须覆盖全部点±误差，否则 `invalid_y_range`/`y_range_does_not_cover_data`）。统一线性映射：
  - `yPx(v) = plotRect.y + (yMax - v)/(yMax - yMin) * plotRect.height`
  - `topPx = yPx(y + yerrHigh)`，`bottomPx = yPx(y - yerrLow)`，`yPx = yPx(y)`
  - `xPx(i) = plotRect.x + (i - 0.5)/n * plotRect.width`
  - 误差竖线在 `(xPx, topPx)→(xPx, bottomPx)`，端帽水平线在 `capLeftPx=xPx-5` 到 `capRightPx=xPx+5`，分别位于 `topPx` 与 `bottomPx`；记录与 SVG 共用这些数值。

### 2.4 显著性标记

- panel `significance` 列表，元素 `{"left": ref, "right": ref, "label": str, "markerId"?}`：
  - ref 支持 pointId、`sourceId`（Grouped groupId / Column columnId / XY seriesId）、唯一 point label、或 1 起始 x 索引；必须存在且唯一，否则 `unknown_significance_reference`/`ambiguous_significance_reference`/`significance_reference_out_of_range`/`invalid_significance_spec`。
  - 要求 `leftIndex < rightIndex`，否则 `invalid_significance_span`；label 为非空字符串去空白后 ≤32 字符，否则 `empty_significance_label`/`significance_label_too_long`；markerId 唯一（`duplicate_significance_id`）。
- 解析记录：`markerId, leftPointId, rightPointId, leftIndex, rightIndex, span, label, leftXPx, rightXPx, bracketYPx, tickBottomYPx, labelXPx, labelYPx`。
- 几何：`leftXPx/rightXPx` 精确等于所引用点的 `xPx`（同一 x 映射）；括号水平线 y=`bracketYPx`（位于该 panel 所有点误差上端之上，按标记顺序向上 `BRACKET_STEP=14` 堆叠并留在 plotTop+8 以内）；两端短竖线从 `bracketYPx` 到 `bracketYPx+5`；标签居中 `(leftXPx+rightXPx)/2`、位于 `bracketYPx-4`。

### 2.5 SVG 导出（纯矢量、缩放、确定性）

- `export_figure_svg(record, width=None)` 纯函数：默认导出宽高=figure width/height，scale=1；指定 `width` 为正有限数时 `scale=width/figure.width`、`exportHeight=height*scale`、viewBox=`0 0 exportWidth exportHeight`；所有坐标、点半径、端帽、线宽、字号、括号几何、轴刻度均乘以同一 scale（内部格式化 6 位小数去尾零）。非法 width（bool/字符串/≤0/NaN/Inf）`invalid_export_width`。
- 输出完整 XML：`<?xml version="1.0" encoding="UTF-8"?>` + `<svg xmlns="http://www.w3.org/2000/svg" width height viewBox data-figure-id data-figure-revision data-document-version data-input-digest data-error-definition data-panel-count>` + `<title>` + `<desc>`（canonical JSON：figure/版本/标题/layout/base/export/scale/sourceBindings/errorDefinitions/每 panel error kind+formula+definition/axis/significance 摘要/capabilities）+ 背景 `<rect>` + 每 panel `<g data-panel-id data-panel-index data-error-kind>` 内 frame rect、标题/轴标签/轴/刻度/点/误差线/端帽/圆点/显著性括号与标签。
- 严格纯矢量：仅输出 `rect/line/circle/text/g` 与 `title/desc`；不包含 `<image>`、base64/`data:`、外部链接（仅 XML 命名空间 `http://www.w3.org/2000/svg`）、`href`/`xlink`、`<script>`、`foreignObject`、`<use>` 等；文本/属性经 XML 转义（`& < > " '`），Unicode/中文安全；相同 figure + width 重复导出逐字节一致（`svgSha256` 相同）；无时间戳/临时路径/主机信息。

### 2.6 快照、撤销、兼容与能力登记

- figure 操作历史：`undo_stack` 中 figure 条目 `{"kind":"figure","before":..., "after":..., "description":...}`；`undo()`/`redo()` 识别 `kind=="figure"` 恢复 figure（创建撤销后 figure=None，重做恢复），保留表格/数据/分析/图/文档数据版本不变；既有表格编辑历史条目无 `kind`，逻辑/响应不变（`tests/prism`/`tests/ext_c04` 既有回归通过）。失败 figure 操作不入栈、不改任何状态/versionCounter/result。
- 快照：`to_snapshot()` 保持旧 13 键精确形状；仅当 `self.figure is not None` 时追加可选 `"figure"` 键（14 键）。`from_snapshot` 读取可选 figure 并校验 schema；无 figure 的旧 Column/Grouped/XY 快照形状逐字段不变且可重开。重开后 figure 记录/导出 SVG 逐字节一致。
- C06 能力 profile/外部报告（`figure.py` 导出）：
  - `c06_profile_info()`：profileId `prism-c06-headless`，task EXT-C06，catalogId C06，gapCardId `GAP-EXT-prism-C06-macos-arm64`，referenceKind internal-headless-subset，nativeFormats `.pzfx/.pzf/.pdf/.eps`。
  - `c06_capability_report()`：8 项，summary supported=5（内部无头多图布局、显式误差、Grouped SD/SEM、显著性标记、确定性纯矢量 SVG）、limited_degradation=0、unsupported=1（PDF/EPS/pzfx/GUI 拖拽交互导出）、unverified_external=2（真实 Prism 桌面布局/导出对拍、真实字体度量/文字渲染/主观清晰度目视验收）。
  - `c06_unverified_external_report()`：`verified=false`，所有外部 features false，声明未启动/下载/安装 Prism/GUI/未读写真实工程/数据/配置。

### 2.7 守卫与边界

- 16 个既有 prestate 守卫 runner 未修改（`protectedTreeHashes` 包含它们且 0 差异）；`ext_c04_scope` 仍授权 3 个既有 editors/prism 文件并验证它们相对各自旧 prestate 实际变更，C06 再次修改这 3 文件后仍满足；`tools/prism`/`tests/prism`/`tests/ext_c04`/`tools/ext_c04` 未改且 50/0、25/0 保持；`tools/grid` 未改。
- `00-pre-state.json` 在改代码前捕获：`protectedTreeFileCount=1490`（排除任务文档、新证据目录、3 个允许既有文件；包含 16 个守卫 runner、旧证据、所有旧模块/测试/契约/夹具/catalog）；`allowedScopeOriginalHashes` 3 文件当前散列（C04 后原稿）；`authorizedRegressionGuardOriginalHashes={}`（未改守卫 runner，随附说明）；`referenceHashes` 7；`contractsFrozenCheck` 56 0 差异；`catalogInfo` SHA `0ece6bac…`/104 行；C06 子卡；`tasksState` 38 任务/DONE 33/TODO 5/current=EXT-C06/EXT-C06 TODO；新路径 existenceBefore false（`figure.py`/`tests/ext_c06`/`tools/ext_c06`）。

## 3. 影响、兼容、限制与回退

- 修改：新增 `editors/prism/figure.py`、`tests/ext_c06/`、`tools/ext_c06/`、`docs/workstation/evidence/EXT-C06/`；最小修改 `editors/prism/session.py`、`__init__.py`、`README.md`；交接 `tasks.json` EXT-C06 字段、`HANDOFF.md` 顶部条目、`STATUS.md`。
- 未修改：`editors/prism/{graph,table,layouts,envelope}.py`、`workers/stats/`、既有 `tests/*` 与 `tools/*` 行为断言（新增 tests/ext_c06/tools/ext_c06 除外）、16 守卫 runner、`contracts/`、`fixtures/`、`catalog.tsv`、业务/其他模块/demo、旧证据/旧 prestate、其余 37 项任务定义/依赖/状态；无新依赖/下载/安装/网络/GUI/外部桌面软件；未提交/推送。
- 限制：figure panel 以“每点：x 序位（类别/索引）+ y 均值/显式点 + 误差 + 显著性括号”为核心，不是全功能 Prism 图表引擎；真实 Prism 桌面版式/导出/字体度量/PDF/EPS/pzfx/GUI 拖拽未实现/未验；`sans-serif` 字体度量不保证与桌面一致；配对/分组统计仅作为 panel 来源均值；声明 `valueType` 严格沿用 C04 规则；未来若改其他既有 editors/prism 文件或守卫 runner，须按先例记录原/新散列并透明更新。
- 回退：删除 `editors/prism/figure.py`、`tests/ext_c06/`、`tools/ext_c06/`、`docs/workstation/evidence/EXT-C06/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/prism/{__init__.py,README.md,session.py}`；恢复 `tasks.json` EXT-C06 为 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「在 editors/prism 增量实现多图组合布局、误差线、显著性标记与确定性纯矢量 SVG 导出（保持 Column/Grouped/XY 与 C01–C04/Q01 回归与 tests/prism 50/0、tests/ext_c04 25/0）」），删除 `HANDOFF.md` 顶部 EXT-C06 条目并运行 `check.py --sync`；守卫 runner/旧证据/业务/契约/夹具未改，既有 `tests/prism` 50/0 与 `tests/ext_c04` 25/0 不受影响。
