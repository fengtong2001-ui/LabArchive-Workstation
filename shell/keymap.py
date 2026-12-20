"""Keyboard shortcut registry with deterministic normalization and conflict detection."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

MODIFIER_ORDER = ("Mod", "Ctrl", "Alt", "Shift")
KEY_ALIASES = {
    "esc": "escape",
    "tab": "tab",
    "return": "return",
    "enter": "return",
    "left": "left",
    "right": "right",
    "up": "up",
    "down": "down",
    "space": "space",
    "escape": "escape",
}


class KeymapError(ValueError):
    def __init__(self, message, existing: Optional[str] = None):
        super().__init__(message)
        self.existing = existing


def normalize_key(key: str) -> str:
    k = str(key)
    low = k.lower()
    if low in KEY_ALIASES:
        return KEY_ALIASES[low]
    if len(k) == 1:
        return low
    return low


def normalize_modifiers(modifiers: Iterable[str]) -> Tuple[str, ...]:
    mods = set()
    for m in modifiers or ():
        canon = str(m).strip().capitalize()
        if canon == "Cmd" or canon == "Command" or canon == "Meta":
            canon = "Mod"
        if canon not in MODIFIER_ORDER:
            raise KeymapError(f"unknown modifier: {m!r}")
        mods.add(canon)
    return tuple(m for m in MODIFIER_ORDER if m in mods)


def normalize_combo(key: str, modifiers: Iterable[str] = ()) -> str:
    mods = normalize_modifiers(modifiers)
    k = normalize_key(key)
    return "+".join(list(mods) + [k]) if mods else k


@dataclass(frozen=True)
class KeyBinding:
    command: str
    key: str
    modifiers: Tuple[str, ...]
    description: str = ""
    source: str = "default"

    @property
    def combo(self) -> str:
        return normalize_combo(self.key, self.modifiers)


class Keymap:
    def __init__(self):
        self._bindings: Dict[str, KeyBinding] = {}

    def register(self, command: str, key: str, modifiers: Iterable[str] = (),
                 description: str = "", source: str = "default") -> KeyBinding:
        combo = normalize_combo(key, modifiers)
        if combo in self._bindings:
            existing = self._bindings[combo]
            raise KeymapError(
                f"shortcut conflict: {combo!r} already bound to {existing.command!r} "
                f"(tried {command!r})", existing=existing.command)
        if not command or not str(command).strip():
            raise KeymapError("command must be non-empty")
        binding = KeyBinding(command=command, key=normalize_key(key),
                             modifiers=normalize_modifiers(modifiers),
                             description=description, source=source)
        self._bindings[combo] = binding
        return binding

    def resolve(self, key: str, modifiers: Iterable[str] = ()) -> Optional[KeyBinding]:
        return self._bindings.get(normalize_combo(key, modifiers))

    def bindings(self) -> List[KeyBinding]:
        return [self._bindings[k] for k in sorted(self._bindings)]

    def validate(self) -> List[str]:
        seen = {}
        conflicts = []
        for b in self._bindings.values():
            if b.combo in seen:
                conflicts.append(f"{b.combo}: {seen[b.combo]} vs {b.command}")
            seen[b.combo] = b.command
        return conflicts

    def copy(self) -> "Keymap":
        km = Keymap()
        for b in self._bindings.values():
            km.register(b.command, b.key, b.modifiers, b.description, b.source)
        return km


DEFAULT_BINDINGS = [
    # command, key, modifiers, description
    ("file.save", "s", ("Mod",), "Save focused session only"),
    ("edit.undo", "z", ("Mod",), "Undo last edit in focused session"),
    ("edit.redo", "z", ("Mod", "Shift"), "Redo last undo in focused session"),
    ("pane.close", "w", ("Mod",), "Close focused pane (session persists)"),
    ("pane.reopen", "t", ("Mod",), "Reopen most recently closed session as a new rightmost pane"),
    ("pane.focusNext", "tab", ("Ctrl",), "Focus next pane in layout order"),
    ("pane.focusPrev", "tab", ("Ctrl", "Shift"), "Focus previous pane in layout order"),
    ("pane.focus1", "1", ("Alt",), "Focus pane slot 1"),
    ("pane.focus2", "2", ("Alt",), "Focus pane slot 2"),
    ("pane.focus3", "3", ("Alt",), "Focus pane slot 3"),
    ("pane.focus4", "4", ("Alt",), "Focus pane slot 4"),
    ("pane.moveLeft", "left", ("Alt",), "Move focused pane one slot left"),
    ("pane.moveRight", "right", ("Alt",), "Move focused pane one slot right"),
    ("dialog.open", "d", ("Mod", "Shift"), "Open a modal dialog owned by focused pane"),
    ("panel.toggle", "b", ("Mod",), "Toggle side panel layer"),
    ("app.escape", "escape", (), "Exit innermost layer (edit/drag/dialog/panel)"),
]


def default_keymap() -> Keymap:
    km = Keymap()
    for command, key, mods, desc in DEFAULT_BINDINGS:
        km.register(command, key, mods, description=desc)
    conflicts = km.validate()
    if conflicts:
        raise KeymapError("default keymap has conflicts: " + "; ".join(conflicts))
    return km
