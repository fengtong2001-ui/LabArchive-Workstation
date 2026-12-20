"""Headless SPSS-style statistics workspace (MOD-I, stdlib only).

Owns variable dictionary metadata, value labels, user-missing rules, shared raw
rows, view filtering, recode-to-new-variable provenance, undo/redo, snapshots
and output tree nodes.  Statistics computation is delegated to an injected
engine port (e.g. workers.statistics.StatisticsEngine).  Imports only stdlib +
sibling modules; no filesystem/network/GUI access and no imports of other
editors, adapters, workers, core, shell or hosts.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .profiles import (DATA_TYPES, DICTIONARY_SCHEMA, FILTER_OPERATORS,
                       MEASURES, OUTPUT_TREE_SCHEMA, RECODE_ELSE_KEYWORDS,
                       SESSION_SCHEMA)

_MISSING = object()
TOL = 1e-12
FREQ_SCHEMA = "statistics.frequency.v1"
DESC_SCHEMA = "statistics.descriptive.v1"
MAX_DECIMALS = 12
MAX_WIDTH = 64


class SessionError(Exception):
    def __init__(self, code, message, reason, details=None, recoverable=False,
                 actions=("none",)):
        super().__init__(message)
        self.code = code
        self.message = message
        self.reason = reason
        self.details = dict(details or {})
        self.details.setdefault("reason", reason)
        self.recoverable = recoverable
        self.actions = tuple(actions)


def _is_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _num_eq(a, b):
    return abs(float(a) - float(b)) <= TOL + 1e-12 * abs(float(b))


def _values_equal(a, b, data_type):
    if data_type == "numeric":
        return _is_number(a) and _is_number(b) and _num_eq(a, b)
    return isinstance(a, str) and isinstance(b, str) and a == b


def _matches_type(value, data_type):
    if data_type == "numeric":
        return _is_number(value)
    return isinstance(value, str)


def _validate_value(value, data_type, reason="value_type_mismatch", **ctx):
    if value is None:
        return
    if not _matches_type(value, data_type):
        raise SessionError("type_mismatch",
                           f"value {value!r} does not match {data_type}",
                           reason, dict(ctx, value=repr(value)))


def _normalize_missing_rules(rules, data_type):
    if rules is None:
        return []
    if not isinstance(rules, list):
        raise SessionError("validation_failed", "userMissing must be a list",
                           "invalid_missing_rule",
                           {"kind": type(rules).__name__})
    out = []
    for idx, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise SessionError("validation_failed",
                               f"missing rule #{idx} must be an object",
                               "invalid_missing_rule", {"index": idx})
        kind = rule.get("kind")
        if kind == "discrete":
            values = rule.get("values")
            if not isinstance(values, list) or not values:
                raise SessionError("validation_failed",
                                   "discrete missing rule needs non-empty values",
                                   "invalid_missing_rule", {"index": idx})
            clean = []
            for value in values:
                if value is None or not _matches_type(value, data_type):
                    raise SessionError("type_mismatch",
                                       f"missing value {value!r} does not match {data_type}",
                                       "missing_value_type_mismatch",
                                       {"index": idx, "value": repr(value)})
                if any(_values_equal(value, seen, data_type) for seen in clean):
                    raise SessionError("validation_failed",
                                       f"duplicate missing value {value!r}",
                                       "duplicate_missing_value",
                                       {"index": idx, "value": repr(value)})
                clean.append(copy.deepcopy(value))
            out.append({"kind": "discrete", "values": clean})
        elif kind == "range":
            if data_type != "numeric":
                raise SessionError("validation_failed",
                                   "range missing rule requires numeric data",
                                   "invalid_missing_rule", {"index": idx})
            lo = rule.get("min")
            hi = rule.get("max")
            if lo is None and hi is None:
                raise SessionError("validation_failed",
                                   "range missing rule needs min and/or max",
                                   "invalid_missing_rule", {"index": idx})
            if lo is not None and not _is_number(lo):
                raise SessionError("validation_failed",
                                   "range min must be finite numeric",
                                   "invalid_missing_rule",
                                   {"index": idx, "min": repr(lo)})
            if hi is not None and not _is_number(hi):
                raise SessionError("validation_failed",
                                   "range max must be finite numeric",
                                   "invalid_missing_rule",
                                   {"index": idx, "max": repr(hi)})
            if lo is not None and hi is not None and float(lo) > float(hi):
                raise SessionError("validation_failed",
                                   "range min must be <= max",
                                   "invalid_missing_range",
                                   {"min": lo, "max": hi})
            inclusive = rule.get("inclusive", True)
            if not isinstance(inclusive, bool):
                raise SessionError("validation_failed",
                                   "range inclusive must be boolean",
                                   "invalid_missing_rule", {"index": idx})
            out.append({"kind": "range", "min": lo, "max": hi,
                        "inclusive": inclusive})
        else:
            raise SessionError("validation_failed",
                               f"unsupported missing rule kind {kind!r}",
                               "invalid_missing_rule",
                               {"index": idx, "kind": repr(kind)})
    return out


def _normalize_value_labels(value_labels, data_type):
    if value_labels is None:
        return []
    if not isinstance(value_labels, list):
        raise SessionError("validation_failed", "valueLabels must be a list",
                           "invalid_value_labels",
                           {"kind": type(value_labels).__name__})
    out = []
    for idx, entry in enumerate(value_labels):
        if not isinstance(entry, dict) or "value" not in entry or "label" not in entry:
            raise SessionError("validation_failed",
                               f"value label #{idx} must be {{value, label}}",
                               "invalid_value_label", {"index": idx})
        value = entry["value"]
        label = entry["label"]
        if value is None or not _matches_type(value, data_type):
            raise SessionError("type_mismatch",
                               f"value label value {value!r} does not match {data_type}",
                               "value_label_type_mismatch", {"index": idx})
        if not isinstance(label, str) or not label.strip():
            raise SessionError("validation_failed",
                               "value label must be a non-empty string",
                               "invalid_value_label", {"index": idx})
        if any(_values_equal(value, seen["value"], data_type) for seen in out):
            raise SessionError("validation_failed",
                               f"duplicate value label for {value!r}",
                               "duplicate_value_label",
                               {"index": idx, "value": repr(value)})
        out.append({"value": copy.deepcopy(value), "label": label})
    return out


def _is_user_missing(value, rules):
    if value is None:
        return False
    for rule in rules:
        if rule["kind"] == "discrete":
            for item in rule["values"]:
                if _values_equal(value, item, "numeric" if _is_number(value) else "string"):
                    return True
        elif rule["kind"] == "range" and _is_number(value):
            lo = rule.get("min")
            hi = rule.get("max")
            inclusive = rule.get("inclusive", True)
            num = float(value)
            if inclusive:
                if lo is not None and num < float(lo) - TOL:
                    continue
                if hi is not None and num > float(hi) + TOL:
                    continue
                return True
            if lo is not None and num <= float(lo) + TOL:
                continue
            if hi is not None and num >= float(hi) - TOL:
                continue
            return True
    return False


def _label_for(variable, value):
    for entry in variable["valueLabels"]:
        if _values_equal(value, entry["value"], variable["dataType"]):
            return entry["label"]
    return None


def _format_raw(value, variable):
    if value is None:
        return "."
    if variable["dataType"] == "numeric":
        value = float(value)
        if value == 0.0:
            value = 0.0
        return "%.*f" % (variable["decimals"], value)
    return value


def _range_includes(rule, value):
    lo = float(rule["min"])
    hi = float(rule["max"])
    num = float(value)
    lo_ok = num > lo - TOL if not rule.get("minInclusive", True) else num >= lo - TOL
    hi_ok = num < hi + TOL if not rule.get("maxInclusive", True) else num <= hi + TOL
    return lo_ok and hi_ok


def _ranges_overlap(r1, r2):
    lo1, hi1 = float(r1["min"]), float(r1["max"])
    lo2, hi2 = float(r2["min"]), float(r2["max"])
    lo = max(lo1, lo2)
    hi = min(hi1, hi2)
    if lo < hi - TOL:
        return True
    if abs(lo - hi) <= TOL:
        point = lo
        def has(rule):
            p = point
            a = p > float(rule["min"]) + TOL or rule.get("minInclusive", True)
            b = p < float(rule["max"]) - TOL or rule.get("maxInclusive", True)
            return a and b
        return has(r1) and has(r2)
    return False


class StatisticsSession:
    def __init__(self, session_id="stats-session", stats_engine=None,
                 dictionary_id="dict-0001", dataset_id="dataset-0001"):
        self.session_id = session_id
        self.stats_engine = stats_engine
        self.dictionary_id = dictionary_id
        self.dataset_id = dataset_id

        self.variables = {}
        self.variable_order = []
        self.rows = []
        self.filter_state = None
        self.label_display = False
        self.view_mode = "data"
        self.outputs = {}
        self.output_order = []
        self.recode_log = []

        self.variable_counter = 0
        self.filter_counter = 0
        self.output_counter = 0
        self.version_counter = 1
        self.document_version = "r1"
        self.trace_seq = 0
        self.undo_stack = []
        self.redo_stack = []

    # ---------------- envelopes / internal helpers ----------------
    def _trace(self):
        self.trace_seq += 1
        return "stats-%04d" % self.trace_seq

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    def _from_error(self, exc):
        return error_response(exc.code, exc.message, reason=exc.reason,
                              details=exc.details, recoverable=exc.recoverable,
                              actions=exc.actions, trace_id=self._trace())

    def _bump_version(self):
        self.version_counter += 1
        self.document_version = "r%d" % self.version_counter

    def _model_state(self):
        return {
            "variables": copy.deepcopy(self.variables),
            "variableOrder": list(self.variable_order),
            "rows": copy.deepcopy(self.rows),
            "filter": copy.deepcopy(self.filter_state),
            "recodeHistory": copy.deepcopy(self.recode_log),
            "variableCounter": self.variable_counter,
            "filterCounter": self.filter_counter,
        }

    def _restore_model(self, state):
        self.variables = copy.deepcopy(state["variables"])
        self.variable_order = list(state["variableOrder"])
        self.rows = copy.deepcopy(state["rows"])
        self.filter_state = copy.deepcopy(state["filter"])
        self.recode_log = copy.deepcopy(state["recodeHistory"])
        self.variable_counter = state["variableCounter"]
        self.filter_counter = state["filterCounter"]

    def _commit(self, label, mutate):
        before = self._model_state()
        try:
            result = mutate()
        except SessionError as exc:
            self._restore_model(before)
            return self._from_error(exc)
        except Exception as exc:  # defensive: never leave partial state
            self._restore_model(before)
            return self._err("internal_error", f"statistics operation failed: {exc}",
                             "internal_error", recoverable=True)
        if isinstance(result, dict) and result.get("ok"):
            self.undo_stack.append({"label": label, "state": before})
            self.redo_stack = []
            self._bump_version()
            result["version"] = self.document_version
        return result

    # ---------------- resolution / metadata helpers ----------------
    def _find_var(self, variable_id):
        if not isinstance(variable_id, str) or variable_id not in self.variables:
            raise SessionError("not_found", f"unknown variable {variable_id!r}",
                               "variable_not_found", {"variableId": variable_id})
        return self.variables[variable_id]

    def _find_var_by_name(self, name):
        if not isinstance(name, str) or not name.strip():
            raise SessionError("not_found", "unknown variable name", "variable_not_found",
                               {"name": name})
        key = name.strip().casefold()
        for vid in self.variable_order:
            if self.variables[vid]["name"].casefold() == key:
                return self.variables[vid]
        raise SessionError("not_found", f"unknown variable name {name!r}",
                           "variable_not_found", {"name": name})

    def _validate_new_name(self, name):
        if not isinstance(name, str) or not name.strip():
            raise SessionError("validation_failed", "variable name must be a non-empty string",
                               "invalid_variable_name", {"name": repr(name)})
        clean = name.strip()
        if len(clean) > MAX_WIDTH:
            raise SessionError("validation_failed", "variable name is too long",
                               "invalid_variable_name", {"name": clean})
        for vid in self.variable_order:
            if self.variables[vid]["name"].casefold() == clean.casefold():
                raise SessionError("validation_failed",
                                   f"duplicate variable name {clean!r}",
                                   "duplicate_variable_name",
                                   {"name": clean, "existingVariableId": vid})
        return clean

    @staticmethod
    def _validate_metadata(data_type, measure, decimals, width, label):
        if data_type not in DATA_TYPES:
            raise SessionError("validation_failed",
                               f"unsupported dataType {data_type!r}",
                               "invalid_data_type", {"dataType": repr(data_type)})
        if measure not in MEASURES:
            raise SessionError("validation_failed",
                               f"unsupported measure {measure!r}",
                               "invalid_measure", {"measure": repr(measure)})
        if (not isinstance(decimals, int) or isinstance(decimals, bool)
                or decimals < 0 or decimals > MAX_DECIMALS):
            raise SessionError("validation_failed",
                               "decimals must be an integer in 0..12",
                               "invalid_decimals", {"decimals": repr(decimals)})
        if (not isinstance(width, int) or isinstance(width, bool)
                or width < 1 or width > MAX_WIDTH):
            raise SessionError("validation_failed", "width must be an integer in 1..64",
                               "invalid_width", {"width": repr(width)})
        if not isinstance(label, str):
            raise SessionError("validation_failed", "variable label must be a string",
                               "invalid_variable_label", {"label": repr(label)})

    def _recompute_filter_hidden(self):
        if not self.filter_state:
            return
        condition = self.filter_state["condition"]
        hidden = []
        for row in self.rows:
            if not self._eval_condition(condition, row):
                hidden.append(row["rowId"])
        self.filter_state["hiddenRowIds"] = hidden

    def _display_value(self, variable, raw):
        if raw is None:
            return "."
        if self.label_display:
            label = _label_for(variable, raw)
            if label is not None:
                return label
        return _format_raw(raw, variable)

    # ---------------- public read API ----------------
    def list_variables(self):
        return ok(dictionaryId=self.dictionary_id, count=len(self.variable_order),
                  variableIds=list(self.variable_order),
                  variables=[copy.deepcopy(self.variables[v])
                             for v in self.variable_order])

    def get_variable(self, variable_id):
        try:
            var = self._find_var(variable_id)
        except SessionError as exc:
            return self._from_error(exc)
        return ok(dictionaryId=self.dictionary_id, variable=copy.deepcopy(var))

    def data_view(self, include_hidden=False):
        hidden = set(self.filter_state["hiddenRowIds"]) if self.filter_state else set()
        visible_ids = [r["rowId"] for r in self.rows if r["rowId"] not in hidden]
        hidden_ids = [r["rowId"] for r in self.rows if r["rowId"] in hidden]
        columns = []
        for vid in self.variable_order:
            v = self.variables[vid]
            columns.append({"variableId": vid, "name": v["name"],
                            "dataType": v["dataType"], "measure": v["measure"],
                            "decimals": v["decimals"], "width": v["width"]})
        row_out = []
        for row in self.rows:
            is_hidden = row["rowId"] in hidden
            if is_hidden and not include_hidden:
                continue
            values = {vid: copy.deepcopy(row["values"].get(vid))
                      for vid in self.variable_order}
            display = {vid: self._display_value(self.variables[vid],
                                                row["values"].get(vid))
                       for vid in self.variable_order}
            row_out.append({"rowId": row["rowId"], "values": values,
                            "display": display, "hidden": is_hidden})
        return ok(view="data", dictionaryId=self.dictionary_id,
                  datasetId=self.dataset_id, rowCount=len(self.rows),
                  visibleRowCount=len(visible_ids), hiddenRowIds=hidden_ids,
                  visibleRowIds=visible_ids, filter=copy.deepcopy(self.filter_state),
                  labelDisplay=self.label_display, columns=columns, rows=row_out,
                  rawValuesDigest=self.raw_values_digest())

    def variable_view(self):
        variables = []
        for vid in self.variable_order:
            record = copy.deepcopy(self.variables[vid])
            variables.append(record)
        return ok(view="variable", dictionaryId=self.dictionary_id,
                  dictionarySchema=DICTIONARY_SCHEMA,
                  dictionaryVersion=self.document_version, rowCount=len(self.rows),
                  variables=variables, rawValuesDigest=self.raw_values_digest())

    def set_view_mode(self, view):
        if view not in ("data", "variable"):
            return self._err("validation_failed", f"unknown view {view!r}",
                             "invalid_view_mode", {"view": repr(view)})
        self.view_mode = view
        return ok(viewMode=self.view_mode, labelDisplay=self.label_display,
                  rowCount=len(self.rows), visibleRowCount=len(self.visible_row_ids()),
                  rawValuesDigest=self.raw_values_digest())

    def current_view(self):
        if self.view_mode == "variable":
            return self.variable_view()
        return self.data_view(include_hidden=True)

    def raw_values_matrix(self):
        return [{"rowId": row["rowId"],
                 "values": [copy.deepcopy(row["values"].get(vid))
                            for vid in self.variable_order]}
                for row in self.rows]

    def raw_values_digest(self):
        payload = {
            "variableIds": list(self.variable_order),
            "rowIds": [row["rowId"] for row in self.rows],
            "values": [[row["values"].get(vid) for vid in self.variable_order]
                       for row in self.rows],
        }
        return "sha256:" + sha256_hex(canonical_json(payload))

    def summary(self):
        return ok(schema=SESSION_SCHEMA, sessionId=self.session_id,
                  dictionaryId=self.dictionary_id, datasetId=self.dataset_id,
                  variableCount=len(self.variable_order), rowCount=len(self.rows),
                  visibleRowCount=len(self.visible_row_ids()),
                  filterActive=self.filter_state is not None,
                  labelDisplay=self.label_display, viewMode=self.view_mode,
                  outputCount=len(self.output_order), version=self.document_version,
                  rawValuesDigest=self.raw_values_digest(),
                  engineInjected=self.stats_engine is not None)

    # ---------------- I01 variable dictionary ----------------
    def add_variable(self, name, values, data_type="numeric", measure="scale",
                     decimals=2, width=8, label="", value_labels=None,
                     user_missing=None):
        def mutate():
            clean_name = self._validate_new_name(name)
            self._validate_metadata(data_type, measure, decimals, width, label)
            labels = _normalize_value_labels(value_labels, data_type)
            rules = _normalize_missing_rules(user_missing, data_type)
            if not isinstance(values, list):
                raise SessionError("validation_failed", "values must be a list",
                                   "invalid_values", {"name": clean_name})
            if self.rows and len(values) != len(self.rows):
                raise SessionError("validation_failed",
                                   "all variables must have the same row count",
                                   "row_count_mismatch",
                                   {"expected": len(self.rows), "got": len(values)})
            for idx, value in enumerate(values):
                _validate_value(value, data_type, "value_type_mismatch",
                                rowIndex=idx)
            vid = "var-%04d" % (self.variable_counter + 1)
            record = {
                "variableId": vid,
                "dictionaryId": self.dictionary_id,
                "name": clean_name,
                "dataType": data_type,
                "measure": measure,
                "decimals": decimals,
                "width": width,
                "label": label,
                "valueLabels": copy.deepcopy(labels),
                "userMissing": copy.deepcopy(rules),
                "provenance": {"kind": "source", "affectedRows": len(values)},
            }
            if not self.rows:
                self.rows = [{"rowId": "row-%04d" % (i + 1),
                              "values": {vid: copy.deepcopy(value)}}
                             for i, value in enumerate(values)]
            else:
                for row, value in zip(self.rows, values):
                    row["values"][vid] = copy.deepcopy(value)
            self.variables[vid] = record
            self.variable_order.append(vid)
            self.variable_counter += 1
            return ok(operation="add_variable", dictionaryId=self.dictionary_id,
                      variable=copy.deepcopy(record), rowCount=len(self.rows))
        return self._commit("add_variable:%s" % name, mutate)

    def update_variable(self, variable_id, patch=None, **kwargs):
        merged = {}
        if patch is not None:
            if not isinstance(patch, dict):
                return self._err("invalid_request", "patch must be an object",
                                 "invalid_variable_property")
            merged.update(patch)
        merged.update(kwargs)
        aliases = {"value_labels": "valueLabels", "user_missing": "userMissing"}
        normalized = {}
        allowed = {"measure", "decimals", "width", "label", "valueLabels",
                   "userMissing"}
        for key, value in merged.items():
            key = aliases.get(key, key)
            if key not in allowed:
                return self._err("validation_failed",
                                 f"unsupported or protected variable property {key!r}",
                                 "invalid_variable_property", {"property": key})
            normalized[key] = value
        if not normalized:
            return self.get_variable(variable_id)

        def mutate():
            var = self._find_var(variable_id)
            changes = {}
            measure = normalized.get("measure", var["measure"])
            decimals = normalized.get("decimals", var["decimals"])
            width = normalized.get("width", var["width"])
            label = normalized.get("label", var["label"])
            self._validate_metadata(var["dataType"], measure, decimals, width, label)
            changes.update({"measure": measure, "decimals": decimals,
                            "width": width, "label": label})
            if "valueLabels" in normalized:
                changes["valueLabels"] = _normalize_value_labels(
                    normalized["valueLabels"], var["dataType"])
            if "userMissing" in normalized:
                changes["userMissing"] = _normalize_missing_rules(
                    normalized["userMissing"], var["dataType"])
            var.update(copy.deepcopy(changes))
            self._recompute_filter_hidden()
            return ok(operation="update_variable",
                      variable=copy.deepcopy(var),
                      updatedProperties=sorted(normalized))
        return self._commit("update_variable:%s" % variable_id, mutate)

    def set_value_labels(self, variable_id, value_labels):
        return self.update_variable(variable_id, {"valueLabels": value_labels})

    def set_user_missing(self, variable_id, rules):
        return self.update_variable(variable_id, {"userMissing": rules})

    def set_measure(self, variable_id, measure):
        return self.update_variable(variable_id, {"measure": measure})

    def set_decimals(self, variable_id, decimals):
        return self.update_variable(variable_id, {"decimals": decimals})

    def set_value_label_display(self, enabled):
        if not isinstance(enabled, bool):
            return self._err("invalid_request", "label display flag must be boolean",
                             "invalid_label_display",
                             {"value": repr(enabled)})
        self.label_display = enabled
        return ok(operation="set_value_label_display",
                  labelDisplay=self.label_display,
                  rawValuesDigest=self.raw_values_digest())

    # ---------------- I02 filtering ----------------
    def _resolve_condition_variable(self, cond):
        if "variableId" in cond:
            return self._find_var(cond["variableId"])
        if "variableName" in cond:
            return self._find_var_by_name(cond["variableName"])
        raise SessionError("validation_failed", "filter condition needs variableId or variableName",
                           "invalid_filter_condition")

    def _validate_condition(self, cond):
        if not isinstance(cond, dict):
            raise SessionError("validation_failed", "filter condition must be an object",
                               "invalid_filter_condition")
        if cond.get("op") in ("and", "or"):
            extra = set(cond.keys()) - {"op", "conditions"}
            if extra:
                raise SessionError("validation_failed",
                                   "composite filter has unexpected keys",
                                   "invalid_filter_condition",
                                   {"keys": sorted(extra)})
            children = cond.get("conditions")
            if not isinstance(children, list) or not children:
                raise SessionError("validation_failed",
                                   "composite filter needs non-empty conditions",
                                   "invalid_filter_condition")
            return {"op": cond["op"],
                    "conditions": [self._validate_condition(c) for c in children]}
        if "operator" not in cond:
            raise SessionError("validation_failed", "filter condition missing operator",
                               "invalid_filter_condition")
        if "op" in cond and cond.get("op") not in ("and", "or"):
            raise SessionError("validation_failed", "unknown composite op",
                               "invalid_filter_condition", {"op": repr(cond.get("op"))})
        var = self._resolve_condition_variable(cond)
        op = cond["operator"]
        if op not in FILTER_OPERATORS:
            raise SessionError("validation_failed", f"unknown filter operator {op!r}",
                               "invalid_filter_operator", {"operator": repr(op)})
        out = {"variableId": var["variableId"], "operator": op}
        if op in ("is_system_missing", "is_user_missing", "is_valid", "is_missing"):
            if "value" in cond:
                raise SessionError("validation_failed",
                                   f"operator {op} does not accept a value",
                                   "invalid_filter_condition", {"operator": op})
            return out
        if "value" not in cond:
            raise SessionError("validation_failed", f"operator {op} needs a value",
                               "invalid_filter_condition", {"operator": op})
        value = cond["value"]
        if op in ("in", "not_in"):
            if not isinstance(value, list) or not value:
                raise SessionError("validation_failed",
                                   f"operator {op} needs a non-empty value list",
                                   "invalid_filter_value", {"operator": op})
            clean = []
            for item in value:
                _validate_value(item, var["dataType"], "filter_value_type_mismatch",
                                variableId=var["variableId"])
                if item is None:
                    raise SessionError("type_mismatch",
                                       "membership filter values cannot be null",
                                       "filter_value_type_mismatch",
                                       {"variableId": var["variableId"]})
                clean.append(copy.deepcopy(item))
            out["value"] = clean
            return out
        if op in ("lt", "le", "gt", "ge") and var["dataType"] != "numeric":
            raise SessionError("validation_failed",
                               f"operator {op} requires numeric variable",
                               "invalid_filter_operator", {"operator": op})
        if value is None or not _matches_type(value, var["dataType"]):
            raise SessionError("type_mismatch",
                               f"filter value {value!r} does not match {var['dataType']}",
                               "filter_value_type_mismatch",
                               {"variableId": var["variableId"], "value": repr(value)})
        out["value"] = copy.deepcopy(value)
        return out

    def _eval_leaf(self, leaf, row):
        var = self.variables[leaf["variableId"]]
        raw = row["values"].get(var["variableId"])
        op = leaf["operator"]
        user_missing = raw is not None and _is_user_missing(raw, var["userMissing"])
        if op == "is_system_missing":
            return raw is None
        if op == "is_user_missing":
            return user_missing
        if op == "is_valid":
            return raw is not None and not user_missing
        if op == "is_missing":
            return raw is None or user_missing
        if raw is None or user_missing:
            return False
        value = leaf.get("value")
        if var["dataType"] == "numeric":
            a = float(raw)
            if op == "in":
                return any(_num_eq(a, x) for x in value)
            if op == "not_in":
                return not any(_num_eq(a, x) for x in value)
            b = float(value)
            if op == "eq":
                return abs(a - b) <= TOL + 1e-12 * abs(b)
            if op == "ne":
                return abs(a - b) > TOL + 1e-12 * abs(b)
            if op == "lt":
                return a < b - TOL
            if op == "le":
                return a <= b + TOL
            if op == "gt":
                return a > b + TOL
            if op == "ge":
                return a >= b - TOL
            return False
        if op == "eq":
            return raw == value
        if op == "ne":
            return raw != value
        if op == "in":
            return raw in value
        if op == "not_in":
            return raw not in value
        return False

    def _eval_condition(self, cond, row):
        if cond.get("op") in ("and", "or"):
            vals = [self._eval_condition(c, row) for c in cond["conditions"]]
            return all(vals) if cond["op"] == "and" else any(vals)
        return self._eval_leaf(cond, row)

    def apply_filter(self, condition, name="filter"):
        try:
            clean_condition = self._validate_condition(condition)
        except SessionError as exc:
            return self._from_error(exc)
        if not isinstance(name, str) or not name.strip():
            return self._err("validation_failed", "filter name must be non-empty",
                             "invalid_filter_name", {"name": repr(name)})

        def mutate():
            hidden = [row["rowId"] for row in self.rows
                      if not self._eval_condition(clean_condition, row)]
            fid = "filter-%04d" % (self.filter_counter + 1)
            state = {"filterId": fid, "name": name.strip(),
                     "condition": copy.deepcopy(clean_condition),
                     "hiddenRowIds": hidden}
            self.filter_state = state
            self.filter_counter += 1
            visible = [r["rowId"] for r in self.rows if r["rowId"] not in set(hidden)]
            return ok(operation="filter_rows", filter=copy.deepcopy(state),
                      hiddenRowIds=list(hidden), visibleRowIds=visible,
                      rowCount=len(self.rows), visibleRowCount=len(visible))
        return self._commit("filter_rows:%s" % name, mutate)

    def clear_filter(self):
        if self.filter_state is None:
            all_ids = [r["rowId"] for r in self.rows]
            return ok(operation="clear_filter", cleared=False, filter=None,
                      hiddenRowIds=[], visibleRowIds=all_ids,
                      rowCount=len(self.rows), visibleRowCount=len(all_ids))

        def mutate():
            self.filter_state = None
            all_ids = [r["rowId"] for r in self.rows]
            return ok(operation="clear_filter", cleared=True, filter=None,
                      hiddenRowIds=[], visibleRowIds=all_ids,
                      rowCount=len(self.rows), visibleRowCount=len(all_ids))
        return self._commit("clear_filter", mutate)

    def get_filter(self):
        if self.filter_state is None:
            return ok(active=False, filter=None, hiddenRowIds=[],
                      visibleRowIds=self.visible_row_ids(),
                      rowCount=len(self.rows),
                      visibleRowCount=len(self.rows))
        return ok(active=True, filter=copy.deepcopy(self.filter_state),
                  hiddenRowIds=list(self.filter_state["hiddenRowIds"]),
                  visibleRowIds=self.visible_row_ids(),
                  rowCount=len(self.rows),
                  visibleRowCount=len(self.visible_row_ids()))

    def visible_row_ids(self):
        if self.filter_state is None:
            return [r["rowId"] for r in self.rows]
        hidden = set(self.filter_state["hiddenRowIds"])
        return [r["rowId"] for r in self.rows if r["rowId"] not in hidden]

    # ---------------- I02 recode to new variable ----------------
    def _normalize_recode_mapping(self, mapping, source_var, target_type):
        if not isinstance(mapping, list):
            raise SessionError("validation_failed", "recode mapping must be a list",
                               "invalid_recode_mapping")
        source_type = source_var["dataType"]
        exact_rules = []
        range_rules = []
        order = []
        for idx, rule in enumerate(mapping):
            if not isinstance(rule, dict):
                raise SessionError("validation_failed",
                                   f"recode rule #{idx} must be an object",
                                   "invalid_recode_mapping", {"index": idx})
            if "from" in rule:
                extra = set(rule.keys()) - {"from", "to"}
                if extra or "to" not in rule:
                    raise SessionError("validation_failed",
                                       f"recode rule #{idx} needs from/to only",
                                       "invalid_recode_mapping", {"index": idx})
                src_val = rule["from"]
                if src_val is None or not _matches_type(src_val, source_type):
                    raise SessionError("type_mismatch",
                                       f"recode from {src_val!r} does not match {source_type}",
                                       "recode_source_type_mismatch", {"index": idx})
                dst_val = rule["to"]
                if dst_val is not None:
                    _validate_value(dst_val, target_type,
                                    "recode_target_type_mismatch", index=idx)
                if any(_values_equal(src_val, e["from"], source_type)
                       for e in exact_rules):
                    raise SessionError("validation_failed",
                                       f"duplicate recode from value {src_val!r}",
                                       "duplicate_recode_rule", {"index": idx})
                normalized = {"kind": "discrete", "from": copy.deepcopy(src_val),
                              "to": copy.deepcopy(dst_val)}
                exact_rules.append(normalized)
                order.append(normalized)
                continue
            kind = rule.get("kind")
            if kind == "discrete":
                extra = set(rule.keys()) - {"kind", "values", "to"}
                if extra or "values" not in rule or "to" not in rule:
                    raise SessionError("validation_failed",
                                       f"discrete recode rule #{idx} invalid",
                                       "invalid_recode_mapping", {"index": idx})
                vals = rule["values"]
                if not isinstance(vals, list) or not vals:
                    raise SessionError("validation_failed",
                                       "discrete recode values must be non-empty list",
                                       "invalid_recode_mapping", {"index": idx})
                dst_val = rule["to"]
                if dst_val is not None:
                    _validate_value(dst_val, target_type,
                                    "recode_target_type_mismatch", index=idx)
                for src_val in vals:
                    if src_val is None or not _matches_type(src_val, source_type):
                        raise SessionError("type_mismatch",
                                           f"recode from {src_val!r} does not match {source_type}",
                                           "recode_source_type_mismatch",
                                           {"index": idx})
                    if any(_values_equal(src_val, e["from"], source_type)
                           for e in exact_rules):
                        raise SessionError("validation_failed",
                                           f"duplicate recode from value {src_val!r}",
                                           "duplicate_recode_rule", {"index": idx})
                    normalized = {"kind": "discrete", "from": copy.deepcopy(src_val),
                                  "to": copy.deepcopy(dst_val)}
                    exact_rules.append(normalized)
                    order.append(normalized)
                continue
            if kind == "range":
                if source_type != "numeric":
                    raise SessionError("validation_failed",
                                       "range recode requires numeric source",
                                       "invalid_recode_mapping", {"index": idx})
                allowed = {"kind", "min", "max", "to", "minInclusive",
                           "maxInclusive", "inclusive"}
                extra = set(rule.keys()) - allowed
                if extra or "min" not in rule or "max" not in rule or "to" not in rule:
                    raise SessionError("validation_failed",
                                       f"range recode rule #{idx} invalid",
                                       "invalid_recode_mapping", {"index": idx})
                lo, hi = rule["min"], rule["max"]
                if not _is_number(lo) or not _is_number(hi) or float(lo) > float(hi):
                    raise SessionError("validation_failed",
                                       "range recode min/max must be finite with min <= max",
                                       "invalid_recode_mapping", {"index": idx})
                inclusive = rule.get("inclusive", True)
                if not isinstance(inclusive, bool):
                    raise SessionError("validation_failed",
                                       "inclusive must be boolean",
                                       "invalid_recode_mapping", {"index": idx})
                min_inc = rule.get("minInclusive", inclusive)
                max_inc = rule.get("maxInclusive", inclusive)
                if not isinstance(min_inc, bool) or not isinstance(max_inc, bool):
                    raise SessionError("validation_failed",
                                       "range inclusivity flags must be boolean",
                                       "invalid_recode_mapping", {"index": idx})
                dst_val = rule["to"]
                if dst_val is not None:
                    _validate_value(dst_val, target_type,
                                    "recode_target_type_mismatch", index=idx)
                normalized = {"kind": "range", "min": lo, "max": hi,
                              "minInclusive": min_inc, "maxInclusive": max_inc,
                              "to": copy.deepcopy(dst_val)}
                for prior in range_rules:
                    if _ranges_overlap(normalized, prior):
                        raise SessionError("validation_failed",
                                           "overlapping recode range rules",
                                           "overlapping_recode_rules",
                                           {"index": idx})
                for prior in exact_rules:
                    if _range_includes(normalized, prior["from"]):
                        raise SessionError("validation_failed",
                                           "recode rule overlaps a range rule",
                                           "overlapping_recode_rules",
                                           {"index": idx, "from": prior["from"]})
                range_rules.append(normalized)
                order.append(normalized)
                continue
            raise SessionError("validation_failed",
                               f"unknown recode rule kind {kind!r}",
                               "invalid_recode_mapping", {"index": idx})
        for exact in exact_rules:
            if any(_range_includes(rng, exact["from"]) for rng in range_rules):
                raise SessionError("validation_failed",
                                   "recode rule overlaps a range rule",
                                   "overlapping_recode_rules",
                                   {"from": exact["from"]})
        return order

    def _normalize_else_rule(self, else_rule, target_type):
        if isinstance(else_rule, str) and else_rule in RECODE_ELSE_KEYWORDS:
            return else_rule
        if else_rule is None:
            raise SessionError("validation_failed",
                               "elseRule must be error/copy/system_missing/literal",
                               "invalid_else_rule")
        if not _matches_type(else_rule, target_type):
            raise SessionError("type_mismatch",
                               f"elseRule literal {else_rule!r} does not match {target_type}",
                               "recode_target_type_mismatch")
        return copy.deepcopy(else_rule)

    def recode_to_new_variable(self, source_variable_id, new_name, mapping,
                               else_rule="error", data_type=None, measure=None,
                               decimals=None, width=None, label="",
                               value_labels=None, user_missing=None):
        def mutate():
            source = self._find_var(source_variable_id)
            clean_name = self._validate_new_name(new_name)
            target_type = data_type or source["dataType"]
            if target_type not in DATA_TYPES:
                raise SessionError("validation_failed",
                                   f"unsupported dataType {target_type!r}",
                                   "invalid_data_type", {"dataType": repr(target_type)})
            target_measure = measure or source["measure"]
            target_decimals = source["decimals"] if decimals is None else decimals
            target_width = source["width"] if width is None else width
            target_label = label or ("Recode of " + source["name"])
            self._validate_metadata(target_type, target_measure, target_decimals,
                                    target_width, target_label)
            labels = _normalize_value_labels(value_labels, target_type)
            rules = _normalize_missing_rules(user_missing, target_type)
            normalized_rules = self._normalize_recode_mapping(mapping, source, target_type)
            normalized_else = self._normalize_else_rule(else_rule, target_type)
            if normalized_else == "copy" and target_type != source["dataType"]:
                raise SessionError("type_mismatch",
                                   "elseRule copy requires same dataType as source",
                                   "recode_copy_type_mismatch")
            source_values = [row["values"].get(source_variable_id) for row in self.rows]
            new_values = []
            matched = 0
            else_count = 0
            sys_count = 0
            for row in self.rows:
                src = row["values"].get(source_variable_id)
                if src is None:
                    new_values.append(None)
                    sys_count += 1
                    continue
                hit = _MISSING
                for rule in normalized_rules:
                    if rule["kind"] == "discrete":
                        if _values_equal(src, rule["from"], source["dataType"]):
                            hit = rule["to"]
                            break
                    elif _range_includes(rule, src):
                        hit = rule["to"]
                        break
                if hit is not _MISSING:
                    new_values.append(copy.deepcopy(hit))
                    matched += 1
                else:
                    if normalized_else == "error":
                        raise SessionError("validation_failed",
                                           f"no recode rule matches value {src!r}",
                                           "unmapped_recode_value",
                                           {"rowId": row["rowId"],
                                            "value": repr(src)})
                    if normalized_else == "copy":
                        new_values.append(copy.deepcopy(src))
                    elif normalized_else == "system_missing":
                        new_values.append(None)
                    else:
                        new_values.append(copy.deepcopy(normalized_else))
                    else_count += 1
            for idx, val in enumerate(new_values):
                _validate_value(val, target_type, "recode_target_type_mismatch",
                                rowIndex=idx)
            vid = "var-%04d" % (self.variable_counter + 1)
            params = {"sourceVariableId": source_variable_id,
                      "mapping": normalized_rules, "elseRule": normalized_else,
                      "targetDataType": target_type}
            parameters_digest = "sha256:" + sha256_hex(canonical_json(params))
            provenance = {
                "kind": "recode",
                "sourceVariableId": source_variable_id,
                "sourceVariableName": source["name"],
                "sourceDataDigest": "sha256:" + sha256_hex(canonical_json(source_values)),
                "mapping": copy.deepcopy(normalized_rules),
                "elseRule": copy.deepcopy(normalized_else),
                "parametersDigest": parameters_digest,
                "affectedRows": len(self.rows),
                "matchedRows": matched,
                "elseRows": else_count,
                "systemMissingRows": sys_count,
            }
            record = {
                "variableId": vid, "dictionaryId": self.dictionary_id,
                "name": clean_name, "dataType": target_type,
                "measure": target_measure, "decimals": target_decimals,
                "width": target_width, "label": target_label,
                "valueLabels": copy.deepcopy(labels),
                "userMissing": copy.deepcopy(rules),
                "provenance": provenance,
            }
            history_entry = {
                "recodeId": "recode-%04d" % (len(self.recode_log) + 1),
                "sourceVariableId": source_variable_id,
                "sourceVariableName": source["name"],
                "outputVariableId": vid,
                "outputVariableName": clean_name,
                "mapping": copy.deepcopy(normalized_rules),
                "elseRule": copy.deepcopy(normalized_else),
                "parametersDigest": parameters_digest,
                "affectedRows": len(self.rows), "matchedRows": matched,
                "elseRows": else_count, "systemMissingRows": sys_count,
            }
            self.variables[vid] = record
            self.variable_order.append(vid)
            for row, val in zip(self.rows, new_values):
                row["values"][vid] = copy.deepcopy(val)
            self.variable_counter += 1
            self.recode_log.append(copy.deepcopy(history_entry))
            return ok(operation="recode_variable",
                      variable=copy.deepcopy(record),
                      historyEntry=copy.deepcopy(history_entry),
                      sourceVariableId=source_variable_id,
                      mapping=copy.deepcopy(normalized_rules),
                      elseRule=copy.deepcopy(normalized_else),
                      parametersDigest=parameters_digest,
                      affectedRows=len(self.rows))
        return self._commit("recode_variable:%s" % new_name, mutate)

    def recode_history(self):
        return ok(history=copy.deepcopy(self.recode_log),
                  count=len(self.recode_log))

    # ---------------- I03 statistics output ----------------
    def _store_output(self, method, var, request, response):
        self.output_counter += 1
        oid = "out-%04d" % self.output_counter
        title = ("描述统计：" if method == "descriptive" else "频数：") + var["name"]
        node = {
            "nodeId": oid,
            "outputId": oid,
            "nodeType": "OutputTable",
            "kind": method,
            "title": title,
            "dictionaryId": self.dictionary_id,
            "variableId": var["variableId"],
            "variableName": var["name"],
            "parameters": copy.deepcopy(response["parameters"]),
            "engine": copy.deepcopy(response["engine"]),
            "runId": response["runId"],
            "inputDigest": response["inputDigest"],
            "rawValuesDigest": response["rawValuesDigest"],
            "labelDisplay": response["labelDisplay"],
            "totalN": response["totalN"],
            "validN": response["validN"],
            "missingN": response["missingN"],
            "userMissingN": response["userMissingN"],
            "systemMissingN": response["systemMissingN"],
        }
        if method == "descriptive":
            for key in ("mean", "sum", "min", "max", "median", "variance",
                        "stdDev", "varianceKind"):
                node[key] = copy.deepcopy(response.get(key))
        else:
            node["validCategoryCount"] = len(response.get("validCategories", []))
            node["missingCategoryCount"] = len(response.get("missingCategories", []))
            node["systemMissingCount"] = response.get("systemMissingCount")
        record = {
            "outputId": oid,
            "nodeId": oid,
            "nodeType": "OutputTable",
            "kind": method,
            "title": title,
            "schema": response["schema"],
            "contractVersion": CONTRACT_VERSION,
            "dictionaryId": self.dictionary_id,
            "variableId": var["variableId"],
            "variableName": var["name"],
            "parameters": copy.deepcopy(response["parameters"]),
            "engine": copy.deepcopy(response["engine"]),
            "runId": response["runId"],
            "inputDigest": response["inputDigest"],
            "labelDisplay": response["labelDisplay"],
            "inputRowIds": copy.deepcopy(request["parameters"]["inputRowIds"]),
            "filterId": request["parameters"]["filterId"],
            "sourceVersion": self.document_version,
            "node": copy.deepcopy(node),
            "result": copy.deepcopy(response),
            "variableSnapshot": {
                "variableId": var["variableId"], "name": var["name"],
                "dataType": var["dataType"], "measure": var["measure"],
                "decimals": var["decimals"], "width": var["width"],
                "valueLabels": copy.deepcopy(var["valueLabels"]),
                "userMissing": copy.deepcopy(var["userMissing"]),
                "provenance": copy.deepcopy(var["provenance"]),
            },
        }
        self.outputs[oid] = record
        self.output_order.append(oid)
        return record

    def _run_stat(self, method, variable_id):
        try:
            var = self._find_var(variable_id)
        except SessionError as exc:
            return self._from_error(exc)
        engine = self.stats_engine
        if engine is None or not hasattr(engine, method):
            return self._err("unsupported_capability",
                             "statistics computation engine is not injected",
                             "stats_engine_not_injected", {"method": method})
        visible_rows = [row for row in self.rows
                        if self.filter_state is None
                        or row["rowId"] not in set(self.filter_state["hiddenRowIds"])]
        request = {
            "contractVersion": CONTRACT_VERSION,
            "method": method,
            "variableId": var["variableId"],
            "variableName": var["name"],
            "dataType": var["dataType"],
            "values": [copy.deepcopy(row["values"].get(variable_id))
                       for row in visible_rows],
            "userMissing": copy.deepcopy(var["userMissing"]),
            "valueLabels": copy.deepcopy(var["valueLabels"]),
            "labelDisplay": self.label_display,
            "parameters": {
                "filterId": self.filter_state["filterId"] if self.filter_state else None,
                "filterApplied": self.filter_state is not None,
                "inputRowIds": [row["rowId"] for row in visible_rows],
                "underlyingRowCount": len(self.rows),
            },
        }
        try:
            response = getattr(engine, method)(request)
        except Exception as exc:
            return self._err("internal_error",
                             f"statistics engine failed: {exc}",
                             "engine_exception", recoverable=True)
        if not isinstance(response, dict):
            return self._err("internal_error", "statistics engine returned non-object",
                             "invalid_engine_response")
        if response.get("ok") is not True:
            if isinstance(response.get("error"), dict):
                return copy.deepcopy(response)
            return self._err("internal_error",
                             "statistics engine returned malformed error",
                             "invalid_engine_response")
        expected_schema = DESC_SCHEMA if method == "descriptive" else FREQ_SCHEMA
        required = ("schema", "method", "engine", "runId", "inputDigest",
                    "parameters", "variable", "totalN", "validN", "missingN",
                    "userMissingN", "systemMissingN", "rawValuesDigest",
                    "labelDisplay")
        missing = [k for k in required if k not in response]
        if method == "descriptive":
            missing += [k for k in ("mean", "sum", "min", "max", "median",
                                    "variance", "stdDev") if k not in response]
        else:
            missing += [k for k in ("validCategories", "missingCategories",
                                    "systemMissingCount") if k not in response]
        if (response.get("schema") != expected_schema
                or response.get("contractVersion") != CONTRACT_VERSION
                or response.get("method") != method or missing):
            return self._err("internal_error",
                             "statistics engine response lacks required provenance",
                             "invalid_engine_response",
                             {"schema": response.get("schema"),
                              "missing": missing})
        record = self._store_output(method, var, request, response)
        return ok(operation="run_" + method, outputId=record["outputId"],
                  output=copy.deepcopy(record), node=copy.deepcopy(record["node"]))

    def run_frequency(self, variable_id):
        return self._run_stat("frequency", variable_id)

    def run_descriptive(self, variable_id):
        return self._run_stat("descriptive", variable_id)

    def get_output(self, output_id):
        if not isinstance(output_id, str) or output_id not in self.outputs:
            return self._err("not_found", f"unknown output {output_id!r}",
                             "output_not_found", {"outputId": output_id})
        return ok(output=copy.deepcopy(self.outputs[output_id]))

    def list_outputs(self):
        items = []
        for oid in self.output_order:
            rec = self.outputs[oid]
            item = {"outputId": oid, "kind": rec["kind"], "title": rec["title"],
                    "variableId": rec["variableId"],
                    "validN": rec["node"]["validN"],
                    "missingN": rec["node"]["missingN"]}
            if rec["kind"] == "descriptive":
                item["mean"] = rec["node"].get("mean")
            items.append(item)
        return ok(dictionaryId=self.dictionary_id, count=len(items),
                  outputs=items)

    def output_tree(self):
        children = [copy.deepcopy(self.outputs[oid]["node"])
                    for oid in self.output_order]
        return ok(schema=OUTPUT_TREE_SCHEMA, contractVersion=CONTRACT_VERSION,
                  root={"nodeId": "output-root", "nodeType": "OutputRoot",
                        "dictionaryId": self.dictionary_id,
                        "datasetLabel": self.dataset_id,
                        "children": children})

    def locate_output(self, output_id):
        if not isinstance(output_id, str) or output_id not in self.outputs:
            return self._err("not_found", f"unknown output {output_id!r}",
                             "output_not_found", {"outputId": output_id})
        rec = self.outputs[output_id]
        var = self.variables.get(rec["variableId"])
        out = {
            "outputId": output_id, "kind": rec["kind"], "title": rec["title"],
            "variableId": rec["variableId"], "variableName": rec["variableName"],
            "dictionaryId": self.dictionary_id,
            "parameters": copy.deepcopy(rec["parameters"]),
            "engine": copy.deepcopy(rec["engine"]),
            "runId": rec["runId"], "inputDigest": rec["inputDigest"],
            "labelDisplay": rec["labelDisplay"],
            "validN": rec["node"]["validN"], "missingN": rec["node"]["missingN"],
            "userMissingN": rec["node"]["userMissingN"],
            "systemMissingN": rec["node"]["systemMissingN"],
            "filterId": rec["filterId"], "inputRowIds": list(rec["inputRowIds"]),
            "sourceVersion": rec["sourceVersion"],
            "variable": copy.deepcopy(var) if var is not None
            else copy.deepcopy(rec["variableSnapshot"]),
            "node": copy.deepcopy(rec["node"]),
        }
        if rec["kind"] == "descriptive":
            out["mean"] = rec["node"].get("mean")
        return ok(**out)

    def outputs_for_variable(self, variable_id):
        try:
            self._find_var(variable_id)
        except SessionError as exc:
            return self._from_error(exc)
        ids = [oid for oid in self.output_order
               if self.outputs[oid]["variableId"] == variable_id]
        return ok(variableId=variable_id, outputIds=ids, count=len(ids))

    # ---------------- undo / redo ----------------
    def undo(self):
        if not self.undo_stack:
            return self._err("invalid_command", "nothing to undo",
                             "empty_undo_stack")
        entry = self.undo_stack.pop()
        current = self._model_state()
        self.redo_stack.append({"label": entry["label"], "state": current})
        self._restore_model(entry["state"])
        self._bump_version()
        return ok(operation="undo", undone=entry["label"],
                  version=self.document_version,
                  rawValuesDigest=self.raw_values_digest(),
                  variableCount=len(self.variable_order),
                  filterActive=self.filter_state is not None)

    def redo(self):
        if not self.redo_stack:
            return self._err("invalid_command", "nothing to redo",
                             "empty_redo_stack")
        entry = self.redo_stack.pop()
        current = self._model_state()
        self.undo_stack.append({"label": entry["label"], "state": current})
        self._restore_model(entry["state"])
        self._bump_version()
        return ok(operation="redo", redone=entry["label"],
                  version=self.document_version,
                  rawValuesDigest=self.raw_values_digest(),
                  variableCount=len(self.variable_order),
                  filterActive=self.filter_state is not None)

    # ---------------- snapshot ----------------
    def to_snapshot(self):
        return {
            "schema": SESSION_SCHEMA,
            "contractVersion": CONTRACT_VERSION,
            "sessionId": self.session_id,
            "dictionaryId": self.dictionary_id,
            "datasetId": self.dataset_id,
            "variables": copy.deepcopy(self.variables),
            "variableOrder": list(self.variable_order),
            "rows": copy.deepcopy(self.rows),
            "filter": copy.deepcopy(self.filter_state),
            "labelDisplay": self.label_display,
            "viewMode": self.view_mode,
            "outputs": copy.deepcopy(self.outputs),
            "outputOrder": list(self.output_order),
            "recodeHistory": copy.deepcopy(self.recode_log),
            "counters": {
                "variable": self.variable_counter,
                "filter": self.filter_counter,
                "output": self.output_counter,
            },
            "versionCounter": self.version_counter,
            "documentVersion": self.document_version,
            "undoStack": copy.deepcopy(self.undo_stack),
            "redoStack": copy.deepcopy(self.redo_stack),
        }

    def snapshot_json(self):
        return json.dumps(self.to_snapshot(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    @classmethod
    def from_snapshot(cls, snapshot, stats_engine=None, session_id=None):
        if not isinstance(snapshot, dict) or snapshot.get("schema") != SESSION_SCHEMA:
            raise ValueError("unsupported statistics snapshot schema")
        version = snapshot.get("contractVersion")
        if not isinstance(version, str) or version.split(".", 1)[0] != "1":
            raise ValueError("unsupported statistics snapshot contractVersion")
        required = ("sessionId", "dictionaryId", "datasetId", "variables",
                    "variableOrder", "rows", "filter", "labelDisplay", "viewMode",
                    "outputs", "outputOrder", "recodeHistory", "counters",
                    "versionCounter", "documentVersion",
                    "undoStack", "redoStack")
        missing = [k for k in required if k not in snapshot]
        if missing:
            raise ValueError("statistics snapshot missing fields: %s" % missing)
        data = copy.deepcopy(snapshot)
        obj = cls(session_id=session_id if session_id is not None
                  else data["sessionId"], stats_engine=stats_engine,
                  dictionary_id=data["dictionaryId"],
                  dataset_id=data["datasetId"])
        obj.variables = data["variables"]
        obj.variable_order = list(data["variableOrder"])
        obj.rows = data["rows"]
        obj.filter_state = data["filter"]
        obj.label_display = bool(data["labelDisplay"])
        obj.view_mode = data["viewMode"]
        obj.outputs = data["outputs"]
        obj.output_order = list(data["outputOrder"])
        obj.recode_log = data["recodeHistory"]
        counters = data["counters"]
        obj.variable_counter = counters["variable"]
        obj.filter_counter = counters["filter"]
        obj.output_counter = counters["output"]
        obj.version_counter = data["versionCounter"]
        obj.document_version = data["documentVersion"]
        obj.undo_stack = data["undoStack"]
        obj.redo_stack = data["redoStack"]
        return obj
