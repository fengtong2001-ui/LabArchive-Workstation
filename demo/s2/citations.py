"""DEMO-02 S4 citation-paragraph composition over MOD-J + MOD-F public interfaces.

Runs a synthetic literature import -> duplicate merge/undo/redo -> page-locator
citations -> numeric/author-year switch -> bidirectional location -> snapshot
reopen path for both endnote and zotero reference profiles.  No MOD-J/MOD-F
implementation or assertion is modified.
"""
from __future__ import annotations

import copy
import hashlib
from pathlib import Path

from editors.document import DocumentSession
from editors.references import CitationPort, ReferenceSession

RIS_TEXT = """TY  - JOUR
AU  - Smith, Alice
AU  - 张三
TI  - WB band densitometry in synthetic gels
JO  - Journal of Synthetic Imaging
PY  - 2020
VL  - 12
IS  - 3
SP  - 10
EP  - 20
DO  - 10.1000/demo02.wb.2020.001
SN  - 2345-6789
AB  - RIS abstract: synthetic WB band measurement in a controlled gel.
KW  - densitometry
KW  - synthetic-WB
ER  - 
TY  - JOUR
AU  - 李娜
AU  - 王小明
TI  - 灰度条带测量的可复现流程
JO  - 合成实验方法
PY  - 2021
VL  - 3
IS  - 1
SP  - 5
EP  - 9
DO  - 10.1000/demo02.cn.2021.002
UR  - https://example.invalid/demo02/cn-2021
KW  - 灰度
ER  - 
"""

BIBTEX_TEXT = """@article{smith2020duplicate,
  author = {Smith, Alice and 张三},
  title = {WB band densitometry in synthetic gels},
  journal = {Journal of Synthetic Imaging},
  year = {2020},
  volume = {12},
  number = {3},
  pages = {10--20},
  doi = {10.1000/demo02.wb.2020.001},
  pmid = {90000002},
  isbn = {978-0-0000-0002-1},
  abstract = {BibTeX duplicate with extra abstract, PMID and ISBN for merge fill.}
}

@article{smith2020calibration,
  author = {Smith, Alice and Doe, Jane},
  title = {Band intensity calibration in synthetic blots},
  journal = {Journal of Synthetic Imaging},
  year = {2020},
  volume = {12},
  number = {4},
  pages = {30--38},
  doi = {10.1000/demo02.wb.2020.004}
}
"""

PROFILE_IDS = ("endnote", "zotero")


