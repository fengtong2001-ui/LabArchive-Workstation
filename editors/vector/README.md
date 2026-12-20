# editors/vector/ — MOD-K Illustrator 风格科研矢量组版（无头，纯标准库）

仅使用 Python 3.9 标准库（`copy/hashlib/json/math`）与同目录模块；不导入 `adapters/`、`workers/`、`core/`、`shell/`、`hosts/` 或其他 `editors/`；不读写文件系统、不访问网络、不启动 GUI/Adobe Illustrator、无第三方依赖。渲染由独立的只读 `adapters/vector_render/` 消费本会话快照完成。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 信封（`ok`/`error_response`/canonical JSON/SHA-256）。 |
| `profiles.py` | `illustrator-style` 内部参考配置、10 项能力差异（`supported=3` K01/K02/K03、`limited_degradation=1` SVG 子集、`unsupported=5` K04–K08、`unverified_external=1` 真实 Illustrator/原生 `.ai`）、外部未验报告（`verified=false`）。 |
| `session.py` | `VectorSession`：画板/图层/对象/链接数据图框/选择/变换/层级/锁定/对齐分布/撤销重做/快照。 |
| `__init__.py` | 公开导出。 |

## 公开 API 与语义

- 构造：`VectorSession(session_id="vector-session", recalc_port=None)`；默认创建 `artboard-0001`（800×600，页面坐标 0,0）与 `layer-0001`（"Layer 1"）。稳定 ID：`artboard-0001…`、`layer-0001…`、`shape-0001…`、`frame-0001…`、`link-0001…`；版本 `r1, r2, …`。所有失败均为 PACT 1.0.0 `ErrorResponse`（`not_found/object_not_found|artboard_not_found|layer_not_found|frame_not_found`、`validation_failed`、`type_mismatch`、`invalid_command`、`unsupported_capability`、`internal_error` 等），失败不消耗编号、不留下部分修改。
- **K01 选择与变换**：
  - `marquee_select(artboard_id, rect={x,y,width,height}, mode="replace"|"add"|"remove")`：框选可见对象（含锁定可见对象；隐藏对象/隐藏图层排除）；边界规则 `closed_intersect`（对象 bbox 与 marquee 闭区间相交，接触边算命中）；返回精确 `hitObjectIds`、`selectedObjectIds`。`select_object(object_id, mode)`、`clear_selection()`、`get_selection()`。
  - `move_selection(dx, dy)`：仅移动未锁定（对象与所在图层均未锁）的已选对象；锁定项列入 `skippedLockedIds` 且几何不变。`resize_selection(width=None, height=None, lock_aspect=False, anchor="topLeft"|"center")`：按可移动已选对象的包围盒缩放，保留相对位置；`lock_aspect=True` 时只给宽或高按当前包围盒长宽比推导另一边，同时给宽高但比例冲突返回 `validation_failed/aspect_ratio_mismatch`；尺寸必须有限且 >0；返回 `selectionBoxBefore/After`、`scaleX/scaleY`、逐对象 before/after/aspect。
  - `set_object_geometry(object_id, x=None, y=None, width=None, height=None, lock_aspect=False)`：精确坐标/尺寸输入（top-left 坐标）；`lock_aspect` 推导/校验长宽比；锁定对象返回 `invalid_command/object_locked|layer_locked`；非法数字/负尺寸/零尺寸/无字段返回显式错误且快照不变。
  - 变换（移动/缩放/精确几何）均进入 undo/redo；`undo()`/`redo()` 逐步恢复，空栈返回 `invalid_command/empty_undo_stack|empty_redo_stack`。
