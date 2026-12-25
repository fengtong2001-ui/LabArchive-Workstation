"""Multi-source Excel/CSV/TSV parser and CCK-8 authoritative computation engine.

All parsing uses openpyxl (with stdlib OOXML fallback) and stdlib csv;
all statistics and 4PL IC50 curve fitting use NumPy / SciPy via authoritative libraries.
Source files are always treated as read-only inputs.
"""
from __future__ import annotations

import csv
import datetime
import hashlib
import io
import math
import re
import secrets
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
from scipy import optimize, stats

from runtime.authoritative_stats import VERSIONS, one_way, ttest

try:
    import openpyxl
    OPENPYXL_VERSION = getattr(openpyxl, "__version__", "unknown")
except Exception:  # pragma: no cover
    openpyxl = None
    OPENPYXL_VERSION = "unavailable"


SUPPORTED_DATA_EXTS = (".xlsx", ".xls", ".csv", ".tsv", ".txt")
PLATE_ROWS = ("A", "B", "C", "D", "E", "F", "G", "H")
PLATE_COLS = tuple(range(1, 13))
DEFAULT_CCK8_GROUPS = [
    {"id": "blank", "name": "空白 (Blank)", "role": "blank", "color": "#94A3B8", "dose": None},
    {"id": "ctrl", "name": "对照组 (Control)", "role": "control", "color": "#475569", "dose": 0.0},
    {"id": "grp-1", "name": "低剂量", "role": "treatment", "color": "#2563EB", "dose": 1.0},
    {"id": "grp-2", "name": "中剂量", "role": "treatment", "color": "#0D9488", "dose": 10.0},
    {"id": "grp-3", "name": "高剂量", "role": "treatment", "color": "#E11D48", "dose": 100.0},
]

_TIMEPOINT_CANDIDATE_RE = re.compile(
    r"(?:(?<![\d.])(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|小时|min|分钟|d|day|days|天)(?![A-Za-z\d.])"
    r"|(?<![A-Za-z\d.])(?:day|d)[\s_\-]*(\d+(?:\.\d+)?)(?![A-Za-z\d.])"
    r"|第\s*(\d+(?:\.\d+)?)\s*天"
    r"|(?<![A-Za-z\d.])t[\s_\-]*(\d+(?:\.\d+)?)(?![A-Za-z\d.]))",
    re.IGNORECASE,
)
_STANDARD_CULTURE_HOURS = {0, 6, 12, 18, 24, 36, 48, 72, 96, 120}
_OPEN_BRACKETS = "(\uff08[\u3010{"
_CLOSE_BRACKETS = ")\uff09]\u3011}"
_CELL_REF_RE = re.compile(r"^([A-Z]+)(\d+)$")


def _now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _uid(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(6)}"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = str(val).strip()
    if not s or s.lower() in ("nan", "na", "n/a", "null", "none", "-", "—", "#div/0!", "#value!", "#n/a", "ovrflw"):
        return None
    s_clean = s.replace(",", "")
    if s_clean.endswith("%"):
        try:
            f = float(s_clean[:-1].strip())
            return f if math.isfinite(f) else None
        except ValueError:
            return None
    try:
        f = float(s_clean)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def _is_bracketed(text: str, start: int, end: int) -> bool:
    left = text[:start].rstrip()
    right = text[end:].lstrip()
    return bool(left and right and left[-1] in _OPEN_BRACKETS and right[0] in _CLOSE_BRACKETS)


def infer_timepoint(filename: str, sheet_name: str = "") -> str:
    """Extract normalized culture timepoint label (e.g. '0h', '24h', '48h', '72h', 'Day 1').

    Prioritizes bracketed culture timepoints like '（24h）' and standard multi-hour/day
    culture timepoints over short reagent incubation durations like '1.5h'.
    """
    for candidate in (sheet_name, Path(filename or "").stem):
        txt = str(candidate or "").strip()
        if not txt:
            continue
        scored: list[tuple[int, int, str]] = []
        for idx, m in enumerate(_TIMEPOINT_CANDIDATE_RE.finditer(txt)):
            label = ""
            is_culture = False
            if m.group(1) is not None and m.group(2) is not None:
                num_s = m.group(1)
                unit = m.group(2).lower()
                val = float(num_s)
                is_int = "." not in num_s or val.is_integer()
                num_fmt = num_s.rstrip("0").rstrip(".") if "." in num_s else num_s
                if unit in ("h", "hr", "hrs", "hour", "hours", "小时"):
                    label = f"{num_fmt}h"
                    is_culture = is_int and (int(val) in _STANDARD_CULTURE_HOURS or int(val) >= 4)
                elif unit in ("min", "分钟"):
                    label = f"{num_fmt}min"
                    is_culture = False
                elif unit in ("d", "day", "days", "天"):
                    label = f"Day {num_fmt}"
                    is_culture = True
            elif m.group(3) is not None:
                num_s = m.group(3)
                num_fmt = num_s.rstrip("0").rstrip(".") if "." in num_s else num_s
                label = f"Day {num_fmt}"
                is_culture = True
            elif m.group(4) is not None:
                num_s = m.group(4)
                num_fmt = num_s.rstrip("0").rstrip(".") if "." in num_s else num_s
                label = f"Day {num_fmt}"
                is_culture = True
            elif m.group(5) is not None:
                num_s = m.group(5)
                val = float(num_s)
                is_int = "." not in num_s or val.is_integer()
                num_fmt = num_s.rstrip("0").rstrip(".") if "." in num_s else num_s
                label = f"{num_fmt}h"
                is_culture = is_int and (int(val) in _STANDARD_CULTURE_HOURS or int(val) >= 4)
            if not label:
                continue
            bracketed = _is_bracketed(txt, m.start(), m.end())
            if is_culture and bracketed:
                tier = 0
            elif is_culture:
                tier = 1
            elif bracketed:
                tier = 2
            else:
                tier = 3
            scored.append((tier, idx, label))
        if scored:
            scored.sort(key=lambda item: (item[0], item[1]))
            return scored[0][2]
    return ""


def timepoint_sort_key(label: str, fallback_idx: int = 0) -> tuple[int, float, int, str]:
    s = str(label or "").strip()
    if not s:
        return (2, float(fallback_idx), fallback_idx, "")
    m = re.match(r"^(?:day\s*|d\s*|第\s*)?(\d+(?:\.\d+)?)\s*(h|hr|hrs|min|d|day|days|天|小时)?$", s, re.I)
    if m:
        val = float(m.group(1))
        unit = (m.group(2) or "").lower()
        if unit in ("d", "day", "days", "天") or s.lower().startswith(("day", "d", "第")):
            val *= 24.0
        elif unit == "min":
            val /= 60.0
        return (0, val, fallback_idx, s)
    m2 = re.search(r"(\d+(?:\.\d+)?)", s)
    if m2:
        return (1, float(m2.group(1)), fallback_idx, s)
    return (2, float(fallback_idx), fallback_idx, s)


