# editors/slides（MOD-G PowerPoint 演示，内部无头子集）

第一版内部可用演示编辑器会话，纯 Python 3.9 标准库，无 GUI/窗口/播放，不导入 `core/`、`shell/`、`hosts/`、`adapters/`、`workers/` 或其他编辑器（遵守 ARCH-01 分层）。状态由本会话唯一持有，外部格式读写由 `adapters/slide_formats/` 负责；跨模块结果以普通 JSON 字典传入（不导入其他编辑器内部类型）。

## 数据模型（`slides.presentation.v1`）

- 演示文稿：`presentationId`、`title`、EMU 画布 `slideWidth=12192000` × `slideHeight=6858000`（16:9 默认）、`presentationVersion`（`r1` 起单调递增）。
- 母版/版式：`masterId`、`layoutId`、主题色、占位符定义（`placeholderId` `m-ph-*`/`l-ph-*`、类型 `title`/`body`（G04 扩展支持 `picture`）、`idx`、几何与样式）。默认提供 `master1` + `layout1`（标题和内容）。G04 使用后新增可选 `design` 状态（`slides.design.v1`）及母版/版式/占位符/本地覆盖字段，详见下文；未使用 G04 时快照键集合与对象形状保持旧版完全不变。
- 页（幻灯片）：`slideId`（`sN`）、`layoutId`、`masterId`、`shapes`（数组顺序为层级 z-order，索引 0 最底、末尾最顶，对外 `zIndex=index+1`）、`notes`（`notesId` `nN` + `text`）。
- 形状：`shapeId`（`shN`）独立于所在页；`kind` 为 `textbox`/`shape`/`placeholder`/`group`/`chart`。几何 `x,y,width,height` 为整数 EMU；`rotation` 预留 0。文本形状含 `paragraphs`，每段有独立稳定 `paragraphId`（`paraN`）、`text`、`level 0..8`、`alignment`、`style`（`fontSize/bold/italic/color`）。
- 占位符：`placeholderId`（`phN`，与 `shapeId` 不同命名空间）、`placeholderType`、`idx`；插入新页时按版式定义实例化并分配新的 `shapeId`/`placeholderId`/`paragraphId`。
- 组合：`shapeId` + 独立 `groupId`（`grpN`）；子形状保留各自 `shapeId` 并带 `groupId`、按相对顺序存入 `children`。组合只允许顶层、非嵌套；子形状几何由组合控制，整体平移会同步平移子形状；支持 `ungroup_shape` 恢复顶层顺序并去掉 `groupId`。
- 科研图表：`kind="chart"`，`chartMode="dynamic"|"frozen"`，`frozen` 布尔，`sourceId`、`sourceVersion`、`binding`（`sourceId/resultVersion/inputDigest/graph` 普通 `prism.graph.v1` 字典）、`graphData`（plain summary：series/points/mean/analysisSummary 等）、`pngBase64`/`pngSha256`、`mime="image/png"`、`stale`、`pendingVersion`。`binding` 不引用其他编辑器内部对象。

ID 规则：插入/复制/删除/拖动换序/撤销重做后已有对象 ID 不变；插入新页/形状/段落/复制页分配新 ID，绝不复用旧 ID；`undo`/`redo` 每个用户命令一步（如对齐、分布、组合、文本段落编辑各一步）。快照恢复 `version` 同时恢复 `version_counter`（避免重开后版本回退）；`idSeed` 与内容扫描确保新 ID 继续单调。

## 主要接口（`SlidesSession`）

