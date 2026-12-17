# ADR-27　PowerPoint 图片裁切与表格结构编辑（EXT-G06）

- 工单：EXT-G06「PowerPoint 图片裁切与表格结构编辑（G06 扩展）」
- 负责人：叮咚鸡 DeepSeek V4.1 Flash 1214（工单 EXT-G06-build-01，2026-12-17）
- 范围：`editors/slides`（新增 `media.py`；最小修改 `session.py`/`README.md`）；`design.py`/`show.py`/`__init__.py`/`envelope.py`/`imaging.py`、`adapters/slide_formats`、其他编辑器/适配器/workers、`contracts/`、`fixtures/`、`demo/`、`catalog.tsv`、旧证据/旧 prestate、旧测试断言未改；28 个既有守卫 runner 中 27 个未改，仅 `tools/ext_g05/run_ext_g05_tests.py` 做 1 处最小透明同步（原/新散列 457313ee…/92dba43a…，详见 D8）。
- 状态：REVIEW（待独立复核，非 DONE）

## 1. 背景与目标

GAP-01 子卡 `GAP-EXT-powerpoint-G06-macos-arm64`（catalogId `G06`，P1）要求“裁切图片并修改表格行列；通过条件：裁切可恢复，表格结构保持”。MOD-G/G04/G05 已具备主题/母版/版式/占位符、备注、放映/演讲者视图、快照/undo，但无 image 形状（除 chart）、无源像素裁切/恢复、无原生表格结构与行列编辑。本卡在纯标准库、无头、无真实 PowerPoint/WPS/GUI/外部图像解码器条件下增量实现：严格 PNG 结构校验/图片插入与查询、不可变原图的可恢复逻辑裁切、简单二维表格创建/单元格编辑/行列插入删除与结构保持、严格快照校验/撤销重做、旧/G04/G05 共存、显式导出拒绝降级、能力差异/外部未验报告。

## 2. 关键决定

### D1. 图片形状与 PNG 校验（`media.py`）

- `insert_image_shape(slide_id, png, x=0,y=0,width=1000000,height=1000000, name=None, shape_id=None, alt_text=None)`：`png` 接受原始 bytes/bytearray 或严格 ASCII base64 字符串；`decode_image_input` 拒绝空/非 bytes-str/非法 base64/超 5,000,000 字节（`invalid_image_data`/`image_data_too_large`）。
- `validate_png` 仅用标准库 `struct`/`zlib.crc32`/`hashlib`：校验 PNG 签名、首块必须为 13 字节 IHDR 且宽高>0、位深∈{1,2,4,8,16}、颜色类型∈{0,2,3,4,6}、压缩/滤波为 0、隔行 0/1、无重复 IHDR、逐块 CRC 匹配、chunk 类型字母、至少一个非空 IDAT、IEND 为空且为最后一块、无尾随字节；宽高≤10,000 且总像素≤25,000,000；所有结构错误统一稳定 reason `invalid_image_png`，尺寸超限 `image_dimensions_too_large`；不进行像素解码/重采样/外部调用/文件写入。
- 形状记录 `{shapeId, kind:"image", name, x,y,width,height, rotation:0, pngBase64(完整原图字节 base64), pngSha256, mime:"image/png", pixelWidth, pixelHeight, crop:{left,top,right,bottom}, altText?}`；`shapeId` 未给分配 `_new_id("sh")`，显式需 `[A-Za-z][A-Za-z0-9_-]{0,63}` 且全演示唯一（`invalid_shape_id`/`duplicate_shape_id`）；名称默认 `"图片"` 去空白非空≤100、`alt_text` 可选≤500（`invalid_image_metadata`）；帧沿用 `_validate_frame`（负/零/非整数/ bool 等 `invalid_image_frame`）；未知 slide `slide_not_found`。`get_image_info` 返回原始摘要/字节长/尺寸、`cropRect`/`effectiveSourceRect`、`effectivePixelWidth/Height`、`cropped`/`fullImage`、`effectiveAreaRatio`、显示框尺寸、名称/altText/slideId；`list_images(slide_id=None)` 列出；非 image 形状 `not_an_image`，未知形状/页 `shape_not_found`/`slide_not_found`。图片形状追加到 `slide.shapes` 参与 z-order/selection/reorder/move/duplicate_slide（深复制独立）/G04 共存/G05 观众与演讲者视图。

