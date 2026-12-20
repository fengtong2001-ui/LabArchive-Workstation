#!/usr/bin/env python3
"""DEMO-02 headless integration test suite (S2 + S4 citations + office config switch).

Pure Python 3.9 standard library plus existing workbench modules and the isolated
ImageJ headless assets already present under 构建/imagej/.  No GUI/Office/WPS/
EndNote/Zotero launch, no network, no downloads/installs, no user data access.
Run from repository root:
  python3 tests/demo02/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import math
import os
import platform
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from adapters.wps_config import WpsConfigAdapter  # noqa: E402
from demo.s2 import (BIBTEX_TEXT, GROUP_COLUMNS, HEADERS, OfficeSwitchWorkspace,  # noqa: E402
                     PROFILE_IDS, RIS_TEXT, S2Workflow, S4CitationWorkflow, SHEET_NAME,
                     synthetic_wb_specs)
from editors.references import unverified_external_report  # noqa: E402
from editors.slides import SlidesSession  # noqa: E402
from hosts.fileio import CONTRACT_VERSION, GLOBAL_ORIGINAL_WRITE_ENABLED  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
WORKDIR = None
REF_FIXTURES = [
    "docs/workstation/evidence/REF-01/REF-01-build-01/baselines/S2-supplement-baseline-v1.md",
    "docs/workstation/evidence/REF-01/REF-01-build-01/fixtures/S2/roi-defs-v1.json",
    "docs/workstation/evidence/REF-01/REF-01-build-01/fixtures/S2/images/band-01.png",
    "docs/workstation/evidence/REF-01/REF-01-build-01/fixtures/S2/images/band-02.png",
    "docs/workstation/evidence/REF-01/REF-01-build-01/fixtures/S2/distractor/band-01.png",
    "docs/workstation/evidence/REF-01/REF-01-build-01/fixtures/S2/S2-measurements.xlsx",
    "docs/workstation/evidence/REF-01/REF-01-build-01/fixtures/S2/S2-measurements-expected.xlsx",
]
HELPER_ASSETS = [
    "构建/imagej/jre-21/Contents/Home/bin/java",
    "构建/imagej/ij-1.54p.jar",
    "构建/imagej/helper/ImageJHelper.class",
    "adapters/imagej/helper/ImageJHelper.java",
]


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>")
    if len(text) > 1400:
        text = text[:1400] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:300]) if detail else ""))
    return bool(ok)


def close(a, b, tol_a=1e-10, tol_r=1e-8):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol_a + tol_r * abs(float(b))


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def prestate():
    return json.loads((ROOT / "docs/workstation/evidence/DEMO-02/DEMO-02-build-01/00-pre-state.json")
                      .read_text(encoding="utf-8"))


def ast_imports(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=str(path))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = ("." * node.level) + (node.module or "")
            out.append(mod)
    return out


def _col_name(n):
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _sample_sizes_normalized(sample_sizes):
    if isinstance(sample_sizes, dict):
        vals = list(sample_sizes.values())
    elif isinstance(sample_sizes, list):
        vals = sample_sizes
    else:
        vals = []
    out = []
    for item in vals:
        if isinstance(item, dict):
            out.append(item.get("n", item.get("count")))
        else:
            out.append(item)
    return out


FROZEN_STABLE_KEYS = ("sourceVersion", "bindingVersion", "pngSha256",
                      "analysisSummary", "graphData", "frame")


def frozen_current(wf):
    loc = wf.slides.locate_chart(wf.frozen_chart_id)
    return {k: copy.deepcopy(loc.get(k)) for k in FROZEN_STABLE_KEYS}


def frozen_is_initial(wf):
    cur = frozen_current(wf)
    init = wf.frozen_initial_snapshot or {}
    if not init:
        return False
    return all(cur.get(k) == init.get(k) for k in FROZEN_STABLE_KEYS if k in init)


def slides_row_digest(wf):
    loc = wf.slides.locate_chart(wf.dynamic_chart_id)
    return {
        "bindingVersion": loc.get("bindingVersion"),
        "sourceVersion": loc.get("sourceVersion"),
        "pngSha256": loc.get("pngSha256"),
        "stale": loc.get("stale"),
        "analysisSummary": copy.deepcopy(loc.get("analysisSummary")),
        "slideOrder": [s["slideId"] for s in wf.slides.thumbnails()],
        "summaryText": wf._summary_text(),
    }


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version_and_global_original_write_gate",
          CONTRACT_VERSION == "1.0.0" and GLOBAL_ORIGINAL_WRITE_ENABLED is False,
          {"contractVersion": CONTRACT_VERSION,
           "globalOriginalWriteEnabled": GLOBAL_ORIGINAL_WRITE_ENABLED})
    ev = ROOT / "docs/workstation/evidence/PACT-01/PACT-01-build-01/01-contract-overview.txt"
    expected = {}
    for line in ev.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and len(parts[0]) == 64:
            expected[parts[2].strip()] = parts[0]
    diffs = []
    for base in ("contracts", "tests/contracts"):
        for p in sorted((ROOT / base).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                rel = str(p.relative_to(ROOT))
                if expected.get(rel) != sha_file(p):
                    diffs.append(rel)
    check("B02_frozen_contracts_unchanged_56_files", len(expected) == 56 and not diffs,
          {"compared": len(expected), "diffs": diffs})
    pre = prestate()
    # EXT-G04 transparent guard sync: per this prestate intersection, the slides files
    # and guard runners changed by EXT-G04 must actually differ; their hashes are
    # refreshed in-memory only so the existing generic protected scan ignores exactly
    # these authoritative EXT-G04 files while all other prestate files stay unchanged.
    ext_g04_scope = {
        "editors/slides/README.md",
        "editors/slides/session.py",
    }
    ext_g04_changed = []
    _g04_hashes = pre.get("protectedTreeHashes", {})
    for _rel in sorted(ext_g04_scope):
        _h = _g04_hashes.get(_rel)
        _p = ROOT / _rel
        _cur = hashlib.sha256(_p.read_bytes()).hexdigest() if _p.is_file() else None
        _differs = _cur is None or _cur != _h
        if _differs:
            ext_g04_changed.append(_rel)
            _g04_hashes[_rel] = _cur
    ext_g04_ok = sorted(ext_g04_changed) == sorted(ext_g04_scope)
    assert ext_g04_ok, ("EXT-G04 authorized guard scope mismatch", ext_g04_scope, ext_g04_changed)
    # EXT-A04 is authorized to change only these A04 grid extension paths.
    ext_a04_scope = {
        "editors/grid/README.md", "editors/grid/editor.py", "editors/grid/workbook.py",
        "tools/document/run_document_tests.py", "tools/slides/run_slides_tests.py",
        "tools/image/run_image_tests.py", "tools/wps/run_wps_tests.py",
        "tools/references/run_references_tests.py", "tools/plots/run_plots_tests.py",
        "tools/events/run_events_tests.py", "tools/statistics/run_statistics_tests.py",
        "tools/vector/run_vector_tests.py", "tools/demo01/run_demo01_tests.py",
        "tools/demo02/run_demo02_tests.py", "tools/demo03/run_demo03_tests.py",
        "tools/migrate/run_migrate_tests.py",
    }
    ext_a04_required = {
        "editors/grid/README.md", "editors/grid/editor.py", "editors/grid/workbook.py",
    }
    # FIX-GUARD-01 fix_guard_scope = this prestate's intersection with the 17 authorized guard-sync runners.
    fix_guard_scope = {
        "tools/demo01/run_demo01_tests.py",
        "tools/document/run_document_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/image/run_image_tests.py",
        "tools/prism/run_prism_tests.py",
        "tools/references/run_references_tests.py",
        "tools/slides/run_slides_tests.py",
        "tools/wps/run_wps_tests.py",
    }
    fix_guard_changed = []
    for fg_rel in sorted(fix_guard_scope):
        gp = ROOT / fg_rel
        pre_hash = pre.get("protectedTreeHashes", {}).get(fg_rel)
        if not gp.exists() or sha_file(gp) != pre_hash:
            fix_guard_changed.append(fg_rel)
    # EXT-C04 authorized existing editors/prism scope = this prestate intersection;
    # these files must actually change and all other protected files stay identical.
    ext_c04_scope = {
        "editors/prism/README.md",
        "editors/prism/__init__.py",
        "editors/prism/session.py",
    }
    ext_c04_changed = []
    for ec_rel in sorted(ext_c04_scope):
        ep = ROOT / ec_rel
        pre_hash = pre.get("protectedTreeHashes", {}).get(ec_rel)
        if not ep.exists() or sha_file(ep) != pre_hash:
            ext_c04_changed.append(ec_rel)
    changed = []
    ext_a04_changed = []
    # EXT-F04 authorized existing document scope = this prestate intersection;
    # these files must actually change and all other protected files stay identical.
    ext_f04_scope = {
        "editors/document/README.md",
        "editors/document/session.py",
    }
    ext_f04_changed = []
    for rel, h in pre.get("protectedTreeHashes", {}).items():
        p = ROOT / rel
        differs = not p.exists() or sha_file(p) != h
        if rel in ext_a04_scope:
            if differs:
                ext_a04_changed.append(rel)
            continue
        if rel in fix_guard_scope:
            continue
        if rel in ext_c04_scope:
            continue
        if rel in ext_f04_scope:
            if differs:
                ext_f04_changed.append(rel)
            continue
        if differs:
            changed.append(rel)
    check("B03_prestate_protected_files_unchanged",
          pre.get("protectedTreeFileCount") == len(pre.get("protectedTreeHashes", {}))
          and pre.get("protectedTreeFileCount", 0) > 1200 and not changed
          and ext_a04_required.issubset(set(ext_a04_changed))
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope),
          {"protectedFiles": pre.get("protectedTreeFileCount"), "changedCount": len(changed),
           "changedSample": changed[:10],
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed)})
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    check("B04_reference_fixtures_unchanged",
          len(pre.get("referenceHashes", {})) == len(REF_FIXTURES) and not ref_diffs,
          {"compared": len(pre.get("referenceHashes", {})), "diffs": ref_diffs})
    check("B05_boundary_reports_initial_state",
          pre.get("contractsFrozenCheck", {}).get("diff") == []
          and set(pre.get("existenceBefore", {}).keys()) >= {"demo/s2", "tests/demo02",
                                                               "tools/demo02"},
          {"capturedAt": pre.get("capturedAt"),
           "existenceBefore": pre.get("existenceBefore"),
           "contractsFrozen": pre.get("contractsFrozenCheck")})

    allowed_stdlib = {
        "__future__", "argparse", "ast", "copy", "hashlib", "json", "math", "os",
        "pathlib", "platform", "re", "sys", "time", "typing",
    }
    allowed_firstparty = {
        "adapters.imagej", "adapters.image_formats", "adapters.wps_config", "editors.grid",
        "editors.image", "editors.prism", "editors.slides", "editors.document",
        "editors.references", "shell", "shell.errors", "core.project", "workers.stats",
        "demo.s2",
    }
    bad_imports = []
    demo_files = sorted((ROOT / "demo/s2").glob("*.py"))
    for fp in demo_files:
        for mod in ast_imports(fp):
            if mod.startswith("."):
                continue
            if mod in allowed_stdlib:
                continue
            if any(mod == p or mod.startswith(p + ".")
                   or (p.startswith(mod + ".") and mod not in ("shell", "adapters", "editors"))
                   for p in allowed_firstparty):
                continue
            bad_imports.append((fp.name, mod))
    forbidden_tokens = [
        "openpyxl", "python-docx", "python-pptx", "tkinter", "PyQt", "PySide",
        "selenium", "playwright", "requests", "sqlite3", "urllib", "socket",
        "subprocess", "os.system", "Popen", "/Applications/", "EndNote.app",
        "Zotero.app", "ImageJ.app", "soffice", "powerpnt", "zotero.sqlite",
        "oracle",
    ]
    bad_tokens = []
    for fp in demo_files:
        text = fp.read_text(encoding="utf-8")
        for tok in forbidden_tokens:
            if tok in text:
                bad_tokens.append((fp.name, tok))
    wrapper = ROOT / "tests/demo02/run_tests.py"
    wrapper_imports = ast_imports(wrapper)
    wrapper_bad = [m for m in wrapper_imports
                   if m not in ("__future__", "os", "subprocess", "sys", "pathlib")]
    no_legacy_imports = not any(
        mod.startswith(("demo.s1", "tests", "tools", "mac", "qa", "win", "experiments"))
        for fp in demo_files for mod in ast_imports(fp) if not mod.startswith("."))
    check("B06_static_demo_s2_imports_and_forbidden_tokens_clean",
          not bad_imports and not bad_tokens and not wrapper_bad
          and len(demo_files) >= 6 and no_legacy_imports,
          {"demoFiles": [f.name for f in demo_files], "badImports": bad_imports,
           "badTokens": bad_tokens, "wrapperImports": wrapper_imports,
           "wrapperBad": wrapper_bad, "noLegacyImports": no_legacy_imports})
    helper_source = (ROOT / "adapters/imagej/helper/ImageJHelper.java").read_text(encoding="utf-8")
    banned_helper = ["IJ.run(", "RoiManager", "WindowManager", "GenericDialog",
                     "javax.swing", "java.awt.Robot"]
    hits = [tok for tok in banned_helper if tok in helper_source]
    missing_assets = [rel for rel in HELPER_ASSETS if not (ROOT / rel).exists()]
    check("B07_imagej_helper_assets_present_and_no_gui_macro_apis",
          not missing_assets and not hits,
          {"assets": {rel: (ROOT / rel).exists() for rel in HELPER_ASSETS},
           "bannedApiHits": hits,
           "note": "helper assets are isolated under 构建/imagej (gitignored, not committed)"})
    bad = {"ok": False, "contractVersion": "1.0.0", "error": {
        "code": "fingerprint_mismatch", "message": "synthetic", "scope": {"summary": "s",
        "reason": "source_identity_mismatch"}, "recoverable": True,
        "actions": ["reselect"], "traceId": "s2-source-0001", "reason": "source_identity_mismatch",
        "details": {"reason": "source_identity_mismatch"}}}
    check("B08_pact_error_response_schema_for_source_mismatch",
          vdef(schema, "ErrorResponse", bad) == [],
          {"validated": True, "code": bad["error"]["code"]})
    check("B09_standalone_suite_files_exist",
          (ROOT / "tests/demo02/run_tests.py").is_file()
          and (ROOT / "tools/demo02/run_demo02_tests.py").is_file()
          and (ROOT / "demo/s2/README.md").is_file(),
          {"testsEntry": "tests/demo02/run_tests.py",
           "suite": "tools/demo02/run_demo02_tests.py",
           "readme": "demo/s2/README.md"})


# =========================================================================
# S2: image -> same table -> Prism -> slides + source identity guard
# =========================================================================
def run_s2(schema, workdir):
    wf = None
    extra = {}
    try:
        wf = S2Workflow(workdir / "s2", profile="imagej-classic")
        specs = synthetic_wb_specs()
        b1 = wf.image_sessions["band-01"]
        b2 = wf.image_sessions["band-02"]
        header_row = {h: wf.grid.cell_value("%s1" % _col_name(i + 1), SHEET_NAME)
                      for i, h in enumerate(HEADERS)}
        fixture_hashes = {k: v["sha256"] for k, v in wf.fixtures.items()}
        check("S2_01_synthetic_wb_pngs_imagej_helper_headless_and_sheet_headers",
              bool(wf.engine_start.get("ok"))
              and (wf.engine_info or {}).get("headless") is True
              and str((wf.engine_info or {}).get("imagejVersion", "")).startswith("1.54p")
              and len(fixture_hashes) == 3
              and fixture_hashes["band-01"] != fixture_hashes["band-02"]
              and fixture_hashes["band-01"] != fixture_hashes["decoy"]
              and b1.image_id == "img-band-01-v1" and b2.image_id == "img-band-02-v1"
              and b1.display_name == wf.decoy_session.display_name == "band-01.png"
              and b1.raw_pixel_hash() != wf.decoy_session.raw_pixel_hash()
              and close(wf.decoy_baseline.get("mean"), 50.0)
              and close(wf.decoy_baseline.get("areaUm2"), 48.0)
              and header_row == {h: h for h in HEADERS}
              and wf.grid.workbook.sheet_order == [SHEET_NAME]
              and [s["slideId"] for s in wf.slides.thumbnails()] == wf.slide_ids
              and len(wf.slide_ids) == 3,
              {"helper": {k: (wf.engine_info or {}).get(k) for k in
                          ("helperVersion", "imagejVersion", "javaVersion", "headless",
                           "javaAwtHeadless", "appleUiElement")},
               "fixtures": wf.fixtures,
               "decoyBaseline": {k: wf.decoy_baseline.get(k) for k in
                                 ("imageId", "imageFile", "imageVersion", "mean", "areaUm2",
                                  "areaPx", "rawPixelHash", "roiId", "rect")},
               "band01Hash": b1.raw_pixel_hash(), "decoyHash": wf.decoy_session.raw_pixel_hash(),
               "sheetOrder": wf.grid.workbook.sheet_order,
               "headers": list(header_row.values()),
               "slideIds": wf.slide_ids,
               "profile": wf.profile})

        r1 = wf.append_measurement("band-01", "roi-1", (2, 1, 4, 2))
        r2 = wf.append_measurement("band-02", "roi-2", (1, 1, 3, 2))
        rec1 = r1.get("record") or {}
        rec2 = r2.get("record") or {}
        rows = wf.sheet_rows()
        check("S2_02_measure_two_wb_bands_append_same_worksheet_with_provenance",
              r1.get("ok") and r1.get("appended") is True and r1.get("rowNumber") == 2
              and close(rec1.get("mean"), 200.0) and rec1.get("areaPx") == 8
              and close(rec1.get("areaUm2"), 48.0)
              and rec1.get("imageId") == "img-band-01-v1"
              and rec1.get("imageVersion") == "r1"
              and rec1.get("sourcePath") == "images/band-01.png"
              and rec1.get("calibrationLabel") == "2x3um"
              and rec1.get("rawPixelHash") == b1.raw_pixel_hash()
              and rec1.get("roiKind") == "rectangle" and rec1.get("rect") == [2, 1, 4, 2]
              and bool(rec1.get("resultsTable"))
              and r2.get("ok") and r2.get("appended") is True and r2.get("rowNumber") == 3
              and close(rec2.get("mean"), 120.0) and rec2.get("areaPx") == 6
              and close(rec2.get("areaUm2"), 36.0)
              and rec2.get("imageId") == "img-band-02-v1"
              and rec2.get("sourcePath") == "images/band-02.png"
              and len(rows) == 2
              and close(rows[0]["均值"], 200.0) and close(rows[1]["均值"], 120.0)
              and rows[0]["图像版本ID"] == "img-band-01-v1"
              and rows[0]["ROI"] == "roi-1" and rows[1]["图像文件"] == "band-02.png"
              and wf.grid.workbook.sheet_order == [SHEET_NAME]
              and len(wf.append_log) == 2,
              {"row2": {"record": rec1, "gridRow": r1.get("gridRow")},
               "row3": {"record": rec2, "gridRow": r2.get("gridRow")},
               "sheetOrder": wf.grid.workbook.sheet_order,
               "prismDocVersion": wf.prism.document_version})
        extra["initialRows"] = {"row2": rec1, "row3": rec2}

        pres = wf.setup_presentation()
        st = wf.slides_state()
        charts = st["charts"]
        dyn0 = st["located"].get(wf.dynamic_chart_id, {})
        frz0 = st["located"].get(wf.frozen_chart_id, {})
        check("S2_03_presentation_paste_dynamic_and_frozen_charts_with_summary",
              pres.get("ok") and pres.get("ready") and len(wf.slide_ids) == 3
              and st["slideOrder"] == wf.slide_ids and len(charts) == 2
              and dyn0.get("ok") and frz0.get("ok")
              and dyn0.get("chartMode") == "dynamic" and dyn0.get("frozen") is False
              and frz0.get("chartMode") == "frozen" and frz0.get("frozen") is True
              and dyn0.get("sourceVersion") == frz0.get("sourceVersion")
              == pres.get("initialPayloadVersion")
              and dyn0.get("sourceTrace", {}).get("traceable") is True
              and frz0.get("sourceTrace", {}).get("traceable") is True
              and st["summaryText"] is not None
              and "band-01: n=1" in st["summaryText"] and "band-02: n=1" in st["summaryText"]
              and bool(wf.frozen_initial_snapshot)
              and frozen_is_initial(wf),
              {"presentationVersion": wf.slides.presentation_version,
               "slideOrder": st["slideOrder"],
               "thumbnails": st["thumbnails"],
               "dynamic": dyn0, "frozen": frz0,
               "summaryText": st["summaryText"],
               "frozenInitial": wf.frozen_initial_snapshot})

        dup_before_results = len(b1.results_public())
        grid_snap_before_dup = copy.deepcopy(wf.grid.snapshot())
        dup = wf.append_measurement("band-01", "roi-dup", (2, 1, 4, 2))
        grid_snap_after_dup = copy.deepcopy(wf.grid.snapshot())
        cross = wf.append_measurement("band-02", "roi-3", (2, 1, 4, 2))
        cross_rec = cross.get("record") or {}
        summary_after_cross = wf.group_summary()
        groups_after_cross = {g["imageKey"]: g for g in summary_after_cross["groups"]}
        check("S2_04_same_image_roi_dedup_and_cross_image_same_coords_not_deduped",
              dup.get("ok") and dup.get("appended") is False and dup.get("duplicate") is True
              and dup.get("rowNumber") == 2 and dup.get("rowCount") == 2
              and len(b1.results_public()) == dup_before_results
              and grid_snap_after_dup == grid_snap_before_dup
              and len(wf.duplicate_attempts) == 1
              and cross.get("ok") and cross.get("appended") is True
              and cross.get("rowNumber") == 4
              and close(cross_rec.get("mean"), 70.0)
              and cross_rec.get("areaPx") == 8 and close(cross_rec.get("areaUm2"), 48.0)
              and cross_rec.get("imageId") == "img-band-02-v1"
              and cross_rec.get("rect") == [2, 1, 4, 2]
              and len(wf.records) == 3 and len(wf.sheet_rows()) == 3
              and groups_after_cross["band-02"]["n"] == 2
              and groups_after_cross["band-02"]["values"] == [120.0, 70.0]
              and groups_after_cross["band-01"]["n"] == 1
              and groups_after_cross["band-01"]["sampleSd"] is None
              and frozen_is_initial(wf)
              and wf.last_slide_sync.get("refreshErrors") == [],
              {"duplicateAttempt": wf.duplicate_attempts,
               "crossImageRow": {"record": cross_rec, "gridRow": cross.get("gridRow")},
               "groups": summary_after_cross["groups"],
               "duplicateGridUnchanged": grid_snap_after_dup == grid_snap_before_dup,
               "prismAnalysis": summary_after_cross["prismAnalysis"],
               "slideSync": {k: wf.last_slide_sync.get(k) for k in
                             ("payloadVersion", "updatedCharts", "refreshErrors",
                              "summaryText")}})
        extra["crossImageRow"] = cross_rec

        shell_ready = wf.setup_shell()
        order0 = wf.shell.pane_order()
        subs0 = {k: p.subscriber_count() for k, p in wf.panes.items()}
        wf.shell.focus_pane("pImage", visible=True, reason="s2-close-prep")
        closed = wf.shell.dispatch_command("pane.close")
        order_closed = wf.shell.pane_order()
        focus_closed = wf.shell.focus_state()
        image_subs_after_close = wf.panes["image"].subscriber_count()
        b1_results_before = len(b1.results_public())
        r5 = wf.append_measurement("band-01", "roi-full-b1", (0, 0, 8, 4))
        rec5 = r5.get("record") or {}
        b1_results_after = len(b1.results_public())
        reopen = wf.shell.dispatch_command("pane.reopen")
        order_reopened = wf.shell.pane_order()
        focus_reopened = wf.shell.focus_state()
        if reopen.get("ok"):
            wf.pane_ids["image"] = reopen.get("paneId")
        check("S2_05_close_strip_pane_keep_sessions_and_continue_append",
              shell_ready.get("ok") and order0 == ["pImage", "pSheet", "pPrism", "pSlides"]
              and subs0 == {"image": 1, "sheet": 1, "prism": 1, "slides": 1}
              and closed.get("ok") and order_closed == ["pSheet", "pPrism", "pSlides"]
              and focus_closed.get("focusedPaneId") == "pSheet"
              and image_subs_after_close == 0
              and b1.image_version == "r1" and b1.raw_pixel_hash() == wf.sources["band-01"]["rawPixelHash"]
              and r5.get("ok") and r5.get("appended") is True and r5.get("rowNumber") == 5
              and close(rec5.get("mean"), 57.5) and rec5.get("areaPx") == 32
              and close(rec5.get("areaUm2"), 192.0)
              and rec5.get("imageId") == "img-band-01-v1"
              and rec5.get("rect") == [0, 0, 8, 4]
              and len(wf.sheet_rows()) == 4
              and b1_results_after == b1_results_before + 1
              and "rows=2" in wf.panes["image"].content()
              and reopen.get("ok") and len(order_reopened) == 4
              and order_reopened[:3] == ["pSheet", "pPrism", "pSlides"]
              and reopen.get("reopenedSessionId") == "s2-pane-image"
              and focus_reopened.get("focusedPaneId") == reopen.get("paneId")
              and focus_reopened.get("focusVisible") is True
              and wf.panes["image"].subscriber_count() == 1,
              {"initialOrder": order0, "initialSubscribers": subs0,
               "closed": {"ok": closed.get("ok"), "order": order_closed,
                          "remainingSubscribers": closed.get("remainingSubscribers"),
                          "focus": focus_closed},
               "appendWhileClosed": {"record": rec5, "gridRow": r5.get("gridRow"),
                                     "imageResults": [b1_results_before, b1_results_after]},
               "reopen": {"ok": reopen.get("ok"), "paneId": reopen.get("paneId"),
                          "reopenedSessionId": reopen.get("reopenedSessionId"),
                          "order": order_reopened, "focus": focus_reopened}}
              )
        extra["row5"] = rec5

        summary = wf.group_summary()
        g = {x["imageKey"]: x for x in summary["groups"]}
        exp_sd1 = math.sqrt(sum((x - 128.75) ** 2 for x in [200.0, 57.5]) / 1.0)
        exp_sd2 = math.sqrt(sum((x - 95.0) ** 2 for x in [120.0, 70.0]) / 1.0)
        analysis = summary["prismAnalysis"]
        ss = _sample_sizes_normalized(analysis.get("sampleSizes"))
        graph = wf.prism.graph_public()
        series_vals = {}
        for s in graph.get("series") or []:
            series_vals[s["seriesId"]] = [pt["value"] for pt in s.get("points") or []
                                          if pt.get("plotted")]
        row5_loc = wf.locate_measurement_row(5)
        row4_loc = wf.locate_measurement_row(4)
        group_b1 = wf.locate_group("band-01")
        group_b2 = wf.locate_group("band-02")
        trace5 = row5_loc.get("trace") or {}
        trace4 = row4_loc.get("trace") or {}
        check("S2_06_prism_grouped_summary_analysis_and_reverse_lookup",
              g["band-01"]["n"] == 2 and g["band-01"]["values"] == [200.0, 57.5]
              and close(g["band-01"]["mean"], 128.75)
              and close(g["band-01"]["sampleSd"], exp_sd1)
              and g["band-02"]["n"] == 2 and g["band-02"]["values"] == [120.0, 70.0]
              and close(g["band-02"]["mean"], 95.0)
              and close(g["band-02"]["sampleSd"], exp_sd2)
              and analysis.get("ok") is True
              and close(analysis.get("mean1"), 128.75)
              and close(analysis.get("mean2"), 95.0)
              and close(analysis.get("variance1"), 10153.125)
              and close(analysis.get("variance2"), 1250.0)
              and ss == [2, 2]
              and analysis.get("resultVersion") == summary["prismDocumentVersion"]
              and series_vals.get(GROUP_COLUMNS["band-01"]) == [200.0, 57.5]
              and series_vals.get(GROUP_COLUMNS["band-02"]) == [120.0, 70.0]
              and row5_loc.get("ok") and trace5.get("ok")
              and trace5.get("imageId") == "img-band-01-v1"
              and trace5.get("imageVersion") == "r1"
              and trace5.get("rect") == [0, 0, 8, 4]
              and row5_loc.get("gridRow", {}).get("均值") == 57.5
              and row5_loc.get("prism", {}).get("column") == GROUP_COLUMNS["band-01"]
              and row5_loc.get("prism", {}).get("row") == 3
              and close(row5_loc.get("prism", {}).get("value"), 57.5)
              and row5_loc.get("source", {}).get("locator") == "images/band-01.png"
              and row4_loc.get("ok") and trace4.get("imageId") == "img-band-02-v1"
              and trace4.get("roi", {}).get("rect") == [2, 1, 4, 2]
              and group_b1.get("ok") and group_b1.get("imageId") == "img-band-01-v1"
              and [r["rowNumber"] for r in group_b1.get("records") or []] == [2, 5]
              and len(group_b1.get("traces") or []) == 2
              and close(group_b1.get("group", {}).get("mean"), 128.75)
              and group_b1.get("prismColumn") == GROUP_COLUMNS["band-01"]
              and group_b2.get("ok")
              and [r["rowNumber"] for r in group_b2.get("records") or []] == [3, 4],
              {"groups": summary["groups"],
               "prismAnalysis": analysis,
               "seriesValues": series_vals,
               "row5Locate": {"rowNumber": row5_loc.get("rowNumber"),
                              "trace": {k: trace5.get(k) for k in
                                        ("ok", "rowId", "imageId", "imageFile", "imageVersion",
                                         "roiId", "rect", "roi", "calibration", "available")},
                              "prism": row5_loc.get("prism"),
                              "gridRow": row5_loc.get("gridRow"),
                              "source": row5_loc.get("source")},
               "row4Locate": {"trace": {k: trace4.get(k) for k in
                                        ("imageId", "roiId", "rect", "roi")}},
               "groupBand01": {"imageId": group_b1.get("imageId"),
                               "group": group_b1.get("group"),
                               "rowNumbers": [r["rowNumber"] for r in group_b1.get("records") or []],
                               "traceCount": len(group_b1.get("traces") or [])},
               "groupBand02": {"rowNumbers": [r["rowNumber"] for r in group_b2.get("records") or []]}}
              )
        extra["groupSummaryFinal"] = summary
        extra["row5Locate"] = row5_loc

        orig_rec5 = copy.deepcopy(next(r for r in wf.records if r["rowNumber"] == 5))
        before_undo_dyn = slides_row_digest(wf)
        undo = wf.undo_measurement()
        row5_after_undo = wf.sheet_row(5)
        sum_undo = wf.group_summary()
        gu = {x["imageKey"]: x for x in sum_undo["groups"]}
        undo_dyn = slides_row_digest(wf)
        undo_state = wf.slides_state()
        check("S2_07_undo_measurement_syncs_grid_prism_slides_without_touching_frozen",
              undo.get("ok") and undo.get("removed") is True and undo.get("rowCount") == 3
              and undo.get("rowNumber") == 5 and undo.get("redoDepth") == 1
              and all(v is None for v in row5_after_undo.values())
              and gu["band-01"]["n"] == 1 and gu["band-01"]["values"] == [200.0]
              and gu["band-01"]["sampleSd"] is None
              and gu["band-02"]["values"] == [120.0, 70.0]
              and sum_undo["prismAnalysis"].get("ok") is False
              and sum_undo["prismAnalysis"].get("reason") == "insufficient_samples"
              and undo_dyn["bindingVersion"] != before_undo_dyn["bindingVersion"]
              and undo_dyn["summaryText"] != before_undo_dyn["summaryText"]
              and "band-01: n=1" in undo_state["summaryText"]
              and frozen_is_initial(wf)
              and undo_state["located"].get(wf.dynamic_chart_id, {}).get("chartMode") == "dynamic"
              and undo_state["located"].get(wf.frozen_chart_id, {}).get("chartMode") == "frozen"
              and undo.get("slides", {}).get("refreshErrors") == [],
              {"undo": {"removed": undo.get("removed"), "rowCount": undo.get("rowCount"),
                        "redoDepth": undo.get("redoDepth")},
               "groups": sum_undo["groups"], "prismAnalysis": sum_undo["prismAnalysis"],
               "dynamicBefore": before_undo_dyn, "dynamicAfter": undo_dyn,
               "frozenStillInitial": frozen_is_initial(wf),
               "summaryText": undo_state["summaryText"],
               "slideSync": {k: (undo.get("slides") or {}).get(k) for k in
                             ("payloadVersion", "updatedCharts", "frozenUntouched",
                              "refreshErrors")}})

        redo = wf.redo_measurement()
        sum_redo = wf.group_summary()
        gr = {x["imageKey"]: x for x in sum_redo["groups"]}
        redo_dyn = slides_row_digest(wf)
        rec_redo = redo.get("record") or {}
        check("S2_08_redo_measurement_restores_row_prism_analysis_and_slides",
              redo.get("ok") and redo.get("redone") is True and redo.get("rowNumber") == 5
              and redo.get("rowCount") == 4 and redo.get("redoDepth") == 0
              and rec_redo.get("recordId") == orig_rec5["recordId"]
              and rec_redo.get("imageResultRowId") == orig_rec5["imageResultRowId"]
              and close(rec_redo.get("mean"), 57.5)
              and close(wf.sheet_row(5).get("均值"), 57.5)
              and gr["band-01"]["values"] == [200.0, 57.5]
              and gr["band-02"]["values"] == [120.0, 70.0]
              and sum_redo["prismAnalysis"].get("ok") is True
              and close(sum_redo["prismAnalysis"].get("mean1"), 128.75)
              and close(sum_redo["prismAnalysis"].get("mean2"), 95.0)
              and redo_dyn["bindingVersion"] == (redo.get("slides") or {}).get("payloadVersion")
              and redo_dyn["summaryText"] != undo_dyn["summaryText"]
              and "band-01: n=2" in redo_dyn["summaryText"]
              and frozen_is_initial(wf)
              and redo.get("slides", {}).get("refreshErrors") == [],
              {"redo": {"rowNumber": redo.get("rowNumber"), "rowCount": redo.get("rowCount"),
                        "recordId": rec_redo.get("recordId"),
                        "imageResultRowId": rec_redo.get("imageResultRowId")},
               "groups": sum_redo["groups"], "prismAnalysis": sum_redo["prismAnalysis"],
               "dynamicAfterRedo": redo_dyn, "frozenStillInitial": frozen_is_initial(wf)})

        delete = wf.delete_last_measurement()
        sum_del = wf.group_summary()
        gd = {x["imageKey"]: x for x in sum_del["groups"]}
        del_dyn = slides_row_digest(wf)
        check("S2_09_delete_measurement_syncs_and_clears_redo",
              delete.get("ok") and delete.get("deleted") is True
              and delete.get("removed") is True and delete.get("rowCount") == 3
              and delete.get("redoDepth") == 0 and len(wf.record_redo_stack) == 0
              and all(v is None for v in wf.sheet_row(5).values())
              and gd["band-01"]["n"] == 1 and gd["band-01"]["values"] == [200.0]
              and sum_del["prismAnalysis"].get("ok") is False
              and del_dyn["summaryText"] != redo_dyn["summaryText"]
              and "band-01: n=1" in del_dyn["summaryText"]
              and frozen_is_initial(wf)
              and delete.get("slides", {}).get("refreshErrors") == [],
              {"delete": {"removed": delete.get("removed"), "deleted": delete.get("deleted"),
                          "rowCount": delete.get("rowCount"), "redoDepth": delete.get("redoDepth")},
               "groups": sum_del["groups"], "prismAnalysis": sum_del["prismAnalysis"],
               "dynamicAfterDelete": del_dyn, "frozenStillInitial": frozen_is_initial(wf)})

        reappend = wf.append_measurement("band-01", "roi-full-b1-repeat", (0, 0, 8, 4))
        rec_re = reappend.get("record") or {}
        sum_final = wf.group_summary()
        gf = {x["imageKey"]: x for x in sum_final["groups"]}
        final_dyn = slides_row_digest(wf)
        check("S2_10_reappend_uses_new_record_id_and_restores_final_sync_state",
              reappend.get("ok") and reappend.get("appended") is True
              and reappend.get("rowNumber") == 5 and len(wf.records) == 4
              and rec_re.get("recordId") != orig_rec5["recordId"]
              and rec_re.get("imageResultRowId") != orig_rec5["imageResultRowId"]
              and close(rec_re.get("mean"), 57.5)
              and gf["band-01"]["values"] == [200.0, 57.5]
              and gf["band-02"]["values"] == [120.0, 70.0]
              and sum_final["prismAnalysis"].get("ok") is True
              and final_dyn["bindingVersion"] == (reappend.get("slides") or {}).get("payloadVersion")
              and "band-01: n=2" in final_dyn["summaryText"]
              and "均值=128.75" in final_dyn["summaryText"]
              and "均值=95" in final_dyn["summaryText"]
              and frozen_is_initial(wf)
              and reappend.get("slides", {}).get("refreshErrors") == [],
              {"record": {k: rec_re.get(k) for k in
                          ("recordId", "rowNumber", "imageResultRowId", "imageId",
                           "imageVersion", "mean", "rect", "prismRow")},
               "oldRecordId": orig_rec5["recordId"],
               "groups": sum_final["groups"], "prismAnalysis": sum_final["prismAnalysis"],
               "dynamic": final_dyn, "frozenInitial": wf.frozen_initial_snapshot,
               "frozenCurrent": frozen_current(wf)})
        extra["finalRecords"] = [copy.deepcopy(r) for r in wf.records]
        extra["finalSheetRows"] = wf.sheet_rows()
        extra["finalGroupSummary"] = sum_final
        extra["stateLogs"] = {"append": copy.deepcopy(wf.append_log),
                              "remove": copy.deepcopy(wf.remove_log),
                              "duplicateAttempts": copy.deepcopy(wf.duplicate_attempts),
                              "prismAnalysisEvents": copy.deepcopy(wf.prism_analysis_events)}

        st_final = wf.slides_state()
        snapshot = copy.deepcopy(wf.slides.to_snapshot())
        re_slides = SlidesSession.from_snapshot(copy.deepcopy(snapshot),
                                               session_id="slides-s2-reopen")
        re_snap = re_slides.to_snapshot()
        snap_cmp = copy.deepcopy(snapshot)
        re_cmp = copy.deepcopy(re_snap)
        snap_cmp.pop("sessionId", None)
        re_cmp.pop("sessionId", None)
        re_charts = re_slides.chart_objects()
        re_locs = {}
        for chart in re_charts:
            loc = re_slides.locate_chart(chart["shapeId"])
            re_locs[chart["shapeId"]] = {k: copy.deepcopy(loc.get(k)) for k in
                                         ("ok", "chartMode", "frozen", "sourceVersion",
                                          "bindingVersion", "currentSourceVersion", "pngSha256",
                                          "analysisSummary", "frame", "stale", "pendingVersion",
                                          "sourceTrace")}
        orig_locs = {}
        for chart in st_final["charts"]:
            loc = wf.slides.locate_chart(chart["shapeId"])
            orig_locs[chart["shapeId"]] = {k: copy.deepcopy(loc.get(k)) for k in
                                           ("ok", "chartMode", "frozen", "sourceVersion",
                                            "bindingVersion", "currentSourceVersion", "pngSha256",
                                            "analysisSummary", "frame", "stale", "pendingVersion",
                                            "sourceTrace")}
        re_summary_shape = re_slides.shape_info(wf.summary_shape_id)
        re_summary_text = None
        if re_summary_shape.get("ok"):
            paras = (re_summary_shape.get("shape") or {}).get("paragraphs") or []
            re_summary_text = "\n".join(p.get("text", "") for p in paras)
        check("S2_11_slides_dynamic_updates_frozen_unchanged_and_snapshot_reopen",
              st_final["slideOrder"] == wf.slide_ids and len(st_final["charts"]) == 2
              and st_final["located"].get(wf.dynamic_chart_id, {}).get("ok")
              and st_final["located"].get(wf.frozen_chart_id, {}).get("ok")
              and st_final["located"].get(wf.dynamic_chart_id, {}).get("chartMode") == "dynamic"
              and st_final["located"].get(wf.frozen_chart_id, {}).get("chartMode") == "frozen"
              and st_final["located"].get(wf.dynamic_chart_id, {}).get("bindingVersion")
              == wf.last_slide_sync.get("payloadVersion")
              and st_final["located"].get(wf.dynamic_chart_id, {}).get("pngSha256")
              != st_final["located"].get(wf.frozen_chart_id, {}).get("pngSha256")
              and st_final["located"].get(wf.dynamic_chart_id, {}).get("sourceTrace", {}).get("traceable")
              is True
              and st_final["located"].get(wf.frozen_chart_id, {}).get("sourceTrace", {}).get("traceable")
              is True
              and frozen_is_initial(wf)
              and st_final["summaryText"] is not None
              and "band-01: n=2" in st_final["summaryText"]
              and "band-02: n=2" in st_final["summaryText"]
              and re_cmp == snap_cmp
              and [s["slideId"] for s in re_slides.thumbnails()] == wf.slide_ids
              and [s["title"] for s in re_slides.thumbnails()]
              == [s["title"] for s in wf.slides.thumbnails()]
              and len(re_charts) == 2
              and re_locs == orig_locs
              and re_locs.get(wf.frozen_chart_id, {}).get("frozen") is True
              and re_locs.get(wf.dynamic_chart_id, {}).get("frozen") is False
              and re_summary_text == st_final["summaryText"],
              {"slideOrder": st_final["slideOrder"],
               "thumbnails": st_final["thumbnails"],
               "summaryText": st_final["summaryText"],
               "dynamic": orig_locs.get(wf.dynamic_chart_id),
               "frozen": orig_locs.get(wf.frozen_chart_id),
               "frozenInitial": wf.frozen_initial_snapshot,
               "reopenSnapshotEqual": re_cmp == snap_cmp,
               "reopenLocationsEqual": re_locs == orig_locs,
               "reopenSummaryText": re_summary_text})
        extra["slides"] = {"state": st_final, "located": orig_locs,
                           "summaryText": st_final["summaryText"],
                           "snapshotReopenEqual": re_cmp == snap_cmp,
                           "reopenChars": len(json.dumps(re_snap, ensure_ascii=False)),
                           "reopenLocationsEqual": re_locs == orig_locs}

        rec_before_move = copy.deepcopy(wf.records)
        rows_before_move = copy.deepcopy(wf.sheet_rows())
        check_linked = wf.check_source("band-01")
        moved = wf.move_source("band-01", "moved/band-01.png")
        check_missing = wf.check_source("band-01")
        rows_after_move = copy.deepcopy(wf.sheet_rows())
        fake_path = wf.root / "images" / "band-01.png"
        fake_path.write_bytes((wf.root / "distractor" / "band-01.png").read_bytes())
        check_fake = wf.check_source("band-01")
        rej_fake = wf.reconnect_source("band-01", "images/band-01.png")
        rows_after_fake = copy.deepcopy(wf.sheet_rows())
        fake_path.unlink()
        rej_missing = wf.reconnect_source("band-01", "moved/does-not-exist.png")
        reconnect = wf.reconnect_source("band-01", "moved/band-01.png")
        check_after = wf.check_source("band-01")
        source_summary = wf.source_summary("band-01")
        group_after_reconnect = wf.locate_group("band-01")
        err_missing = (check_missing.get("error") or {})
        err_fake = (check_fake.get("error") or {})
        err_rej = (rej_fake.get("error") or {})
        err_rej_missing = (rej_missing.get("error") or {})
        check("S2_12_image_move_external_change_rejects_same_name_and_explicit_reconnect",
              check_linked.get("ok") and check_linked.get("linked") is True
              and check_linked.get("locator") == "images/band-01.png"
              and moved.get("ok") and moved.get("moved") is True
              and moved.get("recordedLocator") == "images/band-01.png"
              and moved.get("newLocation") == "moved/band-01.png"
              and moved.get("imageVersionPreserved") == "r1"
              and check_missing.get("ok") is False
              and err_missing.get("code") == "not_found"
              and err_missing.get("reason") == "source_unavailable"
              and (err_missing.get("details") or {}).get("autoMatched") is False
              and rows_after_move == rows_before_move
              and check_fake.get("ok") is False
              and err_fake.get("code") == "fingerprint_mismatch"
              and err_fake.get("reason") == "source_modified"
              and (err_fake.get("details") or {}).get("expectedSha256")
              == wf.sources["band-01"]["fileSha256"]
              and (err_fake.get("details") or {}).get("actualSha256")
              != (err_fake.get("details") or {}).get("expectedSha256")
              and rej_fake.get("ok") is False
              and err_rej.get("code") == "fingerprint_mismatch"
              and err_rej.get("reason") == "source_identity_mismatch"
              and (err_rej.get("details") or {}).get("autoMatched") is False
              and (err_rej.get("details") or {}).get("recordedLocator") == "images/band-01.png"
              and rows_after_fake == rows_before_move
              and rej_missing.get("ok") is False
              and err_rej_missing.get("code") == "not_found"
              and err_rej_missing.get("reason") == "source_unavailable"
              and reconnect.get("ok") and reconnect.get("linked") is True
              and reconnect.get("status") == "linked"
              and reconnect.get("previousLocator") == "images/band-01.png"
              and reconnect.get("locator") == "moved/band-01.png"
              and reconnect.get("imageVersion") == "r1"
              and reconnect.get("remeasured") is False
              and reconnect.get("measurementCount") == 2
              and check_after.get("ok") and check_after.get("linked") is True
              and check_after.get("locator") == "moved/band-01.png"
              and source_summary.get("locator") == "moved/band-01.png"
              and source_summary.get("reconnectCount") == 2
              and copy.deepcopy(wf.records) == rec_before_move
              and wf.sheet_rows() == rows_before_move
              and group_after_reconnect.get("ok")
              and group_after_reconnect.get("source", {}).get("locator") == "moved/band-01.png"
              and len(group_after_reconnect.get("traces") or []) == 2
              and all(t["trace"].get("imageVersion") == "r1"
                      for t in group_after_reconnect.get("traces") or [])
              and [e.get("event") for e in wf.source_event_log]
              == ["external_move", "reconnect_rejected", "explicit_reconnect"],
              {"linked": {k: check_linked.get(k) for k in ("ok", "locator", "sha256",
                                                          "imageVersion", "measurementCount")},
               "moved": moved,
               "missingError": {"code": err_missing.get("code"),
                                "reason": err_missing.get("reason"),
                                "details": err_missing.get("details")},
               "fakeSameNameError": {"code": err_fake.get("code"),
                                     "reason": err_fake.get("reason"),
                                     "details": err_fake.get("details")},
               "rejectedReconnect": {"ok": rej_fake.get("ok"),
                                     "error": err_rej},
               "missingReconnectError": {"code": err_rej_missing.get("code"),
                                          "reason": err_rej_missing.get("reason")},
               "reconnect": {k: reconnect.get(k) for k in
                             ("ok", "status", "previousLocator", "locator", "sha256",
                              "imageVersion", "remeasured", "measurementCount")},
               "sourceSummary": source_summary,
               "rowsUnchangedAfterMoveAndReject": rows_after_fake == rows_before_move,
               "recordsUnchanged": copy.deepcopy(wf.records) == rec_before_move,
               "events": copy.deepcopy(wf.source_event_log),
               "checkLog": copy.deepcopy(wf.source_check_log)})
        extra["sourceGuard"] = {"sourceSummaryFinal": source_summary,
                                "sourceEvents": copy.deepcopy(wf.source_event_log),
                                "sourceCheckLog": copy.deepcopy(wf.source_check_log),
                                "decupledDecoy": {k: wf.decoy_baseline.get(k) for k in
                                                  ("imageId", "imageFile", "mean", "areaUm2",
                                                   "rawPixelHash")}}
    except Exception as exc:
        check("S2_ERROR_workflow_exception", False, {"error": repr(exc)})
    finally:
        if wf is not None:
            try:
                close_info = wf.close()
                extra["close"] = {k: close_info.get(k) for k in ("closed", "alreadyClosed")}
                extra["closeStats"] = {k: (close_info.get("stats") or {}).get(k) for k in
                                       ("callCount", "alive", "helper")}
                EXTRAS["s2"] = extra
                check("S2_13_imagej_helper_closed_after_workflow",
                      close_info.get("closed") is True
                      and (close_info.get("stats") or {}).get("alive") is False,
                      extra["closeStats"])
            except Exception as exc:
                check("S2_CLOSE_exception", False, {"error": repr(exc)})
    return wf


# =========================================================================
# S4: citation segment in MOD-F with MOD-J (endnote / zotero)
# =========================================================================
def expected_displays(profile, stage):
    numeric_pre = {"cit-0001": "[1, p. 20]", "cit-0002": "[2, pp. 10-12]",
                   "cit-0003": "[3, p. 5]", "cit-0004": "[4, p. 3]"}
    numeric_merged = {"cit-0001": "[1, p. 20]", "cit-0002": "[1, pp. 10-12]",
                      "cit-0003": "[2, p. 5]", "cit-0004": "[3, p. 3]"}
    author_pre = {"cit-0001": "(Smith & 张三, 2020c, p. 20)",
                  "cit-0002": "(Smith & 张三, 2020b, pp. 10-12)",
                  "cit-0003": "(李娜 & 王小明, 2021, p. 5)",
                  "cit-0004": "(Smith & Doe, 2020a, p. 3)"}
    author_merged = {"cit-0001": "(Smith & 张三, 2020b, p. 20)",
                     "cit-0002": "(Smith & 张三, 2020b, pp. 10-12)",
                     "cit-0003": "(李娜 & 王小明, 2021, p. 5)",
                     "cit-0004": "(Smith & Doe, 2020a, p. 3)"}
    if profile == "endnote":
        return {"numeric": numeric_merged if stage != "pre" else numeric_pre,
                "author-year": author_merged}[
            "numeric" if stage in ("pre", "merged", "default") else "author-year"]
    return {"author-year": author_pre if stage == "pre" else author_merged,
            "numeric": numeric_merged}[
        "author-year" if stage in ("pre", "merged", "default") else "numeric"]


def s4_short_summary(res):
    sw = res["styleSwitch"]
    sr = res["snapshotReopen"]
    return {
        "profile": res["profile"], "defaultStyle": res["defaultStyle"],
        "imports": {k: res["imports"][k]["counts"] for k in ("ris", "bibtex")},
        "duplicates": len(res["imports"]["bibtex"]["duplicates"]),
        "displaysBeforeMerge": res["citationsBeforeMerge"]["displays"],
        "displaysMerged": res["mergeUndoRedo"]["merged"]["displays"],
        "displaysAfterStyle": sw["displaysAfter"],
        "styleAfter": sw["styleAfter"],
        "locateC3Merged": {k: res["mergeUndoRedo"]["merged"]["locateC3"].get(k)
                           for k in ("entryId", "resolvedEntryId", "redirected",
                                     "aliasChain", "pageLabel", "bibliographyItem")},
        "attachments": [a["attachmentId"] for a in
                        res["mergeUndoRedo"]["merged"]["locateC3"].get("attachments", [])],
        "reopen": {k: sr[k] for k in ("libSnapshotEqual", "docSnapshotEqual",
                                      "docProseCommentsHeaderEqual", "style",
                                      "allCitationBlocksPresent", "styleSwitchAfterReopenOk",
                                      "librarySnapshotEqualAfterReopenSwitch",
                                      "reopenStyleSwitchedBackOk",
                                      "originalLibrarySnapshotUnchangedByReopenSwitch",
                                      "originalDocumentSnapshotUnchangedByReopenSwitch")},
    }


def run_s4(schema, workdir, profile):
    obj = None
    res = None
    try:
        obj = S4CitationWorkflow(profile, workdir / ("s4-" + profile))
        res = obj.run_core()
        imp = res["imports"]
        ris = imp["ris"]
        bib = imp["bibtex"]
        dup_rep = bib["duplicates"]
        fd = imp["findDuplicates"]
        groups = {g["imageKey"]: g for g in []}
        e1 = imp["entriesAfterImport"]["ref-0001"]
        e2 = imp["entriesAfterImport"]["ref-0002"]
        e4 = imp["entriesAfterImport"]["ref-0004"]
        check("S4_%s_01_imports_duplicate_report_and_metadata" % profile,
              ris["ok"] and ris["counts"] == {"records": 2, "imported": 2,
                                              "duplicates": 0, "invalid": 0}
              and bib["ok"] and bib["counts"] == {"records": 2, "imported": 2,
                                                  "duplicates": 1, "invalid": 0}
              and ris["importedEntryIds"] == ["ref-0001", "ref-0002"]
              and bib["importedEntryIds"] == ["ref-0003", "ref-0004"]
              and len(dup_rep) == 1 and dup_rep[0].get("action") == "imported"
              and dup_rep[0].get("matchedEntryIds") == ["ref-0001"]
              and fd.get("ok") and fd.get("count") == 1
              and fd["groups"][0]["entryIds"] == ["ref-0001", "ref-0003"]
              and any(k.startswith("doi:") for k in fd["groups"][0]["matchKeys"])
              and any(k.startswith("title-year-author:") for k in fd["groups"][0]["matchKeys"])
              and e1["authors"] == ["Smith", "张三"] and e1["year"] == "2020"
              and (e1["identifiers"] or {}).get("DOI") == "10.1000/demo02.wb.2020.001"
              and e2["authors"] == ["李娜", "王小明"] and e2["year"] == "2021"
              and (e2["identifiers"] or {}).get("DOI") == "10.1000/demo02.cn.2021.002"
              and e4["authors"] == ["Smith", "Doe"] and e4["year"] == "2020"
              and res["attachmentsInitial"]["primary"]["kind"] == "metadata"
              and res["attachmentsInitial"]["duplicate"]["kind"] == "sandbox-ref"
              and res["attachmentsInitial"]["duplicate"]["sandboxRef"]
              == "sandbox/attachments/duplicate-extra.png"
              and res["attachmentFileUnchanged"] is True
              and len(RIS_TEXT.splitlines()) > 5 and len(BIBTEX_TEXT.splitlines()) > 5,
              {"imports": s4_short_summary(res)["imports"],
               "risImported": ris["importedEntryIds"],
               "bibImported": bib["importedEntryIds"],
               "duplicateReport": dup_rep,
               "findDuplicates": fd,
               "entries": {"ref-0001": e1, "ref-0002": e2, "ref-0004": e4},
               "attachments": res["attachmentsInitial"]})

        cb = res["citationsBeforeMerge"]
        exp_pre = expected_displays(profile, "pre")
        expected_order = ["cit-0001", "cit-0002", "cit-0003", "cit-0004"]
        check("S4_%s_02_insert_page_locator_citations_default_style" % profile,
              cb["order"] == expected_order
              and cb["displays"] == exp_pre
              and cb["positions"] == {"cit-0001": 1, "cit-0002": 2,
                                      "cit-0003": 3, "cit-0004": 4}
              and len(cb["bibliography"]) == 4
              and all(("doi.org" in t or "example.invalid" in t) for t in cb["bibliography"])
              and res["defaultStyle"] == ("numeric" if profile == "endnote"
                                          else "author-year")
              and cb["locateC3"].get("ok") and cb["locateC3"].get("resolvedEntryId") == "ref-0003"
              and cb["locateC3"].get("redirected") is False
              and cb["locateC3"].get("pageLabel") == "p. 20"
              and [a["attachmentId"] for a in cb["locateC3"].get("attachments", [])]
              == ["att-0002"]
              and cb["locateEntryRef3"].get("ok")
              and [c["citationId"] for c in cb["locateEntryRef3"].get("citations", [])]
              == ["cit-0001"],
              {"defaultStyle": res["defaultStyle"], "order": cb["order"],
               "positions": cb["positions"], "displays": cb["displays"],
               "bibliographyCount": len(cb["bibliography"]),
               "locateC3": {k: cb["locateC3"].get(k) for k in
                            ("entryId", "resolvedEntryId", "redirected", "pageLabel",
                             "bibliographyItem")},
               "locateEntryRef3Citations": [c["citationId"] for c in
                                            cb["locateEntryRef3"].get("citations", [])]})

        mg = res["mergeUndoRedo"]
        mr = mg["mergeResult"]
        merged = mg["merged"]
        exp_merged = expected_displays(profile, "merged")
        atts_m = [a["attachmentId"] for a in merged["locateC3"].get("attachments", [])]
        check("S4_%s_03_merge_duplicate_redirects_old_citation_and_preserves_attachments" % profile,
              mr["primaryId"] == "ref-0001" and mr["duplicateId"] == "ref-0003"
              and mr["alias"] == "ref-0003"
              and set(mr["filledFields"] or []) >= {"identifiers.PMID", "identifiers.ISBN"}
              and mr["movedAttachmentIds"] == ["att-0002"]
              and merged["activeEntries"] == ["ref-0001", "ref-0002", "ref-0004"]
              and merged["aliases"] == {"ref-0003": "ref-0001"}
              and merged["displays"] == exp_merged
              and len(merged["bibliography"]) == 3
              and merged["primaryEntry"]["identifiers"].get("PMID") == "90000002"
              and merged["primaryEntry"]["identifiers"].get("ISBN") == "978-0-0000-0002-1"
              and set(merged["primaryEntry"]["tags"]) >= {"synthetic-WB", "duplicate-copy"}
              and [a["attachmentId"] for a in mr["attachmentsPrimary"]] == ["att-0001", "att-0002"]
              and atts_m == ["att-0001", "att-0002"]
              and merged["locateC3"].get("ok")
              and merged["locateC3"].get("entryId") == "ref-0003"
              and merged["locateC3"].get("resolvedEntryId") == "ref-0001"
              and merged["locateC3"].get("redirected") is True
              and merged["locateC3"].get("aliasChain") == ["ref-0003"]
              and merged["locateC3"].get("bibliographyItem", {}).get("entryId") == "ref-0001"
              and merged["locateC3"].get("bibliographyCount") == 3
              and merged["locateEntryRef3"].get("ok")
              and merged["locateEntryRef3"].get("resolvedId") == "ref-0001"
              and [c["citationId"] for c in merged["locateEntryRef3"].get("citations", [])]
              == ["cit-0001", "cit-0002"]
              and merged["locateEntryRef1"].get("resolvedId") == "ref-0001"
              and merged["locateC1"].get("resolvedEntryId") == "ref-0001"
              and merged["displays"] != cb["displays"],
              {"mergeResult": {k: mr.get(k) for k in
                               ("primaryId", "duplicateId", "alias", "filledFields",
                                "identifierConflicts", "movedAttachmentIds",
                                "collectionsChanged")},
               "activeEntries": merged["activeEntries"], "aliases": merged["aliases"],
               "displays": merged["displays"], "bibliographyCount": len(merged["bibliography"]),
               "locateC3": {k: merged["locateC3"].get(k) for k in
                            ("entryId", "resolvedEntryId", "redirected", "aliasChain",
                             "pageLabel", "bibliographyCount", "bibliographyItem")},
               "attachmentsOnPrimary": mr["attachmentsPrimary"],
               "locateEntryRef3Citations": [c["citationId"] for c in
                                            merged["locateEntryRef3"].get("citations", [])],
               "mergedPrimary": merged["primaryEntry"]})

        un = mg["undo"]
        rd = mg["redo"]
        check("S4_%s_04_undo_redo_merge_restores_aliases_attachments_and_displays" % profile,
              un["ok"] and un["activeEntries"] == ["ref-0001", "ref-0002",
                                                   "ref-0003", "ref-0004"]
              and un["aliases"] == {}
              and un["displays"] == cb["displays"]
              and un["bibliography"] == cb["bibliography"]
              and un["locateC3"].get("resolvedEntryId") == "ref-0003"
              and un["locateC3"].get("redirected") is False
              and [a["attachmentId"] for a in un["locateC3"].get("attachments", [])]
              == ["att-0002"]
              and rd["ok"] and rd["activeEntries"] == ["ref-0001", "ref-0002", "ref-0004"]
              and rd["aliases"] == {"ref-0003": "ref-0001"}
              and rd["displays"] == exp_merged
              and rd["bibliography"] == merged["bibliography"]
              and rd["locateC3"].get("resolvedEntryId") == "ref-0001"
              and rd["locateC3"].get("redirected") is True
              and [a["attachmentId"] for a in rd["locateC3"].get("attachments", [])]
              == ["att-0001", "att-0002"],
              {"undo": {k: un.get(k) for k in
                        ("ok", "activeEntries", "aliases", "displays")},
               "undoLocateC3": {k: un["locateC3"].get(k) for k in
                                ("resolvedEntryId", "redirected")},
               "undoBibEqualBeforeMerge": un["bibliography"] == cb["bibliography"],
               "redo": {k: rd.get(k) for k in
                        ("ok", "activeEntries", "aliases", "displays")},
               "redoLocateC3": {k: rd["locateC3"].get(k) for k in
                                ("resolvedEntryId", "redirected")},
               "redoBibEqualMerged": rd["bibliography"] == merged["bibliography"]})

        sw = res["styleSwitch"]
        check("S4_%s_05_style_switch_reflows_only_citations_bibliography_prose_intact" % profile,
              sw["styleBefore"] == res["defaultStyle"]
              and sw["styleAfter"] == res["otherStyle"]
              and sw["styleBack"] == res["defaultStyle"]
              and sw["librarySnapshotEqualAfterSwitch"] is True
              and sw["librarySnapshotEqualAfterSwitchBack"] is True
              and sw["proseCommentsHeaderUnchanged"] is True
              and sw["blockCountBefore"] == sw["blockCountAfter"] == sw["blockCountBack"]
              and sw["displaysAfter"] != sw["displaysBefore"]
              and sw["displaysAfterBack"] == sw["displaysBefore"]
              and sw["bibliographyAfter"] != sw["bibliographyBefore"]
              and sw["bibliographyAfterBack"] == sw["bibliographyBefore"]
              and sw["citationBlockIdsAfter"] != sw["citationBlockIdsBefore"]
              and sw["citationBlockIdsBack"] != sw["citationBlockIdsAfter"]
              and len(sw["proseBlocksBefore"]["blocks"]) == 4
              and len(sw["commentsBefore"]) == 2
              and sw["headerBefore"]["text"] == "S4 引文段合成报告 · 页眉"
              and len(sw["paragraphOrderAfter"]) == 8,
              {"styles": [sw["styleBefore"], sw["styleAfter"], sw["styleBack"]],
               "librarySnapshotsEqual": [sw["librarySnapshotEqualAfterSwitch"],
                                         sw["librarySnapshotEqualAfterSwitchBack"]],
               "proseCommentsHeaderUnchanged": sw["proseCommentsHeaderUnchanged"],
               "blockCounts": [sw["blockCountBefore"], sw["blockCountAfter"],
                               sw["blockCountBack"]],
               "displaysBefore": sw["displaysBefore"],
               "displaysAfter": sw["displaysAfter"],
               "displaysAfterBack": sw["displaysAfterBack"],
               "bibliographyBefore": sw["bibliographyBefore"],
               "bibliographyAfter": sw["bibliographyAfter"],
               "citationBlockIdsBefore": sw["citationBlockIdsBefore"],
               "citationBlockIdsAfter": sw["citationBlockIdsAfter"],
               "citationBlockIdsBack": sw["citationBlockIdsBack"],
               "commentsBefore": sw["commentsBefore"], "headerBefore": sw["headerBefore"]})

        sr = res["snapshotReopen"]
        exp_final_displays = expected_displays(profile, "default")
        exp_other_displays = expected_displays(profile, "other")
        check("S4_%s_06_bidirectional_locate_citation_entry_attachment_bibliography" % profile,
              merged["locateC3"].get("ok") and merged["locateC1"].get("ok")
              and merged["locateC1"].get("entryId") == "ref-0001"
              and merged["locateC1"].get("resolvedEntryId") == "ref-0001"
              and merged["locateC1"].get("pageLabel") == "pp. 10-12"
              and [a["attachmentId"] for a in merged["locateC1"].get("attachments", [])]
              == ["att-0001", "att-0002"]
              and merged["locateEntryRef1"].get("citations")
              and [c["citationId"] for c in merged["locateEntryRef1"].get("citations", [])]
              == ["cit-0001", "cit-0002"]
              and merged["locateEntryRef1"].get("bibliographyItem", {}).get("entryId")
              == "ref-0001"
              and merged["locateEntryRef3"].get("collectionIds") == ["col-0001"]
              and set(merged["locateEntryRef3"].get("tags") or []) >= {"synthetic-WB",
                                                                       "duplicate-copy"}
              and sr["locateEntryRef2"].get("resolvedId") == "ref-0002"
              and [c["citationId"] for c in sr["locateEntryRef2"].get("citations", [])]
              == ["cit-0003"]
              and sr["locateEntryRef2"].get("bibliographyItem", {}).get("entryId")
              == "ref-0002"
              and [a["attachmentId"] for a in sr["locateEntryRef2"].get("attachments", [])]
              == ["att-0003"]
              and sr["locateC3"].get("ok") and sr["locateC3"].get("bibliographyItem")
              and sr["locateC3"].get("bibliographyItem", {}).get("text")
              in merged["bibliography"],
              {"locateC1": {k: merged["locateC1"].get(k) for k in
                            ("entryId", "resolvedEntryId", "pageLabel", "bibliographyItem")},
               "locateEntryRef1": {k: merged["locateEntryRef1"].get(k) for k in
                                   ("resolvedId", "collectionIds", "tags", "bibliographyItem")},
               "locateEntryRef2": {k: sr["locateEntryRef2"].get(k) for k in
                                   ("resolvedId", "tags", "collectionIds", "bibliographyItem")},
               "locateEntryRef2Citations": [c["citationId"] for c in
                                            sr["locateEntryRef2"].get("citations", [])],
               "attachmentsRef2": [a["attachmentId"] for a in
                                   sr["locateEntryRef2"].get("attachments", [])],
               "locateC3": sr["locateC3"]})

        check("S4_%s_07_snapshot_reopen_traceable_and_style_switchable" % profile,
              sr["libSnapshotEqual"] is True and sr["docSnapshotEqual"] is True
              and sr["docProseCommentsHeaderEqual"] is True
              and sr["style"] == res["defaultStyle"]
              and sr["allCitationBlocksPresent"] is True
              and sr["displays"] == exp_final_displays
              and sr["bibliography"] == sw["bibliographyAfterBack"]
              and sr["locateC3"].get("ok")
              and sr["locateC3"].get("entryId") == "ref-0003"
              and sr["locateC3"].get("resolvedEntryId") == "ref-0001"
              and sr["locateC3"].get("redirected") is True
              and [a["attachmentId"] for a in sr["locateC3"].get("attachments", [])]
              == ["att-0001", "att-0002"]
              and sr["locateC3"].get("bibliographyItem", {}).get("entryId") == "ref-0001"
              and [c["citationId"] for c in sr["locateEntryRef3"].get("citations", [])]
              == ["cit-0001", "cit-0002"]
              and [c["citationId"] for c in sr["locateEntryRef1"].get("citations", [])]
              == ["cit-0001", "cit-0002"]
              and sr["styleSwitchAfterReopenOk"] is True
              and sr["displaysAfterReopenSwitch"] == exp_other_displays
              and sr["bibliographyAfterReopenSwitch"] == sw["bibliographyAfter"]
              and sr["librarySnapshotEqualAfterReopenSwitch"] is True
              and sr["reopenStyleSwitchedBackOk"] is True
              and sr["reopenDisplaysBack"] == exp_final_displays
              and sr["reopenBibliographyBack"] == sw["bibliographyAfterBack"]
              and sr["originalLibrarySnapshotUnchangedByReopenSwitch"] is True
              and sr["originalDocumentSnapshotUnchangedByReopenSwitch"] is True
              and res["attachmentFileUnchanged"] is True,
              {"snapshotReopen": s4_short_summary(res)["reopen"],
               "displays": sr["displays"],
               "displaysAfterReopenSwitch": sr["displaysAfterReopenSwitch"],
               "displaysBack": sr["reopenDisplaysBack"],
               "bibliographyCount": len(sr["bibliography"]),
               "locateC3": {k: sr["locateC3"].get(k) for k in
                            ("entryId", "resolvedEntryId", "redirected", "aliasChain",
                             "bibliographyItem")},
               "locateEntryRef3Citations": [c["citationId"] for c in
                                            sr["locateEntryRef3"].get("citations", [])],
               "originalUnchanged": [sr["originalLibrarySnapshotUnchangedByReopenSwitch"],
                                     sr["originalDocumentSnapshotUnchangedByReopenSwitch"]]})
        EXTRAS["s4_" + profile] = res
    except Exception as exc:
        check("S4_%s_ERROR_exception" % profile, False, {"error": repr(exc)})
    return obj


# =========================================================================
# O: office configuration switch + combined sessions
# =========================================================================
def run_office(schema, workdir, wf_s2, s4_zotero):
    extra = {}
    ws = None
    try:
        ws = OfficeSwitchWorkspace(workdir / "office-ws")
        snap0 = ws.session_snapshots()
        state0 = ws.state_summary()
        keymap0 = ws.keymap_state()
        switch_results = []
        for comp, prof in [("word", "review"), ("sheet", "formulas"), ("slides", "design")]:
            res = ws.adapter.switch_toolbar(comp, prof)
            switch_results.append({"component": comp, "profile": prof,
                                   "ok": bool(res.get("ok")),
                                   "profileNow": res.get("profile"),
                                   "stateOnly": res.get("stateOnly"),
                                   "sessionStateTouched": res.get("sessionStateTouched")})
        sc = ws.adapter.customize_shortcut("sheet", "sheet.quickSum", "Mod+Alt+Shift+Q")
        state_cfg = ws.state_summary()
        check("O01_toolbar_and_shortcut_switches_state_only_no_session_or_keymap_change",
              all(x["ok"] and x["profileNow"] == x["profile"] and x["stateOnly"] is True
                  and x["sessionStateTouched"] is False for x in switch_results)
              and sc.get("ok") and sc.get("combo") == "Mod+Alt+Shift+Q"
              and sc.get("stateOnly") is True and sc.get("keymapApplied") is False
              and ws.session_snapshots() == snap0
              and ws.keymap_state() == keymap0 == ws.initial_keymap
              and state_cfg["order"] == state0["order"]
              and state_cfg["focus"] == state0["focus"]
              and state_cfg["activeComponent"] == state0["activeComponent"]
              and state_cfg["wordCursor"] == state0["wordCursor"]
              and state_cfg["sheetSelection"] == state0["sheetSelection"]
              and state_cfg["drafts"] == state0["drafts"]
              and state_cfg["toolbars"] == {"word": "review", "sheet": "formulas",
                                            "slides": "design"}
              and state_cfg["shortcutOverrides"]["sheet"] == {"sheet.quickSum":
                                                              "Mod+Alt+Shift+Q"},
              {"switches": switch_results,
               "customShortcut": {"ok": sc.get("ok"), "combo": sc.get("combo"),
                                  "stateOnly": sc.get("stateOnly"),
                                  "keymapApplied": sc.get("keymapApplied")},
               "sessionsUnchanged": ws.session_snapshots() == snap0,
               "keymapUnchanged": ws.keymap_state() == keymap0,
               "toolbars": state_cfg["toolbars"],
               "shortcutOverrides": state_cfg["shortcutOverrides"],
               "cursorBeforeAfter": [state0["wordCursor"], state_cfg["wordCursor"]],
               "sheetSelectionBeforeAfter": [state0["sheetSelection"],
                                             state_cfg["sheetSelection"]],
               "drafts": state_cfg["drafts"]})

        # word edit -> save -> undo -> redo only touches word session/draft
        snap0_o2 = ws.session_snapshots()
        word_snap0 = snap0_o2["word"]
        sheet_snap0 = snap0_o2["sheet"]
        slides_snap0 = snap0_o2["slides"]
        cur0 = copy.deepcopy(ws.word.cursor)
        ws.focus_component("word")
        ins = ws.adapter.execute("word.insert.text", text=" 中文批注")
        save_w = ws.adapter.execute("common.save")
        drafts_w = ws.draft_states()
        undo_w = ws.adapter.execute("common.undo")
        text_after_undo = ws.word.paragraph_texts()[0]["text"]
        redo_w = ws.adapter.execute("common.redo")
        text_after_redo = ws.word.paragraph_texts()[0]["text"]
        snap_after_word = ws.session_snapshots()

        ws.focus_component("sheet")
        sel_before = ws.sheet.selection_info()
        edit_s = ws.adapter.execute("sheet.cell.edit", cell="B4", text="4")
        save_s = ws.adapter.execute("common.save")
        drafts_s = ws.draft_states()
        val_before_undo = ws.sheet.cell_value("B4")
        undo_s = ws.adapter.execute("common.undo")
        val_after_undo = ws.sheet.cell_value("B4")
        snap_after_sheet = ws.session_snapshots()

        ws.focus_component("slides")
        ins_sl = ws.adapter.execute("slides.insert", title="新增配置切换页",
                                    body="切换回归不改文字表格")
        titles_after_insert = [t["title"] for t in ws.slides.thumbnails()]
        save_sl = ws.adapter.execute("common.save")
        drafts_sl = ws.draft_states()
        undo_sl = ws.adapter.execute("common.undo")
        titles_after_undo = [t["title"] for t in ws.slides.thumbnails()]
        snap_after_slides = ws.session_snapshots()
        check("O02_focused_edit_save_undo_redo_only_targets_focused_component",
              cur0 == {"blockId": ws.word_paragraph_id, "offset": 4}
              and ins.get("ok") and save_w.get("ok")
              and save_w.get("sessionId") == "pane-word"
              and save_w.get("transactionId") == "store-draft-sess-1-1"
              and drafts_w["word"]["draftRev"] == 1
              and drafts_w["sheet"]["draftRev"] == 0 and drafts_w["slides"]["draftRev"] == 0
              and undo_w.get("ok") and undo_w.get("command") == "edit.undo"
              and text_after_undo == "实验档案 WPS 文字初始段落"
              and redo_w.get("ok") and redo_w.get("command") == "edit.redo"
              and "中文批注" in text_after_redo
              and snap_after_word["sheet"] == sheet_snap0
              and snap_after_word["slides"] == slides_snap0
              and snap_after_sheet["word"] == snap_after_word["word"]
              and snap_after_sheet["slides"] == slides_snap0
              and edit_s.get("ok") and save_s.get("ok")
              and save_s.get("sessionId") == "pane-sheet"
              and save_s.get("transactionId") == "store-draft-sess-2-1"
              and drafts_s["word"]["draftRev"] == 1
              and drafts_s["sheet"]["draftRev"] == 1 and drafts_s["slides"]["draftRev"] == 0
              and sel_before == ws.sheet.selection_info()
              and val_before_undo == 4 and undo_s.get("ok")
              and val_after_undo == 3
              and ins_sl.get("ok") and save_sl.get("ok")
              and save_sl.get("sessionId") == "pane-slides"
              and save_sl.get("transactionId") == "store-draft-sess-3-1"
              and drafts_sl["word"]["draftRev"] == 1
              and drafts_sl["sheet"]["draftRev"] == 1
              and drafts_sl["slides"]["draftRev"] == 1
              and titles_after_insert == ["初始页", "新增配置切换页"]
              and undo_sl.get("ok") and titles_after_undo == ["初始页"]
              and snap_after_slides["word"] == snap_after_sheet["word"]
              and snap_after_slides["sheet"] == snap_after_sheet["sheet"]
              and snap_after_word["word"] != word_snap0
              and undo_s.get("ok") is True,
              {"word": {"inserted": ins.get("ok"), "save": {k: save_w.get(k) for k in
                                                            ("ok", "sessionId", "transactionId",
                                                             "revision", "savedRevision")},
                        "undoText": text_after_undo, "redoText": text_after_redo,
                        "draftsAfterSave": drafts_w},
               "sheet": {"editOk": edit_s.get("ok"), "save": {k: save_s.get(k) for k in
                                                              ("ok", "sessionId", "transactionId")},
                         "selectionPreserved": sel_before == ws.sheet.selection_info(),
                         "draftsAfterSave": drafts_s,
                         "B4": [val_before_undo, val_after_undo]},
               "slides": {"insertOk": ins_sl.get("ok"),
                          "save": {k: save_sl.get(k) for k in
                                   ("ok", "sessionId", "transactionId")},
                          "draftsAfterSave": drafts_sl,
                          "titles": [titles_after_insert, titles_after_undo]}})

        resolve = ws.adapter.resolve_shortcut("sheet", "Mod+Alt+Shift+Q")
        # quickSum is read-only (no insert); selection/config/keymap must not change
        ws.focus_component("sheet")
        qs_before = ws.state_summary()
        sessions_before_qs = ws.session_snapshots()
        qs = ws.adapter.execute("sheet.quickSum")
        qs_after = ws.state_summary()
        check("O03_modified_toolbar_shortcut_resolves_and_quick_sum_read_only",
              resolve.get("ok") and resolve.get("commandId") == "sheet.quickSum"
              and ws.adapter.active_toolbar == {"word": "review", "sheet": "formulas",
                                                "slides": "design"}
              and ws.keymap_state() == keymap0
              and qs.get("ok") and qs.get("sum") == 6 and qs.get("count") == 3
              and qs.get("selection") == ws.sheet.selection_info()
              and qs.get("status") == "limited_degradation"
              and ws.session_snapshots() == sessions_before_qs
              and qs_after == qs_before,
              {"resolve": {"ok": resolve.get("ok"), "commandId": resolve.get("commandId")},
               "toolbars": dict(ws.adapter.active_toolbar),
               "quickSum": {k: qs.get(k) for k in
                            ("ok", "sum", "count", "average", "range", "sheet",
                             "status", "inserted")},
               "keymapUnchanged": ws.keymap_state() == keymap0,
               "sessionsUnchanged": ws.session_snapshots() == sessions_before_qs})

        # Combined sessions: S2 workflow grid/slides + S4 zotero document under WPS adapter
        combined = None
        if (wf_s2 is not None and getattr(wf_s2, "shell", None) is not None
                and s4_zotero is not None):
            doc = s4_zotero.document
            shell = wf_s2.shell
            combo_adapter = WpsConfigAdapter(
                sessions={"word": doc, "sheet": wf_s2.grid, "slides": wf_s2.slides},
                shell=shell)
            snap_doc = doc.snapshot_json()
            snap_grid = json.dumps(wf_s2.grid.snapshot(), ensure_ascii=False, sort_keys=True)
            snap_slides = wf_s2.slides.snapshot_json()
            order = shell.pane_order()
            focus = shell.focus_state()
            keymap = [b.combo for b in shell.keymap.bindings()]
            combo_switches = [
                combo_adapter.switch_toolbar("word", "layout"),
                combo_adapter.switch_toolbar("sheet", "data"),
                combo_adapter.switch_toolbar("slides", "insert"),
            ]
            combo_shortcut = combo_adapter.customize_shortcut(
                "word", "word.insert.text", "Mod+Alt+Shift+W")
            pagination = combo_adapter.execute("word.preview.pagination")
            chart_loc = combo_adapter.execute("slides.chart.locate",
                                              shape_id=wf_s2.frozen_chart_id)
            combined = {
                "switchesOk": all(x.get("ok") for x in combo_switches),
                "shortcutOk": bool(combo_shortcut.get("ok")),
                "shortcutCombo": combo_shortcut.get("combo"),
                "paginationOk": bool(pagination.get("ok")),
                "chartLocateOk": bool(chart_loc.get("ok")),
                "chartLocateTraceable": (chart_loc.get("sourceTrace") or {}).get("traceable"),
                "chartLocateFrozen": chart_loc.get("frozen"),
                "docUnchanged": doc.snapshot_json() == snap_doc,
                "gridUnchanged": json.dumps(wf_s2.grid.snapshot(), ensure_ascii=False,
                                            sort_keys=True) == snap_grid,
                "slidesUnchanged": wf_s2.slides.snapshot_json() == snap_slides,
                "shellOrderUnchanged": shell.pane_order() == order,
                "shellFocusUnchanged": shell.focus_state() == focus,
                "shellKeymapUnchanged": [b.combo for b in shell.keymap.bindings()] == keymap,
                "toolbars": dict(combo_adapter.active_toolbar),
            }
            check("O04_combined_s2_s4_sessions_no_cross_write_and_readonly_routes",
                  combined["switchesOk"] and combined["shortcutOk"]
                  and combined["shortcutCombo"] == "Mod+Alt+Shift+W"
                  and combined["paginationOk"] and combined["chartLocateOk"]
                  and combined["chartLocateTraceable"] is True
                  and combined["chartLocateFrozen"] is True
                  and combined["docUnchanged"] and combined["gridUnchanged"]
                  and combined["slidesUnchanged"] and combined["shellOrderUnchanged"]
                  and combined["shellFocusUnchanged"] and combined["shellKeymapUnchanged"],
                  combined)
        else:
            check("O04_combined_s2_s4_sessions_no_cross_write_and_readonly_routes",
                  False, {"error": "S2 or S4 workflow unavailable",
                          "s2Available": wf_s2 is not None,
                          "s4ZoteroAvailable": s4_zotero is not None})
        extra = {"initial": {"order": state0["order"], "focus": state0["focus"],
                             "activeComponent": state0["activeComponent"],
                             "toolbars": ws.adapter.active_toolbar,
                             "drafts": state0["drafts"]},
                 "switches": switch_results,
                 "customShortcut": {"ok": sc.get("ok"), "combo": sc.get("combo"),
                                    "keymapApplied": sc.get("keymapApplied")},
                 "draftsFinal": ws.draft_states(),
                 "stateFinal": {"order": ws.shell.pane_order(),
                                "focus": ws.shell.focus_state(),
                                "toolbars": dict(ws.adapter.active_toolbar),
                                "shortcutOverrides": {k: dict(v) for k, v in
                                                      ws.adapter.shortcut_overrides.items()},
                                "keymap": ws.keymap_state(),
                                "wordCursor": ws.word.cursor,
                                "sheetSelection": ws.sheet.selection_info(),
                                "slidesOrder": [s["slideId"] for s in ws.slides.thumbnails()]},
                 "combined": combined,
                 "storeAssets": {
                     aid: {k: ws.store.get_asset(aid).get(k) for k in
                           ("ok", "currentRevision")}
                     for aid in ("asset:demo02:word", "asset:demo02:sheet",
                                 "asset:demo02:slides")},
                 "externalReport": {"verified": ws.adapter.unverified_external_report()
                                    .get("verified")}}
    except Exception as exc:
        check("O_ERROR_exception", False, {"error": repr(exc)})
    EXTRAS["office"] = extra


def run_external(schema):
    rep = unverified_external_report()
    profiles = rep.get("profiles") or {}
    check("C01_external_reports_unverified_for_office_and_references",
          rep.get("verified") is False
          and set(profiles.keys()) == set(PROFILE_IDS)
          and all(p.get("verified") is False for p in profiles.values())
          and "EndNote" in (rep.get("softwareStatement") or "")
          and "Zotero" in (rep.get("softwareStatement") or ""),
          {"verified": rep.get("verified"), "policy": rep.get("policy"),
           "softwareStatement": rep.get("softwareStatement"),
           "profiles": {k: {"verified": v.get("verified"),
                            "desktopSoftware": v.get("desktopSoftware"),
                            "nativeLibraries": v.get("nativeLibraries")}
                        for k, v in profiles.items()}})
    ap = WpsConfigAdapter()
    wr = ap.unverified_external_report()
    check("C02_external_report_for_wps_gui_reopen_unverified",
          wr.get("verified") is False and "WPS" in (wr.get("policy") or "")
          and set((wr.get("components") or {}).keys()) == {"word", "sheet", "slides"}
          and all(c.get("verified") is False for c in (wr.get("components") or {}).values()),
          {"verified": wr.get("verified"), "policy": wr.get("policy"),
           "components": {k: {"verified": v.get("verified"),
                              "reason": v.get("reason")}
                          for k, v in (wr.get("components") or {}).items()}})
    EXTRAS["external"] = {"references": rep, "wps": wr}
    # C03 helper process cleanup verified via workflow close stats if S2 ran
    close_stats = (EXTRAS.get("s2") or {}).get("closeStats") or {}
    check("C03_imagej_helper_closed_and_no_integration_process_spawned",
          bool(close_stats)
          and close_stats.get("alive") is False
          and (close_stats.get("callCount") or 0) > 0,
          {"closeStats": close_stats})


def main():
    global WORKDIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    workdir = Path(args.workdir).resolve()
    out_dir = Path(args.out_dir).resolve()
    if workdir.exists() and any(workdir.iterdir()):
        raise SystemExit("workdir must be fresh/empty: " + str(workdir))
    if out_dir.exists() and any(out_dir.iterdir()):
        raise SystemExit("out-dir must be fresh/empty: " + str(out_dir))
    workdir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    WORKDIR = workdir
    schema = load_schema()
    run_boundary(schema)
    wf_s2 = run_s2(schema, workdir)
    s4_objs = {}
    for profile in PROFILE_IDS:
        s4_objs[profile] = run_s4(schema, workdir, profile)
    run_office(schema, workdir, wf_s2, s4_objs.get("zotero"))
    run_external(schema)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "DEMO-02", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "S2 WB image->same sheet->Prism->slides + S4 citation segment + office config switch regression (headless subset)",
        "results": RESULTS,
    }
    (out_dir / "02-demo02-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scenario_map = {
        "03-s2-image-to-slides.json": {
            "task": "DEMO-02",
            "scenario": "S2 synthetic WB images via headless ImageJ -> same MOD-A worksheet (dedup same image+ROI, cross-image same coords appended) -> pane close continue -> Prism grouped summary -> slides dynamic/frozen charts + snapshot reopen -> source move/decoy rejection/explicit reconnect",
            "result": EXTRAS.get("s2", {})},
        "04-s4-citation-segment.json": {
            "task": "DEMO-02",
            "scenario": "S4 MOD-J citation segment inside MOD-F for endnote + zotero: import/duplicate merge/undo/redo redirection -> page-locator citations -> numeric/author-year style switch isolation -> locate <-> attachments/bibliography -> snapshot reopen",
            "result": {p: EXTRAS.get("s4_" + p) for p in PROFILE_IDS}},
        "05-office-config-switch.json": {
            "task": "DEMO-02",
            "scenario": "MOD-B WpsConfigAdapter toolbar/shortcut switches state-only; focused edit/save/undo/redo isolation on real MOD-F/A/G sessions; combined S2/S4 sessions no cross-write; read-only routes",
            "result": EXTRAS.get("office", {})},
        "06-boundary-static.json": {
            "task": "DEMO-02",
            "scenario": "contracts/prestate/reference fixtures unchanged; demo/s2 static imports/tokens; helper assets and no GUI/macro API; ErrorResponse schema",
            "result": {"results": [r for r in RESULTS if r["id"].startswith("B")],
                       "prestate": {"protectedFiles": prestate().get("protectedTreeFileCount"),
                                    "referenceFixtures": len(prestate().get("referenceHashes", {}))},
                       "contractVersion": CONTRACT_VERSION}},
        "07-external-unverified.json": {
            "task": "DEMO-02",
            "scenario": "external EndNote/Zotero/WPS/Office/ImageJ desktop reopen and GUI/Office boundaries marked unverified",
            "result": EXTRAS.get("external", {})},
    }
    for name, obj in scenario_map.items():
        (out_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print("SUMMARY DEMO-02 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