- 页面管理（G01）：`insert_slide(index=None, layout_id="layout1", title="", body="", slide_id=None)`、`duplicate_slide(slide_id, index=None)`（返回新旧 ID `idMap`，新页/形状/占位符/段落/备注 ID 全新）、`move_slide(slide_id, to_index)`（拖动换序，目标为最终 0 基索引）、`delete_slide(slide_id)`（至少保留一页）、`set_notes(slide_id, text)`、`undo()`/`redo()`、`thumbnails()`（顺序、标题、`notesId/notes`、`placeholderIds`、`shapeIds`）、`get_slide(slide_id)`、`structure(slide_id=None)`。
- 选区与对象（G02）：`select_shapes(shape_ids, mode="replace"|"add"|"remove"|"toggle")`（同一页、仅顶层形状，含包围框）、`clear_selection()`、`selection_state()`、`add_shape(...)`、`move_shape(shape_id, x=None, y=None)`、`align_shapes(align, shape_ids=None)`（`left/center/right/top/middle/bottom`）、`distribute_shapes(axis="horizontal"|"vertical", shape_ids=None)`（≥3 个，保持首尾外边界，夹缝等分整数 EMU，余数分给靠前的间隙）、`group_shapes(shape_ids=None)`、`ungroup_shape(shape_id)`、`reorder_shape(shape_id, "front"|"back"|"forward"|"backward")`、`shape_info(shape_id)`。
- 文本编辑：`set_shape_paragraphs(shape_id, paragraphs)`（按位置复用已有 `paragraphId`、保留未指定样式/对齐/层级、超出的新段分配新 ID；可对组合内子形状编辑，不改变几何/组合/层级）、`set_paragraph_text(shape_id, paragraph_id, text)`、`set_shape_text(shape_id, text)`。
- 科研图表（G03）：`paste_chart(slide_id, graph_binding, x, y, width, height, frozen=False, name=None)`、`publish_source(payload)`（保存源并只把受影响的动态图标 `stale/pendingVersion`；冻结图完全不动）、`refresh_dynamic()`（只更新动态图，原子替换 binding/graphData/png/hash/版本；保持 `x,y,width,height,rotation`、z-order、组合归属不变；冻结图不更新并列入 `frozenUntouched`；缺源/坏图记 `errors` 并标 stale）、`chart_objects(slide_id=None)`、`locate_chart(shape_id)`（返回模式/冻结、绑定版本、`sourceVersion`、`currentSourceVersion`、`analysisSummary`、图框、`pngSha256`、`sourceTrace`：来源版本、版本是否可用、条目摘要、冻结时固定版本 `frozenAtVersion`、`traceable`；动态/冻结重开后均可反查来源版本）。
- 快照/重开：`to_snapshot()`（`slides.presentation.v1`，含 masters/layouts/slides/sources/sourceHistory/idSeed/selection/version；仅 G04 状态存在时可选追加 `design` 键）、`snapshot_json()`、`export_snapshot()`（给适配器的中性快照；保留可选 `design` 但仍移除 sessionId/selection/selectionSlideId）、`from_snapshot(data, session_id=None)`（含 `design` 时严格校验）。
- G06 图片裁切/表格结构（内部无头扩展）：`insert_image_shape(slide_id, png, x=0,y=0,width=1000000,height=1000000, name=None, shape_id=None, alt_text=None)`、`set_image_crop(shape_id,left,top,right,bottom)`、`reset_image_crop(shape_id)`、`get_image_info(shape_id)`、`list_images(slide_id=None)`；`insert_table_shape(slide_id, rows, cols, x=0,y=0,width=1000000,height=1000000, data=None, name=None, shape_id=None, col_widths=None, row_heights=None)`、`insert_table_row(shape_id,index,data=None)`/`delete_table_row`/`insert_table_column(shape_id,index,data=None)`/`delete_table_column`、`set_table_cell(shape_id,row,col,text=None,style=None,alignment=None)`、`get_table_info(shape_id)`、`list_tables(slide_id=None)`、`g06_capability_report()`、`g06_unverified_external_report()`。新增纯标准库模型模块 `media.py`，详见下方 G06 章节；含 image/table 形状的 `export_snapshot()` 显式抛出 ValueError（PPTX 适配器未改，不能原生导出裁切/表格，拒绝而非静默丢数据）。
- G05 放映/演讲者视图（内部无头扩展）：`start_show(from_slide_id=None)`、`exit_show()`、`get_show_state()`、`get_show_view()`、`show_next()`/`show_prev()`/`show_goto(slide_id=None,index=None)`/`show_first()`/`show_last()`（别名 `next_slide`/`prev_slide`/`goto_slide`/`first_slide`/`last_slide`）、`set_show_view("audience"|"presenter")`（别名 `enter_presenter_view`/`switch_to_presenter`/`enter_audience_view`/`switch_to_audience`）、`get_audience_view()`/`audience_view()`、`get_presenter_view()`/`presenter_view()`、`tick(seconds=1)`、`g05_capability_report()`、`g05_unverified_external_report()`。新增纯标准库模型模块 `show.py`，详见下方 G05 章节；放映状态为瞬态，不进入快照/撤销栈。
- G04 主题/母版/版式/占位符（内部无头扩展）：`register_theme(theme)`、`apply_theme(theme, slide_id=None)`（`slide_id=None`/`"all"` 演示级；指定 slideId 仅该页）、`get_theme(theme_id)`、`list_themes()`；`create_master`/`clone_master`/`update_master`/`delete_master`/`list_masters`/`get_master`；`create_layout`/`clone_layout`/`update_layout`/`delete_layout`/`list_layouts`/`get_layout`；`set_slide_layout(slide_id, layout_id)`、`get_placeholder`、`set_placeholder_text(slide_id, placeholder_id, text)`；`set_slide_size(width, height)`/`get_slide_size()`（别名 `set_page_size`/`get_page_size`）；`set_local_override(shape_id, x/y/width/height/style/alignment/fill/line)`、`reset_local_override(shape_id, properties=None)`、`get_shape_style(shape_id)`、`get_effective_style(shape_id)`；`g04_capability_report()`、`g04_unverified_external_report()`。新增纯标准库模型模块 `design.py`，详见下方 G04 章节。
- STORE-01 hooks（与 Document/Grid/Prism 同约定，不直接导入 core）：`open_from_store(store, asset_id, ...)`、`resume_from_store(store, store_session_id, ...)`、`persist_draft(command_id=None, actor="user")`、`commit_to_store(idempotency_key, actor="user")`（幂等回执重放；同 key 改内容返回 `idempotency_conflict`；原件写入保持关闭）。

