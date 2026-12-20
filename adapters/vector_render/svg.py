"""Deterministic read-only SVG renderer for vector.document.v1 snapshots (MOD-K).

Stdlib only (copy/hashlib/json/math + sibling envelope); no filesystem/network/
GUI access, no external fonts, no rasterization.  Unsupported formats/options/
features return explicit PACT unsupported_capability ErrorResponse instead of
silently degrading.
"""
from __future__ import annotations

import copy
import math

from .envelope import CONTRACT_VERSION, error_response, ok, sha256_hex

RENDERER_NAME = "adapters.vector_render"
RENDERER_VERSION = "1.0.0"
SVG_SCHEMA = "vector.svg.v1"
DOCUMENT_SCHEMA = "vector.document.v1"
DEFAULT_STYLE = {"fill": "#1F77B4", "stroke": "#000000", "strokeWidth": 1.0}
DEFAULT_FRAME_STYLE = {"fill": "#FFFFFF", "stroke": "#222222", "strokeWidth": 1.0}
UNSUPPORTED_OPTION_KEYS = (
    "externalFont", "fontFamily", "embedFont", "rasterize", "dpi", "mask",
    "clip", "clipping", "opacity", "cmyk", "colorProfile", "filter", "pdf",
    "png", "ai",
)


def _err(code, message, reason, details=None):
    return error_response(code, message, reason=reason, details=details,
                          trace_id="vector-render-%s" % reason)


