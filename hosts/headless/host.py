"""Headless host simulator: injects keyboard/text/IME/dialog/drag events into the shell.

No real window, key window, clipboard, IME framework or platform accessibility API is
used or claimed. Events are deterministic synthetic input records for contract/shell
replay. The host log records injected inputs and shell outcomes for evidence.
"""
from __future__ import annotations

from typing import Any, Dict, List

from shell.keymap import normalize_combo
from shell.workbench import WorkbenchShell


class HeadlessHost:
    def __init__(self, shell: WorkbenchShell):
        self.shell = shell
        self.log: List[Dict[str, Any]] = []

    def _log(self, kind: str, data: Dict[str, Any], result: Dict[str, Any]) -> Dict[str, Any]:
        err = result.get("error") if isinstance(result, dict) else None
        entry = {
            "input": dict(data, type=kind),
            "ok": bool(result.get("ok")) if isinstance(result, dict) else False,
            "handled": result.get("handled"),
            "suppressed": result.get("suppressed"),
            "reason": result.get("reason") or (err or {}).get("reason"),
            "command": result.get("command"),
            "errorCode": (err or {}).get("code"),
            "focus": self.shell.focus_state(),
        }
        for key in ("revision", "content", "insertedLength", "undoneText", "redoneText",
                    "sha256", "savedRevision", "transactionId", "paneId", "order",
                    "layer", "buffer", "committedText", "reopenedSessionId"):
            if isinstance(result, dict) and key in result:
                entry[key] = result[key]
        self.log.append(entry)
        return result

    def press_key(self, key: str, modifiers=()) -> Dict[str, Any]:
        res = self.shell.handle_key(key, modifiers)
        try:
            combo = normalize_combo(key, modifiers)
        except Exception:
            combo = f"{'+'.join(modifiers)}+{key}"
        return self._log("key", {"combo": combo, "key": key, "modifiers": list(modifiers)}, res)

    def type_text(self, text: str) -> Dict[str, Any]:
        return self._log("text", {"text": text}, self.shell.type_text(text))

    def ime_start(self) -> Dict[str, Any]:
        return self._log("ime.start", {}, self.shell.ime_start())

    def ime_update(self, text: str) -> Dict[str, Any]:
        return self._log("ime.update", {"text": text}, self.shell.ime_update(text))

    def ime_commit(self, text: str) -> Dict[str, Any]:
        return self._log("ime.commit", {"text": text}, self.shell.ime_commit(text))

    def ime_cancel(self) -> Dict[str, Any]:
        return self._log("ime.cancel", {}, self.shell.ime_cancel())

    def click_pane(self, pane_id: str) -> Dict[str, Any]:
        res = self.shell.focus_pane(pane_id, visible=False, reason="pointer")
        return self._log("pointer.click", {"paneId": pane_id}, res)

    def drag_pane_title(self, pane_id: str, target_index: int) -> Dict[str, Any]:
        start = self.shell.begin_title_drag(pane_id)
        if not start.get("ok"):
            return self._log("pointer.drag", {"paneId": pane_id, "targetIndex": target_index}, start)
        res = self.shell.drop_title_drag(target_index)
        return self._log("pointer.drag", {"paneId": pane_id, "targetIndex": target_index}, res)

    def menu_command(self, command: str) -> Dict[str, Any]:
        res = self.shell.dispatch_command(command, source="menu")
        return self._log("menu.command", {"command": command}, res)

    def page_command(self, command: str) -> Dict[str, Any]:
        res = self.shell.dispatch_command(command, source="page")
        return self._log("page.command", {"command": command}, res)

    def clear_log(self):
        self.log.clear()
