"""Adapters connecting real S1 editors to the SHELL-01 WorkbenchShell EditorPort.

These are headless composition adapters only (no GUI).  Document/Grid sessions stay the
authoritative owners of their data; shell focus/command routing only calls the focused
pane's session.  Save callbacks persist STORE-01 drafts (never original files).
"""
from __future__ import annotations

import hashlib

from shell.errors import error_response, ok_response


def _sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class GridPaneEditor:
    """EditorPort adapter for a real GridSession (types tokens into one note cell)."""

    def __init__(self, session, session_id, cell="A2", persist=None, disk_path=None,
                 display_name=None):
        self.session = session
        self.session_id = session_id
        self.asset_id = getattr(session, "asset_id", "asset:grid:" + session_id)
        self.cell = cell
        self.persist = persist
        self.disk_path = disk_path
        self.display_name = display_name or session.display_name
        self.subscribers = set()
        self.saved_revision = session.revision
        self.save_count = 0
        self.undo_applied = 0
        self.redo_applied = 0
        self.trace_seq = 0

    def _trace(self):
        self.trace_seq += 1
        return "%s-%04d" % (self.session_id, self.trace_seq)

    def content(self):
        val = self.session.cell_value(self.cell, "Raw")
        return "" if val is None else str(val)

    def insert_text(self, text, source_pane=None):
        if not isinstance(text, str):
            return error_response("invalid_request", "text must be a string",
                                  reason="invalid_text", trace_id=self._trace())
        new_text = self.content() + text
        res = self.session.edit_cell(self.cell, new_text, sheet="Raw")
        if not res.get("ok"):
            return res
        return ok_response(sessionId=self.session_id, revision=self.session.revision,
                           content=self.content(), insertedLength=len(text),
                           undoDepth=len(self.session.undo_stack))

    def undo(self):
        before = self.content()
        res = self.session.undo()
        if not res.get("ok"):
            return res
        self.undo_applied += 1
        after = self.content()
        undone = before[len(after):] if before.startswith(after) else ""
        return ok_response(sessionId=self.session_id, revision=self.session.revision,
                           content=after, undoneText=undone,
                           undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack))

    def redo(self):
        before = self.content()
        res = self.session.redo()
        if not res.get("ok"):
            return res
        self.redo_applied += 1
        after = self.content()
        redone = after[len(before):] if after.startswith(before) else ""
        return ok_response(sessionId=self.session_id, revision=self.session.revision,
                           content=after, redoneText=redone,
                           undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack))

    def save(self):
        if callable(self.persist):
            receipt = self.persist()
            if not receipt.get("ok"):
                return receipt
            self.save_count += 1
            self.saved_revision = self.session.revision
            return ok_response(
                sessionId=self.session_id, assetId=self.asset_id,
                transactionId="store-draft-%s-%d" % (receipt.get("sessionId", "session"),
                                                     receipt.get("draftRev", 0)),
                revision=self.session.revision, savedRevision=receipt.get("draftRev"),
                sha256=receipt.get("contentHash"), saveCount=self.save_count)
        self.save_count += 1
        self.saved_revision = self.session.revision
        return ok_response(sessionId=self.session_id, assetId=self.asset_id,
                           transactionId="%s-save-%d" % (self.session_id, self.save_count),
                           revision=self.session.revision,
                           savedRevision=self.saved_revision,
                           sha256=_sha_text(self.content()), saveCount=self.save_count)

    def subscribe(self, view_id):
        self.subscribers.add(view_id)
        return len(self.subscribers)

    def unsubscribe(self, view_id):
        self.subscribers.discard(view_id)
        return len(self.subscribers)

    def subscriber_count(self):
        return len(self.subscribers)

    def snapshot(self):
        return {
            "sessionId": self.session_id, "assetId": self.asset_id,
            "displayName": self.display_name, "contractVersion": "1.0.0",
            "revision": self.session.revision, "savedRevision": self.saved_revision,
            "content": self.content(), "undoDepth": len(self.session.undo_stack),
            "redoDepth": len(self.session.redo_stack), "subscribers": sorted(self.subscribers),
            "subscriberCount": len(self.subscribers), "saveCount": self.save_count,
            "undoApplied": self.undo_applied, "redoApplied": self.redo_applied,
            "readOnly": False,
        }


