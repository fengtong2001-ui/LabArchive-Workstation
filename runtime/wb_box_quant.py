"""ImageJ1-equivalent per-lane uniform-box WB quantification engine.

Computes equal-width, equal-height lane boxes centered on each lane's true
vertical peak centroid (per-lane Y tracking to resist slight gel tilt), with
adjacent upper + lower background rings matched pixel-for-pixel to ImageJ1
``IntDen - Area * BgMean`` (with optional ``ring_median`` for speck rejection).

Preserves native 16-bit unsigned integer dynamic range (0..65535) throughout
quantification; 8-bit arrays are generated strictly for UI preview thumbnails.
"""
from __future__ import annotations

import array
import math
import os
import shutil
import statistics
import subprocess
import tempfile
from pathlib import Path

from runtime.gel_profile import analyze_pixels, infer_roi_polarity
from runtime.image_channels import ImageConversionError, _decode_png, _png_gray_depth


def _clamp(value, low, high):
    return max(low, min(high, value))


def _native_channel_pixels(decoded, channel="gray"):
    """Decode PNG into native 8-bit bytes or 16-bit array('H'), plus 8-bit view."""
    width, height, depth, channels, bpc, rows = decoded
    if channel not in ("gray", "r", "g", "b"):
        raise ImageConversionError("invalid_channel", "Channel must be gray, r, g or b")
    if channels in (1, 2) and channel != "gray":
        raise ImageConversionError("channel_unavailable", "RGB channels are unavailable in grayscale images",
                                  {"channel": channel})
    if depth == 16:
        native = array.array("H", [0]) * (width * height)
        preview8 = bytearray(width * height)
        ch_idx = {"r": 0, "g": 1, "b": 2}
        for y, row in enumerate(rows):
            roff = y * width
            for x in range(width):
                base = x * channels * 2
                if channels in (1, 2):
                    val = (row[base] << 8) | row[base + 1]
                else:
                    vals = [((row[base + c * 2] << 8) | row[base + c * 2 + 1]) for c in range(3)]
                    if channel == "gray":
                        val = int(round(0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]))
                    else:
                        val = vals[ch_idx[channel]]
                val = _clamp(int(val), 0, 65535)
                native[roff + x] = val
                preview8[roff + x] = val >> 8
        return width, height, 16, 65535, native, bytes(preview8)
    # 8-bit path
    if channels == 1 and channel == "gray":
        data = b"".join(rows)
        return width, height, 8, 255, data, data
    out8 = bytearray(width * height)
    ch_idx = {"r": 0, "g": 1, "b": 2}
    for y, row in enumerate(rows):
        roff = y * width
        for x in range(width):
            base = x * channels
            if channels in (1, 2):
                val = row[base]
            else:
                vals = (row[base], row[base + 1], row[base + 2])
                if channel == "gray":
                    val = int(round(0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]))
                else:
                    val = vals[ch_idx[channel]]
            out8[roff + x] = _clamp(int(val), 0, 255)
    bdata = bytes(out8)
    return width, height, 8, 255, bdata, bdata


def decode_gray_native(source_path, channel="gray"):
    """Read image file (PNG/TIFF/JPEG) preserving native 8- or 16-bit grayscale pixels."""
    source = Path(source_path)
    original = source.read_bytes()
    decoded = None
    temp_dir = None
    try:
        if original.startswith(b"\x89PNG\r\n\x1a\n"):
            try:
                decoded = _decode_png(original)
            except ImageConversionError as exc:
                if exc.reason not in ("unsupported_png",):
                    raise
        if decoded is None:
            if not os.path.exists("/usr/bin/sips"):
                raise ImageConversionError("sips_unavailable", "Decoding this format requires macOS /usr/bin/sips")
            temp_dir = tempfile.mkdtemp(prefix="labarchive-wb-native-")
            converted = Path(temp_dir) / "decoded.png"
            proc = subprocess.run(["/usr/bin/sips", "-s", "format", "png", str(source), "--out", str(converted)],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
            if proc.returncode != 0 or not converted.is_file():
                raise ImageConversionError("image_decode_failed", "sips could not decode image")
            decoded = _decode_png(converted.read_bytes())
        width, height, depth, max_val, native, preview8 = _native_channel_pixels(decoded, channel)
        return {
            "width": width, "height": height,
            "bitDepth": depth, "maxVal": max_val,
            "pixelsNative": native, "pixels8": preview8,
        }
    finally:
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)


