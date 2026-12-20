"""Grouped/XY table layouts, replicate subcolumns, paired-mapping validation and C04 profile.

Internal headless extension for EXT-C04.  Uses only Python standard library modules
and sibling modules: no filesystem, no workers, no GUI or external desktop software.
The existing ColumnTable schema/behavior is left untouched; new layout tables use
distinct snapshot schemas and deterministic stable IDs.
"""
from __future__ import annotations

import copy

from .table import ColumnTable, TABLE_SCHEMA, parse_input_scalar

GROUPED_TABLE_SCHEMA = "prism.grouped-table.v1"
XY_TABLE_SCHEMA = "prism.xy-table.v1"
TABLE_KINDS = ("column", "grouped", "xy")
VALUE_TYPES = ("number", "text")


class LayoutError(ValueError):
    """Validation/operation error carrying a stable PACT reason and details."""

    def __init__(self, reason, message, details=None, code="validation_failed"):
        self.reason = reason
        self.message = message
        self.details = copy.deepcopy(details) if details is not None else {}
        self.code = code
        super().__init__(message)


def _clean_name(value, reason, field):
    if not isinstance(value, str) or not value.strip():
        raise LayoutError(reason, "%s must be a non-empty string" % field,
                          {field: value})
    return value.strip()


def _clean_value_type(value, reason, field):
    if value is None:
        value = "number"
    if not isinstance(value, str) or value not in VALUE_TYPES:
        raise LayoutError(reason, "%s must be one of %s" % (field, list(VALUE_TYPES)),
                          {field: value})
    return value


def _validate_row(row):
    if not isinstance(row, int) or isinstance(row, bool) or row < 1:
        raise LayoutError("invalid_row", "row must be a positive integer", {"row": row})


def normalize_grouped_groups(groups):
    if not isinstance(groups, list):
        raise LayoutError("invalid_layout", "groups must be a list", {"groups": groups})
    if not groups:
        raise LayoutError("empty_groups", "at least one group is required", {})
    normalized = []
    seen_groups = set()
    sub_counter = 0
    for gi, raw_group in enumerate(groups, 1):
        if not isinstance(raw_group, dict):
            raise LayoutError("invalid_group", "each group must be an object",
                              {"index": gi})
        group_name = _clean_name(raw_group.get("name"), "invalid_group_name", "name")
        gkey = group_name.casefold()
        if gkey in seen_groups:
            raise LayoutError("duplicate_group_name",
                              "duplicate group name %r" % group_name,
                              {"groupName": group_name})
        seen_groups.add(gkey)
        raw_subs = raw_group.get("subcolumns")
        if not isinstance(raw_subs, list):
            raise LayoutError("invalid_subcolumns",
                              "group subcolumns must be a list",
                              {"groupName": group_name})
        if not raw_subs:
            raise LayoutError("missing_replicate_subcolumn",
                              "each group requires at least one replicate subcolumn",
                              {"groupName": group_name})
        subs = []
        seen_subs = set()
        for si, raw_sub in enumerate(raw_subs, 1):
            if isinstance(raw_sub, str):
                raw_sub = {"name": raw_sub}
            if not isinstance(raw_sub, dict):
                raise LayoutError("invalid_subcolumn",
                                  "each subcolumn must be an object",
                                  {"groupName": group_name, "index": si})
            sub_name = _clean_name(raw_sub.get("name"), "invalid_subcolumn_name", "name")
            skey = sub_name.casefold()
            if skey in seen_subs:
                raise LayoutError("duplicate_subcolumn_name",
                                  "duplicate subcolumn name %r in group" % sub_name,
                                  {"groupName": group_name, "subcolumnName": sub_name})
            seen_subs.add(skey)
            value_type = _clean_value_type(raw_sub.get("valueType"),
                                           "invalid_subcolumn_type", "valueType")
            sub_counter += 1
            subs.append({"subcolumnId": "sub-%04d" % sub_counter,
                         "name": sub_name, "order": si, "valueType": value_type})
        normalized.append({"groupId": "group-%04d" % gi, "name": group_name,
                           "order": gi, "subcolumns": subs})
    return normalized


def _stored_grouped_groups(groups):
    if not isinstance(groups, list) or not groups:
        raise ValueError("grouped table snapshot requires non-empty groups")
    out = []
    seen_groups = set()
    seen_subs = set()
    for gi, group in enumerate(groups, 1):
        if not isinstance(group, dict):
            raise ValueError("invalid group in grouped snapshot")
        gid = group.get("groupId")
        if not isinstance(gid, str) or not gid or gid in seen_groups:
            raise ValueError("invalid/duplicate groupId in grouped snapshot")
        seen_groups.add(gid)
        gname = _clean_name(group.get("name"), "invalid_group_name", "name")
        raw_subs = group.get("subcolumns")
        if not isinstance(raw_subs, list) or not raw_subs:
            raise ValueError("grouped snapshot group requires subcolumns")
        subs = []
        for si, sub in enumerate(raw_subs, 1):
            if not isinstance(sub, dict):
                raise ValueError("invalid subcolumn in grouped snapshot")
            sid = sub.get("subcolumnId")
            if not isinstance(sid, str) or not sid or sid in seen_subs:
                raise ValueError("invalid/duplicate subcolumnId in grouped snapshot")
            seen_subs.add(sid)
            sname = _clean_name(sub.get("name"), "invalid_subcolumn_name", "name")
            vtype = _clean_value_type(sub.get("valueType"),
                                      "invalid_subcolumn_type", "valueType")
            order = sub.get("order", si)
            if not isinstance(order, int) or isinstance(order, bool) or order < 1:
                raise ValueError("invalid subcolumn order in grouped snapshot")
            subs.append({"subcolumnId": sid, "name": sname, "order": order,
                         "valueType": vtype})
        order = group.get("order", gi)
        if not isinstance(order, int) or isinstance(order, bool) or order < 1:
            raise ValueError("invalid group order in grouped snapshot")
        out.append({"groupId": gid, "name": gname, "order": order,
                    "subcolumns": subs})
    return out


