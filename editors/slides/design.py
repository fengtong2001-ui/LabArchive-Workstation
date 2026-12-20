"""G04 headless slides design model: themes, masters, layouts, placeholder
definitions and local-override validation helpers.

Pure Python 3.9 stdlib only (copy/re); no filesystem, GUI, Office, network or
third-party dependencies.  Session integration lives in ``session.py``.
"""
from __future__ import annotations

import copy
import re

DESIGN_SCHEMA = "slides.design.v1"
DEFAULT_THEME_ID = "theme1"
PLACEHOLDER_TYPES = ("title", "body", "picture")
PARA_ALIGN = ("left", "center", "right", "justify")
TEXT_STYLE_KEYS = ("fontSize", "bold", "italic", "color", "fontFamily")
OVERRIDE_KEYS = ("frame", "style", "alignment", "fill", "line")
FRAME_KEYS = ("x", "y", "width", "height")
REQUIRED_COLOR_KEYS = ("background1", "text1", "accent1", "accent2")
OPTIONAL_COLOR_KEYS = ("background2", "text2", "accent3", "accent4", "accent5",
                       "accent6")
FONT_KEYS = ("heading", "body")
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{0,63}$")
COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
MAX_EMU = 100000000


class DesignError(ValueError):
    """Validation error mapped to a PACT 1.0.0 ErrorResponse by the session."""

    def __init__(self, reason, message=None, details=None,
                 code="validation_failed"):
        self.code = code
        self.reason = reason
        self.details = details if isinstance(details, dict) else {}
        super().__init__(message or reason)


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def normalize_color(value, reason="invalid_theme_color", field="color"):
    if not isinstance(value, str) or not COLOR_RE.match(value):
        raise DesignError(reason, "%s must be #RRGGBB" % field,
                          {field: value})
    return value.upper()


def normalize_id(value, reason, field):
    if not isinstance(value, str) or not ID_RE.match(value):
        raise DesignError(reason, "%s must be a stable identifier" % field,
                          {field: value})
    return value


def normalize_theme(theme):
    if not isinstance(theme, dict):
        raise DesignError("invalid_theme", "theme must be an object")
    allowed = {"themeId", "name", "colors", "fonts"}
    missing = sorted(allowed - set(theme))
    extra = sorted(set(theme) - allowed)
    if missing or extra:
        raise DesignError("invalid_theme", "theme has missing/unknown keys",
                          {"missing": missing, "unknown": extra})
    theme_id = normalize_id(theme.get("themeId"), "invalid_theme_id", "themeId")
    name = theme.get("name")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
        raise DesignError("invalid_theme_name",
                          "theme name must be a non-empty string up to 100 chars",
                          {"name": name})
    colors_in = theme.get("colors")
    if not isinstance(colors_in, dict):
        raise DesignError("invalid_theme_colors", "theme colors must be an object")
    allowed_colors = set(REQUIRED_COLOR_KEYS) | set(OPTIONAL_COLOR_KEYS)
    unknown_colors = sorted(set(colors_in) - allowed_colors)
    missing_colors = sorted(set(REQUIRED_COLOR_KEYS) - set(colors_in))
    if unknown_colors or missing_colors:
        raise DesignError("invalid_theme_colors",
                          "theme colors missing/unknown keys",
                          {"missing": missing_colors, "unknown": unknown_colors})
    colors = {}
    for key in REQUIRED_COLOR_KEYS + OPTIONAL_COLOR_KEYS:
        if key in colors_in:
            colors[key] = normalize_color(colors_in[key],
                                          "invalid_theme_color", key)
    fonts_in = theme.get("fonts")
    if not isinstance(fonts_in, dict):
        raise DesignError("invalid_theme_fonts", "theme fonts must be an object")
    if set(fonts_in) != set(FONT_KEYS):
        raise DesignError("invalid_theme_fonts",
                          "theme fonts must contain heading and body",
                          {"keys": sorted(fonts_in)})
    fonts = {}
    for key in FONT_KEYS:
        value = fonts_in.get(key)
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > 120:
            raise DesignError("invalid_theme_font",
                              "theme font must be a non-empty string up to 120 chars",
                              {key: value})
        fonts[key] = value.strip()
    return {"themeId": theme_id, "name": name.strip(), "colors": colors,
            "fonts": fonts}