def write_native_gray_png(path, width, height, pixels_native, bit_depth):
    if bit_depth == 16:
        raw = b"".join(int(v).to_bytes(2, "big") for v in pixels_native)
        Path(path).write_bytes(_png_gray_depth(width, height, raw, 16))
    else:
        raw = pixels_native if isinstance(pixels_native, (bytes, bytearray)) else bytes(pixels_native)
        Path(path).write_bytes(_png_gray_depth(width, height, raw, 8))


def rotate_native_quarter_turns(width, height, pixels_native, bit_depth, turns):
    turns = turns % 4
    if turns == 0:
        return width, height, pixels_native
    nw, nh = (height, width) if turns in (1, 3) else (width, height)
    if bit_depth == 16:
        out = array.array("H", [0]) * (nw * nh)
    else:
        out = bytearray(nw * nh)
    for y in range(height):
        roff = y * width
        for x in range(width):
            if turns == 1:
                nx, ny = height - 1 - y, x
            elif turns == 2:
                nx, ny = width - 1 - x, height - 1 - y
            else:
                nx, ny = y, width - 1 - x
            out[ny * nw + nx] = pixels_native[roff + x]
    return nw, nh, (out if bit_depth == 16 else bytes(out))


def rotate_native_bilinear(width, height, pixels_native, bit_depth, angle_deg, pad_hex="FFFFFF"):
    """Rotate 16-bit (or 8-bit) grayscale image clockwise by ``angle_deg`` preserving bit depth."""
    rad = math.radians(float(angle_deg) % 360.0)
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    nw = max(1, int(math.ceil(abs(width * cos_a) + abs(height * sin_a))))
    nh = max(1, int(math.ceil(abs(width * sin_a) + abs(height * cos_a))))
    pad_hex = (pad_hex or "FFFFFF").strip().lstrip("#").upper()
    if len(pad_hex) == 6:
        r, g, b = int(pad_hex[0:2], 16), int(pad_hex[2:4], 16), int(pad_hex[4:6], 16)
        lum8 = 0.2126 * r + 0.7152 * g + 0.0722 * b
    else:
        lum8 = 255.0
    max_val = 65535 if bit_depth == 16 else 255
    pad_val = int(round(lum8 * (257.0 if bit_depth == 16 else 1.0)))
    pad_val = _clamp(pad_val, 0, max_val)
    out = array.array("H", [pad_val]) * (nw * nh) if bit_depth == 16 else bytearray([pad_val]) * (nw * nh)
    cx_src = (width - 1) / 2.0
    cy_src = (height - 1) / 2.0
    cx_dst = (nw - 1) / 2.0
    cy_dst = (nh - 1) / 2.0
    for y in range(nh):
        dy = y - cy_dst
        roff = y * nw
        for x in range(nw):
            dx = x - cx_dst
            # Clockwise screen rotation inverse mapping:
            sx = cx_src + dx * cos_a + dy * sin_a
            sy = cy_src - dx * sin_a + dy * cos_a
            if sx < -0.5 or sy < -0.5 or sx > width - 0.5 or sy > height - 0.5:
                continue
            sx = _clamp(sx, 0.0, width - 1.0)
            sy = _clamp(sy, 0.0, height - 1.0)
            x0 = int(math.floor(sx))
            y0 = int(math.floor(sy))
            x1 = min(width - 1, x0 + 1)
            y1 = min(height - 1, y0 + 1)
            fx = sx - x0
            fy = sy - y0
            v00 = pixels_native[y0 * width + x0]
            v10 = pixels_native[y0 * width + x1]
            v01 = pixels_native[y1 * width + x0]
            v11 = pixels_native[y1 * width + x1]
            val = ((v00 * (1.0 - fx) + v10 * fx) * (1.0 - fy) +
                   (v01 * (1.0 - fx) + v11 * fx) * fy)
            out[roff + x] = _clamp(int(round(val)), 0, max_val)
    return nw, nh, (out if bit_depth == 16 else bytes(out))


