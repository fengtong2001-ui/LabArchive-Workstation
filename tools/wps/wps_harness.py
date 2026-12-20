"""Headless WPS composition harness for MOD-B tests (public ports only).

Wraps real MOD-A/MOD-F/MOD-G editor sessions as SHELL-01 EditorPort panes, attaches
them to WorkbenchShell + WpsConfigAdapter, and composes B01 multi-component tabs or
B02/B03 single-component scenarios.  No GUI/Office/WPS process, no filesystem access
outside the explicit fresh workdir sandbox, no new document storage layer.
"""
from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path

from adapters.wps_config import WpsConfigAdapter
from core.project import ProjectStore
from editors.document import DocumentSession
from editors.grid import GridSession
from editors.slides import SlidesSession
from shell import WorkbenchShell
from shell.errors import error_response, ok_response


def _sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class _PaneBase:
    component = "base"

    def __init__(self, session, session_id, display_name=None):
        self.session = session
        self.session_id = session_id
        self.display_name = display_name or getattr(session, "display_name", session_id)
        self.asset_id = getattr(session, "asset_id", "asset:%s:%s" % (self.component, session_id))
        self.subscribers = set()
        self.save_count = 0
        self.saved_revision = None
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

    def _save_store_draft(self, revision):
        persist = getattr(self.session, "persist_draft", None)
        if callable(persist):
            cmd = "wps-%s-save-%d" % (self.session_id, self.save_count + 1)
            receipt = persist(command_id=cmd)
            if not receipt.get("ok"):
                return receipt
            self.save_count += 1
            self.saved_revision = receipt.get("draftRev")
            return ok_response(
                sessionId=self.session_id, assetId=self.asset_id,
                component=self.component,
                transactionId="store-draft-%s-%d" % (receipt.get("sessionId", "s"),
                                                    receipt.get("draftRev", 0)),
                revision=revision, savedRevision=receipt.get("draftRev"),
                draftRev=receipt.get("draftRev"),
                sha256=receipt.get("contentHash"),
                saveCount=self.save_count,
                storeSessionId=getattr(self.session, "store_session_id", None))
        self.save_count += 1
        self.saved_revision = revision
        return ok_response(
            sessionId=self.session_id, assetId=self.asset_id, component=self.component,
            transactionId="%s-save-%d" % (self.session_id, self.save_count),
            revision=revision, savedRevision=revision,
            sha256=_sha_text(self.content()), saveCount=self.save_count)


class WordPaneEditor(_PaneBase):
    component = "word"

    def __init__(self, session, session_id="wps-word", display_name="文档.docx",
                 initial_cursor=None):
        super().__init__(session, session_id, display_name)
        self.saved_revision = getattr(session, "document_version", "r1")
        if initial_cursor:
            session.set_cursor(initial_cursor[0], initial_cursor[1])
        elif session.cursor is None:
            texts = session.paragraph_texts()
            if texts:
                session.set_cursor(texts[0]["id"], 0)

    def content(self):
        return "\n".join(t["text"] for t in self.session.paragraph_texts())

    def cursor_state(self):
        return dict(self.session.cursor) if self.session.cursor else None

    def set_cursor(self, block_id, offset=0):
        return self.session.set_cursor(block_id, offset)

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
        return self._save_store_draft(self.session.document_version)

    def snapshot(self):
        return {
            "sessionId": self.session_id, "assetId": self.asset_id,
            "component": "word", "displayName": self.display_name,
            "contractVersion": "1.0.0", "revision": self.session.document_version,
            "savedRevision": self.saved_revision, "content": self.content(),
            "cursor": self.cursor_state(),
            "undoDepth": len(self.session.undo_stack),
            "redoDepth": len(self.session.redo_stack),
            "subscribers": sorted(self.subscribers),
            "subscriberCount": len(self.subscribers),
            "saveCount": self.save_count, "undoApplied": self.undo_applied,
            "redoApplied": self.redo_applied,
            "storeSessionId": getattr(self.session, "store_session_id", None),
        }