BUILTIN_THEMES = [
    normalize_theme({
        "themeId": "theme1", "name": "实验档案",
        "colors": {"background1": "#FFFFFF", "text1": "#202733",
                   "accent1": "#195BBD", "accent2": "#D9534F"},
        "fonts": {"heading": "Aptos Display", "body": "Aptos"},
    }),
    normalize_theme({
        "themeId": "theme2", "name": "高对比",
        "colors": {"background1": "#111827", "text1": "#F9FAFB",
                   "accent1": "#38BDF8", "accent2": "#FBBF24"},
        "fonts": {"heading": "PingFang SC Semibold", "body": "PingFang SC"},
    }),
]
BUILTIN_THEME_IDS = tuple(t["themeId"] for t in BUILTIN_THEMES)


def theme_default_style(theme, placeholder_type):
    theme = theme if isinstance(theme, dict) else BUILTIN_THEMES[0]
    is_title = placeholder_type == "title"
    fonts = theme.get("fonts") or {}
    colors = theme.get("colors") or {}
    return {
        "fontSize": 32.0 if is_title else 18.0,
        "bold": bool(is_title),
        "italic": False,
        "color": colors.get("text1", "#202733"),
        "fontFamily": fonts.get("heading" if is_title else "body",
                                "Aptos Display" if is_title else "Aptos"),
    }


def effective_placeholder_style(theme, pdef):
    """Theme-derived effective base style for a placeholder definition.

    Theme colors/fontFamily are inherited unless a shape local override wins;
    layout/master definitions contribute fontSize/bold/italic defaults.
    """
    pdef = pdef or {}
    base = theme_default_style(theme, pdef.get("placeholderType", "body"))
    pstyle = pdef.get("style") or {}
    for key in ("fontSize", "bold", "italic"):
        if key in pstyle:
            base[key] = pstyle[key]
    return normalize_text_style(base, None, False, "invalid_placeholder_style")


def effective_alignment(pdef):
    value = (pdef or {}).get("alignment", "left")
    return value if value in PARA_ALIGN else "left"


def normalize_text_style(style, base=None, partial=False,
                         reason="invalid_style"):
    if style is None:
        style = {}
    if not isinstance(style, dict):
        raise DesignError(reason, "style must be an object")
    current = copy.deepcopy(base if base is not None else {})
    for key, value in style.items():
        if key not in TEXT_STYLE_KEYS:
            raise DesignError(reason, "unknown style key %r" % (key,),
                              {"key": key})
        if key == "fontSize":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise DesignError(reason, "fontSize must be a number")
            value = float(value)
            if not (1.0 <= value <= 400.0):
                raise DesignError(reason, "fontSize must be 1..400",
                                  {"fontSize": value})
        elif key in ("bold", "italic"):
            if not isinstance(value, bool):
                raise DesignError(reason, "%s must be boolean" % key)
        elif key == "color":
            value = normalize_color(value, reason, "color")
        elif key == "fontFamily":
            if not isinstance(value, str) or not value.strip() or len(value.strip()) > 120:
                raise DesignError(reason,
                                  "fontFamily must be a non-empty string up to 120 chars")
            value = value.strip()
        current[key] = value
    if partial:
        return current
    result = {"fontSize": 18.0, "bold": False, "italic": False,
              "color": "#202733", "fontFamily": "Aptos"}
    result.update(current)
    return result