def measure_box_with_ring(w, h, pixels, box, *, polarity="dark_bands", bg_band_px=8,
                          bg_method="ring_mean", max_val=255):
    """Exact ImageJ1-equivalent rectangular box integral minus upper/lower ring background.

    For ``dark_bands``: signal = max_val - raw; saturation checks raw == 0.
    For ``bright_bands``: signal = raw; saturation checks raw == max_val.
    """
    if polarity not in ("dark_bands", "bright_bands"):
        raise ValueError("polarity must be dark_bands or bright_bands")
    if bg_method not in ("ring_mean", "ring_median"):
        raise ValueError("bg_method must be ring_mean or ring_median")
    bx = _clamp(int(round(box["x"])), 0, max(0, w - 1))
    by = _clamp(int(round(box["y"])), 0, max(0, h - 1))
    bw = _clamp(int(round(box["width"])), 1, w - bx)
    bh = _clamp(int(round(box["height"])), 1, h - by)
    bg_px = _clamp(int(round(bg_band_px if bg_band_px is not None else 8)), 1, 64)
    dark = polarity == "dark_bands"
    box_area = bw * bh
    box_sum = 0
    sat_count = 0
    peak_sig = 0
    for y in range(by, by + bh):
        roff = y * w
        for x in range(bx, bx + bw):
            v = int(pixels[roff + x])
            box_sum += v
            sig = (max_val - v) if dark else v
            if sig > peak_sig:
                peak_sig = sig
            if (dark and v == 0) or (not dark and v == max_val):
                sat_count += 1
    raw_sum_sig = float(max_val * box_area - box_sum) if dark else float(box_sum)
    # Upper and lower same-width background rings.
    uy0 = max(0, by - bg_px)
    uy1 = by
    ly0 = by + bh
    ly1 = min(h, by + bh + bg_px)
    ring_vals = []
    for ry in range(uy0, uy1):
        roff = ry * w
        for x in range(bx, bx + bw):
            ring_vals.append(int(pixels[roff + x]))
    for ry in range(ly0, ly1):
        roff = ry * w
        for x in range(bx, bx + bw):
            ring_vals.append(int(pixels[roff + x]))
    edge_clamped = (uy1 - uy0) == 0 or (ly1 - ly0) == 0
    if ring_vals:
        bg_raw = (float(statistics.median(ring_vals)) if bg_method == "ring_median"
                  else (sum(ring_vals) / float(len(ring_vals))))
    else:
        bg_raw = float(max_val) if dark else 0.0
    bg_sig = (float(max_val) - bg_raw) if dark else bg_raw
    signed_net = raw_sum_sig - box_area * bg_sig
    if abs(signed_net) < 1e-7:
        signed_net = 0.0
    net_int_den = signed_net if signed_net > 0.0 else 0.0
    sat_pct = sat_count / float(box_area)
    return {
        "box": {"x": bx, "y": by, "width": bw, "height": bh},
        "upperRing": {"x": bx, "y": uy0, "width": bw, "height": max(0, uy1 - uy0)},
        "lowerRing": {"x": bx, "y": ly0, "width": bw, "height": max(0, ly1 - ly0)},
        "boxArea": box_area,
        "boxRawSum": float(box_sum),
        "boxRawMean": box_sum / float(box_area),
        "rawIntDen": raw_sum_sig,
        "bgRawMean": bg_raw,
        "bgMean": bg_sig,
        "signedNetIntDen": signed_net,
        "netIntDen": net_int_den,
        "peakHeight": float(peak_sig),
        "saturatedCount": sat_count,
        "saturatedPct": sat_pct,
        "saturatedWarning": sat_pct > 0.05,
        "edgeClamped": edge_clamped,
    }


