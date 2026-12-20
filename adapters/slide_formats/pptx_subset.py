"""Minimal PPTX subset reader/writer (pure stdlib: zipfile, re, base64, json, zlib).

Writes/reads a deterministic OOXML presentation package with slides (stable IDs in
cSld/@name and shape metadata), textboxes/shapes/placeholders, groups, speaker notes,
minimal master/layout/theme parts, embedded PNG media and dynamic/frozen chart
metadata carried in shape alt-text (`descr="labarchive:{...}"`).  Unsupported active
features are rejected explicitly with unsupported_capability instead of being
silently dropped.  External PowerPoint/LibreOffice/ONLYOFFICE reopen is not verified.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import struct
import zipfile
import zlib

P_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
META_PREFIX = "labarchive:"
REL_TYPES = {
    "officeDocument": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument",
    "core": "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties",
    "extended": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties",
    "slideMaster": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster",
    "slideLayout": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout",
    "slide": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide",
    "notesSlide": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide",
    "theme": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme",
    "image": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image",
    "presProps": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/presProps",
    "viewProps": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/viewProps",
}
DEFAULT_TEXT_STYLE = {"fontSize": 18.0, "bold": False, "italic": False, "color": "#202733"}
TITLE_TEXT_STYLE = {"fontSize": 32.0, "bold": True, "italic": False, "color": "#202733"}
BODY_TEXT_STYLE = {"fontSize": 18.0, "bold": False, "italic": False, "color": "#202733"}
DEFAULT_MASTER = {
    "masterId": "master1", "name": "实验档案母版",
    "theme": {"name": "LabArchive", "colors": {"accent1": "#195BBD", "accent2": "#D9534F",
                                                "text1": "#202733", "background1": "#FFFFFF"}},
    "placeholders": [
        {"placeholderId": "m-ph-title", "placeholderType": "title", "idx": 1,
         "x": 457200, "y": 365760, "width": 11277600, "height": 1143000,
         "style": dict(TITLE_TEXT_STYLE)},
        {"placeholderId": "m-ph-body", "placeholderType": "body", "idx": 2,
         "x": 457200, "y": 1828800, "width": 11277600, "height": 4114800,
         "style": dict(BODY_TEXT_STYLE)},
    ],
}
DEFAULT_LAYOUT = {
    "layoutId": "layout1", "masterId": "master1", "name": "标题和内容",
    "placeholders": [
        {"placeholderId": "l-ph-title", "placeholderType": "title", "idx": 1,
         "x": 457200, "y": 365760, "width": 11277600, "height": 1143000,
         "style": dict(TITLE_TEXT_STYLE)},
        {"placeholderId": "l-ph-body", "placeholderType": "body", "idx": 2,
         "x": 457200, "y": 1828800, "width": 11277600, "height": 4114800,
         "style": dict(BODY_TEXT_STYLE)},
    ],
}
ALIGN_TO_XML = {"left": "l", "center": "ctr", "right": "r", "justify": "just"}
XML_TO_ALIGN = {v: k for k, v in ALIGN_TO_XML.items()}
XML_TO_PH_TYPE = {"title": "title", "ctrTitle": "title", "body": "body",
                  "subTitle": "body", "obj": "body"}
ENTITY_RE = re.compile(r"&(#x[0-9A-Fa-f]+|#[0-9]+|lt|gt|quot|apos|amp);")
UNSUPPORTED_TAG_FEATURES = [
    (re.compile(r"<p:oleObj\b"), "embedded_objects"),
    (re.compile(r"<p:video\b|<p:audio\b|<a:videoFile\b|<a:audioFile\b"), "media"),
    (re.compile(r"<p:timing\b|<p:transition\b"), "animations_transitions"),
    (re.compile(r"<c:chart\b|<p:chart\b"), "native_charts"),
    (re.compile(r"<a:tbl\b"), "native_tables"),
    (re.compile(r"<dgm:relIds\b|smartArt"), "smartart"),
]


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


def _zip_write(zf, name, data, compress=True):
    zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
    zi.compress_type = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    zf.writestr(zi, data)


def png_info(data):
    if not isinstance(data, (bytes, bytearray)) or not bytes(data).startswith(PNG_SIGNATURE):
        raise ValueError("not a PNG")
    if len(data) < 33:
        raise ValueError("truncated PNG")
    width, height = struct.unpack(">II", bytes(data)[16:24])
    return {"width": width, "height": height,
            "sha256": hashlib.sha256(bytes(data)).hexdigest(), "bytes": len(data)}


def _b64(data):
    return base64.b64encode(bytes(data)).decode("ascii")


def _unb64(text):
    try:
        return base64.b64decode(str(text or "").encode("ascii"), validate=True)
    except Exception:
        raise AdapterError("validation_failed", "invalid base64 image payload")


def _meta_attr(meta):
    if not meta:
        return ""
    text = META_PREFIX + json.dumps(meta, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":"))
    return _esc(text)


def _parse_meta(descr):
    if not isinstance(descr, str) or not descr.startswith(META_PREFIX):
        return {}
    try:
        obj = json.loads(descr[len(META_PREFIX):])
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def _color_hex(color):
    return str(color or "#202733").lstrip("#").upper()


def _xfrm_xml(x, y, width, height):
    return ('<a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
            % (int(x), int(y), int(width), int(height)))


def _group_xfrm_xml(x, y, width, height):
    return ('<a:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/>'
            '<a:chOff x="%d" y="%d"/><a:chExt cx="%d" cy="%d"/></a:xfrm>'
            % (int(x), int(y), int(width), int(height),
               int(x), int(y), int(width), int(height)))


def _paragraphs_xml(paragraphs):
    if not paragraphs:
        paragraphs = [{"text": "", "style": DEFAULT_TEXT_STYLE, "alignment": "left", "level": 0}]
    parts = []
    for para in paragraphs:
        style = para.get("style") or DEFAULT_TEXT_STYLE
        algn = ALIGN_TO_XML.get(para.get("alignment", "left"), "l")
        lvl = int(para.get("level", 0))
        sz = int(round(float(style.get("fontSize", 18.0)) * 100))
        b = "1" if style.get("bold") else "0"
        i = "1" if style.get("italic") else "0"
        color = _color_hex(style.get("color", "#202733"))
        text = _esc(para.get("text", ""))
        parts.append(
            '<a:p><a:pPr algn="%s" lvl="%d"/><a:r><a:rPr lang="zh-CN" sz="%d" b="%s" i="%s">'
            '<a:solidFill><a:srgbClr val="%s"/></a:solidFill></a:rPr><a:t>%s</a:t></a:r></a:p>'
            % (algn, lvl, sz, b, i, color, text))
    return "".join(parts)


def _shape_xml(shape, ctx, slide_rels, id_counter, parent_group_id=None):
    kind = shape.get("kind")
    shape_id = shape.get("shapeId") or ("sh%d" % len(ctx.get("seen", [])))
    name = shape.get("name") or shape_id
    num_id = id_counter[0]
    id_counter[0] += 1
    x, y = int(shape.get("x", 0)), int(shape.get("y", 0))
    w, h = int(shape.get("width", 1)), int(shape.get("height", 1))
    if kind == "group":
        group_id = shape.get("groupId") or ("grp-" + shape_id)
        meta = {"v": 1, "shapeId": shape_id, "groupId": group_id,
                "kind": "group", "name": name}
        children_xml = []
        for child in shape.get("children") or []:
            children_xml.append(_shape_xml(child, ctx, slide_rels, id_counter,
                                           parent_group_id=group_id))
        return (
            '<p:grpSp><p:nvGrpSpPr><p:cNvPr id="%d" name="%s" descr="%s"/>'
            '<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr>%s</p:grpSpPr>%s</p:grpSp>'
            % (num_id, _esc(shape_id), _meta_attr(meta),
               _group_xfrm_xml(x, y, w, h), "".join(children_xml)))
    if kind == "chart":
        png = _unb64(shape.get("pngBase64"))
        if not png.startswith(PNG_SIGNATURE):
            raise AdapterError("validation_failed", "chart image is not a valid PNG")
        ctx["media_count"] = ctx.get("media_count", 0) + 1
        idx = ctx["media_count"]
        media_part = "ppt/media/image%d.png" % idx
        ctx["media"].append((media_part, png))
        rid = "rIdImg%d" % idx
        slide_rels.append((rid, REL_TYPES["image"], "../media/image%d.png" % idx))
        binding = shape.get("binding") or {}
        graph_data = shape.get("graphData") or {}
        meta_binding = {"sourceId": binding.get("sourceId", shape.get("sourceId")),
                        "resultVersion": binding.get("resultVersion", shape.get("sourceVersion")),
                        "inputDigest": binding.get("inputDigest"),
                        "graph": graph_data}
        meta = {"v": 1, "shapeId": shape_id, "kind": "chart",
                "name": name, "chartMode": shape.get("chartMode"),
                "frozen": bool(shape.get("frozen")),
                "sourceId": shape.get("sourceId") or binding.get("sourceId"),
                "sourceVersion": shape.get("sourceVersion") or binding.get("resultVersion"),
                "binding": meta_binding, "graphData": graph_data,
                "stale": bool(shape.get("stale")) if not shape.get("frozen") else False,
                "pendingVersion": None if shape.get("frozen") else shape.get("pendingVersion"),
                "groupId": shape.get("groupId") or parent_group_id}
        meta = {k: v for k, v in meta.items() if v is not None}
        return (
            '<p:pic><p:nvPicPr><p:cNvPr id="%d" name="%s" descr="%s"/>'
            '<p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
            '<p:blipFill><a:blip r:embed="%s"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
            '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
            % (num_id, _esc(shape_id), _meta_attr(meta), rid, _xfrm_xml(x, y, w, h)))
    # textboxes, autoshapes and placeholders
    meta = {"v": 1, "shapeId": shape_id, "kind": kind or "textbox", "name": name,
            "paragraphIds": [p.get("paragraphId") for p in shape.get("paragraphs") or []],
            "fill": shape.get("fill"), "line": shape.get("line")}
    if kind == "placeholder":
        meta.update({"placeholderId": shape.get("placeholderId"),
                     "placeholderType": shape.get("placeholderType"),
                     "idx": shape.get("idx", 1)})
    if shape.get("groupId") or parent_group_id:
        meta["groupId"] = shape.get("groupId") or parent_group_id
    if kind == "shape":
        meta["geometry"] = shape.get("geometry", "rect")
    meta = {k: v for k, v in meta.items() if v is not None or k in ("fill", "line")}
    ph_xml = ""
    if kind == "placeholder":
        ph_type = shape.get("placeholderType") or "body"
        ph_xml = '<p:ph type="%s" idx="%d"/>' % (_esc(ph_type), int(shape.get("idx", 1)))
    txbox = ' txBox="1"' if kind == "textbox" else ""
    if kind == "placeholder":
        geom = "rect"
    elif kind == "shape":
        geom = shape.get("geometry", "rect")
    else:
        geom = "rect"
    fill = shape.get("fill")
    if fill:
        fill_xml = '<a:solidFill><a:srgbClr val="%s"/></a:solidFill>' % _color_hex(fill)
    else:
        fill_xml = "<a:noFill/>"
    line = shape.get("line")
    if line:
        ln_xml = ('<a:ln w="12700"><a:solidFill><a:srgbClr val="%s"/></a:solidFill></a:ln>'
                  % _color_hex(line))
    else:
        ln_xml = "<a:ln><a:noFill/></a:ln>"
    paragraphs = shape.get("paragraphs") or []
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s" descr="%s"/>'
        '<p:cNvSpPr%s/><p:nvPr>%s</p:nvPr></p:nvSpPr>'
        '<p:spPr>%s<a:prstGeom prst="%s"><a:avLst/></a:prstGeom>%s%s</p:spPr>'
        '<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/>%s</p:txBody></p:sp>'
        % (num_id, _esc(shape_id), _meta_attr(meta), txbox, ph_xml,
           _xfrm_xml(x, y, w, h), _esc(geom), fill_xml, ln_xml,
           _paragraphs_xml(paragraphs)))


def _placeholder_def_xml(pdef, id_counter, kind="placeholder"):
    num_id = id_counter[0]
    id_counter[0] += 1
    ptype = pdef.get("placeholderType", "body")
    idx = int(pdef.get("idx", 1))
    pid = pdef.get("placeholderId") or ("ph-%s-%d" % (ptype, idx))
    style = pdef.get("style") or (TITLE_TEXT_STYLE if ptype == "title" else BODY_TEXT_STYLE)
    meta = {"v": 1, "kind": "placeholder", "placeholderId": pid,
            "placeholderType": ptype, "idx": idx, "style": style,
            "name": pdef.get("name") or pid}
    x, y = int(pdef.get("x", 0)), int(pdef.get("y", 0))
    w, h = int(pdef.get("width", 1000000)), int(pdef.get("height", 500000))
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s" descr="%s"/>'
        '<p:cNvSpPr/><p:nvPr><p:ph type="%s" idx="%d"/></p:nvPr></p:nvSpPr>'
        '<p:spPr>%s<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
        '<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>'
        % (num_id, _esc(pid), _meta_attr(meta), _esc(ptype), idx,
           _xfrm_xml(x, y, w, h),
           _paragraphs_xml([{"text": "", "style": style, "alignment": "left", "level": 0}])))


def _root_sp_tree(xml_shapes):
    return (
        '<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/>'
        '</p:nvGrpSpPr><p:grpSpPr/>%s</p:spTree>' % xml_shapes)


def _rels_xml(rels):
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<Relationships xmlns="%s">' % REL_NS]
    for rid, rtype, target in rels:
        out.append('<Relationship Id="%s" Type="%s" Target="%s"/>'
                   % (_esc(rid), _esc(rtype), _esc(target)))
    out.append("</Relationships>")
    return "".join(out)


def _theme_xml(theme):
    theme = theme or DEFAULT_MASTER["theme"]
    colors = theme.get("colors") or DEFAULT_MASTER["theme"]["colors"]
    name = theme.get("name") or "LabArchive"
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<a:theme xmlns:a="%s" name="%s"><a:themeElements>'
        '<a:clrScheme name="%s">'
        '<a:dk1><a:srgbClr val="%s"/></a:dk1><a:lt1><a:srgbClr val="%s"/></a:lt1>'
        '<a:dk2><a:srgbClr val="202733"/></a:dk2><a:lt2><a:srgbClr val="FFFFFF"/></a:lt2>'
        '<a:accent1><a:srgbClr val="%s"/></a:accent1><a:accent2><a:srgbClr val="%s"/></a:accent2>'
        '<a:accent3><a:srgbClr val="2E8B57"/></a:accent3><a:accent4><a:srgbClr val="7B5EA7"/></a:accent4>'
        '<a:accent5><a:srgbClr val="C77C02"/></a:accent5><a:accent6><a:srgbClr val="888888"/></a:accent6>'
        '<a:hlink><a:srgbClr val="195BBD"/></a:hlink><a:folHlink><a:srgbClr val="5A4FCF"/></a:folHlink>'
        '</a:clrScheme>'
        '<a:fontScheme name="%s"><a:majorFont><a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
        '<a:minorFont><a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
        '<a:fmtScheme name="%s"><a:fillStyleLst><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill></a:fillStyleLst>'
        '<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:srgbClr val="202733"/></a:solidFill><a:ln/></a:lnStyleLst>'
        '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
        '<a:bgFillStyleLst><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme>'
        '</a:themeElements></a:theme>'
        % (A_NS, _esc(name), _esc(name), _color_hex(colors.get("text1", "#202733")),
           _color_hex(colors.get("background1", "#FFFFFF")),
           _color_hex(colors.get("accent1", "#195BBD")),
           _color_hex(colors.get("accent2", "#D9534F")),
           _esc(name), _esc(name)))


def serialize_pptx(snapshot, preserved_parts=None):
    if not isinstance(snapshot, dict) or snapshot.get("schema") != "slides.presentation.v1":
        raise AdapterError("invalid_request", "snapshot must have schema slides.presentation.v1")
    slides = snapshot.get("slides")
    if not isinstance(slides, list):
        raise AdapterError("invalid_request", "snapshot slides must be a list")
    masters = snapshot.get("masters") if isinstance(snapshot.get("masters"), list) and snapshot.get("masters") else [DEFAULT_MASTER]
    layouts = snapshot.get("layouts") if isinstance(snapshot.get("layouts"), list) and snapshot.get("layouts") else [DEFAULT_LAYOUT]
    masters = json.loads(json.dumps(masters, ensure_ascii=False))
    layouts = json.loads(json.dumps(layouts, ensure_ascii=False))
    slide_width = int(snapshot.get("slideWidth", 12192000))
    slide_height = int(snapshot.get("slideHeight", 6858000))
    files = {}
    warnings = []
    # master/layout maps
    master_by_id = {}
    near_master_id = None
    for i, m in enumerate(masters):
        mid = m.get("masterId") or ("master%d" % (i + 1))
        m["masterId"] = mid
        master_by_id[mid] = {"index": i, "part": "ppt/slideMasters/slideMaster%d.xml" % (i + 1),
                             "obj": m}
        if near_master_id is None:
            near_master_id = mid
    layout_by_id = {}
    for j, l in enumerate(layouts):
        lid = l.get("layoutId") or ("layout%d" % (j + 1))
        l["layoutId"] = lid
        if l.get("masterId") not in master_by_id:
            l["masterId"] = near_master_id
        layout_by_id[lid] = {"index": j, "part": "ppt/slideLayouts/slideLayout%d.xml" % (j + 1),
                             "obj": l}
    first_layout = layouts[0]["layoutId"] if layouts else None
    # preset props / theme / package
    files["ppt/theme/theme1.xml"] = _theme_xml(masters[0].get("theme")).encode("utf-8")
    files["ppt/presProps.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<p:presentationPr xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"/>'
        % (A_NS, R_NS, P_NS)).encode("utf-8")
    files["ppt/viewProps.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<p:viewPr xmlns:a="%s" xmlns:r="%s" xmlns:p="%s"/>'
        % (A_NS, R_NS, P_NS)).encode("utf-8")
    version = str(snapshot.get("version") or "r1")
    title = str(snapshot.get("title") or "")
    presentation_id = str(snapshot.get("presentationId") or "pres-s1")
    files["docProps/core.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        '<dc:title>%s</dc:title><dc:identifier>%s</dc:identifier>'
        '<cp:revision>%s</cp:revision>'
        '<dcterms:created xsi:type="dcterms:W3CDTF">2026-12-16T00:00:00Z</dcterms:created>'
        '<dcterms:modified xsi:type="dcterms:W3CDTF">2026-12-16T00:00:00Z</dcterms:modified>'
        '</cp:coreProperties>'
        % (_esc(title), _esc(presentation_id), _esc(version))).encode("utf-8")
    files["docProps/app.xml"] = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        '<Application>LabArchive-Workstation</Application><Slides>%d</Slides>'
        '<Notes>%d</Notes></Properties>' % (len(slides), len(slides))).encode("utf-8")
    # master + layout parts
    master_parts = {}
    layout_parts = {}
    for mid, mi in master_by_id.items():
        m = mi["obj"]
        id_counter = [2]
        ph_xml = "".join(_placeholder_def_xml(p, id_counter) for p in m.get("placeholders") or [])
        layout_children = [li for li in layout_by_id.values()
                           if li["obj"].get("masterId") == mid]
        layout_id_lst = "".join(
            '<p:sldLayoutId id="%d" r:id="rIdLayout%d"/>'
            % (2147483700 + li["index"] + 1, li["index"] + 1)
            for li in layout_children)
        master_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sldMaster xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
            '<p:cSld name="%s">%s</p:cSld>'
            '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" '
            'accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" '
            'accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
            '<p:sldLayoutIdLst>%s</p:sldLayoutIdLst><p:txStyles/></p:sldMaster>'
            % (A_NS, R_NS, P_NS, _esc(mid), _root_sp_tree(ph_xml), layout_id_lst))
        files[mi["part"]] = master_xml.encode("utf-8")
        m_rels = [("rIdTheme1", REL_TYPES["theme"], "../theme/theme1.xml")]
        for li in layout_children:
            m_rels.append(("rIdLayout%d" % (li["index"] + 1), REL_TYPES["slideLayout"],
                           "../slideLayouts/slideLayout%d.xml" % (li["index"] + 1)))
        files["ppt/slideMasters/_rels/slideMaster%d.xml.rels" % (mi["index"] + 1)] = \
            _rels_xml(m_rels).encode("utf-8")
        master_parts[mi["part"]] = m
    for lid, li in layout_by_id.items():
        l = li["obj"]
        id_counter = [2]
        ph_xml = "".join(_placeholder_def_xml(p, id_counter) for p in l.get("placeholders") or [])
        layout_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sldLayout xmlns:a="%s" xmlns:r="%s" xmlns:p="%s" type="titleAndContent">'
            '<p:cSld name="%s">%s</p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
            % (A_NS, R_NS, P_NS, _esc(lid), _root_sp_tree(ph_xml)))
        files[li["part"]] = layout_xml.encode("utf-8")
        mi = master_by_id.get(l.get("masterId"))
        master_part = mi["part"] if mi else "ppt/slideMasters/slideMaster1.xml"
        rel_target = "../slideMasters/slideMaster%d.xml" % ((mi["index"] + 1) if mi else 1)
        files["ppt/slideLayouts/_rels/slideLayout%d.xml.rels" % (li["index"] + 1)] = \
            _rels_xml([("rIdMaster1", REL_TYPES["slideMaster"], rel_target)]).encode("utf-8")
        layout_parts[li["part"]] = li
    # slides + notes + media
    deck_ctx = {"media": [], "media_count": 0}
    slide_idx_entries = []
    for k, slide in enumerate(slides):
        slide_num = k + 1
        slide_part = "ppt/slides/slide%d.xml" % slide_num
        slide_id = slide.get("slideId") or ("s%d" % slide_num)
        lid = slide.get("layoutId")
        li = layout_by_id.get(lid) or layout_by_id.get(first_layout) or next(iter(layout_by_id.values()))
        layout_part = li["part"]
        layout_id = li["obj"]["layoutId"]
        master_part = "ppt/slideMasters/slideMaster%d.xml" % (li["index"] and 1 or 1)
        mi = master_by_id.get(li["obj"].get("masterId"))
        master_target = "../slideMasters/slideMaster%d.xml" % ((mi["index"] + 1) if mi else 1)
        slide_rels = [("rIdLayout1", REL_TYPES["slideLayout"],
                       "../slideLayouts/slideLayout%d.xml" % (li["index"] + 1))]
        id_counter = [2]
        shapes_xml = "".join(_shape_xml(shape, deck_ctx, slide_rels, id_counter)
                             for shape in slide.get("shapes") or [])
        slide_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sld xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
            '<p:cSld name="%s">%s</p:cSld>'
            '<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
            % (A_NS, R_NS, P_NS, _esc(slide_id), _root_sp_tree(shapes_xml)))
        files[slide_part] = slide_xml.encode("utf-8")
        # notes
        notes = slide.get("notes") or {}
        notes_id = notes.get("notesId") or ("n%d" % slide_num)
        notes_text = str(notes.get("text") or "")
        notes_lines = notes_text.split("\n") if notes_text != "" else [""]
        notes_paragraphs = [{"text": line, "style": BODY_TEXT_STYLE,
                             "alignment": "left", "level": 0} for line in notes_lines]
        notes_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:notes xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
            '<p:cSld name="%s">%s</p:cSld></p:notes>'
            % (A_NS, R_NS, P_NS, _esc(notes_id),
               _root_sp_tree(
                   '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes" descr="%s"/>'
                   '<p:cNvSpPr/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
                   '<p:spPr><a:xfrm><a:off x="685800" y="4400550"/>'
                   '<a:ext cx="5486400" cy="4114800"/></a:xfrm></p:spPr>'
                   '<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>'
                   % (_meta_attr({"v": 1, "kind": "notes", "notesId": notes_id}),
                      _paragraphs_xml(notes_paragraphs)))))
        notes_part = "ppt/notesSlides/notesSlide%d.xml" % slide_num
        files[notes_part] = notes_xml.encode("utf-8")
        files["ppt/notesSlides/_rels/notesSlide%d.xml.rels" % slide_num] = _rels_xml(
            [("rIdSlide1", REL_TYPES["slide"], "../slides/slide%d.xml" % slide_num)]).encode("utf-8")
        slide_rels.append(("rIdNotes1", REL_TYPES["notesSlide"],
                           "../notesSlides/notesSlide%d.xml" % slide_num))
        files["ppt/slides/_rels/slide%d.xml.rels" % slide_num] = _rels_xml(slide_rels).encode("utf-8")
        slide_idx_entries.append((256 + k, "rIdSlide%d" % slide_num, slide_part))
    for part, data in deck_ctx["media"]:
        files[part] = data
    # presentation + rels
    pres_rels = []
    master_entries = []
    for i, (mid, mi) in enumerate(master_by_id.items()):
        rid = "rIdMaster%d" % (i + 1)
        pres_rels.append((rid, REL_TYPES["slideMaster"],
                          "slideMasters/slideMaster%d.xml" % (mi["index"] + 1)))
        master_entries.append('<p:sldMasterId id="%d" r:id="%s"/>'
                              % (2147483648 + i, rid))
    for num, rid, part in slide_idx_entries:
        pres_rels.append((rid, REL_TYPES["slide"], part[len("ppt/"):]))
    pres_rels.append(("rIdPresProps1", REL_TYPES["presProps"], "presProps.xml"))
    pres_rels.append(("rIdViewProps1", REL_TYPES["viewProps"], "viewProps.xml"))
    pres_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<p:presentation xmlns:a="%s" xmlns:r="%s" xmlns:p="%s">'
        '<p:sldMasterIdLst>%s</p:sldMasterIdLst><p:sldIdLst>%s</p:sldIdLst>'
        '<p:sldSz cx="%d" cy="%d"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
        % (A_NS, R_NS, P_NS, "".join(master_entries),
           "".join('<p:sldId id="%d" r:id="%s"/>' % (num, rid)
                   for num, rid, _ in slide_idx_entries),
           slide_width, slide_height))
    files["ppt/presentation.xml"] = pres_xml.encode("utf-8")
    files["ppt/_rels/presentation.xml.rels"] = _rels_xml(pres_rels).encode("utf-8")
    files["_rels/.rels"] = _rels_xml([
        ("rId1", REL_TYPES["officeDocument"], "ppt/presentation.xml"),
        ("rId2", REL_TYPES["core"], "docProps/core.xml"),
        ("rId3", REL_TYPES["extended"], "docProps/app.xml"),
    ]).encode("utf-8")
    overrides = [
        "/ppt/presentation.xml|application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
        "/ppt/presProps.xml|application/vnd.openxmlformats-officedocument.presentationml.presProps+xml",
        "/ppt/viewProps.xml|application/vnd.openxmlformats-officedocument.presentationml.viewProps+xml",
        "/ppt/theme/theme1.xml|application/vnd.openxmlformats-officedocument.theme+xml",
        "/docProps/core.xml|application/vnd.openxmlformats-package.core-properties+xml",
        "/docProps/app.xml|application/vnd.openxmlformats-officedocument.extended-properties+xml",
    ]
    for mi in master_by_id.values():
        overrides.append("/%s|application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml" % mi["part"])
    for li in layout_by_id.values():
        overrides.append("/%s|application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml" % li["part"])
    for k in range(len(slides)):
        overrides.append("/ppt/slides/slide%d.xml|application/vnd.openxmlformats-officedocument.presentationml.slide+xml" % (k + 1))
        overrides.append("/ppt/notesSlides/notesSlide%d.xml|application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml" % (k + 1))
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<Types xmlns="%s">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Default Extension="png" ContentType="image/png"/>%s</Types>'
        % (CT_NS, "".join('<Override PartName="%s" ContentType="%s"/>' % (p, c)
                         for p, c in (o.split("|", 1) for o in overrides))))
    files["[Content_Types].xml"] = content_types.encode("utf-8")
    if preserved_parts:
        for name, b64_text in preserved_parts.items():
            if not isinstance(name, str) or not name or name.startswith("/") or ".." in name.split("/"):
                raise AdapterError("invalid_request", "invalid preserved part name %r" % (name,))
            if name in files:
                warnings.append({"code": "preserved_part_collision", "part": name})
                continue
            if isinstance(b64_text, (bytes, bytearray)):
                data = bytes(b64_text)
            else:
                data = _unb64(b64_text)
            low = name.lower()
            if "vbaproject" in low or "macros" in low or low.endswith(".pptm"):
                raise AdapterError("unsupported_capability", "macro parts are not accepted",
                                   {"feature": "macros", "part": name})
            if low.startswith("ppt/embeddings/"):
                raise AdapterError("unsupported_capability", "embedded objects are not accepted",
                                   {"feature": "embedded_objects", "part": name})
            if re.search(r"\.(mp4|mov|avi|wmv|m4v|mp3|wav|m4a)$", low):
                raise AdapterError("unsupported_capability", "media parts are not accepted",
                                   {"feature": "media", "part": name})
            files[name] = data
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            _zip_write(zf, name, files[name])
    return buf.getvalue(), sorted(files), warnings


# =========================================================================
# Reading / parsing
# =========================================================================
def _normalize_part(part):
    out = []
    for seg in str(part or "").split("/"):
        if seg in ("", "."):
            continue
        if seg == "..":
            if out:
                out.pop()
            continue
        out.append(seg)
    return "/".join(out)


def _resolve_target(base_part, target):
    if not isinstance(target, str) or not target:
        return None
    if target.startswith("/"):
        return _normalize_part(target)
    base_dir = "/".join(str(base_part).split("/")[:-1])
    return _normalize_part(base_dir + "/" + target)


def _parse_rels(xml):
    out = []
    for m in re.finditer(r"<Relationship\b([^>]*?)/?>", xml or "", re.S):
        at = _attrs(m.group(1))
        out.append({"id": at.get("Id"), "type": at.get("Type"),
                    "target": at.get("Target"),
                    "targetMode": at.get("TargetMode")})
    return out


def _extract_children(xml):
    pattern = re.compile(r"<(/?)(p:sp|p:pic|p:grpSp)\b([^>]*?)(/?)>", re.S)
    out = []
    pos = 0
    while True:
        m = pattern.search(xml, pos)
        if not m:
            break
        if m.group(1) == "/":
            pos = m.end()
            continue
        tag = m.group(2)
        if m.group(4) == "/":
            out.append((tag, "", m.group(0)))
            pos = m.end()
            continue
        depth = 1
        p = m.end()
        close_match = None
        while depth > 0:
            m2 = pattern.search(xml, p)
            if not m2:
                raise AdapterError("invalid_request", "unterminated %s element" % tag)
            if m2.group(2) == tag:
                if m2.group(1) == "/":
                    depth -= 1
                    if depth == 0:
                        close_match = m2
                        break
                elif m2.group(4) != "/":
                    depth += 1
            p = m2.end()
        out.append((tag, xml[m.end():close_match.start()], xml[m.start():close_match.end()]))
        pos = close_match.end()
    return out


def _sp_tree(xml):
    m = re.search(r"<p:spTree\b[^>]*>(.*)</p:spTree>", xml or "", re.S)
    if not m:
        raise AdapterError("invalid_request", "slide part missing p:spTree")
    return m.group(1)


def _parse_xfrm(fragment):
    off = re.search(r'<a:off\b([^>]*?)/?>', fragment, re.S)
    ext = re.search(r'<a:ext\b([^>]*?)/?>', fragment, re.S)
    try:
        x = int(_attrs(off.group(1)).get("x", 0)) if off else 0
        y = int(_attrs(off.group(1)).get("y", 0)) if off else 0
        w = int(_attrs(ext.group(1)).get("cx", 1000000)) if ext else 1000000
        h = int(_attrs(ext.group(1)).get("cy", 500000)) if ext else 500000
    except (TypeError, ValueError):
        x, y, w, h = 0, 0, 1000000, 500000
    return x, y, w, h


def _parse_paragraphs(sp_inner, shape_id, meta):
    tx_m = re.search(r"<p:txBody\b[^>]*>(.*?)</p:txBody>", sp_inner, re.S)
    if not tx_m:
        return []
    body = tx_m.group(1)
    meta_ids = meta.get("paragraphIds") if isinstance(meta.get("paragraphIds"), list) else []
    paras = []
    idx = 0
    for pm in re.finditer(r"<a:p\b[^>]*>(.*?)</a:p>", body, re.S):
        frag = pm.group(1)
        ppr = re.search(r"<a:pPr\b([^>]*?)/?>", frag, re.S)
        p_at = _attrs(ppr.group(1)) if ppr else {}
        algn = XML_TO_ALIGN.get(p_at.get("algn", "l"), "left")
        try:
            level = int(p_at.get("lvl", 0))
        except (TypeError, ValueError):
            level = 0
        level = max(0, min(8, level))
        rpr = re.search(r"<a:rPr\b([^>]*?)/?>", frag, re.S)
        r_at = _attrs(rpr.group(1)) if rpr else {}
        try:
            font_size = float(r_at.get("sz", 1800)) / 100.0
        except (TypeError, ValueError):
            font_size = 18.0
        bold = str(r_at.get("b", "0")).lower() in ("1", "true")
        italic = str(r_at.get("i", "0")).lower() in ("1", "true")
        color_m = re.search(r'<a:srgbClr\b([^>]*?)/?>', frag, re.S)
        color = "#" + (_attrs(color_m.group(1)).get("val", "202733") if color_m else "202733")
        text = "".join(_unescape(m.group(1)) if m.lastindex else ""
                       for m in re.finditer(r"<a:t\b[^>]*>(.*?)</a:t>", frag, re.S))
        pid = meta_ids[idx] if idx < len(meta_ids) and isinstance(meta_ids[idx], str) and meta_ids[idx] \
            else ("para-%s-%d" % (shape_id, idx + 1))
        paras.append({"paragraphId": pid, "text": text, "level": level,
                      "alignment": algn,
                      "style": {"fontSize": font_size, "bold": bold,
                                "italic": italic, "color": color}})
        idx += 1
    return paras


def _parse_shape(tag, inner, full, rels_by_id, parts, part_name, used_ids, para_counter):
    cnv = re.search(r"<p:cNvPr\b([^>]*?)/?>", full, re.S)
    at = _attrs(cnv.group(1)) if cnv else {}
    meta = _parse_meta(at.get("descr", ""))
    raw_id = meta.get("shapeId") if isinstance(meta.get("shapeId"), str) and meta.get("shapeId") else None
    if not raw_id:
        raw_id = at.get("name") or ""
    if not raw_id or raw_id in used_ids:
        para_counter["shape"] = para_counter.get("shape", 0) + 1
        candidate = raw_id or ("sh-import-%d" % para_counter["shape"])
        if candidate in used_ids:
            candidate = "%s-%d" % (candidate, para_counter["shape"])
        raw_id = candidate
    used_ids.add(raw_id)
    shape_id = raw_id
    full_xfrm = re.search(r"<a:xfrm\b[^>]*>(.*?)</a:xfrm>", full, re.S)
    x, y, w, h = _parse_xfrm(full_xfrm.group(1) if full_xfrm else "")
    if tag == "p:grpSp":
        group_id = meta.get("groupId") or ("grp-" + shape_id)
        children = []
        for ctag, cinner, cfull in _extract_children(inner):
            child = _parse_shape(ctag, cinner, cfull, rels_by_id, parts, part_name,
                                 used_ids, para_counter)
            if child.get("kind") != "group":
                child["groupId"] = group_id
            children.append(child)
        return {"shapeId": shape_id, "groupId": group_id, "kind": "group",
                "name": meta.get("name") or at.get("name") or shape_id,
                "x": x, "y": y, "width": w, "height": h, "rotation": 0,
                "children": children}
    if tag == "p:pic":
        blip = re.search(r"<a:blip\b([^>]*?)/?>", full, re.S)
        bat = _attrs(blip.group(1)) if blip else {}
        link = bat.get("r:link")
        embed = bat.get("r:embed")
        if link:
            raise AdapterError("unsupported_capability", "external linked images are not supported",
                               {"feature": "external_links"})
        if not embed:
            raise AdapterError("unsupported_capability", "picture is missing an embedded image",
                               {"feature": "image_link"})
        rel = rels_by_id.get(embed)
        if rel is None:
            raise AdapterError("invalid_request", "image relationship %r not found" % (embed,))
        target = _resolve_target(part_name, rel.get("target"))
        if target not in parts:
            raise AdapterError("invalid_request", "image part %r not found" % (target,))
        data = parts[target]
        try:
            info = png_info(data)
        except ValueError as exc:
            raise AdapterError("validation_failed", "embedded image is not a valid PNG: %s" % exc)
        name = meta.get("name") or at.get("name") or shape_id
        if meta.get("kind") == "chart" or meta.get("chartMode") in ("dynamic", "frozen"):
            binding = meta.get("binding") if isinstance(meta.get("binding"), dict) else {}
            graph_data = meta.get("graphData") if isinstance(meta.get("graphData"), dict) else \
                (binding.get("graph") if isinstance(binding.get("graph"), dict) else {})
            if not binding:
                binding = {"sourceId": meta.get("sourceId"),
                           "resultVersion": meta.get("sourceVersion") or "r1",
                           "inputDigest": meta.get("inputDigest"),
                           "graph": graph_data}
            frozen = bool(meta.get("frozen"))
            chart_mode = meta.get("chartMode") or ("frozen" if frozen else "dynamic")
            if chart_mode == "frozen":
                frozen = True
            shape = {"shapeId": shape_id, "kind": "chart", "name": name,
                     "x": x, "y": y, "width": w, "height": h, "rotation": 0,
                     "chartMode": chart_mode, "frozen": frozen,
                     "sourceId": meta.get("sourceId") or binding.get("sourceId"),
                     "sourceVersion": meta.get("sourceVersion") or binding.get("resultVersion"),
                     "binding": binding, "graphData": graph_data,
                     "pngBase64": _b64(data), "pngSha256": info["sha256"],
                     "mime": "image/png",
                     "stale": False if frozen else bool(meta.get("stale")),
                     "pendingVersion": None if frozen else meta.get("pendingVersion")}
            if shape.get("groupId") or meta.get("groupId"):
                shape["groupId"] = meta.get("groupId")
            return shape
        shape = {"shapeId": shape_id, "kind": "image", "name": name,
                 "x": x, "y": y, "width": w, "height": h, "rotation": 0,
                 "chartMode": None, "frozen": False, "sourceId": None,
                 "sourceVersion": None, "binding": None, "graphData": None,
                 "pngBase64": _b64(data), "pngSha256": info["sha256"],
                 "mime": "image/png", "stale": False, "pendingVersion": None}
        if meta.get("groupId"):
            shape["groupId"] = meta.get("groupId")
        return shape
    # p:sp
    ph_m = re.search(r"<p:ph\b([^>]*?)/?>", inner, re.S)
    ph_at = _attrs(ph_m.group(1)) if ph_m else {}
    meta_kind = meta.get("kind")
    if meta_kind in ("textbox", "shape", "placeholder"):
        kind = meta_kind
    elif ph_m:
        kind = "placeholder"
    else:
        cnv_sp = re.search(r"<p:cNvSpPr\b([^>]*?)/?>", inner, re.S)
        tx_at = _attrs(cnv_sp.group(1)) if cnv_sp else {}
        kind = "textbox" if tx_at.get("txBox") == "1" else "shape"
    paragraphs = _parse_paragraphs(inner, shape_id, meta)
    if not paragraphs:
        paragraphs = [{"paragraphId": ("para-%s-1" % shape_id), "text": "",
                       "level": 0, "alignment": "left",
                       "style": dict(DEFAULT_TEXT_STYLE)}]
    sp_pr = re.search(r"<p:spPr\b[^>]*>(.*?)</p:spPr>", inner, re.S)
    sp_pr_frag = sp_pr.group(1) if sp_pr else ""
    if "fill" in meta:
        fill = meta.get("fill")
    else:
        fill = None
        if "<a:solidFill>" in sp_pr_frag and "<a:noFill" not in sp_pr_frag:
            cm = re.search(r'<a:srgbClr\b([^>]*?)/?>', sp_pr_frag, re.S)
            if cm:
                fill = "#" + _attrs(cm.group(1)).get("val", "202733")
    if "line" in meta:
        line = meta.get("line")
    else:
        line = None
        ln_m = re.search(r"<a:ln\b[^>]*>(.*?)</a:ln>", sp_pr_frag, re.S)
        if ln_m and "<a:noFill" not in ln_m.group(1):
            cm = re.search(r'<a:srgbClr\b([^>]*?)/?>', ln_m.group(1), re.S)
            if cm:
                line = "#" + _attrs(cm.group(1)).get("val", "202733")
    shape = {"shapeId": shape_id, "kind": kind,
             "name": meta.get("name") or at.get("name") or shape_id,
             "x": x, "y": y, "width": w, "height": h, "rotation": 0,
             "fill": fill, "line": line, "paragraphs": paragraphs}
    if kind == "placeholder":
        raw_type = meta.get("placeholderType") or ph_at.get("type") or "body"
        ptype = XML_TO_PH_TYPE.get(raw_type, raw_type)
        try:
            idx = int(meta.get("idx", ph_at.get("idx", 1)))
        except (TypeError, ValueError):
            idx = 1
        shape["placeholderType"] = ptype
        shape["idx"] = idx
        shape["placeholderId"] = meta.get("placeholderId") or ("ph-%s" % shape_id)
    if kind == "shape":
        geom_m = re.search(r'<a:prstGeom\b([^>]*?)/?>', sp_pr_frag, re.S)
        shape["geometry"] = meta.get("geometry") or (
            _attrs(geom_m.group(1)).get("prst", "rect") if geom_m else "rect")
    if meta.get("groupId"):
        shape["groupId"] = meta.get("groupId")
    return shape


def _parse_sp_tree_shapes(xml, rels_by_id, parts, part_name, used_ids):
    tree = _sp_tree(xml)
    para_counter = {}
    shapes = []
    for tag, inner, full in _extract_children(tree):
        shapes.append(_parse_shape(tag, inner, full, rels_by_id, parts, part_name,
                                   used_ids, para_counter))
    return shapes


def _parse_placeholder_defs(xml, used_ids=None):
    used_ids = used_ids if used_ids is not None else set()
    tree = _sp_tree(xml)
    defs = []
    for tag, inner, full in _extract_children(tree):
        if tag != "p:sp":
            continue
        ph_m = re.search(r"<p:ph\b([^>]*?)/?>", inner, re.S)
        cnv = re.search(r"<p:cNvPr\b([^>]*?)/?>", full, re.S)
        at = _attrs(cnv.group(1)) if cnv else {}
        meta = _parse_meta(at.get("descr", ""))
        if not ph_m and meta.get("kind") != "placeholder":
            continue
        ph_at = _attrs(ph_m.group(1)) if ph_m else {}
        raw_type = meta.get("placeholderType") or ph_at.get("type") or "body"
        ptype = XML_TO_PH_TYPE.get(raw_type, raw_type)
        try:
            idx = int(meta.get("idx", ph_at.get("idx", 1)))
        except (TypeError, ValueError):
            idx = 1
        pid = meta.get("placeholderId") or at.get("name") or ("ph-%s-%d" % (ptype, idx))
        if pid in used_ids:
            pid = "%s-%d" % (pid, len(used_ids) + 1)
        used_ids.add(pid)
        full_xfrm = re.search(r"<a:xfrm\b[^>]*>(.*?)</a:xfrm>", full, re.S)
        x, y, w, h = _parse_xfrm(full_xfrm.group(1) if full_xfrm else "")
        style = meta.get("style") if isinstance(meta.get("style"), dict) else \
            (dict(TITLE_TEXT_STYLE) if ptype == "title" else dict(BODY_TEXT_STYLE))
        defs.append({"placeholderId": pid, "placeholderType": ptype, "idx": idx,
                     "x": x, "y": y, "width": w, "height": h, "style": style})
    return defs


def _parse_theme(xml):
    name_m = re.search(r'<a:theme\b[^>]*\bname="([^"]*)"', xml or "")
    name = _unescape(name_m.group(1)) if name_m else "LabArchive"
    colors = {"accent1": "#195BBD", "accent2": "#D9534F",
              "text1": "#202733", "background1": "#FFFFFF"}
    scheme_m = re.search(r"<a:clrScheme\b[^>]*>(.*?)</a:clrScheme>", xml or "", re.S)
    if scheme_m:
        frag = scheme_m.group(1)
        for slot, key in (("dk1", "text1"), ("lt1", "background1"),
                          ("accent1", "accent1"), ("accent2", "accent2")):
            m = re.search(r"<a:%s\b[^>]*>(.*?)</a:%s>" % (slot, slot), frag, re.S)
            if m:
                c = re.search(r'<a:srgbClr\b([^>]*?)/?>', m.group(1))
                if c:
                    colors[key] = "#" + _attrs(c.group(1)).get("val", "202733")
    return {"name": name, "colors": colors}


def _parse_notes(xml, default_id):
    name_m = re.search(r'<p:cSld\b[^>]*\bname="([^"]*)"', xml or "")
    notes_id = _unescape(name_m.group(1)) if name_m and name_m.group(1) else default_id
    lines = []
    for pm in re.finditer(r"<a:p\b[^>]*>(.*?)</a:p>", xml or "", re.S):
        frag = pm.group(1)
        text = "".join(_unescape(m.group(1))
                       for m in re.finditer(r"<a:t\b[^>]*>(.*?)</a:t>", frag, re.S))
        lines.append(text)
    return {"notesId": notes_id, "text": "\n".join(lines)}


def _is_known_part(name):
    if name in ("[Content_Types].xml", "_rels/.rels", "docProps/core.xml",
                "docProps/app.xml", "ppt/presentation.xml",
                "ppt/_rels/presentation.xml.rels", "ppt/presProps.xml",
                "ppt/viewProps.xml"):
        return True
    if re.match(r"^ppt/theme/theme\d+\.xml$", name):
        return True
    if re.match(r"^ppt/slideMasters/slideMaster\d+\.xml(\.rels)?$", name):
        return True
    if re.match(r"^ppt/slideMasters/_rels/slideMaster\d+\.xml\.rels$", name):
        return True
    if re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml(\.rels)?$", name):
        return True
    if re.match(r"^ppt/slideLayouts/_rels/slideLayout\d+\.xml\.rels$", name):
        return True
    if re.match(r"^ppt/slides/slide\d+\.xml(\.rels)?$", name):
        return True
    if re.match(r"^ppt/slides/_rels/slide\d+\.xml\.rels$", name):
        return True
    if re.match(r"^ppt/notesSlides/notesSlide\d+\.xml(\.rels)?$", name):
        return True
    if re.match(r"^ppt/notesSlides/_rels/notesSlide\d+\.xml\.rels$", name):
        return True
    if re.match(r"^ppt/media/image\d+\.png$", name):
        return True
    return False


def read_pptx(data, display_name=""):
    if not isinstance(data, (bytes, bytearray)) or not bytes(data).startswith(b"PK"):
        raise AdapterError("invalid_request", "pptx file is not a ZIP package")
    try:
        zf = zipfile.ZipFile(io.BytesIO(bytes(data)), "r")
    except Exception as exc:
        raise AdapterError("invalid_request", "pptx ZIP open failed: %s" % exc)
    with zf:
        parts = {name: zf.read(name) for name in zf.namelist()}
        source_parts = sorted(parts.keys())
        # explicit unsupported active features / package parts
        for name in parts:
            low = name.lower()
            if "vbaproject" in low or low.endswith(".pptm") or "macroenabled" in low:
                raise AdapterError("unsupported_capability", "macro-enabled presentations are not supported",
                                   {"feature": "macros", "part": name})
            if low.startswith("ppt/embeddings/"):
                raise AdapterError("unsupported_capability", "embedded objects are not supported",
                                   {"feature": "embedded_objects", "part": name})
            if low.startswith("ppt/media/") and re.search(r"\.(mp4|mov|avi|wmv|m4v|mp3|wav|m4a)$", low):
                raise AdapterError("unsupported_capability", "audio/video media is not supported",
                                   {"feature": "media", "part": name})
        if "[Content_Types].xml" not in parts or "ppt/presentation.xml" not in parts:
            raise AdapterError("invalid_request", "pptx package is missing required parts")
        try:
            ct_xml = parts["[Content_Types].xml"].decode("utf-8", "replace")
        except Exception:
            raise AdapterError("invalid_request", "cannot decode content types")
        if "macroenabled" in ct_xml.lower():
            raise AdapterError("unsupported_capability", "macro-enabled content type is not supported",
                               {"feature": "macros"})
        # scan XML parts for unsupported active features and external links
        rels_cache = {}
        for name, raw in parts.items():
            if not name.endswith((".xml", ".rels")):
                continue
            try:
                xml = raw.decode("utf-8", "replace")
            except Exception:
                continue
            if name.endswith(".rels"):
                rel_list = _parse_rels(xml)
                rels_cache[name] = rel_list
                for rel in rel_list:
                    if str(rel.get("targetMode", "")).lower() == "external":
                        raise AdapterError("unsupported_capability", "external relationships are not supported",
                                           {"feature": "external_links", "part": name,
                                            "target": rel.get("target")})
            else:
                for pattern, feature in UNSUPPORTED_TAG_FEATURES:
                    if pattern.search(xml):
                        raise AdapterError("unsupported_capability",
                                           "pptx feature %s is not supported" % feature,
                                           {"feature": feature, "part": name})
                if re.search(r"<a:blip\b[^>]*\br:link=", xml):
                    raise AdapterError("unsupported_capability", "external linked images are not supported",
                                       {"feature": "external_links", "part": name})
        # parse presentation and relationships
        rels_by_part = {}
        for name, rel_list in rels_cache.items():
            if name == "_rels/.rels":
                rels_by_part[""] = rel_list
            elif "/_rels/" in name:
                base = name.replace("/_rels/", "/")
                if base.endswith(".rels"):
                    base = base[:-5]
                rels_by_part[base] = rel_list
        try:
            pres_xml = parts["ppt/presentation.xml"].decode("utf-8")
        except Exception:
            raise AdapterError("invalid_request", "presentation.xml is not UTF-8")
        pres_rels = {r["id"]: r for r in rels_by_part.get("ppt/presentation.xml", [])}
        # core props
        core_title = ""
        presentation_id = "pres-s1"
        version = "r1"
        if "docProps/core.xml" in parts:
            core = parts["docProps/core.xml"].decode("utf-8", "replace")
            m = re.search(r"<dc:title>(.*?)</dc:title>", core, re.S)
            if m:
                core_title = _unescape(m.group(1))
            m = re.search(r"<dc:identifier>(.*?)</dc:identifier>", core, re.S)
            if m and m.group(1).strip():
                presentation_id = _unescape(m.group(1))
            m = re.search(r"<cp:revision>(.*?)</cp:revision>", core, re.S)
            if m and m.group(1).strip():
                version = _unescape(m.group(1))
        # slide size
        sz_m = re.search(r'<p:sldSz\b([^>]*?)/?>', pres_xml, re.S)
        sz_at = _attrs(sz_m.group(1)) if sz_m else {}
        slide_width = int(sz_at.get("cx", 12192000))
        slide_height = int(sz_at.get("cy", 6858000))
        # masters & layouts
        masters_out = []
        layouts_out = []
        master_part_to_id = {}
        layout_part_to_obj = {}
        master_entries = []
        master_m = re.search(r"<p:sldMasterIdLst\b[^>]*>(.*?)</p:sldMasterIdLst>", pres_xml, re.S)
        if master_m:
            for mm in re.finditer(r"<p:sldMasterId\b([^>]*?)/?>", master_m.group(1), re.S):
                mat = _attrs(mm.group(1))
                rid = mat.get("r:id") or mat.get("id")
                rel = pres_rels.get(rid)
                if rel:
                    master_entries.append(_resolve_target("ppt/presentation.xml", rel.get("target")))
        if not master_entries:
            master_entries = sorted(n for n in parts
                                    if re.match(r"^ppt/slideMasters/slideMaster\d+\.xml$", n))
        master_parts_seen = set()
        for mpart in master_entries:
            if mpart in master_parts_seen or mpart not in parts:
                continue
            master_parts_seen.add(mpart)
            xml = parts[mpart].decode("utf-8", "replace")
            name_m = re.search(r'<p:cSld\b[^>]*\bname="([^"]*)"', xml)
            mid = _unescape(name_m.group(1)) if name_m and name_m.group(1) else \
                ("master%d" % (len(masters_out) + 1))
            master_part_to_id[mpart] = mid
            mrels = {r["id"]: r for r in rels_by_part.get(mpart, [])}
            theme_obj = None
            for r in mrels.values():
                if r.get("type") == REL_TYPES["theme"]:
                    tpart = _resolve_target(mpart, r.get("target"))
                    if tpart in parts:
                        theme_obj = _parse_theme(parts[tpart].decode("utf-8", "replace"))
            if theme_obj is None:
                theme_obj = _parse_theme("")
            master_obj = {"masterId": mid, "name": mid, "theme": theme_obj,
                          "placeholders": _parse_placeholder_defs(xml, set())}
            masters_out.append(master_obj)
            layout_order = []
            lm = re.search(r"<p:sldLayoutIdLst\b[^>]*>(.*?)</p:sldLayoutIdLst>", xml, re.S)
            if lm:
                for lmi in re.finditer(r"<p:sldLayoutId\b([^>]*?)/?>", lm.group(1), re.S):
                    lat = _attrs(lmi.group(1))
                    rid = lat.get("r:id") or lat.get("id")
                    rel = mrels.get(rid)
                    if rel:
                        lpart = _resolve_target(mpart, rel.get("target"))
                        if lpart not in layout_order:
                            layout_order.append(lpart)
            for r in mrels.values():
                if r.get("type") == REL_TYPES["slideLayout"]:
                    lpart = _resolve_target(mpart, r.get("target"))
                    if lpart not in layout_order:
                        layout_order.append(lpart)
            for lpart in layout_order:
                if lpart in layout_part_to_obj or lpart not in parts:
                    continue
                lxml = parts[lpart].decode("utf-8", "replace")
                lname = re.search(r'<p:cSld\b[^>]*\bname="([^"]*)"', lxml)
                lid = _unescape(lname.group(1)) if lname and lname.group(1) else \
                    ("layout%d" % (len(layouts_out) + 1))
                lobj = {"layoutId": lid, "masterId": mid, "name": lid,
                        "placeholders": _parse_placeholder_defs(lxml, set())}
                # resolve layout -> master rel if present
                for lr in rels_by_part.get(lpart, []):
                    if lr.get("type") == REL_TYPES["slideMaster"]:
                        target_m = _resolve_target(lpart, lr.get("target"))
                        if target_m in master_part_to_id:
                            lobj["masterId"] = master_part_to_id[target_m]
                layouts_out.append(lobj)
                layout_part_to_obj[lpart] = lobj
        if not masters_out:
            masters_out = [json.loads(json.dumps(DEFAULT_MASTER, ensure_ascii=False))]
        if not layouts_out:
            layouts_out = [json.loads(json.dumps(DEFAULT_LAYOUT, ensure_ascii=False))]
        # slides in presentation order
        slide_parts = []
        sldlist = re.search(r"<p:sldIdLst\b[^>]*>(.*?)</p:sldIdLst>", pres_xml, re.S)
        if sldlist:
            for sm in re.finditer(r"<p:sldId\b([^>]*?)/?>", sldlist.group(1), re.S):
                sat = _attrs(sm.group(1))
                rid = sat.get("r:id") or sat.get("id")
                rel = pres_rels.get(rid)
                if rel:
                    spart = _resolve_target("ppt/presentation.xml", rel.get("target"))
                    if spart in parts and spart not in slide_parts:
                        slide_parts.append(spart)
        if not slide_parts:
            slide_parts = sorted(n for n in parts
                                 if re.match(r"^ppt/slides/slide\d+\.xml$", n))
        slides_out = []
        used_slide_ids = set()
        for k, spart in enumerate(slide_parts):
            sxml = parts[spart].decode("utf-8", "replace")
            name_m = re.search(r'<p:cSld\b[^>]*\bname="([^"]*)"', sxml)
            sid_raw = _unescape(name_m.group(1)) if name_m and name_m.group(1) else ("s%d" % (k + 1))
            slide_id = sid_raw
            if slide_id in used_slide_ids:
                suffix = 2
                while "%s-%d" % (sid_raw, suffix) in used_slide_ids:
                    suffix += 1
                slide_id = "%s-%d" % (sid_raw, suffix)
            used_slide_ids.add(slide_id)
            srels = {r["id"]: r for r in rels_by_part.get(spart, [])}
            layout_id = layouts_out[0]["layoutId"]
            for r in srels.values():
                if r.get("type") == REL_TYPES["slideLayout"]:
                    lpart = _resolve_target(spart, r.get("target"))
                    if lpart in layout_part_to_obj:
                        layout_id = layout_part_to_obj[lpart]["layoutId"]
            layout_obj = next((l for l in layouts_out if l["layoutId"] == layout_id), layouts_out[0])
            master_id = layout_obj.get("masterId", masters_out[0]["masterId"])
            used_ids = set()
            shapes = _parse_sp_tree_shapes(sxml, srels, parts, spart, used_ids)
            notes = None
            for r in srels.values():
                if r.get("type") == REL_TYPES["notesSlide"]:
                    npart = _resolve_target(spart, r.get("target"))
                    if npart in parts:
                        notes = _parse_notes(parts[npart].decode("utf-8", "replace"),
                                             "n%d" % (k + 1))
            if notes is None:
                notes = {"notesId": "n%d" % (k + 1), "text": ""}
            slides_out.append({"slideId": slide_id, "layoutId": layout_id,
                               "masterId": master_id, "shapes": shapes, "notes": notes})
        snapshot = {
            "schema": "slides.presentation.v1",
            "presentationId": presentation_id,
            "title": core_title,
            "slideWidth": slide_width,
            "slideHeight": slide_height,
            "version": version,
            "masters": masters_out,
            "layouts": layouts_out,
            "slides": slides_out,
            "sources": {},
            "sourceHistory": {},
        }
        preserved = {}
        opaque_names = []
        for name in source_parts:
            if not _is_known_part(name):
                preserved[name] = _b64(parts[name])
                opaque_names.append(name)
        warnings = []
        if opaque_names:
            warnings.append({"code": "preserved_opaque_parts", "parts": opaque_names})
        return {"snapshot": snapshot, "preservedParts": preserved,
                "warnings": warnings, "sourceParts": source_parts}
