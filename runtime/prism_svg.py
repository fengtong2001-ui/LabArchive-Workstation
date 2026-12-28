"""Deterministic XML geometry. No user strings become markup or paint URLs."""
from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
from runtime.export_assets import _sanitize_stem, _publish
import re
from xml.etree import ElementTree as ET

import numpy as np
from scipy import stats

from runtime.authoritative_stats import provenance, summary_input
from editors.prism.graph import GraphModel, POINT_SHAPES
from editors.prism.figure import nice_axis, build_figure, update_figure_title, export_figure_svg
from runtime.prism_workspace import find, uid, KINDS, _unique_name, sync_graph_names
from runtime.prism_stats_ext import groups, summary

PALETTES = {
    'sci_bw': {
        'label': 'SCI 黑白发表（Prism）',
        'description': '经典顶刊黑白柱 + 纯黑粗轴 + 柱顶直标星号 + 宽矩形图例',
        'colors': ['#FFFFFF', '#000000', '#6B7280', '#D1D5DB', '#374151', '#9CA3AF'],
        'patterns': ['none', 'none', 'none', 'none', 'hatch_right', 'crosshatch'],
    },
    'journal_control_white': {
        'label': '白柱黑框经典',
        'description': '对照白底黑框 + 实验组顶刊蓝红青高对比配色',
        'colors': ['#FFFFFF', '#2B4C7E', '#B84231', '#0E7C6B', '#5B4B8A', '#9E6A1A'],
    },
    'journal_bw_print': {
        'label': '黑白印刷斜纹',
        'description': '灰度印刷友好（自动搭配不同填充斜纹区分组别）',
        'colors': ['#FFFFFF', '#D1D5DB', '#9CA3AF', '#6B7280', '#374151', '#111827'],
        'patterns': ['none', 'hatch_right', 'crosshatch', 'horizontal', 'dots', 'vertical'],
    },
    'nature': {
        'label': 'Nature',
        'description': '编辑部深蓝/朱红/青绿经典学术配色',
        'colors': ['#2B4C7E', '#B84231', '#0E7C6B', '#5B4B8A', '#9E6A1A', '#4A6074'],
    },
    'science': {
        'label': 'Science',
        'description': '海军蓝/学术红/森绿高区分配色',
        'colors': ['#1F4E79', '#A6362E', '#2C7A52', '#6A4C93', '#B86B14', '#475569'],
    },
    'lancet': {
        'label': 'Lancet', 'description': '深蓝与橙红',
        'colors': ['#00468B', '#ED0000', '#42B540', '#0099B4', '#925E9F', '#AD002A'],
    },
    'nejm': {
        'label': 'NEJM', 'description': '红褐与湖蓝',
        'colors': ['#BC3C29', '#0072B5', '#E18727', '#20854E', '#7876B1', '#6F99AD'],
    },
    'cell': {
        'label': 'Cell',
        'description': '青蓝/陶土/橄榄柔和刊物配色',
        'colors': ['#0F6270', '#C04B2C', '#4E6B1E', '#7B3E7D', '#B07814', '#4B5563'],
    },
    'grayscale': {
        'label': '黑白灰打印',
        'description': '灰度期刊投稿安全版（配合点形与填充区分）',
        'colors': ['#1F2937', '#4B5563', '#6B7280', '#868F9C', '#374151', '#111827'],
        'pointShapes': ['circle', 'square', 'triangle', 'diamond', 'cross', 'circle'],
    },
    'okabe_ito': {
        'label': '色盲友好',
        'description': '改良版 Okabe-Ito（加深至白纸 ≥3:1）',
        'colors': ['#00629B', '#B85C00', '#007D5C', '#9E3B6E', '#4A6FA5', '#6B5B00'],
    },
}

INK = "#172033"
DARK_BG = "#161B22"
DARK_INK = "#E6EDF3"
DARK_CTRL_FILL = "#21262D"
DARK_GRID = "#30363D"
DARK_DIV = "#484F58"
DARK_LEG_BG = "#1C2128"
_CONTROL_NAME_RE = re.compile(r"^(?:对照组|control|ctrl|vehicle|wt|nc|mock|sham)$", re.IGNORECASE)
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_RICH_RE = re.compile(r"(\^\{([^{}]+)\}|_\{([^{}]+)\})")

ALL_POINT_SHAPES = POINT_SHAPES + ("hollow_circle", "by_group", "none")
BAR_PATTERNS = ("none", "hatch_right", "hatch_left", "crosshatch", "horizontal", "vertical", "dots")
BORDER_STYLES = ("solid", "dashed", "dotted")
JITTER_MODES = ("beeswarm", "aligned", "random")
SCATTER_LAYERS = ("above", "below")
BAR_ORIENTATIONS = ("vertical", "horizontal")
FRAME_STYLES = ("open_L", "closed_box", "offset_xy", "left_only", "none")
TICK_DIRECTIONS = ("out", "in", "both", "none")
GRID_STYLES = ("dashed", "solid", "dotted")
LEGEND_POSITIONS = ("top_right", "top", "bottom", "right", "inside")
LEGEND_SWATCH_SHAPES = ("square", "rect")
SIG_LAYOUTS = ("brackets", "above_bar")
ASPECT_PRESETS = ("standard", "compact_sci", "wide")
DATA_LABEL_MODES = ("none", "mean", "mean_sd", "n")
REF_LINE_STYLES = ("dashed", "dotted", "solid")
SIG_LABEL_MODES = ("auto", "stars", "p", "p_value", "both")
PREVIEW_THEMES = ("paper", "dark", "dark_preview")
FONT_FAMILIES = (
    "Arial",
    "Helvetica",
    "Times New Roman",
    "Georgia",
    "Courier New",
    "PingFang SC",
    "Songti SC",
    "Heiti SC",
    "Kaiti SC",
    "Arial, Songti SC",
    "Times New Roman, Songti SC",
)
_LEGACY_FONT_MAP = {
    "Helvetica Neue": "Helvetica",
    "Arial, Helvetica, sans-serif": "Arial",
    "Helvetica, Arial, sans-serif": "Helvetica",
    "'Helvetica Neue', Helvetica, Arial, sans-serif": "Helvetica",
    "'Times New Roman', Times, serif": "Times New Roman",
    "'PingFang SC', 'Hiragino Sans GB', Arial, sans-serif": "PingFang SC",
    "Times New Roman, Times, serif": "Times New Roman",
    "PingFang SC, Arial, sans-serif": "PingFang SC",
}
OVERRIDE_KEYS = (
    "fillColor", "fillOpacity", "pattern", "patternColor",
    "borderColor", "borderWidth", "borderStyle",
    "pointShape", "pointSize", "pointOpacity", "pointFillColor", "pointBorderColor", "pointBorderWidth",
    "errorBarColor", "errorBarWidth", "visible", "lineWidth", "lineColor", "lineStyle",
)

STYLE = dict(
    palette="nature",
    controlWhiteBar=True,
    errorBars="sd",
    errorBarDirection="auto",
    errorBarColor=INK,
    errorBarWidth=1.4,
    errorBarCapWidth=7,
    pointShape="by_group",
    pointSize=3.6,
    pointOpacity=0.85,
    pointFillColor=None,
    pointBorderColor=INK,
    pointBorderWidth=0.8,
    jitterMode="beeswarm",
    scatterLayer="above",
    barWidthPct=62,
    barFillOpacity=0.85,
    barPattern="none",
    barPatternColor=INK,
    barBaseline=0.0,
    barOrientation="vertical",
    barBorderColor=INK,
    barStrokeWidth=1.5,
    barBorderStyle="solid",
    lineWidth=1.8,
    groupOrder=[],
    hiddenGroups=[],
    groupDividers=[],
    seriesOverrides={},
    plotStyles={},
    frameStyle="open_L",
    axisLineColor=INK,
    axisLineWidth=1.4,
    tickDirection="out",
    tickLength=5,
    minorTickCount=0,
    gridColor="#E2E8F0",
    gridStyle="dashed",
    fontFamily="Arial",
    titleVisible=True,
    titleBold=True,
    axisLabelBold=True,
    tickBold=False,
    legendBold=False,
    titleFontSize=18,
    axisLabelFontSize=14,
    tickFontSize=12,
    groupLabelFontSize=13,
    titleColor=INK,
    axisColor=INK,
    aspectPreset="standard",
    sigLayout="brackets", sigAboveBarScope="control_only",
    plotWidth=None,
    plotHeight=None,
    sigOffsetY=0.0,
    yAxis=dict(mode="auto", scale="linear", tickDecimals="auto", breakEnabled=False, breakFrom=None, breakTo=None, breakGapPct=8),
    xAxis=dict(mode="auto", labelAngle=0),
    xLabel="",
    yLabel="",
    legendOn=True,
    legendPosition="top_right",
    legendSwatchShape="square",
    legendOffsetX=0.0,
    legendOffsetY=0.0,
    showGrid=False,
    showNs=False,
    showFittedCurve=True,
    showConfidenceBand=True,
    showCiBand=True,
    showFitSummary=True,
    stackedPercent=False, stackedFrequency=False,
    significanceVisibility={},
    sigOverrides={},
    bracketStyle="stars",
    referenceLines=[],
    transparentBg=False,
    dataLabelMode="none",
    previewTheme="paper",
)


def _norm_hex(val, field, allow_none=False, allow_special=()):
    if val is None and allow_none:
        return None
    if not isinstance(val, str):
        raise ValueError("invalid_" + field)
    v = val.strip()
    if v in allow_special:
        return v
    if not _HEX_RE.match(v):
        raise ValueError("invalid_" + field)
    return v.upper()


def _dash_attr(style_name):
    if style_name == "dashdot":
        return {"stroke_dasharray": "7,3,2,3"}
    if style_name == "dashed":
        return {"stroke_dasharray": "5,3"}
    if style_name == "dotted":
        return {"stroke_dasharray": "2,2.5"}
    return {}


def _font_stack(family):
    clean = _LEGACY_FONT_MAP.get(str(family or "").strip(), str(family or "").strip())
    if clean in FONT_FAMILIES:
        return clean
    return "Arial"


def _estimate_text_w(s, font_size):
    total = 0.0
    for ch in str(s or ""):
        if ord(ch) > 127:
            total += font_size * 1.05
        elif ch.isupper():
            total += font_size * 0.70
        elif ch.isdigit():
            total += font_size * 0.60
        else:
            total += font_size * 0.56
    return total


def _is_control_name(name):
    return bool(_CONTROL_NAME_RE.match(str(name or "").strip()))


def _is_dark_theme(theme):
    return str(theme or "paper") in ("dark", "dark_preview")


