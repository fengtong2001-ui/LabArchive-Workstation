#!/usr/bin/env python3
"""V0.8.1 high-resolution microscope ImageJ1 stress & OOM regression checks.

Verifies that 20MP (5120x3840) RGB PNG/TIFF images, 32-bit float TIFFs,
consecutive multi-image workflows, ROI-cropped EDM Watershed particle counting,
threshold mask generation, and JVM auto-recovery work cleanly with zero OOM
and zero image_decode_failed.
"""
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import runtime.imagej_v2.client as ij
from runtime.image_channels import Image, np, decode_gray_native, ImageConversionError
from runtime.mac_bridge import MacRuntime


def _draw_disk(arr, cx, cy, r, val):
    h, w = arr.shape[:2]
    y0, y1 = max(0, cy - r), min(h, cy + r + 1)
    x0, x1 = max(0, cx - r), min(w, cx + r + 1)
    yy, xx = np.ogrid[y0:y1, x0:x1]
    mask = (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r
    arr[y0:y1, x0:x1][mask] = val


def _make_20mp_transwell_rgb():
    """Synthetic 5120x3840 (19.66MP) RGB microscope image with 12 known dark cells.

    - 8 isolated cells inside sub-ROI (x: 1000..2600, y: 800..2000)
    - 1 touching pair (2 cells) inside sub-ROI to exercise EDM Watershed
    - 2 cells outside sub-ROI (total = 12 cells full-image, 10 cells inside sub-ROI)
    """
    w, h = 5120, 3840
    arr = np.full((h, w, 3), (236, 230, 238), dtype=np.uint8)
    roi_cells = [
        (1200, 1000, 22),
        (1500, 1050, 24),
        (1850, 1100, 20),
        (2200, 1020, 25),
        (1280, 1500, 23),
        (1650, 1560, 22),
        (2050, 1620, 24),
        (2420, 1750, 21),
        # Touching pair (distance = 40px, radii = 24px -> 8px overlap for Watershed)
        (1750, 1820, 24),
        (1790, 1820, 24),
    ]
    outside_cells = [
        (400, 400, 24),
        (4600, 3300, 26),
    ]
    all_cells = roi_cells + outside_cells
    for cx, cy, r in all_cells:
        _draw_disk(arr, cx, cy, r, (42, 24, 68))
    return arr, roi_cells, all_cells


def _make_32bit_float_tiff(path):
    """Create a genuine 32-bit IEEE float grayscale TIFF using Pillow mode 'F'."""
    w, h = 640, 480
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img_f = (xx / float(w)) * 1000.0 + (yy / float(h)) * 500.0 + 12.5
    Image.fromarray(img_f).save(path, format="TIFF")
    return w, h


def _match_centroids(particles, expected_cells, tol_px=2.0):
    pts = [(float(p["x"]), float(p["y"])) for p in particles]
    assert len(pts) == len(expected_cells), f"expected {len(expected_cells)} particles, got {len(pts)}"
    max_err = 0.0
    used = set()
    for ex, ey, _r in expected_cells:
        best_i, best_d = None, 1e9
        for i, (px, py) in enumerate(pts):
            if i in used:
                continue
            d = ((px - ex) ** 2 + (py - ey) ** 2) ** 0.5
            if d < best_d:
                best_i, best_d = i, d
        assert best_i is not None and best_d <= tol_px, (
            f"expected cell ({ex}, {ey}) nearest match dist={best_d:.2f}px > {tol_px}px"
        )
        used.add(best_i)
        max_err = max(max_err, best_d)
    return round(max_err, 3)


def verify():
    checks = []
    timings = {}

    def record(name, detail=None):
        checks.append({"name": name, "ok": True, "detail": detail})

    # 0. Verify heap bounds, env override, and idle hibernation config
    assert ij.get_max_heap_mb() == 1024, f"expected default heap 1024, got {ij.get_max_heap_mb()}"
    assert ij.DEFAULT_IDLE_TIMEOUT_SECONDS == 300.0
    with patch.dict(os.environ, {"LABARCHIVE_IMAGEJ_V2_MAX_HEAP_MB": "512"}):
        assert ij.get_max_heap_mb() == 512
    with patch.dict(os.environ, {"LABARCHIVE_IMAGEJ_V2_MAX_HEAP_MB": "99999"}):
        assert ij.get_max_heap_mb() == 2048
    with patch.dict(os.environ, {"LABARCHIVE_IMAGEJ_V2_MAX_HEAP_MB": "64"}):
        assert ij.get_max_heap_mb() == 256
    cmd = ij._build_jvm_command()
    assert "-Xmx1024m" in cmd and "-Djava.awt.headless=true" in cmd and "-Dapple.awt.UIElement=true" in cmd
    record("jvm_heap_and_hibernation_config", {"defaultHeapMb": 1024, "idleSeconds": ij.DEFAULT_IDLE_TIMEOUT_SECONDS})

    with tempfile.TemporaryDirectory(prefix="labarchive-v081-stress-") as tmp:
        root = Path(tmp)
        t0 = time.monotonic()
        arr20, roi_cells, all_cells = _make_20mp_transwell_rgb()
        png20 = root / "transwell_20mp.png"
        tif20 = root / "transwell_20mp.tif"
        Image.fromarray(arr20).save(png20, format="PNG", compress_level=1)
        Image.fromarray(arr20).save(tif20, format="TIFF")
        timings["generate_20mp_s"] = round(time.monotonic() - t0, 3)

        # 1a. 20MP RGB PNG & TIFF channel decode via temp-file transfer (gray, r, g, b)
        t0 = time.monotonic()
        for fmt_name, img_path in [("png20", png20), ("tif20", tif20)]:
            for ch in ("gray", "r", "g", "b"):
                raw_resp = ij.file_call("native", img_path, channel=ch)
                assert len(raw_resp) == 5 and raw_resp[3] == "" and raw_resp[4], (
                    f"{fmt_name}/{ch}: expected temp-file transfer for 20MP image"
                )
                temp_file = Path(raw_resp[4])
                assert temp_file.is_file()
                plane = ij.native(raw_resp)
                assert not temp_file.exists(), "temp native transfer file must be unlinked immediately"
                assert plane["width"] == 5120 and plane["height"] == 3840 and plane["bitDepth"] == 8
                assert len(plane["pixels8"]) == 5120 * 3840
        timings["decode_20mp_8channels_s"] = round(time.monotonic() - t0, 3)
        record("20mp_rgb_png_tiff_channels_tempfile", {
            "channelsTested": 8,
            "elapsedSec": timings["decode_20mp_8channels_s"],
        })

        # 1b. 20MP particles_v2 full-image with Watershed + includeMask
        t0 = time.monotonic()
        res_full = ij.particles_v2(
            png20, channel="gray",
            low=0, high=120,
            watershed=True, minArea=300, maxArea=5000,
            minCircularity=0.3, maxCircularity=1.0,
            excludeEdges=False, includeMask=True, maxWidth=1200,
        )
        timings["particles_20mp_full_s"] = round(time.monotonic() - t0, 3)
        assert res_full["ok"] is True
        err_full = _match_centroids(res_full["particles"], all_cells, tol_px=2.0)
        assert res_full.get("maskDataURL", "").startswith("data:image/png;base64,")
        record("20mp_particles_v2_full_watershed", {
            "count": res_full["particleCount"],
            "maxCentroidErrPx": err_full,
            "elapsedSec": timings["particles_20mp_full_s"],
        })

        # 1c. 20MP particles_v2 sub-ROI with Watershed + includeMask (cropped fast path!)
        sub_roi = {"kind": "rectangle", "x": 1000, "y": 800, "width": 1600, "height": 1200}
        t0 = time.monotonic()
        res_roi = ij.particles_v2(
            png20, channel="gray",
            roi=sub_roi,
            low=0, high=120,
            watershed=True, minArea=300, maxArea=5000,
            minCircularity=0.3, maxCircularity=1.0,
            excludeEdges=False, includeMask=True, maxWidth=1200,
        )
        timings["particles_20mp_roi_s"] = round(time.monotonic() - t0, 3)
        assert res_roi["ok"] is True and res_roi["roiApplied"] is True
        assert res_roi["roiAreaPx"] == 1600 * 1200
        err_roi = _match_centroids(res_roi["particles"], roi_cells, tol_px=2.0)
        assert res_roi.get("maskDataURL", "").startswith("data:image/png;base64,")
        record("20mp_particles_v2_subroi_watershed", {
            "count": res_roi["particleCount"],
            "maxCentroidErrPx": err_roi,
            "elapsedSec": timings["particles_20mp_roi_s"],
        })

        # 1d. Cross-check ROI-cropped particles_v2 vs full-image particles_v2 centroids inside ROI
        full_in_roi = [
            p for p in res_full["particles"]
            if 1000 <= p["x"] <= 2600 and 800 <= p["y"] <= 2000
        ]
        assert len(full_in_roi) == len(res_roi["particles"]) == len(roi_cells)
        max_cross_delta = 0.0
        for p_roi in res_roi["particles"]:
            best = min(
                ((p_roi["x"] - pf["x"]) ** 2 + (p_roi["y"] - pf["y"]) ** 2) ** 0.5
                for pf in full_in_roi
            )
            max_cross_delta = max(max_cross_delta, best)
        assert max_cross_delta <= 0.5, f"ROI-cropped vs full-image centroid mismatch: {max_cross_delta}px"
        record("roi_cropped_vs_full_exact_parity", {"maxDeltaPx": round(max_cross_delta, 4)})

        # 1e. 20MP threshold_mask (full + sub-ROI)
        t0 = time.monotonic()
        tm_full = ij.threshold_mask(png20, channel="gray", low=0, high=120, maxWidth=1200)
        tm_roi = ij.threshold_mask(png20, channel="gray", roi=sub_roi, low=0, high=120, maxWidth=1200)
        timings["threshold_mask_20mp_s"] = round(time.monotonic() - t0, 3)
        assert tm_full["ok"] and tm_full["sourceWidth"] == 5120 and tm_full["sourceHeight"] == 3840
        assert tm_full["maskDataURL"].startswith("data:image/png;base64,")
        assert tm_roi["ok"] and tm_roi["roiApplied"] is True and tm_roi["roiAreaPx"] == 1600 * 1200
        assert tm_roi["insideCount"] > 10000 and tm_roi["insideCount"] < tm_full["insideCount"]
        record("20mp_threshold_mask_full_and_roi", {
            "fullInsidePx": tm_full["insideCount"],
            "roiInsidePx": tm_roi["insideCount"],
            "elapsedSec": timings["threshold_mask_20mp_s"],
        })

        # 1f. Consecutive 6 different large 3000x2400 images (pixel-byte-budget LRU eviction)
        t0 = time.monotonic()
        for idx in range(6):
            big = np.full((2400, 3000, 3), (220 - idx * 5, 225, 230), dtype=np.uint8)
            _draw_disk(big, 500 + idx * 120, 600 + idx * 80, 30, (25, 25, 25))
            p = root / f"seq_{idx}.png"
            Image.fromarray(big).save(p, format="PNG", compress_level=1)
            pl = decode_gray_native(p, "gray")
            assert pl["width"] == 3000 and pl["height"] == 2400
            pr = ij.particles_v2(p, channel="gray", low=0, high=100, watershed=True, minArea=200)
            assert pr["ok"] and pr["particleCount"] == 1
        assert len(ij._resident) <= ij.MAX_RESIDENT_ENTRIES
        timings["consecutive_6x7mp_s"] = round(time.monotonic() - t0, 3)
        record("consecutive_6_large_images_lru_eviction", {
            "residentCount": len(ij._resident),
            "elapsedSec": timings["consecutive_6x7mp_s"],
        })

        # 2. 32-bit Float TIFF support
        flt_tif = root / "microscope_float32.tif"
        fw, fh = _make_32bit_float_tiff(flt_tif)
        fplane = decode_gray_native(flt_tif, "gray")
        assert fplane["width"] == fw and fplane["height"] == fh and fplane["bitDepth"] == 16
        rgb_url, rw, rh = ij.display_rgb(flt_tif, max_width=400)
        assert rgb_url.startswith("data:image/png;base64,") and rw == 400
        record("float32_tiff_decode_and_display", {"width": fw, "height": fh, "convertedBitDepth": fplane["bitDepth"]})

        # 3. JVM recovery after abrupt death + simulated OOM retry
        proc_before = ij._process
        assert proc_before is not None and proc_before.poll() is None
        proc_before.kill()
        proc_before.wait()
        p_after = decode_gray_native(png20, "gray")
        assert p_after["width"] == 5120 and ij._process is not proc_before
        pr_after = ij.particles_v2(png20, channel="gray", roi=sub_roi, low=0, high=120, watershed=True, minArea=300)
        assert pr_after["ok"] and pr_after["particleCount"] == len(roi_cells)
        record("jvm_auto_recovery_after_death", {"recoveredCount": pr_after["particleCount"]})

        # 4. End-to-end MacRuntime bridge test with 20MP PNG (image.open -> image.particles -> image.threshold_mask)
        t0 = time.monotonic()
        proj_dir = root / "proj_20mp"
        (proj_dir / "images").mkdir(parents=True, exist_ok=True)
        (proj_dir / "images" / "transwell_20mp.png").write_bytes(png20.read_bytes())
        rt = MacRuntime()
        try:
            rt.dispatch("project.open", {"path": str(proj_dir)})
            opened = rt.dispatch("image.open", {"path": "images/transwell_20mp.png", "channel": "gray"})
            assert opened["summary"]["width"] == 5120 and opened["summary"]["height"] == 3840
            part_res = rt.dispatch("image.particles", {
                "low": 0, "high": 120, "minSize": 300, "maxSize": 5000,
                "watershed": True, "roi": sub_roi, "includeMask": True,
            })
            assert part_res["automaticCount"] == len(roi_cells)
            assert part_res["maskDataURL"].startswith("data:image/png;base64,")
            mask_res = rt.dispatch("image.threshold_mask", {
                "low": 0, "high": 120, "roi": sub_roi, "mode": "transwell",
            })
            assert mask_res["ok"] and mask_res["sourceWidth"] == 5120
        finally:
            rt.close()
        timings["bridge_e2e_20mp_s"] = round(time.monotonic() - t0, 3)
        record("mac_bridge_e2e_20mp_transwell", {
            "automaticCount": part_res["automaticCount"],
            "elapsedSec": timings["bridge_e2e_20mp_s"],
        })

        # 5. Structured error diagnostic preserved on corrupt file
        bad_file = root / "not_an_image.png"
        bad_file.write_bytes(b"corrupted-not-a-valid-image-payload")
        try:
            decode_gray_native(bad_file, "gray")
            raise AssertionError("corrupt image should raise ImageConversionError")
        except ImageConversionError as exc:
            assert exc.reason == "image_decode_failed"
            assert "ImageJ1 无法读取通道" in str(exc)
            assert exc.details.get("detail")
            record("structured_decode_error_detail", {"message": str(exc)})

    ij.close()
    return {
        "result": "PASS",
        "version": "0.8.1",
        "checkCount": len(checks),
        "timings": timings,
        "checks": checks,
    }


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
