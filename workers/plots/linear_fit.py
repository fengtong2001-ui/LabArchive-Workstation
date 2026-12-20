"""Deterministic linear least-squares fitting worker (stdlib only, no storage).

Computes unweighted or positive-weighted straight-line fits with inclusive x-range
restriction, explicit per-point exclusions/reasons and a full residual table.
No third-party numeric stack; all results are unrounded IEEE-754 float64.
"""
from __future__ import annotations

import copy
import math

from .envelope import (CONTRACT_VERSION, canonical_json, error_response, ok,
                       sha256_hex)

METHOD = "linear_least_squares"
INPUT_SCHEMA = "plots.fit-input.v1"
ENGINE = {"name": "labarchive.workers.plots.linear_fit", "version": "1.0.0"}
PRECISION = {
    "numericFormat": "IEEE-754 float64 (Python float)",
    "rounding": "unrounded; display formatting belongs to consumers",
    "toleranceRule": "abs(actual-reference) <= 1e-10 + 1e-8*abs(reference)",
    "residualDefinition": "residual = y - (slope*x + intercept)",
}
ALLOWED_RANGE_KEYS = ("min", "max")
ALLOWED_INPUT_KEYS = (
    "schema", "curveId", "fieldX", "fieldY", "x", "y", "weights", "xRange",
)


class FitError(ValueError):
    def __init__(self, code, message, reason=None, details=None, recoverable=False,
                 actions=("none",)):
        super().__init__(message)
        self.code = code
        self.message = message
        self.reason = reason or code
        self.details = dict(details or {})
        self.recoverable = bool(recoverable)
        self.actions = tuple(actions)


def _finite_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def normalize_x_range(x_range):
    if x_range is None:
        return None
    if not isinstance(x_range, dict):
        raise FitError("invalid_request", "xRange must be an object with min/max",
                       reason="invalid_range")
    unknown = [k for k in x_range if k not in ALLOWED_RANGE_KEYS]
    if unknown:
        raise FitError("invalid_request", "xRange has unsupported keys: %s" % (unknown,),
                       reason="invalid_range", details={"unsupportedKeys": unknown})
    mn = x_range.get("min")
    mx = x_range.get("max")
    if mn is not None and not _finite_number(mn):
        raise FitError("validation_failed", "xRange.min must be a finite number or null",
                       reason="invalid_range", details={"min": repr(mn)})
    if mx is not None and not _finite_number(mx):
        raise FitError("validation_failed", "xRange.max must be a finite number or null",
                       reason="invalid_range", details={"max": repr(mx)})
    if mn is not None and mx is not None and float(mn) > float(mx):
        raise FitError("validation_failed", "xRange.min must be <= xRange.max",
                       reason="invalid_range",
                       details={"min": float(mn), "max": float(mx)},
                       recoverable=True, actions=("reselect",))
    return {"min": float(mn) if mn is not None else None,
            "max": float(mx) if mx is not None else None}