def normalize_placeholder_def(defn, kind, used_ids=None, used_idx=None):
    if not isinstance(defn, dict):
        raise DesignError("invalid_placeholder_def",
                          "placeholder definition must be an object")
    allowed = {"placeholderId", "placeholderType", "idx", "x", "y",
               "width", "height", "style", "name", "alignment"}
    extra = sorted(set(defn) - allowed)
    if extra:
        raise DesignError("invalid_placeholder_def",
                          "unknown placeholder definition keys",
                          {"unknown": extra})
    if kind not in ("master", "layout"):
        raise DesignError("invalid_placeholder_def", "invalid definition kind")
    pid = defn.get("placeholderId")
    if not isinstance(pid, str) or not ID_RE.match(pid):
        raise DesignError("invalid_placeholder_id",
                          "placeholderId must be a stable identifier",
                          {"placeholderId": pid})
    if used_ids is not None:
        if pid in used_ids:
            raise DesignError("duplicate_placeholder_id",
                              "duplicate placeholderId %r" % (pid,),
                              {"placeholderId": pid})
        used_ids.add(pid)
    ptype = defn.get("placeholderType")
    if ptype not in PLACEHOLDER_TYPES:
        raise DesignError("invalid_placeholder_type",
                          "unsupported placeholderType %r" % (ptype,),
                          {"placeholderType": ptype})
    idx = defn.get("idx")
    if not is_int(idx) or not (1 <= idx <= 1000):
        raise DesignError("invalid_placeholder_idx",
                          "idx must be a positive integer", {"idx": idx})
    if used_idx is not None:
        if idx in used_idx:
            raise DesignError("duplicate_placeholder_idx",
                              "duplicate placeholder idx %r" % (idx,),
                              {"idx": idx})
        used_idx.add(idx)
    for key in FRAME_KEYS:
        if key not in defn:
            raise DesignError("invalid_placeholder_frame",
                              "placeholder definition missing %s" % key)
    x, y, width, height = (defn.get("x"), defn.get("y"),
                           defn.get("width"), defn.get("height"))
    if not all(is_int(v) for v in (x, y, width, height)):
        raise DesignError("invalid_placeholder_frame",
                          "placeholder frame values must be integers")
    if x < 0 or y < 0 or width <= 0 or height <= 0 \
            or width > MAX_EMU or height > MAX_EMU:
        raise DesignError("invalid_placeholder_frame",
                          "placeholder frame out of range",
                          {"x": x, "y": y, "width": width, "height": height})
    base = {"fontSize": 32.0 if ptype == "title" else 18.0,
            "bold": ptype == "title", "italic": False,
            "color": "#202733", "fontFamily": "Aptos"}
    style = normalize_text_style(defn.get("style"), base, False,
                                 "invalid_placeholder_style")
    alignment = defn.get("alignment", "left")
    if alignment not in PARA_ALIGN:
        raise DesignError("invalid_placeholder_alignment",
                          "invalid placeholder alignment %r" % (alignment,),
                          {"alignment": alignment})
    out = {"placeholderId": pid, "placeholderType": ptype, "idx": idx,
           "x": x, "y": y, "width": width, "height": height, "style": style}
    if "name" in defn:
        name = defn.get("name")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
            raise DesignError("invalid_placeholder_def",
                              "placeholder name must be a non-empty string up to 100 chars")
        out["name"] = name.strip()
    if "alignment" in defn:
        out["alignment"] = alignment
    return out


def normalize_placeholder_list(defs, kind, existing_ids=None,
                               existing_idx=None):
    if not isinstance(defs, list):
        raise DesignError("invalid_placeholder_defs",
                          "placeholder definitions must be a list")
    used_ids = set(existing_ids or ())
    used_idx = set(existing_idx or ())
    out = []
    for defn in defs:
        out.append(normalize_placeholder_def(defn, kind, used_ids, used_idx))
    return out