### D2. 源像素裁切与恢复（核心验收）

- `set_image_crop(shape_id, left, top, right, bottom)`：`crop` 为原始 PNG 像素坐标系整数矩形（非 bool），严格 `0 <= left < right <= pixelWidth`、`0 <= top < bottom <= pixelHeight`，否则 `invalid_image_crop` 且整态原子；不修改 `pngBase64`/`pngSha256`/`pixelWidth/Height`/显示几何（逻辑裁切不重采样）；`get_image_info` 的 `effectiveSourceRect` 即当前 crop，`effectivePixel*`/`effectiveAreaRatio` 反映有效源区域；相同裁切重复设置返回 `noChange=true`（幂等），连续不同裁切覆盖。
- `reset_image_crop(shape_id)` 恢复全图 `{0,0,pixelWidth,pixelHeight}`；已是全图返回 `noChange=true`；裁切后 reset 后形状逐字段与裁切前完全一致（原图字节/sha 不可变）。裁切/恢复均入 undo/redo；G05 `show_active` 期间被只读保护拒绝；错误原子（快照/版本/undo/redo/内容/show 态不变）。

### D3. 表格形状、单元格与二维结构

- `insert_table_shape(slide_id, rows, cols, x=0,y=0,width=1000000,height=1000000, data=None, name=None, shape_id=None, col_widths=None, row_heights=None)`：`rows` 非 bool 整数 1..50（`MAX_TABLE_ROWS=50`）、`cols` 非 bool 整数 1..20（`MAX_TABLE_COLS=20`），否则 `invalid_table_dimensions`；帧正整数且 `width >= cols`、`height >= rows`（否则 `invalid_table_frame`）；`data=None` 生成默认空单元格，或严格 `rows×cols` 二维列表，每格为字符串或 `{text,style,alignment}` 对象（缺省键按默认/原值，未知键/非对象/维度错 `invalid_table_data`；文本非 str/超 1000 字符 `invalid_cell_text`；样式非对象/未知键/坏颜色/字号越界/非 bool 粗斜/fontFamily 非法 `invalid_cell_style`；对齐非 `left/center/right/justify` `invalid_cell_alignment`）；名称默认 `"表格"` 去空白非空≤100（`invalid_table_metadata`）；`col_widths`/`row_heights` 为长度等于 cols/rows 的正整数相对权重 1..1,000,000（默认全 1 = 均分；非法 `invalid_table_weights`）；显式 `shape_id` 规则同图片。
- 形状记录严格 12 键 `{shapeId, kind:"table", name, x,y,width,height, rotation:0, rows, cols, cells, colWidths, rowHeights}`；**单元格以行/列坐标为稳定定位（无持久每格 ID）**：`cells` 为 `rows` 行×`cols` 列二维列表，每格 `{text, style, alignment}`；默认 `style={fontSize:14.0,bold:false,italic:false,color:"#202733"}`、对齐 `left`；style 允许 `fontSize/bold/italic/color/fontFamily`（颜色大写规范化）。`colWidths`/`rowHeights` 为相对权重；`effective_sizes` 按权重比例整数分配形状 `width`/`height`（总和精确等于宽高，余数按索引顺序循环分配），`get_table_info` 返回 `effectiveColWidths`/`effectiveRowHeights`、`cells` 副本、`cellCount`、`rows`/`cols`、`colWidths`/`rowHeights`、`structureDigest`（rows/cols/cells/weights 规范 JSON sha256）、`slideId`；`list_tables(slide_id=None)`；未知/非表稳定错误 `shape_not_found`/`not_a_table`。

### D4. 行列编辑与结构保持（核心验收）

