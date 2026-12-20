#!/usr/bin/env python3
"""In-memory mock core/service for PACT-01 contract replay (standard library only).

Implements the 12 intents of contracts/ports.json using only contract structures.
This mock validates protocol/versioning/conflict/replay boundaries; it is NOT a
scientific engine, file-format adapter, UI or production store.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

CONTRACT_VERSION = "1.0.0"
FIXED_TS = "2026-12-16T10:00:00+08:00"
ERRORS = json.loads((Path(__file__).resolve().parents[2] / "contracts" / "errors.json").read_text(encoding="utf-8"))
ERROR_CATALOG = {e["code"]: e for e in ERRORS["errors"]}
SUPPORTED_CAPABILITIES = {
    "sheet.read": "1.0.0",
    "sheet.edit": "1.0.0",
    "analysis.run": "1.0.0",
    "file.prepare": "1.0.0",
    "file.commit": "1.0.0",
    "session.snapshot": "1.0.0",
    "document.text": "1.0.0",
    "slide.edit": "1.0.0",
}


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprint(label: str) -> str:
    return "sha256:" + sha256_text(label)


def _semver_tuple(v: str):
    return tuple(int(x) for x in str(v).split(".")[:3])


class MockCore:
    def __init__(self):
        self.contract_version = CONTRACT_VERSION
        self.trace_counter = 0
        self.event_counter = 0
        self.tx_counter = 17
        self.link_counter = 0
        self.session_counter = 0
        self.rev_counter = 7  # next created revision is r8
        self.events = []
        self.sessions = {}
        self.links = {}
        self.assets = {
            "asset:G1:main": {
                "assetId": "asset:G1:main",
                "projectId": "proj:lab:001",
                "format": "xlsx",
                "currentRevision": "r7",
                "revisions": {"r1": {"frozen": True}, "r6": {}, "r7": {}},
                "frozenRevisions": {"r1"},
                "fingerprint": fingerprint("G1.xlsx:r7"),
                "cells": {
                    "Raw!B4": {"value": 3, "valueType": "number"},
                    "Raw!A2": {"value": "0007", "valueType": "text"},
                },
                "objects": {
                    "cell:Raw!B4": {"kind": "cell", "type": "cell",
                                    "selector": {"kind": "sheet.cell", "sheet": "Raw", "cell": "B4"},
                                    "coordinates": {"sheet": "Raw", "cell": "B4", "row": 4, "column": 2}},
                    "cell:Raw!A2": {"kind": "cell", "type": "cell",
                                    "selector": {"kind": "sheet.cell", "sheet": "Raw", "cell": "A2"},
                                    "coordinates": {"sheet": "Raw", "cell": "A2", "row": 2, "column": 1}},
                    "range:Raw!B2:B4": {"kind": "range", "type": "range",
                                        "selector": {"kind": "sheet.range", "sheet": "Raw", "range": "B2:B4"},
                                        "coordinates": {"sheet": "Raw", "range": "B2:B4", "startRow": 2,
                                                        "startColumn": 2, "endRow": 4, "endColumn": 2}},
                    "range:Raw!C2:C4": {"kind": "range", "type": "range",
                                        "selector": {"kind": "sheet.range", "sheet": "Raw", "range": "C2:C4"},
                                        "coordinates": {"sheet": "Raw", "range": "C2:C4", "startRow": 2,
                                                        "startColumn": 3, "endRow": 4, "endColumn": 3}},
                    "analysis:run-s1-001:pValue": {"kind": "analysisResult", "type": "analysisResult",
                                                   "selector": {"kind": "analysis.field", "runId": "run-s1-001",
                                                                "field": "pValue"},
                                                   "coordinates": {"field": "pValue"}},
                    "chart:chart-1": {"kind": "chart", "type": "chart",
                                      "selector": {"kind": "analysis.field", "runId": "run-s1-001",
                                                   "field": "chart"},
                                      "coordinates": {"chart": "means"}},
                },
                "invalidated": set(),
            }
        }

    # ---------------- helpers ----------------
    def _next_trace(self):
        self.trace_counter += 1
        return f"trace-{self.trace_counter:04d}"

    def _error(self, code, message, request_id=None, scope_summary=None, *, asset_id=None,
               session_id=None, target=None, details=None, recoverable=None, actions=None):
        cat = ERROR_CATALOG[code]
        scope = {"summary": scope_summary or message}
        if asset_id:
            scope["assetId"] = asset_id
        if session_id:
            scope["sessionId"] = session_id
        if target is not None:
            scope["target"] = copy.deepcopy(target)
        err = {
            "code": code,
            "message": message,
            "scope": scope,
            "recoverable": cat["recoverable"] if recoverable is None else recoverable,
            "actions": list(cat["actions"] if actions is None else actions),
            "traceId": self._next_trace(),
        }
        if details is not None:
            err["details"] = details
        resp = {"ok": False, "contractVersion": self.contract_version, "error": err}
        if request_id:
            resp["requestId"] = request_id
        return resp

    def _check_version(self, req):
        if not isinstance(req, dict):
            return self._error("invalid_request", "request must be an object", actions=["none"])
        rid = req.get("requestId")
        v = req.get("contractVersion")
        if not v:
            return self._error("invalid_request", "missing contractVersion", rid, actions=["none"])
        try:
            major = int(str(v).split(".", 1)[0])
        except ValueError:
            return self._error("invalid_request", f"bad contractVersion {v!r}", rid, actions=["none"])
        if major != 1:
            return self._error("unsupported_version", f"major version {major} is not supported", rid,
                               details={"contractVersion": v, "supportedMajor": 1},
                               actions=["none"], recoverable=False)
        return None

    def _require_session(self, session_id, req, intent):
        s = self.sessions.get(session_id)
        rid = req.get("requestId")
        if not s:
            return None, self._error("not_found", f"session {session_id} not found", rid,
                                     session_id=session_id, details={"intent": intent})
        if s["disposed"]:
            return None, self._error("session_disposed", f"session {session_id} was disposed", rid,
                                     session_id=session_id, actions=["reconnect"], recoverable=False)
        return s, None

    def _emit(self, session, event_type, **fields):
        self.event_counter += 1
        session["eventSeq"] = session.get("eventSeq", 0) + 1
        ev = {"contractVersion": self.contract_version,
              "eventId": f"evt-{self.event_counter:04d}", "seq": session["eventSeq"],
              "type": event_type, "sessionId": session["sessionId"]}
        ev.update(fields)
        self.events.append(copy.deepcopy(ev))
        return ev

    def _asset_for_session(self, session):
        return self.assets[session["assetId"]]

    def _make_ref(self, asset_id, object_id, revision):
        obj = self.assets[asset_id]["objects"][object_id]
        return {"projectId": self.assets[asset_id]["projectId"], "assetId": asset_id,
                "objectId": object_id, "kind": obj["kind"], "selector": copy.deepcopy(obj["selector"]),
                "revision": revision}

    def _new_revision(self, asset, frozen=False):
        self.rev_counter += 1
        rev = f"r{self.rev_counter}"
        asset["revisions"][rev] = {"frozen": frozen}
        return rev

    # ---------------- test hooks ----------------
    def invalidate_ref(self, asset_id, object_id):
        self.assets[asset_id]["invalidated"].add(object_id)

    def clear_invalidated(self, asset_id):
        self.assets[asset_id]["invalidated"].clear()

    def subscribe(self, session_id, name):
        self.sessions[session_id]["subscriptions"].append(name)

    def current_cell(self, asset_id, key):
        return self.assets[asset_id]["cells"].get(key)

    def asset_summary(self, asset_id):
        a = self.assets[asset_id]
        return {"assetId": asset_id, "currentRevision": a["currentRevision"],
                "fingerprint": a["fingerprint"]}

    def external_modify(self, asset_id, label="external"):
        a = self.assets[asset_id]
        rev = self._new_revision(a)
        a["currentRevision"] = rev
        a["fingerprint"] = fingerprint(label)
        return rev

    def events_for_session(self, session_id):
        return [copy.deepcopy(e) for e in self.events if e["sessionId"] == session_id]

    def events_since(self, session_id, last_seq):
        return [e for e in self.events_for_session(session_id) if e["seq"] > last_seq]

    # ---------------- capabilities / open ----------------
    def open(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        rid = req.get("requestId")
        fmt = req.get("format")
        if fmt not in {"xlsx", "docx", "pptx", "mock.table", "mock.result", "mock.document"}:
            return self._error("unsupported_format", f"format {fmt!r} is not supported", rid,
                               details={"format": fmt}, actions=["none"], recoverable=False)
        for cap in req.get("requiredCapabilities", []) or []:
            cid = cap.get("capabilityId")
            req_ver = cap.get("version", "0.0.0")
            supported = SUPPORTED_CAPABILITIES.get(cid)
            if supported is None or _semver_tuple(req_ver) > _semver_tuple(supported):
                if cap.get("required", True):
                    return self._error(
                        "unsupported_capability", f"required capability {cid}@{req_ver} is not supported",
                        rid, details={"capabilityId": cid, "requiredVersion": req_ver,
                                      "supportedVersion": supported})
        fh = req.get("fileHandle", {})
        if fh.get("access") not in {"read", "readWrite"}:
            return self._error("invalid_request", "fileHandle.access must be read or readWrite", rid,
                               actions=["none"])
        asset_id = "asset:G1:main"
        asset = self.assets[asset_id]
        self.session_counter += 1
        session_id = f"sess-{self.session_counter}"
        read_only = fh.get("access") == "read"
        session = {
            "sessionId": session_id,
            "assetId": asset_id,
            "format": fmt,
            "readOnly": read_only,
            "currentRevision": asset["currentRevision"],
            "subscriptions": ["ui"],
            "handles": 1,
            "timers": 0,
            "disposed": False,
            "eventSeq": 0,
            "appliedCommands": {},
            "transactions": {},
            "undoCommands": {},
            "prepared": {},
            "commitResults": {},
            "runs": {},
            "currentResult": None,
            "snapshots": {},
            "snapshotCounter": 0,
        }
        self.sessions[session_id] = session
        return {
            "ok": True, "contractVersion": self.contract_version, "requestId": rid,
            "sessionId": session_id, "format": fmt, "readOnly": read_only,
            "readOnlyReason": "read_only_handle" if read_only else None,
            "currentRevision": asset["currentRevision"],
            "capabilities": [
                {"capabilityId": cid, "version": ver, "required": cid in {"sheet.read", "sheet.edit"}}
                for cid, ver in SUPPORTED_CAPABILITIES.items()
            ],
        }

    # ---------------- selection / resolve ----------------
    def resolve(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        s, err = self._require_session(req.get("sessionId"), req, "selection.resolve")
        if err:
            return err
        rid = req.get("requestId")
        ref = req.get("ref") or {}
        selector = ref.get("selector") or {}
        supported_selectors = {"sheet.cell", "sheet.range", "document.text", "slide.shape", "analysis.field"}
        if selector.get("kind") not in supported_selectors:
            return self._error("unsupported_operation", f"unsupported selector kind {selector.get('kind')!r}",
                               rid, session_id=s["sessionId"], actions=["reselect"], recoverable=False)
        asset = self.assets.get(ref.get("assetId"))
        if not asset or ref.get("objectId") not in asset["objects"]:
            return self._error("not_found", f"object {ref.get('objectId')!r} not found", rid,
                               asset_id=ref.get("assetId"), session_id=s["sessionId"], target=ref)
        if ref["objectId"] in asset["invalidated"]:
            return self._error("ref_invalidated", "reference is invalidated or ambiguous after external edit",
                               rid, asset_id=ref["assetId"], session_id=s["sessionId"], target=ref,
                               actions=["compare", "reload", "reselect"], recoverable=True,
                               details={"reason": "ambiguous_column_match"})
        if ref.get("revision") not in asset["revisions"]:
            return self._error("stale_revision", f"revision {ref.get('revision')!r} is unknown or stale", rid,
                               asset_id=ref["assetId"], session_id=s["sessionId"], target=ref,
                               actions=["reload", "compare", "saveAs"], recoverable=True)
        obj = asset["objects"][ref["objectId"]]
        return {
            "ok": True, "contractVersion": self.contract_version, "requestId": rid,
            "sessionId": s["sessionId"], "ref": copy.deepcopy(ref), "type": obj["type"],
            "coordinates": copy.deepcopy(obj["coordinates"]),
            "source": {"assetId": ref["assetId"], "revision": ref["revision"]},
            "unit": None, "valid": True,
        }

    # ---------------- apply / undo ----------------
    def apply(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        s, err = self._require_session(req.get("sessionId"), req, "apply")
        if err:
            return err
        rid = req.get("requestId")
        cmd = req.get("commandId")
        if cmd in s["appliedCommands"]:
            cached = copy.deepcopy(s["appliedCommands"][cmd])
            cached["requestId"] = rid
            cached["idempotentReplay"] = True
            return cached
        if s["readOnly"]:
            return self._error("read_only", "session is read-only", rid, session_id=s["sessionId"],
                               actions=["none"], recoverable=False)
        asset = self._asset_for_session(s)
        base_rev = req.get("baseRev")
        op = req.get("operation") or {}
        target = copy.deepcopy(op.get("target") or {})
        if base_rev != asset["currentRevision"]:
            return self._error(
                "version_conflict", f"baseRev {base_rev} does not match current {asset['currentRevision']}",
                rid, asset_id=s["assetId"], session_id=s["sessionId"], target=target,
                details={"baseRev": base_rev, "currentRev": asset["currentRevision"], "target": target},
                actions=["compare", "reload", "saveAs"], recoverable=True)
        if op.get("op") not in {"set", "unset"}:
            return self._error("unsupported_operation", f"unsupported apply op {op.get('op')!r}", rid,
                               session_id=s["sessionId"], actions=["reselect"], recoverable=False)
        if target.get("assetId") != s["assetId"] or target.get("objectId") not in asset["objects"]:
            return self._error("not_found", f"target {target.get('objectId')!r} not found", rid,
                               asset_id=s["assetId"], session_id=s["sessionId"], target=target)
        if target.get("revision") in asset["frozenRevisions"]:
            return self._error("frozen_target", f"revision {target.get('revision')} is frozen", rid,
                               asset_id=s["assetId"], session_id=s["sessionId"], target=target,
                               details={"frozenRevision": target.get("revision")},
                               actions=["none"], recoverable=False)
        if target.get("revision") != base_rev:
            return self._error("stale_revision", "target revision does not match baseRev", rid,
                               asset_id=s["assetId"], session_id=s["sessionId"], target=target,
                               actions=["reload", "compare", "saveAs"], recoverable=True)
        obj = asset["objects"][target["objectId"]]
        if obj["kind"] != "cell":
            return self._error("unsupported_operation", "mock only applies cell targets", rid,
                               asset_id=s["assetId"], session_id=s["sessionId"], target=target,
                               actions=["reselect"], recoverable=False)
        cell_key = obj["selector"]["sheet"] + "!" + obj["selector"]["cell"]
        current = asset["cells"][cell_key]
        if op["op"] == "unset":
            new_value, new_type = None, "null"
        else:
            new_value = op.get("value")
            new_type = op.get("valueType")
            if new_type is None:
                if isinstance(new_value, bool):
                    new_type = "boolean"
                elif isinstance(new_value, (int, float)):
                    new_type = "number"
                elif isinstance(new_value, str) and new_value.startswith("="):
                    new_type = "formulaText"
                elif isinstance(new_value, str):
                    new_type = "text"
                elif new_value is None:
                    new_type = "null"
        type_ok = {
            "number": isinstance(new_value, (int, float)) and not isinstance(new_value, bool),
            "text": isinstance(new_value, str),
            "formulaText": isinstance(new_value, str) and new_value.startswith("="),
            "boolean": isinstance(new_value, bool),
            "date": isinstance(new_value, str) and len(new_value) > 0,
            "null": new_value is None,
        }.get(new_type, False)
        if not type_ok or (current["valueType"] != "null" and new_type not in {current["valueType"], "null"}):
            return self._error("type_mismatch",
                               f"value type {new_type} cannot be written to {cell_key} ({current['valueType']})",
                               rid, asset_id=s["assetId"], session_id=s["sessionId"], target=target,
                               details={"expectedType": current["valueType"], "actualType": new_type},
                               actions=["none"], recoverable=False)
        old_value, old_type = current["value"], current["valueType"]
        next_rev = self._new_revision(asset)
        asset["cells"][cell_key] = {"value": new_value, "valueType": new_type}
        asset["currentRevision"] = next_rev
        asset["fingerprint"] = fingerprint(f"G1.xlsx:{next_rev}")
        s["currentRevision"] = next_rev
        txid = f"tx{self.tx_counter}"
        self.tx_counter += 1
        changed = {"assetId": s["assetId"], "range": cell_key, "selector": copy.deepcopy(target["selector"])}
        inverse_target = copy.deepcopy(target)
        inverse_target["revision"] = next_rev
        inverse = [{"op": "set", "target": inverse_target, "value": old_value,
                    "valueType": old_type, "previousValue": new_value}]
        event = self._emit(s, "DatasetChanged", transactionId=txid, assetId=s["assetId"],
                           changedRange=changed, nextRev=next_rev,
                           versionVector={s["assetId"]: next_rev})
        resp = {
            "ok": True, "contractVersion": self.contract_version, "requestId": rid,
            "sessionId": s["sessionId"], "commandId": cmd, "transactionId": txid,
            "baseRev": base_rev, "nextRev": next_rev, "changedRange": changed,
            "inverse": inverse, "events": [event],
        }
        s["appliedCommands"][cmd] = copy.deepcopy(resp)
        s["transactions"][txid] = {
            "transactionId": txid, "commandId": cmd, "baseRev": base_rev, "nextRev": next_rev,
            "target": target, "cell_key": cell_key, "old_value": old_value, "old_type": old_type,
            "new_value": new_value, "new_type": new_type, "changedRange": changed,
            "undone": False,
        }
        return resp

    def undo(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        s, err = self._require_session(req.get("sessionId"), req, "undo")
        if err:
            return err
        rid = req.get("requestId")
        cmd = req.get("commandId")
        if cmd in s["undoCommands"]:
            cached = copy.deepcopy(s["undoCommands"][cmd])
            cached["requestId"] = rid
            return cached
        if s["readOnly"]:
            return self._error("read_only", "session is read-only", rid, session_id=s["sessionId"],
                               actions=["none"], recoverable=False)
        asset = self._asset_for_session(s)
        base_rev = req.get("baseRev")
        if base_rev != asset["currentRevision"]:
            return self._error("version_conflict",
                               f"baseRev {base_rev} does not match current {asset['currentRevision']}", rid,
                               asset_id=s["assetId"], session_id=s["sessionId"],
                               details={"baseRev": base_rev, "currentRev": asset["currentRevision"]},
                               actions=["compare", "reload", "saveAs"], recoverable=True)
        tx = s["transactions"].get(req.get("targetTransactionId"))
        if not tx or tx["undone"]:
            return self._error("invalid_command", "transaction is unknown or already undone", rid,
                               asset_id=s["assetId"], session_id=s["sessionId"], actions=["none"],
                               recoverable=False)
        next_rev = self._new_revision(asset)
        asset["cells"][tx["cell_key"]] = {"value": tx["old_value"], "valueType": tx["old_type"]}
        asset["currentRevision"] = next_rev
        asset["fingerprint"] = fingerprint(f"G1.xlsx:{next_rev}")
        s["currentRevision"] = next_rev
        txid = f"tx{self.tx_counter}"
        self.tx_counter += 1
        inverse_target = copy.deepcopy(tx["target"])
        inverse_target["revision"] = next_rev
        inverse = [{"op": "set", "target": inverse_target, "value": tx["new_value"],
                    "valueType": tx["new_type"], "previousValue": tx["old_value"]}]
        event = self._emit(s, "DatasetChanged", transactionId=txid, assetId=s["assetId"],
                           changedRange=tx["changedRange"], nextRev=next_rev,
                           versionVector={s["assetId"]: next_rev})
        tx["undone"] = True
        resp = {
            "ok": True, "contractVersion": self.contract_version, "requestId": rid,
            "sessionId": s["sessionId"], "commandId": cmd, "transactionId": txid,
            "undoneTransactionId": tx["transactionId"], "baseRev": base_rev, "nextRev": next_rev,
            "restoredRange": tx["changedRange"], "inverse": inverse, "events": [event],
        }
        s["undoCommands"][cmd] = copy.deepcopy(resp)
        return resp

    # ---------------- link / unlink ----------------
    def _object_exists(self, ref):
        asset = self.assets.get(ref.get("assetId"))
        return bool(asset and ref.get("objectId") in asset["objects"])

    def _find_path(self, edges, start, goal):
        if start == goal:
            return [start]
        stack = [(start, [start])]
        seen = set()
        while stack:
            node, path = stack.pop(0)
            if node in seen:
                continue
            seen.add(node)
            for nxt in edges.get(node, []):
                if nxt == goal:
                    return path + [nxt]
                if nxt not in seen:
                    stack.append((nxt, path + [nxt]))
        return None

    def link_create(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        s, err = self._require_session(req.get("sessionId"), req, "link.create")
        if err:
            return err
        rid = req.get("requestId")
        src, tgt = req.get("source") or {}, req.get("target") or {}
        for r in (src, tgt):
            if not self._object_exists(r):
                return self._error("not_found", f"link endpoint {r.get('objectId')!r} not found", rid,
                                   asset_id=r.get("assetId"), session_id=s["sessionId"], target=r)
            asset = self.assets[r["assetId"]]
            if r.get("revision") in asset["frozenRevisions"]:
                return self._error("frozen_target", "frozen endpoint cannot be used as a mutable link", rid,
                                   asset_id=r["assetId"], session_id=s["sessionId"], target=r,
                                   actions=["none"], recoverable=False)
        edges = {}
        for lk in self.links.values():
            edges.setdefault(lk["source"]["objectId"], []).append(lk["target"]["objectId"])
        candidate_edge = (src["objectId"], tgt["objectId"])
        back_path = self._find_path(edges, tgt["objectId"], src["objectId"])
        if src["objectId"] == tgt["objectId"] or back_path is not None:
            path = [src["objectId"]] + (back_path if back_path else [src["objectId"]])
            return self._error("cycle_detected", "link would create a cycle", rid,
                               asset_id=src.get("assetId"), session_id=s["sessionId"],
                               details={"path": path}, actions=["none"], recoverable=False)
        edges.setdefault(src["objectId"], []).append(tgt["objectId"])
        self.link_counter += 1
        link_id = f"link-{self.link_counter}"
        self.links[link_id] = {"linkId": link_id, "source": copy.deepcopy(src),
                               "target": copy.deepcopy(tgt), "mode": req.get("mode"),
                               "policy": copy.deepcopy(req.get("policy"))}
        self._emit(s, "LinkChanged", payload={"linkId": link_id, "mode": req.get("mode")})
        return {"ok": True, "contractVersion": self.contract_version, "requestId": rid,
                "sessionId": s["sessionId"], "linkId": link_id,
                "affected": [copy.deepcopy(src), copy.deepcopy(tgt)]}

    def link_unlink(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        s, err = self._require_session(req.get("sessionId"), req, "link.unlink")
        if err:
            return err
        rid = req.get("requestId")
        link = self.links.pop(req.get("linkId"), None)
        if not link:
            return self._error("not_found", f"link {req.get('linkId')!r} not found", rid,
                               session_id=s["sessionId"])
        self._emit(s, "LinkChanged", payload={"linkId": req["linkId"], "removed": True})
        return {"ok": True, "contractVersion": self.contract_version, "requestId": rid,
                "sessionId": s["sessionId"], "linkId": req["linkId"], "removed": True,
                "affected": [link["source"], link["target"]]}

    # ---------------- run / cancel ----------------
    def _outputs_for(self, input_versions):
        rev = next(iter(input_versions.values()), None)
        if rev == "r8":
            return [{"outputId": "pValue", "kind": "number", "value": 0.2878641347266906, "unit": None},
                    {"outputId": "tStatistic", "kind": "number", "value": -1.224744871391589, "unit": None},
                    {"outputId": "df", "kind": "number", "value": 4, "unit": None}]
        return [{"outputId": "pValue", "kind": "number", "value": 0.021311641128756387, "unit": None},
                {"outputId": "tStatistic", "kind": "number", "value": -3.6742346141747673, "unit": None},
                {"outputId": "df", "kind": "number", "value": 4, "unit": None}]

    def run_start(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        s, err = self._require_session(req.get("sessionId"), req, "run.start")
        if err:
            return err
        rid = req.get("requestId")
        if req.get("method") != "ttest_independent_two_sample":
            return self._error("unsupported_operation", f"method {req.get('method')!r} not supported", rid,
                               session_id=s["sessionId"], actions=["reselect"], recoverable=False)
        run_id = req.get("runId")
        if run_id in s["runs"]:
            return self._error("invalid_command", f"runId {run_id} already exists", rid,
                               session_id=s["sessionId"], actions=["none"], recoverable=False)
        input_versions = {}
        import copy as _copy
        for r in req.get("inputRefs", []):
            asset = self.assets.get(r.get("assetId"))
            if not asset or r.get("objectId") not in asset["objects"]:
                return self._error("not_found", f"input ref {r.get('objectId')!r} not found", rid,
                                   asset_id=r.get("assetId"), session_id=s["sessionId"], target=r)
            if r.get("revision") not in asset["revisions"]:
                return self._error("stale_revision", f"input revision {r.get('revision')!r} unknown", rid,
                                   asset_id=r["assetId"], session_id=s["sessionId"], target=r,
                                   actions=["reload", "compare", "saveAs"], recoverable=True)
            input_versions[r["assetId"]] = r["revision"]
        params_digest = "sha256:" + sha256_text(json.dumps(req.get("params", {}), sort_keys=True))
        engine = {"name": "mock-ttest", "version": "1.0.0"}
        run = {
            "runId": run_id, "sessionId": s["sessionId"], "method": req["method"],
            "params": _copy.deepcopy(req.get("params", {})), "paramsDigest": params_digest,
            "engine": engine, "inputRefs": _copy.deepcopy(req.get("inputRefs", [])),
            "inputVersions": input_versions, "status": "running", "outputs": [],
            "diagnostics": [], "applied": False, "historyOnly": False,
        }
        s["runs"][run_id] = run
        return {"ok": True, "contractVersion": self.contract_version, "requestId": rid,
                "sessionId": s["sessionId"], "runId": run_id, "status": "running",
                "inputVersions": input_versions, "paramsDigest": params_digest, "engine": engine,
                "outputs": [], "diagnostics": [], "applied": False, "historyOnly": False}

    def run_complete(self, session_id, run_id):
        s = self.sessions[session_id]
        run = s["runs"][run_id]
        if run["status"] == "cancelled":
            return {"ok": True, "contractVersion": self.contract_version, "sessionId": session_id,
                    "runId": run_id, "status": "cancelled", "inputVersions": dict(run["inputVersions"]),
                    "paramsDigest": run["paramsDigest"], "engine": dict(run["engine"]), "outputs": [],
                    "diagnostics": [{"code": "run_cancelled", "message": "run was cancelled",
                                     "severity": "warning"}], "applied": False, "historyOnly": True}
        current_versions = {aid: self.assets[aid]["currentRevision"] for aid in run["inputVersions"]}
        outputs = self._outputs_for(run["inputVersions"])
        stale = any(current_versions[aid] != run["inputVersions"][aid] for aid in run["inputVersions"])
        if stale:
            run.update({"status": "stale", "outputs": outputs, "applied": False, "historyOnly": True,
                        "currentVersions": current_versions,
                        "diagnostics": [{"code": "stale_input",
                                         "message": "input revision is behind current revision",
                                         "severity": "warning"}]})
            self._emit(s, "RunStale", runId=run_id,
                       versionVector={aid: current_versions[aid] for aid in current_versions})
        else:
            run.update({"status": "succeeded", "outputs": outputs, "applied": True, "historyOnly": False,
                        "currentVersions": current_versions, "diagnostics": []})
            s["currentResult"] = run_id
            self._emit(s, "RunCompleted", runId=run_id, versionVector=dict(current_versions))
        return {"ok": True, "contractVersion": self.contract_version, "sessionId": session_id,
                "runId": run_id, "status": run["status"], "inputVersions": dict(run["inputVersions"]),
                "currentVersions": current_versions, "paramsDigest": run["paramsDigest"],
                "engine": dict(run["engine"]), "outputs": outputs,
                "diagnostics": run["diagnostics"], "applied": run["applied"],
                "historyOnly": run["historyOnly"]}

    def run_cancel(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        s, err = self._require_session(req.get("sessionId"), req, "run.cancel")
        if err:
            return err
        rid = req.get("requestId")
        run = s["runs"].get(req.get("runId"))
        if not run:
            return self._error("not_found", f"run {req.get('runId')!r} not found", rid,
                               session_id=s["sessionId"])
        if run["status"] in {"running", "queued"}:
            run["status"] = "cancelled"
            self._emit(s, "RunCancelled", runId=run["runId"])
            return {"ok": True, "contractVersion": self.contract_version, "requestId": rid,
                    "sessionId": s["sessionId"], "runId": run["runId"], "cancelled": True,
                    "status": "cancelled"}
        if run["status"] == "cancelled":
            return {"ok": True, "contractVersion": self.contract_version, "requestId": rid,
                    "sessionId": s["sessionId"], "runId": run["runId"], "cancelled": True,
                    "status": "cancelled"}
        return {"ok": True, "contractVersion": self.contract_version, "requestId": rid,
                "sessionId": s["sessionId"], "runId": run["runId"], "cancelled": False,
                "status": "alreadyFinished"}

    # ---------------- prepare / commit ----------------
    def prepare(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        s, err = self._require_session(req.get("sessionId"), req, "prepare")
        if err:
            return err
        rid = req.get("requestId")
        if s["readOnly"]:
            return self._error("read_only", "session is read-only", rid, session_id=s["sessionId"],
                               actions=["none"], recoverable=False)
        asset = self.assets.get(req.get("assetId"))
        if not asset:
            return self._error("not_found", f"asset {req.get('assetId')!r} not found", rid,
                               asset_id=req.get("assetId"), session_id=s["sessionId"])
        if (req.get("expectedRevision") != asset["currentRevision"]
                or req.get("expectedFingerprint") != asset["fingerprint"]):
            return self._error(
                "fingerprint_mismatch", "expected revision/fingerprint does not match current file", rid,
                asset_id=asset["assetId"], session_id=s["sessionId"],
                details={"expectedRevision": req.get("expectedRevision"),
                         "currentRevision": asset["currentRevision"],
                         "expectedFingerprint": req.get("expectedFingerprint"),
                         "actualFingerprint": asset["fingerprint"]},
                actions=["compare", "reload", "saveAs"], recoverable=True)
        cand = req.get("candidate") or {}
        if cand.get("sizeBytes", 0) <= 0:
            return self._error("validation_failed", "candidate file is empty", rid,
                               asset_id=asset["assetId"], session_id=s["sessionId"],
                               details={"candidateId": cand.get("candidateId"),
                                        "issues": ["sizeBytes=0"]},
                               actions=["reload"], recoverable=True)
        backup_ref = f"backup:{asset['currentRevision']}:001"
        s["prepared"][cand["candidateId"]] = {
            "assetId": asset["assetId"], "expectedRevision": req["expectedRevision"],
            "sha256": cand["sha256"], "backupRef": backup_ref,
        }
        return {"ok": True, "contractVersion": self.contract_version, "requestId": rid,
                "sessionId": s["sessionId"], "assetId": asset["assetId"],
                "candidateId": cand["candidateId"], "valid": True, "issues": [],
                "backupRef": backup_ref,
                "impactList": [{"assetId": asset["assetId"], "target": "Raw!B4", "kind": "cell"}]}

    def commit(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        s, err = self._require_session(req.get("sessionId"), req, "commit")
        if err:
            return err
        rid = req.get("requestId")
        if s["readOnly"]:
            return self._error("read_only", "session is read-only", rid, session_id=s["sessionId"],
                               actions=["none"], recoverable=False)
        key = req.get("idempotencyKey")
        if key in s["commitResults"]:
            stored = s["commitResults"][key]
            if stored["candidateId"] != req.get("candidateId"):
                return self._error("idempotency_conflict",
                                   "idempotencyKey reused with a different candidate", rid,
                                   asset_id=req.get("assetId"), session_id=s["sessionId"],
                                   actions=["none"], recoverable=False)
            receipt = copy.deepcopy(stored["receipt"])
            receipt["requestId"] = rid
            receipt["idempotentReplay"] = True
            return receipt
        asset = self.assets.get(req.get("assetId"))
        if not asset:
            return self._error("not_found", f"asset {req.get('assetId')!r} not found", rid,
                               asset_id=req.get("assetId"), session_id=s["sessionId"])
        prepared = s["prepared"].get(req.get("candidateId"))
        if not prepared:
            return self._error("validation_failed", "candidate was not prepared or is unknown", rid,
                               asset_id=asset["assetId"], session_id=s["sessionId"],
                               actions=["reload"], recoverable=True)
        if req.get("expectedRevision") != asset["currentRevision"]:
            return self._error("commit_conflict", "target revision moved before commit", rid,
                               asset_id=asset["assetId"], session_id=s["sessionId"],
                               details={"expectedRevision": req.get("expectedRevision"),
                                        "currentRevision": asset["currentRevision"]},
                               actions=["compare", "reload", "saveAs"], recoverable=True)
        if req.get("expectedFingerprint") != asset["fingerprint"]:
            return self._error("fingerprint_mismatch", "target fingerprint changed before commit", rid,
                               asset_id=asset["assetId"], session_id=s["sessionId"],
                               details={"expectedFingerprint": req.get("expectedFingerprint"),
                                        "actualFingerprint": asset["fingerprint"]},
                               actions=["compare", "reload", "saveAs"], recoverable=True)
        previous = asset["currentRevision"]
        next_rev = self._new_revision(asset)
        asset["currentRevision"] = next_rev
        asset["fingerprint"] = prepared["sha256"]
        s["currentRevision"] = next_rev
        txid = f"tx{self.tx_counter}"
        self.tx_counter += 1
        receipt = {
            "ok": True, "contractVersion": self.contract_version, "requestId": rid,
            "sessionId": s["sessionId"], "assetId": asset["assetId"], "transactionId": txid,
            "previousRevision": previous, "committedRevision": next_rev,
            "backupRef": prepared["backupRef"], "idempotentReplay": False,
        }
        s["commitResults"][key] = {"candidateId": req["candidateId"], "receipt": copy.deepcopy(receipt)}
        self._emit(s, "RevisionCommitted", transactionId=txid, assetId=asset["assetId"],
                   nextRev=next_rev, versionVector={asset["assetId"]: next_rev})
        return receipt

    # ---------------- snapshot / dispose ----------------
    def snapshot(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        s, err = self._require_session(req.get("sessionId"), req, "snapshot")
        if err:
            return err
        rid = req.get("requestId")
        asset = self._asset_for_session(s)
        s["snapshotCounter"] += 1
        snap_id = f"snap-{s['snapshotCounter']}"
        result = {
            "ok": True, "contractVersion": self.contract_version, "requestId": rid,
            "sessionId": s["sessionId"], "snapshotId": snap_id, "version": req.get("version"),
            "revision": asset["currentRevision"],
            "recoverableView": {
                "sessionId": s["sessionId"], "revision": asset["currentRevision"],
                "documents": [{"assetId": asset["assetId"], "revision": asset["currentRevision"]}],
                "draftCount": 0,
            },
            "createdAt": FIXED_TS,
        }
        s["snapshots"][snap_id] = copy.deepcopy(result)
        return result

    def dispose(self, req):
        verr = self._check_version(req)
        if verr:
            return verr
        s, err = self._require_session(req.get("sessionId"), req, "dispose")
        if err:
            return err
        rid = req.get("requestId")
        released = {"subscriptions": len(s["subscriptions"]) if req.get("releaseSubscriptions", True) else 0,
                    "handles": s["handles"], "timers": s["timers"]}
        freed = []
        if released["subscriptions"]:
            freed.append("subscriptions")
        if released["handles"]:
            freed.append("fileHandle")
        if released["timers"]:
            freed.append("timers")
        s["disposed"] = True
        self._emit(s, "SessionDisposed", payload={"reason": req.get("reason")})
        return {"ok": True, "contractVersion": self.contract_version, "requestId": rid,
                "sessionId": s["sessionId"], "disposed": True, "released": released,
                "resourcesFreed": freed, "alreadyDisposed": False}
