"""Headless Origin-style scientific plotting session (MOD-E, stdlib only).

Owns plot/axes/layers/curves/styles, stable numeric field IDs and immutable fit
records.  Imports only stdlib + sibling modules; no filesystem/network/GUI access
and no imports of other editors, core, shell, hosts, adapters or workers.  Curve
fitting is delegated through an injected fit_engine port (e.g. workers.plots).
"""
from __future__ import annotations

import copy
import json

from .envelope import (CONTRACT_VERSION, canonical_json, error_response, ok,
                       sha256_hex)
from .model import (AXIS_KINDS, DEFAULT_CURVE_STYLE, DEFAULT_FIT_CURVE_STYLE,
                    ROLE_MEANINGS, ROLES, ModelError, apply_axis_patch, clean_text,
                    default_axis, default_layer, is_number, normalize_style,
                    normalize_values, validate_role)

SESSION_SCHEMA = "plots.session.v1"
FIT_METHOD = "linear_least_squares"
FIT_INPUT_SCHEMA = "plots.fit-input.v1"


class PlotSession:
    def __init__(self, session_id="plot-session", plot_id="plot-s1",
                 title="Untitled Plot", fit_engine=None):
        self.session_id = session_id
        self.plot_id = plot_id
        self.title = clean_text(title, "title")
        self.fit_engine = fit_engine

        self.fields = {}
        self.field_order = []
        self.axes = {
            "x-axis-0001": default_axis("x", "x-axis-0001"),
            "y-axis-0001": default_axis("y", "y-axis-0001"),
        }
        self.axis_order = ["x-axis-0001", "y-axis-0001"]
        layer = default_layer()
        layer["curveIds"] = []
        self.layers = {"layer-0001": layer}
        self.layer_order = ["layer-0001"]
        self.curves = {}
        self.curve_order = []
        self.fits = {}
        self.fit_order = []

        self.field_counter = 0
        self.axis_counter = 1
        self.layer_counter = 1
        self.curve_counter = 0
        self.fit_counter = 0
        self.run_counter = 0
        self.version_counter = 1
        self.document_version = "r1"
        self.trace_seq = 0
        self.undo_stack = []
        self.redo_stack = []

    # ---------------- envelopes / helpers ----------------
    def _trace(self):
        self.trace_seq += 1
        return "plots-%04d" % self.trace_seq

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    def _from_model_error(self, exc):
        return error_response(exc.code, exc.message, reason=exc.reason,
                              details=exc.details, recoverable=exc.recoverable,
                              actions=exc.actions, trace_id=self._trace())

    def _bump_version(self):
        self.version_counter += 1
        self.document_version = "r%d" % self.version_counter

    def _model_state(self):
        return {
            "axes": copy.deepcopy(self.axes), "axisOrder": list(self.axis_order),
            "layers": copy.deepcopy(self.layers), "layerOrder": list(self.layer_order),
            "curves": copy.deepcopy(self.curves), "curveOrder": list(self.curve_order),
        }

    def _restore_model(self, state):
        self.axes = copy.deepcopy(state["axes"])
        self.axis_order = list(state["axisOrder"])
        self.layers = copy.deepcopy(state["layers"])
        self.layer_order = list(state["layerOrder"])
        self.curves = copy.deepcopy(state["curves"])
        self.curve_order = list(state["curveOrder"])

    def _model_change(self, description, mutate):
        before = self._model_state()
        try:
            result = mutate()
        except ModelError as exc:
            self._restore_model(before)
            return self._from_model_error(exc)
        after = self._model_state()
        if before == after:
            return ok(sessionId=self.session_id, noChange=True,
                      documentVersion=self.document_version, description=description,
                      result=result)
        self.undo_stack.append({"before": before, "after": after,
                                "description": description})
        self.redo_stack.clear()
        self._bump_version()
        return ok(sessionId=self.session_id, description=description,
                  documentVersion=self.document_version, result=result,
                  undoDepth=len(self.undo_stack), redoDepth=len(self.redo_stack))

    def _new_id(self, prefix, attr, existing):
        while True:
            setattr(self, attr, getattr(self, attr) + 1)
            candidate = "%s-%04d" % (prefix, getattr(self, attr))
            if candidate not in existing:
                return candidate

    def _require_field(self, field_id):
        field = self.fields.get(field_id)
        if field is None:
            raise ModelError("not_found", "field %r not found" % (field_id,),
                             reason="field_not_found", details={"fieldId": field_id},
                             recoverable=True, actions=("reselect",))
        return field

    def _require_axis(self, axis_id):
        axis = self.axes.get(axis_id)
        if axis is None:
            raise ModelError("not_found", "axis %r not found" % (axis_id,),
                             reason="axis_not_found", details={"axisId": axis_id},
                             recoverable=True, actions=("reselect",))
        return axis

    def _require_layer(self, layer_id):
        layer = self.layers.get(layer_id)
        if layer is None:
            raise ModelError("not_found", "layer %r not found" % (layer_id,),
                             reason="layer_not_found", details={"layerId": layer_id},
                             recoverable=True, actions=("reselect",))
        return layer

    def _require_curve(self, curve_id):
        curve = self.curves.get(curve_id)
        if curve is None:
            raise ModelError("not_found", "curve %r not found" % (curve_id,),
                             reason="curve_not_found", details={"curveId": curve_id},
                             recoverable=True, actions=("reselect",))
        return curve

    def _field_role(self, field_id):
        try:
            return self._require_field(field_id)["role"]
        except ModelError:
            return None

    # ---------------- fields / column roles (E01) ----------------
    def add_field(self, field_id=None, name="", values=(), unit="", role="ignore"):
        try:
            validate_role(role)
            clean_name = clean_text(name, "name")
            clean_unit = clean_text(unit, "unit")
            clean_values = normalize_values(values, role=role)
            if field_id is None:
                fid = self._new_id("field", "field_counter", self.fields)
            else:
                fid = clean_text(field_id, "field_id")
                if not fid or fid in self.fields:
                    raise ModelError("validation_failed",
                                     "field id must be non-empty and unique",
                                     reason="duplicate_field_id",
                                     details={"fieldId": field_id})
            clean_name = clean_name or fid
        except ModelError as exc:
            return self._from_model_error(exc)
        field = {"fieldId": fid, "name": clean_name, "unit": clean_unit,
                 "role": role, "roleMeaning": ROLE_MEANINGS[role],
                 "values": clean_values, "valueCount": len(clean_values)}
        self.fields[fid] = field
        self.field_order.append(fid)
        self._bump_version()
        return ok(sessionId=self.session_id, fieldId=fid, field=copy.deepcopy(field),
                  fieldOrder=list(self.field_order), documentVersion=self.document_version)

    def set_field_role(self, field_id, role):
        try:
            validate_role(role)
            field = self._require_field(field_id)
            if role == field["role"]:
                return ok(sessionId=self.session_id, noChange=True, fieldId=field_id,
                          role=role, documentVersion=self.document_version)
            required_roles = set()
            for curve in self.curves.values():
                if curve.get("xFieldId") == field_id:
                    required_roles.add("x")
                if curve.get("yFieldId") == field_id:
                    required_roles.add("y")
                if curve.get("yerrFieldId") == field_id:
                    required_roles.add("error")
            if required_roles and role not in required_roles:
                raise ModelError("validation_failed",
                                 "field role is used by bound curves",
                                 reason="role_in_use",
                                 details={"fieldId": field_id, "currentRole": field["role"],
                                          "requestedRole": role,
                                          "requiredRoles": sorted(required_roles)})
            new_values = normalize_values(field["values"], role=role)
        except ModelError as exc:
            return self._from_model_error(exc)
        field["role"] = role
        field["roleMeaning"] = ROLE_MEANINGS[role]
        field["values"] = new_values
        self._bump_version()
        return ok(sessionId=self.session_id, fieldId=field_id, role=role,
                  field=copy.deepcopy(field), documentVersion=self.document_version)

    def update_field_meta(self, field_id, name=None, unit=None):
        try:
            field = self._require_field(field_id)
            if name is None and unit is None:
                raise ModelError("invalid_request", "no field metadata to update",
                                 reason="empty_patch")
            new_name = field["name"] if name is None else (clean_text(name, "name") or field_id)
            new_unit = field["unit"] if unit is None else clean_text(unit, "unit")
        except ModelError as exc:
            return self._from_model_error(exc)
        field["name"] = new_name
        field["unit"] = new_unit
        self._bump_version()
        return ok(sessionId=self.session_id, fieldId=field_id, field=copy.deepcopy(field),
                  documentVersion=self.document_version)

    def reorder_fields(self, order):
        if not isinstance(order, list) or len(order) != len(self.field_order) \
                or sorted(order) != sorted(self.field_order):
            return self._err("validation_failed",
                             "field order must contain every existing field id exactly once",
                             reason="invalid_field_order",
                             details={"expectedIds": list(self.field_order),
                                      "provided": copy.deepcopy(order)})
        self.field_order = list(order)
        self._bump_version()
        return ok(sessionId=self.session_id, fieldOrder=list(self.field_order),
                  fields=self.list_fields()["fields"],
                  documentVersion=self.document_version)

    def move_field(self, field_id, to_index):
        if field_id not in self.fields:
            return self._err("not_found", "field %r not found" % (field_id,),
                             reason="field_not_found",
                             details={"fieldId": field_id})
        if isinstance(to_index, bool) or not isinstance(to_index, int) \
                or not (0 <= to_index < len(self.field_order)):
            return self._err("validation_failed", "to_index is out of range",
                             reason="invalid_index",
                             details={"toIndex": to_index,
                                      "count": len(self.field_order)})
        order = [fid for fid in self.field_order if fid != field_id]
        order.insert(to_index, field_id)
        self.field_order = order
        self._bump_version()
        return ok(sessionId=self.session_id, fieldId=field_id,
                  fieldOrder=list(self.field_order), fields=self.list_fields()["fields"],
                  documentVersion=self.document_version)

    def get_field(self, field_id):
        field = self.fields.get(field_id)
        if field is None:
            return self._err("not_found", "field %r not found" % (field_id,),
                             reason="field_not_found", details={"fieldId": field_id})
        return ok(sessionId=self.session_id, field=copy.deepcopy(field),
                  documentVersion=self.document_version)

    def list_fields(self):
        fields = []
        for fid in self.field_order:
            f = self.fields[fid]
            fields.append({"fieldId": fid, "name": f["name"], "unit": f["unit"],
                           "role": f["role"], "roleMeaning": f["roleMeaning"],
                           "values": copy.deepcopy(f["values"]),
                           "valueCount": f["valueCount"]})
        return ok(sessionId=self.session_id, fields=fields,
                  fieldOrder=list(self.field_order),
                  roles=list(ROLES), roleMeanings=copy.deepcopy(ROLE_MEANINGS),
                  documentVersion=self.document_version)

    # ---------------- axes (E02) ----------------
    def add_axis(self, kind="x", axis_id=None, **patch):
        try:
            if kind not in AXIS_KINDS:
                raise ModelError("validation_failed", "unknown axis kind %r" % (kind,),
                                 reason="invalid_axis_kind",
                                 details={"kind": kind, "supported": list(AXIS_KINDS)})
            explicit_id = None
            if axis_id is not None:
                explicit_id = clean_text(axis_id, "axis_id")
                if not explicit_id or explicit_id in self.axes:
                    raise ModelError("validation_failed", "axis id must be non-empty and unique",
                                     reason="duplicate_axis_id", details={"axisId": axis_id})
            built = default_axis(kind, explicit_id or "pending-axis")
            if patch:
                built = apply_axis_patch(built, patch)
            aid = explicit_id or self._new_id(kind + "-axis", "axis_counter", self.axes)
            built["axisId"] = aid
        except ModelError as exc:
            return self._from_model_error(exc)

        def mutate():
            self.axes[aid] = built
            self.axis_order.append(aid)
            return {"axisId": aid, "axis": copy.deepcopy(built),
                    "axisOrder": list(self.axis_order)}
        return self._model_change("add axis %s" % aid, mutate)

    def update_axis(self, axis_id, **patch):
        def mutate():
            axis = self._require_axis(axis_id)
            updated = apply_axis_patch(axis, patch)
            self.axes[axis_id] = updated
            return {"axisId": axis_id, "axis": copy.deepcopy(updated),
                    "axisOrder": list(self.axis_order)}
        return self._model_change("update axis %s" % axis_id, mutate)

    def set_axis_range(self, axis_id, minimum, maximum):
        return self.update_axis(axis_id, min=minimum, max=maximum)

    def set_axis_ticks(self, axis_id, major, minor=None):
        patch = {"tickMajor": major}
        if minor is not None:
            patch["tickMinor"] = minor
        return self.update_axis(axis_id, **patch)

    def set_axis_unit(self, axis_id, unit):
        return self.update_axis(axis_id, unit=unit)

    def set_axis_title(self, axis_id, title):
        return self.update_axis(axis_id, title=title)

    def get_axis(self, axis_id):
        axis = self.axes.get(axis_id)
        if axis is None:
            return self._err("not_found", "axis %r not found" % (axis_id,),
                             reason="axis_not_found", details={"axisId": axis_id})
        return ok(sessionId=self.session_id, axis=copy.deepcopy(axis),
                  documentVersion=self.document_version)

    def list_axes(self):
        return ok(sessionId=self.session_id,
                  axes=[copy.deepcopy(self.axes[aid]) for aid in self.axis_order],
                  axisOrder=list(self.axis_order),
                  documentVersion=self.document_version)

    # ---------------- layers / curves (E01/E02) ----------------
    def add_layer(self, layer_id=None, name=None, x_axis_id=None, y_axis_id=None):
        try:
            explicit_id = None
            if layer_id is not None:
                explicit_id = clean_text(layer_id, "layer_id")
                if not explicit_id or explicit_id in self.layers:
                    raise ModelError("validation_failed",
                                     "layer id must be non-empty and unique",
                                     reason="duplicate_layer_id",
                                     details={"layerId": layer_id})
            x_id = x_axis_id or "x-axis-0001"
            y_id = y_axis_id or "y-axis-0001"
            x_axis = self._require_axis(x_id)
            y_axis = self._require_axis(y_id)
            if x_axis["kind"] != "x" or y_axis["kind"] != "y":
                raise ModelError("validation_failed",
                                 "layer requires an x-kind axis and a y-kind axis",
                                 reason="axis_kind_mismatch",
                                 details={"xAxisId": x_id, "xKind": x_axis["kind"],
                                          "yAxisId": y_id, "yKind": y_axis["kind"]})
            layer_name = clean_text(name, "name") or ("Layer %d" % (len(self.layer_order) + 1))
            lid = explicit_id or self._new_id("layer", "layer_counter", self.layers)
        except ModelError as exc:
            return self._from_model_error(exc)
        layer = {"layerId": lid, "name": layer_name, "visible": True,
                 "xAxisId": x_id, "yAxisId": y_id, "legendVisible": True,
                 "curveIds": []}

        def mutate():
            self.layers[lid] = layer
            self.layer_order.append(lid)
            return {"layerId": lid, "layer": copy.deepcopy(layer),
                    "layerOrder": list(self.layer_order)}
        return self._model_change("add layer %s" % lid, mutate)

    def update_layer(self, layer_id, **patch):
        allowed = ("name", "visible", "legendVisible")
        if not patch:
            return self._err("invalid_request", "layer patch is empty", reason="empty_patch")
        bad = [k for k in patch if k not in allowed]
        if bad:
            return self._err("invalid_request", "unsupported layer property %r" % (bad[0],),
                             reason="invalid_layer_property",
                             details={"unsupported": bad, "supported": list(allowed)})

        def mutate():
            layer = self._require_layer(layer_id)
            updated = copy.deepcopy(layer)
            for key, value in patch.items():
                if key == "name":
                    updated["name"] = clean_text(value, "name") or layer_id
                else:
                    if not isinstance(value, bool):
                        raise ModelError("validation_failed", "%s must be boolean" % key,
                                         reason="invalid_layer_flag",
                                         details={"property": key})
                    updated[key] = value
            self.layers[layer_id] = updated
            return {"layerId": layer_id, "layer": copy.deepcopy(updated),
                    "layerOrder": list(self.layer_order)}
        return self._model_change("update layer %s" % layer_id, mutate)

    def add_curve(self, x_field_id, y_field_id, yerr_field_id=None, curve_id=None,
                  layer_id=None, name=None, style=None):
        layer_key = layer_id or "layer-0001"
        try:
            layer = self._require_layer(layer_key)
            x_field = self._require_field(x_field_id)
            y_field = self._require_field(y_field_id)
            if x_field["role"] != "x":
                raise ModelError("validation_failed",
                                 "x field must have role 'x'",
                                 reason="role_mismatch",
                                 details={"fieldId": x_field_id, "role": x_field["role"],
                                          "requiredRole": "x"})
            if y_field["role"] != "y":
                raise ModelError("validation_failed",
                                 "y field must have role 'y'",
                                 reason="role_mismatch",
                                 details={"fieldId": y_field_id, "role": y_field["role"],
                                          "requiredRole": "y"})
            if len(x_field["values"]) != len(y_field["values"]):
                raise ModelError("validation_failed", "x and y field lengths differ",
                                 reason="length_mismatch",
                                 details={"xFieldId": x_field_id,
                                          "xLength": len(x_field["values"]),
                                          "yFieldId": y_field_id,
                                          "yLength": len(y_field["values"])})
            if yerr_field_id is not None:
                err_field = self._require_field(yerr_field_id)
                if err_field["role"] != "error":
                    raise ModelError("validation_failed",
                                     "error field must have role 'error'",
                                     reason="role_mismatch",
                                     details={"fieldId": yerr_field_id,
                                              "role": err_field["role"],
                                              "requiredRole": "error"})
                if len(err_field["values"]) != len(x_field["values"]):
                    raise ModelError("validation_failed", "error field length differs from x/y",
                                     reason="length_mismatch",
                                     details={"errorFieldId": yerr_field_id,
                                              "errorLength": len(err_field["values"]),
                                              "pointCount": len(x_field["values"])})
            if curve_id is None:
                cid = self._new_id("curve", "curve_counter", self.curves)
            else:
                cid = clean_text(curve_id, "curve_id")
                if not cid or cid in self.curves:
                    raise ModelError("validation_failed",
                                     "curve id must be non-empty and unique",
                                     reason="duplicate_curve_id", details={"curveId": curve_id})
            cname = clean_text(name, "name") or ("%s vs %s" % (y_field["name"], x_field["name"]))
            clean_style = normalize_style(style, base=DEFAULT_CURVE_STYLE)
        except ModelError as exc:
            return self._from_model_error(exc)
        curve = {
            "curveId": cid, "kind": "data", "layerId": layer_key,
            "xFieldId": x_field_id, "yFieldId": y_field_id,
            "yerrFieldId": yerr_field_id, "name": cname,
            "legend": {"visible": True, "label": cname},
            "style": clean_style,
        }

        def mutate():
            self.curves[cid] = curve
            self.curve_order.append(cid)
            self.layers[layer_key]["curveIds"].append(cid)
            return {"curveId": cid, "curve": copy.deepcopy(curve),
                    "curveOrder": list(self.curve_order),
                    "layer": copy.deepcopy(self.layers[layer_key])}
        return self._model_change("add curve %s" % cid, mutate)

    def update_curve(self, curve_id, style=None, legend=None, name=None):
        if style is None and legend is None and name is None:
            return self._err("invalid_request", "no curve properties to update",
                             reason="empty_patch")

        def mutate():
            curve = self._require_curve(curve_id)
            updated = copy.deepcopy(curve)
            if style is not None:
                updated["style"] = normalize_style(style, base=curve["style"])
            if legend is not None:
                if not isinstance(legend, dict):
                    raise ModelError("invalid_request", "legend must be an object",
                                     reason="invalid_legend")
                unknown = [k for k in legend if k not in ("visible", "label")]
                if unknown:
                    raise ModelError("invalid_request",
                                     "unknown legend properties: %s" % (unknown,),
                                     reason="invalid_legend")
                if "visible" in legend and not isinstance(legend["visible"], bool):
                    raise ModelError("validation_failed", "legend.visible must be boolean",
                                     reason="invalid_legend")
                if "label" in legend:
                    updated["legend"]["label"] = clean_text(legend["label"], "legend.label")
                if "visible" in legend:
                    updated["legend"]["visible"] = legend["visible"]
            if name is not None:
                updated["name"] = clean_text(name, "name") or curve_id
            self.curves[curve_id] = updated
            return {"curveId": curve_id, "curve": copy.deepcopy(updated)}
        return self._model_change("update curve %s" % curve_id, mutate)

    def get_curve(self, curve_id):
        curve = self.curves.get(curve_id)
        if curve is None:
            return self._err("not_found", "curve %r not found" % (curve_id,),
                             reason="curve_not_found", details={"curveId": curve_id})
        return ok(sessionId=self.session_id, curve=copy.deepcopy(curve),
                  documentVersion=self.document_version)

    def curve_series(self, curve_id):
        curve = self.curves.get(curve_id)
        if curve is None:
            return self._err("not_found", "curve %r not found" % (curve_id,),
                             reason="curve_not_found", details={"curveId": curve_id})
        if curve["kind"] == "data":
            try:
                xf = self._require_field(curve["xFieldId"])
                yf = self._require_field(curve["yFieldId"])
                ef = (self._require_field(curve["yerrFieldId"])
                      if curve.get("yerrFieldId") else None)
            except ModelError as exc:
                return self._from_model_error(exc)
            points = []
            for i in range(len(xf["values"])):
                points.append({"index": i, "x": xf["values"][i], "y": yf["values"][i],
                               "yerr": ef["values"][i] if ef is not None else None})
            series = {
                "curveId": curve_id, "kind": "data",
                "xFieldId": curve["xFieldId"], "yFieldId": curve["yFieldId"],
                "yerrFieldId": curve.get("yerrFieldId"),
                "x": copy.deepcopy(xf["values"]), "y": copy.deepcopy(yf["values"]),
                "yerr": copy.deepcopy(ef["values"]) if ef is not None else None,
                "points": points, "style": copy.deepcopy(curve["style"]),
                "legend": copy.deepcopy(curve["legend"]), "name": curve["name"],
                "layerId": curve["layerId"],
            }
            return ok(sessionId=self.session_id, **series)
        if curve["kind"] == "fit":
            fit = self.fits.get(curve.get("fitId"))
            if fit is None:
                return self._err("not_found", "fit record for curve not found",
                                 reason="fit_record_not_found",
                                 details={"fitId": curve.get("fitId")})
            try:
                xf = self._require_field(curve["xFieldId"])
                yf = self._require_field(curve["yFieldId"])
            except ModelError as exc:
                return self._from_model_error(exc)
            numeric_x = [v for v in xf["values"] if v is not None]
            if numeric_x:
                lo, hi = min(numeric_x), max(numeric_x)
                xs = [lo] if lo == hi else [lo, hi]
            else:
                xs = []
            slope = fit["values"]["slope"]
            intercept = fit["values"]["intercept"]
            ys = [slope * x + intercept for x in xs]
            series = {
                "curveId": curve_id, "kind": "fit", "fitId": curve.get("fitId"),
                "xFieldId": curve["xFieldId"], "yFieldId": curve["yFieldId"],
                "yerrFieldId": None, "x": xs, "y": ys, "yerr": None,
                "points": [{"index": i, "x": x, "y": y, "yerr": None}
                           for i, (x, y) in enumerate(zip(xs, ys))],
                "style": copy.deepcopy(curve["style"]),
                "legend": copy.deepcopy(curve["legend"]), "name": curve["name"],
                "layerId": curve["layerId"],
                "slope": slope, "intercept": intercept,
            }
            return ok(sessionId=self.session_id, **series)
        return self._err("unsupported_operation", "unsupported curve kind",
                         reason="unsupported_curve_kind",
                         details={"kind": curve.get("kind")})

    def list_layers(self):
        layers = []
        for lid in self.layer_order:
            layer = copy.deepcopy(self.layers[lid])
            layer["curves"] = [copy.deepcopy(self.curves[cid])
                               for cid in layer.get("curveIds") or []]
            layers.append(layer)
        return ok(sessionId=self.session_id, layers=layers,
                  layerOrder=list(self.layer_order),
                  documentVersion=self.document_version)

    # ---------------- linear fit (E03/E06 partial) ----------------
    def linear_fit(self, curve_id, weights=None, x_range=None, label=None, fit_id=None):
        engine = self.fit_engine
        if engine is None or not callable(getattr(engine, "fit", None)):
            return self._err("invalid_request", "no fit engine attached",
                             reason="no_fit_engine",
                             details={"curveId": curve_id})
        curve = self.curves.get(curve_id)
        if curve is None:
            return self._err("not_found", "curve %r not found" % (curve_id,),
                             reason="curve_not_found", details={"curveId": curve_id})
        if curve.get("kind") != "data":
            return self._err("invalid_request", "linear fit requires a data curve",
                             reason="fit_requires_data_curve",
                             details={"curveId": curve_id, "kind": curve.get("kind")})
        try:
            xf = self._require_field(curve["xFieldId"])
            yf = self._require_field(curve["yFieldId"])
        except ModelError as exc:
            return self._from_model_error(exc)
        requested_fit_id = fit_id
        if requested_fit_id is not None:
            try:
                requested_fit_id = clean_text(requested_fit_id, "fit_id")
            except ModelError as exc:
                return self._from_model_error(exc)
            if not requested_fit_id or requested_fit_id in self.fits:
                return self._err("validation_failed", "fit id must be non-empty and unique",
                                 reason="duplicate_fit_id", details={"fitId": fit_id})
        inp = {
            "schema": FIT_INPUT_SCHEMA, "curveId": curve_id,
            "fieldX": curve["xFieldId"], "fieldY": curve["yFieldId"],
            "x": copy.deepcopy(xf["values"]), "y": copy.deepcopy(yf["values"]),
            "weights": copy.deepcopy(weights) if weights is not None else None,
            "xRange": copy.deepcopy(x_range) if x_range is not None else None,
        }
        self.run_counter += 1
        request = {
            "contractVersion": CONTRACT_VERSION,
            "sessionId": self.session_id,
            "requestId": "plots-req-%04d" % self.run_counter,
            "runId": "plots-fit-run-%04d" % self.run_counter,
            "method": FIT_METHOD,
            "params": {"weighted": weights is not None,
                       "xRange": copy.deepcopy(x_range) if x_range is not None else None},
            "input": inp,
        }
        try:
            response = engine.fit(request)
        except Exception as exc:
            return self._err("internal_error", "fit engine raised: %s" % exc,
                             reason="engine_exception", recoverable=True,
                             actions=("retry",))
        if not isinstance(response, dict):
            return self._err("internal_error", "fit engine returned a non-object",
                             reason="invalid_engine_response", recoverable=True,
                             actions=("retry",))
        if not response.get("ok"):
            return copy.deepcopy(response)
        values = response.get("values")
        if not isinstance(values, dict) or not all(
                is_number(values.get(k)) for k in ("slope", "intercept", "rSquared", "sse")):
            return self._err("internal_error", "fit engine returned invalid values",
                             reason="invalid_engine_response", recoverable=True,
                             actions=("retry",))
        if not isinstance(response.get("inputDigest"), str) or not response.get("inputDigest"):
            return self._err("internal_error", "fit engine returned no inputDigest",
                             reason="invalid_engine_response", recoverable=True,
                             actions=("retry",))
        try:
            if requested_fit_id is None:
                fid = self._new_id("fit", "fit_counter", self.fits)
            else:
                fid = requested_fit_id
                self.fit_counter += 1
            cid = self._new_id("fit-curve", "curve_counter", self.curves)
            cname = clean_text(label, "label") or ("Linear Fit of %s" % curve["name"])
        except ModelError as exc:
            return self._from_model_error(exc)
        fit_record_raw = response.get("fitRecord") if isinstance(response.get("fitRecord"), dict) else {}
        record = {
            "fitId": fid, "kind": "linear", "method": response.get("method", FIT_METHOD),
            "methodLabel": response.get("methodLabel"),
            "curveId": curve_id, "layerId": curve["layerId"],
            "fieldXId": curve["xFieldId"], "fieldYId": curve["yFieldId"],
            "inputRange": copy.deepcopy(fit_record_raw.get("inputRange")),
            "parameters": copy.deepcopy(response.get("parameters")),
            "values": copy.deepcopy(values),
            "residuals": copy.deepcopy(response.get("residuals") or []),
            "exclusions": copy.deepcopy(response.get("exclusions") or []),
            "pointsUsed": copy.deepcopy(fit_record_raw.get("pointsUsed") or []),
            "fitRecord": copy.deepcopy(response.get("fitRecord")),
            "inputDigest": response.get("inputDigest"),
            "engine": copy.deepcopy(response.get("engine")),
            "precision": copy.deepcopy(response.get("precision")),
            "inputs": copy.deepcopy(response.get("inputs")),
            "fitCurveId": cid, "plotVersion": None,
        }
        fit_curve = {
            "curveId": cid, "kind": "fit", "fitId": fid, "layerId": curve["layerId"],
            "xFieldId": curve["xFieldId"], "yFieldId": curve["yFieldId"],
            "yerrFieldId": None, "name": cname,
            "legend": {"visible": True, "label": cname},
            "style": normalize_style(None, base=DEFAULT_FIT_CURVE_STYLE),
        }
        before = self._model_state()
        self.curves[cid] = fit_curve
        self.curve_order.append(cid)
        self.layers[curve["layerId"]]["curveIds"].append(cid)
        after = self._model_state()
        self.undo_stack.append({"before": before, "after": after,
                                "description": "linear fit %s on %s" % (fid, curve_id)})
        self.redo_stack.clear()
        self._bump_version()
        record["plotVersion"] = self.document_version
        self.fits[fid] = record
        self.fit_order.append(fid)
        public = {
            "fitId": fid, "fitCurveId": cid, "curveId": curve_id,
            "layerId": record["layerId"], "fieldXId": record["fieldXId"],
            "fieldYId": record["fieldYId"], "method": record["method"],
            "methodLabel": record["methodLabel"], "values": copy.deepcopy(values),
            "parameters": copy.deepcopy(record["parameters"]),
            "inputRange": copy.deepcopy(record["inputRange"]),
            "inputDigest": record["inputDigest"], "fitRecord": copy.deepcopy(record["fitRecord"]),
            "residuals": copy.deepcopy(record["residuals"]),
            "exclusions": copy.deepcopy(record["exclusions"]),
            "pointsUsed": copy.deepcopy(record["pointsUsed"]),
            "engine": copy.deepcopy(record["engine"]),
            "precision": copy.deepcopy(record["precision"]),
            "inputs": copy.deepcopy(record.get("inputs")),
            "plotVersion": record["plotVersion"], "documentVersion": self.document_version,
        }
        return ok(sessionId=self.session_id, **public)

    def get_fit(self, fit_id):
        fit = self.fits.get(fit_id)
        if fit is None:
            return self._err("not_found", "fit %r not found" % (fit_id,),
                             reason="fit_not_found", details={"fitId": fit_id})
        return ok(sessionId=self.session_id, fit=copy.deepcopy(fit),
                  documentVersion=self.document_version)

    def list_fits(self):
        return ok(sessionId=self.session_id,
                  fits=[copy.deepcopy(self.fits[fid]) for fid in self.fit_order],
                  fitOrder=list(self.fit_order),
                  documentVersion=self.document_version)

    # ---------------- undo / redo (axis/curve model only; fields/fits invariant) ----------------
    def undo(self):
        if not self.undo_stack:
            return self._err("invalid_command", "undo stack is empty",
                             reason="empty_undo_stack")
        entry = self.undo_stack.pop()
        self._restore_model(entry["before"])
        self.redo_stack.append(entry)
        self._bump_version()
        return ok(sessionId=self.session_id, undone=True,
                  description=entry["description"], documentVersion=self.document_version,
                  undoDepth=len(self.undo_stack), redoDepth=len(self.redo_stack))

    def redo(self):
        if not self.redo_stack:
            return self._err("invalid_command", "redo stack is empty",
                             reason="empty_redo_stack")
        entry = self.redo_stack.pop()
        self._restore_model(entry["after"])
        self.undo_stack.append(entry)
        self._bump_version()
        return ok(sessionId=self.session_id, redone=True,
                  description=entry["description"], documentVersion=self.document_version,
                  undoDepth=len(self.undo_stack), redoDepth=len(self.redo_stack))

    # ---------------- snapshots / summary ----------------
    def summary(self):
        return {
            "schema": SESSION_SCHEMA, "sessionId": self.session_id,
            "plotId": self.plot_id, "title": self.title,
            "documentVersion": self.document_version,
            "fieldCount": len(self.fields), "axisCount": len(self.axes),
            "layerCount": len(self.layers), "curveCount": len(self.curves),
            "dataCurveCount": sum(1 for c in self.curves.values() if c["kind"] == "data"),
            "fitCurveCount": sum(1 for c in self.curves.values() if c["kind"] == "fit"),
            "fitCount": len(self.fits), "fieldOrder": list(self.field_order),
            "axisOrder": list(self.axis_order), "layerOrder": list(self.layer_order),
            "curveOrder": list(self.curve_order), "fitOrder": list(self.fit_order),
            "undoDepth": len(self.undo_stack), "redoDepth": len(self.redo_stack),
        }

    def to_snapshot(self):
        return {
            "schema": SESSION_SCHEMA, "sessionId": self.session_id,
            "plotId": self.plot_id, "title": self.title,
            "documentVersion": self.document_version,
            "versionCounter": self.version_counter,
            "counters": {"field": self.field_counter, "axis": self.axis_counter,
                         "layer": self.layer_counter, "curve": self.curve_counter,
                         "fit": self.fit_counter, "run": self.run_counter},
            "fieldOrder": list(self.field_order), "axisOrder": list(self.axis_order),
            "layerOrder": list(self.layer_order), "curveOrder": list(self.curve_order),
            "fitOrder": list(self.fit_order),
            "fields": {fid: copy.deepcopy(self.fields[fid]) for fid in self.field_order},
            "axes": {aid: copy.deepcopy(self.axes[aid]) for aid in self.axis_order},
            "layers": {lid: copy.deepcopy(self.layers[lid]) for lid in self.layer_order},
            "curves": {cid: copy.deepcopy(self.curves[cid]) for cid in self.curve_order},
            "fits": {fid: copy.deepcopy(self.fits[fid]) for fid in self.fit_order},
        }

    def snapshot_json(self):
        return json.dumps(self.to_snapshot(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    @classmethod
    def from_snapshot(cls, data, fit_engine=None, session_id=None):
        if not isinstance(data, dict) or data.get("schema") != SESSION_SCHEMA:
            raise ValueError("invalid plots session snapshot schema")
        sess = cls(session_id=session_id or data.get("sessionId") or "plot-session",
                   plot_id=data.get("plotId") or "plot-s1",
                   title=data.get("title") or "Untitled Plot", fit_engine=fit_engine)
        sess.field_order = list(data.get("fieldOrder") or [])
        sess.axis_order = list(data.get("axisOrder") or [])
        sess.layer_order = list(data.get("layerOrder") or [])
        sess.curve_order = list(data.get("curveOrder") or [])
        sess.fit_order = list(data.get("fitOrder") or [])
        sess.fields = {fid: copy.deepcopy(data["fields"][fid]) for fid in sess.field_order}
        sess.axes = {aid: copy.deepcopy(data["axes"][aid]) for aid in sess.axis_order}
        sess.layers = {lid: copy.deepcopy(data["layers"][lid]) for lid in sess.layer_order}
        sess.curves = {cid: copy.deepcopy(data["curves"][cid]) for cid in sess.curve_order}
        sess.fits = {fid: copy.deepcopy(data["fits"][fid]) for fid in sess.fit_order}
        raw_version = data.get("documentVersion") or "r1"
        sess.document_version = raw_version
        version_counter = 1
        if isinstance(raw_version, str) and raw_version.startswith("r") \
                and raw_version[1:].isdigit():
            version_counter = max(1, int(raw_version[1:]))
        sess.version_counter = max(version_counter, int(data.get("versionCounter", 1)))
        counters = data.get("counters") or {}
        sess.field_counter = max(0, int(counters.get("field", 0)))
        sess.axis_counter = max(1, int(counters.get("axis", 1)))
        sess.layer_counter = max(1, int(counters.get("layer", 1)))
        sess.curve_counter = max(0, int(counters.get("curve", 0)))
        sess.fit_counter = max(0, int(counters.get("fit", 0)))
        sess.run_counter = max(0, int(counters.get("run", 0)))
        # ensure auto IDs never collide with explicitly named existing objects
        for prefix, mapping, attr in (
                ("field-", sess.fields, "field_counter"),
                ("x-axis-", sess.axes, "axis_counter"),
                ("y-axis-", sess.axes, "axis_counter"),
                ("layer-", sess.layers, "layer_counter"),
                ("curve-", sess.curves, "curve_counter"),
                ("fit-curve-", sess.curves, "curve_counter"),
                ("fit-", sess.fits, "fit_counter")):
            for key in mapping:
                if key.startswith(prefix):
                    suffix = key[len(prefix):]
                    if suffix.isdigit():
                        setattr(sess, attr, max(getattr(sess, attr), int(suffix)))
        return sess


__all__ = ["PlotSession", "SESSION_SCHEMA", "FIT_METHOD", "FIT_INPUT_SCHEMA"]
