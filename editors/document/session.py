"""MOD-F document editor session: styles, paragraphs, fields, graph images, tables,
comments/header, deterministic pagination, undo/redo, snapshots and STORE-01 hooks.

Only Python standard library and sibling modules are imported.  Source results from
other editors are passed as plain dictionaries (no cross-editor imports).
"""
from __future__ import annotations

import copy
import json

from .envelope import canonical_json, error_response, ok, sha256_hex
from .imaging import (b64, extract_graph_summary, png_info, render_graph_png,
                      render_stale_png, unb64)
from .layout import compute_layout
from .sections import (SECTIONS_SCHEMA, SectionsError, build_page_plan,
                       canonical_section, default_page_numbering,
                       make_default_section, next_section_id,
                       normalize_margins, normalize_orientation,
                       normalize_page_numbering, normalize_section_name,
                       normalize_template, page_numbering_from_args,
                       template_from_legacy, validate_sections_snapshot)
from .review import (DEFAULT_REVIEW_AUTHOR, DEFAULT_REVIEW_INITIALS,
                     REVIEW_SCHEMA, ReviewError, adjust_pending_revisions,
                     check_pending_overlap, comment_view, ensure_review_state,
                     find_comment_record, find_root_comment, list_comment_views,
                     make_range_comment, make_reply, make_revision,
                     normalize_author, normalize_comment_text,
                     normalize_comment_id, normalize_initials,
                     normalize_offsets, normalize_reply_text,
                     normalize_revision_id, replies_for_root,
                     validate_review_snapshot)
from .outline import (CROSS_REF_KINDS, HEADING_STYLES, OutlineError, REFS_SCHEMA,
                      author_sort_key, ensure_refs_state, format_bibliography_entry,
                      format_citation, heading_number_label, normalize_citation_items,
                      normalize_citation_keys, normalize_citation_style,
                      normalize_crossref_kind, normalize_title,
                      normalize_toc_levels, render_bibliography_text,
                      render_toc_text, resolve_target_block,
                      validate_refs_snapshot)

DOC_SCHEMA = "doc.document.v1"

DEFAULT_STYLES = {
    "Normal": {"basedOn": None, "fontSize": 11, "bold": False, "italic": False,
               "level": 0, "keepWithNext": False, "pageBreakBefore": False},
    "Title": {"basedOn": "Normal", "fontSize": 20, "bold": True, "italic": False,
              "level": 0, "keepWithNext": True, "pageBreakBefore": False},
    "Heading1": {"basedOn": "Normal", "fontSize": 16, "bold": True, "italic": False,
                 "level": 1, "keepWithNext": True, "pageBreakBefore": False},
    "Heading2": {"basedOn": "Heading1", "fontSize": 14, "bold": True, "italic": False,
                 "level": 2, "keepWithNext": True, "pageBreakBefore": False},
    "Heading3": {"basedOn": "Heading2", "fontSize": 12, "bold": True, "italic": False,
                 "level": 3, "keepWithNext": True, "pageBreakBefore": False},
    "Caption": {"basedOn": "Normal", "fontSize": 10, "bold": False, "italic": True,
                "level": 0, "keepWithNext": False, "pageBreakBefore": False},
    "TableText": {"basedOn": "Normal", "fontSize": 10, "bold": False, "italic": False,
                  "level": 0, "keepWithNext": False, "pageBreakBefore": False},
    "DynField": {"basedOn": "Normal", "fontSize": 11, "bold": False, "italic": False,
                 "level": 0, "keepWithNext": False, "pageBreakBefore": False},
    "FrozenField": {"basedOn": "Normal", "fontSize": 11, "bold": False, "italic": False,
                    "level": 0, "keepWithNext": False, "pageBreakBefore": False},
    "Header": {"basedOn": "Normal", "fontSize": 9, "bold": False, "italic": True,
               "level": 0, "keepWithNext": False, "pageBreakBefore": False},
}
STYLE_PROPS = ("basedOn", "fontSize", "bold", "italic", "level", "keepWithNext",
               "pageBreakBefore")


class DocumentStoreError(RuntimeError):
    def __init__(self, response):
        self.response = response
        super().__init__("document store error")