def normalize_local_overrides(overrides):
    if overrides is None:
        return {}
    if not isinstance(overrides, dict):
        raise DesignError("invalid_local_override",
                          "localOverrides must be an object")
    extra = sorted(set(overrides) - set(OVERRIDE_KEYS))
    if extra:
        raise DesignError("invalid_local_override",
                          "unknown local override keys", {"unknown": extra})
    out = {}
    if "frame" in overrides:
        frame = overrides["frame"]
        if not isinstance(frame, dict) or not frame:
            raise DesignError("invalid_local_override_frame",
                              "frame override must be a non-empty object")
        bad = sorted(set(frame) - set(FRAME_KEYS))
        if bad:
            raise DesignError("invalid_local_override_frame",
                              "unknown frame override keys", {"unknown": bad})
        clean = {}
        for key in FRAME_KEYS:
            if key in frame:
                value = frame[key]
                if not is_int(value):
                    raise DesignError("invalid_local_override_frame",
                                      "%s must be an integer" % key)
                if key in ("x", "y") and value < 0:
                    raise DesignError("invalid_local_override_frame",
                                      "%s must be non-negative" % key)
                if key in ("width", "height") and (value <= 0 or value > MAX_EMU):
                    raise DesignError("invalid_local_override_frame",
                                      "%s must be positive and in range" % key)
                clean[key] = value
        if clean:
            out["frame"] = clean
    if "style" in overrides:
        style = overrides["style"]
        if not isinstance(style, dict) or not style:
            raise DesignError("invalid_local_override_style",
                              "style override must be a non-empty object")
        clean_style = normalize_text_style(style, None, True,
                                           "invalid_local_override_style")
        if not clean_style:
            raise DesignError("invalid_local_override_style",
                              "style override must be non-empty")
        out["style"] = clean_style
    if "alignment" in overrides:
        alignment = overrides["alignment"]
        if alignment not in PARA_ALIGN:
            raise DesignError("invalid_local_override_alignment",
                              "invalid alignment %r" % (alignment,))
        out["alignment"] = alignment
    for key in ("fill", "line"):
        if key in overrides:
            value = overrides[key]
            if value is None:
                out[key] = None
            else:
                out[key] = normalize_color(value, "invalid_local_override_color",
                                           key)
    return out


def validate_placeholder_matches_slide(shape, layout):
    ptype = shape.get("placeholderType")
    idx = shape.get("idx")
    for pdef in (layout or {}).get("placeholders") or []:
        if pdef.get("placeholderType") == ptype and pdef.get("idx") == idx:
            return pdef
    return None


def _validate_placeholder_def_snapshot(defn, kind, seen_ids, seen_idx):
    if not isinstance(defn, dict):
        raise ValueError("placeholder definition must be an object")
    try:
        allowed = {"placeholderId", "placeholderType", "idx", "x", "y",
                   "width", "height", "style", "name", "alignment"}
        if set(defn) - allowed:
            raise ValueError("unknown placeholder definition key")
        normalize_placeholder_def(defn, kind, seen_ids, seen_idx)
    except DesignError as exc:
        raise ValueError(str(exc))


def _validate_shape_g04(shape, slide, layout, used_ph_ids, seen_shape_ids):
    if not isinstance(shape, dict):
        raise ValueError("shape must be an object")
    sid = shape.get("shapeId")
    if not isinstance(sid, str) or not sid:
        raise ValueError("shape missing shapeId")
    if sid in seen_shape_ids:
        raise ValueError("duplicate shapeId %r" % (sid,))
    seen_shape_ids.add(sid)
    for key in FRAME_KEYS:
        if not is_int(shape.get(key)):
            raise ValueError("shape %s frame invalid" % sid)
    if shape.get("x") < 0 or shape.get("y") < 0 \
            or shape.get("width") <= 0 or shape.get("height") <= 0:
        raise ValueError("shape %s frame out of range" % sid)
    if "localOverrides" in shape:
        try:
            normalize_local_overrides(shape.get("localOverrides"))
        except DesignError as exc:
            raise ValueError("shape %s %s" % (sid, exc))
    kind = shape.get("kind")
    if kind == "placeholder":
        ptype = shape.get("placeholderType")
        if ptype not in PLACEHOLDER_TYPES:
            raise ValueError("placeholder %s invalid type" % sid)
        idx = shape.get("idx")
        if not is_int(idx) or not (1 <= idx <= 1000):
            raise ValueError("placeholder %s invalid idx" % sid)
        pid = shape.get("placeholderId")
        if not isinstance(pid, str) or not pid:
            raise ValueError("placeholder %s missing placeholderId" % sid)
        if pid in used_ph_ids:
            raise ValueError("duplicate placeholderId %r" % (pid,))
        used_ph_ids.add(pid)
        if "orphan" in shape and not isinstance(shape.get("orphan"), bool):
            raise ValueError("orphan flag must be boolean")
        match = validate_placeholder_matches_slide(shape, layout)
        if shape.get("orphan"):
            if match is not None:
                raise ValueError("orphan placeholder %s matches layout" % sid)
            if shape.get("orphanReason") != "layout_placeholder_missing":
                raise ValueError("invalid orphanReason for %s" % sid)
        else:
            if match is None:
                raise ValueError("placeholder %s has no layout placeholder" % sid)
            if "orphanReason" in shape:
                raise ValueError("non-orphan placeholder has orphanReason")
        if not isinstance(shape.get("paragraphs"), list):
            raise ValueError("placeholder %s missing paragraphs" % sid)
    elif kind == "group":
        children = shape.get("children")
        if not isinstance(children, list):
            raise ValueError("group missing children")
        for child in children:
            _validate_shape_g04(child, slide, layout, used_ph_ids,
                                seen_shape_ids)
    if "orphan" in shape and kind != "placeholder":
        raise ValueError("orphan flag only valid on placeholders")


