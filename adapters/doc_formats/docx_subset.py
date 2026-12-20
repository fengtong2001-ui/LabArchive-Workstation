"""Minimal DOCX subset reader/writer (pure stdlib: zipfile, re, base64, hashlib).

Supports paragraphs/styles (pStyle basedOn hierarchy), East Asian text, page-break
paragraphs, bookmarks, comments, header text, tables (rows/cells/header) and inline
PNG images with relationships/media.  Unknown package parts are preserved opaque when
the caller round-trips preservedParts; active/unsafe unsupported features (macros,
tracked revisions, field codes, footnotes) are rejected explicitly with
unsupported_capability.  No third-party Office library is used; external Word/WPS
compatibility is not verified (structure/zip part checks only).
"""
from __future__ import annotations

import base64
import hashlib
import io
import re
import zipfile

from .envelope import CONTRACT_VERSION

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
DEFAULT_STYLES = {
    "Normal": {"basedOn": None, "fontSize": 11, "bold": False, "italic": False},
    "Title": {"basedOn": "Normal", "fontSize": 20, "bold": True, "italic": False},
    "Heading1": {"basedOn": "Normal", "fontSize": 16, "bold": True, "italic": False},
    "Heading2": {"basedOn": "Heading1", "fontSize": 14, "bold": True, "italic": False},
    "Heading3": {"basedOn": "Heading2", "fontSize": 12, "bold": True, "italic": False},
    "Caption": {"basedOn": "Normal", "fontSize": 10, "bold": False, "italic": True},
    "DynField": {"basedOn": "Normal", "fontSize": 11, "bold": False, "italic": False},
    "FrozenField": {"basedOn": "Normal", "fontSize": 11, "bold": False, "italic": False},
    "TableText": {"basedOn": "Normal", "fontSize": 10, "bold": False, "italic": False},
    "Header": {"basedOn": "Normal", "fontSize": 9, "bold": False, "italic": True},
}
ENTITY_RE = re.compile(r"&(#x[0-9A-Fa-f]+|#[0-9]+|lt|gt|quot|apos|amp);")
UNSUPPORTED_DOC_TAGS = {
    "ins": "tracked_insertions", "del": "tracked_deletions",
    "moveFrom": "tracked_moves", "moveTo": "tracked_moves",
    "fldChar": "complex_fields", "instrText": "complex_fields",
    "footnoteReference": "footnotes", "endnoteReference": "endnotes",
    "altChunk": "altchunk",
}


class AdapterError(Exception):
    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = dict(details or {})


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def _unescape(text):
    def repl(m):
        e = m.group(1)
        if e == "lt":
            return "<"
        if e == "gt":
            return ">"
        if e == "quot":
            return '"'
        if e == "apos":
            return "'"
        if e == "amp":
            return "&"
        try:
            if e.startswith("#x"):
                return chr(int(e[2:], 16))
            return chr(int(e[1:], 10))
        except Exception:
            return m.group(0)
    return ENTITY_RE.sub(repl, text or "")


def _attrs(raw):
    out = {}
    for m in re.finditer(r'([A-Za-z0-9_:.\-]+)\s*=\s*"([^"]*)"', raw or ""):
        out[m.group(1)] = _unescape(m.group(2))
    return out


def _zip_write(buf, name, data, compress=True):
    zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
    zi.compress_type = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    buf.writestr(zi, data)


def _paragraph_style_xml(style_name):
    return f'<w:pPr><w:pStyle w:val="{_esc(style_name)}"/></w:pPr>'


def _run_text_xml(text):
    return f'<w:r><w:t xml:space="preserve">{_esc(text)}</w:t></w:r>'


def _bookmark_xml(bid, name):
    return (f'<w:bookmarkStart w:id="{bid}" w:name="{_esc(name)}"/>'
            f'<w:bookmarkEnd w:id="{bid}"/>')


