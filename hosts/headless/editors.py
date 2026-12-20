"""Mock editor/session test double for SHELL-01 (headless, standard library only).

Not a production editor or STORE-01 implementation. Each instance owns one explicit mock
file copy; save atomically replaces only that file (UTF-8 text), never another session's
file. Draft content, saved content, revisions, per-session undo/redo stack and view
subscribers are held in memory for shell focus/command replay.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from shell.errors import CONTRACT_VERSION, error_response, ok_response


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


class MockDocumentEditor:
    def __init__(self, session_id: str, asset_id: str, path, read_only: bool = False):
        self.session_id = session_id
        self.asset_id = asset_id
        self.path = Path(path).resolve()
        if not self.path.is_file():
            raise FileNotFoundError(str(self.path))
        self.display_name = self.path.name
        self.read_only = bool(read_only)
        text = self.path.read_text(encoding="utf-8")
        self.text = text
        self.saved_text = text
        self.revision = 0
        self.saved_revision = 0
        self.saved_count_ref = 0
        self.undo_stack: List[Dict[str, Any]] = []
        self.redo_stack: List[Dict[str, Any]] = []
        self.subscribers: Set[str] = set()
        self.tx_counter = 0
        self.save_count = 0
        self.undo_applied = 0
        self.redo_applied = 0
        self.trace_seq = 0
        self.disk_fingerprint = sha256_file(self.path)

    def _trace(self) -> str:
        self.trace_seq += 1
        return f"{self.session_id}-{self.trace_seq:04d}"

    def _err(self, code: str, message: str, reason: str, details=None,
             recoverable: bool = False, actions=("none",)) -> Dict[str, Any]:
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions, trace_id=self._trace())

    # ---- EditorPort ----
    def content_text(self) -> str:
        return self.text

    def content(self) -> str:
        return self.text

    def insert_text(self, text: str, source_pane: Optional[str] = None) -> Dict[str, Any]:
        if self.read_only:
            return self._err("read_only", "session is read-only", "read_only")
        if not isinstance(text, str):
            return self._err("invalid_request", "text must be a string", "invalid_text")
        if text == "":
            return ok_response(sessionId=self.session_id, revision=self.revision,
                               content=self.text, insertedLength=0,
                               undoDepth=len(self.undo_stack))
        before = self.text
        self.text = before + text
        self.revision += 1
        self.undo_stack.append({"op": "insert", "text": text, "before": before,
                                "after": self.text, "pane": source_pane,
                                "revision": self.revision})
        self.redo_stack.clear()
        return ok_response(sessionId=self.session_id, revision=self.revision,
                           content=self.text, insertedLength=len(text),
                           undoDepth=len(self.undo_stack))

    def undo(self) -> Dict[str, Any]:
        if self.read_only:
            return self._err("read_only", "session is read-only", "read_only")
        if not self.undo_stack:
            return self._err("invalid_command", "undo stack is empty", "empty_undo_stack")
        op = self.undo_stack.pop()
        self.text = op["before"]
        self.revision += 1
        self.redo_stack.append(op)
        self.undo_applied += 1
        return ok_response(sessionId=self.session_id, revision=self.revision,
                           content=self.text, undoneText=op["text"],
                           undoDepth=len(self.undo_stack), redoDepth=len(self.redo_stack))

    def redo(self) -> Dict[str, Any]:
        if self.read_only:
            return self._err("read_only", "session is read-only", "read_only")
        if not self.redo_stack:
            return self._err("invalid_command", "redo stack is empty", "empty_redo_stack")
        op = self.redo_stack.pop()
        self.text = op["after"]
        self.revision += 1
        self.undo_stack.append(op)
        self.redo_applied += 1
        return ok_response(sessionId=self.session_id, revision=self.revision,
                           content=self.text, redoneText=op["text"],
                           undoDepth=len(self.undo_stack), redoDepth=len(self.redo_stack))

    def save(self) -> Dict[str, Any]:
        if self.read_only:
            return self._err("read_only", "session is read-only", "read_only")
        self.tx_counter += 1
        data = self.text.encode("utf-8")
        parent = self.path.parent
        fd, tmp_name = tempfile.mkstemp(prefix=".shell-save-", suffix=".tmp", dir=str(parent))
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self.path)
        except Exception:
            raise
        digest = sha256_bytes(data)
        previous_saved_revision = self.saved_revision
        self.saved_text = self.text
        self.saved_revision = self.revision
        self.save_count += 1
        self.disk_fingerprint = digest
        return ok_response(
            sessionId=self.session_id, assetId=self.asset_id,
            transactionId=f"{self.session_id}-save-{self.tx_counter}",
            previousRevision=f"r{previous_saved_revision}",
            committedRevision=f"r{self.saved_revision}",
            revision=self.revision, savedRevision=self.saved_revision,
            sha256=digest, bytes=len(data), file=self.path.name,
            savedCount=self.save_count,
        )

    def subscribe(self, view_id: str) -> int:
        self.subscribers.add(view_id)
        return len(self.subscribers)

    def unsubscribe(self, view_id: str) -> int:
        self.subscribers.discard(view_id)
        return len(self.subscribers)

    def subscriber_count(self) -> int:
        return len(self.subscribers)

    def snapshot(self) -> Dict[str, Any]:
        return {
            "sessionId": self.session_id,
            "assetId": self.asset_id,
            "displayName": self.display_name,
            "contractVersion": CONTRACT_VERSION,
            "revision": self.revision,
            "savedRevision": self.saved_revision,
            "content": self.text,
            "savedContent": self.saved_text,
            "undoDepth": len(self.undo_stack),
            "redoDepth": len(self.redo_stack),
            "subscribers": sorted(self.subscribers),
            "subscriberCount": len(self.subscribers),
            "saveCount": self.save_count,
            "undoApplied": self.undo_applied,
            "redoApplied": self.redo_applied,
            "diskSha256": sha256_file(self.path),
            "readOnly": self.read_only,
        }
