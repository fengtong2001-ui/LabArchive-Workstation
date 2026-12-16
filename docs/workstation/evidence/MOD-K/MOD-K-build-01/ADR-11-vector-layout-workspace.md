# ADR-11 科研矢量组版工作区与只读确定性 SVG 渲染适配器（MOD-K）

- 决策编号：ADR-11
- 日期：2026-12-17
- 关联任务：MOD-K「Illustrator 科研组版」（工单 MOD-K-build-01；M4，role 矢量，depends DEMO-02；scope「editors/vector、渲染适配器」；accept「K01–K03 通过，更新图不改变版面」；resume「先做两个有独立链接的图框」）
- 状态：已实现并交付复核（REVIEW，待独立复核）；非真实 Adobe Illustrator 实机验收或发布放行。
- 依据：`docs/workstation/PLAN.md` 第 04 节相关场景、06–12 节、25 节 K（Adobe Illustrator / 科研矢量组版）、26–30 节（隔离验证：移动画板或改图层顺序不触发统计重算，同一图在其他文档中的位置不变）；PACT-01 `contracts/` 1.0.0（冻结未改）；ARCH-01 `tools/arch/arch-rules.json`；既有模块公开接口/风格（`editors/grid`、`editors/prism`、`editors/slides` 稳定对象 ID/快照、`editors/plots`/`editors/events`/`editors/statistics` M4 模块风格、`adapters/*` 只读纯标准库适配器、`workers/*` 端口注入、`core/links` 稳定引用、`core/project`、`demo/s2` 组合编排）。
- 证据根：`docs/workstation/evidence/MOD-K/MOD-K-build-01/`。

## 1. 背景与约束

1. MOD-K 需交付第一版内部可用科研矢量组版模块：K01 选择与变换（框选边界规则确定、精确命中集合；移动、按约束缩放锁定长宽比/自由/精确尺寸输入 width/height/x/y；坐标/尺寸/长宽比可复核；可撤销重做；非法数字/约束/负尺寸错误 Schema 合法且状态不变）；K02 画板与图层（至少 2 个画板、每画板多图层、对象 z-order、锁定/解锁、移动跨画板/图层或画板内、对齐/分布；锁定项在任何变换/移动/删除/对齐中不变；层级与导出次序一致；移动画板/改图层顺序不触发统计重算，通知/更新计数为 0）；K03 数据组版（同一画板两个独立链接图框如面板 A/B，各自稳定 link/binding 到图表源、面板字母、外框几何/样式固定；图框内为可更新数据内容 bars/points；更新其中一组数据只改变该图框内部内容/绑定，另一图框/面板字母/外框几何尺寸位置/画板/图层布局不变；独立刷新、版本/来源可追溯、失败显式错误或保留旧值；同一数据被其他文档引用时版式独立；移动画板/改图层顺序不触发统计重算）。
2. 边界：纯 Python 3.9 标准库；无 numpy/pillow/cairo/第三方依赖、无下载/安装、无网络、无 GUI/Tk/Qt；`editors/vector/` 仅标准库 + 同目录（遵守 ARCH-01 editors 仅 contracts 与自身；不互引其他编辑器/核心/适配器/workers，不读写文件系统/不启动 GUI/外链）；`adapters/vector_render/` 仅标准库 + 同目录（仅 contracts 与自身；无文件系统写入/GUI，只读快照渲染）；不修改 `contracts/`、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、既有测试、旧证据、正式应用源码、夹具；不新建存储层（快照 JSON 由调用方/既有 STORE 保存）；未提交/推送；不使用 CodeBuddy。
3. 真实 Adobe Illustrator 桌面软件、原生 `.ai`/`.ait`/`.pdf` 往返、可编辑原生图层未安装/未下载/未启动/未读取用户工程/字体/配置，显式 `unsupported_capability`/`unsupported`/`limited_degradation`/`unverified_external` 登记；K04–K08 未实现，不伪称通过。

## 2. 决定

### 2.1 `editors/vector/`（Illustrator 风格科研矢量组版，无头）

