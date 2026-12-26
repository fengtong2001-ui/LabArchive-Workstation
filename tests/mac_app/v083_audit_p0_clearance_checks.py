#!/usr/bin/env python3
"""V0.8.3-AUDIT-P0-CLEARANCE Wave 1 automated counterexample regression checks.

Pure synthetic fixtures only — zero real lab data, zero GUI windows, zero network.
Covers: P0-01, P0-02, P0-04, P0-05, P0-06, P0-07, P1-09, P2-01.
"""
from __future__ import annotations

import json
import math
import os
import statistics
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
os.environ.setdefault("MPLBACKEND", "Agg")

from runtime.cck8_multisource import (
    PLATE_ROWS,
    _fit_4pl_scipy,
    build_cck8_prism_payload,
    compute_cck8,
    default_cck8_session,
    merge_spreadsheets_for_prism,
    parse_spreadsheet_file,
    parse_tabular,
    write_xlsx_sheets,
)
from runtime.mac_bridge import MacRuntime, RuntimeErrorResponse
from runtime.prism_methods import format_methods_and_legend
from runtime.prism_stats_ext import compute as prism_compute
from runtime.prism_workspace import Workspace, sync as prism_sync


CHECKS: list[dict[str, object]] = []


def check(cond: bool, name: str, detail: str = "") -> None:
    CHECKS.append({"name": name, "pass": bool(cond), "detail": detail})
    if not cond:
        raise AssertionError(f"CHECK FAILED: {name} ({detail})")


def make_plate96_sheet(blank_val: float, group_rows: dict[int, list[float]]) -> list[list[object]]:
    """Build a synthetic 96-well plate grid (row index 0..7 -> A..H)."""
    rows: list[list[object]] = [[""] + list(range(1, 13))]
    for ri, letter in enumerate(PLATE_ROWS):
        if ri == 0:
            vals = [blank_val] * 4
        else:
            vals = group_rows.get(ri, [])
        rows.append([letter] + [vals[c] if c < len(vals) else None for c in range(12)])
    return rows


