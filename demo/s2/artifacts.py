"""Synthetic WB grayscale artifacts for the DEMO-02 S2 headless workflow.

Everything here is generated in memory and written only into the caller's fresh
synthetic workspace root.  No user data, reference fixtures, or real experiment
directories are read or modified.  Pixel values are chosen so every ROI mean and
calibration-derived area can be hand-checked.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from adapters.image_formats import raw_pixel_hash, serialize_snapshot

WB_WIDTH = 8
WB_HEIGHT = 4
CALIBRATION = {"pixelWidth": 2.0, "pixelHeight": 3.0, "unit": "um"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _wb_grid(background: int, band: int, rect) -> list:
    x0, y0, w, h = rect
    rows = []
    for y in range(WB_HEIGHT):
        row = []
        for x in range(WB_WIDTH):
            in_band = x0 <= x < x0 + w and y0 <= y < y0 + h
            row.append(int(band if in_band else background))
        rows.append(row)
    return rows


def build_wb_png(background: int, band: int, rect) -> bytes:
    pixels = _wb_grid(background, band, rect)
    snapshot = {
        "schema": "image.document.v1",
        "width": WB_WIDTH,
        "height": WB_HEIGHT,
        "bitDepth": 8,
        "pixels": pixels,
        "pixelHash": raw_pixel_hash(WB_WIDTH, WB_HEIGHT, 8, pixels),
        "displayName": "wb-synthetic.png",
    }
    res = serialize_snapshot(snapshot, "png")
    if not res.get("ok"):
        raise ValueError("synthetic WB PNG generation failed: %s" % (res,))
    return res["bytes"]


def synthetic_wb_specs() -> dict:
    """Hand-checkable synthetic WB fixtures (independent of REF-01 fixture files)."""
    return {
        "band-01": {
            "imageId": "img-band-01-v1",
            "relPath": "images/band-01.png",
            "displayName": "band-01.png",
            "background": 10,
            "band": 200,
            "bandRect": [2, 1, 4, 2],
            "bandRoi": [2, 1, 4, 2],
            "expectedBandMean": 200.0,
            "expectedBandAreaPx": 8,
            "expectedBandAreaUm2": 48.0,
            "expectedFullMean": 57.5,
            "expectedFullAreaPx": 32,
            "expectedFullAreaUm2": 192.0,
        },
        "band-02": {
            "imageId": "img-band-02-v1",
            "relPath": "images/band-02.png",
            "displayName": "band-02.png",
            "background": 20,
            "band": 120,
            "bandRect": [1, 1, 3, 2],
            "bandRoi": [1, 1, 3, 2],
            "expectedBandMean": 120.0,
            "expectedBandAreaPx": 6,
            "expectedBandAreaUm2": 36.0,
            "expectedFullMean": 38.75,
            "expectedFullAreaPx": 32,
            "expectedFullAreaUm2": 192.0,
        },
        "decoy": {
            "imageId": "img-band-01-DECOY",
            "relPath": "distractor/band-01.png",
            "displayName": "band-01.png",
            "background": 10,
            "band": 90,
            "bandRect": [4, 1, 3, 2],
            "expectedRoiMeanAtBand01Rect": 50.0,
            "expectedFullMean": 25.0,
            "note": "same display name as band-01.png but different content/hash",
        },
    }


def write_wb_fixtures(root) -> dict:
    root = Path(root)
    if not root.is_dir():
        raise ValueError("synthetic workflow root must already exist and be empty")
    specs = synthetic_wb_specs()
    written = {}
    for key in ("band-01", "band-02", "decoy"):
        spec = specs[key]
        data = build_wb_png(spec["background"], spec["band"], spec["bandRect"])
        path = root / spec["relPath"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        written[key] = {
            "relPath": spec["relPath"],
            "bytes": len(data),
            "sha256": sha256_bytes(data),
            "imageId": spec["imageId"],
        }
    return written