def _col_letters_to_index(letters: str) -> int:
    idx = 0
    for ch in letters.upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _read_xlsx_fallback(path: Path, max_rows: int = 4000, max_cols: int = 64) -> list[tuple[str, list[list[Any]]]]:
    """Stdlib zipfile + ElementTree OOXML reader fallback."""
    ns_main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns_rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    sheets_out: list[tuple[str, list[list[Any]]]] = []
    with zipfile.ZipFile(path, "r") as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root_ss = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root_ss.findall(f"{{{ns_main}}}si"):
                parts = [t.text or "" for t in si.iter(f"{{{ns_main}}}t")]
                shared.append("".join(parts))
        rels: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in zf.namelist():
            root_r = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in root_r:
                rid = rel.attrib.get("Id")
                target = rel.attrib.get("Target", "")
                if rid and target:
                    target = target.lstrip("/")
                    if not target.startswith("xl/"):
                        target = "xl/" + target
                    rels[rid] = target
        sheet_entries: list[tuple[str, str]] = []
        if "xl/workbook.xml" in zf.namelist():
            root_wb = ET.fromstring(zf.read("xl/workbook.xml"))
            for sh in root_wb.iter(f"{{{ns_main}}}sheet"):
                name = sh.attrib.get("name") or "Sheet1"
                rid = sh.attrib.get(f"{{{ns_rel}}}id") or ""
                target = rels.get(rid) or ""
                if target in zf.namelist():
                    sheet_entries.append((name, target))
        if not sheet_entries:
            for nm in sorted(zf.namelist()):
                if nm.startswith("xl/worksheets/sheet") and nm.endswith(".xml"):
                    sheet_entries.append((Path(nm).stem, nm))
        for name, target in sheet_entries:
            root_sh = ET.fromstring(zf.read(target))
            rows_map: dict[int, dict[int, Any]] = {}
            max_r, max_c = 0, 0
            seq_row = -1
            for row_el in root_sh.iter(f"{{{ns_main}}}row"):
                r_attr = row_el.attrib.get("r")
                if r_attr and r_attr.isdigit():
                    seq_row = int(r_attr) - 1
                else:
                    seq_row += 1
                seq_col = -1
                for c_el in row_el.findall(f"{{{ns_main}}}c"):
                    ref = c_el.attrib.get("r", "")
                    m = _CELL_REF_RE.match(ref)
                    if m:
                        col_i = _col_letters_to_index(m.group(1))
                        row_i = int(m.group(2)) - 1
                        seq_col = col_i
                    else:
                        seq_col += 1
                        col_i = seq_col
                        row_i = seq_row
                    if row_i < 0 or col_i < 0 or row_i >= max_rows or col_i >= max_cols:
                        continue
                    ctype = c_el.attrib.get("t", "")
                    val: Any = None
                    if ctype == "inlineStr":
                        is_el = c_el.find(f"{{{ns_main}}}is")
                        if is_el is not None:
                            val = "".join(t.text or "" for t in is_el.iter(f"{{{ns_main}}}t"))
                    else:
                        v_el = c_el.find(f"{{{ns_main}}}v")
                        if v_el is not None and v_el.text is not None:
                            raw_v = v_el.text
                            if ctype == "s":
                                try:
                                    val = shared[int(raw_v)]
                                except (ValueError, IndexError):
                                    val = raw_v
                            elif ctype == "b":
                                val = raw_v == "1"
                            elif ctype in ("str", "e"):
                                val = raw_v
                            else:
                                f = _to_float(raw_v)
                                val = f if f is not None else raw_v
                    if val is not None and val != "":
                        rows_map.setdefault(row_i, {})[col_i] = val
                        max_r = max(max_r, row_i + 1)
                        max_c = max(max_c, col_i + 1)
            grid = [[rows_map.get(r, {}).get(c) for c in range(max_c)] for r in range(max_r)]
            sheets_out.append((name, grid))
    return sheets_out


def _read_xlsx_sheets(path: Path, max_rows: int = 4000, max_cols: int = 64) -> tuple[list[tuple[str, list[list[Any]]]], str]:
    if openpyxl is not None:
        try:
            file_bytes = path.stat().st_size if path.is_file() else 0
            use_read_only = file_bytes >= 20 * 1024 * 1024
            wb = openpyxl.load_workbook(str(path), data_only=True, read_only=use_read_only)
            try:
                out: list[tuple[str, list[list[Any]]]] = []
                for name in wb.sheetnames:
                    ws = wb[name]
                    if use_read_only:
                        ws.reset_dimensions()
                    rows: list[list[Any]] = []
                    for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
                        if r_idx >= max_rows:
                            break
                        vals = list(row[:max_cols])
                        # Trim trailing Nones
                        while vals and vals[-1] is None:
                            vals.pop()
                        rows.append(vals)
                    # Trim trailing empty rows
                    while rows and not any(v is not None and str(v).strip() != "" for v in rows[-1]):
                        rows.pop()
                    out.append((str(name), rows))
                if any(rows for _n, rows in out):
                    return out, f"openpyxl {OPENPYXL_VERSION}"
            finally:
                wb.close()
        except Exception:
            pass
    return _read_xlsx_fallback(path, max_rows=max_rows, max_cols=max_cols), "stdlib-ooxml"