def normalize_xy_layout(x_column, y_columns):
    if not isinstance(x_column, dict):
        raise LayoutError("invalid_x_column", "x_column must be an object",
                          {"xColumn": x_column})
    x_name = _clean_name(x_column.get("name"), "invalid_series_name", "name")
    x_type = _clean_value_type(x_column.get("valueType"),
                               "invalid_series_type", "valueType")
    if not isinstance(y_columns, list):
        raise LayoutError("invalid_y_series", "y_columns must be a list",
                          {"yColumns": y_columns})
    if not y_columns:
        raise LayoutError("invalid_y_series", "at least one Y series is required",
                          {"yColumns": y_columns})
    seen_names = {x_name.casefold()}
    y_series = []
    for i, raw in enumerate(y_columns, 1):
        if isinstance(raw, str):
            raw = {"name": raw}
        if not isinstance(raw, dict):
            raise LayoutError("invalid_y_series", "each Y series must be an object",
                              {"index": i})
        name = _clean_name(raw.get("name"), "invalid_series_name", "name")
        key = name.casefold()
        if key in seen_names:
            raise LayoutError("duplicate_series_name",
                              "duplicate series name %r" % name,
                              {"seriesName": name})
        seen_names.add(key)
        vtype = _clean_value_type(raw.get("valueType"),
                                  "invalid_series_type", "valueType")
        sid = "y-%04d" % i
        y_series.append({"seriesId": sid, "columnId": sid, "name": name,
                         "order": i, "valueType": vtype})
    x_col = {"columnId": "x-0001", "name": x_name, "valueType": x_type}
    return x_col, y_series


def _stored_xy_layout(data):
    x = data.get("xColumn")
    ys = data.get("ySeries")
    if not isinstance(x, dict) or not isinstance(ys, list) or not ys:
        raise ValueError("invalid XY snapshot layout")
    xid = x.get("columnId")
    if not isinstance(xid, str) or not xid:
        raise ValueError("invalid xColumn.columnId in XY snapshot")
    x_name = _clean_name(x.get("name"), "invalid_series_name", "name")
    x_type = _clean_value_type(x.get("valueType"), "invalid_series_type", "valueType")
    x_col = {"columnId": xid, "name": x_name, "valueType": x_type}
    out = []
    seen_ids = {xid}
    seen_names = {x_name.casefold()}
    for i, raw in enumerate(ys, 1):
        if not isinstance(raw, dict):
            raise ValueError("invalid ySeries in XY snapshot")
        sid = raw.get("seriesId")
        cid = raw.get("columnId", sid)
        if (not isinstance(sid, str) or not sid or sid in seen_ids
                or cid != sid):
            raise ValueError("invalid/duplicate seriesId in XY snapshot")
        seen_ids.add(sid)
        name = _clean_name(raw.get("name"), "invalid_series_name", "name")
        key = name.casefold()
        if key in seen_names:
            raise ValueError("duplicate series name in XY snapshot")
        seen_names.add(key)
        vtype = _clean_value_type(raw.get("valueType"), "invalid_series_type", "valueType")
        order = raw.get("order", i)
        if not isinstance(order, int) or isinstance(order, bool) or order < 1:
            raise ValueError("invalid series order in XY snapshot")
        out.append({"seriesId": sid, "columnId": cid, "name": name,
                    "order": order, "valueType": vtype})
    return x_col, out


class LayoutTable(ColumnTable):
    """Shared validation helpers for layout-backed tables."""

    kind = "layout"

    def ensure_column(self, column_id, name=None):
        raise LayoutError("layout_table_columns_immutable",
                          "columns are defined by the table layout",
                          {"columnId": column_id}, code="invalid_command")

    def paste_columns(self, *args, **kwargs):
        raise LayoutError("layout_table_paste_unsupported",
                          "paste_columns is only available for column tables",
                          {}, code="unsupported_operation")

    def _validate_column_and_row(self, column_id, row):
        if not isinstance(column_id, str) or self.column(column_id) is None:
            raise LayoutError("unknown_column", "unknown column %r" % column_id,
                              {"columnId": column_id})
        _validate_row(row)

    def _enforce_declared_type(self, column_id, value, value_type):
        col = self.column(column_id) or {}
        declared = col.get("valueType", "number")
        if value is None:
            return None, value_type
        if declared == "text":
            if value_type == "number" or not isinstance(value, str):
                raise LayoutError("invalid_cell_value",
                                  "text column requires a string value",
                                  {"columnId": column_id, "valueType": declared})
            return value, "text"
        if value_type == "text":
            raise LayoutError("invalid_cell_value",
                              "number column does not accept a text value",
                              {"columnId": column_id, "valueType": declared})
        if value_type == "number":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise LayoutError("invalid_cell_value",
                                  "number column requires a numeric value",
                                  {"columnId": column_id, "valueType": declared})
            return value, "number"
        if isinstance(value, bool):
            raise LayoutError("invalid_cell_value",
                              "boolean values are not supported in number columns",
                              {"columnId": column_id, "valueType": declared})
        if isinstance(value, (int, float)):
            return value, "number"
        if isinstance(value, str):
            if value.strip() == "":
                return None, None
            parsed = parse_input_scalar(value)
            if (isinstance(parsed, bool) or not isinstance(parsed, (int, float))):
                raise LayoutError("invalid_cell_value",
                                  "number column requires a numeric value",
                                  {"columnId": column_id, "valueType": declared})
            return parsed, "number"
        raise LayoutError("invalid_cell_value",
                          "unsupported cell value type",
                          {"columnId": column_id, "valueType": declared})

    def set_cell_value(self, column_id, row, value, value_type=None):
        self._validate_column_and_row(column_id, row)
        value, value_type = self._enforce_declared_type(column_id, value, value_type)
        try:
            return super().set_cell_value(column_id, row, value, value_type)
        except ValueError as exc:
            raise LayoutError("invalid_cell_value", str(exc),
                              {"columnId": column_id, "row": row})

    def clear_cell(self, column_id, row):
        self._validate_column_and_row(column_id, row)
        return super().clear_cell(column_id, row)

    def exclude_cell(self, column_id, row):
        self._validate_column_and_row(column_id, row)
        if super().cell_state(column_id, row) == "empty":
            raise LayoutError("cell_empty", "cannot exclude an empty cell",
                              {"columnId": column_id, "row": row})
        return super().exclude_cell(column_id, row)

    def include_cell(self, column_id, row):
        self._validate_column_and_row(column_id, row)
        if super().cell_state(column_id, row) == "empty":
            raise LayoutError("cell_empty", "cannot include an empty cell",
                              {"columnId": column_id, "row": row})
        return super().include_cell(column_id, row)

    def cell_state(self, column_id, row):
        self._validate_column_and_row(column_id, row)
        return super().cell_state(column_id, row)

    def cell_value(self, column_id, row):
        self._validate_column_and_row(column_id, row)
        return super().cell_value(column_id, row)