class SheetPaneEditor(_PaneBase):
    component = "sheet"

    def __init__(self, session, session_id="wps-sheet", display_name="工作簿.xlsx"):
        super().__init__(session, session_id, display_name)
        self.saved_revision = getattr(session, "revision", 1)

    def active_cell(self):
        return self.session.selection_info()["anchor"]

    def content(self):
        val = self.session.cell_value(self.active_cell())
        return "" if val is None else str(val)

    def insert_text(self, text, source_pane=None):
        if not isinstance(text, str):
            return error_response("invalid_request", "text must be a string",
                                  reason="invalid_text", trace_id=self._trace())
        cell = self.active_cell()
        res = self.session.edit_cell(cell, self.content() + text)
        if not res.get("ok"):
            return res
        return ok_response(sessionId=self.session_id, revision=res.get("nextRev"),
                           content=self.content(), insertedLength=len(text),
                           undoDepth=len(self.session.undo_stack),
                           activeCell=cell)

    def undo(self):
        res = self.session.undo()
        if not res.get("ok"):
            return res
        self.undo_applied += 1
        return ok_response(sessionId=self.session_id, revision=res.get("revision"),
                           content=self.content(), undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack),
                           selection=self.session.selection_info())

    def redo(self):
        res = self.session.redo()
        if not res.get("ok"):
            return res
        self.redo_applied += 1
        return ok_response(sessionId=self.session_id, revision=res.get("revision"),
                           content=self.content(), undoDepth=len(self.session.undo_stack),
                           redoDepth=len(self.session.redo_stack),
                           selection=self.session.selection_info())

    def save(self):
        return self._save_store_draft("g%d" % self.session.revision)

    def snapshot(self):
        return {
            "sessionId": self.session_id, "assetId": self.asset_id,
            "component": "sheet", "displayName": self.display_name,
            "contractVersion": "1.0.0", "revision": "g%d" % self.session.revision,
            "savedRevision": self.saved_revision, "content": self.content(),
            "selection": self.session.selection_info(),
            "undoDepth": len(self.session.undo_stack),
            "redoDepth": len(self.session.redo_stack),
            "subscribers": sorted(self.subscribers),
            "subscriberCount": len(self.subscribers),
            "saveCount": self.save_count, "undoApplied": self.undo_applied,
            "redoApplied": self.redo_applied,
            "storeSessionId": getattr(self.session, "store_session_id", None),
        }


class SlidesPaneEditor(_PaneBase):
    component = "slides"

    def __init__(self, session, session_id="wps-slides", display_name="演示.pptx"):
        super().__init__(session, session_id, display_name)
        self.saved_revision = getattr(session, "presentation_version", "r1")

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
        return self._save_store_draft(self.session.presentation_version)

    def snapshot(self):
        return {
            "sessionId": self.session_id, "assetId": self.asset_id,
            "component": "slides", "displayName": self.display_name,
            "contractVersion": "1.0.0", "revision": self.session.presentation_version,
            "savedRevision": self.saved_revision, "content": self.content(),
            "selection": self.session.selection_state(),
            "order": [s["slideId"] for s in self.session.thumbnails()],
            "undoDepth": len(self.session.undo_stack),
            "redoDepth": len(self.session.redo_stack),
            "subscribers": sorted(self.subscribers),
            "subscriberCount": len(self.subscribers),
            "saveCount": self.save_count, "undoApplied": self.undo_applied,
            "redoApplied": self.redo_applied,
            "storeSessionId": getattr(self.session, "store_session_id", None),
        }


