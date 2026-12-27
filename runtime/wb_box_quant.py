"""ImageJ1 per-lane uniform-box WB quantification engine.

Computes equal-width, equal-height lane boxes centered on each lane's true
vertical peak centroid (per-lane Y tracking to resist slight gel tilt), with
adjacent upper + lower background rings matched pixel-for-pixel to ImageJ1
``IntDen - Area * BgMean`` (with optional ``ring_median`` for speck rejection).

Preserves native 16-bit unsigned integer dynamic range (0..65535) throughout
quantification; 8-bit planes support previews and automatic membrane localization.
"""
from __future__ import annotations

import math
import statistics
import numpy as np
from scipy.signal import peak_widths
from scipy import ndimage
from scipy.stats import linregress, median_abs_deviation, theilslopes
from runtime.authoritative_stats import provenance
from runtime.gel_profile import analyze_pixels, infer_roi_polarity, project_roi
from runtime.image_channels import decode_gray_native, write_native_gray_png
from runtime.imagej_v2 import client as ij


def _clamp(value, low, high):
    return max(low, min(high, value))


def rotate_native_bilinear(width, height, pixels_native, bit_depth, angle_deg, pad_hex="FFFFFF"):
    lum = sum(int(pad_hex[i:i+2],16)*weight for i,weight in zip((0,2,4),(.2126,.7152,.0722)))
    result = ij.native(ij.plane("native",width,height,pixels_native,bit_depth,
                                angle=angle_deg,pad=round(lum*(257 if bit_depth==16 else 1))))
    return result["width"], result["height"], result["pixelsNative"]


def measure_centers(w,h,pixels,centers,bw,bh,polarity,band,method,limit,rolling_radius=0):
    boxes = [dict(x=_clamp(round(x-bw/2),0,max(0,w-bw)), y=_clamp(round(y-bh/2),0,max(0,h-bh)),
                  width=min(w,bw),height=min(h,bh)) for x,y in centers]
    if not boxes:
        return []
    rb = max(0.0, min(500.0, float(rolling_radius or 0.0)))
    rows = ij.plane("boxes",w,h,pixels,16 if limit>255 else 8,boxes=boxes,band=band,
                    median=method=="ring_median",sat=0 if polarity=="dark_bands" else limit,
                    radius=rb)
    if len(rows) != len(boxes):
        raise ValueError("ImageJ ROI count mismatch")
    return [measure_box_with_ring(w,h,pixels,b,polarity=polarity,bg_band_px=band,bg_method=method,
                                  max_val=limit,stats=r,rolling_radius=rb) for b,r in zip(boxes,rows)]


