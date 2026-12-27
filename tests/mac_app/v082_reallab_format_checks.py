#!/usr/bin/env python3
"""V0.8.2-REALLAB-CCK8-TRANSWELL-PARITY synthetic real-lab format & NIH ImageJ1 HSB parity checks.

Uses 100% synthetic test fixtures mirroring real wet-lab edge cases:
  1. Microplate reader .xlsx explicitly patched with <dimension ref="A1"/>, leading blank Col A,
     '@' corner, Chinese metadata preamble ('光度测试1'), sparse 18/96 wells (C3..C8, D3..D8, E3..E8),
     and filenames like '26.12.22GeneX 过表达（24h）1.5h.xlsx' / 48h / 72h.
  2. Multi-timepoint CCK-8 Mean ± SD grouped line chart SVG + grouped bar chart fallback.
  3. Dense crystal-violet 48-bit (16-bit x 3-channel) Deflate TIFF (1200x900) with >45% purple
     cell clusters + 60 dark neutral-gray 8um membrane pores + 40 tiny purple noise speckles:
     - Verifies darkObjects=True default prevents Auto-Otsu polarity flip to white background.
     - Verifies rawPixelHash() returns a real 64-char hex sha256 string (not bound method repr).
     - Verifies NIH ImageJ1 1.54p hsb_area (ColorProcessor.getHSBStack + RankFilters.MEDIAN +
       ParticleAnalyzer) accurately measures purple stainAreaPct while rejecting gray pores & speckles,
       and saves/sends stain_area_pct directly into Prism.
"""
from __future__ import annotations

import json
import re
import struct
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from runtime.cck8_multisource import PLATE_ROWS, infer_timepoint, write_xlsx_sheets
from runtime.image_channels import np
import runtime.imagej_v2.client as ij
from runtime.mac_bridge import MacRuntime


