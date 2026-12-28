#!/usr/bin/env python3
"""V0.8.0-EXPERIMENT-HUB-AND-CCK8-MULTISOURCE standalone backend & multi-source checks.

Uses only stdlib + runtime.* imports (zero forbidden external imports under tests/).
Zero real user data, zero GUI windows, zero real clipboard writes, zero network calls.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from runtime.cck8_multisource import PLATE_ROWS, write_xlsx_sheets
from runtime.mac_bridge import MacRuntime

APP = ROOT / "构建/mac-app/实验档案工作站.app"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_plate96_sheet_with_preamble(blank_od: float, group_ods: dict[str, list[float]], title: str) -> list[list]:
    """Build a realistic microplate reader sheet (BioTek/Thermo preamble + A..H x 1..12 grid)."""
    rows: list[list] = [
        ["BioTek Synergy HTX Multi-Mode Reader", None, "Protocol: CCK8_450nm"],
        ["Read Date", "2026-12-25", "Wavelength", "450 nm", "Plate", title],
        [],
        [""] + list(range(1, 13)),
    ]
    # Row A: Blank (cols 1..4), Row B: Control (cols 1..4), Row C: Low (cols 1..4), Row D: High (cols 1..4)
    row_values = {
        "A": [blank_od + i * 0.002 for i in range(4)],
        "B": group_ods["ctrl"],
        "C": group_ods["low"],
        "D": group_ods["high"],
    }
    for letter in PLATE_ROWS:
        vals = row_values.get(letter, [])
        padded = [round(vals[c], 6) if c < len(vals) else None for c in range(12)]
        rows.append([letter] + padded)
    return rows


def main() -> int:
    checks: list[dict] = []

    def check(cond: bool, name: str, detail: str = ""):
        if not cond:
            raise AssertionError(f"CHECK FAILED: {name} | {detail}")
        checks.append({"name": name, "pass": True, "detail": detail})

    with tempfile.TemporaryDirectory(prefix="v080-cck8-") as tmp_str:
        tmp = Path(tmp_str)
        src_dir = tmp / "external_reader_exports"
        src_dir.mkdir()

        # 1. Create 4 realistic multi-timepoint CCK-8 .xlsx files with distinct per-plate Blank ODs
        plate_specs = {
            "0h":   {"blank": 0.080, "ctrl": [0.280, 0.286, 0.278, 0.284], "low": [0.282, 0.279, 0.285, 0.281], "high": [0.279, 0.283, 0.280, 0.282]},
            "24h":  {"blank": 0.092, "ctrl": [0.542, 0.556, 0.548, 0.550], "low": [0.492, 0.486, 0.498, 0.490], "high": [0.392, 0.386, 0.396, 0.390]},
            "48h":  {"blank": 0.075, "ctrl": [0.955, 0.975, 0.960, 0.970], "low": [0.785, 0.775, 0.790, 0.780], "high": [0.515, 0.505, 0.520, 0.510]},
            "72h":  {"blank": 0.105, "ctrl": [1.505, 1.525, 1.510, 1.520], "low": [1.145, 1.135, 1.155, 1.140], "high": [0.645, 0.635, 0.655, 0.640]},
        }
        xlsx_paths: list[Path] = []
        before_hashes: dict[str, str] = {}
        for tp, spec in plate_specs.items():
            p = src_dir / f"CCK8_{tp}.xlsx"
            write_xlsx_sheets(p, {"OD450": build_plate96_sheet_with_preamble(spec["blank"], spec, f"CCK8_{tp}")})
            xlsx_paths.append(p)
            before_hashes[str(p)] = sha256_file(p)

        rt = MacRuntime()
        try:
            demo = rt.project_create_demo(str(tmp))
            proj_path = demo["projectPath"]
            check("hubStats" in demo and isinstance(demo["hubStats"], dict), "V080-PY-01 project_summary includes hubStats")

            # 2. Import all 4 Excel files into CCK-8 in a single batch
            imp = rt.data_import_files({"paths": [str(p) for p in xlsx_paths], "addToCck8": True})
            check(imp["ok"] and len(imp["sources"]) == 4, "V080-PY-02 batch import 4 CCK-8 xlsx files", f"sources={len(imp['sources'])}")
            inferred_tps = [s["timepoint"] for s in imp["sources"]]
            check(inferred_tps == ["0h", "24h", "48h", "72h"], "V080-PY-03 auto-inferred timepoints 0h/24h/48h/72h", str(inferred_tps))
            check(all(s["detectedKind"] == "plate96" for s in imp["sources"]), "V080-PY-04 all 4 reader sheets auto-detected as plate96 (preamble skipped)")

            # 3. Assign shared 96-well layout once -> applies to all 4 plates!
            shared_wells = {}
            for c in range(1, 5):
                shared_wells[f"A{c}"] = "blank"
                shared_wells[f"B{c}"] = "ctrl"
                shared_wells[f"C{c}"] = "grp-1"
                shared_wells[f"D{c}"] = "grp-2"
            upd = rt.cck8_update({"mode": "proliferation", "metric": "net_od", "independentWells": True, "shareLayout": True, "sharedWells": shared_wells})
            comp = upd["computed"]
            check(comp["ready"] and comp["timepoints"] == ["0h", "24h", "48h", "72h"],
                  "V080-PY-05 proliferation computed across all 4 timepoints", str(comp["timepoints"]))

            # Independent reference check to 1e-9 for every plate's independent blank subtraction & Mean/SD!
            max_err = 0.0
            for tp, spec in plate_specs.items():
                ref_blank = statistics.mean([spec["blank"] + i * 0.002 for i in range(4)])
                for gid, key in (("ctrl", "ctrl"), ("grp-1", "low"), ("grp-2", "high")):
                    ref_net = [v - ref_blank for v in spec[key]]
                    ref_mean = statistics.mean(ref_net)
                    ref_sd = statistics.stdev(ref_net)
                    got = comp["matrix"][gid][tp]
                    max_err = max(max_err, abs(got["mean"] - ref_mean), abs(got["sd"] - ref_sd))
            check(max_err < 1e-9, "V080-PY-06 independent per-plate blank subtraction & Mean/SD match reference < 1e-9", f"max_err={max_err:.2e}")

            # 4. Check proliferation fold_0h metric accuracy to 1e-9
            upd_fold = rt.cck8_update({"metric": "fold_0h"})
            comp_fold = upd_fold["computed"]
            ref_b0 = statistics.mean([plate_specs["0h"]["blank"] + i * 0.002 for i in range(4)])
            ref_b72 = statistics.mean([plate_specs["72h"]["blank"] + i * 0.002 for i in range(4)])
            ref_ctrl_0 = statistics.mean([v - ref_b0 for v in plate_specs["0h"]["ctrl"]])
            ref_ctrl_72_folds = [(v - ref_b72) / ref_ctrl_0 for v in plate_specs["72h"]["ctrl"]]
            fold_err = abs(comp_fold["matrix"]["ctrl"]["72h"]["mean"] - statistics.mean(ref_ctrl_72_folds))
            check(fold_err < 1e-9 and abs(comp_fold["matrix"]["ctrl"]["0h"]["mean"] - 1.0) < 1e-9,
                  "V080-PY-07 proliferation fold_0h matches reference < 1e-9 (0h = 1.0)", f"fold_err={fold_err:.2e}")

            # 5. Send multi-timepoint CCK-8 proliferation to Prism -> grouped table + two_way_anova + valid SVG!
            sent = rt.cck8_send_to_prism({})
            check(sent["ok"] and sent["tableId"] and sent["graphId"], "V080-PY-08 CCK-8 proliferation sends to Prism table + graph", str(sent["tableName"]))
            svg = sent.get("svg") or ""
            check(svg.startswith("<svg") and all(tp in svg for tp in ("0h", "24h", "48h", "72h")),
                  "V080-PY-09 Prism proliferation SVG renders cleanly with all 4 timepoints", f"svgLen={len(svg)}")

            # 6. Check Viability % mode (Control = 100%, ANOVA, Prism bar-scatter)
            rt.cck8_update({"mode": "viability", "metric": "viability_pct", "activeSourceId": imp["sources"][2]["sourceId"]})
            v_comp = rt.cck8_compute()["computed"]
            ctrl_viab = v_comp["matrix"]["ctrl"]["48h"]["mean"]
            high_viab = v_comp["matrix"]["grp-2"]["48h"]["mean"]
            check(abs(ctrl_viab - 100.0) < 1e-9 and 40.0 < high_viab < 60.0 and v_comp["stats"] is not None,
                  "V080-PY-10 CCK-8 viability mode: Control=100% + authoritative SciPy ANOVA", f"ctrl={ctrl_viab:.2f}, high={high_viab:.2f}, p={v_comp['stats']['pValue']:.3e}")
            v_sent = rt.cck8_send_to_prism({"tableName": "CCK-8 48h 细胞活力"})
            check(v_sent["ok"] and v_sent["analysisId"] and v_sent["graphId"], "V080-PY-11 CCK-8 viability sends to Prism column + ANOVA + bar-scatter")

            # 7. Check IC50 4PL mode (6 doses on a synthetic 96-well plate)
            ic50_file = src_dir / "CCK8_IC50_Plate.xlsx"
            true_ic50 = 10.0
            doses = [0.01, 0.1, 1.0, 10.0, 100.0, 1000.0]
            ic_rows = [[""] + list(range(1, 13))]
            ic_blank = 0.080
            ic_ctrl_net = 1.000
            for ri, letter in enumerate(PLATE_ROWS):
                if ri == 0:
                    vals = [ic_blank] * 4
                elif ri == 1:
                    vals = [ic_blank + ic_ctrl_net + d for d in (-0.01, 0.0, 0.01, 0.0)]
                elif ri - 2 < len(doses):
                    dose = doses[ri - 2]
                    # 4PL: Bottom=5, Top=100, IC50=10, Hill=-1.2
                    viab_pct = 5.0 + 95.0 / (1.0 + (dose / true_ic50) ** 1.2)
                    od = ic_blank + ic_ctrl_net * (viab_pct / 100.0)
                    vals = [round(od + d, 5) for d in (-0.005, 0.0, 0.005, 0.002)]
                else:
                    vals = []
                ic_rows.append([letter] + [vals[c] if c < len(vals) else None for c in range(12)])
            write_xlsx_sheets(ic50_file, {"DosePlate": ic_rows})
            rt.cck8_update({"resetAll": True})
            imp_ic = rt.data_import_files({"paths": [str(ic50_file)], "addToCck8": True})
            ic_groups = [
                {"id": "blank", "name": "Blank", "role": "blank", "color": "#94A3B8", "dose": None},
                {"id": "ctrl", "name": "Control", "role": "control", "color": "#475569", "dose": 0.0},
            ] + [
                {"id": f"d-{i}", "name": f"{d} uM", "role": "treatment", "color": "#2563EB", "dose": d}
                for i, d in enumerate(doses)
            ]
            ic_wells = {}
            for c in range(1, 5):
                ic_wells[f"A{c}"] = "blank"
                ic_wells[f"B{c}"] = "ctrl"
                for i in range(len(doses)):
                    ic_wells[f"{PLATE_ROWS[i + 2]}{c}"] = f"d-{i}"
            ic_upd = rt.cck8_update({"mode": "ic50", "metric": "viability_pct", "groups": ic_groups, "sharedWells": ic_wells})
            fit = ic_upd["computed"]["ic50Fit"]
            check(fit is not None and abs(fit["ic50"] - true_ic50) < 0.8 and fit["rSquared"] > 0.99,
                  "V080-PY-12 SciPy 4PL IC50 fit recovers true IC50=10 with R^2 > 0.99",
                  f"ic50={fit['ic50']:.3f}, R2={fit['rSquared']:.5f}" if fit else "None")
            ic_sent = rt.cck8_send_to_prism({})
            check(ic_sent["ok"] and ic_sent["analysisId"] and ic_sent["graphId"],
                  "V080-PY-13 CCK-8 IC50 sends to Prism XY table + four_pl analysis + curve SVG")

            # 8. Multi-sheet workbook CCK-8 import (1 .xlsx with 3 sheets 0h/24h/48h) + CSV tabular import
            multi_sheet = src_dir / "CCK8_AllTimepoints.xlsx"
            write_xlsx_sheets(multi_sheet, {
                "0h": build_plate96_sheet_with_preamble(0.080, plate_specs["0h"], "0h"),
                "24h": build_plate96_sheet_with_preamble(0.092, plate_specs["24h"], "24h"),
                "48h": build_plate96_sheet_with_preamble(0.075, plate_specs["48h"], "48h"),
            })
            ms_imp = rt.data_import_files({"paths": [str(multi_sheet)], "expandSheets": True})
            check(len(ms_imp["sources"]) == 3 and [s["timepoint"] for s in ms_imp["sources"]] == ["0h", "24h", "48h"],
                  "V080-PY-14 multi-sheet workbook auto-expands 3 timepoint sheets (0h/24h/48h)", str([s["timepoint"] for s in ms_imp["sources"]]))

            csv_file = src_dir / "CCK8_Tabular_24h.csv"
            csv_file.write_text("Blank,Control,DrugA,DrugB\n0.08,0.62,0.48,0.31\n0.082,0.64,0.46,0.29\n0.078,0.60,0.50,0.33\n", encoding="utf-8")
            rt.cck8_update({"resetAll": True})
            rt.data_import_files({"paths": [str(csv_file)], "addToCck8": True})
            csv_comp = rt.cck8_update({"mode": "viability", "metric": "viability_pct"})["computed"]
            check(csv_comp["ready"] and len(csv_comp["groups"]) == 3 and abs(csv_comp["matrix"]["tab:Control"]["24h"]["mean"] - 100.0) < 1e-9,
                  "V080-PY-15 CSV tabular CCK-8 import subtracts Blank column and computes Control=100%")

            # 9. Universal multi-file Excel/CSV importer into Prism (all 3 merge strategies)
            t1 = src_dir / "Assay_24h.csv"
            t2 = src_dir / "Assay_48h.csv"
            t1.write_text("Control,Drug\n10.2,15.4\n10.8,16.1\n9.9,15.8\n", encoding="utf-8")
            t2.write_text("Control,Drug\n12.1,22.4\n12.6,23.1\n11.9,22.0\n", encoding="utf-8")
            m_tp = rt.table_import_spreadsheets({"paths": [str(t1), str(t2)], "strategy": "timepoint_merge"})
            m_ap = rt.table_import_spreadsheets({"paths": [str(t1), str(t2)], "strategy": "row_append"})
            m_sp = rt.table_import_spreadsheets({"paths": [str(t1), str(t2)], "strategy": "separate"})
            check(m_tp["ok"] and len(m_tp["tables"]) == 1 and m_tp["tables"][0]["kind"] == "grouped",
                  "V080-PY-16 universal multi-file import: timepoint_merge creates 1 grouped table")
            check(m_ap["ok"] and len(m_ap["tables"]) == 1 and m_ap["tables"][0]["kind"] == "column",
                  "V080-PY-17 universal multi-file import: row_append creates 1 appended column table")
            check(m_sp["ok"] and len(m_sp["tables"]) == 2,
                  "V080-PY-18 universal multi-file import: separate creates 2 independent tables")

            # 10. Persistence across project reopen + source files untouched (SHA-256)
            rt.cck8_update({"resetAll": True})
            rt.data_import_files({"paths": [str(xlsx_paths[0]), str(xlsx_paths[1])], "addToCck8": True})
            rt.cck8_update({"mode": "proliferation", "sharedWells": shared_wells})
            rt.close()

            rt2 = MacRuntime()
            try:
                rt2.project_open(proj_path)
                st2 = rt2.cck8_state()
                check(len(st2["session"]["sources"]) == 2 and len(st2["session"]["sharedWells"]) == 16 and st2["computed"]["ready"],
                      "V080-PY-19 cck8_session.json persists cleanly across project reopen")
            finally:
                rt2.close()

            hashes_unchanged = all(sha256_file(Path(k)) == v for k, v in before_hashes.items())
            check(hashes_unchanged, "V080-PY-20 all external source .xlsx files remain 100% read-only (SHA-256 unchanged)")

            # 11. Sealed app bundle provenance & assets
            if APP.is_dir():
                prov = json.loads((APP / "Contents/Resources/build-provenance.json").read_text(encoding="utf-8"))
                plist = json.loads(subprocess.check_output(
                    ["/usr/bin/plutil", "-convert", "json", "-o", "-", str(APP / "Contents/Info.plist")], text=True))
                ver_tuple = tuple(int(x) for x in plist["CFBundleShortVersionString"].split("."))
                check(ver_tuple >= (0, 8, 0) and int(plist["CFBundleVersion"]) >= 50
                      and prov.get("task") in ("V0.8.0-EXPERIMENT-HUB-AND-CCK8-MULTISOURCE", "V0.8.1-IMAGEJ-HIGHRES-OOM-FIX", "V0.8.2-REALLAB-CCK8-TRANSWELL-PARITY", "V0.8.3-AUDIT-P0-CLEARANCE", "V0.8.4-AUDIT-P1-CLEARANCE", "V0.8.5-WB-PRISM", "V0.8.6-P2")
                      and (APP / "Contents/Resources/AppRuntime/runtime/cck8_multisource.py").is_file()
                      and (APP / "Contents/Resources/Web/cck8.js").is_file(),
                      "V080-PY-21 sealed app bundle >=0.8.0/50 packages cck8_multisource.py & cck8.js")
        finally:
            rt.close()

    print(json.dumps({"task": "V0.8.0-EXPERIMENT-HUB-AND-CCK8-MULTISOURCE", "pass": True,
                      "checkCount": len(checks), "checks": checks}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