- 文件：`envelope.py`（PACT-01 1.0.0 信封）、`profiles.py`（`illustrator-style` 内部参考配置/10 项能力差异/外部未验）、`session.py`（`VectorSession`）、`__init__.py`、`README.md`。仅导入 `copy/hashlib/json/math` 与同目录，不读写文件系统/不导入其他层/无 GUI。快照 schema `vector.document.v1`，渲染 schema `vector.svg.v1`。
- **稳定 ID 与模型**：`artboard-0001…`、`layer-0001…`、`shape-0001…`、`frame-0001…`、`link-0001…`；版本 `r1, r2, …`。默认画板 `artboard-0001`（800×600，页面坐标 0,0）+ 默认图层 `layer-0001`。画板含页面位置 `(x,y)`、尺寸 `(width,height)`、背景色、`layerOrder`（底→顶）；图层含 `artboardId/name/locked/visible/objectOrder`（底→顶）；对象存于全局 `objects`，含 `objectId/kind/artboardId/layerId/name/x/y/width/height/locked/visible`，`kind="shape"`（`rect|ellipse`）或 `kind="dataFrame"`（`shapeType="frame"`，额外 `panelLabel/linkId/binding/content`）。绘制/导出顺序 = `artboardOrder` → `layerOrder` → `objectOrder`。
- **错误与提交边界**：所有失败返回 PACT ErrorResponse；`_commit` 在任何修改前捕获完整模型状态，校验/计算抛错时恢复原状态、不烧编号、不产生部分修改、不增加版本；成功才追加 undo 栈、清空 redo 栈、递增 `documentVersion`。快照不保存诊断 `traceSeq`，确保错误路径前后快照逐字段可比。
- **K01 选择与变换**：
  - `marquee_select(artboard_id, rect={x,y,width,height}, mode="replace"|"add"|"remove")`：`width/height` 必须有限且 >0；命中规则 `closed_intersect`（对象 bbox 与 marquee 闭区间相交：`ax1 <= mx2 and ax2 >= mx and ay1 <= my2 and ay2 >= my`，接触边/角点算命中）；隐藏对象与隐藏图层内对象排除；锁定可见对象可被命中（供后续保护语义验证）；返回精确 `hitObjectIds`、`selectedObjectIds`。选择变更是视图状态，不增版本、不入撤销栈；`select_object/clear_selection/get_selection`；选择始终按全局绘制顺序规范化。
  - `move_selection(dx, dy)`：dx/dy 有限数字（拒绝 bool/NaN/Inf）；只移动未锁定（对象与图层均未锁）的已选对象；锁定项列 `skippedLockedIds` 且不变；全锁定选择返回 ok `movedCount=0` 不提交；空选择返回 `validation_failed/nothing_selected`。
  - `resize_selection(width=None, height=None, lock_aspect=False, anchor="topLeft"|"center")`：按未锁定已选对象包围盒缩放，保持对象相对位置/尺寸比例；`lock_aspect=True` 时只给宽或高按包围盒长宽比推导另一边；同时给宽高但比例冲突返回 `validation_failed/aspect_ratio_mismatch`（details expectedAspect/actualAspect）；尺寸有限 >0；锁定项跳过；返回前后包围盒/比例/缩放因子/逐对象 before-after-aspect。
  - `set_object_geometry(object_id, x=None, y=None, width=None, height=None, lock_aspect=False)`：精确坐标/尺寸（top-left 坐标），`lock_aspect` 推导/校验比例；锁定对象 `invalid_command/object_locked|layer_locked`；非法数字 `invalid_number`、非正尺寸 `invalid_dimensions`、无字段 `no_geometry_change` 均不改状态。
