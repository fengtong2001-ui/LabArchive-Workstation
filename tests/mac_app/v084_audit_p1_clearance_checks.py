"""V0.8.4-AUDIT-P1-CLEARANCE (Wave 2) Comprehensive Backend Verification Suite.

Pure-Python + Swift reader harness checks verifying ALL Wave 2 backend items:
  - P1-01: n < 2 dispersion returns sd=None/sem=None (never fake 0.0) & honest Methods wording
  - P1-02: European decimals (0,123;1,500 -> [0.123, 1.5]), 4001x65 truncation warning, 3 plain sheets -> 3 tables
  - P1-03: Giant 240x64 matrix NOT misclassified as plate96; synthetic（24h）1.5h.xlsx + sheet 1.5h -> 24h; sheet switch updates unlocked timepoint
  - P1-04: WB group mismatch warning & per-blot housekeeping isolation
  - P1-05: Custom user paired/one-sided analysis preserved on auto re-sync (autoManaged=False)
  - P1-06: Wound missing 0h does NOT borrow another sample's 0h by default (opt-in group fallback records baselineSource)
  - P1-07: Transwell non-reusable monotonic manual IDs, stale-param auto-recount, ok=False guard
  - P1-08: Float32 scaling provenance (floatMin/floatMax) & HSB on-disk SHA-256 change rejection
  - P1-10: Honest partial-failure status (tableOk=True, graphOk=False, perFileResults)
  - P1-12: Corrupted cck8_session.json backed up & never silently overwritten
  - P1-13: Mismatched projectId rejected cleanly
  - P1-14: cloud_sync excludes .labarchive_workstation/project-store/tx
  - P1-19: 12-sheet x 240x64 stress workbook parses <2.0s & RPC payload <2 MiB + JSONLineReader oversized recovery
  - P2-04: Unified .xlsx/.xlsm/.csv/.tsv/.txt format list; .xls cleanly rejected
"""
from __future__ import annotations

import json
import math
import struct
import subprocess
import sys
import tempfile
import time
import warnings
import zlib
from pathlib import Path
from unittest.mock import patch

warnings.filterwarnings("ignore", category=RuntimeWarning)
warnings.filterwarnings("ignore", message=".*ConstantInputWarning.*")
warnings.filterwarnings("ignore", message=".*Each of the input arrays is constant.*")

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from runtime import cloud_sync
from runtime.cck8_multisource import (
    PLATE_ROWS,
    SUPPORTED_DATA_EXTS,
    compact_source_for_ipc,
    compute_cck8,
    default_cck8_session,
    detect_plate96,
    expand_multisheet_sources,
    infer_timepoint,
    merge_spreadsheets_for_prism,
    parse_spreadsheet_file,
    write_xlsx_sheets,
)
from runtime.image_channels import dispose_prepared, prepare_image
from runtime.mac_bridge import MacRuntime, RuntimeErrorResponse
from runtime.prism_methods import format_methods_and_legend
from runtime.wb_pairing import pair_normalize_wb


def _make_plate_sheet(blank: float, rows_map: dict[int, list[float]]) -> list[list]:
    rows: list[list] = [[""] + list(range(1, 13))]
    for ri, letter in enumerate(PLATE_ROWS):
        vals = [blank] * 4 if ri == 0 else rows_map.get(ri, [])
        rows.append([letter] + [vals[c] if c < len(vals) else None for c in range(12)])
    return rows


def _make_demo_project(root: Path, name: str = "proj") -> Path:
    proj = root / name
    proj.mkdir(parents=True, exist_ok=True)
    rt = MacRuntime()
    rt.project_open(str(proj))
    return proj


def _write_png_stdlib(path: Path, width: int, height: int, color_type: int, rows_bytes: list[bytes]) -> Path:
    def _chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    raw = b"".join(b"\x00" + rb for rb in rows_bytes)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 1)) + _chunk(b"IEND", b"")
    path.write_bytes(png)
    return path


def _make_rgb_stain_png(path: Path, purple: bool = True) -> Path:
    w, h = 160, 120
    bg_row = bytes([240, 240, 240]) * w
    if not purple:
        return _write_png_stdlib(path, w, h, 2, [bg_row] * h)
    # Crystal violet purple blob in center (x=35..125, y=25..95)
    mid_row = bytes([240, 240, 240]) * 35 + bytes([105, 45, 165]) * 90 + bytes([240, 240, 240]) * 35
    rows = [mid_row if 25 <= y < 95 else bg_row for y in range(h)]
    return _write_png_stdlib(path, w, h, 2, rows)


def _make_particle_png(path: Path) -> Path:
    w, h = 200, 160
    circles = [(30, 40, 3), (30, 90, 3), (100, 60, 12), (100, 140, 12)]
    rows = []
    for y in range(h):
        row = bytearray([235] * w)
        for cy, cx, rad in circles:
            dy2 = (y - cy) * (y - cy)
            r2 = rad * rad
            if dy2 <= r2:
                dx = int(math.isqrt(r2 - dy2))
                for x in range(max(0, cx - dx), min(w, cx + dx + 1)):
                    row[x] = 25
        rows.append(bytes(row))
    return _write_png_stdlib(path, w, h, 0, rows)


def _make_float32_tiff(path: Path, low: float = 12.5, high: float = 487.25) -> Path:
    w, h = 64, 64
    n = w * h
    step = (high - low) / float(n - 1)
    pixels = struct.pack(f"<{n}f", *[low + i * step for i in range(n)])
    # Standard little-endian baseline uncompressed 32-bit IEEE float TIFF
    # Header (8 bytes) + IFD (2 + 10*12 + 4 = 126 bytes) -> pixel data starts at offset 136
    strip_offset = 136
    tags = [
        (256, 4, 1, w),               # ImageWidth
        (257, 4, 1, h),               # ImageLength
        (258, 3, 1, 32),              # BitsPerSample = 32
        (259, 3, 1, 1),               # Compression = None
        (262, 3, 1, 1),               # PhotometricInterpretation = BlackIsZero
        (273, 4, 1, strip_offset),    # StripOffsets
        (277, 3, 1, 1),               # SamplesPerPixel = 1
        (278, 4, 1, h),               # RowsPerStrip
        (279, 4, 1, len(pixels)),     # StripByteCounts
        (339, 3, 1, 3),               # SampleFormat = 3 (IEEE floating point)
    ]
    buf = bytearray()
    buf += struct.pack("<2sHI", b"II", 42, 8)
    buf += struct.pack("<H", len(tags))
    for tag, typ, cnt, val in tags:
        buf += struct.pack("<HHII", tag, typ, cnt, val)
    buf += struct.pack("<I", 0)
    buf += b"\x00" * (strip_offset - len(buf))
    buf += pixels
    path.write_bytes(bytes(buf))
    return path