def test_p0_01_missing_value_row_preservation(tmp: Path) -> None:
    # Exact P0-01 counterexample: [(10,11),(20,None),(None,22.5),(30,None),(None,32.5),(40,44)]
    csv_path = tmp / "paired_sparse.csv"
    csv_path.write_text(
        "A,B\n"
        "10,11\n"
        "20,\n"
        ",22.5\n"
        "30,\n"
        ",32.5\n"
        "40,44\n",
        encoding="utf-8",
    )
    parsed = parse_spreadsheet_file(csv_path, rel_path="paired_sparse.csv", filename="paired_sparse.csv")
    merged = merge_spreadsheets_for_prism([parsed], strategy="separate")
    check(
        merged[0]["columnValues"] == [[10.0, 20.0, None, 30.0, None, 40.0], [11.0, None, 22.5, None, 32.5, 44.0]],
        "P0-01-a separate merge preserves exact sparse None row indices",
        str(merged[0]["columnValues"]),
    )

    proj = tmp / "proj_p0_01"
    proj.mkdir()
    rt = MacRuntime()
    try:
        rt.project_open(proj)
        imp = rt.table_import_spreadsheets({"paths": [str(csv_path)], "strategy": "separate", "autoAnalyze": False, "autoGraph": False})
        tid = imp["tableIds"][0]
        tbl = next(t for t in rt.workbench.state["tables"] if t["tableId"] == tid)
        # Verify source metadata recorded
        imp_meta = (tbl.get("source") or {}).get("importedFiles") or []
        check(
            len(imp_meta) == 1 and imp_meta[0]["filename"] == "paired_sparse.csv" and len(imp_meta[0]["sha256"]) == 64,
            "P0-01-b source metadata (filename, sha256, sheet) persisted on imported table",
            str(imp_meta),
        )
        # Run paired t-test on imported sparse table
        ares = rt.prism_call("prism.analysis.run", {"tableId": tid, "test": "ttest_paired", "params": {}})
        vals = ares["analysis"]["values"]
        check(
            vals["completePairs"] == 2
            and abs(vals["df"] - 1.0) < 1e-9
            and abs(vals["t"] - (-1.6666666667)) < 1e-4
            and abs(vals["pValue"] - 0.3440417392) < 1e-4,
            "P0-01-c paired t-test after import matches exact 2-pair truth (n=2, df=1, t=-1.66667, P=0.34404)",
            f"pairs={vals.get('completePairs')}, df={vals.get('df')}, t={vals.get('t'):.5f}, P={vals.get('pValue'):.5f}",
        )

        # Verify row_append preserves interior None gaps across 2 files
        f1 = tmp / "batch1_24h.csv"
        f2 = tmp / "batch2_48h.csv"
        f1.write_text("A,B\n10,11\n20,\n,22.5\n", encoding="utf-8")
        f2.write_text("A,B\n30,\n,32.5\n40,44\n", encoding="utf-8")
        p1 = parse_spreadsheet_file(f1)
        p2 = parse_spreadsheet_file(f2)
        appended = merge_spreadsheets_for_prism([p1, p2], strategy="row_append")[0]
        check(
            appended["columnValues"] == [[10.0, 20.0, None, 30.0, None, 40.0], [11.0, None, 22.5, None, 32.5, 44.0]],
            "P0-01-d row_append preserves exact aligned row gaps across files",
            str(appended["columnValues"]),
        )
        # Verify timepoint_merge preserves interior None gaps without shifting subcolumn indices
        tp_merged = merge_spreadsheets_for_prism([p1, p2], strategy="timepoint_merge")[0]
        # Group A in row 1 (24h): Rep1=10, Rep2=20, Rep3=absent; Group B in row 1 (24h): Rep1=11, Rep2=absent, Rep3=22.5
        a_subs = tp_merged["groupedCells"][0]
        b_subs = tp_merged["groupedCells"][1]
        check(
            a_subs[0].get(1) == 10.0 and a_subs[1].get(1) == 20.0 and (1 not in a_subs[2])
            and b_subs[0].get(1) == 11.0 and (1 not in b_subs[1]) and b_subs[2].get(1) == 22.5,
            "P0-01-e timepoint_merge preserves interior None gaps without shifting replicates",
            f"A={a_subs}, B={b_subs}",
        )
        # Duplicate column headers disambiguated ('A', 'A (2)') instead of overwriting
        dup_csv = tmp / "dup_headers.csv"
        dup_csv.write_text("A,A\n1,100\n2,200\n3,300\n", encoding="utf-8")
        dup_parsed = parse_spreadsheet_file(dup_csv)
        dup_merged = merge_spreadsheets_for_prism([dup_parsed], strategy="separate")[0]
        dup_names = [g["name"] for g in dup_merged["groups"]]
        check(
            dup_names == ["A", "A (2)"] and dup_merged["columnValues"] == [[1.0, 2.0, 3.0], [100.0, 200.0, 300.0]],
            "P0-01-f duplicate column headers disambiguated without overwriting",
            f"names={dup_names}, vals={dup_merged['columnValues']}",
        )
    finally:
        rt.close()


