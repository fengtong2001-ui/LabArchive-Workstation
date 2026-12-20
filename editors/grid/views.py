"""A04 filter and multi-column sort helpers (stdlib + sibling address only).

This module is intentionally pure: it validates filter/sort specifications and
normalizes cell values for deterministic, stable sorting.  It never mutates
workbooks or touches files, GUI, network or external services.
"""
from __future__ import annotations

import copy
import math
import re

from .address import AddressError, col_to_index, index_to_col, parse_ref

MAX_COLUMN = 16384
COLUMN_RE = re.compile(r"^[A-Za-z]{1,3}$")
FILTER_OPERATORS = ("eq", "ne", "lt", "le", "gt", "ge", "contains",
                    "in", "not_in", "is_empty", "not_empty")
ORDER_OPERATORS = ("lt", "le", "gt", "ge")
SORT_DIRECTIONS = ("asc", "desc")


class GridViewError(ValueError):
    def __init__(self, reason, message, details=None, code="validation_failed"):
        super().__init__(message)
        self.code = code
        self.reason = reason
        self.message = message
        self.details = dict(details or {})


def parse_column_spec(value, reason):
    """Accept a column label like 'B' or a cell reference like 'B2'."""
    if not isinstance(value, str) or not value.strip():
        raise GridViewError(reason, "column must be a non-empty string",
                            {"column": value})
    text = value.strip()
    col = None
    if COLUMN_RE.match(text):
        try:
            col = col_to_index(text.upper())
        except AddressError:
            col = None
    else:
        try:
            col = parse_ref(text)["col"]
        except AddressError:
            col = None
    if col is None or col < 1 or col > MAX_COLUMN:
        raise GridViewError(reason, "invalid column reference",
                            {"column": value})
    return index_to_col(col)


def column_index(col_text):
    return col_to_index(col_text)


def _finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _valid_scalar(value):
    if isinstance(value, bool):
        return True
    if isinstance(value, str):
        return True
    if isinstance(value, (int, float)):
        return _finite_number(value)
    return False


def validate_filter(column, operator, value):
    """Validate and normalize a single filter condition."""
    col = parse_column_spec(column, "invalid_filter_column")
    if not isinstance(operator, str) or operator not in FILTER_OPERATORS:
        raise GridViewError("invalid_filter_operator",
                            "unsupported filter operator",
                            {"operator": operator,
                             "supported": list(FILTER_OPERATORS)})
    if operator in ("is_empty", "not_empty"):
        if value is not None:
            raise GridViewError("invalid_filter_value",
                                "%s does not accept a value" % operator,
                                {"operator": operator, "value": value})
        normalized = None
    elif operator in ORDER_OPERATORS:
        if not _finite_number(value):
            raise GridViewError("invalid_filter_value",
                                "%s requires a finite numeric value" % operator,
                                {"operator": operator, "value": value})
        normalized = value
    elif operator == "contains":
        if not isinstance(value, str):
            raise GridViewError("invalid_filter_value",
                                "contains requires a string value",
                                {"operator": operator, "value": value})
        normalized = value
    elif operator in ("in", "not_in"):
        if not isinstance(value, list) or not value:
            raise GridViewError("invalid_filter_value",
                                "%s requires a non-empty list of scalar values" % operator,
                                {"operator": operator, "value": value})
        for item in value:
            if not _valid_scalar(item):
                raise GridViewError("invalid_filter_value",
                                    "%s list items must be finite scalars" % operator,
                                    {"operator": operator, "value": value})
        normalized = list(value)
    else:  # eq / ne
        if not _valid_scalar(value):
            raise GridViewError("invalid_filter_value",
                                "%s requires a finite scalar value" % operator,
                                {"operator": operator, "value": value})
        normalized = value
    return {"column": col, "operator": operator, "value": normalized,
            "match": "all"}