def validate_g04_snapshot(design, masters, layouts, slides):
    """Strict validation of optional G04 design state and extended records.

    Raises ValueError on any malformed structure.  Called by from_snapshot.
    """
    try:
        if not isinstance(design, dict):
            raise ValueError("design must be an object")
        if set(design) != {"schema", "themeId", "themes", "slideThemes",
                           "counters"}:
            raise ValueError("design keys invalid")
        if design.get("schema") != DESIGN_SCHEMA:
            raise ValueError("design schema invalid")
        if not isinstance(design.get("themes"), list):
            raise ValueError("design themes must be a list")
        custom = []
        custom_ids = set()
        for theme in design["themes"]:
            norm = normalize_theme(theme)
            if norm != theme:
                raise ValueError("design theme is not normalized")
            tid = norm["themeId"]
            if tid in BUILTIN_THEME_IDS or tid in custom_ids:
                raise ValueError("duplicate or builtin themeId %r" % (tid,))
            custom_ids.add(tid)
            custom.append(norm)
        theme_ids = set(BUILTIN_THEME_IDS) | custom_ids
        active = design.get("themeId")
        if not isinstance(active, str) or active not in theme_ids:
            raise ValueError("design active themeId invalid")
        slide_themes = design.get("slideThemes")
        if not isinstance(slide_themes, dict):
            raise ValueError("design slideThemes must be an object")
        slide_ids = []
        for slide in slides if isinstance(slides, list) else []:
            if not isinstance(slide, dict) or not isinstance(slide.get("slideId"), str):
                raise ValueError("slide record invalid")
            slide_ids.append(slide["slideId"])
        if len(set(slide_ids)) != len(slide_ids):
            raise ValueError("duplicate slideId")
        for sid, tid in slide_themes.items():
            if not isinstance(sid, str) or sid not in slide_ids:
                raise ValueError("slideThemes references unknown slide %r" % (sid,))
            if not isinstance(tid, str) or tid not in theme_ids:
                raise ValueError("slideThemes references unknown theme %r" % (tid,))
        counters = design.get("counters")
        if not isinstance(counters, dict) or set(counters) != {
                "master", "layout", "placeholderDef"}:
            raise ValueError("design counters invalid")
        for key, value in counters.items():
            if not is_int(value) or value < 0:
                raise ValueError("design counter %s invalid" % key)

        if not isinstance(masters, list) or not masters:
            raise ValueError("masters must be a non-empty list")
        master_ids = set()
        for master in masters:
            if not isinstance(master, dict):
                raise ValueError("master must be an object")
            mid = master.get("masterId")
            if not isinstance(mid, str) or not ID_RE.match(mid):
                raise ValueError("masterId invalid")
            if mid in master_ids:
                raise ValueError("duplicate masterId %r" % (mid,))
            master_ids.add(mid)
            name = master.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("master name invalid")
            theme = normalize_theme(master.get("theme"))
            if theme != master.get("theme"):
                raise ValueError("master theme not normalized")
            if theme["themeId"] != active:
                raise ValueError("master theme is not active presentation theme")
            phs = master.get("placeholders")
            if not isinstance(phs, list):
                raise ValueError("master placeholders must be a list")
            seen_ids, seen_idx = set(), set()
            for defn in phs:
                _validate_placeholder_def_snapshot(defn, "master", seen_ids,
                                                   seen_idx)
        if not isinstance(layouts, list) or not layouts:
            raise ValueError("layouts must be a non-empty list")
        layout_by_id = {}
        for layout in layouts:
            if not isinstance(layout, dict):
                raise ValueError("layout must be an object")
            lid = layout.get("layoutId")
            if not isinstance(lid, str) or not ID_RE.match(lid):
                raise ValueError("layoutId invalid")
            if lid in layout_by_id:
                raise ValueError("duplicate layoutId %r" % (lid,))
            if layout.get("masterId") not in master_ids:
                raise ValueError("layout %s masterId invalid" % lid)
            name = layout.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("layout name invalid")
            phs = layout.get("placeholders")
            if not isinstance(phs, list):
                raise ValueError("layout placeholders must be a list")
            seen_ids, seen_idx = set(), set()
            for defn in phs:
                _validate_placeholder_def_snapshot(defn, "layout", seen_ids,
                                                   seen_idx)
            layout_by_id[lid] = layout
        if not isinstance(slides, list):
            raise ValueError("slides must be a list")
        for slide in slides:
            layout = layout_by_id.get(slide.get("layoutId"))
            if layout is None:
                raise ValueError("slide %s layoutId invalid" % slide.get("slideId"))
            if slide.get("masterId") != layout.get("masterId"):
                raise ValueError("slide %s masterId does not match layout" %
                                 slide.get("slideId"))
            shapes = slide.get("shapes")
            if not isinstance(shapes, list):
                raise ValueError("slide shapes must be a list")
            used_ph_ids, seen_shape_ids = set(), set()
            for shape in shapes:
                _validate_shape_g04(shape, slide, layout, used_ph_ids,
                                    seen_shape_ids)
        master_max = 0
        for master in masters:
            m = re.match(r"^master(\d+)$", master["masterId"])
            if m:
                master_max = max(master_max, int(m.group(1)))
        layout_max = 0
        for layout in layouts:
            m = re.match(r"^layout(\d+)$", layout["layoutId"])
            if m:
                layout_max = max(layout_max, int(m.group(1)))
        placeholder_def_max = 0
        for container in list(masters) + list(layouts):
            for defn in container.get("placeholders") or []:
                m = re.match(r"^ph-def-(\d+)$", defn.get("placeholderId", ""))
                if m:
                    placeholder_def_max = max(placeholder_def_max, int(m.group(1)))
        if (counters["master"] < master_max
                or counters["layout"] < layout_max
                or counters["placeholderDef"] < placeholder_def_max):
            raise ValueError("design counters behind content ids")
        return True
    except DesignError as exc:
        raise ValueError(str(exc))


