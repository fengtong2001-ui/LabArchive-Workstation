"""Minimal OOXML .xlsx subset reader/writer (pure stdlib: zipfile + re).

Supported subset: simple worksheets, inline/shared strings, numbers, booleans, ISO dates
and normal formulas with cached values.  Unsupported parts/features are rejected with
explicit unsupported_capability and never silently dropped.  This is an internal
round-trip adapter subset, not a claim of full OOXML/Office fidelity.
"""
from __future__ import annotations

import io
import re
import zipfile

from .envelope import CONTRACT_VERSION

ALLOWED_PART_RE = re.compile(
    r"^(\[Content_Types\]\.xml|_rels/\.rels|xl/workbook\.xml|xl/_rels/workbook\.xml\.rels"
    r"|xl/worksheets/sheet[0-9]+\.xml|xl/sharedStrings\.xml)$")
SHEET_NAME_RE = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fff][A-Za-z0-9_\u4e00-\u9fff .\-]{0,30}$")
CELL_ADDR_RE = re.compile(r"^([A-Za-z]{1,3})([1-9][0-9]*)$")
UNSUPPORTED_SHEET_TAGS = (
    "mergeCells", "conditionalFormatting", "dataValidations", "hyperlinks", "autoFilter",
    "sheetProtection", "drawing", "legacyDrawing", "drawingHF", "tableParts",
    "pivotTableDefinition", "sortState", "protectedRange", "extLst", "oleObjects",
    "controls", "comments",
)


class AdapterError(Exception):
    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = dict(details or {})


def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


_ENTITY_RE = re.compile(r"&(#x[0-9A-Fa-f]+|#[0-9]+|lt|gt|quot|apos|amp);")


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
    return _ENTITY_RE.sub(repl, text)


def _attrs(raw):
    out = {}
    for m in re.finditer(r'([A-Za-z0-9_:.\-]+)\s*=\s*"([^"]*)"', raw or ""):
        out[m.group(1)] = _unescape(m.group(2))
    return out


def _col_index(letters):
    n = 0
    for ch in letters.upper():
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


def _col_letters(index):
    out = []
    n = index
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out.append(chr(ord("A") + rem))
    return "".join(reversed(out))


def _normalize_addr(raw):
    m = CELL_ADDR_RE.match(str(raw or "").strip())
    if not m:
        raise AdapterError("invalid_request", f"invalid cell address {raw!r}")
    col = _col_index(m.group(1))
    row = int(m.group(2))
    if col > 16384 or row > 1048576:
        raise AdapterError("invalid_request", f"cell address out of bounds {raw!r}")
    return row, col, f"{_col_letters(col)}{row}"


