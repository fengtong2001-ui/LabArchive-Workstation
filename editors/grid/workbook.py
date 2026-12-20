"""In-memory typed workbook model with formula evaluation and cached values.

Cell values are typed records:
  literal: {"valueType": "text"|"number"|"boolean"|"date"|"null", "value": ...}
  formula: {"valueType": "formulaText", "value": "=...",
            "cachedValue": ..., "cachedType": "number"|"text"|"boolean"|"date"|"null"|"error"}
Text such as "0007" remains text: this module never coerces stored text records.
"""
from __future__ import annotations

import copy
import hashlib
import json

from .address import format_ref, parse_bounds, parse_ref
from .envelope import canonical_json
from .formula import (EvalError, FormulaError, collect_references, evaluate_ast,
                      parse_formula, validate_formula)
from .style import (print_view_to_snapshot, styles_to_snapshot,
                    validate_print_view_state, validate_styles_state)

SCHEMA = "grid.workbook.v1"
VALUE_TYPES = ("text", "number", "boolean", "date", "null", "formulaText")
CACHED_TYPES = ("text", "number", "boolean", "date", "null", "error")
MAX_RANGE_CELLS = 20000


def _cached_type(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "text"
    return "text"


class _EvalContext:
    def __init__(self, sheet, evaluator, external_value):
        self.sheet = sheet
        self._evaluator = evaluator
        self._external_value = external_value

    def local_cell(self, cell):
        return self._evaluator(self.sheet, cell)

    def local_range(self, bounds):
        r0, c0, r1, c1 = bounds
        if (r1 - r0 + 1) * (c1 - c0 + 1) > MAX_RANGE_CELLS:
            raise EvalError("#VALUE!")
        out = []
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                out.append(self._evaluator(self.sheet, format_ref(c, r)))
        return out

    def _call_external(self, alias, sheet, cell):
        if self._external_value is None:
            raise EvalError("#REF!")
        try:
            value = self._external_value(alias, sheet, cell)
        except FormulaError as exc:
            raise EvalError("#REF!" if exc.code == "invalid_ref" else "#VALUE!")
        if isinstance(value, dict) and "value" in value and "valueType" in value:
            value = value["value"]
        return value

    def external_cell(self, alias, sheet, cell):
        return self._call_external(alias, sheet, cell)

    def external_range(self, alias, sheet, bounds):
        r0, c0, r1, c1 = bounds
        if (r1 - r0 + 1) * (c1 - c0 + 1) > MAX_RANGE_CELLS:
            raise EvalError("#VALUE!")
        out = []
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                out.append(self._call_external(alias, sheet, format_ref(c, r)))
        return out


def default_view_state():
    return {"filter": None, "sort": None, "lastSort": None}


class Workbook:
    def __init__(self, display_name="Untitled"):
        self.display_name = display_name
        self.sheet_order = []
        self.sheets = {}
        # Optional EXT-A04 view/identity state.  Old snapshots without these keys
        # keep the exact legacy serialization shape (no extra top-level keys).
        self.row_identities = {}
        self.view_state = {}
        self.ext_state_explicit = False
        # Optional EXT-A06 pivot/chart records (empty => legacy snapshot shape unchanged).
        self.pivots = []
        self.charts = []
        # Optional EXT-A05 style/print-view state (empty => legacy snapshot shape unchanged).
        self.borders = {}
        self.number_formats = {}
        self.freeze_panes = {}
        self.page_setup = {}
        self.print_areas = {}
        self.page_breaks = {}

    # ---------------- construction / snapshot ----------------
    @classmethod
    def from_snapshot(cls, data):
        if not isinstance(data, dict) or data.get("schema") != SCHEMA:
            raise ValueError("invalid workbook snapshot schema")
        wb = cls(display_name=str(data.get("displayName") or "Untitled"))
        sheets = data.get("sheets")
        if not isinstance(sheets, list):
            raise ValueError("workbook snapshot missing sheets")
        for item in sheets:
            if not isinstance(item, dict):
                raise ValueError("sheet entry must be an object")
            name = str(item.get("name") or "")
            if not name:
                raise ValueError("sheet name required")
            wb.ensure_sheet(name)
            cells = item.get("cells") or {}
            if not isinstance(cells, dict):
                raise ValueError("sheet cells must be an object")
            for raw_addr, rec in cells.items():
                info = parse_ref(raw_addr)
                addr = format_ref(info["col"], info["row"])
                rec = copy.deepcopy(rec)
                if rec.get("valueType") not in VALUE_TYPES:
                    raise ValueError(f"invalid valueType for {name}!{addr}")
                if rec["valueType"] == "formulaText":
                    if not isinstance(rec.get("value"), str) or not rec["value"].startswith("="):
                        raise ValueError(f"invalid formula cell {name}!{addr}")
                    rec.setdefault("cachedValue", None)
                    rec.setdefault("cachedType", "null")
                elif rec["valueType"] == "null":
                    continue
                wb.sheets[name][addr] = rec
        if not wb.sheet_order:
            wb.ensure_sheet("Sheet1")
        row_meta = data.get("rowIdentities")
        view_meta = data.get("viewState")
        if row_meta is not None or view_meta is not None:
            wb.ext_state_explicit = True
        if row_meta is not None:
            if not isinstance(row_meta, dict):
                raise ValueError("rowIdentities must be an object")
            for sheet, info in row_meta.items():
                if sheet not in wb.sheets:
                    raise ValueError(f"rowIdentities references unknown sheet {sheet!r}")
                if not isinstance(info, dict):
                    raise ValueError("row identity entry must be an object")
                counter = info.get("counter")
                if isinstance(counter, bool) or not isinstance(counter, int) or counter < 0:
                    raise ValueError("row identity counter must be a non-negative integer")
                raw_rows = info.get("rows")
                if not isinstance(raw_rows, dict):
                    raise ValueError("row identity rows must be an object")
                rows = {}
                seen_ids = set()
                for raw_row, rid in raw_rows.items():
                    try:
                        row_num = int(raw_row)
                    except (TypeError, ValueError):
                        raise ValueError("row identity key must be an integer row number")
                    if row_num < 1 or row_num > 1048576:
                        raise ValueError("row identity row out of range")
                    if not isinstance(rid, str) or not rid or rid in seen_ids:
                        raise ValueError("row identity id must be a unique non-empty string")
                    seen_ids.add(rid)
                    rows[row_num] = rid
                wb.row_identities[sheet] = {"counter": counter, "rows": rows}
        if view_meta is not None:
            if not isinstance(view_meta, dict):
                raise ValueError("viewState must be an object")
            for sheet, info in view_meta.items():
                if sheet not in wb.sheets:
                    raise ValueError(f"viewState references unknown sheet {sheet!r}")
                if not isinstance(info, dict):
                    raise ValueError("view state entry must be an object")
                filt = copy.deepcopy(info.get("filter"))
                sort_spec = copy.deepcopy(info.get("sort"))
                last_sort = copy.deepcopy(info.get("lastSort"))
                if filt is not None and not isinstance(filt, dict):
                    raise ValueError("view filter state must be an object or null")
                if sort_spec is not None and not isinstance(sort_spec, dict):
                    raise ValueError("view sort state must be an object or null")
                if last_sort is not None and not isinstance(last_sort, dict):
                    raise ValueError("view lastSort state must be an object or null")
                wb.view_state[sheet] = {"filter": filt, "sort": sort_spec,
                                        "lastSort": last_sort}
        if data.get("pivots") is not None:
            if not isinstance(data.get("pivots"), list):
                raise ValueError("pivots must be a list")
            from .pivot import validate_pivot_record
            wb.pivots = [validate_pivot_record(item) for item in data.get("pivots")]
        if data.get("charts") is not None:
            if not isinstance(data.get("charts"), list):
                raise ValueError("charts must be a list")
            from .pivot import validate_chart_record
            wb.charts = [validate_chart_record(item) for item in data.get("charts")]
        if data.get("styles") is not None:
            try:
                styles_state = validate_styles_state(data.get("styles"), set(wb.sheets))
            except ValueError as exc:
                raise ValueError("invalid styles snapshot: %s" % exc)
            wb.borders = styles_state["borders"]
            wb.number_formats = styles_state["numberFormats"]
        if data.get("printView") is not None:
            try:
                print_state = validate_print_view_state(data.get("printView"),
                                                        set(wb.sheets))
            except ValueError as exc:
                raise ValueError("invalid printView snapshot: %s" % exc)
            wb.freeze_panes = print_state["freezePanes"]
            wb.page_setup = print_state["pageSetup"]
            wb.print_areas = print_state["printArea"]
            wb.page_breaks = print_state["pageBreaks"]
        return wb

    @classmethod
    def empty(cls, display_name="Untitled", sheet_name="Sheet1"):
        wb = cls(display_name=display_name)
        wb.ensure_sheet(sheet_name)
        return wb

    def to_snapshot(self):
        sheets = []
        for name in self.sheet_order:
            cells = self.sheets.get(name, {})
            sorted_cells = {}
            for addr in sorted(cells):
                sorted_cells[addr] = copy.deepcopy(cells[addr])
            sheets.append({"name": name, "cells": sorted_cells})
        snap = {"schema": SCHEMA, "displayName": self.display_name, "sheets": sheets}
        if self.ext_state_explicit:
            self._sync_row_identities()
            row_identities = {}
            view_state = {}
            for name in self.sheet_order:
                info = self.row_identities.get(name, {"counter": 0, "rows": {}})
                row_identities[name] = {
                    "counter": info["counter"],
                    "rows": {str(r): info["rows"][r] for r in sorted(info["rows"])},
                }
                view_state[name] = copy.deepcopy(
                    self.view_state.get(name, default_view_state()))
            snap["rowIdentities"] = row_identities
            snap["viewState"] = view_state
        if self.pivots:
            snap["pivots"] = copy.deepcopy(self.pivots)
        if self.charts:
            snap["charts"] = copy.deepcopy(self.charts)
        styles_snap = styles_to_snapshot(self.borders, self.number_formats,
                                         self.sheet_order)
        if styles_snap is not None:
            snap["styles"] = styles_snap
        print_snap = print_view_to_snapshot(self.freeze_panes, self.page_setup,
                                            self.print_areas, self.page_breaks,
                                            self.sheet_order)
        if print_snap is not None:
            snap["printView"] = print_snap
        return snap

    # ---------------- EXT-A04 row identity helpers ----------------
    def sheet_cell_max_row(self, sheet):
        max_row = 0
        for addr in self.sheets.get(sheet, {}):
            row = parse_ref(addr)["row"]
            if row > max_row:
                max_row = row
        return max_row

    def sheet_max_row(self, sheet):
        max_row = self.sheet_cell_max_row(sheet)
        if self.ext_state_explicit and sheet in self.row_identities:
            rows = self.row_identities[sheet]["rows"]
            if rows and max(rows) > max_row:
                max_row = max(rows)
        return max_row

    def _sync_row_identities(self):
        for sheet in self.sheet_order:
            info = self.row_identities.setdefault(sheet, {"counter": 0, "rows": {}})
            rows = info["rows"]
            max_row = self.sheet_cell_max_row(sheet)
            if rows and max(rows) > max_row:
                max_row = max(rows)
            for r in range(1, max_row + 1):
                if r in rows:
                    continue
                existing = set(rows.values())
                while True:
                    info["counter"] += 1
                    candidate = "row-%04d" % info["counter"]
                    if candidate not in existing:
                        break
                rows[r] = candidate
            self.view_state.setdefault(sheet, default_view_state())

    def ensure_row_identities(self, sheet):
        self.ext_state_explicit = True
        info = self.row_identities.setdefault(sheet, {"counter": 0, "rows": {}})
        max_row = self.sheet_cell_max_row(sheet)
        if info["rows"] and max(info["rows"]) > max_row:
            max_row = max(info["rows"])
        existing = set(info["rows"].values())
        for r in range(1, max_row + 1):
            if r in info["rows"]:
                continue
            while True:
                info["counter"] += 1
                candidate = "row-%04d" % info["counter"]
                if candidate not in existing:
                    break
            info["rows"][r] = candidate
            existing.add(candidate)
        self.view_state.setdefault(sheet, default_view_state())
        return info["rows"]

    def row_id_for(self, sheet, row):
        if self.ext_state_explicit:
            info = self.row_identities.get(sheet)
            if info and row in info["rows"]:
                return info["rows"][row]
        return "row-%04d" % row

    def snapshot_json(self):
        return json.dumps(self.to_snapshot(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    def clone(self):
        return Workbook.from_snapshot(self.to_snapshot())

    def ensure_sheet(self, name):
        if name not in self.sheets:
            self.sheets[name] = {}
            self.sheet_order.append(name)
            if self.ext_state_explicit:
                self.row_identities.setdefault(name, {"counter": 0, "rows": {}})
                self.view_state.setdefault(name, default_view_state())
        return name

    def remove_sheet(self, name):
        if name in self.sheets:
            del self.sheets[name]
            self.sheet_order.remove(name)
            self.row_identities.pop(name, None)
            self.view_state.pop(name, None)
            self.borders.pop(name, None)
            self.number_formats.pop(name, None)
            self.freeze_panes.pop(name, None)
            self.page_setup.pop(name, None)
            self.print_areas.pop(name, None)
            self.page_breaks.pop(name, None)

    # ---------------- cell access ----------------
    def get_record(self, sheet, addr):
        info = parse_ref(addr)
        addr = format_ref(info["col"], info["row"])
        rec = self.sheets.get(sheet, {}).get(addr)
        return copy.deepcopy(rec) if rec is not None else None

    def set_record(self, sheet, addr, record):
        self.ensure_sheet(sheet)
        info = parse_ref(addr)
        addr = format_ref(info["col"], info["row"])
        if record is None or record.get("valueType") == "null":
            self.sheets[sheet].pop(addr, None)
        else:
            self.sheets[sheet][addr] = copy.deepcopy(record)
        return addr

    def effective_value(self, sheet, addr):
        rec = self.get_record(sheet, addr)
        if rec is None:
            return None
        if rec["valueType"] == "formulaText":
            return rec.get("cachedValue")
        return rec.get("value")

    def effective_type(self, sheet, addr):
        rec = self.get_record(sheet, addr)
        if rec is None:
            return "null"
        if rec["valueType"] == "formulaText":
            return rec.get("cachedType") or "null"
        return rec["valueType"]

    def effective_payload(self, sheet, addr):
        return {"value": self.effective_value(sheet, addr),
                "valueType": self.effective_type(sheet, addr)}

    # ---------------- formula recalculation ----------------
    def _formula_info(self):
        info = {}
        for sheet in self.sheet_order:
            for addr, rec in sorted(self.sheets.get(sheet, {}).items()):
                if rec.get("valueType") != "formulaText":
                    continue
                try:
                    ast, local, external = validate_formula(rec["value"])
                except FormulaError:
                    raise
                info[(sheet, addr)] = (ast, local, external)
        return info

    @staticmethod
    def _detect_cycle(info):
        formula_keys = set(info.keys())
        deps = {}
        for key, (ast, local, external) in info.items():
            sheet, addr = key
            out = []
            for r0, c0, r1, c1 in local:
                if (r1 - r0 + 1) * (c1 - c0 + 1) > MAX_RANGE_CELLS:
                    raise FormulaError("invalid_request", "range too large",
                                       {"sheet": sheet, "cell": addr})
                for r in range(r0, r1 + 1):
                    for c in range(c0, c1 + 1):
                        dep = (sheet, format_ref(c, r))
                        if dep in formula_keys:
                            out.append(dep)
            deps[key] = out
        state = {}
        stack = []

        def dfs(key):
            state[key] = 1
            stack.append(key)
            for dep in deps.get(key, []):
                if state.get(dep, 0) == 1:
                    idx = stack.index(dep)
                    path = [f"{s}!{a}" for s, a in stack[idx:]] + [f"{dep[0]}!{dep[1]}"]
                    raise FormulaError("cycle_detected", "formula references form a cycle",
                                       {"path": path})
                if state.get(dep, 0) == 0:
                    dfs(dep)
            stack.pop()
            state[key] = 2

        for key in sorted(formula_keys):
            if state.get(key, 0) == 0:
                dfs(key)

    def recalculate(self, external_value=None):
        """Validate cycles and refresh every formula cell's cached value."""
        info = self._formula_info()
        self._detect_cycle(info)
        memo = {}

        def eval_cell(sheet, addr):
            key = (sheet, addr)
            if key in memo:
                return memo[key]
            rec = self.sheets.get(sheet, {}).get(addr)
            if rec is None:
                return None
            if rec.get("valueType") != "formulaText":
                return rec.get("value")
            ast = info[key][0]
            ctx = _EvalContext(sheet, eval_cell, external_value)
            try:
                value = evaluate_ast(ast, ctx)
                if isinstance(value, (list, tuple)):
                    raise EvalError("#VALUE!")
                ctype = _cached_type(value)
            except EvalError as exc:
                value, ctype = exc.value, "error"
            except FormulaError as exc:
                if exc.code == "invalid_ref":
                    value, ctype = "#REF!", "error"
                else:
                    value, ctype = "#VALUE!", "error"
            memo[key] = value
            result = {"value": value, "cachedType": ctype}
            memo[("__res__", key)] = result
            return value

        for (sheet, addr) in info:
            rec = self.sheets[sheet][addr]
            key = (sheet, addr)
            eval_cell(sheet, addr)
            res = memo[("__res__", key)]
            rec["cachedValue"] = copy.deepcopy(res["value"])
            rec["cachedType"] = res["cachedType"]
        return self

    def compute_formula_cell(self, sheet, addr, external_value=None):
        """Compute one formula cell from current local caches/external callback."""
        rec = self.get_record(sheet, addr)
        if rec is None or rec.get("valueType") != "formulaText":
            raise FormulaError("invalid_request", f"{sheet}!{addr} is not a formula cell")
        ast = parse_formula(rec["value"])

        def local_value(sheet_name, cell):
            r = self.sheets.get(sheet_name, {}).get(cell)
            if r is None:
                return None
            if r.get("valueType") == "formulaText":
                return r.get("cachedValue")
            return r.get("value")

        ctx = _EvalContext(sheet, local_value, external_value)
        try:
            value = evaluate_ast(ast, ctx)
            if isinstance(value, (list, tuple)):
                raise EvalError("#VALUE!")
            return value, _cached_type(value)
        except EvalError as exc:
            return exc.value, "error"
        except FormulaError as exc:
            if exc.code == "invalid_ref":
                return "#REF!", "error"
            return "#VALUE!", "error"

    def external_dependencies(self):
        """Return {(sheet, addr): [(alias, ref_sheet, (r0,c0,r1,c1)), ...]}."""
        info = self._formula_info()
        out = {}
        for (sheet, addr), (_ast, _local, external) in info.items():
            if external:
                out[(sheet, addr)] = list(external)
        return out

    def apply_external_cache(self, sheet, addr, value, value_type):
        rec = self.sheets.get(sheet, {}).get(addr)
        if rec is None or rec.get("valueType") != "formulaText":
            raise ValueError("external cache target must be a formula cell")
        if rec.get("cachedValue") == value and rec.get("cachedType") == value_type:
            return False
        rec["cachedValue"] = copy.deepcopy(value)
        rec["cachedType"] = value_type
        return True

    # ---------------- informational ----------------
    def iter_cells(self):
        for sheet in self.sheet_order:
            for addr in sorted(self.sheets.get(sheet, {})):
                yield sheet, addr, copy.deepcopy(self.sheets[sheet][addr])

    def summary(self):
        snap = self.to_snapshot()
        digest = hashlib.sha256(canonical_json(snap).encode("utf-8")).hexdigest()
        cells = {}
        formula_count = 0
        for sheet in self.sheet_order:
            for addr, rec in sorted(self.sheets.get(sheet, {}).items()):
                cells[f"{sheet}!{addr}"] = copy.deepcopy(rec)
                if rec.get("valueType") == "formulaText":
                    formula_count += 1
        return {
            "schema": SCHEMA,
            "displayName": self.display_name,
            "sha256": digest,
            "sheetCount": len(self.sheet_order),
            "cellCount": len(cells),
            "formulaCount": formula_count,
            "cells": cells,
        }
