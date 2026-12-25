"""DEMO-01 S1 headless workflow: fresh synthetic copies through the full linked chain.

Owns only composition (no business logic duplicated): Grid + Prism/Stats + Document +
LINK + STORE + FileTransactionManager.  All writes happen inside the explicit fresh
synthetic root passed by the caller; original application documents/user configs are
never discovered or touched.  Global original write gate remains off.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from adapters.grid_formats import serialize_snapshot as serialize_xlsx
from core.links import LinkEngine
from core.project import ProjectStore
from editors.document import DocumentSession
from editors.grid import GridLinkHub, GridSession
from editors.prism import PrismSession
from hosts.fileio import FileTransactionManager, GLOBAL_ORIGINAL_WRITE_ENABLED
from workers.stats import StatsEngine

from .artifacts import (build_distractor_document_session, build_prism_session,
                        build_workbook_session, export_document, export_workbook,
                        sha256_bytes)
from .bindings import (INPUT_REFS, SOURCE_ID, SOURCE_LOCATOR, field_binding,
                       graph_binding, result_summary, source_payload)

MAIN_GRID_ASSET = "asset:grid:G1-main"
DISTRACTOR_GRID_ASSET = "asset:grid:G1-distractor"
PRISM_ASSET = "asset:prism:S1"
MAIN_DOC_ASSET = "asset:doc:S1-main"
DISTRACTOR_DOC_ASSET = "asset:doc:S1-distractor"
LINK_FROZEN_ID = "analysis:s1:frozen"
FIXED_CLOCK = lambda: "2026-12-16T15:00:00Z"  # noqa: E731

FILE_RELS = {
    "grid_main": "originals/G1.xlsx",
    "doc_main": "originals/report.docx",
    "grid_distractor": "originals/distractor/G1.xlsx",
    "doc_distractor": "originals/distractor/report.docx",
}
TARGET_KEYS = ("grid_main", "doc_main")
DISTRACTOR_KEYS = ("grid_distractor", "doc_distractor")


def close(a, b, tol_a=1e-10, tol_r=1e-8):
    return abs(float(a) - float(b)) <= tol_a + tol_r * abs(float(b))


def _col_num(col: str) -> int:
    n = 0
    for ch in col:
        n = n * 26 + (ord(ch) - 64)
    return n


def _col_name(n: int) -> str:
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def find_doc_refs(doc: DocumentSession) -> dict:
    fields = doc.fields
    dyn = sorted(fid for fid, f in fields.items()
                 if f.get("fieldName") == "pValue" and not f.get("frozen"))
    frz = sorted(fid for fid, f in fields.items()
                 if f.get("fieldName") == "pValue" and f.get("frozen"))
    imgs = doc.graph_images()
    dyn_g = [g["blockId"] for g in imgs if not g["frozen"]]
    frz_g = [g["blockId"] for g in imgs if g["frozen"]]
    return {
        "dynamicFieldId": dyn[0] if dyn else None,
        "frozenFieldId": frz[0] if frz else None,
        "dynamicGraphId": dyn_g[0] if dyn_g else None,
        "frozenGraphId": frz_g[0] if frz_g else None,
    }


def resolve_locator(grid: GridSession, locator: str) -> dict:
    m = re.fullmatch(r"([^!]+)!([A-Z]+)(\d+)(?::([A-Z]+)(\d+))?", str(locator))
    if not m:
        return {"ok": False, "locator": locator, "reason": "invalid_locator"}
    sheet = m.group(1)
    c0, r0 = _col_num(m.group(2)), int(m.group(3))
    c1 = _col_num(m.group(4)) if m.group(4) else c0
    r1 = int(m.group(5)) if m.group(5) else r0
    if sheet not in grid.workbook.sheets:
        return {"ok": False, "locator": locator, "reason": "sheet_missing"}
    values = []
    cells = {}
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            addr = "%s%d" % (_col_name(c), r)
            rec = grid.cell_record(addr, sheet)
            if rec is None:
                return {"ok": False, "locator": locator, "reason": "cell_missing",
                        "cell": "%s!%s" % (sheet, addr)}
            values.append(rec.get("value"))
            cells[addr] = rec
    return {"ok": True, "locator": locator, "sheet": sheet,
            "range": "%s!%s%d:%s%d" % (sheet, _col_name(c0), r0, _col_name(c1), r1),
            "values": values, "cells": cells}


def _build_initial_document_session(prism: PrismSession) -> DocumentSession:
    payload = source_payload(prism)
    doc = DocumentSession("doc-s1-seed", document_id="doc-s1",
                          title="实验档案工作站 S1 合成报告", page_capacity=14)
    doc.set_header("实验档案工作站 · S1 合成报告（页眉）", "Header")
    doc.insert_paragraph("实验档案工作站 S1 合成报告", "Title", bookmark="title")
    doc.insert_paragraph("本报告为无头有限集成合成样例，不含任何真实实验内容。", "Normal")
    method = doc.insert_paragraph(
        "方法：对 Raw!B2:B4 与 Raw!C2:C4 做独立双样本双侧等方差 t 检验，先 B 后 C。",
        "Normal", bookmark="methods")["result"]["blockId"]
    doc.insert_paragraph("统计结果", "Heading1")
    intro = doc.insert_paragraph("统计结果：", "Normal", bookmark="results")["result"]["blockId"]
    dyn_field = doc.insert_field(field_binding(payload), field_name="pValue", label="P",
                                 in_paragraph_id=intro)["result"]["fieldId"]
    doc.freeze_field(dyn_field)
    dyn_graph = doc.insert_graph(graph_binding(payload), caption_title="两组均值")["result"]["blockId"]
    doc.freeze_graph_image(dyn_graph)
    doc.insert_table([["行", "B", "C"], ["2", "1", "4"], ["3", "2", "5"], ["4", "3", "6"]],
                     caption_title="Raw 原始数据表", header_row=True)
    doc.add_comment(intro, "双击 P 值字段应定位到 Raw!B2:B4，并核对输入版本。", "审稿人", "审")
    doc.add_comment(method, "分析参数：独立双样本、双侧、等方差、alpha=0.05。", "作者", "作")
    pub = doc.publish_source(payload)
    if not pub.get("ok"):
        raise ValueError("failed to register initial source: " + str(pub))
    return doc


class S1Workflow:
    def __init__(self, root, clock=None):
        self.root = Path(root).resolve()
        if self.root.exists() and any(self.root.iterdir()):
            raise ValueError("S1Workflow requires a fresh empty workspace root")
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "originals" / "distractor").mkdir(parents=True, exist_ok=True)
        self.clock = clock or FIXED_CLOCK
        self._draft_round = 0

        # 1. Seeds in memory (no writes outside root).
        seed_grid = build_workbook_session()
        seed_prism = build_prism_session()
        seed_doc = _build_initial_document_session(seed_prism)
        distractor_grid_seed = build_workbook_session((10, 20, 30), (40, 50, 60),
                                                      asset_id="asset:seed:distractor",
                                                      session_id="seed-distractor")
        distractor_doc_seed = build_distractor_document_session()
        xlsx_main = export_workbook(seed_grid)
        xlsx_distractor = export_workbook(distractor_grid_seed)
        docx_main = export_document(seed_doc)
        docx_distractor = export_document(distractor_doc_seed)

        self.originals = {key: self.root / rel for key, rel in FILE_RELS.items()}
        payloads = {"grid_main": xlsx_main["bytes"], "doc_main": docx_main["bytes"],
                    "grid_distractor": xlsx_distractor["bytes"],
                    "doc_distractor": docx_distractor["bytes"]}
        self.initial_file_hashes = {}
        for key, path in self.originals.items():
            path.write_bytes(payloads[key])
            path.chmod(0o640)
            self.initial_file_hashes[key] = sha256_bytes(payloads[key])

        # 2. STORE-01 sandbox with distinct asset identities despite same display names.
        self.store = ProjectStore(self.root / "sandbox", clock=self.clock)
        registrations = {}
        for name, asset_id, locator, content, fmt, title, fp in [
            ("grid_main", MAIN_GRID_ASSET, FILE_RELS["grid_main"],
             seed_grid.workbook.snapshot_json(), "grid.workbook.v1", "G1.xlsx",
             self.initial_file_hashes["grid_main"]),
            ("grid_distractor", DISTRACTOR_GRID_ASSET, FILE_RELS["grid_distractor"],
             distractor_grid_seed.workbook.snapshot_json(), "grid.workbook.v1", "G1.xlsx",
             self.initial_file_hashes["grid_distractor"]),
            ("prism", PRISM_ASSET, "derived/prism-s1.json", seed_prism.snapshot_json(),
             "prism.session.v1", "S1 Prism", sha256_bytes(seed_prism.snapshot_json().encode("utf-8"))),
            ("doc_main", MAIN_DOC_ASSET, FILE_RELS["doc_main"], seed_doc.snapshot_json(),
             "doc.document.v1", "report.docx", self.initial_file_hashes["doc_main"]),
            ("doc_distractor", DISTRACTOR_DOC_ASSET, FILE_RELS["doc_distractor"],
             distractor_doc_seed.snapshot_json(), "doc.document.v1", "report.docx",
             self.initial_file_hashes["doc_distractor"]),
        ]:
            reg = self.store.register_asset(locator, content=content, format=fmt,
                                            title=title, fingerprint=fp, asset_id=asset_id)
            if not reg.get("ok"):
                raise ValueError("asset registration failed: " + str(reg))
            registrations[name] = {"assetId": asset_id, "revisionId": reg["revisionId"]}

        # 3. LINK-01 graph + GridLinkHub wired to the real grid session.
        self.link_engine = LinkEngine("demo-s1-links")
        self.grid_hub = GridLinkHub(self.link_engine)
        self.grid_hub.bind_alias("G1.xlsx", MAIN_GRID_ASSET)

        self.grid = GridSession.open_from_store(
            self.store, MAIN_GRID_ASSET, workbook_id="grid-s1", display_name="G1.xlsx",
            session_id="grid-s1", link_hub=self.grid_hub)
        self.grid_distractor = GridSession.open_from_store(
            self.store, DISTRACTOR_GRID_ASSET, workbook_id="grid-distractor",
            display_name="G1.xlsx", session_id="grid-distractor")
        self.prism = PrismSession.open_from_store(
            self.store, PRISM_ASSET, stats_engine=StatsEngine(), session_id="prism-s1",
            title="S1 Prism")
        self.doc = DocumentSession.open_from_store(
            self.store, MAIN_DOC_ASSET, session_id="doc-s1",
            title="实验档案工作站 S1 合成报告")
        self.doc_refs = find_doc_refs(self.doc)
        if not all(self.doc_refs.values()):
            raise ValueError("initial document references incomplete: " + str(self.doc_refs))

        # 4. LINK nodes for raw input cells -> analysis node -> frozen snapshot.
        self.source_node_ids = []
        for addr in ("B2", "B3", "B4", "C2", "C3", "C4"):
            sheet = "Raw"
            nid = "%s:%s!%s" % (self.grid.asset_id, sheet, addr)
            value = {"value": self.grid.cell_value(addr, sheet),
                     "valueType": self.grid.cell_type(addr, sheet)}
            res = self.link_engine.add_node(
                nid, value, kind="value", asset_id=self.grid.asset_id,
                selector={"kind": "sheet.cell", "sheet": sheet, "cell": addr})
            if not res.get("ok"):
                raise ValueError("link source node failed: " + str(res))
            self.source_node_ids.append(nid)
        initial_summary = result_summary(self.prism)
        res = self.link_engine.add_node(
            SOURCE_ID, initial_summary, kind="analysis", asset_id="asset:analysis:S1",
            selector={"kind": "analysis.result", "method": "ttest_independent_two_sample",
                      "sourceRange": SOURCE_LOCATOR})
        if not res.get("ok"):
            raise ValueError("link analysis node failed: " + str(res))
        for nid in self.source_node_ids:
            lk = self.link_engine.add_link(nid, SOURCE_ID, mode="reference")
            if not lk.get("ok"):
                raise ValueError("link analysis edge failed: " + str(lk))
        job = self.link_engine.begin_recompute(
            SOURCE_ID, params=self.prism.parameters, engine_name="labarchive.workers.stats",
            seed=0)
        if not job.get("ok"):
            raise ValueError("initial link job failed: " + str(job))
        submitted = self.link_engine.submit_result(
            job["runId"], initial_summary, result_id="s1-initial")
        if not submitted.get("ok") or not submitted.get("applied"):
            raise ValueError("initial link result failed: " + str(submitted))
        frozen = self.link_engine.paste(SOURCE_ID, "frozen", new_id=LINK_FROZEN_ID)
        if not frozen.get("ok"):
            raise ValueError("link frozen copy failed: " + str(frozen))
        self.initial_link_job = job
        self.initial_link_submit = submitted
        self.frozen_link = frozen

        # 5. File transaction snapshots (read-only; no state dir created yet).
        self.manager = FileTransactionManager(self.root)
        self.original_snapshots = {}
        for key, rel in FILE_RELS.items():
            snap_res = self.manager.read_snapshot(rel)
            if not snap_res.get("ok"):
                raise ValueError("file snapshot failed: " + str(snap_res))
            self.original_snapshots[key] = snap_res["snapshot"]
        self.base_fingerprints = {
            key: self.original_snapshots[key]["fingerprint"] for key in TARGET_KEYS
        }
        self.initial_store_revisions = {
            name: self.store.get_asset(asset_id).get("currentRevision")
            for name, asset_id in [("grid", MAIN_GRID_ASSET), ("prism", PRISM_ASSET),
                                   ("doc", MAIN_DOC_ASSET)]
        }
        self.initial_prism_version = self.prism.result_public()["resultVersion"]
        self.initial_prism_digest = self.prism.result_public()["inputDigest"]
        self.initial_gate_state = GLOBAL_ORIGINAL_WRITE_ENABLED

    # ---------------- observation helpers ----------------
    def file_hashes(self) -> dict:
        return {key: sha256_bytes(path.read_bytes()) for key, path in self.originals.items()}

    def distractor_unchanged(self) -> bool:
        now = self.file_hashes()
        return all(now[k] == self.initial_file_hashes[k] for k in DISTRACTOR_KEYS)

    def originals_unchanged(self) -> bool:
        now = self.file_hashes()
        return all(now[k] == self.initial_file_hashes[k] for k in FILE_RELS)

    def frozen_invariants(self) -> dict:
        dyn = self.doc.field_display(self.doc_refs["dynamicFieldId"])
        frz = self.doc.field_display(self.doc_refs["frozenFieldId"])
        imgs = {g["blockId"]: g for g in self.doc.graph_images()}
        fg = imgs[self.doc_refs["frozenGraphId"]]
        frozen_link = self.link_engine.node_state(LINK_FROZEN_ID)
        frozen_prism = self.prism.get_frozen(0)
        return {
            "frozenFieldDisplay": frz.get("display"),
            "frozenFieldVersion": frz.get("bindingVersion"),
            "frozenFieldValue": frz.get("value"),
            "frozenFieldStale": frz.get("stale"),
            "frozenGraphCaption": fg.get("caption"),
            "frozenGraphVersion": fg.get("bindingVersion"),
            "frozenGraphPng": fg.get("pngSha256"),
            "frozenGraphMeans": [round(s["mean"], 6) for s in fg.get("series", [])],
            "frozenLinkVersion": frozen_link.get("value", {}).get("resultVersion"),
            "frozenLinkPValue": frozen_link.get("value", {}).get("pValue"),
            "frozenLinkStale": frozen_link.get("stale"),
            "frozenLinkFrozen": frozen_link.get("frozen"),
            "frozenPrismVersion": frozen_prism.get("frozen", {}).get("result", {}).get("resultVersion"),
            "frozenPrismPValue": frozen_prism.get("frozen", {}).get("result", {}).get("values", {}).get("pValue"),
            "dynamicFieldDisplay": dyn.get("display"),
            "dynamicFieldVersion": dyn.get("bindingVersion"),
        }

    def snapshot_state(self) -> dict:
        pr = self.prism.result_public()
        vals = pr.get("values", {}) if pr.get("ok") else {}
        imgs = {g["blockId"]: g for g in self.doc.graph_images()}
        dyn_img = imgs[self.doc_refs["dynamicGraphId"]]
        dyn_field = self.doc.field_display(self.doc_refs["dynamicFieldId"])
        frz_field = self.doc.field_display(self.doc_refs["frozenFieldId"])
        analysis = self.link_engine.node_state(SOURCE_ID)
        frozen_link = self.link_engine.node_state(LINK_FROZEN_ID)
        return {
            "grid": {
                "B2": self.grid.cell_value("B2", "Raw"),
                "B3": self.grid.cell_value("B3", "Raw"),
                "B4": self.grid.cell_value("B4", "Raw"),
                "C2": self.grid.cell_value("C2", "Raw"),
                "C3": self.grid.cell_value("C3", "Raw"),
                "C4": self.grid.cell_value("C4", "Raw"),
                "distractorB4": self.grid_distractor.cell_value("B4", "Raw"),
                "summarySha": self.grid.summary().get("sha256"),
                "distractorSummarySha": self.grid_distractor.summary().get("sha256"),
            },
            "prism": {
                "ok": bool(pr.get("ok")),
                "resultVersion": pr.get("resultVersion"),
                "inputDigest": pr.get("inputDigest"),
                "pValue": vals.get("pValue"),
                "t": vals.get("t"),
                "df": vals.get("df"),
                "mean1": vals.get("mean1"),
                "mean2": vals.get("mean2"),
                "method": pr.get("method"),
                "parameters": pr.get("parameters"),
            },
            "document": {
                "version": self.doc.document_version,
                "dynamicFieldDisplay": dyn_field.get("display"),
                "dynamicFieldVersion": dyn_field.get("bindingVersion"),
                "dynamicFieldValue": dyn_field.get("value"),
                "frozenFieldDisplay": frz_field.get("display"),
                "frozenFieldVersion": frz_field.get("bindingVersion"),
                "dynamicGraphVersion": dyn_img.get("bindingVersion"),
                "dynamicGraphMeans": [round(s["mean"], 6) for s in dyn_img.get("series", [])],
                "dynamicGraphPng": dyn_img.get("pngSha256"),
                "frozenGraphPng": imgs[self.doc_refs["frozenGraphId"]].get("pngSha256"),
                "dynamicGraphStale": dyn_img.get("stale"),
            },
            "link": {
                "analysisVersion": analysis.get("value", {}).get("resultVersion"),
                "analysisStale": analysis.get("stale"),
                "analysisNodeVersion": analysis.get("version"),
                "analysisPValue": analysis.get("value", {}).get("pValue"),
                "frozenVersion": frozen_link.get("value", {}).get("resultVersion"),
                "frozenPValue": frozen_link.get("value", {}).get("pValue"),
                "frozenStale": frozen_link.get("stale"),
                "frozenFrozen": frozen_link.get("frozen"),
            },
            "fileHashes": self.file_hashes(),
            "originalsUnchanged": self.originals_unchanged(),
            "distractorUnchanged": self.distractor_unchanged(),
        }

    def store_log_types(self) -> list:
        path = self.root / "sandbox" / "tx" / "log.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line)["type"] for line in
                path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def current_store_revisions(self) -> dict:
        out = {}
        for name, aid in [("grid", MAIN_GRID_ASSET), ("prism", PRISM_ASSET),
                          ("doc", MAIN_DOC_ASSET)]:
            out[name] = self.store.get_asset(aid).get("currentRevision")
        return out

    # ---------------- draft / link / document steps ----------------
    def persist_drafts(self) -> dict:
        self._draft_round += 1
        command = "s1-draft-%03d" % self._draft_round
        out = {"commandId": command, "round": self._draft_round}
        for name, sess in (("grid", self.grid), ("prism", self.prism), ("doc", self.doc)):
            res = sess.persist_draft(command_id=command)
            if not res.get("ok"):
                raise ValueError("draft persist failed for %s: %s" % (name, res))
            out[name] = {"draftRev": res.get("draftRev"),
                         "contentHash": res.get("contentHash")}
        return out

    def _link_submit(self, result_id_prefix: str) -> dict:
        before = self.link_engine.node_state(SOURCE_ID)
        job = self.link_engine.begin_recompute(
            SOURCE_ID, params=self.prism.parameters, engine_name="labarchive.workers.stats",
            seed=0)
        if not job.get("ok"):
            raise ValueError("begin_recompute failed: " + str(job))
        summary = result_summary(self.prism)
        submitted = self.link_engine.submit_result(
            job["runId"], summary, result_id="%s-%s" % (result_id_prefix, job["runId"]))
        if not submitted.get("ok") or not submitted.get("applied"):
            raise ValueError("submit_result failed: " + str(submitted))
        after = self.link_engine.node_state(SOURCE_ID)
        return {"staleBefore": bool(before.get("stale")), "job": job,
                "submitted": submitted, "nodeAfter": {
                    "version": after.get("version"), "stale": after.get("stale"),
                    "lastAppliedRunId": after.get("lastAppliedRunId"),
                    "value": after.get("value")}}

    def _publish_refresh_doc(self) -> dict:
        payload = source_payload(self.prism)
        pub = self.doc.publish_source(payload)
        if not pub.get("ok"):
            raise ValueError("publish_source failed: " + str(pub))
        stale_field = self.doc.field_display(self.doc_refs["dynamicFieldId"])
        stale_imgs = {g["blockId"]: g for g in self.doc.graph_images()}
        stale_graph = stale_imgs[self.doc_refs["dynamicGraphId"]]
        ref = self.doc.refresh_dynamic()
        if not ref.get("ok"):
            raise ValueError("refresh_dynamic failed: " + str(ref))
        fresh_field = self.doc.field_display(self.doc_refs["dynamicFieldId"])
        fresh_imgs = {g["blockId"]: g for g in self.doc.graph_images()}
        fresh_graph = fresh_imgs[self.doc_refs["dynamicGraphId"]]
        frozen = self.frozen_invariants()
        return {
            "payloadVersion": payload["resultVersion"],
            "payloadDigest": payload["inputDigest"],
            "publish": {"staleFields": pub.get("staleFields"),
                        "staleImages": pub.get("staleImages")},
            "staleFieldDisplay": stale_field.get("display"),
            "staleFieldStale": stale_field.get("stale"),
            "staleFieldValue": stale_field.get("value"),
            "staleGraphStale": stale_graph.get("stale"),
            "staleGraphCaption": stale_graph.get("caption"),
            "refreshFieldsUpdated": len(ref.get("fieldsUpdated", [])),
            "refreshImagesUpdated": len(ref.get("imagesUpdated", [])),
            "freshFieldDisplay": fresh_field.get("display"),
            "freshFieldVersion": fresh_field.get("bindingVersion"),
            "freshFieldStale": fresh_field.get("stale"),
            "freshFieldValue": fresh_field.get("value"),
            "freshGraphVersion": fresh_graph.get("bindingVersion"),
            "freshGraphStale": fresh_graph.get("stale"),
            "freshGraphMeans": [round(s["mean"], 6) for s in fresh_graph.get("series", [])],
            "freshGraphPng": fresh_graph.get("pngSha256"),
            "docVersion": self.doc.document_version,
            "frozenFieldDisplay": frozen["frozenFieldDisplay"],
            "frozenFieldVersion": frozen["frozenFieldVersion"],
            "frozenFieldValue": frozen["frozenFieldValue"],
            "frozenGraphCaption": frozen["frozenGraphCaption"],
            "frozenGraphVersion": frozen["frozenGraphVersion"],
            "frozenGraphPng": frozen["frozenGraphPng"],
            "frozenGraphMeans": frozen["frozenGraphMeans"],
        }

    def publish_and_refresh_doc(self) -> dict:
        return self._publish_refresh_doc()

    def edit_b4(self, value) -> dict:
        text = str(value)
        edit = self.grid.edit_cell("B4", text)
        if not edit.get("ok"):
            raise ValueError("grid edit B4 failed: " + str(edit))
        prism_edit = self.prism.set_cell("B", 4, text)
        if not prism_edit.get("ok") or prism_edit.get("analysisStatus") != "succeeded":
            raise ValueError("prism edit failed: " + str(prism_edit))
        link_info = self._link_submit("s1-edit-%s" % text)
        doc_info = self._publish_refresh_doc()
        drafts = self.persist_drafts()
        return {"gridEdit": {"ok": edit.get("ok"), "changedRange": edit.get("changedRange"),
                             "nextRev": edit.get("nextRev"),
                             "linked": edit.get("linked")},
                "prismEdit": {"documentVersion": prism_edit.get("documentVersion"),
                              "analysisStatus": prism_edit.get("analysisStatus")},
                "link": link_info, "doc": doc_info, "drafts": drafts}

    def undo(self) -> dict:
        grid_res = self.grid.undo()
        if not grid_res.get("ok"):
            raise ValueError("grid undo failed: " + str(grid_res))
        prism_res = self.prism.undo()
        if not prism_res.get("ok") or prism_res.get("analysisStatus") != "succeeded":
            raise ValueError("prism undo failed: " + str(prism_res))
        link_info = self._link_submit("s1-undo")
        doc_info = self._publish_refresh_doc()
        drafts = self.persist_drafts()
        return {"gridUndo": {"ok": grid_res.get("ok"), "nextRev": grid_res.get("nextRev")},
                "prismUndo": {"documentVersion": prism_res.get("documentVersion"),
                              "analysisStatus": prism_res.get("analysisStatus")},
                "link": link_info, "doc": doc_info, "drafts": drafts}

    def redo(self) -> dict:
        grid_res = self.grid.redo()
        if not grid_res.get("ok"):
            raise ValueError("grid redo failed: " + str(grid_res))
        prism_res = self.prism.redo()
        if not prism_res.get("ok") or prism_res.get("analysisStatus") != "succeeded":
            raise ValueError("prism redo failed: " + str(prism_res))
        link_info = self._link_submit("s1-redo")
        doc_info = self._publish_refresh_doc()
        drafts = self.persist_drafts()
        return {"gridRedo": {"ok": grid_res.get("ok"), "nextRev": grid_res.get("nextRev")},
                "prismRedo": {"documentVersion": prism_res.get("documentVersion"),
                              "analysisStatus": prism_res.get("analysisStatus")},
                "link": link_info, "doc": doc_info, "drafts": drafts}

    # ---------------- export / confirm / store / reopen ----------------
    def export_final(self) -> dict:
        grid_export = serialize_xlsx(self.grid.snapshot(), "xlsx")
        doc_export = export_document(self.doc)
        if not grid_export.get("ok") or not doc_export.get("ok"):
            raise ValueError("final export failed")
        return {"grid_export": grid_export, "doc_export": doc_export,
                "grid_bytes": grid_export["bytes"], "doc_bytes": doc_export["bytes"],
                "grid_sha256": grid_export["sha256"], "doc_sha256": doc_export["sha256"]}

    def impact_plan(self, final=None) -> dict:
        final = final or self.export_final()
        selected = []
        for key, export_key in (("grid_main", "grid_export"), ("doc_main", "doc_export")):
            rel = FILE_RELS[key]
            cur = self.manager.read_snapshot(rel)["snapshot"]
            new_fp = "sha256:" + final[export_key]["sha256"]
            selected.append({
                "target": rel, "kind": export_key.split("_")[0],
                "baseFingerprint": self.base_fingerprints[key],
                "currentFingerprint": cur["fingerprint"],
                "newFingerprint": new_fp,
                "changesContent": new_fp != cur["fingerprint"],
                "currentMatchesBase": cur["fingerprint"] == self.base_fingerprints[key],
            })
        dyn = self.doc.locate_field(self.doc_refs["dynamicFieldId"])
        frz = self.doc.locate_field(self.doc_refs["frozenFieldId"])
        imgs = {g["blockId"]: g for g in self.doc.graph_images()}
        exclusions = [
            {"target": FILE_RELS["grid_distractor"], "reason": "same-name distractor not selected"},
            {"target": FILE_RELS["doc_distractor"], "reason": "same-name distractor not selected"},
            {"target": "sandbox/", "reason": "STORE draft/revision sandbox only, not original file"},
            {"target": "frozen copies", "reason": "frozen field/graph/link/prism copies not rewritten"},
        ]
        return {
            "selected": selected,
            "affected": {
                "dynamicFieldId": self.doc_refs["dynamicFieldId"],
                "dynamicFieldVersion": dyn.get("bindingVersion"),
                "dynamicFieldDisplay": dyn.get("display"),
                "dynamicGraphId": self.doc_refs["dynamicGraphId"],
                "dynamicGraphVersion": imgs[self.doc_refs["dynamicGraphId"]].get("bindingVersion"),
                "prismResultVersion": self.prism.result_public().get("resultVersion"),
                "linkNodeVersion": self.link_engine.node_state(SOURCE_ID).get("value", {}).get("resultVersion"),
                "draftRound": self._draft_round,
            },
            "frozen": {
                "frozenFieldVersion": frz.get("bindingVersion"),
                "frozenFieldDisplay": frz.get("display"),
                "frozenGraphVersion": imgs[self.doc_refs["frozenGraphId"]].get("bindingVersion"),
                "frozenLinkVersion": self.link_engine.node_state(LINK_FROZEN_ID).get("value", {}).get("resultVersion"),
                "frozenPrismVersion": self.prism.get_frozen(0).get("frozen", {}).get("result", {}).get("resultVersion"),
            },
            "excluded": exclusions,
        }

    def confirm_write(self, idempotency_key, final=None, crash_at=None, crash_cb=None,
                      hooks=None, coordinator=None) -> dict:
        final = final or self.export_final()
        items = []
        for key, bytes_key in (("grid_main", "grid_bytes"), ("doc_main", "doc_bytes")):
            items.append({"path": FILE_RELS[key], "data": final[bytes_key],
                          "expected_fingerprint": self.base_fingerprints[key]})
        mgr = FileTransactionManager(self.root)
        return mgr.commit_batch(items, idempotency_key=idempotency_key,
                                crash_at=crash_at, crash_cb=crash_cb,
                                hooks=hooks, coordinator=coordinator)

    def commit_final_revisions(self) -> dict:
        receipts = {}
        for name, sess, key in (
            ("grid", self.grid, "s1-final-grid-v1"),
            ("prism", self.prism, "s1-final-prism-v1"),
            ("doc", self.doc, "s1-final-doc-v1"),
        ):
            first = sess.commit_to_store(key)
            if not first.get("ok"):
                raise ValueError("store commit failed for %s: %s" % (name, first))
            replay = sess.commit_to_store(key)
            receipts[name] = {
                "committedRevision": first.get("committedRevision"),
                "previousRevision": first.get("previousRevision"),
                "transactionId": first.get("transactionId"),
                "contentHash": first.get("contentHash"),
                "idempotentReplay": replay.get("idempotentReplay"),
                "replayRevision": replay.get("committedRevision"),
                "replaySameRevision": replay.get("committedRevision") == first.get("committedRevision"),
            }
        return receipts

    def close_and_reopen(self) -> dict:
        disposed = {}
        for name, sess in (("grid", self.grid), ("prism", self.prism), ("doc", self.doc),
                           ("grid_distractor", self.grid_distractor)):
            res = self.store.dispose_session(sess.store_session_id, reason="close")
            if not res.get("ok"):
                raise ValueError("dispose failed for %s: %s" % (name, res))
            disposed[name] = {"sessionId": sess.store_session_id, "disposed": True}
        # verify disposed session refuses further draft edits with reconnect action
        disposed_draft = self.grid.persist_draft(command_id="after-dispose")
        new_store = ProjectStore(self.root / "sandbox", clock=self.clock)
        r_grid = GridSession.open_from_store(
            new_store, MAIN_GRID_ASSET, workbook_id="grid-s1-reopen",
            display_name="G1.xlsx", session_id="grid-s1-reopen")
        r_prism = PrismSession.open_from_store(
            new_store, PRISM_ASSET, stats_engine=StatsEngine(),
            session_id="prism-s1-reopen", title="S1 Prism")
        r_doc = DocumentSession.open_from_store(
            new_store, MAIN_DOC_ASSET, session_id="doc-s1-reopen",
            title="实验档案工作站 S1 合成报告")
        return {"store": new_store, "grid": r_grid, "prism": r_prism, "doc": r_doc,
                "refs": find_doc_refs(r_doc), "disposed": disposed,
                "disposedDraftError": disposed_draft.get("error", {})}

    def validate_reopened(self, reopened: dict) -> dict:
        r_grid = reopened["grid"]
        r_prism = reopened["prism"]
        r_doc = reopened["doc"]
        refs = reopened["refs"]
        new_store = reopened["store"]
        pr = r_prism.result_public()
        pv = pr.get("values", {}) if pr.get("ok") else {}
        dyn = r_doc.field_display(refs["dynamicFieldId"])
        dyn_loc = r_doc.locate_field(refs["dynamicFieldId"]).get("locate", {})
        frz = r_doc.field_display(refs["frozenFieldId"])
        frz_loc = r_doc.locate_field(refs["frozenFieldId"]).get("locate", {})
        imgs = {g["blockId"]: g for g in r_doc.graph_images()}
        dyn_graph = imgs[refs["dynamicGraphId"]]
        frz_graph = imgs[refs["frozenGraphId"]]
        loc_results = []
        for ref in list(dyn_loc.get("sourceRefs") or []) + list(frz_loc.get("sourceRefs") or []):
            loc_results.append(resolve_locator(r_grid, ref))
        rev1 = new_store.get_revision(PRISM_ASSET, "r1")
        r1_sess = PrismSession.from_snapshot(json.loads(rev1.get("content", "{}")),
                                             stats_engine=StatsEngine(),
                                             session_id="prism-r1-reconstruct")
        r1_digest = r1_sess.input_digest()
        r1_p = r1_sess.result_public().get("values", {}).get("pValue")
        frozen_link = self.link_engine.node_state(LINK_FROZEN_ID).get("value", {})
        current_revs = {}
        for name, aid in (("grid", MAIN_GRID_ASSET), ("prism", PRISM_ASSET),
                          ("doc", MAIN_DOC_ASSET)):
            current_revs[name] = new_store.get_asset(aid).get("currentRevision")
        dynamic_digest_ok = (dyn.get("inputDigest") == r_prism.input_digest()
                             == pr.get("inputDigest"))
        dynamic_version_ok = (dyn.get("bindingVersion") == pr.get("resultVersion")
                              == dyn_loc.get("inputVersion"))
        frozen_digest_ok = (frz.get("inputDigest") == r1_digest
                            and frz_loc.get("inputDigest") == r1_digest)
        frozen_version_ok = (frz.get("bindingVersion") == "r1"
                             and frz_loc.get("inputVersion") == "r1")
        locators_ok = all(x.get("ok") for x in loc_results) and len(loc_results) >= 4
        refs_match = (dyn_loc.get("sourceRefs") == ["Raw!B2:B4", "Raw!C2:C4"]
                      and frz_loc.get("sourceRefs") == ["Raw!B2:B4", "Raw!C2:C4"])
        source_registry_ok = (dyn.get("ok") and frz.get("ok")
                              and dyn.get("binding") is not None)
        # DocumentSession field_display omits binding; use fields dict for source registry.
        dyn_raw = r_doc.fields[refs["dynamicFieldId"]]
        frz_raw = r_doc.fields[refs["frozenFieldId"]]
        source_registry_ok = (dyn_raw.get("sourceId") in r_doc.sources
                              and frz_raw.get("sourceId") in r_doc.sources)
        params_ok = (dyn_loc.get("method") == "ttest_independent_two_sample"
                     and dyn_loc.get("parameters", {}).get("equal_variance") is True
                     and dyn_loc.get("parameters", {}).get("alternative") == "two-sided"
                     and dyn_loc.get("parameters", {}).get("alpha") == 0.05)
        dyn_means = [round(s["mean"], 6) for s in dyn_graph.get("series", [])]
        frz_means = [round(s["mean"], 6) for s in frz_graph.get("series", [])]
        frz_prism = r_prism.get_frozen(0).get("frozen", {}) if r_prism.get_frozen(0).get("ok") else {}
        checks = {
            "reopenedGridB4": r_grid.cell_value("B4", "Raw"),
            "reopenedGridSnapshotMatches": r_grid.snapshot() == self.grid.snapshot(),
            "prismOk": bool(pr.get("ok")),
            "prismPValue": pv.get("pValue"),
            "prismResultVersion": pr.get("resultVersion"),
            "prismMeans": [pv.get("mean1"), pv.get("mean2")],
            "prismDf": pv.get("df"),
            "paramsOk": params_ok,
            "dynamicFieldDisplay": dyn.get("display"),
            "dynamicFieldVersion": dyn.get("bindingVersion"),
            "dynamicFieldDigest": dyn.get("inputDigest"),
            "dynamicFieldStale": dyn.get("stale"),
            "dynamicDigestOk": dynamic_digest_ok,
            "dynamicVersionOk": dynamic_version_ok,
            "dynamicLocator": dyn_loc,
            "frozenFieldDisplay": frz.get("display"),
            "frozenFieldVersion": frz.get("bindingVersion"),
            "frozenFieldDigest": frz.get("inputDigest"),
            "frozenFieldValue": frz.get("value"),
            "frozenDigestOk": frozen_digest_ok,
            "frozenVersionOk": frozen_version_ok,
            "frozenLocator": frz_loc,
            "r1PrismDigest": r1_digest,
            "r1PrismPValue": r1_p,
            "frozenPrismPValue": frz_prism.get("result", {}).get("values", {}).get("pValue"),
            "frozenPrismVersion": frz_prism.get("result", {}).get("resultVersion"),
            "frozenLinkPValue": frozen_link.get("pValue"),
            "frozenLinkDigest": frozen_link.get("inputDigest"),
            "frozenLinkMatches": (close(frozen_link.get("pValue"), frz.get("value"))
                                  and frozen_link.get("inputDigest") == r1_digest),
            "locatorsAllResolved": locators_ok,
            "locatorResults": loc_results,
            "sourceRefsMatch": refs_match,
            "sourceRegistryOk": source_registry_ok,
            "dynamicGraphVersion": dyn_graph.get("bindingVersion"),
            "dynamicGraphStale": dyn_graph.get("stale"),
            "dynamicGraphMeans": dyn_means,
            "dynamicGraphPng": dyn_graph.get("pngSha256"),
            "frozenGraphVersion": frz_graph.get("bindingVersion"),
            "frozenGraphMeans": frz_means,
            "frozenGraphPng": frz_graph.get("pngSha256"),
            "graphsDiffer": dyn_graph.get("pngSha256") != frz_graph.get("pngSha256"),
            "currentStoreRevisions": current_revs,
            "storeLogTypesTail": self.store_log_types()[-6:],
            "originalWriteEnabled": new_store.ORIGINAL_WRITE_ENABLED,
            "globalOriginalWriteEnabled": GLOBAL_ORIGINAL_WRITE_ENABLED,
            "disposedDraftErrorCode": reopened.get("disposedDraftError", {}).get("code"),
            "disposedDraftActions": reopened.get("disposedDraftError", {}).get("actions"),
        }
        return checks