- `insert_table_row(shape_id, index, data=None)`：需 `rows < 50`（满 50 再插拒绝 `invalid_table_dimensions`）；index 0..rows（`invalid_table_index`/`table_index_out_of_range`）；新行可选长度 cols 的 data 或默认空单元格；`cells.insert(index,row)`、`rowHeights.insert(index,1)`、`rows+1`。
- `delete_table_row(shape_id,index)`：`rows<=1` 拒绝 `invalid_table_dimensions`；index 0..rows-1；移除对应 cells 行与权重，`rows-1`；返回 removed cells/height。
- `insert_table_column(shape_id,index,data=None)`：需 `cols < 20`；index 0..cols；可选长度 rows 的 data 或默认空单元格；每行插入该列、`colWidths.insert(index,1)`、`cols+1`。
- `delete_table_column(shape_id,index)`：`cols<=1` 拒绝 `invalid_table_dimensions`；每行移除该列、移除权重、`cols-1`；返回 removed cells/width。
- **结构保持规则**：插入/删除只改指定行/列位置，其余单元格对象（文本/样式/对齐）随其坐标按行/列平移，不丢/不重/不串位；插入的新单元格默认空或由 data 给出；至少保留 1×1；`set_table_cell(shape_id,row,col,text=None,style=None,alignment=None)` 至少给一项（否则 `empty_cell_update`），按原单元格合并更新（`text` 可 `""` 清空；style 部分合并，alignment 可改；行列越界/invalid 同上），同值更新 `noChange=true`；每次结构/单元格改动都产生新 `structureDigest` 并通过 `get_table_info` 可查。

### D5. 快照、严格校验、撤销与 G04/G05 共存

- 未用 G06 时 `to_snapshot()` 仍精确旧 15 键/旧对象形状，旧 G04 `design`/G05 瞬态行为不变；使用 G06 仅向 `slides[].shapes` 增加 image/table 记录，不新增顶层快照键。`from_snapshot` 始终调用 `validate_g06_snapshot`：无 image/table 的旧快照直接通过；一旦存在新形状，收集 top-level+group children，校验 shapeId 非空且页内唯一、image/table 严格键集合（允许 groupId 可选/图片 altText 可选）、帧正整数/rotation 0、PNG base64 严格解码+`validate_png` 结构/CRC/尺寸、`pngSha256`/mime/pixelWidth/pixelHeight 与数据一致、crop 四键 int 且边界有效；表格 rows/cols 范围、`width>=cols`/`height>=rows`、cells 行数/列数、每格固定 `{text,style,alignment}` 与文本长度≤1000/style/alignment 校验、权重列表长度/值 1..1,000,000；任何畸形抛 `ValueError` 且不修改输入（S03 67 类变异全部拒绝）。
- 重开后原图 bytes/sha/crop、表格 cells/权重/digest、G04 design、G05 瞬态 inactive 一致，且可继续 crop/单元格编辑并再次重开一致；`duplicate_slide` 深复制 image/table 为新 shapeId 独立副本，改副本 crop/cells 不影响原形状，反向亦然；group/ungroup 内 image 子形状通过 `groupId` 允许规则校验并保持 z-order/move/frame。
- 所有 G06 写操作经 `_perform_change` 入 undo/redo；`_perform_change` 捕获 `MediaError` 返回稳定 PACT 错误并整态回滚（快照/版本/undo-redo/选择/show 态/内容不变）；G05 `show_active` 期间 crop/reset/table/cell/image/table 插入全部被只读保护拒绝；观众/演讲者视图包含 image 元数据/表格 cells 但备注隔离不变。

### D6. 导出/适配器兼容（显式拒绝，不静默丢）

