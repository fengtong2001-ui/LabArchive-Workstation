"""EXT-A05 headless cell styles, number formats, freeze panes and print plan.

Pure internal headless extension (Python standard library + sibling address/envelope
only; no filesystem, GUI, printing device, network or external spreadsheet software).
All state is deterministic plain JSON and is stored in Workbook snapshots only when
used, preserving legacy snapshot shapes when no A05 state exists.
"""
from __future__ import annotations

import copy
import math

from .address import (AddressError, bounds_to_a1, format_ref, index_to_col,
                      parse_ref)
from .envelope import canonical_json, sha256_hex

STYLES_SCHEMA = "grid.styles.v1"
PRINT_VIEW_SCHEMA = "grid.print-view.v1"
PRINT_PLAN_SCHEMA = "grid.print-plan.v1"
STYLE_SNAPSHOT_SCHEMA = "grid.style-snapshot.v1"
BORDER_EDGES = ("top", "bottom", "left", "right")
BORDER_STYLES = ("none", "thin", "medium", "thick", "dashed", "dotted", "double")
DEFAULT_BORDER_COLOR = "#000000"
NUMBER_FORMATS = (
    "General", "0", "0.0", "0.00", "#,##0", "#,##0.0", "#,##0.00",
    "0%", "0.0%", "0.00%", "0.00E+00",
)
DEFAULT_PAGE_SETUP = {"rowsPerPage": 20, "colsPerPage": 8, "orientation": "portrait"}
ORIENTATIONS = ("portrait", "landscape")
MAX_RANGE_CELLS = 20000
MAX_FREEZE_ROWS = 10000
MAX_FREEZE_COLS = 500
MAX_ROWS_PER_PAGE = 1000
MAX_COLS_PER_PAGE = 200
MAX_PRINT_PAGES = 1000
MAX_COL_INDEX = 16384
MAX_ROW_INDEX = 1048576


class StyleError(ValueError):
    def __init__(self, reason, message, details=None, code="validation_failed"):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.details = copy.deepcopy(details) if details is not None else {}
        self.code = code


def _error(reason, message, details=None):
    raise StyleError(reason, message, details)


# ---------------- range / address / border helpers ----------------
def normalize_cell_address(cell):
    if not isinstance(cell, str) or not cell.strip():
        _error("invalid_cell", "cell must be a non-empty reference string",
               {"cell": cell})
    text = cell.strip()
    try:
        info = parse_ref(text)
    except AddressError as exc:
        _error("invalid_cell", str(exc), {"cell": cell})
    canonical = format_ref(info["col"], info["row"])
    return canonical, {"row": info["row"], "col": info["col"]}


def normalize_range(range_ref, max_cells=MAX_RANGE_CELLS):
    """Parse a single cell/rectangle, rejecting malformed, reversed or oversized."""
    if not isinstance(range_ref, str) or not range_ref.strip():
        _error("invalid_range", "range must be a non-empty A1 reference",
               {"range": range_ref})
    text = range_ref.strip()
    parts = text.split(":")
    if len(parts) > 2:
        _error("invalid_range", "range must be A1 or A1:B2", {"range": range_ref})
    refs = []
    for part in parts:
        if not part or not part.strip():
            _error("invalid_range", "range endpoint is empty", {"range": range_ref})
        try:
            info = parse_ref(part.strip())
        except AddressError as exc:
            if "out of bounds" in str(exc):
                _error("range_out_of_bounds", str(exc), {"range": range_ref})
            _error("invalid_range", str(exc), {"range": range_ref})
        refs.append(info)
    a = refs[0]
    b = refs[1] if len(refs) == 2 else refs[0]
    if len(refs) == 2 and (a["row"] > b["row"] or a["col"] > b["col"]):
        _error("reversed_range",
               "range start must be above/left of range end",
               {"range": range_ref, "start": parts[0], "end": parts[1]})
    r0, c0, r1, c1 = a["row"], a["col"], b["row"], b["col"]
    if r0 < 1 or c0 < 1 or r1 > MAX_ROW_INDEX or c1 > MAX_COL_INDEX:
        _error("range_out_of_bounds", "range exceeds worksheet bounds",
               {"range": range_ref})
    cell_count = (r1 - r0 + 1) * (c1 - c0 + 1)
    if max_cells is not None and cell_count > max_cells:
        _error("range_too_large", "range contains too many cells",
               {"range": range_ref, "cellCount": cell_count, "maxCells": max_cells})
    canonical = bounds_to_a1(r0, c0, r1, c1)
    return {
        "range": canonical,
        "bounds": (r0, c0, r1, c1),
        "rowCount": r1 - r0 + 1,
        "colCount": c1 - c0 + 1,
        "cellCount": cell_count,
        "startRow": r0, "startColumn": c0,
        "endRow": r1, "endColumn": c1,
        "startCell": format_ref(c0, r0),
        "endCell": format_ref(c1, r1),
    }


