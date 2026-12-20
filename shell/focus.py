"""Focus and layer stack state for the shell (no OS/window APIs)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional


@dataclass
class FocusState:
    focused_pane_id: Optional[str]
    focus_target: Optional[str]
    focus_visible: bool
    reason: str
    layers: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, object]:
        return {
            "focusedPaneId": self.focused_pane_id,
            "focusTarget": self.focus_target,
            "focusVisible": self.focus_visible,
            "reason": self.reason,
            "layers": list(self.layers),
        }


class FocusTracker:
    def __init__(self):
        self.focused_pane_id: Optional[str] = None
        self.focus_visible = False
        self.reason = "initial"
        self.history: List[str] = []
        self.layers: List[Dict[str, str]] = []

    def layer_names(self) -> List[str]:
        return [layer["layer"] for layer in self.layers]

    def top_layer(self) -> Optional[Dict[str, str]]:
        return self.layers[-1] if self.layers else None

    def dialog_top(self) -> bool:
        top = self.top_layer()
        return bool(top and top["layer"] == "dialog")

    def set_pane(self, pane_id: str, visible: bool = True, reason: str = "focus"):
        if self.focused_pane_id and self.focused_pane_id != pane_id:
            self.history.append(self.focused_pane_id)
        self.focused_pane_id = pane_id
        self.focus_visible = bool(visible)
        self.reason = reason

    def clear(self, reason: str = "no_pane"):
        self.focused_pane_id = None
        self.focus_visible = False
        self.reason = reason

    def push_layer(self, layer: str, **meta):
        entry = {"layer": layer}
        entry.update({k: str(v) for k, v in meta.items() if v is not None})
        self.layers.append(entry)
        if layer == "dialog":
            self.focus_visible = True
            self.reason = "dialog.opened"

    def pop_layer(self) -> Optional[Dict[str, str]]:
        if not self.layers:
            return None
        entry = self.layers.pop()
        if entry["layer"] == "dialog":
            owner = entry.get("owner")
            if owner and self.focused_pane_id == owner:
                self.focus_visible = True
                self.reason = "dialog.returned"
        return entry

    def state(self) -> FocusState:
        if self.dialog_top():
            target = "dialog"
            visible = True
        elif self.focused_pane_id:
            target = "pane:" + self.focused_pane_id
            visible = self.focus_visible
        elif self.layers:
            target = "layer:" + self.layers[-1]["layer"]
            visible = False
        else:
            target = None
            visible = False
        return FocusState(
            focused_pane_id=self.focused_pane_id,
            focus_target=target,
            focus_visible=visible,
            reason=self.reason,
            layers=self.layer_names(),
        )
