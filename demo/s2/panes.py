"""Minimal SHELL-01 EditorPort adapters over real S2 sessions (headless only).

These adapters only forward view actions to public editor session methods.  They
never own document data, never write original files and never launch a GUI.
"""
from __future__ import annotations

import hashlib

from shell.errors import error_response, ok_response


def _sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _PaneBase:
    kind = "pane"

    def __init__(self, session, session_id, display_name=None, persist=None):
        self.session = session
        self.session_id = session_id
        self.display_name = display_name or getattr(session, "display_name", session_id)
        self.asset_id = getattr(session, "asset_id", "asset:%s:%s" % (self.kind, session_id))
        self.persist = persist
        self.subscribers = set()
        self.save_count = 0
        self.undo_applied = 0
        self.redo_applied = 0
        self.trace_seq = 0

    def _trace(self):
        self.trace_seq += 1
        return "%s-%04d" % (self.session_id, self.trace_seq)

    def subscribe(self, view_id):
        self.subscribers.add(view_id)
        return len(self.subscribers)

    def unsubscribe(self, view_id):
        self.subscribers.discard(view_id)
        return len(self.subscribers)

    def subscriber_count(self):
        return len(self.subscribers)

    def _save_with_persist(self, revision, content_text):
        if callable(self.persist):
            receipt = self.persist()
            if not receipt.get("ok"):
                return receipt
            self.save_count += 1
            return ok_response(
                sessionId=self.session_id, assetId=self.asset_id,
                transactionId="store-draft-%s-%d" % (receipt.get("sessionId", "session"),
                                                     receipt.get("draftRev", 0)),
                revision=revision, savedRevision=receipt.get("draftRev"),
                sha256=receipt.get("contentHash"), saveCount=self.save_count,
                storeSessionId=getattr(self.session, "store_session_id", None))
        self.save_count += 1
        return ok_response(
            sessionId=self.session_id, assetId=self.asset_id,
            transactionId="%s-save-%d" % (self.session_id, self.save_count),
            revision=revision, savedRevision=revision,
            sha256=_sha_text(content_text), saveCount=self.save_count)

    def _base_snapshot(self):
        return {
            "sessionId": self.session_id, "assetId": self.asset_id,
            "kind": self.kind, "displayName": self.display_name,
            "contractVersion": "1.0.0", "content": self.content(),
            "subscribers": sorted(self.subscribers),
            "subscriberCount": len(self.subscribers),
            "saveCount": self.save_count, "undoApplied": self.undo_applied,
            "redoApplied": self.redo_applied,
            "storeSessionId": getattr(self.session, "store_session_id", None),
        }


class ImagePaneEditor(_PaneBase):
    kind = "image"

    def content(self):
        table = self.session.result_table()
        return "%s@%s roi=%s rows=%d" % (
            self.session.display_name, self.session.image_version,
            self.session.active_roi_id, table.get("rowCount", 0))

    def insert_text(self, text, source_pane=None):
        return error_response("unsupported_operation", "image pane does not accept typed text",
                              reason="unsupported_capability", trace_id=self._trace())

    def undo(self):
        return self._session_history_error("undo")

    def redo(self):
        return self._session_history_error("redo")

    def _session_history_error(self, op):
        if op == "undo":
            return error_response("invalid_command", "image pane has no undo stack",
                                  reason="empty_undo_stack", trace_id=self._trace())
        return error_response("invalid_command", "image pane has no redo stack",
                              reason="empty_redo_stack", trace_id=self._trace())

    def save(self):
        return self._save_with_persist(self.session.image_version, self.content())

    def snapshot(self):
        out = self._base_snapshot()
        out.update({
            "imageId": self.session.image_id,
            "imageVersion": self.session.image_version,
            "rawPixelHash": self.session.raw_pixel_hash(),
            "activeRoiId": self.session.active_roi_id,
            "resultCount": self.session.result_table().get("rowCount", 0),
            "calibration": self.session.get_calibration(),
        })
        return out


class SheetPaneEditor(_PaneBase):
    kind = "sheet"

    def __init__(self, session, session_id="s2-sheet", display_name=None, persist=None,
                 sheet=None):
        super().__init__(session, session_id, display_name, persist)
        self.sheet = sheet or session.workbook.sheet_order[0]

    def active_cell(self):
        return self.session.selection_info()["anchor"]

    def content(self):
        value = self.session.cell_value(self.active_cell(), self.sheet)
        return "" if value is None else str(value)

    def insert_text(self, text, source_pane=None):
        if not isinstance(text, str):
            return error_response("invalid_request", "text must be a string",
                                  reason="invalid_text", trace_id=self._trace())
        cell = self.active_cell()
        res = self.session.edit_cell(cell, self.content() + text, sheet=self.sheet)
        if not res.get("ok"):
            return res
        return ok_response(sessionId=self.session_id, revision=self.session.revision,
                           content=self.content(), insertedLength=len(text),
                           undoDepth=len(self.session.undo_stack))

    def undo(self):
        res = self.session.undo()
        if not res.get("ok"):
            return res
        self.undo_applied += 1
        return ok_response(sessionId=self.session_id, revision=self.session.revision,
                           content=self.content(), undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack),
                           selection=self.session.selection_info())

    def redo(self):
        res = self.session.redo()
        if not res.get("ok"):
            return res
        self.redo_applied += 1
        return ok_response(sessionId=self.session_id, revision=self.session.revision,
                           content=self.content(), undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack),
                           selection=self.session.selection_info())

    def save(self):
        return self._save_with_persist(self.session.revision, self.content())

    def snapshot(self):
        out = self._base_snapshot()
        out.update({"revision": self.session.revision,
                    "sheet": self.sheet,
                    "selection": self.session.selection_info(),
                    "undoDepth": len(self.session.undo_stack),
                    "redoDepth": len(self.session.redo_stack)})
        return out