所有变更返回 PACT 1.0.0 风格 `ok(...)` / 冻结错误码的 `ErrorResponse`（`invalid_request`、`validation_failed`、`not_found`、`unsupported_operation` 等冻结错误码；错误 `traceId=slides-NNNN`）。

## 图表刷新与冻结语义

- `paste_chart` 接收 `prism.graph.v1` 字典，内部用 `imaging.extract_graph_summary` 提取 plain 摘要，并用自带的确定性 PNG 渲染器生成 120×80 图像（不导入 `editors/prism` / `editors/document`）。同一图同一版本渲染散列相同。
- 动态图与冻结图最初可带相同 `pngSha256`，但 `chartMode/frozen` 不同；`publish_source` 后只有动态图标 `stale=true`/`pendingVersion`；`refresh_dynamic` 后动态图版本/散列/摘要变、图框不变，冻结图版本/散列/摘要/图框逐字段不变。
- `source_history` 保存各来源版本（包括粘贴时由 binding 登记的版本），用于 `locate_chart` 追踪冻结图原始版本；快照包含它。PPTX 重开后来源历史不在包内，但形状元数据/图像/摘要自身构成可追溯快照，`sourceTrace.versionAvailable=true`、`traceable=true`，后续 `publish_source`+`refresh_dynamic` 仍只更新动态图。

## 未实现与未验（内部子集边界）

- 无 GUI/窗口/菜单/输入法/剪贴板/拖拽交互/放映/演讲者视图/录屏；无字体排版渲染、分页/自动缩放、缩略图图像（仅确定性缩略图元数据）。
- G04 仅实现内部无头主题/多母版/多版式/占位符与本地覆盖模型；真实 PowerPoint/WPS 主题/版式/占位符交互、完整原生 OOXML 主题/母版/版式写盘与目视验收未实现/未验。G05 仅实现内部无头单会话逻辑放映/观众视图/演讲者视图/备注隔离与退出恢复；真实 PowerPoint/WPS 放映、演讲者控制台、双屏/投影输出、渲染与目视验收未实现/未验。G06 仅实现内部无头 PNG 结构校验/源像素逻辑裁切与恢复、简单二维表格/行列结构编辑与单元格文本/样式/对齐；无真实像素重采样/渲染、合并单元格/公式/富文本/自动行列高、真实 PowerPoint/WPS 图片裁剪/原生表格编辑与原生 OOXML image crop/table 写盘（PPTX 适配器未改，`export_snapshot` 对含 image/table 形状显式拒绝）。未实现动画与切换（G07）、音视频媒体/交换（G08）；未实现批注/修订/批处理/插件。
- 无跨进程并发/多用户、大文件性能/PLAN 第 27 节 P95 门槛验证；未接真实实验目录（STORE 草稿/提交只写沙盒，原件写入关闭）。
- 真实 PowerPoint/WPS/LibreOffice/ONLYOFFICE 重开、放映与导出未启动未验；PPTX 适配器仅做轻量 OOXML 结构往返/显式有限降级（详见 `adapters/slide_formats/README.md` 与 ADR-04）。


## G04 扩展：主题、多母版、多版式、占位符与本地覆盖（内部无头）

模型模块 `editors/slides/design.py`（纯标准库 `copy`/`re`，无文件系统/GUI/Office/网络）提供主题规范化、占位符定义校验、本地覆盖校验、严格 `design` 快照校验与能力/外部未验报告；`session.py` 增量集成以下 API（旧 `tests/slides` 57/0、demo02/03、旧快照/PPTX 兼容保持不变）：

### 主题与继承
- 内置主题 `theme1`（实验档案，颜色沿用旧默认 `accent1 #195BBD`/`accent2 #D9534F`/`text1 #202733`/`background1 #FFFFFF`，字体 `Aptos Display`/`Aptos`）与 `theme2`（高对比）；`register_theme(theme)` 注册自定义主题：严格键 `themeId`/`name`/`colors`/`fonts`，`themeId` 稳定标识，`name` Unicode 非空 ≤100，`colors` 必填 `background1/text1/accent1/accent2` 且可选 `background2/text2/accent3..6` 均为 `#RRGGBB`，`fonts` 恰含 `heading/body` 非空 ≤120；重复/缺字段/坏颜色/未知字段等稳定拒绝且原子。`apply_theme(theme, slide_id=None)` 接受主题 ID 或主题对象（新 ID 自动登记；同 ID 不同内容拒绝 `theme_id_conflict`）；`slide_id=None`/`"all"` 为演示级切换并清除按页主题覆盖，指定 slideId 仅对该页生效；`list_themes()`/`get_theme(theme_id)` 查询。
- 演示级主题写入各母版 `theme`、母版/版式占位符定义样式中的主题色/字体角色；各页占位符按（按页主题或演示主题）取 `text1` 颜色与 `heading/body` 字体；未设本地覆盖的非占位文本形状同步继承主题 `text1`/`body` 字体；显式本地覆盖（`localOverrides`）的 `color/fontFamily/fontSize/bold/italic/alignment/frame/fill/line` 在主题/版式切换后原样保留。旧版在首次 G04 操作时会把已移动/已改样式的占位符与文本形状差异转录为本地覆盖，避免丢失本地修改。
- 占位符有效样式优先级：主题默认（颜色/字体/标题字号加粗）← 母版/版式占位符定义的 `fontSize/bold/italic/alignment` ← 形状 `localOverrides`（`frame` 局部几何、`style` 局部字体/字号/粗斜/颜色、`alignment`、`fill`、`line`）。`get_shape_style(shape_id)`/`get_effective_style(shape_id)` 返回 `inherited`、`localOverrides`、`effective`（几何/样式/对齐/填充/线）及 `themeId`、`orphan`；`set_local_override(...)` 记录并即时生效；`reset_local_override(shape_id, properties=None)` 清除全部或指定类别后恢复版式默认（孤儿占位符无版式默认时拒绝 `placeholder_not_in_layout`）。

