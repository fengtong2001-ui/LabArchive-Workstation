"""C05 Prism fixed-sample ANOVA and multiple comparisons (stdlib only, headless).

Internal headless extension for EXT-C05:
- one-way ANOVA for explicit fixed samples or usable numeric replicates read from a
  grouped table (group -> replicate subcolumns), with eta squared effect size;
- balanced two-way ANOVA (factors A/B, equal replicate count n >= 2 per cell) with
  partial eta squared and eta squared effect sizes;
- all-pairs (or explicit subset) pairwise comparisons using pooled within-group mean
  square and Student t two-sided p-values, with Bonferroni and Holm corrections;
- F survival and two-sided t p-values via the regularized incomplete beta function
  (Lentz continued fraction), plus C05 capability profile/external-unverified report.

Only Python standard library modules and the sibling envelope module are imported.
No filesystem, GUI, network, third-party statistics library or external desktop
software access; results are deterministic plain JSON dictionaries.
"""
from __future__ import annotations

import copy
import math

from .envelope import canonical_json, error_response, ok, sha256_hex

ONE_WAY_SCHEMA = "prism.anova.oneway.v1"
TWO_WAY_SCHEMA = "prism.anova.twoway.v1"
COMPARISONS_SCHEMA = "prism.anova.comparisons.v1"
ANOVA_ONE_WAY_SCHEMA = ONE_WAY_SCHEMA
ANOVA_TWO_WAY_SCHEMA = TWO_WAY_SCHEMA
ANOVA_COMPARISONS_SCHEMA = COMPARISONS_SCHEMA
CORRECTION_METHODS = ("bonferroni", "holm")
PRECISION = {
    "numericFormat": "IEEE-754 float64 (Python float)",
    "rounding": "unrounded; display formatting belongs to consumers",
    "toleranceRule": "abs(actual-reference) <= 1e-9 + 1e-8*abs(reference)",
    "fSurvival": "upper tail via regularized incomplete beta (Lentz continued fraction)",
    "tTwoSided": "two-sided Student t via regularized incomplete beta",
}


class AnovaError(ValueError):
    """Validation/computation error carrying a stable PACT code/reason."""

    def __init__(self, reason, message, details=None, code="validation_failed",
                 recoverable=False, actions=("none",)):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.details = copy.deepcopy(details) if details is not None else {}
        self.code = code
        self.recoverable = bool(recoverable)
        self.actions = tuple(actions)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite_float(value, field, details=None):
    if not _is_number(value):
        info = {"field": field, "value": value}
        if details:
            info.update(details)
        raise AnovaError("non_numeric_value", "%s must be a number" % field, info)
    number = float(value)
    if not math.isfinite(number):
        info = {"field": field, "value": str(value)}
        if details:
            info.update(details)
        raise AnovaError("non_finite_value", "%s must be finite" % field, info)
    if number == 0.0:
        number = 0.0
    return number


def _clean_text(value, reason, field, max_len=80, details=None):
    if not isinstance(value, str) or not value.strip():
        info = {"field": field, "value": value}
        if details:
            info.update(details)
        raise AnovaError(reason, "%s must be a non-empty string" % field, info)
    text = value.strip()
    if len(text) > max_len:
        info = {"field": field, "maxLength": max_len, "length": len(text)}
        if details:
            info.update(details)
        raise AnovaError(reason, "%s is too long" % field, info)
    return text


def _json_safe_detail(value):
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe_detail(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe_detail(v) for v in value]
    return value


def _error_from_exc(exc):
    return error_response(exc.code, exc.message, reason=exc.reason,
                          details=_json_safe_detail(exc.details),
                          recoverable=exc.recoverable, actions=exc.actions)


# ---------------- distribution functions ----------------
def _betacf(a, b, x):
    max_iter = 500
    eps = 3.0e-16
    fpmin = 1.0e-300
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < fpmin:
        d = fpmin
    d = 1.0 / d
    h = d
    for m in range(1, max_iter + 1):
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


def _betainc(a, b, x):
    if not (a > 0.0 and b > 0.0):
        raise AnovaError("invalid_beta_arguments", "beta shape arguments must be positive",
                         {"a": a, "b": b})
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    ln_beta = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
               + a * math.log(x) + b * math.log(1.0 - x))
    front = math.exp(ln_beta)
    if x < (a + 1.0) / (a + b + 2.0):
        value = front * _betacf(a, b, x) / a
    else:
        value = 1.0 - front * _betacf(b, a, 1.0 - x) / b
    if value < 0.0:
        return 0.0
    if value > 1.0:
        return 1.0
    return value


def f_survival(x, df1, df2):
    """Upper-tail P(F_{df1,df2} >= x) via regularized incomplete beta (within 1e-12)."""
    if isinstance(df1, bool) or not isinstance(df1, (int, float)) or not math.isfinite(float(df1)) or float(df1) <= 0.0:
        raise AnovaError("invalid_df", "df1 must be a positive finite number",
                         {"df1": df1, "df2": df2})
    if isinstance(df2, bool) or not isinstance(df2, (int, float)) or not math.isfinite(float(df2)) or float(df2) <= 0.0:
        raise AnovaError("invalid_df", "df2 must be a positive finite number",
                         {"df1": df1, "df2": df2})
    if not _is_number(x):
        raise AnovaError("invalid_f_value", "F statistic must be a number", {"x": x})
    xf = float(x)
    if not math.isfinite(xf) or xf < 0.0:
        raise AnovaError("invalid_f_value", "F statistic must be finite and non-negative",
                         {"x": x})
    if xf == 0.0:
        return 1.0
    d1 = float(df1)
    d2 = float(df2)
    z = d2 / (d2 + d1 * xf)
    p = _betainc(d2 / 2.0, d1 / 2.0, z)
    if not math.isfinite(p):
        raise AnovaError("numeric_overflow", "F survival computation was not finite",
                         {"x": xf, "df1": d1, "df2": d2})
    if p < 0.0:
        return 0.0
    if p > 1.0:
        return 1.0
    return p


def t_two_sided_p(t, df):
    """Two-sided Student t p-value via regularized incomplete beta."""
    if isinstance(df, bool) or not isinstance(df, (int, float)) or not math.isfinite(float(df)) or float(df) <= 0.0:
        raise AnovaError("invalid_df", "df must be a positive finite number", {"df": df})
    if not _is_number(t):
        raise AnovaError("invalid_t_value", "t statistic must be a number", {"t": t})
    tf = float(t)
    if not math.isfinite(tf):
        raise AnovaError("invalid_t_value", "t statistic must be finite", {"t": t})
    if tf == 0.0:
        return 1.0
    d = float(df)
    x = d / (d + tf * tf)
    p = _betainc(d / 2.0, 0.5, x)
    if not math.isfinite(p):
        raise AnovaError("numeric_overflow", "t p-value computation was not finite",
                         {"t": tf, "df": d})
    if p < 0.0:
        return 0.0
    if p > 1.0:
        return 1.0
    return p