def _parse_number(text):
    text = str(text).strip()
    if re.fullmatch(r"-?[0-9]+", text):
        return int(text)
    if re.fullmatch(r"-?(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text):
        return float(text)
    raise AdapterError("validation_failed", f"invalid numeric cell value {text!r}")


def _shared_strings(zf, names):
    if "xl/sharedStrings.xml" not in names:
        return None
    xml = zf.read("xl/sharedStrings.xml").decode("utf-8")
    items = []
    for m in re.finditer(r"<(?:[A-Za-z0-9_]+:)?si\b[^>]*>(.*?)</(?:[A-Za-z0-9_]+:)?si>", xml, re.S):
        parts = []
        for t in re.finditer(r"<(?:[A-Za-z0-9_]+:)?t\b[^>]*>(.*?)</(?:[A-Za-z0-9_]+:)?t>",
                             m.group(1), re.S):
            parts.append(_unescape(t.group(1)))
        items.append("".join(parts))
    return items


def read_snapshot(data: bytes, display_name=""):
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise AdapterError("invalid_request", "xlsx data must be non-empty bytes")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except Exception as exc:
        raise AdapterError("invalid_request", f"not a readable xlsx zip: {exc}")
    with zf:
        names = []
        for info in zf.infolist():
            name = info.filename
            if name.startswith("/") or ".." in name.split("/") or "\\" in name:
                raise AdapterError("invalid_request", f"unsafe xlsx part name {name!r}")
            names.append(name)
        for name in names:
            lower = name.lower()
            if "vbaproject" in lower or lower.endswith(".bin"):
                raise AdapterError("unsupported_capability",
                                   "xlsx macros are not supported",
                                   {"feature": "macros", "part": name})
            if not ALLOWED_PART_RE.match(name):
                raise AdapterError("unsupported_capability",
                                   f"xlsx part {name!r} is not supported by the minimal subset",
                                   {"feature": "unsupported_part", "part": name})
        if "xl/workbook.xml" not in names or "xl/_rels/workbook.xml.rels" not in names:
            raise AdapterError("invalid_request", "xlsx missing workbook parts")
        try:
            workbook_xml = zf.read("xl/workbook.xml").decode("utf-8")
            rels_xml = zf.read("xl/_rels/workbook.xml.rels").decode("utf-8")
        except Exception as exc:
            raise AdapterError("invalid_request", f"xlsx decode failed: {exc}")
        shared = _shared_strings(zf, names)
        rels = {}
        for m in re.finditer(r"<(?:[A-Za-z0-9_]+:)?Relationship\b([^>]*?)/?>", rels_xml, re.S):
            at = _attrs(m.group(1))
            rid, target = at.get("Id"), at.get("Target")
            if not rid or not target:
                continue
            if target.startswith("/"):
                path = target.lstrip("/")
            elif target.startswith("xl/"):
                path = target
            else:
                path = "xl/" + target
            if ".." in path.split("/"):
                raise AdapterError("invalid_request", f"unsafe relationship target {target!r}")
            rels[rid] = path
        sheet_entries = []
        for m in re.finditer(r"<(?:[A-Za-z0-9_]+:)?sheet\b([^>]*?)/?>", workbook_xml, re.S):
            at = _attrs(m.group(1))
            name = at.get("name")
            rid = at.get("r:id")
            if rid is None:
                for k, v in at.items():
                    if k.endswith(":id"):
                        rid = v
                        break
            if not name or not rid:
                raise AdapterError("invalid_request", "xlsx sheet missing name/relationship id")
            if not SHEET_NAME_RE.match(name):
                raise AdapterError("validation_failed", f"invalid sheet name {name!r}")
            path = rels.get(rid)
            if path not in names:
                raise AdapterError("invalid_request", f"xlsx sheet part missing for {name!r}")
            sheet_entries.append((name, path))
        if not sheet_entries:
            raise AdapterError("invalid_request", "xlsx workbook has no sheets")
        sheets = []
        for name, part in sheet_entries:
            xml = zf.read(part).decode("utf-8")
            for tag in UNSUPPORTED_SHEET_TAGS:
                if re.search(r"<(?:[A-Za-z0-9_]+:)?" + tag + r"\b", xml):
                    raise AdapterError("unsupported_capability",
                                       f"xlsx worksheet feature {tag} is not supported",
                                       {"feature": tag, "sheet": name})
            cells = {}
            for cm in re.finditer(
                    r"<(?:[A-Za-z0-9_]+:)?c\b([^>]*?)(?:/>|>(.*?)</(?:[A-Za-z0-9_]+:)?c>)",
                    xml, re.S):
                c_at = _attrs(cm.group(1))
                inner = cm.group(2)
                if inner is None:
                    continue
                if "s" in c_at:
                    raise AdapterError("unsupported_capability",
                                       "cell styles are not supported by the minimal subset",
                                       {"feature": "cell_styles", "ref": c_at.get("r")})
                if not c_at.get("r"):
                    raise AdapterError("invalid_request", "cell missing r attribute")
                _row, _col, addr = _normalize_addr(c_at["r"])
                t = c_at.get("t")
                f_m = re.search(r"<(?:[A-Za-z0-9_]+:)?f\b([^>]*?)(?:/>|>(.*?)</(?:[A-Za-z0-9_]+:)?f>)",
                                inner, re.S)
                v_m = re.search(r"<(?:[A-Za-z0-9_]+:)?v\b[^>]*>(.*?)</(?:[A-Za-z0-9_]+:)?v>",
                                inner, re.S)
                is_m = re.search(r"<(?:[A-Za-z0-9_]+:)?is\b[^>]*>(.*?)</(?:[A-Za-z0-9_]+:)?is>",
                                 inner, re.S)
                if f_m:
                    f_at = _attrs(f_m.group(1) or "")
                    if f_at.get("t") in ("shared", "array", "dataTable"):
                        raise AdapterError("unsupported_capability",
                                           "shared/array formulas are not supported",
                                           {"feature": "formula_" + f_at.get("t"), "ref": addr})
                    ftext = _unescape(f_m.group(2) or "")
                    if not ftext.strip():
                        raise AdapterError("validation_failed", f"empty formula at {addr}")
                    formula = ftext if ftext.startswith("=") else "=" + ftext
                    cached_val, cached_type = None, "null"
                    if v_m is not None:
                        vtext = _unescape(v_m.group(1))
                        if t in ("str", "inlineStr"):
                            cached_val, cached_type = vtext, "text"
                        elif t == "b":
                            cached_val, cached_type = (vtext == "1"), "boolean"
                        elif t == "d":
                            cached_val, cached_type = vtext, "date"
                        elif t == "e":
                            cached_val, cached_type = vtext, "error"
                        elif t in (None, "n", ""):
                            if vtext != "":
                                cached_val, cached_type = _parse_number(vtext), "number"
                    cells[addr] = {"valueType": "formulaText", "value": formula,
                                   "cachedValue": cached_val, "cachedType": cached_type}
                    continue
                if t == "inlineStr":
                    text = ""
                    if is_m is not None:
                        parts = []
                        for tm in re.finditer(
                                r"<(?:[A-Za-z0-9_]+:)?t\b[^>]*>(.*?)</(?:[A-Za-z0-9_]+:)?t>",
                                is_m.group(1), re.S):
                            parts.append(_unescape(tm.group(1)))
                        text = "".join(parts)
                    elif v_m is not None:
                        text = _unescape(v_m.group(1))
                    cells[addr] = {"valueType": "text", "value": text}
                elif t == "s":
                    if shared is None or v_m is None:
                        raise AdapterError("invalid_request", "shared string cell without sharedStrings")
                    try:
                        idx = int(_unescape(v_m.group(1)))
                        text = shared[idx]
                    except Exception:
                        raise AdapterError("validation_failed", f"bad shared string index at {addr}")
                    cells[addr] = {"valueType": "text", "value": text}
                elif t == "str":
                    if v_m is None:
                        raise AdapterError("invalid_request", f"string cell missing value at {addr}")
                    cells[addr] = {"valueType": "text", "value": _unescape(v_m.group(1))}
                elif t == "b":
                    if v_m is None:
                        raise AdapterError("invalid_request", f"boolean cell missing value at {addr}")
                    cells[addr] = {"valueType": "boolean",
                                   "value": _unescape(v_m.group(1)) == "1"}
                elif t == "d":
                    if v_m is None:
                        raise AdapterError("invalid_request", f"date cell missing value at {addr}")
                    cells[addr] = {"valueType": "date", "value": _unescape(v_m.group(1))}
                elif t in (None, "n", ""):
                    if v_m is None:
                        continue
                    vtext = _unescape(v_m.group(1))
                    if vtext == "":
                        continue
                    cells[addr] = {"valueType": "number", "value": _parse_number(vtext)}
                elif t == "e":
                    raise AdapterError("unsupported_capability",
                                       "literal error cells are not supported",
                                       {"feature": "error_cell", "ref": addr})
                else:
                    raise AdapterError("unsupported_capability",
                                       f"cell type {t!r} is not supported",
                                       {"feature": f"cell_type:{t}", "ref": addr})
            sheets.append({"name": name, "cells": cells})
        return {"schema": "grid.workbook.v1", "displayName": display_name or "",
                "sheets": sheets}


def _cell_xml(addr, rec):
    if rec is None:
        return ""
    vtype = rec.get("valueType")
    if vtype == "formulaText":
        formula = rec.get("value", "")
        if not isinstance(formula, str) or not formula.startswith("="):
            raise AdapterError("validation_failed", f"invalid formula record at {addr}")
        inner = "<f>" + _esc(formula[1:]) + "</f>"
        ctype = rec.get("cachedType", "null")
        cval = rec.get("cachedValue")
        tattr = ""
        if ctype == "null" or cval is None:
            pass
        elif ctype == "number":
            inner += "<v>" + _esc(cval) + "</v>"
        elif ctype == "text":
            tattr = ' t="str"'
            inner += "<v>" + _esc(cval) + "</v>"
        elif ctype == "boolean":
            tattr = ' t="b"'
            inner += "<v>" + ("1" if cval else "0") + "</v>"
        elif ctype == "date":
            tattr = ' t="d"'
            inner += "<v>" + _esc(cval) + "</v>"
        elif ctype == "error":
            tattr = ' t="e"'
            inner += "<v>" + _esc(cval) + "</v>"
        else:
            raise AdapterError("validation_failed", f"unknown cachedType {ctype!r} at {addr}")
        return f'<c r="{addr}"{tattr}>{inner}</c>'
    if vtype == "text":
        return (f'<c r="{addr}" t="inlineStr"><is><t xml:space="preserve">'
                f'{_esc(rec.get("value", ""))}</t></is></c>')
    if vtype == "number":
        return f'<c r="{addr}"><v>{_esc(rec.get("value"))}</v></c>'
    if vtype == "boolean":
        return f'<c r="{addr}" t="b"><v>{"1" if rec.get("value") else "0"}</v></c>'
    if vtype == "date":
        return f'<c r="{addr}" t="d"><v>{_esc(rec.get("value"))}</v></c>'
    raise AdapterError("validation_failed", f"unsupported valueType {vtype!r} at {addr}")


def serialize_snapshot(snapshot):
    if not isinstance(snapshot, dict) or snapshot.get("schema") != "grid.workbook.v1":
        raise AdapterError("invalid_request", "snapshot must be grid.workbook.v1")
    sheets = snapshot.get("sheets")
    if not isinstance(sheets, list) or not sheets:
        raise AdapterError("invalid_request", "snapshot requires at least one sheet")
    seen_names = set()
    sheet_xmls = []
    for idx, sheet in enumerate(sheets, start=1):
        name = sheet.get("name")
        if not isinstance(name, str) or not SHEET_NAME_RE.match(name):
            raise AdapterError("invalid_request", f"invalid sheet name {name!r}")
        if name in seen_names:
            raise AdapterError("invalid_request", f"duplicate sheet name {name!r}")
        seen_names.add(name)
        rows = {}
        for addr, rec in (sheet.get("cells") or {}).items():
            r, c, norm = _normalize_addr(addr)
            rows.setdefault(r, []).append((c, norm, rec))
        body = []
        for r in sorted(rows):
            cells = sorted(rows[r], key=lambda x: x[0])
            body.append(f'<row r="{r}">' + "".join(_cell_xml(addr, rec) for _c, addr, rec in cells) + "</row>")
        xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               '<sheetData>' + "".join(body) + '</sheetData></worksheet>')
        sheet_xmls.append(("xl/worksheets/sheet%d.xml" % idx, xml))
    types_overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
        f'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(1, len(sheet_xmls) + 1))
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" '
                     'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     + types_overrides + '</Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" '
                 'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                 'Target="xl/workbook.xml"/></Relationships>')
    sheet_tags = "".join(f'<sheet name="{_esc(sheet.get("name"))}" sheetId="{i}" r:id="rId{i}"/>'
                         for i, sheet in enumerate(sheets, start=1))
    workbook_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                    '<sheets>' + sheet_tags + '</sheets></workbook>')
    rel_items = "".join(
        f'<Relationship Id="rId{i}" '
        f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, len(sheets) + 1))
    workbook_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                     '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                     + rel_items + '</Relationships>')
    parts = [
        ("[Content_Types].xml", content_types),
        ("_rels/.rels", root_rels),
        ("xl/workbook.xml", workbook_xml),
        ("xl/_rels/workbook.xml.rels", workbook_rels),
    ] + sheet_xmls
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, text in parts:
            zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, text.encode("utf-8"))
    return buf.getvalue()