def test_p0_02_summary_anova_posthoc_parity(tmp: Path) -> None:
    ws_dir = tmp / "ws_p0_02"
    ws_dir.mkdir()
    ws = Workspace(ws_dir)
    raw_groups = [[1.0, 2.0, 3.0, 4.0], [5.0, 6.0, 7.0, 8.0], [5.0, 10.0, 30.0, 65.0]]

    # 1. Raw column table
    t_raw = ws.call("prism.table.create", {"kind": "column", "name": "RawANOVA", "groups": [{"name": "A"}, {"name": "B"}, {"name": "C"}]}, [])["table"]
    raw_edits = []
    for ci, vals in enumerate(raw_groups):
        cid = t_raw["columns"][ci][0]
        for ri, v in enumerate(vals, 1):
            raw_edits.append({"row": ri, "columnId": cid, "value": v})
    ws.call("prism.table.edit", {"tableId": t_raw["tableId"], "edits": raw_edits}, [])

    # 2. Summary Mean/SD/N table from exact same numbers
    t_sum = ws.call("prism.table.create", {"kind": "column", "entryFormat": "mean_sd_n", "name": "SumANOVA", "groups": [{"name": "A"}, {"name": "B"}, {"name": "C"}]}, [])["table"]
    sum_edits = []
    for ci, vals in enumerate(raw_groups):
        cid = t_sum["columns"][ci][0]
        sum_edits.append({"row": 1, "columnId": cid, "value": float(statistics.mean(vals))})
        sum_edits.append({"row": 2, "columnId": cid, "value": float(statistics.stdev(vals))})
        sum_edits.append({"row": 3, "columnId": cid, "value": float(len(vals))})
    ws.call("prism.table.edit", {"tableId": t_sum["tableId"], "edits": sum_edits}, [])

    for method in ("holm", "bonferroni", "sidak", "tukey"):
        a_raw = ws.call("prism.analysis.run", {"tableId": t_raw["tableId"], "test": "one_way_anova", "params": {"multipleComparison": method}}, [])["analysis"]
        a_sum = ws.call("prism.analysis.run", {"tableId": t_sum["tableId"], "test": "one_way_anova", "params": {"multipleComparison": method}}, [])["analysis"]
        check(
            abs(a_raw["values"]["F"] - a_sum["values"]["F"]) < 1e-9
            and abs(a_raw["values"]["pValue"] - a_sum["values"]["pValue"]) < 1e-9,
            f"P0-02-{method} F & overall P identical between raw and summary",
            f"F_raw={a_raw['values']['F']:.6f}, F_sum={a_sum['values']['F']:.6f}",
        )
        c_raw = a_raw["comparisons"][0]  # A vs B
        c_sum = a_sum["comparisons"][0]  # A vs B
        check(
            abs(c_raw["stat"] - c_sum["stat"]) < 1e-9
            and abs(c_raw["df"] - 9.0) < 1e-9
            and abs(c_sum["df"] - 9.0) < 1e-9
            and abs(c_raw["adjustedPValue"] - c_sum["adjustedPValue"]) < 1e-9
            and c_raw["stars"] == c_sum["stars"],
            f"P0-02-{method} A vs B stat/df/pAdj/stars identical within 1e-9",
            f"raw(t={c_raw['stat']:.5f}, df={c_raw['df']}, pAdj={c_raw['adjustedPValue']:.6f}, {c_raw['stars']}) vs "
            f"sum(t={c_sum['stat']:.5f}, df={c_sum['df']}, pAdj={c_sum['adjustedPValue']:.6f}, {c_sum['stars']})",
        )
        if method == "holm":
            check(
                abs(c_sum["stat"] - (-0.358969442)) < 1e-5
                and abs(c_sum["adjustedPValue"] - 0.727895) < 1e-5
                and c_sum["stars"] == "ns",
                "P0-02-holm exact counterexample values (t=-0.35897, df=9, pAdj=0.727895, ns)",
                f"t={c_sum['stat']:.5f}, pAdj={c_sum['adjustedPValue']:.6f}",
            )

    # Welch ANOVA stays distinct with Welch pairwise variance & finite Welch-Satterthwaite df
    a_welch = ws.call("prism.analysis.run", {"tableId": t_sum["tableId"], "test": "welch_anova", "params": {"multipleComparison": "holm"}}, [])["analysis"]
    c_w0 = a_welch["comparisons"][0]
    check(
        c_w0["df"] is not None and abs(c_w0["df"] - 6.0) < 1e-6 and abs(c_w0["stat"] - (-4.38178046)) < 1e-4,
        "P0-02-welch keeps distinct Welch pairwise variance and populates Welch-Satterthwaite df",
        f"welch A vs B: t={c_w0['stat']:.5f}, df={c_w0['df']}",
    )