def _ensure_finite_outputs(values, context):
    for name, value in values.items():
        if _is_number(value) and not math.isfinite(float(value)):
            raise AnovaError("numeric_overflow", "non-finite computed value for %s" % name,
                             {"context": context, "field": name, "value": str(value)})


# ---------------- one-way ANOVA ----------------
def _normalize_groups(groups):
    if not isinstance(groups, (list, tuple)):
        raise AnovaError("invalid_groups", "groups must be a list of group objects",
                         {"types": type(groups).__name__})
    if len(groups) < 2:
        raise AnovaError("invalid_group_count", "one-way ANOVA requires at least two groups",
                         {"groupCount": len(groups), "required": 2}, recoverable=True,
                         actions=("reselect",))
    normalized = []
    seen_names = set()
    seen_ids = set()
    for gi, raw in enumerate(groups, 1):
        if not isinstance(raw, dict):
            raise AnovaError("invalid_group", "each group must be an object",
                             {"groupIndex": gi})
        name = _clean_text(raw.get("name"), "invalid_group_name", "name", 80,
                           {"groupIndex": gi})
        nkey = name.casefold()
        if nkey in seen_names:
            raise AnovaError("duplicate_group_name", "duplicate group name %r" % name,
                             {"groupName": name})
        seen_names.add(nkey)
        raw_id = raw.get("groupId", raw.get("id"))
        if raw_id is None:
            gid = "group-%04d" % gi
        else:
            gid = _clean_text(raw_id, "invalid_group_id", "groupId", 64,
                              {"groupIndex": gi})
        if gid in seen_ids:
            raise AnovaError("duplicate_group_id", "duplicate group id %r" % gid,
                             {"groupId": gid})
        seen_ids.add(gid)
        raw_values = raw.get("values")
        if not isinstance(raw_values, (list, tuple)):
            raise AnovaError("invalid_group_values", "group values must be a list",
                             {"group": name, "groupId": gid})
        if not raw_values:
            raise AnovaError("empty_group_values", "group %r has no values" % name,
                             {"group": name, "groupId": gid}, recoverable=True,
                             actions=("reselect",))
        values = []
        for vi, value in enumerate(raw_values, 1):
            values.append(_finite_float(value, "values[%d]" % (vi - 1),
                                        {"group": name, "groupId": gid, "valueIndex": vi}))
        normalized.append({"groupId": gid, "name": name, "values": values})
    k = len(normalized)
    total_n = sum(len(g["values"]) for g in normalized)
    if total_n <= k:
        raise AnovaError("invalid_degrees_of_freedom",
                         "one-way ANOVA requires total N > k so dfWithin > 0",
                         {"k": k, "N": total_n, "dfWithin": total_n - k},
                         recoverable=True, actions=("reselect",))
    return normalized


def _compute_one_way(normalized, source=None, group_metadata=None):
    k = len(normalized)
    total_n = sum(len(g["values"]) for g in normalized)
    grand_sum = 0.0
    for group in normalized:
        for value in group["values"]:
            grand_sum += value
    grand_mean = grand_sum / float(total_n)
    ss_between = 0.0
    ss_within = 0.0
    group_results = []
    for group in normalized:
        vals = group["values"]
        n = len(vals)
        group_sum = 0.0
        for value in vals:
            group_sum += value
        mean = group_sum / float(n)
        group_ss = 0.0
        for value in vals:
            diff = value - mean
            group_ss += diff * diff
        diff_mean = mean - grand_mean
        ss_between += float(n) * diff_mean * diff_mean
        ss_within += group_ss
        entry = {
            "groupId": group["groupId"],
            "name": group["name"],
            "n": n,
            "mean": mean,
            "ssWithin": group_ss,
            "sd": math.sqrt(group_ss / float(n - 1)) if n > 1 else None,
        }
        if isinstance(group_metadata, dict) and group["groupId"] in group_metadata:
            entry["sourceCounts"] = copy.deepcopy(group_metadata[group["groupId"]])
        group_results.append(entry)
    df_between = k - 1
    df_within = total_n - k
    df_total = total_n - 1
    ss_total = ss_between + ss_within
    ms_between = ss_between / float(df_between)
    ms_within = ss_within / float(df_within)
    if not math.isfinite(ss_within) or not math.isfinite(ss_between) or not math.isfinite(ss_total):
        raise AnovaError("numeric_overflow", "sums of squares are not finite",
                         {"N": total_n, "k": k})
    if ms_within <= 0.0:
        raise AnovaError("zero_within_variance",
                         "within-group mean square is zero; F and p are undefined",
                         {"ssWithin": ss_within, "dfWithin": df_within,
                          "msWithin": ms_within, "ssBetween": ss_between},
                         recoverable=True, actions=("reselect",))
    f_stat = ms_between / ms_within
    _ensure_finite_outputs({"grandMean": grand_mean, "ssBetween": ss_between,
                            "ssWithin": ss_within, "ssTotal": ss_total,
                            "msBetween": ms_between, "msWithin": ms_within,
                            "F": f_stat}, "one_way_anova")
    p_value = f_survival(f_stat, df_between, df_within)
    eta_squared = ss_between / ss_total
    _ensure_finite_outputs({"pValue": p_value, "etaSquared": eta_squared},
                           "one_way_anova")
    input_spec = {
        "schema": ONE_WAY_SCHEMA,
        "groups": [{"groupId": g["groupId"], "name": g["name"],
                    "values": list(g["values"])} for g in normalized],
    }
    input_digest = "sha256:" + sha256_hex(canonical_json(input_spec))
    record = {
        "schema": ONE_WAY_SCHEMA,
        "analysisType": "one_way_anova",
        "method": "one_way_anova_fixed_samples",
        "methodLabel": "One-way ANOVA (fixed samples, pooled within-group error)",
        "source": copy.deepcopy(source if source is not None else {"kind": "explicit"}),
        "groups": group_results,
        "groupIds": [g["groupId"] for g in normalized],
        "groupNames": [g["name"] for g in normalized],
        "k": k,
        "N": total_n,
        "grandMean": grand_mean,
        "ssBetween": ss_between,
        "ssWithin": ss_within,
        "ssTotal": ss_total,
        "dfBetween": df_between,
        "dfWithin": df_within,
        "dfTotal": df_total,
        "msBetween": ms_between,
        "msWithin": ms_within,
        "F": f_stat,
        "pValue": p_value,
        "etaSquared": eta_squared,
        "effectSize": {
            "name": "etaSquared",
            "value": eta_squared,
            "formula": "ssBetween/ssTotal",
        },
        "distribution": {
            "name": "F",
            "df1": df_between,
            "df2": df_within,
            "test": "upper_tail",
            "survivalFunction": "regularized incomplete beta I_{df2/(df2+df1*F)}(df2/2, df1/2)",
        },
        "assumptions": {
            "design": "one_way_between_subjects",
            "fixedSamples": True,
            "independentGroups": True,
            "unbalancedAllowed": True,
            "varianceHomogeneityAssumed": True,
        },
        "precision": copy.deepcopy(PRECISION),
        "inputDigest": input_digest,
    }
    record["resultDigest"] = "sha256:" + sha256_hex(canonical_json(record))
    return record


