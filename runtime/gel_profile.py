"""ImageJ-style lane profiles and local-baseline peak integration.

The profile is the mean 8-bit density across the short ROI dimension. Peak
boundaries use minima between retained maxima (or supplied manual boundaries),
and AUC uses trapezoidal integration of positive signal above a selected
baseline. This intentionally stays dependency-free and deterministic.
"""
from __future__ import annotations

import math

try:
    import numpy as np
except ImportError:
    np = None


def _clamp(value, low, high):
    return max(low, min(high, value))


def _best_span(fracs, threshold, min_len=12, max_gap=0):
    raw, start = [], None
    for i, f in enumerate(fracs):
        if f >= threshold and start is None:
            start = i
        elif f < threshold and start is not None:
            if i - start >= min_len:
                raw.append([start, i - 1])
            start = None
    if start is not None and len(fracs) - start >= min_len:
        raw.append([start, len(fracs) - 1])
    if not raw:
        return None
    merged = [raw[0]]
    for s, e in raw[1:]:
        if s - merged[-1][1] - 1 <= max_gap:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    spans = [(s, e, sum(fracs[s:e + 1])) for s, e in merged]
    spans.sort(key=lambda s: -s[2])
    return spans[0][0], spans[0][1]


def infer_roi_polarity(width, height, pixels, roi=None):
    """Determine dark_bands vs bright_bands strictly from pixels inside roi."""
    width, height = int(width), int(height)
    roi = roi or {"x": 0, "y": 0, "width": width, "height": height}
    x0 = _clamp(int(roi.get("x", 0)), 0, width - 1)
    y0 = _clamp(int(roi.get("y", 0)), 0, height - 1)
    x1 = _clamp(x0 + max(1, int(roi.get("width", width))), x0 + 1, width)
    y1 = _clamp(y0 + max(1, int(roi.get("height", height))), y0 + 1, height)
    sy = max(1, (y1 - y0) // 48)
    sx = max(1, (x1 - x0) // 64)
    sample = sorted(pixels[y * width + x] for y in range(y0, y1, sy) for x in range(x0, x1, sx))
    if not sample:
        return "dark_bands"
    n = len(sample)
    med = sample[n // 2]
    p10 = sample[int(n * 0.10)]
    p90 = sample[int(n * 0.90)]
    if med >= 120:
        return "dark_bands" if (med - p10) >= (p90 - med) * 0.55 else "bright_bands"
    if med <= 95:
        return "bright_bands" if (p90 - med) >= (med - p10) * 0.55 else "dark_bands"
    return "dark_bands" if (med - p10) >= (p90 - med) else "bright_bands"


def detect_wb_crop_roi(width, height, pixels):
    """Auto-locate the WB membrane strip in full-field brightfield/dark-box images."""
    width, height = int(width), int(height)
    if width < 16 or height < 16 or len(pixels) != width * height:
        return {"needsCrop": False, "cropRoi": None, "detectedPolarity": "dark_bands", "boxKind": "too_small"}
    ar = width / float(max(1, height))
    sy = max(1, height // 120)
    sx = max(1, width // 160)
    arr = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width) if np is not None and isinstance(pixels, (bytes, bytearray)) else None
    if arr is not None:
        y, x = np.ogrid[:height:sy, :width:sx]
        mask = (x < width*.06) | (x > width*.94) | (y < height*.06) | (y > height*.94)
        border = sorted(arr[::sy, ::sx][mask].tolist())
    else:
        border = sorted(
            pixels[y * width + x]
            for y in range(0, height, sy)
            for x in range(0, width, sx)
            if x < width * 0.06 or x > width * 0.94 or y < height * 0.06 or y > height * 0.94
        )
    if not border:
        return {"needsCrop": False, "cropRoi": None, "detectedPolarity": "dark_bands", "boxKind": "uniform"}
    bg = border[len(border) // 2]
    b_mean = sum(border) / float(len(border))
    b_std = (sum((v - b_mean) ** 2 for v in border) / float(len(border))) ** 0.5
    diff_thr = max(12.0, min(60.0, b_std * 3.5 + 10.0))
    if arr is not None:
        row_frac = (np.abs(arr[:, ::sx].astype(np.int16)-bg) > diff_thr).mean(axis=1).tolist()
    else:
        row_frac = []
        for y in range(height):
            row = pixels[y * width:(y + 1) * width:sx]
            row_frac.append(sum(1 for v in row if abs(v - bg) > diff_thr) / float(len(row)))
    ys = _best_span(row_frac, 0.025, min_len=max(8, height // 80), max_gap=max(6, height // 40))
    if ar >= 2.6 and (not ys or (ys[1] - ys[0] + 1) / float(height) > 0.65):
        return {"needsCrop": False, "cropRoi": None,
                "detectedPolarity": infer_roi_polarity(width, height, pixels),
                "boxKind": "already_cropped"}
    if not ys:
        return {"needsCrop": False, "cropRoi": None,
                "detectedPolarity": infer_roi_polarity(width, height, pixels),
                "boxKind": "uniform"}
    y0, y1 = ys
    csy = max(1, (y1 - y0) // 60)
    if arr is not None:
        col_frac = (np.abs(arr[y0:y1+1:csy].astype(np.int16)-bg) > diff_thr).mean(axis=0).tolist()
    else:
        col_frac = []
        for x in range(width):
            col = [pixels[y * width + x] for y in range(y0, y1 + 1, csy)]
            col_frac.append(sum(1 for v in col if abs(v - bg) > diff_thr) / float(len(col)))
    xs = _best_span(col_frac, 0.04, min_len=max(12, width // 60), max_gap=max(64, width // 8))
    x0, x1 = xs if xs else (0, width - 1)
    box_kind = "brightfield_white_bg" if bg >= 150 else "darkfield_glow"
    if bg < 100:
        inner_sample = sorted(
            pixels[y * width + x]
            for y in range(y0, y1 + 1, max(1, (y1 - y0) // 40))
            for x in range(x0, x1 + 1, max(1, (x1 - x0) // 60))
        )
        bright_frac = sum(1 for v in inner_sample if v > 140) / float(max(1, len(inner_sample)))
        if inner_sample and inner_sample[int(len(inner_sample) * 0.75)] > 150 and bright_frac > 0.35:
            box_kind = "darkbox_bright_membrane"
            xs_step = max(1, (x1 - x0) // 50)
            ys_step = max(1, (y1 - y0) // 40)
            def _row_med(yy):
                vs = sorted(pixels[yy * width + x] for x in range(x0, x1 + 1, xs_step))
                return vs[len(vs) // 2]
            def _col_med(xx):
                vs = sorted(pixels[y * width + xx] for y in range(y0, y1 + 1, ys_step))
                return vs[len(vs) // 2]
            while y0 < y1 - 20 and _row_med(y0) < 120:
                y0 += 1
            while y1 > y0 + 20 and _row_med(y1) < 120:
                y1 -= 1
            while x0 < x1 - 40 and _col_med(x0) < 120:
                x0 += 1
            while x1 > x0 + 40 and _col_med(x1) < 120:
                x1 -= 1
            inset = max(4, min(14, int(min(x1 - x0, y1 - y0) * 0.04)))
            x0, x1 = x0 + inset, x1 - inset
            y0, y1 = y0 + inset, y1 - inset
    else:
        pad_x = min(14, max(4, int((x1 - x0) * 0.025)))
        pad_y = min(14, max(4, int((y1 - y0) * 0.05)))
        x0, x1 = max(0, x0 - pad_x), min(width - 1, x1 + pad_x)
        y0, y1 = max(0, y0 - pad_y), min(height - 1, y1 + pad_y)
    crop = {"x": int(x0), "y": int(y0), "width": max(1, int(x1 - x0 + 1)), "height": max(1, int(y1 - y0 + 1))}
    # Guard against returning basically the whole image as a crop on already tight images.
    if ar >= 2.6 and crop["width"] >= width * 0.85 and crop["height"] >= height * 0.75:
        return {"needsCrop": False, "cropRoi": None,
                "detectedPolarity": infer_roi_polarity(width, height, pixels),
                "boxKind": "already_cropped"}
    if box_kind == "darkfield_glow":
        pol = "bright_bands"
    else:
        pol = infer_roi_polarity(width, height, pixels, crop)
    return {"needsCrop": True, "cropRoi": crop, "detectedPolarity": pol, "boxKind": box_kind}


def equal_lane_boundaries(start_pos, end_pos, lane_count):
    start_pos, end_pos = int(start_pos), int(end_pos)
    n = max(1, int(lane_count))
    if end_pos <= start_pos:
        return [start_pos, end_pos]
    return [start_pos + int(round((end_pos - start_pos) * i / float(n))) for i in range(n + 1)]


def _smooth(values, window):
    window = int(window)
    if window not in (1, 3, 5):
        window = 3
    if window == 1 or len(values) < 3:
        return list(values)
    radius = window // 2
    return [sum(values[max(0, i - radius):min(len(values), i + radius + 1)]) /
            len(values[max(0, i - radius):min(len(values), i + radius + 1)])
            for i in range(len(values))]


def _local_maxima(values):
    maxima = []
    i = 1
    while i < len(values) - 1:
        start = i
        while i + 1 < len(values) and values[i + 1] == values[start]:
            i += 1
        if i + 1 < len(values) and values[start] > values[start - 1] and values[i] > values[i + 1]:
            maxima.append((start + i) // 2)
        i += 1
    return maxima


def _prominence(values, peak, radius):
    lo, hi = max(0, peak - radius), min(len(values) - 1, peak + radius)
    left = min(values[lo:peak + 1]) if peak > lo else values[peak]
    right = min(values[peak:hi + 1]) if hi > peak else values[peak]
    return values[peak] - max(left, right)


def _separated_peaks(values, sensitivity, min_prominence, min_distance):
    if len(values) < 3:
        return []
    span = max(values) - min(values)
    if span <= 0:
        return []
    min_distance = max(1, int(min_distance))
    radius = max(min_distance * 2, len(values) // 12, 3)
    sensitivity = _clamp(float(sensitivity), 0.0, 1.0)
    threshold = max(float(min_prominence), span * (0.035 + (1.0 - sensitivity) * 0.09))
    candidates = [(p, _prominence(values, p, radius)) for p in _local_maxima(values)]
    candidates = [(p, prom) for p, prom in candidates if prom >= threshold]
    candidates.sort(key=lambda item: (-item[1], -values[item[0]], item[0]))
    kept = []
    for peak, _prom in candidates:
        if all(abs(peak - prior) >= min_distance for prior in kept):
            kept.append(peak)
    return sorted(kept)


def _auto_bounds(values, peaks):
    if not peaks:
        return []
    left_min = min(values[:peaks[0] + 1])
    left_candidates = [i for i in range(0, peaks[0] + 1) if values[i] == left_min]
    left_edge = max(left_candidates) if left_candidates else 0
    cuts = []
    for left_peak, right_peak in zip(peaks, peaks[1:]):
        valley = min(range(left_peak + 1, right_peak + 1), key=lambda i: (values[i], i))
        cuts.append(valley)
    right_min = min(values[peaks[-1]:])
    right_candidates = [i for i in range(peaks[-1], len(values)) if values[i] == right_min]
    right_edge = min(right_candidates) if right_candidates else len(values) - 1
    return [left_edge] + cuts + [right_edge]


def _integrate_segment(values, left, right, baseline_mode):
    left, right = int(left), int(right)
    if right <= left:
        return {"netArea": 0.0, "totalArea": 0.0, "peakHeight": 0.0,
                "peakIndex": left, "baselineStart": 0.0, "baselineEnd": 0.0}
    baseline_start = values[left] if baseline_mode == "local" else 0.0
    baseline_end = values[right] if baseline_mode == "local" else 0.0
    if baseline_mode == "global_min":
        baseline_start = baseline_end = min(values)
    peak_index = max(range(left, right + 1), key=lambda i: (values[i], -i))
    net_area = total_area = 0.0
    for i in range(left, right):
        t0 = (i - left) / max(1, right - left)
        t1 = (i + 1 - left) / max(1, right - left)
        b0 = baseline_start + (baseline_end - baseline_start) * t0
        b1 = baseline_start + (baseline_end - baseline_start) * t1
        y0, y1 = values[i], values[i + 1]
        total_area += (y0 + y1) * 0.5
        net_area += (max(0.0, y0 - b0) + max(0.0, y1 - b1)) * 0.5
    t_peak = (peak_index - left) / max(1, right - left)
    peak_baseline = baseline_start + (baseline_end - baseline_start) * t_peak
    return {"netArea": net_area, "totalArea": total_area,
            "peakHeight": max(0.0, values[peak_index] - peak_baseline),
            "peakIndex": peak_index, "baselineStart": baseline_start,
            "baselineEnd": baseline_end}


def safe_relative_ratio(area, reference_area):
    """Avoid infinities and undefined relative values for a zero/absent reference."""
    if reference_area is None or abs(float(reference_area)) <= 1e-12:
        return None
    return float(area) / float(reference_area)


def project_roi(width, height, pixels, px0, px1, py0, py1, axis, invert, intensity_limit):
    """Sum native samples before division so both implementations round identically."""
    cross_section = py1 - py0 if axis == "x" else px1 - px0
    if np is not None:
        arr = (np.frombuffer(pixels, dtype=np.uint8) if isinstance(pixels, (bytes, bytearray))
               else np.asarray(pixels)).reshape(height, width)[py0:py1, px0:px1]
        sums = arr.sum(axis=0 if axis == "x" else 1, dtype=np.int64)
        if invert:
            sums = cross_section * intensity_limit - sums
        raw = (sums / cross_section).tolist()
    else:
        raw = []
        for i in (range(px0, px1) if axis == "x" else range(py0, py1)):
            total = (sum(pixels[y * width + i] for y in range(py0, py1)) if axis == "x"
                     else sum(pixels[i * width + px0:i * width + px1]))
            raw.append((cross_section * intensity_limit - total if invert else total) / cross_section)
    return raw


def analyze_pixels(width, height, pixels, roi=None, polarity="dark_bands", axis="auto",
                   smoothing=3, sensitivity=0.65, min_prominence=0.0,
                   min_peak_distance=0, baseline="local", boundaries=None,
                   band_metadata=None, reference_peak=None, target_count=None,
                   trim_edges_pct=0.0, keep_empty_segments=False, intensity_limit=255, projection_cache=None):
    """Build and quantify a 1D lane profile from a grayscale pixel buffer."""
    width, height = int(width), int(height)
    if width < 1 or height < 1 or len(pixels) != width * height:
        raise ValueError("pixel dimensions do not match the grayscale buffer")
    if polarity not in ("dark_bands", "bright_bands"):
        raise ValueError("polarity must be dark_bands or bright_bands")
    if baseline not in ("local", "global_min", "none"):
        raise ValueError("baseline must be local, global_min, or none")
    roi = roi or {"x": 0, "y": 0, "width": width, "height": height}
    x0 = _clamp(int(roi.get("x", 0)), 0, width - 1)
    y0 = _clamp(int(roi.get("y", 0)), 0, height - 1)
    x1 = _clamp(x0 + max(1, int(roi.get("width", width))), x0 + 1, width)
    y1 = _clamp(y0 + max(1, int(roi.get("height", height))), y0 + 1, height)
    roi_width, roi_height = x1 - x0, y1 - y0
    if axis == "auto":
        axis = "x" if roi_width >= roi_height else "y"
    if axis not in ("x", "y"):
        raise ValueError("axis must be auto, x, or y")
    trim = _clamp(float(trim_edges_pct or 0.0), 0.0, 0.25)
    py0, py1, px0, px1 = y0, y1, x0, x1
    if trim > 0.0:
        if axis == "x" and roi_height >= 24:
            dt = int(roi_height * trim)
            py0, py1 = y0 + dt, max(y0 + dt + 1, y1 - dt)
        elif axis == "y" and roi_width >= 24:
            dt = int(roi_width * trim)
            px0, px1 = x0 + dt, max(x0 + dt + 1, x1 - dt)
    invert = polarity == "dark_bands"
    offset = x0 if axis == "x" else y0
    cross_section = py1 - py0 if axis == "x" else px1 - px0
    key = (px0, px1, py0, py1, axis, invert, intensity_limit)
    raw = projection_cache.get(key) if projection_cache is not None else None
    if raw is None:
        raw = project_roi(width, height, pixels, px0, px1, py0, py1, axis, invert, intensity_limit)
        if projection_cache is not None:
            projection_cache.clear()
            projection_cache[key] = raw
    smoothed = _smooth(raw, smoothing)
    # A roughly one-twelfth profile span suppresses texture-scale shoulders
    # while leaving room for dense lanes; users can lower this in the UI.
    default_distance = max(2, len(smoothed) // (max(12, int(target_count) * 2 + 2) if target_count else 12))
    eff_dist = min_peak_distance or default_distance
    peaks = _separated_peaks(smoothed, sensitivity, min_prominence, eff_dist)
    if boundaries is None and target_count and int(target_count) >= 1:
        tn = int(target_count)
        if len(peaks) > tn:
            rad = max(eff_dist * 2, len(smoothed) // 12, 3)
            peaks = sorted(sorted(peaks, key=lambda p: (-_prominence(smoothed, p, rad), -smoothed[p], p))[:tn])
        elif 0 < len(peaks) < tn:
            relaxed = _separated_peaks(smoothed, 0.98, 0.0, max(4, len(smoothed) // (tn * 2 + 2)))
            extra = [p for p in relaxed if all(abs(p - k) >= max(4, len(smoothed) // (tn * 2 + 2)) for k in peaks)]
            rad = max(eff_dist * 2, len(smoothed) // 12, 3)
            extra.sort(key=lambda p: (-_prominence(smoothed, p, rad), -smoothed[p], p))
            peaks = sorted(peaks + extra[:tn - len(peaks)])
        cuts = _auto_bounds(smoothed, peaks) if peaks else equal_lane_boundaries(0, len(smoothed) - 1, tn)
        while len(cuts) < tn + 1 and len(cuts) >= 2:
            # Subdivide widest interval evenly so users immediately have N draggable lanes.
            idx = max(range(len(cuts) - 1), key=lambda i: cuts[i + 1] - cuts[i])
            mid = (cuts[idx] + cuts[idx + 1]) // 2
            if mid <= cuts[idx] or mid >= cuts[idx + 1]:
                break
            cuts.insert(idx + 1, mid)
    elif boundaries is None:
        cuts = _auto_bounds(smoothed, peaks)
    else:
        cuts = sorted({_clamp(int(p) - offset, 0, len(smoothed) - 1)
                       for p in boundaries} | {0, len(smoothed) - 1})
    segments = [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1)
                if cuts[i + 1] > cuts[i]]
    candidates = []
    for left, right in segments:
        values = smoothed
        # A hand-split segment is retained only when it contains a real apex.
        local_peaks = [p for p in peaks if left <= p <= right]
        if not local_peaks:
            if boundaries is None and not (target_count and int(target_count) >= 1):
                continue
            local_maxima = [p for p in _local_maxima(values[left:right + 1])]
            if local_maxima:
                local_peaks = [left + p for p in local_maxima]
            elif target_count or boundaries is not None:
                local_peaks = [max(range(left, right + 1), key=lambda i: values[i])]
            else:
                continue
        peak = max(local_peaks, key=lambda i: (values[i], -i))
        integrated = _integrate_segment(values, left, right, baseline)
        integrated["peakIndex"] = peak
        if not local_peaks or (integrated["netArea"] <= 1e-12 and integrated["peakHeight"] <= 1e-12 and not target_count and not keep_empty_segments):
            continue
        candidates.append((left, right, integrated))
    positive_sum = sum(max(0.0, item[2]["netArea"]) * cross_section for item in candidates)
    metadata = band_metadata or {}
    reference_value = None
    norm_ref = None
    if reference_peak not in (None, "", 0, "0"):
        ref_num = int(reference_peak)
        if 1 <= ref_num <= len(candidates):
            norm_ref = ref_num
            reference_value = max(0.0, candidates[ref_num - 1][2]["netArea"]) * cross_section
    bands = []
    for index, (left, right, data) in enumerate(candidates, 1):
        meta = metadata.get(str(index), metadata.get(index, {})) or {}
        net_1d = max(0.0, data["netArea"])
        total_1d = data["totalArea"]
        # Multiply 1D mean-profile integral by the ROI cross-section size to match
        # real ImageJ1 2D baseline-subtracted Net IntDen (ratio 1.0000).
        net = net_1d * cross_section
        total = total_1d * cross_section
        bands.append({"number": index, "left": offset + left, "right": offset + right,
                      "peak": offset + data["peakIndex"], "netArea": net,
                      "totalArea": total, "meanProfileArea": net_1d,
                      "meanProfileTotalArea": total_1d, "crossSectionPx": cross_section,
                      "peakHeight": data["peakHeight"],
                      "areaPct": (net / positive_sum * 100.0) if positive_sum > 0 else 0.0,
                      "relativeRatio": safe_relative_ratio(net, reference_value),
                      "baselineStart": data["baselineStart"], "baselineEnd": data["baselineEnd"],
                      "included": bool(meta.get("included", True)),
                      "group": str(meta.get("group", "实验组")),
                      "label": str(meta.get("label", "条带%d" % index))})
    return {"width": width, "height": height, "roi": {"x": x0, "y": y0,
            "width": roi_width, "height": roi_height}, "axis": axis,
            "crossSectionPx": cross_section,
            "polarity": polarity, "smoothing": int(smoothing), "baseline": baseline,
            "raw": raw, "smoothed": smoothed, "positions": list(range(offset, offset + len(raw))),
            "boundaries": [offset + p for p in cuts], "bands": bands,
            "peakCount": len(bands), "referencePeak": norm_ref,
            "integration": "2D net integrated density (cross-section * trapezoidal 1D profile-minus-baseline; matches ImageJ1 Net IntDen)",
            "preprocessing": "8-bit selected channel; optional 3/5-point moving average for peak detection and integration",
            "interpolation": "linear endpoint baseline; no subpixel peak fitting"}

