"""Headless Illustrator-style scientific vector layout workspace (MOD-K).

Owns artboards, layers, basic shapes, linked data frames, selection, transforms,
z-order/locking/alignment, undo/redo and snapshots.  Imports only stdlib +
sibling modules; no filesystem/network/GUI access and no imports of adapters,
other editors, core, shell, hosts or workers.  Rendering lives in the separate
read-only adapters.vector_render package and consumes this session's snapshot.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math

from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .profiles import (ALIGN_MODES, DISTRIBUTE_AXES, DOCUMENT_SCHEMA,
                       FRAME_DATA_KINDS, MARQUEE_BOUNDARY_RULE, SHAPE_TYPES)

TOL = 1e-9
DEFAULT_STYLE = {"fill": "#1F77B4", "stroke": "#000000", "strokeWidth": 1.0}
DEFAULT_FRAME_STYLE = {"fill": "#FFFFFF", "stroke": "#222222", "strokeWidth": 1.0}
DEFAULT_BACKGROUND = "#FFFFFF"


class VectorError(Exception):
    def __init__(self, code, message, reason, details=None, recoverable=False,
                 actions=("none",)):
        super().__init__(message)
        self.code = code
        self.message = message
        self.reason = reason
        self.details = dict(details or {})
        self.details.setdefault("reason", reason)
        self.recoverable = recoverable
        self.actions = tuple(actions)


def _is_number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(float(value)))


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _num(value, field, code="validation_failed", reason="invalid_number"):
    if not _is_number(value):
        raise VectorError(code, f"{field} must be a finite number", reason,
                          {"field": field, "value": repr(value)})
    return float(value)


def _size(value, field, reason="invalid_dimensions"):
    num = _num(value, field)
    if num <= 0.0:
        raise VectorError("validation_failed", f"{field} must be > 0", reason,
                          {"field": field, "value": repr(value)})
    return num


def _valid_color(value):
    if not isinstance(value, str) or len(value) != 7 or not value.startswith("#"):
        return False
    for ch in value[1:]:
        if ch not in "0123456789abcdefABCDEF":
            return False
    return True


def _validate_style(style, base, field="style"):
    if style is None:
        return copy.deepcopy(base)
    if not isinstance(style, dict):
        raise VectorError("validation_failed", f"{field} must be an object",
                          "invalid_style", {"field": field})
    out = copy.deepcopy(base)
    for key, value in style.items():
        if key not in ("fill", "stroke", "strokeWidth"):
            raise VectorError("validation_failed", f"unsupported style key {key!r}",
                              "invalid_style", {"key": repr(key)})
        if key in ("fill", "stroke"):
            if not _valid_color(value):
                raise VectorError("validation_failed",
                                  f"{key} must be #RRGGBB", "invalid_style",
                                  {"key": key, "value": repr(value)})
            out[key] = value
        else:
            width = _num(value, "strokeWidth")
            if width < 0.0:
                raise VectorError("validation_failed",
                                  "strokeWidth must be >= 0", "invalid_style",
                                  {"strokeWidth": repr(value)})
            out[key] = width
    return out


def _validate_name(value, field="name"):
    if not isinstance(value, str) or not value.strip():
        raise VectorError("validation_failed", f"{field} must be a non-empty string",
                          "invalid_name", {"field": field})
    return value.strip()


def _require_bool(value, field, reason="invalid_boolean"):
    if not isinstance(value, bool):
        raise VectorError("validation_failed", f"{field} must be boolean", reason,
                          {"field": field, "value": repr(value)})
    return value


def _validate_frame_data(data):
    if data is None:
        raise VectorError("not_found", "frame source data is missing",
                          "source_data_missing")
    if not isinstance(data, dict):
        raise VectorError("validation_failed", "frame data must be an object",
                          "invalid_frame_data")
    kind = data.get("kind")
    if kind not in FRAME_DATA_KINDS:
        raise VectorError("unsupported_capability",
                          f"unsupported frame data kind {kind!r}",
                          "unsupported_frame_data_kind",
                          {"kind": repr(kind), "supported": list(FRAME_DATA_KINDS)})
    if kind == "bars":
        categories = data.get("categories")
        values = data.get("values")
        if (not isinstance(categories, list) or not categories
                or not isinstance(values, list) or len(values) != len(categories)):
            raise VectorError("validation_failed",
                              "bars data needs non-empty equal-length categories/values",
                              "invalid_frame_data")
        clean_cats = []
        for idx, cat in enumerate(categories):
            if not isinstance(cat, str) or not cat:
                raise VectorError("validation_failed",
                                  "bar categories must be non-empty strings",
                                  "invalid_frame_data", {"index": idx})
            clean_cats.append(cat)
        clean_vals = []
        for idx, val in enumerate(values):
            num = _num(val, "values[%d]" % idx)
            if num < 0.0:
                raise VectorError("validation_failed",
                                  "bar values must be >= 0", "invalid_frame_data",
                                  {"index": idx, "value": repr(val)})
            clean_vals.append(val)
        return {"kind": "bars", "categories": clean_cats,
                "values": copy.deepcopy(clean_vals)}
    points = data.get("points")
    if not isinstance(points, list) or not points:
        raise VectorError("validation_failed",
                          "points data needs a non-empty points list",
                          "invalid_frame_data")
    clean_points = []
    for idx, pt in enumerate(points):
        if not isinstance(pt, (list, tuple)) or len(pt) != 2:
            raise VectorError("validation_failed",
                              "each point must be [x, y]", "invalid_frame_data",
                              {"index": idx})
        px = _num(pt[0], "points[%d][0]" % idx)
        py = _num(pt[1], "points[%d][1]" % idx)
        clean_points.append([px, py])
    return {"kind": "points", "points": clean_points}


class VectorSession:
    def __init__(self, session_id="vector-session", recalc_port=None):
        self.session_id = session_id
        self.recalc_port = recalc_port

        self.artboards = {}
        self.artboard_order = []
        self.layers = {}
        self.objects = {}
        self.selection_ids = []

        self.artboard_counter = 1
        self.layer_counter = 1
        self.shape_counter = 0
        self.frame_counter = 0
        self.link_counter = 0
        self.version_counter = 1
        self.document_version = "r1"
        self.frame_data_update_count = 0
        self.trace_seq = 0
        self.undo_stack = []
        self.redo_stack = []

        initial_artboard = {
            "artboardId": "artboard-0001", "name": "Artboard 1",
            "x": 0.0, "y": 0.0, "width": 800.0, "height": 600.0,
            "background": DEFAULT_BACKGROUND, "layerOrder": ["layer-0001"],
        }
        initial_layer = {
            "layerId": "layer-0001", "artboardId": "artboard-0001",
            "name": "Layer 1", "locked": False, "visible": True,
            "objectOrder": [],
        }
        self.artboards["artboard-0001"] = initial_artboard
        self.artboard_order.append("artboard-0001")
        self.layers["layer-0001"] = initial_layer

    # ---------------- envelopes / internal helpers ----------------
    def _trace(self):
        self.trace_seq += 1
        return "vector-%04d" % self.trace_seq

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    def _from_error(self, exc):
        return error_response(exc.code, exc.message, reason=exc.reason,
                              details=exc.details, recoverable=exc.recoverable,
                              actions=exc.actions, trace_id=self._trace())

    def _bump_version(self):
        self.version_counter += 1
        self.document_version = "r%d" % self.version_counter

    def _model_state(self):
        return {
            "artboards": copy.deepcopy(self.artboards),
            "artboardOrder": list(self.artboard_order),
            "layers": copy.deepcopy(self.layers),
            "objects": copy.deepcopy(self.objects),
            "selectionIds": list(self.selection_ids),
            "artboardCounter": self.artboard_counter,
            "layerCounter": self.layer_counter,
            "shapeCounter": self.shape_counter,
            "frameCounter": self.frame_counter,
            "linkCounter": self.link_counter,
        }

    def _restore_model(self, state):
        self.artboards = copy.deepcopy(state["artboards"])
        self.artboard_order = list(state["artboardOrder"])
        self.layers = copy.deepcopy(state["layers"])
        self.objects = copy.deepcopy(state["objects"])
        self.selection_ids = list(state["selectionIds"])
        self.artboard_counter = state["artboardCounter"]
        self.layer_counter = state["layerCounter"]
        self.shape_counter = state["shapeCounter"]
        self.frame_counter = state["frameCounter"]
        self.link_counter = state["linkCounter"]

    def _commit(self, label, mutate):
        before = self._model_state()
        try:
            result = mutate()
        except VectorError as exc:
            self._restore_model(before)
            return self._from_error(exc)
        except Exception as exc:
            self._restore_model(before)
            return self._err("internal_error", f"vector operation failed: {exc}",
                             "internal_error", recoverable=True)
        if isinstance(result, dict) and result.get("ok"):
            self.undo_stack.append({"label": label, "state": before})
            self.redo_stack = []
            self._bump_version()
            result["version"] = self.document_version
        return result

    # ---------------- resolution / paint order ----------------
    def _find_artboard(self, artboard_id):
        if not isinstance(artboard_id, str) or artboard_id not in self.artboards:
            raise VectorError("not_found", f"unknown artboard {artboard_id!r}",
                              "artboard_not_found", {"artboardId": artboard_id})
        return self.artboards[artboard_id]

    def _find_layer(self, layer_id):
        if not isinstance(layer_id, str) or layer_id not in self.layers:
            raise VectorError("not_found", f"unknown layer {layer_id!r}",
                              "layer_not_found", {"layerId": layer_id})
        return self.layers[layer_id]

    def _find_object(self, object_id):
        if not isinstance(object_id, str) or object_id not in self.objects:
            raise VectorError("not_found", f"unknown object {object_id!r}",
                              "object_not_found", {"objectId": object_id})
        return self.objects[object_id]

    def _layer_belongs(self, artboard, layer_id):
        if layer_id not in artboard["layerOrder"]:
            raise VectorError("validation_failed",
                              f"layer {layer_id!r} does not belong to artboard",
                              "layer_artboard_mismatch",
                              {"artboardId": artboard["artboardId"],
                               "layerId": layer_id})

    def _objects_in_paint_order(self, artboard_id=None):
        ids = []
        artboards = [self.artboards[artboard_id]] if artboard_id is not None \
            else [self.artboards[a] for a in self.artboard_order]
        for artboard in artboards:
            for layer_id in artboard["layerOrder"]:
                layer = self.layers[layer_id]
                for oid in layer["objectOrder"]:
                    if oid in self.objects:
                        ids.append(oid)
        return ids

    def _normalize_selection(self):
        order = {oid: idx for idx, oid in enumerate(self._objects_in_paint_order())}
        unique = []
        seen = set()
        for oid in self.selection_ids:
            if oid in self.objects and oid not in seen:
                unique.append(oid)
                seen.add(oid)
        unique.sort(key=lambda x: order.get(x, 1e9))
        self.selection_ids = unique

    def _object_effective_locked(self, obj):
        layer = self.layers[obj["layerId"]]
        return bool(obj.get("locked")) or bool(layer.get("locked"))

    def _object_effective_visible(self, obj):
        layer = self.layers[obj["layerId"]]
        return bool(obj.get("visible", True)) and bool(layer.get("visible", True))

    # ---------------- public read API ----------------
    def list_artboards(self):
        return ok(artboardOrder=list(self.artboard_order),
                  count=len(self.artboard_order),
                  artboards=[copy.deepcopy(self.artboards[a])
                             for a in self.artboard_order])

    def get_artboard(self, artboard_id):
        try:
            art = self._find_artboard(artboard_id)
        except VectorError as exc:
            return self._from_error(exc)
        return ok(artboard=copy.deepcopy(art))

    def list_layers(self, artboard_id):
        try:
            art = self._find_artboard(artboard_id)
        except VectorError as exc:
            return self._from_error(exc)
        layers = [copy.deepcopy(self.layers[lid]) for lid in art["layerOrder"]]
        return ok(artboardId=artboard_id, layerOrder=list(art["layerOrder"]),
                  count=len(layers), layers=layers)

    def get_layer(self, layer_id):
        try:
            layer = self._find_layer(layer_id)
        except VectorError as exc:
            return self._from_error(exc)
        return ok(layer=copy.deepcopy(layer))

    def list_objects(self, artboard_id=None):
        if artboard_id is not None:
            try:
                self._find_artboard(artboard_id)
            except VectorError as exc:
                return self._from_error(exc)
        items = []
        artboards = [self.artboards[artboard_id]] if artboard_id is not None \
            else [self.artboards[a] for a in self.artboard_order]
        z = 0
        for artboard in artboards:
            for layer_index, layer_id in enumerate(artboard["layerOrder"]):
                layer = self.layers[layer_id]
                for obj_index, oid in enumerate(layer["objectOrder"]):
                    if oid not in self.objects:
                        continue
                    obj = self.objects[oid]
                    items.append({
                        "paintIndex": z, "objectId": oid,
                        "artboardId": obj["artboardId"],
                        "layerId": obj["layerId"],
                        "layerIndex": layer_index, "objectIndex": obj_index,
                        "kind": obj["kind"], "visible": obj["visible"],
                        "locked": obj["locked"],
                        "effectiveLocked": self._object_effective_locked(obj),
                        "effectiveVisible": self._object_effective_visible(obj),
                    })
                    z += 1
        return ok(artboardOrder=list(self.artboard_order), objectCount=len(items),
                  objects=items)

    def get_object(self, object_id):
        try:
            obj = self._find_object(object_id)
        except VectorError as exc:
            return self._from_error(exc)
        out = copy.deepcopy(obj)
        out["effectiveLocked"] = self._object_effective_locked(obj)
        out["effectiveVisible"] = self._object_effective_visible(obj)
        return ok(object=out)

    def get_selection(self):
        self._normalize_selection()
        hidden = set(self._objects_in_paint_order())
        objs = []
        for oid in self.selection_ids:
            ob = copy.deepcopy(self.objects[oid])
            ob["effectiveLocked"] = self._object_effective_locked(self.objects[oid])
            objs.append(ob)
        return ok(selectedObjectIds=list(self.selection_ids),
                  count=len(self.selection_ids), objects=objs)

    def summary(self):
        frames = sum(1 for o in self.objects.values() if o["kind"] == "dataFrame")
        shapes = len(self.objects) - frames
        return ok(schema=DOCUMENT_SCHEMA, sessionId=self.session_id,
                  documentVersion=self.document_version,
                  artboardCount=len(self.artboards),
                  layerCount=len(self.layers), objectCount=len(self.objects),
                  shapeCount=shapes, frameCount=frames,
                  selectionCount=len(self.selection_ids),
                  selectionIds=list(self.selection_ids),
                  artboardOrder=list(self.artboard_order),
                  frameDataUpdateCount=self.frame_data_update_count,
                  recalcPortAttached=self.recalc_port is not None,
                  layoutRecalcNotifications=0)

    # ---------------- K01 selection ----------------
    def marquee_select(self, artboard_id, rect, mode="replace"):
        try:
            art = self._find_artboard(artboard_id)
        except VectorError as exc:
            return self._from_error(exc)
        if mode not in ("replace", "add", "remove"):
            return self._err("validation_failed", f"invalid selection mode {mode!r}",
                             "invalid_selection_mode", {"mode": repr(mode)})
        if not isinstance(rect, dict):
            return self._err("validation_failed", "marquee rect must be an object",
                             "invalid_marquee")
        try:
            mx = _num(rect.get("x"), "x")
            my = _num(rect.get("y"), "y")
            mw = _size(rect.get("width"), "width")
            mh = _size(rect.get("height"), "height")
        except VectorError as exc:
            return self._from_error(exc)
        mx2, my2 = mx + mw, my + mh
        hits = []
        for oid in self._objects_in_paint_order(artboard_id):
            obj = self.objects[oid]
            if not self._object_effective_visible(obj):
                continue
            ax1, ay1 = float(obj["x"]), float(obj["y"])
            ax2, ay2 = ax1 + float(obj["width"]), ay1 + float(obj["height"])
            if ax1 <= mx2 and ax2 >= mx and ay1 <= my2 and ay2 >= my:
                hits.append(oid)
        if mode == "replace":
            self.selection_ids = list(hits)
        elif mode == "add":
            for oid in hits:
                if oid not in self.selection_ids:
                    self.selection_ids.append(oid)
        else:
            hitset = set(hits)
            self.selection_ids = [o for o in self.selection_ids if o not in hitset]
        self._normalize_selection()
        return ok(operation="marquee_select", artboardId=artboard_id,
                  boundaryRule=MARQUEE_BOUNDARY_RULE,
                  marquee={"x": mx, "y": my, "width": mw, "height": mh},
                  hitObjectIds=hits, selectedObjectIds=list(self.selection_ids),
                  selectedCount=len(self.selection_ids))

    def select_object(self, object_id, mode="replace"):
        try:
            self._find_object(object_id)
        except VectorError as exc:
            return self._from_error(exc)
        if mode not in ("replace", "add", "remove"):
            return self._err("validation_failed", f"invalid selection mode {mode!r}",
                             "invalid_selection_mode", {"mode": repr(mode)})
        if mode == "replace":
            self.selection_ids = [object_id]
        elif mode == "add":
            if object_id not in self.selection_ids:
                self.selection_ids.append(object_id)
        else:
            self.selection_ids = [o for o in self.selection_ids if o != object_id]
        self._normalize_selection()
        return ok(operation="select_object", selectedObjectIds=list(self.selection_ids),
                  selectedCount=len(self.selection_ids))

    def clear_selection(self):
        self.selection_ids = []
        return ok(operation="clear_selection", selectedObjectIds=[],
                  selectedCount=0)

    # ---------------- K01 transform ----------------
    def move_selection(self, dx, dy):
        try:
            ddx = _num(dx, "dx")
            ddy = _num(dy, "dy")
        except VectorError as exc:
            return self._from_error(exc)
        self._normalize_selection()
        if not self.selection_ids:
            return self._err("validation_failed", "selection is empty",
                             "nothing_selected")
        movable = [oid for oid in self.selection_ids
                   if not self._object_effective_locked(self.objects[oid])]
        skipped = [oid for oid in self.selection_ids if oid not in movable]
        if not movable:
            return ok(operation="move_selection", movedObjectIds=[],
                      skippedLockedIds=skipped, movedCount=0,
                      version=self.document_version)

        def mutate():
            moved = []
            for oid in movable:
                obj = self.objects[oid]
                before = {"x": obj["x"], "y": obj["y"],
                          "width": obj["width"], "height": obj["height"]}
                obj["x"] = float(obj["x"]) + ddx
                obj["y"] = float(obj["y"]) + ddy
                moved.append({"objectId": oid, "before": before,
                              "after": {"x": obj["x"], "y": obj["y"],
                                        "width": obj["width"],
                                        "height": obj["height"]}})
            return ok(operation="move_selection", dx=ddx, dy=ddy,
                      movedObjectIds=movable, skippedLockedIds=skipped,
                      movedCount=len(movable), moved=moved)
        return self._commit("move_selection", mutate)

    def resize_selection(self, width=None, height=None, lock_aspect=False,
                         anchor="topLeft"):
        try:
            _require_bool(lock_aspect, "lock_aspect")
        except VectorError as exc:
            return self._from_error(exc)
        if anchor not in ("topLeft", "center"):
            return self._err("validation_failed", f"invalid anchor {anchor!r}",
                             "invalid_anchor", {"anchor": repr(anchor)})
        if width is None and height is None:
            return self._err("validation_failed", "width or height is required",
                             "no_dimensions")
        try:
            if width is not None:
                width = _size(width, "width")
            if height is not None:
                height = _size(height, "height")
        except VectorError as exc:
            return self._from_error(exc)
        self._normalize_selection()
        if not self.selection_ids:
            return self._err("validation_failed", "selection is empty",
                             "nothing_selected")
        movable = [oid for oid in self.selection_ids
                   if not self._object_effective_locked(self.objects[oid])]
        skipped = [oid for oid in self.selection_ids if oid not in movable]
        if not movable:
            return ok(operation="resize_selection", transformedObjectIds=[],
                      skippedLockedIds=skipped, transformedCount=0,
                      version=self.document_version)
        min_x = min(float(self.objects[o]["x"]) for o in movable)
        min_y = min(float(self.objects[o]["y"]) for o in movable)
        max_x = max(float(self.objects[o]["x"]) + float(self.objects[o]["width"])
                    for o in movable)
        max_y = max(float(self.objects[o]["y"]) + float(self.objects[o]["height"])
                    for o in movable)
        box_w = max_x - min_x
        box_h = max_y - min_y
        aspect = box_w / box_h
        if lock_aspect:
            if width is None:
                new_w = height * aspect
                new_h = height
            elif height is None:
                new_w = width
                new_h = width / aspect
            else:
                actual = width / height
                if abs(actual - aspect) > TOL * max(1.0, aspect):
                    return self._err(
                        "validation_failed",
                        "width/height conflicts with locked aspect ratio",
                        "aspect_ratio_mismatch",
                        {"expectedAspect": aspect, "actualAspect": actual,
                         "width": width, "height": height})
                new_w, new_h = width, height
        else:
            new_w = width if width is not None else box_w
            new_h = height if height is not None else box_h
        sx = new_w / box_w
        sy = new_h / box_h
        if anchor == "topLeft":
            base_x, base_y = min_x, min_y
        else:
            base_x = min_x + box_w / 2.0 - new_w / 2.0
            base_y = min_y + box_h / 2.0 - new_h / 2.0

        def mutate():
            changed = []
            for oid in movable:
                obj = self.objects[oid]
                before = {"x": obj["x"], "y": obj["y"],
                          "width": obj["width"], "height": obj["height"]}
                nx = base_x + (float(obj["x"]) - min_x) * sx
                ny = base_y + (float(obj["y"]) - min_y) * sy
                nw = float(obj["width"]) * sx
                nh = float(obj["height"]) * sy
                obj["x"], obj["y"] = nx, ny
                obj["width"], obj["height"] = nw, nh
                changed.append({"objectId": oid, "before": before,
                                "after": {"x": nx, "y": ny,
                                          "width": nw, "height": nh},
                                "aspect": nw / nh})
            return ok(operation="resize_selection",
                      transformedObjectIds=movable,
                      skippedLockedIds=skipped,
                      transformedCount=len(movable),
                      lockAspect=lock_aspect, anchor=anchor,
                      selectionBoxBefore={"x": min_x, "y": min_y,
                                          "width": box_w, "height": box_h,
                                          "aspect": aspect},
                      selectionBoxAfter={"x": base_x, "y": base_y,
                                         "width": new_w, "height": new_h,
                                         "aspect": new_w / new_h},
                      scaleX=sx, scaleY=sy, objects=changed)
        return self._commit("resize_selection", mutate)

    def set_object_geometry(self, object_id, x=None, y=None, width=None,
                            height=None, lock_aspect=False):
        try:
            obj = self._find_object(object_id)
        except VectorError as exc:
            return self._from_error(exc)
        if self._object_effective_locked(obj):
            layer = self.layers[obj["layerId"]]
            reason = "layer_locked" if layer.get("locked") else "object_locked"
            return self._err("invalid_command", "object is locked", reason,
                             {"objectId": object_id})
        try:
            _require_bool(lock_aspect, "lock_aspect")
            nx = _num(x, "x") if x is not None else None
            ny = _num(y, "y") if y is not None else None
            nw = _size(width, "width") if width is not None else None
            nh = _size(height, "height") if height is not None else None
        except VectorError as exc:
            return self._from_error(exc)
        if nx is None and ny is None and nw is None and nh is None:
            return self._err("validation_failed", "no geometry fields provided",
                             "no_geometry_change")
        cur_w, cur_h = float(obj["width"]), float(obj["height"])
        cur_aspect = cur_w / cur_h
        if lock_aspect:
            if nw is None and nh is None:
                nw, nh = cur_w, cur_h
            elif nh is None:
                nh = nw / cur_aspect
            elif nw is None:
                nw = nh * cur_aspect
            else:
                actual = nw / nh
                if abs(actual - cur_aspect) > TOL * max(1.0, cur_aspect):
                    return self._err(
                        "validation_failed",
                        "width/height conflicts with locked aspect ratio",
                        "aspect_ratio_mismatch",
                        {"expectedAspect": cur_aspect, "actualAspect": actual,
                         "width": nw, "height": nh})
        else:
            if nw is None:
                nw = cur_w
            if nh is None:
                nh = cur_h
        final_x = nx if nx is not None else float(obj["x"])
        final_y = ny if ny is not None else float(obj["y"])

        def mutate():
            obj2 = self._find_object(object_id)
            before = {"x": obj2["x"], "y": obj2["y"],
                      "width": obj2["width"], "height": obj2["height"]}
            obj2["x"], obj2["y"] = final_x, final_y
            obj2["width"], obj2["height"] = nw, nh
            return ok(operation="set_object_geometry", objectId=object_id,
                      before=before,
                      after={"x": final_x, "y": final_y,
                             "width": nw, "height": nh},
                      aspect=nw / nh, aspectLocked=lock_aspect)
        return self._commit("set_object_geometry:%s" % object_id, mutate)

    # ---------------- K02 artboards / layers / objects ----------------
    def add_artboard(self, name, width, height, x=None, y=None):
        try:
            clean_name = _validate_name(name)
            w = _size(width, "width")
            h = _size(height, "height")
            if x is not None:
                x = _num(x, "x")
            if y is not None:
                y = _num(y, "y")
        except VectorError as exc:
            return self._from_error(exc)

        def mutate():
            aid = "artboard-%04d" % (self.artboard_counter + 1)
            if x is None:
                if self.artboards:
                    default_x = max(float(a["x"]) + float(a["width"])
                                    for a in self.artboards.values()) + 40.0
                else:
                    default_x = 0.0
                px = default_x
            else:
                px = x
            if y is None:
                py = min(float(a["y"]) for a in self.artboards.values()) \
                    if self.artboards else 0.0
            else:
                py = y
            lid = "layer-%04d" % (self.layer_counter + 1)
            artboard = {"artboardId": aid, "name": clean_name,
                        "x": px, "y": py, "width": w, "height": h,
                        "background": DEFAULT_BACKGROUND, "layerOrder": [lid]}
            layer = {"layerId": lid, "artboardId": aid, "name": "Layer 1",
                     "locked": False, "visible": True, "objectOrder": []}
            self.artboards[aid] = artboard
            self.artboard_order.append(aid)
            self.layers[lid] = layer
            self.artboard_counter += 1
            self.layer_counter += 1
            return ok(operation="add_artboard", artboard=copy.deepcopy(artboard),
                      layer=copy.deepcopy(layer))
        return self._commit("add_artboard:%s" % name, mutate)

    def move_artboard(self, artboard_id, x=None, y=None, dx=None, dy=None):
        try:
            self._find_artboard(artboard_id)
        except VectorError as exc:
            return self._from_error(exc)
        if x is not None and dx is not None:
            return self._err("validation_failed", "cannot combine x and dx",
                             "conflicting_movement")
        if y is not None and dy is not None:
            return self._err("validation_failed", "cannot combine y and dy",
                             "conflicting_movement")
        if x is None and y is None and dx is None and dy is None:
            return self._err("validation_failed", "no artboard movement provided",
                             "no_geometry_change")
        try:
            if x is not None:
                x = _num(x, "x")
            if y is not None:
                y = _num(y, "y")
            if dx is not None:
                dx = _num(dx, "dx")
            if dy is not None:
                dy = _num(dy, "dy")
        except VectorError as exc:
            return self._from_error(exc)

        def mutate():
            art = self._find_artboard(artboard_id)
            before = {"x": art["x"], "y": art["y"]}
            if x is not None:
                art["x"] = x
            elif dx is not None:
                art["x"] = float(art["x"]) + dx
            if y is not None:
                art["y"] = y
            elif dy is not None:
                art["y"] = float(art["y"]) + dy
            return ok(operation="move_artboard", artboardId=artboard_id,
                      before=before,
                      after={"x": art["x"], "y": art["y"]},
                      layoutRecalcNotifications=0)
        return self._commit("move_artboard:%s" % artboard_id, mutate)

    def reorder_artboard(self, artboard_id, new_index):
        try:
            self._find_artboard(artboard_id)
        except VectorError as exc:
            return self._from_error(exc)
        if not _is_int(new_index) or new_index < 0 \
                or new_index >= len(self.artboard_order):
            return self._err("validation_failed", "invalid artboard index",
                             "invalid_index", {"index": repr(new_index)})

        def mutate():
            before = list(self.artboard_order)
            if self.artboard_order.index(artboard_id) != new_index:
                self.artboard_order.remove(artboard_id)
                self.artboard_order.insert(new_index, artboard_id)
            return ok(operation="reorder_artboard", artboardId=artboard_id,
                      beforeOrder=before, artboardOrder=list(self.artboard_order),
                      layoutRecalcNotifications=0)
        return self._commit("reorder_artboard:%s" % artboard_id, mutate)

    def add_layer(self, artboard_id, name):
        try:
            self._find_artboard(artboard_id)
            clean_name = _validate_name(name)
        except VectorError as exc:
            return self._from_error(exc)

        def mutate():
            art = self._find_artboard(artboard_id)
            lid = "layer-%04d" % (self.layer_counter + 1)
            layer = {"layerId": lid, "artboardId": artboard_id,
                     "name": clean_name, "locked": False, "visible": True,
                     "objectOrder": []}
            self.layers[lid] = layer
            art["layerOrder"].append(lid)
            self.layer_counter += 1
            return ok(operation="add_layer", layer=copy.deepcopy(layer),
                      layerOrder=list(art["layerOrder"]))
        return self._commit("add_layer:%s" % artboard_id, mutate)

    def reorder_layer(self, artboard_id, layer_id, new_index):
        try:
            art = self._find_artboard(artboard_id)
            self._find_layer(layer_id)
            self._layer_belongs(art, layer_id)
        except VectorError as exc:
            return self._from_error(exc)
        if not _is_int(new_index) or new_index < 0 \
                or new_index >= len(art["layerOrder"]):
            return self._err("validation_failed", "invalid layer index",
                             "invalid_index", {"index": repr(new_index)})

        def mutate():
            art2 = self._find_artboard(artboard_id)
            before = list(art2["layerOrder"])
            if before.index(layer_id) != new_index:
                art2["layerOrder"].remove(layer_id)
                art2["layerOrder"].insert(new_index, layer_id)
            return ok(operation="reorder_layer", artboardId=artboard_id,
                      layerId=layer_id, beforeOrder=before,
                      layerOrder=list(art2["layerOrder"]),
                      layoutRecalcNotifications=0)
        return self._commit("reorder_layer:%s" % layer_id, mutate)

    def set_layer_locked(self, artboard_id, layer_id, locked):
        try:
            art = self._find_artboard(artboard_id)
            self._find_layer(layer_id)
            self._layer_belongs(art, layer_id)
            _require_bool(locked, "locked")
        except VectorError as exc:
            return self._from_error(exc)

        def mutate():
            layer = self._find_layer(layer_id)
            layer["locked"] = locked
            return ok(operation="set_layer_locked", layerId=layer_id,
                      locked=locked, layer=copy.deepcopy(layer))
        return self._commit("set_layer_locked:%s" % layer_id, mutate)

    def set_layer_visible(self, artboard_id, layer_id, visible):
        try:
            art = self._find_artboard(artboard_id)
            self._find_layer(layer_id)
            self._layer_belongs(art, layer_id)
            _require_bool(visible, "visible")
        except VectorError as exc:
            return self._from_error(exc)

        def mutate():
            layer = self._find_layer(layer_id)
            layer["visible"] = visible
            return ok(operation="set_layer_visible", layerId=layer_id,
                      visible=visible, layer=copy.deepcopy(layer))
        return self._commit("set_layer_visible:%s" % layer_id, mutate)

    def add_shape(self, artboard_id, layer_id, shape_type="rect", x=0.0,
                  y=0.0, width=10.0, height=10.0, name=None, style=None,
                  locked=False, visible=True):
        try:
            art = self._find_artboard(artboard_id)
            self._find_layer(layer_id)
            self._layer_belongs(art, layer_id)
            if shape_type not in SHAPE_TYPES:
                raise VectorError("unsupported_capability",
                                  f"unsupported shape type {shape_type!r}",
                                  "unsupported_shape_type",
                                  {"shapeType": repr(shape_type),
                                   "supported": list(SHAPE_TYPES)})
            px = _num(x, "x")
            py = _num(y, "y")
            pw = _size(width, "width")
            ph = _size(height, "height")
            _require_bool(locked, "locked")
            _require_bool(visible, "visible")
            clean_style = _validate_style(style, DEFAULT_STYLE)
            if name is None:
                clean_name = ("%s %d" % (shape_type.capitalize(),
                                         self.shape_counter + 1))
            else:
                clean_name = _validate_name(name)
        except VectorError as exc:
            return self._from_error(exc)

        def mutate():
            layer = self._find_layer(layer_id)
            oid = "shape-%04d" % (self.shape_counter + 1)
            obj = {"objectId": oid, "kind": "shape", "shapeType": shape_type,
                   "artboardId": artboard_id, "layerId": layer_id,
                   "name": clean_name, "x": px, "y": py,
                   "width": pw, "height": ph, "locked": locked,
                   "visible": visible, "style": copy.deepcopy(clean_style)}
            self.objects[oid] = obj
            layer["objectOrder"].append(oid)
            self.shape_counter += 1
            return ok(operation="add_shape", object=copy.deepcopy(obj),
                      artboardId=artboard_id, layerId=layer_id)
        return self._commit("add_shape:%s" % shape_type, mutate)

    def add_data_frame(self, artboard_id, layer_id, source_id, source_version,
                       data, panel_label="A", x=0.0, y=0.0, width=100.0,
                       height=80.0, name=None, style=None, locked=False,
                       visible=True):
        try:
            art = self._find_artboard(artboard_id)
            self._find_layer(layer_id)
            self._layer_belongs(art, layer_id)
            if not isinstance(source_id, str) or not source_id.strip():
                raise VectorError("validation_failed",
                                  "source_id must be a non-empty string",
                                  "invalid_source_id", {"sourceId": repr(source_id)})
            if not _is_int(source_version) or source_version < 1:
                raise VectorError("validation_failed",
                                  "source_version must be an integer >= 1",
                                  "invalid_source_version",
                                  {"sourceVersion": repr(source_version)})
            if not isinstance(panel_label, str) or not panel_label.strip():
                raise VectorError("validation_failed",
                                  "panel_label must be a non-empty string",
                                  "invalid_panel_label",
                                  {"panelLabel": repr(panel_label)})
            clean_data = _validate_frame_data(data)
            px = _num(x, "x")
            py = _num(y, "y")
            pw = _size(width, "width")
            ph = _size(height, "height")
            _require_bool(locked, "locked")
            _require_bool(visible, "visible")
            clean_style = _validate_style(style, DEFAULT_FRAME_STYLE)
            clean_name = _validate_name(name) if name is not None \
                else "Data Frame %d" % (self.frame_counter + 1)
        except VectorError as exc:
            return self._from_error(exc)

        def mutate():
            layer = self._find_layer(layer_id)
            oid = "frame-%04d" % (self.frame_counter + 1)
            lid = "link-%04d" % (self.link_counter + 1)
            digest = "sha256:" + sha256_hex(canonical_json(clean_data))
            obj = {
                "objectId": oid, "kind": "dataFrame", "shapeType": "frame",
                "artboardId": artboard_id, "layerId": layer_id,
                "name": clean_name, "panelLabel": panel_label.strip(),
                "x": px, "y": py, "width": pw, "height": ph,
                "locked": locked, "visible": visible,
                "style": copy.deepcopy(clean_style),
                "linkId": lid,
                "binding": {"linkId": lid, "sourceId": source_id.strip(),
                            "sourceVersion": source_version,
                            "bindingVersion": 1, "contentDigest": digest,
                            "frozen": False},
                "content": copy.deepcopy(clean_data),
            }
            self.objects[oid] = obj
            layer["objectOrder"].append(oid)
            self.frame_counter += 1
            self.link_counter += 1
            return ok(operation="add_data_frame", objectId=oid, linkId=lid,
                      frame=copy.deepcopy(obj), sourceId=obj["binding"]["sourceId"],
                      sourceVersion=source_version, bindingVersion=1,
                      contentDigest=digest)
        return self._commit("add_data_frame:%s" % panel_label, mutate)

    def update_frame_data(self, frame_id, source_version, data=None,
                          source_id=None):
        def mutate():
            if not isinstance(frame_id, str) or frame_id not in self.objects:
                raise VectorError("not_found", f"unknown data frame {frame_id!r}",
                                  "frame_not_found", {"frameId": frame_id})
            obj = self.objects[frame_id]
            if obj.get("kind") != "dataFrame":
                raise VectorError("type_mismatch",
                                  f"object {frame_id!r} is not a data frame",
                                  "not_a_data_frame", {"objectId": frame_id})
            layer = self.layers[obj["layerId"]]
            if obj.get("locked"):
                raise VectorError("invalid_command", "frame is locked",
                                  "object_locked", {"frameId": frame_id})
            if layer.get("locked"):
                raise VectorError("invalid_command", "frame layer is locked",
                                  "layer_locked", {"frameId": frame_id,
                                                   "layerId": layer["layerId"]})
            binding = obj["binding"]
            if binding.get("frozen"):
                raise VectorError("invalid_command", "frame binding is frozen",
                                  "frame_frozen", {"frameId": frame_id})
            if source_id is not None:
                if not isinstance(source_id, str) or not source_id.strip():
                    raise VectorError("validation_failed",
                                      "source_id must be non-empty string",
                                      "invalid_source_id")
                if source_id.strip() != binding["sourceId"]:
                    raise VectorError("validation_failed",
                                      "source_id does not match frame binding",
                                      "source_id_mismatch",
                                      {"expectedSourceId": binding["sourceId"],
                                       "gotSourceId": source_id})
            if not _is_int(source_version) or source_version < 1:
                raise VectorError("validation_failed",
                                  "source_version must be integer >= 1",
                                  "invalid_source_version",
                                  {"sourceVersion": repr(source_version)})
            clean_data = _validate_frame_data(data)
            new_digest = "sha256:" + sha256_hex(canonical_json(clean_data))
            old_binding = copy.deepcopy(binding)
            obj["content"] = copy.deepcopy(clean_data)
            binding["sourceVersion"] = source_version
            binding["bindingVersion"] = int(old_binding["bindingVersion"]) + 1
            binding["contentDigest"] = new_digest
            return ok(operation="update_frame_data", frameId=frame_id,
                      linkId=obj["linkId"], sourceId=binding["sourceId"],
                      sourceVersion=source_version,
                      bindingVersion=binding["bindingVersion"],
                      previousSourceVersion=old_binding["sourceVersion"],
                      previousBindingVersion=old_binding["bindingVersion"],
                      previousContentDigest=old_binding["contentDigest"],
                      contentDigest=new_digest,
                      binding=copy.deepcopy(binding),
                      content=copy.deepcopy(clean_data),
                      frame=copy.deepcopy(obj), onlyFrameContentChanged=True)
        result = self._commit("update_frame_data:%s" % frame_id, mutate)
        if isinstance(result, dict) and result.get("ok"):
            self.frame_data_update_count += 1
            result["frameDataUpdateCount"] = self.frame_data_update_count
            result["layoutRecalcNotifications"] = 0
            if self.recalc_port is not None and hasattr(self.recalc_port, "notify"):
                try:
                    self.recalc_port.notify({
                        "kind": "frame_data_updated", "frameId": frame_id,
                        "linkId": result.get("linkId"),
                        "sourceId": result.get("sourceId"),
                        "sourceVersion": result.get("sourceVersion")})
                except Exception:
                    pass
        return result

    def refresh_frame(self, frame_id, source_version, data=None, source_id=None):
        return self.update_frame_data(frame_id, source_version, data,
                                      source_id=source_id)

    def set_frame_frozen(self, frame_id, frozen):
        try:
            _require_bool(frozen, "frozen")
        except VectorError as exc:
            return self._from_error(exc)

        def mutate():
            if not isinstance(frame_id, str) or frame_id not in self.objects:
                raise VectorError("not_found", f"unknown data frame {frame_id!r}",
                                  "frame_not_found", {"frameId": frame_id})
            obj = self.objects[frame_id]
            if obj.get("kind") != "dataFrame":
                raise VectorError("type_mismatch",
                                  f"object {frame_id!r} is not a data frame",
                                  "not_a_data_frame", {"objectId": frame_id})
            if self._object_effective_locked(obj):
                layer = self.layers[obj["layerId"]]
                raise VectorError("invalid_command", "frame is locked",
                                  "layer_locked" if layer.get("locked")
                                  else "object_locked", {"frameId": frame_id})
            obj["binding"]["frozen"] = frozen
            return ok(operation="set_frame_frozen", frameId=frame_id,
                      frozen=frozen, binding=copy.deepcopy(obj["binding"]),
                      frame=copy.deepcopy(obj))
        return self._commit("set_frame_frozen:%s" % frame_id, mutate)

    def get_frame_binding(self, frame_id):
        try:
            obj = self._find_object(frame_id)
        except VectorError as exc:
            return self._from_error(exc)
        if obj.get("kind") != "dataFrame":
            return self._err("type_mismatch",
                             f"object {frame_id!r} is not a data frame",
                             "not_a_data_frame", {"objectId": frame_id})
        return ok(frameId=frame_id, objectId=frame_id, linkId=obj["linkId"],
                  binding=copy.deepcopy(obj["binding"]),
                  panelLabel=obj["panelLabel"],
                  geometry={"x": obj["x"], "y": obj["y"],
                            "width": obj["width"], "height": obj["height"]},
                  style=copy.deepcopy(obj["style"]),
                  contentKind=obj["content"].get("kind"),
                  contentDigest=obj["binding"]["contentDigest"],
                  frozen=obj["binding"]["frozen"],
                  sourceId=obj["binding"]["sourceId"],
                  sourceVersion=obj["binding"]["sourceVersion"],
                  bindingVersion=obj["binding"]["bindingVersion"])

    def frame_provenance(self, frame_id):
        return self.get_frame_binding(frame_id)

    # ---------------- K02 object hierarchy / movement / locking ----------------
    def move_object(self, object_id, target_artboard_id, target_layer_id=None,
                    index=None):
        try:
            obj = self._find_object(object_id)
            target_art = self._find_artboard(target_artboard_id)
        except VectorError as exc:
            return self._from_error(exc)
        if self._object_effective_locked(obj):
            layer = self.layers[obj["layerId"]]
            return self._err("invalid_command", "object is locked",
                             "layer_locked" if layer.get("locked")
                             else "object_locked", {"objectId": object_id})
        if target_layer_id is None:
            if not target_art["layerOrder"]:
                return self._err("validation_failed",
                                 "target artboard has no layers",
                                 "layer_not_found")
            target_layer_id = target_art["layerOrder"][0]
        try:
            target_layer = self._find_layer(target_layer_id)
            self._layer_belongs(target_art, target_layer_id)
        except VectorError as exc:
            return self._from_error(exc)
        if target_layer.get("locked"):
            return self._err("invalid_command", "target layer is locked",
                             "layer_locked", {"layerId": target_layer_id})
        if index is not None and (not _is_int(index) or index < 0):
            return self._err("validation_failed", "invalid target index",
                             "invalid_index", {"index": repr(index)})

        def mutate():
            obj2 = self._find_object(object_id)
            old_layer = self.layers[obj2["layerId"]]
            old_artboard = obj2["artboardId"]
            old_index = old_layer["objectOrder"].index(object_id)
            old_layer["objectOrder"].remove(object_id)
            tgt_layer = self._find_layer(target_layer_id)
            tgt_index = len(tgt_layer["objectOrder"]) if index is None \
                else min(index, len(tgt_layer["objectOrder"]))
            tgt_layer["objectOrder"].insert(tgt_index, object_id)
            obj2["artboardId"] = target_artboard_id
            obj2["layerId"] = target_layer_id
            self._normalize_selection()
            return ok(operation="move_object", objectId=object_id,
                      fromArtboardId=old_artboard,
                      fromLayerId=old_layer["layerId"],
                      fromIndex=old_index,
                      toArtboardId=target_artboard_id,
                      toLayerId=target_layer_id, toIndex=tgt_index,
                      object=copy.deepcopy(obj2))
        return self._commit("move_object:%s" % object_id, mutate)

    def reorder_object(self, artboard_id, layer_id, object_id, new_index):
        try:
            art = self._find_artboard(artboard_id)
            layer = self._find_layer(layer_id)
            self._layer_belongs(art, layer_id)
            obj = self._find_object(object_id)
        except VectorError as exc:
            return self._from_error(exc)
        if obj["layerId"] != layer_id or obj["artboardId"] != artboard_id:
            return self._err("validation_failed",
                             "object does not belong to layer/artboard",
                             "object_layer_mismatch", {"objectId": object_id})
        if self._object_effective_locked(obj):
            reason = "layer_locked" if layer.get("locked") else "object_locked"
            return self._err("invalid_command", "object is locked", reason,
                             {"objectId": object_id})
        if not _is_int(new_index) or new_index < 0 \
                or new_index >= len(layer["objectOrder"]):
            return self._err("validation_failed", "invalid object index",
                             "invalid_index", {"index": repr(new_index)})

        def mutate():
            layer2 = self._find_layer(layer_id)
            before = list(layer2["objectOrder"])
            if before.index(object_id) != new_index:
                layer2["objectOrder"].remove(object_id)
                layer2["objectOrder"].insert(new_index, object_id)
            self._normalize_selection()
            return ok(operation="reorder_object", objectId=object_id,
                      layerId=layer_id, beforeOrder=before,
                      objectOrder=list(layer2["objectOrder"]))
        return self._commit("reorder_object:%s" % object_id, mutate)

    def set_object_locked(self, object_id, locked):
        try:
            self._find_object(object_id)
            _require_bool(locked, "locked")
        except VectorError as exc:
            return self._from_error(exc)

        def mutate():
            obj = self._find_object(object_id)
            obj["locked"] = locked
            return ok(operation="set_object_locked", objectId=object_id,
                      locked=locked, object=copy.deepcopy(obj))
        return self._commit("set_object_locked:%s" % object_id, mutate)

    def lock_selection(self):
        self._normalize_selection()
        if not self.selection_ids:
            return self._err("validation_failed", "selection is empty",
                             "nothing_selected")

        def mutate():
            changed = []
            for oid in self.selection_ids:
                obj = self._find_object(oid)
                if not obj["locked"]:
                    obj["locked"] = True
                    changed.append(oid)
            return ok(operation="lock_selection", lockedObjectIds=changed,
                      selectedObjectIds=list(self.selection_ids))
        return self._commit("lock_selection", mutate)

    def unlock_selection(self):
        self._normalize_selection()
        if not self.selection_ids:
            return self._err("validation_failed", "selection is empty",
                             "nothing_selected")

        def mutate():
            changed = []
            for oid in self.selection_ids:
                obj = self._find_object(oid)
                if obj["locked"]:
                    obj["locked"] = False
                    changed.append(oid)
            return ok(operation="unlock_selection", unlockedObjectIds=changed,
                      selectedObjectIds=list(self.selection_ids))
        return self._commit("unlock_selection", mutate)

    def delete_object(self, object_id):
        try:
            obj = self._find_object(object_id)
        except VectorError as exc:
            return self._from_error(exc)
        if self._object_effective_locked(obj):
            layer = self.layers[obj["layerId"]]
            return self._err("invalid_command", "object is locked",
                             "layer_locked" if layer.get("locked")
                             else "object_locked", {"objectId": object_id})

        def mutate():
            obj2 = self._find_object(object_id)
            layer = self.layers[obj2["layerId"]]
            layer["objectOrder"].remove(object_id)
            del self.objects[object_id]
            if object_id in self.selection_ids:
                self.selection_ids.remove(object_id)
            return ok(operation="delete_object", deletedObjectId=object_id)
        return self._commit("delete_object:%s" % object_id, mutate)

    def delete_selection(self):
        self._normalize_selection()
        if not self.selection_ids:
            return self._err("validation_failed", "selection is empty",
                             "nothing_selected")
        deletable = [oid for oid in self.selection_ids
                     if not self._object_effective_locked(self.objects[oid])]
        skipped = [oid for oid in self.selection_ids if oid not in deletable]
        if not deletable:
            return ok(operation="delete_selection", deletedObjectIds=[],
                      skippedLockedIds=skipped, deletedCount=0,
                      version=self.document_version)

        def mutate():
            for oid in deletable:
                obj = self.objects[oid]
                self.layers[obj["layerId"]]["objectOrder"].remove(oid)
                del self.objects[oid]
                if oid in self.selection_ids:
                    self.selection_ids.remove(oid)
            return ok(operation="delete_selection",
                      deletedObjectIds=deletable, skippedLockedIds=skipped,
                      deletedCount=len(deletable),
                      remainingSelected=list(self.selection_ids))
        return self._commit("delete_selection", mutate)

    # ---------------- K02 align / distribute ----------------
    def align_selection(self, mode):
        if mode not in ALIGN_MODES:
            return self._err("validation_failed", f"invalid align mode {mode!r}",
                             "invalid_align_mode", {"mode": repr(mode)})
        self._normalize_selection()
        if not self.selection_ids:
            return self._err("validation_failed", "selection is empty",
                             "nothing_selected")
        movable = [oid for oid in self.selection_ids
                   if not self._object_effective_locked(self.objects[oid])]
        skipped = [oid for oid in self.selection_ids if oid not in movable]
        if len(movable) < 2:
            return self._err("validation_failed",
                             "align requires at least 2 unlocked selected objects",
                             "insufficient_selection",
                             {"movable": len(movable), "locked": len(skipped)})
        min_x = min(float(self.objects[o]["x"]) for o in movable)
        min_y = min(float(self.objects[o]["y"]) for o in movable)
        max_x = max(float(self.objects[o]["x"]) + float(self.objects[o]["width"])
                    for o in movable)
        max_y = max(float(self.objects[o]["y"]) + float(self.objects[o]["height"])
                    for o in movable)
        center_x = (min_x + max_x) / 2.0
        center_y = (min_y + max_y) / 2.0

        def mutate():
            changed = []
            for oid in movable:
                obj = self.objects[oid]
                before = {"x": obj["x"], "y": obj["y"]}
                w, h = float(obj["width"]), float(obj["height"])
                if mode == "left":
                    obj["x"] = min_x
                elif mode == "right":
                    obj["x"] = max_x - w
                elif mode == "top":
                    obj["y"] = min_y
                elif mode == "bottom":
                    obj["y"] = max_y - h
                elif mode == "centerX":
                    obj["x"] = center_x - w / 2.0
                elif mode == "centerY":
                    obj["y"] = center_y - h / 2.0
                changed.append({"objectId": oid, "before": before,
                                "after": {"x": obj["x"], "y": obj["y"]}})
            return ok(operation="align_selection", mode=mode,
                      alignedObjectIds=movable, skippedLockedIds=skipped,
                      alignedCount=len(movable),
                      selectionBounds={"minX": min_x, "minY": min_y,
                                       "maxX": max_x, "maxY": max_y},
                      positions=changed)
        return self._commit("align_selection:%s" % mode, mutate)

    def distribute_selection(self, axis):
        if axis not in DISTRIBUTE_AXES:
            return self._err("validation_failed", f"invalid distribute axis {axis!r}",
                             "invalid_distribute_axis", {"axis": repr(axis)})
        self._normalize_selection()
        if not self.selection_ids:
            return self._err("validation_failed", "selection is empty",
                             "nothing_selected")
        movable = [oid for oid in self.selection_ids
                   if not self._object_effective_locked(self.objects[oid])]
        skipped = [oid for oid in self.selection_ids if oid not in movable]
        if len(movable) < 3:
            return self._err("validation_failed",
                             "distribute requires at least 3 unlocked objects",
                             "insufficient_selection",
                             {"movable": len(movable), "locked": len(skipped)})
        paint_index = {oid: idx for idx, oid in enumerate(self._objects_in_paint_order())}

        def center(oid, key):
            obj = self.objects[oid]
            if key == "x":
                return float(obj["x"]) + float(obj["width"]) / 2.0
            return float(obj["y"]) + float(obj["height"]) / 2.0

        key = "x" if axis == "horizontal" else "y"
        ordered = sorted(movable, key=lambda oid: (center(oid, key),
                                                   paint_index.get(oid, 0)))
        centers = [center(oid, key) for oid in ordered]
        first_c, last_c = centers[0], centers[-1]
        step = (last_c - first_c) / (len(ordered) - 1)
        targets = {oid: first_c + step * idx for idx, oid in enumerate(ordered)}

        def mutate():
            changed = []
            for oid in ordered:
                obj = self.objects[oid]
                before = {"x": obj["x"], "y": obj["y"]}
                if axis == "horizontal":
                    current_center = float(obj["x"]) + float(obj["width"]) / 2.0
                    obj["x"] = float(obj["x"]) + (targets[oid] - current_center)
                else:
                    current_center = float(obj["y"]) + float(obj["height"]) / 2.0
                    obj["y"] = float(obj["y"]) + (targets[oid] - current_center)
                changed.append({"objectId": oid, "before": before,
                                "after": {"x": obj["x"], "y": obj["y"]},
                                "center": targets[oid]})
            new_centers = [targets[oid] for oid in ordered]
            gaps = [new_centers[i + 1] - new_centers[i]
                    for i in range(len(new_centers) - 1)]
            return ok(operation="distribute_selection", axis=axis,
                      orderedObjectIds=ordered, skippedLockedIds=skipped,
                      distributedCount=len(ordered), spacing=step,
                      gaps=gaps, positions=changed)
        return self._commit("distribute_selection:%s" % axis, mutate)

    # ---------------- undo / redo ----------------
    def undo(self):
        if not self.undo_stack:
            return self._err("invalid_command", "nothing to undo",
                             "empty_undo_stack")
        entry = self.undo_stack.pop()
        current = self._model_state()
        self.redo_stack.append({"label": entry["label"], "state": current})
        self._restore_model(entry["state"])
        self._bump_version()
        return ok(operation="undo", undone=entry["label"],
                  version=self.document_version,
                  objectCount=len(self.objects),
                  artboardCount=len(self.artboards))

    def redo(self):
        if not self.redo_stack:
            return self._err("invalid_command", "nothing to redo",
                             "empty_redo_stack")
        entry = self.redo_stack.pop()
        current = self._model_state()
        self.undo_stack.append({"label": entry["label"], "state": current})
        self._restore_model(entry["state"])
        self._bump_version()
        return ok(operation="redo", redone=entry["label"],
                  version=self.document_version,
                  objectCount=len(self.objects),
                  artboardCount=len(self.artboards))

    # ---------------- snapshot ----------------
    def to_snapshot(self):
        return {
            "schema": DOCUMENT_SCHEMA,
            "contractVersion": CONTRACT_VERSION,
            "sessionId": self.session_id,
            "artboards": copy.deepcopy(self.artboards),
            "artboardOrder": list(self.artboard_order),
            "layers": copy.deepcopy(self.layers),
            "objects": copy.deepcopy(self.objects),
            "selectionIds": list(self.selection_ids),
            "counters": {
                "artboard": self.artboard_counter,
                "layer": self.layer_counter,
                "shape": self.shape_counter,
                "frame": self.frame_counter,
                "link": self.link_counter,
            },
            "versionCounter": self.version_counter,
            "documentVersion": self.document_version,
            "frameDataUpdateCount": self.frame_data_update_count,
            "undoStack": copy.deepcopy(self.undo_stack),
            "redoStack": copy.deepcopy(self.redo_stack),
        }

    def snapshot_json(self):
        return json.dumps(self.to_snapshot(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    @classmethod
    def from_snapshot(cls, snapshot, session_id=None, recalc_port=None):
        if not isinstance(snapshot, dict) or snapshot.get("schema") != DOCUMENT_SCHEMA:
            raise ValueError("unsupported vector snapshot schema")
        version = snapshot.get("contractVersion")
        if not isinstance(version, str) or version.split(".", 1)[0] != "1":
            raise ValueError("unsupported vector snapshot contractVersion")
        required = ("sessionId", "artboards", "artboardOrder", "layers",
                    "objects", "selectionIds", "counters", "versionCounter",
                    "documentVersion", "frameDataUpdateCount", "undoStack",
                    "redoStack")
        missing = [k for k in required if k not in snapshot]
        if missing:
            raise ValueError("vector snapshot missing fields: %s" % missing)
        data = copy.deepcopy(snapshot)
        obj = cls(session_id=session_id if session_id is not None
                  else data["sessionId"], recalc_port=recalc_port)
        obj.artboards = data["artboards"]
        obj.artboard_order = list(data["artboardOrder"])
        obj.layers = data["layers"]
        obj.objects = data["objects"]
        obj.selection_ids = list(data["selectionIds"])
        counters = data["counters"]
        obj.artboard_counter = counters["artboard"]
        obj.layer_counter = counters["layer"]
        obj.shape_counter = counters["shape"]
        obj.frame_counter = counters["frame"]
        obj.link_counter = counters["link"]
        obj.version_counter = data["versionCounter"]
        obj.document_version = data["documentVersion"]
        obj.frame_data_update_count = data["frameDataUpdateCount"]
        obj.undo_stack = data["undoStack"]
        obj.redo_stack = data["redoStack"]
        return obj