class SlidesPaneEditor(_PaneBase):
    kind = "slides"

    def content(self):
        return ",".join(t["title"] or t["slideId"] for t in self.session.thumbnails())

    def insert_text(self, text, source_pane=None):
        if not isinstance(text, str):
            return error_response("invalid_request", "text must be a string",
                                  reason="invalid_text", trace_id=self._trace())
        res = self.session.insert_slide(title=text, body="")
        if not res.get("ok"):
            return res
        return ok_response(sessionId=self.session_id,
                           revision=res.get("presentationVersion"),
                           content=self.content(), insertedLength=len(text),
                           undoDepth=len(self.session.undo_stack))

    def undo(self):
        res = self.session.undo()
        if not res.get("ok"):
            return res
        self.undo_applied += 1
        return ok_response(sessionId=self.session_id,
                           revision=res.get("presentationVersion"),
                           content=self.content(), undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack))

    def redo(self):
        res = self.session.redo()
        if not res.get("ok"):
            return res
        self.redo_applied += 1
        return ok_response(sessionId=self.session_id,
                           revision=res.get("presentationVersion"),
                           content=self.content(), undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack))

    def save(self):
        return self._save_with_persist(self.session.presentation_version, self.content())

    def snapshot(self):
        out = self._base_snapshot()
        out.update({"revision": self.session.presentation_version,
                    "slideOrder": [s["slideId"] for s in self.session.thumbnails()],
                    "selection": self.session.selection_state(),
                    "undoDepth": len(self.session.undo_stack),
                    "redoDepth": len(self.session.redo_stack)})
        return out


class WordPaneEditor(_PaneBase):
    kind = "word"

    def __init__(self, session, session_id="s2-word", display_name="文档.docx",
                 persist=None, paragraph_id=None):
        super().__init__(session, session_id, display_name, persist)
        if paragraph_id is not None:
            self.session.set_cursor(paragraph_id, 0)

    def content(self):
        return "\n".join(t["text"] for t in self.session.paragraph_texts())

    def cursor_state(self):
        return dict(self.session.cursor) if self.session.cursor else None

    def insert_text(self, text, source_pane=None):
        if not isinstance(text, str):
            return error_response("invalid_request", "text must be a string",
                                  reason="invalid_text", trace_id=self._trace())
        res = self.session.insert_text(text)
        if not res.get("ok"):
            return res
        return ok_response(sessionId=self.session_id,
                           revision=res.get("documentVersion"),
                           content=self.content(), insertedLength=len(text),
                           undoDepth=len(self.session.undo_stack),
                           cursor=self.cursor_state())

    def undo(self):
        res = self.session.undo()
        if not res.get("ok"):
            return res
        self.undo_applied += 1
        return ok_response(sessionId=self.session_id,
                           revision=res.get("documentVersion"),
                           content=self.content(), undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack),
                           cursor=self.cursor_state())

    def redo(self):
        res = self.session.redo()
        if not res.get("ok"):
            return res
        self.redo_applied += 1
        return ok_response(sessionId=self.session_id,
                           revision=res.get("documentVersion"),
                           content=self.content(), undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack),
                           cursor=self.cursor_state())

    def save(self):
        return self._save_with_persist(self.session.document_version, self.content())

    def snapshot(self):
        out = self._base_snapshot()
        out.update({"revision": self.session.document_version,
                    "cursor": self.cursor_state(),
                    "undoDepth": len(self.session.undo_stack),
                    "redoDepth": len(self.session.redo_stack)})
        return out


class PrismPaneEditor(_PaneBase):
    kind = "prism"

    def content(self):
        graph = self.session.graph_public()
        points = sum(len(s.get("points") or []) for s in graph.get("series") or [])
        return "%s points=%d" % (self.session.document_version, points)

    def insert_text(self, text, source_pane=None):
        return error_response("unsupported_operation", "prism pane does not accept typed text",
                              reason="unsupported_capability", trace_id=self._trace())

    def undo(self):
        res = self.session.undo()
        if not res.get("ok"):
            return res
        self.undo_applied += 1
        return ok_response(sessionId=self.session_id,
                           revision=res.get("documentVersion"),
                           content=self.content(), undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack))

    def redo(self):
        res = self.session.redo()
        if not res.get("ok"):
            return res
        self.redo_applied += 1
        return ok_response(sessionId=self.session_id,
                           revision=res.get("documentVersion"),
                           content=self.content(), undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack))

    def save(self):
        return self._save_with_persist(self.session.document_version, self.content())

    def snapshot(self):
        out = self._base_snapshot()
        out.update({"revision": self.session.document_version,
                    "graph": self.session.graph_public(),
                    "undoDepth": len(self.session.undo_stack),
                    "redoDepth": len(self.session.redo_stack)})
        return out