def measure_box_with_ring(w, h, pixels, box, *, polarity="dark_bands", bg_band_px=8,
                          bg_method="ring_mean", max_val=255, stats=None, rolling_radius=0):
    """Exact ImageJ1 rectangular box integral minus upper/lower ring or Rolling Ball background.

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
    rb = max(0.0, min(500.0, float(rolling_radius or 0.0)))
    dark = polarity == "dark_bands"
    box_area = bw * bh
    if stats is None:
        stats = ij.plane("boxes",w,h,pixels,16 if max_val>255 else 8,
                         boxes=[dict(x=bx,y=by,width=bw,height=bh)],band=bg_px,
                         median=bg_method=="ring_median",sat=0 if dark else max_val,
                         radius=rb)[0]
    box_sum, minimum, maximum, sat_count, bg_raw = stats
    box_sum = round(box_sum)
    peak_sig = max_val-minimum if dark else maximum
    raw_sum_sig = float(max_val * box_area - box_sum) if dark else float(box_sum)
    # Upper and lower same-width background rings.
    uy0 = max(0, by - bg_px)
    uy1 = by
    ly0 = by + bh
    ly1 = min(h, by + bh + bg_px)
    edge_clamped = uy0 == uy1 or ly0 == ly1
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
    prof = project_roi(w, h, pixels, x0, x1, ry0, ry1, "y", dark, max_val)
    # Robust local baseline from lower 20% quantile.
    sp = sorted(prof)
    base = sp[max(0, min(len(sp) - 1, int(len(sp) * 0.2)))]
    rel = [max(0.0, val - base) for val in prof]
    peak_i = max(range(len(rel)), key=lambda i: rel[i])
    peak_v = rel[peak_i]
    if peak_v <= 1e-6:
        return (ry0 + ry1) / 2.0, max(10.0, min(16.0, (ry1 - ry0) * 0.3))
    fwhm = max(4.0, float(peak_widths([0, *rel, 0], [peak_i+1])[0][0]))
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
    prof = project_roi(w, h, pixels, x0, x1, y0, y1, "x", dark, max_val)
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
    fwhm_x = max(4.0, float(peak_widths([0, *rel, 0], [peak_i+1])[0][0]))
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
    x, y = zip(*centers)
    if max(x) == min(x):
        return 0.0
    return round(math.degrees(math.atan(linregress(x, y).slope)), 2)


def native_profile(width, height, pixels, *, bit_depth, polarity, **options):
    """Feed native intensity values to the profile integrator in positive signal space."""
    if polarity not in ("dark_bands", "bright_bands"):
        raise ValueError("invalid polarity")
    limit = (1 << bit_depth) - 1
    result = analyze_pixels(width, height, pixels, polarity=polarity, intensity_limit=limit, **options)
    result["preprocessing"] = result["preprocessing"].replace("8-bit", f"{bit_depth}-bit", 1)
    result.update(polarity=polarity, bitDepth=bit_depth, maxVal=limit)
    return result


def _band_components(w, h, pixels, depth, roi, polarity, first_marker=False):
    """SciPy measurements in native intensity space. Reject edge-connected housing."""
    rx, ry, rw, rh = (roi[k] for k in ("x", "y", "width", "height"))
    if min(rw, rh) < 8:
        return None
    plane = (np.frombuffer(pixels, dtype=np.uint8) if isinstance(pixels, (bytes, bytearray)) and depth == 8
             else np.asarray(pixels))
    # Bound temporary arrays on high-resolution acquisitions.
    step = max(1, math.ceil(max(rw, rh) / 1800))
    a = plane.reshape(h, w)[ry:ry+rh:step, rx:rx+rw:step].astype(np.float32)
    if min(a.shape) < 8:
        return None
    if polarity == "dark_bands":
        a = -a
    smooth = ndimage.gaussian_filter(a, 1.2)
    # Constant rotation padding is not a sample of sensor noise.
    residuals = (a-smooth).ravel()
    varying = residuals[residuals != 0]
    noise = median_abs_deviation(varying if varying.size > residuals.size*.25 else residuals, scale="normal")
    # A smooth illumination gradient across lanes must not join the last lanes
    # into the image border. Only detrend when columns have similar backgrounds.
    columns = np.median(smooth, axis=0)
    if np.ptp(columns) > 4*noise:
        trend = linregress(np.arange(columns.size), columns)
        if abs(trend.rvalue) > .95:
            smooth -= trend.slope * np.arange(columns.size)
            rows = np.median(smooth, axis=1)
            if np.ptp(rows) > 4*noise:
                vertical = linregress(np.arange(rows.size), rows)
                if abs(vertical.rvalue) > .95:
                    smooth -= vertical.slope * np.arange(rows.size)[:, None]
        elif np.ptp(columns) < .35*np.ptp(smooth):
            smooth -= columns
    background = np.median(smooth)
    threshold = max(2.5 * noise, .025 * (np.percentile(smooth, 99.5)-background), 1.)
    labels, count = ndimage.label(smooth > background + threshold)
    if not 3 <= count <= 2048:
        return None
    objects = []
    for idx, (ys, xs) in enumerate(ndimage.find_objects(labels), 1):
        width, height = xs.stop-xs.start, ys.stop-ys.start
        if (xs.start == 0 or xs.stop == a.shape[1]
                or width < max(5, a.shape[1]/100) or width > .4*a.shape[1]
                or height < 3 or height > width*1.6):
            continue
        mass = np.where(labels[ys, xs] == idx, smooth[ys, xs]-background, 0.)
        if np.count_nonzero(mass) < .3 * width * height:
            continue
        cy, cx = ndimage.center_of_mass(mass)
        # Half-prominence widths on projections exclude the blur halo.
        widths = []
        for axis in (0, 1):
            p = np.pad(mass.sum(axis=axis), 1)
            widths.append(peak_widths(p, [np.argmax(p)])[0][0] * step)
        objects.append((rx+(xs.start+cx)*step+.5, ry+(ys.start+cy)*step+.5, *widths))
    if not 3 <= len(objects) <= 96:
        return None
    points = np.asarray(sorted(objects))
    sample = points[1:] if first_marker else points
    # Narrow ladder fragments must not dominate the regression by their count.
    typical_width = np.percentile(sample[:, 2], 70)
    sample = sample[sample[:, 2] >= .58 * typical_width]
    if len(sample) < 3 or np.ptp(sample[:, 0]) < rw*.25:
        return None
    slope = theilslopes(sample[:, 1], sample[:, 0]).slope
    residual = sample[:, 1] - slope * sample[:, 0]
    keep = np.abs(residual-np.median(residual)) <= max(2., np.median(sample[:, 3])*.45)
    row = sample[keep]
    if len(row) < max(3, .6*len(sample)) or np.ptp(row[:, 0]) < rw*.25:
        return None
    gaps = np.diff(row[:, 0])
    if min(gaps) < .45*np.median(gaps) or max(gaps) > 1.85*np.median(gaps):
        return None
    fit = theilslopes(row[:, 1], row[:, 0], alpha=.90)
    angle = round(float(np.rad2deg(np.arctan(fit.slope))), 2)
    spread = float(np.rad2deg(np.arctan(fit.high_slope)-np.arctan(fit.low_slope)))
    if not math.isfinite(spread) or spread > 2 or abs(angle) > 15.25:
        return None
    correction = -angle if abs(angle) >= .3 and fit.low_slope*fit.high_slope > 0 else 0.
    if first_marker:
        row = np.vstack((points[0], row))
    return row, dict(tiltDeg=angle, correctionDeg=correction, intervalWidthDeg=round(spread, 3),
                     candidates=len(points), accepted=len(row), sampleStep=step,
                     threshold=float(threshold), minDegrees=.3, maxDegrees=15.25)


def detect_uniform_boxes(w, h, pixels_native, pixels8=None, *, roi=None, polarity=None,
                         bit_depth=8, max_val=None, target_count=None,
                         box_w=None, box_h=None, bg_band_px=8, bg_method="ring_mean",
                         smoothing=3, sensitivity=0.65, min_prominence=0.0,
                         min_peak_distance=0, custom_boxes=None,
                         first_lane_marker=False, rolling_radius=0):
    """Detect lanes inside ROI, assign uniform boxW x boxH with per-lane Y tracking, and integrate."""
    max_val = int(max_val or (65535 if bit_depth == 16 else 255))
    rb = max(0.0, min(500.0, float(rolling_radius or 0.0)))
    if pixels8 is None:
        if bit_depth == 16:
            pixels8 = (np.asarray(pixels_native,dtype=np.uint16)>>8).astype("u1").tobytes()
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
    components = None
    if custom_boxes is None:
        components = _band_components(w, h, pixels_native, bit_depth, use_roi, polarity, first_lane_marker)
        if components and target_count and len(components[0]) != int(target_count):
            components = None
    if components:
        row, diagnostics = components
        raw_centers = row[:, :2].tolist()
        est_fwhms = row[:, 3].tolist()
        span_ws = (row[:, 2] * 1.4).tolist()
    elif custom_boxes is not None and isinstance(custom_boxes, list):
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
            desired_h = max(min_enclose, min(int(round(med_fwhm * (1.65 if components else 2.5))), max(56, min_enclose)))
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

    if not components:
        diagnostics = dict(tiltDeg=_estimate_tilt_deg(raw_centers), correctionDeg=0.,
                           reason="insufficient_consensus")
    tilt_deg = diagnostics["tiltDeg"]
    # In image coordinates (+Y downward), positive slope means right side is lower;
    # rotating counter-clockwise (-tilt_deg) levels it horizontally.
    suggested_rot = diagnostics["correctionDeg"]

    bands = []
    total_net = 0.0
    measures = measure_centers(w,h,pixels_native,raw_centers,uni_w,uni_h,polarity,bg_px,bg_method,max_val,rolling_radius=rb)
    for idx, ((cx_v, cy_v), m) in enumerate(zip(raw_centers, measures), 1):
        bx, by = m["box"]["x"], m["box"]["y"]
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

    prov_method = ("ImageJ1.BackgroundSubtracter.rollingBallBackground/ImageJ1.ImageStatistics/scipy.signal.peak_widths/scipy.stats.linregress"
                   if rb > 0 else "ImageJ1.ImageStatistics/scipy.signal.peak_widths/scipy.stats.linregress")
    if components:
        prov_method = (prov_method + "/scipy.stats.theilslopes" +
                       "/scipy.ndimage.gaussian_filter/label/find_objects/center_of_mass/scipy.stats.median_abs_deviation")
    out = dict(base_profile)
    out.update({
        "engineProvenance": provenance(prov_method, imageJ=ij.call("version"), bitDepth=bit_depth,
            bgMethod=("rolling_ball" if rb > 0 else bg_method), bgBandPx=bg_px, rollingBallRadius=rb,
            boxW=uni_w, boxH=uni_h, polarity=polarity, detection=diagnostics),
        "detection": diagnostics,
        "quantMethod": "uniform_box",
        "bitDepth": bit_depth,
        "maxVal": max_val,
        "boxW": uni_w,
        "boxH": uni_h,
        "bgBandPx": bg_px,
        "bgMethod": bg_method,
        "rollingBallRadius": rb,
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