def linear_least_squares(xs, ys, weights=None, x_range=None, field_x_id=None,
                         field_y_id=None, curve_id=None):
    """Compute weighted/ordinary line fit; raises FitError with stable reasons."""
    if not isinstance(xs, list) or not isinstance(ys, list):
        raise FitError("invalid_request", "x and y must be lists",
                       reason="invalid_points")
    n = len(xs)
    if len(ys) != n:
        raise FitError("validation_failed", "x and y lengths differ",
                       reason="length_mismatch",
                       details={"xLength": n, "yLength": len(ys)})
    if weights is not None:
        if not isinstance(weights, list):
            raise FitError("invalid_request", "weights must be a list or null",
                           reason="invalid_weights")
        if len(weights) != n:
            raise FitError("validation_failed", "weights length must match x/y",
                           reason="length_mismatch",
                           details={"points": n, "weightsLength": len(weights)})
    normalized_range = normalize_x_range(x_range)
    mn = normalized_range.get("min") if normalized_range else None
    mx = normalized_range.get("max") if normalized_range else None

    exclusions = []
    used = []
    for i in range(n):
        x = xs[i]
        y = ys[i]
        raw_w = 1.0 if weights is None else weights[i]
        if x is None or y is None or (weights is not None and raw_w is None):
            exclusions.append({"index": i, "x": copy.deepcopy(x), "y": copy.deepcopy(y),
                               "reason": "missing_value"})
            continue
        if not _finite_number(x) or not _finite_number(y):
            exclusions.append({"index": i, "x": copy.deepcopy(x), "y": copy.deepcopy(y),
                               "reason": "non_finite"})
            continue
        if weights is not None and (not _finite_number(raw_w) or float(raw_w) <= 0.0):
            exclusions.append({"index": i, "x": float(x), "y": float(y),
                               "weight": copy.deepcopy(raw_w),
                               "reason": "invalid_weight"})
            continue
        xf = float(x)
        yf = float(y)
        wf = float(raw_w)
        if (mn is not None and xf < mn) or (mx is not None and xf > mx):
            exclusions.append({"index": i, "x": xf, "y": yf, "weight": wf,
                               "reason": "out_of_range"})
            continue
        used.append((i, xf, yf, wf))

    if len(used) < 2:
        raise FitError(
            "validation_failed", "linear fit requires at least 2 usable points",
            reason="insufficient_points",
            details={"usable": len(used), "required": 2,
                     "exclusions": copy.deepcopy(exclusions)},
            recoverable=True, actions=("reselect",))

    total_w = sum(item[3] for item in used)
    x_mean = sum(w * x for _i, x, _y, w in used) / total_w
    y_mean = sum(w * y for _i, _x, y, w in used) / total_w
    sxx = sum(w * (x - x_mean) ** 2 for _i, x, _y, w in used)
    sxy = sum(w * (x - x_mean) * (y - y_mean) for _i, x, y, w in used)
    if not math.isfinite(sxx) or not math.isfinite(sxy) or abs(sxx) < 1e-30:
        raise FitError(
            "validation_failed", "x has zero variance; linear slope is undefined",
            reason="zero_x_variance",
            details={"xMean": x_mean, "sxx": sxx, "usable": len(used)},
            recoverable=True, actions=("reselect",))
    slope = sxy / sxx
    intercept = y_mean - slope * x_mean
    if not (math.isfinite(slope) and math.isfinite(intercept)):
        raise FitError("validation_failed", "linear fit produced non-finite parameters",
                       reason="non_finite_result",
                       details={"slope": str(slope), "intercept": str(intercept)},
                       recoverable=True, actions=("reselect",))

    residuals = []
    sse = 0.0
    sst = 0.0
    for i, x, y, w in used:
        fitted = slope * x + intercept
        residual = y - fitted
        weighted_sq = w * residual * residual
        sse += weighted_sq
        sst += w * (y - y_mean) ** 2
        residuals.append({
            "index": i, "x": x, "y": y, "fitted": fitted, "residual": residual,
            "weight": w, "weightedSquaredResidual": weighted_sq,
        })
    if sst > 0.0:
        r_squared = 1.0 - sse / sst
    else:
        r_squared = 1.0 if sse <= 1e-24 else 0.0
    if not math.isfinite(r_squared):
        raise FitError("validation_failed", "linear fit produced non-finite R^2",
                       reason="non_finite_result", recoverable=True,
                       actions=("reselect",))

    values = {
        "slope": slope, "intercept": intercept, "rSquared": r_squared,
        "sse": sse, "n": len(used), "df": len(used) - 2,
        "xMean": x_mean, "yMean": y_mean,
    }
    parameters = {
        "method": METHOD,
        "weighted": weights is not None,
        "xRange": copy.deepcopy(normalized_range),
        "inclusive": True,
        "minPoints": 2,
        "fitModel": "y = slope*x + intercept",
    }
    fit_record = {
        "curveId": curve_id,
        "fieldX": field_x_id,
        "fieldY": field_y_id,
        "inputRange": {"startIndex": 0, "endIndex": n - 1, "xRange": copy.deepcopy(normalized_range)},
        "parameters": copy.deepcopy(parameters),
        "pointsUsed": [item[0] for item in used],
        "pointCount": len(used),
        "excludedCount": len(exclusions),
        "exclusions": copy.deepcopy(exclusions),
    }
    return {
        "values": values, "parameters": parameters, "fitRecord": fit_record,
        "residuals": residuals, "exclusions": copy.deepcopy(exclusions),
        "inputs": {"x": copy.deepcopy(xs), "y": copy.deepcopy(ys),
                   "weights": copy.deepcopy(weights)},
        "methodLabel": ("weighted linear least squares" if weights is not None
                        else "ordinary linear least squares"),
    }


