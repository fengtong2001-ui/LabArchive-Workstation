"""DEMO-03 S4 citation integration wrapper.

Runs the existing public S4 citation composition (demo.s2.citations over MOD-J
ReferenceSession/CitationPort and MOD-F DocumentSession) for the requested
reference profile and returns a compact, deterministic evidence summary without
modifying demo/s2, MOD-J or MOD-F.
"""
from __future__ import annotations

import copy

from demo.s2.citations import S4CitationWorkflow

PROFILE_IDS = ("endnote", "zotero")


def _locate_summary(loc):
    if not isinstance(loc, dict):
        return {"ok": False}
    out = {"ok": bool(loc.get("ok"))}
    for key in ("citationId", "blockId", "entryId", "resolvedEntryId", "redirected",
                "aliasChain", "page", "pageLabel", "position", "number",
                "displayText", "suffix", "yearLabel", "resolvedId", "requestedId"):
        if key in loc:
            out[key] = copy.deepcopy(loc[key])
    out["attachments"] = [
        {"attachmentId": a.get("attachmentId"), "entryId": a.get("entryId"),
         "kind": a.get("kind"), "label": a.get("label"),
         "filename": a.get("filename"), "sandboxRef": a.get("sandboxRef"),
         "sha256": a.get("sha256"),
         "mergedFromEntryId": a.get("mergedFromEntryId")}
        for a in (loc.get("attachments") or [])]
    bib = loc.get("bibliographyItem")
    out["bibliographyItem"] = (
        {"entryId": bib.get("entryId"), "number": bib.get("number"),
         "position": bib.get("position")}
        if isinstance(bib, dict) else None)
    entry = loc.get("entry")
    out["entry"] = ({"entryId": entry.get("entryId"),
                     "title": entry.get("title"), "year": entry.get("year")}
                    if isinstance(entry, dict) else None)
    out["citations"] = [{"citationId": c.get("citationId"),
                         "entryId": c.get("entryId"),
                         "resolvedEntryId": c.get("resolvedEntryId"),
                         "displayText": c.get("displayText")}
                        for c in (loc.get("citations") or [])]
    out["bibliographyCount"] = len(loc.get("bibliography") or [])
    return out


def _merge_state(state):
    return {
        "activeEntries": list(state.get("activeEntries") or []),
        "aliases": copy.deepcopy(state.get("aliases")),
        "displays": copy.deepcopy(state.get("displays")),
        "bibliography": copy.deepcopy(state.get("bibliography")),
        "locateC3": _locate_summary(state.get("locateC3")),
        "locateC1": _locate_summary(state.get("locateC1")),
        "locateEntryRef3": _locate_summary(state.get("locateEntryRef3")),
        "locateEntryRef1": _locate_summary(state.get("locateEntryRef1")),
        "refreshChangedIds": list(state.get("refreshChangedIds") or []),
    }