### 多母版、多版式与页面尺寸
- `create_master(name, placeholders=None, master_id=None)`/`clone_master(master_id, name=None, new_master_id=None)`/`update_master(master_id, name=None, placeholders=None)`/`delete_master(master_id)`/`list_masters()`/`get_master(master_id)`；`create_layout(name, master_id="master1", placeholders=None, layout_id=None)`/`clone_layout(layout_id, name=None, new_layout_id=None, master_id=None)`/`update_layout(layout_id, name=None, master_id=None, placeholders=None)`/`delete_layout(layout_id)`/`list_layouts(master_id=None)`/`get_layout(layout_id)`。稳定 ID：自动 `masterN`/`layoutN`/`ph-def-N`（计数器保存在 `design.counters`，删除后不复用），显式 ID 需 `[A-Za-z][A-Za-z0-9_-]{0,63}` 且唯一；母版/版式名称 Unicode 非空 ≤100。
- 占位符定义 `{placeholderId, placeholderType(title/body/picture), idx(1..1000 唯一), x,y,width,height(整数 EMU，非负/正且 ≤100000000), style(可选 fontSize/bold/italic/color/fontFamily), name?, alignment?}`；非法类型/越界/重复 ID/重复 idx/未知字段拒绝。默认 `master1`/`layout1` 保持旧结构/旧行为；默认母版/版式不可删除（`default_master_protected`/`default_layout_protected`）；被版式使用的母版（`master_in_use`）或被页使用的版式（`layout_in_use`）拒绝删除并原子无副作用。
- 页面尺寸为演示级 `slideWidth/slideHeight`：`set_slide_size(width, height)` 显式修改（整数 100000..100000000，否则 `invalid_slide_size`），`get_slide_size()` 返回宽高与约分比例字符串（16:9 默认 12192000×6858000，4:3 9144000×6858000）；主题、母版、版式切换不改变页面尺寸/比例；尺寸变更入撤销/重做并反映到快照/导出。

### 版式切换、占位符内容与孤儿规则
- `set_slide_layout(slide_id, layout_id)`：先按 `placeholderType+idx`、再按同 `placeholderType` 匹配新版式占位符，保留已有形状的 `shapeId`/`placeholderId`/段落 ID/文本/本地覆盖，并更新其 `idx`/继承几何与样式；新版式多余占位符实例化为新占位符形状（新 `shN`/`phN`/`paraN`）；新版式缺少对应占位符时**不丢内容**：保留为孤儿占位符 `orphan=true`、`orphanReason="layout_placeholder_missing"`，切换回含匹配占位符的版式时自动重新挂接并清除孤儿标记。
- `set_placeholder_text(slide_id, placeholder_id, text)` 编辑占位符文本（保留首段 `paragraphId`）；几何/样式/对齐用 `set_local_override`/`reset_local_override`；各页占位符独立，不跨页串内容。
- 未知/非法 slide/master/layout/placeholder/shape 引用、重复 ID/占位符/主题、非法颜色/字体/尺寸/帧/对齐/覆盖字段等均返回 PACT 1.0.0 `ErrorResponse`（稳定 `reason`）并原子回滚（快照/版本/撤销栈不变）。

### 快照、重开、撤销与兼容
- 未使用 G04 时 `to_snapshot()` 仍恰为旧 15 键（`schema/sessionId/presentationId/title/slideWidth/slideHeight/version/masters/layouts/slides/sources/sourceHistory/idSeed/selection/selectionSlideId`），母版/版式/幻灯片记录无 G04 字段，旧快照可读。
- 使用 G04 后快照追加可选 `design` 键：`{schema:"slides.design.v1", themeId, themes:[自定义主题...], slideThemes:{slideId:themeId}, counters:{master,layout,placeholderDef}}`；同时母版/版式/占位符/形状可带 G04 字段（`theme` 规范化、5 键占位符样式、`localOverrides`、`orphan`/`orphanReason`、形状 `g04Managed`）。`from_snapshot` 含 `design` 时严格校验：design 键精确、主题已规范化/唯一/不覆盖内置、活动/按页主题与 slide 引用有效、计数非负、母版/版式/占位符定义/页布局归属/形状帧/placeholder 类型/孤儿与版式匹配一致性/本覆盖合法；非法一律 `ValueError` 且不修改输入。重开后 `design`、主题/自定义主题/按页主题、多母版/多版式、占位符内容/本地覆盖/孤儿标记、页面尺寸、幻灯片/图表/备注/组合与版本一致，可继续操作。
- `_state`/`_restore` 纳入 `g04` 与页面尺寸：所有 G04 写操作（注册/应用主题、母版/版式增删改克隆、版式切换、占位符文本、本地覆盖设置/重置、页面尺寸、以及后续触发的同步）各为一步 undo/redo，失败操作原子恢复。
- PPTX 适配器 `adapters/slide_formats` 未改：旧最小 `master1/layout1/theme1` 部件往返与旧快照兼容保持；对含 G04 的快照 `serialize_snapshot` 可确定性写出（形状几何/样式为同步后的有效值，最小母版/版式/主题部件），但 `design`/主题库/按页主题/`localOverrides` 区分/孤儿标记不进入 OOXML 往返，`open_bytes` 重开得到无 `design` 的旧形状快照；真实 PowerPoint/WPS 重开与完整主题/母版/版式/占位符部件写盘未验（显式降级登记）。

