"""Multi-source Excel/CSV/TSV parser and CCK-8 authoritative computation engine.

All parsing uses openpyxl (paired formula and value streams) and stdlib csv;
all statistics and 4PL IC50 curve fitting use NumPy / SciPy via authoritative libraries.
Source files are always treated as read-only inputs.
"""
from __future__ import annotations

import csv
import datetime
import hashlib
from contextlib import closing
from itertools import zip_longest
import math
import re
import secrets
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


SUPPORTED_DATA_EXTS = (".xlsx", ".xlsm", ".csv", ".tsv", ".txt")
CCK8_SESSION_SCHEMA_VERSION = 1
MAX_ROWS = 100_000
MAX_COLS = 512
MAX_CELLS = 256_000
TRUNCATION_WARNING_TEXT = ("数据已截断，禁止分析。单表上限为 100000 行、512 列，"
                           "且矩形区域最多 256000 格（例如 4000 行 × 64 列），请分表后重导。")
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


_EU_DECIMAL_RE = re.compile(r"^[+-]?\d+,\d+$")
_US_THOUSANDS_RE = re.compile(r"^[+-]?[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?$")
_EU_THOUSANDS_RE = re.compile(r"^[+-]?[1-9]\d{0,2}(?:\.\d{3})+,\d+$")
_AMBIGUOUS_SINGLE_COMMA_RE = re.compile(r"^[+-]?[1-9]\d{0,2},\d{3}$")