- **K02 画板、图层、锁定、对齐分布**：
  - `add_artboard(name,width,height,x=None,y=None)` 新建画板并自动建默认图层（默认放置在前画板右侧 40、顶部对齐）；`move_artboard(artboard_id, x|y|dx|dy)` 只改画板页面位置（禁止 x 与 dx 同用等冲突）；`reorder_artboard(artboard_id,new_index)`；`add_layer(artboard_id,name)`、`reorder_layer(artboard_id,layer_id,new_index)`、`set_layer_locked`、`set_layer_visible`。
  - `add_shape(artboard_id, layer_id, shape_type="rect"|"ellipse", x, y, width, height, name=None, style=None, locked=False, visible=True)`：仅 `rect/ellipse`；`style` 仅 `{fill,stroke,strokeWidth}`（`#RRGGBB`、strokeWidth>=0）；其它类型显式 `unsupported_capability/unsupported_shape_type`。
  - `add_data_frame(...)` 创建 `frame-000N`/`link-000N`；`move_object(object_id,target_artboard_id,target_layer_id=None,index=None)` 跨画板/图层移动（保留对象局部坐标；源/目标锁定显式错误）；`reorder_object(artboard_id,layer_id,object_id,new_index)` z-order；`delete_object`/`delete_selection`；`set_object_locked`/`lock_selection`/`unlock_selection`。
  - 锁定语义：对象 `locked=true` 或所在图层 `locked=true` 即有效锁定；选择移动/缩放/对齐/分布/删除跳过有效锁定对象并列 `skippedLockedIds`，锁定项逐字段不变；直接修改/移动/重排/删除锁定对象返回 `invalid_command/object_locked|layer_locked`；`set_object_locked(..., False)` 与解锁图层可恢复操作（入撤销栈）。
  - `align_selection(mode="left"|"right"|"top"|"bottom"|"centerX"|"centerY")`：使用未锁定已选对象包围盒对齐，至少 2 个可移动对象否则 `validation_failed/insufficient_selection`，锁定项不变。
  - `distribute_selection(axis="horizontal"|"vertical")`：至少 3 个未锁定已选对象否则 `insufficient_selection`；按主轴中心排序（同中心按绘制顺序），首尾中心固定，中间对象移动使相邻中心间距相等（`spacing`、`gaps` 可核对），锁定项不参与且不变。
  - **统计重算隔离**：`move_artboard/reorder_artboard/reorder_layer/reorder_object`、选择、变换、对齐/分布、锁定/解锁从不调用注入的 `recalc_port.notify`，返回 `layoutRecalcNotifications=0`；仅 `update_frame_data` 成功后调用 `notify({kind:"frame_data_updated",frameId,linkId,sourceId,sourceVersion})` 并递增 `frameDataUpdateCount`。
- **K03 数据组版（独立链接图框）**：
  - `add_data_frame(artboard_id, layer_id, source_id, source_version, data, panel_label="A", x, y, width, height, name=None, style=None, locked=False, visible=True)`：`source_id` 非空、`source_version` 整数 >=1、`panel_label` 非空；外框样式默认 `{fill:"#FFFFFF",stroke:"#222222",strokeWidth:1}`；`content` 支持 `{"kind":"bars","categories":[...非空字符串...],"values":[...非负有限数...]}` 与 `{"kind":"points","points":[[x,y],...]}`（其它 kind `unsupported_capability/unsupported_frame_data_kind`，坏结构 `validation_failed/invalid_frame_data`）；绑定 `binding={linkId,sourceId,sourceVersion,bindingVersion:1,contentDigest:"sha256:"+canonical(data),frozen:false}`；数据深拷贝存入会话。
  - `update_frame_data(frame_id, source_version, data, source_id=None)` / `refresh_frame(...)`：仅修改该图框的 `content`、`binding.sourceVersion`、`binding.bindingVersion+1`、`binding.contentDigest`；绝不改 `x/y/width/height/style/panelLabel/linkId/layerId/artboardId`、其他对象、画板/图层顺序。错误全部 PACT ErrorResponse 且快照逐字段不变、不调用 `recalc_port`、不保留部分修改：未知图框 `not_found/frame_not_found`；非图框 `type_mismatch/not_a_data_frame`；锁定 `invalid_command/object_locked|layer_locked`；冻结 `invalid_command/frame_frozen`（`set_frame_frozen(frame_id,bool)` 可切换）；`source_id` 与绑定不一致 `validation_failed/source_id_mismatch`；非法 `source_version` `validation_failed/invalid_source_version`；缺失数据 `not_found/source_data_missing`；不支持/坏数据 `unsupported_capability/unsupported_frame_data_kind` / `validation_failed/invalid_frame_data`。
  - `get_frame_binding(frame_id)`/`frame_provenance(frame_id)` 返回 `frameId/linkId/binding/sourceId/sourceVersion/bindingVersion/contentDigest/frozen/panelLabel/geometry/style/contentKind`。
  - 同一数据传递给两个独立会话时各自深拷贝，画板位置/图层/对象/快照独立；更新一个文档的图框不改变另一文档（含同 sourceId），布局操作不改变图框内数据/绑定/外框。快照重开保留图框绑定/版式/位置并继续刷新/布局/撤销。
