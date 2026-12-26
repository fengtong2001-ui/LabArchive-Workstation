"""Single source of truth for WB single-blot protein pairing and normalization.

Raw target/internal band measurements stay untouched in gray_records.xlsx (columns
A..AS). Ratios and control-normalized fold changes are always computed dynamically
here so measurement order (target first vs internal first) and re-measurement never
leave stale derived rows behind.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from runtime.gel_profile import safe_relative_ratio

ROLE_TARGET = "target"
ROLE_INTERNAL = "internal"
INTERNAL_PRESET_NAMES = ("GAPDH", "β-Actin", "α-Tubulin", "Lamin B1")

_INTERNAL_PATTERNS: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"(?:^|[^a-z0-9])gapdh(?:$|[^a-z0-9])", re.I), "GAPDH"),
    (re.compile(r"(?:β|beta|b)[-_\s]*actin|actin[-_\s]*(?:β|beta|b)", re.I), "β-Actin"),
    (re.compile(r"(?:^|[^a-z0-9])actin(?:$|[^a-z0-9])", re.I), "β-Actin"),
    (re.compile(r"(?:α|alpha|a)[-_\s]*tubulin|tubulin[-_\s]*(?:α|alpha|a)", re.I), "α-Tubulin"),
    (re.compile(r"(?:^|[^a-z0-9])tubulin(?:$|[^a-z0-9])", re.I), "α-Tubulin"),
    (re.compile(r"lamin[-_\s]*b1?", re.I), "Lamin B1"),
    (re.compile(r"vinculin", re.I), "Vinculin"),
    (re.compile(r"hsp\s*90", re.I), "HSP90"),
    (re.compile(r"histone|(?<![a-z0-9])h3(?![a-z0-9])", re.I), "Histone H3"),
    (re.compile(r"内参"), "GAPDH"),
]
_EXCLUDED_FLAGS = {"false", "0", "no", "否", "excluded"}
_CONTROL_CANDIDATES = ("对照组", "ctrl", "control", "nc", "mock", "vehicle", "wt", "空白")


def norm_key(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip()).casefold()


def is_included(row: Dict[str, Any]) -> bool:
    return str(row.get("included", "true")).strip().lower() not in _EXCLUDED_FLAGS


def row_blot_id(row: Dict[str, Any]) -> str:
    return str(row.get("blotId") or "").strip()


def row_protein_name(row: Dict[str, Any]) -> str:
    return str(row.get("proteinName") or "").strip()


def row_protein_role(row: Dict[str, Any]) -> str:
    val = str(row.get("proteinRole") or "").strip().lower()
    if val in (ROLE_TARGET, ROLE_INTERNAL):
        return val
    return ""


def row_quant_method(row: Dict[str, Any]) -> str:
    qm = str(row.get("quantMethod") or "").strip()
    if qm:
        return qm
    rt = str(row.get("roiType") or "").strip().lower()
    if rt == "wb-uniform-box":
        return "uniform_box"
    if rt == "gel-profile-peak":
        return "profile_peak"
    return str(row.get("method") or "").strip()


def row_lane_index(row: Dict[str, Any]) -> Optional[int]:
    raw = row.get("laneIndex")
    if raw is None or raw == "" or isinstance(raw, bool):
        return None
    try:
        num = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num):
        return None
    idx = int(round(num))
    if abs(num - idx) > 1e-6 or idx <= 0:
        return None
    return idx


def row_numeric_value(row: Dict[str, Any], metric: str = "peakAUC") -> Optional[float]:
    val = row.get(metric)
    if (val is None or val == "") and row.get("primaryMetric") == metric:
        val = row.get("primaryValue")
    if val is None or val == "" or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def infer_protein_from_filename(filename: str) -> Dict[str, Any]:
    """Guess whether an image is an internal reference or target protein from filename."""
    stem = Path(str(filename or "")).stem.strip()
    if not stem:
        return {"proteinRole": ROLE_TARGET, "proteinName": "", "matched": False, "sourceName": ""}
    for pat, canonical in _INTERNAL_PATTERNS:
        if pat.search(stem):
            return {"proteinRole": ROLE_INTERNAL, "proteinName": canonical, "matched": True, "sourceName": stem}
    # Clean common trailing noise tokens like dates, replicate numbers, or exposure times.
    parts = [p for p in re.split(r"[\s_\-]+", stem) if p]
    cleaned = []
    for part in parts:
        if re.match(r"^(?:20\d{2}\d{2,4}|\d+s|\d+ms|\d+kda|wb|blot|gel|img|image|scan|crop|rep\d*|m\d+|b\d+)$", part, re.I):
            continue
        cleaned.append(part)
    suggestion = "-".join(cleaned[:2]) if cleaned else ""
    if suggestion.lower() in {"gap", "ctrl", "test", "sample", "raw", "band"}:
        suggestion = ""
    return {"proteinRole": ROLE_TARGET, "proteinName": suggestion[:32], "matched": bool(suggestion), "sourceName": stem}


def find_existing_blot_protein_rows(rows: List[Dict[str, Any]], blot_id: str, protein_name: str) -> List[Dict[str, Any]]:
    b_key = norm_key(blot_id)
    p_key = norm_key(protein_name)
    if not b_key or not p_key:
        return []
    return [
        r for r in rows
        if r.get("mode") == "wb" and norm_key(row_blot_id(r)) == b_key and norm_key(row_protein_name(r)) == p_key
    ]


def next_blot_id(rows: List[Dict[str, Any]], base: str = "膜组") -> str:
    pattern = re.compile(r"^%s\s*(\d+)$" % re.escape(base))
    max_num = 1
    existing = set()
    for r in rows:
        bid = row_blot_id(r)
        if not bid:
            continue
        existing.add(norm_key(bid))
        m = pattern.match(bid)
        if m:
            max_num = max(max_num, int(m.group(1)))
    candidate = "%s %d" % (base, max_num + 1)
    idx = max_num + 1
    while norm_key(candidate) in existing:
        idx += 1
        candidate = "%s %d" % (base, idx)
    return candidate


def _choose_default_control(groups: List[str]) -> Optional[str]:
    if not groups:
        return None
    for cand in _CONTROL_CANDIDATES:
        for g in groups:
            if norm_key(g) == cand.casefold():
                return g
    for cand in _CONTROL_CANDIDATES:
        for g in groups:
            if cand.casefold() in norm_key(g):
                return g
    return groups[0]


def _protein_is_phospho_pair(target: str, ref: str) -> bool:
    t = norm_key(target)
    r = norm_key(ref)
    if not t.startswith("p-") and not t.startswith("phospho"):
        return False
    base = re.sub(r"^(?:p-|phospho[\s_-]*)", "", t)
    r_base = re.sub(r"^(?:total[\s_-]*|t-)", "", r)
    return bool(base and base == r_base)


def summarize_wb_blots(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Summarize measured (blotId, proteinName) strips and suggest valid pairings."""
    wb_rows = [
        r for r in rows
        if r.get("mode") == "wb" and is_included(r) and row_blot_id(r) and row_protein_name(r)
    ]
    by_blot: Dict[str, Dict[str, Any]] = {}
    lane_templates: Dict[str, Dict[str, str]] = {}
    for r in wb_rows:
        bid = row_blot_id(r)
        pname = row_protein_name(r)
        pkey = norm_key(pname)
        role = row_protein_role(r) or ROLE_TARGET
        lane = row_lane_index(r)
        group = str(r.get("group") or "").strip()
        blot = by_blot.setdefault(bid, {"blotId": bid, "proteins": {}, "laneTemplates": {}})
        if lane is not None and group:
            blot["laneTemplates"].setdefault(str(lane), group)
        p_entry = blot["proteins"].setdefault(pkey, {
            "blotId": bid, "proteinName": pname, "proteinRole": role,
            "count": 0, "laneIndices": [], "groups": [],
            "imageFile": r.get("imageFile") or "",
            "originalSha256": r.get("originalSha256") or "",
            "latestRow": r.get("row", 0),
        })
        p_entry["count"] += 1
        if role == ROLE_INTERNAL:
            p_entry["proteinRole"] = ROLE_INTERNAL
        if lane is not None and lane not in p_entry["laneIndices"]:
            p_entry["laneIndices"].append(lane)
        if group and group not in p_entry["groups"]:
            p_entry["groups"].append(group)
        if (r.get("row") or 0) >= p_entry["latestRow"]:
            p_entry["latestRow"] = r.get("row") or 0
            if r.get("imageFile"):
                p_entry["imageFile"] = r.get("imageFile")
            if r.get("originalSha256"):
                p_entry["originalSha256"] = r.get("originalSha256")

    blots_out = []
    pair_buckets: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for bid in sorted(by_blot.keys()):
        b = by_blot[bid]
        prots = sorted(b["proteins"].values(), key=lambda x: (0 if x["proteinRole"] == ROLE_INTERNAL else 1, x["proteinName"]))
        for p in prots:
            p["laneIndices"].sort()
        lane_templates[bid] = dict(sorted(b["laneTemplates"].items(), key=lambda kv: int(kv[0])))
        blots_out.append({"blotId": bid, "proteins": prots, "laneTemplates": lane_templates[bid]})

        internals = [p for p in prots if p["proteinRole"] == ROLE_INTERNAL]
        targets = [p for p in prots if p["proteinRole"] != ROLE_INTERNAL]
        for t_item in targets:
            refs = list(internals)
            for other in prots:
                if norm_key(other["proteinName"]) != norm_key(t_item["proteinName"]) and other not in refs:
                    if _protein_is_phospho_pair(t_item["proteinName"], other["proteinName"]):
                        refs.insert(0, other)
            for ref in refs:
                shared = sorted(set(t_item["laneIndices"]) & set(ref["laneIndices"]))
                if not shared:
                    continue
                bucket_key = (norm_key(t_item["proteinName"]), norm_key(ref["proteinName"]))
                entry = pair_buckets.setdefault(bucket_key, {
                    "targetProtein": t_item["proteinName"],
                    "internalProtein": ref["proteinName"],
                    "blotIds": [],
                    "pairCount": 0,
                    "groups": [],
                    "normalizationMode": "fold_change_per_blot",
                    "defaultControlGroup": None,
                })
                if bid not in entry["blotIds"]:
                    entry["blotIds"].append(bid)
                entry["pairCount"] += len(shared)
                for g in t_item["groups"]:
                    if g not in entry["groups"]:
                        entry["groups"].append(g)

    suggested = []
    for item in pair_buckets.values():
        item["defaultControlGroup"] = _choose_default_control(item["groups"])
        suggested.append(item)
    suggested.sort(key=lambda x: (-len(x["blotIds"]), x["targetProtein"], x["internalProtein"]))
    return {
        "wbBlots": blots_out,
        "wbSuggestedPairs": suggested,
        "blotLaneTemplates": lane_templates,
    }