class DocumentSession:
    def __init__(self, session_id="doc-session", document_id="doc-s1", title="实验报告",
                 page_units=48, page_capacity=18):
        self.session_id = session_id
        self.document_id = document_id
        self.title = title
        self.styles = copy.deepcopy(DEFAULT_STYLES)
        self.blocks = []
        self.fields = {}
        self.comments = []
        self.header = {"text": "", "style": "Header"}
        # Optional EXT-F04 sections state: None keeps legacy section-free snapshots.
        self.f04 = None
        # Optional EXT-F05 review state: None keeps legacy comment/undo/snapshot shape.
        self.review = None
        # Optional EXT-F06 references state: None keeps legacy snapshot shape.
        self.f06 = None
        self.sources = {}
        self.page_units = int(page_units)
        self.page_capacity = int(page_capacity)
        self.version_counter = 1
        self.document_version = "r1"
        self.cursor = None
        self.undo_stack = []
        self.redo_stack = []
        self._id_seed = {"p": 0, "t": 0, "img": 0, "pb": 0, "fld": 0, "c": 0, "rev": 0}
        self._stale_png_cache = None
        self.trace_seq = 0
        self.store = None
        self.store_session_id = None
        self.store_base_rev = None
        self.store_asset_id = None
        self._last_persisted_text = None
        self.store_last_draft = None
        self.store_last_commit = None
        self._commit_receipts = {}

    # ---------------- helpers ----------------
    def _trace(self):
        self.trace_seq += 1
        return f"doc-{self.trace_seq:04d}"

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions, trace_id=self._trace())

    def _new_id(self, prefix):
        self._id_seed[prefix] = self._id_seed.get(prefix, 0) + 1
        return f"{prefix}{self._id_seed[prefix]}"

    def _find_block(self, block_id):
        for idx, block in enumerate(self.blocks):
            if block.get("id") == block_id:
                return idx, block
        return None, None

    def _require_block(self, block_id):
        idx, block = self._find_block(block_id)
        if block is None:
            raise ValueError(f"block {block_id!r} not found")
        return idx, block

    def _state(self):
        return {"styles": copy.deepcopy(self.styles), "blocks": copy.deepcopy(self.blocks),
                "fields": copy.deepcopy(self.fields), "comments": copy.deepcopy(self.comments),
                "header": copy.deepcopy(self.header),
                "f04": copy.deepcopy(self.f04),
                "review": copy.deepcopy(self.review),
                "f06": copy.deepcopy(self.f06)}

    def _restore(self, state):
        self.styles = copy.deepcopy(state["styles"])
        self.blocks = copy.deepcopy(state["blocks"])
        self.fields = copy.deepcopy(state["fields"])
        self.comments = copy.deepcopy(state["comments"])
        self.header = copy.deepcopy(state["header"])
        self.f04 = copy.deepcopy(state.get("f04"))
        self.review = copy.deepcopy(state.get("review"))
        self.f06 = copy.deepcopy(state.get("f06"))
        if self.cursor and self._find_block(self.cursor["blockId"])[1] is None:
            self.cursor = None
        self._renumber_captions()

    def _perform_change(self, description, mutate):
        before = self._state()
        try:
            result = mutate()
            self._sync_f06_state()
        except OutlineError as exc:
            self._restore(before)
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        except ReviewError as exc:
            self._restore(before)
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        except SectionsError as exc:
            self._restore(before)
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        except ValueError as exc:
            self._restore(before)
            return self._err("invalid_command", str(exc), reason="invalid_document_operation")
        after = self._state()
        if before == after:
            return ok(sessionId=self.session_id, noChange=True,
                      documentVersion=self.document_version)
        self.undo_stack.append({"before": before, "after": after, "description": description})
        self.redo_stack.clear()
        self.version_counter += 1
        self.document_version = f"r{self.version_counter}"
        self._renumber_captions()
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  description=description, result=result)

    def undo(self):
        if not self.undo_stack:
            return self._err("invalid_command", "undo stack is empty",
                             reason="empty_undo_stack")
        entry = self.undo_stack.pop()
        self._restore(entry["before"])
        self.redo_stack.append(entry)
        self.version_counter += 1
        self.document_version = f"r{self.version_counter}"
        return ok(sessionId=self.session_id, undone=True, description=entry["description"],
                  documentVersion=self.document_version)

    def redo(self):
        if not self.redo_stack:
            return self._err("invalid_command", "redo stack is empty",
                             reason="empty_redo_stack")
        entry = self.redo_stack.pop()
        self._restore(entry["after"])
        self.undo_stack.append(entry)
        self.version_counter += 1
        self.document_version = f"r{self.version_counter}"
        return ok(sessionId=self.session_id, redone=True, description=entry["description"],
                  documentVersion=self.document_version)

    # ---------------- styles ----------------
    def define_style(self, name, based_on=None, font_size=None, bold=None, italic=None,
                     level=None, keep_with_next=None, page_break_before=None):
        if not isinstance(name, str) or not name:
            return self._err("invalid_request", "style name is required", reason="invalid_style")

        def mutate():
            if based_on is not None and based_on not in self.styles:
                raise ValueError(f"base style {based_on!r} does not exist")
            base = copy.deepcopy(self.styles.get(name) or DEFAULT_STYLES["Normal"])
            base["basedOn"] = based_on if based_on is not None else base.get("basedOn")
            if font_size is not None:
                if isinstance(font_size, bool) or not isinstance(font_size, (int, float)) or font_size <= 0:
                    raise ValueError("font_size must be positive number")
                base["fontSize"] = font_size
            if bold is not None:
                base["bold"] = bool(bold)
            if italic is not None:
                base["italic"] = bool(italic)
            if level is not None:
                base["level"] = int(level)
            if keep_with_next is not None:
                base["keepWithNext"] = bool(keep_with_next)
            if page_break_before is not None:
                base["pageBreakBefore"] = bool(page_break_before)
            self.styles[name] = base
            self.style_chain(name)
            return {"style": name}
        res = self._perform_change(f"define style {name}", mutate)
        if res.get("ok"):
            res["style"] = copy.deepcopy(self.styles[name])
        return res

    def style_chain(self, name):
        if name not in self.styles:
            raise ValueError(f"style {name!r} not found")
        chain = []
        seen = set()
        cur = name
        while cur is not None:
            if cur in seen:
                raise ValueError("style inheritance cycle detected")
            if cur not in self.styles:
                raise ValueError(f"style {cur!r} missing")
            seen.add(cur)
            chain.append(cur)
            cur = self.styles[cur].get("basedOn")
        chain.reverse()
        return chain

    def resolve_style(self, name):
        if name is None:
            name = "Normal"
        if name not in self.styles:
            raise ValueError(f"style {name!r} not found")
        chain = self.style_chain(name)
        resolved = {"basedOn": self.styles[name].get("basedOn"), "chain": chain,
                    "name": name}
        for key in STYLE_PROPS:
            if key == "basedOn":
                continue
            value = DEFAULT_STYLES["Normal"][key]
            for cname in chain:
                if key in self.styles[cname]:
                    value = self.styles[cname][key]
            resolved[key] = copy.deepcopy(value)
        return resolved

    # ---------------- paragraph editing (F01) ----------------
    def _paragraph_plain_text(self, block):
        pieces = []
        for run in block.get("runs") or []:
            if run.get("type") == "text":
                pieces.append(run.get("text", ""))
            elif run.get("type") == "field":
                fld = self.fields.get(run.get("fieldId"))
                pieces.append(self._field_text(fld) if fld else "")
        return "".join(pieces)

    def _refresh_texts(self):
        self._renumber_captions()
        for block in self.blocks:
            if block.get("type") == "paragraph":
                block["text"] = self._paragraph_plain_text(block)
            elif block.get("type") == "image":
                block["caption"] = self._caption_text(block)
            elif block.get("type") == "table":
                block["caption"] = self._caption_text(block)

    def paragraph_texts(self):
        self._refresh_texts()
        return [{"id": b["id"], "text": b.get("text", ""), "style": b.get("style"),
                 "bookmark": b.get("bookmark")} for b in self.blocks if b.get("type") == "paragraph"]

    def paragraph_text(self, block_id):
        self._refresh_texts()
        for b in self.blocks:
            if b.get("id") == block_id and b.get("type") == "paragraph":
                return b.get("text", "")
        return None

    def set_cursor(self, block_id, offset=0):
        idx, block = self._find_block(block_id)
        if block is None or block.get("type") != "paragraph":
            return self._err("not_found", f"paragraph {block_id!r} not found", reason="not_found")
        text = self._paragraph_plain_text(block)
        if not isinstance(offset, int) or offset < 0 or offset > len(text):
            return self._err("invalid_request", "cursor offset out of range",
                             reason="invalid_offset")
        self.cursor = {"blockId": block_id, "offset": offset}
        return ok(sessionId=self.session_id, cursor=copy.deepcopy(self.cursor))

    def insert_text(self, text, style=None):
        if not isinstance(text, str):
            return self._err("invalid_request", "text must be a string", reason="invalid_text")
        if self.cursor is None:
            return self._err("invalid_command", "cursor is not set", reason="no_cursor")
        block_id = self.cursor["blockId"]

        def mutate():
            idx, block = self._require_block(block_id)
            if block.get("type") != "paragraph":
                raise ValueError("cursor is not on a paragraph")
            if any(r.get("type") == "field" for r in block.get("runs") or []):
                raise ValueError("cannot insert text inside a field paragraph")
            if style is not None:
                if style not in self.styles:
                    raise ValueError(f"style {style!r} not found")
                block["style"] = style
            if self.review is None:
                # Exact legacy path for pre-F05 documents (no review state).
                runs = block.get("runs") or []
                text_run = None
                for run in runs:
                    if run.get("type") == "text":
                        text_run = run
                        break
                current = text_run.get("text", "") if text_run else ""
                offset = min(self.cursor["offset"], len(current))
                self._adjust_f06_anchors_for_edit(block_id, offset, offset, len(text))
                new_text = current[:offset] + text + current[offset:]
                if text_run is None:
                    runs.append({"type": "text", "text": new_text})
                    block["runs"] = runs
                else:
                    text_run["text"] = new_text
                block["text"] = self._paragraph_plain_text(block)
                self.cursor["offset"] = offset + len(text)
                return {"inserted": len(text), "paragraphText": block["text"]}
            current = self._paragraph_plain_text(block)
            offset = min(self.cursor["offset"], len(current))
            check_pending_overlap(self.review, block_id, offset, offset)
            tracked = self._tracking_enabled()
            rev = None
            if text:
                adjust_pending_revisions(self.review, block_id, offset, offset, len(text))
                self._apply_text_edit(block, offset, offset, text)
                if tracked:
                    rev = self._add_revision("insert", block_id, offset,
                                             offset + len(text), text)
            block["text"] = self._paragraph_plain_text(block)
            self.cursor["offset"] = offset + len(text)
            result = {"inserted": len(text), "paragraphText": block["text"],
                      "tracked": tracked}
            if rev is not None:
                result.update({"revisionId": rev["revisionId"],
                               "revision": copy.deepcopy(rev)})
            return result
        return self._perform_change("insert text", mutate)

    # ---------------- EXT-F05 review helpers / text edits ----------------
    def _text_block_map(self):
        return {b["id"]: (self._paragraph_plain_text(b)
                          if b.get("type") == "paragraph" else None)
                for b in self.blocks}

    def _tracking_enabled(self):
        return bool(self.review and self.review.get("trackChanges"))

    def _pending_revision_count(self):
        return sum(1 for r in ((self.review or {}).get("revisions") or [])
                   if r.get("status") == "pending")

    def _review_author(self):
        return (self.review or {}).get("reviewAuthor") or DEFAULT_REVIEW_AUTHOR

    def _ensure_review(self):
        self.review = ensure_review_state(self.review, self.comments)
        return self.review

    def _validate_text_target(self, block_id):
        if not isinstance(block_id, str) or not block_id:
            raise ReviewError("invalid_text_target", "block_id must be a non-empty string",
                              {"blockId": block_id})
        _idx, block = self._find_block(block_id)
        if block is None:
            raise ReviewError("block_not_found", f"block {block_id!r} not found",
                              {"blockId": block_id}, code="not_found")
        if block.get("type") != "paragraph":
            raise ReviewError("invalid_text_target",
                              "text editing requires a paragraph block",
                              {"blockId": block_id, "blockType": block.get("type")})
        if any(r.get("type") == "field" for r in block.get("runs") or []):
            raise ReviewError("field_paragraph_not_editable",
                              "cannot edit text in a field paragraph",
                              {"blockId": block_id})
        return block

    def _apply_text_edit(self, block, start, end, new_text):
        if any(r.get("type") == "field" for r in block.get("runs") or []):
            raise ReviewError("field_paragraph_not_editable",
                              "cannot edit text in a field paragraph",
                              {"blockId": block.get("id")})
        self._adjust_f06_anchors_for_edit(block.get("id"), start, end, len(new_text))
        text = self._paragraph_plain_text(block)
        new_full = text[:start] + new_text + text[end:]
        block["runs"] = [{"type": "text", "text": new_full}] if new_full else []
        block["text"] = new_full
        return text, new_full

    def _add_revision(self, revision_type, block_id, start, end, text):
        review = self._ensure_review()
        rev = make_revision(self._new_id("rev"), self._review_author(),
                            revision_type, block_id, start, end, text)
        review["revisions"].append(rev)
        return rev

    def _check_no_pending_revisions(self, block_id):
        if self.review:
            for rev in self.review.get("revisions") or []:
                if rev.get("status") == "pending" and rev.get("blockId") == block_id:
                    raise ReviewError("revision_conflict",
                                      "operation conflicts with pending revisions on this block",
                                      {"blockId": block_id,
                                       "revisionId": rev.get("revisionId")})

    def _detach_legacy_comments(self, block_id):
        removed = [c for c in self.comments if c.get("targetBlockId") == block_id]
        if not removed:
            return
        ids = {c.get("commentId") for c in removed}
        self.comments = [c for c in self.comments if c.get("targetBlockId") != block_id]
        if self.review is not None:
            self.review["commentOrder"] = [cid for cid in self.review.get("commentOrder", [])
                                           if cid not in ids]
            self.review["replies"] = [r for r in self.review.get("replies", [])
                                      if r.get("rootCommentId") not in ids]

    def _resolve_pending_revision(self, rev, mode):
        if rev.get("status") != "pending":
            raise ReviewError("revision_already_resolved", "revision is already resolved",
                              {"revisionId": rev.get("revisionId"),
                               "status": rev.get("status")})
        rtype = rev.get("type")
        bid, start, end, text = (rev.get("blockId"), rev.get("start"),
                                 rev.get("end"), rev.get("text"))
        remove = ((mode == "accept" and rtype == "delete")
                  or (mode == "reject" and rtype == "insert"))
        if remove:
            _idx, block = self._find_block(bid)
            if block is None or block.get("type") != "paragraph":
                raise ReviewError("revision_block_missing",
                                  "revision paragraph block is missing",
                                  {"revisionId": rev.get("revisionId"), "blockId": bid})
            if any(r.get("type") == "field" for r in block.get("runs") or []):
                raise ReviewError("field_paragraph_not_editable",
                                  "cannot resolve revision in a field paragraph",
                                  {"revisionId": rev.get("revisionId"), "blockId": bid})
            current = self._paragraph_plain_text(block)
            if (not isinstance(start, int) or not isinstance(end, int)
                    or start < 0 or end <= start or end > len(current)
                    or current[start:end] != text):
                raise ReviewError("revision_corrupt",
                                  "pending revision no longer matches visible text",
                                  {"revisionId": rev.get("revisionId"),
                                   "blockId": bid, "start": start, "end": end})
            adjust_pending_revisions(self.review, bid, start, end, 0,
                                     exclude_ids=(rev.get("revisionId"),))
            self._apply_text_edit(block, start, end, "")
        rev["status"] = "accepted" if mode == "accept" else "rejected"
        return rev

    def insert_text_at(self, block_id, offset, text):
        if not isinstance(text, str):
            return self._err("validation_failed", "text must be a string",
                             reason="invalid_text", details={"value": repr(text)})
        if not text:
            return self._err("validation_failed", "text must not be empty",
                             reason="empty_text")

        def mutate():
            block = self._validate_text_target(block_id)
            current = self._paragraph_plain_text(block)
            if isinstance(offset, bool) or not isinstance(offset, int)                     or offset < 0 or offset > len(current):
                raise ReviewError("invalid_text_range",
                                  "offset must satisfy 0 <= offset <= paragraph length",
                                  {"offset": offset, "textLength": len(current)})
            tracked = self._tracking_enabled()
            if self.review is not None:
                check_pending_overlap(self.review, block_id, offset, offset)
                adjust_pending_revisions(self.review, block_id, offset, offset, len(text))
            self._apply_text_edit(block, offset, offset, text)
            result = {"blockId": block_id, "offset": offset, "inserted": len(text),
                      "paragraphText": block["text"], "tracked": tracked}
            if tracked:
                rev = self._add_revision("insert", block_id, offset, offset + len(text), text)
                result.update({"revisionId": rev["revisionId"],
                               "revision": copy.deepcopy(rev)})
            return result
        res = self._perform_change("insert text at", mutate)
        if res.get("ok") and res.get("result") is not None:
            res.update({"blockId": res["result"].get("blockId"),
                        "tracked": res["result"].get("tracked"),
                        "revisionId": res["result"].get("revisionId"),
                        "revision": copy.deepcopy(res["result"].get("revision")),
                        "paragraphText": res["result"].get("paragraphText")})
        return res

    def delete_text(self, block_id, start, end):
        def mutate():
            block = self._validate_text_target(block_id)
            current = self._paragraph_plain_text(block)
            try:
                start_v, end_v = normalize_offsets(start, end, len(current),
                                                   reason="invalid_text_range")
            except ReviewError:
                raise
            if self.review is not None:
                check_pending_overlap(self.review, block_id, start_v, end_v)
            deleted = current[start_v:end_v]
            tracked = self._tracking_enabled()
            if tracked:
                rev = self._add_revision("delete", block_id, start_v, end_v, deleted)
                return {"blockId": block_id, "start": start_v, "end": end_v,
                        "deletedText": deleted, "paragraphText": current,
                        "tracked": True, "revisionId": rev["revisionId"],
                        "revision": copy.deepcopy(rev)}
            if self.review is not None:
                adjust_pending_revisions(self.review, block_id, start_v, end_v, 0)
            _old, new_text = self._apply_text_edit(block, start_v, end_v, "")
            return {"blockId": block_id, "start": start_v, "end": end_v,
                    "deletedText": deleted, "paragraphText": new_text,
                    "tracked": False}
        res = self._perform_change("delete text", mutate)
        if res.get("ok") and res.get("result") is not None:
            res.update({"blockId": res["result"].get("blockId"),
                        "tracked": res["result"].get("tracked"),
                        "deletedText": res["result"].get("deletedText"),
                        "revisionId": res["result"].get("revisionId"),
                        "revision": copy.deepcopy(res["result"].get("revision")),
                        "paragraphText": res["result"].get("paragraphText")})
        return res

    def replace_text(self, block_id, start, end, text):
        if not isinstance(text, str):
            return self._err("validation_failed", "replacement text must be a string",
                             reason="invalid_text", details={"value": repr(text)})

        def mutate():
            block = self._validate_text_target(block_id)
            current = self._paragraph_plain_text(block)
            start_v, end_v = normalize_offsets(start, end, len(current),
                                               reason="invalid_text_range")
            if self.review is not None:
                check_pending_overlap(self.review, block_id, start_v, end_v)
            old_text = current[start_v:end_v]
            tracked = self._tracking_enabled()
            if tracked:
                del_rev = self._add_revision("delete", block_id, start_v, end_v, old_text)
                revs = [del_rev]
                new_text = current
                if text:
                    if self.review is not None:
                        check_pending_overlap(self.review, block_id, start_v, start_v,
                                              exclude_ids=(del_rev["revisionId"],))
                    adjust_pending_revisions(self.review, block_id, start_v, start_v,
                                              len(text))
                    _old, new_text = self._apply_text_edit(block, start_v, start_v, text)
                    ins_rev = self._add_revision("insert", block_id, start_v,
                                                 start_v + len(text), text)
                    revs.append(ins_rev)
                return {"blockId": block_id, "start": start_v, "end": end_v,
                        "replacedText": old_text, "text": text,
                        "paragraphText": new_text, "tracked": True,
                        "revisionIds": [r["revisionId"] for r in revs],
                        "revisions": copy.deepcopy(revs)}
            if self.review is not None:
                adjust_pending_revisions(self.review, block_id, start_v, end_v,
                                          len(text))
            _old, new_text = self._apply_text_edit(block, start_v, end_v, text)
            return {"blockId": block_id, "start": start_v, "end": end_v,
                    "replacedText": old_text, "text": text,
                    "paragraphText": new_text, "tracked": False,
                    "revisionIds": [], "revisions": []}
        res = self._perform_change("replace text", mutate)
        if res.get("ok") and res.get("result") is not None:
            res.update({"blockId": res["result"].get("blockId"),
                        "tracked": res["result"].get("tracked"),
                        "replacedText": res["result"].get("replacedText"),
                        "text": res["result"].get("text"),
                        "paragraphText": res["result"].get("paragraphText"),
                        "revisionIds": list(res["result"].get("revisionIds") or []),
                        "revisions": copy.deepcopy(res["result"].get("revisions") or [])})
        return res

    def insert_paragraph(self, text="", style="Normal", after_block_id=None,
                         page_break_before=False, bookmark=None):
        if style not in self.styles:
            return self._err("invalid_request", f"style {style!r} not found",
                             reason="style_not_found")
        if not isinstance(text, str):
            return self._err("invalid_request", "paragraph text must be string",
                             reason="invalid_text")

        def mutate():
            block = {"type": "paragraph", "id": self._new_id("p"), "style": style,
                     "runs": [{"type": "text", "text": text}] if text else [],
                     "text": text, "bookmark": bookmark,
                     "commentRefs": [], "pageBreakBefore": bool(page_break_before)}
            if after_block_id is None:
                self.blocks.append(block)
            else:
                idx, _ = self._require_block(after_block_id)
                self.blocks.insert(idx + 1, block)
            block["text"] = self._paragraph_plain_text(block)
            return {"blockId": block["id"], "text": block["text"], "style": style}
        return self._perform_change("insert paragraph", mutate)

    def set_paragraph_style(self, block_id, style):
        if style not in self.styles:
            return self._err("invalid_request", f"style {style!r} not found",
                             reason="style_not_found")

        def mutate():
            _idx, block = self._require_block(block_id)
            if block.get("type") != "paragraph":
                raise ValueError("not a paragraph")
            block["style"] = style
            return {"blockId": block_id, "style": style}
        return self._perform_change("set paragraph style", mutate)

    def split_paragraph(self, block_id, offset):
        def mutate():
            idx, block = self._require_block(block_id)
            if block.get("type") != "paragraph":
                raise ValueError("not a paragraph")
            if any(r.get("type") == "field" for r in block.get("runs") or []):
                raise ValueError("cannot split a field paragraph")
            self._check_no_pending_revisions(block_id)
            self._check_no_f06_anchors(block_id)
            text = self._paragraph_plain_text(block)
            if not isinstance(offset, int) or offset < 0 or offset > len(text):
                raise ValueError("split offset out of range")
            block["runs"] = [{"type": "text", "text": text[:offset]}] if text[:offset] else []
            block["text"] = text[:offset]
            new_block = {"type": "paragraph", "id": self._new_id("p"),
                         "style": block.get("style"), "runs": [{"type": "text", "text": text[offset:]}] if text[offset:] else [],
                         "text": text[offset:], "bookmark": None, "commentRefs": [],
                         "pageBreakBefore": False}
            self.blocks.insert(idx + 1, new_block)
            return {"firstBlockId": block_id, "secondBlockId": new_block["id"]}
        return self._perform_change("split paragraph", mutate)

    def insert_page_break(self, after_block_id=None):
        def mutate():
            block = {"type": "page_break", "id": self._new_id("pb")}
            if after_block_id is None:
                self.blocks.append(block)
            else:
                idx, _ = self._require_block(after_block_id)
                self.blocks.insert(idx + 1, block)
            return {"blockId": block["id"]}
        return self._perform_change("insert page break", mutate)

    def delete_block(self, block_id):
        def mutate():
            idx, block = self._require_block(block_id)
            if block.get("type") == "section_break":
                break_index = sum(1 for b in self.blocks[:idx]
                                  if b.get("type") == "section_break")
                merged_index = break_index + 1
                removed_section = None
                if self.f04 is not None and merged_index < len(self.f04.get("sections", [])):
                    removed_section = self.f04["sections"].pop(merged_index)["sectionId"]
                self.blocks.pop(idx)
                self.fields = {k: v for k, v in self.fields.items()
                               if not (v.get("paragraphId") == block_id)}
                self._detach_legacy_comments(block_id)
                return {"deleted": block_id, "removedSectionId": removed_section}
            if idx == 0 and len(self.blocks) > 1 and self.blocks[1].get("type") == "section_break":
                raise SectionsError("section_break_at_start",
                                    "deleting this block would leave a section break at document start",
                                    {"blockId": block_id})
            self._check_no_pending_revisions(block_id)
            self.blocks.pop(idx)
            self.fields = {k: v for k, v in self.fields.items()
                           if not (v.get("paragraphId") == block_id)}
            self._detach_legacy_comments(block_id)
            return {"deleted": block_id}
        return self._perform_change("delete block", mutate)

    def copy_range(self, start_block_id, end_block_id):
        i0, b0 = self._find_block(start_block_id)
        i1, b1 = self._find_block(end_block_id)
        if b0 is None or b1 is None:
            return self._err("not_found", "copy range block not found", reason="not_found")
        if i0 > i1:
            i0, i1 = i1, i0
        copied = copy.deepcopy(self.blocks[i0:i1 + 1])
        for item in copied:
            if item.get("type") == "section_break":
                return self._err("unsupported_operation",
                                 "copying section breaks is not supported in this subset",
                                 reason="copy_complex_block")
            if item.get("type") == "paragraph" and any(
                    r.get("type") == "field" for r in item.get("runs") or []):
                return self._err("unsupported_operation",
                                 "copying dynamic/frozen fields is not supported in this subset",
                                 reason="copy_complex_block")
            if item.get("type") in ("image", "table"):
                return self._err("unsupported_operation",
                                 "copying graph images/tables across pages is not supported in this subset",
                                 reason="copy_complex_block")
        return ok(sessionId=self.session_id, blocks=copied, count=len(copied),
                  startBlockId=start_block_id, endBlockId=end_block_id)

    def paste_blocks_after(self, anchor_block_id, copied_blocks):
        if not isinstance(copied_blocks, list) or not copied_blocks:
            return self._err("invalid_request", "copied_blocks must be a non-empty list",
                             reason="invalid_copy")

        def mutate():
            idx, _ = self._require_block(anchor_block_id)
            inserted = []
            pos = idx + 1
            for src in copied_blocks:
                btype = src.get("type")
                if btype == "paragraph":
                    block = {"type": "paragraph", "id": self._new_id("p"),
                             "style": src.get("style", "Normal"),
                             "runs": copy.deepcopy(src.get("runs") or []),
                             "text": self._paragraph_plain_text(src),
                             "bookmark": None, "commentRefs": [],
                             "pageBreakBefore": bool(src.get("pageBreakBefore", False))}
                    self.blocks.insert(pos, block)
                    inserted.append(block["id"])
                    pos += 1
                elif btype == "page_break":
                    block = {"type": "page_break", "id": self._new_id("pb")}
                    self.blocks.insert(pos, block)
                    inserted.append(block["id"])
                    pos += 1
                else:
                    raise ValueError(f"copy/paste of block type {btype!r} is not supported")
            return {"insertedBlockIds": inserted}
        return self._perform_change("paste blocks", mutate)

    # ---------------- EXT-F04 sections / headers-footers / page numbers / landscape ----------------
    def _legacy_header_template(self):
        return template_from_legacy((self.header or {}).get("text", ""))

    def _implicit_sections(self):
        return [make_default_section("section-0001",
                                     header_text=self._legacy_header_template(),
                                     page_numbering=default_page_numbering())]

    def _effective_sections(self):
        if self.f04 is not None:
            return copy.deepcopy(self.f04.get("sections") or [])
        return self._implicit_sections()

    def _ensure_f04_state(self):
        if self.f04 is not None:
            return
        break_count = sum(1 for b in self.blocks if b.get("type") == "section_break")
        sections = [make_default_section("section-0001",
                                         header_text=self._legacy_header_template())]
        for _ in range(break_count):
            sections.append(make_default_section(
                next_section_id(sections), page_numbering=default_page_numbering(True)))
        self.f04 = {"schema": SECTIONS_SCHEMA, "sections": sections}

    @staticmethod
    def _section_index(sections, section_id):
        if not isinstance(section_id, str) or not section_id:
            raise SectionsError("section_not_found", f"section {section_id!r} not found",
                                {"sectionId": section_id}, code="not_found")
        for i, section in enumerate(sections):
            if section.get("sectionId") == section_id:
                return i
        raise SectionsError("section_not_found", f"section {section_id!r} not found",
                            {"sectionId": section_id}, code="not_found")

    def add_section_break(self, after_block_id=None, before_block_id=None):
        if after_block_id is not None and before_block_id is not None:
            return self._err("validation_failed",
                             "provide after_block_id or before_block_id, not both",
                             reason="invalid_section_break_position")
        anchor_is_break = False
        if before_block_id is not None:
            idx, block = self._find_block(before_block_id)
            if block is None:
                return self._err("not_found", f"block {before_block_id!r} not found",
                                 reason="block_not_found",
                                 details={"blockId": before_block_id})
            if idx == 0:
                return self._err("validation_failed",
                                 "a section break cannot be placed at document start",
                                 reason="section_break_at_start")
            insert_pos = idx
        elif after_block_id is not None:
            idx, block = self._find_block(after_block_id)
            if block is None:
                return self._err("not_found", f"block {after_block_id!r} not found",
                                 reason="block_not_found",
                                 details={"blockId": after_block_id})
            insert_pos = idx + 1
            anchor_is_break = block.get("type") == "section_break"
        else:
            if not self.blocks:
                return self._err("validation_failed",
                                 "cannot add a section break to an empty document",
                                 reason="section_break_at_start")
            insert_pos = len(self.blocks)

        def mutate():
            self._ensure_f04_state()
            k = sum(1 for b in self.blocks[:insert_pos]
                    if b.get("type") == "section_break")
            sections = self.f04["sections"]
            new_id = next_section_id(sections)
            new_section = make_default_section(
                new_id, page_numbering=default_page_numbering(True))
            # Normally the new section follows section k.  When inserting right
            # after an existing break, that break's following section (index k)
            # keeps its content/properties and shifts right; the new empty
            # section goes before it.
            sections.insert(k if anchor_is_break else k + 1, new_section)
            sb = {"type": "section_break", "id": self._new_id("sb")}
            self.blocks.insert(insert_pos, sb)
            return {"blockId": sb["id"], "sectionId": new_id,
                    "sectionCount": len(sections),
                    "sectionIds": [s["sectionId"] for s in sections]}
        res = self._perform_change("add section break", mutate)
        if res.get("ok") and res.get("result") is not None:
            res["sectionBreakId"] = res["result"].get("blockId")
            res["sectionId"] = res["result"].get("sectionId")
        return res

    def update_section(self, section_id, orientation=None, margins=None,
                       header_text=None, footer_text=None, page_numbering=None,
                       name=None, title=None, **extra):
        if extra:
            return self._err("validation_failed", "unknown section field(s)",
                             reason="unknown_section_field",
                             details={"fields": sorted(extra)})
        if title is not None:
            if name is not None:
                return self._err("validation_failed",
                                 "provide name or title, not both",
                                 reason="invalid_section_name",
                                 details={"name": name, "title": title})
            name = title
        sections = self._effective_sections()
        try:
            idx = self._section_index(sections, section_id)
        except SectionsError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        has_changes = any(v is not None for v in (
            orientation, margins, header_text, footer_text, page_numbering, name))
        cur = sections[idx]
        if not has_changes:
            return ok(sessionId=self.session_id,
                      documentVersion=self.document_version, noChange=True,
                      sectionId=section_id, section=copy.deepcopy(cur),
                      changedFields=[])
        try:
            updated = copy.deepcopy(cur)
            if orientation is not None:
                updated["orientation"] = normalize_orientation(orientation)
            if margins is not None:
                updated["margins"] = normalize_margins(margins, updated["margins"])
            if header_text is not None:
                updated["headerText"] = normalize_template(header_text, "headerText")
            if footer_text is not None:
                updated["footerText"] = normalize_template(footer_text, "footerText")
            if page_numbering is not None:
                updated["pageNumbering"] = normalize_page_numbering(
                    page_numbering, updated["pageNumbering"])
            if name is not None:
                updated["name"] = normalize_section_name(name)
            updated = canonical_section(updated)
        except SectionsError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        if updated == cur:
            return ok(sessionId=self.session_id,
                      documentVersion=self.document_version, noChange=True,
                      sectionId=section_id, section=copy.deepcopy(updated),
                      changedFields=[])

        def mutate():
            self._ensure_f04_state()
            fsecs = self.f04["sections"]
            cidx = self._section_index(fsecs, section_id)
            old = copy.deepcopy(fsecs[cidx])
            fsecs[cidx] = copy.deepcopy(updated)
            if cidx == 0:
                self.header["text"] = updated["headerText"]
            changed = sorted(k for k in updated if updated.get(k) != old.get(k))
            return {"sectionId": section_id, "section": copy.deepcopy(updated),
                    "changedFields": changed}
        res = self._perform_change("update section", mutate)
        if res.get("ok") and res.get("result") is not None:
            res["sectionId"] = res["result"].get("sectionId")
            res["section"] = copy.deepcopy(res["result"].get("section"))
            res["changedFields"] = list(res["result"].get("changedFields") or [])
        return res

    def configure_section(self, section_id, **kwargs):
        return self.update_section(section_id, **kwargs)

    def set_section_header_footer(self, section_id, header_text=None,
                                  footer_text=None):
        return self.update_section(section_id, header_text=header_text,
                                   footer_text=footer_text)

    def set_section_page_numbering(self, section_id, restart_at=None,
                                   continue_from_previous=None, format=None):
        return self.set_page_numbering(
            section_id, restart_at=restart_at,
            continue_from_previous=continue_from_previous, format=format)

    def set_section_orientation(self, section_id, orientation):
        if orientation is None:
            return self._err("validation_failed",
                             "orientation must be portrait or landscape",
                             reason="invalid_orientation",
                             details={"orientation": orientation})
        return self.update_section(section_id, orientation=orientation)

    def set_section_margins(self, section_id, margins):
        return self.update_section(section_id, margins=margins)

    def set_page_numbering(self, section_id, restart_at=None,
                           continue_from_previous=None, format=None, **extra):
        if extra:
            return self._err("validation_failed", "unknown page numbering field(s)",
                             reason="invalid_page_numbering",
                             details={"fields": sorted(extra)})
        sections = self._effective_sections()
        try:
            idx = self._section_index(sections, section_id)
            raw = page_numbering_from_args(
                restart_at=restart_at,
                continue_from_previous=continue_from_previous,
                fmt=format, base=sections[idx]["pageNumbering"])
        except SectionsError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        return self.update_section(section_id, page_numbering=raw)

    def page_plan(self):
        self._refresh_texts()
        sections = self._effective_sections()
        try:
            plan = build_page_plan(self.blocks, sections, self.resolve_style,
                                   self.page_units, self.page_capacity)
        except SectionsError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        resp = ok(sessionId=self.session_id,
                        documentVersion=self.document_version)
        resp.update(copy.deepcopy(plan))
        return resp

    def list_sections(self):
        plan_resp = self.page_plan()
        if not plan_resp.get("ok"):
            return plan_resp
        return ok(
            sessionId=self.session_id, documentVersion=self.document_version,
            count=len(plan_resp["sections"]),
            sections=copy.deepcopy(plan_resp["sections"]),
            pageCount=plan_resp["pageCount"],
            sectionBreakIds=copy.deepcopy(plan_resp["sectionBreakIds"]),
            pagePlanDigest=plan_resp["planDigest"])

    def section_layout(self, section_id=None):
        plan_resp = self.page_plan()
        if not plan_resp.get("ok"):
            return plan_resp
        if section_id is None:
            return ok(
                sessionId=self.session_id, documentVersion=self.document_version,
                count=len(plan_resp["sections"]),
                sections=copy.deepcopy(plan_resp["sections"]),
                pageCount=plan_resp["pageCount"],
                sectionBreakIds=copy.deepcopy(plan_resp["sectionBreakIds"]),
                pagePlanDigest=plan_resp["planDigest"])
        section = next((s for s in plan_resp["sections"]
                        if s["sectionId"] == section_id), None)
        if section is None:
            return self._err("not_found", f"section {section_id!r} not found",
                             reason="section_not_found",
                             details={"sectionId": section_id})
        pages = [copy.deepcopy(p) for p in plan_resp["pages"]
                 if p["sectionId"] == section_id]
        return ok(
            sessionId=self.session_id, documentVersion=self.document_version,
            section=copy.deepcopy(section), pages=pages,
            pageCount=len(pages), pagePlanDigest=plan_resp["planDigest"])

    def get_section(self, section_id):
        plan_resp = self.page_plan()
        if not plan_resp.get("ok"):
            return plan_resp
        section = next((s for s in plan_resp["sections"]
                        if s["sectionId"] == section_id), None)
        if section is None:
            return self._err("not_found", f"section {section_id!r} not found",
                             reason="section_not_found",
                             details={"sectionId": section_id})
        return ok(sessionId=self.session_id,
                        documentVersion=self.document_version,
                        section=copy.deepcopy(section))

    # ---------------- comments / header / tables ----------------
    def set_header(self, text, style="Header"):
        if style not in self.styles:
            return self._err("invalid_request", f"style {style!r} not found",
                             reason="style_not_found")
        raw_text = str(text)
        try:
            normalized = normalize_template(raw_text, "headerText")
        except SectionsError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)

        def mutate():
            self.header = {"text": raw_text, "style": style}
            if self.f04 is not None and self.f04.get("sections"):
                sections = self.f04["sections"]
                updated = copy.deepcopy(sections[0])
                updated["headerText"] = normalized
                sections[0] = canonical_section(updated)
            return {"header": copy.deepcopy(self.header)}
        return self._perform_change("set header", mutate)

    # ---------------- comments / replies / review (F05) ----------------
    def _comment_exists(self, comment_id):
        if any(c.get("commentId") == comment_id for c in self.comments):
            return True
        if self.review:
            if any(c.get("commentId") == comment_id
                   for c in self.review.get("comments") or []):
                return True
            if any(r.get("replyId") == comment_id
                   for r in self.review.get("replies") or []):
                return True
        return False

    def add_comment(self, target_block_id=None, text=None, author="审阅者",
                    initials="R", comment_id=None, start=None, end=None,
                    block_id=None):
        if block_id is not None:
            if target_block_id is not None and target_block_id != block_id:
                return self._err("validation_failed",
                                 "provide target_block_id or block_id, not both",
                                 reason="invalid_comment_target")
            target_block_id = block_id
        if start is not None or end is not None:
            if start is None or end is None:
                return self._err("validation_failed",
                                 "range comment requires both start and end",
                                 reason="invalid_comment_range",
                                 details={"start": start, "end": end})
            return self.add_comment_range(target_block_id, start, end, text,
                                          author, initials, comment_id)
        if not isinstance(target_block_id, str) or not target_block_id:
            return self._err("validation_failed",
                             "target_block_id must be a non-empty string",
                             reason="invalid_comment_target",
                             details={"targetBlockId": repr(target_block_id)})
        _idx, block = self._find_block(target_block_id)
        if block is None:
            return self._err("not_found", f"block {target_block_id!r} not found",
                             reason="block_not_found",
                             details={"blockId": target_block_id})
        try:
            normalize_comment_text(text)
            normalize_author(author)
            normalize_initials(initials)
            if comment_id is not None:
                normalize_comment_id(comment_id)
        except ReviewError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        if comment_id is not None and self._comment_exists(comment_id):
            return self._err("validation_failed",
                             f"duplicate comment id {comment_id!r}",
                             reason="duplicate_comment_id",
                             details={"commentId": comment_id})

        def mutate():
            cid = comment_id or self._new_id("c")
            if self._comment_exists(cid):
                raise ReviewError("duplicate_comment_id",
                                  f"duplicate comment id {cid!r}",
                                  {"commentId": cid})
            block_cur = self._find_block(target_block_id)[1]
            if block_cur is None:
                raise ReviewError("block_not_found",
                                  f"block {target_block_id!r} not found",
                                  {"blockId": target_block_id}, code="not_found")
            comment = {"commentId": cid, "author": str(author),
                       "initials": str(initials), "text": str(text),
                       "targetBlockId": target_block_id}
            self.comments.append(comment)
            block_cur.setdefault("commentRefs", [])
            if cid not in block_cur["commentRefs"]:
                block_cur["commentRefs"].append(cid)
            if self.review is not None:
                self.review["commentOrder"].append(cid)
            return {"commentId": cid, "targetBlockId": target_block_id}
        return self._perform_change("add comment", mutate)

    def add_comment_range(self, block_id, start, end, text, author="审阅者",
                          initials="R", comment_id=None):
        if not isinstance(block_id, str) or not block_id:
            return self._err("validation_failed",
                             "block_id must be a non-empty string",
                             reason="invalid_comment_anchor",
                             details={"blockId": repr(block_id)})
        _idx, block = self._find_block(block_id)
        if block is None:
            return self._err("not_found", f"block {block_id!r} not found",
                             reason="block_not_found", details={"blockId": block_id})
        if block.get("type") != "paragraph":
            return self._err("validation_failed",
                             "range comment requires a paragraph block",
                             reason="invalid_comment_anchor",
                             details={"blockId": block_id,
                                      "blockType": block.get("type")})
        block_text = self._paragraph_plain_text(block)
        try:
            author_v = normalize_author(author)
            initials_v = normalize_initials(initials)
            text_v = normalize_comment_text(text)
            start_v, end_v = normalize_offsets(start, end, len(block_text))
            if comment_id is not None:
                comment_id = normalize_comment_id(comment_id)
        except ReviewError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        if comment_id is not None and self._comment_exists(comment_id):
            return self._err("validation_failed",
                             f"duplicate comment id {comment_id!r}",
                             reason="duplicate_comment_id",
                             details={"commentId": comment_id})

        def mutate():
            review = self._ensure_review()
            cid = comment_id or self._new_id("c")
            if self._comment_exists(cid):
                raise ReviewError("duplicate_comment_id",
                                  f"duplicate comment id {cid!r}",
                                  {"commentId": cid})
            cur_block = self._find_block(block_id)[1]
            if cur_block is None or cur_block.get("type") != "paragraph":
                raise ReviewError("invalid_comment_anchor",
                                  "range comment requires a paragraph block",
                                  {"blockId": block_id})
            cur_text = self._paragraph_plain_text(cur_block)
            record = make_range_comment(cid, block_id, start_v, end_v, cur_text,
                                        text_v, author_v, initials_v)
            review["comments"].append(record)
            review["commentOrder"].append(cid)
            return {"commentId": cid, "blockId": block_id, "start": start_v,
                    "end": end_v, "selectedText": record["selectedText"],
                    "comment": copy.deepcopy(record)}
        res = self._perform_change("add range comment", mutate)
        if res.get("ok") and res.get("result") is not None:
            res.update({"commentId": res["result"].get("commentId"),
                        "comment": copy.deepcopy(res["result"].get("comment")),
                        "blockId": res["result"].get("blockId"),
                        "selectedText": res["result"].get("selectedText")})
        return res

    def reply_to_comment(self, comment_id, text, author="审阅者", initials="R",
                         reply_id=None):
        if not isinstance(comment_id, str) or not comment_id:
            return self._err("not_found", f"comment {comment_id!r} not found",
                             reason="comment_not_found",
                             details={"commentId": repr(comment_id)})
        target = find_root_comment(self.comments, self.review, comment_id)
        if target is None:
            return self._err("not_found", f"comment {comment_id!r} not found",
                             reason="comment_not_found",
                             details={"commentId": comment_id})
        try:
            author_v = normalize_author(author)
            initials_v = normalize_initials(initials)
            text_v = normalize_reply_text(text)
            if reply_id is not None:
                if not isinstance(reply_id, str) or not reply_id:
                    raise ReviewError("invalid_reply_id",
                                      "replyId must be a non-empty string",
                                      {"replyId": repr(reply_id)})
                if any(r.get("replyId") == reply_id
                       for r in ((self.review or {}).get("replies") or []))                         or self._comment_exists(reply_id):
                    raise ReviewError("duplicate_reply_id",
                                      f"duplicate reply id {reply_id!r}",
                                      {"replyId": reply_id})
        except ReviewError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        root_id = target["rootCommentId"]
        parent_id = target["parentCommentId"]

        def mutate():
            review = self._ensure_review()
            rid = reply_id or self._new_id("rp")
            if any(r.get("replyId") == rid for r in review["replies"])                     or self._comment_exists(rid):
                raise ReviewError("duplicate_reply_id",
                                  f"duplicate reply id {rid!r}",
                                  {"replyId": rid})
            rec = make_reply(rid, root_id, parent_id, text_v, author_v, initials_v)
            review["replies"].append(rec)
            return {"replyId": rid, "rootCommentId": root_id,
                    "parentCommentId": parent_id, "reply": copy.deepcopy(rec),
                    "replyCount": len(replies_for_root(review, root_id))}
        res = self._perform_change("reply to comment", mutate)
        if res.get("ok") and res.get("result") is not None:
            res.update({"replyId": res["result"].get("replyId"),
                        "reply": copy.deepcopy(res["result"].get("reply")),
                        "rootCommentId": res["result"].get("rootCommentId"),
                        "parentCommentId": res["result"].get("parentCommentId"),
                        "replyCount": res["result"].get("replyCount")})
        return res

    def get_comment(self, comment_id):
        kind, rec = find_comment_record(self.comments, self.review, comment_id)
        if rec is None:
            return self._err("not_found", f"comment {comment_id!r} not found",
                             reason="comment_not_found",
                             details={"commentId": comment_id})
        view = comment_view(kind, rec, self.review, self._text_block_map())
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  comment=view, replies=copy.deepcopy(view["replies"]))

    def comment_thread(self, comment_id):
        target = find_root_comment(self.comments, self.review, comment_id)
        if target is None:
            return self._err("not_found", f"comment {comment_id!r} not found",
                             reason="comment_not_found",
                             details={"commentId": comment_id})
        view = comment_view(target["kind"], target["record"], self.review,
                            self._text_block_map())
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  rootCommentId=target["rootCommentId"], comment=view,
                  replies=copy.deepcopy(view["replies"]),
                  replyCount=view["replyCount"], threadSize=1 + view["replyCount"])

    def list_comments(self, block_id=None):
        if block_id is not None and (not isinstance(block_id, str) or not block_id):
            return self._err("validation_failed",
                             "block_id filter must be a non-empty string",
                             reason="invalid_comment_target",
                             details={"blockId": repr(block_id)})
        views = list_comment_views(self.comments, self.review,
                                   self._text_block_map(), block_id=block_id)
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  count=len(views), comments=views)

    # ---------------- track changes / revisions (F05) ----------------
    def get_track_changes(self):
        review = self.review or {}
        revs = review.get("revisions") or []
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  trackChanges=bool(review.get("trackChanges")),
                  reviewAuthor=review.get("reviewAuthor") or DEFAULT_REVIEW_AUTHOR,
                  pendingRevisionCount=sum(1 for r in revs
                                           if r.get("status") == "pending"),
                  totalRevisionCount=len(revs), reviewUsed=self.review is not None)

    def enable_track_changes(self, enabled=True, author=None):
        if not isinstance(enabled, bool):
            return self._err("validation_failed",
                             "enabled must be a boolean",
                             reason="invalid_track_changes_flag",
                             details={"enabled": repr(enabled)})
        author_v = None
        if author is not None:
            try:
                author_v = normalize_author(author)
            except ReviewError as exc:
                return self._err(exc.code, exc.message, reason=exc.reason,
                                 details=exc.details)
        if self.review is None and not enabled and author_v is None:
            body = {"trackChanges": False,
                    "reviewAuthor": DEFAULT_REVIEW_AUTHOR,
                    "pendingRevisionCount": 0}
            return ok(sessionId=self.session_id,
                      documentVersion=self.document_version, noChange=True,
                      result=body, **body)

        def mutate():
            review = self._ensure_review()
            review["trackChanges"] = enabled
            if author_v is not None:
                review["reviewAuthor"] = author_v
            return {"trackChanges": bool(review["trackChanges"]),
                    "reviewAuthor": review["reviewAuthor"],
                    "pendingRevisionCount": self._pending_revision_count()}
        res = self._perform_change(
            "enable track changes" if enabled else "disable track changes", mutate)
        if res.get("ok"):
            body = res.get("result") or {
                "trackChanges": self._tracking_enabled(),
                "reviewAuthor": self._review_author(),
                "pendingRevisionCount": self._pending_revision_count()}
            res["result"] = copy.deepcopy(body)
            res.update(body)
        return res

    def set_review_author(self, author):
        try:
            author_v = normalize_author(author)
        except ReviewError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)

        def mutate():
            review = self._ensure_review()
            review["reviewAuthor"] = author_v
            return {"reviewAuthor": review["reviewAuthor"],
                    "trackChanges": bool(review.get("trackChanges")),
                    "pendingRevisionCount": self._pending_revision_count()}
        res = self._perform_change("set review author", mutate)
        if res.get("ok"):
            body = res.get("result") or {
                "reviewAuthor": self._review_author(),
                "trackChanges": self._tracking_enabled(),
                "pendingRevisionCount": self._pending_revision_count()}
            res["result"] = copy.deepcopy(body)
            res.update(body)
        return res

    def list_revisions(self, status=None, block_id=None):
        if status is not None and status not in ("pending", "accepted", "rejected"):
            return self._err("validation_failed",
                             "status must be pending, accepted or rejected",
                             reason="invalid_revision_status",
                             details={"status": repr(status)})
        if block_id is not None and (not isinstance(block_id, str) or not block_id):
            return self._err("validation_failed",
                             "block_id filter must be a non-empty string",
                             reason="invalid_revision_target",
                             details={"blockId": repr(block_id)})
        revs = [copy.deepcopy(r)
                for r in ((self.review or {}).get("revisions") or [])
                if (status is None or r.get("status") == status)
                and (block_id is None or r.get("blockId") == block_id)]
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  count=len(revs), revisions=revs,
                  pendingRevisionCount=self._pending_revision_count())

    def _find_revision(self, revision_id):
        if not isinstance(revision_id, str) or not revision_id:
            raise ReviewError("invalid_revision_id",
                              "revisionId must be a non-empty string",
                              {"revisionId": repr(revision_id)})
        for rev in ((self.review or {}).get("revisions") or []):
            if rev.get("revisionId") == revision_id:
                return rev
        raise ReviewError("revision_not_found",
                          f"revision {revision_id!r} not found",
                          {"revisionId": revision_id}, code="not_found")

    def _resolve_revision(self, revision_id, mode):
        try:
            rev = self._find_revision(revision_id)
        except ReviewError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        if rev.get("status") != "pending":
            return self._err("validation_failed",
                             "revision is already resolved",
                             reason="revision_already_resolved",
                             details={"revisionId": revision_id,
                                      "status": rev.get("status")})

        def mutate():
            cur = self._find_revision(revision_id)
            self._resolve_pending_revision(cur, mode)
            return {"revisionId": cur["revisionId"], "status": cur["status"],
                    "type": cur["type"], "blockId": cur["blockId"],
                    "start": cur["start"], "end": cur["end"], "text": cur["text"],
                    "accepted": mode == "accept", "rejected": mode == "reject",
                    "pendingRevisionCount": self._pending_revision_count()}
        res = self._perform_change(
            "accept revision" if mode == "accept" else "reject revision", mutate)
        if res.get("ok") and res.get("result") is not None:
            res.update({"revisionId": res["result"]["revisionId"],
                        "status": res["result"]["status"],
                        "revision": copy.deepcopy(self._find_revision(revision_id)),
                        "pendingRevisionCount": res["result"]["pendingRevisionCount"]})
        return res

    def accept_revision(self, revision_id):
        return self._resolve_revision(revision_id, "accept")

    def reject_revision(self, revision_id):
        return self._resolve_revision(revision_id, "reject")

    def _resolve_all_revisions(self, mode):
        pending = [r for r in ((self.review or {}).get("revisions") or [])
                   if r.get("status") == "pending"]
        if not pending:
            body = {"accepted": [], "rejected": [], "resolvedCount": 0,
                    "pendingRevisionCount": 0}
            return ok(sessionId=self.session_id,
                      documentVersion=self.document_version, noChange=True,
                      result=body, **body)

        def mutate():
            block_order = {b.get("id"): i for i, b in enumerate(self.blocks)}
            indexed = [(i, r) for i, r in enumerate(self.review["revisions"])
                       if r.get("status") == "pending"]
            ordered = sorted(indexed, key=lambda pair: (
                block_order.get(pair[1].get("blockId"), 10 ** 9),
                -int(pair[1].get("start", 0)), pair[0]))
            done = []
            for _i, rev in ordered:
                cur = self._find_revision(rev["revisionId"])
                self._resolve_pending_revision(cur, mode)
                done.append(cur["revisionId"])
            return {"accepted": done if mode == "accept" else [],
                    "rejected": done if mode == "reject" else [],
                    "resolvedCount": len(done),
                    "pendingRevisionCount": self._pending_revision_count()}
        res = self._perform_change(
            "accept all revisions" if mode == "accept" else "reject all revisions",
            mutate)
        if res.get("ok"):
            body = res.get("result") or {"accepted": [], "rejected": [],
                                         "resolvedCount": 0,
                                         "pendingRevisionCount": self._pending_revision_count()}
            res["result"] = copy.deepcopy(body)
            res.update({"accepted": list(body.get("accepted", [])),
                        "rejected": list(body.get("rejected", [])),
                        "resolvedCount": body.get("resolvedCount", 0),
                        "pendingRevisionCount": body.get("pendingRevisionCount", 0)})
        return res

    def accept_all_revisions(self):
        return self._resolve_all_revisions("accept")

    def reject_all_revisions(self):
        return self._resolve_all_revisions("reject")

    def insert_table(self, rows, caption_title="数据表", header_row=True,
                     after_block_id=None, bookmark=None, style="TableText"):
        if not isinstance(rows, list) or not rows:
            return self._err("invalid_request", "table rows are required", reason="invalid_table")
        cols = None
        clean = []
        for row in rows:
            if not isinstance(row, list) or not row:
                return self._err("invalid_request", "each table row must be a non-empty list",
                                 reason="invalid_table")
            if cols is None:
                cols = len(row)
            if len(row) != cols:
                return self._err("invalid_request", "table rows must be rectangular",
                                 reason="invalid_table")
            clean.append([str(c) for c in row])
        if style not in self.styles:
            return self._err("invalid_request", f"style {style!r} not found",
                             reason="style_not_found")

        def mutate():
            block = {"type": "table", "id": self._new_id("t"), "style": style,
                     "captionTitle": str(caption_title), "caption": "",
                     "bookmark": bookmark, "_autoBookmark": bookmark is None,
                     "headerRow": bool(header_row), "rows": clean}
            if after_block_id is None:
                self.blocks.append(block)
            else:
                idx, _ = self._require_block(after_block_id)
                self.blocks.insert(idx + 1, block)
            self._renumber_captions()
            return {"blockId": block["id"], "caption": block["caption"],
                    "bookmark": block["bookmark"], "rows": len(clean), "columns": cols}
        return self._perform_change("insert table", mutate)

    # ---------------- fields (F02) ----------------
    def _validate_binding(self, binding):
        if not isinstance(binding, dict):
            raise ValueError("field binding must be an object")
        for key in ("sourceId", "resultVersion", "inputDigest", "value"):
            if key not in binding:
                raise ValueError(f"field binding missing {key!r}")
        value = binding.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
            raise ValueError("field binding value must be a finite number")
        if not isinstance(binding.get("inputDigest"), str) or not binding["inputDigest"]:
            raise ValueError("field binding inputDigest must be non-empty string")
        return copy.deepcopy(binding)

    def _format_field_value(self, field, value):
        decimals = int(field.get("decimals", 11))
        if field.get("fieldName") == "pValue":
            return format(float(value), ".%df" % decimals)
        return format(float(value), ".%dg" % max(1, decimals))

    def _field_text(self, field):
        label = field.get("label") or ("P" if field.get("fieldName") == "pValue" else field.get("fieldName"))
        if field.get("dynamic") and field.get("stale"):
            return f"{label} = [待刷新：绑定 {field['binding'].get('resultVersion')}，源 {field.get('pendingVersion', '?')}]"
        value = field.get("binding", {}).get("value")
        try:
            formatted = self._format_field_value(field, value)
        except (TypeError, ValueError):
            formatted = str(value)
        if field.get("frozen"):
            return f"{label} = {formatted}（冻结副本，来源 {field['binding'].get('resultVersion')}）"
        return f"{label} = {formatted}"

    def _sync_field_texts(self):
        for block in self.blocks:
            if block.get("type") == "paragraph":
                block["text"] = self._paragraph_plain_text(block)

    def insert_field(self, binding, frozen=False, field_name="pValue", label=None,
                     style=None, after_block_id=None, in_paragraph_id=None, decimals=11,
                     field_id=None):
        try:
            binding = self._validate_binding(binding)
        except ValueError as exc:
            return self._err("invalid_request", str(exc), reason="invalid_field_binding")
        if field_id is not None and field_id in self.fields:
            return self._err("invalid_command", f"duplicate field id {field_id!r}",
                             reason="duplicate_field")

        def mutate():
            fid = field_id or self._new_id("fld")
            field = {"fieldId": fid, "fieldName": field_name,
                     "label": label if label is not None else ("P" if field_name == "pValue" else field_name),
                     "dynamic": not frozen, "frozen": bool(frozen),
                     "binding": copy.deepcopy(binding), "sourceId": binding["sourceId"],
                     "decimals": int(decimals), "stale": False, "pendingVersion": None,
                     "style": style or ("FrozenField" if frozen else "DynField")}
            self.fields[fid] = field
            run = {"type": "field", "fieldId": fid}
            if in_paragraph_id is not None:
                idx, block = self._require_block(in_paragraph_id)
                if block.get("type") != "paragraph":
                    raise ValueError("in_paragraph_id must be a paragraph")
                block.setdefault("runs", []).append(run)
                block.setdefault("commentRefs", [])
                paragraph_id = in_paragraph_id
            else:
                pstyle = field["style"]
                if pstyle not in self.styles:
                    raise ValueError(f"style {pstyle!r} not found")
                block = {"type": "paragraph", "id": self._new_id("p"), "style": pstyle,
                         "runs": [run], "text": "", "bookmark": None, "commentRefs": [],
                         "pageBreakBefore": False}
                if after_block_id is None:
                    self.blocks.append(block)
                else:
                    idx, _ = self._require_block(after_block_id)
                    self.blocks.insert(idx + 1, block)
                paragraph_id = block["id"]
            field["paragraphId"] = paragraph_id
            self._sync_field_texts()
            return {"fieldId": fid, "paragraphId": paragraph_id,
                    "display": self._field_text(field), "frozen": bool(frozen)}
        res = self._perform_change("insert field", mutate)
        if res.get("ok"):
            field = self.fields.get((res.get("result") or {}).get("fieldId"))
            if field:
                res["display"] = self._field_text(field)
        return res

    def freeze_field(self, field_id, style="FrozenField"):
        if field_id not in self.fields:
            return self._err("not_found", f"field {field_id!r} not found", reason="not_found")
        src = self.fields[field_id]
        if src.get("frozen"):
            return self._err("invalid_command", "field is already frozen", reason="already_frozen")
        if style not in self.styles:
            return self._err("invalid_request", f"style {style!r} not found",
                             reason="style_not_found")
        para_idx, para = self._find_block(src.get("paragraphId"))
        if para is None:
            return self._err("not_found", "field paragraph not found", reason="not_found")

        def mutate():
            fid = self._new_id("fld")
            binding = copy.deepcopy(src["binding"])
            field = {"fieldId": fid, "fieldName": src.get("fieldName"),
                     "label": src.get("label"), "dynamic": False, "frozen": True,
                     "binding": binding, "sourceId": binding["sourceId"],
                     "decimals": src.get("decimals", 11), "stale": False,
                     "pendingVersion": None, "style": style}
            self.fields[fid] = field
            block = {"type": "paragraph", "id": self._new_id("p"), "style": style,
                     "runs": [{"type": "field", "fieldId": fid}], "text": "",
                     "bookmark": None, "commentRefs": [], "pageBreakBefore": False}
            field["paragraphId"] = block["id"]
            self.blocks.insert(para_idx + 1, block)
            self._sync_field_texts()
            return {"fieldId": fid, "paragraphId": block["id"],
                    "display": self._field_text(field)}
        return self._perform_change("freeze field", mutate)

    def field_display(self, field_id):
        self._sync_field_texts()
        field = self.fields.get(field_id)
        if field is None:
            return self._err("not_found", f"field {field_id!r} not found", reason="not_found")
        binding = field.get("binding") or {}
        stale = bool(field.get("dynamic") and field.get("stale"))
        return ok(sessionId=self.session_id, fieldId=field_id,
                  fieldName=field.get("fieldName"), label=field.get("label"),
                  dynamic=bool(field.get("dynamic")), frozen=bool(field.get("frozen")),
                  stale=stale, staleReason=("version_mismatch" if stale else None),
                  display=self._field_text(field), value=(None if stale else binding.get("value")),
                  bindingVersion=binding.get("resultVersion"),
                  pendingVersion=field.get("pendingVersion"),
                  inputDigest=binding.get("inputDigest"),
                  method=binding.get("method"), parameters=copy.deepcopy(binding.get("parameters")),
                  precision={"decimals": int(field.get("decimals", 11))},
                  paragraphId=field.get("paragraphId"),
                  style=(self._find_block(field.get("paragraphId"))[1] or {}).get("style"))

    def locate_field(self, field_id):
        res = self.field_display(field_id)
        if not res.get("ok"):
            return res
        field = self.fields[field_id]
        binding = field.get("binding") or {}
        refs = []
        for ref in binding.get("inputRefs") or []:
            if isinstance(ref, dict):
                locator = ref.get("locator") or ref.get("range") or ref.get("object")
                if locator:
                    refs.append(locator)
            elif isinstance(ref, str):
                refs.append(ref)
        if binding.get("sourceLocator") and binding["sourceLocator"] not in refs:
            refs.append(binding["sourceLocator"])
        res["locate"] = {"fieldId": field_id, "display": res["display"],
                         "sourceRefs": refs,
                         "inputVersion": binding.get("resultVersion"),
                         "inputDigest": binding.get("inputDigest"),
                         "method": binding.get("method"),
                         "parameters": copy.deepcopy(binding.get("parameters")),
                         "frozen": bool(field.get("frozen")),
                         "stale": res["stale"],
                         "pendingVersion": res.get("pendingVersion")}
        return res

    # ---------------- graph images (F03) ----------------
    def _validate_graph_binding(self, binding):
        if not isinstance(binding, dict):
            raise ValueError("graph binding must be an object")
        for key in ("sourceId", "resultVersion", "inputDigest", "graph"):
            if key not in binding:
                raise ValueError(f"graph binding missing {key!r}")
        graph = binding["graph"]
        summary = extract_graph_summary(graph)
        gv = graph.get("resultVersion")
        gd = graph.get("inputDigest")
        if gv is not None and gv != binding["resultVersion"]:
            raise ValueError("graph resultVersion does not match binding resultVersion")
        if gd is not None and gd != binding["inputDigest"]:
            raise ValueError("graph inputDigest does not match binding inputDigest")
        png = render_graph_png(graph)
        return copy.deepcopy(binding), summary, png

    def _caption_text(self, block):
        btype = block.get("type")
        if btype == "image":
            number = block.get("figureNumber")
            text = f"图 {number} {block.get('captionTitle', '')}".strip()
            if block.get("frozen"):
                text += f"（冻结副本，来源 {block['binding'].get('resultVersion')}）"
            elif block.get("stale"):
                text += f"（待刷新：绑定 {block['binding'].get('resultVersion')}，源 {block.get('pendingVersion', '?')}）"
            return text
        if btype == "table":
            number = block.get("tableNumber")
            return f"表 {number} {block.get('captionTitle', '')}".strip()
        return ""

    def _renumber_captions(self):
        fig = 0
        tbl = 0
        for block in self.blocks:
            if block.get("type") == "image":
                fig += 1
                block["figureNumber"] = fig
                if block.get("_autoBookmark") or not block.get("bookmark"):
                    block["bookmark"] = f"fig_{fig}"
                block["caption"] = self._caption_text(block)
            elif block.get("type") == "table":
                tbl += 1
                block["tableNumber"] = tbl
                if block.get("_autoBookmark") or not block.get("bookmark"):
                    block["bookmark"] = f"tbl_{tbl}"
                block["caption"] = self._caption_text(block)

    def insert_graph(self, graph_binding, frozen=False, caption_title="两组均值",
                     after_block_id=None, width_emu=1905000, height_emu=1143000,
                     bookmark=None):
        try:
            binding, summary, png = self._validate_graph_binding(graph_binding)
        except ValueError as exc:
            return self._err("invalid_request", str(exc), reason="invalid_graph_binding")

        def mutate():
            block = {"type": "image", "id": self._new_id("img"),
                     "kind": "frozen" if frozen else "dynamic", "frozen": bool(frozen),
                     "captionTitle": str(caption_title), "caption": "",
                     "captionStyle": "Caption", "bookmark": bookmark,
                     "_autoBookmark": bookmark is None,
                     "widthEmu": int(width_emu), "heightEmu": int(height_emu),
                     "sourceId": binding["sourceId"], "binding": copy.deepcopy(binding),
                     "graphData": summary, "pngBase64": b64(png),
                     "pngSha256": png_info(png)["sha256"], "stale": False,
                     "pendingVersion": None}
            if after_block_id is None:
                self.blocks.append(block)
            else:
                idx, _ = self._require_block(after_block_id)
                self.blocks.insert(idx + 1, block)
            self._renumber_captions()
            return {"blockId": block["id"], "kind": block["kind"],
                    "caption": block["caption"], "bookmark": block["bookmark"],
                    "figureNumber": block["figureNumber"],
                    "pngSha256": block["pngSha256"]}
        return self._perform_change("insert graph", mutate)

    def freeze_graph_image(self, block_id, after_block_id=None):
        idx, src = self._find_block(block_id)
        if src is None or src.get("type") != "image":
            return self._err("not_found", f"image block {block_id!r} not found",
                             reason="not_found")
        if src.get("frozen"):
            return self._err("invalid_command", "image is already frozen", reason="already_frozen")

        def mutate():
            block = copy.deepcopy(src)
            block["id"] = self._new_id("img")
            block["kind"] = "frozen"
            block["frozen"] = True
            block["stale"] = False
            block["pendingVersion"] = None
            block["bookmark"] = None
            block["_autoBookmark"] = True
            block["caption"] = ""
            if after_block_id is None:
                insert_at = idx + 1
            else:
                insert_at, _ = self._require_block(after_block_id)
                insert_at += 1
            self.blocks.insert(insert_at, block)
            self._renumber_captions()
            return {"blockId": block["id"], "caption": block["caption"],
                    "bookmark": block["bookmark"], "figureNumber": block["figureNumber"],
                    "pngSha256": block["pngSha256"]}
        return self._perform_change("freeze graph image", mutate)

    def graph_images(self):
        self._refresh_texts()
        out = []
        for block in self.blocks:
            if block.get("type") == "image":
                out.append({"blockId": block["id"], "kind": block["kind"],
                            "frozen": bool(block.get("frozen")), "stale": bool(block.get("stale")),
                            "caption": block.get("caption"), "bookmark": block.get("bookmark"),
                            "figureNumber": block.get("figureNumber"),
                            "bindingVersion": block["binding"].get("resultVersion"),
                            "inputDigest": block["binding"].get("inputDigest"),
                            "pngSha256": block.get("pngSha256"),
                            "series": copy.deepcopy(block.get("graphData", {}).get("series", []))})
        return out

    def locate_graph(self, block_id):
        for item in self.graph_images():
            if item["blockId"] == block_id:
                block = self._find_block(block_id)[1]
                item["sourceId"] = block.get("sourceId")
                item["analysisSummary"] = copy.deepcopy(block.get("graphData", {}).get("analysisSummary"))
                item["pendingVersion"] = block.get("pendingVersion")
                return ok(sessionId=self.session_id, **item)
        return self._err("not_found", f"image block {block_id!r} not found", reason="not_found")

    # ---------------- source publish / refresh dynamic ----------------
    def publish_source(self, payload):
        if not isinstance(payload, dict) or not payload.get("sourceId"):
            return self._err("invalid_request", "source payload requires sourceId",
                             reason="invalid_source")
        for key in ("resultVersion", "inputDigest"):
            if key not in payload:
                return self._err("invalid_request", f"source payload missing {key}",
                                 reason="invalid_source")
        source_id = payload["sourceId"]
        self.sources[source_id] = copy.deepcopy(payload)
        stale_fields = []
        stale_images = []
        for fid, field in self.fields.items():
            if not field.get("dynamic") or field.get("sourceId") != source_id:
                continue
            b = field["binding"]
            if (b.get("resultVersion") != payload.get("resultVersion")
                    or b.get("inputDigest") != payload.get("inputDigest")):
                field["stale"] = True
                field["pendingVersion"] = payload.get("resultVersion")
                stale_fields.append({"fieldId": fid, "boundVersion": b.get("resultVersion"),
                                     "currentVersion": payload.get("resultVersion")})
            else:
                field["stale"] = False
                field["pendingVersion"] = None
        for block in self.blocks:
            if block.get("type") != "image" or block.get("frozen") or block.get("sourceId") != source_id:
                continue
            b = block["binding"]
            if (b.get("resultVersion") != payload.get("resultVersion")
                    or b.get("inputDigest") != payload.get("inputDigest")):
                block["stale"] = True
                block["pendingVersion"] = payload.get("resultVersion")
                stale_images.append({"blockId": block["id"], "boundVersion": b.get("resultVersion"),
                                     "currentVersion": payload.get("resultVersion")})
            else:
                block["stale"] = False
                block["pendingVersion"] = None
        self.version_counter += 1
        self.document_version = f"r{self.version_counter}"
        self._refresh_texts()
        if self.f06 is not None:
            self._sync_f06_state()
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  sourceId=source_id, staleFields=stale_fields, staleImages=stale_images)

    def refresh_dynamic(self):
        fields_updated = []
        images_updated = []
        errors = []
        for fid, field in self.fields.items():
            if not field.get("dynamic"):
                continue
            src = self.sources.get(field.get("sourceId"))
            if src is None:
                field["stale"] = True
                field["pendingVersion"] = "?"
                errors.append({"fieldId": fid, "reason": "source_missing"})
                continue
            old = field["binding"].get("resultVersion")
            new_binding = field["binding"]
            for key in ("sourceId", "resultVersion", "inputDigest", "value", "method",
                        "parameters", "inputRefs", "sourceLocator"):
                if key in src:
                    new_binding[key] = copy.deepcopy(src[key])
            # normalize value from explicit value key or pValue field
            if "value" not in src and isinstance(src.get("fields"), dict):
                pv = src["fields"].get("pValue")
                if isinstance(pv, dict) and "value" in pv:
                    new_binding["value"] = pv["value"]
            if not isinstance(new_binding.get("value"), (int, float)):
                # allow pValue nested in source.locator? mark stale
                field["stale"] = True
                continue
            field["binding"] = new_binding
            field["stale"] = False
            field["pendingVersion"] = None
            fields_updated.append({"fieldId": fid, "fromVersion": old,
                                   "toVersion": new_binding.get("resultVersion")})
        for block in self.blocks:
            if block.get("type") != "image" or block.get("frozen"):
                continue
            src = self.sources.get(block.get("sourceId"))
            if src is None:
                block["stale"] = True
                block["pendingVersion"] = "?"
                errors.append({"blockId": block["id"], "reason": "source_missing"})
                continue
            graph = src.get("graph") or src.get("graphPublic")
            if isinstance(graph, dict) and graph.get("schema") == "prism.graph.v1":
                try:
                    binding, summary, png = self._validate_graph_binding({
                        "sourceId": block.get("sourceId"),
                        "resultVersion": src.get("resultVersion"),
                        "inputDigest": src.get("inputDigest"),
                        "graph": graph})
                except ValueError as exc:
                    errors.append({"blockId": block["id"], "reason": str(exc)})
                    continue
                old = block["binding"].get("resultVersion")
                block["binding"] = binding
                block["graphData"] = summary
                block["pngBase64"] = b64(png)
                block["pngSha256"] = png_info(png)["sha256"]
                block["stale"] = False
                block["pendingVersion"] = None
                images_updated.append({"blockId": block["id"], "fromVersion": old,
                                       "toVersion": binding.get("resultVersion"),
                                       "pngSha256": block["pngSha256"]})
            else:
                block["stale"] = True
                errors.append({"blockId": block["id"], "reason": "graph_missing"})
        self._refresh_texts()
        if self.f06 is not None:
            self._sync_f06_state()
        self.version_counter += 1
        self.document_version = f"r{self.version_counter}"
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  fieldsUpdated=fields_updated, imagesUpdated=images_updated, errors=errors)

    # ---------------- bookmarks / layout / companion summaries ----------------
    def bookmarks(self):
        self._renumber_captions()
        names = [b.get("bookmark") for b in self.blocks if b.get("bookmark")]
        return names

    def validate_bookmarks(self):
        names = self.bookmarks()
        dup = sorted({n for n in names if names.count(n) > 1})
        return not dup, dup

    def layout(self):
        self._refresh_texts()
        try:
            resolve = self.resolve_style
        except ValueError as exc:
            return self._err("validation_failed", str(exc), reason="invalid_style")
        return compute_layout(self.blocks, resolve, self.page_units, self.page_capacity)

    def page_count(self):
        return self.layout()["pageCount"]

    def paragraph_order(self):
        self._refresh_texts()
        return [{"id": b["id"], "type": b["type"], "text": b.get("text") or b.get("caption", ""),
                 "style": b.get("style") or b.get("captionStyle")}
                for b in self.blocks if b["type"] in ("paragraph", "image", "table")]

    # ---------------- EXT-F06 references / block move / citations / TOC ----------------
    def _ensure_f06(self):
        self.f06 = ensure_refs_state(self.f06)
        return self.f06

    def _f06_anchor_items(self, block_id=None):
        out = []
        if not self.f06:
            return out
        for c in self.f06.get("citations") or []:
            if block_id is None or c.get("blockId") == block_id:
                out.append(("citation", c))
        for r in self.f06.get("crossRefs") or []:
            if block_id is None or r.get("blockId") == block_id:
                out.append(("crossRef", r))
        return out

    def _check_no_f06_anchors(self, block_id):
        if self._f06_anchor_items(block_id):
            raise OutlineError("reference_anchor_conflict",
                               "operation conflicts with inline citation/cross-reference anchors",
                               {"blockId": block_id})

    def _adjust_f06_anchors_for_edit(self, block_id, start, end, new_len):
        if self.f06 is None:
            return
        anchors = [rec for _kind, rec in self._f06_anchor_items(block_id)]
        if not anchors:
            return
        delta = int(new_len) - (int(end) - int(start))
        for rec in anchors:
            a, b = rec["start"], rec["end"]
            if start == end:
                overlap = a < start < b
            else:
                overlap = a < end and b > start
            if overlap:
                raise OutlineError("reference_anchor_conflict",
                                   "text edit overlaps an inline reference anchor",
                                   {"blockId": block_id, "edit": [start, end],
                                    "refId": rec.get("citationId") or rec.get("refId"),
                                    "range": [a, b]})
        if delta == 0:
            return
        for rec in anchors:
            a, b = rec["start"], rec["end"]
            if b <= start:
                continue
            if a >= end:
                rec["start"] = a + delta
                rec["end"] = b + delta

    def _f06_check_inline_offset(self, block_id, offset):
        if not isinstance(block_id, str) or not block_id:
            raise OutlineError("invalid_reference_anchor",
                               "block_id must be a non-empty string",
                               {"blockId": repr(block_id)})
        _idx, block = self._find_block(block_id)
        if block is None:
            raise OutlineError("block_not_found", f"block {block_id!r} not found",
                               {"blockId": block_id}, code="not_found")
        if block.get("type") != "paragraph":
            raise OutlineError("invalid_reference_anchor",
                               "inline reference anchor requires a paragraph block",
                               {"blockId": block_id, "blockType": block.get("type")})
        if self.f06 is not None:
            managed = set(t.get("blockId") for t in self.f06.get("tocs") or []) | set(
                b.get("blockId") for b in self.f06.get("bibliographies") or [])
            if block_id in managed:
                raise OutlineError("reference_managed_block",
                                   "cannot insert inline reference inside a managed TOC/bibliography block",
                                   {"blockId": block_id})
        if any(r.get("type") == "field" for r in block.get("runs") or []):
            raise OutlineError("field_paragraph_not_editable",
                               "cannot insert inline reference in a field paragraph",
                               {"blockId": block_id})
        text = self._paragraph_plain_text(block)
        if isinstance(offset, bool) or not isinstance(offset, int) \
                or offset < 0 or offset > len(text):
            raise OutlineError("invalid_reference_offset",
                               "offset must satisfy 0 <= offset <= paragraph length",
                               {"offset": repr(offset), "textLength": len(text)})
        if self.f06 is not None:
            for _kind, rec in self._f06_anchor_items(block_id):
                if rec["start"] < offset < rec["end"]:
                    raise OutlineError("reference_anchor_conflict",
                                       "offset lies inside an inline reference anchor",
                                       {"blockId": block_id, "offset": offset,
                                        "range": [rec["start"], rec["end"]]})
        return block

    def _set_f06_plain_text(self, block, new_text):
        if any(r.get("type") == "field" for r in block.get("runs") or []):
            raise OutlineError("field_paragraph_not_editable",
                               "cannot rewrite text of a field paragraph",
                               {"blockId": block.get("id")})
        block["runs"] = [{"type": "text", "text": new_text}] if new_text else []
        block["text"] = new_text

    def _adjust_f05_revisions_for_f06_edit(self, block_id, edits):
        if self.review is None:
            return
        pending = [r for r in self.review.get("revisions") or []
                   if r.get("status") == "pending" and r.get("blockId") == block_id]
        if not pending:
            return
        for rev in pending:
            rs, re_ = rev["start"], rev["end"]
            shift = 0
            for s, e, new_len in edits:
                delta = int(new_len) - (int(e) - int(s))
                if s == e:
                    if rs < s < re_:
                        raise ReviewError("revision_overlap",
                                          "reference update overlaps a pending revision",
                                          {"blockId": block_id, "edit": [s, e],
                                           "revisionId": rev.get("revisionId"),
                                           "revisionRange": [rs, re_]})
                    if e <= rs:
                        shift += delta
                    elif s >= re_:
                        pass
                    else:
                        raise ReviewError("revision_overlap",
                                          "reference update overlaps a pending revision",
                                          {"blockId": block_id, "edit": [s, e],
                                           "revisionId": rev.get("revisionId"),
                                           "revisionRange": [rs, re_]})
                else:
                    if rs < e and re_ > s:
                        raise ReviewError("revision_overlap",
                                          "reference update overlaps a pending revision",
                                          {"blockId": block_id, "edit": [s, e],
                                           "revisionId": rev.get("revisionId"),
                                           "revisionRange": [rs, re_]})
                    if e <= rs:
                        shift += delta
            if shift:
                rev["start"] = rs + shift
                rev["end"] = re_ + shift

    def _f06_page_map(self):
        res = self.page_plan()
        if not isinstance(res, dict) or not res.get("ok"):
            return {}
        index_to_number = {}
        for page in res.get("pages") or []:
            if isinstance(page, dict) and isinstance(page.get("pageIndex"), int) \
                    and isinstance(page.get("pageNumber"), int):
                index_to_number[page["pageIndex"]] = page["pageNumber"]
        out = {}
        for bid, span in (res.get("blockSpans") or {}).items():
            if isinstance(span, dict) and isinstance(span.get("startPage"), int):
                start = span["startPage"]
                out[bid] = index_to_number.get(start, start)
        return out

    def _sync_f06_state(self):
        if self.f06 is None:
            return
        refs = self.f06

        def block_ok(bid):
            b = self._find_block(bid)[1]
            return b is not None and b.get("type") == "paragraph"

        refs["citations"] = [c for c in refs.get("citations") or []
                             if block_ok(c.get("blockId"))]
        refs["crossRefs"] = [r for r in refs.get("crossRefs") or []
                             if block_ok(r.get("blockId"))]
        refs["tocs"] = [t for t in refs.get("tocs") or []
                        if block_ok(t.get("blockId"))]
        refs["bibliographies"] = [b for b in refs.get("bibliographies") or []
                                  if block_ok(b.get("blockId"))]
        for _pass in range(5):
            self._renumber_captions()
            self._refresh_texts()
            refs = self.f06
            block_pos = {b["id"]: i for i, b in enumerate(self.blocks)}
            block_map = {b["id"]: b for b in self.blocks}
            need_pages = bool(refs["tocs"]) or any(
                r.get("kind") == "page" for r in refs["crossRefs"])
            page_map = self._f06_page_map() if need_pages else {}
            ordered = sorted(enumerate(refs["citations"]),
                             key=lambda pair: (block_pos.get(pair[1].get("blockId"), 10 ** 9),
                                              pair[1].get("start", 0), pair[0]))
            number_map = {}
            for _idx, c in ordered:
                for k in c.get("keys") or []:
                    if k not in number_map:
                        number_map[k] = len(number_map) + 1
            items_by_key = {it["key"]: it for it in refs["items"]}
            desired = {}
            for c in refs["citations"]:
                keys = c.get("keys") or []
                if all(k in items_by_key for k in keys):
                    desired[("citation", c["citationId"])] = format_citation(
                        c.get("style"), keys, number_map, items_by_key)
                else:
                    desired[("citation", c["citationId"])] = "[失效引文: " + ",".join(keys) + "]"
            managed = set(t["blockId"] for t in refs["tocs"]) | set(
                b["blockId"] for b in refs["bibliographies"])
            headings = []
            counters = [0, 0, 0]
            for b in self.blocks:
                if b.get("type") != "paragraph" or b.get("id") in managed:
                    continue
                lvl = HEADING_STYLES.get(b.get("style"))
                if not lvl:
                    continue
                if lvl == 1:
                    counters = [counters[0] + 1, 0, 0]
                elif lvl == 2:
                    counters = [counters[0] if counters[0] > 0 else 1,
                                counters[1] + 1, 0]
                else:
                    counters = [counters[0] if counters[0] > 0 else 1,
                                counters[1] if counters[1] > 0 else 1,
                                counters[2] + 1]
                text = self._paragraph_plain_text(b)
                headings.append({"level": lvl, "text": text, "blockId": b["id"],
                                 "bookmark": b.get("bookmark"),
                                 "label": heading_number_label(lvl, counters)})
            heading_map = {h["blockId"]: h for h in headings}
            for r in refs["crossRefs"]:
                tid = r.get("targetBlockId")
                target = block_map.get(tid)
                broken = False
                text_out = ""
                if target is None:
                    broken = True
                    text_out = f"[失效交叉引用: {r.get('targetRef') or tid}]"
                else:
                    ttype = target.get("type")
                    num_text = None
                    text_part = ""
                    if ttype == "image":
                        num_text = f"图 {target.get('figureNumber')}"
                        text_part = str(target.get("captionTitle") or "")
                    elif ttype == "table":
                        num_text = f"表 {target.get('tableNumber')}"
                        text_part = str(target.get("captionTitle") or "")
                    elif ttype == "paragraph" and target.get("style") in HEADING_STYLES:
                        h = heading_map.get(tid)
                        num_text = h["label"] if h else ""
                        text_part = h["text"] if h else self._paragraph_plain_text(target)
                    else:
                        broken = True
                        text_out = f"[失效交叉引用: {r.get('targetRef') or tid}]"
                    if not broken:
                        kind = r.get("kind")
                        if kind == "number":
                            text_out = num_text or ""
                        elif kind == "text":
                            text_out = text_part
                        elif kind == "page":
                            if tid in page_map:
                                text_out = str(page_map[tid])
                            else:
                                broken = True
                                text_out = f"[失效交叉引用: {r.get('targetRef') or tid}]"
                        elif kind == "full":
                            text_out = f"{num_text or ''} {text_part}".strip()
                r["broken"] = broken
                r["displayText"] = text_out
                desired[("crossRef", r["refId"])] = text_out
            cited_order = list(number_map.keys())
            for bib in refs["bibliographies"]:
                style = bib.get("style", "numeric")
                if style == "numeric":
                    order = list(cited_order)
                else:
                    order = sorted(cited_order, key=lambda k: (
                        author_sort_key(items_by_key[k]), items_by_key[k]["year"],
                        items_by_key[k]["title"].casefold(), k))
                entries = []
                for k in order:
                    if k not in items_by_key:
                        continue
                    item = items_by_key[k]
                    num = number_map[k] if style == "numeric" else None
                    line = format_bibliography_entry(item, num, style)
                    entries.append({"key": k, "number": num,
                                    "authors": list(item["authors"]),
                                    "year": item["year"], "title": item["title"],
                                    "journal": item["journal"], "text": line})
                bib["entries"] = entries
                bib["displayText"] = render_bibliography_text(bib.get("title", ""),
                                                              entries)
            for toc in refs["tocs"]:
                levels = set(toc.get("levels") or [])
                entries = [{"level": h["level"], "text": h["text"],
                            "blockId": h["blockId"], "bookmark": h.get("bookmark"),
                            "page": int(page_map.get(h["blockId"], 0))}
                           for h in headings if h["level"] in levels]
                toc["entries"] = entries
                toc["displayText"] = render_toc_text(toc.get("title", ""), entries)
            changes = 0
            anchor_blocks = []
            seen = set()
            for _kind, rec in self._f06_anchor_items():
                bid = rec["blockId"]
                if bid not in seen:
                    seen.add(bid)
                    anchor_blocks.append(bid)
            for bid in anchor_blocks:
                block = block_map.get(bid)
                if block is None or block.get("type") != "paragraph":
                    continue
                old_text = self._paragraph_plain_text(block)
                anchors = sorted(
                    self._f06_anchor_items(bid),
                    key=lambda pair: (pair[1].get("start", 0), pair[1].get("end", 0),
                                      pair[0]))
                cursor = 0
                new_text = ""
                edits = []
                new_positions = []
                bad = False
                for kind, rec in anchors:
                    s, e = rec.get("start"), rec.get("end")
                    key_id = rec.get("citationId") or rec.get("refId")
                    disp = desired.get((kind, key_id))
                    if (isinstance(s, bool) or isinstance(e, bool)
                            or not isinstance(s, int) or not isinstance(e, int)
                            or s < cursor or e > len(old_text) or s > e
                            or disp is None):
                        bad = True
                        break
                    new_text += old_text[cursor:s]
                    ns = len(new_text)
                    new_text += disp
                    ne = len(new_text)
                    if old_text[s:e] != disp:
                        edits.append((s, e, len(disp)))
                    new_positions.append((rec, ns, ne, disp))
                    cursor = e
                if bad:
                    continue
                new_text += old_text[cursor:]
                if edits and new_text != old_text:
                    self._adjust_f05_revisions_for_f06_edit(bid, edits)
                if new_text != old_text:
                    self._set_f06_plain_text(block, new_text)
                    changes += 1
                for rec, ns, ne, disp in new_positions:
                    rec["start"] = ns
                    rec["end"] = ne
                    rec["displayText"] = disp
            for toc in refs["tocs"]:
                block = block_map.get(toc["blockId"])
                disp = toc["displayText"]
                if block is None or block.get("type") != "paragraph":
                    continue
                old = self._paragraph_plain_text(block)
                if old != disp:
                    self._adjust_f05_revisions_for_f06_edit(
                        toc["blockId"], [(0, len(old), len(disp))])
                    self._set_f06_plain_text(block, disp)
                    changes += 1
            for bib in refs["bibliographies"]:
                block = block_map.get(bib["blockId"])
                disp = bib["displayText"]
                if block is None or block.get("type") != "paragraph":
                    continue
                old = self._paragraph_plain_text(block)
                if old != disp:
                    self._adjust_f05_revisions_for_f06_edit(
                        bib["blockId"], [(0, len(old), len(disp))])
                    self._set_f06_plain_text(block, disp)
                    changes += 1
            if changes == 0:
                break
        self._refresh_texts()

    def _f06_summary(self):
        refs = self.f06 or {}
        return {
            "items": len(refs.get("items") or []),
            "citations": len(refs.get("citations") or []),
            "crossRefs": len(refs.get("crossRefs") or []),
            "tocs": len(refs.get("tocs") or []),
            "bibliographies": len(refs.get("bibliographies") or []),
            "brokenCrossRefs": sum(1 for r in refs.get("crossRefs") or []
                                   if r.get("broken")),
        }

    def _f06_insert_position(self, after_block_id=None, before_block_id=None):
        if after_block_id is not None and before_block_id is not None:
            raise OutlineError("invalid_block_move",
                               "provide after_block_id or before_block_id, not both",
                               {})
        if after_block_id is not None:
            idx, _b = self._find_block(after_block_id)
            if _b is None:
                raise OutlineError("block_not_found", f"block {after_block_id!r} not found",
                                   {"blockId": after_block_id}, code="not_found")
            return idx + 1
        if before_block_id is not None:
            idx, _b = self._find_block(before_block_id)
            if _b is None:
                raise OutlineError("block_not_found", f"block {before_block_id!r} not found",
                                   {"blockId": before_block_id}, code="not_found")
            return idx
        return len(self.blocks)

    def set_citation_items(self, items):
        try:
            clean = normalize_citation_items(items)
        except OutlineError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)
        new_keys = set(it["key"] for it in clean)
        used = set()
        if self.f06:
            for c in self.f06.get("citations") or []:
                used.update(c.get("keys") or [])
        missing = sorted(used - new_keys)
        if missing:
            return self._err("validation_failed",
                             "cannot remove citation item(s) referenced by citations",
                             reason="citation_key_in_use",
                             details={"keys": missing})

        def mutate():
            refs = self._ensure_f06()
            refs["items"] = copy.deepcopy(clean)
            return {"count": len(clean), "keys": [it["key"] for it in clean],
                    "summary": self._f06_summary()}
        res = self._perform_change("set citation items", mutate)
        if res.get("ok"):
            res["items"] = copy.deepcopy(self.f06.get("items") or [])
            res["count"] = len(res["items"])
            if res.get("result") is not None:
                res["result"]["items"] = copy.deepcopy(res["items"])
        return res

    def list_citation_items(self):
        refs = self.f06 or {}
        items = copy.deepcopy(refs.get("items") or [])
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  count=len(items), items=items)

    def insert_citation(self, block_id, offset, keys, style="numeric",
                        citation_id=None):
        try:
            block = self._f06_check_inline_offset(block_id, offset)
            items_by_key = {it["key"]: it for it in (self.f06 or {}).get("items") or []}
            clean_keys = normalize_citation_keys(keys, items_by_key)
            style_v = normalize_citation_style(style)
            if citation_id is not None:
                if not isinstance(citation_id, str) or not citation_id.strip():
                    raise OutlineError("invalid_citation_id",
                                       "citation_id must be a non-empty string", {})
                if any(c.get("citationId") == citation_id
                       for c in (self.f06 or {}).get("citations") or []):
                    raise OutlineError("duplicate_citation_id",
                                       f"duplicate citation id {citation_id!r}",
                                       {"citationId": citation_id})
        except OutlineError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)

        def mutate():
            refs = self._ensure_f06()
            cid = citation_id or self._new_id("cit")
            if any(c.get("citationId") == cid for c in refs["citations"]):
                raise OutlineError("duplicate_citation_id",
                                   f"duplicate citation id {cid!r}",
                                   {"citationId": cid})
            rec = {"citationId": cid, "keys": list(clean_keys), "style": style_v,
                   "blockId": block_id, "start": offset, "end": offset,
                   "displayText": ""}
            refs["citations"].append(rec)
            return {"citationId": cid}
        res = self._perform_change("insert citation", mutate)
        if res.get("ok"):
            rec = next((c for c in (self.f06 or {}).get("citations") or []
                        if c.get("citationId") == res.get("result", {}).get("citationId")),
                       None)
            if rec is not None:
                res["citationId"] = rec["citationId"]
                res["citation"] = copy.deepcopy(rec)
                res["displayText"] = rec["displayText"]
                res["start"] = rec["start"]
                res["end"] = rec["end"]
                res["result"] = copy.deepcopy(rec)
        return res

    def delete_citation(self, citation_id):
        if self.f06 is None or not isinstance(citation_id, str) \
                or not any(c.get("citationId") == citation_id
                           for c in self.f06.get("citations") or []):
            return self._err("not_found", f"citation {citation_id!r} not found",
                             reason="citation_not_found",
                             details={"citationId": citation_id})

        def mutate():
            refs = self.f06
            rec = next(c for c in refs["citations"] if c["citationId"] == citation_id)
            _idx, block = self._find_block(rec["blockId"])
            if block is None or block.get("type") != "paragraph":
                refs["citations"] = [c for c in refs["citations"]
                                     if c["citationId"] != citation_id]
                return {"citationId": citation_id}
            text = self._paragraph_plain_text(block)
            s, e = rec["start"], rec["end"]
            self._adjust_f05_revisions_for_f06_edit(rec["blockId"], [(s, e, 0)])
            self._set_f06_plain_text(block, text[:s] + text[e:])
            delta = -(e - s)
            for _k, other in self._f06_anchor_items(rec["blockId"]):
                if other is rec:
                    continue
                if other["start"] >= e:
                    other["start"] += delta
                    other["end"] += delta
            refs["citations"] = [c for c in refs["citations"]
                                 if c["citationId"] != citation_id]
            return {"citationId": citation_id}
        res = self._perform_change("delete citation", mutate)
        if res.get("ok"):
            res.update({"citationId": citation_id, "summary": self._f06_summary()})
        return res

    def set_citation_style(self, citation_id, style):
        if self.f06 is None or not isinstance(citation_id, str) \
                or not any(c.get("citationId") == citation_id
                           for c in self.f06.get("citations") or []):
            return self._err("not_found", f"citation {citation_id!r} not found",
                             reason="citation_not_found",
                             details={"citationId": citation_id})
        try:
            style_v = normalize_citation_style(style)
        except OutlineError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)

        def mutate():
            rec = next(c for c in self.f06["citations"]
                       if c["citationId"] == citation_id)
            rec["style"] = style_v
            return {"citationId": citation_id, "style": style_v}
        res = self._perform_change("set citation style", mutate)
        if res.get("ok"):
            rec = next(c for c in self.f06["citations"]
                       if c["citationId"] == citation_id)
            res["citation"] = copy.deepcopy(rec)
            res["displayText"] = rec["displayText"]
            res["result"] = copy.deepcopy(rec)
        return res

    def list_citations(self):
        items = copy.deepcopy((self.f06 or {}).get("citations") or [])
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  count=len(items), citations=items)

    def get_citation(self, citation_id):
        rec = next((c for c in (self.f06 or {}).get("citations") or []
                    if c.get("citationId") == citation_id), None)
        if rec is None:
            return self._err("not_found", f"citation {citation_id!r} not found",
                             reason="citation_not_found",
                             details={"citationId": citation_id})
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  citation=copy.deepcopy(rec))

    def insert_bibliography(self, after_block_id=None, before_block_id=None,
                            title="参考文献", style="numeric", bib_id=None):
        try:
            title_v = normalize_title(title, allow_empty=True)
            style_v = normalize_citation_style(style)
            if bib_id is not None:
                if not isinstance(bib_id, str) or not bib_id.strip():
                    raise OutlineError("invalid_bibliography_id",
                                       "bib_id must be a non-empty string", {})
                if any(b.get("bibId") == bib_id
                       for b in (self.f06 or {}).get("bibliographies") or []):
                    raise OutlineError("duplicate_bibliography_id",
                                       f"duplicate bibliography id {bib_id!r}",
                                       {"bibId": bib_id})
            pos = self._f06_insert_position(after_block_id, before_block_id)
        except OutlineError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)

        def mutate():
            refs = self._ensure_f06()
            bid = bib_id or self._new_id("bib")
            if any(b.get("bibId") == bid for b in refs["bibliographies"]):
                raise OutlineError("duplicate_bibliography_id",
                                   f"duplicate bibliography id {bid!r}",
                                   {"bibId": bid})
            block = {"type": "paragraph", "id": self._new_id("p"),
                     "style": "Normal", "runs": [], "text": "",
                     "bookmark": None, "commentRefs": [],
                     "pageBreakBefore": False}
            self.blocks.insert(pos, block)
            refs["bibliographies"].append({"bibId": bid, "blockId": block["id"],
                                           "title": title_v, "style": style_v,
                                           "entries": [], "displayText": ""})
            return {"bibId": bid, "blockId": block["id"]}
        res = self._perform_change("insert bibliography", mutate)
        if res.get("ok"):
            body = res.get("result") or {}
            bib = next((b for b in (self.f06 or {}).get("bibliographies") or []
                        if b.get("bibId") == body.get("bibId")), None)
            if bib is not None:
                res["bibId"] = bib["bibId"]
                res["blockId"] = bib["blockId"]
                res["bibliography"] = copy.deepcopy(bib)
                res["displayText"] = bib["displayText"]
                res["entries"] = copy.deepcopy(bib["entries"])
                res["result"] = copy.deepcopy(bib)
        return res

    def list_bibliographies(self):
        bibs = copy.deepcopy((self.f06 or {}).get("bibliographies") or [])
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  count=len(bibs), bibliographies=bibs)

    def get_bibliography(self, bib_id):
        bib = next((b for b in (self.f06 or {}).get("bibliographies") or []
                    if b.get("bibId") == bib_id), None)
        if bib is None:
            return self._err("not_found", f"bibliography {bib_id!r} not found",
                             reason="bibliography_not_found",
                             details={"bibId": bib_id})
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  bibliography=copy.deepcopy(bib))

    def insert_cross_reference(self, block_id, offset, target, kind="number",
                               reference_id=None):
        try:
            block = self._f06_check_inline_offset(block_id, offset)
            kind_v = normalize_crossref_kind(kind)
            target_ref, target_id, _ttype = resolve_target_block(
                target, self.blocks, self._find_block)
            if target_id == block_id:
                raise OutlineError("cross_reference_self",
                                   "cross-reference cannot target its own anchor paragraph",
                                   {"blockId": block_id, "target": target_ref})
            if reference_id is not None:
                if not isinstance(reference_id, str) or not reference_id.strip():
                    raise OutlineError("invalid_reference_id",
                                       "reference_id must be a non-empty string", {})
                if any(r.get("refId") == reference_id
                       for r in (self.f06 or {}).get("crossRefs") or []):
                    raise OutlineError("duplicate_reference_id",
                                       f"duplicate reference id {reference_id!r}",
                                       {"refId": reference_id})
        except OutlineError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)

        def mutate():
            refs = self._ensure_f06()
            rid = reference_id or self._new_id("xref")
            if any(r.get("refId") == rid for r in refs["crossRefs"]):
                raise OutlineError("duplicate_reference_id",
                                   f"duplicate reference id {rid!r}",
                                   {"refId": rid})
            rec = {"refId": rid, "blockId": block_id, "start": offset, "end": offset,
                   "targetBlockId": target_id, "targetRef": target_ref,
                   "kind": kind_v, "displayText": "", "broken": False}
            refs["crossRefs"].append(rec)
            return {"refId": rid}
        res = self._perform_change("insert cross reference", mutate)
        if res.get("ok"):
            rec = next((r for r in (self.f06 or {}).get("crossRefs") or []
                        if r.get("refId") == res.get("result", {}).get("refId")), None)
            if rec is not None:
                res["refId"] = rec["refId"]
                res["crossReference"] = copy.deepcopy(rec)
                res["displayText"] = rec["displayText"]
                res["broken"] = rec["broken"]
                res["start"] = rec["start"]
                res["end"] = rec["end"]
                res["result"] = copy.deepcopy(rec)
        return res

    def delete_cross_reference(self, reference_id):
        if self.f06 is None or not isinstance(reference_id, str) \
                or not any(r.get("refId") == reference_id
                           for r in self.f06.get("crossRefs") or []):
            return self._err("not_found", f"cross reference {reference_id!r} not found",
                             reason="reference_not_found",
                             details={"refId": reference_id})

        def mutate():
            refs = self.f06
            rec = next(r for r in refs["crossRefs"] if r["refId"] == reference_id)
            _idx, block = self._find_block(rec["blockId"])
            if block is None or block.get("type") != "paragraph":
                refs["crossRefs"] = [r for r in refs["crossRefs"]
                                     if r["refId"] != reference_id]
                return {"refId": reference_id}
            text = self._paragraph_plain_text(block)
            s, e = rec["start"], rec["end"]
            self._adjust_f05_revisions_for_f06_edit(rec["blockId"], [(s, e, 0)])
            self._set_f06_plain_text(block, text[:s] + text[e:])
            delta = -(e - s)
            for _k, other in self._f06_anchor_items(rec["blockId"]):
                if other is rec:
                    continue
                if other["start"] >= e:
                    other["start"] += delta
                    other["end"] += delta
            refs["crossRefs"] = [r for r in refs["crossRefs"]
                                 if r["refId"] != reference_id]
            return {"refId": reference_id}
        res = self._perform_change("delete cross reference", mutate)
        if res.get("ok"):
            res.update({"refId": reference_id, "summary": self._f06_summary()})
        return res

    def list_cross_references(self):
        refs = copy.deepcopy((self.f06 or {}).get("crossRefs") or [])
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  count=len(refs), crossRefs=refs)

    def get_cross_reference(self, reference_id):
        rec = next((r for r in (self.f06 or {}).get("crossRefs") or []
                    if r.get("refId") == reference_id), None)
        if rec is None:
            return self._err("not_found", f"cross reference {reference_id!r} not found",
                             reason="reference_not_found",
                             details={"refId": reference_id})
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  crossReference=copy.deepcopy(rec))

    def insert_toc(self, after_block_id=None, before_block_id=None, levels=None,
                   title="目录", toc_id=None):
        try:
            levels_v = normalize_toc_levels(levels)
            title_v = normalize_title(title, allow_empty=True)
            if toc_id is not None:
                if not isinstance(toc_id, str) or not toc_id.strip():
                    raise OutlineError("invalid_toc_id",
                                       "toc_id must be a non-empty string", {})
                if any(t.get("tocId") == toc_id
                       for t in (self.f06 or {}).get("tocs") or []):
                    raise OutlineError("duplicate_toc_id",
                                       f"duplicate toc id {toc_id!r}",
                                       {"tocId": toc_id})
            pos = self._f06_insert_position(after_block_id, before_block_id)
        except OutlineError as exc:
            return self._err(exc.code, exc.message, reason=exc.reason,
                             details=exc.details)

        def mutate():
            refs = self._ensure_f06()
            tid = toc_id or self._new_id("toc")
            if any(t.get("tocId") == tid for t in refs["tocs"]):
                raise OutlineError("duplicate_toc_id", f"duplicate toc id {tid!r}",
                                   {"tocId": tid})
            block = {"type": "paragraph", "id": self._new_id("p"),
                     "style": "Normal", "runs": [], "text": "",
                     "bookmark": None, "commentRefs": [],
                     "pageBreakBefore": False}
            self.blocks.insert(pos, block)
            refs["tocs"].append({"tocId": tid, "blockId": block["id"],
                                 "levels": list(levels_v), "title": title_v,
                                 "entries": [], "displayText": ""})
            return {"tocId": tid, "blockId": block["id"]}
        res = self._perform_change("insert toc", mutate)
        if res.get("ok"):
            body = res.get("result") or {}
            toc = next((t for t in (self.f06 or {}).get("tocs") or []
                        if t.get("tocId") == body.get("tocId")), None)
            if toc is not None:
                res["tocId"] = toc["tocId"]
                res["blockId"] = toc["blockId"]
                res["toc"] = copy.deepcopy(toc)
                res["displayText"] = toc["displayText"]
                res["entries"] = copy.deepcopy(toc["entries"])
                res["result"] = copy.deepcopy(toc)
        return res

    def list_tocs(self):
        tocs = copy.deepcopy((self.f06 or {}).get("tocs") or [])
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  count=len(tocs), tocs=tocs)

    def get_toc(self, toc_id):
        toc = next((t for t in (self.f06 or {}).get("tocs") or []
                    if t.get("tocId") == toc_id), None)
        if toc is None:
            return self._err("not_found", f"toc {toc_id!r} not found",
                             reason="toc_not_found", details={"tocId": toc_id})
        return ok(sessionId=self.session_id, documentVersion=self.document_version,
                  toc=copy.deepcopy(toc))

    def delete_toc(self, toc_id):
        toc = next((t for t in (self.f06 or {}).get("tocs") or []
                    if t.get("tocId") == toc_id), None)
        if toc is None:
            return self._err("not_found", f"toc {toc_id!r} not found",
                             reason="toc_not_found", details={"tocId": toc_id})
        return self.delete_block(toc["blockId"])

    def delete_bibliography(self, bib_id):
        bib = next((b for b in (self.f06 or {}).get("bibliographies") or []
                    if b.get("bibId") == bib_id), None)
        if bib is None:
            return self._err("not_found", f"bibliography {bib_id!r} not found",
                             reason="bibliography_not_found", details={"bibId": bib_id})
        return self.delete_block(bib["blockId"])

    def update_fields(self):
        if self.f06 is None:
            summary = self._f06_summary()
            return ok(sessionId=self.session_id, documentVersion=self.document_version,
                      noChange=True, result=copy.deepcopy(summary), **summary)

        def mutate():
            self._sync_f06_state()
            return self._f06_summary()
        res = self._perform_change("update fields", mutate)
        if res.get("ok"):
            summary = self._f06_summary()
            res["result"] = copy.deepcopy(summary)
            res.update(copy.deepcopy(summary))
        return res

    def update_citations(self):
        return self.update_fields()

    def update_toc(self, toc_id=None):
        if toc_id is not None:
            toc = next((t for t in (self.f06 or {}).get("tocs") or []
                        if t.get("tocId") == toc_id), None)
            if toc is None:
                return self._err("not_found", f"toc {toc_id!r} not found",
                                 reason="toc_not_found", details={"tocId": toc_id})
        return self.update_fields()

    def move_block(self, block_id, after_block_id=None, before_block_id=None,
                   index=None):
        if sum(1 for value in (after_block_id, before_block_id, index)
               if value is not None) != 1:
            return self._err("validation_failed",
                             "provide exactly one of after_block_id, before_block_id or index",
                             reason="invalid_move_target")

        def mutate():
            idx, block = self._find_block(block_id)
            if block is None:
                raise OutlineError("block_not_found", f"block {block_id!r} not found",
                                   {"blockId": block_id}, code="not_found")
            if block.get("type") == "section_break":
                raise OutlineError("section_break_move_unsupported",
                                   "section_break blocks cannot be moved",
                                   {"blockId": block_id})
            rest = self.blocks[:idx] + self.blocks[idx + 1:]
            if after_block_id is not None:
                if after_block_id == block_id:
                    raise OutlineError("invalid_block_move",
                                       "cannot move a block relative to itself",
                                       {"blockId": block_id})
                target_idx, target = self._find_block(after_block_id)
                if target is None:
                    raise OutlineError("block_not_found",
                                       f"block {after_block_id!r} not found",
                                       {"blockId": after_block_id}, code="not_found")
                pos = next(i for i, b in enumerate(rest) if b is target) + 1
            elif before_block_id is not None:
                if before_block_id == block_id:
                    raise OutlineError("invalid_block_move",
                                       "cannot move a block relative to itself",
                                       {"blockId": block_id})
                target_idx, target = self._find_block(before_block_id)
                if target is None:
                    raise OutlineError("block_not_found",
                                       f"block {before_block_id!r} not found",
                                       {"blockId": before_block_id}, code="not_found")
                pos = next(i for i, b in enumerate(rest) if b is target)
            else:
                if isinstance(index, bool) or not isinstance(index, int) \
                        or index < 0 or index > len(rest):
                    raise OutlineError("invalid_block_move",
                                       "index must be an integer within 0..len(remaining blocks)",
                                       {"index": repr(index), "max": len(rest)})
                pos = index
            new_blocks = rest[:pos] + [block] + rest[pos:]
            if new_blocks and new_blocks[0].get("type") == "section_break":
                raise OutlineError("section_break_at_start",
                                   "cannot place a section break at document start",
                                   {"blockId": block_id})
            self.blocks = new_blocks
            self._renumber_captions()
            return {"blockId": block_id, "blockType": block.get("type"),
                    "fromIndex": idx, "toIndex": pos,
                    "order": [b["id"] for b in self.blocks]}
        res = self._perform_change("move block", mutate)
        if res.get("ok"):
            body = res.get("result") or {}
            if body:
                res["blockId"] = body.get("blockId")
                res["order"] = list(body.get("order") or [])
            else:
                block = self._find_block(block_id)[1]
                res["blockId"] = block_id
                res["order"] = [b["id"] for b in self.blocks]
            res["summary"] = self._f06_summary()
        return res

    # ---------------- snapshots / reopen ----------------
    def effective_image_png(self, block):
        if block.get("stale"):
            if self._stale_png_cache is None:
                self._stale_png_cache = render_stale_png()
            return self._stale_png_cache
        return unb64(block.get("pngBase64") or "")

    def export_snapshot(self):
        """Neutral doc.document.v1 snapshot for the DOCX adapter (plain JSON values)."""
        self._refresh_texts()
        blocks = []
        for block in self.blocks:
            b = copy.deepcopy(block)
            if b["type"] == "section_break":
                # Legacy DOCX subset ignores F04 sections/orientation/numbering; keep a
                # plain page break so section boundaries do not vanish or error out.
                b = {"type": "page_break", "id": b.get("id")}
            if b["type"] == "image":
                if b.get("stale"):
                    png = self.effective_image_png(b)
                    b["pngBase64"] = b64(png)
                    b["pngSha256"] = png_info(png)["sha256"]
                b["imageBase64"] = b.pop("pngBase64")
                b["imageSha256"] = b.pop("pngSha256")
                b["text"] = b.get("caption", "")
            if b["type"] == "table":
                b["text"] = b.get("caption", "")
            blocks.append(b)
        return {"schema": DOC_SCHEMA, "documentId": self.document_id, "title": self.title,
                "styles": copy.deepcopy(self.styles), "header": copy.deepcopy(self.header),
                "comments": copy.deepcopy(self.comments), "blocks": blocks,
                "bookmarks": self.bookmarks()}

    def to_snapshot(self):
        self._refresh_texts()
        snap = {
            "schema": DOC_SCHEMA,
            "sessionId": self.session_id,
            "documentId": self.document_id,
            "title": self.title,
            "version": self.document_version,
            "pageUnits": self.page_units,
            "pageCapacity": self.page_capacity,
            "styles": copy.deepcopy(self.styles),
            "blocks": copy.deepcopy(self.blocks),
            "fields": copy.deepcopy(self.fields),
            "comments": copy.deepcopy(self.comments),
            "header": copy.deepcopy(self.header),
            "sources": copy.deepcopy(self.sources),
            "bookmarks": self.bookmarks(),
        }
        # Optional EXT-F04 key only when explicit F04 state exists; legacy
        # section-free documents keep the exact original snapshot shape.
        if self.f04 is not None:
            snap["sections"] = copy.deepcopy(self.f04)
        # Optional EXT-F05 key only when review features were used; legacy
        # comment-only documents keep exact old snapshot keys/comments shape.
        if self.review is not None:
            snap["review"] = copy.deepcopy(self.review)
        # Optional EXT-F06 key only when reference features were used.
        if self.f06 is not None:
            snap["documentRefs"] = copy.deepcopy(self.f06)
        return snap

    def snapshot_json(self):
        return json.dumps(self.to_snapshot(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    @classmethod
    def from_snapshot(cls, data, session_id=None):
        if not isinstance(data, dict) or data.get("schema") != DOC_SCHEMA:
            raise ValueError("invalid document snapshot schema")
        sess = cls(session_id=session_id or data.get("sessionId") or "doc-session",
                   document_id=data.get("documentId") or "doc-s1",
                   title=data.get("title") or "",
                   page_units=int(data.get("pageUnits", 48)),
                   page_capacity=int(data.get("pageCapacity", 18)))
        if isinstance(data.get("styles"), dict) and data["styles"]:
            sess.styles = copy.deepcopy(data["styles"])
        sess.blocks = copy.deepcopy(data.get("blocks") or [])
        if not isinstance(sess.blocks, list):
            raise ValueError("invalid document snapshot blocks")
        if "sections" in data:
            sess.f04 = validate_sections_snapshot(data["sections"], sess.blocks)
        else:
            if any(isinstance(b, dict) and b.get("type") == "section_break"
                   for b in sess.blocks):
                raise ValueError("section_break block requires snapshot sections")
            sess.f04 = None
        sess.fields = copy.deepcopy(data.get("fields") or {})
        sess.comments = copy.deepcopy(data.get("comments") or [])
        if not isinstance(sess.comments, list):
            raise ValueError("invalid document snapshot comments")
        if "review" in data:
            sess.review = validate_review_snapshot(data["review"], sess.blocks,
                                                   sess.comments)
        else:
            sess.review = None
        if "documentRefs" in data:
            sess.f06 = validate_refs_snapshot(data["documentRefs"], sess.blocks)
        else:
            sess.f06 = None
        sess.header = copy.deepcopy(data.get("header") or {"text": "", "style": "Header"})
        sess.sources = copy.deepcopy(data.get("sources") or {})
        raw_version = data.get("version") or "r1"
        sess.document_version = raw_version
        # FIX-DOCVER-01: restore the version counter from the snapshot's version
        # sequence so a reopened session's next publish_source/refresh_dynamic never
        # regresses to r2/r3 (previously version_counter stayed at 1).
        version_seq = 1
        if isinstance(raw_version, str) and raw_version.startswith("r") \
                and raw_version[1:].isdigit():
            version_seq = max(1, int(raw_version[1:]))
        sess.version_counter = version_seq
        # ensure unique ids/counters continue after existing max ids
        sess._seed_counters_from_blocks()
        sess._refresh_texts()
        return sess

    def _seed_counters_from_blocks(self):
        import re
        maxes = {}
        def scan(text):
            m = re.match(r"^([a-z]+)(\d+)$", str(text or ""))
            if m:
                maxes[m.group(1)] = max(maxes.get(m.group(1), 0), int(m.group(2)))
        for b in self.blocks:
            scan(b.get("id"))
            if b.get("type") == "paragraph":
                for r in b.get("runs") or []:
                    if r.get("type") == "field":
                        scan(r.get("fieldId"))
        for fid in self.fields:
            scan(fid)
        for c in self.comments:
            scan(c.get("commentId"))
        if self.review:
            for c in self.review.get("comments") or []:
                scan(c.get("commentId"))
            for r in self.review.get("replies") or []:
                scan(r.get("replyId"))
            for r in self.review.get("revisions") or []:
                scan(r.get("revisionId"))
        if self.f06:
            for c in self.f06.get("citations") or []:
                scan(c.get("citationId"))
            for r in self.f06.get("crossRefs") or []:
                scan(r.get("refId"))
            for t in self.f06.get("tocs") or []:
                scan(t.get("tocId"))
            for b in self.f06.get("bibliographies") or []:
                scan(b.get("bibId"))
        for k, v in maxes.items():
            self._id_seed[k] = max(self._id_seed.get(k, 0), v)

    # ---------------- STORE-01 hooks ----------------
    @classmethod
    def open_from_store(cls, store, asset_id, session_id=None, title=None):
        opened = store.open_session(asset_id, read_only=False, title=title)
        if not opened.get("ok"):
            raise DocumentStoreError(opened)
        try:
            snap = json.loads(opened["draftText"])
            sess = cls.from_snapshot(snap, session_id=session_id)
        except Exception as exc:
            raise DocumentStoreError(error_response(
                "validation_failed", f"stored document content is invalid: {exc}",
                reason="invalid_stored_document"))
        sess.store = store
        sess.store_session_id = opened["sessionId"]
        sess.store_base_rev = opened["baseRev"]
        sess.store_asset_id = asset_id
        sess._last_persisted_text = opened["draftText"]
        return sess

    @classmethod
    def resume_from_store(cls, store, store_session_id, session_id=None):
        info = store.session_info(store_session_id)
        if not info.get("ok"):
            raise DocumentStoreError(info)
        if info.get("disposed"):
            raise DocumentStoreError(error_response("session_disposed",
                                                    "stored document session is disposed",
                                                    reason="session_disposed",
                                                    actions=("reconnect",)))
        try:
            snap = json.loads(info["draftText"])
            sess = cls.from_snapshot(snap, session_id=session_id)
        except Exception as exc:
            raise DocumentStoreError(error_response(
                "validation_failed", f"stored document draft is invalid: {exc}",
                reason="invalid_stored_document"))
        sess.store = store
        sess.store_session_id = store_session_id
        sess.store_base_rev = info["baseRev"]
        sess.store_asset_id = info.get("assetId")
        sess._last_persisted_text = info["draftText"]
        return sess

    def persist_draft(self, command_id=None, actor="user"):
        if self.store is None or self.store_session_id is None:
            return self._err("invalid_request", "document session is not attached to a store",
                             reason="no_store")
        text = self.snapshot_json()
        cmd = command_id or f"doc-draft-{len(self.undo_stack)}-{self.version_counter}"
        res = self.store.apply_edit(self.store_session_id, self.store_base_rev, cmd,
                                    {"op": "setText", "text": text}, actor=actor)
        if res.get("ok"):
            self._last_persisted_text = text
            self.store_last_draft = res
        return res

    def commit_to_store(self, idempotency_key, actor="user"):
        if self.store is None or self.store_session_id is None:
            return self._err("invalid_request", "document session is not attached to a store",
                             reason="no_store")
        text = self.snapshot_json()
        cached = self._commit_receipts.get(idempotency_key)
        if cached is not None:
            if cached["text"] != text:
                return self._err("idempotency_conflict",
                                 "idempotencyKey reused with different document content",
                                 reason="idempotency_conflict")
            replay = copy.deepcopy(cached["receipt"])
            replay["idempotentReplay"] = True
            return replay
        if text != self._last_persisted_text:
            draft = self.persist_draft(
                command_id=f"doc-draft-before-{idempotency_key}-{self.version_counter}",
                actor=actor)
            if not draft.get("ok"):
                return draft
        receipt = self.store.commit_session(self.store_session_id, self.store_base_rev,
                                            idempotency_key, actor=actor)
        if receipt.get("ok"):
            self.store_base_rev = receipt["committedRevision"]
            self.store_last_commit = receipt
            self._last_persisted_text = text
            self._commit_receipts[idempotency_key] = {"text": text,
                                                      "receipt": copy.deepcopy(receipt)}
        return receipt