def test_p0_04_wb_no_housekeeping_target_isolation(tmp: Path) -> None:
    ws_dir = tmp / "ws_p0_04"
    ws_dir.mkdir()
    ws = Workspace(ws_dir)
    rows = [
        {"rowId": "row-T1", "mode": "wb", "group": "Ctrl", "proteinName": "ProteinT", "blotId": "Blot-1",
         "primaryMetric": "peakAUC", "primaryValue": 100.0, "unit": "AU", "channel": "gray", "included": True, "method": "profile_peak"},
        {"rowId": "row-U1", "mode": "wb", "group": "Ctrl", "proteinName": "ProteinU", "blotId": "Blot-1",
         "primaryMetric": "peakAUC", "primaryValue": 900.0, "unit": "AU", "channel": "gray", "included": True, "method": "profile_peak"},
    ]
    res_t = ws.call("prism.table.import_image", {"mode": "wb", "metric": "peakAUC", "rowIds": ["row-T1"], "tableKind": "column", "replaceExisting": True}, rows)
    res_u = ws.call("prism.table.import_image", {"mode": "wb", "metric": "peakAUC", "rowIds": ["row-U1"], "tableKind": "column", "replaceExisting": True}, rows)
    tid_t = res_t["table"]["tableId"]
    tid_u = res_u["table"]["tableId"]
    check(
        tid_t != tid_u and len(ws.state["tables"]) == 2,
        "P0-04-a ProteinT and ProteinU in no-housekeeping WB mode produce TWO distinct tables",
        f"tid_t={tid_t}, tid_u={tid_u}, count={len(ws.state['tables'])}",
    )
    g_t = ws.call("prism.graph.render", {"tableId": tid_t}, rows)["graph"]["graphId"]
    g_u = ws.call("prism.graph.render", {"tableId": tid_u}, rows)["graph"]["graphId"]
    check(g_t != g_u, "P0-04-b ProteinT and ProteinU produce TWO distinct graphs", f"g_t={g_t}, g_u={g_u}")

    # Update ProteinU to 950 and re-sync with replaceExisting=True -> ProteinU updates in place, ProteinT stays 100!
    rows[1]["primaryValue"] = 950.0
    res_u2 = ws.call("prism.table.import_image", {"mode": "wb", "metric": "peakAUC", "rowIds": ["row-U1"], "tableKind": "column", "replaceExisting": True}, rows)
    t_after = next(t for t in ws.state["tables"] if t["tableId"] == tid_t)
    u_after = next(t for t in ws.state["tables"] if t["tableId"] == tid_u)
    t_val = list(t_after["layout"]["cells"][t_after["columns"][0][0]].values())[0]["value"]
    u_val = list(u_after["layout"]["cells"][u_after["columns"][0][0]].values())[0]["value"]
    check(
        res_u2["table"]["tableId"] == tid_u and len(ws.state["tables"]) == 2 and t_val == 100.0 and u_val == 950.0,
        "P0-04-c updating ProteinU (900->950) reuses U table and leaves ProteinT (100) untouched",
        f"t_val={t_val}, u_val={u_val}, tables={len(ws.state['tables'])}",
    )


