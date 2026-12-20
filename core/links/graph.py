"""Pure-memory link/dependency graph for LINK-01.

Owns nodes, directed links (reference / shared / frozen), cycle detection with concrete
path, the four paste behaviours (copy/reference/shared/frozen), display-only edits,
shared dataset versioned writes, invalidation/rebind and frozen upgrade audit.

No file system, no core.project import, no GUI, no engine SDKs.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex

PASTE_MODES = ("copy", "reference", "shared", "frozen")
LINK_MODES = ("reference", "shared", "frozen")
POLICY_ON_INVALID = ("markStale", "fail", "skip")
POLICY_ON_AMBIGUOUS = ("requireReselect", "fail", "skip")
DEFAULT_POLICY = {"onInvalid": "markStale", "onAmbiguous": "requireReselect"}
REF_KIND_MAP = {
    "source": "dataset", "value": "dataset", "copy": "dataset", "dataset": "dataset",
    "shared": "dataset", "reference": "dataset", "analysis": "analysisResult",
    "field": "field", "chart": "chart", "snapshot": "dataset", "document": "paragraph",
}


@dataclass
class Node:
    node_id: str
    value: Any
    kind: str = "value"
    asset_id: Optional[str] = None
    selector: Optional[Dict[str, Any]] = None
    version: int = 1
    stale: bool = False
    frozen: bool = False
    frozen_from: Optional[Dict[str, Any]] = None
    display: Dict[str, Any] = field(default_factory=dict)
    shared_dataset: Optional[str] = None
    invalidated: Optional[Dict[str, Any]] = None
    origin: Optional[Dict[str, Any]] = None
    history: List[Dict[str, Any]] = field(default_factory=list)
    compute_count: int = 0
    last_applied_run_id: Optional[str] = None


class LinkGraph:
    def __init__(self):
        self.nodes: Dict[str, Node] = {}
        self.links: Dict[str, Dict[str, Any]] = {}
        self.out_links: Dict[str, List[str]] = {}
        self.in_links: Dict[str, List[str]] = {}
        self.link_counter = 0
        self.shared_datasets: Dict[str, Dict[str, Any]] = {}
        self.shared_counter = 0
        self.asset_fingerprints: Dict[str, str] = {}
        self.audits: List[Dict[str, Any]] = []
        self._trace_seq = 0

    # ---------------- helpers ----------------
    def _trace(self) -> str:
        self._trace_seq += 1
        return f"links-{self._trace_seq:04d}"

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    def node(self, node_id: str) -> Optional[Node]:
        return self.nodes.get(node_id)

    def _path(self, start: str, goal: str) -> Optional[List[str]]:
        if start == goal:
            return [start]
        queue = [(start, [start])]
        seen = set()
        while queue:
            cur, path = queue.pop(0)
            if cur in seen:
                continue
            seen.add(cur)
            for lid in self.out_links.get(cur, []):
                nxt = self.links[lid]["targetId"]
                if nxt == goal:
                    return path + [nxt]
                if nxt not in seen:
                    queue.append((nxt, path + [nxt]))
        return None

    def _reference_children(self, node_id: str) -> List[str]:
        out = []
        for lid in self.out_links.get(node_id, []):
            lk = self.links[lid]
            if lk["mode"] == "reference":
                out.append(lk["targetId"])
        return out

    def object_ref(self, node_id: str) -> Optional[Dict[str, Any]]:
        node = self.nodes.get(node_id)
        if node is None:
            return None
        selector = copy.deepcopy(node.selector) if node.selector else {
            "kind": "analysis.field", "runId": node_id, "field": "value"}
        ref_kind = REF_KIND_MAP.get(node.kind, "dataset")
        return {
            "assetId": node.asset_id or "asset:graph",
            "objectId": node.node_id,
            "kind": ref_kind,
            "selector": selector,
            "revision": f"v{node.version}",
        }

    def topological_order(self, subset: Optional[List[str]] = None) -> List[str]:
        ids = set(subset if subset is not None else self.nodes.keys())
        indeg = {nid: 0 for nid in ids}
        edges = {nid: [] for nid in ids}
        for nid in ids:
            for lid in self.out_links.get(nid, []):
                lk = self.links[lid]
                tid = lk["targetId"]
                if lk["mode"] == "reference" and tid in ids:
                    edges[nid].append(tid)
                    indeg[tid] += 1
        ready = sorted([nid for nid in ids if indeg[nid] == 0])
        out = []
        while ready:
            cur = ready.pop(0)
            out.append(cur)
            for nxt in edges[cur]:
                indeg[nxt] -= 1
                if indeg[nxt] == 0:
                    ready.append(nxt)
                    ready.sort()
        if len(out) != len(ids):
            raise RuntimeError("reference subgraph unexpectedly cyclic")
        return out

    def _descendants(self, start: str, include_start=False, stop_at_frozen=True) -> List[str]:
        seen = set()
        order = []
        queue = [start]
        while queue:
            cur = queue.pop(0)
            for nxt in self._reference_children(cur):
                if nxt in seen:
                    continue
                node = self.nodes[nxt]
                if stop_at_frozen and node.frozen:
                    continue
                seen.add(nxt)
                order.append(nxt)
                queue.append(nxt)
        if include_start and start not in seen:
            order.append(start)
        # topological order for affected nodes (ancestors before descendants)
        if not order:
            return []
        full_order = self.topological_order()
        wanted = set(order)
        return [nid for nid in full_order if nid in wanted]

    def _mark_stale(self, changed_nodes: List[str]) -> List[str]:
        affected = []
        seen = set()
        for src in changed_nodes:
            for nid in self._descendants(src):
                if nid not in seen:
                    seen.add(nid)
                    affected.append(nid)
        for nid in affected:
            self.nodes[nid].stale = True
        full_order = self.topological_order()
        return [nid for nid in full_order if nid in seen]

    # ---------------- nodes / links ----------------
    def add_node(self, node_id: str, value: Any, kind: str = "value",
                 asset_id: Optional[str] = None, selector: Optional[Dict[str, Any]] = None):
        if not isinstance(node_id, str) or not node_id or node_id in self.nodes:
            return self._err("invalid_command", f"invalid/duplicate nodeId {node_id!r}",
                             reason="duplicate_node", details={"nodeId": node_id})
        if asset_id is not None:
            self.asset_fingerprints.setdefault(asset_id, "")
        node = Node(node_id=node_id, value=copy.deepcopy(value), kind=kind,
                    asset_id=asset_id, selector=copy.deepcopy(selector))
        self.nodes[node_id] = node
        self.out_links.setdefault(node_id, [])
        self.in_links.setdefault(node_id, [])
        return ok(nodeId=node_id, version=node.version, objectRef=self.object_ref(node_id))

    def add_link(self, source_id: str, target_id: str, mode: str = "reference",
                 policy: Optional[Dict[str, str]] = None, link_id: Optional[str] = None):
        src = self.nodes.get(source_id)
        tgt = self.nodes.get(target_id)
        if src is None or tgt is None:
            missing = source_id if src is None else target_id
            return self._err("not_found", f"node {missing!r} not found",
                             reason="node_not_found", details={"nodeId": missing})
        if mode not in LINK_MODES:
            return self._err("invalid_request", f"unsupported link mode {mode!r}",
                             reason="invalid_link_mode", details={"mode": mode})
        pol = dict(DEFAULT_POLICY)
        if policy is not None:
            if not isinstance(policy, dict):
                return self._err("invalid_request", "policy must be an object",
                                 reason="invalid_policy")
            if "onInvalid" in policy:
                if policy["onInvalid"] not in POLICY_ON_INVALID:
                    return self._err("invalid_request", "invalid onInvalid policy",
                                     reason="invalid_policy")
                pol["onInvalid"] = policy["onInvalid"]
            if "onAmbiguous" in policy:
                if policy["onAmbiguous"] not in POLICY_ON_AMBIGUOUS:
                    return self._err("invalid_request", "invalid onAmbiguous policy",
                                     reason="invalid_policy")
                pol["onAmbiguous"] = policy["onAmbiguous"]
        # cycle detection: adding source -> target forms a cycle iff target can reach source
        if source_id == target_id:
            path = [source_id, target_id]
        else:
            back = self._path(target_id, source_id)
            path = ([source_id] + back) if back is not None else None
        if path is not None:
            return self._err("cycle_detected", "link would create a dependency cycle",
                             reason="cycle_detected", details={"path": path,
                                                               "source": source_id,
                                                               "target": target_id,
                                                               "mode": mode})
        if src.frozen and mode == "reference":
            pass  # a frozen snapshot may be a read-only source of a reference; allowed
        if mode == "frozen":
            if tgt.invalidated:
                return self._err("ref_invalidated", "cannot freeze an invalidated node",
                                 reason="ref_invalidated", recoverable=True,
                                 actions=["compare", "reload", "reselect"],
                                 details={"nodeId": target_id})
            tgt.value = copy.deepcopy(src.value)
            tgt.frozen = True
            tgt.stale = False
            tgt.version = max(1, tgt.version)
            tgt.frozen_from = {
                "sourceId": source_id,
                "sourceVersion": src.version,
                "valueHash": sha256_hex(canonical_json(src.value)),
                "provenance": {"sourceRef": self.object_ref(source_id),
                               "capturedAt": f"freeze:{link_id or 'pending'}"},
            }
        elif mode == "shared":
            dataset_id = src.shared_dataset
            if dataset_id is None:
                self.shared_counter += 1
                dataset_id = f"ds-{self.shared_counter}"
                dataset_version = max(1, src.version)
                self.shared_datasets[dataset_id] = {
                    "datasetId": dataset_id,
                    "value": copy.deepcopy(src.value),
                    "version": dataset_version,
                    "views": [],
                    "history": [{"version": dataset_version,
                                 "value": copy.deepcopy(src.value),
                                 "actor": "create"}],
                }
                src.shared_dataset = dataset_id
                src.version = dataset_version
                src.value = copy.deepcopy(src.value)
                self.shared_datasets[dataset_id]["views"].append(source_id)
            ds = self.shared_datasets[dataset_id]
            if target_id != source_id:
                if tgt.shared_dataset != dataset_id:
                    tgt.shared_dataset = dataset_id
                    tgt.value = copy.deepcopy(ds["value"])
                    tgt.version = ds["version"]
                    ds["views"].append(target_id)
        self.link_counter += 1
        lid = link_id or f"link-{self.link_counter}"
        while lid in self.links:
            self.link_counter += 1
            lid = f"link-{self.link_counter}"
        link = {
            "linkId": lid,
            "source": self.object_ref(source_id),
            "target": self.object_ref(target_id),
            "mode": mode,
            "policy": pol,
            "sourceId": source_id,
            "targetId": target_id,
        }
        self.links[lid] = link
        self.out_links.setdefault(source_id, []).append(lid)
        self.in_links.setdefault(target_id, []).append(lid)
        return ok(linkId=lid, link=copy.deepcopy({k: link[k] for k in
                                                  ("linkId", "source", "target", "mode", "policy")}),
                  sourceId=source_id, targetId=target_id, mode=mode,
                  sharedDataset=tgt.shared_dataset if mode == "shared" else None,
                  frozenFrom=copy.deepcopy(tgt.frozen_from) if mode == "frozen" else None)

    def remove_link(self, link_id: str):
        link = self.links.get(link_id)
        if link is None:
            return self._err("not_found", f"link {link_id!r} not found",
                             details={"linkId": link_id})
        del self.links[link_id]
        if link_id in self.out_links.get(link["sourceId"], []):
            self.out_links[link["sourceId"]].remove(link_id)
        if link_id in self.in_links.get(link["targetId"], []):
            self.in_links[link["targetId"]].remove(link_id)
        return ok(linkId=link_id, removed=True,
                  sourceId=link["sourceId"], targetId=link["targetId"])

    def paste(self, source_id: str, mode: str, new_id: Optional[str] = None,
              display: Optional[Dict[str, Any]] = None):
        src = self.nodes.get(source_id)
        if src is None:
            return self._err("not_found", f"node {source_id!r} not found",
                             details={"nodeId": source_id})
        if mode not in PASTE_MODES:
            return self._err("invalid_request", f"unsupported paste mode {mode!r}",
                             reason="invalid_paste_mode", details={"mode": mode})
        nid = new_id or f"{source_id}-{mode}-{len(self.nodes) + 1}"
        if nid in self.nodes:
            return self._err("invalid_command", f"node {nid!r} already exists",
                             reason="duplicate_node", details={"nodeId": nid})
        if mode == "copy":
            self.add_node(nid, copy.deepcopy(src.value), kind="copy",
                          asset_id=src.asset_id, selector=src.selector)
            node = self.nodes[nid]
            node.origin = {"sourceId": source_id, "sourceVersion": src.version,
                           "sourceRevision": f"v{src.version}", "mode": "copy",
                           "valueHash": sha256_hex(canonical_json(src.value))}
            if display:
                node.display.update(copy.deepcopy(display))
            return ok(nodeId=nid, mode="copy", linkId=None, independent=True,
                      value=copy.deepcopy(node.value), version=node.version,
                      origin=copy.deepcopy(node.origin))
        if mode == "reference":
            self.add_node(nid, copy.deepcopy(src.value), kind="reference",
                          asset_id=src.asset_id, selector=src.selector)
            if display:
                self.nodes[nid].display.update(copy.deepcopy(display))
            res = self.add_link(source_id, nid, mode="reference")
            if not res.get("ok"):
                del self.nodes[nid]
                return res
            return ok(nodeId=nid, mode="reference", linkId=res["linkId"],
                      link=res["link"], stale=False, version=self.nodes[nid].version,
                      objectRef=self.object_ref(nid))
        if mode == "shared":
            self.add_node(nid, copy.deepcopy(src.value), kind="shared",
                          asset_id=src.asset_id, selector=src.selector)
            if display:
                self.nodes[nid].display.update(copy.deepcopy(display))
            res = self.add_link(source_id, nid, mode="shared")
            if not res.get("ok"):
                del self.nodes[nid]
                return res
            ds = self.shared_datasets[res["sharedDataset"]]
            return ok(nodeId=nid, mode="shared", linkId=res["linkId"], link=res["link"],
                      sharedDataset=res["sharedDataset"], datasetVersion=ds["version"],
                      views=sorted(ds["views"]), version=self.nodes[nid].version)
        # frozen
        self.add_node(nid, copy.deepcopy(src.value), kind="snapshot",
                      asset_id=src.asset_id, selector=src.selector)
        if display:
            self.nodes[nid].display.update(copy.deepcopy(display))
        res = self.add_link(source_id, nid, mode="frozen")
        if not res.get("ok"):
            del self.nodes[nid]
            return res
        return ok(nodeId=nid, mode="frozen", linkId=res["linkId"], link=res["link"],
                  frozenFrom=res["frozenFrom"], version=self.nodes[nid].version,
                  value=copy.deepcopy(self.nodes[nid].value))

    # ---------------- display / writes ----------------
    def set_display(self, node_id: str, key: str, value: Any):
        node = self.nodes.get(node_id)
        if node is None:
            return self._err("not_found", f"node {node_id!r} not found",
                             details={"nodeId": node_id})
        if not isinstance(key, str) or not key:
            return self._err("invalid_request", "display key must be non-empty string")
        node.display[key] = copy.deepcopy(value)
        return ok(nodeId=node_id, key=key, value=copy.deepcopy(value),
                  dataVersion=node.version, display=copy.deepcopy(node.display))

    def _incoming_reference(self, node_id: str) -> bool:
        for lid in self.in_links.get(node_id, []):
            if self.links[lid]["mode"] == "reference":
                return True
        return False

    def write(self, node_id: str, value: Any, expected_version: Optional[int] = None,
              actor: str = "user"):
        node = self.nodes.get(node_id)
        if node is None:
            return self._err("not_found", f"node {node_id!r} not found",
                             details={"nodeId": node_id})
        if node.frozen:
            return self._err("frozen_target", f"node {node_id!r} is a frozen snapshot",
                             reason="frozen_target", details={"nodeId": node_id},
                             actions=["none"], recoverable=False)
        if node.invalidated:
            return self._err("ref_invalidated", f"node {node_id!r} is invalidated",
                             reason="ref_invalidated", recoverable=True,
                             actions=["compare", "reload", "reselect"],
                             details={"nodeId": node_id, **node.invalidated})
        if self._incoming_reference(node_id):
            return self._err("read_only",
                             "dynamic reference target is read-only; edit display properties or source",
                             reason="reference_read_only", details={"nodeId": node_id},
                             actions=["none"], recoverable=False)
        if node.shared_dataset:
            ds = self.shared_datasets[node.shared_dataset]
            if expected_version is None:
                return self._err("invalid_request",
                                 "shared edit requires expectedVersion",
                                 reason="expected_version_required",
                                 details={"nodeId": node_id, "sharedDataset": ds["datasetId"]})
            if expected_version != ds["version"]:
                return self._err(
                    "version_conflict",
                    f"shared dataset version {expected_version} != current {ds['version']}",
                    reason="stale_shared_version", recoverable=True,
                    actions=["compare", "reload", "saveAs"],
                    details={"expectedVersion": expected_version,
                             "currentVersion": ds["version"],
                             "sharedDataset": ds["datasetId"],
                             "nodeId": node_id})
            ds["value"] = copy.deepcopy(value)
            ds["version"] += 1
            ds["history"].append({"version": ds["version"], "value": copy.deepcopy(value),
                                  "actor": actor, "via": node_id})
            for vid in ds["views"]:
                vnode = self.nodes[vid]
                vnode.value = copy.deepcopy(value)
                vnode.version = ds["version"]
                vnode.stale = False
            affected = self._mark_stale(list(ds["views"]))
            return ok(nodeId=node_id, sharedDataset=ds["datasetId"], version=ds["version"],
                      views=sorted(ds["views"]), affected=affected,
                      affectedCount=len(affected), mode="shared")
        if expected_version is not None and expected_version != node.version:
            return self._err("version_conflict",
                             f"expected version {expected_version} != current {node.version}",
                             reason="stale_version", recoverable=True,
                             actions=["compare", "reload", "saveAs"],
                             details={"expectedVersion": expected_version,
                                      "currentVersion": node.version, "nodeId": node_id})
        node.value = copy.deepcopy(value)
        node.version += 1
        node.stale = False
        affected = self._mark_stale([node_id])
        return ok(nodeId=node_id, version=node.version, affected=affected,
                  affectedCount=len(affected), mode="direct")

    def apply_derived_result(self, node_id: str, value: Any, run_id: Optional[str] = None):
        node = self.nodes[node_id]
        node.value = copy.deepcopy(value)
        node.version += 1
        node.stale = False
        node.compute_count += 1
        node.last_applied_run_id = run_id
        return ok(nodeId=node_id, version=node.version)

    # ---------------- invalidation / frozen upgrade ----------------
    def invalidate(self, node_id: str, reason: str, details: Optional[Dict[str, Any]] = None,
                   candidates: Optional[List[str]] = None):
        node = self.nodes.get(node_id)
        if node is None:
            return self._err("not_found", f"node {node_id!r} not found",
                             details={"nodeId": node_id})
        info = {"reason": reason, "details": copy.deepcopy(details or {}),
                "candidates": list(candidates or [])}
        node.invalidated = copy.deepcopy(info)
        node.stale = True
        affected = self._descendants(node_id)
        for nid in affected:
            dnode = self.nodes[nid]
            dnode.invalidated = {
                "reason": reason, "details": copy.deepcopy(details or {}),
                "candidates": list(candidates or []),
                "upstreamInvalidated": node_id,
            }
            dnode.stale = True
        return ok(nodeId=node_id, invalidated=True, reason=reason,
                  candidates=list(candidates or []), affected=affected,
                  affectedCount=len(affected), lastTrustedValue=copy.deepcopy(node.value))

    def mark_ambiguous(self, node_id: str, candidates: List[str]):
        return self.invalidate(node_id, "ambiguous_column_match",
                               details={"candidates": list(candidates)}, candidates=candidates)

    def report_external_change(self, asset_id: str, new_fingerprint: str,
                               locator: Optional[str] = None,
                               old_fingerprint: Optional[str] = None):
        old_fp = old_fingerprint if old_fingerprint is not None else \
            self.asset_fingerprints.get(asset_id, "")
        self.asset_fingerprints[asset_id] = new_fingerprint
        affected = []
        for nid in sorted(self.nodes):
            node = self.nodes[nid]
            if node.asset_id != asset_id or node.frozen:
                continue
            res = self.invalidate(
                nid, "external_change",
                details={"assetId": asset_id, "oldFingerprint": old_fp,
                         "newFingerprint": new_fingerprint, "locator": locator})
            for x in [nid] + res.get("affected", []):
                if x not in affected:
                    affected.append(x)
        return ok(assetId=asset_id, affected=affected, affectedCount=len(affected),
                  conflict={"assetId": asset_id, "oldFingerprint": old_fp,
                            "newFingerprint": new_fingerprint, "locator": locator},
                  overwritten=False)

    def rebind(self, node_id: str, new_selector: Optional[Dict[str, Any]] = None,
               new_object_id: Optional[str] = None, new_asset_id: Optional[str] = None,
               new_fingerprint: Optional[str] = None, note: str = "user reselected"):
        node = self.nodes.get(node_id)
        if node is None:
            return self._err("not_found", f"node {node_id!r} not found",
                             details={"nodeId": node_id})
        old_selector = copy.deepcopy(node.selector)
        if new_selector is not None:
            node.selector = copy.deepcopy(new_selector)
        if new_object_id:
            # renaming node id would break links; keep id, store selected locator label
            old_id = node.node_id
            node.origin = dict(node.origin or {}, previousObjectId=old_id,
                               selectedObjectId=new_object_id)
        if new_asset_id:
            node.asset_id = new_asset_id
            if new_fingerprint is not None:
                self.asset_fingerprints[new_asset_id] = new_fingerprint
        node.invalidated = None
        node.stale = bool(self.incoming_reference_links(node_id)) or bool(node.kind == "reference")
        affected = self._descendants(node_id)
        for nid in affected:
            d = self.nodes[nid]
            d.invalidated = None
            d.stale = True
        audit = {
            "type": "rebind", "seq": len(self.audits) + 1, "nodeId": node_id,
            "note": note, "oldSelector": old_selector,
            "newSelector": copy.deepcopy(node.selector),
            "newAssetId": node.asset_id,
            "affected": affected,
        }
        self.audits.append(audit)
        return ok(nodeId=node_id, rebound=True, audit=copy.deepcopy(audit),
                  affected=affected, requiresRecompute=bool(affected or node.stale))

    def incoming_reference_links(self, node_id: str) -> List[str]:
        return [lid for lid in self.in_links.get(node_id, [])
                if self.links[lid]["mode"] == "reference"]

    def upgrade_frozen(self, snapshot_id: str, requested_by: str, reason: str):
        node = self.nodes.get(snapshot_id)
        if node is None:
            return self._err("not_found", f"node {snapshot_id!r} not found",
                             details={"nodeId": snapshot_id})
        if not node.frozen or not node.frozen_from:
            return self._err("invalid_request", f"node {snapshot_id!r} is not a frozen snapshot",
                             reason="not_frozen", details={"nodeId": snapshot_id})
        source_id = node.frozen_from.get("sourceId")
        src = self.nodes.get(source_id)
        if src is None:
            return self._err("not_found", f"frozen source {source_id!r} not found",
                             details={"snapshotId": snapshot_id, "sourceId": source_id})
        if src.invalidated:
            return self._err("ref_invalidated", "frozen source is invalidated; reselect before upgrade",
                             reason="ref_invalidated", recoverable=True,
                             actions=["compare", "reload", "reselect"],
                             details={"snapshotId": snapshot_id, "sourceId": source_id,
                                      **src.invalidated})
        old_from = copy.deepcopy(node.frozen_from)
        node.value = copy.deepcopy(src.value)
        node.version += 1
        node.frozen_from = {
            "sourceId": source_id,
            "sourceVersion": src.version,
            "valueHash": sha256_hex(canonical_json(src.value)),
            "provenance": {
                "sourceRef": self.object_ref(source_id),
                "previousSourceVersion": old_from.get("sourceVersion"),
                "previousValueHash": old_from.get("valueHash"),
                "upgradedBy": requested_by,
                "upgradeReason": reason,
                "upgradeSeq": len(self.audits) + 1,
            },
        }
        audit = {
            "type": "frozen_upgrade", "seq": len(self.audits) + 1,
            "snapshotId": snapshot_id, "sourceId": source_id,
            "fromSourceVersion": old_from.get("sourceVersion"),
            "toSourceVersion": src.version, "snapshotVersion": node.version,
            "requestedBy": requested_by, "reason": reason,
        }
        self.audits.append(audit)
        return ok(snapshotId=snapshot_id, snapshotVersion=node.version,
                  frozenFrom=copy.deepcopy(node.frozen_from), audit=copy.deepcopy(audit),
                  value=copy.deepcopy(node.value))

    def resolve(self, node_id: str):
        node = self.nodes.get(node_id)
        if node is None:
            return self._err("not_found", f"node {node_id!r} not found",
                             details={"nodeId": node_id})
        if node.invalidated:
            return self._err("ref_invalidated", "reference is invalidated; explicit reselect required",
                             reason="ref_invalidated", recoverable=True,
                             actions=["compare", "reload", "reselect"],
                             details={"nodeId": node_id, **node.invalidated})
        return ok(nodeId=node_id, valid=True, value=copy.deepcopy(node.value),
                  version=node.version, stale=node.stale, frozen=node.frozen,
                  invalidated=False, display=copy.deepcopy(node.display),
                  sharedDataset=node.shared_dataset, objectRef=self.object_ref(node_id))

    def ancestors(self, node_id: str) -> List[str]:
        seen = set()
        stack = [node_id]
        while stack:
            cur = stack.pop()
            for lid in self.in_links.get(cur, []):
                lk = self.links[lid]
                if lk["mode"] != "reference":
                    continue
                src = lk["sourceId"]
                if src not in seen:
                    seen.add(src)
                    stack.append(src)
        return sorted(seen)

    def upstream_versions(self, node_id: str) -> Dict[str, str]:
        return {aid: f"v{self.nodes[aid].version}" for aid in self.ancestors(node_id)}