def _decode_text_bytes(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _read_delimited_sheet(path: Path, max_rows: int = 4000, max_cols: int = 64) -> tuple[list[tuple[str, list[list[Any]]]], str]:
    raw = path.read_bytes()
    text = _decode_text_bytes(raw)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    delim = "\t" if path.suffix.lower() == ".tsv" else ","
    if lines:
        sample = "\n".join(lines[:25])
        tab_c = sample.count("\t")
        comma_c = sample.count(",")
        semi_c = sample.count(";")
        if path.suffix.lower() != ".tsv":
            if tab_c > comma_c and tab_c >= len(lines[:25]):
                delim = "\t"
            elif semi_c > comma_c and semi_c >= len(lines[:25]):
                delim = ";"
            else:
                try:
                    dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
                    delim = dialect.delimiter
                except Exception:
                    delim = "\t" if tab_c > comma_c else ","
    rows: list[list[Any]] = []
    reader = csv.reader(io.StringIO(text), delimiter=delim)
    for r_idx, row in enumerate(reader):
        if r_idx >= max_rows:
            break
        cleaned = []
        for cell in row[:max_cols]:
            s = cell.strip()
            if not s:
                cleaned.append(None)
            else:
                f = _to_float(s)
                cleaned.append(f if f is not None else s)
        while cleaned and cleaned[-1] is None:
            cleaned.pop()
        rows.append(cleaned)
    while rows and not any(v is not None and str(v).strip() != "" for v in rows[-1]):
        rows.pop()
    return [(path.stem or "Sheet1", rows)], f"csv(delim={repr(delim)})"


def _cell_at(grid: list[list[Any]], r: int, c: int) -> Any:
    if r < 0 or r >= len(grid):
        return None
    row = grid[r]
    if c < 0 or c >= len(row):
        return None
    return row[c]


def _is_row_letter(val: Any, expected: str) -> bool:
    if val is None:
        return False
    s = str(val).strip().upper()
    return s == expected or s == f"ROW {expected}" or s == f"{expected}:"


def _parse_col_number(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        if float(val).is_integer():
            n = int(val)
            return n if 1 <= n <= 12 else None
        return None
    s = str(val).strip()
    m = re.fullmatch(r"(?:col(?:umn)?\s*|c)?0?(\d{1,2})", s, re.I)
    if m:
        n = int(m.group(1))
        return n if 1 <= n <= 12 else None
    return None


def detect_plate96(grid: list[list[Any]]) -> dict[str, Any] | None:
    """Detect an 8x12 96-well microplate block (skipping instrument metadata preambles)."""
    if not grid:
        return None
    n_rows = len(grid)
    max_cols = max((len(r) for r in grid), default=0)

    def _extract_block(r0: int, c0: int, by: str) -> dict[str, Any] | None:
        mat: list[list[float | None]] = []
        well_map: dict[str, float] = {}
        vals: list[float] = []
        for ri, r_letter in enumerate(PLATE_ROWS):
            row_vals: list[float | None] = []
            for ci, col_num in enumerate(PLATE_COLS):
                v = _to_float(_cell_at(grid, r0 + ri, c0 + ci))
                row_vals.append(v)
                if v is not None:
                    well_map[f"{r_letter}{col_num}"] = v
                    vals.append(v)
            mat.append(row_vals)
        if len(vals) < 4:
            return None
        return {
            "grid96": mat,
            "wells": well_map,
            "validWellCount": len(vals),
            "minVal": float(min(vals)),
            "maxVal": float(max(vals)),
            "anchorRow": r0,
            "anchorCol": c0,
            "detectedBy": by,
        }

    # Strategy 1: Find explicit A..H row labels (8 consecutive rows)
    for r in range(max(0, n_rows - 7)):
        for c in range(min(max_cols, 16)):
            if all(_is_row_letter(_cell_at(grid, r + i, c), PLATE_ROWS[i]) for i in range(8)):
                # Verify if row r-1 or r-2 has 1..12 starting at c+1 (or check c+1 directly)
                c_start = c + 1
                for hdr_r in (r - 1, r - 2):
                    if hdr_r < 0:
                        continue
                    found_hdr = False
                    for cand_c in range(c + 1, min(c + 4, max_cols)):
                        if all(_parse_col_number(_cell_at(grid, hdr_r, cand_c + j)) == j + 1 for j in range(12)):
                            c_start = cand_c
                            found_hdr = True
                            break
                    if found_hdr:
                        break
                blk = _extract_block(r, c_start, "labeled_A_H")
                if blk is not None:
                    return blk

    # Strategy 2: Find explicit 1..12 header row followed by 1..8 data rows
    for r in range(max(0, n_rows - 1)):
        for c in range(max(0, max_cols - 11)):
            if all(_parse_col_number(_cell_at(grid, r, c + j)) == j + 1 for j in range(12)):
                blk = _extract_block(r + 1, c, "labeled_1_12")
                if blk is not None:
                    return blk

    # Strategy 3: Unlabeled exact 8x12 numeric matrix (require >= 48 numeric cells, no extra wide headers)
    if n_rows >= 8 and max_cols >= 12:
        best: tuple[int, int, int] | None = None
        for r in range(n_rows - 7):
            for c in range(max_cols - 11):
                cnt = 0
                non_num_str = 0
                for ri in range(8):
                    for ci in range(12):
                        v = _cell_at(grid, r + ri, c + ci)
                        if v is None or str(v).strip() == "":
                            continue
                        if _to_float(v) is not None:
                            cnt += 1
                        else:
                            non_num_str += 1
                if cnt >= 48 and non_num_str == 0:
                    if best is None or cnt > best[0]:
                        best = (cnt, r, c)
        if best is not None:
            blk = _extract_block(best[1], best[2], "unlabeled_8x12")
            if blk is not None:
                return blk
    return None


def parse_tabular(grid: list[list[Any]]) -> dict[str, Any]:
    """Parse a standard tabular sheet (skipping metadata title lines)."""
    non_empty = [(idx, row) for idx, row in enumerate(grid) if any(v is not None and str(v).strip() != "" for v in row)]
    if not non_empty:
        return {"headers": [], "rows": [], "rowCount": 0, "colCount": 0, "numericCols": []}
    # Find header row: first row with >= 2 non-empty cells (or first non-empty row if 1 col)
    header_pos = 0
    for i, (_ridx, row) in enumerate(non_empty[:10]):
        filled = [v for v in row if v is not None and str(v).strip() != ""]
        if len(filled) >= 2:
            header_pos = i
            break
    raw_first = non_empty[header_pos][1]
    max_c = max(len(r) for _i, r in non_empty[header_pos:])
    # Decide whether raw_first is a header row (contains non-numeric labels) or pure data
    first_non_empty = [v for v in raw_first if v is not None and str(v).strip() != ""]
    all_numeric_first = bool(first_non_empty) and all(_to_float(v) is not None for v in first_non_empty)
    if all_numeric_first:
        headers = [f"列 {i + 1}" for i in range(max_c)]
        data_slice = non_empty[header_pos:]
    else:
        headers = []
        for c in range(max_c):
            val = raw_first[c] if c < len(raw_first) else None
            txt = str(val).strip() if val is not None else ""
            headers.append(txt or f"列 {c + 1}")
        data_slice = non_empty[header_pos + 1:]

    rows_out: list[list[Any]] = []
    for _ridx, row in data_slice:
        padded = []
        for c in range(max_c):
            v = row[c] if c < len(row) else None
            if v is None or str(v).strip() == "":
                padded.append(None)
            else:
                f = _to_float(v)
                padded.append(f if f is not None else str(v).strip())
        if any(v is not None for v in padded):
            rows_out.append(padded)

    numeric_cols: list[int] = []
    for c in range(max_c):
        vals = [r[c] for r in rows_out if r[c] is not None]
        if vals and sum(isinstance(v, (int, float)) for v in vals) >= max(1, int(len(vals) * 0.6)):
            numeric_cols.append(c)

    return {
        "headers": headers,
        "rows": rows_out,
        "rowCount": len(rows_out),
        "colCount": max_c,
        "numericCols": numeric_cols,
    }


def parse_spreadsheet_file(path: Path, rel_path: str = "", filename: str | None = None) -> dict[str, Any]:
    """Parse an .xlsx/.csv/.tsv file into structured sheet objects (plate96 + tabular)."""
    p = Path(path)
    fname = filename or p.name
    ext = p.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        raw_sheets, parser_name = _read_xlsx_sheets(p)
        fmt = "xlsx"
    elif ext in (".csv", ".tsv", ".txt"):
        raw_sheets, parser_name = _read_delimited_sheet(p)
        fmt = ext.lstrip(".")
    else:
        raise ValueError(f"unsupported_spreadsheet_format · 不支持的表格格式：{ext}（请使用 .xlsx / .csv / .tsv）")

    sheets: list[dict[str, Any]] = []
    for s_name, grid in raw_sheets:
        plate = detect_plate96(grid)
        tab = parse_tabular(grid)
        tp = infer_timepoint(fname, s_name)
        sheets.append({
            "name": s_name,
            "detectedKind": "plate96" if plate is not None else "table",
            "plate96": plate,
            "table": tab,
            "inferredTimepoint": tp,
            "rawRowCount": len(grid),
        })
    if not sheets:
        raise ValueError(f"empty_spreadsheet · 文件 {fname} 中未检测到有效工作表数据")

    # Prefer first plate96 sheet if any exists, else first non-empty sheet
    active_sheet = next((s["name"] for s in sheets if s["detectedKind"] == "plate96"), sheets[0]["name"])
    active_obj = next(s for s in sheets if s["name"] == active_sheet)
    raw_bytes = p.read_bytes()
    return {
        "sourceId": _uid("src"),
        "filename": fname,
        "relPath": rel_path or fname,
        "sha256": _sha256_bytes(raw_bytes),
        "bytes": len(raw_bytes),
        "format": fmt,
        "parser": parser_name,
        "importedAt": _now_iso(),
        "sheets": sheets,
        "activeSheet": active_sheet,
        "detectedKind": active_obj["detectedKind"],
        "timepoint": active_obj["inferredTimepoint"] or infer_timepoint(fname, ""),
        "replicateLabel": Path(fname).stem,
    }


def expand_multisheet_sources(parsed_source: dict[str, Any]) -> list[dict[str, Any]]:
    """If an .xlsx workbook contains multiple plate96/data sheets with distinct timepoints, expand each sheet into a source entry."""
    sheets = parsed_source.get("sheets") or []
    plate_sheets = [s for s in sheets if s.get("detectedKind") == "plate96"]
    non_empty_sheets = [s for s in sheets if s.get("detectedKind") == "plate96" or (s.get("table", {}).get("rowCount", 0) > 0)]
    candidates = plate_sheets if len(plate_sheets) > 1 else (non_empty_sheets if len(non_empty_sheets) > 1 else [])
    if len(candidates) <= 1:
        return [parsed_source]
    # Check if sheets have distinct timepoints or multiple 96-well plates
    tps = [s.get("inferredTimepoint") or "" for s in candidates]
    distinct_tps = len({t for t in tps if t}) >= 2
    if not (len(plate_sheets) >= 2 or distinct_tps):
        return [parsed_source]
    expanded: list[dict[str, Any]] = []
    for idx, sh in enumerate(candidates):
        tp = sh.get("inferredTimepoint") or (f"Sheet {idx + 1}" if not sh.get("name") else sh["name"])
        expanded.append({
            **parsed_source,
            "sourceId": _uid("src"),
            "activeSheet": sh["name"],
            "detectedKind": sh["detectedKind"],
            "timepoint": sh.get("inferredTimepoint") or tp,
            "replicateLabel": f"{Path(parsed_source['filename']).stem} · {sh['name']}",
            "sheetExpanded": True,
        })
    return expanded


def default_cck8_session() -> dict[str, Any]:
    return {
        "version": 1,
        "mode": "proliferation",
        "metric": "net_od",
        "chartStyle": "line",
        "shareLayout": True,
        "activeSourceId": None,
        "sources": [],
        "groups": [dict(g) for g in DEFAULT_CCK8_GROUPS],
        "sharedWells": {},
        "perSourceWells": {},
        "tableMapping": {
            "orientation": "wide",
            "groupCol": 0,
            "timeCol": -1,
            "valueCol": 1,
            "doseCol": -1,
        },
        "updatedAt": _now_iso(),
    }


def _active_sheet_of(source: dict[str, Any]) -> dict[str, Any] | None:
    sheets = source.get("sheets") or []
    if not sheets:
        return None
    name = source.get("activeSheet")
    return next((s for s in sheets if s.get("name") == name), sheets[0])


def _fit_4pl_scipy(xs: list[float], ys: list[float]) -> dict[str, Any] | None:
    """Authoritative SciPy 4PL dose-response fit: Bottom + (Top - Bottom) / (1 + 10^((logIC50 - logX) * HillSlope))."""
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys) if math.isfinite(x) and math.isfinite(y) and x > 0]
    if len(pairs) < 4:
        return None
    logx = np.array([math.log10(x) for x, _ in pairs], dtype=float)
    y = np.array([yv for _, yv in pairs], dtype=float)
    if np.unique(logx).size < 4:
        return None

    def model(lx, bottom, top, log_ic50, hill):
        z = np.clip((log_ic50 - lx) * hill, -60.0, 60.0)
        return bottom + (top - bottom) / (1.0 + np.power(10.0, z))

    y_min, y_max = float(np.min(y)), float(np.max(y))
    y_span = max(1.0, y_max - y_min)
    lx_mid = float(np.median(logx))
    # Guess decreasing (inhibition) vs increasing
    order = np.argsort(logx)
    decreasing = float(y[order[-1]]) < float(y[order[0]])
    p0 = [max(0.0, y_min - 0.05 * y_span), y_max + 0.05 * y_span, lx_mid, -1.0 if decreasing else 1.0]
    bounds = (
        [-50.0, max(1.0, y_min), float(np.min(logx)) - 4.0, -10.0],
        [max(50.0, y_max), y_max * 2.0 + 50.0, float(np.max(logx)) + 4.0, 10.0],
    )
    try:
        popt, _pcov = optimize.curve_fit(model, logx, y, p0=p0, bounds=bounds, maxfev=12000)
        pred = model(logx, *popt)
        ss_res = float(np.sum((y - pred) ** 2))
        ss_tot = float(np.sum((y - np.mean(y)) ** 2))
        r2 = float(1.0 - ss_res / ss_tot) if ss_tot > 0 else 1.0
        bottom, top, log_ic50, hill = [float(v) for v in popt]
        ic50 = float(10.0 ** log_ic50)
        return {
            "bottom": bottom,
            "top": top,
            "logIC50": log_ic50,
            "ic50": ic50,
            "hillSlope": hill,
            "rSquared": r2,
            "nPoints": len(pairs),
            "engine": f"scipy {VERSIONS.get('scipy', '')} optimize.curve_fit",
        }
    except Exception:
        return None