def normalize_sort_keys(keys):
    """Validate list of {column,direction} descriptors (at least one)."""
    if not isinstance(keys, list):
        raise GridViewError("invalid_sort_keys",
                            "sort_keys must be a list",
                            {"sortKeys": keys})
    if not keys:
        raise GridViewError("empty_sort_keys",
                            "sort_keys must be a non-empty list",
                            {"sortKeys": keys})
    out = []
    for idx, item in enumerate(keys):
        if not isinstance(item, dict):
            raise GridViewError("invalid_sort_keys",
                                "each sort key must be an object",
                                {"index": idx, "item": item})
        if "column" not in item:
            raise GridViewError("invalid_sort_column",
                                "sort key requires a column",
                                {"index": idx, "item": item})
        col = parse_column_spec(item.get("column"), "invalid_sort_column")
        direction = item.get("direction", "asc")
        if not isinstance(direction, str) or direction not in SORT_DIRECTIONS:
            raise GridViewError("invalid_sort_direction",
                                "direction must be 'asc' or 'desc'",
                                {"index": idx, "direction": direction})
        out.append({"column": col, "direction": direction})
    return out


def record_effective(rec):
    """Return (value, valueType) for a stored cell record."""
    if rec is None:
        return None, "null"
    if rec.get("valueType") == "formulaText":
        return rec.get("cachedValue"), (rec.get("cachedType") or "null")
    if rec.get("valueType") == "null":
        return None, "null"
    return rec.get("value"), rec.get("valueType")


def _value_equals(value, value_type, target):
    if isinstance(value, bool) or isinstance(target, bool):
        return (isinstance(value, bool) and isinstance(target, bool)
                and value == target)
    if value_type == "number":
        return (_finite_number(value) and _finite_number(target)
                and value == target)
    if isinstance(target, (int, float)) and not isinstance(target, bool):
        return False
    if isinstance(value, str) and isinstance(target, str):
        return value == target
    return value == target


def matches_condition(rec, spec):
    """Evaluate a validated single filter condition against one cell."""
    value, value_type = record_effective(rec)
    operator = spec["operator"]
    target = spec["value"]
    is_empty = value is None or value_type == "null"
    if operator == "is_empty":
        return is_empty
    if operator == "not_empty":
        return not is_empty
    if is_empty:
        return operator in ("ne", "not_in")
    if operator in ORDER_OPERATORS:
        if value_type != "number" or isinstance(value, bool) or not _finite_number(value):
            return False
        left, right = float(value), float(target)
        if operator == "lt":
            return left < right
        if operator == "le":
            return left <= right
        if operator == "gt":
            return left > right
        return left >= right
    if operator == "eq":
        return _value_equals(value, value_type, target)
    if operator == "ne":
        return not _value_equals(value, value_type, target)
    if operator == "contains":
        if value_type in ("text", "date") and isinstance(value, str):
            return target in value
        return False
    if operator in ("in", "not_in"):
        found = any(_value_equals(value, value_type, item) for item in target)
        return found if operator == "in" else not found
    return False


class SortCellKey:
    """Deterministic typed sort key with blanks last in either direction.

    Ascending type order: number < date < text < boolean < error < empty.
    Descending reverses the non-empty order (empty still last).  Text compares
    by casefold then original string, so ties are deterministic.
    """
    __slots__ = ("empty", "rank", "value", "descending")

    def __init__(self, empty, rank, value, descending):
        self.empty = empty
        self.rank = rank
        self.value = value
        self.descending = descending

    def __lt__(self, other):
        if self.empty or other.empty:
            if self.empty and other.empty:
                return False
            return not self.empty
        if self.rank != other.rank:
            base = self.rank < other.rank
            return (not base) if self.descending else base
        if self.value == other.value:
            return False
        base = self.value < other.value
        return (not base) if self.descending else base


def make_sort_key(rec, direction):
    descending = direction == "desc"
    if rec is None:
        return SortCellKey(True, 0, None, descending)
    value, value_type = record_effective(rec)
    if value is None or value_type == "null":
        return SortCellKey(True, 0, None, descending)
    if value_type == "number" and not isinstance(value, bool):
        if _finite_number(value):
            return SortCellKey(False, 0, value, descending)
        return SortCellKey(False, 4, str(value), descending)
    if value_type == "date":
        return SortCellKey(False, 1, str(value), descending)
    if value_type == "text":
        text = str(value)
        return SortCellKey(False, 2, (text.casefold(), text), descending)
    if value_type == "boolean":
        return SortCellKey(False, 3, 1 if value else 0, descending)
    if value_type == "error":
        return SortCellKey(False, 4, str(value), descending)
    return SortCellKey(False, 4, str(value), descending)


A04_PROFILE = {
    "profileId": "excel-filter-sort-v1",
    "label": "A04 筛选与多列排序（内部无头扩展）",
    "referenceKind": "internal-headless-profile",
    "task": "EXT-A04",
    "catalogId": "A04",
    "gapCardId": "GAP-EXT-excel-A04-macos-arm64",
    "notRealDesktopAcceptance": True,
}

