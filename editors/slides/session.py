"""MOD-G slides editor session: slides/pages, shapes, groups, placeholders, notes,
masters/layouts, scientific chart objects (dynamic/frozen), undo/redo, snapshots and
STORE-01 hooks.

Only Python standard library and sibling modules are imported.  Source results and
graph dictionaries arrive as plain JSON values from callers (no cross-editor imports).
Headless internal subset: no GUI, no rendering engine, no third-party Office library.
"""
from __future__ import annotations

import copy
import json
import math
import re

from .envelope import canonical_json, error_response, ok, sha256_hex
from .imaging import b64, extract_graph_summary, png_info, render_graph_png, unb64
from .media import (
    MAX_TABLE_COLS, MAX_TABLE_ROWS,
    MediaError, decode_image_input, default_cell, effective_sizes,
    full_crop, g06_capability_report, g06_profile_info,
    g06_unverified_external_report, image_info, normalize_alt_text,
    normalize_cell_spec, normalize_cell_style, normalize_crop_rect,
    normalize_delete_index, normalize_image_name, normalize_insert_index,
    normalize_rows_cols, normalize_shape_id, normalize_table_data,
    normalize_table_name, normalize_table_weights, table_info,
    validate_g06_snapshot, validate_png,
)
from .show import (
    ShowError, g05_capability_report, g05_profile_info,
    g05_unverified_external_report, normalize_show_tick, normalize_show_view,
)
from .design import (
    BUILTIN_THEMES, BUILTIN_THEME_IDS, DEFAULT_THEME_ID, DESIGN_SCHEMA,
    FRAME_KEYS, OVERRIDE_KEYS, PARA_ALIGN as DESIGN_PARA_ALIGN,
    PLACEHOLDER_TYPES, TEXT_STYLE_KEYS, DesignError, effective_alignment,
    effective_placeholder_style, g04_capability_report, g04_profile_info,
    g04_unverified_external_report, is_int as _design_is_int,
    normalize_id as _design_normalize_id, normalize_local_overrides,
    normalize_placeholder_list, normalize_theme, theme_default_style,
    validate_g04_snapshot,
)

PRESENTATION_SCHEMA = "slides.presentation.v1"
DEFAULT_SLIDE_WIDTH = 12192000
DEFAULT_SLIDE_HEIGHT = 6858000
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
ALIGN_MODES = ("left", "center", "right", "top", "middle", "bottom")
DISTRIBUTE_AXES = ("horizontal", "vertical")
GEOMETRIES = ("rect", "ellipse", "roundRect")
PARA_ALIGN = ("left", "center", "right", "justify")
_UNSET = object()

DEFAULT_TEXT_STYLE = {"fontSize": 18.0, "bold": False, "italic": False, "color": "#202733"}
TITLE_TEXT_STYLE = {"fontSize": 32.0, "bold": True, "italic": False, "color": "#202733"}
BODY_TEXT_STYLE = {"fontSize": 18.0, "bold": False, "italic": False, "color": "#202733"}

DEFAULT_MASTER = {
    "masterId": "master1",
    "name": "实验档案母版",
    "theme": {"name": "LabArchive",
              "colors": {"accent1": "#195BBD", "accent2": "#D9534F",
                         "text1": "#202733", "background1": "#FFFFFF"}},
    "placeholders": [
        {"placeholderId": "m-ph-title", "placeholderType": "title", "idx": 1,
         "x": 457200, "y": 365760, "width": 11277600, "height": 1143000,
         "style": dict(TITLE_TEXT_STYLE)},
        {"placeholderId": "m-ph-body", "placeholderType": "body", "idx": 2,
         "x": 457200, "y": 1828800, "width": 11277600, "height": 4114800,
         "style": dict(BODY_TEXT_STYLE)},
    ],
}
DEFAULT_LAYOUT = {
    "layoutId": "layout1",
    "masterId": "master1",
    "name": "标题和内容",
    "placeholders": [
        {"placeholderId": "l-ph-title", "placeholderType": "title", "idx": 1,
         "x": 457200, "y": 365760, "width": 11277600, "height": 1143000,
         "style": dict(TITLE_TEXT_STYLE)},
        {"placeholderId": "l-ph-body", "placeholderType": "body", "idx": 2,
         "x": 457200, "y": 1828800, "width": 11277600, "height": 4114800,
         "style": dict(BODY_TEXT_STYLE)},
    ],
}


class SlidesStoreError(RuntimeError):
    def __init__(self, response):
        self.response = response
        super().__init__("slides store error")


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _clean_style(style, base=None):
    result = copy.deepcopy(base if base is not None else DEFAULT_TEXT_STYLE)
    if style is None:
        return result
    if not isinstance(style, dict):
        raise ValueError("paragraph style must be an object")
    for key, value in style.items():
        if key not in ("fontSize", "bold", "italic", "color", "fontFamily"):
            raise ValueError("unknown paragraph style key %r" % (key,))
        if key == "fontSize":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError("fontSize must be a number")
            value = float(value)
            if not (1.0 <= value <= 400.0):
                raise ValueError("fontSize must be 1..400")
        elif key in ("bold", "italic"):
            if not isinstance(value, bool):
                raise ValueError("%s must be boolean" % key)
        elif key == "color":
            if not isinstance(value, str) or not COLOR_RE.match(value):
                raise ValueError("color must be #RRGGBB")
        elif key == "fontFamily":
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 120:
                raise ValueError("fontFamily must be a non-empty string up to 120 chars")
            value = value.strip()
        result[key] = value
    return result