def format_pair_tsv(pairs: List[Dict[str, Any]], include_excluded: bool = False) -> str:
    header = "膜组\t泳道\t分组\t目的蛋白\t目的灰度\t内参蛋白\t内参灰度\t原始比值\t归1表达量\t源图文件名"
    lines = [header]
    for p in pairs:
        if p.get("excluded") and not include_excluded:
            continue
        src_files = ", ".join(filter(None, [p.get("targetImageFile") or "", p.get("internalImageFile") or ""]))
        norm_val = p.get("normalizedValue")
        lines.append("\t".join([
            str(p.get("blotId") or ""),
            str(p.get("laneIndex") or ""),
            str(p.get("group") or ""),
            str(p.get("targetProtein") or ""),
            "" if p.get("targetValue") is None else f"{float(p['targetValue']):.6g}",
            str(p.get("internalProtein") or ""),
            "" if p.get("internalValue") is None else f"{float(p['internalValue']):.6g}",
            "" if p.get("rawRatio") is None else f"{float(p['rawRatio']):.6g}",
            "" if norm_val is None else f"{float(norm_val):.6g}",
            src_files,
        ]))
    return "\n".join(lines)


def pair_normalize_wb(rows: List[Dict[str, Any]], params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Pair target and internal WB strips strictly by (blotId, laneIndex) and normalize."""
    p = dict(params or {})
    target_name = str(p.get("targetProtein") or "").strip()
    internal_name = str(p.get("internalProtein") or "").strip()
    value_metric = str(p.get("valueMetric") or "peakAUC").strip() or "peakAUC"
    mode = str(p.get("normalizationMode") or "fold_change_per_blot").strip() or "fold_change_per_blot"
    if mode not in ("fold_change_per_blot", "fold_change_global", "ratio"):
        return {"ok": False, "error": "不支持的归一化方式：" + mode, "pairs": [], "diagnostics": {"warnings": []}}
    if not target_name or not internal_name:
        return {"ok": False, "error": "请同时选择目的蛋白和内参/参照蛋白", "pairs": [], "diagnostics": {"warnings": []}}
    if norm_key(target_name) == norm_key(internal_name):
        return {"ok": False, "error": "目的蛋白与内参蛋白不能相同", "pairs": [], "diagnostics": {"warnings": []}}

    requested_blots = [str(b).strip() for b in (p.get("blotIds") or []) if str(b).strip()]
    blot_filter = {norm_key(b) for b in requested_blots}
    excluded_keys = {str(k).strip() for k in (p.get("excludedPairKeys") or []) if str(k).strip()}
    channel_filter = str(p.get("channel") or "").strip()
    method_filter = str(p.get("quantMethod") or "").strip()

    t_key = norm_key(target_name)
    i_key = norm_key(internal_name)

    target_map: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
    internal_map: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
    blot_display: Dict[str, str] = {}
    warnings: List[str] = []
    skipped: List[Dict[str, Any]] = []

    for r in rows:
        if r.get("mode") != "wb" or not is_included(r):
            continue
        bid = row_blot_id(r)
        pname = row_protein_name(r)
        if not bid or not pname:
            continue
        b_key = norm_key(bid)
        if blot_filter and b_key not in blot_filter:
            continue
        p_key = norm_key(pname)
        if p_key not in (t_key, i_key):
            continue
        if p_key == t_key:
            if channel_filter and str(r.get("channel") or "") != channel_filter:
                continue
            if method_filter and row_quant_method(r) and row_quant_method(r) != method_filter:
                continue
        lane = row_lane_index(r)
        if lane is None:
            warnings.append(f"{bid} · {pname} 存在缺少泳道号的记录（行 {r.get('row')}），已跳过")
            continue
        val = row_numeric_value(r, value_metric)
        if val is None:
            warnings.append(f"{bid} · {pname} 泳道 {lane} 缺少有效 {value_metric} 数值，已跳过")
            continue
        blot_display.setdefault(b_key, bid)
        if p_key == t_key:
            target_map.setdefault((b_key, lane), []).append(r)
        else:
            internal_map.setdefault((b_key, lane), []).append(r)

    if not blot_filter:
        t_blots = {k[0] for k in target_map}
        i_blots = {k[0] for k in internal_map}
        active_blots = sorted(t_blots & i_blots)
    else:
        active_blots = sorted(blot_filter & ({k[0] for k in target_map} | {k[0] for k in internal_map}))

    all_keys = sorted(
        {k for k in target_map if k[0] in active_blots} | {k for k in internal_map if k[0] in active_blots},
        key=lambda kv: (blot_display.get(kv[0], kv[0]), kv[1]),
    )
    raw_pairs: List[Dict[str, Any]] = []
    seen_groups: List[str] = []
    group_mismatch_count = 0
    target_image_file = ""
    internal_image_file = ""
    target_sha = ""
    internal_sha = ""

    for b_key, lane in all_keys:
        bid = blot_display.get(b_key, b_key)
        t_rows = target_map.get((b_key, lane), [])
        i_rows = internal_map.get((b_key, lane), [])
        if len(i_rows) > 1 and channel_filter:
            narrowed = [r for r in i_rows if str(r.get("channel") or "") == channel_filter]
            if narrowed:
                i_rows = narrowed
        if len(i_rows) > 1 and method_filter:
            narrowed = [r for r in i_rows if row_quant_method(r) == method_filter]
            if narrowed:
                i_rows = narrowed
        if len(t_rows) > 1 or len(i_rows) > 1:
            msg = f"{bid} 泳道 {lane} 存在重复记录（目的 {len(t_rows)} 条 / 内参 {len(i_rows)} 条），已跳过防错位"
            warnings.append(msg)
            skipped.append({"blotId": bid, "laneIndex": lane, "reason": "duplicate_lane", "message": msg})
            continue
        if not t_rows:
            msg = f"{bid} 泳道 {lane} 缺少目的蛋白「{target_name}」，已跳过"
            warnings.append(msg)
            skipped.append({"blotId": bid, "laneIndex": lane, "reason": "missing_target", "message": msg})
            continue
        if not i_rows:
            msg = f"{bid} 泳道 {lane} 缺少内参「{internal_name}」，已跳过"
            warnings.append(msg)
            skipped.append({"blotId": bid, "laneIndex": lane, "reason": "missing_internal", "message": msg})
            continue
        tr, ir = t_rows[0], i_rows[0]
        t_val = row_numeric_value(tr, value_metric)
        i_val = row_numeric_value(ir, value_metric)
        if i_val is None or i_val <= 0:
            msg = f"{bid} 泳道 {lane} 内参「{internal_name}」灰度 ≤ 0，无法相除，已跳过"
            warnings.append(msg)
            skipped.append({"blotId": bid, "laneIndex": lane, "reason": "non_positive_internal", "message": msg})
            continue
        ratio = safe_relative_ratio(t_val, i_val)
        if ratio is None:
            msg = f"{bid} 泳道 {lane} 比值计算无效，已跳过"
            warnings.append(msg)
            skipped.append({"blotId": bid, "laneIndex": lane, "reason": "invalid_ratio", "message": msg})
            continue
        t_group = str(tr.get("group") or "").strip()
        i_group = str(ir.get("group") or "").strip()
        group_mismatch = bool(t_group and i_group and norm_key(t_group) != norm_key(i_group))
        if group_mismatch:
            group_mismatch_count += 1
            warnings.append(
                f"group_mismatch · {bid} 泳道 {lane} 目的蛋白「{target_name}」分组（{t_group}）与内参「{internal_name}」分组（{i_group}）不一致，请核对泳道分组"
            )
        group = t_group or i_group
        if not group:
            msg = f"{bid} 泳道 {lane} 未指定分组，已跳过"
            warnings.append(msg)
            skipped.append({"blotId": bid, "laneIndex": lane, "reason": "missing_group", "message": msg})
            continue
        if group not in seen_groups:
            seen_groups.append(group)
        if not target_image_file and tr.get("imageFile"):
            target_image_file = str(tr.get("imageFile"))
            target_sha = str(tr.get("originalSha256") or "")
        if not internal_image_file and ir.get("imageFile"):
            internal_image_file = str(ir.get("imageFile"))
            internal_sha = str(ir.get("originalSha256") or "")
        pair_key = f"{bid}::{lane}"
        raw_pairs.append({
            "pairKey": pair_key,
            "blotId": bid,
            "laneIndex": lane,
            "group": group,
            "internalGroup": i_group,
            "groupMismatch": group_mismatch,
            "excluded": pair_key in excluded_keys,
            "targetProtein": target_name,
            "internalProtein": internal_name,
            "targetRowId": tr.get("rowId"),
            "targetImageFile": tr.get("imageFile") or "",
            "targetRoiId": tr.get("roiId") or "",
            "targetValue": t_val,
            "internalRowId": ir.get("rowId"),
            "internalImageFile": ir.get("imageFile") or "",
            "internalRoiId": ir.get("roiId") or "",
            "internalValue": i_val,
            "rawRatio": ratio,
            "normalizedValue": ratio,
            "row": tr.get("row"),
            "channel": str(tr.get("channel") or ir.get("channel") or "").strip(),
            "targetChannel": str(tr.get("channel") or "").strip(),
            "internalChannel": str(ir.get("channel") or "").strip(),
            "quantMethod": row_quant_method(tr) or row_quant_method(ir),
            "targetQuantMethod": row_quant_method(tr),
            "internalQuantMethod": row_quant_method(ir),
        })

    if not raw_pairs:
        return {
            "ok": False,
            "error": "未找到可配对的 WB 泳道，请确认目的蛋白与内参在同一膜组且泳道号一致",
            "targetProtein": target_name, "internalProtein": internal_name,
            "blotIds": [blot_display.get(b, b) for b in active_blots],
            "normalizationMode": mode, "controlGroup": None,
            "pairs": [], "skippedLanes": skipped,
            "diagnostics": {"warnings": warnings, "skippedCount": len(skipped)},
        }

    control_group = str(p.get("controlGroup") or "").strip() or _choose_default_control(seen_groups)
    control_means_by_blot: Dict[str, float] = {}
    global_control_mean: Optional[float] = None
    error_msg: Optional[str] = None

    if mode == "fold_change_per_blot":
        blots_with_pairs = sorted({x["blotId"] for x in raw_pairs})
        for bid in blots_with_pairs:
            ctrl_vals = [
                x["rawRatio"] for x in raw_pairs
                if x["blotId"] == bid and not x["excluded"] and norm_key(x["group"]) == norm_key(control_group)
            ]
            if not ctrl_vals:
                error_msg = f"膜组「{bid}」缺少未排除的对照组「{control_group}」样本，无法按膜归 1"
                break
            cmean = sum(ctrl_vals) / len(ctrl_vals)
            if cmean <= 0:
                error_msg = f"膜组「{bid}」对照组「{control_group}」均值为 0，无法归 1"
                break
            control_means_by_blot[bid] = cmean
        if not error_msg:
            for item in raw_pairs:
                item["normalizedValue"] = item["rawRatio"] / control_means_by_blot[item["blotId"]]
    elif mode == "fold_change_global":
        ctrl_vals = [
            x["rawRatio"] for x in raw_pairs
            if not x["excluded"] and norm_key(x["group"]) == norm_key(control_group)
        ]
        if not ctrl_vals:
            error_msg = f"所选膜组缺少未排除的对照组「{control_group}」样本，无法全局归 1"
        else:
            global_control_mean = sum(ctrl_vals) / len(ctrl_vals)
            if global_control_mean <= 0:
                error_msg = f"对照组「{control_group}」全局均值为 0，无法归 1"
            else:
                for item in raw_pairs:
                    item["normalizedValue"] = item["rawRatio"] / global_control_mean

    for item in raw_pairs:
        item["sourceRef"] = {
            "rowId": f"pair:{item['blotId']}:{item['laneIndex']}:{target_name}:{internal_name}",
            "blotId": item["blotId"],
            "laneIndex": item["laneIndex"],
            "group": item["group"],
            "targetRowId": item["targetRowId"],
            "targetImageFile": item["targetImageFile"],
            "targetRoiId": item["targetRoiId"],
            "targetValue": item["targetValue"],
            "internalRowId": item["internalRowId"],
            "internalImageFile": item["internalImageFile"],
            "internalRoiId": item["internalRoiId"],
            "internalValue": item["internalValue"],
            "rawRatio": item["rawRatio"],
            "normalizedValue": None if error_msg else item["normalizedValue"],
        }

    metric = "normRatio" if mode == "ratio" else "foldChange"
    unit = "Ratio" if mode == "ratio" else "Fold change"
    grouped: Dict[str, List[float]] = {}
    if not error_msg:
        for item in raw_pairs:
            if not item["excluded"]:
                grouped.setdefault(item["group"], []).append(float(item["normalizedValue"]))

    t_chs = sorted({str(x.get("targetChannel") or "").strip() for x in raw_pairs if str(x.get("targetChannel") or "").strip()})
    i_chs = sorted({str(x.get("internalChannel") or "").strip() for x in raw_pairs if str(x.get("internalChannel") or "").strip()})
    if t_chs and i_chs and t_chs != i_chs:
        eff_channel = f"{','.join(t_chs)}/{','.join(i_chs)}"
    else:
        merged_chs = t_chs or i_chs
        eff_channel = (",".join(merged_chs) if merged_chs else None) or (channel_filter or None)
    t_qms = sorted({str(x.get("targetQuantMethod") or "").strip() for x in raw_pairs if str(x.get("targetQuantMethod") or "").strip()})
    i_qms = sorted({str(x.get("internalQuantMethod") or "").strip() for x in raw_pairs if str(x.get("internalQuantMethod") or "").strip()})
    if t_qms and i_qms and t_qms != i_qms:
        eff_method = f"{','.join(t_qms)}/{','.join(i_qms)}"
    else:
        merged_qms = t_qms or i_qms
        eff_method = (",".join(merged_qms) if merged_qms else None) or (method_filter or None)

    return {
        "ok": error_msg is None,
        "error": error_msg,
        "targetProtein": target_name,
        "internalProtein": internal_name,
        "blotIds": sorted({x["blotId"] for x in raw_pairs}),
        "channel": eff_channel,
        "quantMethod": eff_method,
        "valueMetric": value_metric,
        "normalizationMode": mode,
        "controlGroup": control_group,
        "availableGroups": seen_groups,
        "controlMeansByBlot": control_means_by_blot,
        "globalControlMean": global_control_mean,
        "metric": metric,
        "unit": unit,
        "activeCount": sum(1 for x in raw_pairs if not x["excluded"]),
        "excludedCount": sum(1 for x in raw_pairs if x["excluded"]),
        "pairs": raw_pairs,
        "groups": [{"name": k, "values": v} for k, v in grouped.items()],
        "skippedLanes": skipped,
        "targetImageFile": target_image_file,
        "targetOriginalSha256": target_sha,
        "internalImageFile": internal_image_file,
        "internalOriginalSha256": internal_sha,
        "diagnostics": {
            "warnings": warnings,
            "skippedCount": len(skipped),
            "groupMismatchCount": group_mismatch_count,
            "pairCount": len(raw_pairs),
            "activeCount": sum(1 for x in raw_pairs if not x["excluded"]),
            "excludedCount": sum(1 for x in raw_pairs if x["excluded"]),
        },
        "tsv": format_pair_tsv(raw_pairs, include_excluded=False) if not error_msg else "",
    }
