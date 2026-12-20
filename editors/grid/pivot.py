"""A06 pivot grouping/summaries and linked chart series references (pure stdlib + sibling helpers).

Internal headless model for Excel-style pivot summaries (deterministic grouped totals,
sum/count aggregates, typed group labels) and charts that reference pivot aggregates.
No filesystem, no GUI, no external spreadsheet/chart engine, no third-party imports.
"""
from __future__ import annotations

import copy
import hashlib
import math

from .address import format_ref
from .envelope import canonical_json, sha256_hex
from .views import GridViewError, column_index, parse_column_spec, record_effective

PIVOT_SCHEMA = "grid.pivot.v1"
CHART_SCHEMA = "grid.chart.v1"
AGGREGATES = ("sum", "count")
CHART_TYPES = ("bar", "column", "line")


class PivotError(ValueError):
    def __init__(self, reason, message, details=None, code="validation_failed"):
        self.reason = reason
        self.message = message
        self.details = copy.deepcopy(details) if details is not None else {}
        self.code = code
        super().__init__(message)


def _text(value, reason, field, max_len=80):
    if not isinstance(value, str) or not value.strip():
        raise PivotError(reason, "%s must be a non-empty string" % field,
                          {"field": field, "value": value})
    value = value.strip()
    if len(value) > max_len:
        raise PivotError(reason, "%s is too long" % field,
                          {"field": field, "maxLength": max_len, "length": len(value)})
    return value


def _column(value, reason="invalid_pivot_column"):
    try:
        return parse_column_spec(value, reason)
    except GridViewError as exc:
        raise PivotError(reason, exc.message, copy.deepcopy(exc.details))


def _json_digest(obj):
    return "sha256:" + sha256_hex(canonical_json(obj))


def normalize_pivot_spec(name, group_by, values, sheet):
    name = _text(name, "invalid_pivot_name", "pivot name", 80)
    sheet = _text(sheet, "invalid_pivot_sheet", "sheet", 80)
    if isinstance(group_by, str):
        group_by = [group_by]
    if not isinstance(group_by, list) or not group_by:
        raise PivotError("empty_group_by", "group_by must be a non-empty column list",
                          {"groupBy": group_by})
    cols = []
    seen_cols = set()
    for raw in group_by:
        col = _column(raw)
        if col in seen_cols:
            raise PivotError("duplicate_group_column",
                              "duplicate group_by column %r" % col,
                              {"column": col})
        seen_cols.add(col)
        cols.append(col)
    if not isinstance(values, list) or not values:
        raise PivotError("empty_values", "values must be a non-empty aggregation list",
                          {"values": values})
    specs = []
    seen_labels = set()
    seen_pairs = set()
    seen_ids = set()
    for i, raw in enumerate(values, 1):
        if not isinstance(raw, dict):
            raise PivotError("invalid_pivot_value", "each value spec must be an object",
                              {"index": i, "value": raw})
        col_raw = raw.get("column", raw.get("valueColumn"))
        if col_raw is None:
            raise PivotError("invalid_pivot_column", "value spec requires column",
                              {"index": i})
        col = _column(col_raw)
        agg = raw.get("aggregate")
        if not isinstance(agg, str) or agg not in AGGREGATES:
            raise PivotError("invalid_aggregate",
                              "aggregate must be 'sum' or 'count'",
                              {"index": i, "aggregate": agg,
                               "supported": list(AGGREGATES)})
        pair = (col, agg)
        if pair in seen_pairs:
            raise PivotError("duplicate_value_spec",
                              "duplicate column/aggregate spec",
                              {"column": col, "aggregate": agg})
        seen_pairs.add(pair)
        label = raw.get("label")
        if label is None:
            label = ("Sum of %s" if agg == "sum" else "Count of %s") % col
        label = _text(label, "invalid_value_label", "value label", 64)
        if label.casefold() in seen_labels:
            raise PivotError("duplicate_value_label",
                              "duplicate value label %r" % label,
                              {"label": label})
        seen_labels.add(label.casefold())
        vid = raw.get("valueId")
        if vid is None:
            vid = "val-%04d" % i
        else:
            vid = _text(vid, "invalid_value_id", "valueId", 64)
            if vid in seen_ids:
                raise PivotError("duplicate_value_id",
                                  "duplicate valueId %r" % vid, {"valueId": vid})
        seen_ids.add(vid)
        specs.append({"valueId": vid, "column": col, "aggregate": agg,
                      "label": label})
    return {"name": name, "sheet": sheet, "groupBy": cols, "values": specs}