class S4CitationWorkflow:
    def __init__(self, profile, workdir):
        if profile not in PROFILE_IDS:
            raise ValueError("profile must be one of %s" % (PROFILE_IDS,))
        self.profile = profile
        self.base = Path(workdir)
        self.base.mkdir(parents=True, exist_ok=True)
        self.library = ReferenceSession("refs-s2-" + profile, profile=profile,
                                        library_id="lib-s2-" + profile)
        self.document = None
        self.port = None
        self.blocks = {}
        self.cids = {}
        self.reopened_library = None
        self.reopened_document = None
        self.reopened_port = None
        self.reopen_cids = {}
        self.attachment_file = None

    @staticmethod
    def _require(res, context):
        if not isinstance(res, dict) or not res.get("ok"):
            raise ValueError("%s failed: %s" % (context, res))
        return res

    def _doc_parts(self):
        snap = self.document.to_snapshot()
        blocks = snap.get("blocks") or []
        return {
            "blocks": copy.deepcopy(blocks),
            "comments": copy.deepcopy(snap.get("comments") or []),
            "header": copy.deepcopy(snap.get("header")),
            "paragraphTexts": self.document.paragraph_texts(),
        }

    @staticmethod
    def _without_blocks(parts, block_ids):
        ids = set(block_ids)
        return {
            "blocks": [b for b in parts["blocks"] if b.get("id") not in ids],
            "comments": parts["comments"], "header": parts["header"],
        }

    def _citation_ids(self, port=None):
        p = port or self.port
        return [c["citationId"] for c in p.citations()]

    def _display_map(self, port=None):
        p = port or self.port
        return {c["citationId"]: c.get("displayText") for c in p.citations()}

    def _anchor_blocks(self, port=None):
        p = port or self.port
        return [a.get("blockId") for a in p.citations()]

    def _entry_summary(self, lib, entry_id):
        res = lib.get_entry(entry_id)
        if not res.get("ok"):
            return None
        e = res["entry"]
        return {"entryId": e.get("entryId"), "title": e.get("title"),
                "year": e.get("year"),
                "authors": [a.get("family") or a.get("literal")
                            for a in e.get("authors") or []],
                "identifiers": copy.deepcopy(e.get("identifiers")),
                "abstract": e.get("abstract"), "tags": list(e.get("tags") or []),
                "source": copy.deepcopy(e.get("source"))}

    def _locate_summary(self, loc):
        if not loc.get("ok"):
            return {"ok": False, "error": copy.deepcopy(loc.get("error"))}
        out = {"ok": True}
        for key in ("citationId", "blockId", "entryId", "resolvedEntryId", "redirected",
                    "aliasChain", "page", "pageLabel", "position", "number", "displayText",
                    "suffix", "yearLabel", "resolvedId", "requestedId"):
            if key in loc:
                out[key] = copy.deepcopy(loc[key])
        out["attachments"] = [
            {"attachmentId": a.get("attachmentId"), "entryId": a.get("entryId"),
             "kind": a.get("kind"), "label": a.get("label"), "filename": a.get("filename"),
             "sandboxRef": a.get("sandboxRef"), "sha256": a.get("sha256"),
             "mergedFromEntryId": a.get("mergedFromEntryId")}
            for a in loc.get("attachments") or []
        ]
        out["citations"] = [
            {"citationId": c.get("citationId"), "entryId": c.get("entryId"),
             "resolvedEntryId": c.get("resolvedEntryId"), "page": c.get("page"),
             "displayText": c.get("displayText"), "blockId": c.get("blockId")}
            for c in loc.get("citations") or []
        ]
        bib = loc.get("bibliographyItem")
        out["bibliographyItem"] = ({"entryId": bib.get("entryId"), "text": bib.get("text"),
                                    "number": bib.get("number"), "position": bib.get("position")}
                                   if isinstance(bib, dict) else None)
        out["entry"] = ({"entryId": loc["entry"].get("entryId"),
                         "title": loc["entry"].get("title"),
                         "year": loc["entry"].get("year")}
                        if isinstance(loc.get("entry"), dict) else None)
        out["collectionIds"] = list(loc.get("collectionIds") or [])
        out["tags"] = list(loc.get("tags") or [])
        out["bibliographyCount"] = len(loc.get("bibliography") or [])
        return out

    def run_core(self):
        library = self.library
        ris = self._require(library.import_ris(RIS_TEXT, source_name="s4-ris.ris"),
                            "RIS import")
        bib = self._require(library.import_bibtex(BIBTEX_TEXT, source_name="s4-refs.bib",
                                                 on_duplicate="import"),
                            "BibTeX import")
        bib_duplicates = copy.deepcopy(bib.get("duplicates") or [])
        found = self._require(library.find_duplicates(), "find duplicates")
        if found.get("count") != 1:
            raise ValueError("expected one duplicate group, got %s" % (found,))
        group = found["groups"][0]
        if set(group.get("entryIds") or []) != {"ref-0001", "ref-0003"}:
            raise ValueError("unexpected duplicate group %s" % (group,))

        col = self._require(library.create_collection("S2 WB 引文"), "create collection")
        col_id = col["collectionId"]
        for entry_id in ("ref-0001", "ref-0002", "ref-0003", "ref-0004"):
            self._require(library.add_to_collection(col_id, entry_id), "collection add")
        self._require(library.add_tag("ref-0001", "synthetic-WB"), "tag primary")
        self._require(library.add_tag("ref-0003", "duplicate-copy"), "tag duplicate")
        self._require(library.add_tag("ref-0002", "中文文献"), "tag chinese")

        att_dir = self.base / ("s4-" + self.profile) / "sandbox" / "attachments"
        att_dir.mkdir(parents=True, exist_ok=True)
        self.attachment_file = att_dir / "duplicate-extra.png"
        self.attachment_file.write_bytes(b"synthetic duplicate attachment " + self.profile.encode())
        att_sha = hashlib.sha256(self.attachment_file.read_bytes()).hexdigest()
        a1 = self._require(library.add_attachment(
            "ref-0001", kind="metadata", label="primary-supplement.pdf",
            filename="primary-supplement.pdf", mediaType="application/pdf",
            sizeBytes=321, sha256="a" * 64), "attachment primary")
        a3 = self._require(library.add_attachment(
            "ref-0003", kind="sandbox-ref", label="duplicate-extra.png",
            filename="duplicate-extra.png",
            sandboxRef="sandbox/attachments/duplicate-extra.png",
            mediaType="image/png", sizeBytes=self.attachment_file.stat().st_size,
            sha256=att_sha), "attachment duplicate sandbox")
        a2 = self._require(library.add_attachment(
            "ref-0002", kind="metadata", label="cn-methods.txt",
            filename="cn-methods.txt", mediaType="text/plain",
            sizeBytes=128, sha256="c" * 64), "attachment ref-0002")
        a4 = self._require(library.add_attachment(
            "ref-0004", kind="metadata", label="calibration-note.pdf",
            filename="calibration-note.pdf", mediaType="application/pdf",
            sizeBytes=99, sha256="d" * 64), "attachment ref-0004")

        doc = DocumentSession("doc-s4-" + self.profile,
                              document_id="doc-s4-" + self.profile,
                              title="S4 引文段合成报告")
        doc.set_header("S4 引文段合成报告 · 页眉", "Header")
        p_title = doc.insert_paragraph("S4 引文段：WB 测量与样式切换", "Title")["result"]["blockId"]
        p_intro = doc.insert_paragraph(
            "引言：本段为合成引文段示例，不含真实研究内容。", "Normal")["result"]["blockId"]
        p_methods = doc.insert_paragraph(
            "方法：批量导入 RIS/BibTeX，合并重复条目并插入带页码引文。",
            "Normal", bookmark="methods")["result"]["blockId"]
        p_results = doc.insert_paragraph(
            "结果：同一正文引文可双向追溯到条目、附件与书目。", "Normal")["result"]["blockId"]
        self._require(doc.add_comment(p_intro, "引文样式切换不得修改本批注与正文。",
                                      "审阅者", "R"), "comment intro")
        self._require(doc.add_comment(p_methods, "合并后旧引文应重定向且可撤销。",
                                      "作者", "A"), "comment methods")
        self.document = doc
        self.blocks = {"p_title": p_title, "p_intro": p_intro,
                       "p_methods": p_methods, "p_results": p_results}
        initial_parts = self._doc_parts()

        port = CitationPort(library, doc, session_id="port-s4-" + self.profile)
        self.port = port
        default_style = port.style
        other_style = "author-year" if default_style == "numeric" else "numeric"
        c3 = self._require(port.insert_citation("ref-0003", page="20", after_block_id=p_intro),
                           "insert c3")
        c1 = self._require(port.insert_citation("ref-0001", page="10-12", after_block_id=p_methods),
                           "insert c1")
        c2 = self._require(port.insert_citation("ref-0002", page="5", after_block_id=p_results),
                           "insert c2")
        c4 = self._require(port.insert_citation(
            "ref-0004", page="3", after_block_id=c2["anchor"]["blockId"]), "insert c4")
        self.cids = {"c1": c1["anchor"]["citationId"], "c2": c2["anchor"]["citationId"],
                     "c3": c3["anchor"]["citationId"], "c4": c4["anchor"]["citationId"]}
        order_before_merge = [c["citationId"] for c in port.citations()]
        displays_before_merge = self._display_map()
        bib_before_merge = port.bibliography_texts()
        positions_before_merge = {a["citationId"]: a["position"] for a in port.citations()}
        merged_ports_before = {
            "locate_c3": self._locate_summary(port.locate_citation(self.cids["c3"])),
            "locate_entry_ref3": self._locate_summary(port.locate_entry("ref-0003")),
        }

        # duplicate merge -> old citation redirection; undo -> exact restore; redo -> apply again
        merge = self._require(library.merge_entries("ref-0001", "ref-0003"), "merge duplicate")
        merge_result = copy.deepcopy(merge.get("result") or merge)
        refresh_merged = self._require(port.refresh_citations(), "refresh after merge")
        displays_merged = self._display_map()
        bib_merged = port.bibliography_texts()
        loc_c3_merged = self._locate_summary(port.locate_citation(self.cids["c3"]))
        loc_c1_merged = self._locate_summary(port.locate_citation(self.cids["c1"]))
        loc_entry_ref3_merged = self._locate_summary(port.locate_entry("ref-0003"))
        loc_entry_ref1_merged = self._locate_summary(port.locate_entry("ref-0001"))
        merged_active_entries = sorted(e["entryId"] for e in library.list_entries())
        merged_entry_primary = self._entry_summary(library, "ref-0001")
        merged_attachments_primary = copy.deepcopy(library.attachments_for("ref-0001"))

        undo_res = self._require(library.undo(), "undo merge")
        refresh_undo = self._require(port.refresh_citations(), "refresh after undo merge")
        displays_undo = self._display_map()
        bib_undo = port.bibliography_texts()
        undo_active_entries = sorted(e["entryId"] for e in library.list_entries())
        undo_aliases = copy.deepcopy(library.aliases)
        undo_loc_c3 = self._locate_summary(port.locate_citation(self.cids["c3"]))

        redo_res = self._require(library.redo(), "redo merge")
        refresh_redo = self._require(port.refresh_citations(), "refresh after redo merge")
        displays_redo = self._display_map()
        bib_redo = port.bibliography_texts()
        redo_active_entries = sorted(e["entryId"] for e in library.list_entries())
        redo_aliases = copy.deepcopy(library.aliases)
        redo_loc_c3 = self._locate_summary(port.locate_citation(self.cids["c3"]))

        # style switch isolation: library snapshot, prose/comments/header unchanged;
        # only citation display paragraphs/bibliography change.
        lib_before_style = copy.deepcopy(library.to_snapshot())
        parts_before_style = self._doc_parts()
        citation_ids_before = self._anchor_blocks()
        displays_before_style = self._display_map()
        bib_before_style = port.bibliography_texts()
        order_paragraphs_before_style = [p["id"] for p in doc.paragraph_order()]

        sw = self._require(port.set_citation_style(other_style), "switch style")
        parts_after_style = self._doc_parts()
        citation_ids_after = self._anchor_blocks()
        displays_after_style = self._display_map()
        bib_after_style = port.bibliography_texts()
        lib_after_style = copy.deepcopy(library.to_snapshot())
        prose_after_removing_citations = self._without_blocks(
            parts_after_style, set(citation_ids_before) | set(citation_ids_after))
        prose_before_removing_citations = self._without_blocks(
            parts_before_style, set(citation_ids_before))

        sw_back = self._require(port.set_citation_style(default_style), "switch style back")
        parts_after_back = self._doc_parts()
        citation_ids_back = self._anchor_blocks()
        displays_after_back = self._display_map()
        bib_after_back = port.bibliography_texts()
        lib_after_back = copy.deepcopy(library.to_snapshot())
        prose_after_back_removing = self._without_blocks(
            parts_after_back, set(citation_ids_before) | set(citation_ids_after)
            | set(citation_ids_back))

        # snapshot reopen: MOD-F document + MOD-J library + citation port
        lib_final_snapshot = copy.deepcopy(library.to_snapshot())
        doc_final_snapshot = copy.deepcopy(doc.to_snapshot())
        port_final_snapshot = copy.deepcopy(port.snapshot())
        final_displays = self._display_map()
        final_bib = port.bibliography_texts()
        final_parts = self._doc_parts()
        final_citation_ids = self._anchor_blocks()

        re_doc = DocumentSession.from_snapshot(doc_final_snapshot,
                                               session_id="doc-s4-reopen-" + self.profile)
        re_lib = ReferenceSession.from_snapshot(lib_final_snapshot,
                                                session_id="refs-s4-reopen-" + self.profile)
        re_port = CitationPort.from_snapshot(re_lib, re_doc, copy.deepcopy(port_final_snapshot),
                                             session_id="port-s4-reopen-" + self.profile)
        self.reopened_library = re_lib
        self.reopened_document = re_doc
        self.reopened_port = re_port
        self.reopen_cids = {k: v for k, v in self.cids.items()}
        re_displays = self._display_map(re_port)
        re_bib = re_port.bibliography_texts()
        re_cids = self._citation_ids(re_port)
        re_doc_snapshot_initial = copy.deepcopy(re_doc.to_snapshot())
        re_order_ids = [p["id"] for p in re_doc.paragraph_order()]
        re_parts = {"blocks": copy.deepcopy(re_doc_snapshot_initial.get("blocks") or []),
                    "comments": copy.deepcopy(re_doc_snapshot_initial.get("comments") or []),
                    "header": copy.deepcopy(re_doc_snapshot_initial.get("header"))}
        re_anchor_blocks_initial = self._anchor_blocks(re_port)
        re_locate_c3 = self._locate_summary(re_port.locate_citation(self.cids["c3"]))
        re_locate_entry3 = self._locate_summary(re_port.locate_entry("ref-0003"))
        re_locate_entry1 = self._locate_summary(re_port.locate_entry("ref-0001"))
        re_locate_entry2 = self._locate_summary(re_port.locate_entry("ref-0002"))
        re_lib_snapshot_before_style = copy.deepcopy(re_lib.to_snapshot())
        re_style_switch = self._require(re_port.set_citation_style(other_style),
                                        "reopen switch style")
        re_displays_after_switch = self._display_map(re_port)
        re_bib_after_switch = re_port.bibliography_texts()
        re_lib_snapshot_after_style = copy.deepcopy(re_lib.to_snapshot())
        re_style_back = self._require(re_port.set_citation_style(default_style),
                                      "reopen switch style back")

        library_final_snapshot = copy.deepcopy(library.to_snapshot())
        doc_final_after_reopen_switches = copy.deepcopy(doc.to_snapshot())
        final_prose_only = self._without_blocks(final_parts, set(final_citation_ids))
        re_parts_only = self._without_blocks(
            {"blocks": re_parts["blocks"], "comments": re_parts["comments"],
             "header": re_parts["header"]}, set(re_anchor_blocks_initial))
        re_lib_content = copy.deepcopy(re_lib.to_snapshot())
        re_lib_content.pop("sessionId", None)
        lib_final_content = copy.deepcopy(lib_final_snapshot)
        lib_final_content.pop("sessionId", None)
        re_doc_content = copy.deepcopy(re_doc_snapshot_initial)
        re_doc_content.pop("sessionId", None)
        doc_final_content = copy.deepcopy(doc_final_snapshot)
        doc_final_content.pop("sessionId", None)
        result = {
            "profile": self.profile, "defaultStyle": default_style,
            "otherStyle": other_style,
            "imports": {
                "ris": {"ok": bool(ris.get("ok")), "counts": copy.deepcopy(ris.get("counts")),
                        "importedEntryIds": list(ris.get("importedEntryIds") or []),
                        "duplicates": copy.deepcopy(ris.get("duplicates") or []),
                        "invalid": copy.deepcopy(ris.get("invalid") or [])},
                "bibtex": {"ok": bool(bib.get("ok")), "counts": copy.deepcopy(bib.get("counts")),
                           "importedEntryIds": list(bib.get("importedEntryIds") or []),
                           "duplicates": bib_duplicates,
                           "invalid": copy.deepcopy(bib.get("invalid") or [])},
                "findDuplicates": copy.deepcopy(found),
                "entriesAfterImport": {eid: self._entry_summary(library, eid)
                                       for eid in ("ref-0001", "ref-0002", "ref-0004")},
            },
            "attachmentsInitial": {"primary": copy.deepcopy(a1.get("attachment")),
                                   "duplicate": copy.deepcopy(a3.get("attachment")),
                                   "ref2": copy.deepcopy(a2.get("attachment")),
                                   "ref4": copy.deepcopy(a4.get("attachment"))},
            "citationsBeforeMerge": {
                "order": order_before_merge, "displays": displays_before_merge,
                "bibliography": bib_before_merge, "positions": positions_before_merge,
                "locateC3": merged_ports_before["locate_c3"],
                "locateEntryRef3": merged_ports_before["locate_entry_ref3"],
            },
            "mergeUndoRedo": {
                "mergeResult": {"primaryId": merge_result.get("primaryId"),
                                "duplicateId": merge_result.get("duplicateId"),
                                "alias": merge_result.get("alias"),
                                "filledFields": copy.deepcopy(merge_result.get("filledFields")),
                                "identifierConflicts": copy.deepcopy(
                                    merge_result.get("identifierConflicts")),
                                "movedAttachmentIds": copy.deepcopy(
                                    merge_result.get("movedAttachmentIds")),
                                "collectionsChanged": copy.deepcopy(
                                    merge_result.get("collectionsChanged")),
                                "attachmentsPrimary": merged_attachments_primary},
                "merged": {
                    "order": self._citation_ids(), "displays": displays_merged,
                    "bibliography": bib_merged, "activeEntries": merged_active_entries,
                    "aliases": copy.deepcopy(library.aliases),
                    "primaryEntry": merged_entry_primary,
                    "locateC3": loc_c3_merged, "locateC1": loc_c1_merged,
                    "locateEntryRef3": loc_entry_ref3_merged,
                    "locateEntryRef1": loc_entry_ref1_merged,
                    "refreshChangedIds": list(refresh_merged.get("changedCitationIds") or []),
                },
                "undo": {
                    "ok": bool(undo_res.get("ok")), "displays": displays_undo,
                    "bibliography": bib_undo, "activeEntries": undo_active_entries,
                    "aliases": undo_aliases,
                    "locateC3": undo_loc_c3,
                    "refreshChangedIds": list(refresh_undo.get("changedCitationIds") or []),
                },
                "redo": {
                    "ok": bool(redo_res.get("ok")), "displays": displays_redo,
                    "bibliography": bib_redo, "activeEntries": redo_active_entries,
                    "aliases": redo_aliases,
                    "locateC3": redo_loc_c3,
                    "refreshChangedIds": list(refresh_redo.get("changedCitationIds") or []),
                },
            },
            "styleSwitch": {
                "librarySnapshotEqualAfterSwitch": lib_after_style == lib_before_style,
                "librarySnapshotEqualAfterSwitchBack": lib_after_back == lib_before_style,
                "styleBefore": default_style,
                "styleAfter": port_style_after(sw),
                "styleBack": port_style_after(sw_back),
                "displaysBefore": displays_before_style,
                "displaysAfter": displays_after_style,
                "displaysAfterBack": displays_after_back,
                "bibliographyBefore": bib_before_style,
                "bibliographyAfter": bib_after_style,
                "bibliographyAfterBack": bib_after_back,
                "citationBlockIdsBefore": citation_ids_before,
                "citationBlockIdsAfter": citation_ids_after,
                "citationBlockIdsBack": citation_ids_back,
                "proseCommentsHeaderUnchanged": (
                    prose_after_removing_citations == prose_before_removing_citations
                    and prose_after_back_removing == prose_before_removing_citations),
                "blockCountBefore": len(parts_before_style["blocks"]),
                "blockCountAfter": len(parts_after_style["blocks"]),
                "blockCountBack": len(parts_after_back["blocks"]),
                "proseBlocksBefore": prose_before_removing_citations,
                "commentsBefore": initial_parts["comments"],
                "headerBefore": initial_parts["header"],
                "paragraphOrderBefore": order_paragraphs_before_style,
                "paragraphOrderAfter": [p["id"] for p in doc.paragraph_order()],
            },
            "snapshotReopen": {
                "libSnapshotEqual": re_lib_content == lib_final_content,
                "docSnapshotEqual": re_doc_content == doc_final_content,
                "libFinalSnapshot": lib_final_snapshot,
                "portFinalSnapshot": port_final_snapshot,
                "docProseCommentsHeaderEqual": re_parts_only == final_prose_only,
                "style": re_port.style,
                "citations": re_cids,
                "displays": re_displays,
                "bibliography": re_bib,
                "allCitationBlocksPresent": all(cid_block in re_order_ids
                                                for cid_block in re_anchor_blocks_initial),
                "locateC3": re_locate_c3,
                "locateEntryRef3": re_locate_entry3,
                "locateEntryRef1": re_locate_entry1,
                "locateEntryRef2": re_locate_entry2,
                "styleSwitchAfterReopenOk": bool(re_style_switch.get("ok")),
                "displaysAfterReopenSwitch": re_displays_after_switch,
                "bibliographyAfterReopenSwitch": re_bib_after_switch,
                "librarySnapshotEqualAfterReopenSwitch": (
                    re_lib_snapshot_before_style == re_lib_snapshot_after_style),
                "reopenStyleSwitchedBackOk": bool(re_style_back.get("ok")),
                "reopenDisplaysBack": self._display_map(re_port),
                "reopenBibliographyBack": re_port.bibliography_texts(),
                "originalLibrarySnapshotUnchangedByReopenSwitch": (
                    library.to_snapshot() == library_final_snapshot),
                "originalDocumentSnapshotUnchangedByReopenSwitch": (
                    doc.to_snapshot() == doc_final_after_reopen_switches),
            },
            "attachmentFileSha256": hashlib.sha256(self.attachment_file.read_bytes()).hexdigest(),
            "attachmentFileUnchanged": (
                hashlib.sha256(self.attachment_file.read_bytes()).hexdigest() == att_sha),
            "finalComputedState": {
                "librarySnapshot": library_final_snapshot,
                "docSnapshot": doc_final_after_reopen_switches,
                "portSnapshot": port.snapshot(),
                "finalDisplays": final_displays, "finalBibliography": final_bib,
                "finalCitationIds": final_citation_ids,
                "finalParts": final_parts,
            },
        }
        return result


def port_style_after(response):
    style = response.get("style")
    return style


__all__ = ["S4CitationWorkflow", "PROFILE_IDS", "RIS_TEXT", "BIBTEX_TEXT"]