- **快照/撤销重做**：`undo()/redo()` 覆盖画板/图层/对象/图框/锁定/变换/布局/数据更新（空栈 `invalid_command/empty_undo_stack|empty_redo_stack`）；`to_snapshot()`/`snapshot_json()`/`from_snapshot(snapshot, session_id=..., recalc_port=...)` 保存/恢复画板、图层、对象、选择、计数、版本、`frameDataUpdateCount`、撤销重做栈；去 `sessionId` 快照一致。

### 2.2 `adapters/vector_render/`（确定性只读 SVG 渲染适配器，纯标准库）

- 文件：`envelope.py`、`svg.py`、`__init__.py`、`README.md`；仅导入 `copy/hashlib/json/math` 与同目录，无文件系统/网络/GUI/外部字体/位图栅格化。
- `render_svg(snapshot, artboard_id=None, format="svg", options=None)`：唯一支持格式 `"svg"`；返回 `schema=vector.svg.v1`、`renderer={name:"adapters.vector_render",version:"1.0.0"}`、`artboardId/width/height`、`svg` 文本、`svgBytes`、`svgSha256`、`layerOrder`、`exportedObjectIds/exportedObjects`（paintIndex/layerIndex/objectIndex/zIndex/locked/kind）、`skippedHiddenObjectIds/skippedHiddenLayerIds`、`lockedObjectIds`、`panelLabels`、`lockedIncluded/hiddenSkipped/noExternalResources`；`render_document` 按 `artboardOrder` 返回各画板渲染结果。
- SVG 序列化：XML 头；`<svg width height viewBox data-artboard-id data-renderer>`；画板背景；按 `layerOrder` 输出可见图层组（`data-layer-id/index/locked`），按 `objectOrder` 输出对象组（`data-object-id/kind/z-index/locked`）：`rect`/`ellipse` 几何与样式；数据图框输出 `rect[data-role=frame-outer]`、`text[data-role=panel-label]`（XML 转义文本、通用 `sans-serif`、不嵌外部字体）、`g[data-role=frame-content]` 内 bars（`rect[data-bar-index]`）或 points（`circle[data-point-index]`）以及绑定属性 `data-link-id/data-panel-label/data-source-id/data-source-version/data-binding-version/data-content-digest/data-frozen`。
- 锁定/不可见规则：锁定可见对象（含锁定图层内对象）**包含**在导出中并标 `data-locked="true"`；隐藏对象/隐藏图层内对象**跳过**，分别列入 `skippedHiddenObjectIds`/`skippedHiddenLayerIds`；顺序与 `exportedObjectIds` 一致。数值格式化确定（最多 6 位小数、去尾零、`-0` 归一 `0`），无时间戳/随机/外部资源，相同快照输出完全一致。
- 显式拒绝（PACT `unsupported_capability`/`unsupported_format`/`validation_failed`/`invalid_request` ErrorResponse）：非 SVG 格式（pdf/png/jpg/tiff/ai/ait/eps 等）`unsupported_export_format`；外部字体/嵌入字体/栅格化/DPI/蒙版/裁切/透明度/CMYK/色彩配置/滤镜等选项 `unsupported_render_option`；未知对象 kind/形状类型/内容 kind `unsupported_object_kind`/`unsupported_shape_type`/`unsupported_frame_data_kind`；未知 schema `unsupported_format/unsupported_snapshot_schema`；缺字段/非法数字 `validation_failed/invalid_snapshot`；未知画板 `not_found/artboard_not_found`。`capabilities()` 登记格式 supported/degraded/rejectedWith、`featureMatrix`（K04–K08 `unsupported_capability`、真实桌面/原生 `.ai` `unverified_external`）、`noExternalResources/noBitmapRasterization/noExternalFonts/originalWriteEnabled=false`。

### 2.3 能力差异与外部未验（`editors/vector/profiles.py`）