### 能力差异与未验（G04）
- `g04_capability_report()`：profile `powerpoint-theme-master-layout-g04-headless`（task `EXT-G04`、catalogId `G04`、gapCardId `GAP-EXT-powerpoint-G04-macos-arm64`、`notRealDesktopAcceptance=true`）；共 11 项：`supported=6`（主题注册/应用/继承；多母版/版式管理；版式切换映射/孤儿/新占位符；本地覆盖/有效样式/重置；页面尺寸/比例保留与显式设置；可选 design 快照/严格校验/重开/撤销/旧形状兼容）、`limited_degradation=2`（有限文本样式/简化主题，无 CSL/复杂效果/字体嵌入；PPTX 适配器最小部件且设计状态不回写）、`unsupported=1`（真实 PowerPoint/WPS/GUI 主题/母版/版式/占位符交互与完整原生部件）、`unverified_external=2`（真实 PowerPoint/WPS 重开/呈现对拍；真实 GUI/目视验收）。`g04_unverified_external_report()` 的 `verified=false`、8 features 全 false，并声明未下载/安装/启动任何桌面软件/GUI、未读写真实演示文稿/配置。


## G05 扩展：放映、观众/演讲者视图与备注隔离（内部无头）

模型模块 `editors/slides/show.py`（纯标准库 `copy`，无文件系统/GUI/真实时钟/随机/Office/网络）提供视图与 tick 参数校验、`G05_PROFILE`/能力报告（11 项：supported 6/limited_degradation 2/unsupported 1/unverified_external 2）和外部未验报告（`verified=false`，8 features 全 false，未下载/安装/启动 PowerPoint/WPS/LibreOffice/GUI/投影/显示驱动或读写真实演示文稿/配置）；`session.py` 增量集成以下 API（既有 tests/slides、ext_g04、旧快照/PPTX 保持兼容）：

### 状态与生命周期
- 放映状态 `self.show` 为**瞬态**，不写入 `to_snapshot()`/`export_snapshot()`/`from_snapshot`、不进入 `undo/redo`、不改变 `presentation_version`/`slides`/选择/备注/主题/版式/页面尺寸；重开的会话 `get_show_state().active=false`。`showId` 由会话内 `show_seq` 确定性生成 `show1`/`show2`…（同一会话退出后再开递增，重开快照后重新从 show1 开始）。
- `start_show(from_slide_id=None)`：空演示拒绝 `validation_failed/show_no_slides`；显式 `from_slide_id` 必须为非空字符串且存在（非法 `invalid_show_start`，未知 `not_found/slide_not_found`）；未给时从当前 `selection_slide_id`（若有效）开始，否则从第一页开始。记录 `showId`/`active=true`/`mode="audience"`/`originSlideId`/`originIndex`/`startSlideId`/`startIndex`/`currentSlideId`/`currentIndex`/`slideOrder`（开始时页顺序快照）/`totalSlides`/`elapsedSeconds=0` 并保存 `originSelection`/`originSelectionSlideId`。已放映时再次 `start_show` 拒绝 `invalid_request/show_already_active` 且原子不变。
- 放映期间演示文稿处于只读保护：所有经 `_perform_change` 的编辑（页/形状/文本/备注/主题/母版/版式/覆盖/尺寸/字段发布/刷新等）、`select_shapes`/`clear_selection`、`undo`/`redo`、`publish_source`/`refresh_dynamic` 返回 `invalid_request/show_active` 且不改任何状态；可继续调用只读查询与 G05 视图/导航 API。

### 导航与边界
- `show_next()`/`show_prev()`/`show_goto(slide_id=None, index=None)`/`show_first()`/`show_last()` 与别名 `next_slide`/`prev_slide`/`goto_slide`/`first_slide`/`last_slide` 均作用于放映开始时记录的 `slideOrder`（两轮放映间 `move_slide` 的新顺序生效；放映中禁止编辑）。`next` 在末页、`prev` 在首页停留并返回 `noChange=true`；`show_goto` 必须恰给 slideId 或 0 基 index（非法 `invalid_show_target`/`invalid_show_index`，越界 `validation_failed/show_index_out_of_range`，未知 slideId `not_found/slide_not_found`，已在演示但不在顺序中 `show_target_not_found`，同目标 `noChange=true`）。未放映时所有导航/视图切换/观众/演讲者/退出/tick 返回 `invalid_request/show_not_active`。导航/视图/退出不改快照/版本/撤销栈/编辑内容/选择。