def normalize_border_style(style):
    if not isinstance(style, str) or style not in BORDER_STYLES:
        _error("invalid_border_style", "unsupported border style",
               {"style": style, "supported": list(BORDER_STYLES)})
    return style


def normalize_border_color(color):
    if color is None:
        return None
    if (not isinstance(color, str) or len(color) != 7 or color[0] != "#"
            or any(ch not in "0123456789abcdefABCDEF" for ch in color[1:])):
        _error("invalid_border_color", "border color must be #RRGGBB hex",
               {"color": color})
    return color.upper()


def normalize_border_edges(edges=None):
    if edges is None or edges == "all":
        return {"mode": "all", "edges": list(BORDER_EDGES), "value": "all"}
    if edges == "outline":
        return {"mode": "outline", "edges": list(BORDER_EDGES), "value": "outline"}
    if isinstance(edges, str):
        if edges not in BORDER_EDGES:
            _error("invalid_border_edges", "unknown border edge",
                   {"edges": edges, "supported": list(BORDER_EDGES) + ["all", "outline"]})
        return {"mode": "sides", "edges": [edges], "value": edges}
    if not isinstance(edges, (list, tuple)) or not edges:
        _error("invalid_border_edges", "edges must be all, outline, a side or a list",
               {"edges": edges})
    seen = set()
    for edge in edges:
        if not isinstance(edge, str) or edge not in BORDER_EDGES:
            _error("invalid_border_edges", "unknown border edge",
                   {"edge": edge, "supported": list(BORDER_EDGES)})
        if edge in seen:
            _error("duplicate_border_edge", "duplicate border edge",
                   {"edge": edge})
        seen.add(edge)
    ordered = [e for e in BORDER_EDGES if e in seen]
    return {"mode": "sides", "edges": ordered, "value": list(ordered)}


def edges_for_cell(area, edge_norm, row, col):
    if edge_norm["mode"] == "all":
        return list(BORDER_EDGES)
    if edge_norm["mode"] == "sides":
        return list(edge_norm["edges"])
    r0, c0, r1, c1 = area["bounds"]
    out = []
    if row == r0:
        out.append("top")
    if row == r1:
        out.append("bottom")
    if col == c0:
        out.append("left")
    if col == c1:
        out.append("right")
    return out


def effective_border(explicit):
    explicit = explicit if isinstance(explicit, dict) else {}
    out = {}
    for edge in BORDER_EDGES:
        spec = explicit.get(edge)
        if isinstance(spec, dict) and spec.get("style") not in (None, "none"):
            out[edge] = {"style": spec.get("style"),
                         "color": spec.get("color") or DEFAULT_BORDER_COLOR}
        else:
            out[edge] = {"style": "none", "color": None}
    return out


def apply_border_state(borders, sheet, area, style, color, edge_norm):
    """Mutate a borders mapping in place; return (changed, applied_cells)."""
    r0, c0, r1, c1 = area["bounds"]
    sheet_borders = borders.get(sheet)
    if sheet_borders is None:
        sheet_borders = {}
    changed = False
    for row in range(r0, r1 + 1):
        for col in range(c0, c1 + 1):
            addr = format_ref(col, row)
            applicable = edges_for_cell(area, edge_norm, row, col)
            current = copy.deepcopy(sheet_borders.get(addr, {}))
            for edge in applicable:
                if style == "none":
                    if edge in current:
                        del current[edge]
                        changed = True
                else:
                    wanted = {"style": style, "color": color}
                    if current.get(edge) != wanted:
                        current[edge] = wanted
                        changed = True
            if current:
                sheet_borders[addr] = current
            else:
                sheet_borders.pop(addr, None)
    if sheet_borders:
        borders[sheet] = sheet_borders
    else:
        borders.pop(sheet, None)
    return changed


# ---------------- number formats / deterministic display ----------------
def normalize_number_format(format_code):
    if not isinstance(format_code, str) or format_code not in NUMBER_FORMATS:
        _error("invalid_number_format", "unsupported number format code",
               {"formatCode": format_code, "supported": list(NUMBER_FORMATS)})
    return format_code