def _vertical_track_and_fwhm(w, h, pixels, cx, ry0, ry1, half_probe, polarity, max_val):
    dark = polarity == "dark_bands"
    x0 = max(0, int(round(cx)) - half_probe)
    x1 = min(w, int(round(cx)) + half_probe + 1)
    if x1 <= x0 or ry1 <= ry0:
        return (ry0 + ry1) / 2.0, max(10.0, (ry1 - ry0) * 0.35)
    col_n = float(x1 - x0)
    prof = []
    for y in range(ry0, ry1):
        roff = y * w
        s = 0.0
        for x in range(x0, x1):
            v = int(pixels[roff + x])
            s += (max_val - v) if dark else v
        prof.append(s / col_n)
    # Robust local baseline from lower 20% quantile.
    sp = sorted(prof)
    base = sp[max(0, min(len(sp) - 1, int(len(sp) * 0.2)))]
    rel = [max(0.0, val - base) for val in prof]
    peak_i = max(range(len(rel)), key=lambda i: rel[i])
    peak_v = rel[peak_i]
    if peak_v <= 1e-6:
        return (ry0 + ry1) / 2.0, max(10.0, min(16.0, (ry1 - ry0) * 0.3))
    half_v = peak_v * 0.5
    top = peak_i
    while top > 0 and rel[top - 1] >= half_v:
        top -= 1
    bot = peak_i
    while bot + 1 < len(rel) and rel[bot + 1] >= half_v:
        bot += 1
    fwhm = max(4.0, float(bot - top + 1))
    # Weighted centroid within [peak - fwhm, peak + fwhm] to avoid skewed edges.
    rad = max(3, int(round(fwhm)))
    c_lo = max(0, peak_i - rad)
    c_hi = min(len(rel) - 1, peak_i + rad)
    w_sum = 0.0
    wy_sum = 0.0
    for i in range(c_lo, c_hi + 1):
        if rel[i] > 0:
            w_sum += rel[i]
            wy_sum += rel[i] * (ry0 + i + 0.5)
    cy = (wy_sum / w_sum) if w_sum > 0 else (ry0 + peak_i + 0.5)
    return cy, fwhm