- **K02 画板与图层**：
  - `add_artboard(name, width, height, x=None, y=None)` 新增画板并自动建默认图层；`move_artboard(artboard_id, x|y|dx|dy)` 只改画板页面位置，对象局部坐标不变；`reorder_artboard`；`add_layer(artboard_id, name)`、`reorder_layer(artboard_id, layer_id, new_index)`、`set_layer_locked`、`set_layer_visible`。
  - 顺序：`artboardOrder` → 画板 `layerOrder`（底→顶）→ 图层 `objectOrder`（底→顶）；`list_objects(artboard_id)` 与 SVG 导出次序一致。
  - `add_shape(artboard_id, layer_id, shape_type="rect"|"ellipse", x, y, width, height, name=None, style=None, locked=False, visible=True)`；`style` 仅 `{fill,stroke,strokeWidth}`（`#RRGGBB`、`strokeWidth>=0`）；其它 shape_type 显式 `unsupported_capability/unsupported_shape_type`。
  - `move_object(object_id, target_artboard_id, target_layer_id=None, index=None)` 跨画板/图层移动（保留对象局部坐标）；`reorder_object(artboard_id, layer_id, object_id, new_index)` z-order；`delete_object/delete_selection`；`set_object_locked/lock_selection/unlock_selection`。锁定对象/锁定图层内对象：选择变换/移动/删除/对齐/分布均跳过并列入 `skippedLockedIds`，几何/属性不变；直接操作锁定对象返回 `invalid_command/object_locked|layer_locked`。
  - `align_selection(mode="left"|"right"|"top"|"bottom"|"centerX"|"centerY")`：至少 2 个未锁定已选对象，按这些对象的包围盒对齐，锁定项不变；`distribute_selection(axis="horizontal"|"vertical")`：至少 3 个未锁定对象，按主轴中心排序（首尾固定）等间距分布中心，锁定项不变。不足数量返回 `validation_failed/insufficient_selection`。
  - 隔离：布局操作（`move_artboard/reorder_artboard/reorder_layer/reorder_object`、选择、变换、对齐分布、锁定）**从不**调用注入的 `recalc_port`，结果带 `layoutRecalcNotifications=0`；只有 `update_frame_data` 在成功后调用 `recalc_port.notify({kind:"frame_data_updated",frameId,linkId,sourceId,sourceVersion})` 并递增 `frameDataUpdateCount`。
- **K03 数据组版（独立链接图框）**：
  - `add_data_frame(artboard_id, layer_id, source_id, source_version, data, panel_label="A", x, y, width, height, name=None, style=None, locked=False, visible=True)`：创建 `frame-0001…` 与稳定 `link-0001…`；`binding={linkId,sourceId,sourceVersion,bindingVersion:1,contentDigest:"sha256:…",frozen:false}`；外框样式默认 `{fill:"#FFFFFF",stroke:"#222222",strokeWidth:1}`；`panelLabel` 面板字母；`content` 支持 `{"kind":"bars","categories":[...],"values":[...非负数...]}` 或 `{"kind":"points","points":[[x,y],...]}`，其它 kind 显式 `unsupported_capability/unsupported_frame_data_kind`。
  - `update_frame_data(frame_id, source_version, data, source_id=None)` / `refresh_frame(...)`：仅更新该图框的 `content`、`binding.sourceVersion`、`binding.bindingVersion+1`、`binding.contentDigest`；不改变几何/外框样式/面板字母/画板/图层/顺序/其他图框。`source_id` 若提供必须与绑定一致否则 `validation_failed/source_id_mismatch`；缺失数据 `not_found/source_data_missing`；非法数据 `validation_failed/invalid_frame_data`；冻结 `invalid_command/frame_frozen`；锁定 `invalid_command/object_locked|layer_locked`；对象非图框 `type_mismatch/not_a_data_frame`；未知图框 `not_found/frame_not_found`；所有失败保留旧值且状态不变。`set_frame_frozen(frame_id, frozen)`；`get_frame_binding(frame_id)`/`frame_provenance(frame_id)` 返回来源/版本/链接/摘要/几何/样式/内容类型。
  - 数据只在创建/刷新时深拷贝传入；同一份数据被两个会话引用时各自版式/画板/图层状态完全独立。
- **快照**：`to_snapshot()`/`snapshot_json()`（schema `vector.document.v1`）/`VectorSession.from_snapshot(snapshot, session_id=..., recalc_port=...)` 保存/恢复画板、图层、对象、选择、计数、版本、撤销/重做栈、`frameDataUpdateCount`；去 `sessionId` 快照一致并可继续操作。

## 边界/未实现

- 无 GUI/窗口/输入法/画布渲染；无路径/锚点/贝塞尔/布尔（K04）、排字/字体替换/上下标（K05）、PDF/位图/完整科学 SVG（K06）、色彩管理/蒙版/裁切（K07）、Adobe Illustrator `.ai` 原生往返（K08）；不下载/安装/启动 Illustrator 或任何 GUI，不读取/写入用户工程/字体/配置；不新建存储层（快照 JSON 由调用方/既有 STORE 保存）。