def _is_num(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _fmt(value):
    num = float(value)
    if abs(num) < 1e-12:
        num = 0.0
    text = ("%.6f" % num).rstrip("0").rstrip(".")
    if text in ("", "-0"):
        text = "0"
    return text


def _esc(value):
    text = str(value)
    return (text.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;")
            .replace("'", "&#39;"))


def _color(value, fallback):
    if (isinstance(value, str) and len(value) == 7 and value.startswith("#")
            and all(c in "0123456789abcdefABCDEF" for c in value[1:])):
        return value
    return fallback


def _style(obj, base):
    raw = obj.get("style") if isinstance(obj.get("style"), dict) else {}
    width = raw.get("strokeWidth", base["strokeWidth"])
    if not _is_num(width) or float(width) < 0.0:
        width = base["strokeWidth"]
    return {
        "fill": _color(raw.get("fill"), base["fill"]),
        "stroke": _color(raw.get("stroke"), base["stroke"]),
        "strokeWidth": float(width),
    }


def capabilities():
    return {
        "contractVersion": CONTRACT_VERSION,
        "renderer": {"name": RENDERER_NAME, "version": RENDERER_VERSION,
                     "schema": SVG_SCHEMA},
        "formats": {
            "svg": {
                "level": "deterministic-svg-text-subset",
                "supported": [
                    "single-artboard deterministic SVG text/bytes",
                    "artboard background and viewBox",
                    "layer order and object paint/z-order",
                    "locked visible objects exported with data-locked markers",
                    "invisible layers/objects skipped explicitly",
                    "rect and ellipse basic shapes with geometry/style",
                    "data frame outer box, panel label text and bars/points content",
                    "deterministic numeric formatting and SHA-256 output digest",
                ],
                "degraded": [
                    "generic sans-serif panel-label text only; no embedded fonts",
                    "plain #RRGGBB colours with no colour management",
                    "bars/points data frames have a fixed deterministic layout",
                ],
                "rejectedWith": {
                    "unsupported_capability": [
                        "pdf_export", "raster_export (png/jpg/tiff)",
                        "ai_native_format (.ai/.ait)",
                        "paths_anchors_bezier_boolean (K04)",
                        "typography_font_substitution (K05)",
                        "full_scientific_svg_features / external fonts (K06)",
                        "color_management_opacity_masks_clipping (K07)",
                        "unsupported_render_options",
                    ],
                    "unsupported_format": ["unknown document schema"],
                },
            },
        },
        "featureMatrix": [
            {"id": "svg_rect_ellipse_bars_points", "status": "supported"},
            {"id": "svg_layers_order_locked_invisible_rules", "status": "supported"},
            {"id": "svg_panel_labels_plain_text", "status": "supported"},
            {"id": "K04_paths_anchors_bezier_boolean", "status": "unsupported_capability"},
            {"id": "K05_typography_font_substitution", "status": "unsupported_capability"},
            {"id": "K06_pdf_raster_export_and_full_svg", "status": "unsupported_capability"},
            {"id": "K07_color_management_masks_clipping", "status": "unsupported_capability"},
            {"id": "K08_adobe_illustrator_ai_native_roundtrip", "status": "unsupported_capability"},
            {"id": "illustrator_desktop_native_ai_external", "status": "unverified_external"},
        ],
        "supportedFormats": ["svg"],
        "supportedOptions": [],
        "noExternalResources": True,
        "noBitmapRasterization": True,
        "noExternalFonts": True,
        "originalWriteEnabled": False,
    }


def _validate_snapshot(snapshot):
    if not isinstance(snapshot, dict):
        return _err("validation_failed", "snapshot must be an object",
                    "invalid_snapshot")
    if snapshot.get("schema") != DOCUMENT_SCHEMA:
        return _err("unsupported_format",
                    "snapshot schema is not vector.document.v1",
                    "unsupported_snapshot_schema",
                    {"schema": repr(snapshot.get("schema"))})
    version = snapshot.get("contractVersion")
    if not isinstance(version, str) or version.split(".", 1)[0] != "1":
        return _err("unsupported_version", "unsupported snapshot contractVersion",
                    "unsupported_version",
                    {"contractVersion": repr(version)})
    for key in ("artboards", "layers", "objects"):
        if not isinstance(snapshot.get(key), dict):
            return _err("validation_failed", f"snapshot missing object map {key}",
                        "invalid_snapshot", {"field": key})
    if not isinstance(snapshot.get("artboardOrder"), list):
        return _err("validation_failed", "snapshot missing artboardOrder",
                    "invalid_snapshot", {"field": "artboardOrder"})
    return None


def _shape_markup(obj, locked_attr, layer_id, z_index):
    shape_type = obj.get("shapeType")
    if shape_type not in ("rect", "ellipse"):
        return None, _err("unsupported_capability",
                          f"unsupported shape type {shape_type!r}",
                          "unsupported_shape_type",
                          {"shapeType": repr(shape_type)})
    for field in ("x", "y", "width", "height"):
        if not _is_num(obj.get(field)):
            return None, _err("validation_failed",
                              f"shape {obj.get('objectId')!r} has invalid {field}",
                              "invalid_snapshot", {"field": field})
    if float(obj["width"]) <= 0.0 or float(obj["height"]) <= 0.0:
        return None, _err("validation_failed",
                          f"shape {obj.get('objectId')!r} has non-positive size",
                          "invalid_snapshot")
    style = _style(obj, DEFAULT_STYLE)
    x, y = float(obj["x"]), float(obj["y"])
    w, h = float(obj["width"]), float(obj["height"])
    attrs = {
        "data-object-id": obj.get("objectId"),
        "data-object-kind": "shape",
        "data-shape-type": shape_type,
        "data-layer-id": layer_id,
        "data-z-index": str(z_index),
        "data-locked": "true" if locked_attr else "false",
    }
    open_tag = "    <g " + " ".join('%s="%s"' % (k, _esc(v))
                                     for k, v in attrs.items()) + ">"
    if shape_type == "rect":
        geom = ('      <rect x="%s" y="%s" width="%s" height="%s" fill="%s" '
                'stroke="%s" stroke-width="%s"/>'
                % (_fmt(x), _fmt(y), _fmt(w), _fmt(h), style["fill"],
                   style["stroke"], _fmt(style["strokeWidth"])))
    else:
        geom = ('      <ellipse cx="%s" cy="%s" rx="%s" ry="%s" fill="%s" '
                'stroke="%s" stroke-width="%s"/>'
                % (_fmt(x + w / 2.0), _fmt(y + h / 2.0), _fmt(w / 2.0),
                   _fmt(h / 2.0), style["fill"], style["stroke"],
                   _fmt(style["strokeWidth"])))
    return [open_tag, geom, "    </g>"], None


def _frame_markup(obj, locked_attr, layer_id, z_index):
    for field in ("x", "y", "width", "height"):
        if not _is_num(obj.get(field)):
            return None, _err("validation_failed",
                              f"frame {obj.get('objectId')!r} has invalid {field}",
                              "invalid_snapshot", {"field": field})
    if float(obj["width"]) <= 0.0 or float(obj["height"]) <= 0.0:
        return None, _err("validation_failed",
                          f"frame {obj.get('objectId')!r} has non-positive size",
                          "invalid_snapshot")
    binding = obj.get("binding")
    content = obj.get("content")
    if not isinstance(binding, dict) or not isinstance(content, dict):
        return None, _err("validation_failed",
                          f"frame {obj.get('objectId')!r} missing binding/content",
                          "invalid_snapshot")
    kind = content.get("kind")
    if kind not in ("bars", "points"):
        return None, _err("unsupported_capability",
                          f"unsupported frame content kind {kind!r}",
                          "unsupported_frame_data_kind",
                          {"kind": repr(kind)})
    style = _style(obj, DEFAULT_FRAME_STYLE)
    x, y = float(obj["x"]), float(obj["y"])
    w, h = float(obj["width"]), float(obj["height"])
    attrs = {
        "data-object-id": obj.get("objectId"),
        "data-object-kind": "dataFrame",
        "data-layer-id": layer_id,
        "data-z-index": str(z_index),
        "data-locked": "true" if locked_attr else "false",
        "data-link-id": obj.get("linkId"),
        "data-panel-label": obj.get("panelLabel"),
        "data-source-id": binding.get("sourceId"),
        "data-source-version": binding.get("sourceVersion"),
        "data-binding-version": binding.get("bindingVersion"),
        "data-content-digest": binding.get("contentDigest"),
        "data-frozen": "true" if binding.get("frozen") else "false",
    }
    lines = [
        "    <g " + " ".join('%s="%s"' % (k, _esc(v))
                            for k, v in attrs.items()) + ">",
        '      <rect data-role="frame-outer" x="%s" y="%s" width="%s" '
        'height="%s" fill="%s" stroke="%s" stroke-width="%s"/>'
        % (_fmt(x), _fmt(y), _fmt(w), _fmt(h), style["fill"], style["stroke"],
           _fmt(style["strokeWidth"])),
    ]
    label_font = min(18.0, max(10.0, h * 0.1))
    lines.append(
        '      <text data-role="panel-label" x="%s" y="%s" '
        'font-family="sans-serif" font-size="%s" fill="#222222">%s</text>'
        % (_fmt(x + 12.0), _fmt(y + 22.0), _fmt(label_font),
           _esc(obj.get("panelLabel", ""))))
    inner_x = x + 16.0
    inner_y = y + 32.0
    inner_w = max(0.0, w - 32.0)
    inner_h = max(0.0, h - 54.0)
    lines.append('      <g data-role="frame-content" data-content-kind="%s">'
                 % _esc(kind))
    if kind == "bars":
        categories = content.get("categories")
        values = content.get("values")
        if (not isinstance(categories, list) or not isinstance(values, list)
                or not values or len(categories) != len(values)
                or not all(_is_num(v) and float(v) >= 0.0 for v in values)):
            return None, _err("validation_failed", "frame bars data is invalid",
                              "invalid_snapshot")
        max_val = max([float(v) for v in values] + [0.0])
        if max_val <= 0.0:
            max_val = 1.0
        slot = inner_w / len(values)
        bar_w = slot * 0.65
        baseline = inner_y + inner_h
        for i, value in enumerate(values):
            bh = (float(value) / max_val) * inner_h
            bx = inner_x + slot * i + slot * 0.175
            by = baseline - bh
            lines.append(
                '        <rect data-bar-index="%d" x="%s" y="%s" width="%s" '
                'height="%s" fill="#4C78A8"/>'
                % (i, _fmt(bx), _fmt(by), _fmt(bar_w), _fmt(bh)))
    else:
        points = content.get("points")
        if (not isinstance(points, list) or not points
                or not all(isinstance(p, (list, tuple)) and len(p) == 2
                           and _is_num(p[0]) and _is_num(p[1]) for p in points)):
            return None, _err("validation_failed", "frame points data is invalid",
                              "invalid_snapshot")
        xs = [float(p[0]) for p in points]
        ys = [float(p[1]) for p in points]
        x_min, x_max = min(xs), max(xs)
        y_min, y_max = min(ys), max(ys)
        if x_max - x_min <= 1e-12:
            x_min -= 0.5
            x_max += 0.5
        if y_max - y_min <= 1e-12:
            y_min -= 0.5
            y_max += 0.5
        baseline = inner_y + inner_h
        for i, pt in enumerate(points):
            px = inner_x + (float(pt[0]) - x_min) / (x_max - x_min) * inner_w
            py = baseline - (float(pt[1]) - y_min) / (y_max - y_min) * inner_h
            lines.append(
                '        <circle data-point-index="%d" cx="%s" cy="%s" r="3" '
                'fill="#E45756"/>' % (i, _fmt(px), _fmt(py)))
    lines.append("      </g>")
    lines.append("    </g>")
    return lines, None


def _render_one(snapshot, artboard_id):
    artboards = snapshot["artboards"]
    layers = snapshot["layers"]
    objects = snapshot["objects"]
    order = snapshot["artboardOrder"]
    if artboard_id is None:
        if not order:
            return _err("not_found", "snapshot has no artboards",
                        "artboard_not_found")
        artboard_id = order[0]
    if not isinstance(artboard_id, str) or artboard_id not in artboards:
        return _err("not_found", f"unknown artboard {artboard_id!r}",
                    "artboard_not_found", {"artboardId": artboard_id})
    artboard = artboards[artboard_id]
    for field in ("width", "height"):
        if not _is_num(artboard.get(field)) or float(artboard[field]) <= 0.0:
            return _err("validation_failed", "artboard width/height invalid",
                        "invalid_snapshot", {"field": field})
    width = float(artboard["width"])
    height = float(artboard["height"])
    background = _color(artboard.get("background"), "#FFFFFF")
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<svg xmlns="http://www.w3.org/2000/svg" width="%s" height="%s" '
        'viewBox="0 0 %s %s" data-artboard-id="%s" data-renderer="%s/%s">'
        % (_fmt(width), _fmt(height), _fmt(width), _fmt(height),
           _esc(artboard_id), RENDERER_NAME, RENDERER_VERSION),
        '  <rect data-role="artboard-background" x="0" y="0" width="%s" '
        'height="%s" fill="%s"/>' % (_fmt(width), _fmt(height), background),
    ]
    exported = []
    skipped_hidden_objects = []
    skipped_hidden_layers = []
    locked_ids = []
    panel_labels = []
    layer_order = artboard.get("layerOrder", [])
    if not isinstance(layer_order, list):
        return _err("validation_failed", "artboard layerOrder must be a list",
                    "invalid_snapshot")
    z_index = 0
    object_paint_index = 0
    for layer_index, layer_id in enumerate(layer_order):
        if layer_id not in layers or not isinstance(layers[layer_id], dict):
            return _err("validation_failed", f"missing layer {layer_id!r}",
                        "invalid_snapshot")
        layer = layers[layer_id]
        if not layer.get("visible", True):
            skipped_hidden_layers.append(layer_id)
            for oid in layer.get("objectOrder", []):
                if oid in objects:
                    skipped_hidden_objects.append(oid)
            continue
        lines.append(
            '  <g data-layer-id="%s" data-layer-index="%d" '
            'data-layer-locked="%s" data-layer-visible="true">'
            % (_esc(layer_id), layer_index,
               "true" if layer.get("locked") else "false"))
        obj_order = layer.get("objectOrder", [])
        if not isinstance(obj_order, list):
            return _err("validation_failed", "layer objectOrder must be a list",
                        "invalid_snapshot")
        for obj_index, oid in enumerate(obj_order):
            if oid not in objects or not isinstance(objects[oid], dict):
                return _err("validation_failed", f"missing object {oid!r}",
                            "invalid_snapshot")
            obj = objects[oid]
            if not obj.get("visible", True):
                skipped_hidden_objects.append(oid)
                continue
            locked = bool(obj.get("locked")) or bool(layer.get("locked"))
            if locked:
                locked_ids.append(oid)
            kind = obj.get("kind")
            markup = None
            if kind == "shape":
                markup, err = _shape_markup(obj, locked, layer_id, z_index)
            elif kind == "dataFrame":
                markup, err = _frame_markup(obj, locked, layer_id, z_index)
            else:
                return _err("unsupported_capability",
                            f"unsupported object kind {kind!r}",
                            "unsupported_object_kind", {"kind": repr(kind)})
            if err is not None:
                return err
            lines.extend(markup)
            exported.append({"objectId": oid, "layerId": layer_id,
                             "paintIndex": object_paint_index,
                             "objectIndex": obj_index,
                             "zIndex": z_index, "locked": locked,
                             "kind": kind})
            if kind == "dataFrame":
                panel_labels.append({"objectId": oid,
                                     "panelLabel": obj.get("panelLabel")})
            object_paint_index += 1
            z_index += 1
        lines.append("  </g>")
    lines.append("</svg>")
    svg = "\n".join(lines) + "\n"
    svg_sha = sha256_hex(svg)
    return ok(
        schema=SVG_SCHEMA, format="svg",
        renderer={"name": RENDERER_NAME, "version": RENDERER_VERSION},
        artboardId=artboard_id, width=width, height=height,
        svg=svg, svgBytes=len(svg.encode("utf-8")), svgSha256=svg_sha,
        layerOrder=list(layer_order),
        exportedObjectIds=[item["objectId"] for item in exported],
        exportedObjects=exported,
        skippedHiddenObjectIds=skipped_hidden_objects,
        skippedHiddenLayerIds=skipped_hidden_layers,
        lockedObjectIds=locked_ids,
        panelLabels=panel_labels,
        lockedIncluded=True, hiddenSkipped=True, noExternalResources=True,
    )


