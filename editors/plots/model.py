"""Validation and style/axis helpers for the Origin-style plots editor (stdlib only)."""
from __future__ import annotations

import copy
import math
import re

ROLES = ("x", "y", "error", "ignore")
ROLE_MEANINGS = {
    "x": "X coordinate field",
    "y": "Y value field",
    "error": "Y error-bar magnitude field (non-negative)",
    "ignore": "retained column not bound to plot curves",
}
AXIS_KINDS = ("x", "y")
AXIS_POSITIONS = {"x": ("bottom", "top"), "y": ("left", "right")}
AXIS_PATCH_KEYS = ("title", "unit", "min", "max", "tickMajor", "tickMinor",
                   "position", "visible")
LINE_STYLES = ("solid", "dash", "dot", "dashdot")
SYMBOLS = ("circle", "square", "triangle", "diamond", "cross", "none")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
DEFAULT_CURVE_STYLE = {
    "color": "#195BBD", "lineStyle": "solid", "lineWidth": 1.5,
    "symbol": "circle", "symbolSize": 6.0, "errorBars": True,
}
DEFAULT_FIT_CURVE_STYLE = {
    "color": "#D9534F", "lineStyle": "dash", "lineWidth": 1.5,
    "symbol": "none", "symbolSize": 6.0, "errorBars": False,
}
STYLE_KEYS = tuple(DEFAULT_CURVE_STYLE)


class ModelError(ValueError):
    def __init__(self, code, message, reason=None, details=None, recoverable=False,
                 actions=("none",)):
        super().__init__(message)
        self.code = code
        self.message = message
        self.reason = reason or code
        self.details = dict(details or {})
        self.recoverable = bool(recoverable)
        self.actions = tuple(actions)


def is_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def clean_text(value, field_name, max_length=200):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ModelError("invalid_request", "%s must be a string" % field_name,
                          reason="invalid_text", details={"field": field_name})
    text = value.strip()
    if len(text) > max_length:
        raise ModelError("validation_failed", "%s is too long" % field_name,
                          reason="text_too_long",
                          details={"field": field_name, "maxLength": max_length})
    return text


def normalize_values(values, role="ignore", allow_none=True):
    if not isinstance(values, (list, tuple)):
        raise ModelError("invalid_request", "field values must be a list or tuple",
                         reason="invalid_values")
    out = []
    for index, value in enumerate(values):
        if value is None:
            if not allow_none:
                raise ModelError("validation_failed", "null value is not allowed here",
                                 reason="invalid_values",
                                 details={"index": index})
            out.append(None)
            continue
        if not is_number(value):
            raise ModelError("validation_failed", "field value must be a finite number or null",
                             reason="invalid_values",
                             details={"index": index, "value": repr(value)})
        out.append(float(value))
    if role == "error":
        for index, value in enumerate(out):
            if value is not None and value < 0.0:
                raise ModelError("validation_failed", "error column values must be non-negative",
                                 reason="invalid_error_values",
                                 details={"index": index, "value": value})
    return out


def validate_role(role):
    if role not in ROLES:
        raise ModelError("validation_failed", "unknown field role %r" % (role,),
                         reason="invalid_role",
                         details={"role": role, "supported": list(ROLES)})
    return role


def normalize_style(style=None, base=None):
    base_style = copy.deepcopy(base if base is not None else DEFAULT_CURVE_STYLE)
    if style is None:
        return base_style
    if not isinstance(style, dict):
        raise ModelError("invalid_request", "curve style must be an object",
                         reason="invalid_style")
    out = copy.deepcopy(base_style)
    for key, value in style.items():
        if key not in STYLE_KEYS:
            raise ModelError("invalid_request", "unknown curve style key %r" % (key,),
                             reason="invalid_style",
                             details={"key": key, "supported": list(STYLE_KEYS)})
        if key == "color":
            if not isinstance(value, str) or not COLOR_RE.match(value):
                raise ModelError("validation_failed", "color must match #RRGGBB",
                                 reason="invalid_color", details={"color": repr(value)})
            out[key] = value.upper()
        elif key == "lineStyle":
            if value not in LINE_STYLES:
                raise ModelError("validation_failed", "unsupported lineStyle %r" % (value,),
                                 reason="invalid_line_style",
                                 details={"supported": list(LINE_STYLES)})
            out[key] = value
        elif key == "lineWidth":
            if not is_number(value) or not (0.1 <= float(value) <= 20.0):
                raise ModelError("validation_failed", "lineWidth must be in 0.1..20",
                                 reason="invalid_line_width")
            out[key] = float(value)
        elif key == "symbol":
            if value not in SYMBOLS:
                raise ModelError("validation_failed", "unsupported symbol %r" % (value,),
                                 reason="invalid_symbol",
                                 details={"supported": list(SYMBOLS)})
            out[key] = value
        elif key == "symbolSize":
            if not is_number(value) or not (1.0 <= float(value) <= 100.0):
                raise ModelError("validation_failed", "symbolSize must be in 1..100",
                                 reason="invalid_symbol_size")
            out[key] = float(value)
        elif key == "errorBars":
            if not isinstance(value, bool):
                raise ModelError("validation_failed", "errorBars must be boolean",
                                 reason="invalid_error_bars")
            out[key] = value
    return out


