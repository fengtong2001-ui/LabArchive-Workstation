"""Independent two-sample t-test math for workers/stats (Python stdlib only).

Algorithms:
- Student t two-sided p-value from the regularized incomplete beta function computed
  with a Lentz continued fraction (relative accuracy ~1e-15 in tested ranges).
- Critical t value solved by bisection on the same two-sided p-value function.
- Equal-variance and Welch (unequal-variance, Satterthwaite df) variants.
All results are unrounded IEEE-754 floats; no NaN/inf is ever returned as success.
"""
from __future__ import annotations

import math

METHOD = "ttest_independent_two_sample"
ENGINE = {"name": "labarchive.workers.stats.ttest", "version": "1.0.0"}
ALTERNATIVES = ("two-sided",)
PRECISION = {
    "numericFormat": "IEEE-754 float64 (Python float)",
    "rounding": "unrounded; display formatting belongs to consumers",
    "toleranceRule": "abs(actual-reference) <= 1e-10 + 1e-8*abs(reference)",
    "pValue": "two-sided Student t via regularized incomplete beta (Lentz continued fraction)",
    "tCritical": "bisection on two-sided p-value to <=1e-13",
}


class StatsError(ValueError):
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


def _betacf(a, b, x):
    maxit = 500
    eps = 3e-16
    fpmin = 1e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, maxit + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < fpmin:
            d = fpmin
        c = 1.0 + aa / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def betainc(a, b, x):
    if not (a > 0 and b > 0):
        raise StatsError("validation_failed", "beta arguments must be positive",
                         reason="invalid_beta_arguments")
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_beta = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
               + a * math.log(x) + b * math.log(1.0 - x))
    front = math.exp(ln_beta)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def p_two_sided(t, df):
    if df <= 0 or not math.isfinite(df):
        raise StatsError("validation_failed", "invalid degrees of freedom", reason="invalid_df")
    if not math.isfinite(t):
        raise StatsError("validation_failed", "invalid t statistic", reason="non_finite_t")
    if t == 0.0:
        return 1.0
    x = df / (df + t * t)
    p = betainc(df / 2.0, 0.5, x)
    if p < 0.0:
        return 0.0
    if p > 1.0:
        return 1.0
    return p


def t_critical(df, alpha=0.05):
    if df <= 0 or not math.isfinite(df):
        raise StatsError("validation_failed", "invalid degrees of freedom", reason="invalid_df")
    if not (0.0 < alpha < 1.0):
        raise StatsError("validation_failed", "alpha must be in (0,1)", reason="invalid_alpha")
    lo = 0.0
    hi = 1.0
    while p_two_sided(hi, df) > alpha:
        hi *= 2.0
        if hi > 1e12:
            raise StatsError("validation_failed", "failed to bracket t critical value",
                             reason="t_critical_unbounded")
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if p_two_sided(mid, df) > alpha:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def _mean_and_variance(values):
    n = len(values)
    mean = sum(values) / n
    var = sum((x - mean) ** 2 for x in values) / (n - 1)
    return mean, var


def _validate_group_totals(group, values, exclusions, empties):
    if len(values) < 2:
        raise StatsError(
            "validation_failed",
            f"group {group['id']!r} has {len(values)} usable value(s); at least 2 required",
            reason="insufficient_samples",
            details={"group": group["id"], "usable": len(values), "required": 2},
            recoverable=True, actions=("reselect",))
    return values


def extract_snapshot(snapshot):
    """Validate an independent prism.analysis-input.v1 snapshot and extract two groups."""
    if not isinstance(snapshot, dict) or snapshot.get("schema") != "prism.analysis-input.v1":
        raise StatsError("invalid_request",
                         "input snapshot must have schema prism.analysis-input.v1",
                         reason="invalid_input_snapshot")
    groups = snapshot.get("groups")
    if not isinstance(groups, list) or len(groups) != 2:
        raise StatsError("validation_failed",
                         "two-sample t-test requires exactly two groups",
                         reason="invalid_group_count",
                         details={"groups": len(groups) if isinstance(groups, list) else None},
                         recoverable=True, actions=("reselect",))
    exclusions = []
    empties = []
    parsed = []
    for gi, group in enumerate(groups):
        if not isinstance(group, dict):
            raise StatsError("invalid_request", "group must be an object", reason="invalid_group")
        gid = str(group.get("id") or f"group{gi + 1}")
        gname = str(group.get("name") or gid)
        cells = group.get("cells")
        if not isinstance(cells, list):
            raise StatsError("invalid_request", "group cells must be a list",
                             reason="invalid_group_cells", details={"group": gid})
        values = []
        rows = []
        seen_rows = set()
        for cell in cells:
            if not isinstance(cell, dict):
                raise StatsError("invalid_request", "cell must be an object",
                                 reason="invalid_cell", details={"group": gid})
            row = cell.get("row")
            state = cell.get("state", "empty")
            if not isinstance(row, int) or isinstance(row, bool) or row < 1:
                raise StatsError("invalid_request", "cell row must be a positive integer",
                                 reason="invalid_row", details={"group": gid, "row": row})
            if row in seen_rows:
                raise StatsError("invalid_request", "duplicate row in group",
                                 reason="duplicate_row", details={"group": gid, "row": row})
            seen_rows.add(row)
            if state == "excluded":
                exclusions.append({"column": gid, "row": row, "value": cell.get("value")})
                continue
            if state == "empty" or cell.get("value") is None:
                empties.append({"column": gid, "row": row})
                continue
            if state != "value":
                raise StatsError("validation_failed", f"unknown cell state {state!r}",
                                 reason="invalid_cell_state",
                                 details={"column": gid, "row": row, "state": state})
            value = cell.get("value")
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise StatsError("validation_failed",
                                 "non-numeric value in numeric column",
                                 reason="non_numeric_value",
                                 details={"column": gid, "row": row, "value": value,
                                          "valueType": type(value).__name__},
                                 recoverable=True, actions=("reselect",))
            if not math.isfinite(float(value)):
                raise StatsError("validation_failed",
                                 "non-finite value in numeric column",
                                 reason="non_finite_value",
                                 details={"column": gid, "row": row, "value": str(value)},
                                 recoverable=True, actions=("reselect",))
            values.append(float(value))
            rows.append(row)
        parsed.append({"id": gid, "name": gname, "values": values, "rows": rows})
    for item in parsed:
        _validate_group_totals(item, item["values"], exclusions, empties)
    exclusions.sort(key=lambda x: (x["column"], x["row"]))
    empties.sort(key=lambda x: (x["column"], x["row"]))
    return parsed, exclusions, empties