def _rel_luminance(hex_color):
    """WCAG 2.1 sRGB relative luminance in [0, 1]."""
    if not isinstance(hex_color, str) or not _HEX_RE.match(hex_color):
        return 0.0
    rgb = [int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _wcag_contrast(hex_a, hex_b):
    la, lb = _rel_luminance(hex_a), _rel_luminance(hex_b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _chroma(hex_color):
    if not isinstance(hex_color, str) or not _HEX_RE.match(hex_color):
        return 0.0
    rgb = [int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    return max(rgb) - min(rgb)


def _map_dark_ink(color):
    if isinstance(color, str) and color.upper() in (INK, "#000000", "#111827"):
        return DARK_INK
    return color


def _pattern_fg_color(bg_color, requested_fg, user_overrode=False):
    if user_overrode:
        return requested_fg
    return "#FFFFFF" if _rel_luminance(bg_color) < 0.25 else INK


def _format_data_label(mode, info):
    if mode == "n":
        return f"n={int(info['n'])}"
    m = float(info["mean"])
    if abs(m) < 1e-12:
        m = 0.0
    m_str = f"{m:.2f}" if (0.1 <= abs(m) < 100.0) else f"{m:.3g}"
    if mode == "mean":
        return m_str
    sd = info.get("sd")
    if sd is None or not math.isfinite(sd):
        return m_str
    sd_f = float(sd)
    sd_str = f"{sd_f:.2f}" if (0.1 <= abs(sd_f) < 100.0) else f"{sd_f:.3g}"
    return f"{m_str} ± {sd_str}"


def _contrast_point_color(fill_hex):
    if not isinstance(fill_hex, str) or not _HEX_RE.match(fill_hex):
        return INK
    r = int(fill_hex[1:3], 16)
    g = int(fill_hex[3:5], 16)
    b = int(fill_hex[5:7], 16)
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    return INK if lum > 0.42 else fill_hex


# Keep bar fills/patterns intact. The inspector consumes the same print keys as SVG.
PRINT_KEYS = dict(
    lineColors=["#000000", "#333333", "#505050", "#666666"],
    distributionColors=["#FFFFFF", "#D8D8D8", "#A9A9A9", "#777777", "#484848", "#252525"],
    lineStyles=["solid", "dashed", "dashdot", "dotted"],
    markerShapes=["circle", "square", "triangle", "diamond"],
)


def all_palettes():
    from runtime.user_presets import custom_palette_map
    merged = {k: dict(v) for k, v in PALETTES.items()}
    for pid in ("journal_bw_print", "sci_bw", "grayscale"):
        merged[pid].update(deepcopy(PRINT_KEYS))
    for pid, p in custom_palette_map().items():
        merged[pid] = dict(p)
    return merged


def _resolve_palette(pid):
    palettes = all_palettes()
    if pid in palettes:
        return palettes[pid], pid
    return PALETTES["nature"], "nature"


def node(parent, tag, **attrs):
    return ET.SubElement(parent, tag, {k.replace('_', '-'): str(v) for k, v in attrs.items()})


def rich_text(g, x, y, value, size=14, anchor="middle", **attrs):
    """Render plain text with safe ^{sup} / _{sub} <tspan> support (zero raw markup)."""
    s = str(value if value is not None else "")
    el = node(g, "text", x=x, y=y, font_size=size, text_anchor=anchor, **attrs)
    if "^{" not in s and "_{" not in s:
        el.text = s
        return el
    pos = 0
    for m in _RICH_RE.finditer(s):
        if m.start() > pos:
            sp = ET.SubElement(el, "tspan")
            sp.text = s[pos:m.start()]
        is_sup = m.group(2) is not None
        content = m.group(2) if is_sup else m.group(3)
        sp = ET.SubElement(el, "tspan", {
            "font-size": f"{max(7.0, float(size) * 0.72):.2f}",
            "baseline-shift": "super" if is_sup else "sub",
        })
        sp.text = content
        pos = m.end()
    if pos < len(s):
        sp = ET.SubElement(el, "tspan")
        sp.text = s[pos:]
    return el


def text(g, x, y, value, size=14, anchor="middle", **attrs):
    return rich_text(g, x, y, value, size=size, anchor=anchor, **attrs)


def line(g, x, y, u, v, color=INK, w=1.4, **attrs):
    node(g, "line", x1=x, y1=y, x2=u, y2=v, stroke=color, stroke_width=w, **attrs)


def points(xy):
    return " ".join("%.6f,%.6f" % z for z in xy)


def _ensure_pattern(defs_el, graph_id, group_key, pattern, fg_color, bg_color, cache):
    if not pattern or pattern == "none":
        return None
    raw_key = f"{graph_id}|{group_key}|{pattern}|{fg_color}|{bg_color}"
    pid = "pat-" + hashlib.sha256(raw_key.encode("utf-8")).hexdigest()[:10]
    if pid in cache:
        return pid
    cache.add(pid)
    pat = ET.SubElement(defs_el, "pattern", {
        "id": pid, "width": "6", "height": "6", "patternUnits": "userSpaceOnUse",
    })
    ET.SubElement(pat, "rect", {"width": "6", "height": "6", "fill": bg_color})
    if pattern == "hatch_right":
        ET.SubElement(pat, "path", {"d": "M0,6 L6,0 M-1.5,1.5 L1.5,-1.5 M4.5,7.5 L7.5,4.5", "stroke": fg_color, "stroke-width": "0.9"})
    elif pattern == "hatch_left":
        ET.SubElement(pat, "path", {"d": "M0,0 L6,6 M-1.5,4.5 L1.5,7.5 M4.5,-1.5 L7.5,1.5", "stroke": fg_color, "stroke-width": "0.9"})
    elif pattern == "crosshatch":
        ET.SubElement(pat, "path", {"d": "M0,6 L6,0 M0,0 L6,6", "stroke": fg_color, "stroke-width": "0.85"})
    elif pattern == "horizontal":
        ET.SubElement(pat, "path", {"d": "M0,3 L6,3", "stroke": fg_color, "stroke-width": "0.9"})
    elif pattern == "vertical":
        ET.SubElement(pat, "path", {"d": "M3,0 L3,6", "stroke": fg_color, "stroke-width": "0.9"})
    elif pattern == "dots":
        ET.SubElement(pat, "circle", {"cx": "1.5", "cy": "1.5", "r": "0.85", "fill": fg_color})
        ET.SubElement(pat, "circle", {"cx": "4.5", "cy": "4.5", "r": "0.85", "fill": fg_color})
    return pid


def mark(g, x, y, s, shape, fill_color, opacity=1, line_width=1.8, role=None,
         border_color=INK, border_width=0.8, extra_attrs=None):
    if shape == "none" or opacity <= 0:
        return
    extra = dict(extra_attrs or {})
    if role:
        extra["data_role"] = role
    if shape == "hollow_circle":
        sc = border_color if border_color else fill_color
        node(g, "circle", cx=x, cy=y, r=s, fill="#ffffff", fill_opacity=opacity,
             stroke=sc, stroke_width=max(1.0, border_width if border_width > 0 else line_width * 0.85),
             stroke_opacity=opacity, **extra)
        return
    if shape == "cross":
        sc = fill_color if fill_color != "#FFFFFF" else (border_color or INK)
        node(g, "path", d=f"M{x-s} {y-s}l{2*s} {2*s}m0 {-2*s}l{-2*s} {2*s}",
             stroke=sc, stroke_width=max(1.4, line_width), stroke_opacity=opacity, fill="none", **extra)
        return
    sw = max(0.0, float(border_width))
    sc = border_color if sw > 0 else "none"
    attrs = dict(fill=fill_color, fill_opacity=opacity, stroke=sc,
                 stroke_width=sw, stroke_opacity=min(1, opacity + 0.1) if sw > 0 else 0, **extra)
    if shape == "circle":
        node(g, "circle", cx=x, cy=y, r=s, **attrs)
    elif shape == "square":
        node(g, "rect", x=x - s, y=y - s, width=2 * s, height=2 * s, **attrs)
    else:
        xy = [(x, y - s * 1.3), (x + s, y + s), (x - s, y + s)] if shape == "triangle" else \
             [(x, y - s * 1.4), (x + s, y), (x, y + s * 1.4), (x - s, y)]
        node(g, "polygon", points=points(xy), **attrs)


def _jitter_offsets(vals, coord_fn, max_spread, point_size, mode, seed_key):
    """Deterministic beeswarm / aligned / seeded-random offsets."""
    n = len(vals)
    if n == 0 or mode == "aligned":
        return [0.0] * n
    if mode == "random":
        out = []
        for idx in range(n):
            h = hashlib.sha256(f"{seed_key}|{idx}|{vals[idx]:.8g}".encode("utf-8")).digest()
            u = int.from_bytes(h[:4], "big") / 0xFFFFFFFF
            out.append((u * 2.0 - 1.0) * max_spread)
        return out
    tol = max(6.0, point_size * 2.15)
    step = max(point_size * 2.15, 5.5)
    indexed = sorted(enumerate(vals), key=lambda item: (coord_fn(item[1]), item[0]))
    offsets = [0.0] * n
    cluster = []

    def flush(bucket):
        m = len(bucket)
        if m == 1:
            offsets[bucket[0][0]] = 0.0
            return
        span = min(max_spread * 2, (m - 1) * step)
        actual_step = span / max(1, m - 1)
        for rank, (orig_i, _) in enumerate(bucket):
            offsets[orig_i] = -span / 2.0 + rank * actual_step

    for item in indexed:
        py = coord_fn(item[1])
        if not cluster or abs(py - coord_fn(cluster[0][1])) <= tol:
            cluster.append(item)
        else:
            flush(cluster)
            cluster = [item]
    flush(cluster)
    return offsets


def brackets(a, ids, st, visible_rows=()):
    layers = []
    result = []
    visibility = st["significanceVisibility"]
    sig_overrides = st.get("sigOverrides") or {}
    show_ns = bool(st.get("showNs", False))
    candidates = []
    for c in a.get("comparisons", []):
        if c.get("scope")=="within_row" and c["rowIndex"] not in visible_rows:
            continue
        pair_key = c["comparisonId"]
        ov = sig_overrides.get(pair_key) or {}
        if ov.get("hidden") is True:
            continue
        default_vis = bool(c["reject"]) or (show_ns and c.get("stars") == "ns")
        if not visibility.get(pair_key, default_vis):
            continue
        if c["groupA"] in ids and c["groupB"] in ids:
            i, j = sorted((ids.index(c["groupA"]), ids.index(c["groupB"])))
            candidates.append((j - i, i, j, c, pair_key, ov))
    for _, i, j, c, pair_key, ov in sorted(candidates, key=lambda z: z[:3]):
        level = next((n for n, blocks in enumerate(layers) if all(b + .15 < i or a0 > j + .15 for a0, b in blocks)), len(layers))
        if level == len(layers):
            layers.append([])
        layers[level].append((i, j))
        pv = "P<0.0001" if c["adjustedPValue"] < 0.0001 else "P=%.3g" % c["adjustedPValue"]
        lm = ov.get("labelMode", "auto")
        eff_mode = st["bracketStyle"] if lm == "auto" else ("p_value" if lm == "p" else lm)
        label = dict(stars=c["stars"], both=c["stars"] + " " + pv, p_value=pv)[eff_mode]
        dy = float(ov.get("dy") or 0.0)
        result.append((i, j, level, label, c.get("rowIndex"), pair_key, dy))
    return result, len(layers)


# A plot-specific layer keeps distribution, line and marker edits out of legacy bars.
PLOT_FLAGS = ("pointsOn", "openMarker", "showMedian", "showMean", "lineOn")
PLOT_ENUMS = {"errorBars": ("sd", "sem", "ci95", "none"),
              "whiskers": ("range", "none"), "jitterMode": JITTER_MODES}
PLOT_RANGES = {"widthPct": (25, 95), "jitterWidth": (0, 50),
               "lineOpacity": (0, 1), "errorBarCapWidth": (0, 36)}


def _validate_override(ov, plot=False):
    if not isinstance(ov, dict):
        raise ValueError("invalid_seriesOverrides")
    cleaned = {}
    for k, v in ov.items():
        if k not in OVERRIDE_KEYS and not (plot and (k in PLOT_FLAGS or k in PLOT_ENUMS or k in PLOT_RANGES)):
            raise ValueError("invalid_seriesOverrides")
        if v is None:
            continue
        if k in ("fillColor", "patternColor", "errorBarColor", "lineColor"):
            cleaned[k] = _norm_hex(v, k)
        elif k == "borderColor":
            cleaned[k] = _norm_hex(v, k, allow_special=("match_fill",))
        elif k == "pointFillColor":
            cleaned[k] = _norm_hex(v, k, allow_none=True, allow_special=("match_bar",))
        elif k == "pointBorderColor":
            cleaned[k] = _norm_hex(v, k)
        elif k == "pattern":
            if v not in BAR_PATTERNS:
                raise ValueError("invalid_barPattern")
            cleaned[k] = v
        elif k in ("borderStyle","lineStyle"):
            if v not in BORDER_STYLES and not (k == "lineStyle" and v == "dashdot"):
                raise ValueError("invalid_barBorderStyle")
            cleaned[k] = v
        elif k == "pointShape":
            if v not in ALL_POINT_SHAPES:
                raise ValueError("invalid_point_shape")
            cleaned[k] = v
        elif k in PLOT_ENUMS:
            if v not in PLOT_ENUMS[k]:
                raise ValueError("invalid_" + k)
            cleaned[k] = v
        elif k == "visible" or k in PLOT_FLAGS:
            if not isinstance(v, bool):
                raise ValueError("invalid_seriesOverrides")
            cleaned[k] = v
        else:
            bounds = {
                "fillOpacity": (0.0, 1.0),
                "borderWidth": (0.0, 4.0), "lineWidth": (0.6, 4.5),
                "pointSize": (1.0, 10.0),
                "pointOpacity": (0.0, 1.0),
                "pointBorderWidth": (0.0, 3.0),
                "errorBarWidth": (0.6, 4.0),
            }
            lo, hi = (PLOT_RANGES if k in PLOT_RANGES else bounds)[k]
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
                raise ValueError("invalid_" + k)
            cleaned[k] = float(v)
    return cleaned


def validate(st, kind):
    allowed = {
        "xy": ["xy_line_fit"],
        "contingency": ["contingency_bar","grouped_bar_scatter"],
        "grouped": ["grouped_line", "grouped_bar_scatter", "bar_scatter", "bar_only", "scatter_mean", "box_whisker", "violin", "before_after"],
        "column": ["bar_scatter", "bar_only", "scatter_mean", "box_whisker", "violin", "before_after"],
    }
    for key, default in STYLE.items():
        if key not in st:
            st[key] = deepcopy(default)
    for key, default in STYLE["yAxis"].items():
        if key not in st["yAxis"]:
            st["yAxis"][key] = deepcopy(default)
    for key, default in STYLE["xAxis"].items():
        if key not in st["xAxis"]:
            st["xAxis"][key] = deepcopy(default)
    if not all(isinstance(st[k], str) for k in ("title", "xLabel", "yLabel")):
        raise ValueError("invalid_graph_label")
    if any(re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", st[k]) for k in ("title", "xLabel", "yLabel")):
        raise ValueError("invalid_graph_label")
    if st["palette"] == "local":
        colors = st.get("localColors")
        if not isinstance(colors, list) or not 1 <= len(colors) <= 12:
            raise ValueError("invalid_local_palette")
        st["localColors"] = [_norm_hex(c, "localColors") for c in colors]
    if st["chartType"] not in allowed[kind]:
        raise ValueError("invalid_chart_type")
    if st["errorBars"] not in ("none", "sd", "sem", "ci95"):
        raise ValueError("invalid_palette")
    if st.get("errorBarDirection", "auto") not in ("auto", "up", "both", "down"):
        raise ValueError("invalid_error_direction")
    for k, lo, hi in (
        ("pointSize", 1.0, 10.0), ("pointOpacity", 0.0, 1.0), ("pointBorderWidth", 0.0, 3.0),
        ("barWidthPct", 25, 95), ("barFillOpacity", 0.0, 1.0), ("barStrokeWidth", 0.0, 4.0),
        ("lineWidth", 0.6, 4.5), ("errorBarWidth", 0.6, 4.0), ("errorBarCapWidth", 0.0, 36.0),
        ("titleFontSize", 10, 28), ("axisLabelFontSize", 9, 24),
        ("tickFontSize", 8, 22), ("groupLabelFontSize", 9, 24),
        ("axisLineWidth", 0.5, 4.0), ("tickLength", 3, 12),
        ("legendOffsetX", -800.0, 800.0), ("legendOffsetY", -800.0, 800.0),
    ):
        val = st[k]
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not lo <= val <= hi:
            raise ValueError("invalid_" + k)
    if not isinstance(st["minorTickCount"], int) or isinstance(st["minorTickCount"], bool) or not 0 <= st["minorTickCount"] <= 9:
        raise ValueError("invalid_minorTickCount")
    if not isinstance(st["barBaseline"], (int, float)) or isinstance(st["barBaseline"], bool) or not math.isfinite(st["barBaseline"]):
        raise ValueError("invalid_barBaseline")
    for k in ("controlWhiteBar", "titleVisible", "titleBold", "axisLabelBold", "tickBold", "legendBold", "showGrid", "legendOn", "showNs", "showFittedCurve", "showConfidenceBand","showCiBand","showFitSummary","stackedPercent","stackedFrequency","transparentBg"):
        if not isinstance(st[k], bool):
            raise ValueError("invalid_" + k)
    if st["dataLabelMode"] not in DATA_LABEL_MODES:
        raise ValueError("invalid_dataLabelMode")
    if st["previewTheme"] not in PREVIEW_THEMES:
        raise ValueError("invalid_previewTheme")
    if not isinstance(st["referenceLines"], list) or len(st["referenceLines"]) > 20:
        raise ValueError("invalid_referenceLines")
    cleaned_refs = []
    for item in st["referenceLines"]:
        if not isinstance(item, dict):
            raise ValueError("invalid_referenceLines")
        r_axis = str(item.get("axis", "y"))
        if r_axis not in ("x", "y"):
            raise ValueError("invalid_referenceLines")
        r_val = item.get("value")
        if not isinstance(r_val, (int, float)) or isinstance(r_val, bool) or not math.isfinite(r_val):
            raise ValueError("invalid_referenceLines")
        r_style = str(item.get("style", "dashed"))
        if r_style not in REF_LINE_STYLES:
            raise ValueError("invalid_referenceLines")
        r_color = _norm_hex(item.get("color", "#64748B"), "referenceLineColor")
        r_w = item.get("width", 1.2)
        if not isinstance(r_w, (int, float)) or isinstance(r_w, bool) or not 0.5 <= float(r_w) <= 4.0:
            raise ValueError("invalid_referenceLines")
        r_lbl = str(item.get("label", "") or "")
        if len(r_lbl) > 60 or re.search(r"[\x00-\x08\x0b-\x0c\x0e-\x1f]", r_lbl):
            raise ValueError("invalid_referenceLines")
        cleaned_refs.append(dict(axis=r_axis, value=float(r_val), style=r_style, color=r_color, width=float(r_w), label=r_lbl))
    st["referenceLines"] = cleaned_refs
    if not isinstance(st["sigOverrides"], dict):
        raise ValueError("invalid_sigOverrides")
    cleaned_sig_ov = {}
    for pkey, sov in st["sigOverrides"].items():
        if not isinstance(pkey, str) or not pkey or len(pkey) > 120:
            raise ValueError("invalid_sigOverrides")
        if sov is None:
            continue
        if not isinstance(sov, dict):
            raise ValueError("invalid_sigOverrides")
        c_sov = {}
        for sk, sv in sov.items():
            if sk not in ("dy", "hidden", "labelMode"):
                raise ValueError("invalid_sigOverrides")
            if sv is None:
                continue
            if sk == "dy":
                if not isinstance(sv, (int, float)) or isinstance(sv, bool) or not -160.0 <= float(sv) <= 160.0:
                    raise ValueError("invalid_sigOverrides")
                c_sov["dy"] = float(sv)
            elif sk == "hidden":
                if not isinstance(sv, bool):
                    raise ValueError("invalid_sigOverrides")
                c_sov["hidden"] = sv
            elif sk == "labelMode":
                if sv not in SIG_LABEL_MODES:
                    raise ValueError("invalid_sigOverrides")
                c_sov["labelMode"] = sv
        if c_sov:
            cleaned_sig_ov[pkey] = c_sov
    st["sigOverrides"] = cleaned_sig_ov
    if st["pointShape"] not in ALL_POINT_SHAPES:
        raise ValueError("invalid_point_shape")
    if st["barPattern"] not in BAR_PATTERNS:
        raise ValueError("invalid_barPattern")
    if st["barBorderStyle"] not in BORDER_STYLES:
        raise ValueError("invalid_barBorderStyle")
    if st["jitterMode"] not in JITTER_MODES:
        raise ValueError("invalid_jitterMode")
    if st["scatterLayer"] not in SCATTER_LAYERS:
        raise ValueError("invalid_scatterLayer")
    if st["barOrientation"] not in BAR_ORIENTATIONS:
        raise ValueError("invalid_barOrientation")
    if st["frameStyle"] not in FRAME_STYLES:
        raise ValueError("invalid_frameStyle")
    if st["tickDirection"] not in TICK_DIRECTIONS:
        raise ValueError("invalid_tickDirection")
    if st["gridStyle"] not in GRID_STYLES:
        raise ValueError("invalid_gridStyle")
    if st["legendPosition"] not in LEGEND_POSITIONS:
        raise ValueError("invalid_legendPosition")
    if st["legendSwatchShape"] not in LEGEND_SWATCH_SHAPES:
        raise ValueError("invalid_legendSwatchShape")
    if st["sigAboveBarScope"] not in ("control_only","all"):
        raise ValueError("invalid_sigAboveBarScope")
    if st["sigLayout"] not in SIG_LAYOUTS:
        raise ValueError("invalid_sigLayout")
    if st["aspectPreset"] not in ASPECT_PRESETS:
        raise ValueError("invalid_aspectPreset")
    raw_ff = str(st["fontFamily"] or "").strip() if isinstance(st["fontFamily"], str) else st["fontFamily"]
    if isinstance(raw_ff, str) and raw_ff in _LEGACY_FONT_MAP:
        st["fontFamily"] = _LEGACY_FONT_MAP[raw_ff]
    if st["fontFamily"] not in FONT_FAMILIES:
        raise ValueError("invalid_fontFamily")
    st["barBorderColor"] = _norm_hex(st["barBorderColor"], "barBorderColor", allow_special=("match_fill",))
    st["barPatternColor"] = _norm_hex(st["barPatternColor"], "barPatternColor")
    st["pointFillColor"] = _norm_hex(st["pointFillColor"], "pointFillColor", allow_none=True, allow_special=("match_bar",))
    st["pointBorderColor"] = _norm_hex(st["pointBorderColor"], "pointBorderColor")
    st["errorBarColor"] = _norm_hex(st["errorBarColor"], "errorBarColor")
    st["axisLineColor"] = _norm_hex(st["axisLineColor"], "axisLineColor")
    st["gridColor"] = _norm_hex(st["gridColor"], "gridColor")
    st["titleColor"] = _norm_hex(st["titleColor"], "titleColor")
    st["axisColor"] = _norm_hex(st["axisColor"], "axisColor")
    for k in ("groupOrder", "hiddenGroups", "groupDividers"):
        val = st[k]
        if not isinstance(val, list) or any(not isinstance(x, str) or len(x) > 80 for x in val):
            raise ValueError("invalid_" + k)
    if not isinstance(st["seriesOverrides"], dict):
        raise ValueError("invalid_seriesOverrides")
    cleaned_ov = {}
    for gkey, ov in st["seriesOverrides"].items():
        if not isinstance(gkey, str) or not gkey or len(gkey) > 80:
            raise ValueError("invalid_seriesOverrides")
        if ov is None:
            continue
        c_ov = _validate_override(ov)
        if c_ov:
            cleaned_ov[gkey] = c_ov
    st["seriesOverrides"] = cleaned_ov
    styles = st["plotStyles"]
    if not isinstance(styles, dict):
        raise ValueError("invalid_plotStyles")
    for key, patch in styles.items():
        if not isinstance(key, str) or len(key) > 110 or key.partition("/")[0] not in allowed[kind]:
            raise ValueError("invalid_plotStyles")
        styles[key] = _validate_override(patch, plot=True)
    ya = st["yAxis"]
    if ya.get("scale", "linear") not in ("linear", "log10", "log2"):
        raise ValueError("invalid_yScale")
    td = ya.get("tickDecimals", "auto")
    if td != "auto" and (not isinstance(td, int) or isinstance(td, bool) or td not in (0, 1, 2, 3)):
        raise ValueError("invalid_tickDecimals")
    if not isinstance(ya.get("breakEnabled", False), bool):
        raise ValueError("invalid_breakEnabled")
    gap_pct = ya.get("breakGapPct", 8)
    if not isinstance(gap_pct, (int, float)) or isinstance(gap_pct, bool) or not 4 <= gap_pct <= 18:
        raise ValueError("invalid_breakGapPct")
    if ya.get("breakEnabled"):
        bf, bt = ya.get("breakFrom"), ya.get("breakTo")
        if bf is not None and (not isinstance(bf, (int, float)) or isinstance(bf, bool) or not math.isfinite(bf)):
            raise ValueError("invalid_breakFrom")
        if bt is not None and (not isinstance(bt, (int, float)) or isinstance(bt, bool) or not math.isfinite(bt)):
            raise ValueError("invalid_breakTo")
        if bf is not None and bt is not None and bf >= bt:
            raise ValueError("invalid_yBreakRange")
    xa = st["xAxis"]
    if xa.get("labelAngle", 0) not in (0, 45, 90):
        raise ValueError("invalid_labelAngle")
    for k, lo, hi in (("plotWidth", 240.0, 760.0), ("plotHeight", 160.0, 540.0)):
        val = st.get(k)
        if val is not None and (not isinstance(val, (int, float)) or isinstance(val, bool) or not lo <= val <= hi):
            raise ValueError("invalid_" + k)
    sig_off = st.get("sigOffsetY", 0.0)
    if sig_off is not None and (not isinstance(sig_off, (int, float)) or isinstance(sig_off, bool) or not -120.0 <= sig_off <= 120.0):
        raise ValueError("invalid_sigOffsetY")


def _mix_color(color, target, weight):
    return "#" + "".join(f"{round((1-weight)*int(color[i:i+2],16)+weight*int(target[i:i+2],16)):02X}"
                         for i in (1, 3, 5))


def _plot_style(st, palette, index, ov, dark):
    """Derive screen or paper channels without persisting automatic style choices."""
    distribution = st["chartType"] in ("box_whisker", "violin")
    printing = "lineColors" in palette
    cycle = index % 4
    colors = palette.get("distributionColors" if distribution else "lineColors", palette["colors"])
    fill = ov.get("fillColor", colors[index % len(colors)])
    outline = ov.get("borderColor", "#000000" if printing else _mix_color(fill, "#000000", .27))
    if outline == "match_fill":
        outline = fill
    line_color = ov.get("lineColor", ov.get("borderColor", fill))
    if line_color == "match_fill":
        line_color = fill
    if line_color == "#FFFFFF":
        line_color = INK
    error = ov.get("errorBarColor", outline if distribution else line_color)
    shape = ov.get("pointShape", st["pointShape"])
    if shape == "by_group" or (st["chartType"] == "grouped_line" and shape == "circle" and "pointShape" not in ov):
        shapes = palette.get("markerShapes", POINT_SHAPES)
        shape = shapes[index % len(shapes)]
    if not ov.get("pointsOn", True):
        shape = "none"
    opened = shape == "hollow_circle" or ov.get("openMarker", printing and not distribution and cycle % 2 == 1)
    if shape == "hollow_circle":
        shape = "circle"
    marker = ov.get("pointFillColor", st["pointFillColor"])
    if marker in (None, "match_bar"):
        marker = line_color if st["chartType"] == "grouped_line" else fill
        if marker == "#FFFFFF":
            marker = INK
        if distribution and printing:
            marker = "#000000" if _rel_luminance(fill) > .22 else "#FFFFFF"
    edge = ov.get("pointBorderColor", marker)
    edge_width = ov.get("pointBorderWidth", st["pointBorderWidth"])
    if dark:
        threshold = 6 if st["chartType"] == "before_after" else 5

        def screen(color):
            if printing and color in PRINT_KEYS["lineColors"]:
                return ("#FFFFFF", "#DFDFDF", "#C2C2C2", "#ABABAB")[PRINT_KEYS["lineColors"].index(color)]
            return _mix_color(color, "#FFFFFF", .54) if _wcag_contrast(color, DARK_BG) < threshold else color
        line_color, outline, error, marker, edge = map(screen, (line_color, outline, error, marker, edge))
        if distribution and printing:
            fill = _mix_color(fill, DARK_BG, .57)
    if opened:
        marker = DARK_BG if dark else "#FFFFFF"
        edge_width = max(1.4, edge_width)
    elif distribution and "pointBorderColor" not in ov:
        edge = DARK_BG if dark else ("#000000" if marker == "#FFFFFF" else "#FFFFFF")
        edge_width = max(1.1, edge_width)
    elif edge == marker == "#FFFFFF" and not dark:
        edge, edge_width = INK, max(1, edge_width)
    default_line = palette["lineStyles"][cycle] if printing else st["barBorderStyle"]
    # Older projects stored an explicit distribution alpha on the shared chart style.
    alpha = st["barFillOpacity"]
    if alpha == STYLE["barFillOpacity"]:
        alpha = .94 if printing else .32
    return dict(fillColor=fill, fillOpacity=ov.get("fillOpacity", alpha),
                borderColor=outline, borderWidth=ov.get("borderWidth", st["barStrokeWidth"]),
                borderStyle=ov.get("borderStyle", st["barBorderStyle"]), pattern="none",
                lineColor=line_color, lineStyle=ov.get("lineStyle", ov.get("borderStyle", default_line)),
                lineWidth=ov.get("lineWidth", ov.get("borderWidth", st["lineWidth"])),
                pointShape=shape, pointSize=ov.get("pointSize", st["pointSize"]),
                pointOpacity=ov.get("pointOpacity", st["pointOpacity"]),
                pointFillColor=marker, pointBorderColor=edge, pointBorderWidth=edge_width,
                errorBarColor=error, errorBarWidth=ov.get("errorBarWidth", st["errorBarWidth"]))


def _bar_style(st, palette, pal_idx, group_key, group_name, is_first_orig, grouped_mode=False, dark_preview=False):
    p_colors = palette["colors"]
    ov = st["seriesOverrides"].get(group_key) or {}
    is_ctrl = bool(st.get("controlWhiteBar", True)) and not grouped_mode and (is_first_orig or _is_control_name(group_name))
    base_fill = "#FFFFFF" if is_ctrl else p_colors[pal_idx % len(p_colors)]
    fill_color = ov.get("fillColor", base_fill).upper()
    if dark_preview and fill_color == "#FFFFFF" and "fillColor" not in ov:
        fill_color = DARK_CTRL_FILL
    if "fillOpacity" in ov:
        fill_opacity = ov["fillOpacity"]
    elif is_ctrl and fill_color in ("#FFFFFF", DARK_CTRL_FILL) and abs(st["barFillOpacity"] - 0.85) < 1e-9:
        fill_opacity = 1.0
    else:
        fill_opacity = st["barFillOpacity"]
    pal_patterns = palette.get("patterns")
    base_pat = pal_patterns[pal_idx % len(pal_patterns)] if pal_patterns else st["barPattern"]
    pattern = ov.get("pattern", base_pat)
    user_pat_col = ("patternColor" in ov) or (st["barPatternColor"].upper() != INK)
    raw_pat_col = ov.get("patternColor", st["barPatternColor"])
    pattern_color = _pattern_fg_color(fill_color, raw_pat_col, user_overrode=user_pat_col)
    if dark_preview and not user_pat_col and fill_color == DARK_CTRL_FILL:
        pattern_color = DARK_INK
    raw_bc = ov.get("borderColor", st["barBorderColor"])
    border_color = fill_color if raw_bc == "match_fill" else raw_bc
    if dark_preview and "borderColor" not in ov:
        if fill_color in (DARK_CTRL_FILL, "#000000", "#111827") or border_color.upper() in (INK, "#000000"):
            border_color = DARK_INK
    elif border_color == "#FFFFFF" and fill_color == "#FFFFFF" and "borderColor" not in ov:
        border_color = INK
    border_width = ov.get("borderWidth", st["barStrokeWidth"])
    border_style = ov.get("borderStyle", st["barBorderStyle"])
    raw_shape = ov.get("pointShape", st["pointShape"])
    if raw_shape == "by_group":
        shapes = palette.get("pointShapes", POINT_SHAPES)
        point_shape = shapes[pal_idx % len(shapes)]
    else:
        point_shape = raw_shape
    point_size = ov.get("pointSize", st["pointSize"])
    point_opacity = ov.get("pointOpacity", st["pointOpacity"])
    raw_pfc = ov.get("pointFillColor", st["pointFillColor"])
    point_border = ov.get("pointBorderColor", st["pointBorderColor"])
    point_bw = ov.get("pointBorderWidth", st["pointBorderWidth"])
    bar_lum = _rel_luminance(fill_color)
    bar_chroma = _chroma(fill_color)
    if raw_pfc is None:
        if bar_lum < 0.06 or (bar_lum < 0.12 and bar_chroma < 0.12):
            # Pure black / ultra-dark neutral bar: high-contrast white-core dot with crisp dark border.
            point_fill = "#FFFFFF"
            if "pointBorderColor" not in ov:
                point_border = "#FFFFFF" if point_shape == "cross" else INK
            if "pointBorderWidth" not in ov:
                point_bw = max(1.2, point_bw)
        else:
            point_fill = _contrast_point_color(fill_color)
            if _wcag_contrast(point_fill, fill_color) < 3.0 or bar_lum < 0.42:
                if "pointBorderColor" not in ov:
                    point_border = "#FFFFFF"
                if "pointBorderWidth" not in ov:
                    point_bw = max(1.2, point_bw)
    elif raw_pfc == "match_bar":
        point_fill = (DARK_INK if dark_preview else INK) if fill_color == "#FFFFFF" else fill_color
        if _wcag_contrast(point_fill, fill_color) < 3.0 or bar_lum < 0.42:
            if "pointBorderColor" not in ov:
                point_border = "#FFFFFF"
            if "pointBorderWidth" not in ov:
                point_bw = max(1.2, point_bw)
    else:
        point_fill = raw_pfc
        if _wcag_contrast(point_fill, fill_color) < 3.0:
            if "pointBorderColor" not in ov:
                point_border = "#FFFFFF"
            if "pointBorderWidth" not in ov:
                point_bw = max(1.2, point_bw)
    if point_fill == "#FFFFFF" and (point_border == "#FFFFFF" or not point_bw) and point_shape != "cross":
        point_border, point_bw = INK, max(0.9, point_bw)
    line_color = ov.get("lineColor", ov.get("borderColor", fill_color))
    if line_color == "match_fill":
        line_color = fill_color
    if dark_preview and "lineColor" not in ov and line_color.upper() in (INK, "#000000"):
        line_color = DARK_INK
    eb_color = ov.get("errorBarColor", st["errorBarColor"])
    if dark_preview and "errorBarColor" not in ov:
        eb_color = _map_dark_ink(eb_color)
    eb_width = ov.get("errorBarWidth", st["errorBarWidth"])
    return dict(
        lineColor=(DARK_INK if dark_preview else INK) if line_color == "#FFFFFF" else line_color,
        lineWidth=ov.get("lineWidth", ov.get("borderWidth", st["lineWidth"])),
        lineStyle=ov.get("lineStyle", ov.get("borderStyle", st["barBorderStyle"])),
        fillColor=fill_color,
        fillOpacity=fill_opacity,
        pattern=pattern,
        patternColor=pattern_color,
        borderColor=border_color,
        borderWidth=border_width,
        borderStyle=border_style,
        pointShape=point_shape,
        pointSize=point_size,
        pointOpacity=point_opacity,
        pointFillColor=point_fill,
        pointBorderColor=point_border,
        pointBorderWidth=point_bw,
        errorBarColor=eb_color,
        errorBarWidth=eb_width,
        isControl=is_ctrl,
        hasOverride=bool(ov),
    )


def _format_power_tick(base, exp_int):
    if base == 10:
        if -2 <= exp_int <= 4:
            return "%g" % (10 ** exp_int)
        return f"10^{{{exp_int}}}"
    return f"2^{{{exp_int}}}"


def _infer_tick_decimals(ticks, setting="auto"):
    if isinstance(setting, int) and not isinstance(setting, bool) and setting in (0, 1, 2, 3):
        return setting
    if len(ticks) < 2:
        return 0
    steps = [abs(ticks[i + 1] - ticks[i]) for i in range(len(ticks) - 1) if abs(ticks[i + 1] - ticks[i]) > 1e-12]
    if not steps:
        return 0
    step = min(steps)
    for d in range(5):
        if abs(step * (10 ** d) - round(step * (10 ** d))) < 1e-7:
            return d
    return 2


def _fmt_tick_val(val, decimals):
    if abs(val) < 1e-12:
        val = 0.0
    if decimals == 0:
        return "%d" % round(val)
    return f"{val:.{decimals}f}"


def _build_axis_scale(extent, ya, p_len, p_start, p_end, invert=True):
    """Build linear / log10 / log2 / 2-segment broken axis mapper."""
    notices = []
    scale = ya.get("scale", "linear")
    if scale in ("log10", "log2") and min(extent) <= 0:
        notices.append("数据包含 ≤ 0 的值，Y 轴已自动回退为线性刻度")
        scale = "linear"
    if scale in ("log10", "log2"):
        if ya.get("breakEnabled"):
            notices.append("对数轴不支持断轴，已忽略断轴设置")
        base = 10.0 if scale == "log10" else 2.0
        lfn = math.log10 if scale == "log10" else math.log2
        p_lo = int(math.floor(lfn(min(extent))))
        p_hi = int(math.ceil(lfn(max(extent))))
        if ya.get("mode") == "manual" and ya.get("min") is not None and ya.get("max") is not None:
            if ya["min"] > 0 and ya["max"] > ya["min"]:
                p_lo = int(math.floor(lfn(ya["min"])))
                p_hi = int(math.ceil(lfn(ya["max"])))
        if p_hi <= p_lo:
            p_hi = p_lo + 1
        span = float(p_hi - p_lo)

        def mapper(v):
            vv = max(base ** p_lo, float(v)) if v > 0 else base ** p_lo
            frac = (lfn(vv) - p_lo) / span
            return (p_end - frac * p_len) if invert else (p_start + frac * p_len)

        ticks = [base ** k for k in range(p_lo, p_hi + 1)]
        tick_labels = {t: _format_power_tick(int(base), k) for k, t in zip(range(p_lo, p_hi + 1), ticks)}
        minor_vals = []
        if scale == "log10":
            for k in range(p_lo, p_hi):
                for m in range(2, 10):
                    minor_vals.append((10 ** k) * m)
        return dict(
            scale=scale, low=base ** p_lo, high=base ** p_hi, ticks=ticks,
            tickLabels=tick_labels, minorTicks=minor_vals, map=mapper,
            broken=False, breakInfo=None, notices=notices, baseVal=base ** p_lo,
        )

    low, high, ticks = nice_axis(min(extent), max(extent))
    if ya.get("mode") == "manual":
        low, high = ya.get("min"), ya.get("max")
        if low is None or high is None or low >= high:
            raise ValueError("invalid_y_range")
        if min(extent) < low or max(extent) > high:
            raise ValueError("y_range_does_not_cover_data")
        step = ya.get("step") if ya.get("step") is not None else (high - low) / 5
        if step <= 0 or (high - low) / step > 50:
            raise ValueError("invalid_y_range")
        ticks = [low + j * step for j in range(int((high - low) / step + 1e-9) + 1)]
    if high == low:
        low, high = min(extent), max(extent)
        ticks = [low, high]

    bf, bt = ya.get("breakFrom"), ya.get("breakTo")
    use_break = bool(ya.get("breakEnabled")) and bf is not None and bt is not None and low < bf < bt < high
    if ya.get("breakEnabled") and not use_break:
        notices.append("断轴区间不在当前数据范围内，已忽略断轴")

    if use_break:
        if any(bf < value < bt for value in extent):
            notices.append("数据或误差范围落入断轴区间，区间内部分已隐藏")
        gap_px = p_len * float(ya.get("breakGapPct", 8)) / 100.0
        usable = max(40.0, p_len - gap_px)
        low_span = bf - low
        high_span = high - bt
        raw_low_px = usable * (low_span / max(1e-9, low_span + high_span))
        h_low = max(usable * 0.25, min(usable * 0.75, raw_low_px))
        h_high = usable - h_low
        if invert:
            y_low_top = p_end - h_low
            y_high_bot = y_low_top - gap_px

            def mapper(v):
                if v <= bf:
                    return p_end - (v - low) / max(1e-9, low_span) * h_low
                if v >= bt:
                    return y_high_bot - (v - bt) / max(1e-9, high_span) * h_high
                return (y_low_top + y_high_bot) / 2.0

            b_info = dict(gapPx=gap_px, lowEdge=y_low_top, highEdge=y_high_bot, bf=bf, bt=bt)
        else:
            x_low_end = p_start + h_low
            x_high_start = x_low_end + gap_px

            def mapper(v):
                if v <= bf:
                    return p_start + (v - low) / max(1e-9, low_span) * h_low
                if v >= bt:
                    return x_high_start + (v - bt) / max(1e-9, high_span) * h_high
                return (x_low_end + x_high_start) / 2.0

            b_info = dict(gapPx=gap_px, lowEdge=x_low_end, highEdge=x_high_start, bf=bf, bt=bt)

        _, _, lt = nice_axis(low, bf)
        _, _, ut = nice_axis(bt, high)
        lo_ticks = [t for t in lt if low - 1e-9 <= t <= bf + 1e-9]
        hi_ticks = [t for t in ut if bt - 1e-9 <= t <= high + 1e-9]

        def prune(tlist):
            kept = []
            for tv in tlist:
                pos = mapper(tv)
                if not kept or abs(pos - mapper(kept[-1])) >= 16.0:
                    kept.append(tv)
            return kept

        lo_ticks = prune(lo_ticks) or [low, bf]
        hi_ticks = prune(hi_ticks) or [bt, high]
        all_t = sorted(set(lo_ticks + hi_ticks))
        td_lo = _infer_tick_decimals(lo_ticks, ya.get("tickDecimals", "auto"))
        td_hi = _infer_tick_decimals(hi_ticks, ya.get("tickDecimals", "auto"))
        td_all = max(td_lo, td_hi) if ya.get("tickDecimals", "auto") != "auto" else td_lo
        labels_map = {t: _fmt_tick_val(t, td_lo if t <= bf + 1e-9 else td_hi) for t in all_t}
        return dict(
            scale="linear", low=low, high=high, ticks=all_t,
            tickLabels=labels_map, minorTicks=[], map=mapper,
            broken=True, breakInfo=b_info, notices=notices, baseVal=low,
        )

    def mapper(v):
        frac = (v - low) / max(1e-9, high - low)
        return (p_end - frac * p_len) if invert else (p_start + frac * p_len)

    td = _infer_tick_decimals(ticks, ya.get("tickDecimals", "auto"))
    return dict(
        scale="linear", low=low, high=high, ticks=ticks,
        tickLabels={t: _fmt_tick_val(t, td) for t in ticks}, minorTicks=[], map=mapper,
        broken=False, breakInfo=None, notices=notices, baseVal=0.0,
    )


def _draw_break_slashes(parent, cx, cy, is_horizontal=False, half_len=6.5, color=INK, stroke_w=1.4):
    """Prism-style crisp // double-slash break mark."""
    if not is_horizontal:
        for dy in (-2.5, 2.5):
            line(parent, cx - half_len, cy + dy + 2.5, cx + half_len, cy + dy - 2.5, color, stroke_w)
    else:
        for dx in (-2.5, 2.5):
            line(parent, cx + dx - 2.5, cy - half_len, cx + dx + 2.5, cy + half_len, color, stroke_w)


def _tick_offsets(direction, length):
    if direction == "none":
        return (0.0, 0.0)
    if direction == "in":
        return (0.0, length)
    if direction == "both":
        return (-length * 0.6, length * 0.6)
    return (-length, 0.0)


def _render_frame(parent, x0, x1, top, bottom, frame_style, color, width, broken_info=None, horiz=False):
    if frame_style == "none":
        return
    off = 6.0 if frame_style == "offset_xy" else 0.0
    cap = {"stroke_linecap": "round"} if width >= 2.0 else {}
    if not broken_info:
        line(parent, x0, top, x0, bottom - off if (frame_style == "offset_xy" and not horiz) else bottom,
             color, width, data_role="y-axis", **cap)
    elif not horiz:
        line(parent, x0, top, x0, broken_info["highEdge"], color, width, data_role="y-axis", **cap)
        line(parent, x0, broken_info["lowEdge"], x0, bottom, color, width, **cap)
        _draw_break_slashes(parent, x0, (broken_info["lowEdge"] + broken_info["highEdge"]) / 2.0, False, 6.5, color, width)
    else:
        line(parent, x0, top, x0, bottom, color, width, data_role="y-axis", **cap)
    if frame_style == "left_only":
        return
    if not broken_info or not horiz:
        line(parent, x0 + off if (frame_style == "offset_xy" and not horiz) else x0, bottom, x1, bottom,
             color, width, data_role="x-axis", **cap)
    else:
        line(parent, x0, bottom, broken_info["lowEdge"], bottom, color, width, data_role="x-axis", **cap)
        line(parent, broken_info["highEdge"], bottom, x1, bottom, color, width, **cap)
        _draw_break_slashes(parent, (broken_info["lowEdge"] + broken_info["highEdge"]) / 2.0, bottom, True, 6.5, color, width)
    if frame_style == "closed_box":
        line(parent, x0, top, x1, top, color, width, **cap)
        line(parent, x1, top, x1, bottom, color, width, **cap)


def _draw_legend_swatch(parent, x, y, rs, shape_kind, is_bar_like, defs_el, graph_id, gkey, pat_cache, point_lw):
    fill = rs["fillColor"]
    if is_bar_like:
        sw_w = 34 if shape_kind == "rect" else 11
        sw_h = 17 if shape_kind == "rect" else 11
        fill_ref = fill
        if rs["pattern"] != "none":
            pid = _ensure_pattern(defs_el, graph_id, gkey, rs["pattern"], rs["patternColor"], fill, pat_cache)
            if pid:
                fill_ref = f"url(#{pid})"
        node(parent, "rect", x=x - sw_w / 2.0, y=y - sw_h / 2.0, width=sw_w, height=sw_h,
             fill=fill_ref, fill_opacity=max(0.2, rs["fillOpacity"]) if rs["fillOpacity"] > 0 else 0.0,
             stroke=rs["borderColor"], stroke_width=1.1 if shape_kind == "rect" else max(0.9, rs["borderWidth"] if rs["borderWidth"] > 0 else 0.9),
             **_dash_attr(rs["borderStyle"]))
    else:
        sample = node(parent, "g", data_series_id=gkey, style="cursor:pointer")
        if rs["lineOn"]:
            line(sample, x-17, y, x+17, y, rs["lineColor"], rs["lineWidth"],
                 stroke_opacity=rs["lineOpacity"], **_dash_attr(rs["lineStyle"]))
        mark(sample, x, y, min(7, rs["pointSize"]), rs["pointShape"], rs["pointFillColor"], rs["pointOpacity"],
             point_lw, border_color=rs["pointBorderColor"], border_width=rs["pointBorderWidth"])


def _violin_path(vals, mid, y_fn, max_half_w):
    """Build symmetric SVG path from SciPy gaussian_kde strictly clipped to [min, max]."""
    arr = np.asarray(vals, dtype=float)
    kde = stats.gaussian_kde(arr)
    v_lo, v_hi = float(np.min(arr)), float(np.max(arr))
    ys = np.linspace(v_lo, v_hi, 48)
    ds = kde(ys)
    d_max = float(np.max(ds))
    if d_max <= 0 or not math.isfinite(d_max):
        return None
    half_ws = ds / d_max * max_half_w
    right_pts = [(mid + float(hw), float(y_fn(float(yv)))) for yv, hw in zip(ys, half_ws)]
    left_pts = [(mid - float(hw), float(y_fn(float(yv)))) for yv, hw in zip(reversed(ys), reversed(half_ws))]
    cmds = [f"M{right_pts[0][0]:.2f},{right_pts[0][1]:.2f}"]
    cmds.extend(f"L{px:.2f},{py:.2f}" for px, py in right_pts[1:])
    cmds.extend(f"L{px:.2f},{py:.2f}" for px, py in left_pts)
    cmds.append("Z")
    return " ".join(cmds)


def effective_overrides(style):
    result = dict(style.get("seriesOverrides") or {})
    for key, patch in (style.get("plotStyles") or {}).items():
        chart_type, _, gid = key.partition("/")
        if chart_type == style.get("chartType"):
            result[gid] = {**result.get(gid, {}), **patch}
    return result


def draw(s, graph, preview_theme=None, plotted=None):
    t = find(s["tables"], "tableId", graph["tableId"])
    st = graph["style"]
    validate(st, t["kind"])
    a = find(s["analyses"], "analysisId", graph["analysisId"]) if graph.get("analysisId") else {}
    if a and a["tableId"] != t["tableId"]:
        raise ValueError("analysis_table_mismatch")
    notices = []
    if a and (t.get("source") or {}).get("wbPair") and a.get("status") == "ok":
        notices.extend(a.get("notices", []))
    if a and a["status"] != "ok":
        notices.append("分析失效，仅显示数据 · " + ", ".join(a["diagnostics"]))

    eff_theme = preview_theme if preview_theme is not None else st.get("previewTheme", "paper")
    is_dark = _is_dark_theme(eff_theme)
    eff_axis_color = _map_dark_ink(st["axisColor"]) if is_dark else st["axisColor"]
    eff_title_color = _map_dark_ink(st["titleColor"]) if is_dark else st["titleColor"]
    eff_ax_line_color = _map_dark_ink(st["axisLineColor"]) if is_dark else st["axisLineColor"]
    eff_eb_color = _map_dark_ink(st["errorBarColor"]) if is_dark else st["errorBarColor"]
    eff_grid_color = DARK_GRID if (is_dark and st["gridColor"].upper() == "#E2E8F0") else st["gridColor"]
    eff_div_color = DARK_DIV if is_dark else "#CBD5E1"
    eff_sig_ink = DARK_INK if is_dark else INK

    model = GraphModel(graph["graphId"], st["title"])
    model.sync_from_table(KINDS[t["kind"]].from_snapshot(t["layout"]), [c[0] for c in t["columns"]],
                          t["documentVersion"], t["inputDigest"], a.get("resultVersion"))
    graph.update(inputDigest=model.input_digest, dataVersion=model.data_version, resultVersion=model.result_version)
    graph.pop("dirty", None)

    if st["palette"] == "local":
        palette = {"colors": st["localColors"]}
    else:
        palette, st["palette"] = _resolve_palette(st["palette"])
    data = groups(t)
    typ = st["chartType"]
    xy = typ == "xy_line_fit"
    counts = t["kind"]=="contingency"
    percent = counts and st["stackedPercent"]
    stacked = percent or (counts and st["stackedFrequency"])
    aggregate = t.get("entryFormat")=="mean_sd_n"
    if aggregate:
        notices.append("汇总数据没有个体点，仅显示均值和误差棒")
        if typ not in ("bar_only","bar_scatter","scatter_mean"):
            raise ValueError("该图型需要个体数据")
    if counts:
        st=dict(st,yLabel=st["yLabel"] or ("百分比 (%)" if percent else "频数"))
    grouped_line = (typ == "grouped_line") and (t["kind"] == "grouped")
    grouped = counts or typ == "grouped_bar_scatter"
    box = typ == "box_whisker"
    violin = typ == "violin"
    paired = typ == "before_after"
    bar_only = counts or aggregate or typ == "bar_only"
    bar = ("bar" in typ) and not paired
    horiz = (st.get("barOrientation") == "horizontal") and bar and not grouped and not grouped_line and not xy

    xdata = data.pop(next(iter(data)))["points"] if xy else {}
    orig_ids = list(data)
    orig_pos = {gid: i for i, gid in enumerate(orig_ids)}
    # Apply non-destructive groupOrder & hiddenGroups for plotting only.
    overrides = effective_overrides(st)
    st = dict(st, seriesOverrides=overrides)
    if not bar:
        st.update(controlWhiteBar=False, sigLayout="brackets", scatterLayer="above",
                  errorBarDirection="both", barPattern="none", dataLabelMode="none")
    if orig_ids:
        ordered = [gid for gid in st["groupOrder"] if gid in data]
        for gid in orig_ids:
            if gid not in ordered:
                ordered.append(gid)
        hidden_set = set(st["hiddenGroups"])
        visible_ids = [gid for gid in ordered if gid not in hidden_set and overrides.get(gid,{}).get("visible",True)]
        if not visible_ids:
            notices.append("不能隐藏全部组别，已自动保留首组")
            visible_ids = [ordered[0]]
        ids = visible_ids
    else:
        ids = orig_ids
    data_ordered = {gid: data[gid] for gid in ids}
    rows = sorted({r for g in data_ordered.values() for r, _ in g["points"]})
    if grouped or grouped_line:
        rows = [r for r in rows if overrides.get(f"row:{r}",{}).get("visible",True)]
        if not rows:
            raise ValueError("不能隐藏全部行系列")
    bars_sig, nlevels = brackets(a, ids, st, rows if grouped else ()) if (not xy and not grouped_line) else ([], 0)
    log_x = xy and st["xAxis"].get("logScale")
    if log_x and any(x <= 0 for x in xdata.values()):
        notices.append("X 对数轴已跳过 X ≤ 0 的数据点")
    valid_fit = a.get("curveFit") if a.get("status") == "ok" else None
    fits = {f["seriesId"]: f["curvePoints"] for f in (valid_fit or {}).get("seriesFits", [])}

    show_band=st["showConfidenceBand"] and st["showCiBand"]
    caption=""
    if counts and a.get("status")=="ok":
        selected=a["params"].get("selectedGroups") or orig_ids
        if selected!=ids or len(rows)!=t["rowCount"]:
            notices.append("图中行列与检验选择或顺序不一致，已隐藏检验结果")
        else:
            caption="%s   P=%.4g   %s"%(a["values"]["method"],a["values"]["pValue"],a["headline"]["stars"])
    if counts and any((r,1) not in g["points"] for r in rows for g in data_ordered.values()):
        raise ValueError("列联表请填完整，零频数请输入 0")
    if counts and stacked:
        totals={r:float(np.sum([g["points"].get((r,1),0) for g in data_ordered.values()])) for r in rows}
        if percent and not all(totals.values()):
            raise ValueError("百分比图各行合计须大于零")
    series = []
    extent = []
    xs = []
    baseline_val = float(st.get("barBaseline", 0.0))
    log_y = st["yAxis"].get("scale") in ("log10","log2")
    clipped_error = False
    for i, (gid, g) in enumerate(data_ordered.items()):
        oi = orig_pos[gid]
        ov = overrides.get(gid, {})
        if bar:
            rs = _bar_style(st, palette, oi, gid, g["name"], oi == 0,
                                       grouped_mode=grouped, dark_preview=is_dark)
        else:
            rs = _plot_style(st, palette, oi, ov, is_dark)
            if aggregate:
                rs["pointShape"] = "none"
        rs.update(errorBars=ov.get("errorBars", st["errorBars"]),
                  cap=ov.get("errorBarCapWidth", st["errorBarCapWidth"]),
                  lineOpacity=ov.get("lineOpacity", 0.7 if paired else 1),
                  lineOn=(gid in fits and st["showFittedCurve"]) if xy and fits else ov.get("lineOn", True))
        for cid in g["ids"]:
            model.set_style(cid, pointShape="circle" if rs["pointShape"] in ("none", "hollow_circle") else rs["pointShape"],
                            color=rs["fillColor"] if rs["fillColor"] != "#FFFFFF" else rs["borderColor"],
                            pointSize=rs["pointSize"], lineWidth=st["lineWidth"])
        buckets = {}
        for pos, v in g["points"].items():
            if xy and pos not in xdata:
                continue
            if (log_x and xdata[pos] <= 0) or ((grouped or grouped_line) and pos[0] not in rows):
                continue
            key = xdata[pos] if xy else rows.index(pos[0]) if (grouped or grouped_line) else i
            buckets.setdefault(key, []).append(v)
        if aggregate:
            info=summary_input(g)
            buckets={i:[info["mean"]]}
        marks = []
        for key, vals in sorted(buckets.items()):
            if percent:
                vals=[100*vals[0]/totals[rows[key]]]
            if not aggregate:
                info = summary(vals)
            if plotted is not None:
                name = g["name"]
                if grouped or grouped_line:
                    name += " · " + str(t.get("rowLabels", {}).get(str(rows[key]), rows[key]))
                plotted.append((dict(info, name=name, groupId=gid), dict(ov, errorBars=rs["errorBars"]),
                                bool(len(vals)>=3 and float(np.ptp(vals))>1e-12)))
            m = info["mean"]
            e = (info["ci95High"] - m if info["n"] > 1 else 0) if rs["errorBars"] == "ci95" else (info.get(rs["errorBars"]) or 0)
            extent.extend(vals if not grouped_line else [m])
            if grouped_line:
                if e:
                    if log_y and m > 0 and m - e <= 0:
                        clipped_error = True
                    else:
                        extent.append(m - e)
                    extent.append(m + e)
            elif not box and not violin and not paired and not xy:
                err_dir = st.get("errorBarDirection", "auto")
                if err_dir == "up" or (err_dir == "auto" and bar and m >= baseline_val):
                    extent.append(m + e)
                else:
                    if log_y and m > 0 and m-e <= 0:
                        clipped_error = True
                    else:
                        extent.append(m-e)
                    if err_dir != "down" and not (err_dir=="auto" and bar):
                        extent.append(m+e)
            elif xy and e:
                extent.extend([m - e, m + e])
            marks.append((key, vals, info, e, g["points"]))
            xs.append(key)
        curve = [c for c in fits.get(gid, []) if not log_x or c["x"] > 0]
        if not rs["lineOn"]:
            curve = []
        for c in curve:
            extent.append(c["y"])
            if show_band and "low" in c:
                extent.extend([c["low"], c["high"]])
        series.append((gid, g["name"], rs, marks, curve))

    if log_x and not xs:
        raise ValueError("X 对数轴没有可绘制的正数")
    if not extent:
        raise ValueError("empty_graph_data")
    if bar and (not log_y or min(extent) <= 0 or baseline_val > 0):
        extent.append(baseline_val)

    labels = [g["name"] for g in data_ordered.values()]
    if counts:
        ids=["row:"+str(r) for r in rows]
        labels=[t.get("rowLabels",{}).get(str(r),"行 "+str(r)) for r in rows]
        orig_pos={gid:i for i,gid in enumerate(ids)}
        if stacked:
            extent=[0,100 if percent else max(totals.values())]
    elif grouped_line:
        ids = ["row:" + str(r) for r in rows]
        labels = [t.get("rowLabels", {}).get(str(r), "行 " + str(r)) for r in rows]
        orig_pos = {gid: i for i, gid in enumerate(ids)}
    elif grouped:
        by_row = [[] for _ in rows]
        for group_index, (gid, _, _, marks, _) in enumerate(series):
            for row, values, info, error, pts_map in marks:
                by_row[row].append((group_index, values, info, error, pts_map))
        series = []
        for i, row in enumerate(rows):
            name = t.get("rowLabels", {}).get(str(row), "行 " + str(row))
            rs = _bar_style(st, palette, i, f"row:{row}", name, False, grouped_mode=True, dark_preview=is_dark)
            series.append((f"row:{row}", name, rs, by_row[i], []))

    # Collect multi-curve fit summaries for ALL visible fitted XY curves (never drop curves 2..N!).
    fit_summaries = []
    if xy and fits and st["showFitSummary"]:
        fit_by_id = {f["seriesId"]: f for f in (a.get("curveFit") or {}).get("seriesFits", [])}
        series_map = {gid: (nm, rs) for gid, nm, rs, _, _ in series}
        vis_fits = [gid for gid in ids if gid in fit_by_id]
        multi_fits = len(vis_fits) > 1
        for gid in vis_fits:
            fit = fit_by_id[gid]
            nm, rs = series_map[gid]
            parts_txt = []
            if multi_fits:
                parts_txt.append(f"{nm}:")
            if "ic50" in fit:
                parts_txt.append("IC50 = %.5g" % fit["ic50"])
            elif fit.get("model") == "linear_regression":
                params = fit["parameters"]
                parts_txt.append("Y = %.4g X %+.4g" % (params["slope"], params["intercept"]))
            parts_txt.append("R² = %.5g" % fit["r2"])
            fit_summaries.append((gid, rs, "   ".join(parts_txt)))

    dl_mode = st.get("dataLabelMode", "none")
    show_data_labels = (dl_mode != "none") and (bar or box or violin)

    count = len(ids)
    pw = float(st["plotWidth"]) if st.get("plotWidth") is not None else None
    ph = float(st["plotHeight"]) if st.get("plotHeight") is not None else 300.0
    sig_off = float(st.get("sigOffsetY") or 0.0)
    sig_layout = st.get("sigLayout", "brackets")
    show_title = bool(st.get("titleVisible", True)) and bool(str(st.get("title") or "").strip())
    sw_shape = st.get("legendSwatchShape", "square")
    is_rect_leg = (sw_shape == "rect")
    leg_fs = 15.5 if is_rect_leg else 12.0
    leg_sw_w = 34.0 if is_rect_leg or not (bar or box or violin) else 11.0
    leg_row_step = 32 if is_rect_leg else 22
    leg_gap_x = 28.0 if is_rect_leg else 22.0
    show_legend = bool(st["legendOn"])
    leg_pos = st.get("legendPosition", "top_right")
    if leg_pos in ("top_right", "right") and show_legend and series:
        max_leg_w = max((_estimate_text_w(nm, leg_fs) for _, nm, _, _, _ in series), default=48.0)
        right_leg_w = int(math.ceil(max(132.0, leg_gap_x + leg_sw_w + 12.0 + max_leg_w + 22.0)))
    else:
        right_leg_w = 0
    bottom_leg_h = (leg_row_step * math.ceil(len(series) / 4) + 10) if (show_legend and leg_pos == "bottom") else 0
    top_leg_h = (leg_row_step * math.ceil(len(series) / 4)) if (show_legend and leg_pos == "top") else 0

    label_angle = int(st["xAxis"].get("labelAngle", 0))
    max_lbl_len = max((len(str(lb)) for lb in labels), default=4)
    g_fs = float(st["groupLabelFontSize"])
    extra_bottom = 0
    if not horiz and not xy:
        longest = max((_estimate_text_w(lb,g_fs) for lb in labels),default=0)
        extra_bottom = min(260, math.ceil(longest * abs(math.sin(math.radians(label_angle)))))

    left_margin = 96
    if horiz:
        left_margin = int(max(108, min(200, 32 + max_lbl_len * g_fs * 0.72)))
    aspect = st.get("aspectPreset", "standard")
    if pw is not None:
        x0, x1 = left_margin, left_margin + pw
        width = x1 + (28 if aspect == "compact_sci" else 36) + right_leg_w + (26 * nlevels if horiz else 0)
    elif (xy or horiz) and aspect != "standard":
        x0, x1 = left_margin, left_margin + (410 if aspect == "compact_sci" else 680)
        width = x1 + 36 + right_leg_w + (26 * nlevels if horiz else 0)
    elif aspect == "compact_sci" and not xy and not horiz:
        plot_w = max(210, min(680, 44 + count * 98))
        x0, x1 = left_margin, left_margin + plot_w
        width = x1 + 26 + right_leg_w
    elif aspect == "wide" and not xy and not horiz:
        base_w = max(780, left_margin + 36 + count * 176)
        width = base_w + right_leg_w
        x0, x1 = left_margin, width - 36 - right_leg_w
    else:
        base_w = max(640, left_margin + 36 + (count * (max(116, 60 * len(series)) if grouped else 132) if (not xy and not horiz) else 460))
        width = base_w + right_leg_w + (26 * nlevels if horiz else 0)
        x0, x1 = left_margin, width - 36 - right_leg_w - (26 * nlevels if horiz else 0)

    bracket_headroom = 0 if (horiz or (sig_layout == "above_bar" and not grouped)) else 22 * nlevels
    dl_headroom = 20 if (show_data_labels and not horiz) else 0
    summary_headroom = (len(fit_summaries) * 18 + 8) if fit_summaries else (24 if caption else 0)
    base_top = 68 if show_title else 24
    top = base_top + bracket_headroom + dl_headroom + top_leg_h + summary_headroom
    bottom = top + ph
    negative_pad = 0
    if bar and not horiz and not grouped and sig_layout=="above_bar" and bars_sig and min(extent)<baseline_val:
        negative_pad = 22 + 16 * (nlevels-1) + max(0,sig_off)
    label_bottom = bottom + negative_pad
    height = label_bottom + (70 if not st["xLabel"] else 78) + extra_bottom + bottom_leg_h
    if show_legend and leg_pos in ("top_right", "right") and series:
        leg_need_h = top + 14 + len(series) * leg_row_step + 12
        if leg_need_h > height:
            height = leg_need_h

    # Build value axis scale (vertical Y for normal plots, horizontal X for horiz bars).
    if horiz:
        axis_info = _build_axis_scale(extent, st["yAxis"], x1 - x0, x0, x1, invert=False)
    else:
        axis_info = _build_axis_scale(extent, st["yAxis"], ph, top, bottom, invert=True)
    notices.extend(axis_info["notices"])

    val_map = axis_info["map"]
    ticks = axis_info["ticks"]
    tick_labels = axis_info["tickLabels"]
    minor_ticks = axis_info["minorTicks"]
    broken_info = axis_info["breakInfo"]
    val_base = max(axis_info["low"], baseline_val) if axis_info["scale"] in ("log10", "log2") else baseline_val
    log_active = axis_info["scale"] in ("log10","log2")
    if clipped_error and log_active:
        notices.append("误差下限 ≤ 0，对数轴仅裁去下端帽")
    # Group spacing with optional dividers adding extra visual gap.
    divider_set = set(st.get("groupDividers") or [])
    div_extra = 22.0
    div_indices = [i for i in range(1, count) if not xy and ids[i] in divider_set]
    total_div_gap = div_extra * len(div_indices)
    axis_span = (ph if horiz else (x1 - x0))
    pitch = (axis_span - total_div_gap) / max(1, count)
    slot = pitch / len(series) if grouped and not stacked else pitch

    def center(i):
        prior_divs = sum(1 for di in div_indices if di <= i)
        if horiz:
            return top + prior_divs * div_extra + pitch * (i + 0.5)
        return x0 + prior_divs * div_extra + pitch * (i + 0.5)

    def divider_pos(di):
        prior_divs = sum(1 for d in div_indices if d < di)
        if horiz:
            return top + prior_divs * div_extra + pitch * di + div_extra / 2.0
        return x0 + prior_divs * div_extra + pitch * di + div_extra / 2.0

    font_stack = _font_stack(st["fontFamily"])
    root = ET.Element("g", fill=eff_axis_color, attrib={"font-family": font_stack})
    defs_el = ET.Element("defs")
    pat_cache = set()
    gid_self = graph["graphId"]

    if show_title:
        title_cx = (x0 + x1) / 2.0 if (show_legend and leg_pos in ("top_right", "right")) else width / 2.0
        text(root, title_cx, 28, st["title"], st["titleFontSize"],
             fill=eff_title_color, font_weight="bold" if st["titleBold"] else "normal",
             data_role="chart-title", style="cursor:text")

    if fit_summaries:
        max_tw = max(_estimate_text_w(f_txt, 12.5) for _, _, f_txt in fit_summaries)
        start_x = max(x0 + 12.0, (x0 + x1) / 2.0 - max_tw / 2.0 - 4.0)
        for idx_f, (f_sid, key, f_txt) in enumerate(fit_summaries):
            fy = top - 10 - (len(fit_summaries) - 1 - idx_f) * 18
            mark(root, start_x, fy - 4, 3.5, key["pointShape"] if key["pointShape"] != "none" else "circle",
                 key["pointFillColor"], role="fit-summary-dot", border_color=key["pointBorderColor"],
                 border_width=key["pointBorderWidth"], extra_attrs={"data_series_id": f_sid})
            text(root, start_x + 10.0, fy, f_txt, 12.5, "start",
                 fill=eff_axis_color, data_role="fit-summary", data_series_id=f_sid)
    elif caption:
        text(root, (x0 + x1) / 2, top - 18, caption, 14, fill=eff_axis_color,
             data_role="test-summary" if counts else "fit-summary")
    ax_color = eff_ax_line_color
    ax_w = st["axisLineWidth"]
    ax_cap = {"stroke_linecap": "round"} if ax_w >= 2.0 else {}
    tick_weight = "bold" if st.get("tickBold", False) else "normal"
    t_out, t_in = _tick_offsets(st["tickDirection"], float(st["tickLength"]))
    t_fs = st["tickFontSize"]
    g_w_attrs = _dash_attr(st["gridStyle"])

    # Value ticks & gridlines.
    max_tick = max(ticks) if ticks else None
    if horiz:
        for tick in ticks:
            px = val_map(tick)
            if st["showGrid"]:
                line(root, px, top, px, bottom, eff_grid_color, 1.0, **g_w_attrs)
            line(root, px, bottom - t_in, px, bottom - t_out, ax_color, ax_w, **ax_cap)
            extra_tick = {"data_role": "y-tick-max", "style": "cursor:text"} if (max_tick is not None and abs(tick - max_tick) <= 1e-9) else {}
            text(root, px, bottom + max(18, t_fs + 6), tick_labels[tick], t_fs, "middle", fill=eff_axis_color, font_weight=tick_weight, **extra_tick)
    else:
        for tick in ticks:
            py = val_map(tick)
            if st["showGrid"]:
                line(root, x0, py, x1, py, eff_grid_color, 1.0, **g_w_attrs)
            line(root, x0 + t_out, py, x0 + t_in, py, ax_color, ax_w, **ax_cap)
            extra_tick = {"data_role": "y-tick-max", "style": "cursor:text"} if (max_tick is not None and abs(tick - max_tick) <= 1e-9) else {}
            text(root, x0 - max(10, abs(t_out) + 5), py + t_fs * 0.35, tick_labels[tick], t_fs, "end", fill=eff_axis_color, font_weight=tick_weight, **extra_tick)
        # Minor ticks (linear or log10 sub-decades).
        if axis_info["scale"] == "log10" and st["minorTickCount"] > 0:
            for mv in minor_ticks:
                py = val_map(mv)
                line(root, x0 + t_out * 0.55, py, x0 + t_in * 0.55, py, ax_color, max(0.8, ax_w * 0.75))
        elif st["minorTickCount"] > 0 and not broken_info and len(ticks) >= 2:
            mt_n = st["minorTickCount"]
            for idx_t in range(len(ticks) - 1):
                a_t, b_t = ticks[idx_t], ticks[idx_t + 1]
                for sub_i in range(1, mt_n + 1):
                    mv = a_t + (b_t - a_t) * sub_i / (mt_n + 1)
                    py = val_map(mv)
                    line(root, x0 + t_out * 0.55, py, x0 + t_in * 0.55, py, ax_color, max(0.8, ax_w * 0.75))

    # Axis titles.
    ax_weight = "bold" if st["axisLabelBold"] else "normal"
    if horiz:
        text(root, (x0 + x1) / 2, height - 14 - bottom_leg_h, st["yLabel"], st["axisLabelFontSize"],
             fill=eff_axis_color, font_weight=ax_weight, data_role="y-axis-title", style="cursor:text")
        text(root, 0, 0, st["xLabel"], st["axisLabelFontSize"],
             fill=eff_axis_color, font_weight=ax_weight, data_role="x-axis-title", style="cursor:text",
             transform=f"translate(22 {(top + bottom) / 2}) rotate(-90)")
    else:
        text(root, (x0 + x1) / 2, height - 14 - bottom_leg_h, st["xLabel"], st["axisLabelFontSize"],
             fill=eff_axis_color, font_weight=ax_weight, data_role="x-axis-title", style="cursor:text")
        text(root, 0, 0, st["yLabel"], st["axisLabelFontSize"],
             fill=eff_axis_color, font_weight=ax_weight, data_role="y-axis-title", style="cursor:text",
             transform=f"translate(24 {(top + bottom) / 2}) rotate(-90)")

    # Group dividers (faint dashed lines left of marked groups).
    for di in div_indices:
        dp = divider_pos(di)
        if horiz:
            line(root, x0, dp, x1, dp, eff_div_color, 1.0, stroke_dasharray="4,4", data_role="group-divider")
        else:
            line(root, dp, top, dp, bottom, eff_div_color, 1.0, stroke_dasharray="4,4", data_role="group-divider")

    if bar and axis_info["low"] < val_base < axis_info["high"]:
        if horiz:
            line(root, val_map(val_base), top, val_map(val_base), bottom, ax_color, 1.2, data_role="bar-baseline")
        else:
            line(root, x0, val_map(val_base), x1, val_map(val_base), ax_color, 1.2, data_role="bar-baseline")

    # Category / X ticks & labels.
    x_fn = None
    x_axis_meta = None
    if xy:
        ax = st["xAxis"]
        logscale = ax.get("logScale")
        transform = math.log10 if logscale else float
        if logscale and min(xs) <= 0:
            raise ValueError("logX 要求正剂量")
        mn, mx = transform(min(xs)), transform(max(xs))
        if ax.get("mode") == "manual" and ax.get("min") is not None and ax.get("max") is not None:
            mn, mx = transform(ax["min"]), transform(ax["max"])
            if mn > transform(min(xs)) or mx < transform(max(xs)) or mn >= mx:
                raise ValueError("invalid_x_range")
        if mx == mn:
            mn, mx = mn - 1, mx + 1

        def x_fn(u):
            return x0 + 12 + (x1 - x0 - 24) * (transform(u) - mn) / (mx - mn)

        if logscale and ax.get("mode") != "manual":
            mn,mx = math.floor(mn),math.ceil(mx)
        x_axis_meta = (mn, mx, bool(logscale), transform)
        if logscale:
            xticks = range(math.ceil(mn), math.floor(mx)+1, max(1, math.ceil((mx-mn)/9)))
            if len(xticks) < 2:
                xticks = np.linspace(mn, mx, 4)
        else:
            xticks = np.linspace(mn, mx, 6)
        for val in xticks:
            u = 10 ** val if logscale else val
            px = x_fn(u)
            line(root, px, bottom - t_in, px, bottom - t_out, ax_color, ax_w, **ax_cap)
            text(root, px, bottom + max(18, t_fs + 6), "%.4g" % u, t_fs, data_role="x-tick", fill=eff_axis_color, font_weight=tick_weight)
    elif horiz:
        for i, name in enumerate(labels):
            cy = center(i)
            line(root, x0 + t_out, cy, x0 + t_in, cy, ax_color, ax_w, **ax_cap)
            text(root, x0 - max(10, abs(t_out) + 5), cy + g_fs * 0.35, name, g_fs, "end",
                 fill=eff_axis_color, font_weight="bold" if st.get("tickBold") else "600",
                 data_role="group-label", data_group_id=ids[i], data_group_index=i, style="cursor:text")
    else:
        lbl_weight = "bold" if st.get("tickBold") else "600"
        for i, name in enumerate(labels):
            cx = center(i)
            line(root, cx, bottom - t_in, cx, bottom - t_out, ax_color, ax_w, **ax_cap)
            if label_angle == 45:
                ly_rot = label_bottom + max(18, abs(t_out) + 11)
                text(root, cx + 4, ly_rot, name, g_fs, "end",
                     fill=eff_axis_color, font_weight=lbl_weight,
                     transform=f"rotate(-45 {cx + 4:.2f} {ly_rot:.2f})",
                     data_role="group-label", data_group_id=ids[i], data_group_index=i, style="cursor:text")
            elif label_angle == 90:
                text(root, cx + g_fs * 0.35, label_bottom + max(16, abs(t_out) + 8), name, g_fs, "end",
                     fill=eff_axis_color, font_weight=lbl_weight,
                     transform=f"rotate(-90 {cx + g_fs * 0.35:.2f} {label_bottom + max(16, abs(t_out) + 8):.2f})",
                     data_role="group-label", data_group_id=ids[i], data_group_index=i, style="cursor:text")
            else:
                text(root, cx, label_bottom + max(20, abs(t_out) + g_fs + 4), name, g_fs, "middle",
                     fill=eff_axis_color, font_weight=lbl_weight,
                     data_role="group-label", data_group_id=ids[i], data_group_index=i, style="cursor:text")

    eb_dir = st.get("errorBarDirection", "auto")
    eb_cap = st.get("errorBarCapWidth", 7)
    lw = st["lineWidth"]
    pts_group = node(root, "g", data_role="points")
    bars_group = node(root, "g", data_role="series-bars")
    eb_group = node(root, "g", data_role="error-bars")
    if broken_info:
        clip_id = "break-" + hashlib.sha256(gid_self.encode()).hexdigest()[:16]
        clip = node(defs_el, "clipPath", id=clip_id)
        lo,hi = sorted((broken_info["lowEdge"],broken_info["highEdge"]))
        if horiz:
            node(clip,"rect",x=0,y=0,width=lo,height=height)
            node(clip,"rect",x=hi,y=0,width=width-hi,height=height)
        else:
            node(clip,"rect",x=0,y=0,width=width,height=lo)
            node(clip,"rect",x=0,y=hi,width=width,height=height-hi)
        for layer in (pts_group,bars_group,eb_group):
            layer.set("clip-path",f"url(#{clip_id})")
        slash_group = node(root,"g",data_role="bar-breaks")
    # Paired lines layer for before_after.
    if paired and len(series) >= 2:
        pair_g = node(bars_group, "g", data_role="pair-lines")
        row_keys = sorted({pos for gid in ids for pos in data_ordered[gid]["points"]})
        for row_index, rk in enumerate(row_keys):
            pts_seq = []
            for i, gid in enumerate(ids):
                g_pts = data_ordered[gid]["points"]
                if rk in g_pts:
                    pts_seq.append((i, center(i), val_map(g_pts[rk])))
            for (left,x,y),(right,u,v) in zip(pts_seq,pts_seq[1:]):
                # A segment belongs to its starting group. Respect older end-only line edits.
                styled = ("lineColor", "lineWidth", "lineStyle", "lineOpacity")
                end_only = any(k in overrides.get(ids[right], {}) for k in styled) and not any(k in overrides.get(ids[left], {}) for k in styled)
                owner = right if end_only else left
                if "lineColors" in palette and not any(
                        k in overrides.get(ids[j], {}) for j in (left, right) for k in ("lineColor", "lineStyle")):
                    # Alternate endpoint keys so a two-group print still distinguishes adjacent pairs.
                    owner = right if row_index % 2 else left
                rs = series[owner][2]
                node(pair_g,"path",d=f"M{x:.2f},{y:.2f} L{u:.2f},{v:.2f}",
                     stroke=rs["lineColor"],stroke_opacity=rs["lineOpacity"],stroke_width=rs["lineWidth"],data_series_id=ids[owner],
                     fill="none",data_role="pair-line",**_dash_attr(rs["lineStyle"]))

    violin_fallback_warned = False
    cap_top_by_idx = {}
    stack_height = [0.0]*count
    negative = set()
    plotted_pts = []
    bar_rects = []
    dl_group = node(root, "g", data_role="data-labels") if show_data_labels else None
    min_dl_y = float(top)
    for i, (gkey, name, rs, marks, curve) in enumerate(series):
        ov = overrides.get(gkey, {})
        if not bar:
            eb_cap = rs["cap"]
        if grouped_line:
            line_col = rs["lineColor"]
            eb_col = rs["errorBarColor"]
            path_pts = [(center(key), val_map(d["mean"])) for key, _, d, _, _ in marks]
            if len(path_pts) >= 2:
                plotted_pts.extend(path_pts)
                node(bars_group, "path", d="M" + " L".join(points([pt]) for pt in path_pts),
                     stroke=line_col, stroke_width=rs["lineWidth"], fill="none",
                     stroke_linejoin="round", stroke_linecap="round" if rs["lineStyle"] == "solid" else "butt",
                     data_role="grouped-line", data_series_id=gkey, data_series_name=name,
                     **_dash_attr(rs["lineStyle"]))
            gl_cap = eb_cap
            for key, vals, d, e, _ in marks:
                mx = center(key)
                m = d["mean"]
                my = val_map(m)
                plotted_pts.append((mx, my))
                if e:
                    up_only = (eb_dir == "up")
                    down_only = (eb_dir == "down")
                    lo_v = m if up_only else (m - e)
                    hi_v = m if down_only else (m + e)
                    if log_active:
                        lo_v = max(axis_info["low"], lo_v)
                    line(eb_group, mx, val_map(lo_v), mx, val_map(hi_v), eb_col, rs["errorBarWidth"], stroke_linecap="round")
                    caps = [hi_v] if up_only else ([lo_v] if down_only else [lo_v, hi_v])
                    for cv in caps:
                        if log_active and cv <= 0:
                            continue
                        line(eb_group, mx - gl_cap, val_map(cv), mx + gl_cap, val_map(cv), eb_col, rs["errorBarWidth"], stroke_linecap="round")
                if rs["pointShape"] != "none":
                    pt_sz = rs["pointSize"]
                    mark(pts_group, mx, my, pt_sz, rs["pointShape"],
                         rs["pointFillColor"], rs["pointOpacity"], lw, role="point",
                         border_color=rs["pointBorderColor"], border_width=rs["pointBorderWidth"],
                         extra_attrs={"data_series_id": gkey, "data_time_index": key})
            continue
        if xy:
            if curve and show_band and "low" in curve[0]:
                band = [(x_fn(z["x"]), val_map(z["low"])) for z in curve] + [(x_fn(z["x"]), val_map(z["high"])) for z in reversed(curve)]
                node(bars_group,"path",d="M"+points(band)+" Z",fill=rs["lineColor"],fill_opacity=.14,data_role="ci-band",data_series_id=gkey)
            path_pts = [(x_fn(c["x"]), val_map(c["y"])) for c in curve] or [(x_fn(key), val_map(d["mean"])) for key, _, d, _, _ in marks]
            if rs["lineOn"] and len(path_pts) > 1:
                plotted_pts.extend(path_pts[::max(1, len(path_pts) // 25)])
                node(bars_group, "path", d="M" + " L".join(points([pt]) for pt in path_pts),
                     stroke=rs["lineColor"], stroke_width=rs["lineWidth"], fill="none", data_role="xy-line", data_series_id=gkey, **_dash_attr(rs["lineStyle"]))
        for key, vals, d, e, _ in marks:
            mid = x_fn(key) if xy else (center(key) + (i - (len(series) - 1) / 2) * slot if grouped else center(i))
            m = d["mean"]
            if stacked:
                mid=center(key)
                val_base=stack_height[key]
                stack_height[key]+=m
                m=stack_height[key]
            w_bar = slot * (st["barWidthPct"] if bar else ov.get("widthPct", st["barWidthPct"])) / 100.0
            if xy and e:
                lo = max(axis_info["low"], m-e) if log_active else m-e
                line(eb_group, mid, val_map(lo), mid, val_map(m+e), rs["errorBarColor"], rs["errorBarWidth"], data_series_id=gkey)
                for cv in (lo, m+e):
                    line(eb_group, mid-eb_cap, val_map(cv), mid+eb_cap, val_map(cv), rs["errorBarColor"], rs["errorBarWidth"], data_series_id=gkey)
            eff_cap = min(eb_cap, w_bar * 0.44) if eb_cap > 12 else eb_cap
            gi = key if (grouped and isinstance(key, int)) else i
            g_attrs = {"data_group_id": ids[gi], "data_group_name": labels[gi], "data_group_index": gi,
                       "data_palette_index": orig_pos[ids[gi]] % len(palette["colors"])} if (not xy and 0 <= gi < len(ids)) else {}
            if counts:
                g_attrs.update(data_outcome_id=gkey, data_outcome_name=name, data_value=d["mean"],
                               data_palette_index=i % len(palette["colors"]))
            elif grouped:
                group_ov = overrides.get(ids[gi],{})
                if group_ov:
                    merged = {**group_ov, **overrides.get(gkey,{})}
                    rs = _bar_style(dict(st,seriesOverrides={gkey:merged}),palette,i,gkey,name,False,True,dark_preview=is_dark)
                else:
                    rs = series[i][2]
            if m < val_base:
                negative.add(gi)
            fill_ref = rs["fillColor"]
            if (bar or box or violin) and rs["pattern"] != "none":
                pat_id = _ensure_pattern(defs_el, gid_self, gkey, rs["pattern"], rs["patternColor"], rs["fillColor"], pat_cache)
                if pat_id:
                    fill_ref = f"url(#{pat_id})"
            bs_w = rs["borderWidth"]
            bs_dash = _dash_attr(rs["borderStyle"])
            stroke_col = rs["borderColor"] if bs_w > 0 else "none"

            if bar:
                if horiz:
                    bx = min(val_map(m), val_map(val_base))
                    bw = abs(val_map(m) - val_map(val_base))
                    bar_rects.append((bx, mid - w_bar / 2, max(0.5, bw), w_bar))
                    node(bars_group, "rect", x=bx, y=mid - w_bar / 2, width=max(0.5, bw), height=w_bar,
                         fill=fill_ref, fill_opacity=rs["fillOpacity"],
                         stroke=stroke_col, stroke_width=bs_w, **bs_dash, data_role="bar", **g_attrs)
                    if broken_info and min(bx, bx + bw) < broken_info["lowEdge"] and max(bx, bx + bw) > broken_info["highEdge"]:
                        _draw_break_slashes(slash_group, (broken_info["lowEdge"] + broken_info["highEdge"]) / 2.0, mid, True, w_bar * 0.48, rs["borderColor"], max(1.0, bs_w * 0.85))
                else:
                    by = min(val_map(m), val_map(val_base))
                    bh = abs(val_map(m) - val_map(val_base))
                    bar_rects.append((mid - w_bar / 2, by, w_bar, max(0.5, bh)))
                    plotted_pts.append((mid, by))
                    node(bars_group, "rect", x=mid - w_bar / 2, y=by, width=w_bar, height=max(0.5, bh),
                         fill=fill_ref, fill_opacity=rs["fillOpacity"],
                         stroke=stroke_col, stroke_width=bs_w, **bs_dash, data_role="bar", **g_attrs)
                    if broken_info and by < broken_info["highEdge"] and (by + bh) > broken_info["lowEdge"]:
                        _draw_break_slashes(slash_group, mid, (broken_info["lowEdge"] + broken_info["highEdge"]) / 2.0, False, w_bar * 0.48, rs["borderColor"], max(1.0, bs_w * 0.85))
                cap_edge = val_map(m)
                if e:
                    up_only = eb_dir=="up" or (eb_dir=="auto" and m>=val_base)
                    down_only = eb_dir=="down" or (eb_dir=="auto" and m<val_base)
                    lo_v, hi_v = m if up_only else m-e, m if down_only else m+e
                    caps = [hi_v] if up_only else [lo_v] if down_only else [lo_v,hi_v]
                    if log_active:
                        caps = [v for v in caps if v>0]
                    if horiz:
                        line(eb_group, val_map(lo_v), mid, val_map(hi_v), mid, rs["errorBarColor"], rs["errorBarWidth"], stroke_linecap="round")
                        for cv in caps:
                            line(eb_group, val_map(cv), mid - eff_cap, val_map(cv), mid + eff_cap, rs["errorBarColor"], rs["errorBarWidth"], stroke_linecap="round")
                        cap_edge = val_map(hi_v if m >= val_base else lo_v)
                    else:
                        line(eb_group, mid, val_map(lo_v), mid, val_map(hi_v), rs["errorBarColor"], rs["errorBarWidth"], stroke_linecap="round")
                        for cv in caps:
                            line(eb_group, mid - eff_cap, val_map(cv), mid + eff_cap, val_map(cv), rs["errorBarColor"], rs["errorBarWidth"], stroke_linecap="round")
                        cap_edge = val_map(lo_v if m < val_base else hi_v)
                        plotted_pts.append((mid, cap_edge))
                    if not horiz and not grouped:
                        cap_top_by_idx[gi] = cap_edge
                elif not horiz and not grouped:
                    cap_top_by_idx[gi] = val_map(m)
                if show_data_labels and dl_group is not None:
                    dl_txt = _format_data_label(dl_mode, d)
                    dl_fs = 10.5 if dl_mode == "mean_sd" else 11.0
                    if horiz:
                        tx = max(val_map(m), cap_edge) + 6.0 if m >= val_base else min(val_map(m), cap_edge) - 6.0
                        anc = "start" if m >= val_base else "end"
                        text(dl_group, tx, mid + 3.8, dl_txt, dl_fs, anc, fill=eff_axis_color,
                             font_weight="600", data_role="data-label", data_group_index=gi)
                    elif m < val_base:
                        ly = max(val_map(m), cap_edge) + 13.0
                        text(dl_group, mid, ly, dl_txt, dl_fs, "middle", fill=eff_axis_color,
                             font_weight="600", data_role="data-label", data_group_index=gi)
                        if not grouped:
                            cap_top_by_idx[gi] = ly + 4.0
                    else:
                        ly = min(val_map(m), cap_edge) - 6.0
                        min_dl_y = min(min_dl_y, ly - dl_fs)
                        text(dl_group, mid, ly, dl_txt, dl_fs, "middle", fill=eff_axis_color,
                             font_weight="600", data_role="data-label", data_group_index=gi)
                        if not grouped:
                            cap_top_by_idx[gi] = ly - dl_fs - 2.0

            if (box or violin) and ov.get("showMean", False):
                mark(eb_group, mid, val_map(m), 5, "diamond", "#FFFFFF", role="mean-marker",
                     border_color=rs["borderColor"], border_width=1.6, extra_attrs=g_attrs)
            if box and ov.get("whiskers", "range") == "range":
                line(eb_group, mid, val_map(min(vals)), mid, val_map(max(vals)), rs["errorBarColor"], rs["errorBarWidth"])
                for cv in (min(vals), max(vals)):
                    line(eb_group, mid - min(w_bar / 4, eb_cap * 1.4), val_map(cv), mid + min(w_bar / 4, eb_cap * 1.4), val_map(cv), rs["errorBarColor"], rs["errorBarWidth"])
            if box:
                bx_y = val_map(d["q3"])
                bx_h = max(1.0, val_map(d["q1"]) - val_map(d["q3"]))
                bar_rects.append((mid - w_bar / 2, bx_y, w_bar, bx_h))
                node(bars_group, "rect", x=mid - w_bar / 2, y=bx_y, width=w_bar, height=bx_h,
                     fill=fill_ref, fill_opacity=rs["fillOpacity"],
                     stroke=stroke_col, stroke_width=max(0.8, bs_w), **bs_dash, data_role="box", **g_attrs)
                if ov.get("showMedian", True):
                    line(bars_group, mid - w_bar / 2, val_map(d["median"]), mid + w_bar / 2, val_map(d["median"]),
                         rs["borderColor"], max(1.6, bs_w + 0.4), data_role="median", **g_attrs)
                if show_data_labels and dl_group is not None:
                    dl_txt = _format_data_label(dl_mode, d)
                    dl_fs = 10.5 if dl_mode == "mean_sd" else 11.0
                    ly = val_map(max(vals)) - 6.0
                    min_dl_y = min(min_dl_y, ly - dl_fs)
                    text(dl_group, mid, ly, dl_txt, dl_fs, "middle", fill=eff_axis_color,
                         font_weight="600", data_role="data-label", data_group_index=gi)

            if violin:
                arr = np.asarray(vals, dtype=float)
                if len(arr) >= 3 and float(np.ptp(arr)) > 1e-12:
                    v_d = _violin_path(arr, mid, val_map, w_bar * 0.48)
                    if v_d:
                        node(bars_group, "path", d=v_d, fill=fill_ref, fill_opacity=rs["fillOpacity"],
                             stroke=stroke_col, stroke_width=max(0.8, bs_w), **bs_dash, data_role="violin", **g_attrs)
                        q1, med, q3 = [float(x) for x in np.percentile(arr, [25, 50, 75])]
                        line(eb_group, mid, val_map(q1), mid, val_map(q3), rs["errorBarColor"], max(2.2, rs["errorBarWidth"] + 0.8))
                        if ov.get("showMedian", True):
                            node(eb_group, "circle", cx=mid, cy=val_map(med), r=3.0, fill="#FFFFFF",
                                 stroke=rs["errorBarColor"], stroke_width=1.2, data_role="median", **g_attrs)
                    else:
                        violin_fallback_warned = True
                else:
                    if not violin_fallback_warned:
                        notices.append("小提琴图有分组样本量 < 3 或零方差，已降级为散点 + 中位数")
                        violin_fallback_warned = True
                    if ov.get("showMedian", True):
                        line(bars_group, mid - w_bar * 0.34, val_map(d["median"]), mid + w_bar * 0.34, val_map(d["median"]),
                         rs["borderColor"], max(2.0, bs_w + 0.5), data_role="violin-fallback", **g_attrs)
                if show_data_labels and dl_group is not None:
                    dl_txt = _format_data_label(dl_mode, d)
                    dl_fs = 10.5 if dl_mode == "mean_sd" else 11.0
                    ly = val_map(max(vals)) - 6.0
                    min_dl_y = min(min_dl_y, ly - dl_fs)
                    text(dl_group, mid, ly, dl_txt, dl_fs, "middle", fill=eff_axis_color,
                         font_weight="600", data_role="data-label", data_group_index=gi)

            if not bar and not box and not violin and not xy and not paired:
                if rs["lineOn"]:
                    line(bars_group, mid - w_bar / 2, val_map(m), mid + w_bar / 2, val_map(m),
                         rs["lineColor"], rs["lineWidth"], data_role="mean-line", data_series_id=gkey, **_dash_attr(rs["lineStyle"]))
                if e:
                    up_only = (eb_dir == "up")
                    down_only = (eb_dir == "down")
                    lo_v = m if up_only else (m - e)
                    hi_v = m if down_only else (m + e)
                    line(eb_group, mid, val_map(lo_v), mid, val_map(hi_v), rs["errorBarColor"], rs["errorBarWidth"])
                    caps = [hi_v] if up_only else ([lo_v] if down_only else [lo_v, hi_v])
                    for cv in caps:
                        if log_active and cv<=0:
                            continue
                        line(eb_group, mid - eb_cap, val_map(cv), mid + eb_cap, val_map(cv), rs["errorBarColor"], rs["errorBarWidth"])

            if not bar_only and rs["pointShape"] != "none":
                p_off = [0.0] * len(vals) if (xy or paired) else _jitter_offsets(
                    vals, val_map, ov.get("jitterWidth", min(w_bar * 0.36, 26.0)), rs["pointSize"], ov.get("jitterMode", st["jitterMode"]), f"{gid_self}|{gkey}|{key}"
                )
                pt_extra = {"data_group_id": ids[gi], "data_group_index": gi} if (not xy and 0 <= gi < len(ids)) else {"data_series_id": gkey}
                for off, v in zip(p_off, vals):
                    if horiz:
                        px_pt, py_pt = val_map(v), mid + off
                    else:
                        px_pt, py_pt = mid + off, val_map(v)
                    plotted_pts.append((px_pt, py_pt))
                    mark(pts_group, px_pt, py_pt, rs["pointSize"], rs["pointShape"],
                         rs["pointFillColor"], rs["pointOpacity"], lw, role="point",
                         border_color=rs["pointBorderColor"], border_width=rs["pointBorderWidth"], extra_attrs=pt_extra)

    if not bar or st["scatterLayer"] == "above":
        # Draw markers on top of fills, curves and error bars.
        root.remove(pts_group)
        root.append(pts_group)

    # Render axes frame after bars so thick bottom X-axis seals cleanly over white bar bottom edges.
    _render_frame(root, x0, x1, top, bottom, st["frameStyle"], ax_color, ax_w, broken_info, horiz=horiz)

    # Custom reference lines (horizontal Y / vertical X, linear/log/broken-axis safe).
    ref_lines = st.get("referenceLines") or []
    if ref_lines:
        ref_group = node(root, "g", data_role="reference-lines")
        for r_idx, rl in enumerate(ref_lines):
            r_axis = rl["axis"]
            r_val = float(rl["value"])
            def skip(reason):
                ref_group.set("data-filter-" + str(r_idx), reason)
            r_col = rl["color"]
            if is_dark and r_col.upper() in ("#64748B", INK, "#000000", "#475569"):
                r_col = "#94A3B8"
            r_w = float(rl.get("width", 1.2))
            r_dash = _dash_attr(rl.get("style", "dashed"))
            r_lbl = rl.get("label", "")
            if r_axis == "y":
                if log_active and r_val <= 0:
                    skip("log")
                    continue
                if broken_info and broken_info["bf"] < r_val < broken_info["bt"]:
                    skip("break")
                    continue
                if not (axis_info["low"] - 1e-9 <= r_val <= axis_info["high"] + 1e-9):
                    skip("range")
                    continue
                pos = val_map(r_val)
                if horiz:
                    line(ref_group, pos, top, pos, bottom, r_col, r_w, data_role="ref-line",
                         data_ref_axis="y", data_ref_value=f"{r_val:g}", data_ref_index=r_idx, **r_dash)
                    if r_lbl:
                        text(ref_group, pos + 4, top + 12, r_lbl, 10.5, "start", fill=r_col,
                             font_weight="600", data_role="ref-line-label")
                else:
                    line(ref_group, x0, pos, x1, pos, r_col, r_w, data_role="ref-line",
                         data_ref_axis="y", data_ref_value=f"{r_val:g}", data_ref_index=r_idx, **r_dash)
                    if r_lbl:
                        if xy:
                            text(ref_group, x1 - 4, pos - 4, r_lbl, 10.5, "end", fill=r_col,
                                 font_weight="600", data_role="ref-line-label")
                        else:
                            text(ref_group, x1 + 6, pos + 3.5, r_lbl, 10.5, "start", fill=r_col,
                                 font_weight="600", data_role="ref-line-label")
            elif r_axis == "x" and xy and x_fn is not None and x_axis_meta is not None:
                x_mn, x_mx, x_is_log, x_tf = x_axis_meta
                if x_is_log and r_val <= 0:
                    skip("log")
                    continue
                tv = x_tf(r_val)
                if not (x_mn - 1e-9 <= tv <= x_mx + 1e-9):
                    skip("range")
                    continue
                px = x_fn(r_val)
                line(ref_group, px, top, px, bottom, r_col, r_w, data_role="ref-line",
                     data_ref_axis="x", data_ref_value=f"{r_val:g}", data_ref_index=r_idx, **r_dash)
                if r_lbl:
                    text(ref_group, px + 4, top + 12, r_lbl, 10.5, "start", fill=r_col,
                         font_weight="600", data_role="ref-line-label")

            else:
                skip("axis")

    # Legend rendering with resolved swatch fill, pattern & border.
    if show_legend and series:
        leg_g = node(root, "g", data_role="legend", data_legend_pos=leg_pos)
        is_bar_leg = bar or box or violin
        leg_weight = "bold" if st.get("legendBold", False) else "normal"
        sw_half = leg_sw_w / 2.0
        txt_off = leg_sw_w + (12.0 if is_rect_leg else 9.0)
        if leg_pos == "top_right":
            lx = x1 + (26 * nlevels if horiz else 0) + leg_gap_x
            ly0 = top + (14 if not is_rect_leg else 10)
            for i, (gkey, name, rs, _, _) in enumerate(series):
                ly = ly0 + i * leg_row_step
                _draw_legend_swatch(leg_g, lx + sw_half, ly, rs, sw_shape, is_bar_leg, defs_el, gid_self, gkey, pat_cache, lw)
                text(leg_g, lx + txt_off, ly + leg_fs * 0.34, name, leg_fs, "start", fill=eff_axis_color, font_weight=leg_weight)
        elif leg_pos == "right":
            lx = x1 + (26 * nlevels if horiz else 0) + leg_gap_x
            block_h = max(0, (len(series) - 1) * leg_row_step)
            ly0 = max(top + 14, (top + bottom - block_h) / 2.0)
            for i, (gkey, name, rs, _, _) in enumerate(series):
                ly = ly0 + i * leg_row_step
                _draw_legend_swatch(leg_g, lx + sw_half, ly, rs, sw_shape, is_bar_leg, defs_el, gid_self, gkey, pat_cache, lw)
                text(leg_g, lx + txt_off, ly + leg_fs * 0.34, name, leg_fs, "start", fill=eff_axis_color, font_weight=leg_weight)
        elif leg_pos == "bottom":
            col_w = (x1 - x0) / min(4, max(1, len(series)))
            for i, (gkey, name, rs, _, _) in enumerate(series):
                lx = x0 + (i % 4) * col_w
                ly = height - bottom_leg_h + 10 + leg_row_step * (i // 4)
                _draw_legend_swatch(leg_g, lx + sw_half, ly, rs, sw_shape, is_bar_leg, defs_el, gid_self, gkey, pat_cache, lw)
                text(leg_g, lx + txt_off, ly + leg_fs * 0.34, name, leg_fs, "start", fill=eff_axis_color, font_weight=leg_weight)
        elif leg_pos == "inside":
            ox, oy = float(st.get("legendOffsetX") or 0.0), float(st.get("legendOffsetY") or 0.0)
            leg_width = max(124, txt_off + 20 + max(_estimate_text_w(name, 11.5) for _, name, _, _, _ in series))
            leg_height = len(series) * 20 + 10
            # Smart quadrant collision avoidance: pick the least congested corner inside the plot area.
            quads = [
                ("top_right", x1 - leg_width - 6.0, top + 6.0, 0.0),
                ("top_left", x0 + 10.0, top + 6.0, 0.05),
                ("bottom_right", x1 - leg_width - 6.0, bottom - leg_height - 8.0, 0.10),
                ("bottom_left", x0 + 10.0, bottom - leg_height - 8.0, 0.15),
            ]
            best_q, best_bx, best_by = quads[0][0], quads[0][1], quads[0][2]
            best_score = float("inf")
            for qname, qx, qy, bias in quads:
                score = bias
                for px_pt, py_pt in plotted_pts:
                    if (qx - 6.0) <= px_pt <= (qx + leg_width + 6.0) and (qy - 6.0) <= py_pt <= (qy + leg_height + 6.0):
                        score += 3.0
                for rx, ry, rw, rh in bar_rects:
                    ix = max(0.0, min(qx + leg_width, rx + rw) - max(qx, rx))
                    iy = max(0.0, min(qy + leg_height, ry + rh) - max(qy, ry))
                    if ix > 0.0 and iy > 0.0:
                        score += 2.0 + 4.0 * (ix * iy) / max(1.0, leg_width * leg_height)
                if score < best_score:
                    best_score = score
                    best_q, best_bx, best_by = qname, qx, qy
            box_x = max(6.0, min(max(6.0, width - leg_width - 6.0), best_bx + ox))
            box_y = max(6.0, min(max(6.0, height - leg_height - 6.0), best_by + oy))
            lx = box_x + 8.0
            ly0 = box_y + 12.0
            leg_g.set("style", "cursor:grab")
            leg_g.set("data-legend-quadrant", best_q)
            node(leg_g, "rect", x=box_x, y=box_y, width=leg_width, height=leg_height,
                 fill=DARK_LEG_BG if is_dark else "#FFFFFF", fill_opacity="0.88",
                 stroke=DARK_GRID if is_dark else "#E2E8F0", stroke_width="0.9", rx="4")
            for i, (gkey, name, rs, _, _) in enumerate(series):
                ly = ly0 + i * 20
                _draw_legend_swatch(leg_g, lx + sw_half, ly, rs, sw_shape, is_bar_leg, defs_el, gid_self, gkey, pat_cache, lw)
                text(leg_g, lx + txt_off, ly + 4, name, 11.5, "start", fill=eff_axis_color, font_weight=leg_weight)
        else:
            for i, (gkey, name, rs, _, _) in enumerate(series):
                xx = x0 + (i % 4) * (x1 - x0) / 4
                yy = (50 if show_title else 18) + leg_row_step * (i // 4)
                _draw_legend_swatch(leg_g, xx + sw_half, yy, rs, sw_shape, is_bar_leg, defs_el, gid_self, gkey, pat_cache, lw)
                text(leg_g, xx + txt_off, yy + 4.5, name, 12.5, "start", fill=eff_axis_color, font_weight=leg_weight)

    # Significance annotations: classic brackets OR direct-above-bar stars (no bracket!).
    sig_group = node(root, "g", data_role="sig-brackets", data_sig_layout=sig_layout)
    if bars_sig:
        if sig_layout == "above_bar" and not horiz and not grouped:
            control = a.get("params",{}).get("controlGroupId") or next(
                (gid for gid in orig_ids if _is_control_name(data[gid]["name"])),orig_ids[0])
            ctrl_i = ids.index(control) if control in ids else -1
            if st["sigAboveBarScope"]=="control_only":
                kept = [entry for entry in bars_sig if ctrl_i in entry[:2]]
                if len(kept)<len(bars_sig):
                    notices.append("柱端标注仅显示与对照组的比较，已过滤非对照比较")
                bars_sig = kept
            stack_counts = {}
            for i, j, level, label, row, pair_key, pair_dy in bars_sig:
                tgt = j if i == ctrl_i else (i if j == ctrl_i else j)
                if tgt not in cap_top_by_idx:
                    continue
                sk = stack_counts.get(tgt, 0)
                stack_counts[tgt] = sk + 1
                is_stars_only = (st.get("bracketStyle") == "stars") and ("P" not in label)
                sy = cap_top_by_idx[tgt] + (1.0 if is_stars_only else -5.0) - sk * (16.0 if is_stars_only else 14.0) + sig_off + pair_dy
                if tgt in negative:
                    sy = cap_top_by_idx[tgt] + 18 + sk*16 + sig_off + pair_dy
                sy = max(14.0, sy)
                text(sig_group, center(tgt), sy, label, 20.0 if is_stars_only else 12.0,
                     fill=eff_eb_color, font_weight="bold", data_role="sig-star",
                     data_group_index=tgt, data_pair_key=pair_key, data_sig_dy=f"{pair_dy:g}")
        elif horiz:
            for i, j, level, label, row, pair_key, pair_dy in bars_sig:
                base_x = x1 + 14 + level * 22
                # Keep both the path and its label on paper even for saved offsets.
                low = max(-160, math.ceil(8 - base_x))
                high = min(160, math.floor(width - base_x - 12 - _estimate_text_w(label, 12)))
                pair_dy = min(high, max(low, pair_dy))
                xx = base_x + pair_dy
                y_a, y_b = center(i), center(j)
                node(sig_group, "path", d=f"M{xx - 6} {y_a}H{xx}V{y_b}h-6", stroke=eff_eb_color, stroke_width=1.25,
                     fill="none", data_layer=level, data_role="sig-bracket-path", data_axis="x",
                     data_min=low, data_max=high, data_pair_key=pair_key, data_sig_dy=f"{pair_dy:g}")
                text(sig_group, xx + 6, (y_a + y_b) / 2 + 4, label, 11.5, "start", fill=eff_eb_color,
                     font_weight="bold", data_pair_key=pair_key, data_sig_dy=f"{pair_dy:g}")
        else:
            base_brk_y = min(top - 14.0, min_dl_y - 10.0)
            max_level = max(level for _, _, level, _, _, _, _ in bars_sig)
            min_allowed_off = 24.0 - (base_brk_y - max_level * 22)
            eff_sig_off = max(sig_off, min_allowed_off)
            for i, j, level, label, row, pair_key, pair_dy in bars_sig:
                base_y = base_brk_y - level * 22 + eff_sig_off
                low, high = max(-160, math.ceil(16 - base_y)), min(160, math.floor(height - 8 - base_y))
                pair_dy = min(high, max(low, pair_dy))
                yy = base_y + pair_dy
                shift = (rows.index(row) - (len(series)-1)/2)*slot if row is not None else 0
                left, right = center(i)+shift, center(j)+shift
                node(sig_group, "path", d=f"M{left} {yy + 6}V{yy}H{right}v6", stroke=eff_sig_ink, stroke_width=1.25,
                     fill="none", data_layer=level, data_role="sig-bracket-path", data_axis="y",
                     data_min=low, data_max=high, data_pair_key=pair_key, data_sig_dy=f"{pair_dy:g}", style="cursor:ns-resize")
                text(sig_group, (left + right) / 2, yy - 4, label, 12.5, fill=eff_sig_ink, font_weight="600",
                     data_role="sig-bracket-label", data_pair_key=pair_key, data_sig_dy=f"{pair_dy:g}",
                     style="cursor:ns-resize")

    if len(defs_el):
        root.insert(0, defs_el)
    # Guarantee every <text> / <tspan> carries an explicit inline canonical font-family for AI/PPT/Keynote import.
    for _el in root.iter():
        if _el.tag in ("text", "tspan"):
            _el.set("font-family", font_stack)
    graph["notices"] = notices
    graph["warning"] = " · ".join(notices) if notices else None
    source = a.get("engineProvenance") if a.get("status") == "ok" else None
    prov_meta = source or provenance("scipy.stats.gaussian_kde+numpy.percentile" if violin else "numpy.mean/std", ddof=1)
    ET.SubElement(root, "metadata").text = json.dumps({"engineProvenance": prov_meta, "notices": notices}, ensure_ascii=False)
    return root, width, height, len(bars_sig), extent


def sheet(s, f):
    parts = []
    available = []
    total = 0
    for slot in f["slots"]:
        if slot["graphId"]:
            graph = find(s["graphs"], "graphId", slot["graphId"])
            part = draw(s, graph, preview_theme="paper")
            available.extend(part[4])
            parts.append(part)
            total += part[3]
        else:
            parts.append(None)
    scale = min(12, 4800 / max(f["widthMm"], f["heightMm"]))
    w, h = f["widthMm"] * scale, f["heightMm"] * scale
    title = f["title"]
    first=next((part for part in parts if part),None)
    family=_font_stack(f.get("fontFamily") or (first[0].get("font-family") if first else "Arial"))
    root = ET.Element("g", fill=INK, attrib={"font-family": family})
    if not available:
        text(root, w / 2, 24, title, 20, font_family=family)
        return root, w, h, 0, []
    panels = [dict(points=[min(p[4]), max(p[4])] if p else [min(available), max(available)]) for p in parts]
    record = build_figure(panels, None, {}, width=w, height=h, rows=f["rows"], cols=f["cols"],
                          margin=f["marginMm"] * scale, gap=f["gapMm"] * scale, figure_id=f["figureId"])
    record = update_figure_title(record, title or "Figure")
    export = export_figure_svg(record)
    text(root, w / 2, 24, title, 22, font_weight="bold", font_family=family)
    style = f["labelStyle"]
    size = style["fontSizePt"] * 25.4 / 72 * scale
    label_family=_font_stack(style.get("fontFamily") or family)
    position=style["position"]
    right="right" in position
    bottom="bottom" in position
    padding=max(4,size*.15,float(style.get("inset",0)))
    reserve=size+2*padding
    panels=[(slot,panel["rect"],part) for slot,panel,part in zip(f["slots"],record["panels"],parts) if part]
    factors=[min((rect["width"]-reserve)/part[1],rect["height"]/part[2]) for _,rect,part in panels]
    if min(factors)<=0:
        raise ValueError("panel_too_small")
    for (slot,rect,part),factor in zip(panels,factors):
        if f.get("equalizeScale",True):
            factor=min(factors)
        x,y=rect["x"],rect["y"]
        dx=x+(0 if right else reserve)+(rect["width"]-reserve-part[1]*factor)/2
        dy=y+(rect["height"]-part[2]*factor)/2
        node(root,"g",transform=f"translate({dx} {dy}) scale({factor})").append(part[0])
        lx=x+rect["width"]-padding if right else x+padding
        ly=y+rect["height"]-padding-size*.2 if bottom else y+size+padding
        text(root,lx,ly,slot["label"],size,"end" if right else "start",font_weight="bold" if style["bold"] else "normal",
             font_family=label_family,data_role="panel-label")
    return root, export["width"], export["height"], total, available


def layout(f, p):
    preset = p.get("preset", f.get("preset", "2x2"))
    r, c = (p.get("rows"), p.get("cols")) if preset == "custom" else map(int, preset.split("x"))
    if min(r, c) < 1 or not 2 <= r * c <= 12:
        raise ValueError("invalid_panel_count")
    prev = f.get("slots", [])
    if any(v["graphId"] for v in prev[r * c:]):
        raise ValueError("请先清空超出新网格的槽位")
    slots = []
    for i in range(r * c):
        label = chr(65 + i)
        slots.append(dict(slotId=label, label=label, row=i // c + 1, col=i % c + 1, graphId=prev[i]["graphId"] if i < len(prev) else None))
    for v in p.get("slots") or []:
        find(slots, "slotId", v.get("slotId") or chr(65 + (v["row"] - 1) * c + v["col"] - 1))["graphId"] = v["graphId"]
    f.update(preset=preset, rows=r, cols=c, slots=slots, heightMm=p.get("heightMm") or 95 * r)


def change_figure(s, op, p):
    if op == "create":
        f = dict(figureId=uid("figure"), title=p.get("title") or "Figure " + str(len(s["figures"]) + 1),
                 widthMm=p.get("widthMm") or 175, gapMm=5, marginMm=6,
                 labelStyle=dict(case="upper", position="top-left", fontSizePt=11, bold=True))
        f.update(equalizeScale=p.get("equalizeScale",True),fontFamily=p.get("fontFamily"))
        f["labelStyle"].update(p.get("labelStyle",{}))
        layout(f, p)
        s["figures"].append(f)
    else:
        f = find(s["figures"], "figureId", p["figureId"])
        if op != "update":
            return f
        q = p.get("payload", {})
        action = p["op"]

        def slot(key):
            return find(f["slots"], "slotId", q[key])

        if action == "delete_figure":
            s["figures"].remove(f)
            return None
        elif action == "duplicate_figure":
            dup = deepcopy(f)
            dup["figureId"] = uid("figure")
            existing = {x.get("title") for x in s["figures"]}
            base = (f["title"] + " 副本")[:72]
            name = base
            idx = 2
            while name in existing:
                name = f"{base} ({idx})"[:80]
                idx += 1
            dup["title"] = name
            s["figures"].append(dup)
            return dup
        elif action == "update_meta":
            for key in ("title", "widthMm", "heightMm", "gapMm", "marginMm", "equalizeScale", "fontFamily"):
                if key in q:
                    f[key] = q[key]
            f["labelStyle"].update(q.get("labelStyle", {}))
        elif action == "set_preset":
            layout(f, q)
        elif action == "swap_slots":
            a, b = slot("slotA"), slot("slotB")
            a["graphId"], b["graphId"] = b["graphId"], a["graphId"]
        elif action in ("clear_slot", "assign_slot"):
            slot("slotId")["graphId"] = None if action == "clear_slot" else q["graphId"]
        else:
            raise ValueError("invalid_figure_operation")
    if not 20 <= f["widthMm"] <= 420 or not 20 <= f["heightMm"] <= 1000 or not 4 <= f["labelStyle"]["fontSizePt"] <= 36:
        raise ValueError("invalid_figure_size")
    for z in f["slots"]:
        z["label"] = z["slotId"].lower() if f["labelStyle"]["case"] == "lower" else z["slotId"]
    f["figureRevision"] = "f" + str(int(f.get("figureRevision", "f0")[1:]) + 1)
    return f


def write(root, name, blob):
    directory = root / "exports"
    if root.resolve() != root or directory.is_symlink():
        raise ValueError("symlink_not_allowed")
    stem = _sanitize_stem(re.sub(r"(?i)\.svg$", "", name) or "Figure")
    return str(_publish(directory, stem, ".svg", blob))


def _merge_style_patch(style_obj, patch):
    if "palette" in patch:
        # One workspace transaction, including templates and same-palette reapplication.
        # A new explicit color in this very patch (or a later edit) wins over the defaults.
        style_obj.pop("localColors", None)
        style_obj["pointFillColor"] = None
        for field in ("seriesOverrides", "plotStyles"):
            layers = style_obj.get(field, {})
            for key, values in list(layers.items()):
                for channel in ("fillColor", "lineColor", "borderColor", "patternColor",
                                "pointFillColor", "pointBorderColor", "errorBarColor"):
                    values.pop(channel, None)
                if not values:
                    del layers[key]
    for field, value in patch.items():
        if field in ("xAxis", "yAxis", "significanceVisibility") and isinstance(value, dict):
            style_obj[field] = {**style_obj.get(field, {}), **value}
        elif field in ("seriesOverrides", "sigOverrides", "plotStyles") and isinstance(value, dict):
            cur = deepcopy(style_obj.get(field) or {})
            for gkey, ov in value.items():
                if ov is None:
                    cur.pop(gkey, None)
                    continue
                if not isinstance(ov, dict):
                    raise ValueError("invalid_" + field)
                merged_g = dict(cur.get(gkey) or {})
                for ok, ovar in ov.items():
                    if ovar is None:
                        merged_g.pop(ok, None)
                    else:
                        merged_g[ok] = ovar
                if merged_g:
                    cur[gkey] = merged_g
                else:
                    cur.pop(gkey, None)
            style_obj[field] = cur
        else:
            style_obj[field] = deepcopy(value)


def chart(s, k, op, p, out, root):
    change = op in ("create", "update", "update_style")
    is_export = (op == "export_svg") or bool(p.get("forExport"))
    eff_preview_theme = "paper"
    if k == "figure":
        obj = change_figure(s, op, p)
        if obj is None:
            out.update(svg=None, svgSha256=None)
            return None, True
        part = sheet(s, obj)
        out["panelCount"] = sum(bool(v["graphId"]) for v in obj["slots"])
        if not out["panelCount"] and op == "export_svg" and p.get("writeToProject", True):
            raise ValueError("empty_figure_slots")
        name = obj["title"]
    else:
        if op != "render" and not p.get("graphId"):
            raise ValueError("graph_not_found")
        if p.get("graphId"):
            obj = find(s["graphs"], "graphId", p["graphId"])
            g_action = p.get("action")
            if g_action == "delete":
                used = sum(1 for f in s["figures"] if any(z["graphId"] == obj["graphId"] for z in f["slots"]))
                if used:
                    raise ValueError(f"该图表仍被 {used} 个多图拼版引用，请先从拼版槽位移除")
                s["graphs"].remove(obj)
                out.update(svg=None, svgSha256=None)
                return None, True
            if g_action == "duplicate":
                dup = deepcopy(obj)
                dup["graphId"] = uid("graph")
                existing = {x.get("name") for x in s["graphs"]}
                base = (obj["name"] + " 副本")[:72]
                name = base
                idx = 2
                while name in existing:
                    name = f"{base} ({idx})"[:80]
                    idx += 1
                dup.update(name=name,nameMode="manual")
                s["graphs"].append(dup)
                obj = dup
                change = True
            if g_action == "rename":
                new_name = p.get("name", "")
                if not isinstance(new_name, str) or not new_name.strip() or len(new_name) > 80:
                    raise ValueError("invalid_table_name")
                obj["name"] = new_name.strip()
                name = obj["style"]["title"]
                change = True
        else:
            t = find(s["tables"], "tableId", p["tableId"])
            typ = dict(column="bar_scatter", grouped="grouped_bar_scatter", xy="xy_line_fit",contingency="contingency_bar")[t["kind"]]
            typ=p.get("style",{}).get("chartType",typ)
            title=t["name"]
            st0 = deepcopy(STYLE)
            st0["chartType"] = typ
            st0["title"] = title
            obj = dict(
                graphId=uid("graph"),
                tableId=t["tableId"],
                analysisId=p.get("analysisId"),
                name=title, nameMode="auto", titleMode="auto",
                style=st0,
                autoManaged=bool(p.get("autoManaged", False)),
            )
            if p.get("sourceKey"):
                obj["sourceKey"] = str(p["sourceKey"])
            s["graphs"].append(obj)
            change = True
        if op == "update_style" or change:
            _merge_style_patch(obj["style"], p.get("style", {}))
            if p.get("name"):
                obj.update(name=p["name"], nameMode="manual")
            if op=="update_style" and "chartType" in p.get("style",{}) and not p.get("sourceStyle"):
                obj["chartTypeCustomized"]=True
            if "title" in p.get("style",{}):
                obj["titleMode"]="manual"
            sync_graph_names(s,obj,find(s["tables"],"tableId",obj["tableId"]))
            if "analysisId" in p:
                obj["analysisId"] = p["analysisId"]
        # Export NEVER leaks dark_preview; previewTheme on render is non-persistent.
        eff_preview_theme = "paper" if is_export else (p.get("previewTheme") or obj["style"].get("previewTheme") or "paper")
        if eff_preview_theme not in PREVIEW_THEMES:
            raise ValueError("invalid_previewTheme")
        part = draw(s, obj, preview_theme=eff_preview_theme)
        name = obj["style"]["title"]
    content, w, h, n, _ = part
    mm = p.get("widthMm") if p.get("widthMm") is not None else obj.get("widthMm", 85)
    px = p.get("widthPx")
    if not 20 <= mm <= 420 or (px is not None and not 20 <= px <= 20000):
        raise ValueError("invalid_export_width")
    if px is not None:
        if p.get("dpiRef", 96) <= 0:
            raise ValueError("invalid_export_width")
        mm = px * 25.4 / p.get("dpiRef", 96)
    width = px if px is not None else mm
    unit = "px" if px is not None else "mm"
    root_ff = _font_stack((obj.get("style") or {}).get("fontFamily", "Arial")) if k != "figure" else content.get("font-family","Arial")
    doc = ET.Element("svg", xmlns="http://www.w3.org/2000/svg", viewBox=f"0 0 {w} {h}", width=f"{width:g}{unit}", height=f"{width * h / w:.9g}{unit}", attrib={"font-family": root_ff})
    node(doc, "title").text = name
    node(doc, "desc").text = "Prism · " + (obj.get("style", {}).get("chartType") or obj.get("preset", ""))
    is_transparent = bool(p.get("transparent")) or (k != "figure" and bool(obj["style"].get("transparentBg", False))) or (k == "figure" and bool(obj.get("transparentBg", False)))
    if not is_transparent:
        if k != "figure" and _is_dark_theme(eff_preview_theme):
            node(doc, "rect", width=w, height=h, fill=DARK_BG, data_role="canvas-bg")
        else:
            node(doc, "rect", width=w, height=h, fill="white")
    doc.append(content)
    svg = ET.tostring(doc, encoding="unicode")
    ET.fromstring(svg)
    blob = svg.encode()
    checksum = hashlib.sha256(blob).hexdigest()
    out.update(svg=svg, svgSha256=checksum, bracketCount=n, widthMm=mm, heightMm=mm * h / w,
               warning=obj.get("warning"), notices=obj.get("notices", []), savedPath=None, originalsUnchanged=True)
    if k=="graph" and change and (px is None or 20 <= mm <= 420):
        obj.update(widthMm=mm,heightMm=mm*h/w)
    if change or op == "render":
        obj["svgSha256"] = checksum
    if op == "export_svg" and p.get("writeToProject", True):
        out["savedPath"] = write(root, p.get("filename") or name, blob)
        out["path"] = out["savedPath"]
        out["relativePath"] = "exports/" + Path(out["savedPath"]).name
    return obj, change