def test_p0_05_cck8_invalid_denominator_and_baseline_guards(tmp: Path) -> None:
    # Counterexample 1: Blank=1, Control=[1,1] (net=0), Treatment=[1.4,1.6]
    p1 = tmp / "cck8_zero_ctrl_24h.xlsx"
    write_xlsx_sheets(p1, {"Plate1": make_plate96_sheet(1.0, {1: [1.0, 1.0], 2: [1.4, 1.6]})})
    proj = tmp / "proj_p0_05"
    proj.mkdir()
    rt = MacRuntime()
    try:
        rt.project_open(proj)
        rt.data_import_files({"paths": [str(p1)], "addToCck8": True})
        groups_c1 = [
            {"id": "blank", "name": "Blank", "role": "blank", "color": "#94A3B8", "dose": None},
            {"id": "ctrl", "name": "Control", "role": "control", "color": "#475569", "dose": 0.0},
            {"id": "grp-1", "name": "Treat", "role": "treatment", "color": "#2563EB", "dose": 10.0},
        ]
        wells_c1 = {"A1": "blank", "A2": "blank", "B1": "ctrl", "B2": "ctrl", "C1": "grp-1", "C2": "grp-1"}
        r1 = rt.cck8_update({"mode": "viability", "metric": "viability_pct", "groups": groups_c1, "sharedWells": wells_c1})["computed"]
        cell_t = r1["matrix"]["grp-1"]["24h"]
        check(
            r1["ready"] is False
            and len(r1["blockingWarnings"]) >= 1
            and cell_t["mean"] is None
            and cell_t["values"] == [],
            "P0-05-a zero net control blocks viability (ready=False, mean=None, never fabricates 0.0)",
            f"ready={r1['ready']}, blockers={r1['blockingWarnings']}, cell={cell_t}",
        )
        blocked_send_1 = False
        try:
            rt.cck8_send_to_prism({})
        except RuntimeErrorResponse:
            blocked_send_1 = True
        check(blocked_send_1, "P0-05-b cck8_send_to_prism rejects zero-denominator viability")

        # Counterexample 2: No control group at all (only treatment groups)
        p2 = tmp / "cck8_no_ctrl_24h.xlsx"
        write_xlsx_sheets(p2, {"Plate1": make_plate96_sheet(1.0, {1: [2.0, 2.2], 2: [1.4, 1.6]})})
        rt.cck8_update({"resetAll": True})
        rt.data_import_files({"paths": [str(p2)], "addToCck8": True})
        groups_c2 = [
            {"id": "blank", "name": "Blank", "role": "blank", "color": "#94A3B8", "dose": None},
            {"id": "grp-1", "name": "DrugA", "role": "treatment", "color": "#2563EB", "dose": 1.0},
            {"id": "grp-2", "name": "DrugB", "role": "treatment", "color": "#0D9488", "dose": 10.0},
        ]
        wells_c2 = {"A1": "blank", "A2": "blank", "B1": "grp-1", "B2": "grp-1", "C1": "grp-2", "C2": "grp-2"}
        r2 = rt.cck8_update({"mode": "viability", "metric": "viability_pct", "groups": groups_c2, "sharedWells": wells_c2})["computed"]
        check(
            r2["ready"] is False
            and r2["controlGroupId"] is None
            and r2["matrix"]["grp-1"]["24h"]["mean"] is None
            and len(r2["blockingWarnings"]) >= 1,
            "P0-05-c missing control group is NOT silently promoted from grp-1 and sets ready=False",
            f"ready={r2['ready']}, ctrl={r2['controlGroupId']}, blockers={r2['blockingWarnings']}",
        )
        blocked_send_2 = False
        try:
            rt.cck8_send_to_prism({})
        except RuntimeErrorResponse:
            blocked_send_2 = True
        check(blocked_send_2, "P0-05-d cck8_send_to_prism rejects missing-control viability")

        # Counterexample 3: fold_0h with 24h & 48h plates where grp-2 is absent on 24h baseline
        p24 = tmp / "cck8_fold_24h.xlsx"
        p48 = tmp / "cck8_fold_48h.xlsx"
        write_xlsx_sheets(p24, {"Plate": make_plate96_sheet(0.1, {1: [0.5, 0.52]})})  # row C empty on 24h!
        write_xlsx_sheets(p48, {"Plate": make_plate96_sheet(0.1, {1: [1.0, 1.04], 2: [0.8, 0.84]})})
        rt.cck8_update({"resetAll": True})
        rt.data_import_files({"paths": [str(p24), str(p48)], "addToCck8": True})
        r3 = rt.cck8_update({
            "mode": "proliferation", "metric": "fold_0h",
            "groups": groups_c1,
            "sharedWells": {"A1": "blank", "A2": "blank", "B1": "ctrl", "B2": "ctrl", "C1": "grp-1", "C2": "grp-1"},
        })["computed"]
        grp1_48 = r3["matrix"]["grp-1"]["48h"]
        check(
            r3["baselineTimepoint"] == "24h"
            and grp1_48["mean"] is None
            and grp1_48["values"] == []
            and any("24h" in w for w in r3["warnings"]),
            "P0-05-e fold_0h records explicit baselineTimepoint='24h' and marks missing-baseline group as None (NOT 0.0)",
            f"base={r3['baselineTimepoint']}, grp1_48={grp1_48}, warnings={r3['warnings']}",
        )
    finally:
        rt.close()