def one_way_anova(groups=None, source=None, group_metadata=None):
    """Pure PACT envelope: fixed-sample one-way ANOVA from explicit groups."""
    try:
        if source is not None and not isinstance(source, dict):
            raise AnovaError("invalid_source_metadata", "source metadata must be an object",
                             {"types": type(source).__name__})
        if group_metadata is not None and not isinstance(group_metadata, dict):
            raise AnovaError("invalid_source_metadata",
                             "group_metadata must be an object",
                             {"types": type(group_metadata).__name__})
        normalized = _normalize_groups(groups)
        record = _compute_one_way(normalized, source=source,
                                  group_metadata=group_metadata)
    except AnovaError as exc:
        return _error_from_exc(exc)
    return ok(analysisType="one_way_anova", method=record["method"],
              result=copy.deepcopy(record), inputDigest=record["inputDigest"],
              resultDigest=record["resultDigest"])


# ---------------- two-way ANOVA (balanced) ----------------
def _normalize_factor(raw, field):
    if raw is None:
        raise AnovaError("missing_factor", "%s factor definition is required" % field,
                         {"factor": field})
    default_name = field
    if isinstance(raw, (list, tuple)):
        name = default_name
        levels_raw = list(raw)
    elif isinstance(raw, dict):
        name_raw = raw.get("name", default_name)
        if not isinstance(name_raw, str) or not name_raw.strip():
            raise AnovaError("invalid_factor_name", "factor name must be non-empty text",
                             {"factor": field, "value": name_raw})
        name = name_raw.strip()
        if len(name) > 80:
            raise AnovaError("invalid_factor_name", "factor name is too long",
                             {"factor": field, "maxLength": 80})
        levels_raw = raw.get("levels")
        if not isinstance(levels_raw, (list, tuple)):
            raise AnovaError("invalid_factor_levels", "factor levels must be a list",
                             {"factor": field})
    else:
        raise AnovaError("invalid_factor", "factor must be a list of levels or an object",
                         {"factor": field})
    if not isinstance(levels_raw, (list, tuple)):
        raise AnovaError("invalid_factor_levels", "factor levels must be a list",
                         {"factor": field})
    if len(levels_raw) < 2:
        raise AnovaError("insufficient_factor_levels",
                         "each factor requires at least two levels",
                         {"factor": field, "factorName": name,
                          "levels": len(levels_raw), "required": 2})
    levels = []
    seen_names = set()
    seen_ids = set()
    prefix = "a" if field == "A" else "b"
    for li, raw_level in enumerate(levels_raw, 1):
        if not isinstance(raw_level, str):
            raise AnovaError("invalid_factor_level", "factor level must be a string",
                             {"factor": field, "index": li, "value": raw_level})
        lname = raw_level.strip()
        if not lname:
            raise AnovaError("invalid_factor_level", "factor level must be non-empty",
                             {"factor": field, "index": li})
        if len(lname) > 80:
            raise AnovaError("invalid_factor_level", "factor level is too long",
                             {"factor": field, "index": li, "maxLength": 80})
        key = lname.casefold()
        if key in seen_names:
            raise AnovaError("duplicate_factor_level",
                             "duplicate level %r in factor %s" % (lname, name),
                             {"factor": field, "factorName": name, "level": lname})
        seen_names.add(key)
        lid = "%s-%04d" % (prefix, li)
        if lid in seen_ids:
            raise AnovaError("duplicate_factor_level", "duplicate generated level id",
                             {"factor": field, "levelId": lid})
        seen_ids.add(lid)
        levels.append({"levelId": lid, "name": lname, "order": li})
    return {
        "field": field,
        "name": name,
        "levels": levels,
        "by_key": {lv["name"].casefold(): idx for idx, lv in enumerate(levels)},
        "by_name": {lv["name"]: idx for idx, lv in enumerate(levels)},
        "by_id": {lv["levelId"]: idx for idx, lv in enumerate(levels)},
    }


def _resolve_level(factor, ref, cell_context):
    if not isinstance(ref, str) or not ref.strip():
        raise AnovaError("unknown_factor_level", "factor level reference must be non-empty text",
                         {"factor": factor["field"], "reference": ref, "cell": cell_context})
    key = ref.strip()
    if key in factor["by_id"]:
        return factor["by_id"][key]
    if key in factor["by_name"]:
        return factor["by_name"][key]
    folded = key.casefold()
    if folded in factor["by_key"]:
        return factor["by_key"][folded]
    raise AnovaError("unknown_factor_level",
                     "unknown level %r for factor %s" % (ref, factor["name"]),
                     {"factor": factor["field"], "factorName": factor["name"],
                      "reference": ref, "cell": cell_context})


def _extract_cells_list(cells, factor_a, factor_b):
    found = {}
    for ci, raw in enumerate(cells, 1):
        if not isinstance(raw, dict):
            raise AnovaError("invalid_cells", "each cell must be an object", {"cellIndex": ci})
        ref_a = raw.get("a", raw.get("A"))
        ref_b = raw.get("b", raw.get("B"))
        if ref_a is None or ref_b is None:
            raise AnovaError("invalid_cells", "each cell requires a and b level references",
                             {"cellIndex": ci})
        ai = _resolve_level(factor_a, ref_a, "cell %d" % ci)
        bi = _resolve_level(factor_b, ref_b, "cell %d" % ci)
        key = (ai, bi)
        if key in found:
            raise AnovaError("duplicate_cell", "duplicate cell for levels %r x %r" % (
                factor_a["levels"][ai]["name"], factor_b["levels"][bi]["name"]),
                {"cellIndex": ci, "a": factor_a["levels"][ai]["name"],
                 "b": factor_b["levels"][bi]["name"]})
        found[key] = (raw.get("values"), "cell %d" % ci)
    return found


