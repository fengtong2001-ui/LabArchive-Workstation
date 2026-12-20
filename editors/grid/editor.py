"""Headless spreadsheet editor session: selection, editing, rectangle paste, fill,
formula recalculation, undo/redo, cross-file references and STORE-01 draft hooks.

Imports only the Python standard library and sibling modules (no core/shell/hosts/
adapter engine imports); storage and link services are injected via ports.
"""
from __future__ import annotations

import copy
import json
import re

from .address import (AddressError, bounds_to_a1, expand_range, format_ref, parse_bounds,
                      parse_ref, translate_ref_text)
from .envelope import CONTRACT_VERSION, ok, error_response
from .formula import FormulaError, parse_formula, translate_formula, validate_formula
from .hub import GridLinkHub
from .pivot import (PivotError, compute_pivot_data, make_chart_record,
                    make_pivot_record, mark_pivots_stale, normalize_chart_spec,
                    normalize_pivot_spec, rebase_chart_record)
from .style import (STYLE_SNAPSHOT_SCHEMA, StyleError, apply_border_state,
                    compute_print_plan, effective_border, effective_record,
                    format_record, format_value, freeze_payload,
                    normalize_border_color, normalize_border_edges,
                    normalize_border_style, normalize_breaks,
                    normalize_cell_address, normalize_freeze_counts,
                    normalize_number_format, normalize_page_setup,
                    normalize_range, validate_breaks_in_area, DEFAULT_PAGE_SETUP)
from .views import (GridViewError, column_index, make_sort_key, matches_condition,
                    normalize_sort_keys, parse_column_spec, record_effective,
                    validate_filter)
from .workbook import Workbook, default_view_state

CANONICAL_NUMBER_RE = re.compile(r"^-?(0|[1-9][0-9]*)(\.[0-9]+)?$")


class GridStoreError(RuntimeError):
    def __init__(self, response):
        self.response = response
        super().__init__("grid store error")


def _snapshot_cells(snapshot):
    out = {}
    for sh in snapshot.get("sheets", []):
        for addr, rec in (sh.get("cells") or {}).items():
            out[(sh["name"], addr)] = rec
    return out