def _extract_source_group_values(source: dict[str, Any], session: dict[str, Any]) -> tuple[dict[str, list[float]], float, int, list[str]]:
    """Return (raw_net_by_group_id, blank_mean, blank_n, warnings) for one source."""
    warnings: list[str] = []
    sheet = _active_sheet_of(source)
    if not sheet:
        return {}, 0.0, 0, ["数据源无有效工作表"]

    groups = session.get("groups") or DEFAULT_CCK8_GROUPS
    group_by_id = {g["id"]: g for g in groups}
    blank_ids = {g["id"] for g in groups if g.get("role") == "blank"}

    if sheet.get("detectedKind") == "plate96" and sheet.get("plate96"):
        wells = sheet["plate96"].get("wells") or {}
        assign = session.get("sharedWells") or {} if session.get("shareLayout", True) else (session.get("perSourceWells") or {}).get(source["sourceId"], {})
        blank_vals: list[float] = []
        raw_by_gid: dict[str, list[float]] = {g["id"]: [] for g in groups if g.get("role") != "blank"}
        for well_id, gid in assign.items():
            if well_id not in wells:
                continue
            val = _to_float(wells[well_id])
            if val is None:
                continue
            if gid in blank_ids:
                blank_vals.append(val)
            elif gid in raw_by_gid:
                raw_by_gid[gid].append(val)
        blank_mean = float(np.mean(blank_vals)) if blank_vals else 0.0
        if not blank_vals:
            warnings.append(f"{source.get('timepoint') or source['filename']} 未指定空白孔，默认 Blank = 0")
        net_by_gid = {
            gid: [float(v - blank_mean) for v in vals]
            for gid, vals in raw_by_gid.items()
            if vals
        }
        return net_by_gid, blank_mean, len(blank_vals), warnings

    # Tabular fallback
    tab = sheet.get("table") or {}
    headers = tab.get("headers") or []
    rows = tab.get("rows") or []
    if not headers or not rows:
        return {}, 0.0, 0, [f"{source['filename']} 表格为空"]

    mapping = session.get("tableMapping") or {}
    orientation = mapping.get("orientation", "wide")
    raw_by_name: dict[str, list[float]] = {}
    blank_vals = []
    if orientation == "long":
        g_col = int(mapping.get("groupCol", 0))
        v_col = int(mapping.get("valueCol", 1))
        for r in rows:
            if g_col >= len(r) or v_col >= len(r):
                continue
            gname = str(r[g_col] or "").strip()
            val = _to_float(r[v_col])
            if not gname or val is None:
                continue
            if re.search(r"^(blank|空白|bg|background)$", gname, re.I):
                blank_vals.append(val)
            else:
                raw_by_name.setdefault(gname, []).append(val)
    else:
        num_cols = set(tab.get("numericCols") or [])
        for ci, h in enumerate(headers):
            if ci not in num_cols:
                continue
            h_clean = str(h).strip()
            if re.match(r"^(well|孔|id|编号|sample|样本|row|行|time|时间)$", h_clean, re.I):
                continue
            vals = [v for v in (_to_float(r[ci]) if ci < len(r) else None for r in rows) if v is not None]
            if not vals:
                continue
            if re.search(r"^(blank|空白|bg|background)$", h_clean, re.I):
                blank_vals.extend(vals)
            else:
                raw_by_name[h_clean] = vals

    blank_mean = float(np.mean(blank_vals)) if blank_vals else 0.0
    net_by_key = {k: [float(v - blank_mean) for v in vals] for k, vals in raw_by_name.items() if vals}
    # Preserve names in group_by_id lookup via special "tab:<name>" keys
    return {f"tab:{k}": v for k, v in net_by_key.items()}, blank_mean, len(blank_vals), warnings