def _extract_cells_mapping(cells, factor_a, factor_b):
    found = {}
    for ref_a, inner in cells.items():
        ai = _resolve_level(factor_a, ref_a, "cells mapping")
        if not isinstance(inner, dict):
            raise AnovaError("invalid_cells", "nested cells mapping must map A levels to objects",
                             {"a": ref_a})
        for ref_b, values in inner.items():
            bi = _resolve_level(factor_b, ref_b, {"a": ref_a})
            key = (ai, bi)
            if key in found:
                raise AnovaError("duplicate_cell", "duplicate cell in mapping",
                                 {"a": factor_a["levels"][ai]["name"],
                                  "b": factor_b["levels"][bi]["name"]})
            found[key] = (values, "cells[%r][%r]" % (ref_a, ref_b))
    return found


def _normalize_two_way(design):
    if not isinstance(design, dict):
        raise AnovaError("invalid_design", "two-way design must be an object",
                         {"types": type(design).__name__})
    factor_a = _normalize_factor(design.get("factorA", design.get("factor_a")), "A")
    factor_b = _normalize_factor(design.get("factorB", design.get("factor_b")), "B")
    cells_raw = design.get("cells")
    if isinstance(cells_raw, (list, tuple)):
        found = _extract_cells_list(cells_raw, factor_a, factor_b)
    elif isinstance(cells_raw, dict):
        found = _extract_cells_mapping(cells_raw, factor_a, factor_b)
    else:
        raise AnovaError("invalid_cells", "cells must be a list or nested mapping",
                         {"types": type(cells_raw).__name__})
    a_count = len(factor_a["levels"])
    b_count = len(factor_b["levels"])
    missing = []
    for ai in range(a_count):
        for bi in range(b_count):
            if (ai, bi) not in found:
                missing.append({"a": factor_a["levels"][ai]["name"],
                                "b": factor_b["levels"][bi]["name"]})
    if missing:
        raise AnovaError("missing_cell", "balanced design requires every A x B cell",
                         {"missing": missing, "expectedCells": a_count * b_count,
                          "presentCells": len(found)})
    cell_values = {}
    first_n = None
    for ai in range(a_count):
        for bi in range(b_count):
            raw_values, context = found[(ai, bi)]
            if not isinstance(raw_values, (list, tuple)):
                raise AnovaError("invalid_cell_values", "cell values must be a list",
                                 {"cell": context})
            if len(raw_values) == 0:
                raise AnovaError("empty_cell_values", "cell has no replicate values",
                                 {"cell": context, "a": factor_a["levels"][ai]["name"],
                                  "b": factor_b["levels"][bi]["name"]})
            if len(raw_values) < 2:
                raise AnovaError("insufficient_replicates",
                                 "balanced two-way ANOVA requires n >= 2 replicates per cell",
                                 {"cell": context, "a": factor_a["levels"][ai]["name"],
                                  "b": factor_b["levels"][bi]["name"],
                                  "n": len(raw_values), "required": 2})
            if first_n is None:
                first_n = len(raw_values)
            elif len(raw_values) != first_n:
                raise AnovaError("unequal_replicates",
                                 "all cells must have the same replicate count",
                                 {"cell": context, "expected": first_n,
                                  "actual": len(raw_values),
                                  "a": factor_a["levels"][ai]["name"],
                                  "b": factor_b["levels"][bi]["name"]})
            vals = []
            for vi, value in enumerate(raw_values, 1):
                vals.append(_finite_float(value, "values[%d]" % (vi - 1),
                                          {"cell": context, "valueIndex": vi}))
            cell_values[(ai, bi)] = vals
    n = first_n
    return factor_a, factor_b, cell_values, n