class GroupedTable(LayoutTable):
    kind = "grouped"
    SNAPSHOT_SCHEMA = GROUPED_TABLE_SCHEMA

    def __init__(self, table_id="table-s1", name="Grouped Table", groups=None):
        super().__init__(table_id, name)
        self.groups = normalize_grouped_groups(groups)
        self._rebuild_columns()

    def _rebuild_columns(self):
        self.columns = []
        self.cells = {}
        self.subcolumn_to_group = {}
        self.subcolumns = {}
        order = 0
        for group in self.groups:
            for sub in group["subcolumns"]:
                order += 1
                sid = sub["subcolumnId"]
                self.columns.append({
                    "id": sid, "name": sub["name"], "groupId": group["groupId"],
                    "groupName": group["name"], "subcolumnId": sid,
                    "valueType": sub["valueType"], "order": order,
                })
                self.cells[sid] = {}
                self.subcolumn_to_group[sid] = group["groupId"]
                self.subcolumns[sid] = {
                    "groupId": group["groupId"], "groupName": group["name"],
                    "subcolumnId": sid, "name": sub["name"],
                    "order": sub["order"], "globalOrder": order,
                    "valueType": sub["valueType"],
                }

    def resolve_group(self, group_id):
        if not isinstance(group_id, str) or not group_id:
            raise LayoutError("unknown_group", "unknown group", {"groupId": group_id})
        for group in self.groups:
            if group["groupId"] == group_id:
                return group
        raise LayoutError("unknown_group", "unknown group", {"groupId": group_id})

    def resolve_subcolumn(self, group_id, subcolumn_id):
        group = self.resolve_group(group_id)
        if not isinstance(subcolumn_id, str) or not subcolumn_id:
            raise LayoutError("unknown_subcolumn", "unknown subcolumn",
                              {"groupId": group_id, "subcolumnId": subcolumn_id})
        for sub in group["subcolumns"]:
            if sub["subcolumnId"] == subcolumn_id:
                return group, sub
        raise LayoutError("unknown_subcolumn",
                          "subcolumn %r does not belong to group %r" % (subcolumn_id, group_id),
                          {"groupId": group_id, "subcolumnId": subcolumn_id})

    def group_subcolumn_map(self):
        return {
            "groups": [{"groupId": g["groupId"], "name": g["name"],
                        "order": g["order"],
                        "subcolumns": [copy.deepcopy(s) for s in g["subcolumns"]]}
                       for g in self.groups],
            "groupToSubcolumns": {g["groupId"]: [s["subcolumnId"] for s in g["subcolumns"]]
                                  for g in self.groups},
            "subcolumnToGroup": {s["subcolumnId"]: g["groupId"]
                                 for g in self.groups for s in g["subcolumns"]},
            "subcolumns": {s["subcolumnId"]: copy.deepcopy(self.subcolumns[s["subcolumnId"]])
                           for g in self.groups for s in g["subcolumns"]},
        }

    def layout_public(self):
        rows = sorted(self.rows)
        cells = []
        row_pairing = []
        for row in rows:
            row_cells = []
            for group in self.groups:
                for sub in group["subcolumns"]:
                    sid = sub["subcolumnId"]
                    state = super().cell_state(sid, row)
                    value = super().cell_value(sid, row)
                    item = {"row": row, "groupId": group["groupId"],
                            "groupName": group["name"], "subcolumnId": sid,
                            "subcolumnName": sub["name"], "subcolumnOrder": sub["order"],
                            "state": state, "value": value}
                    cells.append(item)
                    row_cells.append({"groupId": group["groupId"],
                                      "subcolumnId": sid, "state": state,
                                      "value": value})
            row_pairing.append({"row": row, "cells": row_cells})
        mapped = self.group_subcolumn_map()
        return {
            "tableId": self.table_id, "tableKind": "grouped", "name": self.name,
            "rows": rows,
            "columns": [{"columnId": s["subcolumnId"], "name": s["name"],
                         "groupId": s["groupId"], "groupName": s["groupName"],
                         "order": s["globalOrder"], "valueType": s["valueType"]}
                        for s in (self.subcolumns[c["id"]] for c in self.columns)],
            "groups": mapped["groups"],
            "groupToSubcolumns": mapped["groupToSubcolumns"],
            "subcolumnToGroup": mapped["subcolumnToGroup"],
            "subcolumns": mapped["subcolumns"],
            "cells": cells,
            "rowPairing": row_pairing,
        }

    # ---- grouped cell APIs ----
    def set_subcolumn_value(self, group_id, subcolumn_id, row, value, value_type=None):
        self.resolve_subcolumn(group_id, subcolumn_id)
        return self.set_cell_value(subcolumn_id, row, value, value_type)

    def subcolumn_cell_state(self, group_id, subcolumn_id, row):
        self.resolve_subcolumn(group_id, subcolumn_id)
        return self.cell_state(subcolumn_id, row)

    def subcolumn_cell_value(self, group_id, subcolumn_id, row):
        self.resolve_subcolumn(group_id, subcolumn_id)
        return self.cell_value(subcolumn_id, row)

    def exclude_subcolumn_cell(self, group_id, subcolumn_id, row):
        self.resolve_subcolumn(group_id, subcolumn_id)
        return self.exclude_cell(subcolumn_id, row)

    def include_subcolumn_cell(self, group_id, subcolumn_id, row):
        self.resolve_subcolumn(group_id, subcolumn_id)
        return self.include_cell(subcolumn_id, row)

    def clear_subcolumn_cell(self, group_id, subcolumn_id, row):
        self.resolve_subcolumn(group_id, subcolumn_id)
        return self.clear_cell(subcolumn_id, row)

    def snapshot(self):
        cells = {}
        for cid in self.column_ids():
            cells[cid] = {str(row): copy.deepcopy(rec)
                          for row, rec in sorted(self.cells.get(cid, {}).items())}
        return {
            "schema": GROUPED_TABLE_SCHEMA, "tableKind": "grouped",
            "tableId": self.table_id, "name": self.name,
            "groups": copy.deepcopy(self.groups),
            "rows": list(self.rows), "cells": cells,
        }

    @classmethod
    def from_snapshot(cls, data):
        if not isinstance(data, dict) or data.get("schema") != GROUPED_TABLE_SCHEMA:
            raise ValueError("invalid grouped table snapshot schema")
        table = cls.__new__(cls)
        ColumnTable.__init__(table, data.get("tableId") or "table-s1",
                             data.get("name") or "Grouped Table")
        table.groups = _stored_grouped_groups(data.get("groups"))
        table._rebuild_columns()
        table.rows = sorted(int(r) for r in (data.get("rows") or []))
        for cid in table.column_ids():
            table.cells[cid] = {}
            for row_text, rec in (data.get("cells", {}).get(cid) or {}).items():
                if rec is None:
                    continue
                row = int(row_text)
                _validate_row(row)
                table.cells[cid][row] = {
                    "value": copy.deepcopy(rec.get("value")),
                    "excluded": bool(rec.get("excluded", False)),
                }
                if row not in table.rows:
                    table.rows.append(row)
        table.rows.sort()
        return table


