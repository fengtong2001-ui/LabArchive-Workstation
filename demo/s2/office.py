"""DEMO-02 office configuration switch regression workspace (MOD-B + SHELL-01).

Uses only existing ProjectStore sandbox storage (no new storage layer), real
MOD-F/MOD-A/MOD-G sessions, and headless SHELL-01 panes.  WpsConfigAdapter owns only
configuration; toolbar/shortcut switches must never mutate sessions, selections,
cursors, keymap bindings or draft storage.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from adapters.wps_config import WpsConfigAdapter
from core.project import ProjectStore
from editors.document import DocumentSession
from editors.grid import GridSession
from editors.slides import SlidesSession
from shell import WorkbenchShell

from .panes import SheetPaneEditor, SlidesPaneEditor, WordPaneEditor


def _sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class OfficeSwitchWorkspace:
    def __init__(self, workdir):
        self.root = Path(workdir).resolve()
        if self.root.exists() and any(self.root.iterdir()):
            raise ValueError("OfficeSwitchWorkspace requires a fresh empty workspace root")
        self.root.mkdir(parents=True, exist_ok=True)
        self.base = self.root / "office"
        self.base.mkdir(parents=True, exist_ok=True)
        self.clock_tick = 0
        self.persist_seq = 0
        self.store = ProjectStore(self.base / "sandbox", clock=self._clock)

        seed_doc = DocumentSession("seed-office-word", document_id="doc-office",
                                   title="WPS 文字文档")
        p1_res = seed_doc.insert_paragraph("实验档案 WPS 文字初始段落", "Normal")
        if not p1_res.get("ok"):
            raise ValueError("seed word failed: %s" % (p1_res,))
        self.word_paragraph_id = p1_res["result"]["blockId"]
        seed_sheet = GridSession("wb-office", display_name="工作簿.xlsx",
                                 session_id="seed-office-sheet")
        cells = [("A1", "项目", "text"), ("B1", "数值", "text"),
                 ("A2", "甲", "text"), ("B2", 1, "number"),
                 ("A3", "乙", "text"), ("B3", 2, "number"),
                 ("A4", "丙", "text"), ("B4", 3, "number")]
        for addr, value, vtype in cells:
            res = seed_sheet.set_cell_value(addr, value, vtype)
            if not res.get("ok"):
                raise ValueError("seed sheet failed: %s" % (res,))
        seed_slides = SlidesSession("seed-office-slides", presentation_id="pres-office",
                                    title="WPS 演示", initial_slides=0)
        sl_res = seed_slides.insert_slide(title="初始页", body="切换工具区不改变本页")
        if not sl_res.get("ok"):
            raise ValueError("seed slides failed: %s" % (sl_res,))

        seeds = [
            ("asset:demo02:word", "sandbox/word.snapshot", "doc.document.v1",
             seed_doc.snapshot_json(), "文档.docx"),
            ("asset:demo02:sheet", "sandbox/sheet.snapshot", "grid.workbook.v1",
             json.dumps(seed_sheet.snapshot(), ensure_ascii=False, sort_keys=True),
             "工作簿.xlsx"),
            ("asset:demo02:slides", "sandbox/slides.snapshot", "slides.presentation.v1",
             seed_slides.snapshot_json(), "演示.pptx"),
        ]
        for asset_id, locator, fmt, text, title in seeds:
            reg = self.store.register_asset(locator=locator, content=text, format=fmt,
                                            fingerprint=_sha_text(text), title=title,
                                            asset_id=asset_id)
            if not reg.get("ok"):
                raise ValueError("seed store register failed: %s" % (reg,))

        self.word = DocumentSession.open_from_store(self.store, "asset:demo02:word",
                                                     session_id="office-word")
        self.sheet = GridSession.open_from_store(self.store, "asset:demo02:sheet",
                                                  workbook_id="wb-office",
                                                  display_name="工作簿.xlsx",
                                                  session_id="office-sheet")
        self.slides = SlidesSession.open_from_store(self.store, "asset:demo02:slides",
                                                     session_id="office-slides")
        self.word.set_cursor(self.word_paragraph_id, 4)
        self.sheet.select_range("B2:B4")

        self.shell = WorkbenchShell()
        self.panes = {
            "word": WordPaneEditor(self.word, "pane-word", "文档.docx",
                                   persist=lambda: self._persist("word")),
            "sheet": SheetPaneEditor(self.sheet, "pane-sheet", "工作簿.xlsx",
                                     persist=lambda: self._persist("sheet")),
            "slides": SlidesPaneEditor(self.slides, "pane-slides", "演示.pptx",
                                       persist=lambda: self._persist("slides")),
        }
        self.pane_ids = {"word": "pWord", "sheet": "pSheet", "slides": "pSlides"}
        for comp in ("word", "sheet", "slides"):
            pane = self.panes[comp]
            self.shell.register_session(pane.session_id, pane)
            opened = self.shell.open_pane(pane.session_id, pane_id=self.pane_ids[comp],
                                          title=pane.display_name, kind=comp,
                                          focus=(comp == "word"))
            if not opened.get("ok"):
                raise ValueError("office pane open failed: %s" % (opened,))
        self.shell.focus_pane(self.pane_ids["word"], visible=True, reason="initial")
        self.adapter = WpsConfigAdapter(
            sessions={"word": self.word, "sheet": self.sheet, "slides": self.slides},
            shell=self.shell)
        self.adapter.activate_component("word")
        self.initial_keymap = self.keymap_state()

    def _clock(self):
        self.clock_tick += 1
        return "2026-12-16T16:00:%02dZ" % (self.clock_tick % 60)

    def _persist(self, component):
        self.persist_seq += 1
        sess = getattr(self, component)
        return sess.persist_draft(command_id="demo02-office-%s-%03d" % (component,
                                                                        self.persist_seq))

    def keymap_state(self):
        return [{"combo": b.combo, "command": b.command, "source": b.source}
                for b in self.shell.keymap.bindings()]

    def focus_component(self, component):
        res = self.shell.focus_pane(self.pane_ids[component], visible=True,
                                    reason="tab.switch")
        if res.get("ok"):
            self.adapter.activate_component(component)
        return res

    def draft_states(self):
        out = {}
        for comp in ("word", "sheet", "slides"):
            sess = getattr(self, comp)
            sid = getattr(sess, "store_session_id", None)
            info = self.store.session_info(sid) if sid else {"ok": False}
            out[comp] = {"storeSessionId": sid, "draftRev": info.get("draftRev"),
                         "assetId": info.get("assetId"),
                         "draftHash": info.get("draftContentHash")}
        return out

    def session_snapshots(self):
        return {
            "word": self.word.snapshot_json(),
            "sheet": json.dumps(self.sheet.snapshot(), ensure_ascii=False, sort_keys=True),
            "slides": self.slides.snapshot_json(),
        }

    def state_summary(self):
        return {
            "order": self.shell.pane_order(),
            "focus": self.shell.focus_state(),
            "activeComponent": self.adapter.active_component,
            "toolbars": dict(self.adapter.active_toolbar),
            "shortcutOverrides": {k: dict(v) for k, v in self.adapter.shortcut_overrides.items()},
            "keymap": self.keymap_state(),
            "wordCursor": self.word.cursor,
            "sheetSelection": self.sheet.selection_info(),
            "slidesOrder": [s["slideId"] for s in self.slides.thumbnails()],
            "wordParagraphs": [p["text"] for p in self.word.paragraph_texts()],
            "sheetB4": self.sheet.cell_value("B4"),
            "drafts": self.draft_states(),
        }


__all__ = ["OfficeSwitchWorkspace"]