def compute_cck8(session: dict[str, Any]) -> dict[str, Any]:
    """Authoritative NumPy/SciPy computation for CCK-8 viability, multi-timepoint proliferation, and 4PL IC50."""
    sources = list(session.get("sources") or [])
    mode = str(session.get("mode") or "proliferation")
    metric = str(session.get("metric") or ("viability_pct" if mode in ("viability", "ic50") else "net_od"))
    groups = list(session.get("groups") or DEFAULT_CCK8_GROUPS)
    group_by_id = {g["id"]: g for g in groups}
    ctrl_group = next((g for g in groups if g.get("role") == "control"), None)
    ctrl_id = ctrl_group["id"] if ctrl_group else None

    provenance = {
        "parser": f"openpyxl {OPENPYXL_VERSION} / stdlib csv",
        "compute": f"NumPy {VERSIONS.get('numpy', '')} + SciPy {VERSIONS.get('scipy', '')}",
        "versions": dict(VERSIONS, openpyxl=OPENPYXL_VERSION),
    }

    if not sources:
        return {
            "ok": True,
            "ready": False,
            "mode": mode,
            "metric": metric,
            "warnings": ["请先导入至少 1 个酶标仪 Excel / CSV 文件"],
            "plateSummaries": [],
            "groups": [],
            "timepoints": [],
            "matrix": {},
            "stats": None,
            "ic50Fit": None,
            "engineProvenance": provenance,
        }

    # Sort sources by timepoint order
    indexed_sources = list(enumerate(sources))
    indexed_sources.sort(key=lambda pair: timepoint_sort_key(pair[1].get("timepoint") or "", pair[0]))
    sorted_sources = [s for _, s in indexed_sources]

    all_warnings: list[str] = []
    plate_summaries: list[dict[str, Any]] = []
    per_source_net: list[tuple[dict[str, Any], str, dict[str, list[float]], float, int]] = []
    used_tp_labels: dict[str, int] = {}

    for idx, src in enumerate(sorted_sources):
        net_map, blank_mean, blank_n, w = _extract_source_group_values(src, session)
        all_warnings.extend(w)
        tp_raw = str(src.get("timepoint") or "").strip() or f"板 {idx + 1}"
        if tp_raw in used_tp_labels:
            used_tp_labels[tp_raw] += 1
            tp_label = f"{tp_raw} (#{used_tp_labels[tp_raw]})"
        else:
            used_tp_labels[tp_raw] = 1
            tp_label = tp_raw
        per_source_net.append((src, tp_label, net_map, blank_mean, blank_n))
        plate_summaries.append({
            "sourceId": src["sourceId"],
            "filename": src["filename"],
            "sheet": src.get("activeSheet"),
            "timepoint": tp_label,
            "detectedKind": src.get("detectedKind"),
            "blankMean": round(blank_mean, 6),
            "blankN": blank_n,
            "assignedGroups": len(net_map),
            "assignedWells": sum(len(v) for v in net_map.values()),
        })

    # Collect ordered active groups across all sources
    ordered_keys: list[str] = []
    for g in groups:
        if g.get("role") == "blank":
            continue
        if any(g["id"] in net_map for _, _, net_map, _, _ in per_source_net):
            ordered_keys.append(g["id"])
    for _, _, net_map, _, _ in per_source_net:
        for k in net_map:
            if k not in ordered_keys:
                ordered_keys.append(k)

    def _group_meta(key: str) -> dict[str, Any]:
        if key in group_by_id:
            return group_by_id[key]
        label = key[4:] if key.startswith("tab:") else key
        role = "control" if re.match(r"^(对照组|control|ctrl|nc|mock|vehicle|0)$", label, re.I) else "treatment"
        dose_m = re.search(r"(\d+(?:\.\d+)?)", label)
        return {"id": key, "name": label, "role": role, "color": "#2563EB", "dose": float(dose_m.group(1)) if dose_m else None}

    active_groups = [_group_meta(k) for k in ordered_keys]
    if not active_groups:
        return {
            "ok": True,
            "ready": False,
            "mode": mode,
            "metric": metric,
            "warnings": all_warnings + ["请在 96 孔板上框选分配空白孔、对照组与实验组孔位"],
            "plateSummaries": plate_summaries,
            "groups": [],
            "timepoints": [tp for _, tp, _, _, _ in per_source_net],
            "matrix": {},
            "stats": None,
            "ic50Fit": None,
            "engineProvenance": provenance,
        }

    # Resolve control group key (explicit role=='control', else first group)
    eff_ctrl_key = next((g["id"] for g in active_groups if g.get("role") == "control"), active_groups[0]["id"])

    def _summarize_vals(vals: list[float]) -> dict[str, Any]:
        arr = np.asarray(vals, dtype=float)
        n = int(arr.size)
        mean = float(np.mean(arr)) if n else 0.0
        sd = float(np.std(arr, ddof=1)) if n >= 2 else 0.0
        sem = float(sd / math.sqrt(n)) if n >= 2 else 0.0
        return {"n": n, "mean": mean, "sd": sd, "sem": sem, "values": [float(v) for v in arr]}

    timepoints = [tp for _, tp, _, _, _ in per_source_net]
    matrix: dict[str, dict[str, dict[str, Any]]] = {g["id"]: {} for g in active_groups}
    quick_stats = None
    ic50_fit = None
    unit = "OD450"

    if mode == "viability":
        unit = "%"
        # Use active source if selected and has data, else first source with data (or pool if same timepoint)
        active_sid = session.get("activeSourceId")
        chosen = next((item for item in per_source_net if item[0]["sourceId"] == active_sid and item[2]), None)
        if chosen is None:
            chosen = next((item for item in per_source_net if item[2]), per_source_net[0])
        _src, tp_label, net_map, _bmean, _bn = chosen
        ctrl_vals = net_map.get(eff_ctrl_key) or []
        ctrl_mean = float(np.mean(ctrl_vals)) if ctrl_vals else 0.0
        if ctrl_mean <= 0:
            all_warnings.append("对照组净 OD450 <= 0，无法计算相对活力 %")
        stat_groups = []
        for g in active_groups:
            raw_net = net_map.get(g["id"]) or []
            if not raw_net:
                continue
            pcts = [float(v / ctrl_mean * 100.0) for v in raw_net] if ctrl_mean > 0 else [0.0 for _ in raw_net]
            s_obj = _summarize_vals(pcts)
            s_obj["netOdMean"] = float(np.mean(raw_net))
            matrix[g["id"]][tp_label] = s_obj
            stat_groups.append({"groupId": g["id"], "name": g["name"], "values": pcts})
        timepoints = [tp_label]
        if len(stat_groups) >= 2 and all(len(g["values"]) >= 2 for g in stat_groups):
            try:
                if len(stat_groups) == 2:
                    t_res = ttest(stat_groups[0]["values"], stat_groups[1]["values"], equal_var=False)
                    quick_stats = {"method": "Welch t-test", "pValue": t_res["pValue"], "statistic": t_res["t"]}
                else:
                    a_res, comps = one_way(stat_groups, "dunnett" if len(stat_groups) >= 3 else "holm", eff_ctrl_key)
                    quick_stats = {"method": "One-way ANOVA", "pValue": a_res["pValue"], "fValue": a_res.get("F"), "comparisons": len(comps)}
            except Exception:
                quick_stats = None

    elif mode == "ic50":
        unit = "%"
        # Compute viability % per plate independently, then pool replicate wells by dose group
        pooled_by_gid: dict[str, list[float]] = {g["id"]: [] for g in active_groups}
        for _src, _tp, net_map, _bmean, _bn in per_source_net:
            ctrl_vals = net_map.get(eff_ctrl_key) or []
            ctrl_mean = float(np.mean(ctrl_vals)) if ctrl_vals else 0.0
            if ctrl_mean <= 0:
                continue
            for g in active_groups:
                for v in net_map.get(g["id"]) or []:
                    pooled_by_gid[g["id"]].append(float(v / ctrl_mean * 100.0))
        xs_fit: list[float] = []
        ys_fit: list[float] = []
        for g in active_groups:
            vals = pooled_by_gid.get(g["id"]) or []
            if not vals:
                continue
            s_obj = _summarize_vals(vals)
            s_obj["dose"] = g.get("dose")
            matrix[g["id"]]["IC50"] = s_obj
            d = _to_float(g.get("dose"))
            if d is not None and d > 0:
                for yv in vals:
                    xs_fit.append(d)
                    ys_fit.append(yv)
        timepoints = ["IC50"]
        ic50_fit = _fit_4pl_scipy(xs_fit, ys_fit)
        if ic50_fit is None:
            all_warnings.append("4PL IC50 拟合需要至少 4 个正浓度梯度（可在分组栏填写各组浓度）")

    else:
        # Proliferation across all timepoints
        unit = "OD450" if metric == "net_od" else ("Fold (vs 0h)" if metric == "fold_0h" else "%")
        # Baseline t0 net OD mean per group for fold_0h
        t0_net_map = per_source_net[0][2] if per_source_net else {}
        t0_means = {
            gid: (float(np.mean(vals)) if vals else 0.0)
            for gid, vals in t0_net_map.items()
        }
        for _src, tp_label, net_map, _bmean, _bn in per_source_net:
            ctrl_vals = net_map.get(eff_ctrl_key) or []
            ctrl_mean = float(np.mean(ctrl_vals)) if ctrl_vals else 0.0
            for g in active_groups:
                raw_net = net_map.get(g["id"]) or []
                if not raw_net:
                    continue
                if metric == "fold_0h":
                    base = t0_means.get(g["id"], 0.0)
                    transformed = [float(v / base) for v in raw_net] if base > 0 else [0.0 for _ in raw_net]
                elif metric == "viability_pct":
                    transformed = [float(v / ctrl_mean * 100.0) for v in raw_net] if ctrl_mean > 0 else [0.0 for _ in raw_net]
                else:
                    transformed = list(raw_net)
                s_obj = _summarize_vals(transformed)
                s_obj["netOdMean"] = float(np.mean(raw_net))
                matrix[g["id"]][tp_label] = s_obj

        # Quick final-timepoint group comparison preview
        if per_source_net:
            last_tp = timepoints[-1]
            last_groups = [
                {"groupId": g["id"], "name": g["name"], "values": matrix[g["id"]][last_tp]["values"]}
                for g in active_groups
                if last_tp in matrix[g["id"]] and len(matrix[g["id"]][last_tp]["values"]) >= 2
            ]
            if len(last_groups) >= 2:
                try:
                    if len(last_groups) == 2:
                        t_res = ttest(last_groups[0]["values"], last_groups[1]["values"], equal_var=False)
                        quick_stats = {"method": f"终末点 ({last_tp}) Welch t-test", "pValue": t_res["pValue"], "statistic": t_res["t"]}
                    else:
                        a_res, comps = one_way(last_groups, "holm", eff_ctrl_key)
                        quick_stats = {"method": f"终末点 ({last_tp}) One-way ANOVA", "pValue": a_res["pValue"], "fValue": a_res.get("F"), "comparisons": len(comps)}
                except Exception:
                    quick_stats = None

    return {
        "ok": True,
        "ready": True,
        "mode": mode,
        "metric": metric,
        "unit": unit,
        "controlGroupId": eff_ctrl_key,
        "warnings": all_warnings,
        "plateSummaries": plate_summaries,
        "groups": [{"id": g["id"], "name": g["name"], "role": g.get("role"), "color": g.get("color"), "dose": g.get("dose")} for g in active_groups],
        "timepoints": timepoints,
        "matrix": matrix,
        "stats": quick_stats,
        "ic50Fit": ic50_fit,
        "engineProvenance": provenance,
    }