class XYTable(LayoutTable):
    kind = "xy"
    SNAPSHOT_SCHEMA = XY_TABLE_SCHEMA

    def __init__(self, table_id="table-s1", name="XY Table", x_column=None,
                 y_columns=None):
        super().__init__(table_id, name)
        self.x_column, self.y_series = normalize_xy_layout(x_column, y_columns)
        self._rebuild_columns()

    def _rebuild_columns(self):
        self.columns = []
        self.cells = {}
        self.y_series_by_id = {}
        x = self.x_column
        self.columns.append({"id": x["columnId"], "name": x["name"],
                             "role": "x", "valueType": x["valueType"]})
        self.cells[x["columnId"]] = {}
        for i, s in enumerate(self.y_series, 1):
            sid = s["seriesId"]
            self.columns.append({"id": sid, "name": s["name"], "role": "y",
                                 "seriesId": sid, "valueType": s["valueType"],
                                 "order": s["order"]})
            self.cells[sid] = {}
            self.y_series_by_id[sid] = copy.deepcopy(s)

    def resolve_series(self, series_id):
        if not isinstance(series_id, str) or series_id not in self.y_series_by_id:
            raise LayoutError("unknown_series", "unknown Y series %r" % series_id,
                              {"seriesId": series_id})
        return self.y_series_by_id[series_id]

    def resolve_xy_column(self, column_id):
        if column_id == self.x_column["columnId"]:
            return {"role": "x", "columnId": column_id,
                    "name": self.x_column["name"],
                    "valueType": self.x_column["valueType"], "seriesId": None}
        if isinstance(column_id, str) and column_id in self.y_series_by_id:
            s = self.y_series_by_id[column_id]
            return {"role": "y", "columnId": column_id, "seriesId": column_id,
                    "name": s["name"], "valueType": s["valueType"]}
        raise LayoutError("unknown_xy_column", "unknown XY column %r" % column_id,
                          {"columnId": column_id})

    def x_to_y(self):
        return {self.x_column["columnId"]: [s["seriesId"] for s in self.y_series]}

    def layout_public(self):
        rows = sorted(self.rows)
        cells = []
        row_pairing = []
        x_id = self.x_column["columnId"]
        for row in rows:
            x_state = super().cell_state(x_id, row)
            x_value = super().cell_value(x_id, row)
            cells.append({"row": row, "columnId": x_id, "role": "x",
                          "seriesId": None, "name": self.x_column["name"],
                          "state": x_state, "value": x_value})
            y_states = {}
            paired = x_state == "value"
            for s in self.y_series:
                sid = s["seriesId"]
                state = super().cell_state(sid, row)
                value = super().cell_value(sid, row)
                cells.append({"row": row, "columnId": sid, "role": "y",
                              "seriesId": sid, "name": s["name"],
                              "state": state, "value": value})
                y_states[sid] = {"state": state, "value": value}
                if state != "value":
                    paired = False
            row_pairing.append({"row": row, "xColumnId": x_id,
                                "xState": x_state, "xValue": x_value,
                                "ySeries": y_states, "paired": paired})
        return {
            "tableId": self.table_id, "tableKind": "xy", "name": self.name,
            "rows": rows,
            "xColumn": copy.deepcopy(self.x_column),
            "ySeries": copy.deepcopy(self.y_series),
            "xToY": self.x_to_y(),
            "columns": [{"columnId": c["id"], "name": c["name"],
                         "role": c.get("role"), "order": i + 1}
                        for i, c in enumerate(self.columns)],
            "cells": cells,
            "rowPairing": row_pairing,
        }

    # ---- XY cell APIs ----
    def set_x_value(self, row, value, value_type=None):
        return self.set_cell_value(self.x_column["columnId"], row, value, value_type)

    def set_y_value(self, series_id, row, value, value_type=None):
        self.resolve_series(series_id)
        return self.set_cell_value(series_id, row, value, value_type)

    def set_xy_value(self, column_id, row, value, value_type=None):
        self.resolve_xy_column(column_id)
        return self.set_cell_value(column_id, row, value, value_type)

    def xy_cell_state(self, column_id, row):
        self.resolve_xy_column(column_id)
        return self.cell_state(column_id, row)

    def xy_cell_value(self, column_id, row):
        self.resolve_xy_column(column_id)
        return self.cell_value(column_id, row)

    def exclude_xy_cell(self, column_id, row):
        self.resolve_xy_column(column_id)
        return self.exclude_cell(column_id, row)

    def include_xy_cell(self, column_id, row):
        self.resolve_xy_column(column_id)
        return self.include_cell(column_id, row)

    def clear_xy_cell(self, column_id, row):
        self.resolve_xy_column(column_id)
        return self.clear_cell(column_id, row)

    def snapshot(self):
        cells = {}
        for cid in self.column_ids():
            cells[cid] = {str(row): copy.deepcopy(rec)
                          for row, rec in sorted(self.cells.get(cid, {}).items())}
        return {
            "schema": XY_TABLE_SCHEMA, "tableKind": "xy",
            "tableId": self.table_id, "name": self.name,
            "xColumn": copy.deepcopy(self.x_column),
            "ySeries": copy.deepcopy(self.y_series),
            "rows": list(self.rows), "cells": cells,
        }

    @classmethod
    def from_snapshot(cls, data):
        if not isinstance(data, dict) or data.get("schema") != XY_TABLE_SCHEMA:
            raise ValueError("invalid XY table snapshot schema")
        table = cls.__new__(cls)
        ColumnTable.__init__(table, data.get("tableId") or "table-s1",
                             data.get("name") or "XY Table")
        table.x_column, table.y_series = _stored_xy_layout(data)
        table._rebuild_columns()
        table.rows = sorted(int(r) for r in (data.get("rows") or []))
        for cid in table.column_ids():
            table.cells[cid] = {}
            for row_text, rec in (data.get("cells", {}).get(cid) or {}).items():
                if rec is None:
                    continue
                row = int(row_text)
                _validate_row(row)
                table.cells[cid][row] = {
                    "value": copy.deepcopy(rec.get("value")),
                    "excluded": bool(rec.get("excluded", False)),
                }
                if row not in table.rows:
                    table.rows.append(row)
        table.rows.sort()
        return table