- `adapters/slide_formats` 未改（仅支持旧文本/占位符/组合/图表/PNG 元数据，最小部件；无原生 `srcRect`/`a:tbl` 支持）。为避免适配器把 image/table 当普通 shape 静默丢数据，`export_snapshot()` 在检测到任一 slide 含 image/table 形状时显式抛出 `ValueError`（消息含 `G06 image/table shapes ... export rejection, no silent data loss`），且不修改状态；`to_snapshot`/`snapshot_json`/`from_snapshot` 仍完整往返 G06 状态。不含 G06 形状的旧 deck 导出/`serialize_snapshot`/`open_bytes` 行为不变（K02 验证旧 deck 确定性 PPTX 往返）。真实 PowerPoint/WPS 图片裁剪 UI/原生表格/重开/渲染未验并登记为 unsupported/unverified。

### D7. 能力差异与外部未验

- `media.py` 提供 `G06_PROFILE`（profileId `powerpoint-image-crop-table-g06-headless`、task `EXT-G06`、catalogId `G06`、gapCardId `GAP-EXT-powerpoint-G06-macos-arm64`、`notRealDesktopAcceptance=true`）、`G06_CAPABILITIES` 11 项：`supported=6`（PNG 校验/插图/查询；裁切恢复不可变原图；表格创建/单元格/结构；行列插删保持；重复/快照/撤销/严格校验/错误原子；旧/G04/G05 兼容与导出显式拒绝）、`limited_degradation=2`（相对权重/逻辑裁切无像素重采样渲染；无合并单元格/公式/富文本/自动行列高/边框等）、`unsupported=1`（真实 PowerPoint/WPS 图片裁剪/原生表格编辑/原生 OOXML image crop/table 写盘）、`unverified_external=2`（真实重开裁切/表格结构对拍；GUI/图片渲染/目视/打印验收）；`unsupportedCodes` 3 项；`g06_capability_report()`/`g06_profile_info()` copy 隔离。
- `G06_UNVERIFIED_EXTERNAL`/`g06_unverified_external_report()`：`verified=false`，8 features（PowerPoint/WPS 裁剪 UI、PowerPoint/WPS 表格编辑、原生 `srcRect`/`a:tbl` 往返、图片解码/像素渲染、真实重开对拍、目视/打印验收）全 false，policy/softwareStatement/noLaunchStatement/requiredForVerification 声明未下载/安装/启动任何桌面软件/GUI/外部图像编辑器/打印驱动，未读写真实演示文稿/图片/表格/配置；nativeFormats `[".pptx",".ppt",".dps",".odp",".png"]`。

### D8. 边界与守卫（27 个守卫未改 + 1 个最小透明同步）

- 预捕获顺序如实记录：首次 G06 代码编辑（`media.py`/`session.py`/`README.md`）发生在 `00-pre-state.json` 生成之前；在编写任何 G06 测试/证据前重建预状态——`allowedScopeOriginalHashes` 直接取 EXT-G05 最终证据 `01-env-and-files.txt` 中 G05 final（即 G06 修改前）README `57fef1e3…`/session `832baaee…` 原散列；`protectedTreeHashes` 现场计算其余未改旧文件（排除任务文档 `tasks.json/HANDOFF.md/STATUS.md`、新证据 `docs/workstation/evidence/EXT-G06`、2 个允许修改既有 `editors/slides/{README.md,session.py}`、新路径 `media.py`/`tests/ext_g06`/`tools/ext_g06`），当时 protectedTreeFileCount=1675（不含任何旧守卫）；`00-pre-state.json` note 已写明该重建。参考夹具 7、contracts 56、catalog SHA `0ece6bac…`/104 行、G05→G06 任务 47/current EXT-G06/DONE42/TODO4、gapCard `GAP-EXT-powerpoint-G06-macos-arm64`、新路径改前不存在。
- 守卫透明同步（最终检查发现）：19 个 G04 守卫既有 `ext_g04_scope` 仍精确覆盖 2 个实际变更 slides 文件且原散列未变。新增 `tools/ext_g06/run_ext_g06_tests.py` 使 `tools/ext_g05/run_ext_g05_tests.py` 的 B03 动态统计 `tools/*/run_*tests.py` 排除自身后由 27 变 28；对 G05 runner 做最小透明修复：`guard_files` 仅统计位于 G05 自身 prestate `protectedTreeHashes` 中的路径（仍 27；断言 ID/计数/逻辑/行为不变，新增 `# EXT-G06 guard sync` 标记注释）。其原散列 `457313eea1f745617c2a5396b4ec103d972655f25b0b24e7ec955ff56c95fa3b` 记录到 `00-pre-state.json` `authorizedRegressionGuardOriginalHashes` 并从 `protectedTreeHashes` 移出（最终 protectedTreeFileCount 1674、1 授权守卫），新散列 `92dba43afb5a2eb0926348e1bc6d69ad655e069cf76b4d59a5e02d6842fbea96`；实际变更+标记由 B03/最终检查验证。其余 27 个既有守卫 runner（除 ext_g05 外，含 ext_g04 与 19 个 G04 守卫）保持原散列 0 差异；10-boundary-guard 记录原/新散列。