def _compute_two_way(factor_a, factor_b, cell_values, n):
    a_count = len(factor_a["levels"])
    b_count = len(factor_b["levels"])
    total_n = a_count * b_count * n
    all_sum = 0.0
    for vals in cell_values.values():
        for value in vals:
            all_sum += value
    grand_mean = all_sum / float(total_n)
    cell_results = []
    cell_means = {}
    ss_error = 0.0
    for ai in range(a_count):
        for bi in range(b_count):
            vals = cell_values[(ai, bi)]
            cell_sum = 0.0
            for value in vals:
                cell_sum += value
            mean = cell_sum / float(n)
            cell_means[(ai, bi)] = mean
            cell_ss = 0.0
            for value in vals:
                diff = value - mean
                cell_ss += diff * diff
            ss_error += cell_ss
            cell_results.append({
                "cellId": "cell-%04d-%04d" % (ai + 1, bi + 1),
                "a": factor_a["levels"][ai]["name"],
                "b": factor_b["levels"][bi]["name"],
                "aLevelId": factor_a["levels"][ai]["levelId"],
                "bLevelId": factor_b["levels"][bi]["levelId"],
                "n": n,
                "mean": mean,
                "ssWithin": cell_ss,
            })
    mean_a = {}
    mean_b = {}
    for ai in range(a_count):
        mean_a[ai] = sum(cell_means[(ai, bi)] for bi in range(b_count)) / float(b_count)
    for bi in range(b_count):
        mean_b[bi] = sum(cell_means[(ai, bi)] for ai in range(a_count)) / float(a_count)
    ss_a = 0.0
    for ai in range(a_count):
        diff_a = mean_a[ai] - grand_mean
        ss_a += float(b_count * n) * diff_a * diff_a
    ss_b = 0.0
    for bi in range(b_count):
        diff_b = mean_b[bi] - grand_mean
        ss_b += float(a_count * n) * diff_b * diff_b
    ss_ab = 0.0
    for ai in range(a_count):
        for bi in range(b_count):
            interaction = cell_means[(ai, bi)] - mean_a[ai] - mean_b[bi] + grand_mean
            ss_ab += float(n) * interaction * interaction
    df_a = a_count - 1
    df_b = b_count - 1
    df_ab = (a_count - 1) * (b_count - 1)
    df_error = a_count * b_count * (n - 1)
    df_total = total_n - 1
    ss_total = ss_a + ss_b + ss_ab + ss_error
    _ensure_finite_outputs({"grandMean": grand_mean, "ssA": ss_a, "ssB": ss_b,
                            "ssAB": ss_ab, "ssError": ss_error, "ssTotal": ss_total},
                           "two_way_anova")
    ms_a = ss_a / float(df_a)
    ms_b = ss_b / float(df_b)
    ms_ab = ss_ab / float(df_ab)
    ms_error = ss_error / float(df_error)
    if not math.isfinite(ms_error):
        raise AnovaError("numeric_overflow", "error mean square is not finite",
                         {"ssError": ss_error, "dfError": df_error})
    if ms_error <= 0.0:
        raise AnovaError("zero_error_variance",
                         "error mean square is zero; F and p are undefined",
                         {"ssError": ss_error, "dfError": df_error, "msError": ms_error},
                         recoverable=True, actions=("reselect",))
    f_a = ms_a / ms_error
    f_b = ms_b / ms_error
    f_ab = ms_ab / ms_error
    _ensure_finite_outputs({"msA": ms_a, "msB": ms_b, "msAB": ms_ab, "msError": ms_error,
                            "FA": f_a, "FB": f_b, "FAB": f_ab}, "two_way_anova")
    p_a = f_survival(f_a, df_a, df_error)
    p_b = f_survival(f_b, df_b, df_error)
    p_ab = f_survival(f_ab, df_ab, df_error)
    _ensure_finite_outputs({"pValueA": p_a, "pValueB": p_b, "pValueAB": p_ab},
                           "two_way_anova")
    partial_a = ss_a / (ss_a + ss_error)
    partial_b = ss_b / (ss_b + ss_error)
    partial_ab = ss_ab / (ss_ab + ss_error)
    eta_a = ss_a / ss_total
    eta_b = ss_b / ss_total
    eta_ab = ss_ab / ss_total
    _ensure_finite_outputs({"partialEtaSquaredA": partial_a,
                            "partialEtaSquaredB": partial_b,
                            "partialEtaSquaredAB": partial_ab,
                            "etaSquaredA": eta_a, "etaSquaredB": eta_b,
                            "etaSquaredAB": eta_ab}, "two_way_anova")
    factor_a_out = {
        "name": factor_a["name"],
        "levels": [{"levelId": lv["levelId"], "name": lv["name"], "order": lv["order"],
                    "n": b_count * n, "mean": mean_a[idx]}
                   for idx, lv in enumerate(factor_a["levels"])],
    }
    factor_b_out = {
        "name": factor_b["name"],
        "levels": [{"levelId": lv["levelId"], "name": lv["name"], "order": lv["order"],
                    "n": a_count * n, "mean": mean_b[idx]}
                   for idx, lv in enumerate(factor_b["levels"])],
    }
    input_spec = {
        "schema": TWO_WAY_SCHEMA,
        "factorA": {"name": factor_a["name"],
                    "levels": [lv["name"] for lv in factor_a["levels"]]},
        "factorB": {"name": factor_b["name"],
                    "levels": [lv["name"] for lv in factor_b["levels"]]},
        "cells": [{"a": factor_a["levels"][ai]["name"],
                   "b": factor_b["levels"][bi]["name"],
                   "values": list(cell_values[(ai, bi)])}
                  for ai in range(a_count) for bi in range(b_count)],
    }
    input_digest = "sha256:" + sha256_hex(canonical_json(input_spec))
    effects = {
        "A": {
            "source": "factorA",
            "ss": ss_a, "df": df_a, "ms": ms_a, "F": f_a, "pValue": p_a,
            "partialEtaSquared": partial_a, "etaSquared": eta_a,
            "partialEtaSquaredFormula": "ssA/(ssA+ssError)",
            "etaSquaredFormula": "ssA/ssTotal",
        },
        "B": {
            "source": "factorB",
            "ss": ss_b, "df": df_b, "ms": ms_b, "F": f_b, "pValue": p_b,
            "partialEtaSquared": partial_b, "etaSquared": eta_b,
            "partialEtaSquaredFormula": "ssB/(ssB+ssError)",
            "etaSquaredFormula": "ssB/ssTotal",
        },
        "AB": {
            "source": "interaction",
            "ss": ss_ab, "df": df_ab, "ms": ms_ab, "F": f_ab, "pValue": p_ab,
            "partialEtaSquared": partial_ab, "etaSquared": eta_ab,
            "partialEtaSquaredFormula": "ssAB/(ssAB+ssError)",
            "etaSquaredFormula": "ssAB/ssTotal",
        },
    }
    record = {
        "schema": TWO_WAY_SCHEMA,
        "analysisType": "two_way_anova",
        "method": "two_way_anova_balanced_fixed_cells",
        "methodLabel": "Balanced two-way fixed-cell ANOVA with interaction",
        "source": {"kind": "explicit_balanced_cells"},
        "design": {
            "designType": "two_factor_between_between_balanced",
            "balanced": True,
            "a": a_count,
            "b": b_count,
            "replicatesPerCell": n,
            "totalN": total_n,
            "cellCount": a_count * b_count,
        },
        "factorA": factor_a_out,
        "factorB": factor_b_out,
        "cells": cell_results,
        "grandMean": grand_mean,
        "ssA": ss_a, "ssB": ss_b, "ssAB": ss_ab, "ssError": ss_error, "ssTotal": ss_total,
        "dfA": df_a, "dfB": df_b, "dfAB": df_ab, "dfError": df_error, "dfTotal": df_total,
        "msA": ms_a, "msB": ms_b, "msAB": ms_ab, "msError": ms_error,
        "FA": f_a, "FB": f_b, "FAB": f_ab,
        "pValueA": p_a, "pValueB": p_b, "pValueAB": p_ab,
        "partialEtaSquaredA": partial_a,
        "partialEtaSquaredB": partial_b,
        "partialEtaSquaredAB": partial_ab,
        "etaSquaredA": eta_a,
        "etaSquaredB": eta_b,
        "etaSquaredAB": eta_ab,
        "effectSizes": effects,
        "ssDecomposition": {
            "identity": "ssA + ssB + ssAB + ssError = ssTotal",
            "componentSum": ss_total,
            "ssTotal": ss_total,
        },
        "distribution": {
            "name": "F",
            "errorDf": df_error,
            "test": "upper_tail",
            "survivalFunction": "regularized incomplete beta I_{df2/(df2+df1*F)}(df2/2, df1/2)",
        },
        "assumptions": {
            "design": "balanced_two_way_between_between_fixed_effects",
            "fixedSamples": True,
            "equalCellReplicates": True,
            "replicatesPerCellAtLeast2": True,
            "independentCells": True,
            "unbalancedDesign": False,
        },
        "precision": copy.deepcopy(PRECISION),
        "inputDigest": input_digest,
    }
    record["resultDigest"] = "sha256:" + sha256_hex(canonical_json(record))
    return record


def two_way_anova(design=None):
    """Pure PACT envelope: balanced two-way ANOVA on fixed cell samples."""
    try:
        factor_a, factor_b, cell_values, n = _normalize_two_way(design)
        record = _compute_two_way(factor_a, factor_b, cell_values, n)
    except AnovaError as exc:
        return _error_from_exc(exc)
    return ok(analysisType="two_way_anova", method=record["method"],
              result=copy.deepcopy(record), inputDigest=record["inputDigest"],
              resultDigest=record["resultDigest"])


# ---------------- multiple comparisons ----------------
def _normalize_alpha(alpha):
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)):
        raise AnovaError("invalid_alpha", "alpha must be a finite number in (0,1)",
                         {"alpha": alpha})
    value = float(alpha)
    if not math.isfinite(value) or not (0.0 < value < 1.0):
        raise AnovaError("invalid_alpha", "alpha must be a finite number in (0,1)",
                         {"alpha": str(alpha) if not math.isfinite(value) else alpha})
    return value


