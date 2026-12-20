# adapters/slide_formats（MOD-G 轻量 PPTX OOXML 子集，显式有限降级）

纯 Python 3.9 标准库（`zipfile`/`re`/`json`/`base64`/`hashlib`/`zlib`/`struct`/`io`），不依赖 `python-pptx`/LibreOffice/ONLYOFFICE/PowerPoint，不启动任何 GUI 进程，不访问网络，不修改原件（只做字节↔snapshot 转换）。遵循 ARCH-01：只导入自身模块，不导入 `editors/`、`workers/`、`core/`、`shell/`、`hosts/`。外部 PowerPoint/LibreOffice/ONLYOFFICE 重开、渲染与播放未验（仅 ZIP 部件与 XML 结构检查）。

## 接口

- `capabilities()`：声明 `pptx` 为 `minimal-ooxml-subset`，列出支持项、保留项、降级项、显式拒绝项，`externalOfficeReopen="unverified (...)"`、`noEngineSdk=true`、`originalWriteEnabled=false`。
- `open_bytes(data, fmt="pptx", display_name="")`：成功返回 `{ok, format, snapshot, preservedParts, warnings, sourceParts, capabilities}`；失败返回冻结码 `ErrorResponse`（`unsupported_format`/`unsupported_capability`/`invalid_request`/`validation_failed`）。
- `serialize_snapshot(snapshot, fmt="pptx", preserved_parts=None)`：输入 `slides.presentation.v1` 中性快照，输出确定性 ZIP 字节（固定时间戳/排序部件/同文件同字节）、`parts`、`sha256`、`warnings`。仅接受 `fmt="pptx"`；其它格式显式 `unsupported_format`。

## 写入的 OOXML 部件

`[Content_Types].xml`、`_rels/.rels`、`docProps/core.xml`、`docProps/app.xml`、`ppt/presentation.xml`(+rels)、`ppt/presProps.xml`、`ppt/viewProps.xml`、`ppt/theme/theme1.xml`、`ppt/slideMasters/slideMaster*.xml`(+rels)、`ppt/slideLayouts/slideLayout*.xml`(+rels)、`ppt/slides/slide*.xml`(+rels)、`ppt/notesSlides/notesSlide*.xml`(+rels)、`ppt/media/image*.png`。

- 演示顺序由 `ppt/presentation.xml` 的 `<p:sldIdLst>` 与关系决定；每页 `<p:cSld name="{slideId}">` 保存稳定页 ID；母版/版式同样用 `cSld/@name` 保存 `masterId`/`layoutId`。
- 形状以标准 `<p:sp>`（文本框/形状/占位符，占位符含 `<p:ph type idx/>`）、`<p:pic>`（PNG 嵌入媒体 + 关系）、`<p:grpSp>`（组合，组合/子形状坐标保持绝对 EMU，`off/ext` 与 `chOff/chExt` 相同）写出；`name` 保存 `shapeId`；文本段落写出 `<a:p>`/`<a:pPr>`/`<a:r>` 与样式、对齐、层级。
- 稳定 ID/段落/图表模式元数据写入形状 `p:cNvPr/@descr="labarchive:{json}"`（等同替代文字机制，是标准属性）：包含 `shapeId`、`kind`、段落 ID 列表、`groupId`/`placeholderId`/类型/idx、填充/线条/几何，以及图表对象的 `chartMode`/`frozen`/`sourceId`/`sourceVersion`/`binding`/`graphData`/`stale`/`pendingVersion`。媒体二进制放 `ppt/media/`，散列按 PNG 字节核对。
- 备注：每页生成 `notesSlide`（`<p:cSld name="{notesId}">`，纯文本按换行拆成段落），与幻灯片双向关系。
- 未知非活动部件：读入时存入 `preservedParts`（base64）并给 `warnings`；调用方回传 `preserved_parts` 时原样写回（碰撞给 warning 不覆盖生成部件）。

## 支持与显式降级/拒绝

支持：页顺序与稳定 ID、文本框/基本形状/段落样式、组合、占位符、备注、内嵌 PNG 图片（科学图表动态/冻结快照与元数据）、最小母版/版式/主题部件、确定性字节输出、未知非活动部件保留。

显式拒绝（`unsupported_capability`，绝不静默丢弃）：
- `macros`：`vbaProject`/宏启用内容类型/`.pptm`；
- `external_links`：`TargetMode="External"` 关系或 `<a:blip r:link=...>` 外链图片（参考夹具 `fixtures/复制预览.pptx` 含外链图片与外部关系 `rId99`，因此只读打开会明确返回 `unsupported_capability` + `feature="external_links"`，不修改夹具）；
- `embedded_objects`：`ppt/embeddings/`、`<p:oleObj>`；
- `media`：音视频部件/标签；
- `animations_transitions`：`<p:timing>`/`<p:transition>`；
- `native_charts`/`native_tables`/`smartart`：原生图表、原生表格、SmartArt 图形。

格式拒绝：`open_bytes`/`serialize_snapshot` 对 `ppt`/`pptm`/`pdf`/`key`/`odp` 等返回 `unsupported_format`；非 ZIP/缺必需部件/坏图/坏快照返回 `invalid_request` 或 `validation_failed`。

## 明确未验与边界

- 未在真实 Microsoft PowerPoint、WPS、LibreOffice Impress、ONLYOFFICE 中打开生成文件；未验证真实渲染、字体/版式/裁切、母版编辑、放映、演讲者视图、动画/切换、媒体、批注、修订、外部链接、原生图表/表格、宏。
- 不支持/未实现 G04–G08 对应的完整演示能力；只服务于 MOD-G 的 G01–G03 无头内部验收与来源可追溯的重开。
- 未做 Windows/Linux、并发、大文件、压缩/性能门槛；无 GUI/进程/网络调用。