def test_p0_06_ic50_flat_reject_and_timepoint_stratification(tmp: Path) -> None:
    # 1. Flat constant response Y=[80]*8 MUST be rejected (ok=False, ic50=None, r2=None)
    flat_fit = _fit_4pl_scipy([1, 1, 10, 10, 100, 100, 1000, 1000], [80.0] * 8)
    check(
        flat_fit["ok"] is False
        and flat_fit["reason"] == "flat_response"
        and flat_fit["ic50"] is None
        and flat_fit["r2"] is None
        and flat_fit["rSquared"] is None,
        "P0-06-a flat constant response rejected (ok=False, ic50=None, r2=None)",
        str(flat_fit),
    )

    # 2. Two plates 24h ([90,80,70,50]%) and 48h ([50,40,30,10]%) MUST NOT be pooled into 8-point mashed array!
    p24 = tmp / "ic50_24h.xlsx"
    p48 = tmp / "ic50_48h.xlsx"
    # Blank=0, Control=1.0; doses 1,10,100,1000 on rows C,D,E,F
    write_xlsx_sheets(p24, {"24h": make_plate96_sheet(0.0, {1: [1.0], 2: [0.90], 3: [0.80], 4: [0.70], 5: [0.50]})})
    write_xlsx_sheets(p48, {"48h": make_plate96_sheet(0.0, {1: [1.0], 2: [0.50], 3: [0.40], 4: [0.30], 5: [0.10]})})

    proj = tmp / "proj_p0_06"
    proj.mkdir()
    rt = MacRuntime()
    try:
        rt.project_open(proj)
        rt.data_import_files({"paths": [str(p24), str(p48)], "addToCck8": True})
        ic_groups = [
            {"id": "blank", "name": "Blank", "role": "blank", "color": "#94A3B8", "dose": None},
            {"id": "ctrl", "name": "Control", "role": "control", "color": "#475569", "dose": 0.0},
            {"id": "d1", "name": "1 uM", "role": "treatment", "color": "#2563EB", "dose": 1.0},
            {"id": "d10", "name": "10 uM", "role": "treatment", "color": "#0D9488", "dose": 10.0},
            {"id": "d100", "name": "100 uM", "role": "treatment", "color": "#D97706", "dose": 100.0},
            {"id": "d1000", "name": "1000 uM", "role": "treatment", "color": "#E11D48", "dose": 1000.0},
        ]
        ic_wells = {"A1": "blank", "B1": "ctrl", "C1": "d1", "D1": "d10", "E1": "d100", "F1": "d1000"}
        res_24 = rt.cck8_update({"mode": "ic50", "metric": "viability_pct", "groups": ic_groups, "sharedWells": ic_wells, "ic50Timepoint": "24h"})
        comp_24 = res_24["computed"]
        payload_24 = build_cck8_prism_payload(res_24["session"], comp_24)
        check(
            comp_24["availableTimepoints"] == ["24h", "48h"]
            and comp_24["ic50Timepoint"] == "24h"
            and len(payload_24["xValues"]) == 4
            and payload_24["ySeries"][0]["values"] == [90.0, 80.0, 70.0, 50.0]
            and "24h" in payload_24["name"],
            "P0-06-b multi-timepoint IC50 stratifies to selected 24h plate (4 points, never mashed 8 points)",
            f"tp={comp_24['ic50Timepoint']}, y={payload_24['ySeries'][0]['values']}, name={payload_24['name']}",
        )
        res_48 = rt.cck8_update({"ic50Timepoint": "48h"})
        comp_48 = res_48["computed"]
        payload_48 = build_cck8_prism_payload(res_48["session"], comp_48)
        check(
            comp_48["ic50Timepoint"] == "48h"
            and len(payload_48["xValues"]) == 4
            and payload_48["ySeries"][0]["values"] == [50.0, 40.0, 30.0, 10.0]
            and "48h" in payload_48["name"],
            "P0-06-c switching ic50Timepoint='48h' exports only 48h plate (4 points)",
            f"tp={comp_48['ic50Timepoint']}, y={payload_48['ySeries'][0]['values']}",
        )
    finally:
        rt.close()