def _normalize_method(method, correction_method=None):
    if correction_method is not None:
        if method != "holm" and method != correction_method:
            raise AnovaError("conflicting_correction_method",
                             "method and correction_method disagree",
                             {"method": method, "correctionMethod": correction_method})
        method = correction_method
    if not isinstance(method, str) or method not in CORRECTION_METHODS:
        raise AnovaError("invalid_correction_method",
                         "correction method must be bonferroni or holm",
                         {"method": method, "supported": list(CORRECTION_METHODS)})
    return method


def _validate_one_way_record(record):
    if not isinstance(record, dict) or record.get("schema") != ONE_WAY_SCHEMA:
        raise AnovaError("invalid_comparison_source",
                         "comparison source must be groups or a one-way ANOVA result",
                         {"schema": record.get("schema") if isinstance(record, dict) else None})
    groups = record.get("groups")
    if not isinstance(groups, list) or len(groups) < 2:
        raise AnovaError("invalid_one_way_result",
                         "one-way result must contain at least two groups",
                         {"groups": len(groups) if isinstance(groups, list) else None})
    normalized = []
    seen_names = set()
    seen_ids = set()
    for gi, group in enumerate(groups, 1):
        if not isinstance(group, dict):
            raise AnovaError("invalid_one_way_result", "group entry must be an object",
                             {"groupIndex": gi})
        gid = group.get("groupId")
        name = group.get("name")
        n = group.get("n")
        mean = group.get("mean")
        if (not isinstance(gid, str) or not gid or not isinstance(name, str) or not name.strip()
                or isinstance(n, bool) or not isinstance(n, int) or n < 1
                or not _is_number(mean) or not math.isfinite(float(mean))):
            raise AnovaError("invalid_one_way_result", "invalid group summary",
                             {"groupIndex": gi})
        if gid in seen_ids or name.casefold() in seen_names:
            raise AnovaError("invalid_one_way_result", "duplicate group id/name",
                             {"groupIndex": gi, "groupId": gid, "name": name})
        seen_ids.add(gid)
        seen_names.add(name.casefold())
        normalized.append({"groupId": gid, "name": name, "n": n,
                           "mean": float(mean)})
    df_within = record.get("dfWithin")
    ms_within = record.get("msWithin")
    total_n = record.get("N")
    k = record.get("k")
    if (isinstance(df_within, bool) or not isinstance(df_within, int) or df_within <= 0
            or not _is_number(ms_within) or not math.isfinite(float(ms_within))
            or float(ms_within) <= 0.0
            or isinstance(total_n, bool) or not isinstance(total_n, int) or total_n < 2
            or isinstance(k, bool) or not isinstance(k, int) or k != len(normalized)):
        raise AnovaError("invalid_one_way_result", "invalid one-way df/ms/k/N fields",
                         {"dfWithin": df_within, "msWithin": ms_within, "N": total_n,
                          "k": k, "groups": len(normalized)})
    if sum(g["n"] for g in normalized) != total_n:
        raise AnovaError("invalid_one_way_result", "group sample sizes do not sum to N",
                         {"N": total_n})
    return record


def _resolve_group_ref(groups, ref, role):
    if not isinstance(ref, str) or not ref.strip():
        raise AnovaError("unknown_group", "group reference must be non-empty text",
                         {"role": role, "reference": ref})
    key = ref.strip()
    for idx, group in enumerate(groups):
        if group["groupId"] == key:
            return idx
    for idx, group in enumerate(groups):
        if group["name"] == key:
            return idx
    folded = key.casefold()
    for idx, group in enumerate(groups):
        if group["name"].casefold() == folded:
            return idx
    raise AnovaError("unknown_group", "unknown group reference %r" % ref,
                     {"role": role, "reference": ref,
                      "groupIdExists": any(group["groupId"] == key for group in groups),
                      "knownGroups": [g["name"] for g in groups]})


