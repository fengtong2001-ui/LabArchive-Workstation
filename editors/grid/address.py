"""A1 cell/range parsing, formatting and reference utilities (no I/O)."""
from __future__ import annotations

import re

CELL_RE = re.compile(r"^(\$?)([A-Za-z]{1,3})(\$?)([1-9][0-9]*)$")
MAX_COLUMN = 16384
MAX_ROW = 1048576


class AddressError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def col_to_index(letters: str) -> int:
    n = 0
    for ch in letters.upper():
        n = n * 26 + (ord(ch) - ord("A") + 1)
    return n


def index_to_col(index: int) -> str:
    if index < 1 or index > MAX_COLUMN:
        raise AddressError("invalid_ref", f"column index out of range: {index}")
    out = []
    n = index
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out.append(chr(ord("A") + rem))
    return "".join(reversed(out))


def parse_ref(text: str):
    """Parse a reference that may contain $ absolute markers."""
    if not isinstance(text, str):
        raise AddressError("invalid_ref", "cell reference must be a string")
    m = CELL_RE.match(text.strip())
    if not m:
        raise AddressError("invalid_ref", f"malformed cell reference {text!r}")
    abs_col = m.group(1) == "$"
    col = col_to_index(m.group(2))
    abs_row = m.group(3) == "$"
    row = int(m.group(4))
    if col > MAX_COLUMN or row > MAX_ROW:
        raise AddressError("invalid_ref", f"cell reference out of bounds: {text!r}")
    return {"absCol": abs_col, "absRow": abs_row, "col": col, "row": row,
            "colText": m.group(2).upper(), "rowText": m.group(4)}


def format_ref(col: int, row: int, abs_col: bool = False, abs_row: bool = False) -> str:
    letters = index_to_col(col)
    if row < 1 or row > MAX_ROW:
        raise AddressError("invalid_ref", f"row out of range: {row}")
    return ("$" if abs_col else "") + letters + ("$" if abs_row else "") + str(row)


def format_ref_info(info) -> str:
    return format_ref(info["col"], info["row"], info["absCol"], info["absRow"])


def normalize_cell(text: str, allow_dollar: bool = False) -> str:
    info = parse_ref(text)
    if not allow_dollar and (info["absCol"] or info["absRow"]):
        # Absolute markers are accepted in refs but normalized plain cells keep no markers.
        pass
    return format_ref(info["col"], info["row"])


def cell_row_col(addr: str):
    info = parse_ref(addr)
    return info["row"], info["col"]


def parse_bounds(a1: str):
    """Parse A1 or A1:B2 into sorted (r0, c0, r1, c1)."""
    if not isinstance(a1, str) or not a1.strip():
        raise AddressError("invalid_ref", f"empty range {a1!r}")
    parts = a1.strip().split(":")
    if len(parts) > 2:
        raise AddressError("invalid_ref", f"malformed range {a1!r}")
    a = parse_ref(parts[0])
    b = parse_ref(parts[1] if len(parts) == 2 else parts[0])
    r0, r1 = sorted((a["row"], b["row"]))
    c0, c1 = sorted((a["col"], b["col"]))
    return r0, c0, r1, c1


def bounds_to_a1(r0: int, c0: int, r1: int, c1: int) -> str:
    a = format_ref(c0, r0)
    b = format_ref(c1, r1)
    return a if a == b else a + ":" + b


def expand_bounds_bounds(start: str, end: str):
    a = parse_ref(start)
    b = parse_ref(end)
    r0, r1 = sorted((a["row"], b["row"]))
    c0, c1 = sorted((a["col"], b["col"]))
    return r0, c0, r1, c1


def expand_range(a1: str):
    r0, c0, r1, c1 = parse_bounds(a1)
    return [format_ref(c, r) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]


def translate_ref_text(text: str, row_delta: int, col_delta: int) -> str:
    info = parse_ref(text)
    row = info["row"] if info["absRow"] else info["row"] + row_delta
    col = info["col"] if info["absCol"] else info["col"] + col_delta
    if row < 1 or row > MAX_ROW or col < 1 or col > MAX_COLUMN:
        raise AddressError("invalid_ref", f"reference {text!r} moved out of bounds")
    return format_ref(col, row, info["absCol"], info["absRow"])