def test_p0_07_transaction_intent_id_ab_ba_ab_and_cb(tmp: Path) -> None:
    proj = tmp / "proj_p0_07"
    proj.mkdir()
    sample = proj / "sample.txt"
    sample.write_bytes(b"A")

    rt = MacRuntime()
    try:
        rt.project_open(proj)
        # Register baseline fingerprint for sample.txt
        rt.file_bytes["sample.txt"] = b"A"
        rt.file_fingerprints["sample.txt"] = "sha256:" + __import__("hashlib").sha256(b"A").hexdigest()

        keys = []
        intents = []
        sequence = [b"B", b"A", b"B", b"C", b"B"]
        for step_idx, target_bytes in enumerate(sequence):
            rt.drafts["sample.txt"] = target_bytes
            conf = rt.confirm_version()
            intents.append(conf["confirmIntentId"])
            committed = rt.commit_originals()
            keys.append(committed["idempotencyKey"])
            on_disk = sample.read_bytes()
            check(
                on_disk == target_bytes and rt.save_stage == "clean" and not rt.drafts,
                f"P0-07 step {step_idx + 1} (-> {target_bytes.decode()}) persisted exact bytes on disk",
                f"disk={on_disk!r}, key={committed['idempotencyKey'][:20]}",
            )

        check(
            len(set(intents)) == len(sequence) and len(set(keys)) == len(sequence),
            "P0-07-all independent A->B->A->B->C->B confirmations mint DISTINCT confirmIntentId and idempotencyKey (zero stale replay or conflict)",
            f"unique_intents={len(set(intents))}/{len(sequence)}, unique_keys={len(set(keys))}/{len(sequence)}",
        )
    finally:
        rt.close()


def test_p1_09_figure_legend_sem_sd_ci_none_and_alpha(tmp: Path) -> None:
    ws_dir = tmp / "ws_p1_09"
    ws_dir.mkdir()
    ws = Workspace(ws_dir)
    t = ws.call("prism.table.create", {"kind": "column", "name": "LegendTest", "groups": [{"name": "A"}, {"name": "B"}]}, [])["table"]
    c0, c1 = t["columns"][0][0], t["columns"][1][0]
    edits = [
        {"row": 1, "columnId": c0, "value": 1.0}, {"row": 2, "columnId": c0, "value": 3.0}, {"row": 3, "columnId": c0, "value": 5.0},
        {"row": 1, "columnId": c1, "value": 4.0}, {"row": 2, "columnId": c1, "value": 6.0}, {"row": 3, "columnId": c1, "value": 8.0},
    ]
    ws.call("prism.table.edit", {"tableId": t["tableId"], "edits": edits}, [])
    a = ws.call("prism.analysis.run", {"tableId": t["tableId"], "test": "ttest_independent", "params": {"alpha": 0.05}}, [])["analysis"]

    # 1. SEM: A mean=3, sd=2, n=3 -> SEM = 2/sqrt(3) = 1.1547 -> 1.15!
    rep_sem = format_methods_and_legend(a, table=t, graph={"style": {"errorBars": "sem"}})
    check(
        "3.00 ± 1.15" in rep_sem["en"]["legend"]
        and "6.00 ± 1.15" in rep_sem["en"]["legend"]
        and "3.00 ± 2.00" not in rep_sem["en"]["legend"]
        and "3.00 ± 1.15" in rep_sem["zh"]["legend"]
        and "Mean ± SEM" in rep_sem["zh"]["legend"],
        "P1-09-a errorBars='sem' prints exact SEM (3.00 ± 1.15, 6.00 ± 1.15), NOT SD (± 2.00)",
        rep_sem["zh"]["legend"],
    )

    # 2. None: prints mean only without ±
    rep_none = format_methods_and_legend(a, table=t, graph={"style": {"errorBars": "none"}})
    check(
        "A: 3.00; B: 6.00" in rep_none["en"]["legend"] and "±" not in rep_none["en"]["legend"],
        "P1-09-b errorBars='none' prints mean only without ±",
        rep_none["en"]["legend"],
    )

    # 3. CI95: prints 95% CI interval
    rep_ci = format_methods_and_legend(a, table=t, graph={"style": {"errorBars": "ci95"}})
    check(
        "95% CI:" in rep_ci["en"]["legend"] and "95% CI:" in rep_ci["zh"]["legend"],
        "P1-09-c errorBars='ci95' prints exact 95% CI interval",
        rep_ci["en"]["legend"],
    )

    # 4. Custom alpha=0.01: does NOT hardcode *P < 0.05!
    a_01 = ws.call("prism.analysis.run", {"tableId": t["tableId"], "test": "ttest_independent", "params": {"alpha": 0.01}}, [])["analysis"]
    rep_01 = format_methods_and_legend(a_01, table=t, graph={"style": {"errorBars": "sd"}})
    check(
        "*P < 0.05" not in rep_01["en"]["methods"]
        and "*P < 0.05" not in rep_01["en"]["legend"]
        and "**P < 0.01" in rep_01["en"]["legend"]
        and "P ≥ 0.01" in rep_01["en"]["legend"],
        "P1-09-d custom alpha=0.01 formats significance thresholds dynamically without hardcoded *P < 0.05",
        rep_01["en"]["legend"],
    )

    # 5. n=1 group prints — instead of 0.00
    a_n1 = dict(a, groupSummaries=[{"groupId": c0, "name": "Solo", "n": 1, "mean": 4.2, "sd": None, "sem": None}])
    rep_n1 = format_methods_and_legend(a_n1, table=t, graph={"style": {"errorBars": "sem"}})
    check(
        "Solo: 4.20 ± —" in rep_n1["en"]["legend"] and "± 0.00" not in rep_n1["en"]["legend"],
        "P1-09-e n=1 group prints '± —' instead of fabricating 0.00",
        rep_n1["en"]["legend"],
    )