def _number_label(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    try:
        f = float(value)
        if math.isfinite(f) and f.is_integer():
            return str(int(f))
        return repr(f)
    except (TypeError, ValueError):
        return str(value)


def _display_label(value_type, value):
    if value_type == "null" or value is None:
        return "(empty)"
    if value_type == "number":
        return _number_label(value)
    if value_type == "boolean":
        return "TRUE" if value else "FALSE"
    return str(value)


def _canonical_key(value_type, value):
    if value_type == "null" or value is None:
        return ("null", None)
    if value_type == "number" and not isinstance(value, bool):
        try:
            f = float(value)
        except (TypeError, ValueError):
            return ("number", str(value))
        if math.isfinite(f):
            return ("number", 0.0 if f == 0.0 else f)
        return ("number_nonfinite", str(value))
    if value_type == "boolean":
        return ("boolean", bool(value))
    if value_type == "text":
        return ("text", str(value))
    if value_type == "date":
        return ("date", str(value))
    if value_type == "error":
        return ("error", str(value))
    return (str(value_type), str(value))


def _sort_key(value_type, value):
    if value_type == "number" and not isinstance(value, bool):
        try:
            f = float(value)
            if math.isfinite(f):
                return (0, f)
        except (TypeError, ValueError):
            pass
        return (6, str(value))
    if value_type == "date":
        return (1, str(value))
    if value_type == "text":
        s = str(value)
        return (2, s.casefold(), s)
    if value_type == "boolean":
        return (3, 1 if value else 0)
    if value_type == "error":
        return (4, str(value))
    return (5, 0)


def _effective_cell(workbook, sheet, col, row):
    addr = format_ref(column_index(col), row)
    rec = workbook.sheets.get(sheet, {}).get(addr)
    value, value_type = record_effective(rec)
    return value, value_type


def compute_pivot_data(workbook, spec):
    """Compute deterministic grouped summaries from workbook cell values (formula caches use)."""
    sheet = spec["sheet"]
    if sheet not in workbook.sheets:
        raise PivotError("sheet_not_found", "pivot source sheet not found",
                          {"sheet": sheet})
    group_by = list(spec["groupBy"])
    value_specs = copy.deepcopy(spec["values"])
    involved = list(group_by)
    for vs in value_specs:
        if vs["column"] not in involved:
            involved.append(vs["column"])
    max_row = workbook.sheet_cell_max_row(sheet)
    eligible = []
    for row in range(1, max_row + 1):
        cells = {}
        nonempty = False
        for col in involved:
            val, vtype = _effective_cell(workbook, sheet, col, row)
            if vtype == "null" or val is None:
                vtype = "null"
                val = None
            else:
                nonempty = True
            cells[col] = (copy.deepcopy(val), vtype)
        if nonempty:
            eligible.append((row, cells))
    if not eligible:
        raise PivotError("empty_pivot_source",
                          "pivot source has no eligible non-empty rows",
                          {"sheet": sheet, "groupBy": group_by,
                           "valueColumns": [v["column"] for v in value_specs]})
    groups = {}
    for row, cells in eligible:
        key_values = []
        key_sort = []
        identity = []
        for col in group_by:
            val, vtype = cells[col]
            label = _display_label(vtype, val)
            key_values.append({"column": col, "value": copy.deepcopy(val),
                               "valueType": vtype, "label": label})
            key_sort.append(_sort_key(vtype, val))
            identity.append(_canonical_key(vtype, val))
        gkey = tuple(identity)
        acc = groups.get(gkey)
        if acc is None:
            acc = {
                "keyValues": key_values,
                "sortKey": tuple(key_sort),
                "rowCount": 0,
                "sums": {vs["valueId"]: 0 for vs in value_specs},
                "numeric": {vs["valueId"]: 0 for vs in value_specs},
                "ignored": {vs["valueId"]: 0 for vs in value_specs},
            }
            groups[gkey] = acc
        acc["rowCount"] += 1
        for vs in value_specs:
            vid = vs["valueId"]
            val, vtype = cells[vs["column"]]
            if vs["aggregate"] == "sum":
                if (vtype == "number" and isinstance(val, (int, float))
                        and not isinstance(val, bool)
                        and math.isfinite(float(val))):
                    acc["sums"][vid] += val
                    acc["numeric"][vid] += 1
                else:
                    acc["ignored"][vid] += 1
            else:
                # count = number of eligible group rows (documented A06 rule)
                acc["numeric"][vid] += 1
    ordered = sorted(groups.values(), key=lambda a: a["sortKey"])
    base_labels = [" | ".join(k["label"] for k in acc["keyValues"]) for acc in ordered]
    counts = {}
    for base in base_labels:
        counts[base] = counts.get(base, 0) + 1
    used_labels = set()
    seen_base = {}
    group_records = []
    for gi, (acc, base) in enumerate(zip(ordered, base_labels), 1):
        if counts[base] > 1:
            seen_base[base] = seen_base.get(base, 0) + 1
            label = "%s #%d" % (base, seen_base[base])
            while label in used_labels:
                label += "#"
        else:
            label = base
            while label in used_labels:
                label += "#"
        used_labels.add(label)
        values_out = []
        for vs in value_specs:
            vid = vs["valueId"]
            if vs["aggregate"] == "sum":
                values_out.append({
                    "valueId": vid, "label": vs["label"],
                    "column": vs["column"], "aggregate": "sum",
                    "value": copy.deepcopy(acc["sums"][vid]),
                    "numericCount": acc["numeric"][vid],
                    "ignoredCount": acc["ignored"][vid],
                })
            else:
                values_out.append({
                    "valueId": vid, "label": vs["label"],
                    "column": vs["column"], "aggregate": "count",
                    "value": acc["rowCount"],
                    "rowCount": acc["rowCount"],
                    "numericCount": acc["numeric"][vid],
                })
        group_records.append({
            "groupIndex": gi,
            "label": label,
            "groupLabels": [k["label"] for k in acc["keyValues"]],
            "keys": copy.deepcopy(acc["keyValues"]),
            "rowCount": acc["rowCount"],
            "values": values_out,
        })
    total_rows = sum(g["rowCount"] for g in group_records)
    totals_values = []
    for vs in value_specs:
        vid = vs["valueId"]
        if vs["aggregate"] == "sum":
            total_val = 0
            numeric_count = 0
            ignored_count = 0
            for g in group_records:
                item = next(v for v in g["values"] if v["valueId"] == vid)
                total_val += item["value"]
                numeric_count += item["numericCount"]
                ignored_count += item["ignoredCount"]
            totals_values.append({
                "valueId": vid, "label": vs["label"],
                "column": vs["column"], "aggregate": "sum",
                "value": total_val, "numericCount": numeric_count,
                "ignoredCount": ignored_count,
            })
        else:
            totals_values.append({
                "valueId": vid, "label": vs["label"],
                "column": vs["column"], "aggregate": "count",
                "value": total_rows, "rowCount": total_rows,
            })
    source_rows = []
    for row, cells in eligible:
        source_rows.append({
            "row": row,
            "cells": {col: {"value": copy.deepcopy(cells[col][0]),
                            "valueType": cells[col][1]}
                      for col in involved},
        })
    source_digest = _json_digest({
        "sheet": sheet, "groupBy": group_by,
        "values": [{"column": vs["column"], "aggregate": vs["aggregate"],
                    "label": vs["label"]} for vs in value_specs],
        "rows": source_rows,
    })
    summary = {"groupCount": len(group_records), "rowCount": total_rows,
               "valueCount": len(value_specs)}
    summary_digest = _json_digest({
        "sheet": sheet, "groupBy": group_by,
        "valueSpecs": value_specs,
        "groups": group_records,
        "totals": {"rowCount": total_rows, "values": totals_values},
        "summary": summary,
    })
    return {
        "groups": group_records,
        "groupLabels": [g["label"] for g in group_records],
        "totals": {"rowCount": total_rows, "values": totals_values},
        "summary": summary,
        "sourceDigest": source_digest,
        "summaryDigest": summary_digest,
    }


def make_pivot_record(pivot_id, spec, workbook, refresh_count=0, last_refresh=None,
                      stale=False):
    data = compute_pivot_data(workbook, spec)
    return {
        "schema": PIVOT_SCHEMA,
        "pivotId": pivot_id,
        "name": spec["name"],
        "sheet": spec["sheet"],
        "groupBy": list(spec["groupBy"]),
        "valueSpecs": copy.deepcopy(spec["values"]),
        "groups": data["groups"],
        "groupLabels": data["groupLabels"],
        "totals": data["totals"],
        "summary": data["summary"],
        "sourceDigest": data["sourceDigest"],
        "summaryDigest": data["summaryDigest"],
        "stale": bool(stale),
        "refreshStatus": "stale" if stale else "fresh",
        "staleReason": "source_data_changed" if stale else None,
        "refreshCount": int(refresh_count),
        "lastRefresh": copy.deepcopy(last_refresh),
    }


def normalize_chart_spec(name, chart_type, series, pivot):
    name = _text(name, "invalid_chart_name", "chart name", 80)
    if chart_type is None:
        chart_type = "bar"
    if not isinstance(chart_type, str) or chart_type not in CHART_TYPES:
        raise PivotError("invalid_chart_type",
                          "chart type must be one of %s" % list(CHART_TYPES),
                          {"chartType": chart_type, "supported": list(CHART_TYPES)})
    value_specs = pivot.get("valueSpecs") or []
    if series is None:
        raw_series = [{"valueId": v["valueId"]} for v in value_specs]
    else:
        if not isinstance(series, list):
            raise PivotError("invalid_series", "series must be a list of objects",
                              {"series": series})
        if not series:
            raise PivotError("empty_series", "series must not be empty", {})
        raw_series = series
    refs = []
    seen_ids = set()
    for si, raw in enumerate(raw_series, 1):
        if not isinstance(raw, dict):
            raise PivotError("invalid_chart_series", "each series must be an object",
                              {"index": si})
        matched = None
        if "valueId" in raw:
            vid = raw.get("valueId")
            matches = [v for v in value_specs if v["valueId"] == vid]
            if not matches:
                raise PivotError("unknown_pivot_value", "unknown pivot valueId %r" % vid,
                                  {"index": si, "valueId": vid,
                                   "pivotId": pivot.get("pivotId")})
            matched = matches[0]
            if "aggregate" in raw and raw.get("aggregate") != matched["aggregate"]:
                raise PivotError("invalid_chart_series",
                                  "series aggregate does not match valueId",
                                  {"index": si, "valueId": vid,
                                   "aggregate": raw.get("aggregate")})
            col_raw = raw.get("valueColumn", raw.get("column"))
            if col_raw is not None:
                if _column(col_raw) != matched["column"]:
                    raise PivotError("invalid_chart_series",
                                      "series column does not match valueId",
                                      {"index": si, "valueId": vid})
        else:
            col_raw = raw.get("valueColumn", raw.get("column"))
            if col_raw is None:
                raise PivotError("invalid_chart_series",
                                  "series requires valueId or valueColumn/column",
                                  {"index": si})
            col = _column(col_raw)
            agg = raw.get("aggregate")
            if not isinstance(agg, str) or agg not in AGGREGATES:
                raise PivotError("invalid_aggregate",
                                  "series aggregate must be 'sum' or 'count'",
                                  {"index": si, "aggregate": agg})
            matches = [v for v in value_specs
                       if v["column"] == col and v["aggregate"] == agg]
            if not matches:
                raise PivotError("unknown_pivot_value",
                                  "no pivot value matches column/aggregate",
                                  {"index": si, "valueColumn": col, "aggregate": agg,
                                   "pivotId": pivot.get("pivotId")})
            if len(matches) > 1:
                raise PivotError("ambiguous_pivot_value",
                                  "column/aggregate matches multiple pivot values",
                                  {"index": si, "valueColumn": col, "aggregate": agg})
            matched = matches[0]
        label = raw.get("label")
        if label is None:
            label = matched["label"]
        label = _text(label, "invalid_series_label", "series label", 64)
        sid = raw.get("seriesId")
        if sid is None:
            sid = "series-%04d" % si
        else:
            sid = _text(sid, "invalid_series_id", "seriesId", 64)
            if sid in seen_ids:
                raise PivotError("duplicate_series_id",
                                  "duplicate seriesId %r" % sid,
                                  {"seriesId": sid})
        seen_ids.add(sid)
        refs.append({"seriesId": sid, "label": label,
                     "valueId": matched["valueId"],
                     "valueColumn": matched["column"],
                     "aggregate": matched["aggregate"]})
    return {"name": name, "chartType": chart_type, "series": refs}


def _chart_values(pivot, value_id):
    values = []
    for g in pivot["groups"]:
        item = next((v for v in g["values"] if v["valueId"] == value_id), None)
        if item is None:
            raise PivotError("unknown_pivot_value", "pivot group missing value",
                              {"valueId": value_id})
        values.append(copy.deepcopy(item["value"]))
    total_item = next((v for v in pivot["totals"]["values"]
                       if v["valueId"] == value_id), None)
    if total_item is None:
        raise PivotError("unknown_pivot_value", "pivot totals missing value",
                          {"valueId": value_id})
    return values, copy.deepcopy(total_item["value"])


def make_chart_record(chart_id, spec, pivot, refresh_count=0, source_refresh_count=None,
                      last_refresh=None, stale=False):
    categories = copy.deepcopy(pivot["groupLabels"])
    category_group_labels = [copy.deepcopy(g["groupLabels"]) for g in pivot["groups"]]
    series_out = []
    totals_series = []
    totals_values = []
    for ref in spec["series"]:
        vals, total = _chart_values(pivot, ref["valueId"])
        series_out.append({
            "seriesId": ref["seriesId"],
            "label": ref["label"],
            "valueId": ref["valueId"],
            "valueColumn": ref["valueColumn"],
            "aggregate": ref["aggregate"],
            "source": {"pivotId": pivot["pivotId"], "pivotName": pivot["name"],
                       "valueId": ref["valueId"],
                       "valueColumn": ref["valueColumn"],
                       "aggregate": ref["aggregate"]},
            "categories": copy.deepcopy(categories),
            "values": vals,
            "total": total,
            "pointCount": len(vals),
        })
        totals_series.append({"seriesId": ref["seriesId"],
                              "valueId": ref["valueId"], "total": total})
        totals_values.append({"valueId": ref["valueId"], "label": ref["label"],
                              "value": total})
    totals = {"rowCount": pivot["totals"]["rowCount"],
              "series": totals_series, "values": totals_values}
    core = {
        "schema": CHART_SCHEMA, "chartId": chart_id, "name": spec["name"],
        "chartType": spec["chartType"],
        "pivotId": pivot["pivotId"], "pivotName": pivot["name"],
        "categories": categories, "categoryGroupLabels": category_group_labels,
        "series": series_out, "totals": totals,
        "pivotSummaryDigest": pivot["summaryDigest"],
        "sourceDigest": pivot["sourceDigest"],
    }
    chart_digest = _json_digest(core)
    core.update({
        "chartDigest": chart_digest,
        "stale": bool(stale),
        "refreshStatus": "stale" if stale else "fresh",
        "staleReason": "pivot_source_stale" if stale else None,
        "refreshCount": int(refresh_count),
        "sourceRefreshCount": (int(pivot.get("refreshCount", 0))
                               if source_refresh_count is None
                               else int(source_refresh_count)),
        "lastRefresh": copy.deepcopy(last_refresh),
    })
    return core


def rebase_chart_record(chart, pivot):
    spec = {
        "name": chart["name"], "chartType": chart["chartType"],
        "series": [{"seriesId": s["seriesId"], "label": s["label"],
                    "valueId": s["valueId"], "valueColumn": s["valueColumn"],
                    "aggregate": s["aggregate"]} for s in chart["series"]],
    }
    new_refresh = int(chart.get("refreshCount", 0)) + 1
    new_chart = make_chart_record(chart["chartId"], spec, pivot,
                                  refresh_count=new_refresh,
                                  source_refresh_count=pivot.get("refreshCount", 0),
                                  last_refresh=None, stale=False)
    new_chart["lastRefresh"] = {
        "previousDigest": chart.get("chartDigest"),
        "newDigest": new_chart["chartDigest"],
        "refreshCount": new_refresh,
    }
    return new_chart


def mark_pivots_stale(workbook):
    pivots = getattr(workbook, "pivots", None) or []
    charts = getattr(workbook, "charts", None) or []
    pivot_ids = set()
    for p in pivots:
        pivot_ids.add(p.get("pivotId"))
        p["stale"] = True
        p["refreshStatus"] = "stale"
        p["staleReason"] = "source_data_changed"
    for c in charts:
        if c.get("pivotId") in pivot_ids:
            c["stale"] = True
            c["refreshStatus"] = "stale"
            c["staleReason"] = "pivot_source_stale"


def validate_pivot_record(record):
    if not isinstance(record, dict) or record.get("schema") != PIVOT_SCHEMA:
        raise ValueError("invalid pivot snapshot record")
    for key in ("pivotId", "name", "sheet", "groupBy", "valueSpecs",
                "groups", "totals", "sourceDigest", "summaryDigest"):
        if key not in record:
            raise ValueError("pivot snapshot missing %s" % key)
    return copy.deepcopy(record)


def validate_chart_record(record):
    if not isinstance(record, dict) or record.get("schema") != CHART_SCHEMA:
        raise ValueError("invalid chart snapshot record")
    for key in ("chartId", "name", "chartType", "pivotId", "categories",
                "series", "totals", "chartDigest"):
        if key not in record:
            raise ValueError("chart snapshot missing %s" % key)
    return copy.deepcopy(record)


# ---------------- A06 capability profile / external unverified report ----------------
A06_PROFILE = {
    "profileId": "excel-pivot-chart-v1",
    "label": "A06 透视表与关联图表（内部无头扩展）",
    "referenceKind": "internal-headless-profile",
    "task": "EXT-A06",
    "catalogId": "A06",
    "gapCardId": "GAP-EXT-excel-A06-macos-arm64",
    "notRealDesktopAcceptance": True,
}

A06_CAPABILITIES = [
    {"id": "a06_pivot_group_summary", "status": "supported",
     "label": "单/多分组键按组 sum/count 汇总、类型保持分组标签、确定性排序与总计",
     "publicApi": "GridSession.create_pivot/get_pivot/list_pivots",
     "note": "group_by 1+ 列（含 AA），values sum/count 多列；分组键规范化排序（number<date<text<boolean<error<empty）；sum 只计有限数值，空/文本/布尔/日期/误差忽略并记录 ignoredCount；count 计每组贡献行；grand total 由分组值确定性累计且相等。"},
    {"id": "a06_chart_pivot_series_references", "status": "supported",
     "label": "关联图表系列引用 pivot 分组标签与聚合列、总计一致",
     "publicApi": "GridSession.create_chart/get_chart/list_charts",
     "note": "chart 只读引用 pivotId/valueId/列/聚合；seriesId 稳定、series.source 指向 pivot；categories/categoryGroupLabels/values/total 与 pivot groups/totals 逐项一致，含摘要 digest。"},
    {"id": "a06_append_samples_stale_explicit_refresh", "status": "supported",
     "label": "追加样本后标记 stale（图表保留旧值）、显式 refresh 同步更新 pivot 与关联图",
     "publicApi": "GridSession.append_pivot_samples/refresh_pivot/refresh_chart",
     "note": "任意源单元格编辑或 append_pivot_samples 使现有 pivot/chart stale=true/refreshStatus=stale 并保留旧摘要；显式 refresh_pivot 重算分组/总计/计数/标签并同步全部引用图表的 categories/values/totals/sourceDigest；重复 refresh 幂等 noChange；刷新记录新旧摘要/refreshCount。"},
    {"id": "a06_snapshot_undo_atomic_errors", "status": "supported",
     "label": "pivot/chart 进快照可选键、撤销/重做、错误信封与失败原子回滚",
     "publicApi": "GridSession.snapshot/undo/redo; Workbook.to_snapshot/from_snapshot",
     "note": "无 pivot/chart 时保持 grid.workbook.v1 原形状；有则追加可选 pivots/charts 键，重开后 stale/摘要/系列/引用保留并可继续 refresh；操作经既有事务入撤销栈；非法参数/未知 pivot/非法列/坏 sheet/空系列/重复名称/重复 ID 返回 PACT ErrorResponse 且无部分修改。"},
    {"id": "a06_pivot_scope_limitations", "status": "limited_degradation",
     "label": "内部无头限定：仅行记录分组、单级分组、sum/count 聚合、显式刷新",
     "publicApi": "GridSession.create_pivot/create_chart/refresh_pivot",
     "note": "不检测表头/命名表/合并单元格，不对多区域/数据模型/分层列/计算字段/筛选后仅可见行做透视；不实现自动重算刷新；来源为 workbook 当前物理行有效值（公式取缓存）；刷新/伪图表为内部语义，不等同 Excel 透视缓存。"},
    {"id": "a06_native_excel_pivot_chart_objects", "status": "unsupported",
     "label": "Excel 原生透视表/透视图表对象、Slicer/时间线、外部图表渲染/导出",
     "publicApi": "—",
     "note": "未实现原生 Excel pivot table/chart 对象、格式化/主题、图片/SVG/PDF 图表渲染导出、切片器/数据透视图交互。"},
    {"id": "a06_real_excel_wps_pivot_chart_parity", "status": "unverified_external",
     "label": "真实 Excel/WPS 透视表与图表追加/刷新对拍、真实工作簿与自动刷新",
     "publicApi": "—",
     "note": "未启动任何外部桌面软件/GUI，未读写真实工作簿/配置；真实 Excel/WPS 桌面透视分组/图表刷新/自动重算/导出未对拍。"},
    {"id": "a06_real_chart_rendering_gui_interaction", "status": "unverified_external",
     "label": "真实图表渲染/无障碍/交互与手动测试验收",
     "publicApi": "—",
     "note": "本卡只输出纯 JSON 系列引用/类别/数值与摘要，无 GUI 渲染、交互、选择、动画、打印或目视验收。"},
]

A06_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "profileId": "excel-pivot-chart-v1",
    "policy": ("headless boundary: no Excel/WPS/GUI launch; no external desktop software executed; "
               "no real user workbook/config read or written; only synthetic in-memory workbooks"),
    "softwareStatement": ("Microsoft Excel and WPS Office desktop software were not launched; "
                          "real pivot tables, chart refresh, native objects and GUI rendering "
                          "were not compared"),
    "requiredForVerification": "owner-approved isolated desktop window/VM with synthetic sandbox workbook copies",
    "nativeFeatures": ["Excel PivotTable", "PivotChart", "Slicer", "chart export/render"],
    "features": {
        "realWorkbookPivotTable": False,
        "realWorkbookChartRefresh": False,
        "autoRecalcOnAppend": False,
        "nativeExcelPivotObject": False,
        "nativeExcelChartObject": False,
        "guiPivotInteraction": False,
        "chartRenderingExport": False,
        "excelWpsDesktopParity": False,
    },
    "noLaunchStatement": ("This card did not launch, install, download or connect to Excel, WPS, "
                           "any GUI toolkit or any real user workbook/config."),
}


def a06_profile_info():
    return copy.deepcopy(A06_PROFILE)


def a06_capability_report():
    counts = {"supported": 0, "limited_degradation": 0,
              "unsupported": 0, "unverified_external": 0}
    for item in A06_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": a06_profile_info(),
        "capabilities": copy.deepcopy(A06_CAPABILITIES),
        "summary": counts,
        "total": len(A06_CAPABILITIES),
        "unsupportedCodes": {
            "a06_pivot_scope_limitations": "limited_degradation",
            "a06_native_excel_pivot_chart_objects": "unsupported",
            "a06_real_excel_wps_pivot_chart_parity": "unverified_external",
            "a06_real_chart_rendering_gui_interaction": "unverified_external",
        },
        "disclaimer": ("A06 supports only internal headless pivot summaries (sum/count) and chart series references "
                       "with explicit refresh after append; real Excel/WPS pivot tables/charts, native objects, "
                       "GUI interaction, rendering/export and automatic refresh remain limited, unverified or unsupported."),
    }


def a06_unverified_external_report():
    return copy.deepcopy(A06_UNVERIFIED_EXTERNAL)
