"""Headless FlowJo-style event data workspace session (MOD-H, stdlib only).

Owns samples/event values with stable IDs, scatter/channel queries, rectangle and
polygon gates (closed boundary inclusive), parent->child gate hierarchy,
synchronized member IDs/counts/percentages, undo/redo and snapshot round-trips.
Imports only stdlib + sibling modules; no filesystem/network/GUI access and no
imports of other editors, adapters, workers, core, shell or hosts.  FCS/workspace
bytes are parsed by adapters.flow_formats in the caller and injected as neutral
resolved data.
"""
from __future__ import annotations

import copy
import json
import math

from .envelope import (CONTRACT_VERSION, canonical_json, error_response, ok,
                       sha256_hex)
from .gates import (BOUNDARY_RULE, GateError, bbox_overlap, gate_bbox,
                    is_number, normalize_polygon, normalize_rectangle,
                    point_in_gate)
from .profiles import PROFILE_ID, capability_diff, profile_info, unverified_external_report

SESSION_SCHEMA = "events.session.v1"
RESOLVED_SCHEMA = "flow.workspace.resolved.v1"


class EventSession:
    def __init__(self, session_id="events-session"):
        self.session_id = session_id
        self.workspace = {}
        self.samples = {}
        self.sample_order = []
        self.event_lookup = {}
        self.missing_references = []
        self.gates = {}
        self.gate_order = []
        self.gate_member_map = {}
        self.statistics = {}
        self.statistics_order = []
        self.statistics_stale = False
        self.undo_stack = []
        self.redo_stack = []
        self.event_counter = 0
        self.gate_counter = 0
        self.version_counter = 1
        self.document_version = "r1"
        self.trace_seq = 0

    # ---------------- envelopes / helpers ----------------
    def _trace(self):
        self.trace_seq += 1
        return "events-%04d" % self.trace_seq

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    def _from_gate_error(self, exc):
        return error_response("validation_failed", str(exc), reason=exc.reason,
                              details=exc.details, recoverable=True,
                              actions=("reselect",), trace_id=self._trace())

    def _bump_version(self):
        self.version_counter += 1
        self.document_version = "r%d" % self.version_counter

    def _require_sample(self, sample_id):
        sample = self.samples.get(sample_id)
        if sample is None:
            raise GateError("sample %r not found" % (sample_id,), "sample_not_found",
                            {"sampleId": sample_id})
        return sample

    def _channel_index(self, sample, channel):
        if not isinstance(channel, str) or channel not in sample["channels"]:
            raise GateError("channel %r not found in sample %r"
                            % (channel, sample["sampleId"]), "channel_not_found",
                            {"sampleId": sample["sampleId"], "channel": channel,
                             "channels": list(sample["channels"])})
        return sample["channels"].index(channel)

    def _sample_bbox(self, sample, x_channel, y_channel):
        xi = self._channel_index(sample, x_channel)
        yi = self._channel_index(sample, y_channel)
        if not sample["events"]:
            return None
        xs = [ev["values"][xi] for ev in sample["events"]]
        ys = [ev["values"][yi] for ev in sample["events"]]
        return (min(xs), min(ys), max(xs), max(ys))

    def _base_members_for_gate(self, sample, gate):
        xi = self._channel_index(sample, gate["xChannel"])
        yi = self._channel_index(sample, gate["yChannel"])
        members = []
        for ev in sample["events"]:
            x = ev["values"][xi]
            y = ev["values"][yi]
            if point_in_gate(gate, x, y):
                members.append(ev["eventId"])
        return members

    def _validate_gate_geometry(self, gate):
        sample = self._require_sample(gate["sampleId"])
        if gate["xChannel"] == gate["yChannel"]:
            raise GateError("x and y channels must differ", "invalid_gate_channels",
                            {"sampleId": gate["sampleId"], "channel": gate["xChannel"]})
        self._channel_index(sample, gate["xChannel"])
        self._channel_index(sample, gate["yChannel"])
        sbox = self._sample_bbox(sample, gate["xChannel"], gate["yChannel"])
        if sbox is None:
            raise GateError("sample has no events to gate", "empty_gate",
                            {"sampleId": sample["sampleId"]})
        gbox = gate_bbox(gate)
        if not bbox_overlap(gbox, sbox):
            raise GateError("gate region is outside sample channel bounds",
                            "gate_out_of_bounds",
                            {"gateBbox": list(gbox), "sampleBbox": list(sbox),
                             "sampleId": sample["sampleId"]})
        members = self._base_members_for_gate(sample, gate)
        if not members:
            raise GateError("gate selects no events", "empty_gate",
                            {"gateId": gate.get("gateId"),
                             "sampleId": sample["sampleId"], "gateBbox": list(gbox)})
        return members

    def _gate_state(self):
        return {
            "gates": copy.deepcopy(self.gates), "gateOrder": list(self.gate_order),
            "gateMembers": copy.deepcopy(self.gate_member_map),
            "statistics": copy.deepcopy(self.statistics),
            "statisticsOrder": list(self.statistics_order),
            "statisticsStale": self.statistics_stale,
        }

    def _restore_gate_state(self, state):
        self.gates = copy.deepcopy(state["gates"])
        self.gate_order = list(state["gateOrder"])
        self.gate_member_map = copy.deepcopy(state["gateMembers"])
        self.statistics = copy.deepcopy(state["statistics"])
        self.statistics_order = list(state["statisticsOrder"])
        self.statistics_stale = bool(state["statisticsStale"])

    def _compute_tree(self, gates, gate_order):
        members_map = {}
        stats_map = {}
        order = []
        visiting = set()

        def visit(gid):
            if gid in stats_map:
                return
            if gid in visiting:
                raise GateError("gate hierarchy contains a cycle", "cycle_detected",
                                {"gateId": gid})
            gate = gates[gid]
            visiting.add(gid)
            parent_id = gate.get("parentGateId")
            if parent_id is not None:
                if parent_id not in gates:
                    visiting.discard(gid)
                    raise GateError("parent gate %r not found" % (parent_id,),
                                    "parent_gate_not_found",
                                    {"gateId": gid, "parentGateId": parent_id})
                if parent_id == gid:
                    visiting.discard(gid)
                    raise GateError("gate cannot be its own parent", "cycle_detected",
                                    {"gateId": gid})
                visit(parent_id)
            sample = self._require_sample(gate["sampleId"])
            base = self._base_members_for_gate(sample, gate)
            if parent_id is not None:
                pset = set(members_map[parent_id])
                members = [eid for eid in base if eid in pset]
                parent_count = stats_map[parent_id]["count"]
            else:
                members = base
                parent_count = len(sample["events"])
            total_count = len(sample["events"])
            count = len(members)
            members_map[gid] = members
            stats_map[gid] = {
                "gateId": gid, "sampleId": gate["sampleId"], "gateKind": gate["kind"],
                "gateName": gate["name"], "parentGateId": parent_id,
                "count": count, "memberCount": count, "parentCount": parent_count,
                "totalCount": total_count,
                "percentOfParent": (float(count) / parent_count) if parent_count else 0.0,
                "percentOfTotal": (float(count) / total_count) if total_count else 0.0,
                "boundaryRule": BOUNDARY_RULE,
            }
            order.append(gid)
            visiting.discard(gid)

        for gid in gate_order:
            visit(gid)
        return members_map, stats_map, order

    def _recompute_statistics_into_state(self):
        members_map, stats_map, order = self._compute_tree(self.gates, self.gate_order)
        self.gate_member_map = members_map
        self.statistics = stats_map
        self.statistics_order = order
        self.statistics_stale = False

    def _perform_gate_change(self, description, mutate):
        before = self._gate_state()
        try:
            result = mutate()
        except GateError as exc:
            self._restore_gate_state(before)
            return self._from_gate_error(exc)
        after = self._gate_state()
        if after == before:
            return ok(sessionId=self.session_id, noChange=True,
                      documentVersion=self.document_version, description=description,
                      result=result, stale=self.statistics_stale)
        self.undo_stack.append({"before": before, "after": after,
                                "description": description})
        self.redo_stack.clear()
        self._bump_version()
        return ok(sessionId=self.session_id, description=description,
                  documentVersion=self.document_version, result=result,
                  undoDepth=len(self.undo_stack), redoDepth=len(self.redo_stack))

    def _new_gate_id(self):
        while True:
            self.gate_counter += 1
            candidate = "gate-%04d" % self.gate_counter
            if candidate not in self.gates:
                return candidate

    # ---------------- H01: workspace import / identity / missing refs ----------------
    def import_workspace(self, resolved):
        if not isinstance(resolved, dict):
            return self._err("invalid_request", "resolved workspace must be an object",
                             reason="invalid_workspace_data")
        if resolved.get("ok") is False:
            return copy.deepcopy(resolved)
        if resolved.get("schema") != RESOLVED_SCHEMA:
            return self._err("invalid_request",
                             "resolved workspace schema must be %s" % RESOLVED_SCHEMA,
                             reason="invalid_workspace_data",
                             details={"schema": resolved.get("schema")})
        if self.samples or self.gates:
            return self._err("invalid_command", "workspace already imported in this session",
                             reason="workspace_already_imported")
        workspace_id = resolved.get("workspaceId")
        if not isinstance(workspace_id, str) or not workspace_id.strip():
            return self._err("invalid_request", "resolved workspace requires workspaceId",
                             reason="invalid_workspace_data")
        raw_samples = resolved.get("samples")
        if not isinstance(raw_samples, list):
            return self._err("invalid_request", "resolved samples must be a list",
                             reason="invalid_workspace_data")
        new_samples = {}
        new_order = []
        new_lookup = {}
        counters = {"event": self.event_counter}
        seen_locators = set()
        for sample in raw_samples:
            if not isinstance(sample, dict):
                return self._err("validation_failed", "sample entry must be an object",
                                 reason="invalid_sample_data")
            sample_id = sample.get("sampleId")
            if not isinstance(sample_id, str) or not sample_id.strip():
                return self._err("validation_failed", "sampleId is required",
                                 reason="invalid_sample_data")
            sample_id = sample_id.strip()
            if sample_id in new_samples:
                return self._err("validation_failed", "duplicate sampleId %r" % sample_id,
                                 reason="duplicate_sample_id",
                                 details={"sampleId": sample_id})
            name = sample.get("name")
            locator = sample.get("locator")
            sha = sample.get("sha256")
            if not isinstance(name, str) or not name.strip():
                return self._err("validation_failed", "sample name is required",
                                 reason="invalid_sample_data",
                                 details={"sampleId": sample_id})
            if not isinstance(locator, str) or not locator.strip():
                return self._err("validation_failed", "sample locator is required",
                                 reason="invalid_sample_data",
                                 details={"sampleId": sample_id})
            if locator in seen_locators:
                return self._err("validation_failed", "duplicate sample locator",
                                 reason="duplicate_sample_locator",
                                 details={"sampleId": sample_id, "locator": locator})
            if not isinstance(sha, str) or len(sha) != 64:
                return self._err("validation_failed", "sample sha256 is required",
                                 reason="invalid_sample_data",
                                 details={"sampleId": sample_id})
            fcs = sample.get("fcs")
            if not isinstance(fcs, dict):
                return self._err("validation_failed", "sample fcs data is required",
                                 reason="invalid_sample_data",
                                 details={"sampleId": sample_id})
            channels = fcs.get("channels")
            raw_events = fcs.get("events")
            if (not isinstance(channels, list) or not channels
                    or any(not isinstance(ch, str) or not ch.strip() for ch in channels)
                    or len(set(channels)) != len(channels)):
                return self._err("validation_failed", "sample channels must be unique strings",
                                 reason="invalid_sample_data",
                                 details={"sampleId": sample_id})
            if not isinstance(raw_events, list):
                return self._err("validation_failed", "sample events must be a list",
                                 reason="invalid_sample_data",
                                 details={"sampleId": sample_id})
            stored_events = []
            event_ids = []
            for idx, row in enumerate(raw_events):
                if not isinstance(row, list) or len(row) != len(channels):
                    return self._err("validation_failed",
                                     "event %d value count does not match channels" % idx,
                                     reason="invalid_event_data",
                                     details={"sampleId": sample_id, "eventIndex": idx})
                values = []
                for ci, val in enumerate(row):
                    if not is_number(val):
                        return self._err("validation_failed",
                                         "event %d channel %s is not finite numeric"
                                         % (idx, channels[ci]),
                                         reason="invalid_event_data",
                                         details={"sampleId": sample_id, "eventIndex": idx,
                                                  "channel": channels[ci]})
                    values.append(val)
                counters["event"] += 1
                event_id = "event-%06d" % counters["event"]
                stored = {"eventId": event_id, "index": idx, "values": values}
                stored_events.append(stored)
                event_ids.append(event_id)
                new_lookup[event_id] = {"sampleId": sample_id, "index": idx,
                                        "values": values}
            new_samples[sample_id] = {
                "sampleId": sample_id, "name": name.strip(), "locator": locator.strip(),
                "sha256": sha.lower(), "bytesLength": sample.get("bytesLength"),
                "channels": list(channels), "eventIds": event_ids,
                "events": stored_events,
                "fcsMeta": {
                    "version": fcs.get("version"), "dataType": fcs.get("dataType"),
                    "mode": fcs.get("mode"), "byteOrder": fcs.get("byteOrder"),
                    "endian": fcs.get("endian"),
                    "parameterCount": fcs.get("parameterCount"),
                    "eventCount": len(stored_events),
                    "compensationSupported": bool((fcs.get("compensation") or {}).get("supported")),
                },
            }
            new_order.append(sample_id)
            seen_locators.add(locator.strip())
        raw_missing = resolved.get("missing")
        missing = []
        if raw_missing is not None:
            if not isinstance(raw_missing, list):
                return self._err("validation_failed", "missing must be a list",
                                 reason="invalid_missing_report")
            for item in raw_missing:
                if not isinstance(item, dict) or not isinstance(item.get("reason"), str):
                    return self._err("validation_failed",
                                     "missing reference entry requires reason",
                                     reason="invalid_missing_report")
                missing.append(copy.deepcopy(item))
        self.workspace = {
            "workspaceId": workspace_id.strip(),
            "name": resolved.get("name", ""),
            "sourceWorkspaceSchema": resolved.get("sourceWorkspaceSchema"),
            "sourceManifestSha256": resolved.get("sourceManifestSha256"),
            "profile": PROFILE_ID,
        }
        self.samples = new_samples
        self.sample_order = new_order
        self.event_lookup = new_lookup
        self.missing_references = missing
        self.event_counter = counters["event"]
        self._bump_version()
        return ok(sessionId=self.session_id, workspace=copy.deepcopy(self.workspace),
                  samples=self.list_samples()["samples"],
                  missingReferences=copy.deepcopy(self.missing_references),
                  missingCount=len(self.missing_references),
                  resolvedCount=len(new_order), sampleCount=len(new_order),
                  totalEvents=len(self.event_lookup),
                  documentVersion=self.document_version, readOnly=True)

    def _sample_public(self, sample):
        return {
            "sampleId": sample["sampleId"], "name": sample["name"],
            "locator": sample["locator"], "sha256": sample["sha256"],
            "bytesLength": sample.get("bytesLength"),
            "channels": list(sample["channels"]),
            "eventCount": len(sample["events"]),
            "eventIds": list(sample["eventIds"]),
            "fcsMeta": copy.deepcopy(sample.get("fcsMeta")),
        }

    def list_samples(self):
        return ok(sessionId=self.session_id,
                  samples=[self._sample_public(self.samples[sid])
                           for sid in self.sample_order],
                  sampleOrder=list(self.sample_order),
                  resolvedCount=len(self.sample_order),
                  missingCount=len(self.missing_references),
                  documentVersion=self.document_version)

    def get_sample(self, sample_id):
        sample = self.samples.get(sample_id)
        if sample is None:
            return self._err("not_found", "sample %r not found" % (sample_id,),
                             reason="sample_not_found", details={"sampleId": sample_id})
        return ok(sessionId=self.session_id, sample=self._sample_public(sample),
                  documentVersion=self.document_version)

    def get_event(self, event_id):
        info = self.event_lookup.get(event_id)
        if info is None:
            return self._err("not_found", "event %r not found" % (event_id,),
                             reason="event_not_found", details={"eventId": event_id})
        sample = self.samples[info["sampleId"]]
        by_channel = {sample["channels"][i]: info["values"][i]
                      for i in range(len(sample["channels"]))}
        return ok(sessionId=self.session_id, eventId=event_id,
                  sampleId=info["sampleId"], index=info["index"],
                  values=copy.deepcopy(info["values"]), byChannel=by_channel,
                  documentVersion=self.document_version)

    def workspace_report(self):
        return ok(sessionId=self.session_id, workspace=copy.deepcopy(self.workspace),
                  samples=[self._sample_public(self.samples[sid])
                           for sid in self.sample_order],
                  missingReferences=copy.deepcopy(self.missing_references),
                  missingCount=len(self.missing_references),
                  resolvedCount=len(self.sample_order),
                  totalEvents=len(self.event_lookup),
                  boundaryRule=BOUNDARY_RULE, readOnly=True,
                  documentVersion=self.document_version)

    # ---------------- H02: scatter/channel queries ----------------
    def channel_values(self, sample_id, channel):
        try:
            sample = self._require_sample(sample_id)
            idx = self._channel_index(sample, channel)
        except GateError as exc:
            if exc.reason in ("sample_not_found", "channel_not_found"):
                return self._err("not_found", str(exc), reason=exc.reason,
                                 details=exc.details, recoverable=True,
                                 actions=("reselect",))
            return self._from_gate_error(exc)
        return ok(sessionId=self.session_id, sampleId=sample_id, channel=channel,
                  values=[ev["values"][idx] for ev in sample["events"]],
                  eventIds=list(sample["eventIds"]), documentVersion=self.document_version)

    def scatter(self, sample_id, x_channel="x", y_channel="y"):
        try:
            sample = self._require_sample(sample_id)
            xi = self._channel_index(sample, x_channel)
            yi = self._channel_index(sample, y_channel)
            if x_channel == y_channel:
                raise GateError("x and y channels must differ", "invalid_channels",
                                {"sampleId": sample_id, "channel": x_channel})
        except GateError as exc:
            if exc.reason in ("sample_not_found", "channel_not_found"):
                return self._err("not_found", str(exc), reason=exc.reason,
                                 details=exc.details, recoverable=True,
                                 actions=("reselect",))
            return self._from_gate_error(exc)
        points = []
        for ev in sample["events"]:
            points.append({"eventId": ev["eventId"], "index": ev["index"],
                           "x": ev["values"][xi], "y": ev["values"][yi]})
        return ok(sessionId=self.session_id, sampleId=sample_id,
                  sampleName=sample["name"], xChannel=x_channel, yChannel=y_channel,
                  eventCount=len(points), eventIds=[p["eventId"] for p in points],
                  points=points, documentVersion=self.document_version)

    # ---------------- H02/H03: gates / hierarchy / statistics ----------------
    def _normalize_gate_patch(self, gate, patch):
        if not isinstance(patch, dict):
            raise GateError("gate patch must be an object", "invalid_gate_patch")
        if not patch:
            raise GateError("gate patch is empty", "empty_patch")
        updated = copy.deepcopy(gate)
        if gate["kind"] == "rectangle":
            allowed = ("name", "x_min", "x_max", "y_min", "y_max")
            unknown = [k for k in patch if k not in allowed]
            if unknown:
                raise GateError("unsupported rectangle gate property %r" % (unknown[0],),
                                "invalid_gate_property",
                                {"unsupported": unknown, "supported": list(allowed)})
            params = dict(gate["parameters"])
            for key in ("x_min", "x_max", "y_min", "y_max"):
                if key in patch:
                    params[key] = patch[key]
            updated["parameters"] = normalize_rectangle(
                params["x_min"], params["x_max"], params["y_min"], params["y_max"])
            if "name" in patch:
                if not isinstance(patch["name"], str) or not patch["name"].strip():
                    raise GateError("gate name must be a non-empty string",
                                    "invalid_gate_name")
                updated["name"] = patch["name"].strip()
            return updated
        allowed = ("name", "vertices")
        unknown = [k for k in patch if k not in allowed]
        if unknown:
            raise GateError("unsupported polygon gate property %r" % (unknown[0],),
                            "invalid_gate_property",
                            {"unsupported": unknown, "supported": list(allowed)})
        if "vertices" in patch:
            updated["parameters"] = {"vertices": normalize_polygon(patch["vertices"])}
        if "name" in patch:
            if not isinstance(patch["name"], str) or not patch["name"].strip():
                raise GateError("gate name must be a non-empty string",
                                "invalid_gate_name")
            updated["name"] = patch["name"].strip()
        return updated

    def _make_gate(self, sample_id, kind, parameters, x_channel, y_channel,
                   name, gate_id, parent_gate_id):
        sample = self._require_sample(sample_id)
        explicit_id = None
        if gate_id is not None:
            if not isinstance(gate_id, str) or not gate_id.strip():
                raise GateError("gate_id must be a non-empty string", "invalid_gate_id")
            explicit_id = gate_id.strip()
            if explicit_id in self.gates:
                raise GateError("gate id %r already exists" % explicit_id,
                                "duplicate_gate_id", {"gateId": explicit_id})
        if not isinstance(x_channel, str) or not isinstance(y_channel, str):
            raise GateError("gate channels must be strings", "invalid_gate_channels")
        if x_channel == y_channel:
            raise GateError("x and y channels must differ", "invalid_gate_channels",
                            {"sampleId": sample_id, "channel": x_channel})
        self._channel_index(sample, x_channel)
        self._channel_index(sample, y_channel)
        if parent_gate_id is not None:
            parent = self.gates.get(parent_gate_id)
            if parent is None:
                raise GateError("parent gate %r not found" % (parent_gate_id,),
                                "parent_gate_not_found",
                                {"parentGateId": parent_gate_id})
            if parent["sampleId"] != sample_id:
                raise GateError("parent gate belongs to a different sample",
                                "parent_sample_mismatch",
                                {"sampleId": sample_id, "parentSampleId": parent["sampleId"]})
        gate_name = name.strip() if isinstance(name, str) and name.strip() else (
            "%s Gate" % kind.capitalize())
        gate = {
            "gateId": explicit_id or "gate-pending", "sampleId": sample_id,
            "kind": kind, "name": gate_name, "xChannel": x_channel,
            "yChannel": y_channel, "parentGateId": parent_gate_id,
            "parameters": parameters, "boundaryRule": BOUNDARY_RULE,
        }
        self._validate_gate_geometry(gate)
        if explicit_id is not None:
            gid = explicit_id
            suffix = gid[5:] if gid.startswith("gate-") else ""
            if suffix.isdigit():
                self.gate_counter = max(self.gate_counter, int(suffix))
        else:
            gid = self._new_gate_id()
        gate["gateId"] = gid
        return gate

    def create_rectangle_gate(self, sample_id, x_min, x_max, y_min, y_max,
                              x_channel="x", y_channel="y", name=None,
                              gate_id=None, parent_gate_id=None):
        try:
            rect = normalize_rectangle(x_min, x_max, y_min, y_max)
            gate = self._make_gate(sample_id, "rectangle", rect, x_channel, y_channel,
                                   name, gate_id, parent_gate_id)
        except GateError as exc:
            return self._from_gate_error(exc)

        def mutate():
            self.gates[gate["gateId"]] = gate
            self.gate_order.append(gate["gateId"])
            self._recompute_statistics_into_state()
            gid = gate["gateId"]
            return {"gate": copy.deepcopy(gate),
                    "memberIds": list(self.gate_member_map[gid]),
                    "count": self.statistics[gid]["count"],
                    "statistics": copy.deepcopy(self.statistics[gid]),
                    "stale": False}
        return self._perform_gate_change("create rectangle gate %s" % gate["gateId"],
                                         mutate)

    def create_polygon_gate(self, sample_id, vertices, x_channel="x", y_channel="y",
                            name=None, gate_id=None, parent_gate_id=None):
        try:
            normalized = normalize_polygon(vertices)
            gate = self._make_gate(sample_id, "polygon", {"vertices": normalized},
                                   x_channel, y_channel, name, gate_id, parent_gate_id)
        except GateError as exc:
            return self._from_gate_error(exc)

        def mutate():
            self.gates[gate["gateId"]] = gate
            self.gate_order.append(gate["gateId"])
            self._recompute_statistics_into_state()
            gid = gate["gateId"]
            return {"gate": copy.deepcopy(gate),
                    "memberIds": list(self.gate_member_map[gid]),
                    "count": self.statistics[gid]["count"],
                    "statistics": copy.deepcopy(self.statistics[gid]),
                    "stale": False}
        return self._perform_gate_change("create polygon gate %s" % gate["gateId"],
                                         mutate)

    def update_gate(self, gate_id, **patch):
        def mutate():
            gate = self.gates.get(gate_id)
            if gate is None:
                raise GateError("gate %r not found" % (gate_id,), "gate_not_found",
                                {"gateId": gate_id})
            updated = self._normalize_gate_patch(gate, patch)
            self._validate_gate_geometry(updated)
            self.gates[gate_id] = updated
            self.statistics_stale = True
            return {"gate": copy.deepcopy(updated), "stale": True,
                    "requiresRefresh": True}
        return self._perform_gate_change("update gate %s" % gate_id, mutate)

    def set_gate_parent(self, gate_id, parent_gate_id):
        def mutate():
            gate = self.gates.get(gate_id)
            if gate is None:
                raise GateError("gate %r not found" % (gate_id,), "gate_not_found",
                                {"gateId": gate_id})
            if parent_gate_id is not None:
                parent = self.gates.get(parent_gate_id)
                if parent is None:
                    raise GateError("parent gate %r not found" % (parent_gate_id,),
                                    "parent_gate_not_found",
                                    {"parentGateId": parent_gate_id})
                if parent["sampleId"] != gate["sampleId"]:
                    raise GateError("parent gate belongs to a different sample",
                                    "parent_sample_mismatch",
                                    {"sampleId": gate["sampleId"],
                                     "parentSampleId": parent["sampleId"]})
                seen = set()
                cur = parent_gate_id
                while cur is not None:
                    if cur == gate_id:
                        raise GateError("setting parent would create a gate cycle",
                                        "cycle_detected",
                                        {"gateId": gate_id, "parentGateId": parent_gate_id})
                    if cur in seen:
                        raise GateError("existing gate hierarchy has a cycle",
                                        "cycle_detected", {"gateId": cur})
                    seen.add(cur)
                    cur = self.gates[cur].get("parentGateId")
            updated = copy.deepcopy(gate)
            updated["parentGateId"] = parent_gate_id
            if updated == gate:
                return {"gate": copy.deepcopy(gate), "stale": self.statistics_stale,
                        "noChange": True}
            self.gates[gate_id] = updated
            self.statistics_stale = True
            return {"gate": copy.deepcopy(updated), "stale": True,
                    "requiresRefresh": True}
        return self._perform_gate_change("set parent of gate %s" % gate_id, mutate)

    def refresh_statistics(self):
        self._recompute_statistics_into_state()
        self._bump_version()
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  gateCount=len(self.gates), stale=False,
                  statisticsOrder=list(self.statistics_order),
                  statistics=[copy.deepcopy(self.statistics[gid])
                              for gid in self.statistics_order],
                  gateMembers=copy.deepcopy(self.gate_member_map))

    def _require_current_statistics(self, gate_id):
        if gate_id not in self.gates:
            return None, self._err("not_found", "gate %r not found" % (gate_id,),
                                   reason="gate_not_found", details={"gateId": gate_id})
        if self.statistics_stale:
            return None, self._err(
                "invalid_command", "gate statistics are stale; call refresh_statistics()",
                reason="statistics_stale",
                details={"gateId": gate_id, "requires": "refresh_statistics"},
                recoverable=True, actions=("reload",))
        if gate_id not in self.statistics or gate_id not in self.gate_member_map:
            return None, self._err("invalid_command", "gate statistics unavailable",
                                   reason="statistics_missing",
                                   details={"gateId": gate_id}, recoverable=True,
                                   actions=("reload",))
        return self.statistics[gate_id], None

    def gate_members(self, gate_id):
        stats, err = self._require_current_statistics(gate_id)
        if err is not None:
            return err
        return ok(sessionId=self.session_id, gateId=gate_id,
                  memberIds=list(self.gate_member_map[gate_id]),
                  count=len(self.gate_member_map[gate_id]),
                  statistics=copy.deepcopy(stats), stale=False,
                  boundaryRule=BOUNDARY_RULE, documentVersion=self.document_version)

    def get_gate_statistics(self, gate_id):
        stats, err = self._require_current_statistics(gate_id)
        if err is not None:
            return err
        return ok(sessionId=self.session_id, gateId=gate_id,
                  statistics=copy.deepcopy(stats),
                  memberIds=list(self.gate_member_map[gate_id]),
                  count=stats["count"], stale=False,
                  boundaryRule=BOUNDARY_RULE, documentVersion=self.document_version)

    def list_gates(self, sample_id=None):
        gates = []
        for gid in self.gate_order:
            gate = self.gates[gid]
            if sample_id is not None and gate["sampleId"] != sample_id:
                continue
            gates.append(copy.deepcopy(gate))
        return ok(sessionId=self.session_id, gates=gates, gateOrder=list(self.gate_order),
                  stale=self.statistics_stale, boundaryRule=BOUNDARY_RULE,
                  documentVersion=self.document_version)

    def gate_tree(self, sample_id=None):
        if self.statistics_stale:
            return self._err("invalid_command", "gate statistics are stale; call refresh_statistics()",
                             reason="statistics_stale", recoverable=True,
                             actions=("reload",))
        children = {}
        roots = []
        for gid in self.gate_order:
            gate = self.gates[gid]
            if sample_id is not None and gate["sampleId"] != sample_id:
                continue
            parent = gate.get("parentGateId")
            if parent is None:
                roots.append(gid)
            else:
                children.setdefault(parent, []).append(gid)

        def build(gid):
            gate = copy.deepcopy(self.gates[gid])
            gate["statistics"] = copy.deepcopy(self.statistics[gid])
            gate["memberIds"] = list(self.gate_member_map[gid])
            gate["children"] = [build(c) for c in children.get(gid, [])]
            return gate
        return ok(sessionId=self.session_id, trees=[build(r) for r in roots],
                  stale=False, documentVersion=self.document_version)

    # ---------------- undo / redo (gate definitions + cached stats) ----------------
    def undo(self):
        if not self.undo_stack:
            return self._err("invalid_command", "undo stack is empty",
                             reason="empty_undo_stack")
        entry = self.undo_stack.pop()
        self._restore_gate_state(entry["before"])
        self.redo_stack.append(entry)
        self._bump_version()
        return ok(sessionId=self.session_id, undone=True,
                  description=entry["description"], documentVersion=self.document_version,
                  undoDepth=len(self.undo_stack), redoDepth=len(self.redo_stack),
                  stale=self.statistics_stale, gateCount=len(self.gates))

    def redo(self):
        if not self.redo_stack:
            return self._err("invalid_command", "redo stack is empty",
                             reason="empty_redo_stack")
        entry = self.redo_stack.pop()
        self._restore_gate_state(entry["after"])
        self.undo_stack.append(entry)
        self._bump_version()
        return ok(sessionId=self.session_id, redone=True,
                  description=entry["description"], documentVersion=self.document_version,
                  undoDepth=len(self.undo_stack), redoDepth=len(self.redo_stack),
                  stale=self.statistics_stale, gateCount=len(self.gates))

    # ---------------- summary / snapshots ----------------
    def summary(self):
        return {
            "schema": SESSION_SCHEMA, "sessionId": self.session_id,
            "workspaceId": self.workspace.get("workspaceId"),
            "sampleCount": len(self.sample_order),
            "eventCount": len(self.event_lookup),
            "missingCount": len(self.missing_references),
            "gateCount": len(self.gates), "gateOrder": list(self.gate_order),
            "statisticsStale": self.statistics_stale,
            "statisticsOrder": list(self.statistics_order),
            "documentVersion": self.document_version,
            "undoDepth": len(self.undo_stack), "redoDepth": len(self.redo_stack),
            "boundaryRule": BOUNDARY_RULE, "profile": PROFILE_ID,
        }

    def to_snapshot(self):
        return {
            "schema": SESSION_SCHEMA, "sessionId": self.session_id,
            "profile": PROFILE_ID, "boundaryRule": BOUNDARY_RULE,
            "workspace": copy.deepcopy(self.workspace),
            "samples": {sid: copy.deepcopy(self.samples[sid]) for sid in self.sample_order},
            "sampleOrder": list(self.sample_order),
            "missingReferences": copy.deepcopy(self.missing_references),
            "gates": {gid: copy.deepcopy(self.gates[gid]) for gid in self.gate_order},
            "gateOrder": list(self.gate_order),
            "gateMembers": copy.deepcopy(self.gate_member_map),
            "statistics": copy.deepcopy(self.statistics),
            "statisticsOrder": list(self.statistics_order),
            "statisticsStale": self.statistics_stale,
            "documentVersion": self.document_version,
            "versionCounter": self.version_counter,
            "counters": {"event": self.event_counter, "gate": self.gate_counter},
        }

    def snapshot_json(self):
        return json.dumps(self.to_snapshot(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    @classmethod
    def from_snapshot(cls, data, session_id=None):
        if not isinstance(data, dict) or data.get("schema") != SESSION_SCHEMA:
            raise ValueError("invalid events session snapshot schema")
        sess = cls(session_id=session_id or data.get("sessionId") or "events-session")
        sess.workspace = copy.deepcopy(data.get("workspace") or {})
        sess.sample_order = list(data.get("sampleOrder") or [])
        raw_samples = data.get("samples") or {}
        sess.samples = {sid: copy.deepcopy(raw_samples[sid]) for sid in sess.sample_order}
        sess.missing_references = copy.deepcopy(data.get("missingReferences") or [])
        sess.gate_order = list(data.get("gateOrder") or [])
        raw_gates = data.get("gates") or {}
        sess.gates = {gid: copy.deepcopy(raw_gates[gid]) for gid in sess.gate_order}
        sess.gate_member_map = copy.deepcopy(data.get("gateMembers") or {})
        sess.statistics = copy.deepcopy(data.get("statistics") or {})
        sess.statistics_order = list(data.get("statisticsOrder") or [])
        sess.statistics_stale = bool(data.get("statisticsStale", False))
        raw_version = data.get("documentVersion") or "r1"
        sess.document_version = raw_version
        version_counter = 1
        if isinstance(raw_version, str) and raw_version.startswith("r") \
                and raw_version[1:].isdigit():
            version_counter = max(1, int(raw_version[1:]))
        sess.version_counter = max(version_counter, int(data.get("versionCounter", 1)))
        counters = data.get("counters") or {}
        sess.event_counter = max(0, int(counters.get("event", 0)))
        sess.gate_counter = max(0, int(counters.get("gate", 0)))
        sess.event_lookup = {}
        for sid in sess.sample_order:
            sample = sess.samples[sid]
            for ev in sample.get("events") or []:
                sess.event_lookup[ev["eventId"]] = {
                    "sampleId": sid, "index": ev["index"],
                    "values": copy.deepcopy(ev["values"])}
                eid = ev["eventId"]
                if eid.startswith("event-") and eid[6:].isdigit():
                    sess.event_counter = max(sess.event_counter, int(eid[6:]))
            for eid in sample.get("eventIds") or []:
                if eid.startswith("event-") and eid[6:].isdigit():
                    sess.event_counter = max(sess.event_counter, int(eid[6:]))
        for gid in sess.gate_order:
            if gid.startswith("gate-") and gid[5:].isdigit():
                sess.gate_counter = max(sess.gate_counter, int(gid[5:]))
        return sess


__all__ = ["EventSession", "SESSION_SCHEMA", "RESOLVED_SCHEMA", "capability_diff",
           "profile_info", "unverified_external_report"]
