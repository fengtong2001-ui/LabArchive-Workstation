"""Headless workbench shell: panes, sessions, focus, layers, IME guard, command routing.

Boundary rules:
- Shell owns layout/focus/layer/shortcut/command routing state only.
- Editors implement EditorPort (injected by hosts/tests); shell never imports engine SDKs,
  OS windowing, filesystem or GUI modules.
- Every write/save/undo goes to the focused pane's session only; closing a pane releases
  its view subscription but never discards session data.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .errors import CONTRACT_VERSION, error_response, ok_response
from .focus import FocusTracker
from .keymap import Keymap, KeymapError, default_keymap, normalize_combo
from .layout import Pane, PaneLayout


class EditorPort:
    """Structural protocol implemented by mock editors (hosts/headless/editors.py)."""

    def content(self) -> str:  # pragma: no cover - interface documentation
        raise NotImplementedError

    def insert_text(self, text: str, source_pane: Optional[str] = None) -> Dict[str, Any]:
        raise NotImplementedError

    def undo(self) -> Dict[str, Any]:
        raise NotImplementedError

    def redo(self) -> Dict[str, Any]:
        raise NotImplementedError

    def save(self) -> Dict[str, Any]:
        raise NotImplementedError

    def subscribe(self, view_id: str) -> int:
        raise NotImplementedError

    def unsubscribe(self, view_id: str) -> int:
        raise NotImplementedError

    def subscriber_count(self) -> int:
        raise NotImplementedError

    def snapshot(self) -> Dict[str, Any]:
        raise NotImplementedError


class WorkbenchShell:
    def __init__(self, keymap: Optional[Keymap] = None):
        self.layout = PaneLayout()
        self.sessions: Dict[str, EditorPort] = {}
        self.focus = FocusTracker()
        self.keymap = keymap if keymap is not None else default_keymap()
        self.events: List[Dict[str, Any]] = []
        self.event_seq = 0
        self.trace_seq = 0
        self.ime: Dict[str, Any] = {"active": False, "owner": None, "buffer": ""}
        self.recent_closed: List[str] = []
        self._pane_counter = 0

    # ---------------- internals ----------------
    def _emit(self, event_type: str, **fields) -> Dict[str, Any]:
        self.event_seq += 1
        ev = {"seq": self.event_seq, "type": event_type}
        ev.update(fields)
        self.events.append(ev)
        return ev

    def _trace(self) -> str:
        self.trace_seq += 1
        return f"shell-{self.trace_seq:04d}"

    def _err(self, code: str, message: str, reason: Optional[str] = None,
             details: Optional[Dict[str, Any]] = None, recoverable: bool = False,
             actions=("none",)) -> Dict[str, Any]:
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    def _require_focus(self, command: str):
        pane = self.focused_pane()
        if pane is None:
            return None, None, self._err(
                "invalid_command", f"command {command!r} requires a focused pane",
                reason="no_focus", details={"command": command})
        editor = self.sessions.get(pane.session_id)
        if editor is None:
            return None, None, self._err(
                "not_found", f"session {pane.session_id!r} is not registered",
                details={"command": command, "sessionId": pane.session_id})
        return pane, editor, None

    def register_session(self, session_id: str, editor: EditorPort) -> Dict[str, Any]:
        if not session_id or session_id in self.sessions:
            return self._err("invalid_command", f"duplicate/invalid session id {session_id!r}",
                             reason="duplicate_session",
                             details={"sessionId": session_id})
        self.sessions[session_id] = editor
        self._emit("session.registered", sessionId=session_id)
        return ok_response(sessionId=session_id)

    def focused_pane(self) -> Optional[Pane]:
        if not self.focus.focused_pane_id:
            return None
        return self.layout.get(self.focus.focused_pane_id)

    def focus_state(self) -> Dict[str, Any]:
        return self.focus.state().to_dict()

    def pane_order(self) -> List[str]:
        return self.layout.ids()

    def _next_pane_id(self) -> str:
        while True:
            self._pane_counter += 1
            candidate = f"pane-{self._pane_counter}"
            if not self.layout.has(candidate):
                return candidate

    # ---------------- panes ----------------
    def open_pane(self, session_id: str, pane_id: Optional[str] = None, title: Optional[str] = None,
                  kind: str = "editor", index: Optional[int] = None,
                  focus: bool = False) -> Dict[str, Any]:
        editor = self.sessions.get(session_id)
        if editor is None:
            return self._err("not_found", f"session {session_id!r} not found",
                             details={"sessionId": session_id})
        pid = pane_id or self._next_pane_id()
        if self.layout.has(pid):
            return self._err("invalid_command", f"pane {pid!r} already exists",
                             reason="duplicate_pane", details={"paneId": pid})
        pane_title = title or str(getattr(editor, "display_name", session_id))
        try:
            pane = self.layout.add_pane(pid, pane_title, session_id, kind=kind, index=index)
        except ValueError as exc:
            return self._err("invalid_request", str(exc), reason="invalid_index",
                             details={"paneId": pid, "index": index})
        subscribers = editor.subscribe(pid)
        if focus or self.focus.focused_pane_id is None:
            self.focus.set_pane(pid, visible=True, reason="pane.opened")
        self._emit("pane.opened", paneId=pid, sessionId=session_id, order=self.layout.ids(),
                   subscribers=subscribers)
        return ok_response(paneId=pid, sessionId=session_id, title=pane_title,
                           subscribers=subscribers, order=self.layout.ids(),
                           focus=self.focus_state())

    def close_pane(self, pane_id: Optional[str] = None, source: str = "command") -> Dict[str, Any]:
        if pane_id is None:
            if self.focus.focused_pane_id is None:
                return self._err("invalid_command", "close_pane requires a focused pane",
                                 reason="no_focus")
            pane_id = self.focus.focused_pane_id
        pane = self.layout.get(pane_id)
        if pane is None:
            return self._err("not_found", f"pane {pane_id!r} not found", details={"paneId": pane_id})
        if self.focus.top_layer() and self.focus.top_layer().get("layer") == "drag" \
                and self.focus.top_layer().get("pane") == pane_id:
            self.focus.pop_layer()
        editor = self.sessions.get(pane.session_id)
        remaining = editor.unsubscribe(pane_id) if editor else 0
        removed, old_index = self.layout.remove_pane(pane_id)
        if pane_id not in self.recent_closed:
            self.recent_closed.append(pane.session_id)
        if self.focus.focused_pane_id == pane_id:
            panes = self.layout.panes()
            if panes:
                target = panes[min(old_index, len(panes) - 1)].pane_id
                self.focus.set_pane(target, visible=True, reason="pane.closed.focus_moved")
            else:
                self.focus.clear("all_panes_closed")
        self._emit("pane.closed", paneId=pane_id, sessionId=pane.session_id, source=source,
                   remainingSubscribers=remaining, order=self.layout.ids(),
                   focusedPaneId=self.focus.focused_pane_id)
        return ok_response(closedPaneId=pane_id, sessionId=pane.session_id,
                           remainingSubscribers=remaining, order=self.layout.ids(),
                           focus=self.focus_state())

    def focus_pane(self, pane_id: str, visible: bool = True, reason: str = "focus") -> Dict[str, Any]:
        if not self.layout.has(pane_id):
            return self._err("not_found", f"pane {pane_id!r} not found", details={"paneId": pane_id})
        if self.focus.dialog_top() or (self.focus.top_layer() and
                                       self.focus.top_layer().get("layer") == "drag"):
            return self._err("invalid_command", "cannot change focused pane while modal layer is open",
                             reason="modal_active", details={"paneId": pane_id})
        self.focus.set_pane(pane_id, visible=visible, reason=reason)
        self._emit("focus.changed", paneId=pane_id, focusVisible=visible, reason=reason,
                   layers=self.focus.layer_names())
        return ok_response(paneId=pane_id, focus=self.focus_state(), order=self.layout.ids())

    def cycle_focus(self, step: int = 1, visible: bool = True,
                    reason: str = "focus.cycle") -> Dict[str, Any]:
        panes = self.layout.panes()
        if not panes:
            return self._err("invalid_command", "no panes to focus", reason="no_focus")
        idx = self.layout.index_of(self.focus.focused_pane_id) \
            if self.focus.focused_pane_id else -1
        if idx < 0:
            nxt = 0 if step >= 0 else len(panes) - 1
        else:
            nxt = (idx + step) % len(panes)
        res = self.focus_pane(panes[nxt].pane_id, visible=visible, reason=reason)
        if res.get("ok"):
            res["movedFrom"] = self.focus.history[-1] if self.focus.history else None
        return res

    def reorder_pane(self, pane_id: str, target_index: int, method: str = "drag") -> Dict[str, Any]:
        if not self.layout.has(pane_id):
            return self._err("not_found", f"pane {pane_id!r} not found", details={"paneId": pane_id})
        res = self.layout.move_pane(pane_id, target_index)
        if not res.get("ok"):
            # normalize trace/contract envelope from layout helper
            return self._err("invalid_request", f"target index {target_index!r} out of range",
                             reason="invalid_index",
                             details={"paneId": pane_id, "targetIndex": target_index,
                                      "count": len(self.layout)})
        if res.get("moved"):
            self._emit("pane.reordered", paneId=pane_id, oldIndex=res["oldIndex"],
                       newIndex=res["newIndex"], order=res["order"], method=method)
        return ok_response(paneId=pane_id, moved=res["moved"], oldIndex=res["oldIndex"],
                           newIndex=res["newIndex"], order=res["order"],
                           focus=self.focus_state(), method=method)

    def move_focused_pane(self, delta: int) -> Dict[str, Any]:
        pane = self.focused_pane()
        if pane is None:
            return self._err("invalid_command", "move pane requires a focused pane",
                             reason="no_focus")
        idx = self.layout.index_of(pane.pane_id)
        return self.reorder_pane(pane.pane_id, max(0, min(len(self.layout) - 1, idx + int(delta))),
                                 method="keyboard")

    def begin_title_drag(self, pane_id: Optional[str] = None) -> Dict[str, Any]:
        pid = pane_id or self.focus.focused_pane_id
        if not pid or not self.layout.has(pid):
            return self._err("not_found", f"pane {pid!r} not found", details={"paneId": pid})
        if self.focus.dialog_top() or any(x["layer"] == "drag" for x in self.focus.layers):
            return self._err("invalid_command", "another modal/drag layer is active",
                             reason="drag_conflict")
        self.focus.push_layer("drag", pane=pid, fromIndex=str(self.layout.index_of(pid)))
        self._emit("drag.started", paneId=pid, fromIndex=self.layout.index_of(pid))
        return ok_response(paneId=pid, dragActive=True, focus=self.focus_state())

    def drop_title_drag(self, target_index: int) -> Dict[str, Any]:
        top = self.focus.top_layer()
        if not top or top["layer"] != "drag":
            return self._err("invalid_command", "no active title drag", reason="no_drag")
        entry = self.focus.pop_layer()
        pane_id = entry.get("pane")
        res = self.reorder_pane(pane_id, target_index, method="drag")
        self._emit("drag.dropped", paneId=pane_id, targetIndex=target_index,
                   ok=bool(res.get("ok")))
        res["dragActive"] = False
        return res

    def panel_toggle(self, force: Optional[bool] = None) -> Dict[str, Any]:
        panel_indices = [i for i, x in enumerate(self.focus.layers) if x["layer"] == "panel"]
        if panel_indices and (force is None or force is False):
            self.focus.layers.pop(panel_indices[-1])
            self._emit("panel.closed", layers=self.focus.layer_names())
            return ok_response(panelOpen=False, layers=self.focus.layer_names(),
                               focus=self.focus_state())
        if not panel_indices:
            self.focus.push_layer("panel")
            self._emit("panel.opened", layers=self.focus.layer_names())
        return ok_response(panelOpen=True, layers=self.focus.layer_names(),
                           focus=self.focus_state())

    def open_dialog(self, owner_pane: Optional[str] = None) -> Dict[str, Any]:
        owner = owner_pane or self.focus.focused_pane_id
        if not owner or not self.layout.has(owner):
            return self._err("invalid_command", "dialog requires an existing owner pane",
                             reason="no_focus")
        if self.focus.dialog_top():
            return self._err("invalid_command", "dialog is already open", reason="dialog_already_open")
        self.focus.focused_pane_id = owner
        self.focus.push_layer("dialog", owner=owner)
        self._emit("dialog.opened", ownerPaneId=owner, reason="dialog.open")
        return ok_response(dialogOpen=True, ownerPaneId=owner, focus=self.focus_state())

    def _close_top_dialog(self) -> Dict[str, Any]:
        entry = self.focus.pop_layer()
        owner = entry.get("owner") if entry else None
        returned = owner
        if owner and not self.layout.has(owner):
            panes = self.layout.panes()
            returned = panes[0].pane_id if panes else None
            if returned:
                self.focus.set_pane(returned, visible=True, reason="dialog.returned")
            else:
                self.focus.clear("all_panes_closed")
        else:
            if owner:
                self.focus.focused_pane_id = owner
            self.focus.focus_visible = True
            self.focus.reason = "dialog.returned"
        self._emit("dialog.closed", ownerPaneId=owner, focusReturnedTo=returned,
                   focusVisible=self.focus.focus_visible)
        return ok_response(dialogOpen=False, focusReturnedTo=returned,
                           focus=self.focus_state())

    def handle_escape(self) -> Dict[str, Any]:
        top = self.focus.top_layer()
        if not top:
            self._emit("escape.handled", layer="none", focusPaneId=self.focus.focused_pane_id)
            return ok_response(layer="none", focus=self.focus_state(), suppressed=False)
        layer = top["layer"]
        if layer == "dialog":
            res = self._close_top_dialog()
            res["layer"] = "dialog"
        elif layer == "drag":
            entry = self.focus.pop_layer()
            self._emit("drag.cancelled", paneId=entry.get("pane"))
            self._emit("escape.handled", layer="drag", focusPaneId=self.focus.focused_pane_id)
            res = ok_response(layer="drag", cancelledDragPaneId=entry.get("pane"),
                              dragActive=False, focus=self.focus_state(), suppressed=False)
        elif layer == "panel":
            self.focus.pop_layer()
            self._emit("panel.closed", layers=self.focus.layer_names())
            self._emit("escape.handled", layer="panel", focusPaneId=self.focus.focused_pane_id)
            res = ok_response(layer="panel", panelOpen=False, focus=self.focus_state(),
                              suppressed=False)
        elif layer == "edit":
            self.focus.pop_layer()
            self._emit("escape.handled", layer="edit", focusPaneId=self.focus.focused_pane_id)
            res = ok_response(layer="edit", focus=self.focus_state(), suppressed=False)
        else:
            self.focus.pop_layer()
            self._emit("escape.handled", layer=layer, focusPaneId=self.focus.focused_pane_id)
            res = ok_response(layer=layer, focus=self.focus_state(), suppressed=False)
        res["layers"] = self.focus.layer_names()
        return res

    # ---------------- commands / keys ----------------
    def suppress(self, reason: str, command: Optional[str] = None, key: Optional[str] = None,
                 **extra) -> Dict[str, Any]:
        fields = {"reason": reason}
        if command is not None:
            fields["command"] = command
        if key is not None:
            fields["key"] = key
        fields.update(extra)
        self._emit("command.suppressed", **fields)
        out = ok_response(handled=False, suppressed=True, reason=reason, focus=self.focus_state())
        if command is not None:
            out["command"] = command
        if key is not None:
            out["key"] = key
        return out

    def handle_key(self, key: str, modifiers=()) -> Dict[str, Any]:
        try:
            combo = normalize_combo(key, modifiers)
        except KeymapError as exc:
            return self._err("invalid_command", str(exc), reason="invalid_key",
                             details={"key": str(key)})
        if self.ime["active"]:
            return self.suppress("ime_composing", key=combo)
        binding = self.keymap.resolve(key, modifiers)
        if binding is None:
            self._emit("key.unbound", combo=combo)
            return ok_response(handled=False, suppressed=False, reason="unbound", key=combo,
                               focus=self.focus_state())
        top = self.focus.top_layer()
        if top and top["layer"] in {"dialog", "drag"} and binding.command != "app.escape":
            reason = "dialog_modal" if top["layer"] == "dialog" else "drag_active"
            res = self.suppress(reason, command=binding.command, key=combo)
            return res
        res = self.dispatch_command(binding.command, source="shortcut", combo=combo)
        res = dict(res)
        res.setdefault("handled", True)
        res.setdefault("command", binding.command)
        res.setdefault("key", combo)
        return res

    def dispatch_command(self, command: str, source: str = "menu",
                         combo: Optional[str] = None,
                         context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if self.ime["active"]:
            return self.suppress("ime_composing", command=command, key=combo)
        top = self.focus.top_layer()
        if top and top["layer"] in {"dialog", "drag"} and command != "app.escape":
            return self.suppress("dialog_modal" if top["layer"] == "dialog" else "drag_active",
                                 command=command, key=combo)
        if command == "app.escape":
            res = self.handle_escape()
        elif command == "dialog.open":
            res = self.open_dialog()
        elif command == "panel.toggle":
            res = self.panel_toggle()
        elif command == "pane.focusNext":
            res = self.cycle_focus(1, visible=True)
        elif command == "pane.focusPrev":
            res = self.cycle_focus(-1, visible=True)
        elif command.startswith("pane.focus") and command[10:].isdigit():
            slot = int(command[10:]) - 1
            panes = self.layout.panes()
            if slot < 0 or slot >= len(panes):
                res = self._err("not_found", f"pane slot {slot + 1} does not exist",
                                reason="no_such_slot",
                                details={"slot": slot + 1, "count": len(panes)})
            else:
                res = self.focus_pane(panes[slot].pane_id, visible=True, reason="focus.slot")
        elif command == "pane.moveLeft":
            res = self.move_focused_pane(-1)
        elif command == "pane.moveRight":
            res = self.move_focused_pane(1)
        elif command == "pane.close":
            pane, _editor, err = self._require_focus(command)
            res = err if err else self.close_pane(pane.pane_id, source=source)
        elif command == "pane.reopen":
            if not self.recent_closed:
                res = self._err("not_found", "no recently closed session to reopen",
                                reason="no_closed_pane")
            else:
                sid = self.recent_closed.pop()
                editor = self.sessions.get(sid)
                title = str(getattr(editor, "display_name", sid)) if editor else sid
                res = self.open_pane(sid, title=title, focus=True)
                if res.get("ok"):
                    res["reopenedSessionId"] = sid
                    self._emit("pane.reopened", paneId=res["paneId"], sessionId=sid,
                               order=self.layout.ids())
        elif command in {"edit.undo", "edit.redo"}:
            pane, editor, err = self._require_focus(command)
            if err:
                res = err
            else:
                res = editor.undo() if command == "edit.undo" else editor.redo()
                if res.get("ok"):
                    res["paneId"] = pane.pane_id
                    res["focus"] = self.focus_state()
                    self._emit("undo.applied" if command == "edit.undo" else "redo.applied",
                               sessionId=pane.session_id, paneId=pane.pane_id,
                               revision=res.get("revision"))
                else:
                    self._emit("command.rejected", command=command, code=res.get("error", {}).get("code"))
        elif command == "file.save":
            pane, editor, err = self._require_focus(command)
            if err:
                res = err
            else:
                res = editor.save()
                if res.get("ok"):
                    res["paneId"] = pane.pane_id
                    res["focus"] = self.focus_state()
                    self._emit("save.committed", sessionId=pane.session_id, paneId=pane.pane_id,
                               transactionId=res.get("transactionId"), sha256=res.get("sha256"),
                               revision=res.get("revision"), savedRevision=res.get("savedRevision"))
                else:
                    self._emit("command.rejected", command=command, code=res.get("error", {}).get("code"))
        else:
            res = self._err("invalid_command", f"unknown command {command!r}",
                            reason="unknown_command", details={"command": command})
        res = dict(res)
        res.setdefault("command", command)
        res.setdefault("source", source)
        res.setdefault("focus", self.focus_state())
        return res

    # ---------------- text / IME ----------------
    def type_text(self, text: str) -> Dict[str, Any]:
        if self.ime["active"]:
            return self.suppress("ime_composing", key="text")
        top = self.focus.top_layer()
        if top and top["layer"] == "dialog":
            return self.suppress("dialog_modal", key="text")
        pane, editor, err = self._require_focus("type_text")
        if err:
            return err
        res = editor.insert_text(text, source_pane=pane.pane_id)
        if res.get("ok"):
            self._emit("draft.changed", sessionId=pane.session_id, paneId=pane.pane_id,
                       revision=res.get("revision"), insertedLength=len(text),
                       contentLength=len(res.get("content", "")))
            res = dict(res)
            res["paneId"] = pane.pane_id
            res["focus"] = self.focus_state()
        return res

    def ime_start(self) -> Dict[str, Any]:
        if self.ime["active"]:
            return self._err("invalid_command", "IME composition already active",
                             reason="ime_already_active")
        top = self.focus.top_layer()
        if top and top["layer"] in {"dialog", "drag"}:
            return self.suppress("dialog_modal" if top["layer"] == "dialog" else "drag_active",
                                 key="ime.start")
        pane, _editor, err = self._require_focus("ime.start")
        if err:
            return err
        self.ime = {"active": True, "owner": pane.pane_id, "buffer": ""}
        self._emit("ime.started", paneId=pane.pane_id, sessionId=pane.session_id)
        return ok_response(composing=True, ownerPaneId=pane.pane_id, buffer="",
                           focus=self.focus_state())

    def ime_update(self, text: str) -> Dict[str, Any]:
        if not self.ime["active"]:
            return self._err("invalid_command", "IME composition is not active",
                             reason="ime_not_active")
        self.ime["buffer"] += text
        self._emit("ime.updated", paneId=self.ime["owner"], bufferLength=len(self.ime["buffer"]))
        return ok_response(composing=True, buffer=self.ime["buffer"], focus=self.focus_state())

    def ime_commit(self, text: str) -> Dict[str, Any]:
        if not self.ime["active"]:
            return self._err("invalid_command", "IME composition is not active",
                             reason="ime_not_active")
        owner = self.ime["owner"]
        self.ime = {"active": False, "owner": None, "buffer": ""}
        pane = self.layout.get(owner)
        editor = self.sessions.get(pane.session_id) if pane else None
        if pane is None or editor is None:
            return self._err("not_found", "IME owner pane/session no longer exists",
                             reason="ime_owner_missing", details={"paneId": owner})
        self.focus.focused_pane_id = owner
        self.focus.focus_visible = True
        self.focus.reason = "ime.commit"
        if text:
            res = editor.insert_text(text, source_pane=owner)
        else:
            res = ok_response(sessionId=owner, revision=getattr(editor, "revision", None),
                              content=editor.content(), insertedLength=0)
        if res.get("ok"):
            self._emit("ime.committed", paneId=owner, sessionId=pane.session_id,
                       insertedLength=len(text), revision=res.get("revision"))
            if text:
                self._emit("draft.changed", sessionId=pane.session_id, paneId=owner,
                           revision=res.get("revision"), insertedLength=len(text),
                           contentLength=len(res.get("content", "")))
            res = dict(res)
            res["composing"] = False
            res["paneId"] = owner
            res["focus"] = self.focus_state()
            res["committedText"] = text
        return res

    def ime_cancel(self) -> Dict[str, Any]:
        if not self.ime["active"]:
            return self._err("invalid_command", "IME composition is not active",
                             reason="ime_not_active")
        owner = self.ime["owner"]
        self.ime = {"active": False, "owner": None, "buffer": ""}
        self.focus.reason = "ime.cancel"
        self._emit("ime.cancelled", paneId=owner)
        return ok_response(composing=False, focus=self.focus_state())

    # ---------------- inspection ----------------
    def view_info(self, pane_id: str) -> Dict[str, Any]:
        pane = self.layout.get(pane_id)
        if pane is None:
            return self._err("not_found", f"pane {pane_id!r} not found", details={"paneId": pane_id})
        editor = self.sessions.get(pane.session_id)
        snap = editor.snapshot() if editor else {}
        return ok_response(paneId=pane_id, sessionId=pane.session_id, title=pane.title,
                           content=editor.content() if editor else None,
                           revision=snap.get("revision"), savedRevision=snap.get("savedRevision"),
                           subscribers=snap.get("subscribers"),
                           layoutRect=pane.view_state.get("rect"))

    def summary(self) -> Dict[str, Any]:
        return {
            "contractVersion": CONTRACT_VERSION,
            "order": self.layout.ids(),
            "focus": self.focus_state(),
            "sessions": {sid: ed.snapshot() for sid, ed in self.sessions.items()},
            "recentClosed": list(self.recent_closed),
            "composing": bool(self.ime["active"]),
            "events": len(self.events),
        }
