# adapters/doc_formats/ — DOCX 文档格式适配器（纯标准库有限子集）

仅使用 Python 3.9 标准库（`zipfile`、`re`、`io`、`base64`、`hashlib`）与同目录模块；不导入 `editors/`、`workers/`、`core/`、`shell/`、`hosts/`，不使用 python-docx/openpyxl/Office SDK；不写磁盘（只接收/返回 bytes），原件写入保持关闭。

## 接口

```python
from adapters.doc_formats import open_bytes, serialize_snapshot, capabilities
op = open_bytes(data_bytes, "docx", display_name="Q06-report.docx")
# {ok, format, snapshot(doc.document.v1), preservedParts{name: base64}, warnings, sourceParts, capabilities}
ser = serialize_snapshot(snapshot, "docx", preserved_parts=op.get("preservedParts"))
# {ok, bytes, sha256, byteLength, parts, warnings, capabilities}
```

- 支持读写：`word/document.xml`（段落/`pStyle`、中文文本、显式分页 `<w:br w:type="page"/>`、`pageBreakBefore`、书签、批注范围/引用、内联 PNG 图）、`word/styles.xml`（样式/`basedOn`/字号/粗斜体/keepNext）、`word/header1.xml`、`word/comments.xml`、表格（行/单元格/表头 `w:tblHeader`）、关系与媒体 `word/media/imageN.png`、`[Content_Types].xml`、`_rels/.rels`、`word/_rels/document.xml.rels`。输出确定性 ZIP（固定时间戳、按部件排序）。
- **尽量保留未知部件**：读取时把未知 ZIP 部件放入 `preservedParts`（base64）并给出 warning `opaque_part_preserved`；调用 `serialize_snapshot(..., preserved_parts=...)` 时原字节写回（不丢未知部件）；不声称保留其关系语义/Content_Types 重写细节（外部 Word 行为未验）。
- **显式降级/拒绝**：格式非 `docx`（`doc`/`docm`/`pdf`/`rtf`/`odt` 等）→ `unsupported_format`；宏（`vbaProject.bin`/`macros`/`.docm`）、修订（`w:ins`/`w:del`/`w:moveFrom`/`w:moveTo`）、复杂域（`fldChar`/`instrText`）、脚注/尾注、嵌套表格、`altChunk` → `unsupported_capability`（details 指明 feature）；损坏 zip/缺必需部件/非法路径 → `invalid_request`/`validation_failed`；均返回 PACT 1.0.0 `ErrorResponse` 形状。
- **限制**：外部 Microsoft Word/WPS 重开未安装/未批准，未验证；仅做 ZIP 部件/XML 结构/重读结构检查。动态字段/图在 DOCX 中以可见文本/静态 PNG 呈现，不带 Word 复杂域/外部链接；页数/分页不在 DOCX 中存储（内部 layout 计算）；未验证样式保真、修订、批注范围重开、页眉分节、导出 PDF。