def run_s4_citations(profile, root):
    if profile not in PROFILE_IDS:
        raise ValueError("unsupported reference profile %r" % (profile,))
    result = S4CitationWorkflow(profile, root).run_core()
    mu = result["mergeUndoRedo"]
    mr = mu["mergeResult"]
    sw = result["styleSwitch"]
    sr = result["snapshotReopen"]
    summary = {
        "ok": True,
        "contractVersion": "1.0.0",
        "profile": result["profile"],
        "profileId": "demo03-s4-" + result["profile"],
        "defaultStyle": result["defaultStyle"],
        "otherStyle": result["otherStyle"],
        "imports": {
            "ris": copy.deepcopy(result["imports"]["ris"]),
            "bibtex": copy.deepcopy(result["imports"]["bibtex"]),
            "findDuplicates": copy.deepcopy(result["imports"]["findDuplicates"]),
            "entriesAfterImport": copy.deepcopy(result["imports"]["entriesAfterImport"]),
        },
        "citationsBeforeMerge": {
            "order": list(result["citationsBeforeMerge"]["order"]),
            "displays": copy.deepcopy(result["citationsBeforeMerge"]["displays"]),
            "bibliography": copy.deepcopy(result["citationsBeforeMerge"]["bibliography"]),
            "positions": copy.deepcopy(result["citationsBeforeMerge"]["positions"]),
            "locateC3": _locate_summary(result["citationsBeforeMerge"]["locateC3"]),
            "locateEntryRef3": _locate_summary(
                result["citationsBeforeMerge"]["locateEntryRef3"]),
        },
        "mergeUndoRedo": {
            "mergeResult": {
                "primaryId": mr.get("primaryId"),
                "duplicateId": mr.get("duplicateId"),
                "alias": copy.deepcopy(mr.get("alias")),
                "filledFields": list(mr.get("filledFields") or []),
                "identifierConflicts": copy.deepcopy(mr.get("identifierConflicts")),
                "movedAttachmentIds": list(mr.get("movedAttachmentIds") or []),
                "attachmentsPrimary": copy.deepcopy(mr.get("attachmentsPrimary")),
            },
            "merged": _merge_state(mu["merged"]),
            "undo": _merge_state(mu["undo"]),
            "redo": _merge_state(mu["redo"]),
        },
        "styleSwitch": {
            "librarySnapshotEqualAfterSwitch": sw["librarySnapshotEqualAfterSwitch"],
            "librarySnapshotEqualAfterSwitchBack": sw["librarySnapshotEqualAfterSwitchBack"],
            "styleBefore": sw["styleBefore"],
            "styleAfter": sw["styleAfter"],
            "styleBack": sw["styleBack"],
            "displaysBefore": copy.deepcopy(sw["displaysBefore"]),
            "displaysAfter": copy.deepcopy(sw["displaysAfter"]),
            "displaysAfterBack": copy.deepcopy(sw["displaysAfterBack"]),
            "bibliographyBefore": copy.deepcopy(sw["bibliographyBefore"]),
            "bibliographyAfter": copy.deepcopy(sw["bibliographyAfter"]),
            "bibliographyAfterBack": copy.deepcopy(sw["bibliographyAfterBack"]),
            "citationBlockIdsBefore": list(sw["citationBlockIdsBefore"]),
            "citationBlockIdsAfter": list(sw["citationBlockIdsAfter"]),
            "citationBlockIdsBack": list(sw["citationBlockIdsBack"]),
            "proseCommentsHeaderUnchanged": sw["proseCommentsHeaderUnchanged"],
            "blockCountBefore": sw["blockCountBefore"],
            "blockCountAfter": sw["blockCountAfter"],
            "blockCountBack": sw["blockCountBack"],
            "paragraphOrderBefore": list(sw["paragraphOrderBefore"]),
            "paragraphOrderAfter": list(sw["paragraphOrderAfter"]),
        },
        "snapshotReopen": {
            "libSnapshotEqual": sr["libSnapshotEqual"],
            "docSnapshotEqual": sr["docSnapshotEqual"],
            "docProseCommentsHeaderEqual": sr["docProseCommentsHeaderEqual"],
            "style": sr["style"],
            "citations": list(sr["citations"]),
            "displays": copy.deepcopy(sr["displays"]),
            "bibliography": copy.deepcopy(sr["bibliography"]),
            "allCitationBlocksPresent": sr["allCitationBlocksPresent"],
            "locateC3": _locate_summary(sr["locateC3"]),
            "locateEntryRef3": _locate_summary(sr["locateEntryRef3"]),
            "locateEntryRef1": _locate_summary(sr["locateEntryRef1"]),
            "locateEntryRef2": _locate_summary(sr["locateEntryRef2"]),
            "styleSwitchAfterReopenOk": sr["styleSwitchAfterReopenOk"],
            "displaysAfterReopenSwitch": copy.deepcopy(sr["displaysAfterReopenSwitch"]),
            "bibliographyAfterReopenSwitch": copy.deepcopy(
                sr["bibliographyAfterReopenSwitch"]),
            "librarySnapshotEqualAfterReopenSwitch":
                sr["librarySnapshotEqualAfterReopenSwitch"],
            "reopenStyleSwitchedBackOk": sr["reopenStyleSwitchedBackOk"],
            "reopenDisplaysBack": copy.deepcopy(sr["reopenDisplaysBack"]),
            "reopenBibliographyBack": copy.deepcopy(sr["reopenBibliographyBack"]),
            "originalLibrarySnapshotUnchangedByReopenSwitch":
                sr["originalLibrarySnapshotUnchangedByReopenSwitch"],
            "originalDocumentSnapshotUnchangedByReopenSwitch":
                sr["originalDocumentSnapshotUnchangedByReopenSwitch"],
        },
        "attachmentFileSha256": result["attachmentFileSha256"],
        "attachmentFileUnchanged": result["attachmentFileUnchanged"],
    }
    return summary
