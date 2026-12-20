"""Cross-workbook reference bridge for the grid editor using LINK-01 style ports.

The editor never imports core.links; callers inject a LinkEngine-compatible object
(add_node / node_state / add_link / remove_link / write / begin_recompute /
submit_result).  This hub owns only node-id mapping, reference edge bookkeeping for
formula cells and synchronous derived-value refresh.
"""
from __future__ import annotations

from .address import expand_bounds_bounds, format_ref
from .formula import FormulaError, parse_formula, collect_references, ALIAS_RE
from .workbook import Workbook, _cached_type


def _node_id(asset_id, sheet, addr):
    return f"{asset_id}:{sheet}!{addr}"


def _parse_node_id(node_id):
    left, addr = node_id.rsplit("!", 1)
    asset_id, sheet = left.rsplit(":", 1)
    return asset_id, sheet, addr


def _snapshot_cells(snapshot):
    out = {}
    for sh in snapshot.get("sheets", []):
        name = sh["name"]
        for addr, rec in (sh.get("cells") or {}).items():
            out[(name, addr)] = rec
    return out


def _record_payload(rec):
    if rec is None:
        return {"value": None, "valueType": "null"}
    if rec.get("valueType") == "formulaText":
        return {"value": rec.get("cachedValue"), "valueType": rec.get("cachedType") or "null"}
    return {"value": rec.get("value"), "valueType": rec.get("valueType")}


