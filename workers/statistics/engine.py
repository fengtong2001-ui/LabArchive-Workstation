"""Deterministic statistics computation engine for MOD-I (stdlib only).

Computes frequency tables and descriptive statistics from immutable request
inputs.  Imports only stdlib + sibling envelope; no filesystem/network/GUI and
no imports of editors, adapters, hosts, shell or other workers.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from .envelope import (CONTRACT_VERSION, canonical_json, error_response, ok,
                       sha256_hex)

WORKER_NAME = "workers.statistics"
WORKER_VERSION = "1.0.0"
FREQUENCY_SCHEMA = "statistics.frequency.v1"
DESCRIPTIVE_SCHEMA = "statistics.descriptive.v1"
METHODS = ("frequency", "descriptive")
DATA_TYPES = ("numeric", "string")
MAX_TOL = 1e-12


class StatsError(Exception):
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


def _fail(code, message, reason, details=None, recoverable=False,
          actions=("none",)):
    raise StatsError(code, message, reason, details, recoverable, actions)


def is_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def value_matches_type(value, data_type):
    if data_type == "numeric":
        return is_number(value)
    return isinstance(value, str)


def _num_eq(a, b):
    return abs(float(a) - float(b)) <= MAX_TOL + 1e-12 * abs(float(b))


def values_equal(a, b, data_type):
    if data_type == "numeric":
        return is_number(a) and is_number(b) and _num_eq(a, b)
    return isinstance(a, str) and isinstance(b, str) and a == b


def normalize_missing_rules(rules, data_type="numeric"):
    if data_type not in DATA_TYPES:
        _fail("validation_failed", f"unsupported dataType {data_type!r}",
              "invalid_data_type", {"dataType": data_type})
    if rules is None:
        return []
    if not isinstance(rules, list):
        _fail("validation_failed", "userMissing must be a list",
              "invalid_missing_rule", {"kind": type(rules).__name__})
    out = []
    for idx, rule in enumerate(rules):
        if not isinstance(rule, dict):
            _fail("validation_failed", f"missing rule #{idx} must be an object",
                  "invalid_missing_rule", {"index": idx})
        kind = rule.get("kind")
        if kind == "discrete":
            values = rule.get("values")
            if not isinstance(values, list) or not values:
                _fail("validation_failed",
                      "discrete missing rule needs a non-empty values list",
                      "invalid_missing_rule", {"index": idx})
            clean = []
            for value in values:
                if not value_matches_type(value, data_type):
                    _fail("type_mismatch",
                          f"missing value {value!r} does not match {data_type}",
                          "missing_value_type_mismatch",
                          {"index": idx, "value": repr(value)})
                if any(values_equal(value, seen, data_type) for seen in clean):
                    _fail("validation_failed",
                          f"duplicate missing value {value!r}",
                          "duplicate_missing_value",
                          {"index": idx, "value": repr(value)})
                clean.append(value)
            out.append({"kind": "discrete", "values": clean})
        elif kind == "range":
            if data_type != "numeric":
                _fail("validation_failed",
                      "range missing rule requires numeric dataType",
                      "invalid_missing_rule", {"index": idx})
            lo = rule.get("min")
            hi = rule.get("max")
            if lo is None and hi is None:
                _fail("validation_failed",
                      "range missing rule needs min and/or max",
                      "invalid_missing_rule", {"index": idx})
            if lo is not None and not is_number(lo):
                _fail("validation_failed", "range min must be finite numeric",
                      "invalid_missing_rule", {"index": idx, "min": repr(lo)})
            if hi is not None and not is_number(hi):
                _fail("validation_failed", "range max must be finite numeric",
                      "invalid_missing_rule", {"index": idx, "max": repr(hi)})
            if lo is not None and hi is not None and float(lo) > float(hi):
                _fail("validation_failed", "range min must be <= max",
                      "invalid_missing_range", {"min": lo, "max": hi})
            inclusive = rule.get("inclusive", True)
            if not isinstance(inclusive, bool):
                _fail("validation_failed",
                      "range inclusive must be boolean",
                      "invalid_missing_rule", {"index": idx})
            out.append({"kind": "range", "min": lo, "max": hi,
                        "inclusive": inclusive})
        else:
            _fail("validation_failed", f"unsupported missing rule kind {kind!r}",
                  "invalid_missing_rule", {"index": idx, "kind": repr(kind)})
    return out


def normalize_value_labels(value_labels, data_type="numeric"):
    if value_labels is None:
        return []
    if not isinstance(value_labels, list):
        _fail("validation_failed", "valueLabels must be a list",
              "invalid_value_labels", {"kind": type(value_labels).__name__})
    out = []
    for idx, entry in enumerate(value_labels):
        if not isinstance(entry, dict) or "value" not in entry or "label" not in entry:
            _fail("validation_failed",
                  f"value label #{idx} must be {{value, label}}",
                  "invalid_value_label", {"index": idx})
        value = entry["value"]
        label = entry["label"]
        if not value_matches_type(value, data_type):
            _fail("type_mismatch",
                  f"value label value {value!r} does not match {data_type}",
                  "value_label_type_mismatch", {"index": idx})
        if not isinstance(label, str) or not label.strip():
            _fail("validation_failed", "value label must be a non-empty string",
                  "invalid_value_label", {"index": idx})
        if any(values_equal(value, seen["value"], data_type) for seen in out):
            _fail("validation_failed", f"duplicate value label for {value!r}",
                  "duplicate_value_label", {"index": idx, "value": repr(value)})
        out.append({"value": copy.deepcopy(value), "label": label})
    return out


def is_user_missing(value, rules):
    if value is None:
        return False
    for rule in rules:
        if rule["kind"] == "discrete":
            for item in rule["values"]:
                if (is_number(value) and is_number(item)
                        and _num_eq(value, item)) or (
                            isinstance(value, str) and isinstance(item, str)
                            and value == item):
                    return True
        elif rule["kind"] == "range":
            if is_number(value):
                lo = rule.get("min")
                hi = rule.get("max")
                inclusive = rule.get("inclusive", True)
                num = float(value)
                if inclusive:
                    if lo is not None and num < float(lo) - MAX_TOL:
                        continue
                    if hi is not None and num > float(hi) + MAX_TOL:
                        continue
                    return True
                if lo is not None and num <= float(lo) + MAX_TOL:
                    continue
                if hi is not None and num >= float(hi) - MAX_TOL:
                    continue
                return True
    return False


def classify_values(values, rules, data_type):
    if not isinstance(values, list):
        _fail("validation_failed", "values must be a list", "invalid_values")
    valid = []
    user_missing = []
    system_missing = 0
    for idx, value in enumerate(values):
        if value is None:
            system_missing += 1
            continue
        if not value_matches_type(value, data_type):
            _fail("type_mismatch",
                  f"value at row {idx} ({value!r}) does not match {data_type}",
                  "value_type_mismatch", {"rowIndex": idx})
        if is_user_missing(value, rules):
            user_missing.append(value)
        else:
            valid.append(value)
    return {
        "valid": valid,
        "userMissing": user_missing,
        "systemMissing": system_missing,
        "validN": len(valid),
        "userMissingN": len(user_missing),
        "systemMissingN": system_missing,
        "missingN": len(user_missing) + system_missing,
        "totalN": len(values),
    }


def _canonical_key(value, data_type):
    if data_type == "numeric":
        return ("n", float(value))
    return ("s", value)


def _raw_display(value):
    if value is None:
        return "."
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, float):
        return format(value, ".15g")
    return str(value)


def _label_map(value_labels, data_type):
    return {_canonical_key(item["value"], data_type): item["label"]
            for item in value_labels}


def _category_display(value, label_map, data_type, label_display):
    label = label_map.get(_canonical_key(value, data_type))
    if label_display and label is not None:
        return label
    return _raw_display(value)


def _validate_request(request, method):
    if not isinstance(request, dict):
        _fail("invalid_request", "request must be an object", "invalid_request")
    version = request.get("contractVersion")
    if not isinstance(version, str) or not version:
        _fail("invalid_request", "missing contractVersion", "invalid_contract_version")
    try:
        major = int(version.split(".", 1)[0])
    except ValueError:
        _fail("invalid_request", f"bad contractVersion {version!r}",
              "invalid_contract_version")
    if major != 1:
        _fail("unsupported_version", f"contract major {major} is not supported",
              "unsupported_version", {"supportedMajor": 1, "got": version})
    request_method = request.get("method", method)
    if request_method != method:
        _fail("unsupported_operation", f"unsupported method {request_method!r}",
              "unsupported_method", {"method": request_method})
    variable_id = request.get("variableId")
    if not isinstance(variable_id, str) or not variable_id:
        _fail("invalid_request", "missing variableId", "invalid_request")
    variable_name = request.get("variableName", variable_id)
    if not isinstance(variable_name, str) or not variable_name:
        _fail("invalid_request", "bad variableName", "invalid_request")
    data_type = request.get("dataType", "numeric")
    if data_type not in DATA_TYPES:
        _fail("validation_failed", f"unsupported dataType {data_type!r}",
              "invalid_data_type", {"dataType": data_type})
    rules = normalize_missing_rules(request.get("userMissing"), data_type)
    labels = normalize_value_labels(request.get("valueLabels"), data_type)
    label_display = request.get("labelDisplay", False)
    if not isinstance(label_display, bool):
        _fail("invalid_request", "labelDisplay must be boolean", "invalid_request")
    extra = request.get("parameters", {})
    if not isinstance(extra, dict):
        _fail("invalid_request", "parameters must be an object", "invalid_request")
    if not isinstance(request.get("values"), list):
        _fail("validation_failed", "values must be a list", "invalid_values")
    return {
        "contractVersion": CONTRACT_VERSION,
        "requestId": request.get("requestId"),
        "runId": request.get("runId"),
        "method": method,
        "variableId": variable_id,
        "variableName": variable_name,
        "dataType": data_type,
        "values": copy.deepcopy(request.get("values")),
        "userMissing": rules,
        "valueLabels": labels,
        "labelDisplay": label_display,
        "parameters": copy.deepcopy(extra),
    }


def _provenance(raw, digest_payload):
    digest = "sha256:" + sha256_hex(canonical_json(digest_payload))
    run_id = raw.get("runId") or ("stats-run-" + sha256_hex(canonical_json(raw))[:12])
    if not isinstance(run_id, str) or not run_id:
        _fail("invalid_request", "runId must be a non-empty string", "invalid_request")
    parameters = {
        "method": raw["method"],
        "missingRules": copy.deepcopy(raw["userMissing"]),
        "labelDisplay": raw["labelDisplay"],
        "valueLabels": copy.deepcopy(raw["valueLabels"]),
    }
    parameters.update(raw["parameters"])
    return {
        "runId": run_id,
        "inputDigest": digest,
        "parameters": parameters,
    }


def compute_frequency(request):
    raw = _validate_request(request, "frequency")
    data_type = raw["dataType"]
    rules = raw["userMissing"]
    labels = raw["valueLabels"]
    label_display = raw["labelDisplay"]
    classified = classify_values(raw["values"], rules, data_type)
    label_map = _label_map(labels, data_type)
    total_n = classified["totalN"]
    valid_n = classified["validN"]

    counts_valid = {}
    order_valid = {}
    for value in classified["valid"]:
        key = _canonical_key(value, data_type)
        if key not in counts_valid:
            counts_valid[key] = {"value": copy.deepcopy(value), "count": 0}
            order_valid[key] = len(order_valid)
        counts_valid[key]["count"] += 1
    valid_items = list(counts_valid.values())
    if data_type == "numeric":
        valid_items.sort(key=lambda item: float(item["value"]))
    else:
        valid_items.sort(key=lambda item: item["value"])
    valid_categories = []
    for item in valid_items:
        value = item["value"]
        label = label_map.get(_canonical_key(value, data_type))
        valid_categories.append({
            "value": copy.deepcopy(value),
            "label": label,
            "display": _category_display(value, label_map, data_type, label_display),
            "count": item["count"],
            "percentOfValid": (item["count"] / valid_n) if valid_n else 0.0,
            "percentOfTotal": (item["count"] / total_n) if total_n else 0.0,
        })

    counts_missing = {}
    for value in classified["userMissing"]:
        key = _canonical_key(value, data_type)
        if key not in counts_missing:
            counts_missing[key] = {"value": copy.deepcopy(value), "count": 0}
        counts_missing[key]["count"] += 1
    missing_items = list(counts_missing.values())
    if data_type == "numeric":
        missing_items.sort(key=lambda item: float(item["value"]))
    else:
        missing_items.sort(key=lambda item: item["value"])
    missing_categories = []
    for item in missing_items:
        value = item["value"]
        label = label_map.get(_canonical_key(value, data_type))
        missing_categories.append({
            "value": copy.deepcopy(value),
            "label": label,
            "display": _category_display(value, label_map, data_type, label_display),
            "count": item["count"],
            "missingKind": "user",
            "percentOfTotal": (item["count"] / total_n) if total_n else 0.0,
        })

    prov = _provenance(raw, {
        "method": "frequency", "variableId": raw["variableId"],
        "dataType": data_type, "values": raw["values"],
        "userMissing": rules, "labelDisplay": label_display,
        "valueLabels": labels, "parameterInputs": raw["parameters"],
    })
    out = ok(
        schema=FREQUENCY_SCHEMA, method="frequency",
        engine={"name": WORKER_NAME, "version": WORKER_VERSION},
        runId=prov["runId"], inputDigest=prov["inputDigest"],
        parameters=prov["parameters"],
        variable={"variableId": raw["variableId"],
                  "variableName": raw["variableName"], "dataType": data_type},
        labelDisplay=label_display,
        totalN=total_n, validN=valid_n, missingN=classified["missingN"],
        userMissingN=classified["userMissingN"],
        systemMissingN=classified["systemMissingN"],
        validCategories=valid_categories,
        missingCategories=missing_categories,
        systemMissingCount=classified["systemMissingN"],
        systemMissingPercentOfTotal=(
            classified["systemMissingN"] / total_n if total_n else 0.0),
        rawValuesDigest="sha256:" + sha256_hex(canonical_json(raw["values"])),
    )
    if raw["requestId"]:
        out["requestId"] = raw["requestId"]
    return out


def compute_descriptive(request):
    raw = _validate_request(request, "descriptive")
    data_type = raw["dataType"]
    if data_type != "numeric":
        _fail("type_mismatch",
              "descriptive statistics require numeric variable",
              "non_numeric_variable", {"dataType": data_type})
    rules = raw["userMissing"]
    labels = raw["valueLabels"]
    classified = classify_values(raw["values"], rules, data_type)
    nums = [float(v) for v in classified["valid"]]
    n = len(nums)
    if n:
        total = math.fsum(nums)
        mean = total / n
        ordered = sorted(nums)
        if n % 2 == 1:
            median = ordered[n // 2]
        else:
            median = (ordered[n // 2 - 1] + ordered[n // 2]) / 2.0
        minimum = ordered[0]
        maximum = ordered[-1]
    else:
        total = 0.0
        mean = None
        median = None
        minimum = None
        maximum = None
    if n >= 2:
        ss = math.fsum((x - mean) ** 2 for x in nums)
        variance = ss / (n - 1)
        std_dev = math.sqrt(variance)
    else:
        variance = None
        std_dev = None
    prov = _provenance(raw, {
        "method": "descriptive", "variableId": raw["variableId"],
        "dataType": data_type, "values": raw["values"],
        "userMissing": rules, "valueLabels": labels,
        "parameterInputs": raw["parameters"],
    })
    out = ok(
        schema=DESCRIPTIVE_SCHEMA, method="descriptive",
        engine={"name": WORKER_NAME, "version": WORKER_VERSION},
        runId=prov["runId"], inputDigest=prov["inputDigest"],
        parameters=prov["parameters"],
        variable={"variableId": raw["variableId"],
                  "variableName": raw["variableName"], "dataType": data_type},
        labelDisplay=raw["labelDisplay"],
        totalN=classified["totalN"], validN=classified["validN"],
        missingN=classified["missingN"],
        userMissingN=classified["userMissingN"],
        systemMissingN=classified["systemMissingN"],
        mean=mean, sum=total, min=minimum, max=maximum, median=median,
        variance=variance, varianceKind="sample_n_minus_1",
        stdDev=std_dev,
        rawValuesDigest="sha256:" + sha256_hex(canonical_json(raw["values"])),
    )
    if raw["requestId"]:
        out["requestId"] = raw["requestId"]
    return out


class StatisticsEngine:
    """Stateless deterministic stats worker; callable directly or injected."""

    def _trace(self, request):
        try:
            payload = canonical_json(request)
        except (TypeError, ValueError):
            payload = repr(request)
        return "statistics-" + sha256_hex(payload)[:12]

    def frequency(self, request):
        try:
            return compute_frequency(request)
        except StatsError as exc:
            return error_response(exc.code, exc.message, reason=exc.reason,
                                  details=exc.details, recoverable=exc.recoverable,
                                  actions=exc.actions,
                                  trace_id=self._trace(request))
        except Exception as exc:  # defensive boundary
            return error_response("internal_error",
                                  f"statistics computation failed: {exc}",
                                  reason="internal_error", recoverable=True,
                                  actions=("retry",),
                                  trace_id=self._trace(request))

    def descriptive(self, request):
        try:
            return compute_descriptive(request)
        except StatsError as exc:
            return error_response(exc.code, exc.message, reason=exc.reason,
                                  details=exc.details, recoverable=exc.recoverable,
                                  actions=exc.actions,
                                  trace_id=self._trace(request))
        except Exception as exc:
            return error_response("internal_error",
                                  f"statistics computation failed: {exc}",
                                  reason="internal_error", recoverable=True,
                                  actions=("retry",),
                                  trace_id=self._trace(request))

    def run(self, request):
        if not isinstance(request, dict):
            return error_response("invalid_request", "request must be an object",
                                  reason="invalid_request",
                                  trace_id=self._trace(request))
        method = request.get("method")
        if method == "frequency":
            return self.frequency(request)
        if method == "descriptive":
            return self.descriptive(request)
        return error_response("unsupported_operation",
                              f"unsupported method {method!r}",
                              reason="unsupported_method",
                              details={"method": repr(method),
                                       "supported": list(METHODS)},
                              actions=("reselect",),
                              trace_id=self._trace(request))