def _to_float(val: Any, european_decimal: bool = False) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = str(val).strip()
    if not s or s.lower() in ("nan", "na", "n/a", "null", "none", "-", "—", "#div/0!", "#value!", "#n/a", "ovrflw"):
        return None
    if s.endswith("%"):
        s = s[:-1].strip()
        if not s:
            return None
    if "," in s:
        if "." in s:
            if _EU_THOUSANDS_RE.fullmatch(s):
                s_clean = s.replace(".", "").replace(",", ".")
            elif _US_THOUSANDS_RE.fullmatch(s):
                s_clean = s.replace(",", "")
            else:
                return None
        elif _EU_DECIMAL_RE.fullmatch(s):
            if european_decimal:
                s_clean = s.replace(",", ".")
            elif _AMBIGUOUS_SINGLE_COMMA_RE.fullmatch(s):
                # e.g. '1,500' in non-European context: treat as thousands separator
                s_clean = s.replace(",", "")
            else:
                # e.g. '0,123', '1,5', '12,34', '1,2345' — unambiguously European decimal
                s_clean = s.replace(",", ".")
        elif _US_THOUSANDS_RE.fullmatch(s):
            s_clean = s.replace(",", "")
        else:
            return None
    else:
        s_clean = s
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

    Scores candidates across BOTH filename and sheet_name by priority tier:
    bracketed culture timepoint ('（24h）') > standard culture timepoint ('24h/48h/72h/Day N')
    > bracketed short duration > bare short duration ('1.5h').
    Within the same tier, sheet_name takes precedence over filename.
    """
    scored: list[tuple[int, int, int, str]] = []
    for src_rank, candidate in enumerate((sheet_name, Path(filename or "").stem)):
        txt = str(candidate or "").strip()
        if not txt:
            continue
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
            scored.append((tier, src_rank, idx, label))
    if scored:
        scored.sort(key=lambda item: (item[0], item[1], item[2]))
        return scored[0][3]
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


def _digest_file(path):
    if path.stat().st_size > 50 * 1024 * 1024:
        raise ValueError("文件超过 50 MB 上限")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 18), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _bounded_grid(stream, max_rows, max_cols):
    # Continue scanning beyond the allocation limit to report the true extent.
    rows, height, width = [], 0, 0
    truncated = False
    for i, row in enumerate(stream, 1):
        end = len(row)
        while end and (row[end-1] is None or not str(row[end-1]).strip()):
            end -= 1
        if not end:
            continue
        height, width = i, max(width, end)
        if height > max_rows or width > max_cols or height * width > MAX_CELLS:
            truncated = True
            continue
        rows.extend([] for _ in range(i-1-len(rows)))
        rows.append(list(row[:end]))
    return rows, dict(originalRows=height, originalCols=width, truncated=truncated)


def _read_xlsx_sheets(path, max_rows=MAX_ROWS, max_cols=MAX_COLS, only_sheet=None):
    if openpyxl is None:
        raise ValueError("需要 openpyxl，已阻止分析")
    with zipfile.ZipFile(path) as archive:
        if sum(x.file_size for x in archive.infolist()) > 128 * 1024**2:
            raise ValueError("工作簿展开后超过 128 MB，已阻止分析")
    out = []
    with closing(openpyxl.load_workbook(path, read_only=True, data_only=True)) as values, \
         closing(openpyxl.load_workbook(path, read_only=True, data_only=False)) as formulas:
        total = 0
        for name in values.sheetnames:
            if only_sheet is not None and name != only_sheet:
                continue
            ws, fs = values[name], formulas[name]
            ws.reset_dimensions()
            fs.reset_dimensions()
            missing = []
            missing_count = 0
            def paired_rows():
                nonlocal missing_count
                for row, raw in zip_longest(ws.iter_rows(values_only=True), fs.iter_rows()):
                    if row is None or raw is None or len(row) != len(raw):
                        raise ValueError(f"工作表「{name}」的公式与数据范围不一致")
                    vals = list(row)
                    for j, cell in enumerate(raw):
                        if cell.data_type == "f" and (row[j] is None or row[j] in openpyxl.cell.cell.ERROR_CODES):
                            missing_count += 1
                            if len(missing) < 32:
                                missing.append(cell.coordinate)
                            vals[j] = cell.value  # preserve extent even for formula-only rows
                    yield vals
            rows, meta = _bounded_grid(paired_rows(), max_rows, max_cols)
            total += len(rows) * max(map(len, rows), default=0)
            if total > 1_000_000:
                raise ValueError("工作簿总区域超过 100 万格，请拆分后重导")
            if missing:
                meta["formulaMissing"] = missing_count
                meta["unavailable"] = (f"工作表「{name}」有 {missing_count} 个公式缺少计算缓存（"
                                       + "、".join(missing[:32]) + (" 等" if missing_count>32 else "")
                                       + "）。已阻止分析，请用 Excel/WPS 重新计算并保存计算值后重导。")
            out.append((name, rows, meta))
    return out, f"openpyxl {OPENPYXL_VERSION}"


def _read_delimited_sheet(path, max_rows=MAX_ROWS, max_cols=MAX_COLS):
    for enc in ("utf-8-sig", "gb18030"):
        try:
            with path.open("r", encoding=enc, newline="") as stream:
                lines = [s for s in stream.read(65536).splitlines() if s.strip()][:25]
                sample = "\n".join(lines)
                delim = ","
                if path.suffix.lower() == ".tsv" or sample.count("\t") > sample.count(","):
                    delim = "\t"
                elif lines and sample.count(";") >= len(lines):
                    delim = ";"
                else:
                    try:
                        delim = csv.Sniffer().sniff(sample, delimiters=",\t;").delimiter
                    except csv.Error:
                        pass
                stream.seek(0)
                rows, meta = _bounded_grid(csv.reader(stream, delimiter=delim, strict=True), max_rows, max_cols)
                meta["europeanDecimal"] = delim == ";"
                return [(path.stem or "Sheet1", rows, meta)], f"csv(delim={repr(delim)})"
        except UnicodeDecodeError:
            continue
    raise ValueError("文件编码损坏或无法识别，请另存为 UTF-8")


def _blocked(source):
    sheet = _active_sheet_of(source) or {}
    for item in (source, sheet):
        if item.get("unavailable"):
            return str(item["unavailable"])
        if item.get("truncated"):
            return TRUNCATION_WARNING_TEXT
    return None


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
    # Guard against wide tabular headers like Col0..Col63 where Col1..Col12 is merely a slice of a larger sequence.
    _col_seq_re = re.compile(r"^(?:col(?:umn)?\s*|c)?0?(\d{1,3})$", re.I)
    def _parse_any_col_num(val: Any) -> int | None:
        if val is None or isinstance(val, bool):
            return None
        if isinstance(val, (int, float)):
            return int(val) if float(val).is_integer() else None
        m = _col_seq_re.fullmatch(str(val).strip())
        return int(m.group(1)) if m else None

    for r in range(max(0, n_rows - 1)):
        row_non_empty = sum(1 for v in grid[r] if v is not None and str(v).strip() != "")
        if row_non_empty > 18:
            continue
        for c in range(max(0, max_cols - 11)):
            if all(_parse_col_number(_cell_at(grid, r, c + j)) == j + 1 for j in range(12)):
                # Reject if immediately preceded by 0 or followed by 13 (e.g. Col0..Col63)
                if c > 0 and _parse_any_col_num(_cell_at(grid, r, c - 1)) == 0:
                    continue
                if _parse_any_col_num(_cell_at(grid, r, c + 12)) == 13:
                    continue
                blk = _extract_block(r + 1, c, "labeled_1_12")
                if blk is not None:
                    return blk

    # Strategy 3: Unlabeled 8x12 numeric matrix ONLY when the entire non-empty grid is close to 8x12
    # (<= 14 non-empty rows and <= 16 non-empty cols) so giant numeric tables (e.g. 240x64) are NEVER misclassified.
    non_empty_row_indices = [
        ri for ri, row in enumerate(grid)
        if any(v is not None and str(v).strip() != "" for v in row)
    ]
    max_non_empty_cols = 0
    for ri in non_empty_row_indices:
        row = grid[ri]
        last_c = 0
        for ci, v in enumerate(row):
            if v is not None and str(v).strip() != "":
                last_c = ci + 1
        if last_c > max_non_empty_cols:
            max_non_empty_cols = last_c
    if 8 <= len(non_empty_row_indices) <= 14 and 12 <= max_non_empty_cols <= 16:
        best: tuple[int, int, int] | None = None
        for r in range(n_rows - 7):
            for c in range(max_non_empty_cols - 11):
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


def parse_tabular(grid: list[list[Any]], european_decimal: bool = False) -> dict[str, Any]:
    """Parse a standard tabular sheet (skipping metadata title lines)."""
    non_empty = [(idx, row) for idx, row in enumerate(grid) if any(v is not None and str(v).strip() != "" for v in row)]
    if not non_empty:
        return {"headers": [], "rows": [], "rowCount": 0, "colCount": 0, "numericCols": []}
    # Auto-detect European decimal style if not explicitly set (e.g. cells like '0,123' or '1,5')
    if not european_decimal:
        for _ridx, row in non_empty[:50]:
            for v in row:
                if isinstance(v, str):
                    sv = v.strip().rstrip("%").strip()
                    if _EU_DECIMAL_RE.fullmatch(sv) and not _AMBIGUOUS_SINGLE_COMMA_RE.fullmatch(sv):
                        european_decimal = True
                        break
            if european_decimal:
                break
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
    all_numeric_first = bool(first_non_empty) and all(_to_float(v, european_decimal=european_decimal) is not None for v in first_non_empty)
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
                f = _to_float(v, european_decimal=european_decimal)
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


def _sheet_summary(sh: dict[str, Any]) -> dict[str, Any]:
    """Return lightweight metadata for a non-active sheet (zero giant 2D row cloning)."""
    tab = sh.get("table") or {}
    plate = sh.get("plate96") or {}
    return {
        "name": sh.get("name"),
        "detectedKind": sh.get("detectedKind", "table"),
        "inferredTimepoint": sh.get("inferredTimepoint", ""),
        "rawRowCount": int(sh.get("rawRowCount") or tab.get("rowCount") or 0),
        "rowCount": int(sh.get("rowCount") if sh.get("rowCount") is not None else tab.get("rowCount", 0)),
        "colCount": int(sh.get("colCount") if sh.get("colCount") is not None else tab.get("colCount", 0)),
        "validWellCount": int(sh.get("validWellCount") if sh.get("validWellCount") is not None else plate.get("validWellCount", 0)),
        "fullRowCount": int(sh.get("fullRowCount") if sh.get("fullRowCount") is not None else (sh.get("rowCount") if sh.get("rowCount") is not None else tab.get("rowCount", 0))),
        "unavailable": sh.get("unavailable"), "formulaMissing": sh.get("formulaMissing", 0),
        "truncated": bool(sh.get("truncated", False)),
        "originalRows": sh.get("originalRows"),
        "originalCols": sh.get("originalCols"),
        "warnings": list(sh.get("warnings") or []),
        "summaryOnly": True,
    }


def _sheet_needs_hydration(sh: dict[str, Any] | None) -> bool:
    """Return True if a sheet is missing full rows (summaryOnly, rowsPreviewOnly, or len(rows) < rowCount)."""
    if sh is None or sh.get("summaryOnly"):
        return True
    tab = sh.get("table")
    if isinstance(tab, dict):
        if tab.get("rowsPreviewOnly"):
            return True
        raw_rows = tab.get("rows") or []
        declared = max(
            int(tab.get("fullRowCount") or 0),
            int(tab.get("rowCount") or 0),
            int(sh.get("fullRowCount") or 0),
            int(sh.get("rowCount") or 0),
        )
        if declared > len(raw_rows):
            return True
    else:
        if sh.get("detectedKind") != "plate96" or not sh.get("plate96"):
            return True
    return False


def compact_source_for_ipc(source: dict[str, Any], preview_rows: int = 40) -> dict[str, Any]:
    """Build a lightweight UI-ready representation of a source for JSONL IPC / session persistence.

    - Non-active sheets retain only compact metadata (no 2D rows).
    - Active sheet retains plate96 (<= 96 wells) and at most `preview_rows` tabular rows.
    - Idempotent: NEVER clears `rowsPreviewOnly` when called repeatedly if `rowsPreviewOnly` was
      already True OR `rowCount` / `fullRowCount` exceeds the stored preview row count!
    """
    active_name = source.get("activeSheet")
    sheets = source.get("sheets") or []
    compact_sheets: list[dict[str, Any]] = []
    for sh in sheets:
        if sh.get("name") != active_name:
            compact_sheets.append(_sheet_summary(sh))
            continue
        if sh.get("summaryOnly"):
            compact_sheets.append(dict(sh))
            continue
        tab = sh.get("table") or {}
        raw_rows = tab.get("rows") or []
        full_row_count = max(
            len(raw_rows),
            int(tab.get("fullRowCount") or 0),
            int(tab.get("rowCount") or 0),
            int(sh.get("fullRowCount") or 0),
            int(sh.get("rowCount") or 0),
        )
        stored_rows = raw_rows[:preview_rows] if len(raw_rows) > preview_rows else list(raw_rows)
        is_preview = (
            bool(tab.get("rowsPreviewOnly", False))
            or len(raw_rows) > preview_rows
            or full_row_count > len(stored_rows)
        )
        compact_tab = {
            "headers": list(tab.get("headers") or []),
            "rows": stored_rows,
            "rowCount": full_row_count,
            "fullRowCount": full_row_count,
            "colCount": int(tab.get("colCount", len(tab.get("headers") or []))),
            "numericCols": list(tab.get("numericCols") or []),
        }
        if is_preview:
            compact_tab["rowsPreviewOnly"] = True
        compact_sheets.append({
            "name": sh.get("name"),
            "detectedKind": sh.get("detectedKind", "table"),
            "plate96": sh.get("plate96"),
            "table": compact_tab,
            "inferredTimepoint": sh.get("inferredTimepoint", ""),
            "rawRowCount": int(sh.get("rawRowCount") or full_row_count),
            "rowCount": full_row_count,
            "fullRowCount": full_row_count,
            "colCount": compact_tab["colCount"],
            "validWellCount": int((sh.get("plate96") or {}).get("validWellCount", 0)),
            "unavailable": sh.get("unavailable"), "formulaMissing": sh.get("formulaMissing", 0),
            "truncated": bool(sh.get("truncated", False)),
            "originalRows": sh.get("originalRows"),
            "originalCols": sh.get("originalCols"),
            "warnings": list(sh.get("warnings") or []),
        })
    out = dict(source)
    if out.get("sha256") and not out.get("sourceSha256"):
        out["sourceSha256"] = out["sha256"]
    elif out.get("sourceSha256") and not out.get("sha256"):
        out["sha256"] = out["sourceSha256"]
    out["sheets"] = compact_sheets
    return out


def compact_computed_for_ipc(computed: dict[str, Any], max_cell_values: int = 32) -> dict[str, Any]:
    """Keep full authoritative statistics (n, mean, sd, sem, lastValue) while omitting huge per-cell
    raw value arrays (> max_cell_values) from JSONL IPC responses to keep giant multi-sheet payloads < 2 MiB."""
    if not isinstance(computed, dict):
        return computed
    matrix = computed.get("matrix")
    if not isinstance(matrix, dict):
        return computed
    compact_matrix: dict[str, dict[str, dict[str, Any]]] = {}
    for gid, tp_map in matrix.items():
        if not isinstance(tp_map, dict):
            compact_matrix[gid] = tp_map
            continue
        new_tp_map: dict[str, dict[str, Any]] = {}
        for tp, cell in tp_map.items():
            if isinstance(cell, dict) and isinstance(cell.get("values"), list) and len(cell["values"]) > max_cell_values:
                vals = cell["values"]
                c_copy = dict(cell)
                c_copy["firstValue"] = vals[0]
                c_copy["lastValue"] = vals[-1]
                c_copy["valuesOmitted"] = True
                del c_copy["values"]
                new_tp_map[tp] = c_copy
            else:
                new_tp_map[tp] = cell
        compact_matrix[gid] = new_tp_map
    out = dict(computed)
    out["matrix"] = compact_matrix
    return out


def hydrate_source_sheet(source: dict[str, Any], project_root: Path | None, sheet_name: str | None = None,
                         _wb_cache: dict[tuple[str, str], dict[str, tuple[list[list[Any]], dict[str, Any]]]] | None = None) -> dict[str, Any]:
    """Load full sheet data on demand from the saved file under `project_root / relPath` when compacted.

    FAIL CLOSED: If the active/target sheet is a preview or summary subset (`rowsPreviewOnly`,
    `summaryOnly`, or `len(rows) < rowCount`), reloading from disk MUST succeed (with SHA-256
    verification when present). Any missing file, path traversal, digest mismatch, missing sheet,
    or parse error raises `ValueError('source_reload_failed · ...')` instead of silently computing
    on a truncated 40-row preview!
    """
    target_name = sheet_name or source.get("activeSheet")
    sheets = source.get("sheets") or []
    match = next((s for s in sheets if s.get("name") == target_name), sheets[0] if sheets else None)
    if _blocked(source):
        return source
    if not _sheet_needs_hydration(match) and not (project_root and source.get("relPath")):
        return source

    fname = str(source.get("filename") or source.get("relPath") or source.get("sourceId") or "unknown")
    if project_root is None:
        raise ValueError(f"source_reload_failed · 无法回读完整数据（缺少项目路径）：{fname}，已拒绝基于预览子集继续计算")
    rel = str(source.get("relPath") or "").strip()
    if not rel:
        raise ValueError(f"source_reload_failed · 源文件路径缺失（{fname}），已拒绝基于预览子集继续计算")
    root_resolved = Path(project_root).resolve()
    disk_path = (root_resolved / rel).resolve()
    if not disk_path.is_relative_to(root_resolved) or not disk_path.is_file():
        raise ValueError(f"source_reload_failed · 原始数据文件缺失或路径无效（{rel}），已拒绝基于预览子集继续计算")

    expected_sha = str(source.get("sourceSha256") or source.get("sha256") or "").strip()
    if not expected_sha or any(source.get(k) not in (None,"",expected_sha) for k in ("sourceSha256","sha256")):
        raise ValueError("source_reload_failed · 缺少完整来源摘要或摘要冲突，请重新导入")
    cache_key = (str(disk_path), expected_sha)
    cached_sheets = _wb_cache.get(cache_key) if _wb_cache is not None else None

    try:
        if cached_sheets is None:
            actual_sha = _digest_file(disk_path)
            if expected_sha and actual_sha != expected_sha:
                raise ValueError(
                    f"source_reload_failed · 原始数据文件 {fname} 摘要已变更（期望 {expected_sha[:12]}，实际 {actual_sha[:12]}），已拒绝基于预览子集计算"
                )
            ext = disk_path.suffix.lower()
            if ext in (".xlsx", ".xlsm"):
                if _wb_cache is not None:
                    raw_sheets_all, _pname = _read_xlsx_sheets(disk_path, only_sheet=None)
                    cached_sheets = {sn: (gr, sm) for sn, gr, sm in raw_sheets_all}
                    _wb_cache[cache_key] = cached_sheets
                else:
                    raw_sheets_one, _pname = _read_xlsx_sheets(disk_path, only_sheet=target_name)
                    cached_sheets = {sn: (gr, sm) for sn, gr, sm in raw_sheets_one}
            elif ext in (".csv", ".tsv", ".txt"):
                raw_sheets_csv, _pname = _read_delimited_sheet(disk_path)
                cached_sheets = {sn: (gr, sm) for sn, gr, sm in raw_sheets_csv}
                if _wb_cache is not None:
                    _wb_cache[cache_key] = cached_sheets
            else:
                raise ValueError(f"source_reload_failed · 不支持的源文件格式（{ext}）：{fname}")

            if actual_sha != _digest_file(disk_path):
                raise ValueError("回读期间文件发生变化")
        if not cached_sheets:
            raise ValueError(f"source_reload_failed · 源文件 {fname} 中未读取到有效工作表")
        if target_name and target_name in cached_sheets:
            s_name = target_name
            grid, s_meta = cached_sheets[target_name]
        elif disk_path.suffix.lower() in (".csv", ".tsv", ".txt"):
            s_name, (grid, s_meta) = next(iter(cached_sheets.items()))
        else:
            raise ValueError(f"source_reload_failed · 源文件 {fname} 中未找到工作表「{target_name}」")

        if match and any(match.get(k) is not None and match[k] != s_meta.get(k) for k in ("originalRows","originalCols")):
            raise ValueError("回读行列数与导入记录不符")
        if s_meta.get("truncated") or s_meta.get("unavailable"):
            raise ValueError(s_meta.get("unavailable") or TRUNCATION_WARNING_TEXT)
        plate = detect_plate96(grid)
        tab = parse_tabular(grid, european_decimal=bool(s_meta.get("europeanDecimal", False)))
        tab["fullRowCount"] = tab["rowCount"]
        if match and any(match.get(k) is not None and match[k] != tab[k] for k in ("rowCount","colCount")):
            raise ValueError("数据行列数与导入记录不符，请重新导入")
        tp = infer_timepoint(source.get("filename") or disk_path.name, s_name)
        warns = [TRUNCATION_WARNING_TEXT] if s_meta.get("truncated") else []
        loaded_sh = {
            "name": s_name,
            "detectedKind": "plate96" if plate is not None else "table",
            "plate96": plate,
            "table": tab,
            "inferredTimepoint": tp,
            "rawRowCount": len(grid),
            "rowCount": tab["rowCount"],
            "fullRowCount": tab["rowCount"],
            "colCount": tab["colCount"],
            "validWellCount": int((plate or {}).get("validWellCount", 0)),
            "truncated": bool(s_meta.get("truncated", False)),
            "originalRows": s_meta.get("originalRows", len(grid)),
            "originalCols": s_meta.get("originalCols", tab["colCount"]),
            "warnings": warns,
        }
        updated_sheets = [
            loaded_sh if s.get("name") == loaded_sh["name"] else _sheet_summary(s)
            for s in sheets
        ]
        if not any(s.get("name") == loaded_sh["name"] for s in updated_sheets):
            updated_sheets.append(loaded_sh)
        hydrated = dict(source)
        hydrated["sheets"] = updated_sheets
        hydrated["activeSheet"] = loaded_sh["name"]
        hydrated["detectedKind"] = loaded_sh["detectedKind"]
        return hydrated
    except ValueError as exc:
        if str(exc).startswith("source_reload_failed"):
            raise
        raise ValueError(f"source_reload_failed · 回读完整数据失败（{fname}）：{exc}") from exc
    except Exception as exc:
        raise ValueError(f"source_reload_failed · 回读完整数据失败（{fname}）：{exc}") from exc


def parse_spreadsheet_file(path: Path, rel_path: str = "", filename: str | None = None) -> dict[str, Any]:
    """Parse an .xlsx/.xlsm/.csv/.tsv/.txt file into structured sheet objects (plate96 + tabular)."""
    p = Path(path)
    fname = filename or p.name
    file_sha = _digest_file(p)
    ext = p.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        raw_sheets, parser_name = _read_xlsx_sheets(p)
        fmt = ext.lstrip(".")
    elif ext in (".csv", ".tsv", ".txt"):
        raw_sheets, parser_name = _read_delimited_sheet(p)
        fmt = ext.lstrip(".")
    else:
        raise ValueError(f"unsupported_spreadsheet_format · 不支持的表格格式：{ext}（请使用 .xlsx / .xlsm / .csv / .tsv）")

    sheets: list[dict[str, Any]] = []
    any_truncated = False
    max_orig_rows = 0
    max_orig_cols = 0
    file_warnings: list[str] = []
    for s_name, grid, s_meta in raw_sheets:
        plate = detect_plate96(grid)
        tab = parse_tabular(grid, european_decimal=bool(s_meta.get("europeanDecimal", False)))
        tab["fullRowCount"] = tab["rowCount"]
        tp = infer_timepoint(fname, s_name)
        is_trunc = bool(s_meta.get("truncated", False))
        orig_r = int(s_meta.get("originalRows", len(grid)))
        orig_c = int(s_meta.get("originalCols", tab["colCount"]))
        sh_warnings = [TRUNCATION_WARNING_TEXT] if is_trunc else []
        if s_meta.get("unavailable"):
            sh_warnings.append(s_meta["unavailable"])
            file_warnings.extend(sh_warnings)
        if is_trunc:
            any_truncated = True
            if TRUNCATION_WARNING_TEXT not in file_warnings:
                file_warnings.append(TRUNCATION_WARNING_TEXT)
        max_orig_rows = max(max_orig_rows, orig_r)
        max_orig_cols = max(max_orig_cols, orig_c)
        sheets.append({
            "name": s_name,
            "detectedKind": "plate96" if plate is not None else "table",
            "plate96": plate,
            "table": tab,
            "inferredTimepoint": tp,
            "rawRowCount": len(grid),
            "rowCount": tab["rowCount"],
            "fullRowCount": tab["rowCount"],
            "colCount": tab["colCount"],
            "validWellCount": int((plate or {}).get("validWellCount", 0)),
            "formulaMissing": s_meta.get("formulaMissing", 0),
            "unavailable": sh_warnings[0] if sh_warnings else None,
            "truncated": is_trunc,
            "originalRows": orig_r,
            "originalCols": orig_c,
            "warnings": sh_warnings,
        })
    if not sheets:
        raise ValueError(f"empty_spreadsheet · 文件 {fname} 中未检测到有效工作表数据")

    # Prefer first plate96 sheet if any exists, else first non-empty sheet
    active_sheet = next((s["name"] for s in sheets if s["detectedKind"] == "plate96"), sheets[0]["name"])
    active_obj = next(s for s in sheets if s["name"] == active_sheet)
    if file_sha != _digest_file(p):
        raise ValueError("导入期间文件发生变化，请重新导入")
    return {
        "sourceId": _uid("src"),
        "filename": fname,
        "relPath": rel_path or fname,
        "sha256": file_sha,
        "sourceSha256": file_sha,
        "bytes": p.stat().st_size,
        "format": fmt,
        "parser": parser_name,
        "importedAt": _now_iso(),
        "sheets": sheets,
        "activeSheet": active_sheet,
        "detectedKind": active_obj["detectedKind"],
        "timepoint": active_obj["inferredTimepoint"] or infer_timepoint(fname, ""),
        "replicateLabel": Path(fname).stem,
        "unavailable": file_warnings[0] if file_warnings else None,
        "truncated": any_truncated,
        "originalRows": max_orig_rows,
        "originalCols": max_orig_cols,
        "warnings": file_warnings,
    }


def expand_multisheet_sources(parsed_source: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand multi-sheet workbooks into one source per non-empty sheet WITHOUT cloning full 2D rows across sources.

    - Multiple 96-well plates -> expand plate sheets.
    - Multiple non-empty data sheets (even WITHOUT timepoint labels!) -> expand every non-empty sheet.
    - Each expanded source keeps full data ONLY for its active sheet; non-active sheets keep compact metadata only.
    """
    sheets = parsed_source.get("sheets") or []
    plate_sheets = [s for s in sheets if s.get("detectedKind") == "plate96"]
    non_empty_sheets = [
        s for s in sheets
        if s.get("detectedKind") == "plate96"
        or (s.get("table", {}).get("rowCount", 0) > 0)
        or (s.get("rowCount", 0) > 0)
    ]
    candidates = plate_sheets if len(plate_sheets) > 1 else (non_empty_sheets if len(non_empty_sheets) > 1 else [])
    if len(candidates) <= 1:
        return [parsed_source]
    all_summaries = [_sheet_summary(s) for s in sheets]
    expanded: list[dict[str, Any]] = []
    for idx, sh in enumerate(candidates):
        tp = sh.get("inferredTimepoint") or ""
        sheet_list = [sh if s.get("name") == sh.get("name") else sm for s, sm in zip(sheets, all_summaries)]
        expanded.append({
            **parsed_source,
            "sourceId": _uid("src"),
            "sheets": sheet_list,
            "activeSheet": sh["name"],
            "detectedKind": sh["detectedKind"],
            "timepoint": tp,
            "replicateLabel": f"{Path(parsed_source['filename']).stem} · {sh['name']}",
            "truncated": bool(sh.get("truncated", parsed_source.get("truncated", False))),
            "originalRows": sh.get("originalRows", parsed_source.get("originalRows")),
            "originalCols": sh.get("originalCols", parsed_source.get("originalCols")),
            "warnings": list(sh.get("warnings") or []),
            "unavailable": sh.get("unavailable"),
            "sheetExpanded": True,
        })
    return expanded