def column_layout_public(table):
    columns = [{"columnId": c["id"], "name": c.get("name", c["id"]),
                "order": i + 1} for i, c in enumerate(table.columns)]
    rows = sorted(table.rows)
    cells = []
    for row in rows:
        for c in columns:
            cid = c["columnId"]
            cells.append({"row": row, "columnId": cid, "name": c["name"],
                          "state": table.cell_state(cid, row),
                          "value": table.cell_value(cid, row)})
    return {"tableId": table.table_id, "tableKind": "column", "name": table.name,
            "rows": rows, "columns": columns, "cells": cells}


def layout_public_for_table(table):
    if hasattr(table, "layout_public"):
        return table.layout_public()
    return column_layout_public(table)


def table_from_snapshot(data):
    if not isinstance(data, dict):
        raise ValueError("invalid table snapshot")
    schema = data.get("schema")
    if schema == TABLE_SCHEMA:
        return ColumnTable.from_snapshot(data)
    if schema == GROUPED_TABLE_SCHEMA:
        return GroupedTable.from_snapshot(data)
    if schema == XY_TABLE_SCHEMA:
        return XYTable.from_snapshot(data)
    raise ValueError("invalid prism table snapshot schema %r" % schema)


# ---------------- paired-mapping validation ----------------
def _pairing_error(kind, issues, spec):
    raise LayoutError(
        "paired_alignment_mismatch",
        "paired mapping is misaligned (%d issue%s)" % (len(issues), "" if len(issues) == 1 else "s"),
        {"tableKind": kind, "issues": copy.deepcopy(issues),
         "pairingSpec": copy.deepcopy(spec)},
    )


def _issue(code, message, fields=None, **kw):
    item = {"code": code, "message": message}
    if isinstance(fields, dict):
        item.update(fields)
    item.update(kw)
    return item


