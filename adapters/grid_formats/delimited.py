"""Delimited text (CSV/TSV) grid format subset: text cells only, no type coercion."""
from __future__ import annotations

import csv
import io

from .xlsx_subset import AdapterError, _normalize_addr


def read_delimited(data: bytes, delimiter, display_name=""):
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise AdapterError("invalid_request", "delimited data must be non-empty bytes")
    try:
        text = bytes(data).decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AdapterError("validation_failed", f"delimited data must be UTF-8: {exc}")
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    except Exception as exc:
        raise AdapterError("validation_failed", f"cannot parse delimited text: {exc}")
    cells = {}
    for r, row in enumerate(rows, start=1):
        for c, value in enumerate(row, start=1):
            if value == "":
                continue
            addr = _col_letters(c) + str(r)
            cells[addr] = {"valueType": "text", "value": value}
    return {"schema": "grid.workbook.v1", "displayName": display_name or "",
            "sheets": [{"name": "Sheet1", "cells": cells}]}


def _col_letters(index):
    out = []
    n = index
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out.append(chr(ord("A") + rem))
    return "".join(reversed(out))


def serialize_delimited(snapshot, delimiter):
    sheets = snapshot.get("sheets") or []
    if len(sheets) != 1:
        raise AdapterError("unsupported_capability",
                           "csv/tsv export supports exactly one sheet in this subset",
                           {"feature": "multi_sheet_delimited", "sheetCount": len(sheets)})
    sheet = sheets[0]
    cells = sheet.get("cells") or {}
    max_row = max_col = 0
    grid = {}
    for addr, rec in cells.items():
        if not isinstance(rec, dict):
            raise AdapterError("validation_failed", f"invalid cell record at {addr}")
        vtype = rec.get("valueType")
        if vtype in ("formulaText", "number", "boolean", "date"):
            raise AdapterError("unsupported_capability",
                               f"typed cell {addr} ({vtype}) cannot be exported to plain delimited text without loss",
                               {"feature": "typed_cell_delimited", "ref": addr, "valueType": vtype})
        if vtype != "text":
            raise AdapterError("validation_failed", f"unsupported valueType {vtype!r} at {addr}")
        r, c, norm = _normalize_addr(addr)
        max_row = max(max_row, r)
        max_col = max(max_col, c)
        grid[(r, c)] = rec.get("value", "")
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter, lineterminator="\n")
    for r in range(1, max_row + 1):
        writer.writerow([grid.get((r, c), "") for c in range(1, max_col + 1)])
    return out.getvalue().encode("utf-8")