### 观众视图（严格不含备注）
- `get_audience_view()`/`audience_view()`（未放映 `show_not_active`）每次从当前页现场构造纯 JSON：`showId/active/mode="audience"/view="audience"/slideId/index/slideNumber/totalSlides/layoutId/masterId/slideWidth/slideHeight/themeId/shapes`；`shapes` 是当前页按 G04 同步后的可见形状公共副本（文本/占位符/几何/样式/有效本地覆盖/孤儿标记/组合子形状/zIndex）。**不读取/不复制** `slide.notes` 或任何 `notes/notesId/notesText/speakerNotes` 键，不包含下一页预览、计时等演讲者专用数据；即使处于 presenter 模式查询观众视图仍返回相同安全结构。当前页与全部其他页的备注文本（包含 Unicode/中文/emoji/长文本唯一标记）都不会出现在观众视图键或任意字符串中。

### 演讲者视图与视图切换
- 默认 `start_show` 后 `mode="audience"`；`set_show_view("audience"|"presenter")`（非法 `invalid_show_view`；同模式 `noChange=true`；别名 `enter_presenter_view`/`switch_to_presenter`/`enter_audience_view`/`switch_to_audience`）只切换 `show.mode`；`get_show_state()`/`get_show_view()` 返回 `active/mode/view/showId/origin/start/current/slideNumber/total/slideOrder/elapsedSeconds` 等。
- `get_presenter_view()`/`presenter_view()` 仅在 `presenter` 模式可用（audience 模式拒绝 `invalid_request/show_not_presenter_view`）。返回当前页观众安全预览（同 `_audience_slide_payload`：`slideId/index/slideNumber/totalSlides/layoutId/masterId/slideWidth/slideHeight/themeId/shapes`）+ **当前页** `notesText`（空备注为 `""`）与 `notesId` + `nextSlide`（非末页为 `{slideId,index,slideNumber,title}`；末页为 `null`；不包含下一页备注）+ `originSlideId/originIndex/startSlideId/startIndex` + `elapsedSeconds`。备注只出现在演讲者视图；观众视图与普通快照均不含备注文本。
- `tick(seconds=1)` 确定性递增 `elapsedSeconds`（仅 active 放映；整数 0..86400 非 bool，否则 `invalid_show_tick`；不读取系统时钟、无随机/墙钟）；仅 `get_show_state`/`get_presenter_view` 显示 `elapsedSeconds`，观众视图不含计时字段。

### 退出回到原页与重复放映
- `exit_show()`：非放映拒绝 `show_not_active`；成功时恢复 `originSelection`/`originSelectionSlideId`（原始选择状态，退出后选择页回到起始原页），清除 `self.show`（`active=false`、`mode/view/showId=null`），返回 `exited=true`、`exitedShowId`、`restoredSlideId/restoredIndex`（起始原页）、`originSlideId/originIndex`、`currentSlideId/currentIndex/slideNumber`（起始原页）、`selection/selectionSlideId`；此后 `get_show_state()` 显示 inactive/无 showId/无视图并保留 `restoredSlideId/restoredIndex` 与原页信息，`get_show_view()` 为 mode/view/showId null。退出不改快照/版本/撤销栈/编辑内容/备注；再次 `start_show` 从新起点生成 `show2` 并正常工作；单页演示 next/prev 均 `noChange=true`，退出回 0 页。

### 能力差异与未验（G05）
- `g05_capability_report()`：profile `powerpoint-show-presenter-g05-headless`（task `EXT-G05`、catalogId `G05`、gapCardId `GAP-EXT-powerpoint-G05-macos-arm64`、`notRealDesktopAcceptance=true`）；11 项 summary `supported=6`（当前/指定页开始；导航与首尾边界；观众视图严格不含备注；演讲者视图当前备注/下一页/模式切换；退出回原页/恢复选择/重复放映；瞬态快照/G04 兼容/只读保护）、`limited_degradation=2`（单会话逻辑视图，无真实双屏/窗口/投影/渲染/动效；确定性 tick 非墙钟）、`unsupported=1`（真实 PowerPoint/WPS 放映控制台、双屏、原生放映设置部件）、`unverified_external=2`（真实 PowerPoint/WPS 放映/备注隔离/退出恢复对拍；真实 GUI/双屏/目视验收）。
- `g05_unverified_external_report()`：`verified=false`，8 features 全 false，声明未下载/安装/启动 PowerPoint/WPS/LibreOffice/双屏/GUI，未读写真实演示文稿/配置。
- PPTX 适配器与旧快照未改：放映状态瞬态不进入快照/导出，Notes 仍仅存在于 slide.notes（导出/重开兼容），真实放映/演讲者视图未提供原生 PPTX 部件写盘/回放（能力报告明确 unsupported/unverified）。


