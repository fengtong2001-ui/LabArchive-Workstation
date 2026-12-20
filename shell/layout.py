"""Pane layout: ordered panes, default-right insertion, close compaction, reorder, slot rects.

Layout only stores view metadata (pane id, title, kind, session binding, short-term view
state). Sessions/data live outside the layout (see WorkbenchShell registry).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from math import ceil
from typing import Dict, List, Optional

from .errors import error_response


@dataclass
class Pane:
    pane_id: str
    title: str
    session_id: str
    kind: str = "editor"
    view_state: Dict[str, object] = field(default_factory=dict)


class PaneLayout:
    def __init__(self):
        self._panes: List[Pane] = []
        self._by_id: Dict[str, Pane] = {}

    def __len__(self):
        return len(self._panes)

    def panes(self) -> List[Pane]:
        return list(self._panes)

    def ids(self) -> List[str]:
        return [p.pane_id for p in self._panes]

    def has(self, pane_id: str) -> bool:
        return pane_id in self._by_id

    def get(self, pane_id: str) -> Optional[Pane]:
        return self._by_id.get(pane_id)

    def index_of(self, pane_id: str) -> int:
        pane = self._by_id.get(pane_id)
        if pane is None:
            return -1
        return self._panes.index(pane)

    def add_pane(self, pane_id: str, title: str, session_id: str, kind: str = "editor",
                 index: Optional[int] = None) -> Pane:
        if not pane_id or pane_id in self._by_id:
            raise ValueError(f"duplicate/empty pane_id: {pane_id!r}")
        pane = Pane(pane_id=pane_id, title=title, session_id=session_id, kind=kind)
        if index is None:
            self._panes.append(pane)  # new panes default to the right end
        else:
            if index < 0 or index > len(self._panes):
                raise ValueError(f"index out of range: {index}")
            self._panes.insert(index, pane)
        self._by_id[pane_id] = pane
        return pane

    def remove_pane(self, pane_id: str):
        pane = self._by_id.get(pane_id)
        if pane is None:
            return None, -1
        old_index = self._panes.index(pane)
        self._panes.pop(old_index)  # remaining panes compact / shift left in order
        del self._by_id[pane_id]
        return pane, old_index

    def move_pane(self, pane_id: str, target_index: int):
        pane = self._by_id.get(pane_id)
        if pane is None:
            return error_response("not_found", f"pane {pane_id!r} not found",
                                  details={"paneId": pane_id})
        n = len(self._panes)
        if not isinstance(target_index, int) or target_index < 0 or target_index >= n:
            return error_response("invalid_request", f"target index {target_index!r} out of range",
                                  reason="invalid_index", details={"targetIndex": target_index,
                                                                   "count": n})
        old_index = self._panes.index(pane)
        if old_index == target_index:
            return {"ok": True, "moved": False, "oldIndex": old_index,
                    "newIndex": old_index, "order": self.ids()}
        self._panes.pop(old_index)
        self._panes.insert(target_index, pane)
        return {"ok": True, "moved": True, "oldIndex": old_index,
                "newIndex": target_index, "order": self.ids()}

    def move_pane_by_step(self, pane_id: str, delta: int):
        pane = self._by_id.get(pane_id)
        if pane is None:
            return error_response("not_found", f"pane {pane_id!r} not found",
                                  details={"paneId": pane_id})
        old_index = self._panes.index(pane)
        target = max(0, min(len(self._panes) - 1, old_index + int(delta)))
        return self.move_pane(pane_id, target)

    def rects(self, viewport_width: int = 1440, viewport_height: int = 900,
              mode: str = "horizontal", columns: Optional[int] = None) -> Dict[str, Dict[str, int]]:
        """Return non-negative {pane_id: {x, y, width, height}} in current order.

        Slots are indexed in pane order, so closing a pane compacts later panes into
        earlier slots (补位), new panes append right, and reordering moves rects.
        """
        if viewport_width <= 0 or viewport_height <= 0:
            return {}
        n = len(self._panes)
        if n == 0:
            return {}
        if mode == "horizontal":
            cols, rows = n, 1
        elif mode == "vertical":
            cols, rows = 1, n
        elif mode == "grid":
            cols = max(1, min(columns or (2 if n > 1 else 1), n))
            rows = int(ceil(n / float(cols)))
        else:
            raise ValueError(f"unknown layout mode: {mode!r}")
        xs = [(i * viewport_width) // cols for i in range(cols + 1)]
        ys = [(i * viewport_height) // rows for i in range(rows + 1)]
        out = {}
        for idx, pane in enumerate(self._panes):
            r, c = divmod(idx, cols)
            out[pane.pane_id] = {
                "x": xs[c], "y": ys[r],
                "width": xs[c + 1] - xs[c], "height": ys[r + 1] - ys[r],
            }
        return out