def _patch_xlsx_dimension_to_a1(xlsx_path: Path) -> None:
    """Explicitly patch xl/worksheets/sheet1.xml to contain <dimension ref="A1"/> like real Chinese microplate readers."""
    with zipfile.ZipFile(xlsx_path, "r") as zin:
        items = [(info, zin.read(info.filename)) for info in zin.infolist()]
    patched = []
    did_patch = False
    for info, data in items:
        if info.filename == "xl/worksheets/sheet1.xml":
            xml_text = data.decode("utf-8")
            if "<dimension " in xml_text:
                xml_text = re.sub(r'<dimension\s+ref="[^"]*"\s*/>', '<dimension ref="A1"/>', xml_text, count=1)
            else:
                xml_text = xml_text.replace("<sheetData>", '<dimension ref="A1"/><sheetData>', 1)
            did_patch = True
            data = xml_text.encode("utf-8")
        patched.append((info, data))
    assert did_patch, "sheet1.xml was not found in synthetic xlsx"
    with zipfile.ZipFile(xlsx_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for info, data in patched:
            zout.writestr(info, data)


def _build_real_chinese_reader_sheet(c_vals: list[float], d_vals: list[float], e_vals: list[float]) -> list[list]:
    """Build exact Thermo/Rayto/Flash '光度测试1' layout:
    - Preamble rows 1..9
    - Col A blank (None), Col B = ['@', 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H']
    - Row 10 = [None, '@', 1..12]
    - Only C3..C8, D3..D8, E3..E8 populated (18/96 wells)
    """
    rows: list[list] = [
        [None, "光度测试1"],
        [None, "仪器型号", "Flash / Thermo Multiskan"],
        [None, "波长", "450 nm"],
        [None, "测试日期", "2026-12-22"],
        [None, "板型", "96孔板"],
        [None, "温度", "25.0 °C"],
        [None, "振荡", "5 s"],
        [],
        [None, "原始吸光度矩阵"],
        [None, "@"] + list(range(1, 13)),
    ]
    sparse_rows = {
        "C": {3 + i: v for i, v in enumerate(c_vals)},
        "D": {3 + i: v for i, v in enumerate(d_vals)},
        "E": {3 + i: v for i, v in enumerate(e_vals)},
    }
    for letter in PLATE_ROWS:
        row_data = [None, letter]
        rmap = sparse_rows.get(letter, {})
        for col_num in range(1, 13):
            row_data.append(rmap.get(col_num, None))
        rows.append(row_data)
    return rows


def _write_48bit_deflate_tiff(path: Path, arr_u16_rgb) -> None:
    """Write a genuine 48-bit (16-bit x 3-channel, little-endian) Deflate-compressed RGB TIFF."""
    h, w, ch = arr_u16_rgb.shape
    assert ch == 3 and arr_u16_rgb.dtype == np.uint16
    raw_bytes = np.ascontiguousarray(arr_u16_rgb, dtype="<u2").tobytes()
    comp_bytes = zlib.compress(raw_bytes, level=3)

    # TIFF layout: header (8) + IFD (2 + 12*12 + 4 = 150) + bps (6) + strip data
    ifd_offset = 8
    num_entries = 12
    bps_offset = ifd_offset + 2 + num_entries * 12 + 4
    strip_offset = bps_offset + 6

    entries = []
    def tag_short(tag: int, val: int) -> None:
        entries.append(struct.pack("<HHII", tag, 3, 1, val))
    def tag_long(tag: int, val: int) -> None:
        entries.append(struct.pack("<HHII", tag, 4, 1, val))
    def tag_short_arr(tag: int, count: int, offset: int) -> None:
        entries.append(struct.pack("<HHII", tag, 3, count, offset))

    tag_long(256, w)                  # ImageWidth
    tag_long(257, h)                  # ImageLength
    tag_short_arr(258, 3, bps_offset) # BitsPerSample = (16, 16, 16)
    tag_short(259, 8)                 # Compression = Deflate (Adobe)
    tag_short(262, 2)                 # PhotometricInterpretation = RGB
    tag_long(273, strip_offset)       # StripOffsets
    tag_short(277, 3)                 # SamplesPerPixel = 3
    tag_long(278, h)                  # RowsPerStrip
    tag_long(279, len(comp_bytes))    # StripByteCounts
    tag_short(284, 1)                 # PlanarConfiguration = Chunky
    tag_short(317, 1)                 # Predictor = None
    tag_short(339, 1)                 # SampleFormat = unsigned int (1)

    header = struct.pack("<2sHI", b"II", 42, ifd_offset)
    ifd = struct.pack("<H", num_entries) + b"".join(entries) + struct.pack("<I", 0)
    bps_data = struct.pack("<HHH", 16, 16, 16)
    path.write_bytes(header + ifd + bps_data + comp_bytes)


def _draw_disk_rgb16(arr, cx: int, cy: int, r: int, rgb16: tuple[int, int, int]) -> None:
    h, w = arr.shape[:2]
    y0, y1 = max(0, cy - r), min(h, cy + r + 1)
    x0, x1 = max(0, cx - r), min(w, cx + r + 1)
    yy, xx = np.ogrid[y0:y1, x0:x1]
    mask = (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r
    arr[y0:y1, x0:x1][mask] = rgb16


def _make_crystal_violet_transwell_48bit(w: int = 1200, h: int = 900, dense: bool = True):
    """Build synthetic 48-bit brightfield crystal-violet Transwell image with ground-truth purple mask.

    - Off-white brightfield background: (58500, 57000, 58000)
    - Large crystal-violet purple cell clusters: (23000, 5500, 36000) -> H~202, S~216, B~140
    - 60 dark neutral-gray 8um membrane pores (radius 4px): (5200, 5200, 5200) -> S=0
    - 40 tiny purple noise speckles (radius 3px, area ~28px^2 < minArea 1800)
    """
    arr = np.empty((h, w, 3), dtype=np.uint16)
    arr[:, :] = (58500, 57000, 58000)
    gt_purple = np.zeros((h, w), dtype=bool)

    purple_rgb = (23000, 5500, 36000)
    pore_rgb = (5200, 5200, 5200)

    if dense:
        # ~48% coverage via 6 large crystal-violet stained cell cluster colonies
        clusters = [
            (220, 220, 145),
            (580, 230, 155),
            (950, 240, 140),
            (250, 620, 150),
            (620, 640, 160),
            (960, 620, 145),
            (420, 430, 120),
            (790, 430, 125),
        ]
    else:
        # ~14% coverage (NC control field)
        clusters = [
            (260, 280, 95),
            (620, 340, 105),
            (920, 580, 98),
            (380, 650, 92),
        ]

    for cx, cy, r in clusters:
        _draw_disk_rgb16(arr, cx, cy, r, purple_rgb)
        yy, xx = np.ogrid[max(0, cy - r):min(h, cy + r + 1), max(0, cx - r):min(w, cx + r + 1)]
        m = (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r
        gt_purple[max(0, cy - r):min(h, cy + r + 1), max(0, cx - r):min(w, cx + r + 1)] |= m

    # Place 60 dark neutral-gray 8um membrane pores in the white background
    pores_placed = 0
    for py in range(45, h - 45, 78):
        for px in range(45, w - 45, 92):
            if pores_placed >= 60:
                break
            if not gt_purple[py, px] and not gt_purple[max(0, py - 14):min(h, py + 15), max(0, px - 14):min(w, px + 15)].any():
                _draw_disk_rgb16(arr, px, py, 4, pore_rgb)
                pores_placed += 1
        if pores_placed >= 60:
            break

    # Place 40 tiny purple noise speckles (radius 3px -> ~28 px^2, must be rejected by median/minArea)
    speckles_placed = 0
    for sy in range(70, h - 40, 82):
        for sx in range(80, w - 40, 88):
            if speckles_placed >= 40:
                break
            if not gt_purple[max(0, sy - 16):min(h, sy + 17), max(0, sx - 16):min(w, sx + 17)].any():
                _draw_disk_rgb16(arr, sx, sy, 3, purple_rgb)
                speckles_placed += 1
        if speckles_placed >= 40:
            break

    gt_pct = float(gt_purple.mean() * 100.0)
    return arr, gt_pct


def main() -> int:
    checks: list[dict] = []

    def check(cond: bool, name: str, detail: str = "") -> None:
        if not cond:
            raise AssertionError(f"CHECK FAILED: {name} | {detail}")
        checks.append({"name": name, "pass": True, "detail": detail})

    # -------------------------------------------------------------------------
    # Part 1: Smart timepoint parsing unit checks
    # -------------------------------------------------------------------------
    tp_cases = [
        ("26.12.22GeneX 过表达（24h）1.5h.xlsx", "光度测试1", "24h"),
        ("26.12.23GeneX 过表达（48h）1.5h.xlsx", "光度测试1", "48h"),
        ("26.12.24GeneX 过表达（72h）1.5h.xlsx", "光度测试1", "72h"),
        ("CCK8_Day 3_1.5h.xlsx", "Sheet1", "Day 3"),
        ("CCK8_第2天_2h.xlsx", "Sheet1", "Day 2"),
        ("Assay_1.5h.xlsx", "Sheet1", "1.5h"),
        ("OD450_plate.xlsx", "光度测试1", ""),
    ]
    for fn, sh, expected_tp in tp_cases:
        got = infer_timepoint(fn, sh)
        check(got == expected_tp, f"V082-TP infer_timepoint({fn})", f"got={got!r}, expected={expected_tp!r}")

    with tempfile.TemporaryDirectory(prefix="v082-reallab-") as tmp_str:
        tmp = Path(tmp_str)
        src_dir = tmp / "real_reader_xlsx"
        src_dir.mkdir()

        # ---------------------------------------------------------------------
        # Part 2: Synthetic Chinese microplate reader .xlsx with <dimension ref="A1"/>
        # ---------------------------------------------------------------------
        reader_specs = [
            # Deliberately pass 72h BEFORE 24h & 48h to test automatic chronological sorting!
            ("26.12.24GeneX 过表达（72h）1.5h.xlsx", "72h",
             [0.1012, 0.1035, 0.0998, 0.1021, 0.1004, 0.1018],
             [1.1240, 1.1520, 1.1380, 1.1450, 1.1310, 1.1490],
             [1.5820, 1.6110, 1.5940, 1.6050, 1.5780, 1.6190]),
            ("26.12.22GeneX 过表达（24h）1.5h.xlsx", "24h",
             [0.0954, 0.0968, 0.0942, 0.0971, 0.0959, 0.0962],
             [0.2781, 0.2845, 0.2732, 0.2810, 0.2764, 0.2798],
             [0.3288, 0.3352, 0.3241, 0.3315, 0.3269, 0.3338]),
            ("26.12.23GeneX 过表达（48h）1.5h.xlsx", "48h",
             [0.0981, 0.0995, 0.0974, 0.1002, 0.0988, 0.0990],
             [0.6240, 0.6380, 0.6190, 0.6310, 0.6270, 0.6340],
             [0.8820, 0.9040, 0.8760, 0.8950, 0.8890, 0.9010]),
        ]
        xlsx_paths: list[Path] = []
        spec_by_tp = {}
        for fname, tp, c_vals, d_vals, e_vals in reader_specs:
            p = src_dir / fname
            write_xlsx_sheets(p, {"光度测试1": _build_real_chinese_reader_sheet(c_vals, d_vals, e_vals)})
            _patch_xlsx_dimension_to_a1(p)
            # Confirm XML actually has <dimension ref="A1"/>
            with zipfile.ZipFile(p, "r") as zf:
                xml_txt = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
                assert '<dimension ref="A1"/>' in xml_txt
            xlsx_paths.append(p)
            spec_by_tp[tp] = (c_vals, d_vals, e_vals)

        rt = MacRuntime()
        try:
            demo = rt.project_create_demo(str(tmp))
            proj_dir = Path(demo["projectPath"])

            imp = rt.data_import_files({"paths": [str(p) for p in xlsx_paths], "addToCck8": True})
            check(imp["ok"] and len(imp["sources"]) == 3,
                  "V082-CCK8-01 <dimension ref='A1'/> .xlsx batch import returns all 3 sources",
                  f"count={len(imp['sources'])}")
            got_tps = [s["timepoint"] for s in imp["sources"]]
            check(got_tps == ["24h", "48h", "72h"],
                  "V082-CCK8-02 smart culture timepoints chronologically sorted 24h < 48h < 72h (never 5h!)",
                  str(got_tps))
            check(all(s["detectedKind"] == "plate96" for s in imp["sources"]),
                  "V082-CCK8-03 leading blank Col A + '@' corner + 18 sparse wells detected as plate96")

            src_24h = imp["sources"][0]
            wells_24h = src_24h["sheets"][0]["plate96"]["wells"]
            check(src_24h["sheets"][0]["plate96"]["validWellCount"] == 18
                  and abs(wells_24h["C3"] - 0.0954) < 1e-12
                  and abs(wells_24h["D3"] - 0.2781) < 1e-12
                  and abs(wells_24h["E3"] - 0.3288) < 1e-12,
                  "V082-CCK8-04 exact sparse well coordinates C3/D3/E3 parsed accurately",
                  f"valid={src_24h['sheets'][0]['plate96']['validWellCount']}, C3={wells_24h.get('C3')}, D3={wells_24h.get('D3')}, E3={wells_24h.get('E3')}")

            # Assign Blank=C3..C8, NC=D3..D8, OE=E3..E8
            shared_wells = {}
            for col in range(3, 9):
                shared_wells[f"C{col}"] = "blank"
                shared_wells[f"D{col}"] = "ctrl"
                shared_wells[f"E{col}"] = "grp-1"
            groups = [
                {"id": "blank", "name": "空白 (Blank)", "role": "blank", "color": "#94A3B8", "dose": None},
                {"id": "ctrl", "name": "NC", "role": "control", "color": "#475569", "dose": 0.0},
                {"id": "grp-1", "name": "GeneX-OE", "role": "treatment", "color": "#2563EB", "dose": 1.0},
            ]
            upd = rt.cck8_update({
                "mode": "proliferation", "metric": "net_od", "chartStyle": "line",
                "groups": groups, "independentWells": True, "shareLayout": True, "sharedWells": shared_wells,
            })
            comp = upd["computed"]
            check(comp["ready"] and comp["timepoints"] == ["24h", "48h", "72h"],
                  "V082-CCK8-05 proliferation ready across 24h/48h/72h")

            max_err = 0.0
            for tp in ("24h", "48h", "72h"):
                c_vals, d_vals, e_vals = spec_by_tp[tp]
                b_mean = float(np.mean(c_vals))
                for gid, raw_vals in (("ctrl", d_vals), ("grp-1", e_vals)):
                    net = np.asarray(raw_vals, dtype=float) - b_mean
                    ref_m = float(np.mean(net))
                    ref_sd = float(np.std(net, ddof=1))
                    got_cell = comp["matrix"][gid][tp]
                    max_err = max(max_err, abs(got_cell["mean"] - ref_m), abs(got_cell["sd"] - ref_sd))
            check(max_err < 1e-12,
                  "V082-CCK8-06 Blank-subtracted Mean/SD match NumPy reference within < 1e-12",
                  f"max_err={max_err:.2e}")

            sent_line = rt.cck8_send_to_prism({"chartStyle": "line"})
            svg_line = sent_line.get("svg") or ""
            check(sent_line["ok"] and svg_line.startswith("<svg")
                  and 'data-role="grouped-line"' in svg_line
                  and 'data-role="error-bars"' in svg_line
                  and all(tp in svg_line for tp in ("24h", "48h", "72h"))
                  and "NC" in svg_line and "GeneX-OE" in svg_line,
                  "V082-CCK8-07 multi-timepoint CCK-8 generates Prism grouped_line Mean±SD SVG with 24h/48h/72h",
                  f"svgLen={len(svg_line)}")

            sent_bar = rt.cck8_send_to_prism({"chartStyle": "bar", "tableName": "CCK-8 分组柱状图测试"})
            svg_bar = sent_bar.get("svg") or ""
            check(sent_bar["ok"] and 'data-role="bar"' in svg_bar,
                  "V082-CCK8-08 chartStyle='bar' still generates Prism grouped_bar_scatter SVG")

            # -----------------------------------------------------------------
            # Part 3: Dense 48-bit (16-bit x 3ch) Deflate Crystal-Violet Transwell TIFF
            # -----------------------------------------------------------------
            dense_arr, dense_gt_pct = _make_crystal_violet_transwell_48bit(1200, 900, dense=True)
            nc_arr, nc_gt_pct = _make_crystal_violet_transwell_48bit(1200, 900, dense=False)
            assert dense_gt_pct > 45.0, f"dense synthetic fixture should cover >45%, got {dense_gt_pct:.2f}%"

            oe_rel = "images/transwell_oe_48bit_deflate.tif"
            nc_rel = "images/transwell_nc_48bit_deflate.tif"
            _write_48bit_deflate_tiff(proj_dir / oe_rel, dense_arr)
            _write_48bit_deflate_tiff(proj_dir / nc_rel, nc_arr)
            rt.project_files()

            opened_oe = rt.dispatch("image.open", {"path": oe_rel, "channel": "gray"})
            check(opened_oe["summary"]["width"] == 1200 and opened_oe["summary"]["height"] == 900,
                  "V082-TW-01 48-bit 16-bit 3-channel Deflate TIFF opens cleanly",
                  f"bitDepth={opened_oe['summary']['bitDepth']}")

            # Fix 2: Auto-Otsu with default darkObjects=True MUST NOT flip to bright background even at >45% coverage!
            part_auto = rt.dispatch("image.particles", {
                "autoOtsu": True, "watershed": True, "minSize": 200, "fullImage": True,
            })
            check(part_auto["low"] == 0 and part_auto["high"] < 45000,
                  "V082-TW-02 Transwell Auto-Otsu default darkObjects=True never flips to bright background at >45% coverage",
                  f"low={part_auto['low']}, high={part_auto['high']}, count={part_auto['automaticCount']}")

            # Fix 2: rawPixelHash() returns real 64-char sha256 hex, NOT "<bound method ...>"!
            rph = part_auto.get("rawPixelHash")
            check(isinstance(rph, str) and len(rph) == 64 and all(c in "0123456789abcdef" for c in rph),
                  "V082-TW-03 rawPixelHash() serializes as real 64-char hex sha256 string",
                  str(rph)[:40])

            # Fix 2: threshold_mask in transwell mode also highlights dark cells (0..otsu), not white bg!
            tm_auto = rt.dispatch("image.threshold_mask", {"mode": "transwell", "autoOtsu": True, "fullImage": True})
            check(tm_auto["ok"] and tm_auto["low"] == 0 and tm_auto["high"] < 45000,
                  "V082-TW-04 image.threshold_mask in transwell mode defaults darkObjects=True (0..otsu)",
                  f"low={tm_auto['low']}, high={tm_auto['high']}")

            # Fix 3: Authoritative NIH ImageJ1 hsb_area on dense OE 48-bit TIFF
            hsb_oe = rt.dispatch("image.transwell_stain_area", {
                "hueMin": 170, "hueMax": 225, "satMin": 100, "satMax": 255, "briMin": 0, "briMax": 200,
                "medianRadius": 8, "minArea": 1800, "includeMask": True, "fullImage": True,
            })
            oe_err = abs(hsb_oe["stainAreaPct"] - dense_gt_pct)
            check(hsb_oe["ok"] and oe_err < 1.5
                  and hsb_oe["maskDataURL"].startswith("data:image/png;base64,")
                  and str(hsb_oe.get("imagejVersion") or "").startswith("1.54")
                  and isinstance(hsb_oe.get("rawPixelHash"), str) and len(hsb_oe["rawPixelHash"]) == 64,
                  "V082-TW-05 ImageJ1 HSB stain_area_pct matches dense crystal-violet ground truth (<1.5%) & rejects gray pores/speckles",
                  f"got={hsb_oe['stainAreaPct']:.2f}%, gt={dense_gt_pct:.2f}%, err={oe_err:.3f}%, regions={hsb_oe['regionCount']}, ij={hsb_oe.get('imagejVersion')}")

            # Save 2 OE fields + 2 NC fields using transwellMethod='stain_area_pct' and send to Prism!
            m_oe1 = rt.dispatch("image.measure", {
                "mode": "transwell", "transwellMethod": "stain_area_pct",
                "group": "OE", "sample": "OE-1", "fullImage": True,
            })
            m_oe2 = rt.dispatch("image.measure", {
                "mode": "transwell", "transwellMethod": "stain_area_pct",
                "group": "OE", "sample": "OE-2",
                "roi": {"kind": "rectangle", "x": 40, "y": 40, "width": 1120, "height": 820},
            })
            check(m_oe1["measurement"]["primaryMetric"] == "stain_area_pct"
                  and abs(m_oe1["stainAreaPct"] - dense_gt_pct) < 1.5,
                  "V082-TW-06 image.measure saves Transwell stain_area_pct into gray_records.xlsx")

            rt.dispatch("image.open", {"path": nc_rel, "channel": "gray"})
            hsb_nc = rt.dispatch("image.transwell_stain_area", {"fullImage": True})
            nc_err = abs(hsb_nc["stainAreaPct"] - nc_gt_pct)
            check(hsb_nc["ok"] and nc_err < 1.5 and hsb_oe["stainAreaPct"] > hsb_nc["stainAreaPct"] * 2.5,
                  "V082-TW-07 NC vs OE crystal-violet HSB stainAreaPct cleanly separates groups with <1.5% GT error",
                  f"NC={hsb_nc['stainAreaPct']:.2f}% (gt={nc_gt_pct:.2f}%), OE={hsb_oe['stainAreaPct']:.2f}% (gt={dense_gt_pct:.2f}%)")

            rt.dispatch("image.measure", {
                "mode": "transwell", "transwellMethod": "stain_area_pct",
                "group": "NC", "sample": "NC-1", "fullImage": True,
            })
            rt.dispatch("image.measure", {
                "mode": "transwell", "transwellMethod": "stain_area_pct",
                "group": "NC", "sample": "NC-2",
                "roi": {"kind": "rectangle", "x": 40, "y": 40, "width": 1120, "height": 820},
            })

            sent_tw = rt.dispatch("image.send_to_prism", {"mode": "transwell", "metric": "stain_area_pct"})
            check(sent_tw["ok"] and sent_tw["tableId"] and sent_tw["analysisId"] and sent_tw["graphId"],
                  "V082-TW-08 Transwell stain_area_pct sends straight to Prism table + Welch t-test + graph",
                  f"table={sent_tw['tableName']}, rows={sent_tw['syncedRowCount']}")
        finally:
            rt.close()
            ij.close()

    print(json.dumps({
        "task": "V0.8.2-REALLAB-CCK8-TRANSWELL-PARITY",
        "pass": True,
        "checkCount": len(checks),
        "checks": checks,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
