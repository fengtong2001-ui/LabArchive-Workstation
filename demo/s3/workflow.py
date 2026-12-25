"""DEMO-03 S3 workflow: synthetic events -> gates -> statistics -> linked layout.

All business semantics live in existing public modules (MOD-H events,
workers/editors statistics, MOD-K vector + adapter renderer).  This integration
layer only orchestrates a fresh synthetic workdir, field/unit registry, stale
propagation, output history, and linked layout synchronization.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from adapters.flow_formats import resolve_workspace_samples
from editors.events import EventSession
from editors.statistics import StatisticsSession
from editors.vector import CONTRACT_VERSION, error_response, ok
from workers.statistics import StatisticsEngine

from .artifacts import S3_SAMPLE_ID, write_s3_fixture
from .layout import LinkedLayoutBoard

SCHEMA = "demo03.s3.workflow.v1"

FIELD_SPECS = [
    {
        "fieldId": "field-0001", "name": "x", "sourceChannel": "x",
        "dataType": "numeric", "measure": "scale", "decimals": 1, "width": 8,
        "label": "X 通道", "unit": "a.u.", "valueLabels": [], "userMissing": [],
    },
    {
        "fieldId": "field-0002", "name": "y", "sourceChannel": "y",
        "dataType": "numeric", "measure": "scale", "decimals": 1, "width": 8,
        "label": "Y 通道", "unit": "a.u.", "valueLabels": [], "userMissing": [],
    },
    {
        "fieldId": "field-0003", "name": "score", "sourceChannel": "score",
        "dataType": "numeric", "measure": "scale", "decimals": 1, "width": 8,
        "label": "信号强度", "unit": "a.u.", "valueLabels": [],
        "userMissing": [{"kind": "discrete", "values": [99]}],
    },
    {
        "fieldId": "field-0004", "name": "group", "sourceChannel": "group",
        "dataType": "numeric", "measure": "nominal", "decimals": 0, "width": 8,
        "label": "处理组", "unit": "code",
        "valueLabels": [{"value": 1, "label": "对照"},
                        {"value": 2, "label": "处理"}],
        "userMissing": [],
    },
]


def _digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _event_to_row(event_id):
    suffix = int(str(event_id).split("-")[-1])
    return "row-%04d" % suffix


class S3Workflow:
    def __init__(self, root, recalc_port=None):
        self.root = Path(root).resolve()
        if self.root.exists() and any(self.root.iterdir()):
            raise ValueError("S3Workflow requires a fresh empty workspace root")
        self.root.mkdir(parents=True, exist_ok=True)
        self.recalc_port = recalc_port
        self.fixture = write_s3_fixture(self.root)
        raw = (self.root / self.fixture["fcsRelPath"]).read_bytes()
        manifest_text = (self.root / self.fixture["manifestRelPath"]).read_text(
            encoding="utf-8")
        resolved = resolve_workspace_samples(
            manifest_text, {self.fixture["locator"]: raw})
        if not resolved.get("ok"):
            raise ValueError("synthetic S3 workspace resolution failed: %s" % resolved)
        self.resolved_workspace = resolved

        self.events = EventSession(session_id="s3-events")
        imported = self.events.import_workspace(resolved)
        if not imported.get("ok"):
            raise ValueError("S3 event import failed: %s" % imported)
        parent = self.events.create_rectangle_gate(
            S3_SAMPLE_ID, 1, 10, -10, 10, x_channel="x", y_channel="y",
            name="Parent x>=1")
        if not parent.get("ok"):
            raise ValueError("parent gate failed: %s" % parent)
        self.parent_gate_id = parent["result"]["gate"]["gateId"]
        child = self.events.create_rectangle_gate(
            S3_SAMPLE_ID, 3, 10, -10, 10, x_channel="x", y_channel="y",
            name="Child x>=3", parent_gate_id=self.parent_gate_id)
        if not child.get("ok"):
            raise ValueError("child gate failed: %s" % child)
        self.child_gate_id = child["result"]["gate"]["gateId"]
        refreshed = self.events.refresh_statistics()
        if not refreshed.get("ok"):
            raise ValueError("event statistics refresh failed: %s" % refreshed)

        self.engine = StatisticsEngine()
        self.stats = StatisticsSession(session_id="s3-statistics",
                                       stats_engine=self.engine)
        self.fields = []
        self.var_by_name = {}
        for spec in FIELD_SPECS:
            cv = self.events.channel_values(S3_SAMPLE_ID, spec["sourceChannel"])
            if not cv.get("ok"):
                raise ValueError("channel values failed: %s" % cv)
            added = self.stats.add_variable(
                spec["name"], cv["values"], data_type=spec["dataType"],
                measure=spec["measure"], decimals=spec["decimals"],
                width=spec["width"], label=spec["label"],
                value_labels=spec["valueLabels"],
                user_missing=spec["userMissing"])
            if not added.get("ok"):
                raise ValueError("statistics variable failed: %s" % added)
            vid = added["variable"]["variableId"]
            self.var_by_name[spec["name"]] = vid
            record = copy.deepcopy(spec)
            record["variableId"] = vid
            record["sourceSampleId"] = S3_SAMPLE_ID
            self.fields.append(record)

        self.stale = False
        self.stale_context = None
        self.refresh_count = 0
        self.layout_version = 1
        self.current_output_ids = {}
        self.output_history = []
        self.last_filter_condition = self._effective_filter()
        filtered = self.stats.apply_filter(self.last_filter_condition,
                                           name="s3 child subset")
        if not filtered.get("ok"):
            raise ValueError("initial statistics filter failed: %s" % filtered)
        outputs = self._compute_outputs()
        self.current_output_ids = outputs
        self._register_outputs("current")
        summary = self.build_summary()
        self.board = LinkedLayoutBoard(
            session_id="s3-layout", recalc_port=recalc_port,
            source_a="s3-score-summary", source_b="s3-group-frequency",
            frame_a_data=self._frame_a_data(summary),
            frame_b_data=self._frame_b_data(summary))

    # ---------------- metadata / field registry ----------------
    def field_registry_digest(self):
        return _digest(self.fields)

    def standardized_fields(self):
        return ok(profileId="demo03-m4-integration", count=len(self.fields),
                  digest=self.field_registry_digest(),
                  fields=copy.deepcopy(self.fields), preserved=True)

    def locate_field(self, field_id):
        for field in self.fields:
            if field["fieldId"] == field_id:
                return ok(fieldId=field_id, field=copy.deepcopy(field),
                          variableId=field["variableId"],
                          sourceSampleId=field["sourceSampleId"],
                          sourceChannel=field["sourceChannel"],
                          unit=field["unit"],
                          valueLabels=copy.deepcopy(field["valueLabels"]),
                          userMissing=copy.deepcopy(field["userMissing"]))
        return error_response("not_found", "unknown field %r" % (field_id,),
                              reason="field_not_found", details={"fieldId": field_id},
                              trace_id="demo03-s3")

    # ---------------- event subset / stats mapping ----------------
    def _effective_filter(self):
        gates = {g["gateId"]: g
                 for g in self.events.list_gates(S3_SAMPLE_ID)["gates"]}
        parent = gates[self.parent_gate_id]
        child = gates[self.child_gate_id]
        conditions = []
        for gate in (parent, child):
            if gate.get("kind") != "rectangle":
                raise ValueError("S3 integration supports rectangle x_min gates only")
            conditions.append({"variableId": self.var_by_name["x"],
                               "operator": "ge",
                               "value": gate["parameters"]["x_min"]})
        return {"op": "and", "conditions": conditions}

    def _compute_outputs(self):
        d = self.stats.run_descriptive(self.var_by_name["score"])
        if not d.get("ok"):
            raise ValueError("descriptive output failed: %s" % d)
        fg = self.stats.run_frequency(self.var_by_name["group"])
        if not fg.get("ok"):
            raise ValueError("group frequency failed: %s" % fg)
        fs = self.stats.run_frequency(self.var_by_name["score"])
        if not fs.get("ok"):
            raise ValueError("score frequency failed: %s" % fs)
        return {"descriptiveScore": d["outputId"],
                "frequencyGroup": fg["outputId"],
                "frequencyScore": fs["outputId"]}

    def _register_outputs(self, status):
        self.output_history.extend([
            {"outputId": self.current_output_ids["descriptiveScore"],
             "kind": "descriptive", "variableId": self.var_by_name["score"],
             "status": status},
            {"outputId": self.current_output_ids["frequencyGroup"],
             "kind": "frequency", "variableId": self.var_by_name["group"],
             "status": status},
            {"outputId": self.current_output_ids["frequencyScore"],
             "kind": "frequency", "variableId": self.var_by_name["score"],
             "status": status},
        ])

    def _set_output_status(self, output_ids, status):
        ids = set(output_ids)
        for entry in self.output_history:
            if entry["outputId"] in ids:
                entry["status"] = status

    def build_summary(self):
        if self.stale:
            raise ValueError("summary is stale; refresh required")
        child = self.events.gate_members(self.child_gate_id)
        parent = self.events.gate_members(self.parent_gate_id)
        if not child.get("ok") or not parent.get("ok"):
            raise ValueError("event gate statistics are unavailable")
        drec = self.stats.get_output(self.current_output_ids["descriptiveScore"])
        fgrec = self.stats.get_output(self.current_output_ids["frequencyGroup"])
        fsrec = self.stats.get_output(self.current_output_ids["frequencyScore"])
        if not drec.get("ok") or not fgrec.get("ok") or not fsrec.get("ok"):
            raise ValueError("statistics outputs unavailable")
        dout = drec["output"]
        fgout = fgrec["output"]
        fsout = fsrec["output"]
        dn = dout["node"]
        fg_res = fgout["result"]
        fs_res = fsout["result"]
        event_ids = list(child["memberIds"])
        input_rows = list(dn["parameters"].get("inputRowIds") or [])
        mapping = [{"eventId": e, "rowId": _event_to_row(e)} for e in event_ids]
        field_digest = self.field_registry_digest()
        return {
            "status": "current", "stale": False,
            "refreshCount": self.refresh_count,
            "subset": {
                "sampleId": S3_SAMPLE_ID,
                "parentGateId": self.parent_gate_id,
                "childGateId": self.child_gate_id,
                "parentEventIds": list(parent["memberIds"]),
                "parentCount": parent["count"],
                "childEventIds": event_ids,
                "childCount": child["count"],
                "childPercentOfParent": child["statistics"].get("percentOfParent"),
                "childPercentOfTotal": child["statistics"].get("percentOfTotal"),
                "statsFilterId": dn["parameters"].get("filterId"),
                "statsFilterCondition": copy.deepcopy(self.last_filter_condition),
                "statsInputRowIds": input_rows,
                "eventRowMapping": mapping,
                "mappingMatches": [m["rowId"] for m in mapping] == input_rows,
            },
            "descriptiveScore": {
                "outputId": self.current_output_ids["descriptiveScore"],
                "variableId": dn["variableId"], "variableName": dn["variableName"],
                "validN": dn["validN"], "missingN": dn["missingN"],
                "userMissingN": dn["userMissingN"],
                "systemMissingN": dn["systemMissingN"], "totalN": dn["totalN"],
                "mean": dn["mean"], "sum": dn["sum"], "median": dn["median"],
                "variance": dn["variance"], "stdDev": dn["stdDev"],
                "min": dn["min"], "max": dn["max"],
                "engine": copy.deepcopy(dn["engine"]), "runId": dn["runId"],
                "inputDigest": dn["inputDigest"],
                "missingRules": copy.deepcopy(
                    dn["parameters"].get("missingRules")),
                "labelDisplay": dn["labelDisplay"],
            },
            "frequencyGroup": {
                "outputId": self.current_output_ids["frequencyGroup"],
                "variableId": fgout["node"]["variableId"],
                "variableName": fgout["node"]["variableName"],
                "validN": fg_res["validN"], "missingN": fg_res["missingN"],
                "userMissingN": fg_res["userMissingN"],
                "systemMissingN": fg_res["systemMissingN"],
                "validCategories": copy.deepcopy(fg_res["validCategories"]),
                "missingCategories": copy.deepcopy(fg_res["missingCategories"]),
                "systemMissingCount": fg_res["systemMissingCount"],
                "labelDisplay": fg_res["labelDisplay"],
                "runId": fgout["runId"], "inputDigest": fgout["inputDigest"],
            },
            "frequencyScore": {
                "outputId": self.current_output_ids["frequencyScore"],
                "variableId": fsout["node"]["variableId"],
                "variableName": fsout["node"]["variableName"],
                "validN": fs_res["validN"], "missingN": fs_res["missingN"],
                "userMissingN": fs_res["userMissingN"],
                "systemMissingN": fs_res["systemMissingN"],
                "validCategories": copy.deepcopy(fs_res["validCategories"]),
                "missingCategories": copy.deepcopy(fs_res["missingCategories"]),
                "systemMissingCount": fs_res["systemMissingCount"],
                "labelDisplay": fs_res["labelDisplay"],
                "runId": fsout["runId"], "inputDigest": fsout["inputDigest"],
            },
            "standardizedFields": {
                "fieldCount": len(self.fields), "digest": field_digest,
                "fields": copy.deepcopy(self.fields),
            },
        }

    def current_summary(self):
        if self.stale:
            return error_response(
                "invalid_command",
                "upstream event gate changed; summary table is stale and requires refresh()",
                reason="statistics_stale",
                details=copy.deepcopy(self.stale_context),
                trace_id="demo03-s3")
        return ok(operation="current_summary", **self.build_summary())

    def stale_view(self):
        bindings = {
            "A": self._binding_summary(self.board.binding_a()),
            "B": self._binding_summary(self.board.binding_b()),
        }
        if not self.stale:
            return ok(stale=False, current=True, status="current",
                      refreshCount=self.refresh_count,
                      layoutVersion=self.layout_version,
                      currentOutputIds=dict(self.current_output_ids),
                      layout={"current": True, "stale": False,
                              "frameBindings": bindings})
        for entry in bindings.values():
            entry["stale"] = True
            entry["current"] = False
        return ok(
            stale=True, current=False, status="stale",
            valuesAreCurrent=False,
            staleContext=copy.deepcopy(self.stale_context),
            lastKnownOutputIds=dict(self.current_output_ids),
            outputHistory=copy.deepcopy(self.output_history),
            layout={"current": False, "stale": True,
                    "staleContext": copy.deepcopy(self.stale_context),
                    "frameBindings": bindings},
            message="upstream event gates changed; call refresh() before reading or rendering")

    @staticmethod
    def _binding_summary(binding):
        return {
            "frameId": binding.get("frameId"),
            "linkId": binding.get("linkId"),
            "sourceId": binding.get("sourceId"),
            "sourceVersion": binding.get("sourceVersion"),
            "bindingVersion": binding.get("bindingVersion"),
            "contentDigest": binding.get("contentDigest"),
            "panelLabel": binding.get("panelLabel"),
            "geometry": copy.deepcopy(binding.get("geometry")),
            "style": copy.deepcopy(binding.get("style")),
            "frozen": binding.get("frozen"),
            "stale": False, "current": True,
        }

    # ---------------- upstream changes / refresh ----------------
    def update_upstream_parent(self, x_min, x_max, y_min, y_max,
                               name="Parent gate"):
        result = self.events.update_gate(
            self.parent_gate_id, x_min=x_min, x_max=x_max, y_min=y_min,
            y_max=y_max, name=name)
        if not result.get("ok"):
            return result
        stale_probe = self.events.gate_members(self.child_gate_id)
        previous = dict(self.current_output_ids)
        self._set_output_status(previous.values(), "stale")
        self.stale = True
        self.stale_context = {
            "reason": "upstream_gate_changed",
            "stale": True, "current": False,
            "gateId": self.parent_gate_id,
            "childGateId": self.child_gate_id,
            "eventsDocumentVersion": self.events.summary()["documentVersion"],
            "eventsStatisticsStale": bool(
                self.events.summary().get("statisticsStale")),
            "childGateStaleError": copy.deepcopy(stale_probe),
            "previousCurrentOutputIds": previous,
            "affectedOutputIds": list(previous.values()),
            "layoutFrameIds": [self.board.frame_a_id, self.board.frame_b_id],
            "message": "upstream event gate changed; event subset, statistics summary and linked layout require refresh()",
        }
        return ok(
            operation="update_upstream_parent",
            gateId=self.parent_gate_id, gate=copy.deepcopy(result.get("result", {})),
            eventsUpdate=copy.deepcopy(result),
            eventsStatisticsStale=True, childGateStaleError=copy.deepcopy(stale_probe),
            stale=True, current=False,
            staleContext=copy.deepcopy(self.stale_context),
            layoutUntouched=True, recalcNotifications=0)

    def refresh(self):
        if not self.stale:
            return ok(operation="refresh", refreshed=False, current=True,
                      refreshCount=self.refresh_count,
                      currentOutputIds=dict(self.current_output_ids),
                      layoutVersion=self.layout_version,
                      summary=self.build_summary(), recalcNotifications=0)
        ev_refresh = self.events.refresh_statistics()
        if not ev_refresh.get("ok"):
            return ev_refresh
        self.last_filter_condition = self._effective_filter()
        flt = self.stats.apply_filter(self.last_filter_condition,
                                      name="s3 refresh subset")
        if not flt.get("ok"):
            return flt
        try:
            new_outputs = self._compute_outputs()
        except ValueError as exc:
            return error_response("validation_failed", str(exc),
                                  reason="statistics_refresh_failed",
                                  details={"error": str(exc)},
                                  trace_id="demo03-s3")
        old_ids = dict(self.current_output_ids)
        self._set_output_status(old_ids.values(), "superseded")
        self.current_output_ids = new_outputs
        self._register_outputs("current")
        self.refresh_count += 1
        old_stale_context = copy.deepcopy(self.stale_context)
        self.stale = False
        self.stale_context = None
        try:
            summary = self.build_summary()
        except ValueError as exc:
            self.stale = True
            self.stale_context = old_stale_context
            return error_response("validation_failed", str(exc),
                                  reason="statistics_refresh_failed",
                                  details={"error": str(exc)},
                                  trace_id="demo03-s3")
        new_layout_version = self.layout_version + 1
        ua = self.board.update_frame_a(
            new_layout_version, self._frame_a_data(summary),
            source_id="s3-score-summary")
        if not ua.get("ok"):
            self.stale = True
            self.stale_context = old_stale_context
            return ua
        ub = self.board.update_frame_b(
            new_layout_version, self._frame_b_data(summary),
            source_id="s3-group-frequency")
        if not ub.get("ok"):
            self.stale = True
            self.stale_context = old_stale_context
            return ub
        probe_calls = list(self.board.vector.recalc_port.calls) \
            if self.board.vector.recalc_port is not None \
            and hasattr(self.board.vector.recalc_port, "calls") else []
        self.layout_version = new_layout_version
        return ok(
            operation="refresh", refreshed=True, current=True, stale=False,
            refreshCount=self.refresh_count,
            previousOutputIds=old_ids,
            currentOutputIds=dict(self.current_output_ids),
            outputHistory=copy.deepcopy(self.output_history),
            summary=summary,
            layout={
                "version": self.layout_version,
                "frameA": {
                    "frameId": self.board.frame_a_id,
                    "binding": copy.deepcopy(ua.get("binding")),
                    "sourceVersion": ua.get("sourceVersion"),
                    "bindingVersion": ua.get("bindingVersion"),
                    "previousBindingVersion": ua.get("previousBindingVersion"),
                    "content": copy.deepcopy(ua.get("content")),
                },
                "frameB": {
                    "frameId": self.board.frame_b_id,
                    "binding": copy.deepcopy(ub.get("binding")),
                    "sourceVersion": ub.get("sourceVersion"),
                    "bindingVersion": ub.get("bindingVersion"),
                    "previousBindingVersion": ub.get("previousBindingVersion"),
                    "content": copy.deepcopy(ub.get("content")),
                },
                "frameDataUpdateCount": self.board.vector.frame_data_update_count,
                "probeCalls": probe_calls,
            },
            recalcNotifications=len(probe_calls))

    # ---------------- layout / rendering ----------------
    @staticmethod
    def _frame_a_data(summary):
        desc = summary["descriptiveScore"]
        mean = desc.get("mean")
        return {"kind": "bars", "categories": ["validN", "missingN", "mean"],
                "values": [float(desc["validN"]), float(desc["missingN"]),
                           float(mean if mean is not None else 0.0)]}

    @staticmethod
    def _frame_b_data(summary):
        freq = summary["frequencyGroup"]
        cats = []
        vals = []
        for cat in freq["validCategories"]:
            label = cat.get("label")
            cats.append(label if label is not None else str(cat.get("value")))
            vals.append(float(cat["count"]))
        if not cats:
            cats, vals = ["none"], [0.0]
        return {"kind": "bars", "categories": cats, "values": vals}

    def make_layout_document(self, offset_x=0.0, offset_y=300.0,
                             session_id="s3-layout-secondary", recalc_port=None):
        if self.stale:
            return error_response("invalid_command", "statistics are stale",
                                  reason="statistics_stale",
                                  details=copy.deepcopy(self.stale_context),
                                  trace_id="demo03-s3")
        return self.board.make_second_document(
            offset_x=offset_x, offset_y=offset_y, session_id=session_id,
            recalc_port=recalc_port)

    def layout_status(self):
        bindings = {
            "A": self._binding_summary(self.board.binding_a()),
            "B": self._binding_summary(self.board.binding_b()),
        }
        info = self.board.layout_info()
        if self.stale:
            for b in bindings.values():
                b["stale"] = True
                b["current"] = False
            return ok(stale=True, current=False, status="stale",
                      valuesAreCurrent=False,
                      staleContext=copy.deepcopy(self.stale_context),
                      layoutVersion=self.layout_version,
                      frameBindings=bindings,
                      paintOrder=info["paintOrder"],
                      artboardOrder=info["artboardOrder"])
        return ok(stale=False, current=True, status="current",
                  layoutVersion=self.layout_version,
                  refreshCount=self.refresh_count,
                  frameBindings=bindings,
                  paintOrder=info["paintOrder"],
                  artboardOrder=info["artboardOrder"],
                  frameDataUpdateCount=info["frameDataUpdateCount"])

    def render_layout(self, artboard_id="artboard-0001"):
        if self.stale:
            return error_response(
                "invalid_command",
                "linked layout is stale because upstream events changed; refresh() required",
                reason="statistics_stale",
                details=copy.deepcopy(self.stale_context),
                trace_id="demo03-s3")
        return self.board.render_artboard(artboard_id=artboard_id)

    def sync_layout_from_statistics(self):
        if self.stale:
            return error_response(
                "invalid_command",
                "cannot push stale statistics into linked layout frames",
                reason="statistics_stale",
                details=copy.deepcopy(self.stale_context),
                trace_id="demo03-s3")
        return ok(operation="sync_layout_from_statistics", alreadyCurrent=True,
                  layoutVersion=self.layout_version,
                  currentOutputIds=dict(self.current_output_ids),
                  frameBindings={
                      "A": self._binding_summary(self.board.binding_a()),
                      "B": self._binding_summary(self.board.binding_b()),
                  })

    # ---------------- snapshot ----------------
    def to_snapshot(self):
        fixture = {
            "fcsRelPath": self.fixture["fcsRelPath"],
            "manifestRelPath": self.fixture["manifestRelPath"],
            "fcsSha256": self.fixture["fcsSha256"],
            "fcsBytes": self.fixture["fcsBytes"],
            "manifest": copy.deepcopy(self.fixture["manifest"]),
            "locator": self.fixture["locator"],
            "sampleId": self.fixture["sampleId"],
        }
        return {
            "schema": SCHEMA, "contractVersion": CONTRACT_VERSION,
            "sessionId": "s3-workflow",
            "fixture": fixture,
            "parentGateId": self.parent_gate_id,
            "childGateId": self.child_gate_id,
            "events": self.events.to_snapshot(),
            "statistics": self.stats.to_snapshot(),
            "layout": self.board.snapshot(),
            "fields": copy.deepcopy(self.fields),
            "currentOutputIds": dict(self.current_output_ids),
            "outputHistory": copy.deepcopy(self.output_history),
            "stale": self.stale,
            "staleContext": copy.deepcopy(self.stale_context),
            "refreshCount": self.refresh_count,
            "layoutVersion": self.layout_version,
            "lastFilterCondition": copy.deepcopy(self.last_filter_condition),
        }

    def snapshot_json(self):
        return json.dumps(self.to_snapshot(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    @classmethod
    def from_snapshot(cls, snapshot, recalc_port=None, root=None):
        if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA:
            raise ValueError("unsupported S3 workflow snapshot schema")
        version = snapshot.get("contractVersion")
        if not isinstance(version, str) or version.split(".", 1)[0] != "1":
            raise ValueError("unsupported S3 workflow snapshot contractVersion")
        data = copy.deepcopy(snapshot)
        obj = cls.__new__(cls)
        obj.root = Path(root).resolve() if root is not None else None
        obj.recalc_port = recalc_port
        obj.fixture = copy.deepcopy(data["fixture"])
        obj.resolved_workspace = None
        obj.parent_gate_id = data["parentGateId"]
        obj.child_gate_id = data["childGateId"]
        obj.events = EventSession.from_snapshot(data["events"])
        obj.engine = StatisticsEngine()
        obj.stats = StatisticsSession.from_snapshot(
            data["statistics"], stats_engine=obj.engine)
        obj.board = LinkedLayoutBoard.from_snapshot(
            data["layout"], recalc_port=recalc_port)
        obj.fields = copy.deepcopy(data["fields"])
        obj.var_by_name = {f["name"]: f["variableId"] for f in obj.fields}
        obj.current_output_ids = copy.deepcopy(data["currentOutputIds"])
        obj.output_history = copy.deepcopy(data["outputHistory"])
        obj.stale = bool(data["stale"])
        obj.stale_context = copy.deepcopy(data["staleContext"])
        obj.refresh_count = data["refreshCount"]
        obj.layout_version = data["layoutVersion"]
        obj.last_filter_condition = copy.deepcopy(data["lastFilterCondition"])
        return obj