def build_cck8_prism_payload(session: dict[str, Any], computed: dict[str, Any], table_name: str | None = None,
                             table_kind: str = "auto", chart_style: str | None = None) -> dict[str, Any]:
    """Convert computed CCK-8 results into Prism table creation + cells + recommended analysis + graph style."""
    if not computed.get("ready"):
        raise ValueError("cck8_not_ready · 请先导入酶标仪数据并分配孔位后再生成 Prism 表图")
    mode = computed["mode"]
    metric = computed["metric"]
    unit = computed.get("unit") or ""
    groups = computed["groups"]
    timepoints = computed["timepoints"]
    matrix = computed["matrix"]

    if mode == "viability":
        tp = timepoints[0]
        col_groups = [g for g in groups if tp in matrix.get(g["id"], {}) and matrix[g["id"]][tp]["values"]]
        if not col_groups:
            raise ValueError("cck8_no_values · 当前条件下无有效细胞活力数值")
        name = table_name or f"CCK-8 细胞活力 · {tp}"
        edits_by_col = [matrix[g["id"]][tp]["values"] for g in col_groups]
        test = "ttest_welch" if len(col_groups) == 2 else "one_way_anova"
        return {
            "kind": "column",
            "name": name,
            "unit": "%",
            "groups": [{"name": g["name"]} for g in col_groups],
            "columnValues": edits_by_col,
            "rowLabels": {},
            "recommendedTest": test if all(len(v) >= 2 for v in edits_by_col) and len(col_groups) >= 2 else None,
            "analysisParams": {},
            "graphStyle": {"chartType": "bar_scatter", "yLabel": "Cell Viability (% of Control)", "title": name},
        }

    if mode == "ic50":
        dose_groups = [
            g for g in groups
            if _to_float(g.get("dose")) is not None and float(g["dose"]) > 0
            and "IC50" in matrix.get(g["id"], {}) and matrix[g["id"]]["IC50"]["values"]
        ]
        if len(dose_groups) < 4:
            raise ValueError("cck8_ic50_insufficient_doses · 4PL IC50 曲线至少需要 4 个正浓度梯度组")
        dose_groups.sort(key=lambda g: float(g["dose"]))
        max_reps = max(len(matrix[g["id"]]["IC50"]["values"]) for g in dose_groups)
        name = table_name or "CCK-8 药物浓度梯度 IC50"
        x_vals = [float(g["dose"]) for g in dose_groups]
        y_series = []
        if max_reps == 1:
            y_series.append({"name": "Cell Viability (%)", "values": [matrix[g["id"]]["IC50"]["values"][0] for g in dose_groups]})
        else:
            # Put all replicate values as repeated rows (standard XY replicate layout for Prism 4PL)
            x_expanded: list[float] = []
            y_expanded: list[float] = []
            for g in dose_groups:
                d = float(g["dose"])
                for v in matrix[g["id"]]["IC50"]["values"]:
                    x_expanded.append(d)
                    y_expanded.append(float(v))
            x_vals = x_expanded
            y_series.append({"name": "Cell Viability (%)", "values": y_expanded})
        return {
            "kind": "xy",
            "name": name,
            "unit": "%",
            "xTitle": "Concentration",
            "xValues": x_vals,
            "ySeries": y_series,
            "recommendedTest": "four_pl",
            "analysisParams": {"logX": True},
            "graphStyle": {"chartType": "xy_line_fit", "xLabel": "Concentration", "yLabel": "Cell Viability (%)", "title": name},
        }

    # Proliferation (multi-timepoint)
    metric_zh = {"net_od": "净 OD450", "fold_0h": "相对 0h 倍数", "viability_pct": "细胞活力 %"}.get(metric, metric)
    y_label = {"net_od": "Net Absorbance (OD450)", "fold_0h": "Relative Proliferation (Fold vs 0h)", "viability_pct": "Cell Viability (%)"}.get(metric, unit)
    name = table_name or f"CCK-8 细胞增殖 · {metric_zh}"

    # Check if user explicitly asked for xy
    if table_kind == "xy":
        x_nums = []
        for idx, tp in enumerate(timepoints):
            m = re.search(r"(\d+(?:\.\d+)?)", tp)
            x_nums.append(float(m.group(1)) if m else float(idx))
        y_series = []
        for g in groups:
            vals = [matrix[g["id"]][tp]["mean"] if tp in matrix[g["id"]] else None for tp in timepoints]
            y_series.append({"name": g["name"], "values": vals})
        return {
            "kind": "xy",
            "name": name,
            "unit": unit,
            "xTitle": "Time",
            "xValues": x_nums,
            "ySeries": y_series,
            "recommendedTest": None,
            "analysisParams": {},
            "graphStyle": {"chartType": "xy_line_fit", "xLabel": "Time", "yLabel": y_label, "title": name},
        }

    # Default grouped table preserving every single replicate well across all timepoints!
    max_subs_by_group = {
        g["id"]: max((len(matrix[g["id"]][tp]["values"]) for tp in timepoints if tp in matrix[g["id"]]), default=1)
        for g in groups
    }
    grp_defs = [
        {"name": g["name"], "subcolumns": [f"Rep {i + 1}" for i in range(max_subs_by_group[g["id"]])]}
        for g in groups
    ]
    row_labels = {str(i + 1): tp for i, tp in enumerate(timepoints)}
    # cell_matrix[group_idx][sub_idx][row_1based] = value
    grouped_cells: list[list[dict[int, float]]] = []
    for g in groups:
        sub_count = max_subs_by_group[g["id"]]
        subs = [{} for _ in range(sub_count)]
        for r_idx, tp in enumerate(timepoints, 1):
            vals = matrix.get(g["id"], {}).get(tp, {}).get("values") or []
            for s_idx, v in enumerate(vals):
                if s_idx < sub_count:
                    subs[s_idx][r_idx] = float(v)
        grouped_cells.append(subs)
    # Determine if balanced >=2 reps for two_way_anova
    can_two_way = (
        len(groups) >= 2 and len(timepoints) >= 2
        and all(len(matrix.get(g["id"], {}).get(tp, {}).get("values") or []) >= 2 for g in groups for tp in timepoints)
    )
    eff_chart_style = str(chart_style or session.get("chartStyle") or "line").strip().lower()
    use_line = eff_chart_style == "line" and len(timepoints) >= 2
    graph_style = (
        {
            "chartType": "grouped_line",
            "xLabel": "Time",
            "yLabel": y_label,
            "title": name,
            "errorBars": "sd",
            "errorBarDirection": "both",
            "legendOn": True,
        }
        if use_line
        else {"chartType": "grouped_bar_scatter", "xLabel": "", "yLabel": y_label, "title": name}
    )
    return {
        "kind": "grouped",
        "name": name,
        "unit": unit,
        "groups": grp_defs,
        "groupedCells": grouped_cells,
        "rowLabels": row_labels,
        "recommendedTest": "two_way_anova" if can_two_way else None,
        "analysisParams": {},
        "graphStyle": graph_style,
    }