class DocPaneEditor:
    """EditorPort adapter for a real DocumentSession paragraph cursor."""

    def __init__(self, session, session_id, paragraph_id, display_name="report.docx",
                 persist=None):
        self.session = session
        self.session_id = session_id
        self.paragraph_id = paragraph_id
        self.asset_id = getattr(session, "asset_id", "asset:doc:" + session_id)
        self.display_name = display_name
        self.persist = persist
        self.subscribers = set()
        self.saved_revision = session.document_version
        self.save_count = 0
        self.undo_applied = 0
        self.redo_applied = 0
        self.trace_seq = 0

    def _trace(self):
        self.trace_seq += 1
        return "%s-%04d" % (self.session_id, self.trace_seq)

    def content(self):
        return "\n".join(t["text"] for t in self.session.paragraph_texts())

    def insert_text(self, text, source_pane=None):
        if not isinstance(text, str):
            return error_response("invalid_request", "text must be a string",
                                  reason="invalid_text", trace_id=self._trace())
        current = self.session.paragraph_text(self.paragraph_id)
        if current is None:
            return error_response("not_found", "document paragraph not found",
                                  reason="paragraph_missing", trace_id=self._trace())
        self.session.set_cursor(self.paragraph_id, len(current))
        res = self.session.insert_text(text)
        if not res.get("ok"):
            return res
        return ok_response(sessionId=self.session_id, revision=res.get("documentVersion"),
                           content=self.content(), insertedLength=len(text),
                           undoDepth=len(self.session.undo_stack))

    def undo(self):
        before = self.content()
        res = self.session.undo()
        if not res.get("ok"):
            return res
        self.undo_applied += 1
        after = self.content()
        undone = before[len(after):] if before.startswith(after) else ""
        return ok_response(sessionId=self.session_id, revision=res.get("documentVersion"),
                           content=after, undoneText=undone,
                           undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack))

    def redo(self):
        before = self.content()
        res = self.session.redo()
        if not res.get("ok"):
            return res
        self.redo_applied += 1
        after = self.content()
        redone = after[len(before):] if after.startswith(before) else ""
        return ok_response(sessionId=self.session_id, revision=res.get("documentVersion"),
                           content=after, redoneText=redone,
                           undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack))

    def save(self):
        if callable(self.persist):
            receipt = self.persist()
            if not receipt.get("ok"):
                return receipt
            self.save_count += 1
            self.saved_revision = self.session.document_version
            return ok_response(
                sessionId=self.session_id, assetId=self.asset_id,
                transactionId="store-draft-%s-%d" % (receipt.get("sessionId", "session"),
                                                     receipt.get("draftRev", 0)),
                revision=self.session.document_version,
                savedRevision=receipt.get("draftRev"), sha256=receipt.get("contentHash"),
                saveCount=self.save_count)
        self.save_count += 1
        self.saved_revision = self.session.document_version
        return ok_response(sessionId=self.session_id, assetId=self.asset_id,
                           transactionId="%s-save-%d" % (self.session_id, self.save_count),
                           revision=self.session.document_version,
                           savedRevision=self.saved_revision,
                           sha256=_sha_text(self.content()), saveCount=self.save_count)

    def subscribe(self, view_id):
        self.subscribers.add(view_id)
        return len(self.subscribers)

    def unsubscribe(self, view_id):
        self.subscribers.discard(view_id)
        return len(self.subscribers)

    def subscriber_count(self):
        return len(self.subscribers)

    def snapshot(self):
        return {
            "sessionId": self.session_id, "assetId": self.asset_id,
            "displayName": self.display_name, "contractVersion": "1.0.0",
            "revision": self.session.document_version, "savedRevision": self.saved_revision,
            "content": self.content(), "undoDepth": len(self.session.undo_stack),
            "redoDepth": len(self.session.redo_stack), "subscribers": sorted(self.subscribers),
            "subscriberCount": len(self.subscribers), "saveCount": self.save_count,
            "undoApplied": self.undo_applied, "redoApplied": self.redo_applied,
            "readOnly": False,
        }