def validate_grouped_pairing(table, pairing=None):
    spec = {} if pairing is None else pairing
    if not isinstance(spec, dict):
        _pairing_error("grouped", [_issue("invalid_pairing_spec",
                                          "pairing must be an object")], spec)
    issues = []
    groups = table.groups
    group_ids = spec.get("groupIds")
    if group_ids is None:
        if len(groups) < 2:
            issues.append(_issue("paired_group_count_invalid",
                                 "at least two groups are required for pairing",
                                 {"groupCount": len(groups)}))
            group_ids = []
        else:
            group_ids = [groups[0]["groupId"], groups[1]["groupId"]]
    else:
        if not isinstance(group_ids, list) or len(group_ids) != 2:
            issues.append(_issue("paired_group_count_invalid",
                                 "groupIds must contain exactly two group IDs",
                                 {"groupIds": group_ids}))
            group_ids = []
        elif any(not isinstance(g, str) for g in group_ids):
            issues.append(_issue("invalid_pairing_spec",
                                 "groupIds entries must be strings",
                                 {"groupIds": group_ids}))
            group_ids = []
        elif len(set(group_ids)) != 2:
            issues.append(_issue("duplicate_pair_group",
                                 "paired groups must be distinct",
                                 {"groupIds": group_ids}))
            group_ids = []
    left_group = right_group = None
    if group_ids:
        for gid in group_ids:
            try:
                table.resolve_group(gid)
            except LayoutError:
                issues.append(_issue("unknown_pair_group",
                                     "unknown paired group %r" % gid,
                                     {"groupId": gid}))
        if not issues:
            left_group = table.resolve_group(group_ids[0])
            right_group = table.resolve_group(group_ids[1])
    if left_group is None or right_group is None:
        _pairing_error("grouped", issues, spec)
    left_subs = left_group["subcolumns"]
    right_subs = right_group["subcolumns"]
    if not left_subs or not right_subs:
        issues.append(_issue("missing_replicate_subcolumn",
                             "paired groups require replicate subcolumns",
                             {"groupIds": group_ids,
                              "leftCount": len(left_subs), "rightCount": len(right_subs)}))
    if len(left_subs) != len(right_subs):
        issues.append(_issue("paired_subcolumn_count_mismatch",
                             "paired groups have different subcolumn counts",
                             {"groupIds": group_ids,
                              "leftCount": len(left_subs), "rightCount": len(right_subs)}))
    raw_pairs = spec.get("subcolumnPairs")
    valid_pairs = []
    if raw_pairs is None:
        if len(left_subs) == len(right_subs):
            valid_pairs = [[i, i] for i in range(1, len(left_subs) + 1)]
    elif not isinstance(raw_pairs, list) or not raw_pairs:
        issues.append(_issue("invalid_pairing_spec",
                             "subcolumnPairs must be a non-empty list",
                             {"subcolumnPairs": raw_pairs}))
    else:
        for idx, pair in enumerate(raw_pairs, 1):
            if (not isinstance(pair, (list, tuple)) or len(pair) != 2
                    or any(not isinstance(v, int) or isinstance(v, bool) for v in pair)):
                issues.append(_issue("invalid_pairing_spec",
                                     "each subcolumn pair must be two integers",
                                     {"pairIndex": idx, "pair": list(pair) if isinstance(pair, (list, tuple)) else pair}))
                continue
            a, b = pair
            if not (1 <= a <= len(left_subs)) or not (1 <= b <= len(right_subs)):
                issues.append(_issue("pairing_index_out_of_range",
                                     "subcolumn pairing index out of range",
                                     {"pairIndex": idx, "leftIndex": a, "rightIndex": b,
                                      "leftCount": len(left_subs),
                                      "rightCount": len(right_subs)}))
                continue
            valid_pairs.append([a, b])
        left_idx = [a for a, _b in valid_pairs]
        right_idx = [b for _a, b in valid_pairs]
        if len(set(left_idx)) != len(left_idx) or len(set(right_idx)) != len(right_idx):
            issues.append(_issue("duplicate_pairing_index",
                                 "paired indices must be unique on each side",
                                 {"leftIndices": left_idx, "rightIndices": right_idx}))
    if valid_pairs and len(left_subs) == len(right_subs):
        if len(valid_pairs) != len(left_subs):
            issues.append(_issue("paired_subcolumn_count_mismatch",
                                 "subcolumn pairing must cover every replicate subcolumn",
                                 {"leftCount": len(left_subs),
                                  "rightCount": len(right_subs),
                                  "pairCount": len(valid_pairs)}))
        for a, b in valid_pairs:
            if (1 <= a <= len(left_subs)) and (1 <= b <= len(right_subs)):
                lt = left_subs[a - 1]["valueType"]
                rt = right_subs[b - 1]["valueType"]
                if lt != rt:
                    issues.append(_issue("pairing_subcolumn_type_incompatible",
                                         "paired subcolumns have incompatible value types",
                                         {"leftSubcolumnId": left_subs[a - 1]["subcolumnId"],
                                          "rightSubcolumnId": right_subs[b - 1]["subcolumnId"],
                                          "leftValueType": lt, "rightValueType": rt}))
    if issues:
        _pairing_error("grouped", issues, spec)
    pairs = []
    for i, (a, b) in enumerate(valid_pairs, 1):
        ls = left_subs[a - 1]
        rs = right_subs[b - 1]
        pairs.append({
            "pairIndex": i,
            "left": {"groupId": left_group["groupId"],
                     "subcolumnId": ls["subcolumnId"], "name": ls["name"],
                     "subcolumnIndex": a, "valueType": ls["valueType"]},
            "right": {"groupId": right_group["groupId"],
                      "subcolumnId": rs["subcolumnId"], "name": rs["name"],
                      "subcolumnIndex": b, "valueType": rs["valueType"]},
        })
    rows = sorted(table.rows)
    row_pairing = []
    for row in rows:
        row_pairs = []
        for p in pairs:
            l_id = p["left"]["subcolumnId"]
            r_id = p["right"]["subcolumnId"]
            row_pairs.append({
                "pairIndex": p["pairIndex"],
                "left": {"subcolumnId": l_id,
                         "state": table.cell_state(l_id, row),
                         "value": table.cell_value(l_id, row)},
                "right": {"subcolumnId": r_id,
                          "state": table.cell_state(r_id, row),
                          "value": table.cell_value(r_id, row)},
            })
        row_pairing.append({"row": row, "pairs": row_pairs})
    return {
        "pairingKind": "grouped_replicate_pairing",
        "groupIds": list(group_ids),
        "groups": [{"groupId": g["groupId"], "name": g["name"],
                    "subcolumnCount": len(g["subcolumns"])}
                   for g in (left_group, right_group)],
        "subcolumnPairs": pairs,
        "rows": rows,
        "rowPairing": row_pairing,
        "pairedStatisticsSupported": False,
    }