## G06 扩展：图片裁切与表格结构编辑（内部无头）

模型模块 `editors/slides/media.py`（纯标准库 `base64`/`copy`/`hashlib`/`json`/`re`/`struct`/`zlib`，无文件系统/GUI/外部解码器/第三方库/Office/网络）提供 PNG 结构校验、裁切/单元格/表格权重规范化、`validate_g06_snapshot` 严格校验、`G06_PROFILE`/11 项能力报告（supported 6/limited_degradation 2/unsupported 1/unverified_external 2）与外部未验报告（`verified=false`、8 features 全 false、未下载/安装/启动声明）；`session.py` 集成以下 API（旧形状/旧快照/G04/G05 保持兼容）：

### 图片形状与 PNG 校验
- `insert_image_shape(slide_id, png, x=0,y=0,width=1000000,height=1000000, name=None, shape_id=None, alt_text=None)`：`png` 接受原始 `bytes`/`bytearray` 或严格 `base64` 字符串；`decode_image_input` 严格 ASCII base64 校验；`validate_png` 用纯标准库校验 PNG 签名、IHDR 尺寸/位深/颜色类型/压缩/滤波/隔行、逐 chunk CRC（`zlib.crc32`）、至少一个非空 IDAT、IEND 空块且无尾随字节；限制单图 ≤5,000,000 字节、单边 ≤10,000 像素、总像素 ≤25,000,000；畸形返回稳定 PACT 错误 `invalid_image_data`/`invalid_image_png`/`image_dimensions_too_large`/`image_data_too_large` 且不改状态。几何沿用 `_validate_frame`（非法 `invalid_image_frame`）；名称默认 `"图片"` Unicode 去空白非空 ≤100；`alt_text` 可选 ≤500；显式 `shape_id` 需稳定标识且全演示唯一（重复 `duplicate_shape_id`）；未提供时分配 `shN`。
- 图片形状记录 `{shapeId, kind:"image", name, x,y,width,height, rotation:0, pngBase64(原始字节 base64), pngSha256, mime:"image/png", pixelWidth, pixelHeight, crop:{left,top,right,bottom}, altText?}`；原始 PNG 字节与摘要永不因裁切改变；`get_image_info` 返回原始尺寸/摘要/字节长度、`cropRect`/`effectiveSourceRect`、`effectivePixelWidth/Height`、`cropped`/`fullImage`、`effectiveAreaRatio`、显示框尺寸/名称/altText；`list_images(slide_id=None)` 列出；非图片/未知 shape 返回 `not_an_image`/`shape_not_found`；未知 slide `slide_not_found`。图片形状参与 z-order/selection/duplicate_slide（深复制独立）/G04 共存/G05 观众与演讲者视图（不泄露备注）。

### 图片裁切与恢复（核心验收）
- `set_image_crop(shape_id, left, top, right, bottom)`：单位为用户坐标系源 PNG 像素整数（非 bool），要求 `0 <= left < right <= pixelWidth`、`0 <= top < bottom <= pixelHeight`，否则稳定错误 `invalid_image_crop` 且原子；`crop` 记录源区域，`effectiveSourceRect` 即有效源像素矩形；显示框几何不变（不重采样/不修改 `pngBase64`/`pngSha256`）；相同裁切重复设置返回 `noChange=true`（幂等），连续不同裁切覆盖；`reset_image_crop(shape_id)` 恢复全图 `{0,0,pixelWidth,pixelHeight}`（已是全图返回 `noChange=true`），恢复后形状字段与裁切前逐字段一致，原图字节/sha 完全不变；裁切/恢复均入 undo/redo（可精确回退/重做）、放映中 `show_active` 拒绝。

