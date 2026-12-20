"""LINK-01 engine: wraps LinkGraph with events, delayed-result jobs and event replay."""
from __future__ import annotations

import copy
from typing import Any, Dict, List, Optional

from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .graph import LinkGraph


class EventReplayer:
    """Consumer helper: dedupe by eventId and detect sequence gaps."""

    def __init__(self, session_id: Optional[str] = None):
        self.session_id = session_id
        self.last_seq = 0
        self.seen = set()
        self.applied: List[Dict[str, Any]] = []
        self.duplicates = 0
        self.gaps: List[Dict[str, Any]] = []
        self.needs_snapshot = False

    def ingest(self, event: Dict[str, Any]) -> Dict[str, Any]:
        if self.session_id and event.get("sessionId") != self.session_id:
            return {"accepted": False, "ignored": True, "reason": "other_session"}
        eid = event.get("eventId")
        seq = event.get("seq")
        if eid in self.seen:
            self.duplicates += 1
            return {"accepted": False, "duplicate": True}
        if seq != self.last_seq + 1:
            self.gaps.append({"expected": self.last_seq + 1, "got": seq, "eventId": eid})
            self.needs_snapshot = True
            return {"accepted": False, "gap": True, "expected": self.last_seq + 1, "got": seq}
        self.seen.add(eid)
        self.last_seq = seq
        self.applied.append(event)
        return {"accepted": True, "duplicate": False, "seq": seq}

    def ingest_all(self, events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [self.ingest(e) for e in events]


class LinkEngine:
    def __init__(self, session_id: str = "link-session"):
        self.session_id = session_id
        self.graph = LinkGraph()
        self.events: List[Dict[str, Any]] = []
        self.event_seq = 0
        self.jobs: Dict[str, Dict[str, Any]] = {}
        self.job_counter = 0
        self.history: List[Dict[str, Any]] = []
        self.seen_result_ids = set()
        self.duplicate_result_count = 0
        self.applied_result_count = 0
        self.stale_result_count = 0

    # ---------------- event helpers ----------------
    def _emit(self, event_type: str, **fields) -> Dict[str, Any]:
        self.event_seq += 1
        ev = {
            "contractVersion": CONTRACT_VERSION,
            "eventId": f"evt-{self.event_seq:04d}",
            "seq": self.event_seq,
            "type": event_type,
            "sessionId": self.session_id,
        }
        ev.update(fields)
        self.events.append(ev)
        return copy.deepcopy(ev)

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=f"link-{len(self.events) + 1:04d}")

    # ---------------- graph delegation with events ----------------
    def add_node(self, node_id, value, kind="value", asset_id=None, selector=None):
        return self.graph.add_node(node_id, value, kind=kind, asset_id=asset_id,
                                   selector=selector)

    def add_link(self, source_id, target_id, mode="reference", policy=None):
        res = self.graph.add_link(source_id, target_id, mode=mode, policy=policy)
        if res.get("ok"):
            self._emit("LinkChanged", payload={
                "op": "link.create", "linkId": res["linkId"], "sourceId": source_id,
                "targetId": target_id, "mode": mode,
            })
        return res

    def remove_link(self, link_id):
        res = self.graph.remove_link(link_id)
        if res.get("ok"):
            self._emit("LinkChanged", payload={"op": "link.remove", "linkId": link_id,
                                               "removed": True})
        return res

    def paste(self, source_id, mode, new_id=None, display=None):
        res = self.graph.paste(source_id, mode, new_id=new_id, display=display)
        if res.get("ok"):
            if mode != "copy":
                self._emit("LinkChanged", payload={
                    "op": "paste." + mode, "linkId": res.get("linkId"),
                    "nodeId": res["nodeId"], "sourceId": source_id, "mode": mode,
                })
            else:
                self._emit("LinkChanged", payload={
                    "op": "paste.copy", "nodeId": res["nodeId"], "sourceId": source_id,
                    "mode": "copy", "linkId": None,
                })
        return res

    def set_display(self, node_id, key, value):
        return self.graph.set_display(node_id, key, value)

    def write(self, node_id, value, expected_version=None, actor="user"):
        res = self.graph.write(node_id, value, expected_version=expected_version, actor=actor)
        if res.get("ok"):
            node = self.graph.nodes[node_id]
            asset_id = node.asset_id or "asset:graph"
            if res.get("mode") == "shared":
                vv = {vid: f"v{res['version']}" for vid in res.get("views", [])}
            else:
                vv = {node_id: f"v{res['version']}"}
            ev = self._emit(
                "DatasetChanged",
                assetId=asset_id,
                changedRange={"assetId": asset_id, "range": node_id},
                nextRev=f"v{res['version']}",
                versionVector=vv,
                payload={"op": "write", "mode": res.get("mode"), "actor": actor,
                         "affected": list(res.get("affected", []))},
            )
            res["event"] = ev
        return res

    def invalidate(self, node_id, reason, details=None, candidates=None):
        res = self.graph.invalidate(node_id, reason, details=details, candidates=candidates)
        if res.get("ok"):
            self._emit("LinkChanged", payload={
                "op": "invalidation", "nodeId": node_id, "reason": reason,
                "affected": list(res.get("affected", [])),
            })
        return res

    def mark_ambiguous(self, node_id, candidates):
        res = self.graph.mark_ambiguous(node_id, candidates)
        if res.get("ok"):
            self._emit("LinkChanged", payload={
                "op": "invalidation", "nodeId": node_id, "reason": "ambiguous_column_match",
                "candidates": list(candidates), "affected": list(res.get("affected", [])),
            })
        return res

    def report_external_change(self, asset_id, new_fingerprint, locator=None, old_fingerprint=None):
        res = self.graph.report_external_change(asset_id, new_fingerprint, locator=locator,
                                                old_fingerprint=old_fingerprint)
        if res.get("ok"):
            self._emit("LinkChanged", payload={
                "op": "external_change", "assetId": asset_id,
                "affected": list(res.get("affected", [])),
            })
        return res

    def rebind_node(self, node_id, new_selector=None, new_object_id=None, new_asset_id=None,
                    new_fingerprint=None, note="user reselected"):
        res = self.graph.rebind(node_id, new_selector=new_selector, new_object_id=new_object_id,
                                new_asset_id=new_asset_id, new_fingerprint=new_fingerprint,
                                note=note)
        if res.get("ok"):
            self._emit("LinkChanged", payload={
                "op": "rebind", "nodeId": node_id, "auditSeq": res["audit"]["seq"],
                "affected": list(res.get("affected", [])),
            })
        return res

    def upgrade_frozen(self, snapshot_id, requested_by, reason):
        res = self.graph.upgrade_frozen(snapshot_id, requested_by, reason)
        if res.get("ok"):
            node = self.graph.nodes[snapshot_id]
            asset_id = node.asset_id or "asset:graph"
            self._emit("RevisionCommitted", assetId=asset_id,
                       nextRev=f"v{res['snapshotVersion']}",
                       versionVector={snapshot_id: f"v{res['snapshotVersion']}"},
                       payload={"op": "frozen_upgrade", "snapshotId": snapshot_id,
                                "auditSeq": res["audit"]["seq"]})
        return res

    def resolve(self, node_id):
        return self.graph.resolve(node_id)

    def node_state(self, node_id):
        node = self.graph.nodes.get(node_id)
        if node is None:
            return self._err("not_found", f"node {node_id!r} not found",
                             details={"nodeId": node_id})
        return ok(nodeId=node_id, value=copy.deepcopy(node.value), version=node.version,
                  stale=node.stale, frozen=node.frozen, invalidated=copy.deepcopy(node.invalidated),
                  display=copy.deepcopy(node.display), sharedDataset=node.shared_dataset,
                  displayOnly=bool(node.display), historyCount=len(node.history),
                  computeCount=node.compute_count, lastAppliedRunId=node.last_applied_run_id,
                  objectRef=self.graph.object_ref(node_id))

    # ---------------- delayed / out-of-order results ----------------
    @staticmethod
    def _outputs_from_value(value: Any) -> List[Dict[str, Any]]:
        def kind_of(v):
            if isinstance(v, bool):
                return "boolean"
            if isinstance(v, (int, float)):
                return "number"
            if isinstance(v, str):
                return "text"
            if v is None:
                return "null"
            return "json"

        if isinstance(value, dict):
            return [{"outputId": str(k), "kind": kind_of(v), "value": copy.deepcopy(v)}
                    for k, v in sorted(value.items())]
        return [{"outputId": "value", "kind": kind_of(value), "value": copy.deepcopy(value)}]

    def begin_recompute(self, node_id: str, params: Optional[Dict[str, Any]] = None,
                        engine_name: str = "mock-links", seed: int = 0):
        node = self.graph.nodes.get(node_id)
        if node is None:
            return self._err("not_found", f"node {node_id!r} not found",
                             details={"nodeId": node_id})
        if node.frozen:
            return self._err("frozen_target", f"node {node_id!r} is frozen",
                             reason="frozen_target", recoverable=False,
                             details={"nodeId": node_id})
        if node.invalidated:
            return self._err("ref_invalidated", "node is invalidated; explicit reselect required",
                             reason="ref_invalidated", recoverable=True,
                             actions=["compare", "reload", "reselect"],
                             details={"nodeId": node_id, **node.invalidated})
        upstream = self.graph.upstream_versions(node_id)
        if not upstream:
            return self._err("invalid_request", "node has no upstream inputs to recompute from",
                             reason="no_inputs", details={"nodeId": node_id})
        self.job_counter += 1
        job_id = f"run-{self.job_counter:04d}"
        params = copy.deepcopy(params or {})
        params_digest = "sha256:" + sha256_hex(canonical_json(params))
        engine = {"name": engine_name, "version": "1.0.0"}
        job = {
            "jobId": job_id, "runId": job_id, "target": node_id,
            "inputVersions": copy.deepcopy(upstream), "params": params,
            "paramsDigest": params_digest, "engine": engine, "seed": seed,
            "status": "pending",
        }
        self.jobs[job_id] = job
        return ok(runId=job_id, jobId=job_id, target=node_id,
                  inputVersions=copy.deepcopy(upstream), paramsDigest=params_digest,
                  engine=copy.deepcopy(engine), seed=seed, status="pending")

    def submit_result(self, job_id: str, value: Any, result_id: Optional[str] = None):
        job = self.jobs.get(job_id)
        if job is None:
            return self._err("not_found", f"run {job_id!r} not found",
                             details={"runId": job_id})
        target_id = job["target"]
        node = self.graph.nodes.get(target_id)
        if node is None:
            return self._err("not_found", f"target node {target_id!r} not found",
                             details={"nodeId": target_id})
        current = self.graph.upstream_versions(target_id)
        # duplicate submission: same job already settled, or duplicate result_id
        duplicate = job["status"] != "pending" or (
            result_id is not None and result_id in self.seen_result_ids)
        if duplicate:
            self.duplicate_result_count += 1
            cached = copy.deepcopy(job.get("response"))
            if cached is None:
                cached = ok(sessionId=self.session_id, runId=job_id, status="stale",
                            inputVersions=copy.deepcopy(job["inputVersions"]),
                            currentVersions=current, paramsDigest=job["paramsDigest"],
                            engine=copy.deepcopy(job["engine"]),
                            outputs=self._outputs_from_value(job.get("value", value)),
                            diagnostics=[], applied=False, historyOnly=True)
            cached["duplicateIgnored"] = True
            cached["applied"] = False
            cached["historyOnly"] = True
            return cached
        if result_id is not None:
            self.seen_result_ids.add(result_id)
        outputs = self._outputs_from_value(value)
        reason = None
        if node.frozen:
            reason = "frozen_target"
        elif node.invalidated:
            reason = "ref_invalidated"
        elif job["inputVersions"] != current:
            reason = "stale_input"
        if reason is not None:
            job["status"] = "stale"
            job["value"] = copy.deepcopy(value)
            entry = {
                "jobId": job_id, "target": target_id,
                "inputVersions": copy.deepcopy(job["inputVersions"]),
                "currentVersions": copy.deepcopy(current),
                "value": copy.deepcopy(value), "status": "stale", "reason": reason,
                "applied": False,
            }
            job["history"] = entry
            node.history.append(copy.deepcopy(entry))
            self.history.append(copy.deepcopy(entry))
            self.stale_result_count += 1
            diagnostics = [{"code": reason,
                            "message": "result is not applied to current state; kept in history only",
                            "severity": "warning"}]
            resp = ok(sessionId=self.session_id, runId=job_id, status="stale",
                      inputVersions=copy.deepcopy(job["inputVersions"]),
                      currentVersions=copy.deepcopy(current),
                      paramsDigest=job["paramsDigest"], engine=copy.deepcopy(job["engine"]),
                      outputs=outputs, diagnostics=diagnostics,
                      applied=False, historyOnly=True)
            job["response"] = copy.deepcopy(resp)
            self._emit("RunStale", runId=job_id, versionVector=copy.deepcopy(current),
                       payload={"target": target_id, "reason": reason,
                                "inputVersions": copy.deepcopy(job["inputVersions"]),
                                "currentVersions": copy.deepcopy(current)})
            return resp
        # apply valid latest result
        self.graph.apply_derived_result(target_id, value, run_id=job_id)
        downstream = self.graph._mark_stale([target_id])
        job["status"] = "succeeded"
        job["value"] = copy.deepcopy(value)
        self.applied_result_count += 1
        resp = ok(sessionId=self.session_id, runId=job_id, status="succeeded",
                  inputVersions=copy.deepcopy(job["inputVersions"]),
                  currentVersions=copy.deepcopy(current),
                  paramsDigest=job["paramsDigest"], engine=copy.deepcopy(job["engine"]),
                  outputs=outputs, diagnostics=[], applied=True, historyOnly=False)
        job["response"] = copy.deepcopy(resp)
        self._emit("RunCompleted", runId=job_id, versionVector=copy.deepcopy(current),
                   payload={"target": target_id, "downstreamStale": downstream})
        return resp