def test_p2_01_hub_stats_accurate_counts(tmp: Path) -> None:
    proj = tmp / "proj_p2_01"
    proj.mkdir()
    rt = MacRuntime()
    try:
        rt.project_open(proj)
        # Stub 4 measurement rows (1 per mode) and 2 empty placeholder WB slots
        rt._measurement_rows = lambda: [
            {"rowId": "r1", "mode": "wb"},
            {"rowId": "r2", "mode": "wound"},
            {"rowId": "r3", "mode": "transwell"},
            {"rowId": "r4", "mode": "if_ihc"},
        ]
        rt.wb_notebook_state = {
            "blots": [
                {
                    "id": "blot-1",
                    "name": "Blot-1",
                    "strips": [
                        {"slotId": "s1", "role": "target", "path": "", "imagePath": ""},
                        {"slotId": "s2", "role": "internal", "path": None},
                    ],
                }
            ]
        }
        stats = rt._hub_stats()
        check(
            stats["wbRecords"] == 1
            and stats["woundRecords"] == 1
            and stats["transwellRecords"] == 1
            and stats["ifIhcRecords"] == 1
            and stats["wbStrips"] == 0,
            "P2-01-a _hub_stats returns exact counts 1,1,1,1 across 4 modes and wbStrips==0 for empty slots",
            str(stats),
        )
        # Add 1 strip with a real loaded path -> wbStrips becomes 1
        rt.wb_notebook_state["blots"][0]["strips"][0]["path"] = "images/strip1.png"
        stats2 = rt._hub_stats()
        check(stats2["wbStrips"] == 1, "P2-01-b loaded WB strip increments wbStrips to 1", str(stats2))
    finally:
        rt.close()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="v083-audit-p0-") as td:
        tmp = Path(td).resolve()
        test_p0_01_missing_value_row_preservation(tmp)
        test_p0_02_summary_anova_posthoc_parity(tmp)
        test_p0_04_wb_no_housekeeping_target_isolation(tmp)
        test_p0_05_cck8_invalid_denominator_and_baseline_guards(tmp)
        test_p0_06_ic50_flat_reject_and_timepoint_stratification(tmp)
        test_p0_07_transaction_intent_id_ab_ba_ab_and_cb(tmp)
        test_p1_09_figure_legend_sem_sd_ci_none_and_alpha(tmp)
        test_p2_01_hub_stats_accurate_counts(tmp)

    print(json.dumps({
        "task": "V0.8.3-AUDIT-P0-CLEARANCE",
        "pass": True,
        "checkCount": len(CHECKS),
        "checks": CHECKS,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
