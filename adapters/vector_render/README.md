# adapters/vector_render/ — MOD-K 确定性只读 SVG 渲染适配器（纯标准库）

仅使用 Python 3.9 标准库（`copy/hashlib/json/math`）与同目录模块；仅可导入 `contracts` 与自身（实际无第一方导入）；不读写文件系统、不访问网络、不启动 GUI/Illustrator、不接受外部字体/位图栅格化、无第三方依赖。

## 模块

| 文件 | 职责 |
|---|---|
| `envelope.py` | PACT-01 1.0.0 信封与 canonical JSON/SHA-256。 |
| `svg.py` | `render_svg(snapshot, artboard_id=None, format="svg", options=None)`、`render_document(...)`、`capabilities()`、`RENDERER_NAME="adapters.vector_render"`、`RENDERER_VERSION="1.0.0"`、`SVG_SCHEMA="vector.svg.v1"`。 |
| `__init__.py` | 公开导出。 |

## API 与输出

- 输入：`vector.document.v1` 快照的纯 JSON 字典（不访问源文档/文件）；输出：PACT `ok` 响应含 `schema=vector.svg.v1`、`renderer`、`artboardId`、`width/height`、`svg` 文本、`svgBytes`、`svgSha256`、`layerOrder`、`exportedObjectIds`、`exportedObjects`（含 `layerId/paintIndex/objectIndex/zIndex/locked/kind`）、`skippedHiddenObjectIds`、`skippedHiddenLayerIds`、`lockedObjectIds`、`panelLabels`，或 PACT `ErrorResponse`。
- SVG 内容：XML 头、`<svg viewBox="0 0 w h" data-artboard-id=...>`、画板背景；按画板 `layerOrder`（底→顶，图层 `data-layer-id/index/locked`）→ `objectOrder`（底→顶，`data-z-index`）输出 `<g data-object-id=...>`；矩形 `rect`、椭圆 `ellipse`；图框 `dataFrame` 输出外框 `rect[data-role=frame-outer]`、面板字母 `text[data-role=panel-label]`（纯文本 XML 转义、通用 `font-family="sans-serif"`）、`g[data-role=frame-content]` 内 bars（`rect[data-bar-index]`）或 points（`circle[data-point-index]`），并带 `data-link-id/data-panel-label/data-source-id/data-source-version/data-binding-version/data-content-digest/data-frozen`。
- 锁定/不可见规则：锁定对象与锁定图层内可见对象**包含在导出中**并标 `data-locked="true"`；隐藏对象与隐藏图层内对象**跳过**并列入 `skippedHiddenObjectIds`（隐藏图层另列入 `skippedHiddenLayerIds`）。层级顺序与 `exportedObjectIds` 一致。
- 确定性：数字统一格式（最多 6 位小数、去尾零、`-0` 归一为 `0`）；文本 XML 转义；无时间戳/随机数/外部资源；相同快照重复渲染得到相同 SVG/字节数/SHA-256。
- `render_document(snapshot, format="svg", options=None)` 按 `artboardOrder` 渲染每个画板返回列表。
- 显式不支持（`unsupported_capability` ErrorResponse，`details.reason`）：`format != "svg"`（`pdf/png/jpg/tiff/ai/ait/eps` 等）→ `unsupported_export_format`；选项含外部字体/嵌入字体/栅格化/DPI/蒙版/裁切/透明度/CMYK/色彩配置/滤镜等 → `unsupported_render_option`；未知 shapeType/对象 kind/图框内容 kind → `unsupported_shape_type`/`unsupported_object_kind`/`unsupported_frame_data_kind`；未知 schema → `unsupported_format/unsupported_snapshot_schema`；缺字段/非法数字 → `validation_failed/invalid_snapshot`；未知画板 → `not_found/artboard_not_found`。
- `capabilities()` 列出 SVG 子集 `supported/degraded/rejectedWith` 与 `featureMatrix`：K04 路径/锚点/贝塞尔/布尔、K05 排字/字体/上下标、K06 PDF/位图/完整 SVG、K07 色彩管理/蒙版/裁切、K08 原生 `.ai` 均 `unsupported_capability`；真实 Illustrator 桌面/原生 `.ai` 为 `unverified_external`；`noExternalResources=true`、`noBitmapRasterization=true`、`noExternalFonts=true`、`originalWriteEnabled=false`。

## 未验

真实 Adobe Illustrator 桌面软件、原生 `.ai/.ait/.pdf` 读写与可编辑图层核验、PDF/PNG/TIFF 导出、外部字体/字体替换、色彩管理/蒙版/裁切均未实现或未验；本适配器不下载/安装/启动 Illustrator，不读取用户工程/字体/配置。