G04_PROFILE = {
    "profileId": "powerpoint-theme-master-layout-g04-headless",
    "label": "G04 PowerPoint 主题、母版、版式与占位符（内部无头扩展）",
    "referenceKind": "internal-headless-profile",
    "task": "EXT-G04",
    "catalogId": "G04",
    "gapCardId": "GAP-EXT-powerpoint-G04-macos-arm64",
    "notRealDesktopAcceptance": True,
}

G04_CAPABILITIES = [
    {
        "id": "g04_theme_register_apply_inheritance",
        "title": "主题注册/切换与母版/版式/占位符/形状继承",
        "status": "supported",
        "publicApi": ["SlidesSession.register_theme", "SlidesSession.apply_theme",
                      "SlidesSession.get_theme", "SlidesSession.list_themes"],
        "note": "Built-in theme1/theme2 plus custom themes with strict color/font table validation, Unicode names, deterministic default theme1; global or per-slide apply updates master/layout placeholder definitions and shapes without local overrides; explicit local style overrides are preserved.",
    },
    {
        "id": "g04_multi_master_layout_management",
        "title": "多母版、多版式与占位符定义管理",
        "status": "supported",
        "publicApi": ["SlidesSession.create_master", "SlidesSession.clone_master",
                      "SlidesSession.update_master", "SlidesSession.delete_master",
                      "SlidesSession.create_layout", "SlidesSession.clone_layout",
                      "SlidesSession.update_layout", "SlidesSession.delete_layout",
                      "SlidesSession.list_masters", "SlidesSession.list_layouts"],
        "note": "Retains default master1/layout1 unchanged; creates/clones/updates/deletes custom masters and layouts with stable IDs, placeholder definitions (title/body/picture, idx, geometry, theme-default style, alignment), usage guards (master_in_use/layout_in_use/default_*_protected) and atomic errors.",
    },
    {
        "id": "g04_layout_switch_placeholder_mapping",
        "title": "切换版式与占位符内容映射/孤儿保留/新增占位符",
        "status": "supported",
        "publicApi": ["SlidesSession.set_slide_layout"],
        "note": "Maps slide placeholder content by type+idx then type; preserves shape/placeholder/paragraph IDs and text, keeps local overrides; extra new-layout placeholders instantiate; missing new-layout placeholders retain content as orphan=true with orphanReason=layout_placeholder_missing rather than dropping data; slides remain independent.",
    },
    {
        "id": "g04_local_overrides_effective_style_reset",
        "title": "占位符/形状本地覆盖、有效样式查询与重置",
        "status": "supported",
        "publicApi": ["SlidesSession.set_placeholder_text",
                      "SlidesSession.set_local_override",
                      "SlidesSession.reset_local_override",
                      "SlidesSession.get_shape_style",
                      "SlidesSession.get_effective_style"],
        "note": "Explicit local frame/style(fontSize/bold/italic/color/fontFamily)/alignment/fill/line overrides survive theme/layout changes; effective/inherited/localOverrides distinguishability; reset restores themed layout defaults or theme base; invalid properties rejected atomically.",
    },
    {
        "id": "g04_page_size_aspect_preserved",
        "title": "页面尺寸/比例保留与显式页面设置",
        "status": "supported",
        "publicApi": ["SlidesSession.set_slide_size", "SlidesSession.get_slide_size"],
        "note": "Presentation-level slideWidth/slideHeight/aspect ratio preserved across theme, master and layout switches; explicit set_slide_size validates positive bounded EMU integers, updates export/snapshot and participates in undo/redo/PACT errors.",
    },
    {
        "id": "g04_snapshot_strict_undo_legacy_compat",
        "title": "可选 design 快照、严格校验、重开与撤销/旧形状兼容",
        "status": "supported",
        "publicApi": ["SlidesSession.to_snapshot", "SlidesSession.from_snapshot",
                      "SlidesSession.export_snapshot", "SlidesSession.undo",
                      "SlidesSession.redo"],
        "note": "Legacy no-G04 snapshots keep exact key/shape compatibility; optional design key only when G04 state exists; strict from_snapshot validation rejects malformed design/themes/masters/layouts/slideThemes/orphans/localOverrides; reopen reproduces themes/placeholders/overrides/size/content and can continue editing; every G04 mutation enters undo/redo; errors restore pre-state atomically.",
    },
    {
        "id": "g04_text_style_subset_simplified_theme",
        "title": "有限文本样式/主题属性与简化版式语义",
        "status": "limited_degradation",
        "publicApi": ["SlidesSession.apply_theme", "SlidesSession.set_local_override"],
        "note": "Theme covers color/font role tables only; text style supports fontSize/bold/italic/color/fontFamily; fixed placeholder types title/body/picture; no complex theme effects, font embedding, inherited bullet levels, master-to-master overrides, smart layout, animations or full OOXML layout semantics; orphan placeholders simply retained and marked.",
    },
    {
        "id": "g04_pptx_adapter_minimal_parts_degraded",
        "title": "PPTX 适配器最小部件与 G04 设计状态降级",
        "status": "limited_degradation",
        "publicApi": ["adapters.slide_formats.serialize_snapshot",
                      "adapters.slide_formats.open_bytes"],
        "note": "Adapter remains unchanged: old minimal master1/layout1/theme1 parts and legacy snapshot reopen stay compatible; serialize_snapshot ignores optional design/localOverrides metadata and writes rendered effective shape geometry/styles plus minimal master/layout/theme parts (no rich theme/master/layout roundtrip); opened PPTX snapshots are legacy without design key.",
    },
    {
        "id": "g04_real_powerpoint_wps_gui_and_native_parts",
        "title": "真实 PowerPoint/WPS 主题/母版/版式/占位符交互与完整原生部件",
        "status": "unsupported",
        "publicApi": [],
        "note": "No real PowerPoint/WPS/LibreOffice/ONLYOFFICE GUI interaction, full theme/master/layout OOXML editing, font embedding, theme effects, slide master editing UI, real-time layout preview or native desktop acceptance in this headless card.",
    },
    {
        "id": "g04_real_powerpoint_wps_reopen_parity",
        "title": "真实 PowerPoint/WPS 重开主题/版式/占位符/页面比例对拍",
        "status": "unverified_external",
        "publicApi": [],
        "note": "Real Microsoft PowerPoint/WPS/LibreOffice Impress reopen and visual/layout parity for themes, masters, layouts, placeholders, local overrides and page ratio were not verified; no external desktop software was downloaded, installed or launched.",
    },
    {
        "id": "g04_real_visual_gui_acceptance",
        "title": "真实 GUI 主题/版式/占位符编辑与目视验收",
        "status": "unverified_external",
        "publicApi": [],
        "note": "No GUI/window/input preview, rendering/typography inspection, visual acceptance or interactive placeholder/master/layout session was performed.",
    },
]