- 内部参考配置 `illustrator-style`（`referenceKind=internal-reference-profile`；明确不是真实 Illustrator 验收）；声明 ID 方案、坐标/图框语义、图层与导出顺序、`marqueeBoundaryRule`、锁定语义、重算隔离。
- 10 项能力：`supported=3`（`K01_selection_and_transform`、`K02_artboards_layers_zorder_lock_align`、`K03_linked_data_frames_layout`）；`limited_degradation=1`（`svg_render_subset`：仅确定性 SVG 文本/字节、rect/ellipse/bars/points、锁定/隐藏/面板字母规则，无外部字体/高级特性）；`unsupported=5`（`K04_paths_anchors_bezier_boolean`、`K05_typography_fonts_subscript`、`K06_pdf_raster_full_scientific_svg_export`、`K07_color_management_masks_clipping`、`K08_adobe_illustrator_ai_native_roundtrip`）；`unverified_external=1`（`illustrator_desktop_native_ai_external`）。`capability_diff()` 深拷贝隔离并附 `unsupportedCodes`。
- `unverified_external_report()`：`verified=false`；策略不启动 Adobe Illustrator/GUI、不下载/安装、不读写用户工程/字体/配置、原生 `.ai/.ait/.pdf` 未实现；`nativeFormats=[".ai",".ait",".pdf"]`；features 全 false；外部验证需主人批准隔离环境与离线原生夹具另证。

## 3. 影响对象、兼容、限制与回退

- 新增：`editors/vector/`（`__init__.py`、`envelope.py`、`profiles.py`、`session.py`、`README.md`）；`adapters/vector_render/`（`__init__.py`、`envelope.py`、`svg.py`、`README.md`）；`tests/vector/`（`run_tests.py` 仅标准库薄入口、`README.md`）；`tools/vector/run_vector_tests.py`（22 断言：B01–B08、R01、R01b、R02、K01_01–03、K02_01–03、K03_01–03、C01–C02）；`docs/workstation/evidence/MOD-K/MOD-K-build-01/`（14 文件含 ADR-11、README、WORKLOG、00–09）。
- 修改交接资料：`docs/workstation/tasks.json`（MOD-K 状态/owner/evidence/resume/current）、`HANDOFF.md` 顶部条目、`STATUS.md`（`check.py --sync`）。
- 未修改：`contracts/`（56 文件 0 差异）、`core/`、`shell/`、`hosts/`、既有 `editors/`/`adapters/`/`workers/`、`demo/s1`/`demo/s2`、既有测试、旧证据、正式应用源码、夹具；prestate 1338 个受保护旧文件 0 变化、参考夹具 7 文件 0 变化；git index 空、未提交/推送。
- 既有模块缺口（已报告未改）：仓库无既有科研矢量组版或只读 SVG 渲染适配器；`editors/slides` 等既有编辑器不可跨编辑器导入，新增独立 `editors/vector` 与 `adapters/vector_render`（由调用方将快照字典传给适配器），无新建存储层。
- 已知限制：仅矩形/椭圆基本形状与对齐包围盒（无旋转/锚点/路径/贝塞尔/布尔）；无排字/字体替换/上下标；无 PDF/PNG/完整 SVG；无色彩管理/透明度/蒙版/裁切；无 `.ai` 原生读写；图框内容仅 bars/points 简单数据；面板字母为纯文本；渲染数字最多 6 位小数（仅影响 SVG 文本，会话几何为全浮点）；`selectionIds` 随快照保存/撤销恢复；`frameDataUpdateCount` 为累计诊断计数，不随撤销递减；布局/图层操作不会局部改变整份 SVG 的图层组顺序（导出顺序改变是 K02 预期行为），但图框组/内容/绑定/其他文档与统计重算通知保持为 0/不变；`recalc_port` 仅图框数据更新成功后通知。
- 未验：真实 Adobe Illustrator 桌面软件、原生 `.ai/.ait/.pdf` 往返/可编辑原生图层、PDF/位图/完整科学 SVG 导出、K04–K08、外部字体/字体替换、色彩管理/蒙版/裁切、GUI/输入法/录屏、Windows/Linux、并发/性能门槛（PLAN 26–30）；未下载/安装/启动任何 GUI/Illustrator，未读取/写入用户工程/字体/配置。
- 回退：删除新增 `editors/vector/`、`adapters/vector_render/`、`tests/vector/`、`tools/vector/`、`docs/workstation/evidence/MOD-K/`；把 `tasks.json` MOD-K 恢复 `state=TODO`、`owner=""`、`evidence=[]`、`blocker=""`、`reviewer=""`、原 `resume`（「先做两个有独立链接的图框」），删除 HANDOFF 顶部 MOD-K 条目并运行 `check.py --sync`；既有模块/旧证据/正式应用/夹具未改，回退不影响既有验收与 M1。