def validate_xy_pairing(table, pairing=None):
    spec = {} if pairing is None else pairing
    if not isinstance(spec, dict):
        _pairing_error("xy", [_issue("invalid_pairing_spec",
                                     "pairing must be an object")], spec)
    issues = []
    x_id = table.x_column["columnId"]
    all_y = [s["seriesId"] for s in table.y_series]
    if "xColumnId" in spec and spec.get("xColumnId") != x_id:
        issues.append(_issue("unknown_x_column",
                             "xColumnId does not match the XY table's X column",
                             {"expected": x_id, "given": spec.get("xColumnId")}))
    y_ids = spec.get("ySeriesIds", all_y)
    if not isinstance(y_ids, list) or not y_ids:
        issues.append(_issue("invalid_pairing_spec",
                             "ySeriesIds must be a non-empty list",
                             {"ySeriesIds": y_ids}))
        y_ids = []
    else:
        if len(set(y_ids)) != len(y_ids):
            issues.append(_issue("duplicate_pairing_index",
                                 "Y series selection contains duplicates",
                                 {"ySeriesIds": y_ids}))
        for sid in y_ids:
            if not isinstance(sid, str) or sid not in table.y_series_by_id:
                issues.append(_issue("unknown_y_series",
                                     "unknown Y series %r" % sid,
                                     {"seriesId": sid}))
    rows = sorted(table.rows)
    row_indices = spec.get("rowIndices")
    if row_indices is None:
        selected_rows = list(rows)
    elif not isinstance(row_indices, list) or not row_indices:
        issues.append(_issue("invalid_pairing_spec",
                             "rowIndices must be a non-empty list",
                             {"rowIndices": row_indices}))
        selected_rows = []
    else:
        selected_rows = []
        for idx, row in enumerate(row_indices, 1):
            if not isinstance(row, int) or isinstance(row, bool) or row < 1:
                issues.append(_issue("invalid_pairing_spec",
                                     "rowIndices entries must be positive integers",
                                     {"index": idx, "row": row}))
                continue
            if row not in rows:
                issues.append(_issue("pairing_index_out_of_range",
                                     "row pairing index out of range",
                                     {"index": idx, "row": row, "rows": rows}))
                continue
            selected_rows.append(row)
        if len(set(selected_rows)) != len(selected_rows):
            issues.append(_issue("duplicate_pairing_index",
                                 "row pairing indices must be unique",
                                 {"rowIndices": row_indices}))
        if len(selected_rows) != len(rows) or set(selected_rows) != set(rows):
            issues.append(_issue("xy_row_count_mismatch",
                                 "rowIndices must cover every table row",
                                 {"rowIndices": row_indices, "tableRows": rows}))
    if not rows:
        issues.append(_issue("xy_row_pair_missing",
                             "XY table has no rows to pair",
                             {"xColumnId": x_id}))
    x_present = sorted(r for r in rows if table.cell_state(x_id, r) != "empty")
    for sid in y_ids:
        if sid not in table.y_series_by_id:
            continue
        if table.x_column["valueType"] != table.y_series_by_id[sid]["valueType"]:
            issues.append(_issue("pairing_subcolumn_type_incompatible",
                                 "X and Y declared value types are incompatible",
                                 {"xValueType": table.x_column["valueType"],
                                  "yValueType": table.y_series_by_id[sid]["valueType"]}))
            break
    for sid in y_ids:
        if sid not in table.y_series_by_id:
            continue
        y_present = sorted(r for r in rows if table.cell_state(sid, r) != "empty")
        if len(x_present) != len(y_present) or set(x_present) != set(y_present):
            issues.append(_issue("xy_row_count_mismatch",
                                 "X and Y row pair counts do not match",
                                 {"xColumnId": x_id, "ySeriesId": sid,
                                  "xRowCount": len(x_present),
                                  "yRowCount": len(y_present),
                                  "missingXRows": sorted(set(y_present) - set(x_present)),
                                  "missingYRows": sorted(set(x_present) - set(y_present))}))
    for row in selected_rows:
        x_state = table.cell_state(x_id, row)
        if x_state != "value":
            issues.append(_issue("xy_x_value_missing",
                                 "X value is missing or not usable for pairing",
                                 {"row": row, "xColumnId": x_id, "state": x_state}))
            issues.append(_issue("xy_row_pair_missing",
                                 "row has no usable X/Y pair",
                                 {"row": row, "xColumnId": x_id, "state": x_state}))
        for sid in y_ids:
            if sid not in table.y_series_by_id:
                continue
            y_state = table.cell_state(sid, row)
            if y_state != "value":
                issues.append(_issue("xy_y_value_missing",
                                     "Y value is missing or not usable for pairing",
                                     {"row": row, "ySeriesId": sid, "state": y_state}))
                issues.append(_issue("xy_row_pair_missing",
                                     "row has no usable X/Y pair",
                                     {"row": row, "ySeriesId": sid, "state": y_state}))
    if issues:
        _pairing_error("xy", issues, spec)
    row_pairs = []
    pairs = []
    for row in selected_rows:
        x_val = table.cell_value(x_id, row)
        y_map = {}
        pair_items = []
        for sid in y_ids:
            y_val = table.cell_value(sid, row)
            y_map[sid] = {"state": table.cell_state(sid, row), "value": y_val}
            pair_items.append({"row": row, "xColumnId": x_id,
                               "xValue": x_val, "ySeriesId": sid,
                               "yValue": y_val})
            pairs.append({"row": row, "xColumnId": x_id,
                          "ySeriesId": sid, "xValue": x_val,
                          "yValue": y_val})
        row_pairs.append({"row": row, "xColumnId": x_id,
                          "xValue": x_val, "ySeries": y_map,
                          "pairs": pair_items})
    return {
        "pairingKind": "xy_rowwise_pairing",
        "xColumnId": x_id,
        "ySeriesIds": list(y_ids),
        "rows": selected_rows,
        "rowPairs": row_pairs,
        "pairs": pairs,
        "pairedStatisticsSupported": False,
    }