def run_all() -> dict:
    checks: list[dict] = []
    metrics: dict = {}

    def check(cond: bool, name: str, detail: str = "") -> None:
        if not cond:
            raise AssertionError(f"CHECK FAILED: {name} | {detail}")
        checks.append({"name": name, "pass": True, "detail": detail})

    with tempfile.TemporaryDirectory(prefix="v084-p1-clear-") as tmp_str:
        tmp = Path(tmp_str)

        # ------------------------------------------------------------------
        # P1-01: n < 2 dispersion returns None (never 0.0) & honest Methods
        # ------------------------------------------------------------------
        p_n1 = tmp / "Synth_N1_24h.xlsx"
        write_xlsx_sheets(p_n1, {"24h": _make_plate_sheet(0.10, {1: [1.10, 1.20], 2: [0.85]})})
        parsed_n1 = parse_spreadsheet_file(p_n1)
        sess_n1 = dict(default_cck8_session(), independentWells=True)
        sess_n1["mode"] = "proliferation"
        sess_n1["sources"] = [parsed_n1]
        sess_n1["activeSourceId"] = parsed_n1["sourceId"]
        sess_n1["sharedWells"] = {"A1": "blank", "B1": "ctrl", "B2": "ctrl", "C1": "grp-1"}
        comp_n1 = compute_cck8(sess_n1)
        c_grp1 = comp_n1["matrix"]["grp-1"]["24h"]
        c_ctrl = comp_n1["matrix"]["ctrl"]["24h"]
        check(
            c_grp1["n"] == 1 and c_grp1["sd"] is None and c_grp1["sem"] is None,
            "P1-01-cck8-n1-none-dispersion",
            f"grp1={c_grp1}",
        )
        check(
            c_ctrl["n"] == 2 and c_ctrl["sd"] is not None and c_ctrl["sd"] > 0 and c_ctrl["sem"] is not None,
            "P1-01-cck8-n2-valid-dispersion",
            f"ctrl_sd={c_ctrl['sd']}",
        )
        # Gap 4: 2-group CCK-8 quick stats MUST work (equal=False, NOT equal_var=False -> None!)
        p_q2 = tmp / "Synth_QuickStats2G.xlsx"
        write_xlsx_sheets(p_q2, {"24h": _make_plate_sheet(0.10, {1: [1.10, 1.15, 1.12], 2: [0.60, 0.65, 0.62]})})
        parsed_q2 = parse_spreadsheet_file(p_q2)
        for qmode in ("viability", "proliferation"):
            sess_q2 = dict(default_cck8_session(), independentWells=True)
            sess_q2["mode"] = qmode
            sess_q2["sources"] = [parsed_q2]
            sess_q2["activeSourceId"] = parsed_q2["sourceId"]
            sess_q2["sharedWells"] = {"A1": "blank", "B1": "ctrl", "B2": "ctrl", "B3": "ctrl", "C1": "grp-1", "C2": "grp-1", "C3": "grp-1"}
            comp_q2 = compute_cck8(sess_q2)
            qs = comp_q2.get("stats")
            check(
                isinstance(qs, dict)
                and qs.get("pValue") is not None and math.isfinite(float(qs["pValue"]))
                and qs.get("statistic") is not None and math.isfinite(float(qs["statistic"]))
                and qs.get("df") is not None and float(qs["df"]) > 0,
                f"P1-01-cck8-2group-quick-stats-{qmode}",
                f"stats={qs}",
            )

        # Honest Methods wording: paired without biological tag must NOT say "biological replicates"
        fake_paired = {
            "analysisId": "a-p1", "status": "ok", "test": "ttest_paired",
            "params": {"alpha": 0.05},
            "values": {"t": 2.5, "df": 3, "pValue": 0.04, "completePairs": 4},
            "groupSummaries": [
                {"groupId": "g1", "name": "Pre", "n": 4, "mean": 1.0, "sd": 0.2, "sem": 0.1},
                {"groupId": "g2", "name": "Post", "n": 4, "mean": 2.0, "sd": 0.3, "sem": 0.15},
            ],
            "engineProvenance": {"versions": {"scipy": "1.13.1"}},
        }
        rep_paired = format_methods_and_legend(fake_paired, table={"source": {"kind": "image"}})
        check(
            "biological replicates" not in rep_paired["en"]["legend"].lower()
            and "paired observations" in rep_paired["en"]["legend"].lower(),
            "P1-01-methods-no-fake-biological-replicates",
            rep_paired["en"]["legend"],
        )
        fake_cck8_a = {
            "analysisId": "a-c1", "status": "ok", "test": "ttest_welch",
            "params": {"alpha": 0.05},
            "values": {"t": -3.1, "df": 5.5, "pValue": 0.02},
            "groupSummaries": [
                {"groupId": "g1", "name": "Ctrl", "n": 4, "mean": 100.0, "sd": 5.0, "sem": 2.5},
                {"groupId": "g2", "name": "Treat", "n": 4, "mean": 70.0, "sd": 6.0, "sem": 3.0},
            ],
            "engineProvenance": {"versions": {"scipy": "1.13.1"}},
        }
        rep_cck8 = format_methods_and_legend(fake_cck8_a, table={"source": {"kind": "cck8"}})
        check(
            "biological replicates" not in rep_cck8["en"]["legend"].lower()
            and "replicate wells/observations per group" in rep_cck8["en"]["legend"].lower(),
            "P1-01-methods-cck8-replicate-wells-wording",
            rep_cck8["en"]["legend"],
        )

        # ------------------------------------------------------------------
        # P1-02: European decimals, 4001x65 truncation warning, 3 plain sheets
        # ------------------------------------------------------------------
        eu_csv = tmp / "Synth_EU_Decimals.csv"
        eu_csv.write_text("GroupA;GroupB\n0,123;1,500\n0,456;2,250\n", encoding="utf-8")
        parsed_eu = parse_spreadsheet_file(eu_csv)
        eu_rows = parsed_eu["sheets"][0]["table"]["rows"]
        check(
            len(eu_rows) == 2
            and math.isclose(eu_rows[0][0], 0.123, rel_tol=1e-9)
            and math.isclose(eu_rows[0][1], 1.5, rel_tol=1e-9)
            and math.isclose(eu_rows[1][0], 0.456, rel_tol=1e-9)
            and math.isclose(eu_rows[1][1], 2.25, rel_tol=1e-9),
            "P1-02-european-semicolon-decimals",
            f"rows={eu_rows}",
        )

        # US thousands separator still works
        us_csv = tmp / "Synth_US_Thousands.csv"
        us_csv.write_text('A\tB\n"1,234.56"\t"1,234,567"\n', encoding="utf-8")
        parsed_us = parse_spreadsheet_file(us_csv)
        us_rows = parsed_us["sheets"][0]["table"]["rows"]
        check(
            math.isclose(us_rows[0][0], 1234.56, rel_tol=1e-9)
            and math.isclose(us_rows[0][1], 1234567.0, rel_tol=1e-9),
            "P1-02-us-thousands-preserved",
            f"rows={us_rows}",
        )

        # 4001 x 65 truncation warning
        big_csv = tmp / "Synth_Truncated_4001x65.csv"
        hdr = ",".join(f"C{i}" for i in range(65))
        data_line = ",".join("1.25" for _ in range(65))
        big_csv.write_text(hdr + "\n" + "\n".join(data_line for _ in range(4000)) + "\n", encoding="utf-8")
        parsed_big = parse_spreadsheet_file(big_csv)
        sh_big = parsed_big["sheets"][0]
        check(
            parsed_big["truncated"] is True
            and sh_big["truncated"] is True
            and sh_big["originalRows"] == 4001
            and sh_big["originalCols"] == 65
            and any("4000" in w and "64" in w for w in parsed_big["warnings"]),
            "P1-02-truncation-4001x65-warning",
            f"trunc={sh_big['truncated']}, orig=({sh_big['originalRows']}x{sh_big['originalCols']}), warns={parsed_big['warnings']}",
        )

        # 3 plain sheets WITHOUT timepoint labels -> 3 separate tables!
        plain3_xlsx = tmp / "Synth_ThreePlainSheets.xlsx"
        write_xlsx_sheets(plain3_xlsx, {
            "Alpha": [["Ctrl", "Treat"], [10, 20], [11, 22]],
            "Beta": [["Ctrl", "Treat"], [30, 40], [31, 42]],
            "Gamma": [["Ctrl", "Treat"], [50, 60], [51, 62]],
        })
        parsed_3 = parse_spreadsheet_file(plain3_xlsx)
        exp_3 = expand_multisheet_sources(parsed_3)
        sep_payloads = merge_spreadsheets_for_prism([parsed_3], strategy="separate")
        check(
            len(exp_3) == 3 and len(sep_payloads) == 3
            and {p["sourceMeta"][0]["sheet"] for p in sep_payloads} == {"Alpha", "Beta", "Gamma"},
            "P1-02-three-plain-sheets-expand-separate",
            f"exp={len(exp_3)}, payloads={[p['name'] for p in sep_payloads]}",
        )

        # ------------------------------------------------------------------
        # P1-03: Unlabeled 240x64 matrix NOT plate96, timepoint tiering, sheet switch refresh
        # ------------------------------------------------------------------
        giant_grid = [[f"Col{c}" for c in range(64)]] + [[0.12345678] * 64 for _ in range(240)]
        check(
            detect_plate96(giant_grid) is None,
            "P1-03-giant-240x64-not-plate96",
            "unlabeled 240x64 matrix rejected as plate96",
        )
        # Labeled A-H x 1-12 plate inside a larger sheet STILL detected
        labeled_big = [["Meta"] * 20 for _ in range(18)] + _make_plate_sheet(0.1, {1: [1.0, 1.1, 1.2, 1.3]})
        check(
            detect_plate96(labeled_big) is not None and detect_plate96(labeled_big)["detectedBy"] == "labeled_A_H",
            "P1-03-labeled-plate-in-large-sheet-still-detected",
            str(detect_plate96(labeled_big)["detectedBy"]),
        )
        tp_got = infer_timepoint("synthetic（24h）1.5h.xlsx", "1.5h")
        check(
            tp_got == "24h",
            "P1-03-timepoint-bracketed-24h-beats-sheet-1.5h",
            f"got={tp_got!r}",
        )

        # Sheet switch in cck8_update refreshes unlocked timepoint & preserves locked timepoint
        proj_p3 = _make_demo_project(tmp, "proj-p103")
        rt_p3 = MacRuntime()
        rt_p3.project_open(str(proj_p3))
        multi_tp_xlsx = tmp / "Synth_SwitchSheet.xlsx"
        write_xlsx_sheets(multi_tp_xlsx, {
            "24h": _make_plate_sheet(0.1, {1: [1.0, 1.1], 2: [0.8, 0.9]}),
            "48h": _make_plate_sheet(0.1, {1: [1.5, 1.6], 2: [1.2, 1.3]}),
        })
        imp_sw = rt_p3.data_import_files({"paths": [str(multi_tp_xlsx)], "addToCck8": True, "expandSheets": False})
        sid_sw = imp_sw["cck8"]["session"]["sources"][0]["sourceId"]
        check(imp_sw["cck8"]["session"]["sources"][0]["timepoint"] == "24h", "P1-03-initial-sheet-24h")
        upd_sw1 = rt_p3.cck8_update({"updateSource": {"sourceId": sid_sw, "activeSheet": "48h"}})
        check(
            upd_sw1["session"]["sources"][0]["timepoint"] == "48h",
            "P1-03-sheet-switch-refreshes-unlocked-tp",
            f"tp={upd_sw1['session']['sources'][0]['timepoint']!r}",
        )
        # Now lock timepoint manually to '72h' and switch back to '24h' -> stays '72h'
        rt_p3.cck8_update({"updateSource": {"sourceId": sid_sw, "timepoint": "72h"}})
        upd_sw2 = rt_p3.cck8_update({"updateSource": {"sourceId": sid_sw, "activeSheet": "24h"}})
        check(
            upd_sw2["session"]["sources"][0]["timepoint"] == "72h",
            "P1-03-sheet-switch-preserves-locked-tp",
            f"tp={upd_sw2['session']['sources'][0]['timepoint']!r}",
        )

        # ------------------------------------------------------------------
        # P1-04: WB group mismatch warning & per-blot housekeeping isolation
        # ------------------------------------------------------------------
        wb_rows_mismatch = [
            {"row": 2, "rowId": "r1", "mode": "wb", "blotId": "膜组 1", "laneIndex": 1, "group": "GroupA",
             "proteinName": "TargetX", "proteinRole": "target", "peakAUC": 70.0, "included": "true"},
            {"row": 3, "rowId": "r2", "mode": "wb", "blotId": "膜组 1", "laneIndex": 1, "group": "GroupB",
             "proteinName": "RefY", "proteinRole": "internal", "peakAUC": 35.0, "included": "true"},
        ]
        pair_res = pair_normalize_wb(wb_rows_mismatch, {
            "targetProtein": "TargetX", "internalProtein": "RefY", "normalizationMode": "ratio",
        })
        warns_wb = pair_res["diagnostics"]["warnings"]
        check(
            pair_res["ok"] is True
            and pair_res["diagnostics"]["groupMismatchCount"] == 1
            and any("group_mismatch" in w for w in warns_wb)
            and pair_res["pairs"][0]["groupMismatch"] is True,
            "P1-04-wb-group-mismatch-warning",
            f"warns={warns_wb}",
        )

        # ------------------------------------------------------------------
        # P1-05: Custom user analysis (paired + one-sided + alpha=0.01) preserved on auto re-sync
        # ------------------------------------------------------------------
        proj_p5 = _make_demo_project(tmp, "proj-p105")
        rt_p5 = MacRuntime()
        rt_p5.project_open(str(proj_p5))
        # Seed WB rows for Blot 1 (2 groups x 3 lanes)
        wb_seed_rows = [
            {"mode": "wb", "blotId": "Blot 1", "laneIndex": i + 1, "group": "Ctrl" if i < 3 else "Treat",
             "proteinName": "SynthProt", "proteinRole": "target", "peakAUC": val, "primaryMetric": "peakAUC",
             "primaryValue": val, "unit": "intensity·px²", "included": True, "channel": "gray", "imageFile": "b1.png",
             "roiId": f"lane-{i+1}"}
            for i, val in enumerate([100.0, 110.0, 105.0, 180.0, 195.0, 210.0])
        ]
        rt_p5._append_rows(wb_seed_rows)
        s1 = rt_p5.wb_slot_send_to_prism({
            "blotIds": ["Blot 1"],
            "targets": [{"targetProtein": "SynthProt", "internalProtein": "", "blotIds": ["Blot 1"]}],
        })
        tid_p5 = s1["firstTableId"]
        aid_p5 = s1["firstAnalysisId"]
        a_init = next(a for a in rt_p5.workbench.state["analyses"] if a["analysisId"] == aid_p5)
        check(a_init.get("autoManaged") is True, "P1-05-initial-analysis-automanaged", str(a_init.get("autoManaged")))

        # User manually changes analysis to ttest_paired, alternative='greater', alpha=0.01
        rt_p5.prism_call("prism.analysis.run", {
            "analysisId": aid_p5,
            "tableId": tid_p5,
            "test": "ttest_paired",
            "params": {"alternative": "greater", "alpha": 0.01},
        })
        a_custom = next(a for a in rt_p5.workbench.state["analyses"] if a["analysisId"] == aid_p5)
        check(
            a_custom.get("autoManaged") is False and a_custom["test"] == "ttest_paired",
            "P1-05-user-edit-clears-automanaged",
            f"autoManaged={a_custom.get('autoManaged')}, test={a_custom['test']}",
        )

        # Now update WB rows (Ctrl 100/110/105 -> 125/135/130) and re-sync via wb_slot_send_to_prism -> MUST preserve custom test & params!
        old_ctrl_ids = [r["rowId"] for r in rt_p5._measurement_rows() if r.get("mode") == "wb" and r.get("group") == "Ctrl"]
        rt_p5._append_rows([
            {"mode": "wb", "blotId": "Blot 1", "laneIndex": i + 1, "group": "Ctrl",
             "proteinName": "SynthProt", "proteinRole": "target", "peakAUC": val, "primaryMetric": "peakAUC",
             "primaryValue": val, "unit": "intensity·px²", "included": True, "channel": "gray", "imageFile": "b1.png",
             "roiId": f"lane-{i+1}"}
            for i, val in enumerate([125.0, 135.0, 130.0])
        ], replace=old_ctrl_ids)
        s2 = rt_p5.wb_slot_send_to_prism({
            "blotIds": ["Blot 1"],
            "targets": [{"targetProtein": "SynthProt", "internalProtein": "", "blotIds": ["Blot 1"], "targetTableId": tid_p5}],
        })
        a_after = next(a for a in rt_p5.workbench.state["analyses"] if a["analysisId"] == s2["firstAnalysisId"])
        check(
            a_after["analysisId"] == aid_p5
            and a_after["test"] == "ttest_paired"
            and a_after["params"].get("alternative") == "greater"
            and math.isclose(float(a_after["params"].get("alpha", 0)), 0.01, rel_tol=1e-9)
            and a_after.get("autoManaged") is False,
            "P1-05-resync-preserves-custom-analysis-params",
            f"test={a_after['test']}, params={a_after['params']}, autoManaged={a_after.get('autoManaged')}",
        )

        # Blocker 3: Legacy project analysis (autoManaged key ABSENT!) + manual graph protection
        a_after.pop("autoManaged", None)
        # Also create an unrelated manual graph on the same table (no autoManaged=True) bound to None
        manual_g_res = rt_p5.prism_call("prism.graph.render", {"tableId": tid_p5, "analysisId": None})
        manual_gid = manual_g_res["graph"]["graphId"]
        rt_p5.workbench.save(rt_p5.workbench.state, sync_disk=True)
        s3 = rt_p5.wb_slot_send_to_prism({
            "blotIds": ["Blot 1"],
            "targets": [{"targetProtein": "SynthProt", "internalProtein": "", "blotIds": ["Blot 1"], "targetTableId": tid_p5}],
        })
        a_legacy_after = next(a for a in rt_p5.workbench.state["analyses"] if a["analysisId"] == aid_p5)
        manual_g_after = next(g for g in rt_p5.workbench.state["graphs"] if g["graphId"] == manual_gid)
        check(
            s3["firstAnalysisId"] == aid_p5
            and a_legacy_after["test"] == "ttest_paired"
            and a_legacy_after["params"].get("alternative") == "greater"
            and math.isclose(float(a_legacy_after["params"].get("alpha", 0)), 0.01, rel_tol=1e-9)
            and manual_g_after.get("analysisId") is None
            and s3["firstGraphId"] != manual_gid,
            "Blocker3-P1-05-legacy-analysis-and-manual-graph-protected",
            f"test={a_legacy_after['test']}, params={a_legacy_after['params']}, manualG_aid={manual_g_after.get('analysisId')}, syncG={s3['firstGraphId']}",
        )

        # Gap 3 (P0-04): Explicit targetTableId with DIFFERENT blotIds must isolate into a NEW table, NOT overwrite!
        wb_blot_b_rows = [
            {"mode": "wb", "blotId": "Blot B", "laneIndex": i + 1, "group": "Ctrl" if i < 3 else "Treat",
             "proteinName": "SynthProt", "proteinRole": "target", "peakAUC": val, "primaryMetric": "peakAUC",
             "primaryValue": val, "unit": "intensity·px²", "included": True, "channel": "gray", "imageFile": "b2.png",
             "roiId": f"lane-b-{i+1}"}
            for i, val in enumerate([500.0, 510.0, 520.0, 900.0, 910.0, 920.0])
        ]
        rt_p5._append_rows(wb_blot_b_rows)
        t_before_b = next(t for t in rt_p5.workbench.state["tables"] if t["tableId"] == tid_p5)
        old_ctrl_vals = sorted(c["value"] for c in t_before_b["layout"]["cells"][t_before_b["columns"][0][0]].values())
        s_blot_b = rt_p5.wb_slot_send_to_prism({
            "blotIds": ["Blot B"],
            "targets": [{"targetProtein": "SynthProt", "internalProtein": "", "blotIds": ["Blot B"], "targetTableId": tid_p5}],
        })
        t_after_a = next(t for t in rt_p5.workbench.state["tables"] if t["tableId"] == tid_p5)
        after_ctrl_vals = sorted(c["value"] for c in t_after_a["layout"]["cells"][t_after_a["columns"][0][0]].values())
        check(
            s_blot_b["firstTableId"] != tid_p5 and after_ctrl_vals == old_ctrl_vals,
            "Gap3-P0-04-explicit-targetTableId-different-blot-isolates-new-table",
            f"oldTid={tid_p5}, newTid={s_blot_b['firstTableId']}, oldCtrl={old_ctrl_vals}, afterCtrl={after_ctrl_vals}",
        )

        # Gap 3 (Housekeeping-paired WB): Explicit targetTableId across DIFFERENT blotIds / channel / quantMethod MUST isolate!
        proj_g3 = _make_demo_project(tmp, "proj-g3-paired")
        rt_g3 = MacRuntime()
        rt_g3.project_open(str(proj_g3))

        def _make_paired_wb_rows(blot_id, treat_ratio, channel="gray", quant_method="profile_peak"):
            roi_type = "wb-uniform-box" if quant_method == "uniform_box" else "gel-profile-peak"
            rows = []
            for i in range(6):
                grp = "Ctrl" if i < 3 else "Treat"
                t_val = 100.0 if i < 3 else 100.0 * treat_ratio
                rows.append({
                    "mode": "wb", "blotId": blot_id, "laneIndex": i + 1, "group": grp,
                    "proteinName": "SynthProt", "proteinRole": "target",
                    "peakAUC": t_val, "primaryMetric": "peakAUC", "primaryValue": t_val,
                    "unit": "intensity·px²", "included": True, "channel": channel,
                    "roiType": roi_type, "quantMethod": quant_method,
                    "imageFile": f"{blot_id}_t.png", "roiId": f"{blot_id}-t-{i+1}",
                })
                rows.append({
                    "mode": "wb", "blotId": blot_id, "laneIndex": i + 1, "group": grp,
                    "proteinName": "HK", "proteinRole": "internal",
                    "peakAUC": 100.0, "primaryMetric": "peakAUC", "primaryValue": 100.0,
                    "unit": "intensity·px²", "included": True, "channel": channel,
                    "roiType": roi_type, "quantMethod": quant_method,
                    "imageFile": f"{blot_id}_hk.png", "roiId": f"{blot_id}-hk-{i+1}",
                })
            return rows

        rt_g3._append_rows(_make_paired_wb_rows("Blot A", 2.0, channel="gray", quant_method="profile_peak"))
        rt_g3._append_rows(_make_paired_wb_rows("Blot B", 4.0, channel="gray", quant_method="profile_peak"))
        s_pair_a = rt_g3.wb_slot_send_to_prism({
            "blotIds": ["Blot A"], "normalizationMode": "ratio", "controlGroup": "Ctrl",
            "targets": [{"targetProtein": "SynthProt", "internalProtein": "HK", "blotIds": ["Blot A"]}],
        })
        tid_a = s_pair_a["firstTableId"]
        # Send Blot B WITH Blot A's explicit targetTableId!
        s_pair_b = rt_g3.wb_slot_send_to_prism({
            "blotIds": ["Blot B"], "normalizationMode": "ratio", "controlGroup": "Ctrl",
            "targets": [{"targetProtein": "SynthProt", "internalProtein": "HK", "blotIds": ["Blot B"], "targetTableId": tid_a}],
        })
        tid_b = s_pair_b["firstTableId"]
        tbl_a = next(t for t in rt_g3.workbench.state["tables"] if t["tableId"] == tid_a)
        tbl_b = next(t for t in rt_g3.workbench.state["tables"] if t["tableId"] == tid_b)
        a_treat_cid = next(cid for cid, _cn, _gid, gn in tbl_a["columns"] if gn == "Treat")
        b_treat_cid = next(cid for cid, _cn, _gid, gn in tbl_b["columns"] if gn == "Treat")
        a_treat_vals = [c["value"] for c in tbl_a["layout"]["cells"][a_treat_cid].values()]
        b_treat_vals = [c["value"] for c in tbl_b["layout"]["cells"][b_treat_cid].values()]
        check(
            tid_b != tid_a
            and tbl_a["source"]["wbPair"]["blotIds"] == ["Blot A"]
            and tbl_b["source"]["wbPair"]["blotIds"] == ["Blot B"]
            and all(math.isclose(v, 2.0, rel_tol=1e-9) for v in a_treat_vals)
            and all(math.isclose(v, 4.0, rel_tol=1e-9) for v in b_treat_vals),
            "Gap3-paired-wb-explicit-targetTableId-different-blot-isolates",
            f"tidA={tid_a}, tidB={tid_b}, blotA={tbl_a['source']['wbPair']['blotIds']}, aTreat={a_treat_vals}, bTreat={b_treat_vals}",
        )
        # Paired WB channel & quantMethod change with explicit targetTableId must ALSO isolate!
        rt_g3._append_rows(_make_paired_wb_rows("Blot C", 3.0, channel="red", quant_method="profile_peak"))
        s_pair_ch = rt_g3.wb_slot_send_to_prism({
            "blotIds": ["Blot C"], "normalizationMode": "ratio", "controlGroup": "Ctrl",
            "targets": [{"targetProtein": "SynthProt", "internalProtein": "HK", "blotIds": ["Blot C"], "channel": "red", "targetTableId": tid_a}],
        })
        # Also test same blotId with different quantMethod (uniform_box vs profile_peak)
        proj_g3_qm = _make_demo_project(tmp, "proj-g3-qm")
        rt_g3_qm = MacRuntime()
        rt_g3_qm.project_open(str(proj_g3_qm))
        rt_g3_qm._append_rows(_make_paired_wb_rows("Blot Q", 2.0, channel="gray", quant_method="profile_peak"))
        s_qm1 = rt_g3_qm.wb_slot_send_to_prism({
            "blotIds": ["Blot Q"], "normalizationMode": "ratio", "controlGroup": "Ctrl",
            "targets": [{"targetProtein": "SynthProt", "internalProtein": "HK", "blotIds": ["Blot Q"], "quantMethod": "profile_peak"}],
        })
        tid_qm1 = s_qm1["firstTableId"]
        rt_g3_qm._append_rows(_make_paired_wb_rows("Blot Q", 5.0, channel="gray", quant_method="uniform_box"))
        s_qm2 = rt_g3_qm.wb_slot_send_to_prism({
            "blotIds": ["Blot Q"], "normalizationMode": "ratio", "controlGroup": "Ctrl",
            "targets": [{"targetProtein": "SynthProt", "internalProtein": "HK", "blotIds": ["Blot Q"], "quantMethod": "uniform_box", "targetTableId": tid_qm1}],
        })
        tid_qm2 = s_qm2["firstTableId"]
        tbl_qm1 = next(t for t in rt_g3_qm.workbench.state["tables"] if t["tableId"] == tid_qm1)
        tbl_qm2 = next(t for t in rt_g3_qm.workbench.state["tables"] if t["tableId"] == tid_qm2)
        check(
            s_pair_ch["firstTableId"] != tid_a
            and tid_qm2 != tid_qm1
            and tbl_qm1["source"]["wbPair"]["quantMethod"] == "profile_peak"
            and tbl_qm2["source"]["wbPair"]["quantMethod"] == "uniform_box",
            "Gap3-paired-wb-channel-and-quantMethod-changes-isolate",
            f"chTid={s_pair_ch['firstTableId']}, qm1={tid_qm1}, qm2={tid_qm2}",
        )
        # Missing vs present metadata on non-paired WB must NOT silently overwrite either
        t_no_meta = next(t for t in rt_p5.workbench.state["tables"] if t["tableId"] == tid_p5)
        t_no_meta["source"].pop("blotIds", None)
        s_meta_present = rt_p5.wb_slot_send_to_prism({
            "blotIds": ["Blot 1"],
            "targets": [{"targetProtein": "SynthProt", "internalProtein": "", "blotIds": ["Blot 1"], "targetTableId": tid_p5}],
        })
        check(
            s_meta_present["firstTableId"] != tid_p5,
            "Gap3-unpaired-wb-missing-vs-present-metadata-isolates",
            f"oldTid={tid_p5}, newTid={s_meta_present['firstTableId']}",
        )

        # ------------------------------------------------------------------
        # P1-06: Wound missing 0h does NOT borrow another sample's 0h by default
        # ------------------------------------------------------------------
        proj_p6 = _make_demo_project(tmp, "proj-p106")
        rt_p6 = MacRuntime()
        rt_p6.project_open(str(proj_p6))
        rt_p6._append_rows([
            {"mode": "wound", "group": "GrpG", "sample": "SampleA", "timepoint": "0h", "areaPx": 100.0,
             "included": True, "primaryMetric": "healingRatePct", "primaryValue": None, "unit": "%",
             "channel": "gray", "imageFile": "a0.png", "roiId": "r1"},
            {"mode": "wound", "group": "GrpG", "sample": "SampleB", "timepoint": "24h", "areaPx": 40.0,
             "included": True, "primaryMetric": "healingRatePct", "primaryValue": None, "unit": "%",
             "channel": "gray", "imageFile": "b24.png", "roiId": "r2"},
        ])
        rt_p6._recompute_wound_healing_rates()
        w_rows_strict = [r for r in rt_p6._measurement_rows() if r.get("mode") == "wound"]
        sb_strict = next(r for r in w_rows_strict if r.get("sample") == "SampleB")
        check(
            sb_strict.get("baselineAreaPx") is None and sb_strict.get("healingRatePct") is None,
            "P1-06-wound-no-cross-sample-baseline-borrow",
            f"SampleB strict={sb_strict.get('baselineAreaPx')}, rate={sb_strict.get('healingRatePct')}",
        )
        # Explicit opt-in group fallback works when requested
        rt_p6._recompute_wound_healing_rates(allow_group_baseline_fallback=True)
        w_rows_fb = [r for r in rt_p6._measurement_rows() if r.get("mode") == "wound"]
        sb_fb = next(r for r in w_rows_fb if r.get("sample") == "SampleB")
        check(
            sb_fb.get("baselineAreaPx") == 100.0 and math.isclose(float(sb_fb.get("healingRatePct")), 60.0, rel_tol=1e-6),
            "P1-06-wound-explicit-group-fallback-works",
            f"SampleB fallback={sb_fb.get('baselineAreaPx')}, rate={sb_fb.get('healingRatePct')}",
        )

        # ------------------------------------------------------------------
        # P1-07: Transwell monotonic manual IDs, stale-param recount, ok=False guard
        # ------------------------------------------------------------------
        proj_p7 = _make_demo_project(tmp, "proj-p107")
        p_img = _make_particle_png(proj_p7 / "synth_tw.png")
        rt_p7 = MacRuntime()
        rt_p7.project_open(str(proj_p7))
        rt_p7.image_open("synth_tw.png")
        # Manual point sequence with no auto particles
        rt_p7.transwell_particles = []
        rt_p7.transwell_manual = []
        r_a1 = rt_p7.measurement_manual_point("add", 1, 1, radius=2)
        r_a2 = rt_p7.measurement_manual_point("add", 20, 1, radius=2)
        r_d1 = rt_p7.measurement_manual_point("delete", 1, 1, radius=2)
        r_a3 = rt_p7.measurement_manual_point("add", 40, 1, radius=2)
        ids_before_del = [m["id"] for m in r_a3["markers"]]
        r_d2 = rt_p7.measurement_manual_point("delete", 40, 1, radius=2)
        check(
            len(set(ids_before_del)) == 2
            and "manual-0002" in ids_before_del and "manual-0003" in ids_before_del
            and r_d2["netCount"] == 1
            and len(r_d2["markers"]) == 1 and math.isclose(r_d2["markers"][0]["x"], 20.0),
            "P1-07-transwell-monotonic-non-reusable-ids",
            f"ids_before_del={ids_before_del}, remaining={r_d2['markers']}",
        )

        # Stale params trigger automatic recount on image_measure!
        pa_small = rt_p7.image_particle_analysis(low=0, high=80, min_size=10, watershed=False)
        cnt_small = pa_small["automaticCount"]  # should detect all 4 particles (2 small + 2 large)
        # Save with DIFFERENT minSize=150 (filters out the 2 small dots -> count drops from 4 to 2!)
        meas_stale = rt_p7.image_measure({
            "mode": "transwell", "group": "Ctrl", "sample": "F1",
            "low": 0, "high": 80, "minSize": 150, "watershed": False,
        })
        check(
            cnt_small == 4 and meas_stale["count"] == 2,
            "P1-07-transwell-stale-params-auto-recount",
            f"initial_count={cnt_small}, saved_with_minSize150={meas_stale['count']}",
        )

        # ok=False from ImageJHelperV2 raises error instead of saving 0
        with patch("runtime.imagej_v2.client.particles_v2", return_value={"ok": False, "particles": []}):
            ok_false_rejected = False
            try:
                rt_p7.image_particle_analysis(low=0, high=80, min_size=10)
            except RuntimeErrorResponse as exc:
                ok_false_rejected = exc.payload.get("reason") == "particle_analysis_failed"
            check(ok_false_rejected, "P1-07-reject-imagej-ok-false", "particle_analysis_failed raised")

        # ------------------------------------------------------------------
        # P1-08: Float32 scaling provenance & HSB on-disk SHA-256 rejection
        # ------------------------------------------------------------------
        f32_path = _make_float32_tiff(proj_p7 / "synth_float32.tif", low=12.5, high=487.25)
        _prep_path, prep_meta = prepare_image(f32_path, "gray")
        try:
            check(
                prep_meta.get("float32Converted") is True
                and math.isclose(float(prep_meta.get("floatMin")), 12.5, rel_tol=1e-4)
                and math.isclose(float(prep_meta.get("floatMax")), 487.25, rel_tol=1e-4),
                "P1-08-float32-scaling-provenance",
                f"floatMin={prep_meta.get('floatMin')}, floatMax={prep_meta.get('floatMax')}, prec={prep_meta.get('precisionLimit')}",
            )
        finally:
            dispose_prepared(prep_meta)

        # HSB on-disk SHA-256 change rejection
        stain_path = _make_rgb_stain_png(proj_p7 / "synth_stain.png", purple=True)
        rt_p7.image_open("synth_stain.png")
        hsb_ok = rt_p7.image_transwell_stain_area({"includeMask": False, "minArea": 100})
        check(hsb_ok["stainAreaPct"] > 10.0, "P1-08-hsb-initial-ok", f"pct={hsb_ok['stainAreaPct']:.2f}")
        # Externally overwrite file on disk after open
        _make_rgb_stain_png(stain_path, purple=False)
        hsb_conflict = False
        try:
            rt_p7.image_transwell_stain_area({"includeMask": False, "minArea": 100})
        except RuntimeErrorResponse as exc:
            hsb_conflict = exc.payload.get("reason") == "source_changed"
        check(hsb_conflict, "P1-08-hsb-on-disk-sha256-rejection", "source_changed conflict raised")

        # ------------------------------------------------------------------
        # P1-10: Honest partial-failure status (tableOk=True, graphOk=False)
        # ------------------------------------------------------------------
        proj_p10 = _make_demo_project(tmp, "proj-p110")
        rt_p10 = MacRuntime()
        rt_p10.project_open(str(proj_p10))
        csv_p10 = tmp / "Synth_P110.csv"
        csv_p10.write_text("Ctrl,Treat\n10,20\n12,22\n11,24\n", encoding="utf-8")
        orig_prism_call = rt_p10.prism_call

        def _fail_graph_render(method, params=None):
            if method == "prism.graph.render":
                raise RuntimeError("simulated_graph_render_failure")
            return orig_prism_call(method, params)

        with patch.object(rt_p10, "prism_call", side_effect=_fail_graph_render):
            imp_p10 = rt_p10.table_import_spreadsheets({"paths": [str(csv_p10)], "strategy": "separate"})
        check(
            imp_p10["tableOk"] is True
            and imp_p10["graphOk"] is False
            and imp_p10["partialFailure"] is True
            and "simulated_graph_render_failure" in str(imp_p10.get("partialError") or "")
            and len(imp_p10.get("perFileResults") or []) == 1
            and imp_p10["perFileResults"][0]["ok"] is True,
            "P1-10-honest-partial-failure-status",
            f"tableOk={imp_p10['tableOk']}, graphOk={imp_p10['graphOk']}, err={imp_p10.get('partialError')}",
        )

        # ------------------------------------------------------------------
        # P1-12: Corrupted cck8_session.json backed up & never overwritten
        # ------------------------------------------------------------------
        proj_p12 = _make_demo_project(tmp, "proj-p112")
        rt_p12 = MacRuntime()
        rt_p12.project_open(str(proj_p12))
        sess_file = rt_p12._cck8_session_path()
        sess_file.parent.mkdir(parents=True, exist_ok=True)
        corrupt_bytes = b'{"version":1, "sources": [BROKEN_TRUNCATED_JSON'
        sess_file.write_bytes(corrupt_bytes)
        st_corrupt = rt_p12.cck8_state()
        backups = list(sess_file.parent.glob("cck8_session.corrupt.*.json"))
        check(
            st_corrupt.get("warningCode") == "cck8_session_corrupt"
            and len(backups) >= 1
            and backups[0].read_bytes() == corrupt_bytes
            and sess_file.read_bytes() == corrupt_bytes,
            "P1-12-corrupt-cck8-session-backed-up-not-overwritten",
            f"warnCode={st_corrupt.get('warningCode')}, backups={[b.name for b in backups]}",
        )
        # Mode switch on empty fallback session while disk is corrupt must NOT overwrite disk with empty session
        upd_corrupt = rt_p12.cck8_update({"mode": "viability"})
        check(
            upd_corrupt.get("warningCode") == "cck8_session_corrupt"
            and upd_corrupt.get("saved") is False
            and sess_file.read_bytes() == corrupt_bytes,
            "P1-12-corrupt-cck8-update-refuses-empty-overwrite",
            f"saved={upd_corrupt.get('saved')}",
        )

        # Gap 2 (P1-12): Schema-invalid valid JSON (version=99, sources={}) & honest backupFailed reporting
        for label, bad_payload in [
            ("future-version-99", b'{"version": 99, "sources": []}\n'),
            ("invalid-sources-dict", b'{"version": 1, "sources": {}}\n'),
        ]:
            sess_file.write_bytes(bad_payload)
            st_bad = rt_p12.cck8_state()
            upd_bad = rt_p12.cck8_update({"mode": "viability"})
            check(
                st_bad.get("warningCode") == "cck8_session_corrupt"
                and upd_bad.get("warningCode") == "cck8_session_corrupt"
                and upd_bad.get("saved") is False
                and sess_file.read_bytes() == bad_payload,
                f"Gap2-P1-12-schema-invalid-{label}",
                f"warn={st_bad.get('warning')}, saved={upd_bad.get('saved')}",
            )
        sess_file.write_bytes(corrupt_bytes)
        with patch("runtime.mac_bridge.tempfile.mkstemp", side_effect=OSError("disk_full_simulated")):
            st_bak_fail = rt_p12.cck8_state()
        check(
            st_bak_fail.get("warningCode") == "cck8_session_corrupt"
            and st_bak_fail.get("backupFailed") is True
            and st_bak_fail.get("corruptBackupPath") is None
            and "备份创建失败" in str(st_bak_fail.get("warning") or "")
            and "已备份至" not in str(st_bak_fail.get("warning") or ""),
            "Gap2-P1-12-backup-failure-honest-reporting",
            f"warn={st_bak_fail.get('warning')}, backupFailed={st_bak_fail.get('backupFailed')}",
        )

        # Gap 2 (Exact Counterexample): data_import_files(addToCck8=True) on version=99 / sources={}
        # when ONLY .cck8_corrupt. mkstemp fails MUST refuse with cck8_session_corrupt + backupFailed=True
        # and leave on-disk cck8_session.json bytes 100% untouched!
        csv_g2 = tmp / "Synth_G2_Import.csv"
        csv_g2.write_text("Ctrl,Treat\n1.0,2.0\n1.1,2.2\n", encoding="utf-8")
        real_staged_sources = rt_p12.data_import_files({"paths": [str(csv_g2)], "addToCck8": False})["sources"]
        real_mkstemp = tempfile.mkstemp

        def _fail_only_corrupt_backup(*args, **kwargs):
            prefix = kwargs.get("prefix") if "prefix" in kwargs else (args[1] if len(args) > 1 else "")
            if str(prefix) == ".cck8_corrupt.":
                raise OSError("simulated_corrupt_backup_mkstemp_failure")
            return real_mkstemp(*args, **kwargs)

        for label, bad_payload in [
            ("version-99", b'{"version": 99}\n'),
            ("sources-dict", b'{"version": 1, "sources": {}}\n'),
        ]:
            sess_file.write_bytes(bad_payload)
            imp_err = None
            with patch("runtime.mac_bridge.tempfile.mkstemp", side_effect=_fail_only_corrupt_backup):
                try:
                    rt_p12.data_import_files({"paths": [str(csv_g2)], "addToCck8": True})
                except RuntimeErrorResponse as exc:
                    imp_err = exc.payload
            check(
                imp_err is not None
                and imp_err.get("reason") == "cck8_session_corrupt"
                and (imp_err.get("details") or {}).get("warningCode") == "cck8_session_corrupt"
                and (imp_err.get("details") or {}).get("backupFailed") is True
                and sess_file.read_bytes() == bad_payload,
                f"Gap2-data-import-addToCck8-blocked-on-corrupt-{label}",
                f"err={imp_err}, diskIntact={sess_file.read_bytes() == bad_payload}",
            )
            # Also verify cck8_update with real addSources refuses to overwrite when corrupt & backup fails
            with patch("runtime.mac_bridge.tempfile.mkstemp", side_effect=_fail_only_corrupt_backup):
                upd_add = rt_p12.cck8_update({"addSources": real_staged_sources})
            check(
                upd_add.get("warningCode") == "cck8_session_corrupt"
                and upd_add.get("backupFailed") is True
                and upd_add.get("saved") is False
                and sess_file.read_bytes() == bad_payload,
                f"Gap2-cck8-update-addSources-blocked-on-corrupt-{label}",
                f"saved={upd_add.get('saved')}, backupFailed={upd_add.get('backupFailed')}",
            )

        # ------------------------------------------------------------------
        # P1-13: Mismatched projectId rejected cleanly
        # ------------------------------------------------------------------
        mismatch_rejected = []
        for fn, arg in [
            (rt_p10.cck8_state, {"projectId": "wrong-proj-id"}),
            (rt_p10.cck8_update, {"projectId": "wrong-proj-id", "mode": "viability"}),
            (rt_p10.data_import_files, {"projectId": "wrong-proj-id", "paths": [str(csv_p10)]}),
            (rt_p10.table_import_spreadsheets, {"projectId": "wrong-proj-id", "paths": [str(csv_p10)]}),
        ]:
            try:
                fn(arg)
                mismatch_rejected.append(False)
            except RuntimeErrorResponse as exc:
                mismatch_rejected.append(exc.payload.get("reason") == "project_id_mismatch")
        check(all(mismatch_rejected), "P1-13-project-id-mismatch-rejected", str(mismatch_rejected))

        # ------------------------------------------------------------------
        # P1-14: cloud_sync excludes .labarchive_workstation/project-store/tx
        # ------------------------------------------------------------------
        tx_dir = proj_p10 / ".labarchive_workstation" / "project-store" / "tx"
        tx_dir.mkdir(parents=True, exist_ok=True)
        (tx_dir / "pending-001.json").write_text('{"tx":1}', encoding="utf-8")
        (proj_p10 / "normal_note.txt").write_text("hello", encoding="utf-8")
        walked = [p.relative_to(proj_p10).as_posix() for p in cloud_sync.walk(proj_p10)]
        check(
            "normal_note.txt" in walked
            and not any(".labarchive_workstation/project-store/tx" in w for w in walked),
            "P1-14-cloud-sync-excludes-tx-logs",
            f"walked_count={len(walked)}",
        )
        # Gap 1 (P1-14): project.reload_current reloads active project with zero path arg & is allowlisted in HostApp.swift
        reloaded_p14 = rt_p10.dispatch("project.reload_current", {})
        swift_src = (ROOT / "hosts/mac/HostApp.swift").read_text(encoding="utf-8")
        check(
            reloaded_p14.get("projectId") == rt_p10.project_id
            and '"project.reload_current"' in swift_src,
            "Gap1-P1-14-project-reload-current-allowlisted",
            f"reloaded_id={reloaded_p14.get('projectId')}",
        )

        # ------------------------------------------------------------------
        # Blocker 1 (CRITICAL P0): Zero-loss preview vs full-data hydration
        # ------------------------------------------------------------------
        # 1a: 60-row table Ctrl=1..60, Treat=2*Ctrl through data_import_files + cck8_update (double compaction!)
        proj_b1 = _make_demo_project(tmp, "proj-blocker1")
        rt_b1 = MacRuntime()
        rt_b1.project_open(str(proj_b1))
        csv_60 = tmp / "Synth_60rows.csv"
        csv_60.write_text(
            "Ctrl,Treat\n" + "\n".join(f"{i},{2*i}" for i in range(1, 61)) + "\n",
            encoding="utf-8",
        )
        imp_60 = rt_b1.data_import_files({"paths": [str(csv_60)], "addToCck8": True})
        # Trigger double compaction via cck8_update!
        upd_60 = rt_b1.cck8_update({"mode": "proliferation", "metric": "net_od"})
        src_60_ipc = upd_60["session"]["sources"][0]
        src_60_double = compact_source_for_ipc(compact_source_for_ipc(src_60_ipc, preview_rows=40), preview_rows=40)
        tab_60_double = src_60_double["sheets"][0]["table"]
        ctrl_60_cell = next(iter(upd_60["computed"]["matrix"]["tab:Ctrl"].values()))
        treat_60_cell = next(iter(upd_60["computed"]["matrix"]["tab:Treat"].values()))
        check(
            tab_60_double.get("rowsPreviewOnly") is True
            and len(tab_60_double["rows"]) == 40
            and tab_60_double["rowCount"] == 60
            and ctrl_60_cell["n"] == 60
            and math.isclose(ctrl_60_cell["mean"], 30.5, rel_tol=1e-9)
            and treat_60_cell["n"] == 60
            and math.isclose(treat_60_cell["mean"], 61.0, rel_tol=1e-9),
            "Blocker1a-60row-double-compaction-preserves-n60-mean30.5",
            f"rowsPreviewOnly={tab_60_double.get('rowsPreviewOnly')}, ctrl_n={ctrl_60_cell['n']}, ctrl_mean={ctrl_60_cell['mean']}",
        )

        # 1b: Exact Welch P flip counterexample: Ctrl=[1,2]*30, Treat=[2,3]*20+[0,0.2]*10 -> n=60, P=0.24225 +- 1e-4
        proj_welch = _make_demo_project(tmp, "proj-blocker1-welch")
        rt_welch = MacRuntime()
        rt_welch.project_open(str(proj_welch))
        ctrl_seq = [1, 2] * 30
        treat_seq = [2, 3] * 20 + [0, 0.2] * 10
        csv_welch = tmp / "Synth_WelchFlip_60.csv"
        csv_welch.write_text(
            "Ctrl,Treat\n" + "\n".join(f"{c},{t}" for c, t in zip(ctrl_seq, treat_seq)) + "\n",
            encoding="utf-8",
        )
        rt_welch.data_import_files({"paths": [str(csv_welch)], "addToCck8": True})
        # Double compaction via cck8_update -> viability -> send_to_prism -> Prism Welch!
        rt_welch.cck8_update({"mode": "viability", "metric": "viability_pct"})
        sent_welch = rt_welch.cck8_send_to_prism({})
        welch_a = next(a for a in rt_welch.workbench.state["analyses"] if a["analysisId"] == sent_welch["analysisId"])
        welch_p = float(welch_a["values"]["pValue"])
        welch_ns = [g["n"] for g in welch_a["groupSummaries"]]
        check(
            welch_ns == [60, 60] and abs(welch_p - 0.24225114043260373) < 1e-4,
            "Blocker1b-welch-p-no-significance-flip",
            f"ns={welch_ns}, pValue={welch_p}",
        )

        # 1c: Legacy truncated session (rowsPreviewOnly flag stripped, len(rows)==40 < rowCount==60) still hydrates full 60 rows!
        legacy_sess = json.loads(rt_b1._cck8_session_path().read_text(encoding="utf-8"))
        legacy_sess["sources"][0]["sheets"][0]["table"].pop("rowsPreviewOnly", None)
        rt_b1._cck8_session_path().write_text(json.dumps(legacy_sess), encoding="utf-8")
        comp_legacy_60 = rt_b1.cck8_compute({})["computed"]
        legacy_ctrl = next(iter(comp_legacy_60["matrix"]["tab:Ctrl"].values()))
        check(
            legacy_ctrl["n"] == 60 and math.isclose(legacy_ctrl["mean"], 30.5, rel_tol=1e-9),
            "Blocker1c-legacy-truncated-session-hydrates-60",
            f"n={legacy_ctrl['n']}, mean={legacy_ctrl['mean']}",
        )

        # 1d: Delete/corrupt backing file in data/imports/ on rowsPreviewOnly source -> MUST FAIL CLOSED!
        backing_rel = legacy_sess["sources"][0]["relPath"]
        backing_path = proj_b1 / backing_rel
        orig_backing_bytes = backing_path.read_bytes()
        # First corrupt content (SHA-256 mismatch) -> must raise source_reload_failed
        backing_path.write_text("Ctrl,Treat\n999,999\n", encoding="utf-8")
        corrupt_failed_closed = False
        try:
            rt_b1.cck8_compute({})
        except RuntimeErrorResponse as exc:
            corrupt_failed_closed = exc.payload.get("reason") == "source_reload_failed"
        check(corrupt_failed_closed, "Blocker1d-corrupt-backing-file-fails-closed", "source_reload_failed on sha mismatch")
        # Next delete backing file -> compute & merge_spreadsheets_for_prism MUST raise source_reload_failed
        backing_path.unlink()
        missing_compute_failed = False
        try:
            rt_b1.cck8_compute({})
        except RuntimeErrorResponse as exc:
            missing_compute_failed = exc.payload.get("reason") == "source_reload_failed"
        missing_merge_failed = False
        try:
            merge_spreadsheets_for_prism(legacy_sess["sources"], strategy="separate", project_root=proj_b1)
        except ValueError as exc:
            missing_merge_failed = str(exc).startswith("source_reload_failed")
        check(
            missing_compute_failed and missing_merge_failed,
            "Blocker1e-deleted-backing-file-fails-closed",
            f"compute={missing_compute_failed}, merge={missing_merge_failed}",
        )
        backing_path.write_bytes(orig_backing_bytes)

        # ------------------------------------------------------------------
        # Blocker 2 (P0-05): Empty active plate in viability mode MUST NOT fall back to 48h!
        # ------------------------------------------------------------------
        proj_b2 = _make_demo_project(tmp, "proj-blocker2")
        rt_b2 = MacRuntime()
        rt_b2.project_open(str(proj_b2))
        p_24_empty = tmp / "Synth_B2_24h.xlsx"
        p_48_full = tmp / "Synth_B2_48h.xlsx"
        write_xlsx_sheets(p_24_empty, {"24h": _make_plate_sheet(0.10, {1: [1.10, 1.15], 2: [0.80, 0.85]})})
        write_xlsx_sheets(p_48_full, {"48h": _make_plate_sheet(0.10, {1: [1.50, 1.55], 2: [1.10, 1.15]})})
        imp_b2 = rt_b2.data_import_files({"paths": [str(p_24_empty), str(p_48_full)], "addToCck8": True})
        s_24 = next(s for s in imp_b2["cck8"]["session"]["sources"] if s["timepoint"] == "24h")
        s_48 = next(s for s in imp_b2["cck8"]["session"]["sources"] if s["timepoint"] == "48h")
        upd_b2 = rt_b2.cck8_update({
            "mode": "viability",
            "shareLayout": False,
            "activeSourceId": s_24["sourceId"],
            "perSourceWells": {
                s_24["sourceId"]: {},  # 24h active plate completely unassigned!
                s_48["sourceId"]: {"A1": "blank", "B1": "ctrl", "B2": "ctrl", "C1": "grp-1", "C2": "grp-1"},
            },
        })
        b2_rejected = False
        try:
            rt_b2.cck8_send_to_prism({})
        except RuntimeErrorResponse as exc:
            b2_rejected = "cck8_not_ready" in str(exc.payload.get("message") or "")
        check(
            upd_b2["computed"]["ready"] is False
            and upd_b2["computed"]["timepoints"] == ["24h"]
            and any("24h" in w for w in (upd_b2["computed"].get("blockingWarnings") or []))
            and b2_rejected,
            "Blocker2-P0-05-empty-active-plate-blocks-no-48h-fallback",
            f"ready={upd_b2['computed']['ready']}, tps={upd_b2['computed']['timepoints']}, rejected={b2_rejected}",
        )

        # ------------------------------------------------------------------
        # P1-19: 12-sheet x 240x64 stress workbook -> < 2 MiB RPC payload & < 2.0s parse
        #        AND full n == 240 with row-240 sentinel value verified (Blocker 1)!
        #        + JSONLineReader oversized frame recovery
        # ------------------------------------------------------------------
        stress_xlsx = tmp / "Synth_Stress_12x240x64.xlsx"
        stress_sheets = {}
        row_hdr = [f"C{c}" for c in range(64)]
        row_vals = [0.12345678] * 64
        row_240_vals = [9.87654321] * 64
        for idx in range(12):
            tp_name = f"{(idx + 1) * 6}h"
            stress_sheets[tp_name] = [row_hdr] + [row_vals for _ in range(239)] + [row_240_vals]
        write_xlsx_sheets(stress_xlsx, stress_sheets)

        proj_p19 = _make_demo_project(tmp, "proj-p119")
        rt_p19 = MacRuntime()
        rt_p19.project_open(str(proj_p19))
        t0 = time.perf_counter()
        stress_resp = rt_p19.data_import_files({
            "paths": [str(stress_xlsx)], "addToCck8": True, "expandSheets": True,
        })
        elapsed_s = time.perf_counter() - t0
        payload_bytes = len(json.dumps(stress_resp, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        metrics["p1_19_stress_parse_s"] = round(elapsed_s, 3)
        metrics["p1_19_stress_payload_bytes"] = payload_bytes
        metrics["p1_19_stress_payload_mib"] = round(payload_bytes / (1024 * 1024), 3)
        stress_c0_6h = stress_resp["cck8"]["computed"]["matrix"]["tab:C0"]["6h"]
        stress_c63_72h = stress_resp["cck8"]["computed"]["matrix"]["tab:C63"]["72h"]
        # Also verify persisted compacted session reloads full n=240 & row 240 value via cck8_compute!
        reloaded_stress = rt_p19.cck8_compute({})["computed"]
        rel_c0_6h = reloaded_stress["matrix"]["tab:C0"]["6h"]
        rel_c63_72h = reloaded_stress["matrix"]["tab:C63"]["72h"]
        check(
            len(stress_resp["sources"]) == 12
            and payload_bytes < 2 * 1024 * 1024
            and elapsed_s < 2.0
            and stress_c0_6h["n"] == 240
            and math.isclose(stress_c0_6h.get("lastValue", (stress_c0_6h.get("values") or [0])[-1]), 9.87654321, rel_tol=1e-6)
            and stress_c63_72h["n"] == 240
            and math.isclose(stress_c63_72h.get("lastValue", (stress_c63_72h.get("values") or [0])[-1]), 9.87654321, rel_tol=1e-6)
            and rel_c0_6h["n"] == 240 and math.isclose(rel_c0_6h["values"][-1], 9.87654321, rel_tol=1e-6)
            and rel_c63_72h["n"] == 240 and math.isclose(rel_c63_72h["values"][-1], 9.87654321, rel_tol=1e-6),
            "P1-19-stress-12x240x64-payload-under-2mib-fast-and-full-n240",
            f"payload={payload_bytes} B ({payload_bytes / (1024*1024):.3f} MiB), elapsed={elapsed_s:.3f}s, n={rel_c0_6h['n']}, last={rel_c0_6h['values'][-1]}",
        )

        # Verify Swift JSONLineReader recovers cleanly after an oversized frame (> maxLineBytes)
        swift_harness = tmp / "oversized_recovery.swift"
        swift_harness.write_text(r'''
import Foundation
@main
enum OversizedRecoveryTest {
    static func main() throws {
        let pipe = Pipe()
        let reader = JSONLineReader(handle: pipe.fileHandleForReading, chunkSize: 16, maximumLineBytes: 64)
        var payload = Data(repeating: 0x41, count: 200) // > 64 bytes
        payload.append(0x0A)
        payload.append(Data("{\"ok\":true,\"recovered\":1}\n".utf8))
        let writer = DispatchGroup()
        writer.enter()
        DispatchQueue.global().async {
            defer { writer.leave() }
            try? pipe.fileHandleForWriting.write(contentsOf: payload)
            try? pipe.fileHandleForWriting.close()
        }
        var errCode = 0
        do { _ = try reader.readLine() } catch { errCode = (error as NSError).code }
        let nextLine = try reader.readLine()
        _ = writer.wait(timeout: .now() + .seconds(2))
        let nextStr = String(decoding: nextLine, as: UTF8.self)
        guard errCode == 413, nextStr == "{\"ok\":true,\"recovered\":1}" else {
            fputs("FAIL errCode=\(errCode) next=\(nextStr)\n", stderr)
            exit(1)
        }
        print("OVERSIZED_RECOVERY_OK")
    }
}
''', encoding="utf-8")
        swift_bin = tmp / "oversized_recovery"
        comp = subprocess.run(
            ["/usr/bin/swiftc", "-parse-as-library", str(ROOT / "hosts/mac/JSONLineReader.swift"),
             str(swift_harness), "-o", str(swift_bin)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        check(comp.returncode == 0, "P1-19-swift-oversized-harness-compile", comp.stdout)
        run_sw = subprocess.run([str(swift_bin)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15)
        check(
            run_sw.returncode == 0 and "OVERSIZED_RECOVERY_OK" in run_sw.stdout,
            "P1-19-swift-jsonl-reader-recovers-after-413",
            run_sw.stdout.strip() + " " + run_sw.stderr.strip(),
        )

        # ------------------------------------------------------------------
        # P2-04: Consistent supported format list (.xlsx/.xlsm/.csv/.tsv/.txt), .xls rejected
        # ------------------------------------------------------------------
        check(
            set(SUPPORTED_DATA_EXTS) == {".xlsx", ".xlsm", ".csv", ".tsv", ".txt"}
            and ".xls" not in SUPPORTED_DATA_EXTS,
            "P2-04-consistent-format-list",
            f"SUPPORTED_DATA_EXTS={SUPPORTED_DATA_EXTS}",
        )
        fake_xls = tmp / "Legacy_Unsupported.xls"
        fake_xls.write_bytes(b"fake-xls")
        xls_rejected = False
        try:
            rt_p10.data_import_files({"paths": [str(fake_xls)]})
        except RuntimeErrorResponse as exc:
            xls_rejected = exc.payload.get("reason") == "unsupported_data_format"
        check(xls_rejected, "P2-04-xls-cleanly-rejected", "unsupported_data_format raised")

        # .xlsm accepted cleanly + Gap 5: _hub_stats dataFiles counts .xlsm/.txt and excludes .xls
        xlsm_file = tmp / "Synth_MacroWorkbook.xlsm"
        write_xlsx_sheets(xlsm_file, {"Sheet1": [["Ctrl", "Treat"], [1.0, 2.0], [1.2, 2.2]]})
        imp_xlsm = rt_p10.data_import_files({"paths": [str(xlsm_file)], "addToCck8": False})
        check(imp_xlsm["ok"] is True and len(imp_xlsm["sources"]) == 1, "P2-04-xlsm-accepted")

        proj_hub = _make_demo_project(tmp, "proj-hub-exts")
        (proj_hub / "a.xlsx").write_bytes(b"x")
        (proj_hub / "b.xlsm").write_bytes(b"x")
        (proj_hub / "c.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        (proj_hub / "d.tsv").write_text("a\tb\n1\t2\n", encoding="utf-8")
        (proj_hub / "e.txt").write_text("a\tb\n1\t2\n", encoding="utf-8")
        (proj_hub / "legacy_ignore.xls").write_bytes(b"x")
        rt_hub = MacRuntime()
        rt_hub.project_open(str(proj_hub))
        hub_data_cnt = rt_hub._hub_stats().get("dataFiles")
        check(
            hub_data_cnt == 5,
            "Gap5-P2-01-hub-stats-dataFiles-matches-unified-exts",
            f"dataFiles={hub_data_cnt} (expected 5: xlsx/xlsm/csv/tsv/txt, excluding xls)",
        )

    return {"pass": True, "checkCount": len(checks), "checks": checks, "metrics": metrics}


if __name__ == "__main__":
    result = run_all()
    print(json.dumps(result, ensure_ascii=False, indent=2))
