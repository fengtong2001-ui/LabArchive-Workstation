"""Citation port between ReferenceSession and a document session (MOD-J, stdlib only).

MOD-F (DocumentSession) has no native citation field/anchor or text-range replace API.
This port is the explicit limited-degradation composition layer: it inserts citation
display paragraphs via DocumentSession.insert_paragraph / delete_block (public, undoable
document edits) and hosts the document-side citation anchor mapping.  It never imports
editor modules, never mutates entry metadata/attachments, and only reads/writes through
injected public ports.  Style changes reflow citation paragraphs and bibliography only.
"""
from __future__ import annotations

import copy

from .envelope import CONTRACT_VERSION, error_response, ok
from .styles import (STYLE_IDS, STYLE_SPECS, normalize_page_locator, render)

CITATION_PORT_SCHEMA = "references.citation_port.v1"


class CitationPort:
    def __init__(self, library, document, style=None, session_id="citation-session"):
        if library is None or document is None:
            raise ValueError("CitationPort requires library and document ports")
        self.library = library
        self.document = document
        self.session_id = session_id
        self.style = style or library.profile_info.get("defaultCitationStyle", "numeric")
        if self.style not in STYLE_IDS:
            raise ValueError("unknown citation style %r" % (self.style,))
        self.anchors = []
        self.anchor_counter = 0
        self.version_counter = 1
        self.port_version = "r1"
        self.bibliography = []
        self.last_render = None
        self.trace_seq = 0

    # ---------------- envelopes / helpers ----------------
    def _trace(self):
        self.trace_seq += 1
        return "citation-%04d" % self.trace_seq

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    def _new_citation_id(self, preferred=None):
        if preferred is not None:
            if not isinstance(preferred, str) or not preferred.strip():
                raise ValueError("citation_id must be a non-empty string")
            if any(a.get("citationId") == preferred for a in self.anchors):
                raise ValueError("duplicate citation_id %r" % (preferred,))
            return preferred
        while True:
            self.anchor_counter += 1
            candidate = "cit-%04d" % self.anchor_counter
            if not any(a.get("citationId") == candidate for a in self.anchors):
                return candidate

    @staticmethod
    def _inserted_block_id(ins_res):
        if not isinstance(ins_res, dict):
            return None
        if ins_res.get("blockId"):
            return ins_res["blockId"]
        result = ins_res.get("result")
        if isinstance(result, dict):
            return result.get("blockId")
        return None

    def _block_order(self):
        order = self.document.paragraph_order()
        if not isinstance(order, list):
            raise ValueError("document paragraph_order() must return a list")
        return [item["id"] for item in order if isinstance(item, dict) and item.get("id")]

    def _find_anchor(self, citation_id):
        for a in self.anchors:
            if a.get("citationId") == citation_id:
                return a
        return None

    def _ordered_anchors(self):
        order = self._block_order()
        index = {bid: i for i, bid in enumerate(order)}
        return sorted(self.anchors,
                      key=lambda a: (index.get(a.get("blockId"), 10 ** 9),
                                     a.get("citationId", "")))

    def _canonical_for(self, entry_id):
        return self.library.resolve_entry_id(entry_id)

    def _entries_by_id(self, canonical_ids):
        out = {}
        for eid in canonical_ids:
            get_res = self.library.get_entry(eid, follow_alias=False)
            if not get_res.get("ok"):
                return None, get_res
            out[eid] = get_res["entry"]
        return out, None

    def _render_from_ordered(self, ordered):
        canonical_citations = []
        for a in ordered:
            canonical = self._canonical_for(a["entryId"])
            if canonical is None:
                return None, None, self._err(
                    "not_found", "entry %r referenced by citation %r not found"
                    % (a.get("entryId"), a.get("citationId")),
                    reason="entry_not_found",
                    details={"citationId": a.get("citationId"),
                             "entryId": a.get("entryId")})
            canonical_citations.append({"citationId": a["citationId"],
                                        "entryId": canonical,
                                        "page": a.get("page")})
        entries_by_id, err = self._entries_by_id(
            sorted({c["entryId"] for c in canonical_citations}))
        if err is not None:
            return None, None, err
        try:
            rendered = render(canonical_citations, entries_by_id, self.style)
        except ValueError as exc:
            return None, None, self._err("validation_failed", str(exc),
                                         reason="render_failed")
        return ordered, rendered, None

    def _anchor_public(self, anchor):
        out = copy.deepcopy(anchor)
        return out

    def _apply_displays(self, ordered, rendered, force=False):
        rows = {r["citationId"]: r for r in rendered["citations"]}
        current_order = self._block_order()
        changed = []
        for anchor in ordered:
            row = rows.get(anchor["citationId"])
            if row is None:
                continue
            old_block = anchor.get("blockId")
            need = (force or anchor.get("displayText") != row["displayText"]
                    or old_block not in current_order)
            if need and old_block in current_order:
                idx = current_order.index(old_block)
                predecessor = current_order[idx - 1] if idx > 0 else None
                del_res = self.document.delete_block(old_block)
                if not isinstance(del_res, dict) or not del_res.get("ok"):
                    return del_res if isinstance(del_res, dict) else self._err(
                        "internal_error", "document delete_block failed",
                        reason="document_error"), changed
                ins_res = self.document.insert_paragraph(
                    row["displayText"], style="Normal", after_block_id=predecessor)
                if not isinstance(ins_res, dict) or not ins_res.get("ok"):
                    return ins_res if isinstance(ins_res, dict) else self._err(
                        "internal_error", "document insert_paragraph failed",
                        reason="document_error"), changed
                new_block = self._inserted_block_id(ins_res)
                if not new_block:
                    return self._err("internal_error", "document insert_paragraph returned no blockId",
                                     reason="document_error"), changed
                current_order[idx] = new_block
                anchor["blockId"] = new_block
                changed.append(anchor["citationId"])
            elif need:
                anchor["missingBlock"] = True
        for anchor in ordered:
            row = rows.get(anchor["citationId"])
            if row is None:
                continue
            anchor["position"] = row["position"]
            anchor["number"] = row["number"]
            anchor["displayText"] = row["displayText"]
            anchor["yearLabel"] = row["yearLabel"]
            anchor["suffix"] = row["suffix"]
            anchor["resolvedEntryId"] = self._canonical_for(anchor["entryId"])
            anchor["pageLabel"] = normalize_page_locator(anchor.get("page"))
            if anchor.get("blockId") in current_order:
                anchor.pop("missingBlock", None)
        order_index = {bid: i for i, bid in enumerate(current_order)}
        self.anchors = sorted(
            self.anchors,
            key=lambda a: (order_index.get(a.get("blockId"), 10 ** 9),
                           a.get("citationId", "")))
        return None, changed

    def _finish_port_change(self):
        self.version_counter += 1
        self.port_version = "r%d" % self.version_counter

    # ---------------- citation operations (J02) ----------------
    def insert_citation(self, entry_id, page=None, after_block_id=None,
                        citation_id=None):
        requested = entry_id
        canonical = self._canonical_for(requested)
        if canonical is None:
            return self._err("not_found", "entry %r not found" % (requested,),
                             reason="entry_not_found",
                             details={"entryId": requested})
        try:
            cid = self._new_citation_id(citation_id)
        except ValueError as exc:
            return self._err("validation_failed", str(exc), reason="invalid_citation_id")
        if page is not None and not isinstance(page, str):
            page = str(page)
        order = self._block_order()
        if after_block_id is not None:
            if after_block_id not in order:
                return self._err("not_found", "block %r not found" % (after_block_id,),
                                 reason="block_not_found",
                                 details={"blockId": after_block_id})
            after_target = after_block_id
            insert_index = order.index(after_block_id) + 1
        else:
            cursor = getattr(self.document, "cursor", None)
            cursor_block = cursor.get("blockId") if isinstance(cursor, dict) else None
            if cursor_block in order:
                after_target = cursor_block
                insert_index = order.index(cursor_block) + 1
            else:
                after_target = None
                insert_index = len(order)
        # virtual ordering to predict the display text of this citation
        anchor_index = {bid: i for i, bid in enumerate(order)}
        virtual_existing = [
            (anchor_index.get(a.get("blockId"), 10 ** 9), a)
            for a in self.anchors]
        virtual_anchor = {"citationId": cid, "entryId": requested, "page": page,
                          "blockId": None}
        virtual = ([(key, a) for key, a in virtual_existing if key < insert_index - 0.5]
                   + [(insert_index - 0.5, virtual_anchor)]
                   + [(key, a) for key, a in virtual_existing if key >= insert_index - 0.5])
        ordered_virtual = [a for _key, a in sorted(virtual, key=lambda x: x[0])]
        _canon, rendered_v, err = self._render_from_ordered(ordered_virtual)
        if err is not None:
            return err
        row = next(r for r in rendered_v["citations"] if r["citationId"] == cid)
        ins_res = self.document.insert_paragraph(row["displayText"], style="Normal",
                                                 after_block_id=after_target)
        if not isinstance(ins_res, dict) or not ins_res.get("ok"):
            return ins_res if isinstance(ins_res, dict) else self._err(
                "internal_error", "document insert_paragraph failed",
                reason="document_error")
        block_id = self._inserted_block_id(ins_res)
        if not block_id:
            return self._err("internal_error", "document insert_paragraph returned no blockId",
                             reason="document_error")
        anchor = {
            "citationId": cid, "entryId": requested,
            "resolvedEntryId": canonical, "page": page,
            "pageLabel": normalize_page_locator(page),
            "blockId": block_id, "displayText": row["displayText"],
            "position": row["position"], "number": row["number"],
            "yearLabel": row["yearLabel"], "suffix": row["suffix"],
        }
        self.anchors.append(anchor)
        ordered, rendered, err = self._render_from_ordered(self._ordered_anchors())
        if err is not None:
            return err
        err_res, changed = self._apply_displays(ordered, rendered)
        if err_res is not None:
            return err_res
        self.bibliography = copy.deepcopy(rendered["bibliography"])
        self.last_render = copy.deepcopy(rendered)
        self._finish_port_change()
        current = self._find_anchor(cid) or anchor
        return ok(sessionId=self.session_id, style=self.style,
                  anchor=self._anchor_public(current),
                  citation=self._anchor_public(current),
                  citations=[self._anchor_public(a) for a in self._ordered_anchors()],
                  bibliography=copy.deepcopy(self.bibliography),
                  changedCitationIds=changed,
                  documentVersion=getattr(self.document, "document_version", None),
                  portVersion=self.port_version)

    def refresh_citations(self, style=None, force=False):
        previous_style = self.style
        if style is not None:
            if not isinstance(style, str) or style not in STYLE_IDS:
                return self._err("validation_failed", "unknown citation style %r" % (style,),
                                 reason="unknown_style",
                                 details={"style": style, "supported": list(STYLE_IDS)})
            self.style = style
        ordered, rendered, err = self._render_from_ordered(self._ordered_anchors())
        if err is not None:
            self.style = previous_style
            return err
        err_res, changed = self._apply_displays(ordered, rendered, force=force)
        if err_res is not None:
            self.style = previous_style
            return err_res
        self.bibliography = copy.deepcopy(rendered["bibliography"])
        self.last_render = copy.deepcopy(rendered)
        self._finish_port_change()
        return ok(sessionId=self.session_id, style=self.style, previousStyle=previous_style,
                  citations=[self._anchor_public(a) for a in self._ordered_anchors()],
                  bibliography=copy.deepcopy(self.bibliography),
                  changedCitationIds=changed,
                  documentVersion=getattr(self.document, "document_version", None),
                  portVersion=self.port_version)

    def set_citation_style(self, style):
        return self.refresh_citations(style=style)

    def move_citation(self, citation_id, after_block_id):
        anchor = self._find_anchor(citation_id)
        if anchor is None:
            return self._err("not_found", "citation %r not found" % (citation_id,),
                             reason="citation_not_found")
        order = self._block_order()
        if after_block_id not in order:
            return self._err("not_found", "block %r not found" % (after_block_id,),
                             reason="block_not_found",
                             details={"blockId": after_block_id})
        if after_block_id == anchor.get("blockId"):
            return self._err("validation_failed", "cannot move citation after itself",
                             reason="invalid_citation_move")
        old_block = anchor.get("blockId")
        if old_block not in order:
            return self._err("validation_failed", "citation block is missing in document",
                             reason="citation_block_missing",
                             details={"blockId": old_block})
        text = anchor.get("displayText", "")
        del_res = self.document.delete_block(old_block)
        if not isinstance(del_res, dict) or not del_res.get("ok"):
            return del_res if isinstance(del_res, dict) else self._err(
                "internal_error", "document delete_block failed", reason="document_error")
        # after_block_id might be a citation block: still exists after deleting old unless
        # old == after_block (rejected above)
        ins_res = self.document.insert_paragraph(text, style="Normal",
                                                 after_block_id=after_block_id)
        if not isinstance(ins_res, dict) or not ins_res.get("ok"):
            return ins_res if isinstance(ins_res, dict) else self._err(
                "internal_error", "document insert_paragraph failed", reason="document_error")
        anchor["blockId"] = self._inserted_block_id(ins_res)
        refresh = self.refresh_citations()
        if not refresh.get("ok"):
            return refresh
        current = self._find_anchor(citation_id)
        refresh["movedCitation"] = self._anchor_public(current)
        return refresh

    def remove_citation(self, citation_id):
        anchor = self._find_anchor(citation_id)
        if anchor is None:
            return self._err("not_found", "citation %r not found" % (citation_id,),
                             reason="citation_not_found")
        block_id = anchor.get("blockId")
        order = self._block_order()
        if block_id in order:
            del_res = self.document.delete_block(block_id)
            if not isinstance(del_res, dict) or not del_res.get("ok"):
                return del_res if isinstance(del_res, dict) else self._err(
                    "internal_error", "document delete_block failed", reason="document_error")
        self.anchors = [a for a in self.anchors if a.get("citationId") != citation_id]
        refresh = self.refresh_citations()
        if not refresh.get("ok"):
            return refresh
        refresh["removedCitationId"] = citation_id
        return refresh

    # ---------------- inspection / bidirectional traceability ----------------
    def citations(self):
        return [self._anchor_public(a) for a in self._ordered_anchors()]

    def anchor(self, citation_id):
        anchor = self._find_anchor(citation_id)
        if anchor is None:
            return self._err("not_found", "citation %r not found" % (citation_id,),
                             reason="citation_not_found")
        return ok(sessionId=self.session_id, citation=self._anchor_public(anchor),
                  style=self.style)

    def bibliography_entries(self):
        return copy.deepcopy(self.bibliography)

    def bibliography_texts(self):
        return [item["text"] for item in self.bibliography]

    def style_info(self):
        return {"style": self.style, "supported": list(STYLE_IDS),
                "spec": copy.deepcopy(STYLE_SPECS[self.style]),
                "all": copy.deepcopy(STYLE_SPECS)}

    def locate_citation(self, citation_id):
        anchor = self._find_anchor(citation_id)
        if anchor is None:
            return self._err("not_found", "citation %r not found" % (citation_id,),
                             reason="citation_not_found")
        requested = anchor["entryId"]
        canonical = self._canonical_for(requested)
        if canonical is None:
            return self._err("not_found", "entry %r not found" % (requested,),
                             reason="entry_not_found",
                             details={"citationId": citation_id, "entryId": requested})
        loc = self.library.locate_entry(canonical)
        if not loc.get("ok"):
            return loc
        bib_item = next((b for b in self.bibliography if b.get("entryId") == canonical), None)
        return ok(
            sessionId=self.session_id, style=self.style,
            citationId=citation_id, blockId=anchor.get("blockId"),
            entryId=requested, resolvedEntryId=canonical,
            redirected=canonical != requested, aliasChain=self.library.alias_chain(requested),
            page=anchor.get("page"), pageLabel=anchor.get("pageLabel"),
            position=anchor.get("position"), number=anchor.get("number"),
            displayText=anchor.get("displayText"), suffix=anchor.get("suffix"),
            yearLabel=anchor.get("yearLabel"),
            entry=copy.deepcopy(loc["entry"]), attachments=copy.deepcopy(loc["attachments"]),
            bibliographyItem=copy.deepcopy(bib_item),
            bibliography=copy.deepcopy(self.bibliography),
            documentVersion=getattr(self.document, "document_version", None))

    def locate_entry(self, entry_id):
        loc = self.library.locate_entry(entry_id)
        if not loc.get("ok"):
            return loc
        canonical = loc["resolvedId"]
        related = []
        for anchor in self._ordered_anchors():
            if self._canonical_for(anchor["entryId"]) == canonical:
                item = self._anchor_public(anchor)
                item["textInDocument"] = anchor.get("displayText")
                related.append(item)
        bib_item = next((b for b in self.bibliography if b.get("entryId") == canonical), None)
        return ok(
            sessionId=self.session_id, style=self.style,
            requestedId=entry_id, resolvedId=canonical,
            redirected=canonical != entry_id, aliasChain=loc.get("aliasChain", []),
            entry=copy.deepcopy(loc["entry"]), attachments=copy.deepcopy(loc["attachments"]),
            collectionIds=loc.get("collectionIds", []), tags=loc.get("tags", []),
            citations=related, bibliographyItem=copy.deepcopy(bib_item),
            bibliography=copy.deepcopy(self.bibliography),
            documentVersion=getattr(self.document, "document_version", None))

    def snapshot(self):
        return {
            "schema": CITATION_PORT_SCHEMA, "sessionId": self.session_id,
            "profile": self.library.profile, "style": self.style,
            "version": self.port_version, "anchors": copy.deepcopy(self.anchors),
            "bibliography": copy.deepcopy(self.bibliography),
            "anchorCounter": self.anchor_counter,
            "versionCounter": self.version_counter,
        }

    @classmethod
    def from_snapshot(cls, library, document, data, session_id=None):
        if not isinstance(data, dict) or data.get("schema") != CITATION_PORT_SCHEMA:
            raise ValueError("invalid citation port snapshot schema")
        port = cls(library, document, style=data.get("style") or None,
                   session_id=session_id or data.get("sessionId") or "citation-session")
        port.anchors = copy.deepcopy(data.get("anchors") or [])
        port.bibliography = copy.deepcopy(data.get("bibliography") or [])
        port.anchor_counter = int(data.get("anchorCounter", len(port.anchors)))
        raw_version = data.get("version") or "r1"
        port.port_version = raw_version
        if isinstance(raw_version, str) and raw_version.startswith("r") and raw_version[1:].isdigit():
            port.version_counter = max(1, int(raw_version[1:]))
        else:
            port.version_counter = 1
        port.last_render = None
        return port


__all__ = ["CitationPort", "CITATION_PORT_SCHEMA", "CONTRACT_VERSION"]