A04_CAPABILITIES = [
    {"id": "a04_filter_hide_query_clear", "status": "supported",
     "label": "按列/条件/值隐藏部分行、查询可见与隐藏行、清除筛选恢复全部行",
     "publicApi": "GridSession.apply_filter/clear_filter/get_filter/visible_row_ids/hidden_row_ids",
     "note": "底层行/值/公式/行身份不删除不修改；清除筛选后全部行可见。"},
    {"id": "a04_multicolumn_stable_sort_visible", "status": "supported",
     "label": "隐藏部分行后对可见行按至少两个排序列 asc/desc 稳定排序",
     "publicApi": "GridSession.sort_rows",
     "note": "可见行占据原可见行槽位排序，隐藏行槽位与内容保持；等键保留排序前物理行顺序（稳定 tie-break）；空值总在最后。"},
    {"id": "a04_whole_row_identity_formula_external", "status": "supported",
     "label": "整行记录（类型/文本编号/日期/公式及缓存）与稳定 row-000N 身份跟随，公式重算/引用语义与外部引用保持",
     "publicApi": "GridSession.row_records/row_identity_map; sort_rows.rowMapping",
     "note": "相对行引用按(toRow-fromRow)平移，$-锁定/绝对引用不变，排序后全表重算；GridLinkHub 协调外部链接并刷新缓存。"},
    {"id": "a04_snapshot_undo_atomic_errors", "status": "supported",
     "label": "筛选/排序状态与行身份进快照重开、撤销/重做、PACT 信封与失败原子回滚",
     "publicApi": "GridSession.snapshot/undo/redo; Workbook.to_snapshot/from_snapshot",
     "note": "旧无扩展快照保持原顶层形状可读；非法筛选/非法列/坏类型/非法方向/空排序列返回 PACT ErrorResponse 且无部分修改。"},
    {"id": "a04_single_condition_stateless_filter_and_used_range_sort",
     "status": "limited_degradation",
     "label": "每表仅单条件筛选（无多条件/自动重筛选/列筛选下拉），排序覆盖已用行范围而无表头/命名表检测",
     "publicApi": "GridSession.apply_filter/sort_rows",
     "note": "隐藏集合在 apply_filter 时按条件求值并随快照保存，编辑后需重新 apply_filter 才更新；适合内部无头夹具，不等同真实 Excel 自动筛选。"},
    {"id": "a04_native_excel_autofilter_table_objects_and_extended_sorts",
     "status": "unsupported",
     "label": "Excel 原生表对象/自动筛选按钮/按颜色或自定义列表/自然排序/多区域筛选与排序",
     "publicApi": "—",
     "note": "未实现，不冒称原生 Excel 行为。"},
    {"id": "a04_real_excel_wps_desktop_comparison_gui",
     "status": "unverified_external",
     "label": "真实 Excel/WPS 桌面筛选排序对拍、GUI/快捷键/筛选下拉/打印/录屏",
     "publicApi": "—",
     "note": "未启动任何外部桌面软件或 GUI，未读写真实工作簿/配置；A04 仅内部无头范围。"},
]

A04_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "policy": ("headless boundary: no Excel/WPS/GUI launch; no external desktop software executed; "
               "no real user workbook/config read or written; only synthetic in-memory workbooks"),
    "softwareStatement": ("Microsoft Excel and WPS Office desktop software were not launched; "
                          "real filter/sort behaviour, shortcuts, dropdowns and print were not compared"),
    "requiredForVerification": "owner-approved isolated desktop window/VM with synthetic sandbox workbook copies",
    "profiles": ["Excel", "WPS"],
}


def a04_capability_report():
    counts = {"supported": 0, "limited_degradation": 0, "unsupported": 0,
              "unverified_external": 0}
    for item in A04_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": copy.deepcopy(A04_PROFILE),
        "capabilities": copy.deepcopy(A04_CAPABILITIES),
        "summary": counts,
        "total": len(A04_CAPABILITIES),
        "disclaimer": ("A04 仅内部无头范围；real Excel/WPS comparison/GUI/shortcuts/filter dropdown/print "
                       "未验（unverified_external），未启动任何外部桌面软件。"),
        "unverifiedExternal": copy.deepcopy(A04_UNVERIFIED_EXTERNAL),
    }