def _build_pairs(groups, pairs):
    k = len(groups)
    if pairs is None:
        selected = []
        for i in range(k):
            for j in range(i + 1, k):
                selected.append((i, j))
        return selected, {
            "type": "all_pairwise",
            "definition": "all k(k-1)/2 unordered pairwise comparisons among k groups",
            "k": k,
            "m": len(selected),
            "familySize": len(selected),
            "comparisonCount": len(selected),
            "allPairwise": True,
            "pairOrder": "original_group_order",
        }
    if not isinstance(pairs, (list, tuple)) or not pairs:
        raise AnovaError("invalid_comparison_pairs",
                         "pairs must be a non-empty list of group pairs",
                         {"pairs": pairs})
    selected = []
    seen = set()
    for pi, raw in enumerate(pairs, 1):
        if isinstance(raw, (list, tuple)):
            if len(raw) != 2:
                raise AnovaError("invalid_comparison_pair",
                                 "each pair list must contain exactly two references",
                                 {"pairIndex": pi, "pair": raw})
            ref_a, ref_b = raw[0], raw[1]
        elif isinstance(raw, dict):
            if "groupA" not in raw or "groupB" not in raw:
                raise AnovaError("invalid_comparison_pair",
                                 "pair object requires groupA and groupB",
                                 {"pairIndex": pi})
            ref_a, ref_b = raw.get("groupA"), raw.get("groupB")
        else:
            raise AnovaError("invalid_comparison_pair",
                             "each pair must be a two-item list or object",
                             {"pairIndex": pi})
        ai = _resolve_group_ref(groups, ref_a, "groupA")
        bi = _resolve_group_ref(groups, ref_b, "groupB")
        if ai == bi:
            raise AnovaError("invalid_comparison_pair",
                             "groupA and groupB must refer to different groups",
                             {"pairIndex": pi, "group": groups[ai]["name"]})
        key = (min(ai, bi), max(ai, bi))
        if key in seen:
            raise AnovaError("duplicate_comparison_pair",
                             "duplicate comparison pair",
                             {"pairIndex": pi, "groupA": groups[ai]["name"],
                              "groupB": groups[bi]["name"]})
        seen.add(key)
        selected.append((ai, bi))
    return selected, {
        "type": "explicit_subset",
        "definition": "explicit requested subset of pairwise comparisons; family size m equals the number of requested pairs",
        "k": k,
        "m": len(selected),
        "familySize": len(selected),
        "comparisonCount": len(selected),
        "allPairwise": (len(selected) == k * (k - 1) // 2),
        "pairOrder": "requested",
    }


def _compute_comparisons(one_way, method, alpha, pairs):
    groups = one_way["groups"]
    k = len(groups)
    df_within = one_way["dfWithin"]
    ms_within = float(one_way["msWithin"])
    normalized_groups = [
        {"groupId": g["groupId"], "name": g["name"], "n": g["n"],
         "mean": float(g["mean"])}
        for g in groups
    ]
    selected, family = _build_pairs(normalized_groups, pairs)
    m = len(selected)
    raw_items = []
    for idx, (ai, bi) in enumerate(selected):
        ga = normalized_groups[ai]
        gb = normalized_groups[bi]
        diff = ga["mean"] - gb["mean"]
        se = math.sqrt(ms_within * (1.0 / float(ga["n"]) + 1.0 / float(gb["n"])))
        if not math.isfinite(se) or se <= 0.0:
            raise AnovaError("numeric_overflow", "invalid standard error in comparison",
                             {"comparisonIndex": idx, "se": se})
        t_stat = diff / se
        if not math.isfinite(diff) or not math.isfinite(t_stat):
            raise AnovaError("numeric_overflow", "non-finite comparison statistic",
                             {"comparisonIndex": idx})
        raw_p = t_two_sided_p(t_stat, df_within)
        raw_items.append({"idx": idx, "ai": ai, "bi": bi, "groupA": ga, "groupB": gb,
                          "diff": diff, "se": se, "t": t_stat, "rawP": raw_p})
    # Deterministic rank: ascending raw p, tie-break by original comparison index.
    order = sorted(range(m), key=lambda idx: (raw_items[idx]["rawP"], idx))
    ranks = [0] * m
    adjusted = [0.0] * m
    thresholds = [0.0] * m
    if method == "bonferroni":
        for idx in range(m):
            ranks[idx] = 0
        for rank, idx in enumerate(order, 1):
            ranks[idx] = rank
        for idx, item in enumerate(raw_items):
            adjusted[idx] = min(1.0, item["rawP"] * float(m))
            thresholds[idx] = alpha / float(m)
    else:
        running = 0.0
        for rank, idx in enumerate(order, 1):
            ranks[idx] = rank
            candidate = min(1.0, raw_items[idx]["rawP"] * float(m - rank + 1))
            if candidate < running:
                candidate = running
            running = candidate
            adjusted[idx] = candidate
            thresholds[idx] = alpha / float(m - rank + 1)
    comparisons = []
    rejected = 0
    for item in raw_items:
        idx = item["idx"]
        ga = item["groupA"]
        gb = item["groupB"]
        reject = bool(adjusted[idx] <= alpha)
        if reject:
            rejected += 1
        comparisons.append({
            "comparisonId": "cmp-%04d" % (idx + 1),
            "index": idx + 1,
            "groupA": {"groupId": ga["groupId"], "name": ga["name"],
                       "n": ga["n"], "mean": ga["mean"]},
            "groupB": {"groupId": gb["groupId"], "name": gb["name"],
                       "n": gb["n"], "mean": gb["mean"]},
            "meanDifference": item["diff"],
            "differenceDirection": "groupA - groupB",
            "standardError": item["se"],
            "t": item["t"],
            "df": df_within,
            "rawPValue": item["rawP"],
            "rank": ranks[idx],
            "adjustedPValue": adjusted[idx],
            "alphaThreshold": thresholds[idx],
            "reject": reject,
            "correctionMethod": method,
        })
    if method == "bonferroni":
        formula = "adjustedPValue = min(1, rawPValue * m); reject if adjustedPValue <= alpha"
        adj_alpha_rule = "alpha/m for every comparison"
    else:
        formula = ("Sort by ascending rawPValue (ties by original index); for rank r=1..m, "
                   "stepCandidate = min(1, rawP * (m - r + 1)); adjustedPValue_r = "
                   "max(adjustedPValue_{r-1}, stepCandidate) with adjustedPValue_0 = 0; "
                   "reject if adjustedPValue <= alpha")
        adj_alpha_rule = ("step-dependent threshold alpha/(m - rank + 1), equivalent to "
                          "adjustedPValue <= alpha")
    input_spec = {
        "schema": COMPARISONS_SCHEMA,
        "oneWayResultDigest": one_way.get("resultDigest"),
        "method": method,
        "alpha": alpha,
        "family": family,
        "pairs": [
            {"groupA": normalized_groups[ai]["groupId"],
             "groupB": normalized_groups[bi]["groupId"]}
            for ai, bi in selected
        ],
    }
    input_digest = "sha256:" + sha256_hex(canonical_json(input_spec))
    record = {
        "schema": COMPARISONS_SCHEMA,
        "analysisType": "multiple_comparisons",
        "method": "pairwise_pooled_within_ms",
        "methodLabel": "Pairwise mean comparisons using pooled within-group MSE (Student t)",
        "correctionMethod": method,
        "alpha": alpha,
        "family": family,
        "correction": {
            "method": method,
            "formula": formula,
            "alpha": alpha,
            "rejectionRule": "adjustedPValue <= alpha",
            "adjustedAlphaRule": adj_alpha_rule,
            "adjustedPUpperBound": 1.0,
        },
        "comparisons": comparisons,
        "comparisonCount": m,
        "rejectedCount": rejected,
        "k": k,
        "N": one_way["N"],
        "dfWithin": df_within,
        "msWithin": ms_within,
        "oneWay": {
            "schema": one_way["schema"],
            "resultDigest": one_way.get("resultDigest"),
            "groups": copy.deepcopy(normalized_groups),
            "ssWithin": one_way.get("ssWithin"),
            "dfWithin": df_within,
            "msWithin": ms_within,
        },
        "methodDetails": {
            "meanDifference": "groupA.mean - groupB.mean",
            "standardError": "sqrt(msWithin * (1/nA + 1/nB))",
            "tStatistic": "meanDifference / standardError",
            "df": df_within,
            "rawPValue": "two-sided Student t survival via regularized incomplete beta",
        },
        "source": copy.deepcopy(one_way.get("source", {"kind": "explicit"})),
        "inputDigest": input_digest,
        "oneWayResultDigest": one_way.get("resultDigest"),
        "precision": copy.deepcopy(PRECISION),
    }
    record["resultDigest"] = "sha256:" + sha256_hex(canonical_json(record))
    return record


def compare_means(source=None, method="holm", alpha=0.05, pairs=None,
                  correction_method=None):
    """Pure PACT envelope: pairwise comparisons with Bonferroni/Holm adjustment.

    source may be a list of explicit groups or a one-way ANOVA result/envelope.
    """
    try:
        chosen_method = _normalize_method(method, correction_method)
        chosen_alpha = _normalize_alpha(alpha)
        if isinstance(source, (list, tuple)):
            normalized = _normalize_groups(source)
            one_way = _compute_one_way(normalized, source={"kind": "explicit"})
        elif isinstance(source, dict):
            candidate = source
            if (source.get("ok") is True and isinstance(source.get("result"), dict)
                    and source["result"].get("schema") == ONE_WAY_SCHEMA):
                candidate = source["result"]
            one_way = _validate_one_way_record(candidate)
        else:
            raise AnovaError("invalid_comparison_source",
                             "comparison source must be groups or a one-way ANOVA result",
                             {"types": type(source).__name__})
        record = _compute_comparisons(one_way, chosen_method, chosen_alpha, pairs)
    except AnovaError as exc:
        return _error_from_exc(exc)
    return ok(analysisType="multiple_comparisons",
              method=record["method"], correctionMethod=record["correctionMethod"],
              alpha=record["alpha"], result=copy.deepcopy(record),
              inputDigest=record["inputDigest"], resultDigest=record["resultDigest"])


def multiple_comparisons(source=None, method="holm", alpha=0.05, pairs=None,
                         correction_method=None):
    return compare_means(source, method=method, alpha=alpha, pairs=pairs,
                         correction_method=correction_method)


# ---------------- C05 capability report / external unverified ----------------
C05_PROFILE = {
    "profileId": "prism-anova-c05-headless",
    "label": "C05 方差分析与多重比较（内部无头扩展）",
    "referenceKind": "internal-headless-profile",
    "task": "EXT-C05",
    "catalogId": "C05",
    "gapCardId": "GAP-EXT-prism-C05-macos-arm64",
    "notRealDesktopAcceptance": True,
}

C05_CAPABILITIES = [
    {
        "id": "c05_one_way_anova_fixed_samples",
        "title": "固定样本单因素方差分析",
        "status": "supported",
        "publicApi": ["one_way_anova", "PrismSession.run_one_way_anova"],
        "note": "Explicit groups or grouped-table replicate subcolumns; SS/df/MS/F/p/etaSquared; unbalanced group n allowed; zero within variance explicitly rejected.",
    },
    {
        "id": "c05_two_way_anova_balanced_fixed_cells",
        "title": "平衡固定样本双因素方差分析",
        "status": "supported",
        "publicApi": ["two_way_anova", "PrismSession.run_two_way_anova"],
        "note": "Two fixed factors with equal cell replicate count n>=2; SS_A/B/AB/Error/Total, df, MS, F, p, partial eta squared and eta squared; balanced orthogonal decomposition.",
    },
    {
        "id": "c05_multiple_comparisons_bonferroni_holm",
        "title": "多重比较（Bonferroni / Holm）",
        "status": "supported",
        "publicApi": ["multiple_comparisons", "compare_means",
                      "PrismSession.run_multiple_comparisons"],
        "note": "All-pairs family or explicit subset; pooled MSE Student t raw p; Bonferroni and Holm adjusted p; deterministic rank/ties; rejection rule adjustedPValue <= alpha.",
    },
    {
        "id": "c05_f_t_distribution_p_values_and_effect_sizes",
        "title": "F/t 分布 p 值与效应量",
        "status": "supported",
        "publicApi": ["f_survival", "t_two_sided_p"],
        "note": "F upper tail and two-sided Student t via regularized incomplete beta (Lentz continued fraction); eta squared and partial eta squared with documented formulas.",
    },
    {
        "id": "c05_scope_limitations",
        "title": "内部无头固定设计范围限制",
        "status": "limited_degradation",
        "publicApi": None,
        "note": "Only fixed-sample one-way and balanced two-way between-subjects designs, pooled-variance pairwise comparisons with Bonferroni/Holm; no Tukey/Dunnett/Games-Howell/nonparametric/weighted/unbalanced/Type III/repeated-measures/robust methods or automatic assumption tests.",
    },
    {
        "id": "c05_prism_native_models_gui_annotations",
        "title": "原生 Prism/SPSS 完整模型、GUI 图形与标注",
        "status": "unsupported",
        "publicApi": None,
        "note": "No native Prism/SPSS project model, full analysis dialog/options, graph/annotation/table result sheet, interactive comparison brackets, or native project/export writer.",
    },
    {
        "id": "c05_real_prism_desktop_numeric_parity",
        "title": "真实 Prism 桌面方差分析与多重比较数值对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "Not compared against genuine Prism desktop ANOVA or multiple-comparison output; no desktop software launched or installed.",
    },
    {
        "id": "c05_full_dataset_tolerance_and_visual_gui_export_parity",
        "title": "全量数据集容差、GUI/图表/导出与目视验收对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "Not verified on full reference datasets or in desktop GUI/graphs/exports; no GUI interaction or external software acceptance.",
    },
]

C05_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "profileId": "prism-anova-c05-headless",
    "policy": "headless boundary: no Prism/SPSS/desktop GUI launch; no download/install; no real user project/data/config read or write",
    "softwareStatement": "Prism and SPSS desktop software were not downloaded, installed or launched by this card; real Prism/SPSS ANOVA and multiple-comparison numeric parity, full-dataset tolerance and GUI/graphs/annotation/export parity were not compared",
    "nativeFormats": [".pzfx", ".pzf", ".csv", ".xlsx"],
    "features": {
        "oneWayAnovaDesktopParity": False,
        "twoWayAnovaDesktopParity": False,
        "multipleComparisonsDesktopParity": False,
        "fullDatasetTolerance": False,
        "tukeyDunnettGamesHowellMethods": False,
        "unbalancedTypeIIIAnova": False,
        "repeatedMeasuresAnova": False,
        "guiGraphsAnnotationsExport": False,
    },
    "requiredForVerification": "Owner-approved isolated machine with genuine Prism desktop and synthetic fixtures; never download/install/launch from this card.",
    "noLaunchStatement": "This card did not launch, install, download or connect to Prism, SPSS, any GUI toolkit, or any real user project/data file.",
}


def c05_profile_info():
    return copy.deepcopy(C05_PROFILE)


def c05_capability_report():
    counts = {"supported": 0, "limited_degradation": 0,
              "unsupported": 0, "unverified_external": 0}
    for item in C05_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": c05_profile_info(),
        "capabilities": copy.deepcopy(C05_CAPABILITIES),
        "summary": counts,
        "total": len(C05_CAPABILITIES),
        "unsupportedCodes": {
            "c05_prism_native_models_gui_annotations": "unsupported",
            "c05_real_prism_desktop_numeric_parity": "unverified_external",
            "c05_full_dataset_tolerance_and_visual_gui_export_parity": "unverified_external",
        },
        "disclaimer": "C05 supports only internal headless fixed-sample one-way ANOVA, balanced two-way ANOVA, Bonferroni/Holm multiple comparisons, F/t p-values and effect sizes; real Prism/SPSS desktop parity, full-dataset tolerance, GUI/graphs/annotations/export remain unverified or unsupported.",
    }


def c05_unverified_external_report():
    return copy.deepcopy(C05_UNVERIFIED_EXTERNAL)