# ---------------- C04 capability profile / external unverified report ----------------
C04_PROFILE = {
    "profileId": "prism-c04-headless",
    "label": "Prism 风格分组/XY/重复值子列（内部无头参考扩展）",
    "task": "EXT-C04",
    "catalogId": "C04",
    "gapCardId": "GAP-EXT-prism-C04-macos-arm64",
    "referenceKind": "internal-headless-subset",
    "desktopSoftware": "real Prism desktop not installed/downloaded/launched; not real Prism acceptance",
    "nativeFormats": [".pzfx", ".pzf"],
}

C04_CAPABILITIES = [
    {
        "id": "C04_grouped_table_replicate_subcolumns",
        "title": "Grouped 表与重复值子列（内部无头）",
        "status": "supported",
        "publicApi": "PrismSession.create_table(kind='grouped')/table_layout()/group_subcolumn_map()/set_subcolumn_value()/exclude_subcolumn_cell()/include_subcolumn_cell()/clear_subcolumn_cell()",
        "note": "Multiple groups with >=1 replicate subcolumn each; deterministic group-/sub- IDs/order/names; value/excluded/empty states; layout mapping reconstructs every group/subcolumn/row cell; internal headless scope only, not real Prism desktop parity.",
    },
    {
        "id": "C04_xy_table_row_pairing",
        "title": "XY 表、X→Y 映射与行配对查询（内部无头）",
        "status": "supported",
        "publicApi": "PrismSession.create_table(kind='xy')/table_layout()/set_x_value()/set_y_value()/xy_cell_state()/exclude_xy_cell()/clear_xy_cell()",
        "note": "Explicit X column and >=1 Y series with deterministic IDs/order/names; xToY mapping and rowPairing expose X/Y values/states; writing Y on a row with empty X is stored but marked unpaired and rejected by pairing validation.",
    },
    {
        "id": "C04_paired_mapping_validation_rejects_misalignment",
        "title": "配对映射校验与错位拒绝计算（内部无头）",
        "status": "supported",
        "publicApi": "PrismSession.validate_paired_mapping()/run_analysis(pairing=...)",
        "note": "Validates grouped paired subcolumn count/coverage/index uniqueness/type compatibility and XY X/Y row presence/count/coverage; misalignment returns PACT validation_failed/paired_alignment_mismatch before any stats engine call, with result/version/snapshot/undo unchanged; aligned mapping returned without inventing paired numeric statistics.",
    },
    {
        "id": "prism_grouped_xy_subcolumns_desktop_parity",
        "title": "真实 Prism 分组/XY/子列表桌面行为对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "Real Prism desktop creation of grouped/XY tables, replicate subcolumn columns, drag/drop layout and native pair semantics were not launched/installed/read/compared; requires owner-approved isolated environment.",
    },
    {
        "id": "prism_paired_statistics_numeric",
        "title": "配对统计算法与真实 Prism 数值对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "No paired t-test/paired algorithm numeric computation or Prism baseline comparison is implemented or claimed; C04 only validates alignment and refuses to silently compute misaligned pairs.",
    },
    {
        "id": "prism_native_pzfx_exchange",
        "title": "原生 .pzfx/.pzf 读写与导出",
        "status": "unsupported",
        "publicApi": None,
        "note": "No native Prism project parsing/writing or export implementation; snapshots are internal JSON only.",
    },
    {
        "id": "prism_gui_drag_ime_clipboard_export",
        "title": "真实 Prism GUI 拖拽/输入法/剪贴板/导出",
        "status": "unsupported",
        "publicApi": None,
        "note": "No GUI, drag-and-drop, input method, clipboard, Office/WPS interop or graphical export; headless API only.",
    },
]

C04_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "profileId": "prism-c04-headless",
    "policy": "headless boundary: no Prism desktop/GUI launch; no download/install; no real user Prism project/data/config read or write; no native .pzfx exchange",
    "softwareStatement": "Prism desktop software not installed/downloaded/launched by this card; real Prism grouped/XY/subcolumn layouts and paired statistics were not compared",
    "nativeFormats": [".pzfx", ".pzf"],
    "features": {
        "desktopReopen": False,
        "nativePzfxRoundTrip": False,
        "groupedUiDragDrop": False,
        "subcolumnUiImeInput": False,
        "guiClipboardAndExport": False,
        "pairedTTestNumeric": False,
        "pairedAlgorithmComparison": False,
    },
    "requiredForVerification": "Owner-approved isolated machine with genuine Prism desktop and synthetic fixtures; never download/install/launch from this card.",
    "noLaunchStatement": "This card did not launch, install, download or connect to Prism desktop, any GUI toolkit or any user project/data file.",
}


def c04_profile_info():
    return copy.deepcopy(C04_PROFILE)


def c04_capability_report():
    counts = {"supported": 0, "limited_degradation": 0,
              "unsupported": 0, "unverified_external": 0}
    for item in C04_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": c04_profile_info(),
        "capabilities": copy.deepcopy(C04_CAPABILITIES),
        "summary": counts,
        "total": len(C04_CAPABILITIES),
        "unsupportedCodes": {
            "prism_native_pzfx_exchange": "unsupported",
            "prism_gui_drag_ime_clipboard_export": "unsupported",
            "prism_grouped_xy_subcolumns_desktop_parity": "unverified_external",
            "prism_paired_statistics_numeric": "unverified_external",
        },
        "disclaimer": "C04 supports only internal headless grouped/XY/replicate-subcolumn layouts, mapping queries and pairing-misalignment rejection; real Prism desktop parity, pzfx/GUI/clipboard/export and paired statistical algorithms are unverified or unsupported.",
    }


def c04_unverified_external_report():
    return copy.deepcopy(C04_UNVERIFIED_EXTERNAL)
