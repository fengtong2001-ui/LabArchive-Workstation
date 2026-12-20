"""Deterministic geometric gates for flow events (stdlib only, closed boundary rule).

Boundary rule for both rectangle and polygon gates: a point on the boundary
(edge or vertex) is INCLUDED; rectangle uses x_min <= x <= x_max and
y_min <= y <= y_max.  Coordinates are in channel units as stored in the session.
"""
from __future__ import annotations

import math

EPS = 1e-12
BOUNDARY_RULE = "inclusive"


class GateError(ValueError):
    def __init__(self, message, reason="invalid_gate", details=None):
        super().__init__(message)
        self.reason = reason
        self.details = dict(details or {})


def is_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def normalize_rectangle(x_min, x_max, y_min, y_max):
    vals = {"x_min": x_min, "x_max": x_max, "y_min": y_min, "y_max": y_max}
    out = {}
    for key, value in vals.items():
        if not is_number(value):
            raise GateError("%s must be a finite number" % key, "invalid_gate_bounds",
                            {"property": key, "value": repr(value)})
        out[key] = float(value)
    if out["x_min"] >= out["x_max"]:
        raise GateError("rectangle x_min must be < x_max", "invalid_gate_bounds",
                        {"xMin": out["x_min"], "xMax": out["x_max"]})
    if out["y_min"] >= out["y_max"]:
        raise GateError("rectangle y_min must be < y_max", "invalid_gate_bounds",
                        {"yMin": out["y_min"], "yMax": out["y_max"]})
    return out


def _point(value, index):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise GateError("vertex %d must be [x, y]" % index, "invalid_polygon",
                        {"vertexIndex": index})
    x, y = value
    if not is_number(x) or not is_number(y):
        raise GateError("vertex %d coordinates must be finite numbers" % index,
                        "invalid_polygon", {"vertexIndex": index})
    return [float(x), float(y)]


def _cross(ax, ay, bx, by, cx, cy):
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _on_segment(px, py, ax, ay, bx, by):
    length = math.hypot(bx - ax, by - ay)
    if abs(_cross(ax, ay, bx, by, px, py)) > EPS * max(1.0, length):
        return False
    dot = (px - ax) * (px - bx) + (py - ay) * (py - by)
    return dot <= EPS * max(1.0, (bx - ax) ** 2 + (by - ay) ** 2)


def _segments_intersect(a, b, c, d):
    ax, ay = a
    bx, by = b
    cx, cy = c
    dx, dy = d
    o1 = _cross(ax, ay, bx, by, cx, cy)
    o2 = _cross(ax, ay, bx, by, dx, dy)
    o3 = _cross(cx, cy, dx, dy, ax, ay)
    o4 = _cross(cx, cy, dx, dy, bx, by)
    scale1 = max(1.0, math.hypot(bx - ax, by - ay))
    scale2 = max(1.0, math.hypot(dx - cx, dy - cy))

    def sign_zero(v, scale):
        return 0 if abs(v) <= EPS * scale else (1 if v > 0 else -1)

    s1 = sign_zero(o1, scale1)
    s2 = sign_zero(o2, scale1)
    s3 = sign_zero(o3, scale2)
    s4 = sign_zero(o4, scale2)
    if s1 == 0 and _on_segment(cx, cy, ax, ay, bx, by):
        return True
    if s2 == 0 and _on_segment(dx, dy, ax, ay, bx, by):
        return True
    if s3 == 0 and _on_segment(ax, ay, cx, cy, dx, dy):
        return True
    if s4 == 0 and _on_segment(bx, by, cx, cy, dx, dy):
        return True
    return s1 != s2 and s3 != s4


def normalize_polygon(vertices):
    if not isinstance(vertices, (list, tuple)):
        raise GateError("vertices must be a list of [x, y] points", "invalid_polygon")
    pts = [_point(v, i) for i, v in enumerate(vertices)]
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3:
        raise GateError("polygon requires at least 3 distinct vertices", "invalid_polygon",
                        {"vertexCount": len(pts)})
    for i in range(len(pts)):
        if pts[i] == pts[(i + 1) % len(pts)]:
            raise GateError("polygon has duplicate consecutive vertices", "invalid_polygon",
                            {"vertexIndex": i})
    n = len(pts)
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        for j in range(i + 1, n):
            if j == i or (j + 1) % n == i or j == (i + 1) % n:
                continue
            c = pts[j]
            d = pts[(j + 1) % n]
            if _segments_intersect(a, b, c, d):
                raise GateError("polygon edges intersect (self-intersecting)",
                                "self_intersecting_polygon",
                                {"edgeA": i, "edgeB": j})
    area2 = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        area2 += x1 * y2 - x2 * y1
    if abs(area2) <= EPS:
        raise GateError("polygon is degenerate (zero area)", "degenerate_polygon",
                        {"area2": area2})
    return pts


def rectangle_bbox(params):
    return (params["x_min"], params["y_min"], params["x_max"], params["y_max"])


def polygon_bbox(vertices):
    xs = [p[0] for p in vertices]
    ys = [p[1] for p in vertices]
    return (min(xs), min(ys), max(xs), max(ys))


def gate_bbox(gate):
    if gate["kind"] == "rectangle":
        return rectangle_bbox(gate["parameters"])
    return polygon_bbox(gate["parameters"]["vertices"])


def bbox_overlap(a, b):
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def point_in_rectangle(params, x, y):
    return (params["x_min"] <= x <= params["x_max"]
            and params["y_min"] <= y <= params["y_max"])


def point_in_polygon(vertices, px, py):
    n = len(vertices)
    for i in range(n):
        ax, ay = vertices[i]
        bx, by = vertices[(i + 1) % n]
        if _on_segment(px, py, ax, ay, bx, by):
            return True
    inside = False
    for i in range(n):
        x1, y1 = vertices[i]
        x2, y2 = vertices[(i + 1) % n]
        if (y1 > py) != (y2 > py):
            x_at_y = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
            if px < x_at_y:
                inside = not inside
    return inside


def point_in_gate(gate, x, y):
    if gate["kind"] == "rectangle":
        return point_in_rectangle(gate["parameters"], x, y)
    return point_in_polygon(gate["parameters"]["vertices"], x, y)


__all__ = [
    "BOUNDARY_RULE", "EPS", "GateError", "bbox_overlap", "gate_bbox",
    "is_number", "normalize_polygon", "normalize_rectangle", "point_in_gate",
    "point_in_polygon", "point_in_rectangle",
]