class GridSession:
    def __init__(self, workbook_id, asset_id=None, display_name=None, snapshot=None,
                 session_id=None, project_id="proj:lab:001", link_hub=None,
                 sheet_name="Sheet1"):
        self.workbook_id = workbook_id
        self.asset_id = asset_id or f"asset:{workbook_id}"
        self.session_id = session_id or f"grid-session:{workbook_id}"
        self.project_id = project_id
        self.display_name = display_name or (snapshot or {}).get("displayName") or "Untitled"
        if snapshot is not None:
            self.workbook = Workbook.from_snapshot(snapshot)
            self.workbook.display_name = self.display_name
        else:
            self.workbook = Workbook.empty(self.display_name, sheet_name)
        self.revision = 1
        self.tx_counter = 0
        self.event_seq = 0
        self.trace_seq = 0
        self.events = []
        self.selection = {"sheet": self.workbook.sheet_order[0], "anchor": "A1", "focus": "A1"}
        self.editing = None
        self.clipboard = None
        self.undo_stack = []
        self.redo_stack = []
        self.external_update_count = 0
        self.external_update_log = []
        self.link_hub = None
        self.store = None
        self.store_session_id = None
        self.store_base_rev = None
        self.store_asset_id = None
        self._last_persisted_text = None
        self.store_last_draft = None
        self.store_last_commit = None
        self._commit_receipts = {}
        if link_hub is not None:
            self.attach_link_hub(link_hub)

    # ---------------- misc helpers ----------------
    def _trace(self):
        self.trace_seq += 1
        return f"grid-{self.trace_seq:04d}"

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions, trace_id=self._trace())

    def _ok(self, **fields):
        return ok(**fields)

    def _err_from_formula(self, exc):
        if exc.code == "cycle_detected":
            return self._err("cycle_detected", exc.message, reason="cycle_detected",
                             details=exc.details, recoverable=False, actions=("none",))
        if exc.code == "invalid_ref":
            return self._err("invalid_ref", exc.message, reason="invalid_ref",
                             details=exc.details, recoverable=True, actions=("reselect",))
        if exc.code == "unsupported_operation":
            return self._err("unsupported_operation", exc.message,
                             reason="unsupported_operation", details=exc.details,
                             recoverable=False, actions=("reselect",))
        return self._err(exc.code if exc.code in (
            "invalid_request", "validation_failed", "not_found", "unsupported_capability") else "invalid_request",
            exc.message, reason=exc.code, details=exc.details)

    def attach_link_hub(self, hub):
        if not isinstance(hub, GridLinkHub):
            # duck-typed hubs are accepted if they expose register_session
            pass
        res = hub.register_session(self)
        if isinstance(res, dict) and res.get("ok") is False:
            raise ValueError(res.get("error"))
        self.link_hub = hub
        return self._ok(sessionId=self.session_id, assetId=self.asset_id)

    def bind_alias(self, alias, asset_id):
        if self.link_hub is None:
            return self._err("invalid_request", "no link hub attached", reason="no_link_hub")
        try:
            res = self.link_hub.bind_alias(alias, asset_id)
        except FormulaError as exc:
            return self._err_from_formula(exc)
        return self._ok(**res)

    # ---------------- selection ----------------
    def _valid_sheet(self, sheet=None):
        name = sheet or self.selection["sheet"]
        if name not in self.workbook.sheets:
            self.workbook.ensure_sheet(name)
        return name

    def select_cell(self, cell, sheet=None):
        try:
            info = parse_ref(cell)
            addr = format_ref(info["col"], info["row"])
        except AddressError as exc:
            return self._err_from_formula(FormulaError(exc.code, exc.message))
        name = self._valid_sheet(sheet)
        self.selection = {"sheet": name, "anchor": addr, "focus": addr}
        return self._ok(selection=self.selection_info())

    def select_range(self, a1_range, sheet=None):
        try:
            r0, c0, r1, c1 = parse_bounds(a1_range)
        except AddressError as exc:
            return self._err_from_formula(FormulaError(exc.code, exc.message))
        name = self._valid_sheet(sheet)
        self.selection = {"sheet": name, "anchor": format_ref(c0, r0),
                          "focus": format_ref(c1, r1)}
        return self._ok(selection=self.selection_info())

    def extend_selection_to(self, cell, sheet=None):
        try:
            info = parse_ref(cell)
            addr = format_ref(info["col"], info["row"])
        except AddressError as exc:
            return self._err_from_formula(FormulaError(exc.code, exc.message))
        name = self._valid_sheet(sheet)
        if sheet is not None and sheet != self.selection["sheet"]:
            return self._err("invalid_request", "selection extension must stay on one sheet",
                             reason="invalid_selection")
        self.selection["focus"] = addr
        self.selection["sheet"] = name
        return self._ok(selection=self.selection_info())

    def selection_bounds(self):
        return parse_bounds(self.selection["anchor"] + ":" + self.selection["focus"])

    def selection_range(self):
        return bounds_to_a1(*self.selection_bounds())

    def selection_info(self):
        r0, c0, r1, c1 = self.selection_bounds()
        return {"sheet": self.selection["sheet"], "anchor": self.selection["anchor"],
                "focus": self.selection["focus"],
                "range": bounds_to_a1(r0, c0, r1, c1),
                "bounds": {"startRow": r0, "startColumn": c0, "endRow": r1, "endColumn": c1}}

    # ---------------- cell reading ----------------
    def get_cell(self, cell, sheet=None):
        name = self._valid_sheet(sheet)
        try:
            info = parse_ref(cell)
            addr = format_ref(info["col"], info["row"])
        except AddressError as exc:
            return self._err_from_formula(FormulaError(exc.code, exc.message))
        rec = self.workbook.get_record(name, addr)
        return self._ok(sheet=name, address=addr, record=rec,
                        valueType=self.workbook.effective_type(name, addr),
                        value=self.workbook.effective_value(name, addr),
                        formula=(rec.get("value") if rec and rec.get("valueType") == "formulaText" else None))

    def cell_record(self, cell, sheet=None):
        res = self.get_cell(cell, sheet)
        return res.get("record") if res.get("ok") else None

    def cell_value(self, cell, sheet=None):
        res = self.get_cell(cell, sheet)
        return res.get("value") if res.get("ok") else None

    def cell_type(self, cell, sheet=None):
        res = self.get_cell(cell, sheet)
        return res.get("valueType") if res.get("ok") else None

    def summary(self):
        return self.workbook.summary()

    def snapshot(self):
        return self.workbook.to_snapshot()

    # ---------------- edit session ----------------
    def _cell_text_for_edit(self, sheet, addr):
        rec = self.workbook.get_record(sheet, addr)
        if rec is None:
            return ""
        if rec["valueType"] == "formulaText":
            return rec["value"]
        val = rec.get("value")
        if val is None:
            return ""
        if isinstance(val, bool):
            return "TRUE" if val else "FALSE"
        return str(val)

    def begin_edit(self, cell=None, sheet=None):
        if self.editing is not None:
            return self._err("invalid_command", "an edit is already active", reason="already_editing")
        name = self._valid_sheet(sheet)
        target = cell or self.selection["anchor"]
        try:
            info = parse_ref(target)
            addr = format_ref(info["col"], info["row"])
        except AddressError as exc:
            return self._err_from_formula(FormulaError(exc.code, exc.message))
        self.select_cell(addr, name)
        text = self._cell_text_for_edit(name, addr)
        self.editing = {"sheet": name, "cell": addr, "initialText": text, "text": text}
        return self._ok(sessionId=self.session_id, editing=True, sheet=name, cell=addr,
                        initialText=text, text=text)

    def update_edit(self, text):
        if self.editing is None:
            return self._err("invalid_command", "no active edit", reason="not_editing")
        if not isinstance(text, str):
            return self._err("invalid_request", "edit text must be a string", reason="invalid_text")
        self.editing["text"] = text
        return self._ok(sessionId=self.session_id, editing=True, cell=self.editing["cell"],
                        text=text)

    def cancel_edit(self):
        if self.editing is None:
            return self._err("invalid_command", "no active edit", reason="not_editing")
        cell = self.editing["cell"]
        self.editing = None
        return self._ok(sessionId=self.session_id, editing=False, cell=cell)

    def commit_edit(self, text=None, command_id=None):
        if self.editing is None:
            return self._err("invalid_command", "no active edit", reason="not_editing")
        if text is not None:
            if not isinstance(text, str):
                return self._err("invalid_request", "edit text must be a string", reason="invalid_text")
            self.editing["text"] = text
        cell = self.editing["cell"]
        sheet = self.editing["sheet"]
        res = self.edit_cell(cell, self.editing["text"], sheet=sheet, command_id=command_id)
        if res.get("ok"):
            self.editing = None
        return res

    # ---------------- record creation / mutation core ----------------
    def _record_from_text(self, text):
        if not isinstance(text, str):
            raise FormulaError("invalid_request", "cell input must be a string")
        if text == "":
            return None
        if text.startswith("'"):
            return {"valueType": "text", "value": text[1:]}
        if text.startswith("="):
            parse_formula(text)
            return {"valueType": "formulaText", "value": text,
                    "cachedValue": None, "cachedType": "null"}
        if CANONICAL_NUMBER_RE.match(text):
            if "." in text:
                return {"valueType": "number", "value": float(text)}
            return {"valueType": "number", "value": int(text)}
        return {"valueType": "text", "value": text}

    def _record_from_value(self, value, value_type=None):
        if value_type is None:
            if value is None:
                value_type = "null"
            elif isinstance(value, bool):
                value_type = "boolean"
            elif isinstance(value, (int, float)):
                value_type = "number"
            elif isinstance(value, str):
                value_type = "formulaText" if value.startswith("=") else "text"
            else:
                raise FormulaError("invalid_request", "unsupported cell value type")
        if value_type == "null":
            return None
        if value_type == "formulaText":
            if not isinstance(value, str) or not value.startswith("="):
                raise FormulaError("invalid_request", "formula value must start with '='")
            parse_formula(value)
            return {"valueType": "formulaText", "value": value,
                    "cachedValue": None, "cachedType": "null"}
        if value_type == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise FormulaError("invalid_request", "number cell requires int or float")
            return {"valueType": "number", "value": value}
        if value_type == "boolean":
            if not isinstance(value, bool):
                raise FormulaError("invalid_request", "boolean cell requires bool")
            return {"valueType": "boolean", "value": value}
        if value_type in ("text", "date"):
            if not isinstance(value, str):
                raise FormulaError("invalid_request", f"{value_type} cell requires string")
            return {"valueType": value_type, "value": value}
        raise FormulaError("invalid_request", f"unsupported valueType {value_type!r}")

    def _external_callback(self):
        if self.link_hub is None:
            return None
        return lambda alias, sheet, cell: self.link_hub.resolve_external(alias, sheet, cell)

    def _validate_external_refs(self, wb):
        deps = wb.external_dependencies()
        for (sheet, addr), refs in deps.items():
            for alias, ref_sheet, bounds in refs:
                if self.link_hub is None:
                    raise FormulaError("invalid_ref",
                                       "external reference requires a link hub",
                                       {"alias": alias, "sheet": sheet, "cell": addr})
                if alias not in self.link_hub.aliases:
                    raise FormulaError("invalid_ref", f"unknown external alias {alias!r}",
                                       {"alias": alias, "sheet": sheet, "cell": addr})
                if self.link_hub.aliases[alias] not in self.link_hub.sessions:
                    raise FormulaError("invalid_ref",
                                       f"external asset {self.link_hub.aliases[alias]!r} is not open",
                                       {"alias": alias, "sheet": sheet, "cell": addr})

    def _cell_key(self, sheet, addr):
        return f"{sheet}!{addr}"

    def _target_ref(self, sheet, addr, revision):
        return {"projectId": self.project_id, "assetId": self.asset_id,
                "objectId": f"cell:{sheet}!{addr}", "kind": "cell",
                "selector": {"kind": "sheet.cell", "sheet": sheet, "cell": addr},
                "revision": revision}

    def _patch_ops(self, from_snapshot, to_snapshot, revision):
        a = _snapshot_cells(from_snapshot)
        b = _snapshot_cells(to_snapshot)
        ops = []
        for sheet, addr in sorted(set(a) | set(b)):
            if a.get((sheet, addr)) == b.get((sheet, addr)):
                continue
            target = self._target_ref(sheet, addr, revision)
            if (sheet, addr) not in b:
                ops.append({"op": "unset", "target": target})
            else:
                rec = b[(sheet, addr)]
                op = {"op": "set", "target": target, "value": rec.get("value"),
                      "valueType": rec.get("valueType")}
                if (sheet, addr) in a:
                    op["previousValue"] = a[(sheet, addr)].get("value")
                ops.append(op)
        return ops

    def _diff_cells(self, old_snapshot, new_snapshot):
        a = _snapshot_cells(old_snapshot)
        b = _snapshot_cells(new_snapshot)
        changes = []
        for sheet, addr in sorted(set(a) | set(b)):
            if a.get((sheet, addr)) != b.get((sheet, addr)):
                changes.append({"sheet": sheet, "addr": addr,
                                "old": copy.deepcopy(a.get((sheet, addr))),
                                "new": copy.deepcopy(b.get((sheet, addr)))})
        return changes

    def _changed_range(self, changes):
        if not changes:
            sheet = self.selection["sheet"]
            return {"assetId": self.asset_id, "range": f"{sheet}!A1",
                    "selector": {"kind": "sheet.cell", "sheet": sheet, "cell": "A1"}}
        sheet = changes[0]["sheet"]
        row_min = col_min = None
        row_max = col_max = 0
        for item in changes:
            if item["sheet"] != sheet:
                continue
            info = parse_ref(item["addr"])
            r, c = info["row"], info["col"]
            row_min = r if row_min is None else min(row_min, r)
            row_max = max(row_max, r)
            col_min = c if col_min is None else min(col_min, c)
            col_max = max(col_max, c)
        range_text = bounds_to_a1(row_min, col_min, row_max, col_max)
        if row_min == row_max and col_min == col_max:
            selector = {"kind": "sheet.cell", "sheet": sheet, "cell": range_text}
        else:
            selector = {"kind": "sheet.range", "sheet": sheet, "range": range_text}
        return {"assetId": self.asset_id, "range": f"{sheet}!{range_text}", "selector": selector}

    def _emit_dataset_event(self, transaction_id, changed_range, next_rev, description, changes):
        self.event_seq += 1
        ev = {"contractVersion": CONTRACT_VERSION,
              "eventId": f"grid-evt-{self.event_seq:04d}", "seq": self.event_seq,
              "type": "DatasetChanged", "sessionId": self.session_id,
              "transactionId": transaction_id, "assetId": self.asset_id,
              "changedRange": copy.deepcopy(changed_range), "nextRev": next_rev,
              "versionVector": {self.asset_id: next_rev},
              "payload": {"description": description,
                          "changedCells": [f"{c['sheet']}!{c['addr']}" for c in changes]}}
        self.events.append(ev)
        return ev

    def _commit_workbook(self, new_wb, description, command_id=None, mode="apply",
                         stack_entry=None):
        old_snapshot = self.workbook.to_snapshot()
        old_workbook = self.workbook
        try:
            self._validate_external_refs(new_wb)
            new_wb.recalculate(self._external_callback())
        except FormulaError as exc:
            return self._err_from_formula(exc)
        if mode == "apply" and new_wb.sheets != old_workbook.sheets:
            mark_pivots_stale(new_wb)
        new_snapshot = new_wb.to_snapshot()
        if new_snapshot == old_snapshot and mode == "apply":
            return self._ok(sessionId=self.session_id, noChange=True,
                            baseRev=f"g{self.revision}", nextRev=f"g{self.revision}",
                            changedCells=[])
        self.workbook = new_wb
        hub_result = None
        if self.link_hub is not None and self.asset_id:
            try:
                hub_result = self.link_hub.after_local_change(self, old_snapshot, new_snapshot)
            except FormulaError as exc:
                self.workbook = old_workbook
                return self._err_from_formula(exc)
        new_after = self.workbook.to_snapshot()
        changes = self._diff_cells(old_snapshot, new_after)
        old_rev = f"g{self.revision}"
        self.revision += 1
        next_rev = f"g{self.revision}"
        self.tx_counter += 1
        transaction_id = f"grid-tx-{self.tx_counter:04d}"
        if command_id is None:
            command_id = f"grid-cmd-{self.tx_counter:04d}"
        changed_range = self._changed_range(changes)
        inverse = self._patch_ops(new_after, old_snapshot, next_rev)
        if not inverse:
            # View-state-only transaction (filter apply/clear or already-ordered sort):
            # keep ApplyResult/UndoResult schema-valid with a harmless anchor cell op;
            # real view restoration is carried by the snapshot stored on the undo stack.
            view_old = old_snapshot.get("viewState") or {}
            view_new = new_after.get("viewState") or {}
            changed_sheets = [sh for sh in self.workbook.sheet_order
                              if view_old.get(sh) != view_new.get(sh)]
            anchor_sheet = changed_sheets[0] if changed_sheets else self.selection["sheet"]
            anchor_rec = _snapshot_cells(new_after).get((anchor_sheet, "A1"))
            anchor_target = self._target_ref(anchor_sheet, "A1", next_rev)
            if anchor_rec is None:
                inverse = [{"op": "unset", "target": anchor_target}]
            else:
                inverse = [{"op": "set", "target": anchor_target,
                            "value": copy.deepcopy(anchor_rec.get("value")),
                            "valueType": anchor_rec.get("valueType"),
                            "previousValue": copy.deepcopy(anchor_rec.get("value"))}]
        event = self._emit_dataset_event(transaction_id, changed_range, next_rev,
                                         description, changes)
        entry = {"before": old_snapshot, "after": new_after, "description": description,
                 "transactionId": transaction_id, "changedRange": changed_range,
                 "commandId": command_id}
        if mode == "apply":
            self.undo_stack.append(entry)
            self.redo_stack.clear()
        elif mode == "undo":
            if self.undo_stack:
                self.undo_stack.pop()
            redo_entry = {"before": new_after, "after": old_snapshot,
                          "description": description,
                          "transactionId": stack_entry.get("transactionId") if stack_entry else transaction_id,
                          "changedRange": changed_range, "commandId": command_id}
            self.redo_stack.append(redo_entry)
        elif mode == "redo":
            if self.redo_stack:
                self.redo_stack.pop()
            undo_entry = {"before": old_snapshot, "after": new_after,
                          "description": description,
                          "transactionId": stack_entry.get("transactionId") if stack_entry else transaction_id,
                          "changedRange": changed_range, "commandId": command_id}
            self.undo_stack.append(undo_entry)
        base = {"sessionId": self.session_id, "commandId": command_id,
                "transactionId": transaction_id, "baseRev": old_rev, "nextRev": next_rev,
                "changedRange": changed_range, "inverse": inverse, "events": [event],
                "revision": self.revision}
        if mode == "undo":
            base["undoneTransactionId"] = stack_entry.get("transactionId") if stack_entry else None
            base["restoredRange"] = changed_range
            return self._ok(**base)
        if mode == "redo":
            base["redoneTransactionId"] = stack_entry.get("transactionId") if stack_entry else None
            return self._ok(**base)
        if hub_result is not None:
            base["linked"] = hub_result
        return self._ok(**base)

    def set_cell_value(self, cell, value, value_type=None, sheet=None, command_id=None):
        name = self._valid_sheet(sheet)
        try:
            info = parse_ref(cell)
            addr = format_ref(info["col"], info["row"])
            record = self._record_from_value(value, value_type)
        except (AddressError, FormulaError) as exc:
            if isinstance(exc, AddressError):
                exc = FormulaError(exc.code, exc.message)
            return self._err_from_formula(exc)
        new_wb = self.workbook.clone()
        new_wb.set_record(name, addr, record)
        return self._commit_workbook(new_wb, f"set {name}!{addr}", command_id=command_id)

    def edit_cell(self, cell, text, sheet=None, command_id=None):
        name = self._valid_sheet(sheet)
        try:
            info = parse_ref(cell)
            addr = format_ref(info["col"], info["row"])
            record = self._record_from_text(text)
        except (AddressError, FormulaError) as exc:
            if isinstance(exc, AddressError):
                exc = FormulaError(exc.code, exc.message)
            return self._err_from_formula(exc)
        new_wb = self.workbook.clone()
        new_wb.set_record(name, addr, record)
        return self._commit_workbook(new_wb, f"edit {name}!{addr}", command_id=command_id)

    # ---------------- rectangle copy / paste ----------------
    def copy_selection(self, sheet=None):
        name = self._valid_sheet(sheet)
        r0, c0, r1, c1 = self.selection_bounds()
        matrix = []
        for r in range(r0, r1 + 1):
            row = []
            for c in range(c0, c1 + 1):
                row.append(self.workbook.get_record(name, format_ref(c, r)))
            matrix.append(row)
        self.clipboard = {"sheet": name, "bounds": (r0, c0, r1, c1), "matrix": matrix}
        return self._ok(sessionId=self.session_id, copiedRange=f"{name}!{bounds_to_a1(r0, c0, r1, c1)}",
                        rows=len(matrix), columns=len(matrix[0]) if matrix else 0)

    def paste_clipboard(self, target_cell=None, sheet=None, command_id=None):
        if self.clipboard is None:
            return self._err("invalid_command", "clipboard is empty", reason="empty_clipboard")
        name = self._valid_sheet(sheet)
        target = target_cell or self.selection["anchor"]
        try:
            info = parse_ref(target)
            tr, tc = info["row"], info["col"]
            sr0, sc0, sr1, sc1 = self.clipboard["bounds"]
            row_delta, col_delta = tr - sr0, tc - sc0
            new_wb = self.workbook.clone()
            for i, row in enumerate(self.clipboard["matrix"]):
                for j, rec in enumerate(row):
                    dest = format_ref(tc + j, tr + i)
                    if rec is None:
                        new_wb.set_record(name, dest, None)
                        continue
                    new_rec = copy.deepcopy(rec)
                    if new_rec.get("valueType") == "formulaText":
                        new_rec["value"] = translate_formula(new_rec["value"], row_delta, col_delta)
                        new_rec["cachedValue"] = None
                        new_rec["cachedType"] = "null"
                    new_wb.set_record(name, dest, new_rec)
        except (AddressError, FormulaError) as exc:
            if isinstance(exc, AddressError):
                exc = FormulaError(exc.code, exc.message)
            return self._err_from_formula(exc)
        rows = len(self.clipboard["matrix"])
        cols = len(self.clipboard["matrix"][0]) if rows else 0
        res = self._commit_workbook(new_wb, f"paste {name}!{format_ref(tc, tr)}", command_id=command_id)
        if res.get("ok"):
            res["pastedRange"] = f"{name}!{bounds_to_a1(tr, tc, tr + rows - 1, tc + cols - 1)}"
        return res

    def fill_range(self, source_range, target_range, sheet=None, command_id=None):
        name = self._valid_sheet(sheet)
        try:
            sr0, sc0, sr1, sc1 = parse_bounds(source_range)
            tr0, tc0, tr1, tc1 = parse_bounds(target_range)
            if not (tr0 <= sr0 and tc0 <= sc0 and tr1 >= sr1 and tc1 >= sc1):
                raise FormulaError("invalid_request", "source range must be inside target range",
                                   {"source": source_range, "target": target_range})
            vertical = (sc0 == tc0 and sc1 == tc1 and (tr0 < sr0 or tr1 > sr1))
            horizontal = (sr0 == tr0 and sr1 == tr1 and (tc0 < sc0 or tc1 > sc1))
            if not vertical and not horizontal:
                raise FormulaError("invalid_request",
                                   "fill target must extend source in exactly one direction",
                                   {"source": source_range, "target": target_range})
            new_wb = self.workbook.clone()
            if vertical:
                seed_h = sr1 - sr0 + 1
                for r in range(tr0, tr1 + 1):
                    if sr0 <= r <= sr1:
                        continue
                    base_r = sr0 + ((r - sr0) % seed_h)
                    for c in range(tc0, tc1 + 1):
                        src_rec = self.workbook.get_record(name, format_ref(c, base_r))
                        dest = format_ref(c, r)
                        if src_rec is None:
                            new_wb.set_record(name, dest, None)
                            continue
                        rec = copy.deepcopy(src_rec)
                        if rec.get("valueType") == "formulaText":
                            rec["value"] = translate_formula(rec["value"], r - base_r, 0)
                            rec["cachedValue"] = None
                            rec["cachedType"] = "null"
                        new_wb.set_record(name, dest, rec)
            else:
                seed_w = sc1 - sc0 + 1
                for c in range(tc0, tc1 + 1):
                    if sc0 <= c <= sc1:
                        continue
                    base_c = sc0 + ((c - sc0) % seed_w)
                    for r in range(tr0, tr1 + 1):
                        src_rec = self.workbook.get_record(name, format_ref(base_c, r))
                        dest = format_ref(c, r)
                        if src_rec is None:
                            new_wb.set_record(name, dest, None)
                            continue
                        rec = copy.deepcopy(src_rec)
                        if rec.get("valueType") == "formulaText":
                            rec["value"] = translate_formula(rec["value"], 0, c - base_c)
                            rec["cachedValue"] = None
                            rec["cachedType"] = "null"
                        new_wb.set_record(name, dest, rec)
        except (AddressError, FormulaError) as exc:
            if isinstance(exc, AddressError):
                exc = FormulaError(exc.code, exc.message)
            return self._err_from_formula(exc)
        res = self._commit_workbook(new_wb, f"fill {name}!{bounds_to_a1(tr0, tc0, tr1, tc1)}",
                                    command_id=command_id)
        if res.get("ok"):
            res["filledRange"] = f"{name}!{bounds_to_a1(tr0, tc0, tr1, tc1)}"
        return res

    # ---------------- undo / redo ----------------
    def undo(self, command_id=None):
        if not self.undo_stack:
            return self._err("invalid_command", "undo stack is empty", reason="empty_undo_stack")
        entry = self.undo_stack[-1]
        target_wb = Workbook.from_snapshot(entry["before"])
        return self._commit_workbook(target_wb, "undo: " + entry["description"],
                                     command_id=command_id, mode="undo", stack_entry=entry)

    def redo(self, command_id=None):
        if not self.redo_stack:
            return self._err("invalid_command", "redo stack is empty", reason="empty_redo_stack")
        entry = self.redo_stack[-1]
        target_wb = Workbook.from_snapshot(entry["after"])
        return self._commit_workbook(target_wb, "redo: " + entry["description"],
                                     command_id=command_id, mode="redo", stack_entry=entry)

    # ---------------- cross-file references ----------------
    def pick_external_reference(self, cell, source_session, source_range=None,
                                source_sheet=None, sheet=None, alias=None, command_id=None):
        if self.link_hub is None:
            return self._err("invalid_request", "no link hub attached", reason="no_link_hub")
        alias = alias or self.link_hub.alias_for_asset(source_session.asset_id)
        if not alias:
            return self._err("invalid_ref", "source workbook has no external alias",
                             reason="invalid_ref", recoverable=True, actions=("reselect",))
        src_info = source_session.selection_info()
        ref_sheet = source_sheet or src_info["sheet"]
        try:
            if source_range is None:
                r0, c0, r1, c1 = source_session.selection_bounds()
            else:
                r0, c0, r1, c1 = parse_bounds(source_range)
            range_text = bounds_to_a1(r0, c0, r1, c1)
        except AddressError as exc:
            return self._err_from_formula(FormulaError(exc.code, exc.message))
        formula = f"=[{alias}]{ref_sheet}!{range_text}"
        res = self.edit_cell(cell, formula, sheet=sheet, command_id=command_id)
        if res.get("ok"):
            res["pickedReference"] = formula
        return res

    def refresh_external_refs(self, force=False):
        if self.link_hub is None:
            return self._ok(sessionId=self.session_id, linked=False, refreshed=[])
        res = self.link_hub.refresh_session(self, force=force)
        return self._ok(sessionId=self.session_id, linked=True,
                        externalUpdateCount=self.external_update_count,
                        refreshed=res.get("refreshed", []))

    def apply_external_cache(self, sheet, addr, value, value_type):
        rec = self.workbook.sheets.get(sheet, {}).get(addr)
        if rec is None or rec.get("valueType") != "formulaText":
            return False
        old = {"cachedValue": rec.get("cachedValue"), "cachedType": rec.get("cachedType")}
        changed = self.workbook.apply_external_cache(sheet, addr, value, value_type)
        if changed:
            self.external_update_count += 1
            self.external_update_log.append({
                "sheet": sheet, "cell": addr, "from": old,
                "to": {"cachedValue": copy.deepcopy(value), "cachedType": value_type},
            })
            self.revision += 1
        return changed

    # ---------------- A04 filter / multi-column sort ----------------
    def _view_error(self, exc):
        return self._err(exc.code, exc.message, reason=exc.reason,
                         details=exc.details, recoverable=True,
                         actions=("reselect",))

    def _collect_view_rows(self, wb, sheet):
        by_row = {}
        for addr, rec in wb.sheets.get(sheet, {}).items():
            row = parse_ref(addr)["row"]
            by_row.setdefault(row, {})[addr] = copy.deepcopy(rec)
        max_row = wb.sheet_max_row(sheet)
        rows = []
        for r in range(1, max_row + 1):
            rows.append({"row": r, "rowId": wb.row_id_for(sheet, r),
                         "cells": by_row.get(r, {})})
        return rows

    def _hidden_id_set(self, wb, sheet):
        state = wb.view_state.get(sheet) or default_view_state()
        filt = state.get("filter")
        if not filt:
            return set()
        return set(filt.get("hiddenRowIds") or [])

    def _view_payload(self, sheet):
        rows = self._collect_view_rows(self.workbook, sheet)
        hidden = self._hidden_id_set(self.workbook, sheet)
        state = self.workbook.view_state.get(sheet) or default_view_state()
        return {
            "sheet": sheet,
            "filter": copy.deepcopy(state.get("filter")),
            "sort": copy.deepcopy(state.get("sort")),
            "lastSort": copy.deepcopy(state.get("lastSort")),
            "rowCount": len(rows),
            "visibleRowIds": [r["rowId"] for r in rows if r["rowId"] not in hidden],
            "hiddenRowIds": [r["rowId"] for r in rows if r["rowId"] in hidden],
            "visibleRows": [r["row"] for r in rows if r["rowId"] not in hidden],
            "hiddenRows": [r["row"] for r in rows if r["rowId"] in hidden],
        }

    def apply_filter(self, column, operator, value=None, sheet=None, command_id=None):
        try:
            spec = validate_filter(column, operator, value)
        except GridViewError as exc:
            return self._view_error(exc)
        name = sheet or self.selection["sheet"]
        try:
            new_wb = self.workbook.clone()
            new_wb.ensure_sheet(name)
            new_wb.ensure_row_identities(name)
            rows = self._collect_view_rows(new_wb, name)
            col_idx = column_index(spec["column"])
            hidden_ids = []
            for row in rows:
                addr = format_ref(col_idx, row["row"])
                rec = row["cells"].get(addr)
                if not matches_condition(rec, spec):
                    hidden_ids.append(row["rowId"])
            state = new_wb.view_state.setdefault(name, default_view_state())
            state["filter"] = {
                "column": spec["column"], "operator": spec["operator"],
                "value": copy.deepcopy(spec["value"]), "match": "all",
                "hiddenRowIds": list(hidden_ids),
            }
            res = self._commit_workbook(
                new_wb, f"filter {name}!{spec['column']} {spec['operator']}",
                command_id=command_id)
        except (GridViewError, AddressError, FormulaError) as exc:
            if isinstance(exc, GridViewError):
                return self._view_error(exc)
            if isinstance(exc, AddressError):
                exc = FormulaError(exc.code, exc.message)
            return self._err_from_formula(exc)
        if not res.get("ok"):
            return res
        res.update(self._view_payload(name))
        res["cleared"] = False
        return res

    def clear_filter(self, sheet=None, command_id=None):
        name = sheet or self.selection["sheet"]
        if name not in self.workbook.sheets:
            return self._err("not_found", f"sheet {name!r} not found",
                             reason="sheet_not_found", details={"sheet": name})
        prev_state = self.workbook.view_state.get(name) or default_view_state()
        had_filter = prev_state.get("filter") is not None
        new_wb = self.workbook.clone()
        if had_filter:
            new_wb.ensure_row_identities(name)
            state = new_wb.view_state.setdefault(name, default_view_state())
            state["filter"] = None
            res = self._commit_workbook(new_wb, f"clear filter {name}",
                                        command_id=command_id)
        else:
            res = self._commit_workbook(new_wb, f"clear filter {name}",
                                        command_id=command_id)
        if not res.get("ok"):
            return res
        res.update(self._view_payload(name))
        res["cleared"] = bool(had_filter)
        return res

    def get_filter(self, sheet=None):
        name = sheet or self.selection["sheet"]
        if name not in self.workbook.sheets:
            return self._err("not_found", f"sheet {name!r} not found",
                             reason="sheet_not_found", details={"sheet": name})
        state = self.workbook.view_state.get(name) or default_view_state()
        filt = copy.deepcopy(state.get("filter"))
        return self._ok(sheet=name, filter=filt, active=filt is not None)

    def sort_rows(self, sort_keys, sheet=None, command_id=None):
        try:
            specs = normalize_sort_keys(sort_keys)
        except GridViewError as exc:
            return self._view_error(exc)
        name = sheet or self.selection["sheet"]
        try:
            new_wb = self.workbook.clone()
            new_wb.ensure_sheet(name)
            new_wb.ensure_row_identities(name)
            rows = self._collect_view_rows(new_wb, name)
            hidden_set = self._hidden_id_set(new_wb, name)
            visible = [r for r in rows if r["rowId"] not in hidden_set]
            hidden = [r for r in rows if r["rowId"] in hidden_set]
            ordered = list(visible)
            # Multi-pass stable sort from least-significant to most-significant key;
            # equal keys preserve prior physical row order (deterministic tie-break).
            for spec in reversed(specs):
                col_idx = column_index(spec["column"])
                ordered = sorted(
                    ordered,
                    key=lambda rec: make_sort_key(
                        rec["cells"].get(format_ref(col_idx, rec["row"])),
                        spec["direction"]))
            new_cells = {}
            mapping_by_id = {}
            for h in hidden:
                for addr, rec in h["cells"].items():
                    new_cells[addr] = copy.deepcopy(rec)
                mapping_by_id[h["rowId"]] = {
                    "rowId": h["rowId"], "fromRow": h["row"], "toRow": h["row"],
                    "visible": False}
            slot_rows = [r["row"] for r in visible]
            for slot_row, src_rec in zip(slot_rows, ordered):
                delta = slot_row - src_rec["row"]
                for addr, rec in src_rec["cells"].items():
                    col = parse_ref(addr)["col"]
                    new_rec = copy.deepcopy(rec)
                    if new_rec.get("valueType") == "formulaText":
                        if delta != 0:
                            new_rec["value"] = translate_formula(new_rec["value"], delta, 0)
                        new_rec["cachedValue"] = None
                        new_rec["cachedType"] = "null"
                    new_cells[format_ref(col, slot_row)] = new_rec
                mapping_by_id[src_rec["rowId"]] = {
                    "rowId": src_rec["rowId"], "fromRow": src_rec["row"],
                    "toRow": slot_row, "visible": True}
            info = new_wb.row_identities.setdefault(name, {"counter": 0, "rows": {}})
            new_rows_map = {}
            for h in hidden:
                new_rows_map[h["row"]] = h["rowId"]
            for slot_row, src_rec in zip(slot_rows, ordered):
                new_rows_map[slot_row] = src_rec["rowId"]
            info["rows"] = new_rows_map
            new_wb.sheets[name] = new_cells
            before_ids = [r["rowId"] for r in rows]
            after_ids = [new_rows_map[r] for r in sorted(new_rows_map)]
            row_mapping = [mapping_by_id[r["rowId"]] for r in rows]
            visible_mapping = [m for m in row_mapping if m["visible"]]
            last_sort = {
                "keys": copy.deepcopy(specs),
                "beforeRowIds": list(before_ids),
                "afterRowIds": list(after_ids),
                "rowMapping": copy.deepcopy(row_mapping),
                "visibleRowMapping": copy.deepcopy(visible_mapping),
                "stableTieBreak": "preserve-prior-row-order",
                "formulaSemantics": ("relative row references in moved formulas translated by "
                                     "(toRow-fromRow); $-locked/absolute references unchanged; "
                                     "all formulas recalculated; external links reconciled"),
            }
            state = new_wb.view_state.setdefault(name, default_view_state())
            state["sort"] = {"keys": copy.deepcopy(specs)}
            state["lastSort"] = copy.deepcopy(last_sort)
            key_desc = ", ".join(f"{k['column']} {k['direction']}" for k in specs)
            res = self._commit_workbook(new_wb, f"sort {name} by {key_desc}",
                                        command_id=command_id)
        except (GridViewError, AddressError, FormulaError) as exc:
            if isinstance(exc, GridViewError):
                return self._view_error(exc)
            if isinstance(exc, AddressError):
                exc = FormulaError(exc.code, exc.message)
            return self._err_from_formula(exc)
        if not res.get("ok"):
            return res
        res.update(self._view_payload(name))
        res.update({
            "sortKeys": copy.deepcopy(specs),
            "beforeRowIds": list(before_ids),
            "afterRowIds": list(after_ids),
            "rowMapping": copy.deepcopy(row_mapping),
            "visibleRowMapping": copy.deepcopy(visible_mapping),
            "stableTieBreak": "preserve-prior-row-order",
            "formulaSemantics": last_sort["formulaSemantics"],
        })
        return res

    def visible_row_ids(self, sheet=None):
        name = sheet or self.selection["sheet"]
        if name not in self.workbook.sheets:
            return self._err("not_found", f"sheet {name!r} not found",
                             reason="sheet_not_found", details={"sheet": name})
        payload = self._view_payload(name)
        return self._ok(sheet=name, rowIds=payload["visibleRowIds"],
                        rows=payload["visibleRows"],
                        hiddenRowIds=payload["hiddenRowIds"])

    def hidden_row_ids(self, sheet=None):
        name = sheet or self.selection["sheet"]
        if name not in self.workbook.sheets:
            return self._err("not_found", f"sheet {name!r} not found",
                             reason="sheet_not_found", details={"sheet": name})
        payload = self._view_payload(name)
        return self._ok(sheet=name, rowIds=payload["hiddenRowIds"],
                        rows=payload["hiddenRows"],
                        visibleRowIds=payload["visibleRowIds"])

    def row_identity_map(self, sheet=None):
        name = sheet or self.selection["sheet"]
        if name not in self.workbook.sheets:
            return self._err("not_found", f"sheet {name!r} not found",
                             reason="sheet_not_found", details={"sheet": name})
        rows = self._collect_view_rows(self.workbook, name)
        hidden = self._hidden_id_set(self.workbook, name)
        entries = [{"row": r["row"], "rowId": r["rowId"],
                    "visible": r["rowId"] not in hidden} for r in rows]
        return self._ok(sheet=name, rows=entries,
                        visibleRowIds=[e["rowId"] for e in entries if e["visible"]],
                        hiddenRowIds=[e["rowId"] for e in entries if not e["visible"]],
                        rowCount=len(entries))

    def row_records(self, sheet=None, visible_only=False):
        name = sheet or self.selection["sheet"]
        if name not in self.workbook.sheets:
            return self._err("not_found", f"sheet {name!r} not found",
                             reason="sheet_not_found", details={"sheet": name})
        rows = self._collect_view_rows(self.workbook, name)
        hidden = self._hidden_id_set(self.workbook, name)
        out = []
        for r in rows:
            visible = r["rowId"] not in hidden
            if visible_only and not visible:
                continue
            effective = {}
            for addr, rec in sorted(r["cells"].items()):
                col_text = parse_ref(addr)["colText"]
                value, value_type = record_effective(rec)
                effective[col_text] = {"value": copy.deepcopy(value),
                                       "valueType": value_type}
            out.append({"row": r["row"], "rowId": r["rowId"], "visible": visible,
                        "cells": copy.deepcopy(r["cells"]),
                        "effective": effective})
        return self._ok(sheet=name, rows=out,
                        visibleRowIds=[r["rowId"] for r in rows if r["rowId"] not in hidden],
                        hiddenRowIds=[r["rowId"] for r in rows if r["rowId"] in hidden])

    # ---------------- EXT-A06 pivot tables / linked charts ----------------
    def _pivot_error(self, exc):
        return self._err(exc.code, exc.message, reason=exc.reason, details=exc.details)

    def _a06_no_change(self, command_id=None, **fields):
        rev = f"g{self.revision}"
        target = self._target_ref(self.selection["sheet"], "A1", rev)
        resp = self._ok(
            sessionId=self.session_id, noChange=True,
            commandId=command_id or "grid-cmd-nochange",
            transactionId=f"grid-nochange-{self.tx_counter:04d}",
            baseRev=rev, nextRev=rev, changedRange=self._changed_range([]),
            inverse=[{"op": "unset", "target": target}], changedCells=[])
        resp.update(fields)
        return resp

    @staticmethod
    def _next_object_id(items, id_key, prefix):
        n = 0
        for item in items:
            value = item.get(id_key, "") if isinstance(item, dict) else ""
            if isinstance(value, str) and value.startswith(prefix):
                suffix = value[len(prefix):]
                if suffix.isdigit():
                    n = max(n, int(suffix))
        return "%s%04d" % (prefix, n + 1)

    def _find_pivot(self, pivot_id):
        for i, p in enumerate(self.workbook.pivots):
            if p.get("pivotId") == pivot_id:
                return i, p
        return None, None

    def _find_chart(self, chart_id):
        for i, c in enumerate(self.workbook.charts):
            if c.get("chartId") == chart_id:
                return i, c
        return None, None

    def create_pivot(self, name, group_by, values, sheet=None, pivot_id=None,
                     command_id=None):
        sheet_name = sheet if sheet is not None else self.selection["sheet"]
        if not isinstance(sheet_name, str) or sheet_name not in self.workbook.sheets:
            return self._err("not_found", f"sheet {sheet_name!r} not found",
                             reason="sheet_not_found", details={"sheet": sheet_name})
        try:
            spec = normalize_pivot_spec(name, group_by, values, sheet_name)
        except PivotError as exc:
            return self._pivot_error(exc)
        existing_by_name = None
        for p in self.workbook.pivots:
            if str(p.get("name", "")).casefold() == spec["name"].casefold():
                existing_by_name = p
                break
        if existing_by_name is not None:
            same = (existing_by_name.get("sheet") == spec["sheet"]
                    and existing_by_name.get("groupBy") == spec["groupBy"]
                    and existing_by_name.get("valueSpecs") == spec["values"])
            if not same:
                return self._err("validation_failed",
                                 "pivot name already exists with a different spec",
                                 reason="duplicate_pivot_name",
                                 details={"name": spec["name"],
                                          "pivotId": existing_by_name.get("pivotId")})
            return self._a06_no_change(
                command_id=command_id, pivotId=existing_by_name["pivotId"],
                name=existing_by_name["name"],
                pivot=copy.deepcopy(existing_by_name))
        if pivot_id is None:
            pid = self._next_object_id(self.workbook.pivots, "pivotId", "pivot-")
        else:
            if not isinstance(pivot_id, str) or not pivot_id.strip() or len(pivot_id.strip()) > 64:
                return self._err("validation_failed",
                                 "pivotId must be a non-empty short string",
                                 reason="invalid_pivot_id", details={"pivotId": pivot_id})
            pid = pivot_id.strip()
            if any(p.get("pivotId") == pid for p in self.workbook.pivots):
                return self._err("validation_failed", "pivotId already exists",
                                 reason="duplicate_pivot_id", details={"pivotId": pid})
        try:
            record = make_pivot_record(pid, spec, self.workbook)
        except PivotError as exc:
            return self._pivot_error(exc)
        new_wb = self.workbook.clone()
        new_wb.pivots.append(record)
        res = self._commit_workbook(new_wb, f"create pivot {spec['name']}",
                                    command_id=command_id)
        if not res.get("ok"):
            return res
        res.update({"pivotId": pid, "name": spec["name"],
                    "pivot": copy.deepcopy(record),
                    "pivotCount": len(self.workbook.pivots)})
        return res

    def get_pivot(self, pivot_id):
        _idx, pivot = self._find_pivot(pivot_id)
        if pivot is None:
            return self._err("not_found", f"pivot {pivot_id!r} not found",
                             reason="unknown_pivot", details={"pivotId": pivot_id})
        return self._ok(sessionId=self.session_id,
                        pivot=copy.deepcopy(pivot), pivotId=pivot["pivotId"])

    def list_pivots(self):
        return self._ok(sessionId=self.session_id,
                        pivots=copy.deepcopy(self.workbook.pivots),
                        count=len(self.workbook.pivots))

    def create_chart(self, name, pivot_id, chart_type="bar", series=None,
                     chart_id=None, command_id=None):
        _pi, pivot = self._find_pivot(pivot_id)
        if pivot is None:
            return self._err("not_found", f"pivot {pivot_id!r} not found",
                             reason="unknown_pivot", details={"pivotId": pivot_id})
        try:
            spec = normalize_chart_spec(name, chart_type, series, pivot)
        except PivotError as exc:
            return self._pivot_error(exc)
        existing_by_name = None
        for c in self.workbook.charts:
            if str(c.get("name", "")).casefold() == spec["name"].casefold():
                existing_by_name = c
                break
        if existing_by_name is not None:
            old_series = [(s.get("valueId"), s.get("label"))
                          for s in existing_by_name.get("series", [])]
            new_series = [(s["valueId"], s["label"]) for s in spec["series"]]
            same = (existing_by_name.get("pivotId") == pivot_id
                    and existing_by_name.get("chartType") == spec["chartType"]
                    and old_series == new_series)
            if not same:
                return self._err("validation_failed",
                                 "chart name already exists with a different spec",
                                 reason="duplicate_chart_name",
                                 details={"name": spec["name"],
                                          "chartId": existing_by_name.get("chartId")})
            return self._a06_no_change(
                command_id=command_id, chartId=existing_by_name["chartId"],
                name=existing_by_name["name"],
                chart=copy.deepcopy(existing_by_name))
        if chart_id is None:
            cid = self._next_object_id(self.workbook.charts, "chartId", "chart-")
        else:
            if not isinstance(chart_id, str) or not chart_id.strip() or len(chart_id.strip()) > 64:
                return self._err("validation_failed",
                                 "chartId must be a non-empty short string",
                                 reason="invalid_chart_id", details={"chartId": chart_id})
            cid = chart_id.strip()
            if any(c.get("chartId") == cid for c in self.workbook.charts):
                return self._err("validation_failed", "chartId already exists",
                                 reason="duplicate_chart_id", details={"chartId": cid})
        try:
            record = make_chart_record(cid, spec, pivot,
                                       stale=bool(pivot.get("stale", False)))
        except PivotError as exc:
            return self._pivot_error(exc)
        new_wb = self.workbook.clone()
        new_wb.charts.append(record)
        res = self._commit_workbook(new_wb, f"create chart {spec['name']}",
                                    command_id=command_id)
        if not res.get("ok"):
            return res
        res.update({"chartId": cid, "name": spec["name"], "pivotId": pivot_id,
                    "chart": copy.deepcopy(record),
                    "chartCount": len(self.workbook.charts)})
        return res

    def get_chart(self, chart_id):
        _idx, chart = self._find_chart(chart_id)
        if chart is None:
            return self._err("not_found", f"chart {chart_id!r} not found",
                             reason="unknown_chart", details={"chartId": chart_id})
        return self._ok(sessionId=self.session_id,
                        chart=copy.deepcopy(chart), chartId=chart["chartId"])

    def list_charts(self):
        return self._ok(sessionId=self.session_id,
                        charts=copy.deepcopy(self.workbook.charts),
                        count=len(self.workbook.charts))

    def append_pivot_samples(self, pivot_id, rows, command_id=None):
        _pi, pivot = self._find_pivot(pivot_id)
        if pivot is None:
            return self._err("not_found", f"pivot {pivot_id!r} not found",
                             reason="unknown_pivot", details={"pivotId": pivot_id})
        sheet = pivot.get("sheet")
        if not isinstance(sheet, str) or sheet not in self.workbook.sheets:
            return self._err("not_found", f"sheet {sheet!r} not found",
                             reason="sheet_not_found", details={"sheet": sheet})
        if not isinstance(rows, list) or not rows:
            return self._err("validation_failed",
                             "rows must be a non-empty list of sample objects",
                             reason="invalid_samples", details={"pivotId": pivot_id})
        new_wb = self.workbook.clone()
        start_row = new_wb.sheet_cell_max_row(sheet) + 1
        appended = []
        for ri, sample in enumerate(rows):
            if not isinstance(sample, dict) or not sample:
                return self._err("validation_failed",
                                 "each sample row must be a non-empty column->value object",
                                 reason="invalid_sample_row",
                                 details={"index": ri + 1})
            row_no = start_row + ri
            wrote = False
            for raw_col, value in sample.items():
                try:
                    col = parse_column_spec(raw_col, "invalid_pivot_column")
                except GridViewError as exc:
                    return self._err("validation_failed", exc.message,
                                     reason="invalid_pivot_column",
                                     details=exc.details)
                try:
                    rec = self._record_from_value(value)
                except FormulaError as exc:
                    return self._err_from_formula(exc)
                if rec is not None:
                    new_wb.set_record(sheet, format_ref(column_index(col), row_no), rec)
                    wrote = True
            if not wrote:
                return self._err("validation_failed",
                                 "sample row has no non-empty cells",
                                 reason="invalid_sample_row",
                                 details={"index": ri + 1})
            appended.append(row_no)
        res = self._commit_workbook(
            new_wb, f"append {len(rows)} sample rows for {pivot_id}",
            command_id=command_id)
        if not res.get("ok"):
            return res
        _idx, updated = self._find_pivot(pivot_id)
        res.update({"pivotId": pivot_id, "appendedRows": list(appended),
                    "sampleCount": len(rows),
                    "pivot": copy.deepcopy(updated),
                    "stale": bool(updated.get("stale")) if updated else None})
        return res

    def refresh_pivot(self, pivot_id, command_id=None):
        _pi, pivot = self._find_pivot(pivot_id)
        if pivot is None:
            return self._err("not_found", f"pivot {pivot_id!r} not found",
                             reason="unknown_pivot", details={"pivotId": pivot_id})
        spec = {"name": pivot["name"], "sheet": pivot["sheet"],
                "groupBy": list(pivot["groupBy"]),
                "values": copy.deepcopy(pivot["valueSpecs"])}
        try:
            computed = compute_pivot_data(self.workbook, spec)
        except PivotError as exc:
            return self._pivot_error(exc)
        old_source_digest = pivot.get("sourceDigest")
        old_summary_digest = pivot.get("summaryDigest")
        was_stale = bool(pivot.get("stale"))
        same_data = (old_source_digest == computed["sourceDigest"]
                     and old_summary_digest == computed["summaryDigest"]
                     and pivot.get("groups") == computed["groups"]
                     and pivot.get("totals") == computed["totals"])
        charts_for = [c for c in self.workbook.charts
                      if c.get("pivotId") == pivot_id]
        if same_data and not was_stale:
            return self._a06_no_change(
                command_id=command_id, pivotId=pivot_id,
                pivot=copy.deepcopy(pivot),
                charts=copy.deepcopy(charts_for),
                previousDigest=old_source_digest,
                currentDigest=old_source_digest,
                previousSummaryDigest=old_summary_digest,
                newSummaryDigest=old_summary_digest,
                refreshCount=int(pivot.get("refreshCount", 0)),
                stale=False, wasStale=False)
        new_count = int(pivot.get("refreshCount", 0)) + 1
        new_pivot = copy.deepcopy(pivot)
        for key in ("groups", "groupLabels", "totals", "summary",
                    "sourceDigest", "summaryDigest"):
            new_pivot[key] = copy.deepcopy(computed[key])
        new_pivot.update({
            "stale": False, "refreshStatus": "fresh", "staleReason": None,
            "refreshCount": new_count,
            "lastRefresh": {
                "previousSourceDigest": old_source_digest,
                "newSourceDigest": computed["sourceDigest"],
                "previousSummaryDigest": old_summary_digest,
                "newSummaryDigest": computed["summaryDigest"],
                "refreshCount": new_count,
                "dataChanged": not same_data,
            },
        })
        new_wb = self.workbook.clone()
        new_wb.pivots[_pi] = new_pivot
        updated_charts = []
        for ci, chart in enumerate(new_wb.charts):
            if chart.get("pivotId") == pivot_id:
                rebased = rebase_chart_record(chart, new_pivot)
                new_wb.charts[ci] = rebased
                updated_charts.append(copy.deepcopy(rebased))
        res = self._commit_workbook(new_wb, f"refresh pivot {pivot['name']}",
                                    command_id=command_id)
        if not res.get("ok"):
            return res
        res.update({
            "pivotId": pivot_id, "pivot": copy.deepcopy(new_pivot),
            "charts": updated_charts, "previousDigest": old_source_digest,
            "currentDigest": computed["sourceDigest"],
            "previousSummaryDigest": old_summary_digest,
            "newSummaryDigest": computed["summaryDigest"],
            "refreshCount": new_count, "stale": False, "wasStale": was_stale,
        })
        return res

    def refresh_chart(self, chart_id, command_id=None):
        _ci, chart = self._find_chart(chart_id)
        if chart is None:
            return self._err("not_found", f"chart {chart_id!r} not found",
                             reason="unknown_chart", details={"chartId": chart_id})
        res = self.refresh_pivot(chart.get("pivotId"), command_id=command_id)
        if not res.get("ok"):
            return res
        _idx, updated = self._find_chart(chart_id)
        res["chartId"] = chart_id
        res["chart"] = copy.deepcopy(updated)
        return res

    # ---------------- EXT-A05 styles / freeze panes / print plan ----------------
    def _style_error(self, exc):
        return self._err(exc.code, exc.message, reason=exc.reason,
                         details=exc.details)

    def _a05_sheet(self, sheet=None):
        name = sheet if sheet is not None else self.selection["sheet"]
        if not isinstance(name, str) or name not in self.workbook.sheets:
            return None, self._err("not_found", f"sheet {name!r} not found",
                                   reason="sheet_not_found", details={"sheet": name})
        return name, None

    def _a05_no_change(self, command_id=None, **fields):
        rev = f"g{self.revision}"
        target = self._target_ref(self.selection["sheet"], "A1", rev)
        resp = self._ok(
            sessionId=self.session_id, noChange=True,
            commandId=command_id or "grid-cmd-nochange",
            transactionId=f"grid-nochange-{self.tx_counter:04d}",
            baseRev=rev, nextRev=rev, changedRange=self._changed_range([]),
            inverse=[{"op": "unset", "target": target}], changedCells=[])
        resp.update(fields)
        return resp

    def _a05_commit(self, new_wb, description, command_id, fields):
        old_snap = self.workbook.to_snapshot()
        if new_wb.to_snapshot() == old_snap:
            return self._a05_no_change(command_id=command_id, **fields)
        res = self._commit_workbook(new_wb, description, command_id=command_id)
        if res.get("ok"):
            res.update(fields)
        return res

    def _a05_effective_area(self, wb, sheet):
        explicit = wb.print_areas.get(sheet)
        if explicit:
            area = normalize_range(explicit)
            return area, "explicit"
        max_row = 0
        max_col = 0
        for addr in wb.sheets.get(sheet, {}):
            info = parse_ref(addr)
            max_row = max(max_row, info["row"])
            max_col = max(max_col, info["col"])
        if max_row > 0 and max_col > 0:
            area = normalize_range(bounds_to_a1(1, 1, max_row, max_col),
                                   max_cells=None)
            return area, "auto_used_range"
        return None, "empty"

    @staticmethod
    def _area_payload(area):
        if area is None:
            return None
        return {
            "range": area["range"],
            "startRow": area["startRow"], "startColumn": area["startColumn"],
            "endRow": area["endRow"], "endColumn": area["endColumn"],
            "rowCount": area["rowCount"], "colCount": area["colCount"],
            "cellCount": area["cellCount"],
        }

    def set_border(self, cell_range, style="thin", color=None, edges=None,
                   sheet=None, command_id=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        try:
            area = normalize_range(cell_range)
            style_norm = normalize_border_style(style)
            color_norm = normalize_border_color(color)
            if style_norm == "none":
                color_norm = None
            elif color_norm is None:
                color_norm = "#000000"
            edge_norm = normalize_border_edges(edges)
        except StyleError as exc:
            return self._style_error(exc)
        new_wb = self.workbook.clone()
        apply_border_state(new_wb.borders, name, area, style_norm, color_norm,
                           edge_norm)
        fields = {
            "sheet": name, "range": area["range"], "style": style_norm,
            "color": color_norm, "edges": edge_norm["value"],
            "cellCount": area["cellCount"], "cleared": style_norm == "none",
        }
        return self._a05_commit(new_wb, f"set border {name}!{area['range']}",
                                command_id, fields)

    def clear_border(self, cell_range, edges=None, sheet=None, command_id=None):
        return self.set_border(cell_range, style="none", color=None, edges=edges,
                               sheet=sheet, command_id=command_id)

    def set_number_format(self, cell_range, format_code, sheet=None,
                          command_id=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        try:
            area = normalize_range(cell_range)
            code = normalize_number_format(format_code)
        except StyleError as exc:
            return self._style_error(exc)
        new_wb = self.workbook.clone()
        r0, c0, r1, c1 = area["bounds"]
        if code == "General":
            sheet_formats = new_wb.number_formats.get(name)
            if sheet_formats:
                for row in range(r0, r1 + 1):
                    for col in range(c0, c1 + 1):
                        sheet_formats.pop(format_ref(col, row), None)
                if not sheet_formats:
                    new_wb.number_formats.pop(name, None)
        else:
            sheet_formats = new_wb.number_formats.setdefault(name, {})
            for row in range(r0, r1 + 1):
                for col in range(c0, c1 + 1):
                    sheet_formats[format_ref(col, row)] = code
        fields = {
            "sheet": name, "range": area["range"], "formatCode": code,
            "cellCount": area["cellCount"], "cleared": code == "General",
        }
        return self._a05_commit(new_wb,
                                f"set number format {name}!{area['range']} {code}",
                                command_id, fields)

    def clear_number_format(self, cell_range, sheet=None, command_id=None):
        res = self.set_number_format(cell_range, "General", sheet=sheet,
                                     command_id=command_id)
        if res.get("ok"):
            res["cleared"] = True
        return res

    def get_style(self, cell, sheet=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        try:
            addr, info = normalize_cell_address(cell)
        except StyleError as exc:
            return self._style_error(exc)
        explicit_border = (self.workbook.borders.get(name) or {}).get(addr)
        border = effective_border(explicit_border)
        code = (self.workbook.number_formats.get(name) or {}).get(addr, "General")
        rec = self.workbook.get_record(name, addr)
        value, value_type = effective_record(rec)
        formatted = format_record(rec, code)
        return self._ok(
            sessionId=self.session_id, sheet=name, cell=addr, address=addr,
            border=border, hasExplicitBorder=bool(explicit_border),
            numberFormat=code, hasExplicitNumberFormat=code != "General",
            value=copy.deepcopy(value), valueType=value_type,
            formattedText=formatted)

    def get_cell_style(self, cell, sheet=None):
        return self.get_style(cell, sheet=sheet)

    def get_formatted_text(self, cell, sheet=None):
        res = self.get_style(cell, sheet=sheet)
        if not res.get("ok"):
            return res
        return self._ok(
            sessionId=self.session_id, sheet=res["sheet"], cell=res["cell"],
            value=copy.deepcopy(res["value"]), valueType=res["valueType"],
            numberFormat=res["numberFormat"],
            formattedText=res["formattedText"])

    def get_range_style(self, cell_range, sheet=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        try:
            area = normalize_range(cell_range)
        except StyleError as exc:
            return self._style_error(exc)
        borders = self.workbook.borders.get(name) or {}
        formats = self.workbook.number_formats.get(name) or {}
        r0, c0, r1, c1 = area["bounds"]
        cells = []
        for row in range(r0, r1 + 1):
            for col in range(c0, c1 + 1):
                addr = format_ref(col, row)
                explicit_border = borders.get(addr)
                code = formats.get(addr, "General")
                rec = self.workbook.get_record(name, addr)
                cells.append({
                    "cell": addr,
                    "border": effective_border(explicit_border),
                    "hasExplicitBorder": bool(explicit_border),
                    "numberFormat": code,
                    "hasExplicitNumberFormat": code != "General",
                    "formattedText": format_record(rec, code),
                })
        return self._ok(
            sessionId=self.session_id, sheet=name, range=area["range"],
            cellRange=area["range"],
            startRow=area["startRow"], startColumn=area["startColumn"],
            endRow=area["endRow"], endColumn=area["endColumn"],
            rowCount=area["rowCount"], colCount=area["colCount"],
            cellCount=area["cellCount"], cells=cells)

    def style_snapshot(self, sheet=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        borders = self.workbook.borders.get(name) or {}
        formats = self.workbook.number_formats.get(name) or {}
        border_map = {}
        for addr in sorted(borders, key=lambda a: (parse_ref(a)["row"],
                                                   parse_ref(a)["col"], a)):
            border_map[addr] = effective_border(borders[addr])
        format_map = {}
        for addr in sorted(formats, key=lambda a: (parse_ref(a)["row"],
                                                   parse_ref(a)["col"], a)):
            format_map[addr] = formats[addr]
        style_cells = sorted(set(borders) | set(formats),
                             key=lambda a: (parse_ref(a)["row"],
                                            parse_ref(a)["col"], a))
        formatted_cells = []
        for addr in style_cells:
            code = formats.get(addr, "General")
            rec = self.workbook.get_record(name, addr)
            formatted_cells.append({
                "cell": addr, "numberFormat": code,
                "formattedText": format_record(rec, code),
            })
        return self._ok(
            sessionId=self.session_id, schema=STYLE_SNAPSHOT_SCHEMA, sheet=name,
            borders=border_map, numberFormats=format_map,
            formattedCells=formatted_cells)

    # ---- freeze panes ----
    def freeze_panes(self, row_count=0, col_count=0, sheet=None,
                     command_id=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        try:
            row_n, col_n = normalize_freeze_counts(row_count, col_count)
            payload = freeze_payload(row_n, col_n)
        except StyleError as exc:
            return self._style_error(exc)
        new_wb = self.workbook.clone()
        if row_n or col_n:
            new_wb.freeze_panes[name] = {"rowCount": row_n, "colCount": col_n}
        else:
            new_wb.freeze_panes.pop(name, None)
        fields = {"sheet": name}
        fields.update(payload)
        return self._a05_commit(
            new_wb, f"freeze {name} rows={row_n} cols={col_n}",
            command_id, fields)

    def clear_freeze_panes(self, sheet=None, command_id=None):
        res = self.freeze_panes(0, 0, sheet=sheet, command_id=command_id)
        if res.get("ok"):
            res["cleared"] = True
        return res

    def get_freeze_panes(self, sheet=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        fp = self.workbook.freeze_panes.get(name) or {"rowCount": 0,
                                                      "colCount": 0}
        payload = freeze_payload(fp.get("rowCount", 0), fp.get("colCount", 0))
        resp = self._ok(sessionId=self.session_id, sheet=name)
        resp.update(payload)
        return resp

    def set_freeze_panes(self, row_count=0, col_count=0, sheet=None,
                         command_id=None):
        return self.freeze_panes(row_count, col_count, sheet=sheet,
                                 command_id=command_id)

    # ---- print area / page setup / breaks / plan ----
    def get_print_area(self, sheet=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        explicit = self.workbook.print_areas.get(name)
        area, source = self._a05_effective_area(self.workbook, name)
        return self._ok(
            sessionId=self.session_id, sheet=name, printArea=explicit,
            effectivePrintArea=area["range"] if area else None,
            printAreaSource=source,
            bounds=self._area_payload(area))

    def set_print_area(self, cell_range, sheet=None, command_id=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        try:
            area = normalize_range(cell_range)
            existing_breaks = self.workbook.page_breaks.get(name) or {}
            validate_breaks_in_area(area, existing_breaks.get("rowBreaks", []),
                                    existing_breaks.get("colBreaks", []))
        except StyleError as exc:
            return self._style_error(exc)
        new_wb = self.workbook.clone()
        new_wb.print_areas[name] = area["range"]
        fields = {
            "sheet": name, "printArea": area["range"],
            "effectivePrintArea": area["range"],
            "printAreaSource": "explicit", "bounds": self._area_payload(area),
        }
        return self._a05_commit(new_wb, f"set print area {name}!{area['range']}",
                                command_id, fields)

    def clear_print_area(self, sheet=None, command_id=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        explicit = self.workbook.print_areas.get(name)
        new_wb = self.workbook.clone()
        new_wb.print_areas.pop(name, None)
        try:
            area, source = self._a05_effective_area(new_wb, name)
            existing_breaks = new_wb.page_breaks.get(name) or {}
            rb = existing_breaks.get("rowBreaks", [])
            cb = existing_breaks.get("colBreaks", [])
            if area is None:
                if rb or cb:
                    raise StyleError("page_break_out_of_range",
                                     "page breaks require a non-empty print area",
                                     {"rowBreaks": rb, "colBreaks": cb})
            else:
                validate_breaks_in_area(area, rb, cb)
        except StyleError as exc:
            return self._style_error(exc)
        fields = {
            "sheet": name, "printArea": None,
            "effectivePrintArea": area["range"] if area else None,
            "printAreaSource": source, "bounds": self._area_payload(area),
            "cleared": explicit is not None,
        }
        return self._a05_commit(new_wb, f"clear print area {name}",
                                command_id, fields)

    def set_page_setup(self, rows_per_page=None, cols_per_page=None,
                       orientation=None, sheet=None, command_id=None, **extra):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        if extra:
            return self._style_error(StyleError(
                "invalid_page_setup", "unknown page setup field",
                {"fields": sorted(extra)}))
        current = copy.deepcopy(self.workbook.page_setup.get(name)
                                or DEFAULT_PAGE_SETUP)
        candidate = copy.deepcopy(current)
        if rows_per_page is not None:
            candidate["rowsPerPage"] = rows_per_page
        if cols_per_page is not None:
            candidate["colsPerPage"] = cols_per_page
        if orientation is not None:
            candidate["orientation"] = orientation
        try:
            setup = normalize_page_setup(candidate, partial=False)
        except StyleError as exc:
            return self._style_error(exc)
        new_wb = self.workbook.clone()
        if setup == DEFAULT_PAGE_SETUP:
            new_wb.page_setup.pop(name, None)
        else:
            new_wb.page_setup[name] = copy.deepcopy(setup)
        fields = {"sheet": name}
        fields.update(setup)
        fields["isDefault"] = setup == DEFAULT_PAGE_SETUP
        return self._a05_commit(new_wb, f"set page setup {name}", command_id,
                                fields)

    def reset_page_setup(self, sheet=None, command_id=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        new_wb = self.workbook.clone()
        new_wb.page_setup.pop(name, None)
        fields = {"sheet": name}
        fields.update(copy.deepcopy(DEFAULT_PAGE_SETUP))
        fields["isDefault"] = True
        fields["reset"] = True
        return self._a05_commit(new_wb, f"reset page setup {name}", command_id,
                                fields)

    def get_page_setup(self, sheet=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        setup = copy.deepcopy(self.workbook.page_setup.get(name)
                              or DEFAULT_PAGE_SETUP)
        return self._ok(sessionId=self.session_id, sheet=name,
                        rowsPerPage=setup["rowsPerPage"],
                        colsPerPage=setup["colsPerPage"],
                        orientation=setup["orientation"],
                        pageSetup=copy.deepcopy(setup),
                        isDefault=setup == DEFAULT_PAGE_SETUP)

    def get_page_breaks(self, sheet=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        br = self.workbook.page_breaks.get(name) or {"rowBreaks": [],
                                                     "colBreaks": []}
        return self._ok(sessionId=self.session_id, sheet=name,
                        rowBreaks=list(br.get("rowBreaks", [])),
                        colBreaks=list(br.get("colBreaks", [])),
                        pageBreaks={"rowBreaks": list(br.get("rowBreaks", [])),
                                    "colBreaks": list(br.get("colBreaks", []))})

    def set_page_breaks(self, row_breaks=None, col_breaks=None, sheet=None,
                        command_id=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        existing = self.workbook.page_breaks.get(name) or {"rowBreaks": [],
                                                           "colBreaks": []}
        try:
            if row_breaks is None and col_breaks is None:
                rb = list(existing.get("rowBreaks", []))
                cb = list(existing.get("colBreaks", []))
            else:
                rb_input = (existing.get("rowBreaks", []) if row_breaks is None
                            else row_breaks)
                cb_input = (existing.get("colBreaks", []) if col_breaks is None
                            else col_breaks)
                rb, cb = normalize_breaks(rb_input, cb_input)
            area, source = self._a05_effective_area(self.workbook, name)
            if area is None:
                if rb or cb:
                    raise StyleError("page_break_out_of_range",
                                     "page breaks require a non-empty print area",
                                     {"rowBreaks": rb, "colBreaks": cb})
            else:
                validate_breaks_in_area(area, rb, cb)
        except StyleError as exc:
            return self._style_error(exc)
        new_wb = self.workbook.clone()
        if rb or cb:
            new_wb.page_breaks[name] = {"rowBreaks": list(rb),
                                        "colBreaks": list(cb)}
        else:
            new_wb.page_breaks.pop(name, None)
        fields = {
            "sheet": name, "rowBreaks": list(rb), "colBreaks": list(cb),
            "pageBreaks": {"rowBreaks": list(rb), "colBreaks": list(cb)},
        }
        return self._a05_commit(
            new_wb, f"set page breaks {name} rows={rb} cols={cb}",
            command_id, fields)

    def clear_page_breaks(self, sheet=None, command_id=None):
        res = self.set_page_breaks([], [], sheet=sheet, command_id=command_id)
        if res.get("ok"):
            res["cleared"] = True
        return res

    def compute_print_pages(self, sheet=None):
        name, err = self._a05_sheet(sheet)
        if err is not None:
            return err
        br = self.workbook.page_breaks.get(name) or {"rowBreaks": [],
                                                     "colBreaks": []}
        try:
            plan = compute_print_plan(
                name, self.workbook.sheets.get(name, {}),
                explicit_area=self.workbook.print_areas.get(name),
                page_setup=self.workbook.page_setup.get(name),
                row_breaks=br.get("rowBreaks", []),
                col_breaks=br.get("colBreaks", []),
                styles={"borders": self.workbook.borders.get(name) or {},
                        "numberFormats": self.workbook.number_formats.get(name) or {}})
        except StyleError as exc:
            return self._style_error(exc)
        resp = self._ok(sessionId=self.session_id)
        resp.update(copy.deepcopy(plan))
        return resp

    def print_plan(self, sheet=None):
        return self.compute_print_pages(sheet=sheet)

    # ---------------- STORE-01 hooks ----------------
    @classmethod
    def open_from_store(cls, store, asset_id, workbook_id=None, display_name=None,
                        session_id=None, link_hub=None, read_only=False):
        opened = store.open_session(asset_id, read_only=read_only, title=display_name)
        if not opened.get("ok"):
            raise GridStoreError(opened)
        try:
            snap = json.loads(opened["draftText"])
            wb = Workbook.from_snapshot(snap)
        except Exception as exc:
            raise GridStoreError(error_response(
                "validation_failed", f"stored grid content is not a valid workbook snapshot: {exc}",
                reason="invalid_stored_grid"))
        sess = cls(workbook_id or asset_id, asset_id=asset_id,
                   display_name=display_name or wb.display_name or asset_id,
                   snapshot=snap, session_id=session_id, link_hub=link_hub)
        sess.store = store
        sess.store_session_id = opened["sessionId"]
        sess.store_base_rev = opened["baseRev"]
        sess.store_asset_id = asset_id
        sess._last_persisted_text = opened["draftText"]
        return sess

    @classmethod
    def resume_from_store(cls, store, store_session_id, workbook_id=None, asset_id=None,
                          display_name=None, session_id=None, link_hub=None):
        """Resume a persisted STORE-01 session (e.g. after process restart) with its draft."""
        info = store.session_info(store_session_id)
        if not info.get("ok"):
            raise GridStoreError(info)
        if info.get("disposed"):
            raise GridStoreError(error_response("session_disposed",
                                                "stored grid session is disposed",
                                                reason="session_disposed",
                                                actions=("reconnect",)))
        asset = info.get("assetId") if asset_id is None else asset_id
        try:
            snap = json.loads(info["draftText"])
            wb = Workbook.from_snapshot(snap)
        except Exception as exc:
            raise GridStoreError(error_response(
                "validation_failed",
                f"stored grid draft is not a valid workbook snapshot: {exc}",
                reason="invalid_stored_grid"))
        sess = cls(workbook_id or store_session_id, asset_id=asset,
                   display_name=display_name or wb.display_name or asset,
                   snapshot=snap, session_id=session_id, link_hub=link_hub)
        sess.store = store
        sess.store_session_id = store_session_id
        sess.store_base_rev = info["baseRev"]
        sess.store_asset_id = asset
        sess._last_persisted_text = info["draftText"]
        return sess

    def persist_draft(self, command_id=None, actor="user"):
        if self.store is None or self.store_session_id is None:
            return self._err("invalid_request", "grid session is not attached to a store",
                             reason="no_store")
        text = self.workbook.snapshot_json()
        cmd = command_id or f"grid-draft-{len(self.undo_stack)}-{self.tx_counter + 1}"
        res = self.store.apply_edit(self.store_session_id, self.store_base_rev, cmd,
                                    {"op": "setText", "text": text}, actor=actor)
        if res.get("ok"):
            self._last_persisted_text = text
            self.store_last_draft = res
        return res

    def commit_to_store(self, idempotency_key, actor="user"):
        if self.store is None or self.store_session_id is None:
            return self._err("invalid_request", "grid session is not attached to a store",
                             reason="no_store")
        text = self.workbook.snapshot_json()
        cached = self._commit_receipts.get(idempotency_key)
        if cached is not None:
            if cached["text"] != text:
                return self._err("idempotency_conflict",
                                 "idempotencyKey was reused with different workbook content",
                                 reason="idempotency_conflict",
                                 actions=("none",))
            replay = copy.deepcopy(cached["receipt"])
            replay["idempotentReplay"] = True
            return replay
        if text != self._last_persisted_text:
            draft = self.persist_draft(
                command_id=f"draft-before-{idempotency_key}-{self.tx_counter}", actor=actor)
            if not draft.get("ok"):
                return draft
        receipt = self.store.commit_session(self.store_session_id, self.store_base_rev,
                                            idempotency_key, actor=actor)
        if receipt.get("ok"):
            self.store_base_rev = receipt["committedRevision"]
            self.store_last_commit = receipt
            self._last_persisted_text = text
            self._commit_receipts[idempotency_key] = {"text": text,
                                                      "receipt": copy.deepcopy(receipt)}
        return receipt