def serialize_docx(snapshot, preserved_parts=None):
    if not isinstance(snapshot, dict) or snapshot.get("schema") != "doc.document.v1":
        raise AdapterError("invalid_request", "snapshot must have schema doc.document.v1")
    blocks = snapshot.get("blocks")
    if not isinstance(blocks, list):
        raise AdapterError("invalid_request", "snapshot blocks must be a list")
    styles = snapshot.get("styles") or DEFAULT_STYLES
    header = snapshot.get("header") or {"text": "", "style": "Header"}
    comments = snapshot.get("comments") or []
    comment_by_id = {str(c.get("commentId")): c for c in comments}
    comment_targets = {}
    for block in blocks:
        for cid in block.get("commentRefs") or []:
            comment_targets[str(cid)] = block.get("id")

    media = []
    media_rels = []

    def add_media(b64_text, suggested_name):
        try:
            data = base64.b64decode(str(b64_text or "").encode("ascii"), validate=True)
        except Exception:
            raise AdapterError("validation_failed", "invalid image base64 in snapshot")
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise AdapterError("validation_failed", "document image is not a valid PNG")
        idx = len(media) + 1
        part = f"word/media/image{idx}.png"
        rid = f"rIdImg{idx}"
        media.append((part, data))
        media_rels.append((rid, part))
        return rid

    body = []
    bookmark_id = 0
    drawing_id = 0
    for block in blocks:
        btype = block.get("type")
        if btype == "paragraph":
            runs = block.get("runs") or []
            has_field = any(r.get("type") == "field" for r in runs)
            if has_field:
                text = block.get("text")
                if text is None:
                    text = "".join(r.get("text", "") for r in runs if r.get("type") == "text")
            else:
                text = "".join(r.get("text", "") for r in runs if r.get("type") == "text")
                if text == "" and "text" in block:
                    text = block.get("text") or ""
            style = block.get("style") or "Normal"
            ppr = "<w:pPr>"
            if style:
                ppr += f'<w:pStyle w:val="{_esc(style)}"/>'
            if block.get("pageBreakBefore"):
                ppr += "<w:pageBreakBefore/>"
            ppr += "</w:pPr>"
            content = ""
            for cid in block.get("commentRefs") or []:
                content += f'<w:commentRangeStart w:id="{_esc(cid)}"/>'
            content += _run_text_xml(text)
            for cid in block.get("commentRefs") or []:
                content += (f'<w:commentRangeEnd w:id="{_esc(cid)}"/>'
                            f'<w:r><w:commentReference w:id="{_esc(cid)}"/></w:r>')
            bm = ""
            if block.get("bookmark"):
                bookmark_id += 1
                bm = _bookmark_xml(bookmark_id, block["bookmark"])
            body.append("<w:p>" + ppr + bm + content + "</w:p>")
        elif btype == "page_break":
            body.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
        elif btype == "table":
            caption = block.get("caption") or ""
            if caption:
                body.append("<w:p>" + _paragraph_style_xml(block.get("captionStyle") or "Caption")
                            + _run_text_xml(caption) + "</w:p>")
            bm = ""
            if block.get("bookmark"):
                bookmark_id += 1
                bm = _bookmark_xml(bookmark_id, block["bookmark"])
            rows = block.get("rows") or []
            ncols = max((len(r) for r in rows), default=1)
            tbl = ['<w:tbl><w:tblPr><w:tblStyle w:val="%s"/></w:tblPr><w:tblGrid>'
                   % _esc(block.get("style") or "TableText")]
            tbl.append("<w:gridCol/>" * ncols)
            tbl.append("</w:tblGrid>")
            for ri, row in enumerate(rows):
                trpr = "<w:trPr><w:tblHeader/></w:trPr>" if (block.get("headerRow") and ri == 0) else ""
                tbl.append("<w:tr>" + trpr)
                for ci in range(ncols):
                    cell = row[ci] if ci < len(row) else ""
                    tbl.append("<w:tc><w:tcPr/><w:p>" + _paragraph_style_xml("TableText")
                               + _run_text_xml(cell) + "</w:p></w:tc>")
                tbl.append("</w:tr>")
            tbl.append("</w:tbl>")
            body.append(bm + "".join(tbl))
        elif btype == "image":
            caption = block.get("caption") or ""
            if caption:
                body.append("<w:p>" + _paragraph_style_xml(block.get("captionStyle") or "Caption")
                            + _run_text_xml(caption) + "</w:p>")
            bm = ""
            if block.get("bookmark"):
                bookmark_id += 1
                bm = _bookmark_xml(bookmark_id, block["bookmark"])
            b64 = block.get("imageBase64") or block.get("pngBase64")
            rid = add_media(b64, block.get("id"))
            drawing_id += 1
            cx = int(block.get("widthEmu", 1905000))
            cy = int(block.get("heightEmu", 1143000))
            drawing = (
                '<w:p><w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
                f'<wp:extent cx="{cx}" cy="{cy}"/>'
                f'<wp:docPr id="{drawing_id}" name="{_esc(block.get("id") or ("image" + str(drawing_id)))}"/>'
                '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">'
                '<pic:nvPicPr><pic:cNvPr id="0" name="image"/><pic:cNvPicPr/></pic:nvPicPr>'
                f'<pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
                f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr>'
                '</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>'
            )
            body.append(bm + drawing)
        else:
            raise AdapterError("unsupported_capability", f"unsupported block type {btype!r}",
                               {"feature": f"block_type:{btype}"})

    document_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                    f'<w:document xmlns:w="{W_NS}" xmlns:r="{R_NS}"><w:body>'
                    + "".join(body)
                    + '<w:sectPr><w:headerReference w:type="default" r:id="rIdHeader1"/>'
                      '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" '
                      'w:bottom="1440" w:left="1440"/></w:sectPr></w:body></w:document>')

    # styles.xml
    style_parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                   f'<w:styles xmlns:w="{W_NS}">']
    for name, props in styles.items():
        base = props.get("basedOn")
        sz = int(round(float(props.get("fontSize", 11)) * 2))
        ppr = ""
        if props.get("keepWithNext"):
            ppr += "<w:keepNext/>"
        if props.get("pageBreakBefore"):
            ppr += "<w:pageBreakBefore/>"
        rpr = f'<w:sz w:val="{sz}"/>' + ("<w:b/>" if props.get("bold") else "") + ("<w:i/>" if props.get("italic") else "")
        style_parts.append(
            f'<w:style w:type="paragraph" w:styleId="{_esc(name)}">'
            f'<w:name w:val="{_esc(name)}"/>'
            + (f'<w:basedOn w:val="{_esc(base)}"/>' if base else "")
            + (f"<w:pPr>{ppr}</w:pPr>" if ppr else "")
            + f"<w:rPr>{rpr}</w:rPr></w:style>")
    style_parts.append("</w:styles>")
    styles_xml = "".join(style_parts)

    header_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                  f'<w:hdr xmlns:w="{W_NS}"><w:p>'
                  + _paragraph_style_xml(header.get("style") or "Header")
                  + _run_text_xml(header.get("text", "")) + "</w:p></w:hdr>")
    has_comments = bool(comments)
    comments_xml = ""
    if has_comments:
        cparts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                  f'<w:comments xmlns:w="{W_NS}">']
        for c in comments:
            cid = _esc(c.get("commentId"))
            author = _esc(c.get("author") or "审阅者")
            initials = _esc(c.get("initials") or "R")
            cparts.append(f'<w:comment w:id="{cid}" w:author="{author}" w:initials="{initials}" '
                          'w:date="2026-12-16T10:00:00Z"><w:p>' + _run_text_xml(c.get("text", ""))
                          + "</w:p></w:comment>")
        cparts.append("</w:comments>")
        comments_xml = "".join(cparts)

    doc_rels = [
        ('<Relationship Id="rIdStyles1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'),
        ('<Relationship Id="rIdHeader1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>'),
    ]
    if has_comments:
        doc_rels.append('<Relationship Id="rIdComments1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/>')
    for rid, part in media_rels:
        doc_rels.append(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="{part[len("word/"):]}"/>')
    document_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                     '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                     + "".join(doc_rels) + "</Relationships>")
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                 '</Relationships>')
    overrides = [
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>',
        '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>',
        '<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>',
    ]
    if has_comments:
        overrides.append('<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>')
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Default Extension="png" ContentType="image/png"/>'
                     + "".join(overrides) + "</Types>")

    files = {
        "[Content_Types].xml": content_types.encode("utf-8"),
        "_rels/.rels": root_rels.encode("utf-8"),
        "word/document.xml": document_xml.encode("utf-8"),
        "word/_rels/document.xml.rels": document_rels.encode("utf-8"),
        "word/styles.xml": styles_xml.encode("utf-8"),
        "word/header1.xml": header_xml.encode("utf-8"),
    }
    if has_comments:
        files["word/comments.xml"] = comments_xml.encode("utf-8")
    for part, data in media:
        files[part] = data
    warnings = []
    if preserved_parts:
        for name, b64_text in preserved_parts.items():
            if not isinstance(name, str) or not name or name.startswith("/") or ".." in name.split("/"):
                raise AdapterError("invalid_request", f"invalid preserved part name {name!r}")
            if name in files:
                warnings.append({"code": "preserved_part_collision", "part": name})
                continue
            if isinstance(b64_text, (bytes, bytearray)):
                data = bytes(b64_text)
            else:
                try:
                    data = base64.b64decode(str(b64_text).encode("ascii"), validate=True)
                except Exception:
                    raise AdapterError("validation_failed", f"invalid preserved part base64 {name!r}")
            low = name.lower()
            if "vbaproject" in low or "macros" in low or low.endswith(".docm"):
                raise AdapterError("unsupported_capability", "macro parts are not accepted",
                                   {"feature": "macros", "part": name})
            files[name] = data
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            _zip_write(zf, name, files[name])
    return buf.getvalue(), sorted(files), warnings