def default_layer():
    return {"layerId": "layer-0001", "name": "Layer 1", "visible": True,
            "xAxisId": "x-axis-0001", "yAxisId": "y-axis-0001",
            "legendVisible": True}


def default_axis(kind, axis_id, position=None):
    if kind not in AXIS_KINDS:
        raise ModelError("validation_failed", "unknown axis kind %r" % (kind,),
                         reason="invalid_axis_kind")
    pos = position or ("bottom" if kind == "x" else "left")
    if pos not in AXIS_POSITIONS[kind]:
        raise ModelError("validation_failed", "invalid position %r for %s axis" % (pos, kind),
                         reason="invalid_axis_position",
                         details={"kind": kind, "position": pos,
                                  "supported": list(AXIS_POSITIONS[kind])})
    return {
        "axisId": axis_id, "kind": kind, "position": pos,
        "title": "X" if kind == "x" else "Y", "unit": "",
        "min": 0.0, "max": 10.0, "tickMajor": 2.0, "tickMinor": 1.0,
        "visible": True, "scale": "linear",
    }


def apply_axis_patch(axis, patch):
    if not isinstance(patch, dict):
        raise ModelError("invalid_request", "axis patch must be an object",
                         reason="invalid_axis_patch")
    if not patch:
        raise ModelError("invalid_request", "axis patch is empty",
                         reason="empty_patch")
    out = copy.deepcopy(axis)
    for key, value in patch.items():
        if key not in AXIS_PATCH_KEYS:
            raise ModelError("invalid_request", "unknown axis property %r" % (key,),
                             reason="invalid_axis_property",
                             details={"property": key, "supported": list(AXIS_PATCH_KEYS)})
        if key in ("title", "unit"):
            out[key] = clean_text(value, key)
        elif key == "position":
            if value not in AXIS_POSITIONS[axis["kind"]]:
                raise ModelError("validation_failed", "invalid axis position %r" % (value,),
                                 reason="invalid_axis_position",
                                 details={"kind": axis["kind"], "position": value,
                                          "supported": list(AXIS_POSITIONS[axis["kind"]])})
            out[key] = value
        elif key == "visible":
            if not isinstance(value, bool):
                raise ModelError("validation_failed", "visible must be boolean",
                                 reason="invalid_axis_visibility")
            out[key] = value
        else:
            if not is_number(value):
                raise ModelError("validation_failed", "%s must be a finite number" % key,
                                 reason="invalid_axis_number",
                                 details={"property": key, "value": repr(value)})
            out[key] = float(value)
    if out["min"] >= out["max"]:
        raise ModelError("validation_failed", "axis min must be < max",
                         reason="invalid_axis_range",
                         details={"min": out["min"], "max": out["max"]})
    if out["tickMajor"] <= 0.0:
        raise ModelError("validation_failed", "tickMajor must be > 0",
                         reason="invalid_tick_spacing",
                         details={"tickMajor": out["tickMajor"]})
    if out["tickMinor"] < 0.0 or out["tickMinor"] > out["tickMajor"]:
        raise ModelError("validation_failed", "tickMinor must be in 0..tickMajor",
                         reason="invalid_tick_spacing",
                         details={"tickMinor": out["tickMinor"],
                                  "tickMajor": out["tickMajor"]})
    return out