def validate_parameters(params):
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise StatsError("invalid_request", "parameters must be an object",
                         reason="invalid_parameters")
    equal_variance = params.get("equal_variance", True)
    if not isinstance(equal_variance, bool):
        raise StatsError("invalid_request", "equal_variance must be boolean",
                         reason="invalid_equal_variance")
    alternative = params.get("alternative", "two-sided")
    if alternative == "two_sided":
        alternative = "two-sided"
    if alternative not in ALTERNATIVES:
        raise StatsError("unsupported_operation",
                         f"alternative {alternative!r} is not supported (two-sided only)",
                         reason="unsupported_alternative",
                         details={"alternative": alternative, "supported": list(ALTERNATIVES)},
                         recoverable=False, actions=("reselect",))
    alpha = params.get("alpha", 0.05)
    if not _finite_number(alpha) or not (0.0 < float(alpha) < 1.0):
        raise StatsError("validation_failed", "alpha must be a finite number in (0,1)",
                         reason="invalid_alpha", details={"alpha": alpha})
    alpha = float(alpha)
    return {"equal_variance": equal_variance, "alternative": alternative, "alpha": alpha,
            "confidenceLevel": round(1.0 - alpha, 12)}


def compute(request):
    if not isinstance(request, dict):
        raise StatsError("invalid_request", "analysis request must be an object")
    method = request.get("method", METHOD)
    if method != METHOD:
        raise StatsError("unsupported_operation", f"unsupported method {method!r}",
                         reason="unsupported_method", details={"method": method},
                         actions=("reselect",))
    params = validate_parameters(request.get("params"))
    snapshot = request.get("input_snapshot")
    parsed, exclusions, empties = extract_snapshot(snapshot)
    (g1, g2) = parsed
    x1, x2 = g1["values"], g2["values"]
    n1, n2 = len(x1), len(x2)
    m1, v1 = _mean_and_variance(x1)
    m2, v2 = _mean_and_variance(x2)
    diff = m1 - m2
    alpha = params["alpha"]
    if params["equal_variance"]:
        df = n1 + n2 - 2
        pooled = ((n1 - 1) * v1 + (n2 - 1) * v2) / df
        if not math.isfinite(pooled) or pooled <= 0.0:
            raise StatsError("validation_failed",
                             "within-group variance is zero; t statistic is undefined",
                             reason="zero_variance",
                             details={"variance1": v1, "variance2": v2},
                             recoverable=True, actions=("reselect",))
        se = math.sqrt(pooled * (1.0 / n1 + 1.0 / n2))
        t = diff / se
        method_label = "independent two-sample t-test (two-sided, equal variance)"
        extra = {"pooledVariance": pooled, "standardError": se}
    else:
        a = v1 / n1
        b = v2 / n2
        se2 = a + b
        denom = (a * a) / (n1 - 1) + (b * b) / (n2 - 1)
        if not math.isfinite(se2) or se2 <= 0.0 or denom <= 0.0:
            raise StatsError("validation_failed",
                             "within-group variance is zero; Welch t statistic is undefined",
                             reason="zero_variance",
                             details={"variance1": v1, "variance2": v2},
                             recoverable=True, actions=("reselect",))
        se = math.sqrt(se2)
        df = (se2 * se2) / denom
        t = diff / se
        method_label = "independent two-sample t-test (two-sided, Welch correction)"
        extra = {"standardError": se}
    p_value = p_two_sided(t, df)
    t_crit = t_critical(df, alpha)
    half = t_crit * se
    ci_low, ci_high = diff - half, diff + half
    values = {
        "mean1": m1, "mean2": m2, "variance1": v1, "variance2": v2,
        "difference": diff, "t": t, "df": df, "pValue": p_value,
        "ciLow": ci_low, "ciHigh": ci_high, "tCritical": t_crit,
    }
    for k, v in values.items():
        if not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(float(v)):
            raise StatsError("validation_failed", f"non-finite computed value {k}",
                             reason="non_finite_result", details={"field": k})
    return {
        "method": METHOD,
        "methodLabel": method_label,
        "parameters": params,
        "engine": dict(ENGINE),
        "precision": dict(PRECISION),
        "inputDigest": "sha256:" + _digest_snapshot(snapshot),
        "inputSnapshot": snapshot,
        "groups": [
            {"id": g["id"], "name": g["name"], "n": len(g["values"]),
             "rows": list(g["rows"]), "mean": m, "variance": v}
            for g, m, v in ((g1, m1, v1), (g2, m2, v2))
        ],
        "sampleSizes": {g1["id"]: n1, g2["id"]: n2},
        "values": values,
        "extra": extra,
        "exclusions": exclusions,
        "emptyCells": empties,
    }


def _digest_snapshot(snapshot):
    from .envelope import canonical_json, sha256_hex
    return sha256_hex(canonical_json(snapshot))