def default_cck8_session() -> dict[str, Any]:
    return {
        "version": 1,
        "mode": "proliferation",
        "metric": "net_od",
        "chartStyle": "line",
        "ic50Timepoint": None,
        "shareLayout": True,
        "activeSourceId": None,
        "sources": [],
        "groups": [dict(g) for g in DEFAULT_CCK8_GROUPS],
        "sharedWells": {},
        "perSourceWells": {},
        "wellSamples": {},
        "independentWells": False,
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


def _fit_4pl_scipy(xs: list[float], ys: list[float]) -> dict[str, Any]:
    """Authoritative SciPy 4PL dose-response fit: Bottom + (Top - Bottom) / (1 + 10^((logIC50 - logX) * HillSlope)).

    Validates response variance, parameter identifiability, covariance finiteness, and dose extrapolation.
    Never fabricates R^2 = 1.0 on flat/constant responses.
    """
    engine_label = f"scipy {VERSIONS.get('scipy', '')} optimize.curve_fit"

    def _fail(reason: str, message: str, n_pts: int) -> dict[str, Any]:
        return {
            "ok": False,
            "reason": reason,
            "message": message,
            "bottom": None,
            "top": None,
            "logIC50": None,
            "ic50": None,
            "hillSlope": None,
            "r2": None,
            "rSquared": None,
            "nPoints": n_pts,
            "extrapolated": False,
            "doseRange": None,
            "engine": engine_label,
        }

    pairs = [(float(x), float(y)) for x, y in zip(xs, ys) if math.isfinite(x) and math.isfinite(y) and x > 0]
    if len(pairs) < 4:
        return _fail("insufficient_doses", "4PL IC50 拟合需要至少 4 个正浓度点", len(pairs))
    logx = np.array([math.log10(x) for x, _ in pairs], dtype=float)
    y = np.array([yv for _, yv in pairs], dtype=float)
    min_dose = float(min(x for x, _ in pairs))
    max_dose = float(max(x for x, _ in pairs))
    if np.unique(logx).size < 4:
        return _fail("insufficient_doses", "4PL IC50 拟合需要至少 4 个不同正浓度梯度", len(pairs))

    y_ptp = float(np.ptp(y))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    if ss_tot <= 1e-12 or y_ptp < 1e-6:
        return _fail("flat_response", "响应曲线平坦（变异接近零），无法识别半效浓度 IC50", len(pairs))

    def model(lx, bottom, top, log_ic50, hill):
        z = np.clip((log_ic50 - lx) * hill, -60.0, 60.0)
        return bottom + (top - bottom) / (1.0 + np.power(10.0, z))

    y_min, y_max = float(np.min(y)), float(np.max(y))
    y_span = max(1.0, y_max - y_min)
    lx_mid = float(np.median(logx))
    order = np.argsort(logx)
    decreasing = float(y[order[-1]]) < float(y[order[0]])
    p0 = [max(0.0, y_min - 0.05 * y_span), y_max + 0.05 * y_span, lx_mid, -1.0 if decreasing else 1.0]
    bounds = (
        [-50.0, max(1.0, y_min), float(np.min(logx)) - 4.0, -10.0],
        [max(50.0, y_max), y_max * 2.0 + 50.0, float(np.max(logx)) + 4.0, 10.0],
    )
    try:
        import warnings as _warnings
        with _warnings.catch_warnings():
            _warnings.simplefilter("ignore", optimize.OptimizeWarning)
            popt, pcov = optimize.curve_fit(model, logx, y, p0=p0, bounds=bounds, maxfev=12000)
        bottom, top, log_ic50, hill = [float(v) for v in popt]
        if (not all(math.isfinite(v) for v in (bottom, top, log_ic50, hill))
                or top <= bottom or not (1e-3 < abs(hill) < 100.0) or not (-300.0 < log_ic50 < 300.0)):
            return _fail("fit_not_converged", "4PL 参数未收敛或不可识别，请检查剂量跨度与平台", len(pairs))
        # When df >= 1 (n >= 5), covariance matrix must be finite and non-negative on diagonal
        if len(pairs) >= 5:
            if pcov is None or not np.isfinite(pcov).all() or np.any(np.diag(pcov) < 0):
                return _fail("unidentifiable_parameters", "4PL 参数协方差不可识别，请增加浓度梯度或重复数", len(pairs))
        pred = model(logx, *popt)
        ss_res = float(np.sum((y - pred) ** 2))
        r2 = float(1.0 - ss_res / ss_tot)
        if not math.isfinite(r2):
            return _fail("fit_not_converged", "4PL 拟合优度计算无效", len(pairs))
        ic50 = float(10.0 ** log_ic50)
        extrapolated = bool(ic50 < min_dose or ic50 > max_dose)
        return {
            "ok": True,
            "reason": None,
            "message": None,
            "bottom": bottom,
            "top": top,
            "logIC50": log_ic50,
            "ic50": ic50,
            "hillSlope": hill,
            "r2": r2,
            "rSquared": r2,
            "nPoints": len(pairs),
            "extrapolated": extrapolated,
            "doseRange": [min_dose, max_dose],
            "engine": engine_label,
        }
    except Exception:
        return _fail("fit_not_converged", "4PL 拟合未收敛，请检查剂量跨度与响应曲线", len(pairs))


def _extract_source_group_values(source: dict[str, Any], session: dict[str, Any], hierarchy) -> tuple[dict[str, list[float]], float, int, list[str]]:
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
        labels = (session.get("wellSamples") or {}).get(source["sourceId"], {})
        independent = session.get("independentWells") is True
        samples = {}
        for well_id, gid in assign.items():
            if well_id not in wells:
                continue
            val = _to_float(wells[well_id])
            if val is None:
                continue
            if gid in blank_ids:
                blank_vals.append(val)
            elif gid in raw_by_gid:
                sample = well_id if independent else str(labels.get(well_id) or "").strip() or "未分配"
                samples.setdefault((gid, sample), []).append((well_id, val))
        for (gid, sample), reps in samples.items():
            hierarchy.append(dict(sourceId=source["sourceId"], sheet=source["activeSheet"],
                                  timepoint=source.get("timepoint"), groupId=gid, sample=sample,
                                  wells=[well for well, _ in reps]))
            raw_by_gid[gid].append(float(np.mean([v for _, v in reps])))
        if samples and not independent:
            warnings.append("按生物样本汇总技术复孔，未标注孔在每组内合为一个样本。每组 n ≥ 2 才做推断。")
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


def source_key(src):
    digest = src.get("sha256") or src.get("sourceSha256")
    if not digest:
        # Legacy in-memory fixtures lack a verified backing file. Never coalesce unrelated data.
        digest = src.get("sourceId") or _uid("legacy")
    sheet = "" if src.get("format") in ("csv","tsv","txt") else src.get("activeSheet")
    return (digest, sheet, str(src.get("batchId") or "").strip())


def unique_sources(incoming, options=None, previous=()):
    options = options or {}
    seen = {}
    skipped = 0
    for index, src in enumerate([*previous, *incoming]):
        if index >= len(previous) and options.get("batchId"):
            src = dict(src, batchId=str(options["batchId"]).strip())
        key = source_key(src)
        if key in seen:
            skipped += 1
            continue
        seen[key] = src
    return list(seen.values()), skipped


def compute_cck8(session: dict[str, Any], project_root: Path | None = None, *, fresh=()) -> dict[str, Any]:
    """Authoritative NumPy/SciPy computation for CCK-8 viability, multi-timepoint proliferation, and 4PL IC50."""
    raw_sources = list(session.get("sources") or [])
    wb_cache: dict[tuple[str, str], dict[str, tuple[list[list[Any]], dict[str, Any]]]] = {}
    raw_sources, _ = unique_sources(raw_sources)
    sources = [s if any(s is f for f in fresh) else hydrate_source_sheet(s, project_root, _wb_cache=wb_cache)
               for s in raw_sources]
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

    blockers = list(dict.fromkeys(_blocked(s) for s in sources if _blocked(s)))
    if blockers:
        return dict(ok=False, ready=False, mode=mode, metric=metric, unit="", groups=[], matrix={},
                    timepoints=[], plateSummaries=[], warnings=blockers, blockingWarnings=blockers,
                    stats=None, ic50Fit=None, engineProvenance=provenance)
    if not sources:
        return {
            "ok": True,
            "ready": False,
            "mode": mode,
            "metric": metric,
            "warnings": ["请先导入至少 1 个酶标仪 Excel / CSV 文件"],
            "blockingWarnings": [],
            "plateSummaries": [],
            "groups": [],
            "timepoints": [],
            "availableTimepoints": [],
            "ic50Timepoint": None,
            "baselineTimepoint": None,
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
    blocking_warnings: list[str] = []
    plate_summaries: list[dict[str, Any]] = []
    # (src, raw_tp, unique_tp_label, net_map, blank_mean, blank_n)
    per_source_net: list[tuple[dict[str, Any], str, str, dict[str, list[float]], float, int]] = []
    used_tp_labels: dict[str, int] = {}

    hierarchy = []
    for idx, src in enumerate(sorted_sources):
        net_map, blank_mean, blank_n, w = _extract_source_group_values(src, session, hierarchy)
        for sw in (src.get("warnings") or []):
            if sw and sw not in all_warnings:
                all_warnings.append(str(sw))
        all_warnings.extend(w)
        tp_raw = str(src.get("timepoint") or "").strip() or f"板 {idx + 1}"
        if tp_raw in used_tp_labels:
            used_tp_labels[tp_raw] += 1
            tp_label = f"{tp_raw} (#{used_tp_labels[tp_raw]})"
        else:
            used_tp_labels[tp_raw] = 1
            tp_label = tp_raw
        per_source_net.append((src, tp_raw, tp_label, net_map, blank_mean, blank_n))
        plate_summaries.append({
            "sourceId": src["sourceId"],
            "filename": src["filename"],
            "sheet": src.get("activeSheet"),
            "timepoint": tp_label,
            "rawTimepoint": tp_raw,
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
        if any(g["id"] in net_map for _, _, _, net_map, _, _ in per_source_net):
            ordered_keys.append(g["id"])
    for _, _, _, net_map, _, _ in per_source_net:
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
            "blockingWarnings": [],
            "plateSummaries": plate_summaries,
            "groups": [],
            "timepoints": [tp for _, _, tp, _, _, _ in per_source_net],
            "availableTimepoints": list(dict.fromkeys(raw_tp for _, raw_tp, _, _, _, _ in per_source_net)),
            "ic50Timepoint": None,
            "baselineTimepoint": None,
            "matrix": {},
            "stats": None,
            "ic50Fit": None,
            "engineProvenance": provenance,
        }

    # Explicit control group ONLY — NEVER silently promote a treatment group to control!
    explicit_ctrl = next((g for g in active_groups if g.get("role") == "control"), None)
    eff_ctrl_key = explicit_ctrl["id"] if explicit_ctrl else None

    def _summarize_vals(vals: list[float]) -> dict[str, Any]:
        arr = np.asarray(vals, dtype=float)
        n = int(arr.size)
        mean = float(np.mean(arr)) if n else None
        sd = float(np.std(arr, ddof=1)) if n >= 2 else None
        sem = float(sd / math.sqrt(n)) if (n >= 2 and sd is not None) else None
        return {"n": n, "mean": mean, "sd": sd, "sem": sem, "values": [float(v) for v in arr]}

    def _invalid_cell(raw_net: list[float], reason: str) -> dict[str, Any]:
        return {
            "n": len(raw_net),
            "mean": None,
            "sd": None,
            "sem": None,
            "values": [],
            "netOdMean": float(np.mean(raw_net)) if raw_net else None,
            "invalidReason": reason,
        }

    available_tps = list(dict.fromkeys(raw_tp for _, raw_tp, _, _, _, _ in per_source_net))
    timepoints = [tp for _, _, tp, _, _, _ in per_source_net]
    matrix: dict[str, dict[str, dict[str, Any]]] = {g["id"]: {} for g in active_groups}
    quick_stats = None
    ic50_fit = None
    fits = []
    ic50_tp = None
    baseline_tp = None
    unit = "OD450"
    is_ready = True

    if mode == "viability":
        unit = "%"
        active_sid = session.get("activeSourceId")
        chosen = next((item for item in per_source_net if item[0]["sourceId"] == active_sid), None)
        if chosen is None:
            chosen = per_source_net[0]
        _src, _raw_tp, tp_label, net_map, _bmean, _bn = chosen
        timepoints = [tp_label]

        invalid_reason = None
        ctrl_mean = None
        if not net_map:
            invalid_reason = "empty_active_plate"
            msg = f"当前激活板（{tp_label}）尚无可用分组或有效对照，请先排板或切换至有数据的板"
            all_warnings.append(msg)
            blocking_warnings.append(msg)
            is_ready = False
        elif eff_ctrl_key is None:
            invalid_reason = "missing_control"
            msg = "未指定对照组（role=control），禁止以实验组冒充对照；请先为对照组分配有效孔位"
            all_warnings.append(msg)
            blocking_warnings.append(msg)
            is_ready = False
        else:
            ctrl_vals = net_map.get(eff_ctrl_key) or []
            if not ctrl_vals:
                invalid_reason = "missing_control"
                msg = f"{tp_label} 缺少对照组有效孔位，无法计算相对细胞活力 %"
                all_warnings.append(msg)
                blocking_warnings.append(msg)
                is_ready = False
            else:
                ctrl_mean = float(np.mean(ctrl_vals))
                if not math.isfinite(ctrl_mean) or ctrl_mean <= 0:
                    invalid_reason = "non_positive_control_denominator"
                    msg = f"{tp_label} 对照组扣空白后净 OD450 = {ctrl_mean:.4f} <= 0，分母无效，已阻止计算相对细胞活力 %"
                    all_warnings.append(msg)
                    blocking_warnings.append(msg)
                    is_ready = False

        stat_groups = []
        for g in active_groups:
            raw_net = net_map.get(g["id"]) or []
            if not raw_net:
                continue
            if invalid_reason is not None or ctrl_mean is None or ctrl_mean <= 0:
                matrix[g["id"]][tp_label] = _invalid_cell(raw_net, invalid_reason or "non_positive_control_denominator")
                continue
            pcts = [float(v / ctrl_mean * 100.0) for v in raw_net]
            s_obj = _summarize_vals(pcts)
            s_obj["netOdMean"] = float(np.mean(raw_net))
            matrix[g["id"]][tp_label] = s_obj
            stat_groups.append({"groupId": g["id"], "name": g["name"], "values": pcts})
        if is_ready and len(stat_groups) >= 2 and all(len(g["values"]) >= 2 for g in stat_groups):
            try:
                if len(stat_groups) == 2:
                    t_res = ttest(stat_groups[0]["values"], stat_groups[1]["values"], equal=False)
                    quick_stats = {"method": "Welch t-test", "pValue": t_res["pValue"], "statistic": t_res["t"], "df": t_res["df"]}
                else:
                    a_res, comps = one_way(stat_groups, "dunnett" if len(stat_groups) >= 3 else "holm", eff_ctrl_key)
                    quick_stats = {"method": "One-way ANOVA", "pValue": a_res["pValue"], "fValue": a_res.get("F"), "comparisons": len(comps)}
            except Exception:
                quick_stats = None

    elif mode == "ic50":
        unit = "%"
        # Stratify IC50 strictly by timepoint — NEVER pool plates from different timepoints!
        req_tp = str(session.get("ic50Timepoint") or "").strip()
        if req_tp and req_tp in available_tps:
            ic50_tp = req_tp
        else:
            active_sid = session.get("activeSourceId")
            active_item = next((item for item in per_source_net if item[0]["sourceId"] == active_sid), None)
            ic50_tp = active_item[1] if active_item is not None else available_tps[0]

        if len(available_tps) > 1:
            all_warnings.append(
                f"检测到多时间点（{' / '.join(available_tps)}），IC50 已按时间点分层，当前仅拟合与导出「{ic50_tp}」（不混池不同时间点）"
            )

        selected_plates = [item for item in per_source_net if item[1] == ic50_tp]
        pooled_by_gid: dict[str, list[float]] = {g["id"]: [] for g in active_groups}
        valid_plate_count = 0

        if eff_ctrl_key is None:
            msg = "IC50 模式未指定对照组（role=control），无法计算相对细胞活力 %；请先分配对照组孔位"
            all_warnings.append(msg)
            blocking_warnings.append(msg)
            is_ready = False
        else:
            for _src, _raw_tp, tp_label, net_map, _bmean, _bn in selected_plates:
                ctrl_vals = net_map.get(eff_ctrl_key) or []
                ctrl_mean = float(np.mean(ctrl_vals)) if ctrl_vals else 0.0
                if not ctrl_vals or not math.isfinite(ctrl_mean) or ctrl_mean <= 0:
                    msg = f"{tp_label} 缺少有效正对照组（净 OD450 <= 0），无法计算该板活力 %"
                    all_warnings.append(msg)
                    blocking_warnings.append(msg)
                    continue
                valid_plate_count += 1
                for g in active_groups:
                    for v in net_map.get(g["id"]) or []:
                        pooled_by_gid[g["id"]].append(float(v / ctrl_mean * 100.0))
            if valid_plate_count == 0:
                is_ready = False

        strata = {}
        units = set()
        for g in active_groups:
            vals = pooled_by_gid.get(g["id"]) or []
            if not vals:
                continue
            matrix[g["id"]][ic50_tp] = dict(_summarize_vals(vals), dose=g.get("dose"))
            d = _to_float(g.get("dose"))
            if g.get("role") != "treatment" or d is None or d <= 0:
                continue
            drug = str(g.get("drug") or g.get("treatment") or "").strip()
            units.add(str(g.get("doseUnit") or "μM").strip())
            strata.setdefault(drug, []).extend((d, y) for y in vals)
        if len(units) > 1:
            blocking_warnings.append("浓度单位不同，请统一换算后再拟合")
            is_ready = False
        if "" in strata:
            all_warnings.append("未标注药物，当前按单药拟合。多药请逐组填写药物名。")
            if len(strata) > 1:
                blocking_warnings.append("部分剂量组缺少药物标识，请补齐再拟合")
                is_ready = False
        timepoints = [ic50_tp]
        for drug, points in strata.items() if is_ready else []:
            points.sort(key=lambda point: point[0])
            xs, ys = map(list, zip(*points))
            fit = _fit_4pl_scipy(xs, ys)
            fits.append(dict(fit, drug=drug or "单药", doseUnit=next(iter(units)), timepoint=ic50_tp))
            if not fit.get("ok"):
                msg = f"{drug or '单药'} · " + (fit.get("message") or "4PL IC50 拟合未通过")
                all_warnings.append(msg)
                if fit.get("reason") == "flat_response":
                    blocking_warnings.append(msg)
            elif fit.get("extrapolated"):
                all_warnings.append(f"{drug or '单药'} 拟合 IC50 超出实测浓度范围，属于外推值")
        if len(fits) == 1:
            ic50_fit = fits[0]
        if not strata:
            blocking_warnings.append("请为处理组设置正浓度")
            is_ready = False
        all_warnings.extend(msg for msg in blocking_warnings if msg not in all_warnings)

    else:
        # Proliferation across all timepoints
        base_item = next(
            (item for item in per_source_net if timepoint_sort_key(item[1], 1)[0] == 0.0 and re.match(r"^0(?:\.0+)?\s*[hdmin分天时]?$", item[1].strip(), re.I)),
            per_source_net[0],
        )
        baseline_tp = base_item[2]
        t0_net_map = base_item[3]
        t0_means = {
            gid: (float(np.mean(vals)) if vals else None)
            for gid, vals in t0_net_map.items()
        }
        if metric == "fold_0h":
            unit = f"Fold (vs {baseline_tp})"
            if not re.match(r"^0(?:\.0+)?\s*[hdmin分天时]?$", base_item[1].strip(), re.I):
                all_warnings.append(f"未检测到 0h 基线板，已明确采用首个时间点「{baseline_tp}」作为折算基线")
        elif metric == "viability_pct":
            unit = "%"
            if eff_ctrl_key is None:
                msg = "未指定对照组（role=control），无法计算相对细胞活力 %；请先分配对照组孔位"
                all_warnings.append(msg)
                blocking_warnings.append(msg)
                is_ready = False
        else:
            unit = "OD450"

        warned_missing_base: set[str] = set()
        valid_cell_count = 0
        for _src, _raw_tp, tp_label, net_map, _bmean, _bn in per_source_net:
            ctrl_vals = net_map.get(eff_ctrl_key) or [] if eff_ctrl_key else []
            ctrl_mean = float(np.mean(ctrl_vals)) if ctrl_vals else None
            if metric == "viability_pct" and eff_ctrl_key is not None and (ctrl_mean is None or not math.isfinite(ctrl_mean) or ctrl_mean <= 0):
                all_warnings.append(f"{tp_label} 对照组净 OD450 缺失或 <= 0，该板相对活力 % 标为缺失")
            for g in active_groups:
                raw_net = net_map.get(g["id"]) or []
                if not raw_net:
                    continue
                if metric == "fold_0h":
                    base = t0_means.get(g["id"])
                    if base is None or not math.isfinite(base) or base <= 0:
                        if g["id"] not in warned_missing_base:
                            warned_missing_base.add(g["id"])
                            all_warnings.append(f"分组「{g['name']}」在基线板「{baseline_tp}」缺少有效正值，Fold 标为缺失（不填 0）")
                        matrix[g["id"]][tp_label] = _invalid_cell(raw_net, "missing_or_non_positive_baseline")
                        continue
                    transformed = [float(v / base) for v in raw_net]
                elif metric == "viability_pct":
                    if eff_ctrl_key is None:
                        matrix[g["id"]][tp_label] = _invalid_cell(raw_net, "missing_control")
                        continue
                    if ctrl_mean is None or not math.isfinite(ctrl_mean) or ctrl_mean <= 0:
                        matrix[g["id"]][tp_label] = _invalid_cell(raw_net, "non_positive_control_denominator")
                        continue
                    transformed = [float(v / ctrl_mean * 100.0) for v in raw_net]
                else:
                    transformed = list(raw_net)
                s_obj = _summarize_vals(transformed)
                s_obj["netOdMean"] = float(np.mean(raw_net))
                matrix[g["id"]][tp_label] = s_obj
                valid_cell_count += 1

        if valid_cell_count == 0:
            is_ready = False
            msg = f"当前指标（{metric}）下所有分组均无有效数值，无法生成 Prism 表图"
            if msg not in blocking_warnings:
                blocking_warnings.append(msg)
            if msg not in all_warnings:
                all_warnings.append(msg)

        # Quick final-timepoint group comparison preview
        if is_ready and per_source_net:
            last_tp = timepoints[-1]
            last_groups = [
                {"groupId": g["id"], "name": g["name"], "values": matrix[g["id"]][last_tp]["values"]}
                for g in active_groups
                if last_tp in matrix[g["id"]] and len(matrix[g["id"]][last_tp].get("values") or []) >= 2
            ]
            if len(last_groups) == len(active_groups) and len(last_groups) >= 2:
                try:
                    if len(last_groups) == 2:
                        t_res = ttest(last_groups[0]["values"], last_groups[1]["values"], equal=False)
                        quick_stats = {"method": f"终末点 ({last_tp}) Welch t-test", "pValue": t_res["pValue"], "statistic": t_res["t"], "df": t_res["df"]}
                    else:
                        a_res, comps = one_way(last_groups, "holm", eff_ctrl_key)
                        quick_stats = {"method": f"终末点 ({last_tp}) One-way ANOVA", "pValue": a_res["pValue"], "fValue": a_res.get("F"), "comparisons": len(comps)}
                except Exception:
                    quick_stats = None

    return {
        "ok": True,
        "ready": bool(is_ready),
        "mode": mode,
        "metric": metric,
        "unit": unit,
        "controlGroupId": eff_ctrl_key,
        "warnings": all_warnings,
        "blockingWarnings": blocking_warnings,
        "plateSummaries": plate_summaries,
        "groups": [{"id": g["id"], "name": g["name"], "role": g.get("role"), "color": g.get("color"), "dose": g.get("dose"),
                    "doseUnit": g.get("doseUnit") or "μM", "drug": str(g.get("drug") or g.get("treatment") or "").strip() or "单药"} for g in active_groups],
        "timepoints": timepoints,
        "availableTimepoints": available_tps,
        "ic50Timepoint": ic50_tp,
        "baselineTimepoint": baseline_tp,
        "matrix": matrix,
        "stats": quick_stats,
        "ic50Fit": ic50_fit, "ic50Fits": fits,
        "sampleHierarchy": hierarchy,
        "samplingUnit": ("well" if session.get("independentWells") is True else "sample") if hierarchy else "tableRow",
        "engineProvenance": provenance,
    }


def build_cck8_prism_payload(session: dict[str, Any], computed: dict[str, Any], table_name: str | None = None,
                             table_kind: str = "auto", chart_style: str | None = None) -> dict[str, Any]:
    """Convert computed CCK-8 results into Prism table creation + cells + recommended analysis + graph style."""
    if any(_blocked(src) for src in session.get("sources", [])):
        raise ValueError("cck8_not_ready · 来源已截断或不可用，请完整重新导入")
    if not computed.get("ready"):
        blockers = computed.get("blockingWarnings") or computed.get("warnings") or []
        detail = blockers[0] if blockers else "请先导入酶标仪数据并分配孔位后再生成 Prism 表图"
        raise ValueError(f"cck8_not_ready · {detail}")
    mode = computed["mode"]
    metric = computed["metric"]
    unit = computed.get("unit") or ""
    groups = computed["groups"]
    timepoints = computed["timepoints"]
    matrix = computed["matrix"]

    if mode == "viability":
        tp = timepoints[0]
        col_groups = [g for g in groups if tp in matrix.get(g["id"], {}) and matrix[g["id"]][tp].get("values")]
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
        tp_key = computed.get("ic50Timepoint") or (timepoints[0] if timepoints else "IC50")
        dose_groups = [
            g for g in groups
            if _to_float(g.get("dose")) is not None and float(g["dose"]) > 0
            and tp_key in matrix.get(g["id"], {}) and matrix[g["id"]][tp_key].get("values")
        ]
        if len(dose_groups) < 4:
            raise ValueError("cck8_ic50_insufficient_doses · 4PL IC50 曲线至少需要 4 个正浓度梯度组")
        if computed.get("ic50Fit") and computed["ic50Fit"].get("reason") == "flat_response":
            raise ValueError("cck8_ic50_flat_response · 响应曲线平坦（变异接近零），无法拟合 4PL IC50")
        fits = computed.get("ic50Fits") or []
        if not fits or any(f.get("reason") in ("flat_response","insufficient_doses","insufficient_points") for f in fits):
            raise ValueError("4PL 曲线数据不足或响应平坦，请检查各药物")
        name = table_name or f"CCK-8 药物浓度梯度 IC50 · {tp_key}"
        # Align by (dose, replicate index), preserving gaps for unequal grids.
        series, keys = {}, set()
        for g in sorted(dose_groups, key=lambda g: float(g["dose"])):
            if g["role"] != "treatment":
                continue
            d = float(g["dose"])
            col = series.setdefault(g["drug"], {})
            for v in matrix[g["id"]][tp_key]["values"]:
                col.setdefault(d, []).append(v)
                keys.add((d, len(col[d])-1))
        order = sorted(keys)
        x_vals = [d for d, _ in order]
        y_series = [{"name": f"{drug} · {tp_key}",
                     "values": [col[d][i] if i < len(col.get(d, [])) else None for d, i in order]}
                    for drug, col in series.items()]
        axis = "Concentration (" + fits[0]["doseUnit"] + ")"
        return {
            "kind": "xy",
            "name": name,
            "unit": "%",
            "xTitle": axis,
            "xValues": x_vals,
            "ySeries": y_series,
            "recommendedTest": "four_pl",
            "analysisParams": {"logX": True},
            "graphStyle": {"chartType": "xy_line_fit", "xLabel": axis, "xAxis": {"logScale": True}, "yLabel": "Cell Viability (%)", "title": name},
        }

    # Proliferation (multi-timepoint)
    base_tp = computed.get("baselineTimepoint") or "0h"
    metric_zh = {"net_od": "净 OD450", "fold_0h": f"相对 {base_tp} 倍数", "viability_pct": "细胞活力 %"}.get(metric, metric)
    y_label = {"net_od": "Net Absorbance (OD450)", "fold_0h": f"Relative Proliferation (Fold vs {base_tp})", "viability_pct": "Cell Viability (%)"}.get(metric, unit)
    name = table_name or f"CCK-8 细胞增殖 · {metric_zh}"

    valid_groups = [
        g for g in groups
        if any(matrix.get(g["id"], {}).get(tp, {}).get("values") for tp in timepoints)
    ]
    if not valid_groups:
        raise ValueError("cck8_no_values · 当前条件下无有效增殖数据")

    # Check if user explicitly asked for xy
    if table_kind == "xy":
        x_nums = []
        for idx, tp in enumerate(timepoints):
            m = re.search(r"(\d+(?:\.\d+)?)", tp)
            x_nums.append(float(m.group(1)) if m else float(idx))
        y_series = []
        for g in valid_groups:
            vals = [matrix[g["id"]][tp]["mean"] if (tp in matrix[g["id"]] and matrix[g["id"]][tp].get("mean") is not None) else None for tp in timepoints]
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
        g["id"]: max((len(matrix[g["id"]][tp].get("values") or []) for tp in timepoints if tp in matrix[g["id"]]), default=1) or 1
        for g in valid_groups
    }
    grp_defs = [
        {"name": g["name"], "subcolumns": [f"Rep {i + 1}" for i in range(max_subs_by_group[g["id"]])]}
        for g in valid_groups
    ]
    row_labels = {str(i + 1): tp for i, tp in enumerate(timepoints)}
    grouped_cells: list[list[dict[int, float]]] = []
    for g in valid_groups:
        sub_count = max_subs_by_group[g["id"]]
        subs = [{} for _ in range(sub_count)]
        for r_idx, tp in enumerate(timepoints, 1):
            vals = matrix.get(g["id"], {}).get(tp, {}).get("values") or []
            for s_idx, v in enumerate(vals):
                if s_idx < sub_count:
                    subs[s_idx][r_idx] = float(v)
        grouped_cells.append(subs)
    can_two_way = (
        len(valid_groups) >= 2 and len(timepoints) >= 2
        and all(len(matrix.get(g["id"], {}).get(tp, {}).get("values") or []) >= 2 for g in valid_groups for tp in timepoints)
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


def _disambiguate_headers(headers: list[Any]) -> list[str]:
    """Ensure duplicate column headers are preserved as 'A', 'A (2)', ... instead of overwriting."""
    seen: dict[str, int] = {}
    out: list[str] = []
    for idx, h in enumerate(headers):
        base = str(h if h is not None else "").strip() or f"列 {idx + 1}"
        key = base.casefold()
        if key not in seen:
            seen[key] = 1
            out.append(base)
        else:
            seen[key] += 1
            cand = f"{base} ({seen[key]})"
            while cand.casefold() in seen:
                seen[key] += 1
                cand = f"{base} ({seen[key]})"
            seen[cand.casefold()] = 1
            out.append(cand)
    return out


def _finite_float_or_none(val: Any) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    fv = float(val)
    return fv if math.isfinite(fv) else None


def merge_spreadsheets_for_prism(parsed_sources: list[dict[str, Any]], strategy: str = "separate",
                                 base_name: str | None = None, project_root: Path | None = None) -> list[dict[str, Any]]:
    """Build one or more Prism table payloads from 1..N parsed Excel/CSV/TSV files.

    Preserves exact row indices using None for missing/blank cells across ALL 3 strategies
    so paired analyses never fabricate sample pairs, and disambiguates duplicate headers.
    Fail-closed: hydrates any preview/summary sheets from `project_root` before reading rows.
    """
    if not parsed_sources:
        raise ValueError("no_spreadsheet_sources · 请先选择至少 1 个 Excel / CSV 文件")

    # Expand unexpanded multi-sheet sources when strategy == 'separate' so all non-empty sheets become tables
    flat_sources: list[dict[str, Any]] = []
    for src in parsed_sources:
        if strategy == "separate" and not src.get("sheetExpanded") and len(src.get("sheets") or []) > 1:
            flat_sources.extend(expand_multisheet_sources(src))
        else:
            flat_sources.append(src)

    wb_cache: dict[tuple[str, str], dict[str, tuple[list[list[Any]], dict[str, Any]]]] = {}
    entries: list[dict[str, Any]] = []
    for idx, raw_src in enumerate(unique_sources(flat_sources)[0]):
        src = hydrate_source_sheet(raw_src, project_root, _wb_cache=wb_cache)
        if _blocked(src):
            raise ValueError(_blocked(src))
        sheet = _active_sheet_of(src)
        if not sheet:
            continue
        tab = sheet.get("table") or {}
        raw_headers = tab.get("headers") or []
        rows = tab.get("rows") or []
        num_cols = list(tab.get("numericCols") or [])
        if not rows and sheet.get("plate96"):
            mat = sheet["plate96"]["grid96"]
            raw_headers = [f"Col {c}" for c in PLATE_COLS]
            rows = mat
            num_cols = list(range(12))
        if not raw_headers or not rows:
            continue
        headers = _disambiguate_headers(raw_headers)
        tp = str(src.get("timepoint") or "").strip() or Path(src.get("filename") or f"File{idx + 1}").stem
        entries.append({
            "filename": src.get("filename") or f"File {idx + 1}",
            "sourceKey": list(source_key(src)), "parser": src.get("parser"),
            "mappedTime": src.get("timepoint") if src.get("timepointLocked") else None,
            "stem": Path(src.get("filename") or f"File{idx + 1}").stem,
            "sha256": src.get("sha256") or "",
            "sheet": sheet.get("name") or "Sheet1",
            "originalRows": sheet.get("originalRows"), "originalCols": sheet.get("originalCols"),
            "sheetExpanded": bool(src.get("sheetExpanded", False)),
            "timepoint": tp,
            "headers": headers,
            "rows": rows,
            "numericCols": num_cols,
            "truncated": bool(sheet.get("truncated", src.get("truncated", False))),
            "warnings": list(sheet.get("warnings") or src.get("warnings") or []),
        })

    if not entries:
        raise ValueError("empty_spreadsheets · 所选表格中未检测到有效数值数据")

    def _entry_meta(e: dict[str, Any]) -> dict[str, Any]:
        return {
            "filename": e["filename"], "sourceKey":e["sourceKey"], "parser":e["parser"], "mappedTime":e["mappedTime"],
            "sha256": e["sha256"],
            "sheet": e["sheet"],
            "timepoint": e["timepoint"],
            "rowCount": len(e["rows"]), "truncated": False, "unavailable": None,
            "originalRows": e["originalRows"], "originalCols": e["originalCols"],
        }

    if strategy == "timepoint_merge":
        entries.sort(key=lambda e: timepoint_sort_key(e["timepoint"], 0))
        group_names: list[str] = []
        for e in entries:
            for ci in e["numericCols"]:
                h = e["headers"][ci]
                if h not in group_names:
                    group_names.append(h)
        if not group_names:
            raise ValueError("no_numeric_columns · 未找到可合并的数值列")
        # Preserve exact row positions as subcolumn positions using None for missing cells
        vals_grid: dict[str, list[list[float | None]]] = {g: [] for g in group_names}
        for e in entries:
            h_to_idx = {h: ci for ci, h in enumerate(e["headers"])}
            for g in group_names:
                ci = h_to_idx.get(g)
                if ci is None:
                    vals_grid[g].append([None] * len(e["rows"]))
                else:
                    vals = [_finite_float_or_none(r[ci] if ci < len(r) else None) for r in e["rows"]]
                    vals_grid[g].append(vals)
        max_subs = {g: max((len(v) for v in vals_grid[g]), default=1) or 1 for g in group_names}
        grp_defs = [{"name": g, "subcolumns": [f"Rep {i + 1}" for i in range(max_subs[g])]} for g in group_names]
        row_labels = {str(i + 1): e["timepoint"] for i, e in enumerate(entries)}
        grouped_cells: list[list[dict[int, float]]] = []
        for g in group_names:
            subs = [{} for _ in range(max_subs[g])]
            for r_idx, vals in enumerate(vals_grid[g], 1):
                for s_idx, v in enumerate(vals):
                    if s_idx < max_subs[g] and v is not None:
                        subs[s_idx][r_idx] = v
            grouped_cells.append(subs)
        name = base_name or f"多源合并 · {len(entries)} 个时间点/批次"
        can_two_way = (
            len(group_names) >= 2 and len(entries) >= 2
            and all(sum(1 for x in v if x is not None) >= 2 for g in group_names for v in vals_grid[g])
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
            "importStrategy": "timepoint_merge",
            "sourceMeta": [_entry_meta(e) for e in entries],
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
        # Advance ALL columns together row-by-row, inserting None wherever a cell or column is missing
        col_vals: list[list[float | None]] = [[] for _ in group_names]
        for e in entries:
            h_to_idx = {h: ci for ci, h in enumerate(e["headers"])}
            for r in e["rows"]:
                for gi, g in enumerate(group_names):
                    ci = h_to_idx.get(g)
                    val = _finite_float_or_none(r[ci]) if (ci is not None and ci < len(r)) else None
                    col_vals[gi].append(val)
        name = base_name or f"纵向合并 · {len(entries)} 份表格"
        non_null_counts = [sum(1 for v in col if v is not None) for col in col_vals]
        test = None
        if len(group_names) == 2 and all(n >= 2 for n in non_null_counts):
            test = "ttest_welch"
        elif len(group_names) >= 3 and all(n >= 2 for n in non_null_counts):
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
            "importStrategy": "row_append",
            "sourceMeta": [_entry_meta(e) for e in entries],
        }]

    # Default: 'separate' — one table per file/sheet, preserving exact sparse row indices with None!
    payloads: list[dict[str, Any]] = []
    stem_counts: dict[str, int] = {}
    for e in entries:
        stem_counts[e["stem"]] = stem_counts.get(e["stem"], 0) + 1
    for e in entries:
        num_cols = e["numericCols"]
        if not num_cols:
            continue
        col_names = [e["headers"][ci] for ci in num_cols]
        col_vals: list[list[float | None]] = [
            [_finite_float_or_none(r[ci] if ci < len(r) else None) for r in e["rows"]]
            for ci in num_cols
        ]
        if stem_counts.get(e["stem"], 0) > 1 or e.get("sheetExpanded"):
            name = f"{e['stem']} · {e['sheet']}"
        else:
            name = e["stem"] if len(entries) > 1 else (base_name or e["stem"])
        non_null_counts = [sum(1 for v in col if v is not None) for col in col_vals]
        test = None
        if len(col_names) == 2 and all(n >= 2 for n in non_null_counts):
            test = "ttest_welch"
        elif len(col_names) >= 3 and all(n >= 2 for n in non_null_counts):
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
            "importStrategy": "separate",
            "sourceMeta": [_entry_meta(e)],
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