class SlidesSession:
    def __init__(self, session_id="slides-session", presentation_id="pres-s1",
                 title="实验汇报", slide_width=DEFAULT_SLIDE_WIDTH,
                 slide_height=DEFAULT_SLIDE_HEIGHT, initial_slides=1):
        self.session_id = session_id
        self.presentation_id = presentation_id
        self.title = title
        self.slide_width = int(slide_width)
        self.slide_height = int(slide_height)
        self.masters = [copy.deepcopy(DEFAULT_MASTER)]
        self.layouts = [copy.deepcopy(DEFAULT_LAYOUT)]
        self.slides = []
        self.g04 = None
        self.show = None
        self.show_seq = 0
        self._last_show_exit = None
        self.sources = {}
        self.source_history = {}
        self.version_counter = 1
        self.presentation_version = "r1"
        self.undo_stack = []
        self.redo_stack = []
        self._id_seed = {"s": 0, "sh": 0, "grp": 0, "ph": 0, "para": 0, "n": 0}
        self.selection = []
        self.selection_slide_id = None
        self.trace_seq = 0
        self.store = None
        self.store_session_id = None
        self.store_base_rev = None
        self.store_asset_id = None
        self._last_persisted_text = None
        self.store_last_draft = None
        self.store_last_commit = None
        self._commit_receipts = {}
        for _ in range(int(initial_slides or 0)):
            self._create_slide_internal(index=len(self.slides))

    # ---------------- envelopes / ids ----------------
    def _trace(self):
        self.trace_seq += 1
        return "slides-%04d" % self.trace_seq

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    def _new_id(self, prefix):
        self._id_seed[prefix] = self._id_seed.get(prefix, 0) + 1
        return "%s%d" % (prefix, self._id_seed[prefix])

    # ---------------- default master/layout helpers ----------------
    def _layout(self, layout_id):
        for layout in self.layouts:
            if layout.get("layoutId") == layout_id:
                return layout
        return None

    def _master(self, master_id):
        for master in self.masters:
            if master.get("masterId") == master_id:
                return master
        return None

    def _placeholder_style(self, placeholder_type):
        if placeholder_type == "title":
            return dict(TITLE_TEXT_STYLE)
        return dict(BODY_TEXT_STYLE)

    def _new_paragraph(self, text="", style=None, alignment="left", level=0):
        return {"paragraphId": self._new_id("para"), "text": str(text),
                "level": int(level), "alignment": alignment,
                "style": copy.deepcopy(style if style is not None else DEFAULT_TEXT_STYLE)}

    def _create_slide_internal(self, index=None, layout_id="layout1", title_text="",
                               body_text="", slide_id=None, notes_id=None,
                               notes_text=""):
        layout = self._layout(layout_id)
        if layout is None:
            raise ValueError("layout %r not found" % layout_id)
        if index is None:
            index = len(self.slides)
        if not (_is_int(index) and 0 <= index <= len(self.slides)):
            raise ValueError("slide index out of range")
        sid = slide_id or self._new_id("s")
        nid = notes_id or self._new_id("n")
        shapes = []
        body_done = False
        for pdef in layout.get("placeholders") or []:
            ptype = pdef.get("placeholderType", "body")
            if ptype == "title":
                text = title_text
            elif ptype == "body" and not body_done:
                text = body_text
                body_done = True
            else:
                text = ""
            style = _clean_style(pdef.get("style"), self._placeholder_style(ptype))
            shapes.append({
                "shapeId": self._new_id("sh"), "kind": "placeholder",
                "name": pdef.get("name") or ptype,
                "placeholderId": self._new_id("ph"),
                "placeholderType": ptype, "idx": int(pdef.get("idx", 1)),
                "x": int(pdef.get("x", 457200)), "y": int(pdef.get("y", 1828800)),
                "width": int(pdef.get("width", 11277600)),
                "height": int(pdef.get("height", 4114800)), "rotation": 0,
                "fill": None, "line": None,
                "paragraphs": [self._new_paragraph(text, style)],
            })
        slide = {"slideId": sid, "layoutId": layout_id,
                 "masterId": layout.get("masterId", "master1"),
                 "shapes": shapes,
                 "notes": {"notesId": nid, "text": str(notes_text or "")}}
        self.slides.insert(index, slide)
        return slide

    # ---------------- state / history ----------------
    def _state(self):
        return {"masters": copy.deepcopy(self.masters),
                "layouts": copy.deepcopy(self.layouts),
                "slides": copy.deepcopy(self.slides),
                "slideWidth": self.slide_width,
                "slideHeight": self.slide_height,
                "g04": copy.deepcopy(self.g04)}

    def _restore(self, state):
        self.masters = copy.deepcopy(state["masters"])
        self.layouts = copy.deepcopy(state["layouts"])
        self.slides = copy.deepcopy(state["slides"])
        if "slideWidth" in state:
            self.slide_width = int(state["slideWidth"])
        if "slideHeight" in state:
            self.slide_height = int(state["slideHeight"])
        if "g04" in state:
            self.g04 = copy.deepcopy(state.get("g04"))
        self._filter_selection()

    def _filter_selection(self):
        valid = []
        slide = None
        for sid, sl in enumerate(self.slides):
            if sl.get("slideId") == self.selection_slide_id:
                slide = sl
                break
        if slide is not None:
            top_ids = [sh.get("shapeId") for sh in slide.get("shapes") or []]
            valid = [sid for sid in self.selection if sid in top_ids]
        self.selection = valid
        if not valid:
            self.selection_slide_id = None

    def _show_active_error(self):
        if self.show is not None and self.show.get("active"):
            return self._err("invalid_request",
                             "presentation is being shown; exit show before editing",
                             reason="show_active")
        return None

    def _perform_change(self, description, mutate):
        blocked = self._show_active_error()
        if blocked is not None:
            return blocked
        before = self._state()
        try:
            result = mutate()
            self._sync_g04_state()
        except DesignError as exc:
            self._restore(before)
            return self._err(exc.code, str(exc), reason=exc.reason,
                             details=copy.deepcopy(exc.details))
        except MediaError as exc:
            self._restore(before)
            return self._err(exc.code, str(exc), reason=exc.reason,
                             details=copy.deepcopy(exc.details))
        except ValueError as exc:
            self._restore(before)
            return self._err("validation_failed", str(exc), reason="invalid_slide_operation")
        after = self._state()
        if before == after:
            return ok(sessionId=self.session_id, noChange=True,
                      presentationVersion=self.presentation_version)
        self.undo_stack.append({"before": before, "after": after,
                                "description": description})
        self.redo_stack.clear()
        self.version_counter += 1
        self.presentation_version = "r%d" % self.version_counter
        return ok(sessionId=self.session_id,
                  presentationVersion=self.presentation_version,
                  description=description, result=result)

    def undo(self):
        blocked = self._show_active_error()
        if blocked is not None:
            return blocked
        if not self.undo_stack:
            return self._err("invalid_command", "undo stack is empty",
                             reason="empty_undo_stack")
        entry = self.undo_stack.pop()
        self._restore(entry["before"])
        self.redo_stack.append(entry)
        self.version_counter += 1
        self.presentation_version = "r%d" % self.version_counter
        return ok(sessionId=self.session_id, undone=True,
                  description=entry["description"],
                  presentationVersion=self.presentation_version)

    def redo(self):
        blocked = self._show_active_error()
        if blocked is not None:
            return blocked
        if not self.redo_stack:
            return self._err("invalid_command", "redo stack is empty",
                             reason="empty_redo_stack")
        entry = self.redo_stack.pop()
        self._restore(entry["after"])
        self.undo_stack.append(entry)
        self.version_counter += 1
        self.presentation_version = "r%d" % self.version_counter
        return ok(sessionId=self.session_id, redone=True,
                  description=entry["description"],
                  presentationVersion=self.presentation_version)

    # ---------------- lookups / public shapes ----------------
    def _find_slide(self, slide_id):
        for idx, slide in enumerate(self.slides):
            if slide.get("slideId") == slide_id:
                return idx, slide
        return None, None

    def _require_slide(self, slide_id):
        idx, slide = self._find_slide(slide_id)
        if slide is None:
            return None, None
        return idx, slide

    def _find_shape_in_slide(self, slide, shape_id):
        for idx, shape in enumerate(slide.get("shapes") or []):
            if shape.get("shapeId") == shape_id:
                return {"slide": slide, "slideId": slide["slideId"],
                        "shape": shape, "container": slide["shapes"],
                        "index": idx, "topLevel": True, "parentGroup": None}
            if shape.get("kind") == "group":
                for cidx, child in enumerate(shape.get("children") or []):
                    if child.get("shapeId") == shape_id:
                        return {"slide": slide, "slideId": slide["slideId"],
                                "shape": child, "container": shape["children"],
                                "index": cidx, "topLevel": False,
                                "parentGroup": shape}
        return None

    def _locate_shape(self, shape_id):
        for slide in self.slides:
            found = self._find_shape_in_slide(slide, shape_id)
            if found is not None:
                return found
        return None

    def _iter_slide_shapes(self, slide):
        for shape in slide.get("shapes") or []:
            yield shape
            if shape.get("kind") == "group":
                for child in shape.get("children") or []:
                    yield child

    def _iter_charts(self, slide):
        for shape in self._iter_slide_shapes(slide):
            if shape.get("kind") == "chart":
                yield shape

    def _public_shape(self, shape, z_index=None, child_index=None):
        out = copy.deepcopy(shape)
        if z_index is not None:
            out["zIndex"] = z_index
        if child_index is not None:
            out["childIndex"] = child_index + 1
        return out

    def _public_slide(self, slide):
        idx, _ = self._find_slide(slide["slideId"])
        shapes = []
        for i, shape in enumerate(slide.get("shapes") or []):
            pub = self._public_shape(shape, z_index=i + 1)
            if shape.get("kind") == "group":
                pub["children"] = [self._public_shape(ch, child_index=ci)
                                   for ci, ch in enumerate(shape.get("children") or [])]
            shapes.append(pub)
        return {"slideId": slide["slideId"], "index": idx,
                "layoutId": slide.get("layoutId"), "masterId": slide.get("masterId"),
                "shapes": shapes, "notes": copy.deepcopy(slide.get("notes") or {}),
                "shapeCount": len(shapes)}

    def _slide_title(self, slide):
        for shape in self._iter_slide_shapes(slide):
            if shape.get("kind") == "placeholder" and shape.get("placeholderType") == "title":
                for para in shape.get("paragraphs") or []:
                    if para.get("text"):
                        return para["text"]
        for shape in self._iter_slide_shapes(slide):
            for para in shape.get("paragraphs") or []:
                if para.get("text"):
                    return para["text"]
        return ""

    def slide_order(self):
        return [{"slideId": s["slideId"], "index": i,
                 "layoutId": s.get("layoutId"), "title": self._slide_title(s),
                 "notesId": (s.get("notes") or {}).get("notesId"),
                 "notes": (s.get("notes") or {}).get("text", "")}
                for i, s in enumerate(self.slides)]

    def thumbnails(self):
        out = []
        for i, slide in enumerate(self.slides):
            placeholders = []
            for shape in slide.get("shapes") or []:
                if shape.get("kind") == "placeholder":
                    text = "".join(p.get("text", "") for p in shape.get("paragraphs") or [])
                    placeholders.append({"placeholderId": shape.get("placeholderId"),
                                         "placeholderType": shape.get("placeholderType"),
                                         "shapeId": shape.get("shapeId"), "text": text})
            out.append({"index": i, "slideId": slide["slideId"],
                        "title": self._slide_title(slide),
                        "layoutId": slide.get("layoutId"),
                        "masterId": slide.get("masterId"),
                        "notesId": (slide.get("notes") or {}).get("notesId"),
                        "notes": (slide.get("notes") or {}).get("text", ""),
                        "shapeIds": [sh.get("shapeId") for sh in slide.get("shapes") or []],
                        "placeholders": placeholders,
                        "shapeCount": len(slide.get("shapes") or [])})
        return out

    def get_slide(self, slide_id):
        _, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found")
        return ok(sessionId=self.session_id, slide=self._public_slide(slide))

    def shape_info(self, shape_id):
        found = self._locate_shape(shape_id)
        if found is None:
            return self._err("not_found", "shape %r not found" % (shape_id,),
                             reason="shape_not_found")
        shape = found["shape"]
        if found["topLevel"]:
            idx = found["index"]
            pub = self._public_shape(shape, z_index=idx + 1)
            if shape.get("kind") == "group":
                pub["children"] = [self._public_shape(ch, child_index=ci)
                                   for ci, ch in enumerate(shape.get("children") or [])]
        else:
            idx = found["index"]
            pub = self._public_shape(shape, child_index=idx)
            grp = found["parentGroup"]
            pub["groupId"] = shape.get("groupId", grp.get("groupId"))
            pub["parentGroupShapeId"] = grp.get("shapeId")
            pub["parentGroupZIndex"] = next(
                (i + 1 for i, s in enumerate(found["slide"]["shapes"])
                 if s.get("shapeId") == grp.get("shapeId")), None)
        pub["slideId"] = found["slideId"]
        return ok(sessionId=self.session_id, shape=pub)

    def structure(self, slide_id=None):
        if slide_id is not None:
            _, slide = self._find_slide(slide_id)
            if slide is None:
                return self._err("not_found", "slide %r not found" % (slide_id,),
                                 reason="slide_not_found")
            layout = self._layout(slide.get("layoutId")) or {}
            master = self._master(layout.get("masterId", slide.get("masterId"))) or {}
            return ok(sessionId=self.session_id, slide=self._public_slide(slide),
                      layout=copy.deepcopy(layout), master=copy.deepcopy(master))
        return ok(sessionId=self.session_id, presentationId=self.presentation_id,
                  title=self.title, slideWidth=self.slide_width,
                  slideHeight=self.slide_height,
                  presentationVersion=self.presentation_version,
                  masters=copy.deepcopy(self.masters),
                  layouts=copy.deepcopy(self.layouts),
                  slides=self.thumbnails())

    # ---------------- selection ----------------
    def _validate_top_level_ids(self, shape_ids):
        if not isinstance(shape_ids, (list, tuple)):
            return None, self._err("invalid_request", "shape_ids must be a list",
                                   reason="invalid_shape_ids")
        unique = []
        for sid in shape_ids:
            if not isinstance(sid, str) or not sid:
                return None, self._err("invalid_request", "shape id must be a string",
                                       reason="invalid_shape_id")
            if sid not in unique:
                unique.append(sid)
        found_slide = None
        shapes = []
        for sid in unique:
            found = self._locate_shape(sid)
            if found is None:
                return None, self._err("not_found", "shape %r not found" % (sid,),
                                       reason="shape_not_found",
                                       details={"shapeId": sid})
            if not found["topLevel"]:
                return None, self._err("validation_failed",
                                       "shape %r is inside a group; select the group" % (sid,),
                                       reason="shape_is_grouped",
                                       details={"shapeId": sid})
            if found_slide is None:
                found_slide = found["slide"]
            elif found["slide"]["slideId"] != found_slide["slideId"]:
                return None, self._err("validation_failed",
                                       "selection must be within one slide",
                                       reason="selection_cross_slide")
            shapes.append(found["shape"])
        order = {s["shapeId"]: i for i, s in enumerate(found_slide["shapes"] if found_slide else [])}
        unique.sort(key=lambda sid: order.get(sid, 0))
        shapes_by_id = {s["shapeId"]: s for s in shapes}
        return (found_slide, [shapes_by_id[sid] for sid in unique], unique), None

    def select_shapes(self, shape_ids, mode="replace"):
        blocked = self._show_active_error()
        if blocked is not None:
            return blocked
        if mode not in ("replace", "add", "remove", "toggle"):
            return self._err("invalid_request", "unknown selection mode %r" % (mode,),
                             reason="invalid_selection_mode")
        if not isinstance(shape_ids, (list, tuple)):
            return self._err("invalid_request", "shape_ids must be a list",
                             reason="invalid_shape_ids")
        if not shape_ids and mode in ("replace", "remove", "add", "toggle"):
            if mode == "replace":
                self.selection = []
                self.selection_slide_id = None
                return ok(sessionId=self.session_id, selection=[], selectionSlideId=None,
                          count=0, boundingBox=None)
            return ok(sessionId=self.session_id, selection=list(self.selection),
                      selectionSlideId=self.selection_slide_id, count=len(self.selection),
                      boundingBox=self._selection_bbox())
        validated, err = self._validate_top_level_ids(shape_ids)
        if err is not None:
            return err
        slide, shapes, ids = validated
        current_slide = self.selection_slide_id
        if mode in ("add", "remove", "toggle") and self.selection and current_slide != slide["slideId"]:
            return self._err("validation_failed",
                             "selection cannot mix shapes from different slides",
                             reason="selection_cross_slide")
        if mode == "replace":
            new_ids = list(ids)
        elif mode == "add":
            new_ids = list(self.selection)
            for sid in ids:
                if sid not in new_ids:
                    new_ids.append(sid)
        elif mode == "remove":
            new_ids = [sid for sid in self.selection if sid not in ids]
        else:
            new_ids = list(self.selection)
            for sid in ids:
                if sid in new_ids:
                    new_ids.remove(sid)
                else:
                    new_ids.append(sid)
        order = {sh["shapeId"]: i for i, sh in enumerate(slide["shapes"])}
        new_ids.sort(key=lambda sid: order.get(sid, 0))
        self.selection = new_ids
        self.selection_slide_id = slide["slideId"] if new_ids else None
        return ok(sessionId=self.session_id, selection=list(self.selection),
                  selectionSlideId=self.selection_slide_id,
                  count=len(self.selection),
                  boundingBox=self._selection_bbox())

    def clear_selection(self):
        blocked = self._show_active_error()
        if blocked is not None:
            return blocked
        self.selection = []
        self.selection_slide_id = None
        return ok(sessionId=self.session_id, selection=[], selectionSlideId=None,
                  count=0, boundingBox=None)

    def selection_state(self):
        return {"selection": list(self.selection),
                "selectionSlideId": self.selection_slide_id,
                "count": len(self.selection),
                "boundingBox": self._selection_bbox()}

    def _selection_bbox(self):
        if not self.selection or self.selection_slide_id is None:
            return None
        _, slide = self._find_slide(self.selection_slide_id)
        if slide is None:
            return None
        shapes = [sh for sh in slide["shapes"] if sh["shapeId"] in self.selection]
        if not shapes:
            return None
        return self._bbox(shapes)

    def _collect_selection(self, shape_ids=None):
        if shape_ids is not None:
            validated, err = self._validate_top_level_ids(shape_ids)
            if err is not None:
                return None, None, None, err
            slide, shapes, ids = validated
            if not ids:
                return None, None, None, self._err("validation_failed", "selection is empty",
                                                   reason="empty_selection")
            return slide, shapes, ids, None
        if not self.selection or self.selection_slide_id is None:
            return None, None, None, self._err("validation_failed", "selection is empty",
                                               reason="empty_selection")
        _, slide = self._find_slide(self.selection_slide_id)
        if slide is None:
            return None, None, None, self._err("not_found", "selected slide not found",
                                               reason="slide_not_found")
        by_id = {sh["shapeId"]: sh for sh in slide["shapes"]}
        ids = [sid for sid in self.selection if sid in by_id]
        if not ids:
            return None, None, None, self._err("validation_failed", "selection is empty",
                                               reason="empty_selection")
        return slide, [by_id[sid] for sid in ids], ids, None

    # ---------------- geometry ----------------
    def _bbox(self, shapes):
        left = min(s["x"] for s in shapes)
        top = min(s["y"] for s in shapes)
        right = max(s["x"] + s["width"] for s in shapes)
        bottom = max(s["y"] + s["height"] for s in shapes)
        return {"x": left, "y": top, "width": right - left, "height": bottom - top}

    def _translate_shape(self, shape, dx, dy):
        shape["x"] = int(shape["x"]) + int(dx)
        shape["y"] = int(shape["y"]) + int(dy)
        if self.g04 is not None and (shape.get("kind") == "placeholder"
                                     or shape.get("g04Managed")):
            ov = copy.deepcopy(shape.get("localOverrides") or {})
            fr = ov.setdefault("frame", {})
            fr["x"] = shape["x"]
            fr["y"] = shape["y"]
            shape["localOverrides"] = normalize_local_overrides(ov)
        if shape.get("kind") == "group":
            for child in shape.get("children") or []:
                self._translate_shape(child, dx, dy)

    def _validate_frame(self, x, y, width, height):
        for name, value in (("x", x), ("y", y), ("width", width), ("height", height)):
            if not _is_int(value):
                raise ValueError("%s must be an integer" % name)
        if width <= 0 or height <= 0:
            raise ValueError("width and height must be positive")
        if x < 0 or y < 0:
            raise ValueError("x and y must be non-negative")

    # ---------------- page management (G01) ----------------
    def insert_slide(self, index=None, layout_id="layout1", title="", body="",
                     slide_id=None):
        if layout_id is not None and self._layout(layout_id) is None:
            return self._err("not_found", "layout %r not found" % (layout_id,),
                             reason="layout_not_found")
        if index is None:
            index = len(self.slides)
        if not _is_int(index) or not (0 <= index <= len(self.slides)):
            return self._err("validation_failed", "slide index out of range",
                             reason="index_out_of_range",
                             details={"index": index, "length": len(self.slides)})
        if slide_id is not None and self._find_slide(slide_id)[1] is not None:
            return self._err("validation_failed", "duplicate slide id %r" % (slide_id,),
                             reason="duplicate_slide_id")

        def mutate():
            slide = self._create_slide_internal(index=index, layout_id=layout_id,
                                                title_text=title, body_text=body,
                                                slide_id=slide_id)
            return {"slideId": slide["slideId"], "index": index,
                    "placeholderIds": [sh["placeholderId"] for sh in slide["shapes"]
                                       if sh.get("kind") == "placeholder"],
                    "shapeIds": [sh["shapeId"] for sh in slide["shapes"]]}
        res = self._perform_change("insert slide", mutate)
        if res.get("ok") and not res.get("noChange"):
            _, slide = self._find_slide(res["result"]["slideId"])
            res["result"]["slide"] = self._public_slide(slide)
        return res

    def _clone_shape(self, shape, id_map):
        cloned = copy.deepcopy(shape)
        old_id = cloned["shapeId"]
        cloned["shapeId"] = self._new_id("sh")
        id_map[old_id] = cloned["shapeId"]
        if cloned.get("kind") == "group":
            cloned["groupId"] = self._new_id("grp")
            id_map[old_id + ":groupId"] = cloned["groupId"]
            new_children = []
            for child in cloned.get("children") or []:
                c = self._clone_shape(child, id_map)
                c["groupId"] = cloned["groupId"]
                new_children.append(c)
            cloned["children"] = new_children
        else:
            cloned.pop("groupId", None)
        if cloned.get("kind") == "placeholder":
            cloned["placeholderId"] = self._new_id("ph")
            id_map[old_id + ":placeholderId"] = cloned["placeholderId"]
        for para in cloned.get("paragraphs") or []:
            old_pid = para.get("paragraphId")
            para["paragraphId"] = self._new_id("para")
            if old_pid:
                id_map[old_pid] = para["paragraphId"]
        return cloned

    def duplicate_slide(self, slide_id, index=None):
        src_idx, src = self._find_slide(slide_id)
        if src is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found")
        if index is None:
            index = src_idx + 1
        if not _is_int(index) or not (0 <= index <= len(self.slides)):
            return self._err("validation_failed", "target index out of range",
                             reason="index_out_of_range",
                             details={"index": index, "length": len(self.slides)})

        def mutate():
            new_slide_id = self._new_id("s")
            new_notes_id = self._new_id("n")
            id_map = {}
            shapes = [self._clone_shape(shape, id_map) for shape in src.get("shapes") or []]
            new_slide = {"slideId": new_slide_id, "layoutId": src.get("layoutId"),
                         "masterId": src.get("masterId"), "shapes": shapes,
                         "notes": {"notesId": new_notes_id,
                                   "text": copy.deepcopy((src.get("notes") or {}).get("text", ""))}}
            id_map[src["slideId"]] = new_slide_id
            id_map[(src.get("notes") or {}).get("notesId", "")] = new_notes_id
            insert_at = index
            # If inserting after the source's original slot, index already refers to final order.
            self.slides.insert(insert_at, new_slide)
            if self.g04 is not None:
                src_tid = self.g04.get("slideThemes", {}).get(src["slideId"])
                if src_tid is not None:
                    self.g04["slideThemes"][new_slide_id] = src_tid
            return {"slideId": new_slide_id, "sourceSlideId": src["slideId"],
                    "index": insert_at, "idMap": id_map,
                    "notesId": new_notes_id,
                    "shapeIds": [sh["shapeId"] for sh in shapes]}
        res = self._perform_change("duplicate slide", mutate)
        if res.get("ok") and not res.get("noChange"):
            _, slide = self._find_slide(res["result"]["slideId"])
            res["result"]["slide"] = self._public_slide(slide)
        return res

    def move_slide(self, slide_id, to_index):
        src_idx, src = self._find_slide(slide_id)
        if src is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found")
        if not _is_int(to_index) or not (0 <= to_index < len(self.slides)):
            return self._err("validation_failed", "target index out of range",
                             reason="index_out_of_range",
                             details={"index": to_index, "length": len(self.slides)})
        if src_idx == to_index:
            return ok(sessionId=self.session_id, noChange=True,
                      presentationVersion=self.presentation_version,
                      result={"slideId": slide_id, "fromIndex": src_idx,
                              "toIndex": to_index})

        def mutate():
            slide = self.slides.pop(src_idx)
            self.slides.insert(to_index, slide)
            return {"slideId": slide_id, "fromIndex": src_idx, "toIndex": to_index,
                    "order": [s["slideId"] for s in self.slides]}
        res = self._perform_change("move slide", mutate)
        if res.get("ok") and not res.get("noChange"):
            res["result"]["thumbnails"] = self.thumbnails()
        return res

    def delete_slide(self, slide_id):
        idx, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found")
        if len(self.slides) <= 1:
            return self._err("validation_failed", "cannot delete the last slide",
                             reason="last_slide")

        def mutate():
            removed = self.slides.pop(idx)
            if self.g04 is not None:
                self.g04.get("slideThemes", {}).pop(removed["slideId"], None)
            return {"slideId": removed["slideId"], "fromIndex": idx,
                    "notesId": (removed.get("notes") or {}).get("notesId"),
                    "shapeIds": [sh["shapeId"] for sh in removed.get("shapes") or []]}
        res = self._perform_change("delete slide", mutate)
        if res.get("ok") and not res.get("noChange"):
            self._filter_selection()
            res["result"]["thumbnails"] = self.thumbnails()
        return res

    def set_notes(self, slide_id, text):
        _, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found")
        if not isinstance(text, str):
            return self._err("invalid_request", "notes text must be a string",
                             reason="invalid_notes_text")

        def mutate():
            slide["notes"]["text"] = text
            return {"slideId": slide_id, "notesId": slide["notes"]["notesId"],
                    "text": text}
        return self._perform_change("set slide notes", mutate)

    # ---------------- shape creation / text / z-order (G02) ----------------
    def add_shape(self, slide_id, shape_type="textbox", x=0, y=0, width=1000000,
                  height=500000, text="", paragraphs=None, name=None, fill=None,
                  line=None, geometry="rect", style=None):
        _, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found")
        if shape_type not in ("textbox", "shape"):
            return self._err("validation_failed", "unsupported shape_type %r" % (shape_type,),
                             reason="invalid_shape_type")
        if shape_type == "shape" and geometry not in GEOMETRIES:
            return self._err("validation_failed", "unsupported geometry %r" % (geometry,),
                             reason="invalid_geometry")
        explicit_style = None
        try:
            self._validate_frame(x, y, width, height)
            clean_style = _clean_style(style, DEFAULT_TEXT_STYLE)
            if isinstance(style, dict):
                explicit_style = {k: clean_style[k] for k in style}
            for color_name, color in (("fill", fill), ("line", line)):
                if color is not None and (not isinstance(color, str) or not COLOR_RE.match(color)):
                    raise ValueError("%s must be #RRGGBB" % color_name)
            built = []
            if paragraphs is not None:
                if not isinstance(paragraphs, list) or not paragraphs:
                    raise ValueError("paragraphs must be a non-empty list")
                for item in paragraphs:
                    if isinstance(item, str):
                        built.append({"text": item, "style": copy.deepcopy(clean_style),
                                      "alignment": "left", "level": 0})
                    elif isinstance(item, dict):
                        st = _clean_style(item.get("style"), clean_style)
                        built.append({"text": str(item.get("text", "")), "style": st,
                                      "alignment": item.get("alignment", "left"),
                                      "level": item.get("level", 0)})
                    else:
                        raise ValueError("paragraph must be a string or object")
            else:
                built.append({"text": str(text), "style": copy.deepcopy(clean_style),
                              "alignment": "left", "level": 0})
            for p in built:
                if p["alignment"] not in PARA_ALIGN:
                    raise ValueError("invalid paragraph alignment %r" % (p["alignment"],))
                if not _is_int(p["level"]) or not (0 <= p["level"] <= 8):
                    raise ValueError("paragraph level must be 0..8")
        except ValueError as exc:
            return self._err("validation_failed", str(exc), reason="invalid_shape")

        def mutate():
            new_paras = [self._new_paragraph(p["text"], p["style"], p["alignment"], p["level"])
                         for p in built]
            shape = {"shapeId": self._new_id("sh"), "kind": shape_type,
                     "name": name or ("TextBox" if shape_type == "textbox" else "Shape"),
                     "x": x, "y": y, "width": width, "height": height, "rotation": 0,
                     "fill": fill if fill is not None else (None if shape_type == "textbox" else "#EAF1FB"),
                     "line": line if line is not None else (None if shape_type == "textbox" else "#195BBD"),
                     "paragraphs": new_paras}
            if shape_type == "shape":
                shape["geometry"] = geometry
            if self.g04 is not None:
                shape["g04Managed"] = True
                if explicit_style:
                    shape["localOverrides"] = normalize_local_overrides(
                        {"style": explicit_style})
            slide["shapes"].append(shape)
            return {"slideId": slide_id, "shapeId": shape["shapeId"],
                    "paragraphIds": [p["paragraphId"] for p in new_paras],
                    "zIndex": len(slide["shapes"])}
        res = self._perform_change("add shape", mutate)
        if res.get("ok") and not res.get("noChange"):
            found = self._find_shape_in_slide(slide, res["result"]["shapeId"])
            res["result"]["shape"] = self._public_shape(found["shape"], z_index=found["index"] + 1)
        return res

    def move_shape(self, shape_id, x=None, y=None):
        found = self._locate_shape(shape_id)
        if found is None:
            return self._err("not_found", "shape %r not found" % (shape_id,),
                             reason="shape_not_found")
        if not found["topLevel"]:
            return self._err("validation_failed",
                             "grouped child geometry is controlled by its group",
                             reason="shape_is_grouped")
        shape = found["shape"]
        try:
            if x is not None and not _is_int(x):
                raise ValueError("x must be an integer")
            if y is not None and not _is_int(y):
                raise ValueError("y must be an integer")
            if x is not None and x < 0:
                raise ValueError("x must be non-negative")
            if y is not None and y < 0:
                raise ValueError("y must be non-negative")
        except ValueError as exc:
            return self._err("validation_failed", str(exc), reason="invalid_position")
        nx = shape["x"] if x is None else x
        ny = shape["y"] if y is None else y
        dx = nx - shape["x"]
        dy = ny - shape["y"]

        def mutate():
            self._translate_shape(shape, dx, dy)
            return {"shapeId": shape_id, "x": nx, "y": ny, "dx": dx, "dy": dy}
        res = self._perform_change("move shape", mutate)
        if res.get("ok") and not res.get("noChange"):
            refreshed = self._locate_shape(shape_id)["shape"]
            res["result"]["frame"] = {"x": refreshed["x"], "y": refreshed["y"],
                                      "width": refreshed["width"],
                                      "height": refreshed["height"]}
        return res

    def set_shape_paragraphs(self, shape_id, paragraphs):
        found = self._locate_shape(shape_id)
        if found is None:
            return self._err("not_found", "shape %r not found" % (shape_id,),
                             reason="shape_not_found")
        shape = found["shape"]
        if shape.get("kind") == "group" or shape.get("kind") == "chart":
            return self._err("validation_failed", "shape %r has no text body" % (shape_id,),
                             reason="shape_has_no_text")
        if not isinstance(paragraphs, list) or not paragraphs:
            return self._err("validation_failed", "paragraphs must be a non-empty list",
                             reason="invalid_paragraphs")
        existing = shape.get("paragraphs") or []
        existing_ids = [p.get("paragraphId") for p in existing]
        parsed = []
        used_ids = set()
        try:
            for i, item in enumerate(paragraphs):
                old = existing[i] if i < len(existing) else None
                if isinstance(item, str):
                    spec = {"text": item}
                elif isinstance(item, dict):
                    spec = dict(item)
                else:
                    raise ValueError("paragraph must be a string or object")
                text = spec.get("text", "")
                if not isinstance(text, str):
                    raise ValueError("paragraph text must be a string")
                pid = spec.get("paragraphId")
                if pid is not None:
                    if not isinstance(pid, str) or not re.match(r"^[A-Za-z][A-Za-z0-9_]*$", pid):
                        raise ValueError("invalid paragraphId %r" % (pid,))
                    if pid in used_ids:
                        raise ValueError("duplicate paragraphId %r" % (pid,))
                    if pid not in existing_ids:
                        # Explicit new ID is accepted; keep counters ahead of it.
                        m = re.match(r"^para(\d+)$", pid)
                        if m:
                            self._id_seed["para"] = max(self._id_seed.get("para", 0), int(m.group(1)))
                else:
                    if old is not None:
                        pid = old["paragraphId"]
                    else:
                        pid = None
                base_style = old.get("style") if old is not None else copy.deepcopy(DEFAULT_TEXT_STYLE)
                style = _clean_style(spec.get("style"), base_style)
                alignment = spec.get("alignment", old.get("alignment", "left") if old else "left")
                if alignment not in PARA_ALIGN:
                    raise ValueError("invalid paragraph alignment %r" % (alignment,))
                level = spec.get("level", old.get("level", 0) if old else 0)
                if not _is_int(level) or not (0 <= level <= 8):
                    raise ValueError("paragraph level must be 0..8")
                used_ids.add(pid if pid is not None else None)
                parsed.append({"paragraphId": pid, "text": text, "style": style,
                               "alignment": alignment, "level": level})
        except ValueError as exc:
            return self._err("validation_failed", str(exc), reason="invalid_paragraphs")

        def mutate():
            new_paras = []
            used = set()
            for item in parsed:
                pid = item["paragraphId"]
                if pid is None:
                    pid = self._new_id("para")
                if pid in used:
                    pid = self._new_id("para")
                used.add(pid)
                new_paras.append({"paragraphId": pid, "text": item["text"],
                                  "level": item["level"], "alignment": item["alignment"],
                                  "style": copy.deepcopy(item["style"])})
            shape["paragraphs"] = new_paras
            if self.g04 is not None and shape.get("g04Managed") \
                    and shape.get("kind") in ("textbox", "shape"):
                theme = self._active_theme_for_slide(found["slideId"])
                base = theme_default_style(theme, "body")
                first_style = new_paras[0].get("style") if new_paras else {}
                diffs = {}
                for key in TEXT_STYLE_KEYS:
                    if key in first_style and first_style[key] != base.get(key):
                        diffs[key] = first_style[key]
                ov = copy.deepcopy(shape.get("localOverrides") or {})
                if diffs:
                    ov["style"] = diffs
                else:
                    ov.pop("style", None)
                if ov:
                    shape["localOverrides"] = normalize_local_overrides(ov)
                else:
                    shape.pop("localOverrides", None)
            return {"shapeId": shape_id, "paragraphIds": [p["paragraphId"] for p in new_paras],
                    "paragraphs": copy.deepcopy(new_paras),
                    "groupId": shape.get("groupId"),
                    "frame": {"x": shape["x"], "y": shape["y"],
                              "width": shape["width"], "height": shape["height"]}}
        return self._perform_change("edit shape paragraphs", mutate)

    def set_paragraph_text(self, shape_id, paragraph_id, text):
        found = self._locate_shape(shape_id)
        if found is None:
            return self._err("not_found", "shape %r not found" % (shape_id,),
                             reason="shape_not_found")
        if not isinstance(text, str):
            return self._err("invalid_request", "paragraph text must be a string",
                             reason="invalid_paragraph_text")
        shape = found["shape"]
        target = None
        for para in shape.get("paragraphs") or []:
            if para.get("paragraphId") == paragraph_id:
                target = para
                break
        if target is None:
            return self._err("not_found", "paragraph %r not found" % (paragraph_id,),
                             reason="paragraph_not_found")

        def mutate():
            target["text"] = text
            return {"shapeId": shape_id, "paragraphId": paragraph_id, "text": text,
                    "groupId": shape.get("groupId"),
                    "frame": {"x": shape["x"], "y": shape["y"],
                              "width": shape["width"], "height": shape["height"]},
                    "paragraphs": copy.deepcopy(shape["paragraphs"])}
        return self._perform_change("edit paragraph text", mutate)

    def set_shape_text(self, shape_id, text):
        if not isinstance(text, str):
            return self._err("invalid_request", "text must be a string",
                             reason="invalid_paragraph_text")
        return self.set_shape_paragraphs(shape_id, [{"text": text}])

    # ---------------- align / distribute / group / z-order (G02) ----------------
    def align_shapes(self, align, shape_ids=None):
        if align not in ALIGN_MODES:
            return self._err("validation_failed", "unsupported align mode %r" % (align,),
                             reason="invalid_align")
        slide, shapes, ids, err = self._collect_selection(shape_ids)
        if err is not None:
            return err
        if len(shapes) < 2:
            return self._err("validation_failed", "align needs at least two shapes",
                             reason="too_few_shapes", details={"count": len(shapes)})
        bbox = self._bbox(shapes)

        def mutate():
            moves = []
            for sh in shapes:
                old = {"x": sh["x"], "y": sh["y"]}
                nx, ny = sh["x"], sh["y"]
                if align == "left":
                    nx = bbox["x"]
                elif align == "right":
                    nx = bbox["x"] + bbox["width"] - sh["width"]
                elif align == "center":
                    nx = bbox["x"] + (bbox["width"] - sh["width"]) // 2
                elif align == "top":
                    ny = bbox["y"]
                elif align == "bottom":
                    ny = bbox["y"] + bbox["height"] - sh["height"]
                elif align == "middle":
                    ny = bbox["y"] + (bbox["height"] - sh["height"]) // 2
                dx, dy = nx - sh["x"], ny - sh["y"]
                if dx or dy:
                    self._translate_shape(sh, dx, dy)
                moves.append({"shapeId": sh["shapeId"], "from": old,
                              "to": {"x": sh["x"], "y": sh["y"]},
                              "dx": dx, "dy": dy})
            return {"align": align, "shapeIds": list(ids), "moved": moves,
                    "selectionBBox": copy.deepcopy(bbox),
                    "resultBBox": self._bbox(shapes)}
        res = self._perform_change("align " + align, mutate)
        if res.get("ok") and not res.get("noChange"):
            res["result"]["frames"] = [
                {"shapeId": sh["shapeId"], "x": sh["x"], "y": sh["y"],
                 "width": sh["width"], "height": sh["height"]} for sh in shapes]
        return res

    def distribute_shapes(self, axis="horizontal", shape_ids=None):
        if axis not in DISTRIBUTE_AXES:
            return self._err("validation_failed", "unsupported distribute axis %r" % (axis,),
                             reason="invalid_distribute_axis")
        slide, shapes, ids, err = self._collect_selection(shape_ids)
        if err is not None:
            return err
        if len(shapes) < 3:
            return self._err("validation_failed", "distribute needs at least three shapes",
                             reason="too_few_shapes", details={"count": len(shapes)})
        z_order = {sid: i for i, sid in enumerate(ids)}
        if axis == "horizontal":
            ordered = sorted(shapes, key=lambda s: (s["x"], z_order[s["shapeId"]]))
            start_key, size_key = "x", "width"
        else:
            ordered = sorted(shapes, key=lambda s: (s["y"], z_order[s["shapeId"]]))
            start_key, size_key = "y", "height"

        def mutate():
            first = ordered[0]
            last = ordered[-1]
            total_span = (last[start_key] + last[size_key]) - first[start_key]
            sum_sizes = sum(s[size_key] for s in ordered)
            gap_count = len(ordered) - 1
            available = total_span - sum_sizes
            base_gap = available // gap_count
            remainder = available - base_gap * gap_count
            targets = {}
            cursor = first[start_key] + first[size_key]
            for i in range(1, len(ordered) - 1):
                gap = base_gap + (1 if i <= remainder else 0)
                cursor += gap
                targets[ordered[i]["shapeId"]] = cursor
                cursor += ordered[i][size_key]
            moves = []
            for sh in ordered:
                if sh["shapeId"] in targets:
                    old = {"x": sh["x"], "y": sh["y"]}
                    new_pos = targets[sh["shapeId"]]
                    dx = new_pos - sh["x"] if axis == "horizontal" else 0
                    dy = new_pos - sh["y"] if axis == "vertical" else 0
                    self._translate_shape(sh, dx, dy)
                    moves.append({"shapeId": sh["shapeId"], "from": old,
                                  "to": {"x": sh["x"], "y": sh["y"]},
                                  "dx": dx, "dy": dy})
            gaps = []
            for i in range(len(ordered) - 1):
                a, b = ordered[i], ordered[i + 1]
                gaps.append(b[start_key] - (a[start_key] + a[size_key]))
            return {"axis": axis, "order": [s["shapeId"] for s in ordered],
                    "moved": moves, "gaps": gaps,
                    "baseGap": base_gap, "remainder": remainder}
        res = self._perform_change("distribute " + axis, mutate)
        if res.get("ok") and not res.get("noChange"):
            res["result"]["frames"] = [
                {"shapeId": sh["shapeId"], "x": sh["x"], "y": sh["y"],
                 "width": sh["width"], "height": sh["height"]} for sh in ordered]
        return res

    def group_shapes(self, shape_ids=None):
        slide, shapes, ids, err = self._collect_selection(shape_ids)
        if err is not None:
            return err
        if len(shapes) < 2:
            return self._err("validation_failed", "group needs at least two shapes",
                             reason="too_few_shapes", details={"count": len(shapes)})
        if any(sh.get("kind") == "group" for sh in shapes):
            return self._err("unsupported_operation", "nested grouping is not supported",
                             reason="nested_group_unsupported")

        def mutate():
            order = {sh["shapeId"]: i for i, sh in enumerate(slide["shapes"])}
            ordered_now = sorted([sh for sh in slide["shapes"] if sh["shapeId"] in ids],
                                 key=lambda sh: order[sh["shapeId"]])
            selected_idx = sorted(order[sh["shapeId"]] for sh in ordered_now)
            topmost_idx = selected_idx[-1]
            bbox = self._bbox(ordered_now)
            group_shape_id = self._new_id("sh")
            group_id = self._new_id("grp")
            insert_at = topmost_idx - (len(selected_idx) - 1)
            children = []
            for sh in ordered_now:
                child = copy.deepcopy(sh)
                child["groupId"] = group_id
                children.append(child)
            group = {"shapeId": group_shape_id, "groupId": group_id, "kind": "group",
                     "name": "Group %d" % (len(slide["shapes"]) - len(selected_idx) + 1),
                     "x": bbox["x"], "y": bbox["y"], "width": bbox["width"],
                     "height": bbox["height"], "rotation": 0, "children": children}
            for idx in sorted(selected_idx, reverse=True):
                slide["shapes"].pop(idx)
            slide["shapes"].insert(insert_at, group)
            self.selection = [group_shape_id]
            self.selection_slide_id = slide["slideId"]
            return {"slideId": slide["slideId"], "shapeId": group_shape_id,
                    "groupId": group_id, "memberIds": [s["shapeId"] for s in ordered_now],
                    "children": [self._public_shape(ch, child_index=i)
                                 for i, ch in enumerate(children)],
                    "zIndex": insert_at + 1,
                    "order": [s["shapeId"] for s in slide["shapes"]]}
        res = self._perform_change("group shapes", mutate)
        if res.get("ok") and not res.get("noChange"):
            found = self._find_shape_in_slide(slide, res["result"]["shapeId"])
            res["result"]["shape"] = self._public_shape(found["shape"], z_index=found["index"] + 1)
        return res

    def ungroup_shape(self, shape_id):
        found = self._locate_shape(shape_id)
        if found is None:
            return self._err("not_found", "shape %r not found" % (shape_id,),
                             reason="shape_not_found")
        if not found["topLevel"] or found["shape"].get("kind") != "group":
            return self._err("validation_failed", "shape %r is not a top-level group" % (shape_id,),
                             reason="not_a_group")
        slide = found["slide"]
        idx = found["index"]

        def mutate():
            group = slide["shapes"][idx]
            children = []
            for child in group.get("children") or []:
                c = copy.deepcopy(child)
                c.pop("groupId", None)
                children.append(c)
            slide["shapes"].pop(idx)
            for offset, child in enumerate(children):
                slide["shapes"].insert(idx + offset, child)
            self.selection = [c["shapeId"] for c in children]
            self.selection_slide_id = slide["slideId"]
            return {"groupId": group.get("groupId"), "shapeId": group["shapeId"],
                    "childIds": [c["shapeId"] for c in children],
                    "restoredIndex": idx,
                    "order": [s["shapeId"] for s in slide["shapes"]]}
        res = self._perform_change("ungroup shapes", mutate)
        if res.get("ok") and not res.get("noChange"):
            res["result"]["shapes"] = [
                self._public_shape(s, z_index=i + 1) for i, s in enumerate(slide["shapes"])
                if s["shapeId"] in res["result"]["childIds"]]
        return res

    # ---------------- chart objects (G03) ----------------
    def _validate_chart_binding(self, binding):
        if not isinstance(binding, dict):
            raise ValueError("chart binding must be an object")
        for key in ("sourceId", "resultVersion", "inputDigest", "graph"):
            if key not in binding:
                raise ValueError("chart binding missing %r" % key)
        if not isinstance(binding["sourceId"], str) or not binding["sourceId"]:
            raise ValueError("chart binding sourceId must be a non-empty string")
        summary = extract_graph_summary(binding["graph"])
        gv = binding["graph"].get("resultVersion")
        gd = binding["graph"].get("inputDigest")
        if gv is not None and gv != binding["resultVersion"]:
            raise ValueError("graph resultVersion does not match binding resultVersion")
        if gd is not None and gd != binding["inputDigest"]:
            raise ValueError("graph inputDigest does not match binding inputDigest")
        png = render_graph_png(summary)
        new_binding = {"sourceId": binding["sourceId"],
                       "resultVersion": binding["resultVersion"],
                       "inputDigest": binding["inputDigest"],
                       "graph": copy.deepcopy(binding["graph"])}
        return new_binding, summary, png

    def _frame(self, shape):
        return {"x": shape["x"], "y": shape["y"],
                "width": shape["width"], "height": shape["height"]}

    def _chart_info(self, slide, shape):
        info = {
            "slideId": slide["slideId"], "shapeId": shape["shapeId"],
            "name": shape.get("name"), "chartMode": shape.get("chartMode"),
            "frozen": bool(shape.get("frozen")),
            "sourceId": shape.get("sourceId"),
            "bindingVersion": (shape.get("binding") or {}).get("resultVersion"),
            "sourceVersion": shape.get("sourceVersion"),
            "inputDigest": (shape.get("binding") or {}).get("inputDigest"),
            "pngSha256": shape.get("pngSha256"), "frame": self._frame(shape),
            "stale": bool(shape.get("stale")) if not shape.get("frozen") else False,
            "pendingVersion": shape.get("pendingVersion"),
            "analysisSummary": copy.deepcopy((shape.get("graphData") or {}).get("analysisSummary")),
        }
        if shape.get("groupId"):
            info["groupId"] = shape["groupId"]
        for i, top in enumerate(slide["shapes"]):
            if top.get("shapeId") == shape["shapeId"]:
                info["zIndex"] = i + 1
                break
        return info

    def paste_chart(self, slide_id, graph_binding, x=0, y=0, width=3000000,
                    height=2000000, frozen=False, name=None):
        _, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found")
        try:
            self._validate_frame(x, y, width, height)
            binding, summary, png = self._validate_chart_binding(graph_binding)
        except ValueError as exc:
            return self._err("invalid_request", str(exc), reason="invalid_chart_binding")
        source_id = binding["sourceId"]
        version = binding["resultVersion"]
        self.source_history.setdefault(source_id, {}).setdefault(
            version, {"sourceId": source_id, "resultVersion": version,
                      "inputDigest": binding["inputDigest"],
                      "graph": copy.deepcopy(summary),
                      "recordedFrom": "chart-binding"})
        current = self.sources.get(source_id)
        stale = bool(current and (current.get("resultVersion") != version
                                  or current.get("inputDigest") != binding["inputDigest"]))
        shape = {"shapeId": self._new_id("sh"), "kind": "chart",
                 "name": name or ("动态图" if not frozen else "冻结图"),
                 "x": x, "y": y, "width": width, "height": height, "rotation": 0,
                 "chartMode": "frozen" if frozen else "dynamic",
                 "frozen": bool(frozen), "sourceId": source_id,
                 "sourceVersion": version, "binding": binding,
                 "graphData": summary, "pngBase64": b64(png),
                 "pngSha256": png_info(png)["sha256"], "mime": "image/png",
                 "stale": stale, "pendingVersion": (current or {}).get("resultVersion") if stale else None}
        if frozen:
            shape["stale"] = False
            shape["pendingVersion"] = None

        def mutate():
            slide["shapes"].append(shape)
            return {"slideId": slide_id, "shapeId": shape["shapeId"],
                    "chart": self._chart_info(slide, shape)}
        res = self._perform_change(
            "paste frozen chart" if frozen else "paste dynamic chart", mutate)
        if res.get("ok") and not res.get("noChange"):
            found = self._find_shape_in_slide(slide, shape["shapeId"])
            res["result"]["shape"] = self._public_shape(found["shape"], z_index=found["index"] + 1)
        return res

    def publish_source(self, payload):
        blocked = self._show_active_error()
        if blocked is not None:
            return blocked
        if not isinstance(payload, dict) or not payload.get("sourceId"):
            return self._err("invalid_request", "source payload requires sourceId",
                             reason="invalid_source")
        for key in ("resultVersion", "inputDigest"):
            if key not in payload:
                return self._err("invalid_request", "source payload missing %r" % key,
                                 reason="invalid_source")
        source_id = payload["sourceId"]
        self.sources[source_id] = copy.deepcopy(payload)
        self.source_history.setdefault(source_id, {})[str(payload["resultVersion"])] = copy.deepcopy(payload)
        stale_charts = []
        for slide in self.slides:
            for shape in self._iter_charts(slide):
                if shape.get("frozen") or shape.get("chartMode") != "dynamic":
                    continue
                if shape.get("sourceId") != source_id:
                    continue
                b = shape.get("binding") or {}
                if (b.get("resultVersion") != payload.get("resultVersion")
                        or b.get("inputDigest") != payload.get("inputDigest")):
                    shape["stale"] = True
                    shape["pendingVersion"] = payload.get("resultVersion")
                    stale_charts.append({"slideId": slide["slideId"],
                                         "shapeId": shape["shapeId"],
                                         "boundVersion": b.get("resultVersion"),
                                         "currentVersion": payload.get("resultVersion")})
                else:
                    shape["stale"] = False
                    shape["pendingVersion"] = None
        self.version_counter += 1
        self.presentation_version = "r%d" % self.version_counter
        return ok(sessionId=self.session_id, presentationVersion=self.presentation_version,
                  sourceId=source_id, sourceVersion=payload.get("resultVersion"),
                  staleCharts=stale_charts)

    def refresh_dynamic(self):
        blocked = self._show_active_error()
        if blocked is not None:
            return blocked
        updated = []
        frozen_untouched = []
        errors = []
        for slide in self.slides:
            for shape in self._iter_charts(slide):
                if shape.get("frozen") or shape.get("chartMode") != "dynamic":
                    frozen_untouched.append({
                        "slideId": slide["slideId"], "shapeId": shape["shapeId"],
                        "chartMode": shape.get("chartMode"), "frozen": True,
                        "bindingVersion": (shape.get("binding") or {}).get("resultVersion"),
                        "pngSha256": shape.get("pngSha256"),
                        "frame": self._frame(shape)})
                    continue
                src = self.sources.get(shape.get("sourceId"))
                if src is None:
                    shape["stale"] = True
                    shape["pendingVersion"] = "?"
                    errors.append({"shapeId": shape["shapeId"], "reason": "source_missing"})
                    continue
                graph = src.get("graph") or src.get("graphPublic")
                if not isinstance(graph, dict) or graph.get("schema") != "prism.graph.v1":
                    shape["stale"] = True
                    errors.append({"shapeId": shape["shapeId"], "reason": "graph_missing"})
                    continue
                try:
                    binding, summary, png = self._validate_chart_binding({
                        "sourceId": shape.get("sourceId"),
                        "resultVersion": src.get("resultVersion"),
                        "inputDigest": src.get("inputDigest"),
                        "graph": graph})
                except ValueError as exc:
                    shape["stale"] = True
                    errors.append({"shapeId": shape["shapeId"], "reason": str(exc)})
                    continue
                old_version = (shape.get("binding") or {}).get("resultVersion")
                shape["binding"] = binding
                shape["graphData"] = summary
                shape["pngBase64"] = b64(png)
                shape["pngSha256"] = png_info(png)["sha256"]
                shape["sourceVersion"] = binding["resultVersion"]
                shape["stale"] = False
                shape["pendingVersion"] = None
                updated.append({"slideId": slide["slideId"], "shapeId": shape["shapeId"],
                                "fromVersion": old_version,
                                "toVersion": binding["resultVersion"],
                                "pngSha256": shape["pngSha256"],
                                "frame": self._frame(shape)})
        self.version_counter += 1
        self.presentation_version = "r%d" % self.version_counter
        return ok(sessionId=self.session_id, presentationVersion=self.presentation_version,
                  updatedCharts=updated, frozenUntouched=frozen_untouched, errors=errors)

    def chart_objects(self, slide_id=None):
        out = []
        for slide in self.slides:
            if slide_id is not None and slide["slideId"] != slide_id:
                continue
            for shape in self._iter_charts(slide):
                out.append(self._chart_info(slide, shape))
        return out

    def locate_chart(self, shape_id):
        found = self._locate_shape(shape_id)
        if found is None:
            return self._err("not_found", "shape %r not found" % (shape_id,),
                             reason="shape_not_found")
        shape = found["shape"]
        if shape.get("kind") != "chart":
            return self._err("not_found", "shape %r is not a chart object" % (shape_id,),
                             reason="not_a_chart")
        slide = found["slide"]
        binding = shape.get("binding") or {}
        source_id = binding.get("sourceId") or shape.get("sourceId")
        version = binding.get("resultVersion")
        history = self.source_history.get(source_id) or {}
        entry = history.get(str(version))
        version_available = entry is not None
        if entry is None:
            entry = {"sourceId": source_id, "resultVersion": version,
                     "inputDigest": binding.get("inputDigest"),
                     "graph": copy.deepcopy(shape.get("graphData")),
                     "recordedFrom": "chart-snapshot"}
            version_available = bool(shape.get("graphData") or binding.get("graph"))
        current = self.sources.get(source_id) or {}
        current_version = current.get("resultVersion")
        frozen = bool(shape.get("frozen"))
        info = self._chart_info(slide, shape)
        result = {
            "shapeId": shape_id, "slideId": slide["slideId"],
            "chartMode": shape.get("chartMode"), "frozen": frozen,
            "sourceId": source_id, "resultVersion": version,
            "bindingVersion": version, "sourceVersion": shape.get("sourceVersion", version),
            "currentSourceVersion": current_version,
            "inputDigest": binding.get("inputDigest"),
            "analysisSummary": copy.deepcopy((shape.get("graphData") or {}).get("analysisSummary")),
            "graphData": copy.deepcopy(shape.get("graphData")),
            "binding": copy.deepcopy(binding),
            "pngSha256": shape.get("pngSha256"),
            "frame": self._frame(shape),
            "stale": False if frozen else bool(shape.get("stale")),
            "pendingVersion": None if frozen else shape.get("pendingVersion"),
            "groupId": shape.get("groupId"),
            "zIndex": info.get("zIndex"),
            "sourceTrace": {
                "sourceId": source_id, "version": version,
                "versionAvailable": version_available,
                "entry": copy.deepcopy(entry),
                "currentSourceVersion": current_version,
                "frozenAtVersion": version if frozen else None,
                "traceable": True,
            },
        }
        return ok(sessionId=self.session_id, **result)

    # ---------------- z-order operations ----------------
    def reorder_shape(self, shape_id, position):
        found = self._locate_shape(shape_id)
        if found is None:
            return self._err("not_found", "shape %r not found" % (shape_id,),
                             reason="shape_not_found")
        if not found["topLevel"]:
            return self._err("validation_failed", "only top-level shapes have z-order",
                             reason="shape_is_grouped")
        if position not in ("front", "back", "forward", "backward"):
            return self._err("validation_failed", "unsupported z-order position %r" % (position,),
                             reason="invalid_z_order")
        slide = found["slide"]
        old_index = found["index"]
        if position == "front":
            new_index = len(slide["shapes"]) - 1
        elif position == "back":
            new_index = 0
        elif position == "forward":
            new_index = min(len(slide["shapes"]) - 1, old_index + 1)
        else:
            new_index = max(0, old_index - 1)
        if new_index == old_index:
            return ok(sessionId=self.session_id, noChange=True,
                      presentationVersion=self.presentation_version,
                      result={"shapeId": shape_id, "zIndex": old_index + 1})

        def mutate():
            shape = slide["shapes"].pop(old_index)
            slide["shapes"].insert(new_index, shape)
            return {"shapeId": shape_id, "fromZIndex": old_index + 1,
                    "zIndex": new_index + 1, "order": [s["shapeId"] for s in slide["shapes"]]}
        return self._perform_change("reorder shape", mutate)

    # ---------------- G04 themes / masters / layouts / placeholders ----------------
    def _iter_all_shapes(self, slide):
        for shape in slide.get("shapes") or []:
            yield shape
            if shape.get("kind") == "group":
                for child in shape.get("children") or []:
                    yield child

    def _all_placeholder_def_ids(self):
        ids = []
        for master in self.masters:
            for pdef in master.get("placeholders") or []:
                if isinstance(pdef, dict) and isinstance(pdef.get("placeholderId"), str):
                    ids.append(pdef["placeholderId"])
        for layout in self.layouts:
            for pdef in layout.get("placeholders") or []:
                if isinstance(pdef, dict) and isinstance(pdef.get("placeholderId"), str):
                    ids.append(pdef["placeholderId"])
        return ids

    def _max_suffix(self, values, prefix):
        best = 0
        pat = re.compile(r"^%s(\d+)$" % re.escape(prefix))
        for value in values:
            if isinstance(value, str):
                m = pat.match(value)
                if m:
                    best = max(best, int(m.group(1)))
        return best

    def _theme_by_id(self, theme_id):
        for theme in BUILTIN_THEMES:
            if theme.get("themeId") == theme_id:
                return copy.deepcopy(theme)
        if self.g04 is not None:
            for theme in self.g04.get("themes") or []:
                if theme.get("themeId") == theme_id:
                    return copy.deepcopy(theme)
        return None

    def _presentation_theme(self):
        tid = self.g04.get("themeId") if self.g04 is not None else DEFAULT_THEME_ID
        theme = self._theme_by_id(tid)
        if theme is None:
            raise DesignError("theme_not_found", "theme %r not found" % (tid,),
                              {"themeId": tid}, code="not_found")
        return theme

    def _active_theme_for_slide(self, slide_id):
        if self.g04 is None:
            return copy.deepcopy(BUILTIN_THEMES[0])
        tid = (self.g04.get("slideThemes") or {}).get(slide_id,
                                                      self.g04.get("themeId"))
        theme = self._theme_by_id(tid)
        if theme is None:
            raise DesignError("theme_not_found", "theme %r not found" % (tid,),
                              {"themeId": tid}, code="not_found")
        return theme

    def _clean_g04_name(self, name, reason):
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
            raise DesignError(reason,
                              "name must be a non-empty string up to 100 chars",
                              {"name": name})
        return name.strip()

    def _g04_error_response(self, exc):
        return self._err(exc.code, str(exc), reason=exc.reason,
                         details=copy.deepcopy(exc.details))

    def _bump_g04_counter(self, kind, value):
        prefix = {"master": "master", "layout": "layout"}.get(kind)
        if prefix and isinstance(value, str):
            m = re.match(r"^%s(\d+)$" % prefix, value)
            if m and self.g04 is not None:
                self.g04["counters"][kind] = max(
                    self.g04["counters"].get(kind, 0), int(m.group(1)))

    def _ensure_g04(self):
        if self.g04 is not None:
            return
        master_ids = [m.get("masterId") for m in self.masters]
        layout_ids = [l.get("layoutId") for l in self.layouts]
        max_def = 0
        for pid in self._all_placeholder_def_ids():
            m = re.search(r"-(\d+)$", pid)
            if m:
                max_def = max(max_def, int(m.group(1)))
        self.g04 = {
            "schema": DESIGN_SCHEMA,
            "themeId": DEFAULT_THEME_ID,
            "themes": [],
            "slideThemes": {},
            "counters": {
                "master": max(1, self._max_suffix(master_ids, "master")),
                "layout": max(1, self._max_suffix(layout_ids, "layout")),
                "placeholderDef": max_def,
            },
        }

    def _activate_g04(self):
        self._ensure_g04()
        theme = self._presentation_theme()
        base = theme_default_style(theme, "body")
        for slide in self.slides:
            for shape in self._iter_all_shapes(slide):
                if shape.get("kind") in ("textbox", "shape") \
                        and isinstance(shape.get("paragraphs"), list):
                    if not shape.get("g04Managed"):
                        shape["g04Managed"] = True
                        if not shape.get("localOverrides"):
                            first = shape["paragraphs"][0].get("style") \
                                if shape["paragraphs"] else {}
                            diffs = {}
                            for key in ("fontSize", "bold", "italic", "color"):
                                if key in first and first[key] != base.get(key):
                                    diffs[key] = first[key]
                            if diffs:
                                shape["localOverrides"] = normalize_local_overrides(
                                    {"style": diffs})
        for slide in self.slides:
            layout = self._layout(slide.get("layoutId")) or {}
            for shape in slide.get("shapes") or []:
                if shape.get("kind") != "placeholder":
                    continue
                pdef = None
                for cand in layout.get("placeholders") or []:
                    if cand.get("placeholderType") == shape.get("placeholderType") \
                            and cand.get("idx") == shape.get("idx"):
                        pdef = cand
                        break
                if pdef is None:
                    continue
                ov = copy.deepcopy(shape.get("localOverrides") or {})
                frame_diff = {}
                for key in FRAME_KEYS:
                    if shape.get(key) != pdef.get(key):
                        frame_diff[key] = shape.get(key)
                if frame_diff:
                    fr = ov.setdefault("frame", {})
                    for key, value in frame_diff.items():
                        fr.setdefault(key, value)
                base_style = effective_placeholder_style(theme, pdef)
                paras = shape.get("paragraphs") or []
                first = paras[0] if paras else {}
                first_style = first.get("style") or {}
                style_diff = {}
                for key in TEXT_STYLE_KEYS:
                    if key in first_style and first_style[key] != base_style.get(key):
                        style_diff[key] = first_style[key]
                if style_diff:
                    st = ov.setdefault("style", {})
                    for key, value in style_diff.items():
                        st.setdefault(key, value)
                align = effective_alignment(pdef)
                if first.get("alignment", "left") != align:
                    ov.setdefault("alignment", first.get("alignment", "left"))
                if ov:
                    shape["localOverrides"] = normalize_local_overrides(ov)

    def _next_g04_id(self, kind):
        counters = self.g04["counters"]
        if kind == "master":
            used = {m.get("masterId") for m in self.masters}
            n = counters.get("master", 0)
            while True:
                n += 1
                cand = "master%d" % n
                if cand not in used:
                    counters["master"] = n
                    return cand
        if kind == "layout":
            used = {l.get("layoutId") for l in self.layouts}
            n = counters.get("layout", 0)
            while True:
                n += 1
                cand = "layout%d" % n
                if cand not in used:
                    counters["layout"] = n
                    return cand
        raise DesignError("invalid_id_kind", "unsupported id kind")

    def _fresh_placeholder_def_ids(self, count):
        used = set(self._all_placeholder_def_ids())
        n = self.g04["counters"].get("placeholderDef", 0)
        out = []
        while len(out) < count:
            n += 1
            cand = "ph-def-%d" % n
            if cand not in used:
                used.add(cand)
                out.append(cand)
        self.g04["counters"]["placeholderDef"] = n
        return out

    def _sync_placeholder_def_style(self, pdef, theme):
        pdef["style"] = effective_placeholder_style(theme, pdef)

    def _sync_placeholder_shape(self, shape, layout, theme):
        pdef = None
        for cand in layout.get("placeholders") or []:
            if cand.get("placeholderType") == shape.get("placeholderType") \
                    and cand.get("idx") == shape.get("idx"):
                pdef = cand
                break
        local = normalize_local_overrides(shape.get("localOverrides"))
        if pdef is not None:
            shape.pop("orphan", None)
            shape.pop("orphanReason", None)
            inherited_frame = {k: pdef.get(k) for k in FRAME_KEYS}
            inherited_style = effective_placeholder_style(theme, pdef)
            inherited_align = effective_alignment(pdef)
        else:
            shape["orphan"] = True
            shape["orphanReason"] = "layout_placeholder_missing"
            inherited_frame = {k: shape.get(k) for k in FRAME_KEYS}
            inherited_style = theme_default_style(
                theme, shape.get("placeholderType", "body"))
            inherited_align = None
        frame = dict(inherited_frame)
        frame.update(local.get("frame") or {})
        style = dict(inherited_style)
        style.update(local.get("style") or {})
        if inherited_align is None:
            paras0 = shape.get("paragraphs") or [{}]
            eff_align = local.get("alignment", paras0[0].get("alignment", "left"))
        else:
            eff_align = local.get("alignment", inherited_align)
        fill = local["fill"] if "fill" in local else None
        line = local["line"] if "line" in local else None
        for key in FRAME_KEYS:
            shape[key] = frame[key]
        shape["fill"] = fill
        shape["line"] = line
        paras = shape.get("paragraphs") or []
        if not paras:
            paras = [self._new_paragraph("", style, eff_align, 0)]
            shape["paragraphs"] = paras
        for para in paras:
            para["style"] = copy.deepcopy(style)
            para["alignment"] = eff_align
        if local:
            shape["localOverrides"] = local
        else:
            shape.pop("localOverrides", None)

    def _sync_managed_shape(self, shape, theme):
        local = normalize_local_overrides(shape.get("localOverrides"))
        base = theme_default_style(theme, "body")
        style = dict(base)
        style.update(local.get("style") or {})
        frame = {k: shape.get(k) for k in FRAME_KEYS}
        frame.update(local.get("frame") or {})
        for key in FRAME_KEYS:
            shape[key] = frame[key]
        if "fill" in local:
            shape["fill"] = local["fill"]
        if "line" in local:
            shape["line"] = local["line"]
        for para in shape.get("paragraphs") or []:
            para["style"] = copy.deepcopy(style)
            if "alignment" in local:
                para["alignment"] = local["alignment"]
        if local:
            shape["localOverrides"] = local
        else:
            shape.pop("localOverrides", None)

    def _sync_g04_state(self):
        if self.g04 is None:
            return
        theme = self._presentation_theme()
        slide_ids = [slide.get("slideId") for slide in self.slides]
        self.g04["slideThemes"] = {
            sid: tid for sid, tid in (self.g04.get("slideThemes") or {}).items()
            if sid in slide_ids
        }
        for master in self.masters:
            master["theme"] = copy.deepcopy(theme)
            for pdef in master.get("placeholders") or []:
                self._sync_placeholder_def_style(pdef, theme)
        for layout in self.layouts:
            if self._master(layout.get("masterId")) is None:
                raise DesignError("master_not_found",
                                  "layout %r references missing master" % (layout.get("layoutId"),),
                                  {"layoutId": layout.get("layoutId")},
                                  code="not_found")
            for pdef in layout.get("placeholders") or []:
                self._sync_placeholder_def_style(pdef, theme)
        for slide in self.slides:
            layout = self._layout(slide.get("layoutId"))
            if layout is None:
                raise DesignError("layout_not_found",
                                  "slide %r references missing layout" % (slide.get("slideId"),),
                                  {"slideId": slide.get("slideId")},
                                  code="not_found")
            slide["masterId"] = layout.get("masterId")
            slide_theme = self._active_theme_for_slide(slide.get("slideId"))
            for shape in self._iter_all_shapes(slide):
                if shape.get("kind") == "placeholder":
                    self._sync_placeholder_shape(shape, layout, slide_theme)
                elif shape.get("g04Managed") and shape.get("kind") in ("textbox", "shape"):
                    self._sync_managed_shape(shape, slide_theme)

    # ---- G04 query/management APIs ----
    def list_themes(self):
        themes = [copy.deepcopy(t) for t in BUILTIN_THEMES]
        if self.g04 is not None:
            themes.extend(copy.deepcopy(t) for t in self.g04.get("themes") or [])
        themes.sort(key=lambda t: t.get("themeId", ""))
        return ok(sessionId=self.session_id, themes=themes,
                  count=len(themes),
                  activeThemeId=(self.g04 or {}).get("themeId", DEFAULT_THEME_ID))

    def get_theme(self, theme_id):
        if not isinstance(theme_id, str) or not theme_id:
            return self._err("validation_failed", "themeId must be a non-empty string",
                             reason="invalid_theme_id")
        theme = self._theme_by_id(theme_id)
        if theme is None:
            return self._err("not_found", "theme %r not found" % (theme_id,),
                             reason="theme_not_found", details={"themeId": theme_id})
        is_builtin = theme_id in BUILTIN_THEME_IDS
        return ok(sessionId=self.session_id, theme=theme,
                  builtin=is_builtin,
                  active=((self.g04 or {}).get("themeId", DEFAULT_THEME_ID) == theme_id))

    def register_theme(self, theme):
        def mutate():
            norm = normalize_theme(theme)
            self._ensure_g04()
            tid = norm["themeId"]
            if tid in BUILTIN_THEME_IDS:
                raise DesignError("duplicate_theme_id",
                                  "cannot override built-in theme %r" % (tid,),
                                  {"themeId": tid})
            if any(t.get("themeId") == tid for t in self.g04.get("themes") or []):
                raise DesignError("duplicate_theme_id",
                                  "theme %r already registered" % (tid,),
                                  {"themeId": tid})
            self.g04["themes"].append(copy.deepcopy(norm))
            return {"theme": copy.deepcopy(norm), "registered": True}
        return self._perform_change("register theme", mutate)

    def apply_theme(self, theme, slide_id=None):
        # Accept both documented orders: apply_theme(theme, slide_id) and
        # apply_theme(slide_id_or_all, theme) when unambiguous.
        if isinstance(slide_id, dict):
            theme, slide_id = slide_id, theme
        elif isinstance(theme, str) and isinstance(slide_id, str):
            first_is_slide = (slide_id == "all") or (self._find_slide(theme)[1] is not None)
            first_is_theme = self._theme_by_id(theme) is not None
            second_is_theme = self._theme_by_id(slide_id) is not None
            if first_is_slide and (second_is_theme or not first_is_theme):
                theme, slide_id = slide_id, theme
        target_slide = None
        if slide_id not in (None, "all"):
            _, slide = self._find_slide(slide_id)
            if slide is None:
                return self._err("not_found", "slide %r not found" % (slide_id,),
                                 reason="slide_not_found",
                                 details={"slideId": slide_id})
            target_slide = slide
        target_all = slide_id in (None, "all")
        if isinstance(theme, str):
            if not theme or not isinstance(theme, str):
                return self._err("validation_failed", "themeId must be a non-empty string",
                                 reason="invalid_theme_id")
            theme_id = theme
            theme_obj = None
        elif isinstance(theme, dict):
            try:
                theme_obj = normalize_theme(theme)
            except DesignError as exc:
                return self._err(exc.code, str(exc), reason=exc.reason,
                                 details=copy.deepcopy(exc.details))
            theme_id = theme_obj["themeId"]
        else:
            return self._err("validation_failed", "theme must be an object or themeId",
                             reason="invalid_theme")

        def mutate():
            self._activate_g04()
            if isinstance(theme, str):
                if self._theme_by_id(theme_id) is None:
                    raise DesignError("theme_not_found",
                                      "theme %r not found" % (theme_id,),
                                      {"themeId": theme_id}, code="not_found")
            else:
                existing = self._theme_by_id(theme_id)
                if existing is None:
                    if theme_id in BUILTIN_THEME_IDS:
                        existing = self._theme_by_id(theme_id)
                    else:
                        self.g04["themes"].append(copy.deepcopy(theme_obj))
                elif existing != theme_obj:
                    raise DesignError("theme_id_conflict",
                                      "themeId %r already registered with different content" % (theme_id,),
                                      {"themeId": theme_id})
            if target_all:
                self.g04["themeId"] = theme_id
                self.g04["slideThemes"] = {}
                affected = [slide.get("slideId") for slide in self.slides]
            else:
                self.g04["slideThemes"][target_slide.get("slideId")] = theme_id
                affected = [target_slide.get("slideId")]
            preserved = 0
            for slide in self.slides:
                if slide.get("slideId") in affected:
                    for shape in self._iter_all_shapes(slide):
                        if shape.get("localOverrides"):
                            preserved += 1
            return {"themeId": theme_id, "target": "all" if target_all else target_slide.get("slideId"),
                    "affectedSlideIds": affected,
                    "preservedLocalOverrideShapes": preserved}
        return self._perform_change("apply theme", mutate)

    def get_slide_size(self):
        w, h = int(self.slide_width), int(self.slide_height)
        g = math.gcd(w, h) or 1
        return ok(sessionId=self.session_id, slideWidth=w, slideHeight=h,
                  width=w, height=h, aspectRatio="%d:%d" % (w // g, h // g))

    def set_slide_size(self, width, height):
        for value in (width, height):
            if not _design_is_int(value):
                return self._err("validation_failed", "slide size must be integers",
                                 reason="invalid_slide_size",
                                 details={"width": width, "height": height})
            if value < 100000 or value > 100000000:
                return self._err("validation_failed", "slide size out of range",
                                 reason="invalid_slide_size",
                                 details={"width": width, "height": height})

        def mutate():
            self._activate_g04()
            self.slide_width = int(width)
            self.slide_height = int(height)
            g = math.gcd(self.slide_width, self.slide_height) or 1
            return {"slideWidth": self.slide_width, "slideHeight": self.slide_height,
                    "width": self.slide_width, "height": self.slide_height,
                    "aspectRatio": "%d:%d" % (self.slide_width // g,
                                              self.slide_height // g)}
        return self._perform_change("set slide size", mutate)

    def get_page_size(self):
        return self.get_slide_size()

    def set_page_size(self, width, height):
        return self.set_slide_size(width, height)

    def list_masters(self):
        return ok(sessionId=self.session_id,
                  masters=copy.deepcopy(self.masters),
                  count=len(self.masters))

    def get_master(self, master_id):
        if not isinstance(master_id, str) or not master_id:
            return self._err("validation_failed", "masterId must be a non-empty string",
                             reason="invalid_master_id")
        master = self._master(master_id)
        if master is None:
            return self._err("not_found", "master %r not found" % (master_id,),
                             reason="master_not_found",
                             details={"masterId": master_id})
        return ok(sessionId=self.session_id, master=copy.deepcopy(master))

    def list_layouts(self, master_id=None):
        if master_id is not None:
            if not isinstance(master_id, str) or not master_id:
                return self._err("validation_failed", "masterId must be a non-empty string",
                                 reason="invalid_master_id")
            if self._master(master_id) is None:
                return self._err("not_found", "master %r not found" % (master_id,),
                                 reason="master_not_found",
                                 details={"masterId": master_id})
        layouts = [copy.deepcopy(l) for l in self.layouts
                   if master_id is None or l.get("masterId") == master_id]
        return ok(sessionId=self.session_id, layouts=layouts,
                  count=len(layouts), masterId=master_id)

    def get_layout(self, layout_id):
        if not isinstance(layout_id, str) or not layout_id:
            return self._err("validation_failed", "layoutId must be a non-empty string",
                             reason="invalid_layout_id")
        layout = self._layout(layout_id)
        if layout is None:
            return self._err("not_found", "layout %r not found" % (layout_id,),
                             reason="layout_not_found",
                             details={"layoutId": layout_id})
        return ok(sessionId=self.session_id, layout=copy.deepcopy(layout))

    def _template_defs(self, templates, kind):
        used = set(self._all_placeholder_def_ids())
        new_ids = self._fresh_placeholder_def_ids(len(templates))
        raw = []
        for template, new_id in zip(templates, new_ids):
            d = copy.deepcopy(template)
            d["placeholderId"] = new_id
            raw.append(d)
        return normalize_placeholder_list(raw, kind, existing_ids=used)

    def create_master(self, name, placeholders=None, master_id=None):
        try:
            clean_name = self._clean_g04_name(name, "invalid_master_name")
            if master_id is not None:
                master_id = _design_normalize_id(master_id, "invalid_master_id", "masterId")
        except DesignError as exc:
            return self._g04_error_response(exc)

        def mutate():
            self._activate_g04()
            if master_id is None:
                mid = self._next_g04_id("master")
            else:
                if self._master(master_id) is not None:
                    raise DesignError("duplicate_master_id",
                                      "masterId %r already exists" % (master_id,),
                                      {"masterId": master_id})
                mid = master_id
                self._bump_g04_counter("master", mid)
            if placeholders is None:
                phs = self._template_defs(DEFAULT_MASTER["placeholders"], "master")
            else:
                phs = normalize_placeholder_list(
                    placeholders, "master",
                    existing_ids=set(self._all_placeholder_def_ids()))
            master = {"masterId": mid, "name": clean_name,
                      "theme": copy.deepcopy(self._presentation_theme()),
                      "placeholders": phs}
            self.masters.append(master)
            return {"masterId": mid, "master": copy.deepcopy(master)}
        return self._perform_change("create master", mutate)

    def clone_master(self, master_id, name=None, new_master_id=None):
        src = self._master(master_id)
        if src is None:
            return self._err("not_found", "master %r not found" % (master_id,),
                             reason="master_not_found",
                             details={"masterId": master_id})
        try:
            clean_name = self._clean_g04_name(
                name if name is not None else src.get("name", "") + " 副本",
                "invalid_master_name")
            if new_master_id is not None:
                new_master_id = _design_normalize_id(new_master_id,
                                                     "invalid_master_id", "masterId")
        except DesignError as exc:
            return self._g04_error_response(exc)

        def mutate():
            self._activate_g04()
            if new_master_id is None:
                mid = self._next_g04_id("master")
            else:
                if self._master(new_master_id) is not None:
                    raise DesignError("duplicate_master_id",
                                      "masterId %r already exists" % (new_master_id,),
                                      {"masterId": new_master_id})
                mid = new_master_id
                self._bump_g04_counter("master", mid)
            src_now = self._master(master_id)
            phs = self._template_defs(src_now.get("placeholders") or [], "master")
            master = {"masterId": mid, "name": clean_name,
                      "theme": copy.deepcopy(self._presentation_theme()),
                      "placeholders": phs}
            self.masters.append(master)
            return {"masterId": mid, "sourceMasterId": master_id,
                    "master": copy.deepcopy(master)}
        return self._perform_change("clone master", mutate)

    def update_master(self, master_id, name=None, placeholders=None):
        if self._master(master_id) is None:
            return self._err("not_found", "master %r not found" % (master_id,),
                             reason="master_not_found",
                             details={"masterId": master_id})
        clean_name = None
        try:
            if name is not None:
                clean_name = self._clean_g04_name(name, "invalid_master_name")
        except DesignError as exc:
            return self._g04_error_response(exc)
        if placeholders is not None:
            own = {p.get("placeholderId") for p in
                   (self._master(master_id).get("placeholders") or [])}
            all_ids = set(self._all_placeholder_def_ids())
            other_ids = all_ids - own
            try:
                phs = normalize_placeholder_list(placeholders, "master",
                                                existing_ids=other_ids)
            except DesignError as exc:
                return self._err(exc.code, str(exc), reason=exc.reason,
                                 details=copy.deepcopy(exc.details))
        else:
            phs = None

        def mutate():
            self._activate_g04()
            master = self._master(master_id)
            if clean_name is not None:
                master["name"] = clean_name
            if phs is not None:
                master["placeholders"] = copy.deepcopy(phs)
            return {"masterId": master_id, "master": copy.deepcopy(master)}
        return self._perform_change("update master", mutate)

    def delete_master(self, master_id):
        master = self._master(master_id)
        if master is None:
            return self._err("not_found", "master %r not found" % (master_id,),
                             reason="master_not_found",
                             details={"masterId": master_id})
        if master_id == "master1":
            return self._err("validation_failed", "default master1 cannot be deleted",
                             reason="default_master_protected")
        used_layouts = [l.get("layoutId") for l in self.layouts
                        if l.get("masterId") == master_id]
        if used_layouts:
            return self._err("validation_failed",
                             "master %r is used by layouts" % (master_id,),
                             reason="master_in_use",
                             details={"masterId": master_id, "layoutIds": used_layouts})
        used_slides = [s.get("slideId") for s in self.slides
                       if s.get("masterId") == master_id]
        if used_slides:
            return self._err("validation_failed",
                             "master %r is used by slides" % (master_id,),
                             reason="master_in_use",
                             details={"masterId": master_id, "slideIds": used_slides})

        def mutate():
            self._activate_g04()
            self.masters = [m for m in self.masters if m.get("masterId") != master_id]
            return {"masterId": master_id, "deleted": True,
                    "masterIds": [m.get("masterId") for m in self.masters]}
        return self._perform_change("delete master", mutate)

    def create_layout(self, name, master_id="master1", placeholders=None, layout_id=None):
        try:
            clean_name = self._clean_g04_name(name, "invalid_layout_name")
            if layout_id is not None:
                layout_id = _design_normalize_id(layout_id, "invalid_layout_id", "layoutId")
        except DesignError as exc:
            return self._g04_error_response(exc)
        if self._master(master_id) is None:
            return self._err("not_found", "master %r not found" % (master_id,),
                             reason="master_not_found",
                             details={"masterId": master_id})

        def mutate():
            self._activate_g04()
            master = self._master(master_id)
            if master is None:
                raise DesignError("master_not_found",
                                  "master %r not found" % (master_id,),
                                  {"masterId": master_id}, code="not_found")
            if layout_id is None:
                lid = self._next_g04_id("layout")
            else:
                if self._layout(layout_id) is not None:
                    raise DesignError("duplicate_layout_id",
                                      "layoutId %r already exists" % (layout_id,),
                                      {"layoutId": layout_id})
                lid = layout_id
                self._bump_g04_counter("layout", lid)
            if placeholders is None:
                phs = self._template_defs(master.get("placeholders") or [], "layout")
            else:
                phs = normalize_placeholder_list(
                    placeholders, "layout",
                    existing_ids=set(self._all_placeholder_def_ids()))
            layout = {"layoutId": lid, "masterId": master_id,
                      "name": clean_name, "placeholders": phs}
            self.layouts.append(layout)
            return {"layoutId": lid, "masterId": master_id,
                    "layout": copy.deepcopy(layout)}
        return self._perform_change("create layout", mutate)

    def clone_layout(self, layout_id, name=None, new_layout_id=None, master_id=None):
        src = self._layout(layout_id)
        if src is None:
            return self._err("not_found", "layout %r not found" % (layout_id,),
                             reason="layout_not_found",
                             details={"layoutId": layout_id})
        try:
            clean_name = self._clean_g04_name(
                name if name is not None else src.get("name", "") + " 副本",
                "invalid_layout_name")
            if new_layout_id is not None:
                new_layout_id = _design_normalize_id(new_layout_id,
                                                     "invalid_layout_id", "layoutId")
        except DesignError as exc:
            return self._g04_error_response(exc)
        target_master = master_id if master_id is not None else src.get("masterId")
        if self._master(target_master) is None:
            return self._err("not_found", "master %r not found" % (target_master,),
                             reason="master_not_found",
                             details={"masterId": target_master})

        def mutate():
            self._activate_g04()
            if new_layout_id is None:
                lid = self._next_g04_id("layout")
            else:
                if self._layout(new_layout_id) is not None:
                    raise DesignError("duplicate_layout_id",
                                      "layoutId %r already exists" % (new_layout_id,),
                                      {"layoutId": new_layout_id})
                lid = new_layout_id
                self._bump_g04_counter("layout", lid)
            src_now = self._layout(layout_id)
            phs = self._template_defs(src_now.get("placeholders") or [], "layout")
            layout = {"layoutId": lid, "masterId": target_master,
                      "name": clean_name, "placeholders": phs}
            self.layouts.append(layout)
            return {"layoutId": lid, "sourceLayoutId": layout_id,
                    "masterId": target_master, "layout": copy.deepcopy(layout)}
        return self._perform_change("clone layout", mutate)

    def update_layout(self, layout_id, name=None, master_id=None, placeholders=None):
        if self._layout(layout_id) is None:
            return self._err("not_found", "layout %r not found" % (layout_id,),
                             reason="layout_not_found",
                             details={"layoutId": layout_id})
        clean_name = None
        try:
            if name is not None:
                clean_name = self._clean_g04_name(name, "invalid_layout_name")
        except DesignError as exc:
            return self._g04_error_response(exc)
        if master_id is not None and self._master(master_id) is None:
            return self._err("not_found", "master %r not found" % (master_id,),
                             reason="master_not_found",
                             details={"masterId": master_id})
        if placeholders is not None:
            own = {p.get("placeholderId") for p in
                   (self._layout(layout_id).get("placeholders") or [])}
            other_ids = set(self._all_placeholder_def_ids()) - own
            try:
                phs = normalize_placeholder_list(placeholders, "layout",
                                                existing_ids=other_ids)
            except DesignError as exc:
                return self._err(exc.code, str(exc), reason=exc.reason,
                                 details=copy.deepcopy(exc.details))
        else:
            phs = None

        def mutate():
            self._activate_g04()
            layout = self._layout(layout_id)
            if clean_name is not None:
                layout["name"] = clean_name
            if master_id is not None:
                layout["masterId"] = master_id
            if phs is not None:
                layout["placeholders"] = copy.deepcopy(phs)
            return {"layoutId": layout_id, "layout": copy.deepcopy(layout)}
        return self._perform_change("update layout", mutate)

    def delete_layout(self, layout_id):
        layout = self._layout(layout_id)
        if layout is None:
            return self._err("not_found", "layout %r not found" % (layout_id,),
                             reason="layout_not_found",
                             details={"layoutId": layout_id})
        if layout_id == "layout1":
            return self._err("validation_failed", "default layout1 cannot be deleted",
                             reason="default_layout_protected")
        used = [s.get("slideId") for s in self.slides
                if s.get("layoutId") == layout_id]
        if used:
            return self._err("validation_failed",
                             "layout %r is used by slides" % (layout_id,),
                             reason="layout_in_use",
                             details={"layoutId": layout_id, "slideIds": used})

        def mutate():
            self._activate_g04()
            self.layouts = [l for l in self.layouts
                            if l.get("layoutId") != layout_id]
            return {"layoutId": layout_id, "deleted": True,
                    "layoutIds": [l.get("layoutId") for l in self.layouts]}
        return self._perform_change("delete layout", mutate)

    def get_placeholder(self, slide_id, placeholder_id):
        _, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found",
                             details={"slideId": slide_id})
        for shape in slide.get("shapes") or []:
            if shape.get("kind") == "placeholder" \
                    and shape.get("placeholderId") == placeholder_id:
                return ok(sessionId=self.session_id, slideId=slide_id,
                          placeholderId=placeholder_id,
                          shape=copy.deepcopy(shape),
                          placeholderType=shape.get("placeholderType"),
                          idx=shape.get("idx"), orphan=bool(shape.get("orphan")))
        return self._err("not_found", "placeholder %r not found" % (placeholder_id,),
                         reason="placeholder_not_found",
                         details={"slideId": slide_id,
                                  "placeholderId": placeholder_id})

    def set_placeholder_text(self, slide_id, placeholder_id, text):
        _, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found",
                             details={"slideId": slide_id})
        if not isinstance(text, str):
            return self._err("validation_failed", "placeholder text must be a string",
                             reason="invalid_placeholder_text")
        target = None
        for shape in slide.get("shapes") or []:
            if shape.get("kind") == "placeholder" \
                    and shape.get("placeholderId") == placeholder_id:
                target = shape
                break
        if target is None:
            return self._err("not_found", "placeholder %r not found" % (placeholder_id,),
                             reason="placeholder_not_found",
                             details={"slideId": slide_id,
                                      "placeholderId": placeholder_id})

        def mutate():
            paras = target.get("paragraphs") or []
            if paras:
                first = paras[0]
                first["text"] = text
                target["paragraphs"] = [first]
                pid = first.get("paragraphId")
            else:
                para = self._new_paragraph(text)
                target["paragraphs"] = [para]
                pid = para["paragraphId"]
            return {"slideId": slide_id, "shapeId": target.get("shapeId"),
                    "placeholderId": placeholder_id, "text": text,
                    "paragraphId": pid}
        return self._perform_change("set placeholder text", mutate)

    def set_slide_layout(self, slide_id, layout_id):
        _, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found",
                             details={"slideId": slide_id})
        if not isinstance(layout_id, str) or not layout_id:
            return self._err("validation_failed", "layoutId must be a non-empty string",
                             reason="invalid_layout_id")
        new_layout = self._layout(layout_id)
        if new_layout is None:
            return self._err("not_found", "layout %r not found" % (layout_id,),
                             reason="layout_not_found",
                             details={"layoutId": layout_id})

        def mutate():
            self._activate_g04()
            layout = self._layout(layout_id)
            old_layout_id = slide.get("layoutId")
            new_defs = list(layout.get("placeholders") or [])
            available = list(range(len(new_defs)))
            assignments = []
            mapped, orphans = [], []
            for shape in list(slide.get("shapes") or []):
                if shape.get("kind") != "placeholder":
                    continue
                chosen = None
                for i in available:
                    d = new_defs[i]
                    if d.get("placeholderType") == shape.get("placeholderType") \
                            and d.get("idx") == shape.get("idx"):
                        chosen = i
                        break
                if chosen is None:
                    for i in available:
                        d = new_defs[i]
                        if d.get("placeholderType") == shape.get("placeholderType"):
                            chosen = i
                            break
                if chosen is None:
                    shape["orphan"] = True
                    shape["orphanReason"] = "layout_placeholder_missing"
                    orphans.append({"shapeId": shape.get("shapeId"),
                                    "placeholderId": shape.get("placeholderId"),
                                    "placeholderType": shape.get("placeholderType"),
                                    "idx": shape.get("idx")})
                    continue
                available.remove(chosen)
                d = new_defs[chosen]
                assignments.append((shape, d))
                shape["placeholderType"] = d.get("placeholderType")
                shape["idx"] = d.get("idx")
                mapped.append({"shapeId": shape.get("shapeId"),
                               "placeholderId": shape.get("placeholderId"),
                               "placeholderType": shape.get("placeholderType"),
                               "idx": shape.get("idx"),
                               "text": "".join(p.get("text", "")
                                               for p in shape.get("paragraphs") or [])})
            created = []
            slide_theme = self._active_theme_for_slide(slide.get("slideId"))
            for i in available:
                d = new_defs[i]
                ptype = d.get("placeholderType")
                st = theme_default_style(slide_theme, ptype)
                style = dict(st)
                dstyle = d.get("style") or {}
                for key in ("fontSize", "bold", "italic"):
                    if key in dstyle:
                        style[key] = dstyle[key]
                para = self._new_paragraph("", style,
                                           d.get("alignment", "left"), 0)
                shape = {
                    "shapeId": self._new_id("sh"), "kind": "placeholder",
                    "name": d.get("name") or ptype,
                    "placeholderId": self._new_id("ph"),
                    "placeholderType": ptype, "idx": d.get("idx"),
                    "x": d.get("x"), "y": d.get("y"),
                    "width": d.get("width"), "height": d.get("height"),
                    "rotation": 0, "fill": None, "line": None,
                    "paragraphs": [para],
                }
                slide.setdefault("shapes", []).append(shape)
                created.append({"shapeId": shape["shapeId"],
                                "placeholderId": shape["placeholderId"],
                                "placeholderType": ptype, "idx": d.get("idx"),
                                "text": ""})
            slide["layoutId"] = layout_id
            slide["masterId"] = layout.get("masterId")
            return {"slideId": slide_id,
                    "fromLayoutId": old_layout_id, "toLayoutId": layout_id,
                    "masterId": layout.get("masterId"),
                    "mapped": mapped, "created": created,
                    "orphans": orphans}
        return self._perform_change("set slide layout", mutate)

    def set_local_override(self, shape_id, x=_UNSET, y=_UNSET, width=_UNSET,
                           height=_UNSET, style=_UNSET, alignment=_UNSET,
                           fill=_UNSET, line=_UNSET):
        found = self._locate_shape(shape_id)
        if found is None:
            return self._err("not_found", "shape %r not found" % (shape_id,),
                             reason="shape_not_found",
                             details={"shapeId": shape_id})
        if not found["topLevel"]:
            return self._err("validation_failed",
                             "only top-level shapes can set local overrides",
                             reason="shape_is_grouped")
        provided = {"x": x, "y": y, "width": width, "height": height,
                    "style": style, "alignment": alignment, "fill": fill,
                    "line": line}
        if all(v is _UNSET for v in provided.values()):
            return self._err("validation_failed", "no local override property provided",
                             reason="empty_local_override")
        frame = {}
        for key in ("x", "y", "width", "height"):
            if provided[key] is not _UNSET:
                frame[key] = provided[key]
        style_part = None
        if style is not _UNSET:
            if not isinstance(style, dict) or not style:
                return self._err("validation_failed",
                                 "style override must be a non-empty object",
                                 reason="invalid_local_override_style")
            style_part = style
        try:
            ops = {}
            if frame:
                ops.update(normalize_local_overrides({"frame": frame}))
            if style_part is not None:
                ops.update(normalize_local_overrides({"style": style_part}))
            if alignment is not _UNSET:
                ops.update(normalize_local_overrides({"alignment": alignment}))
            if fill is not _UNSET:
                ops["fill"] = normalize_local_overrides({"fill": fill})["fill"]
            if line is not _UNSET:
                ops["line"] = normalize_local_overrides({"line": line})["line"]
        except DesignError as exc:
            return self._err(exc.code, str(exc), reason=exc.reason,
                             details=copy.deepcopy(exc.details))

        def mutate():
            self._activate_g04()
            shape = found["shape"]
            ov = normalize_local_overrides(shape.get("localOverrides"))
            if "frame" in ops:
                fr = ov.setdefault("frame", {})
                fr.update(ops["frame"])
            if "style" in ops:
                st = ov.setdefault("style", {})
                st.update(ops["style"])
            if "alignment" in ops:
                ov["alignment"] = ops["alignment"]
            if "fill" in ops:
                ov["fill"] = ops["fill"]
            if "line" in ops:
                ov["line"] = ops["line"]
            shape["localOverrides"] = normalize_local_overrides(ov)
            return {"shapeId": shape_id,
                    "localOverrides": copy.deepcopy(shape["localOverrides"])}
        return self._perform_change("set local override", mutate)

    def reset_local_override(self, shape_id, properties=None):
        found = self._locate_shape(shape_id)
        if found is None:
            return self._err("not_found", "shape %r not found" % (shape_id,),
                             reason="shape_not_found",
                             details={"shapeId": shape_id})
        if not found["topLevel"]:
            return self._err("validation_failed",
                             "only top-level shapes can reset local overrides",
                             reason="shape_is_grouped")
        if properties is None:
            remove = list(OVERRIDE_KEYS)
        else:
            if not isinstance(properties, (list, tuple)) or not properties \
                    or any(not isinstance(p, str) or p not in OVERRIDE_KEYS
                           for p in properties):
                return self._err("validation_failed",
                                 "properties must be a non-empty subset of %s" %
                                 (list(OVERRIDE_KEYS),),
                                 reason="invalid_reset_properties")
            remove = []
            for p in properties:
                if p not in remove:
                    remove.append(p)
        shape = found["shape"]
        if shape.get("kind") == "placeholder":
            layout = self._layout(found["slide"].get("layoutId")) or {}
            matched = any(d.get("placeholderType") == shape.get("placeholderType")
                          and d.get("idx") == shape.get("idx")
                          for d in layout.get("placeholders") or [])
            if not matched:
                return self._err("validation_failed",
                                 "orphan placeholder has no layout default to restore",
                                 reason="placeholder_not_in_layout",
                                 details={"shapeId": shape_id})

        def mutate():
            self._activate_g04()
            shape = found["shape"]
            ov = normalize_local_overrides(shape.get("localOverrides"))
            removed = []
            for key in remove:
                if key in ov:
                    ov.pop(key)
                    removed.append(key)
            if ov:
                shape["localOverrides"] = normalize_local_overrides(ov)
            else:
                shape.pop("localOverrides", None)
            return {"shapeId": shape_id, "removed": removed,
                    "localOverrides": copy.deepcopy(ov)}
        return self._perform_change("reset local override", mutate)

    def _style_info(self, shape_id):
        found = self._locate_shape(shape_id)
        if found is None:
            return None, self._err("not_found", "shape %r not found" % (shape_id,),
                                   reason="shape_not_found",
                                   details={"shapeId": shape_id})
        shape = found["shape"]
        slide = found["slide"]
        slide_id = found["slideId"]
        theme = self._active_theme_for_slide(slide_id)
        local = normalize_local_overrides(shape.get("localOverrides")) \
            if "localOverrides" in shape else {}
        if shape.get("kind") == "placeholder":
            layout = self._layout(slide.get("layoutId")) or {}
            pdef = None
            for cand in layout.get("placeholders") or []:
                if cand.get("placeholderType") == shape.get("placeholderType") \
                        and cand.get("idx") == shape.get("idx"):
                    pdef = cand
                    break
            if pdef is not None:
                inherited = {
                    "frame": {k: pdef.get(k) for k in FRAME_KEYS},
                    "style": effective_placeholder_style(theme, pdef),
                    "alignment": effective_alignment(pdef),
                    "fill": None, "line": None,
                }
            else:
                inherited = {
                    "frame": None,
                    "style": theme_default_style(theme,
                                                 shape.get("placeholderType", "body")),
                    "alignment": None, "fill": None, "line": None,
                }
            eff_frame = dict(inherited["frame"]) if inherited["frame"] \
                else {k: shape.get(k) for k in FRAME_KEYS}
            eff_frame.update(local.get("frame") or {})
            eff_style = dict(inherited["style"])
            eff_style.update(local.get("style") or {})
            first_para = (shape.get("paragraphs") or [{}])[0]
            eff_align = local.get("alignment", inherited["alignment"]
                                  if inherited["alignment"] is not None
                                  else first_para.get("alignment", "left"))
            eff_fill = local["fill"] if "fill" in local else inherited["fill"]
            eff_line = local["line"] if "line" in local else inherited["line"]
        else:
            base = theme_default_style(theme, "body")
            if not local and shape.get("paragraphs") \
                    and shape.get("kind") in ("textbox", "shape"):
                first = shape["paragraphs"][0].get("style") or {}
                diffs = {}
                for key in TEXT_STYLE_KEYS:
                    if key in first and first[key] != base.get(key):
                        diffs[key] = first[key]
                if diffs:
                    local = normalize_local_overrides({"style": diffs})
            inherited = {"frame": None, "style": base,
                         "alignment": "left", "fill": None, "line": None}
            eff_frame = {k: shape.get(k) for k in FRAME_KEYS}
            eff_frame.update(local.get("frame") or {})
            eff_style = dict(base)
            eff_style.update(local.get("style") or {})
            first = (shape.get("paragraphs") or [{}])[0]
            eff_align = local.get("alignment", first.get("alignment", "left"))
            eff_fill = local["fill"] if "fill" in local else shape.get("fill")
            eff_line = local["line"] if "line" in local else shape.get("line")
        info = {
            "shapeId": shape_id, "slideId": slide_id,
            "kind": shape.get("kind"),
            "placeholderId": shape.get("placeholderId"),
            "placeholderType": shape.get("placeholderType"),
            "idx": shape.get("idx"),
            "orphan": bool(shape.get("orphan")),
            "themeId": theme.get("themeId"),
            "inherited": inherited,
            "localOverrides": copy.deepcopy(local),
            "effective": {
                "frame": eff_frame, "style": eff_style,
                "alignment": eff_align, "fill": eff_fill, "line": eff_line,
            },
        }
        return info, None

    def get_shape_style(self, shape_id):
        info, err = self._style_info(shape_id)
        if err is not None:
            return err
        return ok(sessionId=self.session_id, **info)

    def get_effective_style(self, shape_id):
        info, err = self._style_info(shape_id)
        if err is not None:
            return err
        return ok(sessionId=self.session_id, **info)

    def g04_capability_report(self):
        return g04_capability_report()

    def g04_unverified_external_report(self):
        return g04_unverified_external_report()

    # ---------------- G05 slideshow / audience / presenter view ----------------
    def _show_base_payload(self):
        if self.show is None or not self.show.get("active"):
            last = self._last_show_exit or {}
            origin = last.get("originSlideId")
            origin_idx = last.get("originIndex")
            return {
                "sessionId": self.session_id,
                "active": False, "mode": None, "view": None,
                "showId": None,
                "originSlideId": origin, "originIndex": origin_idx,
                "startSlideId": None, "startIndex": None,
                "currentSlideId": origin, "currentIndex": origin_idx,
                "slideNumber": (origin_idx + 1) if origin_idx is not None else None,
                "totalSlides": len(self.slides),
                "slideOrder": [sl.get("slideId") for sl in self.slides],
                "elapsedSeconds": 0,
                "restoredSlideId": origin, "restoredIndex": origin_idx,
            }
        s = self.show
        return {
            "sessionId": self.session_id,
            "active": True, "mode": s.get("mode"), "view": s.get("mode"),
            "showId": s.get("showId"),
            "originSlideId": s.get("originSlideId"),
            "originIndex": s.get("originIndex"),
            "startSlideId": s.get("startSlideId"),
            "startIndex": s.get("startIndex"),
            "currentSlideId": s.get("currentSlideId"),
            "currentIndex": s.get("currentIndex"),
            "slideNumber": s.get("currentIndex") + 1,
            "totalSlides": s.get("totalSlides"),
            "slideOrder": list(s.get("slideOrder") or []),
            "elapsedSeconds": s.get("elapsedSeconds", 0),
            "restoredSlideId": None, "restoredIndex": None,
        }

    def _show_ok(self, no_change=False):
        payload = self._show_base_payload()
        session_id = payload.pop("sessionId")
        if no_change:
            payload["noChange"] = True
        return ok(sessionId=session_id, **payload)

    def _require_show(self):
        if self.show is None or not self.show.get("active"):
            return None, self._err("invalid_request",
                                   "no active slideshow",
                                   reason="show_not_active")
        return self.show, None

    def _audience_slide_payload(self, slide, index, total):
        shapes = []
        for i, shape in enumerate(slide.get("shapes") or []):
            pub = self._public_shape(shape, z_index=i + 1)
            if shape.get("kind") == "group":
                pub["children"] = [
                    self._public_shape(ch, child_index=ci)
                    for ci, ch in enumerate(shape.get("children") or [])
                ]
            shapes.append(pub)
        theme = self._active_theme_for_slide(slide.get("slideId"))
        return {
            "slideId": slide.get("slideId"),
            "index": index,
            "slideNumber": index + 1,
            "totalSlides": total,
            "layoutId": slide.get("layoutId"),
            "masterId": slide.get("masterId"),
            "slideWidth": int(self.slide_width),
            "slideHeight": int(self.slide_height),
            "themeId": theme.get("themeId"),
            "shapes": shapes,
        }

    def start_show(self, from_slide_id=None):
        if self.show is not None and self.show.get("active"):
            return self._err("invalid_request",
                             "a slideshow is already active",
                             reason="show_already_active",
                             details={"showId": self.show.get("showId")})
        if not self.slides:
            return self._err("validation_failed",
                             "cannot start a slideshow with no slides",
                             reason="show_no_slides")
        if from_slide_id is None:
            if self.selection_slide_id and self._find_slide(self.selection_slide_id)[1] is not None:
                origin_id = self.selection_slide_id
            else:
                origin_id = self.slides[0].get("slideId")
        else:
            if not isinstance(from_slide_id, str) or not from_slide_id:
                return self._err("validation_failed",
                                 "from_slide_id must be a non-empty slide id",
                                 reason="invalid_show_start",
                                 details={"fromSlideId": from_slide_id})
            origin_id = from_slide_id
        origin_index = None
        for i, slide in enumerate(self.slides):
            if slide.get("slideId") == origin_id:
                origin_index = i
                break
        if origin_index is None:
            return self._err("not_found", "slide %r not found" % (origin_id,),
                             reason="slide_not_found",
                             details={"slideId": origin_id})
        order = [sl.get("slideId") for sl in self.slides]
        self.show_seq += 1
        show_id = "show%d" % self.show_seq
        self.show = {
            "active": True,
            "showId": show_id,
            "mode": "audience",
            "originSlideId": origin_id,
            "originIndex": origin_index,
            "originSelection": list(self.selection),
            "originSelectionSlideId": self.selection_slide_id,
            "startSlideId": origin_id,
            "startIndex": origin_index,
            "slideOrder": list(order),
            "totalSlides": len(order),
            "currentSlideId": origin_id,
            "currentIndex": origin_index,
            "elapsedSeconds": 0,
        }
        self._last_show_exit = None
        return self._show_ok()

    def get_show_state(self):
        payload = self._show_base_payload()
        session_id = payload.pop("sessionId")
        return ok(sessionId=session_id, **payload)

    def get_show_view(self):
        if self.show is None or not self.show.get("active"):
            return ok(sessionId=self.session_id, active=False, mode=None,
                      view=None, showId=None, currentSlideId=None,
                      currentIndex=None)
        s = self.show
        return ok(sessionId=self.session_id, active=True, mode=s.get("mode"),
                  view=s.get("mode"), showId=s.get("showId"),
                  currentSlideId=s.get("currentSlideId"),
                  currentIndex=s.get("currentIndex"),
                  slideNumber=s.get("currentIndex") + 1,
                  totalSlides=s.get("totalSlides"))

    def show_next(self):
        _, err = self._require_show()
        if err is not None:
            return err
        s = self.show
        if s["currentIndex"] >= s["totalSlides"] - 1:
            return self._show_ok(no_change=True)
        s["currentIndex"] += 1
        s["currentSlideId"] = s["slideOrder"][s["currentIndex"]]
        return self._show_ok()

    def show_prev(self):
        _, err = self._require_show()
        if err is not None:
            return err
        s = self.show
        if s["currentIndex"] <= 0:
            return self._show_ok(no_change=True)
        s["currentIndex"] -= 1
        s["currentSlideId"] = s["slideOrder"][s["currentIndex"]]
        return self._show_ok()

    def show_goto(self, slide_id=None, index=None):
        _, err = self._require_show()
        if err is not None:
            return err
        s = self.show
        if slide_id is None and index is None:
            return self._err("validation_failed",
                             "show goto requires slide_id or index",
                             reason="invalid_show_target")
        if slide_id is not None and index is not None:
            return self._err("validation_failed",
                             "provide exactly one of slide_id or index",
                             reason="invalid_show_target")
        if slide_id is not None:
            if not isinstance(slide_id, str) or not slide_id:
                return self._err("validation_failed",
                                 "slide_id must be a non-empty string",
                                 reason="invalid_show_target",
                                 details={"slideId": slide_id})
            if slide_id not in s["slideOrder"]:
                if self._find_slide(slide_id)[1] is None:
                    return self._err("not_found",
                                     "slide %r not found" % (slide_id,),
                                     reason="slide_not_found",
                                     details={"slideId": slide_id})
                return self._err("validation_failed",
                                 "slide %r is not in the show order" % (slide_id,),
                                 reason="show_target_not_found",
                                 details={"slideId": slide_id})
            target = s["slideOrder"].index(slide_id)
        else:
            if not _design_is_int(index):
                return self._err("validation_failed",
                                 "show index must be an integer",
                                 reason="invalid_show_index",
                                 details={"index": index})
            if not (0 <= index < s["totalSlides"]):
                return self._err("validation_failed",
                                 "show index out of range",
                                 reason="show_index_out_of_range",
                                 details={"index": index,
                                          "totalSlides": s["totalSlides"]})
            target = index
        if target == s["currentIndex"]:
            return self._show_ok(no_change=True)
        s["currentIndex"] = target
        s["currentSlideId"] = s["slideOrder"][target]
        return self._show_ok()

    def show_first(self):
        return self.show_goto(index=0)

    def show_last(self):
        _, err = self._require_show()
        if err is not None:
            return err
        return self.show_goto(index=self.show["totalSlides"] - 1)

    def next_slide(self):
        return self.show_next()

    def prev_slide(self):
        return self.show_prev()

    def goto_slide(self, slide_id=None, index=None):
        return self.show_goto(slide_id=slide_id, index=index)

    def first_slide(self):
        return self.show_first()

    def last_slide(self):
        return self.show_last()

    def set_show_view(self, mode):
        _, err = self._require_show()
        if err is not None:
            return err
        try:
            view = normalize_show_view(mode)
        except ShowError as exc:
            return self._err(exc.code, str(exc), reason=exc.reason,
                             details=copy.deepcopy(exc.details))
        if self.show.get("mode") == view:
            return self._show_ok(no_change=True)
        self.show["mode"] = view
        return self._show_ok()

    def enter_presenter_view(self):
        return self.set_show_view("presenter")

    def switch_to_presenter(self):
        return self.set_show_view("presenter")

    def enter_audience_view(self):
        return self.set_show_view("audience")

    def switch_to_audience(self):
        return self.set_show_view("audience")

    def get_audience_view(self):
        s, err = self._require_show()
        if err is not None:
            return err
        idx = s["currentIndex"]
        slide_id = s["slideOrder"][idx]
        _, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "show slide %r not found" % (slide_id,),
                             reason="slide_not_found",
                             details={"slideId": slide_id})
        payload = self._audience_slide_payload(slide, idx, s["totalSlides"])
        return ok(sessionId=self.session_id, active=True, mode="audience",
                  view="audience", showId=s["showId"], **payload)

    def audience_view(self):
        return self.get_audience_view()

    def get_presenter_view(self):
        s, err = self._require_show()
        if err is not None:
            return err
        if s.get("mode") != "presenter":
            return self._err("invalid_request",
                             "presenter view is only available in presenter mode",
                             reason="show_not_presenter_view")
        idx = s["currentIndex"]
        slide_id = s["slideOrder"][idx]
        _, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "show slide %r not found" % (slide_id,),
                             reason="slide_not_found",
                             details={"slideId": slide_id})
        payload = self._audience_slide_payload(slide, idx, s["totalSlides"])
        notes = slide.get("notes") or {}
        notes_text = notes.get("text", "")
        next_payload = None
        if idx < s["totalSlides"] - 1:
            next_id = s["slideOrder"][idx + 1]
            _, next_slide = self._find_slide(next_id)
            if next_slide is not None:
                next_payload = {
                    "slideId": next_id,
                    "index": idx + 1,
                    "slideNumber": idx + 2,
                    "title": self._slide_title(next_slide),
                }
        return ok(
            sessionId=self.session_id, active=True, mode="presenter",
            view="presenter", showId=s["showId"], **payload,
            notesText=notes_text, notesId=notes.get("notesId"),
            nextSlide=next_payload,
            originSlideId=s["originSlideId"], originIndex=s["originIndex"],
            startSlideId=s["startSlideId"], startIndex=s["startIndex"],
            elapsedSeconds=s.get("elapsedSeconds", 0))

    def presenter_view(self):
        return self.get_presenter_view()

    def tick(self, seconds=1):
        _, err = self._require_show()
        if err is not None:
            return err
        try:
            delta = normalize_show_tick(seconds)
        except ShowError as exc:
            return self._err(exc.code, str(exc), reason=exc.reason,
                             details=copy.deepcopy(exc.details))
        self.show["elapsedSeconds"] = self.show.get("elapsedSeconds", 0) + delta
        return self._show_ok()

    def exit_show(self):
        s, err = self._require_show()
        if err is not None:
            return err
        self.selection = [sid for sid in (s.get("originSelection") or [])
                          if self._locate_shape(sid) is not None]
        self.selection_slide_id = s.get("originSelectionSlideId")
        if not self.selection:
            self.selection_slide_id = None
        self._last_show_exit = {
            "showId": s.get("showId"),
            "originSlideId": s.get("originSlideId"),
            "originIndex": s.get("originIndex"),
        }
        self.show = None
        payload = self._show_base_payload()
        session_id = payload.pop("sessionId")
        payload["exited"] = True
        payload["exitedShowId"] = self._last_show_exit.get("showId")
        payload["selection"] = list(self.selection)
        payload["selectionSlideId"] = self.selection_slide_id
        return ok(sessionId=session_id, **payload)

    def g05_capability_report(self):
        return g05_capability_report()

    def g05_unverified_external_report(self):
        return g05_unverified_external_report()

    # ---------------- G06 image crop / table structure ----------------
    def _g06_media_error(self, exc):
        return self._err(exc.code, str(exc), reason=exc.reason,
                         details=copy.deepcopy(exc.details))

    def _has_g06_shapes(self):
        for slide in self.slides:
            for shape in self._iter_all_shapes(slide):
                if shape.get("kind") in ("image", "table"):
                    return True
        return False

    def _shape_id_exists(self, shape_id):
        for slide in self.slides:
            for shape in self._iter_all_shapes(slide):
                if shape.get("shapeId") == shape_id:
                    return True
        return False

    def _table_target(self, shape_id):
        found = self._locate_shape(shape_id)
        if found is None:
            return None, self._err("not_found",
                                   "shape %r not found" % (shape_id,),
                                   reason="shape_not_found",
                                   details={"shapeId": shape_id})
        if found["shape"].get("kind") != "table":
            return None, self._err("validation_failed",
                                   "shape %r is not a table" % (shape_id,),
                                   reason="not_a_table",
                                   details={"shapeId": shape_id})
        return found, None

    def _image_target(self, shape_id):
        found = self._locate_shape(shape_id)
        if found is None:
            return None, self._err("not_found",
                                   "shape %r not found" % (shape_id,),
                                   reason="shape_not_found",
                                   details={"shapeId": shape_id})
        if found["shape"].get("kind") != "image":
            return None, self._err("validation_failed",
                                   "shape %r is not an image shape" % (shape_id,),
                                   reason="not_an_image",
                                   details={"shapeId": shape_id})
        return found, None

    def insert_image_shape(self, slide_id, png, x=0, y=0, width=1000000,
                           height=1000000, name=None, shape_id=None,
                           alt_text=None):
        _, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found",
                             details={"slideId": slide_id})
        try:
            self._validate_frame(x, y, width, height)
        except ValueError as exc:
            return self._err("validation_failed", str(exc),
                             reason="invalid_image_frame")
        try:
            png_bytes = decode_image_input(png)
            meta = validate_png(png_bytes)
            clean_name = normalize_image_name(name)
            clean_alt = normalize_alt_text(alt_text)
            sid_req = normalize_shape_id(shape_id)
        except MediaError as exc:
            return self._g06_media_error(exc)
        if sid_req is not None and self._shape_id_exists(sid_req):
            return self._err("validation_failed",
                             "shapeId %r already exists" % (sid_req,),
                             reason="duplicate_shape_id",
                             details={"shapeId": sid_req})

        def mutate():
            sid = sid_req or self._new_id("sh")
            if sid_req is not None:
                m = re.match(r"^sh(\d+)$", sid)
                if m:
                    self._id_seed["sh"] = max(self._id_seed.get("sh", 0),
                                              int(m.group(1)))
            shape = {
                "shapeId": sid, "kind": "image", "name": clean_name,
                "x": x, "y": y, "width": width, "height": height,
                "rotation": 0, "pngBase64": b64(png_bytes),
                "pngSha256": meta["sha256"], "mime": "image/png",
                "pixelWidth": meta["width"], "pixelHeight": meta["height"],
                "crop": full_crop(meta["width"], meta["height"]),
            }
            if clean_alt is not None:
                shape["altText"] = clean_alt
            slide["shapes"].append(shape)
            return {"slideId": slide_id, "shapeId": sid,
                    "image": image_info(shape, slide_id),
                    "shape": self._public_shape(shape,
                                                z_index=len(slide["shapes"]))}
        return self._perform_change("insert image shape", mutate)

    def set_image_crop(self, shape_id, left, top, right, bottom):
        found, err = self._image_target(shape_id)
        if err is not None:
            return err
        shape = found["shape"]
        try:
            crop = normalize_crop_rect({"left": left, "top": top,
                                        "right": right, "bottom": bottom},
                                       shape["pixelWidth"], shape["pixelHeight"])
        except MediaError as exc:
            return self._g06_media_error(exc)
        slide_id = found["slideId"]

        def mutate():
            shape["crop"] = copy.deepcopy(crop)
            return {"slideId": slide_id, "shapeId": shape_id,
                    "image": image_info(shape, slide_id)}
        return self._perform_change("set image crop", mutate)

    def reset_image_crop(self, shape_id):
        found, err = self._image_target(shape_id)
        if err is not None:
            return err
        shape = found["shape"]
        slide_id = found["slideId"]
        crop = full_crop(shape["pixelWidth"], shape["pixelHeight"])

        def mutate():
            shape["crop"] = copy.deepcopy(crop)
            return {"slideId": slide_id, "shapeId": shape_id,
                    "image": image_info(shape, slide_id)}
        return self._perform_change("reset image crop", mutate)

    def get_image_info(self, shape_id):
        found, err = self._image_target(shape_id)
        if err is not None:
            return err
        return ok(sessionId=self.session_id,
                  **image_info(found["shape"], found["slideId"]))

    def list_images(self, slide_id=None):
        if slide_id is not None:
            _, slide = self._find_slide(slide_id)
            if slide is None:
                return self._err("not_found", "slide %r not found" % (slide_id,),
                                 reason="slide_not_found",
                                 details={"slideId": slide_id})
        out = []
        for slide in self.slides:
            if slide_id is not None and slide.get("slideId") != slide_id:
                continue
            for shape in self._iter_all_shapes(slide):
                if shape.get("kind") == "image":
                    out.append(image_info(shape, slide.get("slideId")))
        return ok(sessionId=self.session_id, images=out, count=len(out))

    def insert_table_shape(self, slide_id, rows, cols, x=0, y=0,
                           width=1000000, height=1000000, data=None,
                           name=None, shape_id=None, col_widths=None,
                           row_heights=None):
        _, slide = self._find_slide(slide_id)
        if slide is None:
            return self._err("not_found", "slide %r not found" % (slide_id,),
                             reason="slide_not_found",
                             details={"slideId": slide_id})
        try:
            rows, cols = normalize_rows_cols(rows, cols)
        except MediaError as exc:
            return self._g06_media_error(exc)
        try:
            self._validate_frame(x, y, width, height)
        except ValueError as exc:
            return self._err("validation_failed", str(exc),
                             reason="invalid_table_frame")
        if width < cols or height < rows:
            return self._err("validation_failed",
                             "table frame must be at least cols x rows",
                             reason="invalid_table_frame",
                             details={"width": width, "height": height,
                                      "rows": rows, "cols": cols})
        try:
            cells = normalize_table_data(data, rows, cols)
            cw = normalize_table_weights(col_widths, cols, "colWidths")
            rh = normalize_table_weights(row_heights, rows, "rowHeights")
            clean_name = normalize_table_name(name)
            sid_req = normalize_shape_id(shape_id)
        except MediaError as exc:
            return self._g06_media_error(exc)
        if sid_req is not None and self._shape_id_exists(sid_req):
            return self._err("validation_failed",
                             "shapeId %r already exists" % (sid_req,),
                             reason="duplicate_shape_id",
                             details={"shapeId": sid_req})

        def mutate():
            sid = sid_req or self._new_id("sh")
            if sid_req is not None:
                m = re.match(r"^sh(\d+)$", sid)
                if m:
                    self._id_seed["sh"] = max(self._id_seed.get("sh", 0),
                                              int(m.group(1)))
            shape = {
                "shapeId": sid, "kind": "table", "name": clean_name,
                "x": x, "y": y, "width": width, "height": height,
                "rotation": 0, "rows": rows, "cols": cols,
                "cells": copy.deepcopy(cells),
                "colWidths": list(cw), "rowHeights": list(rh),
            }
            slide["shapes"].append(shape)
            return {"slideId": slide_id, "shapeId": sid,
                    "table": table_info(shape, slide_id),
                    "shape": self._public_shape(shape,
                                                z_index=len(slide["shapes"]))}
        return self._perform_change("insert table shape", mutate)

    def insert_table_row(self, shape_id, index, data=None):
        found, err = self._table_target(shape_id)
        if err is not None:
            return err
        shape = found["shape"]
        if shape["rows"] >= MAX_TABLE_ROWS:
            return self._err("validation_failed",
                             "cannot insert beyond %d table rows" % MAX_TABLE_ROWS,
                             reason="invalid_table_dimensions",
                             details={"rows": shape["rows"], "maxRows": MAX_TABLE_ROWS})
        try:
            normalize_insert_index(index, shape["rows"], "row")
        except MediaError as exc:
            return self._g06_media_error(exc)
        if data is not None:
            try:
                row_cells = normalize_table_data([data], 1, shape["cols"])[0]
            except MediaError as exc:
                return self._g06_media_error(exc)
        else:
            row_cells = [default_cell() for _ in range(shape["cols"])]
        slide_id = found["slideId"]

        def mutate():
            shape["cells"].insert(index, copy.deepcopy(row_cells))
            shape["rowHeights"].insert(index, 1)
            shape["rows"] = shape["rows"] + 1
            return {"slideId": slide_id, "shapeId": shape_id, "index": index,
                    "table": table_info(shape, slide_id)}
        return self._perform_change("insert table row", mutate)

    def delete_table_row(self, shape_id, index):
        found, err = self._table_target(shape_id)
        if err is not None:
            return err
        shape = found["shape"]
        if shape["rows"] <= 1:
            return self._err("validation_failed",
                             "cannot delete the last table row",
                             reason="invalid_table_dimensions",
                             details={"rows": shape["rows"]})
        try:
            normalize_delete_index(index, shape["rows"], "row")
        except MediaError as exc:
            return self._g06_media_error(exc)
        slide_id = found["slideId"]

        def mutate():
            removed = shape["cells"].pop(index)
            height = shape["rowHeights"].pop(index)
            shape["rows"] = shape["rows"] - 1
            return {"slideId": slide_id, "shapeId": shape_id, "index": index,
                    "removed": {"cells": copy.deepcopy(removed),
                                "height": height},
                    "table": table_info(shape, slide_id)}
        return self._perform_change("delete table row", mutate)

    def insert_table_column(self, shape_id, index, data=None):
        found, err = self._table_target(shape_id)
        if err is not None:
            return err
        shape = found["shape"]
        if shape["cols"] >= MAX_TABLE_COLS:
            return self._err("validation_failed",
                             "cannot insert beyond %d table columns" % MAX_TABLE_COLS,
                             reason="invalid_table_dimensions",
                             details={"cols": shape["cols"], "maxCols": MAX_TABLE_COLS})
        try:
            normalize_insert_index(index, shape["cols"], "col")
        except MediaError as exc:
            return self._g06_media_error(exc)
        if data is not None:
            if not isinstance(data, list) or len(data) != shape["rows"]:
                return self._err("validation_failed",
                                 "column data must be a list of %d cells" % shape["rows"],
                                 reason="invalid_table_data",
                                 details={"expectedRows": shape["rows"]})
            try:
                col_cells = [normalize_cell_spec(cell) for cell in data]
            except MediaError as exc:
                return self._g06_media_error(exc)
        else:
            col_cells = [default_cell() for _ in range(shape["rows"])]
        slide_id = found["slideId"]

        def mutate():
            for r, cell in enumerate(col_cells):
                shape["cells"][r].insert(index, copy.deepcopy(cell))
            shape["colWidths"].insert(index, 1)
            shape["cols"] = shape["cols"] + 1
            return {"slideId": slide_id, "shapeId": shape_id, "index": index,
                    "table": table_info(shape, slide_id)}
        return self._perform_change("insert table column", mutate)

    def delete_table_column(self, shape_id, index):
        found, err = self._table_target(shape_id)
        if err is not None:
            return err
        shape = found["shape"]
        if shape["cols"] <= 1:
            return self._err("validation_failed",
                             "cannot delete the last table column",
                             reason="invalid_table_dimensions",
                             details={"cols": shape["cols"]})
        try:
            normalize_delete_index(index, shape["cols"], "col")
        except MediaError as exc:
            return self._g06_media_error(exc)
        slide_id = found["slideId"]

        def mutate():
            removed = [row.pop(index) for row in shape["cells"]]
            width = shape["colWidths"].pop(index)
            shape["cols"] = shape["cols"] - 1
            return {"slideId": slide_id, "shapeId": shape_id, "index": index,
                    "removed": {"cells": copy.deepcopy(removed),
                                "width": width},
                    "table": table_info(shape, slide_id)}
        return self._perform_change("delete table column", mutate)

    def set_table_cell(self, shape_id, row, col, text=None, style=None,
                       alignment=None):
        found, err = self._table_target(shape_id)
        if err is not None:
            return err
        shape = found["shape"]
        try:
            normalize_delete_index(row, shape["rows"], "row")
            normalize_delete_index(col, shape["cols"], "col")
        except MediaError as exc:
            return self._g06_media_error(exc)
        if text is None and style is None and alignment is None:
            return self._err("validation_failed",
                             "set_table_cell requires text, style or alignment",
                             reason="empty_cell_update")
        spec = {}
        if text is not None:
            spec["text"] = text
        if style is not None:
            spec["style"] = style
        if alignment is not None:
            spec["alignment"] = alignment
        try:
            new_cell = normalize_cell_spec(spec, shape["cells"][row][col])
        except MediaError as exc:
            return self._g06_media_error(exc)
        slide_id = found["slideId"]

        def mutate():
            shape["cells"][row][col] = copy.deepcopy(new_cell)
            return {"slideId": slide_id, "shapeId": shape_id,
                    "row": row, "col": col,
                    "cell": copy.deepcopy(new_cell),
                    "table": table_info(shape, slide_id)}
        return self._perform_change("set table cell", mutate)

    def get_table_info(self, shape_id):
        found, err = self._table_target(shape_id)
        if err is not None:
            return err
        return ok(sessionId=self.session_id,
                  **table_info(found["shape"], found["slideId"]))

    def list_tables(self, slide_id=None):
        if slide_id is not None:
            _, slide = self._find_slide(slide_id)
            if slide is None:
                return self._err("not_found", "slide %r not found" % (slide_id,),
                                 reason="slide_not_found",
                                 details={"slideId": slide_id})
        out = []
        for slide in self.slides:
            if slide_id is not None and slide.get("slideId") != slide_id:
                continue
            for shape in self._iter_all_shapes(slide):
                if shape.get("kind") == "table":
                    out.append(table_info(shape, slide.get("slideId")))
        return ok(sessionId=self.session_id, tables=out, count=len(out))

    def g06_capability_report(self):
        return g06_capability_report()

    def g06_unverified_external_report(self):
        return g06_unverified_external_report()

    # ---------------- snapshots / reopen ----------------
    def to_snapshot(self):
        snap = {
            "schema": PRESENTATION_SCHEMA,
            "sessionId": self.session_id,
            "presentationId": self.presentation_id,
            "title": self.title,
            "slideWidth": self.slide_width,
            "slideHeight": self.slide_height,
            "version": self.presentation_version,
            "masters": copy.deepcopy(self.masters),
            "layouts": copy.deepcopy(self.layouts),
            "slides": copy.deepcopy(self.slides),
            "sources": copy.deepcopy(self.sources),
            "sourceHistory": copy.deepcopy(self.source_history),
            "idSeed": copy.deepcopy(self._id_seed),
            "selection": list(self.selection),
            "selectionSlideId": self.selection_slide_id,
        }
        if self.g04 is not None:
            snap["design"] = copy.deepcopy(self.g04)
        return snap

    def snapshot_json(self):
        return json.dumps(self.to_snapshot(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    def export_snapshot(self):
        if self._has_g06_shapes():
            raise ValueError(
                "G06 image/table shapes cannot be exported: the unchanged "
                "PPTX adapter has no native crop/table support (explicit "
                "export rejection, no silent data loss)")
        snap = self.to_snapshot()
        snap.pop("sessionId", None)
        snap.pop("selection", None)
        snap.pop("selectionSlideId", None)
        return snap

    @classmethod
    def from_snapshot(cls, data, session_id=None):
        if not isinstance(data, dict) or data.get("schema") != PRESENTATION_SCHEMA:
            raise ValueError("invalid slides snapshot schema")
        slides_data = data.get("slides")
        if not isinstance(slides_data, list):
            raise ValueError("slides snapshot missing slides list")
        sess = cls(session_id=session_id or data.get("sessionId") or "slides-session",
                   presentation_id=data.get("presentationId") or "pres-s1",
                   title=data.get("title") or "",
                   slide_width=int(data.get("slideWidth", DEFAULT_SLIDE_WIDTH)),
                   slide_height=int(data.get("slideHeight", DEFAULT_SLIDE_HEIGHT)),
                   initial_slides=0)
        if isinstance(data.get("masters"), list) and data["masters"]:
            sess.masters = copy.deepcopy(data["masters"])
        if isinstance(data.get("layouts"), list) and data["layouts"]:
            sess.layouts = copy.deepcopy(data["layouts"])
        sess.slides = copy.deepcopy(slides_data)
        try:
            validate_g06_snapshot(sess.slides)
        except ValueError as exc:
            raise ValueError("invalid G06 shape snapshot: %s" % exc)
        if "design" in data:
            try:
                validate_g04_snapshot(data.get("design"), sess.masters,
                                      sess.layouts, sess.slides)
            except ValueError as exc:
                raise ValueError("invalid G04 design snapshot: %s" % exc)
            sess.g04 = copy.deepcopy(data.get("design"))
        else:
            sess.g04 = None
        sess.sources = copy.deepcopy(data.get("sources") or {})
        sess.source_history = copy.deepcopy(data.get("sourceHistory") or {})
        raw_version = data.get("version") or "r1"
        sess.presentation_version = raw_version
        version_seq = 1
        if isinstance(raw_version, str) and raw_version.startswith("r") \
                and raw_version[1:].isdigit():
            version_seq = max(1, int(raw_version[1:]))
        sess.version_counter = version_seq
        if isinstance(data.get("idSeed"), dict):
            for key in sess._id_seed:
                try:
                    sess._id_seed[key] = max(sess._id_seed.get(key, 0),
                                             int(data["idSeed"].get(key, 0)))
                except (TypeError, ValueError):
                    pass
        sess._seed_counters_from_content()
        selection = data.get("selection") or []
        sel_slide = data.get("selectionSlideId")
        if isinstance(selection, list) and sel_slide:
            _, slide = sess._find_slide(sel_slide)
            if slide is not None:
                top_ids = [s["shapeId"] for s in slide["shapes"]]
                sess.selection = [sid for sid in selection if sid in top_ids]
                sess.selection_slide_id = sel_slide if sess.selection else None
        return sess

    def _seed_counters_from_content(self):
        pat = re.compile(r"^(sh|s|grp|ph|para|n)(\d+)$")

        def scan(text):
            if not isinstance(text, str):
                return
            m = pat.match(text)
            if m:
                key = m.group(1)
                self._id_seed[key] = max(self._id_seed.get(key, 0), int(m.group(2)))
        for slide in self.slides:
            scan(slide.get("slideId"))
            scan((slide.get("notes") or {}).get("notesId"))
            for shape in slide.get("shapes") or []:
                stack = [shape]
                while stack:
                    sh = stack.pop()
                    scan(sh.get("shapeId"))
                    scan(sh.get("groupId"))
                    scan(sh.get("placeholderId"))
                    for para in sh.get("paragraphs") or []:
                        scan(para.get("paragraphId"))
                    stack.extend(sh.get("children") or [])

    # ---------------- STORE-01 hooks ----------------
    @classmethod
    def open_from_store(cls, store, asset_id, session_id=None, title=None):
        opened = store.open_session(asset_id, read_only=False, title=title)
        if not opened.get("ok"):
            raise SlidesStoreError(opened)
        try:
            snap = json.loads(opened["draftText"])
            sess = cls.from_snapshot(snap, session_id=session_id)
        except Exception as exc:
            raise SlidesStoreError(error_response(
                "validation_failed", "stored slides content is invalid: %s" % exc,
                reason="invalid_stored_slides"))
        sess.store = store
        sess.store_session_id = opened["sessionId"]
        sess.store_base_rev = opened["baseRev"]
        sess.store_asset_id = asset_id
        sess._last_persisted_text = opened["draftText"]
        return sess

    @classmethod
    def resume_from_store(cls, store, store_session_id, session_id=None):
        info = store.session_info(store_session_id)
        if not info.get("ok"):
            raise SlidesStoreError(info)
        if info.get("disposed"):
            raise SlidesStoreError(error_response("session_disposed",
                                                  "stored slides session is disposed",
                                                  reason="session_disposed",
                                                  actions=("reconnect",)))
        try:
            snap = json.loads(info["draftText"])
            sess = cls.from_snapshot(snap, session_id=session_id)
        except Exception as exc:
            raise SlidesStoreError(error_response(
                "validation_failed", "stored slides draft is invalid: %s" % exc,
                reason="invalid_stored_slides"))
        sess.store = store
        sess.store_session_id = store_session_id
        sess.store_base_rev = info["baseRev"]
        sess.store_asset_id = info.get("assetId")
        sess._last_persisted_text = info["draftText"]
        return sess

    def persist_draft(self, command_id=None, actor="user"):
        if self.store is None or self.store_session_id is None:
            return self._err("invalid_request", "slides session is not attached to a store",
                             reason="no_store")
        text = self.snapshot_json()
        cmd = command_id or "slides-draft-%d-%d" % (len(self.undo_stack), self.version_counter)
        res = self.store.apply_edit(self.store_session_id, self.store_base_rev, cmd,
                                    {"op": "setText", "text": text}, actor=actor)
        if res.get("ok"):
            self._last_persisted_text = text
            self.store_last_draft = res
        return res

    def commit_to_store(self, idempotency_key, actor="user"):
        if self.store is None or self.store_session_id is None:
            return self._err("invalid_request", "slides session is not attached to a store",
                             reason="no_store")
        text = self.snapshot_json()
        cached = self._commit_receipts.get(idempotency_key)
        if cached is not None:
            if cached["text"] != text:
                return self._err("idempotency_conflict",
                                 "idempotencyKey reused with different slides content",
                                 reason="idempotency_conflict")
            replay = copy.deepcopy(cached["receipt"])
            replay["idempotentReplay"] = True
            return replay
        if text != self._last_persisted_text:
            draft = self.persist_draft(
                command_id="slides-draft-before-%s-%d" % (idempotency_key, self.version_counter),
                actor=actor)
            if not draft.get("ok"):
                return draft
        receipt = self.store.commit_session(self.store_session_id, self.store_base_rev,
                                            idempotency_key, actor=actor)
        if receipt.get("ok"):
            self.store_base_rev = receipt["committedRevision"]
            self.store_last_commit = receipt
            self._last_persisted_text = text
            self._commit_receipts[idempotency_key] = {"text": text,
                                                      "receipt": copy.deepcopy(receipt)}
        return receipt