def render_svg(snapshot, artboard_id=None, format="svg", options=None):
    if format != "svg":
        return _err("unsupported_capability",
                    f"unsupported export format {format!r}",
                    "unsupported_export_format",
                    {"format": repr(format), "supported": ["svg"]})
    if options is not None:
        if not isinstance(options, dict):
            return _err("invalid_request", "options must be an object",
                        "invalid_options")
        bad = sorted(set(options.keys()) & set(UNSUPPORTED_OPTION_KEYS))
        if bad:
            return _err("unsupported_capability",
                        "unsupported render options requested",
                        "unsupported_render_option",
                        {"options": bad})
        unknown = sorted(set(options.keys()) - set(UNSUPPORTED_OPTION_KEYS))
        if unknown:
            return _err("unsupported_capability",
                        "unknown render options requested",
                        "unsupported_render_option", {"options": unknown})
    err = _validate_snapshot(snapshot)
    if err is not None:
        return err
    return _render_one(snapshot, artboard_id)


def render_document(snapshot, format="svg", options=None):
    if format != "svg":
        return _err("unsupported_capability",
                    f"unsupported export format {format!r}",
                    "unsupported_export_format",
                    {"format": repr(format), "supported": ["svg"]})
    err = _validate_snapshot(snapshot)
    if err is not None:
        return err
    results = []
    for artboard_id in snapshot.get("artboardOrder", []):
        rendered = render_svg(snapshot, artboard_id=artboard_id, format=format,
                              options=options)
        if not rendered.get("ok"):
            return rendered
        results.append({
            "artboardId": artboard_id, "svg": rendered["svg"],
            "svgBytes": rendered["svgBytes"],
            "svgSha256": rendered["svgSha256"],
            "exportedObjectIds": rendered["exportedObjectIds"],
            "panelLabels": rendered["panelLabels"],
        })
    return ok(schema=SVG_SCHEMA, format="svg",
              renderer={"name": RENDERER_NAME, "version": RENDERER_VERSION},
              artboardCount=len(results), artboards=results)