## 3. 备选方案与否决理由

1. **用第三方图片库/外部解码器处理 PNG 与裁切**：否决。标准库要求且需无外部依赖；采用 `struct`/`zlib.crc32`/`hashlib` 做 PNG 结构与 CRC 校验，裁切只记录源像素矩形，原图字节不变。
2. **裁切时实际重采样/改 `pngBase64`**：否决。会破坏“裁切可恢复”与原图不可变；逻辑裁切保留原图字节/sha，reset 原样恢复，显示几何不变。
3. **表格单元格持久 `cellId` 或嵌套字典坐标**：否决（可选）。采用 row-major 2D 数组 + 明确行列坐标，插入/删除自然迁移、快照更简单；结构 digest 与权重同步。
4. **固定 `colWidths` 绝对 EMU 并要求总和等于 width**：否决。插入列难以保持几何总和；采用正整数相对权重 + 确定性比例 `effectiveColWidths/RowHeights` 求和精确等于 shape 宽高，规则明确且可测。
5. **允许删除最后一行/列得到 0 维**：否决。表格必须≥1×1；删除最后行/列返回 `invalid_table_dimensions`，插入超 50/20 上限同样拒绝。
6. **改 PPTX 适配器写 image crop/table 或让 export_snapshot 静默剔除 G06 形状**：否决。适配器不在范围且需显式降级；采用 `export_snapshot` 对含 G06 形状显式 `ValueError` 拒绝，旧无 G06 deck 导出/重开保持不变，避免静默丢数据。

## 4. 后果与限制

- 正面：纯标准库、确定性、无外部解码/文件系统/GUI；PNG 结构校验/不可变原图裁切恢复/二维表格行列结构保持/严格快照/撤销/旧与 G04/G05 共存完整闭环；仅 1 个守卫透明同步；123 条错误全部 PACT Schema 合法且原子。
- 限制：仅内部无头；PNG 逻辑校验不验证压缩像素内容/不渲染；裁切不重采样/不变更显示框；表格无合并/公式/富文本/边框填充/自动行高列宽/嵌套/原生表格部件；`export_snapshot` 对 image/table 显式拒绝；真实 PowerPoint/WPS 裁剪/表格/GUI/打印未验；能力报告 limited/unsupported/unverified 已登记。
- 回退：删除 `editors/slides/media.py`、`tests/ext_g06/`、`tools/ext_g06/`、`docs/workstation/evidence/EXT-G06/`；按 `00-pre-state.json` `allowedScopeOriginalHashes` 还原 `editors/slides/{README.md,session.py}`；恢复 `tasks.json` EXT-G06 为 TODO/owner 空/evidence 空/blocker 空/reviewer 空/原 resume，删除 `HANDOFF.md` 顶部条目并运行 `check.py --sync`；其余业务/契约/夹具/旧证据/46 项任务未改；另按 `00-pre-state.json` `authorizedRegressionGuardOriginalHashes` 还原 `tools/ext_g05/run_ext_g05_tests.py`（或从 G05 证据/Git 历史恢复原文件，原散列 457313ee…）。