class LinearFitEngine:
    """PACT port implementation for deterministic linear least squares."""

    def __init__(self):
        self.call_count = 0
        self.run_counter = 0
        self.trace_seq = 0
        self.history = []

    def _trace(self):
        self.trace_seq += 1
        return "plots-fit-%04d" % self.trace_seq

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",), request_id=None):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace(), request_id=request_id)

    def fit(self, request):
        request_id = request.get("requestId") if isinstance(request, dict) else None
        if not isinstance(request, dict):
            return self._err("invalid_request", "fit request must be an object",
                             reason="invalid_request")
        version = request.get("contractVersion")
        if not isinstance(version, str) or not version:
            return self._err("invalid_request", "missing contractVersion",
                             reason="invalid_request", request_id=request_id)
        try:
            major = int(version.split(".", 1)[0])
        except ValueError:
            return self._err("invalid_request", "bad contractVersion %r" % (version,),
                             reason="invalid_request", request_id=request_id)
        if major != 1:
            return self._err("unsupported_version",
                             "contract major %d is not supported" % major,
                             reason="unsupported_version",
                             details={"supportedMajor": 1, "got": version},
                             request_id=request_id)
        method = request.get("method", METHOD)
        if method != METHOD:
            return self._err("unsupported_operation",
                             "unsupported fit method %r" % (method,),
                             reason="unsupported_method", details={"method": method},
                             actions=("reselect",), request_id=request_id)
        inp = request.get("input")
        if not isinstance(inp, dict) or inp.get("schema") != INPUT_SCHEMA:
            return self._err("invalid_request",
                             "fit input must be a plots.fit-input.v1 snapshot",
                             reason="invalid_input_snapshot", request_id=request_id)
        unknown = [k for k in inp if k not in ALLOWED_INPUT_KEYS]
        if unknown:
            return self._err("invalid_request",
                             "fit input has unsupported keys: %s" % (unknown,),
                             reason="invalid_input_snapshot",
                             details={"unsupportedKeys": unknown}, request_id=request_id)
        self.call_count += 1
        try:
            core = linear_least_squares(
                inp.get("x"), inp.get("y"), weights=inp.get("weights"),
                x_range=inp.get("xRange"), field_x_id=inp.get("fieldX"),
                field_y_id=inp.get("fieldY"), curve_id=inp.get("curveId"))
        except FitError as exc:
            return error_response(exc.code, exc.message, reason=exc.reason,
                                  details=exc.details, recoverable=exc.recoverable,
                                  actions=exc.actions, trace_id=self._trace(),
                                  request_id=request_id)
        except Exception as exc:
            return self._err("internal_error", "linear fit failed: %s" % exc,
                             reason="internal_error", recoverable=True,
                             actions=("retry",), request_id=request_id)
        self.run_counter += 1
        run_id = request.get("runId") or "run-plots-fit-%04d" % self.run_counter
        session_id = request.get("sessionId") or "plot-session"
        input_digest = "sha256:" + sha256_hex(canonical_json(inp))
        values = copy.deepcopy(core["values"])
        outputs = [{"outputId": key, "kind": "number", "value": values[key],
                    "unit": None}
                   for key in ("slope", "intercept", "rSquared", "sse", "n", "df")]
        response = ok(
            sessionId=session_id, runId=run_id, status="succeeded",
            method=METHOD, methodLabel=core["methodLabel"], engine=dict(ENGINE),
            parameters=copy.deepcopy(core["parameters"]), precision=dict(PRECISION),
            inputDigest=input_digest, inputSchema=INPUT_SCHEMA,
            inputVersions={"input": input_digest},
            currentVersions={"input": input_digest},
            paramsDigest="sha256:" + sha256_hex(canonical_json(core["parameters"])),
            outputs=outputs, diagnostics=[], applied=True, historyOnly=False,
            values=values, fitRecord=copy.deepcopy(core["fitRecord"]),
            residuals=copy.deepcopy(core["residuals"]),
            exclusions=copy.deepcopy(core["exclusions"]),
            inputs=copy.deepcopy(core["inputs"]),
        )
        if request_id:
            response["requestId"] = request_id
        self.history.append({"runId": run_id, "inputDigest": input_digest,
                             "values": copy.deepcopy(values)})
        return response

    # alias matching port terminology
    def analyze(self, request):
        return self.fit(request)


__all__ = ["LinearFitEngine", "FitError", "METHOD", "INPUT_SCHEMA", "ENGINE",
           "PRECISION", "linear_least_squares", "normalize_x_range"]
