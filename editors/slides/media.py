"""G06 headless slides media model: PNG validation, image crop state, table
cell/grid normalization, snapshot strict validation, capabilities and external
unverified reports.

Pure Python 3.9 stdlib only (base64, copy, hashlib, json, re, struct, zlib); no
filesystem, GUI, Office, network, external decoder or third-party dependencies.
Session integration lives in ``session.py``.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import re
import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_IMAGE_BYTES = 5_000_000
MAX_IMAGE_DIM = 10_000
MAX_IMAGE_PIXELS = 25_000_000
MAX_TABLE_ROWS = 50
MAX_TABLE_COLS = 20
MAX_CELL_TEXT = 1000
MAX_WEIGHT = 1_000_000
PARA_ALIGN = ("left", "center", "right", "justify")
CELL_STYLE_KEYS = ("fontSize", "bold", "italic", "color", "fontFamily")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
DEFAULT_CELL_STYLE = {
    "fontSize": 14.0,
    "bold": False,
    "italic": False,
    "color": "#202733",
}


class MediaError(ValueError):
    """Validation error mapped to a PACT 1.0.0 ErrorResponse by the session."""

    def __init__(self, reason, message=None, details=None,
                 code="validation_failed"):
        self.code = code
        self.reason = reason
        self.details = details if isinstance(details, dict) else {}
        super().__init__(message or reason)


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def normalize_shape_id(shape_id):
    if shape_id is None:
        return None
    if not isinstance(shape_id, str) or not ID_RE.match(shape_id):
        raise MediaError("invalid_shape_id",
                         "shape_id must be a stable identifier",
                         {"shapeId": shape_id})
    return shape_id


def decode_image_input(png):
    if isinstance(png, (bytes, bytearray)):
        data = bytes(png)
    elif isinstance(png, str):
        try:
            raw = png.encode("ascii")
            data = base64.b64decode(raw, validate=True)
        except Exception:
            raise MediaError("invalid_image_data",
                             "image base64 is invalid")
    else:
        raise MediaError("invalid_image_data",
                         "image payload must be PNG bytes or base64 string")
    if not data:
        raise MediaError("invalid_image_data", "image payload is empty")
    if len(data) > MAX_IMAGE_BYTES:
        raise MediaError("image_data_too_large",
                         "image payload exceeds %d bytes" % MAX_IMAGE_BYTES,
                         {"bytes": len(data), "maxBytes": MAX_IMAGE_BYTES})
    return data


def validate_png(data):
    """Validate PNG signature/chunks/IHDR/CRC/size and return metadata."""
    if not isinstance(data, (bytes, bytearray)) or not isinstance(data, bytes):
        data = bytes(data or b"")
    if len(data) > MAX_IMAGE_BYTES:
        raise MediaError("image_data_too_large",
                         "image payload exceeds %d bytes" % MAX_IMAGE_BYTES,
                         {"bytes": len(data), "maxBytes": MAX_IMAGE_BYTES})
    if not data.startswith(PNG_SIGNATURE):
        raise MediaError("invalid_image_png", "PNG signature is invalid")
    pos = len(PNG_SIGNATURE)
    width = height = None
    seen_ihdr = False
    seen_idat = False
    seen_iend = False
    chunk_count = 0
    while pos < len(data):
        if pos + 8 > len(data):
            raise MediaError("invalid_image_png", "truncated PNG chunk header")
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        pos += 8
        if length > len(data) - pos - 4:
            raise MediaError("invalid_image_png",
                             "PNG chunk length exceeds payload")
        cdata = data[pos:pos + length]
        pos += length
        if pos + 4 > len(data):
            raise MediaError("invalid_image_png", "truncated PNG chunk CRC")
        stored_crc = struct.unpack(">I", data[pos:pos + 4])[0]
        pos += 4
        actual_crc = zlib.crc32(ctype + cdata) & 0xffffffff
        if actual_crc != stored_crc:
            raise MediaError("invalid_image_png",
                             "PNG chunk CRC mismatch",
                             {"chunk": ctype.decode("ascii", "replace")})
        if not all(65 <= b <= 90 or 97 <= b <= 122 for b in ctype):
            raise MediaError("invalid_image_png", "PNG chunk type is invalid")
        chunk_count += 1
        if not seen_ihdr:
            if ctype != b"IHDR" or length != 13:
                raise MediaError("invalid_image_png",
                                 "PNG must start with a 13-byte IHDR")
            try:
                width, height, bit_depth, color_type, comp, filt, interlace = \
                    struct.unpack(">IIBBBBB", cdata)
            except struct.error:
                raise MediaError("invalid_image_png", "invalid IHDR payload")
            if width <= 0 or height <= 0:
                raise MediaError("invalid_image_png",
                                 "PNG IHDR dimensions must be positive")
            if (bit_depth not in (1, 2, 4, 8, 16)
                    or color_type not in (0, 2, 3, 4, 6)
                    or comp != 0 or filt != 0 or interlace not in (0, 1)):
                raise MediaError("invalid_image_png",
                                 "unsupported PNG IHDR fields")
            if width > MAX_IMAGE_DIM or height > MAX_IMAGE_DIM \
                    or width * height > MAX_IMAGE_PIXELS:
                raise MediaError("image_dimensions_too_large",
                                 "PNG dimensions exceed limits",
                                 {"width": width, "height": height,
                                  "maxDim": MAX_IMAGE_DIM,
                                  "maxPixels": MAX_IMAGE_PIXELS})
            seen_ihdr = True
        elif ctype == b"IHDR":
            raise MediaError("invalid_image_png", "duplicate IHDR chunk")
        elif ctype == b"IDAT":
            if not cdata:
                raise MediaError("invalid_image_png", "empty IDAT chunk")
            seen_idat = True
        elif ctype == b"IEND":
            if length != 0:
                raise MediaError("invalid_image_png", "IEND must be empty")
            seen_iend = True
            break
    if not seen_ihdr:
        raise MediaError("invalid_image_png", "PNG missing IHDR chunk")
    if not seen_idat:
        raise MediaError("invalid_image_png", "PNG missing IDAT chunk")
    if not seen_iend:
        raise MediaError("invalid_image_png", "PNG missing IEND chunk")
    if pos != len(data):
        raise MediaError("invalid_image_png", "PNG has trailing bytes")
    return {
        "width": int(width),
        "height": int(height),
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytesLength": len(data),
        "chunkCount": chunk_count,
    }


def normalize_image_name(name):
    if name is None:
        return "图片"
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        raise MediaError("invalid_image_metadata",
                         "image name must be a non-empty string up to 100 chars")
    return name.strip()


def normalize_alt_text(alt_text):
    if alt_text is None:
        return None
    if not isinstance(alt_text, str) or len(alt_text) > 500:
        raise MediaError("invalid_image_metadata",
                         "altText must be a string up to 500 chars")
    return alt_text


def full_crop(pixel_width, pixel_height):
    return {"left": 0, "top": 0,
            "right": int(pixel_width), "bottom": int(pixel_height)}


def normalize_crop_rect(crop, pixel_width, pixel_height):
    if not isinstance(crop, dict) or set(crop) != {
            "left", "top", "right", "bottom"}:
        raise MediaError("invalid_image_crop",
                         "crop must contain left/top/right/bottom")
    vals = {}
    for key in ("left", "top", "right", "bottom"):
        v = crop.get(key)
        if not is_int(v):
            raise MediaError("invalid_image_crop",
                             "crop %s must be an integer" % key,
                             {"field": key, "value": v})
        vals[key] = v
    if not (0 <= vals["left"] < vals["right"] <= pixel_width):
        raise MediaError("invalid_image_crop",
                         "crop left/right out of range or empty",
                         {"crop": vals, "pixelWidth": pixel_width})
    if not (0 <= vals["top"] < vals["bottom"] <= pixel_height):
        raise MediaError("invalid_image_crop",
                         "crop top/bottom out of range or empty",
                         {"crop": vals, "pixelHeight": pixel_height})
    return vals


def image_info(shape, slide_id=None):
    pw = int(shape["pixelWidth"])
    ph = int(shape["pixelHeight"])
    crop = normalize_crop_rect(shape["crop"], pw, ph)
    ew = crop["right"] - crop["left"]
    eh = crop["bottom"] - crop["top"]
    full = crop == full_crop(pw, ph)
    out = {
        "shapeId": shape["shapeId"], "kind": "image",
        "name": shape.get("name", "图片"),
        "x": shape["x"], "y": shape["y"],
        "width": shape["width"], "height": shape["height"],
        "rotation": shape.get("rotation", 0),
        "pngSha256": shape["pngSha256"], "mime": shape["mime"],
        "pngBytesLength": len(base64.b64decode(shape["pngBase64"])),
        "pixelWidth": pw, "pixelHeight": ph,
        "cropRect": copy.deepcopy(crop),
        "effectiveSourceRect": copy.deepcopy(crop),
        "effectivePixelWidth": ew, "effectivePixelHeight": eh,
        "cropped": not full, "fullImage": full,
        "effectiveAreaRatio": round((ew * eh) / float(pw * ph), 6),
        "displayWidth": shape["width"], "displayHeight": shape["height"],
    }
    if slide_id is not None:
        out["slideId"] = slide_id
    if "altText" in shape:
        out["altText"] = shape["altText"]
    return out


# ---------------- table model ----------------
def normalize_rows_cols(rows, cols):
    if not is_int(rows) or not (1 <= rows <= MAX_TABLE_ROWS):
        raise MediaError("invalid_table_dimensions",
                         "table rows must be an integer 1..%d" % MAX_TABLE_ROWS,
                         {"rows": rows, "maxRows": MAX_TABLE_ROWS})
    if not is_int(cols) or not (1 <= cols <= MAX_TABLE_COLS):
        raise MediaError("invalid_table_dimensions",
                         "table cols must be an integer 1..%d" % MAX_TABLE_COLS,
                         {"cols": cols, "maxCols": MAX_TABLE_COLS})
    return rows, cols


def normalize_table_name(name):
    if name is None:
        return "表格"
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        raise MediaError("invalid_table_metadata",
                         "table name must be a non-empty string up to 100 chars")
    return name.strip()


def normalize_cell_style(style, base=None, reason="invalid_cell_style"):
    result = copy.deepcopy(base if base is not None else DEFAULT_CELL_STYLE)
    if style is None:
        return result
    if not isinstance(style, dict):
        raise MediaError(reason, "cell style must be an object")
    for key, value in style.items():
        if key not in CELL_STYLE_KEYS:
            raise MediaError(reason, "unknown cell style key %r" % (key,))
        if key == "fontSize":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise MediaError(reason, "cell fontSize must be a number")
            value = float(value)
            if not (1.0 <= value <= 400.0):
                raise MediaError(reason, "cell fontSize must be 1..400")
        elif key in ("bold", "italic"):
            if not isinstance(value, bool):
                raise MediaError(reason, "cell %s must be boolean" % key)
        elif key == "color":
            if not isinstance(value, str) or not COLOR_RE.match(value):
                raise MediaError(reason, "cell color must be #RRGGBB")
            value = value.upper()
        elif key == "fontFamily":
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 120:
                raise MediaError(reason,
                                 "cell fontFamily must be a non-empty string up to 120 chars")
            value = value.strip()
        result[key] = value
    return result


def normalize_insert_index(index, max_index, field="index"):
    if not is_int(index):
        raise MediaError("invalid_table_index",
                         "%s must be an integer" % field,
                         {"field": field, "value": index})
    if not (0 <= index <= max_index):
        raise MediaError("table_index_out_of_range",
                         "%s out of range 0..%d" % (field, max_index),
                         {"field": field, "index": index, "max": max_index})
    return index


def normalize_delete_index(index, count, field="index"):
    if not is_int(index):
        raise MediaError("invalid_table_index",
                         "%s must be an integer" % field,
                         {"field": field, "value": index})
    if not (0 <= index < count):
        raise MediaError("table_index_out_of_range",
                         "%s out of range 0..%d" % (field, count - 1),
                         {"field": field, "index": index, "count": count})
    return index


def default_cell():
    return {"text": "", "style": copy.deepcopy(DEFAULT_CELL_STYLE),
            "alignment": "left"}


def normalize_cell_spec(spec, base=None):
    old = copy.deepcopy(base if base is not None else default_cell())
    if isinstance(spec, str):
        if len(spec) > MAX_CELL_TEXT:
            raise MediaError("invalid_cell_text",
                             "cell text exceeds %d chars" % MAX_CELL_TEXT,
                             {"length": len(spec), "max": MAX_CELL_TEXT})
        old["text"] = spec
        return old
    if not isinstance(spec, dict):
        raise MediaError("invalid_table_data",
                         "cell must be a string or object")
    allowed = {"text", "style", "alignment"}
    extra = sorted(set(spec) - allowed)
    if extra:
        raise MediaError("invalid_table_data", "unknown cell keys",
                         {"unknown": extra})
    text = spec.get("text", old.get("text", ""))
    if not isinstance(text, str):
        raise MediaError("invalid_cell_text", "cell text must be a string")
    if len(text) > MAX_CELL_TEXT:
        raise MediaError("invalid_cell_text",
                         "cell text exceeds %d chars" % MAX_CELL_TEXT,
                         {"length": len(text), "max": MAX_CELL_TEXT})
    style = spec.get("style") if "style" in spec else old.get("style")
    try:
        style = normalize_cell_style(style, old.get("style"))
    except MediaError as exc:
        raise MediaError("invalid_cell_style", str(exc))
    alignment = spec.get("alignment", old.get("alignment", "left"))
    if alignment not in PARA_ALIGN:
        raise MediaError("invalid_cell_alignment",
                         "invalid cell alignment %r" % (alignment,))
    return {"text": text, "style": style, "alignment": alignment}


def normalize_table_weights(weights, count, field="colWidths"):
    if weights is None:
        return [1] * count
    if not isinstance(weights, list) or len(weights) != count:
        raise MediaError("invalid_table_weights",
                         "%s must be a list of length %d" % (field, count),
                         {"field": field, "expected": count})
    out = []
    for v in weights:
        if not is_int(v) or not (1 <= v <= MAX_WEIGHT):
            raise MediaError("invalid_table_weights",
                             "%s values must be integers 1..%d" % (field, MAX_WEIGHT),
                             {"field": field, "value": v})
        out.append(v)
    return out


def normalize_table_data(data, rows, cols):
    if data is None:
        return [[default_cell() for _ in range(cols)] for _ in range(rows)]
    if not isinstance(data, list) or len(data) != rows:
        raise MediaError("invalid_table_data",
                         "table data must have %d rows" % rows,
                         {"expectedRows": rows})
    matrix = []
    for r, row in enumerate(data):
        if not isinstance(row, list) or len(row) != cols:
            raise MediaError("invalid_table_data",
                             "table data row %d must have %d cells" % (r, cols),
                             {"row": r, "expectedCols": cols})
        matrix.append([normalize_cell_spec(cell) for cell in row])
    return matrix


def effective_sizes(weights, total):
    total_weight = sum(weights)
    raw = [(total * w) // total_weight for w in weights]
    remainder = total - sum(raw)
    for i in range(remainder):
        raw[i % len(raw)] += 1
    return raw


def structure_digest(shape):
    payload = {
        "rows": shape["rows"], "cols": shape["cols"],
        "cells": shape["cells"],
        "colWidths": shape["colWidths"], "rowHeights": shape["rowHeights"],
    }
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def table_info(shape, slide_id=None):
    rows, cols = shape["rows"], shape["cols"]
    out = {
        "shapeId": shape["shapeId"], "kind": "table",
        "name": shape.get("name", "表格"),
        "x": shape["x"], "y": shape["y"],
        "width": shape["width"], "height": shape["height"],
        "rotation": shape.get("rotation", 0),
        "rows": rows, "cols": cols,
        "cells": copy.deepcopy(shape["cells"]),
        "colWidths": list(shape["colWidths"]),
        "rowHeights": list(shape["rowHeights"]),
        "effectiveColWidths": effective_sizes(shape["colWidths"], shape["width"]),
        "effectiveRowHeights": effective_sizes(shape["rowHeights"], shape["height"]),
        "cellCount": rows * cols,
        "structureDigest": structure_digest(shape),
    }
    if slide_id is not None:
        out["slideId"] = slide_id
    return out


# ---------------- strict snapshot validation ----------------
def _validate_cell_snapshot(cell):
    if not isinstance(cell, dict) or set(cell) != {
            "text", "style", "alignment"}:
        raise ValueError("table cell keys invalid")
    if not isinstance(cell.get("text"), str):
        raise ValueError("table cell text must be string")
    if len(cell["text"]) > MAX_CELL_TEXT:
        raise ValueError("table cell text too long")
    style = cell.get("style")
    if not isinstance(style, dict) or set(style) - set(CELL_STYLE_KEYS):
        raise ValueError("table cell style invalid")
    try:
        normalize_cell_style(style, DEFAULT_CELL_STYLE, "invalid_cell_style")
    except MediaError as exc:
        raise ValueError(str(exc))
    if cell.get("alignment") not in PARA_ALIGN:
        raise ValueError("table cell alignment invalid")


def _validate_frame_common(shape):
    for key in ("x", "y", "width", "height"):
        if not is_int(shape.get(key)):
            raise ValueError("shape %s frame invalid" % key)
    if shape["x"] < 0 or shape["y"] < 0 \
            or shape["width"] <= 0 or shape["height"] <= 0:
        raise ValueError("shape frame out of range")
    if shape.get("rotation", 0) != 0 or not is_int(shape.get("rotation", 0)):
        raise ValueError("shape rotation invalid")


def validate_image_shape_snapshot(shape):
    required = {"shapeId", "kind", "name", "x", "y", "width", "height",
                "rotation", "pngBase64", "pngSha256", "mime",
                "pixelWidth", "pixelHeight", "crop"}
    allowed = required | {"altText", "groupId"}
    if not isinstance(shape, dict):
        raise ValueError("image shape must be object")
    if not required.issubset(shape) or set(shape) - allowed:
        raise ValueError("image shape keys invalid")
    if not isinstance(shape.get("shapeId"), str) or not shape["shapeId"]:
        raise ValueError("image shapeId invalid")
    if shape.get("kind") != "image":
        raise ValueError("image kind invalid")
    if not isinstance(shape.get("name"), str) or not shape["name"].strip() \
            or len(shape["name"].strip()) > 100:
        raise ValueError("image name invalid")
    _validate_frame_common(shape)
    if "altText" in shape and (not isinstance(shape["altText"], str)
                               or len(shape["altText"]) > 500):
        raise ValueError("image altText invalid")
    if "groupId" in shape and (not isinstance(shape["groupId"], str)
                               or not shape["groupId"]):
        raise ValueError("image groupId invalid")
    png_b64 = shape.get("pngBase64")
    if not isinstance(png_b64, str):
        raise ValueError("image pngBase64 must be string")
    try:
        data = base64.b64decode(png_b64.encode("ascii"), validate=True)
    except Exception:
        raise ValueError("image pngBase64 invalid")
    try:
        meta = validate_png(data)
    except MediaError as exc:
        raise ValueError(str(exc))
    if shape.get("pngSha256") != meta["sha256"]:
        raise ValueError("image pngSha256 mismatch")
    if shape.get("mime") != "image/png":
        raise ValueError("image mime invalid")
    if not is_int(shape.get("pixelWidth")) or shape["pixelWidth"] != meta["width"]:
        raise ValueError("image pixelWidth mismatch")
    if not is_int(shape.get("pixelHeight")) or shape["pixelHeight"] != meta["height"]:
        raise ValueError("image pixelHeight mismatch")
    try:
        normalize_crop_rect(shape.get("crop"), meta["width"], meta["height"])
    except MediaError as exc:
        raise ValueError(str(exc))


def validate_table_shape_snapshot(shape):
    required = {"shapeId", "kind", "name", "x", "y", "width", "height",
                "rotation", "rows", "cols", "cells", "colWidths", "rowHeights"}
    if not isinstance(shape, dict):
        raise ValueError("table shape must be object")
    if not required.issubset(shape) or set(shape) - (required | {"groupId"}):
        raise ValueError("table shape keys invalid")
    if "groupId" in shape and (not isinstance(shape["groupId"], str)
                               or not shape["groupId"]):
        raise ValueError("table groupId invalid")
    if not isinstance(shape.get("shapeId"), str) or not shape["shapeId"]:
        raise ValueError("table shapeId invalid")
    if shape.get("kind") != "table":
        raise ValueError("table kind invalid")
    if not isinstance(shape.get("name"), str) or not shape["name"].strip() \
            or len(shape["name"].strip()) > 100:
        raise ValueError("table name invalid")
    _validate_frame_common(shape)
    rows, cols = shape.get("rows"), shape.get("cols")
    try:
        normalize_rows_cols(rows, cols)
    except MediaError as exc:
        raise ValueError(str(exc))
    if shape["width"] < cols or shape["height"] < rows:
        raise ValueError("table frame smaller than grid")
    cells = shape.get("cells")
    if not isinstance(cells, list) or len(cells) != rows:
        raise ValueError("table cells row count mismatch")
    for row in cells:
        if not isinstance(row, list) or len(row) != cols:
            raise ValueError("table cells col count mismatch")
        for cell in row:
            _validate_cell_snapshot(cell)
    for field in ("colWidths", "rowHeights"):
        weights = shape.get(field)
        count = cols if field == "colWidths" else rows
        if not isinstance(weights, list) or len(weights) != count:
            raise ValueError("%s length mismatch" % field)
        for v in weights:
            if not is_int(v) or not (1 <= v <= MAX_WEIGHT):
                raise ValueError("%s value invalid" % field)


def validate_g06_snapshot(slides):
    """Strict validation of G06 image/table shapes in a snapshot slides list.

    Legacy snapshots without image/table shapes return True unchanged.
    """
    if not isinstance(slides, list):
        raise ValueError("slides must be a list")
    has_new = False

    def collect(shapes, out):
        nonlocal has_new
        if not isinstance(shapes, list):
            raise ValueError("shapes must be a list")
        for sh in shapes:
            if not isinstance(sh, dict):
                raise ValueError("shape must be an object")
            out.append(sh)
            if sh.get("kind") in ("image", "table"):
                has_new = True
            if sh.get("kind") == "group":
                collect(sh.get("children") or [], out)

    for slide in slides:
        if not isinstance(slide, dict):
            raise ValueError("slide must be an object")
        all_shapes = []
        collect(slide.get("shapes") or [], all_shapes)
        if not has_new:
            continue
        seen = set()
        for sh in all_shapes:
            sid = sh.get("shapeId")
            if not isinstance(sid, str) or not sid:
                raise ValueError("shape missing shapeId")
            if sid in seen:
                raise ValueError("duplicate shapeId %r" % (sid,))
            seen.add(sid)
            if sh.get("kind") == "image":
                validate_image_shape_snapshot(sh)
            elif sh.get("kind") == "table":
                validate_table_shape_snapshot(sh)
    return True


G06_PROFILE = {
    "profileId": "powerpoint-image-crop-table-g06-headless",
    "label": "G06 PowerPoint 图片裁切与表格结构编辑（内部无头扩展）",
    "referenceKind": "internal-headless-profile",
    "task": "EXT-G06",
    "catalogId": "G06",
    "gapCardId": "GAP-EXT-powerpoint-G06-macos-arm64",
    "notRealDesktopAcceptance": True,
}

G06_CAPABILITIES = [
    {
        "id": "g06_image_png_insert_validation",
        "title": "图片 PNG 结构校验、插入、索引与查询",
        "status": "supported",
        "publicApi": ["SlidesSession.insert_image_shape",
                      "SlidesSession.get_image_info",
                      "SlidesSession.list_images"],
        "note": "Pure stdlib PNG validator checks signature/IHDR dimensions/chunk CRCs/IDAT/IEND/trailing bytes with byte/dimension caps; insert accepts raw bytes or strict base64, records stable shN, original PNG base64/sha256/pixelWidth/pixelHeight/default full crop/name/altText/frame; invalid data/PNG/frame/id/slide return atomic PACT errors; z-order/selection/duplicate slide/G04-G05 coexistence preserved.",
    },
    {
        "id": "g06_image_crop_restore",
        "title": "图片像素裁切、幂等设置、恢复全图与不可变原图",
        "status": "supported",
        "publicApi": ["SlidesSession.set_image_crop",
                      "SlidesSession.reset_image_crop",
                      "SlidesSession.get_image_info"],
        "note": "Crop is source-pixel integer rect {left,top,right,bottom} within 0<=left<right<=pixelWidth and 0<=top<bottom<=pixelHeight; default/reset is full image crop equal to original; crop never modifies original PNG bytes/sha256 or display frame; effective source rect/pixel area/ratio exposed; repeated same crop or reset on full returns noChange; undo/redo and snapshot/reopen restore exact crop/default; invalid crop atomic.",
    },
    {
        "id": "g06_table_create_cells_structure",
        "title": "表格形状创建、单元格编辑与稳定二维结构",
        "status": "supported",
        "publicApi": ["SlidesSession.insert_table_shape",
                      "SlidesSession.get_table_info",
                      "SlidesSession.list_tables",
                      "SlidesSession.set_table_cell"],
        "note": "Table shape records rows 1..50/cols 1..20, cells as row-major 2D rows of {text,style,alignment} (coordinates are stable row/col; no per-cell ID), colWidths/rowHeights positive integer relative weights (default all 1 = equal distribution) with proportional effectiveColWidths/RowHeights summing to shape width/height and deterministic structureDigest; Unicode/empty texts; cell style/alignment validation; invalid dims/data/frame/index/cell/weights atomic.",
    },
    {
        "id": "g06_table_row_col_insert_delete_preserve",
        "title": "表格行列插入删除与内容/结构迁移保持",
        "status": "supported",
        "publicApi": ["SlidesSession.insert_table_row",
                      "SlidesSession.delete_table_row",
                      "SlidesSession.insert_table_column",
                      "SlidesSession.delete_table_column"],
        "note": "Row/col insertion at index 0..rows/0..cols and deletion within existing range; existing cell contents/styles/alignments shift without loss or misalignment; inserted rows/cols have default cells and weight 1; deleted rows/cols remove their weights and cells; delete last row/col rejected invalid_table_dimensions; at least 1x1 always retained; structureDigest/effective sizes update deterministically; invalid index/type atomic.",
    },
    {
        "id": "g06_duplicate_snapshot_undo_errors_atomic",
        "title": "重复独立、快照重开、撤销重做、严格校验与错误原子",
        "status": "supported",
        "publicApi": ["SlidesSession.to_snapshot", "SlidesSession.from_snapshot",
                      "SlidesSession.undo", "SlidesSession.redo"],
        "note": "duplicate_slide creates independent deep copies of image/table shapes (crop edits/cells do not affect source); to_snapshot/from_snapshot preserve image bytes/crop/table cells/weights and continue editing; strict validate_g06_snapshot rejects malformed image/table fields/PNG/sha/crop/grid/cells/weights/duplicates with ValueError without mutating input; every G06 mutation participates in undo/redo; G05 show_active blocks edits; errors atomic across snapshot/version/undo/content.",
    },
    {
        "id": "g06_g04_g05_legacy_compat_degraded_export",
        "title": "旧快照/旧对象兼容、G04/G05 共存与 PPTX 导出显式拒绝",
        "status": "supported",
        "publicApi": ["SlidesSession.export_snapshot",
                      "SlidesSession.get_audience_view"],
        "note": "No-G06 snapshots keep exact legacy 15 keys and old G04 design/G05 behavior; G06 adds shape records only (no new snapshot key); G04 themes/layouts/overrides/page size remain intact around image/table shapes; G05 audience/presenter views expose table cells and image metadata without notes; unchanged adapters/slide_formats cannot represent native image crop/table OOXML, so export_snapshot explicitly rejects decks containing image/table shapes with ValueError (no silent data loss) while non-G06 decks export unchanged.",
    },
    {
        "id": "g06_grid_weights_no_pixel_resampling",
        "title": "相对权重均分与逻辑裁切，无真实像素重采样/渲染",
        "status": "limited_degradation",
        "publicApi": ["SlidesSession.set_image_crop",
                      "SlidesSession.insert_table_shape"],
        "note": "Crop is logical source-pixel metadata only; original PNG bytes are preserved and never resampled/rendered; table colWidths/rowHeights are relative weights normalized proportionally to shape geometry (no true per-cell pixel layout engine, auto-fit, borders/merges or rich text rendering).",
    },
    {
        "id": "g06_no_merged_cells_formulas_autofit",
        "title": "无合并单元格、公式、富文本与自动行高列宽",
        "status": "limited_degradation",
        "publicApi": ["SlidesSession.set_table_cell"],
        "note": "Tables are simple 2D text cells with basic fontSize/bold/italic/color/fontFamily style and horizontal alignment; merged/split cells, formulas, rich text runs, bullets, cell borders/margins/fills, automatic row height/column width fitting and native PPTX table structures are not implemented.",
    },
    {
        "id": "g06_real_powerpoint_wps_crop_native_table_ooxml",
        "title": "真实 PowerPoint/WPS 图片裁剪 UI、原生表格编辑与原生 OOXML 写盘",
        "status": "unsupported",
        "publicApi": [],
        "note": "No real Microsoft PowerPoint/WPS/LibreOffice image crop UI, native table editing UI, srcRect/a:tbl/native PPTX crop/table parts export-import, canvas pixel rendering, print layout or GUI interaction in this headless card; adapters/slide_formats remains unchanged and export_snapshot explicitly rejects G06 shapes.",
    },
    {
        "id": "g06_real_powerpoint_wps_reopen_crop_table_parity",
        "title": "真实 PowerPoint/WPS 重开图片裁切/表格结构对拍",
        "status": "unverified_external",
        "publicApi": [],
        "note": "Real PowerPoint/WPS reopen parity for cropped images, table rows/cols/cells/styles and undo/snapshot behavior was not verified; no external desktop software was downloaded, installed or launched.",
    },
    {
        "id": "g06_real_gui_visual_print_acceptance",
        "title": "真实 GUI/图片文字渲染/表格版式/目视与打印验收",
        "status": "unverified_external",
        "publicApi": [],
        "note": "No GUI interaction, image decoding/rendering preview, table grid typography/layout visual inspection or print acceptance was performed.",
    },
]

G06_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "profileId": "powerpoint-image-crop-table-g06-headless",
    "policy": "headless boundary: no Microsoft PowerPoint/WPS/LibreOffice/GUI launch; no download/install; no real user presentation/image/table data read or write",
    "softwareStatement": "Microsoft PowerPoint, WPS Presentation and LibreOffice Impress desktop software were not downloaded, installed or launched by this card; real image crop rendering, native table editing, reopen parity and GUI/print visual acceptance were not compared",
    "nativeFormats": [".pptx", ".ppt", ".dps", ".odp", ".png"],
    "features": {
        "realPowerPointImageCropUIParity": False,
        "realWpsImageCropUIParity": False,
        "realPowerPointTableEditingParity": False,
        "realWpsTableEditingParity": False,
        "nativePptxSrcRectTablePartsRoundtrip": False,
        "imageDecodeAndPixelRendering": False,
        "realCropTableReopenParity": False,
        "visualAndPrintAcceptance": False,
    },
    "requiredForVerification": "Owner-approved isolated machine with genuine PowerPoint/WPS desktop and synthetic fixtures; never download/install/launch from this card.",
    "noLaunchStatement": "This card did not launch, install, download or connect to PowerPoint, WPS, LibreOffice, any GUI toolkit, image editor, printer driver or any real user presentation/image/table data/config.",
}


def g06_profile_info():
    return copy.deepcopy(G06_PROFILE)


def g06_capability_report():
    counts = {"supported": 0, "limited_degradation": 0,
              "unsupported": 0, "unverified_external": 0}
    for item in G06_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": g06_profile_info(),
        "capabilities": copy.deepcopy(G06_CAPABILITIES),
        "summary": counts,
        "total": len(G06_CAPABILITIES),
        "unsupportedCodes": {
            "g06_real_powerpoint_wps_crop_native_table_ooxml": "unsupported",
            "g06_real_powerpoint_wps_reopen_crop_table_parity": "unverified_external",
            "g06_real_gui_visual_print_acceptance": "unverified_external",
        },
        "disclaimer": "G06 supports only internal headless PNG structural validation, source-pixel crop metadata/restore, simple 2D tables with row/col insert-delete and cell text/style/alignment, duplicate/snapshot/undo/error atomicity and G04/G05/legacy coexistence; real PowerPoint/WPS image-crop/table UI, native OOXML write-back, pixel rendering, GUI and print acceptance remain unsupported or unverified, and export_snapshot explicitly rejects G06 shapes.",
    }


def g06_unverified_external_report():
    return copy.deepcopy(G06_UNVERIFIED_EXTERNAL)