def _read_part_xml(zf, name):
    try:
        return zf.read(name).decode("utf-8")
    except Exception as exc:
        raise AdapterError("invalid_request", f"cannot read docx part {name}: {exc}")


def _parse_styles(xml):
    styles = {}
    for m in re.finditer(r"<(?:w:)?style\b([^>]*)>(.*?)</(?:w:)?style>", xml, re.S):
        at = _attrs(m.group(1))
        sid = at.get("w:styleId")
        if not sid:
            continue
        inner = m.group(2)
        name_m = re.search(r'<(?:w:)?name\b([^>]*)/?>', inner)
        based = re.search(r'<w:basedOn\b([^>]*)/?>', inner)
        bas = _attrs(based.group(1)).get("w:val") if based else None
        sz_m = re.search(r'<w:sz\b([^>]*)/?>', inner)
        sz = None
        if sz_m:
            try:
                sz = float(_attrs(sz_m.group(1)).get("w:val")) / 2.0
            except (TypeError, ValueError):
                sz = None
        props = {"basedOn": bas, "fontSize": sz or 11.0,
                 "bold": "<w:b/>" in inner or "<w:b " in inner,
                 "italic": "<w:i/>" in inner or "<w:i " in inner,
                 "keepWithNext": "<w:keepNext/>" in inner,
                 "pageBreakBefore": "<w:pageBreakBefore/>" in inner}
        styles[sid] = props
    return styles or dict(DEFAULT_STYLES)