G04_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "profileId": "powerpoint-theme-master-layout-g04-headless",
    "policy": "headless boundary: no Microsoft PowerPoint/WPS/LibreOffice/GUI launch; no download/install; no real user presentation/config read or write",
    "softwareStatement": "Microsoft PowerPoint, WPS Presentation and LibreOffice Impress desktop software were not downloaded, installed or launched by this card; real reopen/theme/master/layout/placeholder parity and PPTX roundtrip of new G04 design state were not compared",
    "nativeFormats": [".pptx", ".ppt", ".dps", ".odp"],
    "features": {
        "realPowerPointThemeRenderParity": False,
        "realWpsThemeRenderParity": False,
        "realPowerPointMasterLayoutEditingParity": False,
        "realWpsMasterLayoutEditingParity": False,
        "nativePptxThemeMasterLayoutPartsFullRoundtrip": False,
        "fontEmbeddingAndComplexThemeEffects": False,
        "guiThemeMasterLayoutPlaceholderInteraction": False,
        "visualAcceptance": False,
    },
    "requiredForVerification": "Owner-approved isolated machine with genuine PowerPoint/WPS desktop and synthetic fixtures; never download/install/launch from this card.",
    "noLaunchStatement": "This card did not launch, install, download or connect to PowerPoint, WPS, LibreOffice, any GUI toolkit, printer driver or any real user presentation/data/config.",
}


def g04_profile_info():
    return copy.deepcopy(G04_PROFILE)


def g04_capability_report():
    counts = {"supported": 0, "limited_degradation": 0,
              "unsupported": 0, "unverified_external": 0}
    for item in G04_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": g04_profile_info(),
        "capabilities": copy.deepcopy(G04_CAPABILITIES),
        "summary": counts,
        "total": len(G04_CAPABILITIES),
        "unsupportedCodes": {
            "g04_real_powerpoint_wps_gui_and_native_parts": "unsupported",
            "g04_real_powerpoint_wps_reopen_parity": "unverified_external",
            "g04_real_visual_gui_acceptance": "unverified_external",
        },
        "disclaimer": "G04 supports only internal headless theme/master/layout/placeholder inheritance, local overrides, page size preservation, optional design snapshot with strict validation and undo/redo; real PowerPoint/WPS GUI interaction, complete native theme/master/layout OOXML parts, real reopen/render parity and visual acceptance remain unsupported or unverified.",
    }


def g04_unverified_external_report():
    return copy.deepcopy(G04_UNVERIFIED_EXTERNAL)