### 表格形状与结构编辑（核心验收）
- `insert_table_shape(slide_id, rows, cols, x=0,y=0,width=1000000,height=1000000, data=None, name=None, shape_id=None, col_widths=None, row_heights=None)`：`rows` 非 bool 整数 1..50、`cols` 非 bool 整数 1..20（否则 `invalid_table_dimensions`）；几何正整数且 `width >= cols`、`height >= rows`（否则 `invalid_table_frame`）；`data=None` 生成空单元格，或严格 `rows×cols` 的二维列表，每格为字符串或 `{text,style,alignment}` 对象（缺省字段按默认/原值；维度/形状错 `invalid_table_data`，非法文本/样式/对齐分别 `invalid_cell_text`/`invalid_cell_style`/`invalid_cell_alignment`，文本 ≤1000 字符）；`col_widths`/`row_heights` 为长度分别等于 cols/rows 的正整数相对权重 1..1,000,000（默认全 1 = 均分；非法 `invalid_table_weights`）；名称默认 `"表格"` ≤100（非法 `invalid_table_metadata`）；显式 `shape_id` 规则同图片。
- 表格形状记录 `{shapeId, kind:"table", name, x,y,width,height, rotation:0, rows, cols, cells:[[{"text","style","alignment"}...]...], colWidths:[...], rowHeights:[...]}`；**单元格以行/列坐标为稳定定位（无持久每格 ID）**，按行优先二维数组存储；单元格默认样式 `{fontSize:14.0,bold:false,italic:false,color:"#202733"}`、对齐 `left`，`style` 允许 `fontSize/bold/italic/color/fontFamily`（颜色大写规范化）。`colWidths`/`rowHeights` 为相对权重，`get_table_info` 返回 `effectiveColWidths`/`effectiveRowHeights`（按权重比例缩放到形状 `width`/`height` 的整数且总和精确等于形状宽高，余数按索引顺序分配）与 `structureDigest`（rows/cols/cells/colWidths/rowHeights 的规范 JSON sha256）；`cellCount`、`cells` 2D 副本、`list_tables(slide_id=None)`。
- 行列结构编辑：`insert_table_row(shape_id, index, data=None)` 在 0..rows 插入（index==rows 追加），新行默认空单元格/可选长度 cols 的 data，`rowHeights` 插入权重 1，`rows+1`；`delete_table_row(shape_id, index)` 删除 0..rows-1 行及其权重，`rows-1`，删除最后一行拒绝 `invalid_table_dimensions`；`insert_table_column(shape_id, index, data=None)` 在 0..cols 插入，新列默认空/可选长度 rows 的 data，`colWidths` 插入权重 1，`cols+1`；`delete_table_column` 删除列及权重，删除最后一列拒绝 `invalid_table_dimensions`；index 非整数 `invalid_table_index`，越界 `table_index_out_of_range`；插入/删除保持其余单元格文本/样式/对齐随行列正确迁移、无丢格/错位/重行。`set_table_cell(shape_id,row,col,text=None,style=None,alignment=None)` 至少给一项（否则 `empty_cell_update`），按原单元格合并更新文本/样式/对齐（文本清空用 `text=""`），行列越界同样稳定错误；`get_table_info` 查询。
- 表格/图片可与 textbox/shape/placeholder/group/chart 共存，加入 z-order/selection/reorder/move_shape/duplicate_slide（独立深复制：副本改裁切或表格单元格不影响原形状）/G04 主题版式与本地覆盖/G05 放映视图（观众视图含表格单元格与图片元数据但无备注）。

### 快照、严格校验、撤销与导出降级
- 未使用 G06 时 `to_snapshot()` 仍精确旧 15 键/对象形状，旧 G04 `design`/G05 瞬态行为不变；使用 G06 仅在 slides 中增加 image/table 形状记录，不新增顶层快照键。`from_snapshot` 始终调用 `validate_g06_snapshot`（无 image/table 的旧快照直接通过；含新形状时严格校验 image/table 字段、PNG base64/签名/CRC/尺寸/sha256/pixelWidth/pixelHeight/crop、表格 rows/cols/cells 维度与每格 text/style/alignment、权重长度/范围、frame、rotation、shapeId 唯一、未知/缺失字段；非法抛 `ValueError` 且不修改输入）。重开后原图字节/摘要/crop、表格 cells/权重/结构摘要一致且可继续编辑；`_perform_change` 捕获 `MediaError` 返回稳定 PACT 错误并整态回滚；所有 G06 写操作入 undo/redo；G05 `show_active` 期间只读阻断；错误前后快照/版本/撤销重做/内容不变。
- **PPTX 导出显式拒绝**：`adapters/slide_formats` 未改，无法表示原生图片 crop (`srcRect`) 或原生表格 (`a:tbl`)；`export_snapshot()` 检测到任何 image/table 形状时显式抛出 `ValueError("G06 image/table shapes cannot be exported: ... explicit export rejection, no silent data loss")`，不静默丢数据；不含 G06 形状的旧文本/占位符/组合/图表/G04 deck 导出/重开行为完全不变（旧测试保持）。`to_snapshot()`/`snapshot_json()`/`from_snapshot` 仍完整往返 G06 状态。真实 PowerPoint/WPS 图片裁剪/原生表格/重开/渲染未验，能力报告登记为 limited/unsupported/unverified。

### 能力差异与未验（G06）
- `g06_capability_report()`：profile `powerpoint-image-crop-table-g06-headless`（task `EXT-G06`、catalogId `G06`、gapCardId `GAP-EXT-powerpoint-G06-macos-arm64`、`notRealDesktopAcceptance=true`）；11 项 summary `supported=6`（PNG 校验/插图/查询；裁切/恢复原图不可变；表格创建/单元格/结构；行列插删保持；重复/快照/撤销/严格校验/错误原子；旧/G04/G05 兼容与导出显式拒绝）、`limited_degradation=2`（权重均分与逻辑裁切无重采样/渲染；无合并单元格/公式/富文本/自动行列高）、`unsupported=1`（真实 PowerPoint/WPS 图片裁剪 UI、原生表格、原生 OOXML image crop/table 写盘）、`unverified_external=2`（真实重开裁切/表格结构对拍；真实 GUI/图片渲染/版式/目视/打印验收）。
- `g06_unverified_external_report()`：`verified=false`，8 features 全 false，nativeFormats `[".pptx",".ppt",".dps",".odp",".png"]`，声明未下载/安装/启动 PowerPoint/WPS/LibreOffice/GUI/图像编辑器/打印驱动，未读写真实演示文稿/图片/配置。