def _text_of_runs(fragment):
    parts = []
    for m in re.finditer(r"<w:t\b[^>]*>(.*?)</w:t>", fragment, re.S):
        parts.append(_unescape(m.group(1)))
    return "".join(parts)


def _parse_document(xml, rels, zf):
    unsupported = []
    for tag, feature in UNSUPPORTED_DOC_TAGS.items():
        if re.search(r"<w:" + tag + r"\b", xml):
            unsupported.append((tag, feature))
    if unsupported:
        raise AdapterError("unsupported_capability",
                           f"docx feature {unsupported[0][0]} is not supported",
                           {"feature": unsupported[0][1], "tags": [u[0] for u in unsupported]})
    body_m = re.search(r"<w:body>(.*)</w:body>", xml, re.S)
    if not body_m:
        raise AdapterError("invalid_request", "docx missing w:body")
    body = body_m.group(1)
    # Remove section properties so scanner sees top-level blocks.
    scan = re.sub(r"<w:sectPr\b.*?</w:sectPr>", "", body, flags=re.S)
    blocks = []
    comments_targets = {}
    pending_bookmarks = []
    bookmark_map = {}
    pos = 0
    n = len(scan)

    def find_close(start_tag, close_tag, after_open_pos):
        depth = 1
        p = after_open_pos
        tag_re = re.compile(r"<(/?)" + re.escape(start_tag) + r"\b[^>]*?(/?)>")
        while True:
            m = tag_re.search(scan, p)
            if not m:
                raise AdapterError("invalid_request", f"unterminated {start_tag} in document.xml")
            if m.group(1) == "/":
                depth -= 1
            elif m.group(2) != "/":
                depth += 1
            p = m.end()
            if depth == 0:
                return m.start(), m.end()

    while pos < n:
        if scan.startswith("</", pos):
            # stray close; skip to next tag
            gt = scan.find(">", pos)
            if gt < 0:
                break
            pos = gt + 1
            continue
        if not scan.startswith("<", pos):
            nxt = scan.find("<", pos)
            if nxt < 0:
                break
            pos = nxt
            continue
        if scan.startswith("<w:bookmarkStart", pos):
            end = scan.find(">", pos)
            at = _attrs(scan[pos:end])
            pending_bookmarks.append(at.get("w:name"))
            pos = end + 1
            continue
        if scan.startswith("<w:bookmarkEnd", pos):
            pos = scan.find(">", pos) + 1
            continue
        if scan.startswith("<w:p", pos) and (scan[pos + 4:pos + 5].isspace() or scan[pos + 4:pos + 5] == ">"):
            end = scan.find(">", pos)
            selfclose = scan[end - 1] == "/"
            if selfclose:
                inner = ""
                pos = end + 1
            else:
                close_start, close_end = find_close("w:p", "</w:p>", end + 1)
                inner = scan[end + 1:close_start]
                pos = close_end
            ppr_m = re.search(r"<w:pPr>(.*?)</w:pPr>", inner, re.S)
            ppr = ppr_m.group(1) if ppr_m else ""
            style_m = re.search(r'<w:pStyle\b([^>]*)/?>', ppr)
            style = _attrs(style_m.group(1)).get("w:val") if style_m else "Normal"
            page_break_before = "<w:pageBreakBefore/>" in ppr
            bm_names = [_attrs(m.group(1)).get("w:name") for m in re.finditer(r"<w:bookmarkStart\b([^>]*)/?>", inner)]
            comment_refs = [m.group(1) for m in re.finditer(r'<w:commentReference\b[^>]*w:id="([^"]+)"', inner)]
            for cid in comment_refs:
                comments_targets[cid] = None  # fill after block appended
            if re.search(r'<w:br\b[^>]*w:type="page"', inner) and not _text_of_runs(inner):
                blocks.append({"type": "page_break", "id": f"pb{len(blocks) + 1}"})
                if bm_names:
                    blocks[-1]["bookmark"] = bm_names[0]
                continue
            drawing = re.search(r"<w:drawing\b.*?</w:drawing>", inner, re.S)
            if drawing:
                blip = re.search(r'<a:blip\b[^>]*r:embed="([^"]+)"', inner)
                extent = re.search(r"<wp:extent\b([^>]*)/?>", inner)
                docpr = re.search(r"<wp:docPr\b([^>]*)/?>", inner)
                if not blip:
                    raise AdapterError("invalid_request", "docx drawing missing a:blip relationship")
                rid = blip.group(1)
                target = rels.get(rid)
                if not target or target not in zf_names_cache:
                    raise AdapterError("not_found", f"docx image relationship {rid!r} target missing")
                media = zf.read(target)
                at_ext = _attrs(extent.group(1)) if extent else {}
                try:
                    cx = int(at_ext.get("cx", 1905000))
                    cy = int(at_ext.get("cy", 1143000))
                except ValueError:
                    cx, cy = 1905000, 1143000
                at_pr = _attrs(docpr.group(1)) if docpr else {}
                img_id = at_pr.get("name") or f"img{sum(1 for b in blocks if b.get('type') == 'image') + 1}"
                caption = ""
                caption_title = ""
                if blocks and blocks[-1].get("type") == "paragraph" and blocks[-1].get("style") == "Caption":
                    cand = blocks[-1].get("text", "")
                    if cand.startswith("图 "):
                        cap = blocks.pop()
                        caption = cand
                        rest = cand[2:].strip()
                        if " " in rest:
                            parts = rest.split(" ", 1)
                            if parts[0].isdigit():
                                caption_title = parts[1]
                img = {"type": "image", "id": img_id,
                       "kind": "frozen" if "冻结副本" in caption else "dynamic",
                       "caption": caption, "captionTitle": caption_title,
                       "captionStyle": "Caption", "bookmark": bm_names[0] if bm_names else None,
                       "widthEmu": cx, "heightEmu": cy,
                       "imageBase64": base64.b64encode(media).decode("ascii"),
                       "imageSha256": hashlib.sha256(media).hexdigest()}
                if not img["bookmark"] and pending_bookmarks:
                    img["bookmark"] = pending_bookmarks.pop(0)
                blocks.append(img)
                for cid in comment_refs:
                    comments_targets[cid] = img["id"]
                continue
            text = _text_of_runs(inner)
            bm = bm_names or ([pending_bookmarks.pop(0)] if pending_bookmarks else [])
            para = {"type": "paragraph", "id": f"p{sum(1 for b in blocks if b.get('type') == 'paragraph') + 1}",
                    "style": style or "Normal", "runs": [{"type": "text", "text": text}] if text else [],
                    "text": text, "bookmark": bm[0] if bm else None,
                    "commentRefs": comment_refs, "pageBreakBefore": page_break_before}
            blocks.append(para)
            for cid in comment_refs:
                comments_targets[cid] = para["id"]
            continue
        if scan.startswith("<w:tbl", pos) and (scan[pos + 6:pos + 7].isspace() or scan[pos + 6:pos + 7] == ">"):
            open_end = scan.find(">", pos)
            close_start, close_end = find_close("w:tbl", "</w:tbl>", open_end + 1)
            inner = scan[pos:close_end]
            if re.search(r"<w:tbl\b", scan[open_end + 1:close_start]):
                raise AdapterError("unsupported_capability", "nested tables are not supported",
                                   {"feature": "nested_tables"})
            caption = ""
            if blocks and blocks[-1].get("type") == "paragraph" and blocks[-1].get("style") == "Caption":
                cand = blocks[-1].get("text", "")
                if cand.startswith("表 "):
                    cap = blocks.pop()
                    caption = cand
            rows = []
            header_row = False
            for tr in re.finditer(r"<w:tr\b[^>]*>(.*?)</w:tr>", inner, re.S):
                tr_inner = tr.group(1)
                if "<w:tblHeader/>" in tr_inner:
                    header_row = True
                row = []
                for tc in re.finditer(r"<w:tc\b[^>]*>(.*?)</w:tc>", tr_inner, re.S):
                    row.append(_text_of_runs(tc.group(1)))
                rows.append(row)
            style_m = re.search(r'<w:tblStyle\b[^>]*w:val="([^"]+)"', inner)
            tbl = {"type": "table", "id": f"t{sum(1 for b in blocks if b.get('type') == 'table') + 1}",
                   "style": style_m.group(1) if style_m else "TableText",
                   "caption": caption, "captionTitle": caption[2:].strip() if caption.startswith("表 ") else "",
                   "bookmark": pending_bookmarks.pop(0) if pending_bookmarks else None,
                   "headerRow": header_row, "rows": rows,
                   "commentRefs": []}
            blocks.append(tbl)
            pos = close_end
            continue
        # unknown top-level tag: skip opening/self-closing tag
        gt = scan.find(">", pos)
        if gt < 0:
            break
        pos = gt + 1
    return blocks, comments_targets


