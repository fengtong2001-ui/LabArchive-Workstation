"""Graph model for Prism editor (MOD-C): series data, point shapes/styles, plain outputs.

The graph model consumes table cells / plain summary fields only; it never imports
stats workers or private computation types.  Style state is kept separate from source
data updates so data edits and undo/redo preserve point shapes and colors.
"""
from __future__ import annotations

import copy
import math
import re

from .envelope import error_response, ok

POINT_SHAPES = ("circle", "square", "triangle", "diamond", "cross")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
DEFAULT_COLORS = ["#195BBD", "#D9534F", "#2E8B57", "#7B5EA7", "#C77C02"]
DEFAULT_STYLE = {"pointShape": "circle", "color": "#195BBD", "pointSize": 6.0, "lineWidth": 1.5}
STYLE_KEYS = ("pointShape", "color", "pointSize", "lineWidth")


class GraphModel:
    def __init__(self, graph_id="graph-s1", title="S1 Graph"):
        self.graph_id = graph_id
        self.title = title
        self.series_order = []
        self.series = {}
        self.styles = {}
        self.style_revision = 0
        self.data_version = None
        self.result_version = None
        self.input_digest = None
        self.result_fields = None
        self.sync_count = 0

    def _default_style(self, index):
        style = dict(DEFAULT_STYLE)
        style["color"] = DEFAULT_COLORS[index % len(DEFAULT_COLORS)]
        return style

    def ensure_series(self, series_id):
        if series_id not in self.styles:
            self.styles[series_id] = self._default_style(len(self.styles))
        return self.styles[series_id]

    def sync_from_table(self, table, column_ids, data_version, input_digest,
                        result_version=None, result_fields=None):
        self.series_order = list(column_ids)
        new_series = {}
        for index, cid in enumerate(self.series_order):
            col = table.column(cid)
            self.ensure_series(cid)
            points = []
            for row in table.rows:
                state = table.cell_state(cid, row)
                points.append({"row": row, "state": state,
                               "value": table.cell_value(cid, row),
                               "plotted": state == "value"})
            new_series[cid] = {"seriesId": cid, "name": (col or {}).get("name", cid),
                               "points": points}
        self.series = new_series
        # drop styles for columns no longer present? keep for reopen? only retain active series
        self.styles = {cid: self.styles.get(cid) or self._default_style(i)
                       for i, cid in enumerate(self.series_order)}
        self.data_version = data_version
        self.result_version = result_version
        self.input_digest = input_digest
        self.result_fields = copy.deepcopy(result_fields) if result_fields is not None else None
        self.sync_count += 1
        return self.to_public()

    def set_style(self, series_id, **patch):
        if series_id not in self.styles:
            return error_response("not_found", f"series {series_id!r} not found",
                                  reason="series_not_found",
                                  details={"seriesId": series_id})
        if not patch:
            return error_response("invalid_request", "style patch is empty",
                                  reason="empty_style_patch")
        new_style = copy.deepcopy(self.styles[series_id])
        for key, value in patch.items():
            if key not in STYLE_KEYS:
                return error_response("invalid_request", f"unknown style key {key!r}",
                                      reason="unknown_style_key", details={"key": key})
            if key == "pointShape":
                if value not in POINT_SHAPES:
                    return error_response("validation_failed", f"unsupported pointShape {value!r}",
                                          reason="invalid_point_shape",
                                          details={"supported": list(POINT_SHAPES)})
            elif key == "color":
                if not isinstance(value, str) or not COLOR_RE.match(value):
                    return error_response("validation_failed", f"invalid color {value!r}",
                                          reason="invalid_color")
            elif key == "pointSize":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not (1 <= float(value) <= 100):
                    return error_response("validation_failed", "pointSize must be 1..100",
                                          reason="invalid_point_size")
                value = float(value)
            elif key == "lineWidth":
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not (0 <= float(value) <= 20):
                    return error_response("validation_failed", "lineWidth must be 0..20",
                                          reason="invalid_line_width")
                value = float(value)
            new_style[key] = value
        self.styles[series_id] = new_style
        self.style_revision += 1
        return ok(graphId=self.graph_id, seriesId=series_id,
                  style=copy.deepcopy(new_style), styleRevision=self.style_revision,
                  dataVersion=self.data_version)

    def styles_snapshot(self):
        return {"seriesOrder": list(self.series_order),
                "styles": copy.deepcopy(self.styles),
                "styleRevision": self.style_revision}

    def restore_styles(self, snapshot):
        if not isinstance(snapshot, dict):
            return
        styles = snapshot.get("styles") or {}
        for cid, style in styles.items():
            if isinstance(style, dict):
                self.styles[cid] = copy.deepcopy(style)
        self.style_revision = int(snapshot.get("styleRevision", 0))

    def to_public(self):
        return {
            "schema": "prism.graph.v1",
            "graphId": self.graph_id,
            "title": self.title,
            "dataVersion": self.data_version,
            "resultVersion": self.result_version,
            "inputDigest": self.input_digest,
            "styleRevision": self.style_revision,
            "series": [
                {"seriesId": cid, "name": self.series[cid]["name"],
                 "points": copy.deepcopy(self.series[cid]["points"]),
                 "style": copy.deepcopy(self.styles[cid])}
                for cid in self.series_order
            ],
            "analysisSummary": copy.deepcopy(self.result_fields),
        }

    def render_svg(self):
        """Deterministic SVG rendering of plotted points using stored series styles."""
        width, height = 340, 220
        left, right, top, bottom = 44, 324, 20, 186
        all_vals = []
        for cid in self.series_order:
            for pt in self.series[cid]["points"]:
                if pt["plotted"] and isinstance(pt["value"], (int, float)) and not isinstance(pt["value"], bool):
                    all_vals.append(float(pt["value"]))
        low = min(all_vals) if all_vals else 0.0
        high = max(all_vals) if all_vals else 1.0
        if high == low:
            high = low + 1.0
        span = high - low
        pad = span * 0.1
        y_low, y_high = low - pad, high + pad
        n_series = max(1, len(self.series_order))
        parts = [
            '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">'
            % (width, height, width, height),
            '<title>%s data=%s result=%s</title>' % (
                self.graph_id, self.data_version, self.result_version),
            '<rect width="%d" height="%d" fill="#ffffff"/>' % (width, height),
            '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#3c3c3c"/>' % (left, bottom, right, bottom),
            '<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#3c3c3c"/>' % (left, top, left, bottom),
        ]
        for si, cid in enumerate(self.series_order):
            style = self.styles[cid]
            color = style["color"]
            shape = style["pointShape"]
            size = float(style["pointSize"])
            cx_base = left + (right - left) * (si + 0.5) / n_series
            points = [pt for pt in self.series[cid]["points"] if pt["plotted"]]
            n_pts = max(1, len(points))
            for pi, pt in enumerate(points):
                value = float(pt["value"])
                y = bottom - (value - y_low) / (y_high - y_low) * (bottom - top)
                x = cx_base + (pi - (n_pts - 1) / 2.0) * min(size + 4, 14)
                if shape == "circle":
                    parts.append('<circle cx="%.2f" cy="%.2f" r="%.2f" fill="%s"/>' % (x, y, size / 2.0, color))
                elif shape == "square":
                    half = size / 2.0
                    parts.append('<rect x="%.2f" y="%.2f" width="%.2f" height="%.2f" fill="%s"/>' % (
                        x - half, y - half, size, size, color))
                elif shape == "triangle":
                    half = size / 2.0
                    parts.append('<polygon points="%.2f,%.2f %.2f,%.2f %.2f,%.2f" fill="%s"/>' % (
                        x, y - half, x - half, y + half, x + half, y + half, color))
                elif shape == "diamond":
                    half = size / 2.0
                    parts.append('<polygon points="%.2f,%.2f %.2f,%.2f %.2f,%.2f %.2f,%.2f" fill="%s"/>' % (
                        x, y - half, x + half, y, x, y + half, x - half, y, color))
                else:
                    half = size / 2.0
                    parts.append('<path d="M%.2f %.2f L%.2f %.2f M%.2f %.2f L%.2f %.2f" stroke="%s" stroke-width="%.2f"/>' % (
                        x - half, y - half, x + half, y + half, x - half, y + half, x + half, y - half,
                        color, max(1.0, size / 4.0)))
            parts.append('<text x="%.2f" y="%d" font-size="9" text-anchor="middle" fill="#202733">%s</text>' % (
                cx_base, bottom + 16, cid))
        parts.append('</svg>')
        return "".join(parts)