def _abs_ratio(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return abs(value), 1
    number = float(value)
    if number == 0.0:
        return 0, 1
    return abs(number).as_integer_ratio()


def _round_half_away_ratio(num, den, multiplier, decimals):
    scale = 10 ** decimals
    q, r = divmod(num * multiplier * scale, den)
    if r * 2 >= den:
        q += 1
    return q


def _format_fixed(value, decimals, grouping, multiplier, suffix):
    num, den = _abs_ratio(value)
    q = _round_half_away_ratio(num, den, multiplier, decimals)
    sign = "-" if (value < 0 and q != 0) else ""
    if decimals == 0:
        whole = q
        whole_text = format(whole, ",") if grouping else str(whole)
        return sign + whole_text + suffix
    scale = 10 ** decimals
    whole, frac = divmod(q, scale)
    whole_text = format(whole, ",") if grouping else str(whole)
    frac_text = str(frac).rjust(decimals, "0")
    return sign + whole_text + "." + frac_text + suffix


def _format_scientific(value):
    if value == 0:
        return "0.00E+00"
    num, den = _abs_ratio(value)
    if isinstance(value, int):
        exp = max(0, len(str(abs(value))) - 1)
    else:
        ax = abs(float(value))
        if ax == 0.0:
            return "0.00E+00"
        exp = int(math.floor(math.log10(ax)))

    def ge_pow10(e):
        if e >= 0:
            return num >= den * (10 ** e)
        return num * (10 ** (-e)) >= den

    # Exact integer comparisons keep normalization deterministic across magnitudes.
    guard = 0
    while not ge_pow10(exp) and guard < 2000:
        exp -= 1
        guard += 1
    guard = 0
    while ge_pow10(exp + 1) and guard < 2000:
        exp += 1
        guard += 1
    shift = 2 - exp
    if shift >= 0:
        scaled_num = num * (10 ** shift)
        scaled_den = den
    else:
        scaled_num = num
        scaled_den = den * (10 ** (-shift))
    q, r = divmod(scaled_num, scaled_den)
    if r * 2 >= scaled_den:
        q += 1
    if q >= 1000:
        q //= 10
        exp += 1
    whole = q // 100
    frac = q % 100
    sign = "-" if value < 0 else ""
    return "%s%d.%02dE%+03d" % (sign, whole, frac, exp)


def _format_number(value, code):
    if code == "General":
        if isinstance(value, int) and not isinstance(value, bool):
            return str(value)
        number = float(value)
        if number == 0.0:
            return "0"
        return format(number, ".15g")
    if code == "0.00E+00":
        return _format_scientific(value)
    percent = code.endswith("%")
    base = code[:-1] if percent else code
    multiplier = 100 if percent else 1
    suffix = "%" if percent else ""
    grouping = base.startswith("#,##0")
    decimals = len(base.split(".")[1]) if "." in base else 0
    return _format_fixed(value, decimals, grouping, multiplier, suffix)


def effective_record(rec):
    if rec is None:
        return None, "null"
    if rec.get("valueType") == "formulaText":
        return rec.get("cachedValue"), (rec.get("cachedType") or "null")
    if rec.get("valueType") == "null":
        return None, "null"
    return rec.get("value"), rec.get("valueType", "text")


def format_value(value, value_type, format_code="General"):
    code = normalize_number_format(format_code)
    if value_type == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return str(value) if value is not None else ""
        if isinstance(value, float) and not math.isfinite(value):
            return "#NUM!"
        try:
            return _format_number(value, code)
        except (OverflowError, ValueError):
            return "#NUM!"
    if value_type == "boolean":
        if value is True:
            return "TRUE"
        if value is False:
            return "FALSE"
        return str(value)
    if value_type == "error":
        return "" if value is None else str(value)
    if value_type in ("text", "date"):
        return "" if value is None else str(value)
    if value is None:
        return ""
    return str(value)


def format_record(rec, format_code="General"):
    value, value_type = effective_record(rec)
    return format_value(value, value_type, format_code)


def border_snapshot_cell(explicit):
    return effective_border(explicit)


# ---------------- freeze / page setup / breaks / plan ----------------
def normalize_freeze_counts(row_count, col_count):
    if (not isinstance(row_count, int) or isinstance(row_count, bool)
            or row_count < 0):
        _error("invalid_freeze_row_count",
               "freeze row count must be a non-negative integer",
               {"rowCount": row_count})
    if row_count > MAX_FREEZE_ROWS:
        _error("freeze_rows_out_of_range", "freeze row count exceeds limit",
               {"rowCount": row_count, "maxRows": MAX_FREEZE_ROWS})
    if (not isinstance(col_count, int) or isinstance(col_count, bool)
            or col_count < 0):
        _error("invalid_freeze_col_count",
               "freeze column count must be a non-negative integer",
               {"colCount": col_count})
    if col_count > MAX_FREEZE_COLS:
        _error("freeze_cols_out_of_range", "freeze column count exceeds limit",
               {"colCount": col_count, "maxCols": MAX_FREEZE_COLS})
    return row_count, col_count


def freeze_payload(row_count, col_count):
    row_count, col_count = normalize_freeze_counts(row_count, col_count)
    frozen_rows = list(range(1, row_count + 1))
    frozen_cols = [index_to_col(i) for i in range(1, col_count + 1)]
    start_cell = format_ref(col_count + 1, row_count + 1)
    return {
        "freezeRowCount": row_count,
        "freezeColCount": col_count,
        "frozenRows": frozen_rows,
        "frozenCols": frozen_cols,
        "frozen": bool(row_count or col_count),
        "scrollableStartCell": start_cell,
        "scrollableStartRow": row_count + 1,
        "scrollableStartColumn": col_count + 1,
    }


def normalize_page_setup(raw=None, partial=False):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        _error("invalid_page_setup", "page setup must be an object",
               {"pageSetup": raw})
    unknown = set(raw) - set(DEFAULT_PAGE_SETUP)
    if unknown:
        _error("invalid_page_setup", "unknown page setup field",
               {"fields": sorted(unknown)})
    if not partial:
        missing = set(DEFAULT_PAGE_SETUP) - set(raw)
        if missing:
            _error("invalid_page_setup", "page setup missing fields",
                   {"missing": sorted(missing)})
    setup = copy.deepcopy(DEFAULT_PAGE_SETUP)
    for key in ("rowsPerPage", "colsPerPage", "orientation"):
        if key in raw:
            setup[key] = raw[key]
    rows = setup["rowsPerPage"]
    if (not isinstance(rows, int) or isinstance(rows, bool)
            or rows < 1 or rows > MAX_ROWS_PER_PAGE):
        _error("invalid_rows_per_page",
               "rowsPerPage must be an integer between 1 and %d" % MAX_ROWS_PER_PAGE,
               {"rowsPerPage": rows, "maxRowsPerPage": MAX_ROWS_PER_PAGE})
    cols = setup["colsPerPage"]
    if (not isinstance(cols, int) or isinstance(cols, bool)
            or cols < 1 or cols > MAX_COLS_PER_PAGE):
        _error("invalid_cols_per_page",
               "colsPerPage must be an integer between 1 and %d" % MAX_COLS_PER_PAGE,
               {"colsPerPage": cols, "maxColsPerPage": MAX_COLS_PER_PAGE})
    orientation = setup["orientation"]
    if not isinstance(orientation, str) or orientation not in ORIENTATIONS:
        _error("invalid_orientation", "orientation must be portrait or landscape",
               {"orientation": orientation, "supported": list(ORIENTATIONS)})
    return setup


def normalize_breaks(row_breaks=None, col_breaks=None):
    def one(values, axis, max_pos):
        if values is None:
            return []
        if not isinstance(values, (list, tuple)):
            _error("invalid_page_breaks", "page breaks must be a list",
                   {"axis": axis, "breaks": values})
        out = []
        for value in values:
            if (not isinstance(value, int) or isinstance(value, bool)
                    or value < 1 or value > max_pos):
                _error("invalid_page_break", "page break position out of range",
                       {"axis": axis, "value": value, "max": max_pos})
            out.append(value)
        if len(out) != len(set(out)):
            _error("duplicate_page_break", "duplicate page break position",
                   {"axis": axis, "breaks": list(values)})
        return sorted(out)

    return (one(row_breaks, "row", MAX_ROW_INDEX),
            one(col_breaks, "col", MAX_COL_INDEX))


def validate_breaks_in_area(area, row_breaks, col_breaks):
    r0, c0, r1, c1 = area["bounds"]
    for value in row_breaks:
        if not (r0 < value <= r1):
            _error("page_break_out_of_range",
                   "row page break must be strictly inside the print area",
                   {"axis": "row", "value": value,
                    "printArea": area["range"], "startRow": r0, "endRow": r1})
    for value in col_breaks:
        if not (c0 < value <= c1):
            _error("page_break_out_of_range",
                   "column page break must be strictly inside the print area",
                   {"axis": "col", "value": value,
                    "printArea": area["range"], "startColumn": c0, "endColumn": c1})


def _split_page_bands(start, end, breaks, size):
    cuts = [start] + [b for b in breaks if start < b <= end] + [end + 1]
    bands = []
    for idx in range(len(cuts) - 1):
        seg_start = cuts[idx]
        seg_end = cuts[idx + 1] - 1
        cursor = seg_start
        while cursor <= seg_end:
            band_end = min(seg_end, cursor + size - 1)
            bands.append((cursor, band_end))
            if len(bands) > MAX_PRINT_PAGES:
                _error("print_page_limit_exceeded", "print page count exceeds limit",
                       {"limit": MAX_PRINT_PAGES})
            cursor = band_end + 1
    return bands


def compute_print_plan(sheet, cells, explicit_area=None, page_setup=None,
                       row_breaks=None, col_breaks=None, styles=None):
    """Deterministic read-only print plan for a sheet's cells and print view state."""
    setup = (normalize_page_setup(page_setup or {}, partial=False)
             if page_setup else copy.deepcopy(DEFAULT_PAGE_SETUP))
    rb, cb = normalize_breaks(row_breaks, col_breaks)
    area = None
    source = "empty"
    explicit_range = None
    if explicit_area is not None:
        area = normalize_range(explicit_area)
        explicit_range = area["range"]
        source = "explicit"
    else:
        max_row = 0
        max_col = 0
        for addr in cells or {}:
            try:
                info = parse_ref(addr)
            except AddressError:
                continue
            max_row = max(max_row, info["row"])
            max_col = max(max_col, info["col"])
        if max_row > 0 and max_col > 0:
            area = normalize_range(bounds_to_a1(1, 1, max_row, max_col),
                                   max_cells=None)
            source = "auto_used_range"
    def _source_digest(area_obj, source_name):
        payload = {
            "schema": PRINT_PLAN_SCHEMA,
            "sheet": sheet,
            "printArea": (area_obj["range"] if source_name == "explicit" else None),
            "effectivePrintArea": (area_obj["range"] if area_obj else None),
            "printAreaSource": source_name,
            "pageSetup": copy.deepcopy(setup),
            "pageBreaks": {"rowBreaks": list(rb), "colBreaks": list(cb)},
            "cells": {addr: copy.deepcopy(cells[addr])
                      for addr in sorted(cells or {})},
            "styles": copy.deepcopy(styles or {}),
        }
        return "sha256:" + sha256_hex(canonical_json(payload))

    if area is None:
        if rb or cb:
            _error("page_break_out_of_range",
                   "page breaks require a non-empty print area",
                   {"rowBreaks": rb, "colBreaks": cb})
        source_digest = _source_digest(None, "empty")
        plan = {
            "schema": PRINT_PLAN_SCHEMA,
            "sheet": sheet,
            "printArea": None,
            "printAreaSource": "empty",
            "effectivePrintArea": None,
            "pageSetup": copy.deepcopy(setup),
            "pageBreaks": {"rowBreaks": [], "colBreaks": []},
            "rowBands": [],
            "colBands": [],
            "pageCount": 0,
            "pages": [],
            "empty": True,
            "sourceDigest": source_digest,
        }
        plan["planDigest"] = "sha256:" + sha256_hex(canonical_json(plan))
        return plan
    validate_breaks_in_area(area, rb, cb)
    r0, c0, r1, c1 = area["bounds"]
    row_bands = _split_page_bands(r0, r1, rb, setup["rowsPerPage"])
    col_bands = _split_page_bands(c0, c1, cb, setup["colsPerPage"])
    if len(row_bands) > MAX_PRINT_PAGES or len(col_bands) > MAX_PRINT_PAGES:
        _error("print_page_limit_exceeded", "print page count exceeds limit",
               {"limit": MAX_PRINT_PAGES})
    if len(row_bands) * len(col_bands) > MAX_PRINT_PAGES:
        _error("print_page_limit_exceeded", "print page count exceeds limit",
               {"limit": MAX_PRINT_PAGES, "rowBands": len(row_bands),
                "colBands": len(col_bands)})
    cell_positions = []
    for addr in sorted(cells or {}):
        try:
            info = parse_ref(addr)
        except AddressError:
            continue
        cell_positions.append((info["row"], info["col"]))
    pages = []
    page_index = 0
    for rbi, (rs, re) in enumerate(row_bands, 1):
        for cbi, (cs, ce) in enumerate(col_bands, 1):
            page_index += 1
            used_rows = []
            used_cols = []
            used_count = 0
            for row, col in cell_positions:
                if rs <= row <= re and cs <= col <= ce:
                    used_count += 1
                    used_rows.append(row)
                    used_cols.append(col)
            used_range = None
            if used_count:
                used_range = bounds_to_a1(min(used_rows), min(used_cols),
                                         max(used_rows), max(used_cols))
            pages.append({
                "pageIndex": page_index,
                "rowBandIndex": rbi,
                "colBandIndex": cbi,
                "range": bounds_to_a1(rs, cs, re, ce),
                "startRow": rs, "endRow": re,
                "startColumn": cs, "endColumn": ce,
                "startCell": format_ref(cs, rs),
                "endCell": format_ref(ce, re),
                "rowCount": re - rs + 1,
                "colCount": ce - cs + 1,
                "orientation": setup["orientation"],
                "usedRange": used_range,
                "usedCellCount": used_count,
            })
    plan = {
        "schema": PRINT_PLAN_SCHEMA,
        "sheet": sheet,
        "printArea": explicit_range,
        "printAreaSource": source,
        "effectivePrintArea": area["range"],
        "pageSetup": copy.deepcopy(setup),
        "pageBreaks": {"rowBreaks": rb, "colBreaks": cb},
        "rowBands": [{"startRow": s, "endRow": e} for s, e in row_bands],
        "colBands": [{"startColumn": s, "endColumn": e} for s, e in col_bands],
        "pageCount": len(pages),
        "pages": pages,
        "empty": False,
        "sourceDigest": _source_digest(area, source),
    }
    plan["planDigest"] = "sha256:" + sha256_hex(canonical_json(plan))
    return plan


# ---------------- workbook snapshot validation / serialization ----------------
def _snapshot_require(condition, message):
    if not condition:
        raise ValueError(message)


def _canonical_snapshot_cell(addr, context):
    _snapshot_require(isinstance(addr, str) and bool(addr), context + " address must be text")
    try:
        info = parse_ref(addr)
    except AddressError:
        raise ValueError(context + " has invalid cell address %r" % (addr,))
    canonical = format_ref(info["col"], info["row"])
    _snapshot_require(canonical == addr, context + " cell address must be canonical")
    return canonical


def validate_styles_state(data, valid_sheets):
    _snapshot_require(isinstance(data, dict), "styles snapshot must be an object")
    schema = data.get("schema")
    _snapshot_require(schema in (None, STYLES_SCHEMA), "invalid styles snapshot schema")
    allowed = {"schema", "borders", "numberFormats"}
    _snapshot_require(not (set(data) - allowed), "styles snapshot has unknown fields")
    borders_in = data.get("borders", {})
    formats_in = data.get("numberFormats", {})
    _snapshot_require(isinstance(borders_in, dict), "styles.borders must be an object")
    _snapshot_require(isinstance(formats_in, dict), "styles.numberFormats must be an object")
    borders = {}
    for sheet, cells in borders_in.items():
        _snapshot_require(sheet in valid_sheets, "styles references unknown sheet")
        _snapshot_require(isinstance(cells, dict), "styles borders cells must be an object")
        out_cells = {}
        for addr, edges in cells.items():
            canonical = _canonical_snapshot_cell(addr, "styles.borders")
            _snapshot_require(canonical not in out_cells, "duplicate border cell")
            _snapshot_require(isinstance(edges, dict) and edges,
                              "cell border entry must be a non-empty object")
            out_edges = {}
            for edge, spec in edges.items():
                _snapshot_require(edge in BORDER_EDGES, "invalid border edge in snapshot")
                _snapshot_require(isinstance(spec, dict) and set(spec) == {"style", "color"},
                                  "border edge spec must contain style and color")
                _snapshot_require(spec.get("style") in BORDER_STYLES
                                  and spec.get("style") != "none",
                                  "invalid stored border style")
                try:
                    color = normalize_border_color(spec.get("color"))
                except StyleError as exc:
                    raise ValueError("invalid stored border color: %s" % exc.message)
                _snapshot_require(color is not None, "stored border color required")
                out_edges[edge] = {"style": spec["style"], "color": color}
            out_cells[canonical] = out_edges
        if out_cells:
            borders[sheet] = out_cells
    formats = {}
    for sheet, cells in formats_in.items():
        _snapshot_require(sheet in valid_sheets, "styles references unknown sheet")
        _snapshot_require(isinstance(cells, dict), "styles numberFormats must be object")
        out_cells = {}
        for addr, code in cells.items():
            canonical = _canonical_snapshot_cell(addr, "styles.numberFormats")
            _snapshot_require(canonical not in out_cells, "duplicate numberFormat cell")
            _snapshot_require(isinstance(code, str) and code in NUMBER_FORMATS
                              and code != "General", "invalid stored number format")
            out_cells[canonical] = code
        if out_cells:
            formats[sheet] = out_cells
    return {"schema": STYLES_SCHEMA, "borders": borders, "numberFormats": formats}


def validate_print_view_state(data, valid_sheets):
    _snapshot_require(isinstance(data, dict), "printView snapshot must be an object")
    schema = data.get("schema")
    _snapshot_require(schema in (None, PRINT_VIEW_SCHEMA),
                      "invalid printView snapshot schema")
    allowed = {"schema", "freezePanes", "pageSetup", "printArea", "pageBreaks"}
    _snapshot_require(not (set(data) - allowed), "printView has unknown fields")
    freeze_in = data.get("freezePanes", {})
    setup_in = data.get("pageSetup", {})
    area_in = data.get("printArea", {})
    breaks_in = data.get("pageBreaks", {})
    for name, val in (("freezePanes", freeze_in), ("pageSetup", setup_in),
                      ("printArea", area_in), ("pageBreaks", breaks_in)):
        _snapshot_require(isinstance(val, dict), "printView.%s must be an object" % name)
    freeze = {}
    for sheet, info in freeze_in.items():
        _snapshot_require(sheet in valid_sheets, "freezePanes unknown sheet")
        _snapshot_require(isinstance(info, dict) and set(info) == {"rowCount", "colCount"},
                          "freezePanes entry requires rowCount and colCount")
        try:
            r, c = normalize_freeze_counts(info.get("rowCount"), info.get("colCount"))
        except StyleError as exc:
            raise ValueError("invalid freezePanes snapshot: %s" % exc.message)
        if r or c:
            freeze[sheet] = {"rowCount": r, "colCount": c}
    setup = {}
    for sheet, raw in setup_in.items():
        _snapshot_require(sheet in valid_sheets, "pageSetup unknown sheet")
        try:
            norm = normalize_page_setup(raw, partial=False)
        except StyleError as exc:
            raise ValueError("invalid pageSetup snapshot: %s" % exc.message)
        if norm != DEFAULT_PAGE_SETUP:
            setup[sheet] = norm
    areas = {}
    for sheet, raw in area_in.items():
        _snapshot_require(sheet in valid_sheets, "printArea unknown sheet")
        try:
            areas[sheet] = normalize_range(raw)["range"]
        except StyleError as exc:
            raise ValueError("invalid printArea snapshot: %s" % exc.message)
    breaks = {}
    for sheet, raw in breaks_in.items():
        _snapshot_require(sheet in valid_sheets, "pageBreaks unknown sheet")
        _snapshot_require(isinstance(raw, dict)
                          and set(raw) == {"rowBreaks", "colBreaks"},
                          "pageBreaks entry requires rowBreaks and colBreaks")
        try:
            rb, cb = normalize_breaks(raw.get("rowBreaks"), raw.get("colBreaks"))
        except StyleError as exc:
            raise ValueError("invalid pageBreaks snapshot: %s" % exc.message)
        if rb or cb:
            breaks[sheet] = {"rowBreaks": rb, "colBreaks": cb}
    return {"schema": PRINT_VIEW_SCHEMA, "freezePanes": freeze,
            "pageSetup": setup, "printArea": areas, "pageBreaks": breaks}


def _cell_sort_key(addr):
    info = parse_ref(addr)
    return (info["row"], info["col"], addr)


def _ordered_edges(edges):
    return {edge: copy.deepcopy(edges[edge]) for edge in BORDER_EDGES if edge in edges}


def styles_to_snapshot(borders, number_formats, sheet_order):
    b_out = {}
    f_out = {}
    for sheet in sheet_order:
        cells = borders.get(sheet) or {}
        if cells:
            b_out[sheet] = {addr: _ordered_edges(cells[addr])
                            for addr in sorted(cells, key=_cell_sort_key)}
        fmts = number_formats.get(sheet) or {}
        if fmts:
            f_out[sheet] = {addr: fmts[addr]
                            for addr in sorted(fmts, key=_cell_sort_key)}
    if not b_out and not f_out:
        return None
    return {"schema": STYLES_SCHEMA, "borders": b_out, "numberFormats": f_out}


def print_view_to_snapshot(freeze_panes, page_setup, print_areas, page_breaks,
                           sheet_order):
    freeze = {}
    setup = {}
    areas = {}
    breaks = {}
    for sheet in sheet_order:
        fp = freeze_panes.get(sheet)
        if fp and (fp.get("rowCount") or fp.get("colCount")):
            freeze[sheet] = {"rowCount": fp["rowCount"], "colCount": fp["colCount"]}
        ps = page_setup.get(sheet)
        if ps and ps != DEFAULT_PAGE_SETUP:
            setup[sheet] = copy.deepcopy(ps)
        area = print_areas.get(sheet)
        if area:
            areas[sheet] = area
        br = page_breaks.get(sheet)
        if br and (br.get("rowBreaks") or br.get("colBreaks")):
            breaks[sheet] = {"rowBreaks": list(br.get("rowBreaks") or []),
                             "colBreaks": list(br.get("colBreaks") or [])}
    if not (freeze or setup or areas or breaks):
        return None
    return {"schema": PRINT_VIEW_SCHEMA, "freezePanes": freeze,
            "pageSetup": setup, "printArea": areas, "pageBreaks": breaks}


# ---------------- A05 capability / external unverified ----------------
A05_PROFILE = {
    "profileId": "excel-style-print-a05-headless",
    "label": "A05 Excel 样式、冻结窗格与分页打印（内部无头扩展）",
    "referenceKind": "internal-headless-profile",
    "task": "EXT-A05",
    "catalogId": "A05",
    "gapCardId": "GAP-EXT-excel-A05-macos-arm64",
    "notRealDesktopAcceptance": True,
}

A05_CAPABILITIES = [
    {
        "id": "a05_borders_ranges",
        "title": "单元格/区域边框、独立边与查询清除",
        "status": "supported",
        "publicApi": ["GridSession.set_border", "GridSession.clear_border",
                      "GridSession.get_style", "GridSession.get_range_style",
                      "GridSession.style_snapshot"],
        "note": "top/bottom/left/right independent styles (none/thin/medium/thick/dashed/dotted/double), optional #RRGGBB color, range single/rect/multi-letter, all/outline/side selection, clear to none, effective query and pure JSON snapshots.",
    },
    {
        "id": "a05_number_formats",
        "title": "有限数值格式子集与确定性显示",
        "status": "supported",
        "publicApi": ["GridSession.set_number_format",
                      "GridSession.clear_number_format",
                      "GridSession.get_style", "GridSession.get_formatted_text"],
        "note": "Fixed subset General/0/0.0/0.00/#,##0/#,##0.0/#,##0.00/0%/0.0%/0.00%/0.00E+00 with documented half-away exact rational rounding, grouping, percent and scientific formatting; text 0007/bool/date/error/empty rules; formula caches read live.",
    },
    {
        "id": "a05_freeze_and_print_pagination",
        "title": "冻结窗格、打印区域、页面设置、分页符与确定性分页计划",
        "status": "supported",
        "publicApi": ["GridSession.freeze_panes",
                      "GridSession.clear_freeze_panes",
                      "GridSession.get_freeze_panes",
                      "GridSession.set_print_area",
                      "GridSession.clear_print_area",
                      "GridSession.set_page_setup",
                      "GridSession.set_page_breaks",
                      "GridSession.compute_print_pages"],
        "note": "Freeze row/col counts with explicit caps and scrollableStartCell; print area single rectangle; page setup rows/cols/orientation; explicit breaks force page cuts inside print area; deterministic reading-order page list with used ranges; no real print device.",
    },
    {
        "id": "a05_snapshot_undo_atomic_errors",
        "title": "快照重开、撤销/重做与错误原子",
        "status": "supported",
        "publicApi": ["GridSession.snapshot", "GridSession.undo",
                      "GridSession.redo", "GridSession.set_border",
                      "GridSession.freeze_panes", "GridSession.set_print_area"],
        "note": "Optional top-level styles/printView keys only when used, legacy snapshot exact shape preserved, reopen preserves borders/formats/freeze/printArea/pageSetup/breaks/plan, all mutations transactionally undo/redo-able with valid PACT ApplyResult/UndoResult/ErrorResponse.",
    },
    {
        "id": "a05_format_view_scope_limitations",
        "title": "有限样式/打印模型范围限制",
        "status": "limited_degradation",
        "publicApi": None,
        "note": "Only finite number-format subset, no fonts/fills/alignment/wrap/merges/themes/conditional formatting/borders on merged cells/rich text/formulas for formats; print plan is a deterministic logical pagination model with no font metrics, margins, headers/footers, scaling or real printer layout; styles are address-bound and not moved by sort/paste/fill.",
    },
    {
        "id": "a05_native_excel_style_print_gui_export",
        "title": "原生 Excel/WPS 样式与打印写盘/GUI/图表打印",
        "status": "unsupported",
        "publicApi": None,
        "note": "No native xlsx styles/freeze panes/print areas/page setup/page break write-back, no real Excel/WPS style reopen, no conditional formatting/charts/merged cells, no print preview/print dialog/real printer/system print API/GUI.",
    },
    {
        "id": "a05_real_excel_wps_reopen_print_parity",
        "title": "真实 Excel/WPS 重开样式、视图与打印区域对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "Not compared against genuine Excel/WPS reopen of styles, freeze panes, print areas, page setup or page breaks; no external spreadsheet software installed, launched or used to read/write real workbooks.",
    },
    {
        "id": "a05_real_gui_input_system_print_visual_parity",
        "title": "真实 GUI/输入法/系统打印与目视验收对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "No GUI rendering, IME, printer driver, paper size/margins scale or visual print preview acceptance was verified; no real user workbooks/config touched.",
    },
]

A05_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "profileId": "excel-style-print-a05-headless",
    "policy": "headless boundary: no Excel/WPS/GUI/print device launch; no download/install; no real user workbook/config read or write",
    "softwareStatement": "Microsoft Excel and WPS spreadsheet desktop software were not downloaded, installed or launched by this card; real Excel/WPS style/freeze/print-area reopen parity, native xlsx style/page-setup write-back, printer rendering and visual print acceptance were not compared",
    "nativeFormats": [".xlsx", ".xls", ".ods"],
    "features": {
        "excelWpsStyleReopenParity": False,
        "excelWpsFreezePaneParity": False,
        "excelWpsPrintAreaPageSetupParity": False,
        "nativeXlsxStyleWriteBack": False,
        "nativeXlsxFreezePrintWriteBack": False,
        "realPrinterOutputParity": False,
        "guiPrintPreviewInteraction": False,
        "inputMethodVisualExportParity": False,
    },
    "requiredForVerification": "Owner-approved isolated machine with genuine Excel/WPS desktop and synthetic fixtures; never download/install/launch from this card.",
    "noLaunchStatement": "This card did not launch, install, download or connect to Excel, WPS, any GUI toolkit, printer driver or any real user workbook/data/config.",
}


def a05_profile_info():
    return copy.deepcopy(A05_PROFILE)


def a05_capability_report():
    counts = {"supported": 0, "limited_degradation": 0,
              "unsupported": 0, "unverified_external": 0}
    for item in A05_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": a05_profile_info(),
        "capabilities": copy.deepcopy(A05_CAPABILITIES),
        "summary": counts,
        "total": len(A05_CAPABILITIES),
        "unsupportedCodes": {
            "a05_native_excel_style_print_gui_export": "unsupported",
            "a05_real_excel_wps_reopen_print_parity": "unverified_external",
            "a05_real_gui_input_system_print_visual_parity": "unverified_external",
        },
        "disclaimer": "A05 supports only internal headless borders, finite number formats, freeze panes, print area/page setup/page breaks logical pagination and snapshot/undo consistency; native xlsx styles/freeze/print write-back, real Excel/WPS reopen parity, real printer/GUI/input/visual acceptance remain unverified or unsupported.",
    }


def a05_unverified_external_report():
    return copy.deepcopy(A05_UNVERIFIED_EXTERNAL)