def _horizontal_track_center_and_fwhm(w, h, pixels, left_x, right_x, cy, half_h, polarity, max_val):
    """Find true baseline-subtracted horizontal peak centroid & FWHM inside a lane segment."""
    dark = polarity == "dark_bands"
    x0 = _clamp(int(round(left_x)), 0, max(0, w - 1))
    x1 = _clamp(int(round(right_x)), x0 + 1, w)
    y0 = _clamp(int(round(cy - half_h)), 0, max(0, h - 1))
    y1 = _clamp(int(round(cy + half_h)) + 1, y0 + 1, h)
    row_n = float(y1 - y0)
    prof = []
    for x in range(x0, x1):
        s = 0.0
        for y in range(y0, y1):
            v = int(pixels[y * w + x])
            s += (max_val - v) if dark else v
        prof.append(s / row_n)
    # Subtract linear baseline between segment edges so gradient cannot skew center.
    n = len(prof)
    if n < 3:
        return (x0 + x1) / 2.0, float(n)
    b0, b1 = min(prof[:max(1, min(4, n // 4))]), min(prof[max(0, n - max(1, min(4, n // 4))):])
    rel = [max(0.0, prof[i] - (b0 + (b1 - b0) * (i / float(n - 1)))) for i in range(n)]
    peak_i = max(range(n), key=lambda i: rel[i])
    peak_v = rel[peak_i]
    if peak_v <= 1e-6:
        return (x0 + x1) / 2.0, max(12.0, float(n) * 0.6)
    half_v = peak_v * 0.5
    lx = peak_i
    while lx > 0 and rel[lx - 1] >= half_v:
        lx -= 1
    rx = peak_i
    while rx + 1 < n and rel[rx + 1] >= half_v:
        rx += 1
    fwhm_x = max(4.0, float(rx - lx + 1))
    rad = max(3, int(round(fwhm_x)))
    c_lo = max(0, peak_i - rad)
    c_hi = min(n - 1, peak_i + rad)
    w_sum = sum(rel[i] for i in range(c_lo, c_hi + 1) if rel[i] > 0)
    wx_sum = sum(rel[i] * (x0 + i + 0.5) for i in range(c_lo, c_hi + 1) if rel[i] > 0)
    cx = (wx_sum / w_sum) if w_sum > 0 else (x0 + peak_i + 0.5)
    return cx, fwhm_x


def _estimate_tilt_deg(centers):
    """Estimate gel slope angle (degrees) via OLS on [(cx, cy), ...]."""
    if len(centers) < 2:
        return 0.0
    mx = sum(c[0] for c in centers) / len(centers)
    my = sum(c[1] for c in centers) / len(centers)
    vx = sum((c[0] - mx) ** 2 for c in centers)
    if vx <= 1e-6:
        return 0.0
    cov = sum((c[0] - mx) * (c[1] - my) for c in centers)
    return round(math.degrees(math.atan(cov / vx)), 2)


def native_profile(width, height, pixels, *, bit_depth, polarity, **options):
    """Feed native intensity values to the profile integrator in positive signal space."""
    if polarity not in ("dark_bands", "bright_bands"):
        raise ValueError("invalid polarity")
    limit = (1 << bit_depth) - 1
    if bit_depth == 16:
        if polarity == "dark_bands":
            pixels = array.array("H", (limit - v for v in pixels))
        # The shared integrator's dark-band inversion is specific to 8-bit input.
        result = analyze_pixels(width, height, pixels, polarity="bright_bands", **options)
    else:
        result = analyze_pixels(width, height, pixels, polarity=polarity, **options)
    result["preprocessing"] = result["preprocessing"].replace("8-bit", f"{bit_depth}-bit", 1)
    result.update(polarity=polarity, bitDepth=bit_depth, maxVal=limit)
    return result


def detect_uniform_boxes(w, h, pixels_native, pixels8=None, *, roi=None, polarity=None,
                         bit_depth=8, max_val=None, target_count=None,
                         box_w=None, box_h=None, bg_band_px=8, bg_method="ring_mean",
                         smoothing=3, sensitivity=0.65, min_prominence=0.0,
                         min_peak_distance=0, custom_boxes=None,
                         first_lane_marker=False):
    """Detect lanes inside ROI, assign uniform boxW x boxH with per-lane Y tracking, and integrate."""
    max_val = int(max_val or (65535 if bit_depth == 16 else 255))
    if pixels8 is None:
        if bit_depth == 16:
            pixels8 = bytes(_clamp(int(v) >> 8, 0, 255) for v in pixels_native)
        else:
            pixels8 = pixels_native if isinstance(pixels_native, (bytes, bytearray)) else bytes(pixels_native)
    if roi:
        rx = _clamp(int(roi.get("x", 0)), 0, max(0, w - 1))
        ry = _clamp(int(roi.get("y", 0)), 0, max(0, h - 1))
        rw = _clamp(int(roi.get("width", w - rx)), 1, w - rx)
        rh = _clamp(int(roi.get("height", h - ry)), 1, h - ry)
    else:
        rx, ry, rw, rh = 0, 0, w, h
    use_roi = {"x": rx, "y": ry, "width": rw, "height": rh}
    if not polarity:
        polarity = infer_roi_polarity(w, h, pixels8, use_roi)
    bg_px = _clamp(int(round(bg_band_px if bg_band_px is not None else 8)), 1, 64)
    # Run existing proven horizontal peak finder for 1D curve & initial lane centers.
    trim_pct = 0.06 if roi is not None else 0.0
    base_profile = native_profile(
        w, h, pixels_native, bit_depth=bit_depth, roi=roi, polarity=polarity, axis="x",
        smoothing=int(smoothing or 3), sensitivity=float(sensitivity if sensitivity is not None else 0.65),
        min_prominence=float(min_prominence or 0.0), min_peak_distance=int(min_peak_distance or 0),
        baseline="local", reference_peak=None, target_count=target_count,
        trim_edges_pct=trim_pct, keep_empty_segments=False,
    )
    if custom_boxes is not None and isinstance(custom_boxes, list):
        raw_centers = []
        est_fwhms = []
        span_ws = []
        clean_cb = sorted(
            [cb for cb in custom_boxes if isinstance(cb, dict) and "cx" in cb and "cy" in cb],
            key=lambda cb: float(cb["cx"]),
        )
        for cb in clean_cb:
            cx_v = _clamp(float(cb["cx"]), rx + 1, rx + rw - 1)
            cy_v = _clamp(float(cb["cy"]), ry + 1, ry + rh - 1)
            raw_centers.append((cx_v, cy_v))
            _, fh = _vertical_track_and_fwhm(w, h, pixels_native, cx_v, ry, ry + rh, 8, polarity, max_val)
            est_fwhms.append(fh)
        if len(raw_centers) >= 2:
            diffs = [raw_centers[i + 1][0] - raw_centers[i][0] for i in range(len(raw_centers) - 1)]
            span_ws = [max(16.0, d * 0.72) for d in diffs]
    else:
        raw_bands = base_profile.get("bands") or []
        if not raw_bands:
            raw_centers, est_fwhms, span_ws = [], [], []
        else:
            xs = [(b["left"] + b["right"]) / 2.0 for b in raw_bands]
            spacings = [xs[i + 1] - xs[i] for i in range(len(xs) - 1)] if len(xs) >= 2 else [max(24.0, rw * 0.4)]
            min_sp = max(12.0, min(spacings))
            half_probe = _clamp(int(round(min_sp * 0.25)), 5, 28)
            raw_centers = []
            est_fwhms = []
            span_ws = []
            for b in raw_bands:
                cx_init = float(b.get("peakPosition") if b.get("peakPosition") is not None else (b["left"] + b["right"]) / 2.0)
                cy_v, fh = _vertical_track_and_fwhm(w, h, pixels_native, cx_init, ry, ry + rh, half_probe, polarity, max_val)
                cx_v, fw = _horizontal_track_center_and_fwhm(
                    w, h, pixels_native, b["left"], b["right"], cy_v, max(4.0, fh), polarity, max_val
                )
                cy_v, fh = _vertical_track_and_fwhm(w, h, pixels_native, cx_v, ry, ry + rh, half_probe, polarity, max_val)
                raw_centers.append((cx_v, cy_v))
                est_fwhms.append(fh)
                span_ws.append(max(12.0, fw * 1.85))
    # Compute unified boxW & boxH decoupled from outer big ROI height.
    if raw_centers:
        if len(raw_centers) >= 2:
            min_spacing = max(12.0, min(raw_centers[i + 1][0] - raw_centers[i][0] for i in range(len(raw_centers) - 1)))
        else:
            min_spacing = float(rw)
        if box_h is not None and int(box_h) > 0:
            uni_h = _clamp(int(round(box_h)), 6, h)
        else:
            med_fwhm = statistics.median(est_fwhms) if est_fwhms else 12.0
            min_enclose = int(round(med_fwhm * 1.35))
            desired_h = max(min_enclose, min(int(round(med_fwhm * 2.5)), max(56, min_enclose)))
            max_fit_h = max(18, rh - 2) if rh > 24 else rh
            uni_h = _clamp(desired_h, 18, min(h, max_fit_h))
        if box_w is not None and int(box_w) > 0:
            uni_w = _clamp(int(round(box_w)), 6, w)
        else:
            med_w = statistics.median(span_ws) if span_ws else min_spacing * 0.72
            max_no_overlap = max(12, int(round(min_spacing * 0.88)))
            uni_w = _clamp(int(round(min(med_w * 0.9, max_no_overlap))), 14, max(14, max_no_overlap))
    else:
        uni_w = _clamp(int(round(box_w or 40)), 6, w)
        uni_h = _clamp(int(round(box_h or 26)), 6, h)

    tilt_deg = _estimate_tilt_deg(raw_centers)
    # In image coordinates (+Y downward), positive slope means right side is lower;
    # rotating counter-clockwise (-tilt_deg) levels it horizontally.
    suggested_rot = round(-tilt_deg, 2) if abs(tilt_deg) >= 0.3 else 0.0

    bands = []
    total_net = 0.0
    for idx, (cx_v, cy_v) in enumerate(raw_centers, 1):
        bx = _clamp(int(round(cx_v - uni_w / 2.0)), 0, max(0, w - uni_w))
        by = _clamp(int(round(cy_v - uni_h / 2.0)), 0, max(0, h - uni_h))
        m = measure_box_with_ring(
            w, h, pixels_native,
            {"x": bx, "y": by, "width": uni_w, "height": uni_h},
            polarity=polarity, bg_band_px=bg_px, bg_method=bg_method, max_val=max_val,
        )
        total_net += m["netIntDen"]
        norm_cx = (cx_v - rx) / float(max(1, rw))
        bands.append({
            "number": idx,
            "left": bx,
            "right": bx + uni_w - 1,
            "cx": round(cx_v, 1),
            "cy": round(cy_v, 1),
            "normCx": round(norm_cx, 4),
            "box": m["box"],
            "upperRing": m["upperRing"],
            "lowerRing": m["lowerRing"],
            "boxArea": m["boxArea"],
            "rawIntDen": m["rawIntDen"],
            "totalArea": m["rawIntDen"],
            "netArea": m["netIntDen"],
            "netIntDen": m["netIntDen"],
            "signedNetIntDen": m["signedNetIntDen"],
            "bgMean": m["bgMean"],
            "bgRawMean": m["bgRawMean"],
            "baselineStart": m["bgMean"],
            "baselineEnd": m["bgMean"],
            "peakHeight": m["peakHeight"],
            "saturatedCount": m["saturatedCount"],
            "saturatedPct": m["saturatedPct"],
            "saturatedWarning": m["saturatedWarning"],
            "edgeClamped": m["edgeClamped"],
            "relativeRatio": None,
            "areaPct": 0.0,
        })
    for b in bands:
        b["areaPct"] = (b["netIntDen"] / total_net * 100.0) if total_net > 0 else 0.0

    # Build box boundaries for compatibility with existing overlay helpers.
    if bands:
        bnds = [bands[0]["left"]]
        for i in range(len(bands) - 1):
            bnds.append(int(round((bands[i]["right"] + bands[i + 1]["left"]) / 2.0)))
        bnds.append(bands[-1]["right"])
    else:
        bnds = []

    out = dict(base_profile)
    out.update({
        "quantMethod": "uniform_box",
        "bitDepth": bit_depth,
        "maxVal": max_val,
        "boxW": uni_w,
        "boxH": uni_h,
        "bgBandPx": bg_px,
        "bgMethod": bg_method,
        "estimatedTiltDeg": tilt_deg,
        "suggestedRotationDeg": suggested_rot,
        "firstLaneMarker": bool(first_lane_marker),
        "customBoxes": custom_boxes is not None,
        "peakCount": len(bands),
        "bands": bands,
        "boundaries": bnds,
        "manualSplits": False,
        "polarity": polarity,
        "axis": "x",
        "roi": use_roi,
        "saturatedBandCount": sum(1 for b in bands if b["saturatedWarning"]),
        "totalNetArea": total_net,
    })
    return out