class WpsWorkspaceHarness:
    """B01 composition: three real sessions in separate ProjectStore assets + shell panes."""

    def __init__(self, workdir):
        base = Path(tempfile.mkdtemp(prefix="wps-workspace-", dir=str(workdir)))
        self.base = base
        self.sandbox = base / "sandbox"
        self.clock_tick = 0
        self.store = ProjectStore(self.sandbox, clock=self._clock)
        # Initial in-memory editor sessions -> snapshots registered as three separate assets
        doc0 = DocumentSession(session_id="seed-word", document_id="doc-wps",
                               title="WPS 文字文档")
        p1 = doc0.insert_paragraph("实验档案 WPS 文字初始段落", "Normal")["result"]["blockId"]
        self.word_paragraph_id = p1
        sheet0 = GridSession("wb-wps", display_name="工作簿.xlsx", session_id="seed-sheet")
        sheet0.set_cell_value("A1", "项目", "text")
        sheet0.set_cell_value("B1", "数值", "text")
        sheet0.set_cell_value("A2", "甲", "text")
        sheet0.set_cell_value("B2", 1, "number")
        sheet0.set_cell_value("A3", "乙", "text")
        sheet0.set_cell_value("B3", 2, "number")
        sheet0.set_cell_value("A4", "丙", "text")
        sheet0.set_cell_value("B4", 3, "number")
        slides0 = SlidesSession(session_id="seed-slides", presentation_id="pres-wps",
                                title="WPS 演示", initial_slides=1)
        seeds = [
            ("asset:wps:word", "sandbox/word.snapshot", "doc.document.v1",
             doc0.snapshot_json(), "文档.docx"),
            ("asset:wps:sheet", "sandbox/sheet.snapshot", "grid.workbook.v1",
             json.dumps(sheet0.snapshot(), ensure_ascii=False, sort_keys=True), "工作簿.xlsx"),
            ("asset:wps:slides", "sandbox/slides.snapshot", "slides.presentation.v1",
             slides0.snapshot_json(), "演示.pptx"),
        ]
        for aid, locator, fmt, text, title in seeds:
            reg = self.store.register_asset(locator=locator, content=text, format=fmt,
                                            fingerprint=_sha_text(text), title=title,
                                            asset_id=aid)
            if not reg.get("ok"):
                raise RuntimeError(reg)
        self.word = DocumentSession.open_from_store(self.store, "asset:wps:word",
                                                    session_id="wps-word-doc")
        self.sheet = GridSession.open_from_store(self.store, "asset:wps:sheet",
                                                 workbook_id="wb-wps",
                                                 display_name="工作簿.xlsx",
                                                 session_id="wps-sheet-grid")
        self.slides = SlidesSession.open_from_store(self.store, "asset:wps:slides",
                                                    session_id="wps-slides-pres")
        self.panes = {
            "word": WordPaneEditor(self.word, "session-word", "文档.docx",
                                   initial_cursor=(p1, 3)),
            "sheet": SheetPaneEditor(self.sheet, "session-sheet", "工作簿.xlsx"),
            "slides": SlidesPaneEditor(self.slides, "session-slides", "演示.pptx"),
        }
        self.shell = WorkbenchShell()
        self.pane_ids = {"word": "pane-word", "sheet": "pane-sheet", "slides": "pane-slides"}
        for comp in ("word", "sheet", "slides"):
            ed = self.panes[comp]
            self.shell.register_session(ed.session_id, ed)
            res = self.shell.open_pane(ed.session_id, pane_id=self.pane_ids[comp],
                                       title=ed.display_name, kind=comp,
                                       focus=(comp == "word"))
            if not res.get("ok"):
                raise RuntimeError(res)
        self.shell.focus_pane(self.pane_ids["word"], visible=True, reason="initial")
        self.adapter = WpsConfigAdapter(sessions={
            "word": self.word, "sheet": self.sheet, "slides": self.slides},
            shell=self.shell)
        self.adapter.activate_component("word")

    def _clock(self):
        self.clock_tick += 1
        return "2026-12-16T12:00:%02dZ" % (self.clock_tick % 60)

    def activate(self, component):
        res = self.shell.focus_pane(self.pane_ids[component], visible=True,
                                    reason="tab.switch")
        if res.get("ok"):
            self.adapter.activate_component(component)
        return res

    def drag_tab(self, component, target_index):
        pane_id = self.pane_ids[component]
        start = self.shell.begin_title_drag(pane_id)
        if not start.get("ok"):
            return start
        return self.shell.drop_title_drag(target_index)

    def layout_rects(self, mode="grid", columns=2):
        return self.shell.layout.rects(mode=mode, columns=columns)

    def session_drafts(self):
        out = {}
        for comp in ("word", "sheet", "slides"):
            sess = getattr(self, comp)
            sid = getattr(sess, "store_session_id", None)
            info = self.store.session_info(sid) if sid else {"ok": False}
            out[comp] = {"storeSessionId": sid, "draftRev": info.get("draftRev"),
                         "assetId": info.get("assetId"),
                         "draftHash": info.get("draftContentHash")}
        return out

    def state_summary(self):
        return {
            "order": self.shell.pane_order(),
            "focus": self.shell.focus_state(),
            "activeComponent": self.adapter.active_component,
            "wordCursor": self.panes["word"].cursor_state(),
            "sheetSelection": self.sheet.selection_info(),
            "slidesSelection": self.slides.selection_state(),
            "drafts": self.session_drafts(),
            "toolbars": dict(self.adapter.active_toolbar),
        }