def read_docx(data, display_name=""):
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise AdapterError("invalid_request", "docx data must be non-empty bytes")
    try:
        zf = zipfile.ZipFile(io.BytesIO(bytes(data)))
    except Exception as exc:
        raise AdapterError("invalid_request", f"not a readable docx zip: {exc}")
    global zf_names_cache
    with zf:
        names = []
        for info in zf.infolist():
            name = info.filename
            if name.startswith("/") or ".." in name.split("/") or "\\" in name:
                raise AdapterError("invalid_request", f"unsafe docx part name {name!r}")
            names.append(name)
        zf_names_cache = set(names)
        for name in names:
            low = name.lower()
            if "vbaproject" in low or low.endswith(".docm") or "macros" in low:
                raise AdapterError("unsupported_capability", "docx macros are not supported",
                                   {"feature": "macros", "part": name})
        for req in ("[Content_Types].xml", "_rels/.rels", "word/document.xml"):
            if req not in names:
                raise AdapterError("invalid_request", f"docx missing required part {req}")
        doc_xml = _read_part_xml(zf, "word/document.xml")
        rels = {}
        rels_xml = ""
        if "word/_rels/document.xml.rels" in names:
            rels_xml = _read_part_xml(zf, "word/_rels/document.xml.rels")
            for m in re.finditer(r"<(?:[A-Za-z0-9_]+:)?Relationship\b([^>]*?)/?>", rels_xml, re.S):
                at = _attrs(m.group(1))
                rid, target = at.get("Id"), at.get("Target")
                if not rid or not target:
                    continue
                if target.startswith("/"):
                    path = target.lstrip("/")
                elif target.startswith("word/"):
                    path = target
                else:
                    path = "word/" + target
                if ".." in path.split("/"):
                    raise AdapterError("invalid_request", f"unsafe docx relationship target {target!r}")
                rels[rid] = path
        blocks, comments_targets = _parse_document(doc_xml, rels, zf)
        styles = _parse_styles(_read_part_xml(zf, "word/styles.xml")) if "word/styles.xml" in names else dict(DEFAULT_STYLES)
        header = {"text": "", "style": "Header"}
        if "word/header1.xml" in names:
            hxml = _read_part_xml(zf, "word/header1.xml")
            header["text"] = _text_of_runs(hxml)
            hm = re.search(r'<w:pStyle\b[^>]*w:val="([^"]+)"', hxml)
            if hm:
                header["style"] = hm.group(1)
        comments = []
        if "word/comments.xml" in names:
            cxml = _read_part_xml(zf, "word/comments.xml")
            for m in re.finditer(r"<w:comment\b([^>]*)>(.*?)</w:comment>", cxml, re.S):
                at = _attrs(m.group(1))
                cid = at.get("w:id") or at.get("id")
                comments.append({"commentId": cid, "author": at.get("w:author", ""),
                                 "initials": at.get("w:initials", ""),
                                 "text": _text_of_runs(m.group(2)),
                                 "targetBlockId": comments_targets.get(cid)})
        known_prefixes = ("[Content_Types].xml", "_rels/", "word/document.xml",
                          "word/styles.xml", "word/header1.xml", "word/comments.xml",
                          "word/_rels/document.xml.rels", "word/media/")
        preserved = {}
        warnings = []
        for name in sorted(names):
            if any(name == k or name.startswith(k) for k in known_prefixes):
                continue
            if name.endswith("/"):
                continue
            preserved[name] = base64.b64encode(zf.read(name)).decode("ascii")
            warnings.append({"code": "opaque_part_preserved", "part": name})
        snapshot = {"schema": "doc.document.v1", "documentId": "imported-doc",
                    "title": display_name or "", "styles": styles, "header": header,
                    "comments": comments, "blocks": blocks,
                    "bookmarks": [b.get("bookmark") for b in blocks if b.get("bookmark")]}
        return {"snapshot": snapshot, "preservedParts": preserved,
                "warnings": warnings, "sourceParts": sorted(names)}


def png_info(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise AdapterError("validation_failed", "not a PNG image")
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