def merge_spreadsheets_for_prism(parsed_sources: list[dict[str, Any]], strategy: str = "separate",
                                 base_name: str | None = None) -> list[dict[str, Any]]:
    """Build one or more Prism table payloads from 1..N parsed Excel/CSV/TSV files.

    Strategies:
      - 'timepoint_merge': merge multiple files/sheets by timepoint/batch into ONE Prism Grouped table.
      - 'row_append': vertically append rows with matching headers into ONE Prism Column table.
      - 'separate': create ONE Prism table per file/sheet.
    """
    if not parsed_sources:
        raise ValueError("no_spreadsheet_sources · 请先选择至少 1 个 Excel / CSV 文件")

    # Flatten each source to (label, timepoint, headers, rows, numeric_cols)
    entries: list[dict[str, Any]] = []
    for idx, src in enumerate(parsed_sources):
        sheet = _active_sheet_of(src)
        if not sheet:
            continue
        tab = sheet.get("table") or {}
        headers = tab.get("headers") or []
        rows = tab.get("rows") or []
        num_cols = list(tab.get("numericCols") or [])
        # If it's a plate96 without explicit table columns, synthesize A..H / Col1..12 table cleanly
        if not rows and sheet.get("plate96"):
            mat = sheet["plate96"]["grid96"]
            headers = [f"Col {c}" for c in PLATE_COLS]
            rows = mat
            num_cols = list(range(12))
        if not headers or not rows:
            continue
        tp = str(src.get("timepoint") or "").strip() or Path(src.get("filename") or f"File{idx + 1}").stem
        entries.append({
            "filename": src.get("filename") or f"File {idx + 1}",
            "stem": Path(src.get("filename") or f"File{idx + 1}").stem,
            "sheet": sheet.get("name") or "Sheet1",
            "timepoint": tp,
            "headers": headers,
            "rows": rows,
            "numericCols": num_cols,
        })

    if not entries:
        raise ValueError("empty_spreadsheets · 所选表格中未检测到有效数值数据")

    if strategy == "timepoint_merge":
        entries.sort(key=lambda e: timepoint_sort_key(e["timepoint"], 0))
        # Union of numeric column headers preserving first-seen order
        group_names: list[str] = []
        for e in entries:
            for ci in e["numericCols"]:
                h = e["headers"][ci]
                if h not in group_names:
                    group_names.append(h)
        if not group_names:
            raise ValueError("no_numeric_columns · 未找到可合并的数值列")
        # Gather per (group_name, entry_idx) numeric values
        vals_grid: dict[str, list[list[float]]] = {g: [] for g in group_names}
        for e in entries:
            h_to_idx = {h: ci for ci, h in enumerate(e["headers"])}
            for g in group_names:
                ci = h_to_idx.get(g)
                if ci is None:
                    vals_grid[g].append([])
                else:
                    vals = [float(r[ci]) for r in e["rows"] if ci < len(r) and isinstance(r[ci], (int, float))]
                    vals_grid[g].append(vals)
        max_subs = {g: max((len(v) for v in vals_grid[g]), default=1) or 1 for g in group_names}
        grp_defs = [{"name": g, "subcolumns": [f"Rep {i + 1}" for i in range(max_subs[g])]} for g in group_names]
        row_labels = {str(i + 1): e["timepoint"] for i, e in enumerate(entries)}
        grouped_cells: list[list[dict[int, float]]] = []
        for g in group_names:
            subs = [{} for _ in range(max_subs[g])]
            for r_idx, vals in enumerate(vals_grid[g], 1):
                for s_idx, v in enumerate(vals):
                    if s_idx < max_subs[g]:
                        subs[s_idx][r_idx] = v
            grouped_cells.append(subs)
        name = base_name or f"多源合并 · {len(entries)} 个时间点/批次"
        can_two_way = (
            len(group_names) >= 2 and len(entries) >= 2
            and all(len(v) >= 2 for g in group_names for v in vals_grid[g])
        )
        return [{
            "kind": "grouped",
            "name": name,
            "unit": "",
            "groups": grp_defs,
            "groupedCells": grouped_cells,
            "rowLabels": row_labels,
            "recommendedTest": "two_way_anova" if can_two_way else None,
            "analysisParams": {},
            "graphStyle": {"chartType": "grouped_bar_scatter", "title": name},
        }]

    if strategy == "row_append":
        group_names = []
        for e in entries:
            for ci in e["numericCols"]:
                h = e["headers"][ci]
                if h not in group_names:
                    group_names.append(h)
        if not group_names:
            raise ValueError("no_numeric_columns · 未找到可追加的数值列")
        col_vals: list[list[float]] = [[] for _ in group_names]
        for e in entries:
            h_to_idx = {h: ci for ci, h in enumerate(e["headers"])}
            for gi, g in enumerate(group_names):
                ci = h_to_idx.get(g)
                if ci is None:
                    continue
                for r in e["rows"]:
                    if ci < len(r) and isinstance(r[ci], (int, float)):
                        col_vals[gi].append(float(r[ci]))
        name = base_name or f"纵向合并 · {len(entries)} 份表格"
        test = None
        if len(group_names) == 2 and all(len(v) >= 2 for v in col_vals):
            test = "ttest_welch"
        elif len(group_names) >= 3 and all(len(v) >= 2 for v in col_vals):
            test = "one_way_anova"
        return [{
            "kind": "column",
            "name": name,
            "unit": "",
            "groups": [{"name": g} for g in group_names],
            "columnValues": col_vals,
            "rowLabels": {},
            "recommendedTest": test,
            "analysisParams": {},
            "graphStyle": {"chartType": "bar_scatter", "title": name},
        }]

    # Default: 'separate' — one table per file/sheet
    payloads: list[dict[str, Any]] = []
    for e in entries:
        num_cols = e["numericCols"]
        if not num_cols:
            continue
        col_names = [e["headers"][ci] for ci in num_cols]
        col_vals = [
            [float(r[ci]) for r in e["rows"] if ci < len(r) and isinstance(r[ci], (int, float))]
            for ci in num_cols
        ]
        name = e["stem"] if len(entries) > 1 else (base_name or e["stem"])
        test = None
        if len(col_names) == 2 and all(len(v) >= 2 for v in col_vals):
            test = "ttest_welch"
        elif len(col_names) >= 3 and all(len(v) >= 2 for v in col_vals):
            test = "one_way_anova"
        payloads.append({
            "kind": "column",
            "name": name,
            "unit": "",
            "groups": [{"name": g} for g in col_names],
            "columnValues": col_vals,
            "rowLabels": {},
            "recommendedTest": test,
            "analysisParams": {},
            "graphStyle": {"chartType": "bar_scatter", "title": name},
        })
    if not payloads:
        raise ValueError("no_numeric_columns · 未找到有效数值列")
    return payloads


def write_xlsx_sheets(path: Path, sheets: dict[str, list[list[Any]]]) -> Path:
    """Create a standard .xlsx workbook using openpyxl (used by tests & exporters)."""
    if openpyxl is None:
        raise RuntimeError("openpyxl is required to write xlsx workbooks")
    wb = openpyxl.Workbook()
    first = True
    for name, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet(title=name)
        ws.title = name
        first = False
        for row in rows:
            ws.append(list(row))
    wb.save(str(path))
    return path
