"""Column table model for Prism editor (MOD-C).

Cells keep three distinguishable states:
- value: numeric or text value, included in analysis
- excluded: value retained with an explicit exclusion flag (dropped from analysis)
- empty: no value (dropped from analysis, not an exclusion)
Snapshots round-trip values, row ids and exclusion flags; empty cells are absent.
"""
from __future__ import annotations

import copy
import re

from .envelope import canonical_json, sha256_hex

TABLE_SCHEMA = "prism.column-table.v1"
INPUT_SCHEMA = "prism.analysis-input.v1"
CANONICAL_NUMBER_RE = re.compile(r"^-?(0|[1-9][0-9]*)(\.[0-9]+)?$")


def parse_input_scalar(text):
    if not isinstance(text, str):
        return text
    stripped = text.strip()
    if stripped == "":
        return None
    if CANONICAL_NUMBER_RE.match(stripped):
        if "." in stripped:
            return float(stripped)
        return int(stripped)
    return text


class ColumnTable:
    def __init__(self, table_id="table-s1", name="Column Table"):
        self.table_id = table_id
        self.name = name
        self.columns = []
        self.rows = []
        self.cells = {}

    # ---------------- columns / rows ----------------
    def ensure_column(self, column_id, name=None):
        if not isinstance(column_id, str) or not column_id:
            raise ValueError("column id must be a non-empty string")
        for col in self.columns:
            if col["id"] == column_id:
                return col
        col = {"id": column_id, "name": name or column_id}
        self.columns.append(col)
        self.cells.setdefault(column_id, {})
        return col

    def column(self, column_id):
        for col in self.columns:
            if col["id"] == column_id:
                return col
        return None

    def column_ids(self):
        return [c["id"] for c in self.columns]

    def _ensure_row(self, row):
        if row not in self.rows:
            self.rows.append(row)
            self.rows.sort()

    def paste_columns(self, text, column_ids=("B", "C"), column_names=None, start_row=2):
        if not isinstance(text, str):
            raise ValueError("paste text must be a string")
        ids = list(column_ids)
        names = list(column_names) if column_names is not None else ids
        if len(ids) != len(names):
            raise ValueError("column_ids and column_names length differ")
        lines = text.splitlines()
        if not lines:
            raise ValueError("paste text is empty")
        parsed_rows = []
        for li, line in enumerate(lines):
            parts = line.split("\t")
            if len(parts) > len(ids):
                raise ValueError(f"line {li + 1} has {len(parts)} fields; expected {len(ids)} columns")
            values = []
            for j in range(len(ids)):
                raw = parts[j] if j < len(parts) else ""
                values.append(parse_input_scalar(raw))
            parsed_rows.append(values)
        for cid, cname in zip(ids, names):
            self.ensure_column(cid, cname)
        r = int(start_row)
        changed = []
        for i, values in enumerate(parsed_rows):
            row = r + i
            self._ensure_row(row)
            for cid, value in zip(ids, values):
                if value is None:
                    self.cells[cid].pop(row, None)
                    changed.append((cid, row, "empty"))
                else:
                    self.cells[cid][row] = {"value": value, "excluded": False}
                    changed.append((cid, row, "value"))
        return changed

    # ---------------- cell operations ----------------
    def set_cell_value(self, column_id, row, value, value_type=None):
        if self.column(column_id) is None:
            raise ValueError(f"unknown column {column_id!r}")
        if not isinstance(row, int) or isinstance(row, bool) or row < 1:
            raise ValueError("row must be a positive integer")
        if value is None:
            return self.clear_cell(column_id, row)
        if value_type is None:
            if isinstance(value, str):
                value = parse_input_scalar(value)
                if value is None:
                    return self.clear_cell(column_id, row)
            elif isinstance(value, bool):
                raise ValueError("boolean values are not supported in numeric table cells")
            elif not isinstance(value, (int, float)):
                raise ValueError("unsupported cell value type")
        elif value_type == "text":
            if not isinstance(value, str):
                raise ValueError("text cell requires a string")
        elif value_type == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("number cell requires a numeric value")
        else:
            raise ValueError(f"unsupported value_type {value_type!r}")
        self._ensure_row(row)
        prev = copy.deepcopy(self.cells[column_id].get(row))
        self.cells[column_id][row] = {"value": value, "excluded": False}
        return prev

    def set_cell_text(self, column_id, row, raw):
        return self.set_cell_value(column_id, row, raw, "text")

    def clear_cell(self, column_id, row):
        if self.column(column_id) is None:
            raise ValueError(f"unknown column {column_id!r}")
        prev = self.cells[column_id].pop(row, None)
        if self.rows and not any(row in self.cells[c] for c in self.cells):
            # Keep row in the table row list so empty cells stay distinguishable/reopenable.
            pass
        return prev

    def exclude_cell(self, column_id, row):
        if self.column(column_id) is None:
            raise ValueError(f"unknown column {column_id!r}")
        rec = self.cells[column_id].get(row)
        if rec is None or rec.get("value") is None:
            raise ValueError("cannot exclude an empty cell")
        rec["excluded"] = True
        return True

    def include_cell(self, column_id, row):
        if self.column(column_id) is None:
            raise ValueError(f"unknown column {column_id!r}")
        rec = self.cells[column_id].get(row)
        if rec is None:
            raise ValueError("cannot include an empty cell")
        rec["excluded"] = False
        return True

    def cell_state(self, column_id, row):
        rec = self.cells.get(column_id, {}).get(row)
        if rec is None:
            return "empty"
        return "excluded" if rec.get("excluded") else "value"

    def cell_value(self, column_id, row):
        rec = self.cells.get(column_id, {}).get(row)
        return None if rec is None else copy.deepcopy(rec.get("value"))

    def is_excluded(self, column_id, row):
        return self.cell_state(column_id, row) == "excluded"

    def column_cells(self, column_id):
        return {row: copy.deepcopy(rec) for row, rec in sorted(self.cells.get(column_id, {}).items())}

    def usable_values(self, column_id):
        return [rec["value"] for row, rec in sorted(self.cells.get(column_id, {}).items())
                if not rec.get("excluded") and rec.get("value") is not None]

    # ---------------- snapshots ----------------
    def snapshot(self):
        cells = {}
        for cid in self.column_ids():
            cells[cid] = {str(row): copy.deepcopy(rec)
                          for row, rec in sorted(self.cells.get(cid, {}).items())}
        return {"schema": TABLE_SCHEMA, "tableId": self.table_id, "name": self.name,
                "columns": copy.deepcopy(self.columns), "rows": list(self.rows),
                "cells": cells}

    @classmethod
    def from_snapshot(cls, data):
        if not isinstance(data, dict) or data.get("schema") != TABLE_SCHEMA:
            raise ValueError("invalid column table snapshot schema")
        table = cls(data.get("tableId") or "table-s1", data.get("name") or "Column Table")
        table.columns = [{"id": c["id"], "name": c.get("name", c["id"])}
                         for c in (data.get("columns") or [])]
        table.rows = sorted(int(r) for r in (data.get("rows") or []))
        table.cells = {}
        for cid in table.column_ids():
            table.cells[cid] = {}
            for row_text, rec in (data.get("cells", {}).get(cid) or {}).items():
                row = int(row_text)
                if rec is None:
                    continue
                table.cells[cid][row] = {"value": copy.deepcopy(rec.get("value")),
                                         "excluded": bool(rec.get("excluded", False))}
                if row not in table.rows:
                    table.rows.append(row)
        table.rows.sort()
        return table

    def input_snapshot(self, column_ids=None):
        ids = list(column_ids) if column_ids is not None else self.column_ids()
        groups = []
        for cid in ids:
            col = self.column(cid)
            if col is None:
                raise ValueError(f"unknown column {cid!r}")
            cells = []
            for row in self.rows:
                state = self.cell_state(cid, row)
                if state == "value":
                    cells.append({"row": row, "state": "value", "value": self.cell_value(cid, row)})
                elif state == "excluded":
                    cells.append({"row": row, "state": "excluded", "value": self.cell_value(cid, row)})
                else:
                    cells.append({"row": row, "state": "empty", "value": None})
            groups.append({"id": cid, "name": col.get("name", cid), "cells": cells})
        return {"schema": INPUT_SCHEMA, "tableId": self.table_id, "tableName": self.name,
                "groups": groups}

    def input_digest(self, column_ids=None):
        return "sha256:" + sha256_hex(canonical_json(self.input_snapshot(column_ids)))
