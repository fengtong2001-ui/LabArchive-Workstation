"""Persistent user-level presets (WB MRU groups, custom chart palettes, and cross-project graph templates).

Stored outside project folders so presets follow the user across projects while
never modifying original project files. Tests isolate storage via
LABARCHIVE_USER_PRESETS_PATH or LABARCHIVE_PRESETS_DIR.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import time
from copy import deepcopy
from pathlib import Path

SCHEMA = "labarchive.user-presets.v1"
BUILTIN_WB_GROUPS = [
    {"name": "对照组", "color": "#1A5FA3", "builtin": True, "lastUsedAt": 2.0},
    {"name": "实验组", "color": "#0D7A5F", "builtin": True, "lastUsedAt": 1.0},
]
GROUP_COLOR_POOL = [
    "#1A5FA3", "#0D7A5F", "#B45309", "#6D3FA8", "#BE185D",
    "#0F6270", "#B84231", "#4E6B1E", "#4A6074", "#9E6A1A",
]
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
TEMPLATE_SKIP_KEYS = frozenset({
    "title", "xLabel", "yLabel", "groupOrder", "hiddenGroups", "groupDividers",
    "seriesOverrides", "plotStyles", "sigOverrides", "significanceVisibility", "chartType",
    "previewTheme",
})


def presets_path() -> Path:
    override = os.environ.get("LABARCHIVE_USER_PRESETS_PATH")
    if override:
        return Path(override).expanduser()
    override_dir = os.environ.get("LABARCHIVE_PRESETS_DIR")
    if override_dir:
        return Path(override_dir).expanduser() / "user_presets.json"
    return Path.home() / "Library" / "Application Support" / "LabArchiveWorkstation" / "user_presets.json"


def _default_state():
    return {
        "schema": SCHEMA,
        "wbGroups": deepcopy(BUILTIN_WB_GROUPS),
        "customPalettes": [],
        "graphTemplates": [],
        "wbAutoCrop": True,
    }


def sanitize_template_style(raw_style):
    """Retain only safe, reusable visual style attributes (never data/text/chartType)."""
    if not isinstance(raw_style, dict):
        return {}
    clean = {}
    for k, v in raw_style.items():
        if not isinstance(k, str) or k in TEMPLATE_SKIP_KEYS or len(k) > 64:
            continue
        if k == "yAxis" and isinstance(v, dict):
            ya = {}
            if v.get("scale") in ("linear", "log10", "log2"):
                ya["scale"] = v["scale"]
            if v.get("tickDecimals") in ("auto", 0, 1, 2, 3, "0", "1", "2", "3"):
                ya["tickDecimals"] = v["tickDecimals"]
            if ya:
                clean["yAxis"] = ya
            continue
        if k == "xAxis" and isinstance(v, dict):
            xa = {}
            if v.get("labelAngle") in (0, 45, 90):
                xa["labelAngle"] = int(v["labelAngle"])
            if "logScale" in v and isinstance(v["logScale"], bool):
                xa["logScale"] = v["logScale"]
            if xa:
                clean["xAxis"] = xa
            continue
        if k == "localColors":
            if isinstance(v, list) and 1 <= len(v) <= 12 and all(
                    isinstance(c, str) and HEX_RE.fullmatch(c) for c in v):
                clean[k] = [c.upper() for c in v]
            continue
        if k == "referenceLines":
            if isinstance(v, list):
                lines = []
                for rl in v[:12]:
                    if not isinstance(rl, dict):
                        continue
                    try:
                        val = float(rl.get("value"))
                    except (TypeError, ValueError):
                        continue
                    lines.append({
                        "axis": "x" if rl.get("axis") == "x" else "y",
                        "value": val,
                        "style": rl.get("style") if rl.get("style") in ("solid", "dashed", "dotted") else "dashed",
                        "color": str(rl.get("color") or "#64748B")[:16],
                        "width": float(rl.get("width") or 1.2),
                        "label": str(rl.get("label") or "")[:40],
                    })
                clean["referenceLines"] = lines
            continue
        if isinstance(v, (bool, int, float)) or v is None:
            clean[k] = v
        elif isinstance(v, str) and len(v) <= 120:
            clean[k] = v
    return clean


def _normalize(raw):
    state = _default_state()
    if not isinstance(raw, dict):
        return state
    seen = {}
    builtin_names = {b["name"] for b in BUILTIN_WB_GROUPS}
    satisfied_builtins = set()
    for item in raw.get("wbGroups") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip()
        if not name or len(name) > 40 or name.casefold() in seen:
            continue
        color = str(item.get("color") or "").strip()
        if not HEX_RE.match(color):
            color = GROUP_COLOR_POOL[len(seen) % len(GROUP_COLOR_POOL)]
        builtin_key = str(item.get("builtinKey") or "").strip()
        if builtin_key not in builtin_names:
            builtin_key = name if name in builtin_names else ""
        builtin = bool(builtin_key)
        if builtin_key:
            satisfied_builtins.add(builtin_key)
        try:
            used = float(item.get("lastUsedAt", 0.0))
        except (TypeError, ValueError):
            used = 0.0
        entry = {"name": name, "color": color, "builtin": builtin, "lastUsedAt": used}
        if builtin_key and builtin_key != name:
            entry["builtinKey"] = builtin_key
        seen[name.casefold()] = entry
    for b in BUILTIN_WB_GROUPS:
        if b["name"].casefold() not in seen and b["name"] not in satisfied_builtins:
            seen[b["name"].casefold()] = deepcopy(b)
    groups = sorted(seen.values(), key=lambda g: (-g["lastUsedAt"], g["name"]))
    palettes = []
    seen_ids = set()
    for p in raw.get("customPalettes") or []:
        if not isinstance(p, dict):
            continue
        pid = str(p.get("id") or "").strip()
        label = str(p.get("label") or "").strip()
        colors = [str(c).upper() for c in (p.get("colors") or []) if HEX_RE.match(str(c).strip())]
        if not pid or pid in seen_ids or not label or len(label) > 40 or not colors:
            continue
        seen_ids.add(pid)
        palettes.append({
            "id": pid, "label": label, "colors": colors[:12],
            "description": "用户自定义配色", "custom": True,
            "updatedAt": float(p.get("updatedAt") or 0.0),
        })
    templates = []
    seen_tids = set()
    for t in raw.get("graphTemplates") or []:
        if not isinstance(t, dict):
            continue
        tid = str(t.get("id") or "").strip()
        name = str(t.get("name") or "").strip()
        style = sanitize_template_style(t.get("style"))
        if not tid or tid in seen_tids or not name or len(name) > 60 or not style:
            continue
        seen_tids.add(tid)
        templates.append({
            "id": tid,
            "name": name,
            "updatedAt": float(t.get("updatedAt") or 0.0),
            "style": style,
        })
    templates.sort(key=lambda item: (-item["updatedAt"], item["name"]))
    state["wbGroups"] = groups
    state["customPalettes"] = palettes
    state["graphTemplates"] = templates[:48]
    state["wbAutoCrop"] = bool(raw.get("wbAutoCrop", True))
    return state


def load_presets():
    path = presets_path()
    if path.is_symlink() or not path.is_file():
        return _default_state()
    try:
        return _normalize(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return _default_state()


def save_presets(state):
    clean = _normalize(state)
    path = presets_path()
    if path.is_symlink():
        raise ValueError("预设文件路径不能为符号链接")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.parent.is_symlink():
        raise ValueError("预设目录不能为符号链接")
    data = json.dumps(clean, ensure_ascii=False, indent=2).encode("utf-8")
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp), str(path))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return clean


def _now_after(items, key="lastUsedAt"):
    best = max([float(x.get(key) or 0.0) for x in items] + [0.0])
    return max(time.time(), best + 0.001)


def upsert_wb_group(name, color=None):
    name = str(name or "").strip()
    if not name or len(name) > 40:
        raise ValueError("分组名称需为 1–40 个字符")
    state = load_presets()
    groups = state["wbGroups"]
    existing = next((g for g in groups if g["name"].casefold() == name.casefold()), None)
    stamp = _now_after(groups, "lastUsedAt")
    if existing:
        existing["lastUsedAt"] = stamp
        if color and HEX_RE.match(str(color).strip()):
            existing["color"] = str(color).strip().upper()
    else:
        chosen = str(color or "").strip().upper()
        if not HEX_RE.match(chosen):
            used_colors = {g["color"].upper() for g in groups}
            chosen = next((c for c in GROUP_COLOR_POOL if c.upper() not in used_colors),
                          GROUP_COLOR_POOL[len(groups) % len(GROUP_COLOR_POOL)])
        groups.append({"name": name, "color": chosen, "builtin": False, "lastUsedAt": stamp})
    return save_presets(state)


def delete_wb_group(name):
    name = str(name or "").strip()
    state = load_presets()
    target = next((g for g in state["wbGroups"] if g["name"].casefold() == name.casefold()), None)
    if not target:
        raise ValueError("未找到该分组")
    if target.get("builtin"):
        raise ValueError("默认内置分组不可删除")
    state["wbGroups"] = [g for g in state["wbGroups"] if g is not target]
    return save_presets(state)


def rename_wb_group(old_name, new_name):
    old_clean = str(old_name or "").strip()
    new_clean = str(new_name or "").strip()
    if not new_clean or len(new_clean) > 40:
        raise ValueError("分组名称需为 1–40 个字符")
    state = load_presets()
    groups = state["wbGroups"]
    target = next((g for g in groups if g["name"].casefold() == old_clean.casefold()), None)
    if not target:
        raise ValueError("未找到该分组")
    if target["name"] == new_clean:
        return state
    conflict = next((g for g in groups if g is not target and g["name"].casefold() == new_clean.casefold()), None)
    if conflict:
        raise ValueError("分组名称已存在")
    if target.get("builtin"):
        target["builtinKey"] = target.get("builtinKey") or target["name"]
    target["name"] = new_clean
    return save_presets(state)


def save_custom_palette(palette_id, label, colors):
    label = str(label or "").strip()
    if not label or len(label) > 40:
        raise ValueError("配色方案名称需为 1–40 个字符")
    clean_colors = []
    for raw in (colors or []):
        c = str(raw or "").strip().upper()
        if not HEX_RE.match(c):
            raise ValueError(f"色值格式无效：{raw}（需要 #RRGGBB）")
        clean_colors.append(c)
    if not 1 <= len(clean_colors) <= 12:
        raise ValueError("自定义配色需包含 1–12 个颜色")
    state = load_presets()
    pid = str(palette_id or "").strip()
    if pid:
        target = next((p for p in state["customPalettes"] if p["id"] == pid), None)
        if not target:
            pid = "custom-" + secrets.token_hex(4)
            target = None
    else:
        pid = "custom-" + secrets.token_hex(4)
        target = None
    stamp = _now_after(state["customPalettes"], "updatedAt")
    if target:
        target.update(label=label, colors=clean_colors, updatedAt=stamp)
    else:
        state["customPalettes"].append({
            "id": pid, "label": label, "colors": clean_colors,
            "description": "用户自定义配色", "custom": True, "updatedAt": stamp,
        })
    saved = save_presets(state)
    return saved, pid


def delete_custom_palette(palette_id):
    pid = str(palette_id or "").strip()
    state = load_presets()
    before = len(state["customPalettes"])
    state["customPalettes"] = [p for p in state["customPalettes"] if p["id"] != pid]
    if len(state["customPalettes"]) == before:
        raise ValueError("未找到该自定义配色方案")
    return save_presets(state)


def custom_palette_map():
    return {p["id"]: p for p in load_presets()["customPalettes"]}


def set_wb_auto_crop(enabled: bool):
    state = load_presets()
    state["wbAutoCrop"] = bool(enabled)
    return save_presets(state)


def save_graph_template(name, style, template_id=None):
    clean_name = str(name or "").strip()
    if not clean_name or len(clean_name) > 60:
        raise ValueError("模板名称需为 1–60 个字符")
    clean_style = sanitize_template_style(style)
    if not clean_style:
        raise ValueError("模板缺少可保存的外观样式属性")
    state = load_presets()
    templates = state.get("graphTemplates") or []
    tid = str(template_id or "").strip()
    target = next((t for t in templates if tid and t["id"] == tid), None)
    if target is None:
        target = next((t for t in templates if t["name"].casefold() == clean_name.casefold()), None)
        if target:
            tid = target["id"]
    if not tid:
        tid = "tpl-" + secrets.token_hex(4)
    stamp = _now_after(templates, "updatedAt")
    if target is not None:
        target.update(name=clean_name, updatedAt=stamp, style=clean_style)
    else:
        templates.append({
            "id": tid,
            "name": clean_name,
            "updatedAt": stamp,
            "style": clean_style,
        })
    state["graphTemplates"] = templates
    saved = save_presets(state)
    return saved, tid


def delete_graph_template(template_id):
    tid = str(template_id or "").strip()
    state = load_presets()
    before = len(state["graphTemplates"])
    state["graphTemplates"] = [t for t in state["graphTemplates"] if t["id"] != tid]
    if len(state["graphTemplates"]) == before:
        raise ValueError("未找到该图表模板")
    return save_presets(state)
