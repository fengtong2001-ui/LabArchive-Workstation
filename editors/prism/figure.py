"""C06 Prism multi-panel figure layout, error bars, significance markers and pure-vector SVG.

Internal headless extension for EXT-C06.  Uses only Python standard library modules
and sibling modules: no filesystem, no workers, no GUI, no external software.  All
geometry and SVG output are deterministic pure data; figure records are plain JSON.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from .envelope import canonical_json, sha256_hex

FIGURE_SCHEMA = "prism.figure.v1"
MIN_PANELS = 2
MAX_PANELS = 12
MIN_PANEL_WIDTH = 160.0
MIN_PANEL_HEIGHT = 120.0
DEFAULT_WIDTH = 960.0
DEFAULT_HEIGHT = 520.0
DEFAULT_MARGIN = 16.0
DEFAULT_GAP = 12.0
TITLE_BAND = 28.0
PANEL_MARGIN_LEFT = 48.0
PANEL_MARGIN_RIGHT = 18.0
PANEL_MARGIN_TOP = 26.0
PANEL_MARGIN_BOTTOM = 42.0
POINT_RADIUS = 4.0
ERROR_CAP_HALF = 5.0
BRACKET_TICK = 5.0
BRACKET_GAP = 16.0
BRACKET_STEP = 14.0
MAX_SIGNIFICANCE_LABEL = 32


class FigureError(ValueError):
    def __init__(self, reason, message, details=None, code="validation_failed"):
        self.reason = reason
        self.message = message
        self.details = copy.deepcopy(details) if details is not None else {}
        self.code = code
        super().__init__(message)


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite_number(value, reason="invalid_plot_value", field="value"):
    if not _is_number(value):
        raise FigureError("non_numeric_value", "%s must be a finite number" % field,
                          {"field": field, "value": value})
    f = float(value)
    if not math.isfinite(f):
        raise FigureError("non_finite_value", "%s must be finite" % field,
                          {"field": field, "value": value})
    return f


def _positive_number(value, reason, field):
    if not _is_number(value):
        raise FigureError(reason, "%s must be a positive number" % field,
                          {"field": field, "value": value})
    f = float(value)
    if not math.isfinite(f) or f <= 0.0:
        raise FigureError(reason, "%s must be a positive finite number" % field,
                          {"field": field, "value": value})
    return f


def _text(value, reason, field, max_len, default=None):
    if value is None and default is not None:
        value = default
    if not isinstance(value, str) or not value.strip():
        raise FigureError(reason, "%s must be a non-empty string" % field,
                          {"field": field, "value": value})
    value = value.strip()
    if len(value) > max_len:
        raise FigureError("invalid_%s" % reason.replace("invalid_", ""),
                          "%s is too long" % field,
                          {"field": field, "maxLength": max_len, "length": len(value)})
    return value


def _fmt_num(value):
    value = round(float(value), 6)
    if abs(value) < 0.0000005:
        value = 0.0
    text = ("%.6f" % value).rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


def _xml_escape(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;"))


def _axis_number(value):
    return round(float(value), 10)


def nice_axis(lo, hi, target=5):
    lo = float(lo)
    hi = float(hi)
    if hi <= lo:
        pad = max(abs(lo) * 0.1, 1.0)
        lo -= pad
        hi += pad
    raw = (hi - lo) / float(target)
    exp = math.floor(math.log10(raw))
    base = 10.0 ** exp
    frac = raw / base
    if frac <= 1.0:
        step = base
    elif frac <= 2.0:
        step = 2.0 * base
    elif frac <= 5.0:
        step = 5.0 * base
    else:
        step = 10.0 * base
    start = math.floor(lo / step) * step
    end = math.ceil(hi / step) * step
    if end <= start:
        end = start + step
    span_steps = int(round((end - start) / step))
    if span_steps > 40:
        step *= math.ceil(span_steps / 20.0)
        start = math.floor(lo / step) * step
        end = math.ceil(hi / step) * step
        span_steps = int(round((end - start) / step))
    if span_steps < 1:
        span_steps = 1
    ticks = [_axis_number(start + i * step) for i in range(span_steps + 1)]
    return _axis_number(start), _axis_number(end), ticks


def _make_plot_rect(rect):
    plot_x = rect["x"] + PANEL_MARGIN_LEFT
    plot_y = rect["y"] + PANEL_MARGIN_TOP
    plot_w = rect["width"] - PANEL_MARGIN_LEFT - PANEL_MARGIN_RIGHT
    plot_h = rect["height"] - PANEL_MARGIN_TOP - PANEL_MARGIN_BOTTOM
    if plot_w < 40.0 or plot_h < 30.0:
        raise FigureError("panel_too_small",
                          "panel plot area is too small",
                          {"plotWidth": plot_w, "plotHeight": plot_h,
                           "minPlotWidth": 40.0, "minPlotHeight": 30.0})
    return {"x": plot_x, "y": plot_y, "width": plot_w, "height": plot_h}


def _validate_rect(raw, label="panel"):
    if not isinstance(raw, dict):
        raise FigureError("invalid_panel_rect", "panel rect must be an object",
                          {"panel": label})
    vals = {}
    for key in ("x", "y", "width", "height"):
        if key not in raw:
            raise FigureError("invalid_panel_rect", "panel rect requires x/y/width/height",
                              {"panel": label, "missing": key})
        v = raw[key]
        if not _is_number(v) or not math.isfinite(float(v)):
            raise FigureError("invalid_panel_rect",
                              "panel rect fields must be finite numbers",
                              {"panel": label, "field": key, "value": v})
        vals[key] = float(v)
    if vals["width"] <= 0.0 or vals["height"] <= 0.0:
        raise FigureError("invalid_panel_rect", "panel rect width/height must be positive",
                          {"panel": label, "rect": vals})
    if vals["x"] < 0.0 or vals["y"] < 0.0:
        raise FigureError("panel_out_of_bounds",
                          "panel rect must lie inside the figure bounds",
                          {"panel": label, "rect": vals})
    return vals


def _overlap(a, b):
    dx = min(a["x"] + a["width"], b["x"] + b["width"]) - max(a["x"], b["x"])
    dy = min(a["y"] + a["height"], b["y"] + b["height"]) - max(a["y"], b["y"])
    return dx > 1e-9 and dy > 1e-9


def _resolve_group_source(table, panel, extra):
    def get(key, default=None):
        if key in panel:
            return panel[key]
        if key in extra:
            return extra[key]
        return default

    table_kind = getattr(table, "kind", "column")
    if table_kind != "grouped":
        raise FigureError("invalid_panel_source",
                          "grouped source requested but current table is not grouped",
                          {"tableKind": table_kind})
    groups = getattr(table, "groups", None) or []
    selector = get("groups", get("series"))
    if selector is None:
        selected = list(groups)
    else:
        if isinstance(selector, str):
            selector = [selector]
        if (not isinstance(selector, list) or not selector
                or any(not isinstance(x, str) or not x.strip() for x in selector)):
            raise FigureError("invalid_panel_source",
                              "groups selector must be a non-empty string list",
                              {"selector": selector})
        if len(set(selector)) != len(selector):
            raise FigureError("duplicate_series_selection",
                              "groups selector contains duplicates",
                              {"selector": selector})
        selected = []
        for ref in selector:
            matches = [g for g in groups if g["groupId"] == ref]
            if not matches:
                matches = [g for g in groups if g["name"].casefold() == ref.strip().casefold()]
            if not matches:
                raise FigureError("unknown_series",
                                  "unknown group/series %r" % ref,
                                  {"selector": ref, "tableKind": "grouped"})
            if len(matches) > 1:
                raise FigureError("ambiguous_series",
                                  "ambiguous group reference %r" % ref,
                                  {"selector": ref, "tableKind": "grouped"})
            g = matches[0]
            if g not in selected:
                selected.append(g)
    if not selected:
        raise FigureError("empty_panel_data", "panel source has no groups",
                          {"tableKind": "grouped"})
    points = []
    for gi, group in enumerate(selected, 1):
        values = []
        for sub in group["subcolumns"]:
            sid = sub["subcolumnId"]
            for row in sorted(table.rows):
                if table.cell_state(sid, row) == "value":
                    v = table.cell_value(sid, row)
                    if not _is_number(v):
                        raise FigureError("non_numeric_value",
                                          "plot value must be numeric",
                                          {"groupId": group["groupId"], "subcolumnId": sid,
                                           "row": row, "value": v})
                    vf = float(v)
                    if not math.isfinite(vf):
                        raise FigureError("non_finite_value",
                                          "plot value must be finite",
                                          {"groupId": group["groupId"], "subcolumnId": sid,
                                           "row": row, "value": v})
                    values.append(vf)
        if not values:
            raise FigureError("empty_panel_data",
                              "group has no usable numeric replicate values",
                              {"groupId": group["groupId"], "groupName": group["name"]})
        mean = sum(values) / float(len(values))
        points.append({"pointId": "point-%04d" % gi, "index": gi,
                       "label": group["name"], "value": mean,
                       "samples": values, "sampleCount": len(values),
                       "sourceId": group["groupId"], "replicateCount": len(group["subcolumns"])})
    selector_info = {"kind": "grouped", "groups": [g["groupId"] for g in selected]}
    return points, selector_info, table_kind


def _resolve_column_source(table, panel, extra):
    def get(key, default=None):
        if key in panel:
            return panel[key]
        if key in extra:
            return extra[key]
        return default

    table_kind = getattr(table, "kind", "column")
    if table_kind != "column":
        raise FigureError("invalid_panel_source",
                          "column source requested but current table is not column",
                          {"tableKind": table_kind})
    columns = list(table.columns)
    selector = get("columns", get("series"))
    if selector is None:
        selected = list(columns)
    else:
        if isinstance(selector, str):
            selector = [selector]
        if (not isinstance(selector, list) or not selector
                or any(not isinstance(x, str) or not x.strip() for x in selector)):
            raise FigureError("invalid_panel_source",
                              "columns selector must be a non-empty string list",
                              {"selector": selector})
        if len(set(selector)) != len(selector):
            raise FigureError("duplicate_series_selection",
                              "columns selector contains duplicates",
                              {"selector": selector})
        selected = []
        for ref in selector:
            matches = [c for c in columns if c["id"] == ref]
            if not matches:
                matches = [c for c in columns if c.get("name", c["id"]).casefold() == ref.strip().casefold()]
            if not matches:
                raise FigureError("unknown_series", "unknown column/series %r" % ref,
                                  {"selector": ref, "tableKind": "column"})
            c = matches[0]
            if c not in selected:
                selected.append(c)
    if not selected:
        raise FigureError("empty_panel_data", "panel source has no columns",
                          {"tableKind": "column"})
    points = []
    for ci, col in enumerate(selected, 1):
        cid = col["id"]
        values = []
        for row in sorted(table.rows):
            if table.cell_state(cid, row) == "value":
                v = table.cell_value(cid, row)
                if not _is_number(v):
                    raise FigureError("non_numeric_value", "plot value must be numeric",
                                      {"columnId": cid, "row": row, "value": v})
                vf = float(v)
                if not math.isfinite(vf):
                    raise FigureError("non_finite_value", "plot value must be finite",
                                      {"columnId": cid, "row": row, "value": v})
                values.append(vf)
        if not values:
            raise FigureError("empty_panel_data",
                              "column has no usable numeric values",
                              {"columnId": cid, "columnName": col.get("name", cid)})
        mean = sum(values) / float(len(values))
        points.append({"pointId": "point-%04d" % ci, "index": ci,
                       "label": col.get("name", cid), "value": mean,
                       "samples": values, "sampleCount": len(values),
                       "sourceId": cid})
    selector_info = {"kind": "column", "columns": [p["sourceId"] for p in points]}
    return points, selector_info, table_kind


def _resolve_xy_source(table, panel, extra):
    def get(key, default=None):
        if key in panel:
            return panel[key]
        if key in extra:
            return extra[key]
        return default

    table_kind = getattr(table, "kind", "column")
    if table_kind != "xy":
        raise FigureError("invalid_panel_source",
                          "xy source requested but current table is not xy",
                          {"tableKind": table_kind})
    series_list = list(getattr(table, "y_series", []) or [])
    selector = get("ySeries", get("series"))
    if selector is None:
        selected = list(series_list)
    else:
        if isinstance(selector, str):
            selector = [selector]
        if (not isinstance(selector, list) or not selector
                or any(not isinstance(x, str) or not x.strip() for x in selector)):
            raise FigureError("invalid_panel_source",
                              "ySeries selector must be a non-empty string list",
                              {"selector": selector})
        if len(set(selector)) != len(selector):
            raise FigureError("duplicate_series_selection",
                              "ySeries selector contains duplicates",
                              {"selector": selector})
        selected = []
        for ref in selector:
            matches = [s for s in series_list if s["seriesId"] == ref]
            if not matches:
                matches = [s for s in series_list if s["name"].casefold() == ref.strip().casefold()]
            if not matches:
                raise FigureError("unknown_series", "unknown XY series %r" % ref,
                                  {"selector": ref, "tableKind": "xy"})
            s = matches[0]
            if s not in selected:
                selected.append(s)
    if not selected:
        raise FigureError("empty_panel_data", "panel source has no XY series",
                          {"tableKind": "xy"})
    x_id = table.x_column["columnId"]
    points = []
    for si, series in enumerate(selected, 1):
        sid = series["seriesId"]
        values = []
        for row in sorted(table.rows):
            if (table.cell_state(x_id, row) == "value"
                    and table.cell_state(sid, row) == "value"):
                v = table.cell_value(sid, row)
                if not _is_number(v):
                    raise FigureError("non_numeric_value", "plot value must be numeric",
                                      {"seriesId": sid, "row": row, "value": v})
                vf = float(v)
                if not math.isfinite(vf):
                    raise FigureError("non_finite_value", "plot value must be finite",
                                      {"seriesId": sid, "row": row, "value": v})
                values.append(vf)
        if not values:
            raise FigureError("empty_panel_data",
                              "XY series has no paired usable numeric values",
                              {"seriesId": sid, "seriesName": series["name"]})
        mean = sum(values) / float(len(values))
        points.append({"pointId": "point-%04d" % si, "index": si,
                       "label": series["name"], "value": mean,
                       "samples": values, "sampleCount": len(values),
                       "sourceId": sid})
    selector_info = {"kind": "xy", "ySeries": [p["sourceId"] for p in points]}
    return points, selector_info, table_kind


def _build_panel_base(panel, order, panel_id, rect, plot_rect, table, ctx):
    title = _text(panel.get("title"), "invalid_panel_title", "panel title", 120,
                  default="Panel %d" % order)
    x_label = _text(panel.get("xLabel"), "invalid_axis_label", "xLabel", 80,
                    default="X")
    y_label = _text(panel.get("yLabel"), "invalid_axis_label", "yLabel", 80,
                    default="Y")
    source_raw = panel.get("source")
    extra = source_raw if isinstance(source_raw, dict) else {}
    if isinstance(source_raw, dict):
        source_kind = source_raw.get("kind") or source_raw.get("source")
    elif isinstance(source_raw, str):
        source_kind = source_raw
    elif source_raw is None:
        source_kind = None
    else:
        raise FigureError("invalid_panel_source", "panel source must be a string or object",
                          {"panelId": panel_id})
    if source_kind is None:
        source_kind = "explicit" if ("points" in panel or "points" in extra) else "session"
    if source_kind not in ("session", "explicit"):
        raise FigureError("invalid_panel_source",
                          "panel source must be 'session' or 'explicit'",
                          {"panelId": panel_id, "source": source_kind})

    def get(key, default=None):
        if key in panel:
            return panel[key]
        if key in extra:
            return extra[key]
        return default

    point_errors_raw = []
    if source_kind == "explicit":
        raw_points = get("points")
        if not isinstance(raw_points, list) or not raw_points:
            raise FigureError("empty_panel_data",
                              "explicit panel requires a non-empty points list",
                              {"panelId": panel_id})
        points = []
        seen_pids = set()
        point_errors_raw = []
        for pi, raw in enumerate(raw_points, 1):
            if isinstance(raw, dict):
                if "y" not in raw:
                    raise FigureError("invalid_plot_value",
                                      "explicit point requires y",
                                      {"panelId": panel_id, "index": pi})
                y = _finite_number(raw.get("y"), "invalid_plot_value", "y")
                label = _text(raw.get("label"), "invalid_point_label", "point label",
                              60, default="P%d" % pi)
                pid = raw.get("pointId", "point-%04d" % pi)
                if not isinstance(pid, str) or not pid.strip():
                    raise FigureError("invalid_point_id", "pointId must be non-empty string",
                                      {"panelId": panel_id, "index": pi})
                pid = pid.strip()
                if pid in seen_pids:
                    raise FigureError("duplicate_point_id", "duplicate pointId %r" % pid,
                                      {"panelId": panel_id, "pointId": pid})
                seen_pids.add(pid)
                has_sym = "yerr" in raw
                has_asym = "yerrLow" in raw or "yerrHigh" in raw
                if has_sym and has_asym:
                    raise FigureError("invalid_error_spec",
                                      "point cannot mix yerr and yerrLow/yerrHigh",
                                      {"panelId": panel_id, "pointId": pid})
                if has_sym:
                    point_errors_raw.append({"kind": "symmetric", "value": raw.get("yerr"),
                                             "pointId": pid})
                elif has_asym:
                    if "yerrLow" not in raw or "yerrHigh" not in raw:
                        raise FigureError("invalid_error_spec",
                                          "point requires both yerrLow and yerrHigh",
                                          {"panelId": panel_id, "pointId": pid})
                    point_errors_raw.append({"kind": "asymmetric",
                                             "low": raw.get("yerrLow"),
                                             "high": raw.get("yerrHigh"),
                                             "pointId": pid})
                else:
                    point_errors_raw.append(None)
            elif _is_number(raw):
                y = _finite_number(raw, "invalid_plot_value", "y")
                label = "P%d" % pi
                pid = "point-%04d" % pi
                if pid in seen_pids:
                    raise FigureError("duplicate_point_id", "duplicate pointId", {"panelId": panel_id})
                seen_pids.add(pid)
                point_errors_raw.append(None)
            else:
                raise FigureError("invalid_plot_value",
                                  "explicit point must be a number or object with y",
                                  {"panelId": panel_id, "index": pi})
            points.append({"pointId": pid, "index": pi, "label": label,
                           "value": y, "samples": [y], "sampleCount": 1,
                           "sourceId": None})
        point_errors_present = [e for e in point_errors_raw if e is not None]
        panel_eb = get("errorBars", get("error_bars"))
        if point_errors_present and panel_eb is not None:
            raise FigureError("ambiguous_error_definition",
                              "use either panel errorBars or per-point error fields, not both",
                              {"panelId": panel_id})
        if point_errors_present:
            if len(point_errors_present) != len(points):
                raise FigureError("error_definition_mismatch",
                                  "either every point or no point must define an error",
                                  {"panelId": panel_id,
                                   "withError": len(point_errors_present),
                                   "pointCount": len(points)})
            kinds = set(e["kind"] for e in point_errors_present)
            if len(kinds) != 1:
                raise FigureError("error_definition_mismatch",
                                  "all points must use the same error definition",
                                  {"panelId": panel_id})
            if "symmetric" in kinds:
                error_spec = {"kind": "symmetric",
                              "yerr": [e["value"] for e in point_errors_present]}
            else:
                error_spec = {"kind": "asymmetric",
                              "yerrLow": [e["low"] for e in point_errors_present],
                              "yerrHigh": [e["high"] for e in point_errors_present]}
        else:
            error_spec = copy.deepcopy(panel_eb)
        basic = {"points": points, "label": "explicit"}
        data_digest = "sha256:" + sha256_hex(canonical_json(basic))
        source = {"kind": "explicit", "sessionId": ctx.get("sessionId"),
                  "documentVersion": ctx.get("documentVersion"),
                  "inputDigest": ctx.get("inputDigest"),
                  "tableId": None, "tableKind": None,
                  "selector": None, "dataDigest": data_digest}
    else:
        if table is None:
            raise FigureError("invalid_panel_source", "session table is unavailable",
                              {"panelId": panel_id})
        table_kind = getattr(table, "kind", "column")
        if table_kind == "grouped":
            points, selector_info, table_kind = _resolve_group_source(table, panel, extra)
        elif table_kind == "xy":
            points, selector_info, table_kind = _resolve_xy_source(table, panel, extra)
        else:
            points, selector_info, table_kind = _resolve_column_source(table, panel, extra)
        basic = {"points": [{"pointId": p["pointId"], "label": p["label"],
                             "value": p["value"], "samples": p["samples"],
                             "sourceId": p["sourceId"]} for p in points],
                 "selectors": selector_info}
        data_digest = "sha256:" + sha256_hex(canonical_json(basic))
        source = {"kind": "session", "sessionId": ctx.get("sessionId"),
                  "tableId": ctx.get("tableId"), "tableKind": table_kind,
                  "documentVersion": ctx.get("documentVersion"),
                  "inputDigest": ctx.get("inputDigest"),
                  "selector": selector_info, "dataDigest": data_digest}
        error_spec = copy.deepcopy(get("errorBars", get("error_bars")))

    significance = get("significance", get("markers", []))
    if significance is None:
        significance = []
    if not isinstance(significance, list):
        raise FigureError("invalid_significance_spec",
                          "significance must be a list",
                          {"panelId": panel_id})
    y_range = get("yRange", get("y_range"))
    base = {"panelId": panel_id, "order": order, "title": title,
            "xLabel": x_label, "yLabel": y_label, "rect": copy.deepcopy(rect),
            "plotRect": copy.deepcopy(plot_rect), "source": source,
            "points": points, "panelErrorSpec": error_spec,
            "significanceSpec": copy.deepcopy(significance),
            "yRangeSpec": copy.deepcopy(y_range)}
    return base


def _validate_error_value(value, field, index, panel_id):
    if not _is_number(value):
        raise FigureError("invalid_error_value",
                          "error value must be a non-negative finite number",
                          {"panelId": panel_id, "field": field, "index": index,
                           "value": value})
    f = float(value)
    if not math.isfinite(f):
        raise FigureError("non_finite_value", "error value must be finite",
                          {"panelId": panel_id, "field": field, "index": index,
                           "value": value})
    if f < 0.0:
        raise FigureError("invalid_error_value", "error value must be non-negative",
                          {"panelId": panel_id, "field": field, "index": index,
                           "value": value})
    return f


def _resolve_errors(panel_id, points, error_spec, source):
    n = len(points)
    if error_spec is None:
        error_spec = {"kind": "none"}
    if not isinstance(error_spec, dict):
        raise FigureError("invalid_error_spec", "errorBars must be an object",
                          {"panelId": panel_id, "errorBars": error_spec})
    kind = error_spec.get("kind")
    if kind is None:
        raise FigureError("invalid_error_spec", "errorBars requires kind",
                          {"panelId": panel_id})
    low = [0.0] * n
    high = [0.0] * n
    spec_norm = {"kind": kind}
    formula = None
    definition = {"kind": kind}
    if kind == "none":
        spec_norm = {"kind": "none"}
        definition = {"kind": "none", "formula": None}
    elif kind == "symmetric":
        arr = error_spec.get("yerr", error_spec.get("values"))
        if not isinstance(arr, list):
            raise FigureError("error_count_mismatch",
                              "symmetric errorBars requires yerr/values list",
                              {"panelId": panel_id, "expected": n})
        if len(arr) != n:
            raise FigureError("error_count_mismatch",
                              "symmetric error count must match points",
                              {"panelId": panel_id, "expected": n, "actual": len(arr)})
        vals = [_validate_error_value(v, "yerr", i + 1, panel_id)
                for i, v in enumerate(arr)]
        low = list(vals)
        high = list(vals)
        spec_norm = {"kind": "symmetric", "yerr": list(vals)}
        formula = "yerrLow = yerrHigh = yerr (per point)"
        definition = {"kind": "symmetric", "formula": formula, "count": n,
                      "pairing": "one error pair per point"}
    elif kind == "asymmetric":
        lows = error_spec.get("yerrLow")
        highs = error_spec.get("yerrHigh")
        if not isinstance(lows, list) or not isinstance(highs, list):
            raise FigureError("error_count_mismatch",
                              "asymmetric errorBars requires yerrLow and yerrHigh lists",
                              {"panelId": panel_id, "expected": n})
        if len(lows) != n or len(highs) != n:
            raise FigureError("error_count_mismatch",
                              "asymmetric error counts must match points",
                              {"panelId": panel_id, "expected": n,
                               "yerrLowCount": len(lows), "yerrHighCount": len(highs)})
        low = [_validate_error_value(v, "yerrLow", i + 1, panel_id)
               for i, v in enumerate(lows)]
        high = [_validate_error_value(v, "yerrHigh", i + 1, panel_id)
                for i, v in enumerate(highs)]
        spec_norm = {"kind": "asymmetric", "yerrLow": list(low), "yerrHigh": list(high)}
        formula = "yerrLow and yerrHigh explicit; top = y + yerrHigh, bottom = y - yerrLow"
        definition = {"kind": "asymmetric", "formula": formula, "count": n,
                      "pairing": "one low/high pair per point"}
    elif kind in ("sd", "sem"):
        if source.get("kind") != "session" or source.get("tableKind") != "grouped":
            raise FigureError("error_requires_grouped_replicates",
                              "sd/sem error bars require Grouped replicate subcolumns",
                              {"panelId": panel_id, "kind": kind,
                               "sourceKind": source.get("kind"),
                               "tableKind": source.get("tableKind")})
        ns = []
        for i, p in enumerate(points):
            samples = p.get("samples") or []
            count = len(samples)
            if count < 2:
                raise FigureError("insufficient_replicate_values",
                                  "sd/sem requires at least two usable replicate values per group",
                                  {"panelId": panel_id, "pointId": p["pointId"],
                                   "n": count, "kind": kind})
            mean = sum(samples) / float(count)
            variance = sum((v - mean) ** 2 for v in samples) / float(count - 1)
            sd = math.sqrt(max(0.0, variance))
            err = sd if kind == "sd" else sd / math.sqrt(float(count))
            if not math.isfinite(err):
                raise FigureError("non_finite_value",
                                  "computed error must be finite",
                                  {"panelId": panel_id, "pointId": p["pointId"]})
            low[i] = high[i] = float(err)
            ns.append(count)
        spec_norm = {"kind": kind}
        if kind == "sd":
            formula = "sample_sd = sqrt(sum((x - mean)^2) / (n - 1)); yerrLow = yerrHigh = sample_sd"
            definition = {"kind": "sd", "formula": formula, "denominator": "n-1",
                          "nByPoint": ns,
                          "pairing": "one computed sd per group point"}
        else:
            formula = "sample_sd = sqrt(sum((x - mean)^2) / (n - 1)); sem = sample_sd / sqrt(n); yerrLow = yerrHigh = sem"
            definition = {"kind": "sem", "formula": formula,
                          "denominator": "n-1 for sample_sd, sqrt(n) for sem",
                          "nByPoint": ns,
                          "pairing": "one computed sem per group point"}
    else:
        raise FigureError("unknown_error_kind",
                          "unsupported error kind %r" % (kind,),
                          {"panelId": panel_id, "kind": kind,
                           "supported": ["none", "symmetric", "asymmetric", "sd", "sem"]})
    values = []
    for i, p in enumerate(points):
        lo = float(low[i])
        hi = float(high[i])
        top = p["value"] + hi
        bottom = p["value"] - lo
        if not (math.isfinite(top) and math.isfinite(bottom)):
            raise FigureError("non_finite_value",
                              "error endpoints must be finite",
                              {"panelId": panel_id, "pointId": p["pointId"]})
        values.append({"pointId": p["pointId"], "yerrLow": lo, "yerrHigh": hi})
    record = {"kind": kind, "spec": copy.deepcopy(spec_norm), "formula": formula,
              "definition": copy.deepcopy(definition), "values": values}
    return record, spec_norm, low, high


def _resolve_point_ref(panel_id, points, ref, side, marker_index):
    if isinstance(ref, bool):
        raise FigureError("invalid_significance_spec",
                          "significance reference must be point id/label/x index",
                          {"panelId": panel_id, "markerIndex": marker_index, "side": side})
    if isinstance(ref, int):
        if 1 <= ref <= len(points):
            return points[ref - 1]
        raise FigureError("significance_reference_out_of_range",
                          "significance x index is out of range",
                          {"panelId": panel_id, "markerIndex": marker_index,
                           "side": side, "index": ref, "pointCount": len(points)})
    if isinstance(ref, str) and ref.strip():
        ref = ref.strip()
        matches = [p for p in points if p["pointId"] == ref]
        if not matches:
            matches = [p for p in points if p.get("sourceId") == ref]
        if not matches:
            matches = [p for p in points if p["label"] == ref]
        if len(matches) == 1:
            return matches[0]
        if not matches:
            raise FigureError("unknown_significance_reference",
                              "unknown significance reference %r" % ref,
                              {"panelId": panel_id, "markerIndex": marker_index,
                               "side": side, "reference": ref})
        raise FigureError("ambiguous_significance_reference",
                          "ambiguous significance label reference %r" % ref,
                          {"panelId": panel_id, "markerIndex": marker_index,
                           "side": side, "reference": ref})
    raise FigureError("invalid_significance_spec",
                      "significance reference must be point id/label/x index",
                      {"panelId": panel_id, "markerIndex": marker_index, "side": side,
                       "reference": ref})


def _resolve_significance(panel_id, points, significance_spec):
    if significance_spec is None:
        return []
    if not isinstance(significance_spec, list):
        raise FigureError("invalid_significance_spec",
                          "significance must be a list of marker objects",
                          {"panelId": panel_id})
    resolved = []
    seen_ids = set()
    for mi, raw in enumerate(significance_spec, 1):
        if not isinstance(raw, dict):
            raise FigureError("invalid_significance_spec",
                              "each significance marker must be an object",
                              {"panelId": panel_id, "markerIndex": mi})
        if "left" not in raw or "right" not in raw or "label" not in raw:
            raise FigureError("invalid_significance_spec",
                              "significance marker requires left, right and label",
                              {"panelId": panel_id, "markerIndex": mi})
        left = _resolve_point_ref(panel_id, points, raw.get("left"), "left", mi)
        right = _resolve_point_ref(panel_id, points, raw.get("right"), "right", mi)
        if left["index"] >= right["index"]:
            raise FigureError("invalid_significance_span",
                              "significance left reference must precede right reference",
                              {"panelId": panel_id, "markerIndex": mi,
                               "leftIndex": left["index"], "rightIndex": right["index"]})
        label = raw.get("label")
        if not isinstance(label, str) or not label.strip():
            raise FigureError("empty_significance_label",
                              "significance label must be a non-empty string",
                              {"panelId": panel_id, "markerIndex": mi})
        label = label.strip()
        if len(label) > MAX_SIGNIFICANCE_LABEL:
            raise FigureError("significance_label_too_long",
                              "significance label exceeds %d characters" % MAX_SIGNIFICANCE_LABEL,
                              {"panelId": panel_id, "markerIndex": mi,
                               "length": len(label), "maxLength": MAX_SIGNIFICANCE_LABEL})
        marker_id = raw.get("markerId", "sig-%04d" % mi)
        if not isinstance(marker_id, str) or not marker_id.strip():
            raise FigureError("invalid_significance_spec",
                              "markerId must be a non-empty string",
                              {"panelId": panel_id, "markerIndex": mi})
        marker_id = marker_id.strip()
        if marker_id in seen_ids:
            raise FigureError("duplicate_significance_id",
                              "duplicate significance markerId %r" % marker_id,
                              {"panelId": panel_id, "markerId": marker_id})
        seen_ids.add(marker_id)
        resolved.append({"markerId": marker_id, "leftPoint": left,
                         "rightPoint": right, "label": label})
    return resolved


def _finalize_panel(base, error_spec, significance_spec, y_range_spec):
    panel_id = base["panelId"]
    points_basic = base["points"]
    rect = base["rect"]
    plot_rect = base["plotRect"]
    source = base["source"]
    error_record, error_spec_norm, lows, highs = _resolve_errors(
        panel_id, points_basic, error_spec, source)
    resolved_sig = _resolve_significance(panel_id, points_basic, significance_spec)
    data_lows = [p["value"] - lows[i] for i, p in enumerate(points_basic)]
    data_highs = [p["value"] + highs[i] for i, p in enumerate(points_basic)]
    data_min = min(data_lows)
    data_max = max(data_highs)
    if len(resolved_sig) > 0:
        span0 = data_max - data_min
        if span0 <= 0.0:
            span0 = max(abs(data_max) * 0.1, 1.0)
        axis_low = data_min
        axis_high = data_max + span0 * 0.12 * (len(resolved_sig) + 1)
    else:
        axis_low = data_min
        axis_high = data_max
    if y_range_spec is not None:
        if (not isinstance(y_range_spec, list) or len(y_range_spec) != 2
                or not all(_is_number(v) for v in y_range_spec)):
            raise FigureError("invalid_y_range", "yRange must be [min, max] numbers",
                              {"panelId": panel_id, "yRange": y_range_spec})
        y_lo, y_hi = float(y_range_spec[0]), float(y_range_spec[1])
        if not (math.isfinite(y_lo) and math.isfinite(y_hi)) or y_hi <= y_lo:
            raise FigureError("invalid_y_range", "yRange must be finite with min < max",
                              {"panelId": panel_id, "yRange": y_range_spec})
        if y_lo > data_min + 1e-9 or y_hi < data_max - 1e-9:
            raise FigureError("y_range_does_not_cover_data",
                              "yRange must cover all point values and error endpoints",
                              {"panelId": panel_id, "yRange": [y_lo, y_hi],
                               "dataMin": data_min, "dataMax": data_max})
        y_min, y_max = y_lo, y_hi
        ticks = [_axis_number(y_lo + (y_hi - y_lo) * i / 4.0) for i in range(5)]
        ticks[-1] = _axis_number(y_hi)
        axis_mode = "explicit"
    else:
        y_min, y_max, ticks = nice_axis(axis_low, axis_high, 5)
        axis_mode = "auto"
    if not (math.isfinite(y_min) and math.isfinite(y_max)) or y_max <= y_min:
        raise FigureError("invalid_axis_range", "computed y axis range is invalid",
                          {"panelId": panel_id, "yMin": y_min, "yMax": y_max})
    n = len(points_basic)
    x_min = 0.5
    x_max = float(n) + 0.5

    def x_px(index):
        return plot_rect["x"] + (float(index) - 0.5) / float(n) * plot_rect["width"]

    def y_px(value):
        return plot_rect["y"] + (y_max - float(value)) / (y_max - y_min) * plot_rect["height"]

    points_out = []
    for i, p in enumerate(points_basic):
        xp = x_px(p["index"])
        yp = y_px(p["value"])
        lo = float(lows[i])
        hi = float(highs[i])
        top_val = p["value"] + hi
        bot_val = p["value"] - lo
        top_px = y_px(top_val)
        bot_px = y_px(bot_val)
        point = {
            "pointId": p["pointId"], "index": p["index"], "label": p["label"],
            "value": p["value"], "sampleCount": p["sampleCount"],
            "samples": copy.deepcopy(p["samples"]), "sourceId": p.get("sourceId"),
            "xPx": xp, "yPx": yp,
            "errorLow": lo, "errorHigh": hi,
            "errorBar": {"topValue": top_val, "bottomValue": bot_val,
                         "topPx": top_px, "bottomPx": bot_px,
                         "capHalfPx": ERROR_CAP_HALF,
                         "capLeftPx": xp - ERROR_CAP_HALF,
                         "capRightPx": xp + ERROR_CAP_HALF},
        }
        points_out.append(point)
    x_ticks = [{"index": p["index"], "label": p["label"], "xPx": x_px(p["index"])}
               for p in points_out]
    y_ticks_px = [{"value": t, "yPx": y_px(t)} for t in ticks]
    markers_out = []
    if resolved_sig:
        min_top = min(p["errorBar"]["topPx"] for p in points_out)
        for k, marker in enumerate(resolved_sig):
            left = marker["leftPoint"]
            right = marker["rightPoint"]
            left_x = x_px(left["index"])
            right_x = x_px(right["index"])
            bracket_y = min_top - BRACKET_GAP - BRACKET_STEP * k
            if bracket_y < plot_rect["y"] + 8.0:
                bracket_y = plot_rect["y"] + 8.0
            tick_bottom = min(plot_rect["y"] + plot_rect["height"], bracket_y + BRACKET_TICK)
            label_x = (left_x + right_x) / 2.0
            label_y = max(plot_rect["y"] + 4.0, bracket_y - 4.0)
            markers_out.append({
                "markerId": marker["markerId"],
                "leftPointId": left["pointId"], "rightPointId": right["pointId"],
                "leftIndex": left["index"], "rightIndex": right["index"],
                "span": right["index"] - left["index"], "label": marker["label"],
                "leftXPx": left_x, "rightXPx": right_x,
                "bracketYPx": bracket_y, "tickBottomYPx": tick_bottom,
                "labelXPx": label_x, "labelYPx": label_y,
            })
    record = {
        "panelId": panel_id, "order": base["order"], "title": base["title"],
        "xLabel": base["xLabel"], "yLabel": base["yLabel"],
        "rect": copy.deepcopy(rect), "plotRect": copy.deepcopy(plot_rect),
        "source": copy.deepcopy(source),
        "points": points_out,
        "axis": {"mode": axis_mode, "xMin": x_min, "xMax": x_max,
                 "yMin": y_min, "yMax": y_max, "yTicks": list(ticks),
                 "yTicksPx": y_ticks_px, "xTicks": x_ticks},
        "errorBars": {"kind": error_record["kind"], "spec": copy.deepcopy(error_spec_norm),
                      "formula": error_record["formula"],
                      "definition": copy.deepcopy(error_record["definition"]),
                      "values": error_record["values"]},
        "significanceMarkers": markers_out,
        "yRangeSpec": copy.deepcopy(y_range_spec),
    }
    return record


def _build_layout(panels, width, height, title, rows, cols, margin, gap):
    n = len(panels)
    explicit_flags = []
    pids = []
    for idx, panel in enumerate(panels, 1):
        if not isinstance(panel, dict):
            raise FigureError("invalid_panel_spec",
                              "each panel must be an object",
                              {"index": idx})
        pid = panel.get("panelId", panel.get("id"))
        if pid is None:
            pid = "panel-%04d" % idx
        else:
            if not isinstance(pid, str) or not pid.strip():
                raise FigureError("invalid_panel_id", "panelId must be non-empty string",
                                  {"index": idx, "panelId": pid})
            pid = pid.strip()
            if len(pid) > 64:
                raise FigureError("invalid_panel_id", "panelId is too long",
                                  {"index": idx, "length": len(pid)})
        if pid in pids:
            raise FigureError("duplicate_panel_id", "duplicate panelId %r" % pid,
                              {"panelId": pid})
        pids.append(pid)
        has_any = any(k in panel for k in ("rect", "x", "y", "width", "height"))
        explicit_flags.append(has_any)
    any_explicit = any(explicit_flags)
    if any_explicit and not all(explicit_flags):
        raise FigureError("mixed_panel_rects",
                          "either every panel has explicit rect or none",
                          {"panelsWithRect": [pids[i] for i, f in enumerate(explicit_flags) if f]})
    rects = []
    grid_info = None
    if any_explicit:
        layout_mode = "explicit"
        for i, panel in enumerate(panels):
            pid = pids[i]
            if "rect" in panel:
                raw = panel.get("rect")
            else:
                raw = {"x": panel.get("x"), "y": panel.get("y"),
                       "width": panel.get("width"), "height": panel.get("height")}
            rect = _validate_rect(raw, pid)
            if rect["width"] < MIN_PANEL_WIDTH or rect["height"] < MIN_PANEL_HEIGHT:
                raise FigureError("panel_too_small",
                                  "panel rect is smaller than minimum size",
                                  {"panelId": pid, "rect": rect,
                                   "minWidth": MIN_PANEL_WIDTH,
                                   "minHeight": MIN_PANEL_HEIGHT})
            if (rect["x"] + rect["width"] > width + 1e-9
                    or rect["y"] + rect["height"] > height + 1e-9):
                raise FigureError("panel_out_of_bounds",
                                  "panel rect must lie inside figure bounds",
                                  {"panelId": pid, "rect": rect,
                                   "figureWidth": width, "figureHeight": height})
            rects.append(rect)
        for i in range(n):
            for j in range(i + 1, n):
                if _overlap(rects[i], rects[j]):
                    raise FigureError("panel_overlap",
                                      "panel rects must not overlap",
                                      {"panels": [pids[i], pids[j]],
                                       "rects": [rects[i], rects[j]]})
    else:
        layout_mode = "grid"
        if rows is not None and (not isinstance(rows, int) or isinstance(rows, bool) or rows < 1):
            raise FigureError("invalid_grid_dimensions", "rows must be a positive integer",
                              {"rows": rows})
        if cols is not None and (not isinstance(cols, int) or isinstance(cols, bool) or cols < 1):
            raise FigureError("invalid_grid_dimensions", "cols must be a positive integer",
                              {"cols": cols})
        if rows is None and cols is None:
            cols = int(math.ceil(math.sqrt(n)))
            rows = int(math.ceil(n / float(cols)))
        elif rows is None:
            rows = int(math.ceil(n / float(cols)))
        elif cols is None:
            cols = int(math.ceil(n / float(rows)))
        if rows * cols < n:
            raise FigureError("invalid_grid_dimensions",
                              "rows * cols must be at least the panel count",
                              {"rows": rows, "cols": cols, "panelCount": n})
        if rows > 12 or cols > 12:
            raise FigureError("invalid_grid_dimensions", "grid dimensions are too large",
                              {"rows": rows, "cols": cols})
        if not _is_number(margin) or not math.isfinite(float(margin)) or float(margin) < 0:
            raise FigureError("invalid_figure_size", "margin must be a non-negative number",
                              {"margin": margin})
        if not _is_number(gap) or not math.isfinite(float(gap)) or float(gap) < 0:
            raise FigureError("invalid_figure_size", "gap must be a non-negative number",
                              {"gap": gap})
        title_band = TITLE_BAND if title else 0.0
        avail_w = width - 2.0 * float(margin) - float(gap) * (cols - 1)
        avail_h = height - 2.0 * float(margin) - title_band - float(gap) * (rows - 1)
        if avail_w <= 0 or avail_h <= 0:
            raise FigureError("panel_too_small", "figure is too small for grid panels",
                              {"width": width, "height": height, "rows": rows,
                               "cols": cols})
        cell_w = avail_w / float(cols)
        cell_h = avail_h / float(rows)
        if cell_w < MIN_PANEL_WIDTH or cell_h < MIN_PANEL_HEIGHT:
            raise FigureError("panel_too_small",
                              "grid panel cells are smaller than minimum size",
                              {"cellWidth": cell_w, "cellHeight": cell_h,
                               "minWidth": MIN_PANEL_WIDTH, "minHeight": MIN_PANEL_HEIGHT})
        for i in range(n):
            r = i // cols
            c = i % cols
            rects.append({"x": float(margin) + c * (cell_w + float(gap)),
                          "y": float(margin) + title_band + r * (cell_h + float(gap)),
                          "width": cell_w, "height": cell_h})
        grid_info = {"rows": rows, "cols": cols, "margin": float(margin),
                     "gap": float(gap),
                     "titleBand": title_band, "cellWidth": cell_w, "cellHeight": cell_h}
    plot_rects = [_make_plot_rect(r) for r in rects]
    return pids, layout_mode, rects, plot_rects, grid_info


def build_figure(panels, table, context, width=DEFAULT_WIDTH, height=DEFAULT_HEIGHT,
                 title="Figure", rows=None, cols=None, margin=DEFAULT_MARGIN,
                 gap=DEFAULT_GAP, figure_id=None, revision=1):
    if not isinstance(panels, list) or len(panels) < MIN_PANELS or len(panels) > MAX_PANELS:
        raise FigureError("invalid_panel_count",
                          "figure requires between %d and %d panels" % (MIN_PANELS, MAX_PANELS),
                          {"count": len(panels) if isinstance(panels, list) else None,
                           "min": MIN_PANELS, "max": MAX_PANELS})
    width = _positive_number(width, "invalid_figure_size", "width")
    height = _positive_number(height, "invalid_figure_size", "height")
    if width < 240.0 or height < 160.0:
        raise FigureError("invalid_figure_size",
                          "figure width/height is too small",
                          {"width": width, "height": height,
                           "minWidth": 240.0, "minHeight": 160.0})
    if width > 5000.0 or height > 5000.0:
        raise FigureError("invalid_figure_size", "figure width/height is too large",
                          {"width": width, "height": height, "max": 5000.0})
    title_clean = _text(title, "invalid_figure_title", "title", 200, default="Figure")
    if figure_id is None:
        fid = "figure-0001"
    else:
        if not isinstance(figure_id, str) or not figure_id.strip() or len(figure_id.strip()) > 64:
            raise FigureError("invalid_figure_id", "figureId must be a non-empty short string",
                              {"figureId": figure_id})
        fid = figure_id.strip()
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        raise FigureError("invalid_figure_revision", "figure revision must be a positive integer",
                          {"revision": revision})
    pids, layout_mode, rects, plot_rects, grid_info = _build_layout(
        panels, width, height, title_clean, rows, cols, margin, gap)
    ctx = dict(context or {})
    ctx["documentVersion"] = ctx.get("documentVersion", "r1")
    ctx["inputDigest"] = ctx.get("inputDigest")
    panel_records = []
    for i, panel in enumerate(panels):
        base = _build_panel_base(panel, i + 1, pids[i], rects[i], plot_rects[i],
                                 table, ctx)
        panel_records.append(_finalize_panel(
            base, base["panelErrorSpec"], base["significanceSpec"], base["yRangeSpec"]))
    has_session = any(p["source"]["kind"] == "session" for p in panel_records)
    record = {
        "schema": FIGURE_SCHEMA,
        "figureId": fid,
        "revision": revision,
        "figureRevision": "f%d" % revision,
        "title": title_clean,
        "width": width,
        "height": height,
        "layoutMode": layout_mode,
        "grid": copy.deepcopy(grid_info),
        "panels": panel_records,
        "sourceBindings": {
            "sessionId": ctx.get("sessionId"),
            "documentVersion": ctx.get("documentVersion"),
            "inputDigest": ctx.get("inputDigest"),
            "tableId": ctx.get("tableId"),
            "tableKind": ctx.get("tableKind"),
            "hasSessionPanels": has_session,
            "hasExplicitPanels": any(p["source"]["kind"] == "explicit" for p in panel_records),
        },
        "errorDefinitions": [
            {"panelId": p["panelId"], "kind": p["errorBars"]["kind"],
             "formula": p["errorBars"]["formula"],
             "definition": copy.deepcopy(p["errorBars"]["definition"])}
            for p in panel_records
        ],
        "significanceCount": sum(len(p["significanceMarkers"]) for p in panel_records),
        "capabilities": {
            "profileId": "prism-c06-headless",
            "internalHeadlessOnly": True,
            "realPrismVerified": False,
        },
    }
    return record


def _find_panel(record, panel_id):
    if not isinstance(record, dict) or record.get("schema") != FIGURE_SCHEMA:
        raise FigureError("invalid_figure_record", "invalid figure record")
    for i, panel in enumerate(record.get("panels", [])):
        if panel.get("panelId") == panel_id:
            return i, copy.deepcopy(panel)
    raise FigureError("unknown_panel", "unknown panelId %r" % (panel_id,),
                      {"panelId": panel_id,
                       "available": [p.get("panelId") for p in record.get("panels", [])]})


def _refresh_figure_defs(record):
    record["errorDefinitions"] = [
        {"panelId": p["panelId"], "kind": p["errorBars"]["kind"],
         "formula": p["errorBars"]["formula"],
         "definition": copy.deepcopy(p["errorBars"]["definition"])}
        for p in record["panels"]
    ]
    record["significanceCount"] = sum(len(p["significanceMarkers"]) for p in record["panels"])
    return record


def _rebuild_panel_from_record(record, idx, new_error_spec="KEEP", new_significance="KEEP"):
    old = record["panels"][idx]
    points_basic = []
    for p in old["points"]:
        points_basic.append({
            "pointId": p["pointId"], "index": p["index"], "label": p["label"],
            "value": p["value"], "samples": copy.deepcopy(p.get("samples", [])),
            "sampleCount": p.get("sampleCount", len(p.get("samples", []))),
            "sourceId": p.get("sourceId"),
        })
    base = {
        "panelId": old["panelId"], "order": old["order"], "title": old["title"],
        "xLabel": old["xLabel"], "yLabel": old["yLabel"],
        "rect": copy.deepcopy(old["rect"]), "plotRect": copy.deepcopy(old["plotRect"]),
        "source": copy.deepcopy(old["source"]), "points": points_basic,
    }
    spec = old["errorBars"]["spec"] if new_error_spec == "KEEP" else new_error_spec
    if new_significance == "KEEP":
        sig = [{"left": m["leftPointId"], "right": m["rightPointId"],
                "label": m["label"], "markerId": m["markerId"]}
               for m in old["significanceMarkers"]]
    else:
        sig = new_significance
    return _finalize_panel(base, copy.deepcopy(spec), copy.deepcopy(sig),
                           copy.deepcopy(old.get("yRangeSpec")))


def update_figure_title(record, title):
    title_clean = _text(title, "invalid_figure_title", "title", 200)
    new_record = copy.deepcopy(record)
    new_record["title"] = title_clean
    return new_record


def update_panel_significance(record, panel_id, significance):
    idx, _panel = _find_panel(record, panel_id)
    new_record = copy.deepcopy(record)
    new_panel = _rebuild_panel_from_record(new_record, idx,
                                           new_error_spec="KEEP",
                                           new_significance=significance)
    new_record["panels"][idx] = new_panel
    return _refresh_figure_defs(new_record)


def update_panel_error_bars(record, panel_id, error_bars):
    idx, _panel = _find_panel(record, panel_id)
    new_record = copy.deepcopy(record)
    new_panel = _rebuild_panel_from_record(new_record, idx,
                                           new_error_spec=error_bars,
                                           new_significance="KEEP")
    new_record["panels"][idx] = new_panel
    return _refresh_figure_defs(new_record)


def validate_figure_record(record):
    if not isinstance(record, dict) or record.get("schema") != FIGURE_SCHEMA:
        raise ValueError("invalid figure snapshot schema")
    if not isinstance(record.get("panels"), list) or not isinstance(record.get("figureId"), str):
        raise ValueError("invalid figure snapshot structure")
    return copy.deepcopy(record)


def _join_unique(values):
    seen = []
    for v in values:
        if v not in seen:
            seen.append(v)
    return ",".join(seen) if seen else "none"


def export_figure_svg(record, width=None):
    if not isinstance(record, dict) or record.get("schema") != FIGURE_SCHEMA:
        raise FigureError("invalid_figure_record", "figure record is missing or invalid")
    base_w = float(record["width"])
    base_h = float(record["height"])
    if width is None:
        export_w = base_w
    else:
        if not _is_number(width):
            raise FigureError("invalid_export_width",
                              "export width must be a positive finite number",
                              {"width": width})
        export_w = float(width)
        if not math.isfinite(export_w) or export_w <= 0.0:
            raise FigureError("invalid_export_width",
                              "export width must be a positive finite number",
                              {"width": width})
    scale = export_w / base_w
    export_h = base_h * scale

    def ns(value):
        return _fmt_num(float(value) * scale)

    meta = {
        "figureId": record.get("figureId"),
        "figureRevision": record.get("figureRevision"),
        "title": record.get("title"),
        "layoutMode": record.get("layoutMode"),
        "baseWidth": base_w, "baseHeight": base_h,
        "exportWidth": export_w, "exportHeight": export_h, "scale": scale,
        "sourceBindings": copy.deepcopy(record.get("sourceBindings")),
        "errorDefinitions": copy.deepcopy(record.get("errorDefinitions")),
        "panels": [
            {
                "panelId": p["panelId"], "title": p["title"],
                "xLabel": p["xLabel"], "yLabel": p["yLabel"],
                "sourceKind": p["source"].get("kind"),
                "sourceTableKind": p["source"].get("tableKind"),
                "sourceDocumentVersion": p["source"].get("documentVersion"),
                "sourceInputDigest": p["source"].get("inputDigest"),
                "sourceDataDigest": p["source"].get("dataDigest"),
                "errorKind": p["errorBars"]["kind"],
                "errorFormula": p["errorBars"]["formula"],
                "errorDefinition": copy.deepcopy(p["errorBars"]["definition"]),
                "axis": {"mode": p["axis"]["mode"], "yMin": p["axis"]["yMin"],
                         "yMax": p["axis"]["yMax"], "yTicks": list(p["axis"]["yTicks"])},
                "significance": [
                    {"markerId": m["markerId"], "label": m["label"],
                     "leftPointId": m["leftPointId"],
                     "rightPointId": m["rightPointId"],
                     "span": m["span"]}
                    for m in p["significanceMarkers"]
                ],
            }
            for p in record["panels"]
        ],
        "capabilities": copy.deepcopy(record.get("capabilities")),
    }
    source = record.get("sourceBindings") or {}
    error_def_attr = _join_unique([p["errorBars"]["kind"] for p in record["panels"]])
    out = []
    out.append('<?xml version="1.0" encoding="UTF-8"?>')
    out.append(
        '<svg xmlns="http://www.w3.org/2000/svg" width="%s" height="%s" '
        'viewBox="0 0 %s %s" data-figure-id="%s" data-figure-revision="%s" '
        'data-document-version="%s" data-input-digest="%s" '
        'data-error-definition="%s" data-panel-count="%d">'
        % (_fmt_num(export_w), _fmt_num(export_h), _fmt_num(export_w), _fmt_num(export_h),
           _xml_escape(record.get("figureId", "")),
           _xml_escape(record.get("figureRevision", "")),
           _xml_escape(source.get("documentVersion") or ""),
           _xml_escape(source.get("inputDigest") or ""),
           _xml_escape(error_def_attr), len(record["panels"])))
    out.append('<title>%s</title>' % _xml_escape(record.get("title", "")))
    out.append('<desc>%s</desc>' % _xml_escape(canonical_json(meta)))
    out.append('<rect x="0" y="0" width="%s" height="%s" fill="#FFFFFF"/>'
               % (_fmt_num(export_w), _fmt_num(export_h)))
    for p in record["panels"]:
        rect = p["rect"]
        plot = p["plotRect"]
        panel_id = _xml_escape(p["panelId"])
        out.append('<g data-panel-id="%s" data-panel-index="%d" data-error-kind="%s">'
                   % (panel_id, int(p["order"]), _xml_escape(p["errorBars"]["kind"])))
        out.append('<rect x="%s" y="%s" width="%s" height="%s" fill="#FFFFFF" '
                   'stroke="#666666" stroke-width="%s"/>'
                   % (ns(rect["x"]), ns(rect["y"]), ns(rect["width"]),
                      ns(rect["height"]), ns(1.0)))
        # panel title and axis labels
        out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" '
                   'font-weight="bold" fill="#222222">%s</text>'
                   % (ns(rect["x"] + 10.0), ns(rect["y"] + 17.0), ns(13.0),
                      _xml_escape(p["title"])))
        # axes
        axis = p["axis"]
        y_axis_x = plot["x"]
        x_axis_y = plot["y"] + plot["height"]
        out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#333333" stroke-width="%s"/>'
                   % (ns(y_axis_x), ns(plot["y"]), ns(y_axis_x), ns(x_axis_y), ns(1.2)))
        out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#333333" stroke-width="%s"/>'
                   % (ns(plot["x"]), ns(x_axis_y),
                      ns(plot["x"] + plot["width"]), ns(x_axis_y), ns(1.2)))
        # y ticks + labels
        for yt in axis.get("yTicksPx", []):
            yp = yt["yPx"]
            out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#333333" stroke-width="%s"/>'
                       % (ns(plot["x"] - 4.0), ns(yp), ns(plot["x"]), ns(yp), ns(0.8)))
            out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" '
                       'text-anchor="end" fill="#333333">%s</text>'
                       % (ns(plot["x"] - 6.0), ns(yp + 3.0), ns(9.0),
                          _xml_escape(_fmt_num(yt["value"]))))
        # x labels for points
        for xt in axis.get("xTicks", []):
            xp = xt["xPx"]
            out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#333333" stroke-width="%s"/>'
                       % (ns(xp), ns(x_axis_y), ns(xp), ns(x_axis_y + 4.0), ns(0.8)))
            out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" '
                       'text-anchor="middle" fill="#333333">%s</text>'
                       % (ns(xp), ns(x_axis_y + 15.0), ns(9.0),
                          _xml_escape(xt["label"])))
        # axis labels
        out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" '
                   'text-anchor="middle" fill="#333333">%s</text>'
                   % (ns(plot["x"] + plot["width"] / 2.0),
                      ns(rect["y"] + rect["height"] - 5.0), ns(10.0),
                      _xml_escape(p["xLabel"])))
        out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" '
                   'fill="#333333">%s</text>'
                   % (ns(rect["x"] + 8.0), ns(plot["y"] - 8.0), ns(10.0),
                      _xml_escape(p["yLabel"])))
        # error bars: vertical lines and caps at exact mapped positions
        if p["errorBars"]["kind"] != "none":
            for pt in p["points"]:
                eb = pt["errorBar"]
                xp = pt["xPx"]
                out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#C0392B" '
                           'stroke-width="%s"/>'
                           % (ns(xp), ns(eb["topPx"]), ns(xp), ns(eb["bottomPx"]),
                              ns(1.1)))
                out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#C0392B" '
                           'stroke-width="%s"/>'
                           % (ns(eb["capLeftPx"]), ns(eb["topPx"]),
                              ns(eb["capRightPx"]), ns(eb["topPx"]), ns(1.1)))
                out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#C0392B" '
                           'stroke-width="%s"/>'
                           % (ns(eb["capLeftPx"]), ns(eb["bottomPx"]),
                              ns(eb["capRightPx"]), ns(eb["bottomPx"]), ns(1.1)))
        # point markers
        for pt in p["points"]:
            out.append('<circle cx="%s" cy="%s" r="%s" fill="#195BBD" stroke="#0B2E66" '
                       'stroke-width="%s"/>'
                       % (ns(pt["xPx"]), ns(pt["yPx"]), ns(POINT_RADIUS), ns(1.0)))
        # significance brackets
        for marker in p["significanceMarkers"]:
            lx = marker["leftXPx"]
            rx = marker["rightXPx"]
            by = marker["bracketYPx"]
            ty = marker["tickBottomYPx"]
            out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#333333" '
                       'stroke-width="%s"/>'
                       % (ns(lx), ns(by), ns(rx), ns(by), ns(1.2)))
            out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#333333" '
                       'stroke-width="%s"/>'
                       % (ns(lx), ns(by), ns(lx), ns(ty), ns(1.2)))
            out.append('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="#333333" '
                       'stroke-width="%s"/>'
                       % (ns(rx), ns(by), ns(rx), ns(ty), ns(1.2)))
            out.append('<text x="%s" y="%s" font-family="sans-serif" font-size="%s" '
                       'text-anchor="middle" fill="#333333">%s</text>'
                       % (ns(marker["labelXPx"]), ns(marker["labelYPx"]),
                          ns(11.0), _xml_escape(marker["label"])))
        out.append('</g>')
    out.append('</svg>')
    svg = "\n".join(out) + "\n"
    return {"svg": svg, "width": export_w, "height": export_h,
            "viewBox": "0 0 %s %s" % (_fmt_num(export_w), _fmt_num(export_h)),
            "scale": scale, "svgSha256": sha256_hex(svg)}


# ---------------- C06 capability profile / external unverified report ----------------
C06_PROFILE = {
    "profileId": "prism-c06-headless",
    "label": "Prism 多图布局与 SVG 导出（内部无头参考扩展）",
    "task": "EXT-C06",
    "catalogId": "C06",
    "gapCardId": "GAP-EXT-prism-C06-macos-arm64",
    "referenceKind": "internal-headless-subset",
    "desktopSoftware": "real Prism desktop not installed/downloaded/launched; not real Prism acceptance",
    "nativeFormats": [".pzfx", ".pzf", ".pdf", ".eps"],
}

C06_CAPABILITIES = [
    {
        "id": "C06_multipanel_figure_layout",
        "title": "多图组合布局与稳定 figure/panel 记录（内部无头）",
        "status": "supported",
        "publicApi": "PrismSession.create_figure(panels, width, height, title, rows, cols)/figure_public()",
        "note": "2-12 panels in grid or explicit non-overlapping rects; stable panel-0001 IDs, titles/labels/rect/plotRect, deterministic source binding (session table or explicit pure data) and geometry; internal headless only.",
    },
    {
        "id": "C06_error_bars_explicit",
        "title": "显式对称/非对称误差线定义与像素映射（内部无头）",
        "status": "supported",
        "publicApi": "create_figure(panels[].errorBars={kind:symmetric|asymmetric|none,...})/set_panel_error_bars()",
        "note": "Explicit yerr or yerrLow/yerrHigh validated non-negative finite and one-to-one with points; record formulas and top/bottom pixel endpoints use the same linear y scale as point y coordinates with caps.",
    },
    {
        "id": "C06_error_bars_grouped_sd_sem",
        "title": "从 Grouped 重复值子列计算 SD/SEM（内部无头）",
        "status": "supported",
        "publicApi": "create_figure(panels[].source=session, errorBars={kind:sd|sem})",
        "note": "Grouped replicate subcolumns aggregate usable numeric values; sample SD denominator n-1, SEM = sample_sd/sqrt(n), requires n>=2 and grouped source; non-grouped/insufficient/invalid errors rejected explicitly.",
    },
    {
        "id": "C06_significance_markers",
        "title": "显著性括号线、端点短竖线与标签（内部无头）",
        "status": "supported",
        "publicApi": "create_figure(panels[].significance=[...])/set_panel_significance()",
        "note": "References points by stable pointId/label/1-based x index; validates existence/order/span/label non-empty and <=32 chars; resolved bracket endpoints use the same x mapping as referenced point centers; deterministic bracket/label geometry.",
    },
    {
        "id": "C06_deterministic_vector_svg_export",
        "title": "确定性纯矢量 SVG 导出与可选宽度等比缩放（内部无头）",
        "status": "supported",
        "publicApi": "PrismSession.export_figure_svg(width=None)/render_figure_svg(width=None)",
        "note": "Complete XML SVG with xmlns/width/height/viewBox, title/desc/data-* metadata (error definition, source version/digest), only vector primitives (rect/line/circle/text/g); no image/base64/external links/scripts/foreignObject; deterministic bytes; explicit width scales all geometry, strokes and font sizes proportionally.",
    },
    {
        "id": "prism_figure_desktop_layout_export_parity",
        "title": "真实 Prism 桌面多图布局/导出对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "Real Prism desktop multi-panel layout and export output were not launched/installed/read/compared; requires owner-approved isolated environment and separate evidence.",
    },
    {
        "id": "prism_font_metrics_text_rendering_subjective_clarity",
        "title": "真实字体度量、文字渲染与放大清晰度目视验收",
        "status": "unverified_external",
        "publicApi": None,
        "note": "SVG uses generic sans-serif text sizing and deterministic vector primitives; exact desktop/Prism font metrics, glyph rasterization and subjective visual 'clarity' review were not performed; no claim of desktop parity.",
    },
    {
        "id": "prism_pdf_eps_pzfx_gui_drag_interactive_export",
        "title": "PDF/EPS/原生 pzfx 导出与 GUI 拖拽交互编辑",
        "status": "unsupported",
        "publicApi": None,
        "note": "No PDF/EPS/native pzfx figure writer, GUI drag/drop, interactive panel editing, clipboard/IME or Office/WPS export is implemented.",
    },
]

C06_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "profileId": "prism-c06-headless",
    "policy": "headless boundary: no Prism desktop/GUI launch; no download/install; no real user Prism project/data/config read or write; no PDF/EPS/pzfx export",
    "softwareStatement": "Prism desktop software not installed/downloaded/launched by this card; real Prism layout/export parity, font metrics, PDF/EPS/pzfx and subjective visual clarity were not compared",
    "nativeFormats": [".pzfx", ".pzf", ".pdf", ".eps"],
    "features": {
        "desktopLayoutParity": False,
        "desktopSvgExportParity": False,
        "exactFontMetrics": False,
        "subjectiveVisualClarityReview": False,
        "pdfExport": False,
        "epsExport": False,
        "nativePzfxFigure": False,
        "guiDragDropEditing": False,
        "interactivePanelEditing": False,
    },
    "requiredForVerification": "Owner-approved isolated machine with genuine Prism desktop and synthetic fixtures; never download/install/launch from this card.",
    "noLaunchStatement": "This card did not launch, install, download or connect to Prism desktop, any GUI toolkit or any user project/data file.",
}


def c06_profile_info():
    return copy.deepcopy(C06_PROFILE)


def c06_capability_report():
    counts = {"supported": 0, "limited_degradation": 0,
              "unsupported": 0, "unverified_external": 0}
    for item in C06_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": c06_profile_info(),
        "capabilities": copy.deepcopy(C06_CAPABILITIES),
        "summary": counts,
        "total": len(C06_CAPABILITIES),
        "unsupportedCodes": {
            "prism_pdf_eps_pzfx_gui_drag_interactive_export": "unsupported",
            "prism_figure_desktop_layout_export_parity": "unverified_external",
            "prism_font_metrics_text_rendering_subjective_clarity": "unverified_external",
        },
        "disclaimer": "C06 supports only internal headless multi-panel layout, explicit/SD/SEM error bars, significance brackets and deterministic pure-vector SVG; real Prism desktop parity, exact font metrics, subjective clarity, PDF/EPS/pzfx and GUI drag/drop remain unverified or unsupported.",
    }


def c06_unverified_external_report():
    return copy.deepcopy(C06_UNVERIFIED_EXTERNAL)