class GridLinkHub:
    def __init__(self, link_engine):
        self.engine = link_engine
        self.sessions = {}
        self.aliases = {}
        self.node_meta = {}
        self.target_links = {}
        self.refresh_log = []

    # ---------------- registration / aliases ----------------
    def register_session(self, session):
        if not session.asset_id:
            return {"ok": False, "error": "session requires asset_id for link hub"}
        if session.asset_id in self.sessions and self.sessions[session.asset_id] is not session:
            return {"ok": False, "error": f"duplicate asset_id {session.asset_id!r}"}
        self.sessions[session.asset_id] = session
        return {"ok": True}

    def bind_alias(self, alias, asset_id):
        if not isinstance(alias, str) or not ALIAS_RE.match(alias):
            raise FormulaError("invalid_request", f"invalid external alias {alias!r}")
        if not isinstance(asset_id, str) or not asset_id:
            raise FormulaError("invalid_request", "assetId is required")
        self.aliases[alias] = asset_id
        return {"ok": True, "alias": alias, "assetId": asset_id}

    def alias_for_asset(self, asset_id):
        for alias, aid in sorted(self.aliases.items()):
            if aid == asset_id:
                return alias
        return None

    def _meta(self, node_id):
        if node_id not in self.node_meta:
            asset_id, sheet, addr = _parse_node_id(node_id)
            self.node_meta[node_id] = (asset_id, sheet, addr)
        return self.node_meta[node_id]

    def resolve_external(self, alias, sheet, addr):
        if alias not in self.aliases:
            raise FormulaError("invalid_ref", f"unknown external alias {alias!r}",
                               {"alias": alias})
        asset_id = self.aliases[alias]
        session = self.sessions.get(asset_id)
        if session is None:
            raise FormulaError("invalid_ref", f"external asset {asset_id!r} is not open",
                               {"alias": alias, "assetId": asset_id})
        return session.workbook.effective_value(sheet, addr)

    # ---------------- engine wrappers ----------------
    def _state(self, node_id):
        return self.engine.node_state(node_id)

    def _ensure_node(self, node_id, payload=None):
        st = self._state(node_id)
        if st.get("ok"):
            return st
        err = st.get("error", {})
        if err.get("code") != "not_found":
            raise FormulaError(err.get("code", "invalid_ref"), err.get("message", "node lookup failed"),
                               {"nodeId": node_id})
        asset_id, sheet, addr = self._meta(node_id)
        if payload is None:
            session = self.sessions.get(asset_id)
            if session is None:
                raise FormulaError("invalid_ref", f"asset {asset_id!r} is not open",
                                   {"assetId": asset_id})
            payload = session.workbook.effective_payload(sheet, addr)
        sel = {"kind": "sheet.cell", "sheet": sheet, "cell": addr}
        res = self.engine.add_node(node_id, payload, kind="value", asset_id=asset_id, selector=sel)
        if not res.get("ok"):
            err = res.get("error", {})
            if err.get("code") == "invalid_command":
                st2 = self._state(node_id)
                if st2.get("ok"):
                    return st2
            raise FormulaError(err.get("code", "invalid_ref"), err.get("message", "add_node failed"),
                               {"nodeId": node_id})
        st = self._state(node_id)
        if not st.get("ok"):
            raise FormulaError("invalid_ref", f"node {node_id!r} missing after add", {"nodeId": node_id})
        return st

    def _peer_payload(self, asset_id, sheet, addr):
        session = self.sessions.get(asset_id)
        if session is None:
            raise FormulaError("invalid_ref", f"external asset {asset_id!r} is not open",
                               {"assetId": asset_id})
        return {"value": session.workbook.effective_value(sheet, addr),
                "valueType": session.workbook.effective_type(sheet, addr)}

    # ---------------- dependency mapping ----------------
    def snapshot_external_deps(self, session, snapshot):
        """Map target_node -> {dep_key: descriptor} for formula cells in snapshot."""
        wb = Workbook.from_snapshot(snapshot)
        deps = wb.external_dependencies()
        out = {}
        for (sheet, addr), refs in sorted(deps.items()):
            target = _node_id(session.asset_id, sheet, addr)
            self.node_meta[target] = (session.asset_id, sheet, addr)
            entries = {}
            for alias, ref_sheet, bounds in refs:
                if alias not in self.aliases:
                    raise FormulaError("invalid_ref", f"unknown external alias {alias!r}",
                                       {"alias": alias, "sheet": sheet, "cell": addr})
                src_asset = self.aliases[alias]
                r0, c0, r1, c1 = bounds
                if (r1 - r0 + 1) * (c1 - c0 + 1) > 20000:
                    raise FormulaError("invalid_request", "external range too large")
                for r in range(r0, r1 + 1):
                    for c in range(c0, c1 + 1):
                        cell = format_ref(c, r)
                        src_node = _node_id(src_asset, ref_sheet, cell)
                        self.node_meta[src_node] = (src_asset, ref_sheet, cell)
                        entries[src_node] = {"sourceNode": src_node,
                                             "sourceAsset": src_asset,
                                             "refSheet": ref_sheet,
                                             "refCell": cell}
            out[target] = entries
        return out

    def reconcile_links(self, session, old_snapshot, new_snapshot):
        if self.engine is None or not session.asset_id:
            return {"refreshTargets": set(), "forceTargets": set()}
        old_map = self.snapshot_external_deps(session, old_snapshot)
        new_map = self.snapshot_external_deps(session, new_snapshot)
        all_targets = sorted(set(old_map) | set(new_map) | {
            n for n in self.target_links if self._meta(n)[0] == session.asset_id})
        refresh_targets = set()
        force_targets = set()
        for target_node in all_targets:
            old_deps = old_map.get(target_node, {})
            new_deps = new_map.get(target_node, {})
            tracked = self.target_links.get(target_node, {})
            if old_deps == new_deps and set(tracked) == set(new_deps):
                continue
            # Remove old tracked edges for this target
            removed = dict(tracked)
            for desc in removed.values():
                self.engine.remove_link(desc["linkId"])
            added = []
            try:
                if new_deps:
                    asset_id, sheet, addr = self._meta(target_node)
                    if new_deps:
                        self._ensure_node(target_node,
                                          self._peer_payload(session.asset_id, sheet, addr))
                    for dep_key in sorted(new_deps):
                        desc = new_deps[dep_key]
                        src_node = desc["sourceNode"]
                        self._ensure_node(src_node)
                        res = self.engine.add_link(src_node, target_node, mode="reference")
                        if not res.get("ok"):
                            err = res.get("error", {})
                            if err.get("code") == "cycle_detected":
                                path = err.get("details", {}).get("path", [])
                                raise FormulaError("cycle_detected",
                                                   "external reference would create a cycle",
                                                   {"path": list(path)})
                            raise FormulaError(err.get("code", "invalid_ref"),
                                               err.get("message", "add_link failed"),
                                               {"linkError": err})
                        added.append((dep_key, {"linkId": res["linkId"],
                                                "sourceNode": src_node,
                                                "depKey": dep_key}))
                if new_deps:
                    self.target_links[target_node] = {k: v for k, v in added}
                else:
                    self.target_links.pop(target_node, None)
                if new_deps:
                    refresh_targets.add(target_node)
                    force_targets.add(target_node)
            except Exception:
                for _k, desc in added:
                    self.engine.remove_link(desc["linkId"])
                restored = {}
                for dep_key, desc in removed.items():
                    res = self.engine.add_link(desc["sourceNode"], target_node, mode="reference")
                    if res.get("ok"):
                        restored[dep_key] = {"linkId": res["linkId"],
                                             "sourceNode": desc["sourceNode"],
                                             "depKey": dep_key}
                if restored:
                    self.target_links[target_node] = restored
                else:
                    self.target_links.pop(target_node, None)
                raise
        return {"refreshTargets": refresh_targets, "forceTargets": force_targets}

    # ---------------- source sync ----------------
    def sync_sources(self, session, old_snapshot, new_snapshot):
        if self.engine is None or not session.asset_id:
            return set()
        old_cells = _snapshot_cells(old_snapshot)
        new_cells = _snapshot_cells(new_snapshot)
        affected = set()
        for sheet, addr in sorted(set(old_cells) | set(new_cells)):
            old_rec = old_cells.get((sheet, addr))
            new_rec = new_cells.get((sheet, addr))
            if old_rec == new_rec:
                continue
            node_id = _node_id(session.asset_id, sheet, addr)
            self.node_meta[node_id] = (session.asset_id, sheet, addr)
            if self.target_links.get(node_id):
                continue  # derived target cell: updated through recompute path
            payload = _record_payload(new_rec)
            st = self._state(node_id)
            if not st.get("ok"):
                if new_rec is None:
                    continue
                self._ensure_node(node_id, payload)
                continue
            if st.get("value") == payload and not st.get("stale"):
                continue
            res = self.engine.write(node_id, payload, expected_version=st.get("version"))
            if not res.get("ok"):
                err = res.get("error", {})
                raise FormulaError(err.get("code", "invalid_ref"),
                                   err.get("message", "link write failed"),
                                   {"nodeId": node_id, "writeError": err})
            for nid in res.get("affected", []) or []:
                if nid in self.target_links and self.target_links[nid]:
                    affected.add(nid)
        return affected

    # ---------------- recompute derived target ----------------
    def refresh_target_node(self, target_node, force=False):
        if not self.target_links.get(target_node):
            return {"ok": True, "skipped": True, "reason": "not_linked", "node": target_node}
        st = self.engine.node_state(target_node)
        if not st.get("ok"):
            return {"ok": True, "skipped": True, "reason": "node_missing", "node": target_node}
        if not force and not st.get("stale"):
            return {"ok": True, "skipped": True, "reason": "up_to_date", "node": target_node}
        asset_id, sheet, addr = self._meta(target_node)
        session = self.sessions.get(asset_id)
        if session is None:
            return {"ok": False, "skipped": True, "reason": "session_missing", "node": target_node}
        rec = session.workbook.get_record(sheet, addr)
        if rec is None or rec.get("valueType") != "formulaText":
            return {"ok": True, "skipped": True, "reason": "not_formula", "node": target_node}
        value, vtype = session.workbook.compute_formula_cell(
            sheet, addr, lambda alias, sh, cell: self.resolve_external(alias, sh, cell))
        run = self.engine.begin_recompute(target_node)
        if not run.get("ok"):
            err = run.get("error", {})
            return {"ok": False, "skipped": False, "node": target_node,
                    "reason": err.get("code", "recompute_failed"), "error": err}
        result = self.engine.submit_result(run["runId"], {"value": value, "valueType": vtype},
                                           result_id=f"{run['runId']}:{st.get('version', 0)}:"
                                                     f"{st.get('value')!r}")
        if not result.get("ok"):
            err = result.get("error", {})
            return {"ok": False, "skipped": False, "node": target_node,
                    "reason": err.get("code", "submit_failed"), "error": err}
        changed = False
        if result.get("applied"):
            changed = session.apply_external_cache(sheet, addr, value, vtype)
        entry = {
            "node": target_node, "sheet": sheet, "cell": addr,
            "status": result.get("status"), "applied": bool(result.get("applied")),
            "value": value, "valueType": vtype, "cachedChanged": bool(changed),
            "runId": run["runId"],
        }
        self.refresh_log.append(entry)
        return {"ok": True, "skipped": False, **entry}

    def after_local_change(self, session, old_snapshot, new_snapshot):
        if self.engine is None or not session.asset_id:
            return {"ok": True, "linked": False, "refreshed": []}
        rec = self.reconcile_links(session, old_snapshot, new_snapshot)
        force_targets = set(rec["forceTargets"])
        refresh_targets = set(rec["refreshTargets"])
        affected = self.sync_sources(session, old_snapshot, new_snapshot)
        refresh_targets |= affected
        old_cells = _snapshot_cells(old_snapshot)
        new_cells = _snapshot_cells(new_snapshot)
        for sheet, addr in sorted(set(old_cells) | set(new_cells)):
            if old_cells.get((sheet, addr)) == new_cells.get((sheet, addr)):
                continue
            node_id = _node_id(session.asset_id, sheet, addr)
            if self.target_links.get(node_id):
                refresh_targets.add(node_id)
                force_targets.add(node_id)
        refreshed = []
        for target_node in sorted(refresh_targets):
            if not self.target_links.get(target_node):
                continue
            info = self.refresh_target_node(target_node, force=(target_node in force_targets))
            refreshed.append(info)
        return {"ok": True, "linked": True, "refreshed": refreshed,
                "affectedCount": len(affected)}

    def refresh_session(self, session, force=False):
        if self.engine is None or not session.asset_id:
            return {"ok": True, "refreshed": []}
        targets = sorted(n for n, links in self.target_links.items()
                         if links and self._meta(n)[0] == session.asset_id)
        refreshed = []
        for target_node in targets:
            refreshed.append(self.refresh_target_node(target_node, force=force))
        return {"ok": True, "refreshed": refreshed}
