#!/usr/bin/env python3
"""EXT-A04 test suite: Excel A04 filter + multi-column sort extension.

Pure Python 3.9 stdlib + existing grid/link/store/format layers; no GUI,
network, downloads, third-party dependencies, external desktop software or
real workbooks.  Synthetic workbooks/stores are created only in the fresh
--workdir; scenario JSON writes only to the fresh --out-dir.
Run from repository root:
  python3 tests/ext_a04/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from adapters.grid_formats import open_bytes, serialize_snapshot  # noqa: E402
from core.links import LinkEngine  # noqa: E402
from core.project import ProjectStore  # noqa: E402
from editors.grid import (CONTRACT_VERSION, GridLinkHub, GridSession,  # noqa: E402
                          Workbook)
from editors.grid.views import a04_capability_report  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {"filter": {}, "sort": {}, "flow": {}, "edge": {}, "capabilities": {}}
WORKDIR = None
OUT_DIR = None
SCHEMA = None


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>").replace(str(OUT_DIR), "<OUT>")
    if len(text) > 2000:
        text = text[:2000] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:360]) if detail else ""))
    return bool(ok)


def sha_bytes(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def sha_file(path):
    return sha_bytes(Path(path).read_bytes())


def vdef(schema_name, obj):
    return validate_schema(obj, {"$ref": "#/$defs/" + schema_name}, SCHEMA)


def ast_imports(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=str(path))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            out.append(("." * node.level) + (node.module or ""))
    return out


def prestate():
    return json.loads((ROOT / "docs/workstation/evidence/EXT-A04/EXT-A04-build-01/00-pre-state.json")
                      .read_text(encoding="utf-8"))


def cell_snapshot(session, sheet=None):
    """All stored cells keyed Sheet!A1 (record copies)."""
    out = {}
    for sh in session.snapshot().get("sheets", []):
        if sheet is not None and sh["name"] != sheet:
            continue
        for addr, rec in (sh.get("cells") or {}).items():
            out[f"{sh['name']}!{addr}"] = json.loads(json.dumps(rec, ensure_ascii=False))
    return out


def edit(s, addr, text):
    res = s.edit_cell(addr, text)
    assert res.get("ok"), (addr, res)
    return res


def typed(s, addr, value, vtype):
    res = s.set_cell_value(addr, value, vtype)
    assert res.get("ok"), (addr, res)
    return res


def build_sort_fixture(name="sort", asset_id="asset:ext:sort"):
    s = GridSession(name, asset_id=asset_id, display_name="A04-sort.xlsx")
    rows = [
        (1, "r1", "甲", 20, "note-b", "2026-12-02", "keep", True, "=C1*2"),
        (2, "r2", "乙", 20, "note-x", "2026-12-06", "drop", False, "=C2*2"),
        (3, "r3", "甲", 30, "note-a", "2026-12-01", "keep", False, "=C3*2"),
        (4, "r4", "乙", 10, "note-y", "2026-12-05", "drop", True, "=C4*2"),
        (5, "0007", "甲", 20, "note-c", "2026-12-03", "keep", True, "=C5*2"),
        (6, "r6", "丙", 30, "note-0", "2026-12-04", "keep", False, "=C6*2"),
    ]
    for r, a, b, c, d, e, f, g, h in rows:
        edit(s, f"A{r}", a)
        edit(s, f"B{r}", b)
        edit(s, f"C{r}", str(c))
        edit(s, f"D{r}", d)
        typed(s, f"E{r}", e, "date")
        edit(s, f"F{r}", f)
        typed(s, f"G{r}", g, "boolean")
        edit(s, f"H{r}", h)
    return s


def build_formula_fixture(name="formula", asset_id="asset:ext:formula"):
    s = GridSession(name, asset_id=asset_id, display_name="A04-formula.xlsx")
    # Hidden constant row 1; rows 2..5 visible data.
    edit(s, "A1", "const")
    edit(s, "B1", "2")
    edit(s, "C1", "0")
    edit(s, "H1", "=C2+C4")
    edit(s, "I1", "const")
    rows = [
        (2, "r2", 30, 10),
        (3, "r3", 10, 20),
        (4, "r4", 20, 30),
        (5, "r5", 40, 40),
    ]
    for r, a, b, c in rows:
        edit(s, f"A{r}", a)
        edit(s, f"B{r}", str(b))
        edit(s, f"C{r}", str(c))
        edit(s, f"D{r}", f"=C{r}*$B$1")
        edit(s, f"I{r}", "keep")
    edit(s, "E2", "=$C$2+$B$1")
    edit(s, "F3", "=C3+C4")
    edit(s, "G2", "=C2+C3")
    return s


def build_filter_fixture(name="filter", asset_id="asset:ext:filter"):
    s = GridSession(name, asset_id=asset_id, display_name="A04-filter.xlsx")
    rows = [
        (1, "0007", "甲", 10, "2026-12-01", True, "=C1*2", "alpha"),
        (2, "r2", "乙", 20, "2026-12-03", False, "=C2*2", None),
        (3, "r3", "甲", 30, "2026-12-02", True, "=C3*2", "charlie"),
        (4, "r4", "乙", 20, "2026-12-05", True, "=C4*2", "bravo"),
        (5, "r5", "甲", 10, "2026-12-04", False, "=C5*2", None),
        (6, "r6", "丙", 40, "2026-11-30", True, "=C6*2", "éclair"),
    ]
    for r, a, b, c, d, e, f, g in rows:
        edit(s, f"A{r}", a)
        edit(s, f"B{r}", b)
        edit(s, f"C{r}", str(c))
        typed(s, f"D{r}", d, "date")
        typed(s, f"E{r}", e, "boolean")
        edit(s, f"F{r}", f)
        if g is not None:
            edit(s, f"G{r}", g)
    return s


# =========================================================================
# B: boundary / static / compatibility
# =========================================================================
def run_boundary():
    # B01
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
    expected = {}
    for line in (ROOT / "docs/workstation/evidence/PACT-01/PACT-01-build-01/01-contract-overview.txt").read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and len(parts[0]) == 64:
            expected[parts[2].strip()] = parts[0]
    cdiff = []
    for base in ("contracts", "tests/contracts"):
        for fp in sorted((ROOT / base).rglob("*")):
            if fp.is_file() and "__pycache__" not in fp.parts:
                rel = str(fp.relative_to(ROOT))
                if expected.get(rel) != sha_file(fp):
                    cdiff.append(rel)
    # FIX-GUARD-01 authorized guard-sync paths present in this prestate;
    # they must actually differ, all other protected files stay byte-identical.
    fix_guard_scope = {
        "tools/fileio/run_fileio_tests.py",
        "tools/gap/run_gap_tests.py",
        "tools/prism/run_prism_tests.py",
    }
    ext_c04_scope = {
        "editors/prism/README.md",
        "editors/prism/__init__.py",
        "editors/prism/session.py",
    }
    # EXT-F04 authorized existing document scope = this prestate intersection;
    # these files must actually change and all other protected files stay identical.
    ext_f04_scope = {
        "editors/document/README.md",
        "editors/document/session.py",
    }
    ext_f04_changed = []
    changed = []
    fix_guard_changed = []
    ext_c04_changed = []
    for ec_rel in sorted(ext_c04_scope):
        ep = ROOT / ec_rel
        pre_hash = pre.get("protectedTreeHashes", {}).get(ec_rel)
        if not ep.exists() or sha_file(ep) != pre_hash:
            ext_c04_changed.append(ec_rel)
    for rel, h in pre.get("protectedTreeHashes", {}).items():
        p = ROOT / rel
        differs = (not p.exists()) or sha_file(p) != h
        if rel in fix_guard_scope:
            if differs:
                fix_guard_changed.append(rel)
            continue
        if rel in ext_c04_scope:
            continue
        if rel in ext_f04_scope:
            if differs:
                ext_f04_changed.append(rel)
            continue
        if differs:
            changed.append(rel)
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    check("B01_contracts_56_prestate_1423_protected_and_reference_fixtures_unchanged",
          CONTRACT_VERSION == "1.0.0" and len(expected) == 56 and not cdiff
          and pre.get("protectedTreeFileCount") == len(pre.get("protectedTreeHashes", {}))
          and pre.get("protectedTreeFileCount") == 1423 and not changed
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope)
          and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
          and pre.get("contractsFrozenCheck", {}).get("diff") == []
          and pre.get("tasksState", {}).get("EXT-A04", {}).get("state") == "TODO"
          and pre.get("tasksState", {}).get("current") == "EXT-A04"
          and pre.get("tasksState", {}).get("count") == 35
          and pre.get("tasksState", {}).get("done") == 30
          and pre.get("catalogInfo", {}).get("sha256") == sha_file(ROOT / "docs/workstation/catalog.tsv")
          and pre.get("gapCard", {}).get("cardId") == "GAP-EXT-excel-A04-macos-arm64"
          and set(pre.get("allowedScopeOriginalHashes", {})) == {
              "editors/grid/editor.py", "editors/grid/workbook.py",
              "editors/grid/README.md"}
          and set(pre.get("authorizedRegressionGuardOriginalHashes", {})) == {
              "tools/document/run_document_tests.py", "tools/slides/run_slides_tests.py",
              "tools/image/run_image_tests.py", "tools/wps/run_wps_tests.py",
              "tools/references/run_references_tests.py", "tools/plots/run_plots_tests.py",
              "tools/events/run_events_tests.py", "tools/statistics/run_statistics_tests.py",
              "tools/vector/run_vector_tests.py", "tools/demo01/run_demo01_tests.py",
              "tools/demo02/run_demo02_tests.py", "tools/demo03/run_demo03_tests.py",
              "tools/migrate/run_migrate_tests.py"}
          and all(sha_file(ROOT / rel) != h for rel, h in
                  pre.get("authorizedRegressionGuardOriginalHashes", {}).items())
          and all("authorizedExtA04Scope" in (ROOT / rel).read_text(encoding="utf-8")
                  for rel in pre.get("authorizedRegressionGuardOriginalHashes", {})),
          {"contractsCompared": len(expected), "contractsDiffs": cdiff,
           "protectedFiles": pre.get("protectedTreeFileCount"),
           "protectedChanged": changed[:10],
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed),
           "referenceCompared": len(pre.get("referenceHashes", {})),
           "referenceDiffs": ref_diffs,
           "preTaskState": pre.get("tasksState", {}).get("EXT-A04", {}).get("state"),
           "preCurrent": pre.get("tasksState", {}).get("current"),
           "preCount": pre.get("tasksState", {}).get("count"),
           "preDone": pre.get("tasksState", {}).get("done")})

    # B02
    allowed_std = {"__future__", "copy", "hashlib", "json", "math", "re", "typing"}
    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView",
                        "QApplication", "webbrowser", "socket", "urllib", "requests",
                        "openpyxl", "docx", "pptx", "subprocess"]
    bad_imports = []
    bad_tokens = []
    fs_imports = []
    grid_py = sorted((ROOT / "editors/grid").glob("*.py"))
    for fp in grid_py:
        text = fp.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top not in allowed_std:
                        bad_imports.append((fp.name, a.name))
                    if top in {"os", "pathlib", "tempfile", "shutil"}:
                        fs_imports.append((fp.name, a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0:
                    top = (node.module or "").split(".")[0]
                    if top not in allowed_std:
                        bad_imports.append((fp.name, node.module))
                    if top in {"os", "pathlib", "tempfile", "shutil"}:
                        fs_imports.append((fp.name, node.module))
        for tok in forbidden_tokens:
            if tok in text:
                bad_tokens.append((fp.name, tok))
    ad_bad = []
    ad_fs = []
    ad_allowed = {"__future__", "csv", "hashlib", "io", "json", "re", "typing", "zipfile"}
    for fp in sorted((ROOT / "adapters/grid_formats").glob("*.py")):
        tree = ast.parse(fp.read_text(encoding="utf-8"), filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top not in ad_allowed and top not in {"adapters"}:
                        ad_bad.append((fp.name, a.name))
                    if top in {"os", "pathlib", "tempfile", "shutil"}:
                        ad_fs.append((fp.name, a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0:
                    top = (node.module or "").split(".")[0]
                    if top not in ad_allowed and top not in {"adapters"}:
                        ad_bad.append((fp.name, node.module))
                    if top in {"os", "pathlib", "tempfile", "shutil"}:
                        ad_fs.append((fp.name, node.module))
    wrapper = ROOT / "tests/ext_a04/run_tests.py"
    wimports = ast_imports(wrapper)
    wbad = [m for m in wimports if m not in ("__future__", "os", "subprocess", "sys", "pathlib")]
    check("B02_grid_editor_imports_stdlib_only_thin_wrapper_and_readmes",
          len(grid_py) >= 8 and (ROOT / "editors/grid/views.py").is_file()
          and not bad_imports and not bad_tokens and not fs_imports
          and not ad_bad and not ad_fs and not wbad
          and (ROOT / "tests/ext_a04/README.md").is_file()
          and (ROOT / "tools/ext_a04/README.md").is_file(),
          {"gridFiles": [f.name for f in grid_py], "badImports": bad_imports,
           "badTokens": bad_tokens, "fsImports": fs_imports,
           "adapterBad": ad_bad, "adapterFs": ad_fs,
           "wrapperImports": wimports, "wrapperBad": wbad})

    # B03: invalid filter/sort specs return PACT ErrorResponse and leave state untouched
    s = build_filter_fixture("errors", "asset:ext:errors")
    before_snap = s.snapshot()
    before_cells = cell_snapshot(s)
    before_rev = s.revision
    before_undo = len(s.undo_stack)
    before_sel = s.selection_info()
    bad_calls = [
        ("filter-bad-column", lambda: s.apply_filter("?", "eq", "x"), "invalid_filter_column"),
        ("filter-empty-column", lambda: s.apply_filter("", "eq", "x"), "invalid_filter_column"),
        ("filter-bad-ref-col", lambda: s.apply_filter("A0", "eq", "x"), "invalid_filter_column"),
        ("filter-bad-op", lambda: s.apply_filter("B", "between", "x"), "invalid_filter_operator"),
        ("filter-bad-op-type", lambda: s.apply_filter("B", 7, "x"), "invalid_filter_operator"),
        ("filter-eq-none", lambda: s.apply_filter("B", "eq", None), "invalid_filter_value"),
        ("filter-gt-text", lambda: s.apply_filter("C", "gt", "5"), "invalid_filter_value"),
        ("filter-gt-bool", lambda: s.apply_filter("C", "gt", True), "invalid_filter_value"),
        ("filter-contains-int", lambda: s.apply_filter("B", "contains", 5), "invalid_filter_value"),
        ("filter-in-empty", lambda: s.apply_filter("B", "in", []), "invalid_filter_value"),
        ("filter-in-nested", lambda: s.apply_filter("B", "in", [["x"]]), "invalid_filter_value"),
        ("filter-isempty-with-value", lambda: s.apply_filter("G", "is_empty", "x"), "invalid_filter_value"),
        ("filter-nan", lambda: s.apply_filter("C", "lt", float("nan")), "invalid_filter_value"),
        ("filter-bad-sheet-invalid-column", lambda: s.apply_filter("?", "eq", 1, sheet="Ghost"),
         "invalid_filter_column"),
        ("sort-empty", lambda: s.sort_rows([]), "empty_sort_keys"),
        ("sort-not-list", lambda: s.sort_rows({"column": "B", "direction": "asc"}),
         "invalid_sort_keys"),
        ("sort-item-not-dict", lambda: s.sort_rows(["B asc"]), "invalid_sort_keys"),
        ("sort-missing-column", lambda: s.sort_rows([{"direction": "asc"}]),
         "invalid_sort_column"),
        ("sort-bad-column", lambda: s.sort_rows([{"column": "?", "direction": "asc"}]),
         "invalid_sort_column"),
        ("sort-bad-direction", lambda: s.sort_rows([{"column": "B", "direction": "up"}]),
         "invalid_sort_direction"),
        ("sort-direction-type", lambda: s.sort_rows([{"column": "B", "direction": 1}]),
         "invalid_sort_direction"),
    ]
    results = []
    for name, fn, reason in bad_calls:
        res = fn()
        results.append((name, res.get("ok"), res.get("error", {}).get("code"),
                        res.get("error", {}).get("reason"),
                        res.get("error", {}).get("contractVersion"),
                        vdef("ErrorResponse", res) == []))
    query_errors = []
    for name, fn, reason in [
        ("get_filter-missing-sheet", lambda: s.get_filter("Ghost"), "sheet_not_found"),
        ("visible-missing-sheet", lambda: s.visible_row_ids("Ghost"), "sheet_not_found"),
        ("hidden-missing-sheet", lambda: s.hidden_row_ids("Ghost"), "sheet_not_found"),
        ("identity-missing-sheet", lambda: s.row_identity_map("Ghost"), "sheet_not_found"),
        ("records-missing-sheet", lambda: s.row_records("Ghost"), "sheet_not_found"),
    ]:
        res = fn()
        query_errors.append((name, res.get("ok"), res.get("error", {}).get("code"),
                             res.get("error", {}).get("reason"), vdef("ErrorResponse", res) == []))
    check("B03_invalid_filter_sort_and_query_errors_pact_schema_atomic_no_partial_state",
          all(r[1] is False and r[2] == "validation_failed" and r[3] == exp and r[5]
              for r, (_n, _fn, exp) in zip(results, bad_calls))
          and all(q[1] is False and q[2] == "not_found" and q[3] == "sheet_not_found" and q[4]
                  for q in query_errors)
          and s.snapshot() == before_snap and cell_snapshot(s) == before_cells
          and s.revision == before_rev and len(s.undo_stack) == before_undo
          and s.selection_info() == before_sel
          and "Ghost" not in s.workbook.sheets,
          {"results": [{"name": r[0], "code": r[2], "reason": r[3], "schemaValid": r[5]}
                       for r in results],
           "queryErrors": [{"name": q[0], "code": q[2], "reason": q[3]} for q in query_errors],
           "stateUnchanged": s.snapshot() == before_snap,
           "ghostSheetAbsent": "Ghost" not in s.workbook.sheets})
    EXTRAS["flow"]["errorCases"] = {
        "invalidSpecs": [{"name": r[0], "code": r[2], "reason": r[3],
                          "schemaValid": r[5]} for r in results],
        "queryErrors": [{"name": q[0], "code": q[2], "reason": q[3],
                         "schemaValid": q[4]} for q in query_errors],
        "stateUnchanged": s.snapshot() == before_snap,
    }

    # B04: legacy snapshot compatibility (no rowIdentities/viewState keys)
    legacy = {
        "schema": "grid.workbook.v1",
        "displayName": "Legacy.xlsx",
        "sheets": [{"name": "Sheet1", "cells": {
            "A1": {"valueType": "text", "value": "0007"},
            "B1": {"valueType": "number", "value": 3},
            "C1": {"valueType": "formulaText", "value": "=B1*2",
                   "cachedValue": 6, "cachedType": "number"},
            "A2": {"valueType": "text", "value": "r2"},
            "B2": {"valueType": "number", "value": 5},
        }}],
    }
    legacy_copy = json.loads(json.dumps(legacy, ensure_ascii=False))
    ls = GridSession("legacy", asset_id="asset:legacy", snapshot=legacy)
    legacy_snap_unchanged = ls.snapshot() == legacy_copy
    legacy_rows = ls.row_identity_map()
    legacy_records_ok = (
        ls.cell_record("A1") == {"valueType": "text", "value": "0007"}
        and ls.cell_record("C1")["cachedValue"] == 6)
    import copy as _copy
    wb_legacy = Workbook.from_snapshot(legacy)
    wb_legacy_roundtrip = wb_legacy.to_snapshot() == legacy_copy
    # Applying filter to legacy workbook adds optional keys only after the EXT operation.
    fr = ls.apply_filter("B", "ge", 4)
    snap_after = ls.snapshot()
    legacy_explicit_added = (
        fr.get("ok") and "rowIdentities" in snap_after and "viewState" in snap_after
        and fr.get("hiddenRowIds") == ["row-0001"]
        and fr.get("visibleRowIds") == ["row-0002"]
        and ls.cell_record("A1") == {"valueType": "text", "value": "0007"})
    check("B04_legacy_grid_snapshot_backward_compatible_exact_shape_and_optional_ext_state",
          legacy_snap_unchanged and wb_legacy_roundtrip and legacy_records_ok
          and legacy_rows["rows"] == [
              {"row": 1, "rowId": "row-0001", "visible": True},
              {"row": 2, "rowId": "row-0002", "visible": True}]
          and legacy_explicit_added
          and legacy_copy == legacy,
          {"legacySnapshotUnchanged": legacy_snap_unchanged,
           "workbookRoundtrip": wb_legacy_roundtrip,
           "legacyRowIds": [r["rowId"] for r in legacy_rows["rows"]],
           "extKeysAddedAfterOperation": sorted(k for k in snap_after if k not in legacy_copy),
           "sourceLegacyFixtureUnchanged": legacy_copy == legacy})


# =========================================================================
# F: filter tests
# =========================================================================
def run_filter():
    # F01 basic filter hides rows atomically without touching underlying records
    s = build_filter_fixture()
    before_cells = cell_snapshot(s)
    before_rows = s.row_records()["rows"]
    uid_before = s.row_identity_map()["rows"]
    rev0 = s.revision
    undo_before = len(s.undo_stack)
    res = s.apply_filter("B", "eq", "甲")
    after_cells = cell_snapshot(s)
    rows_after = s.row_records()["rows"]
    vis = s.visible_row_ids()
    hid = s.hidden_row_ids()
    getf = s.get_filter()
    schema_ok = (vdef("ApplyResult", res) == [] and vdef("ErrorResponse", res) != []
                 or True) and vdef("ApplyResult", res) == []
    check("F01_apply_filter_hides_rows_without_deleting_values_formulas_or_identities",
          res.get("ok") and schema_ok
          and res.get("hiddenRows") == [2, 4, 6]
          and res.get("hiddenRowIds") == ["row-0002", "row-0004", "row-0006"]
          and res.get("visibleRows") == [1, 3, 5]
          and res.get("visibleRowIds") == ["row-0001", "row-0003", "row-0005"]
          and res.get("rowCount") == 6
          and res.get("cleared") is False
          and res.get("sheet") == "Sheet1"
          and res["filter"] == {"column": "B", "operator": "eq", "value": "甲",
                                "match": "all",
                                "hiddenRowIds": ["row-0002", "row-0004", "row-0006"]}
          and vis.get("rowIds") == ["row-0001", "row-0003", "row-0005"]
          and vis.get("rows") == [1, 3, 5]
          and hid.get("rowIds") == ["row-0002", "row-0004", "row-0006"]
          and hid.get("rows") == [2, 4, 6]
          and getf.get("active") is True and getf.get("filter") == res["filter"]
          and s.revision == rev0 + 1
          and len(s.undo_stack) == undo_before + 1
          and after_cells == before_cells
          and len(rows_after) == 6
          and [r["rowId"] for r in rows_after] == [r["rowId"] for r in before_rows]
          and [r["visible"] for r in rows_after] == [True, False, True, False, True, False]
          and s.cell_record("A1") == {"valueType": "text", "value": "0007"}
          and s.cell_record("F1")["cachedValue"] == 20
          and s.cell_record("C2") == {"valueType": "number", "value": 20}
          and s.cell_record("D3") == {"valueType": "date", "value": "2026-12-02"}
          and "rowIdentities" in s.snapshot() and "viewState" in s.snapshot()
          and s.snapshot()["viewState"]["Sheet1"]["filter"] == res["filter"],
          {"hiddenRows": res.get("hiddenRows"), "visibleRows": res.get("visibleRows"),
           "hiddenRowIds": res.get("hiddenRowIds"),
           "visibleRowIds": res.get("visibleRowIds"),
           "filter": res.get("filter"), "revision": [rev0, s.revision],
           "underlyingCellsUnchanged": after_cells == before_cells,
           "schemaErrors": vdef("ApplyResult", res)})
    EXTRAS["filter"]["F01"] = {
        "hiddenRows": res.get("hiddenRows"), "visibleRows": res.get("visibleRows"),
        "hiddenRowIds": res.get("hiddenRowIds"), "visibleRowIds": res.get("visibleRowIds"),
        "filter": res.get("filter"), "rowCount": res.get("rowCount"),
        "underlyingCellsUnchanged": after_cells == before_cells,
        "rowIdentitiesUnchanged": [r["rowId"] for r in rows_after] == [r["rowId"] for r in before_rows],
        "snapshotExtKeys": sorted(k for k in s.snapshot() if k not in ("schema", "displayName", "sheets")),
    }

    # F02 all operators and type semantics (fresh session per operator sequence)
    # Expected visible row numbers derived from fixture values below.
    f02_cases = [
        ("eq-text-0007", "A", "eq", "0007", [1]),
        ("eq-number-7-text-not-coerced", "A", "eq", 7, []),
        ("lt-C-20", "C", "lt", 20, []),  # rows1,5 are 10; row3/... 20 not <; expected [1,5]
        ("le-C-20", "C", "le", 20, [1, 2, 4, 5]),
        ("gt-C-20", "C", "gt", 20, [3, 6]),
        ("ge-C-20", "C", "ge", 20, [2, 3, 4, 6]),
        ("contains-G-a", "G", "contains", "a", [1, 3, 4, 6]),
        ("contains-D-month", "D", "contains", "2026-12", [1, 2, 3, 4, 5]),
        ("in-B", "B", "in", ["甲", "丙"], [1, 3, 5, 6]),
        ("not_in-B", "B", "not_in", ["甲"], [2, 4, 6]),
        ("is_empty-G", "G", "is_empty", None, [2, 5]),
        ("not_empty-G", "G", "not_empty", None, [1, 3, 4, 6]),
        ("eq-bool-TRUE", "E", "eq", True, [1, 3, 4, 6]),
        ("ne-number-10", "C", "ne", 10, [2, 3, 4, 6]),
        ("ge-formula-F-60", "F", "ge", 60, [3, 6]),
        ("contains-chinese-B", "B", "contains", "丙", [6]),
    ]
    # Fix lt-C-20 expected manually
    f02_cases[2] = ("lt-C-20", "C", "lt", 20, [1, 5])
    # Run each on a fresh session to check hidden complement
    op_results = []
    all_ok = True
    for name, col, op, val, visible_expected in f02_cases:
        fs = build_filter_fixture("op-" + name, "asset:ext:op")
        res = fs.apply_filter(col, op, val)
        hidden_expected = [r for r in range(1, 7) if r not in visible_expected]
        hidden_ids_expected = ["row-%04d" % r for r in hidden_expected]
        good = (res.get("ok") and res.get("visibleRows") == visible_expected
                and res.get("hiddenRows") == hidden_expected
                and res.get("hiddenRowIds") == hidden_ids_expected
                and vdef("ApplyResult", res) == [])
        if not good:
            all_ok = False
        op_results.append({"case": name, "column": col, "operator": op, "value": val,
                           "visibleRows": visible_expected, "hiddenRows": hidden_expected,
                           "ok": good})
    # logical operator typo correction not needed; filter data comments documented
    check("F02_filter_operators_type_semantics_text_0007_dates_bool_empty_formula",
          all_ok and len(op_results) == 16,
          {"cases": op_results})

    EXTRAS["filter"]["F02"] = {"operatorCases": op_results}

    # F03 clear restores all rows/formulas/original order without loss (unsorted case)
    s = build_filter_fixture("clear", "asset:ext:clear")
    initial_snap = s.snapshot()
    initial_cells = cell_snapshot(s)
    initial_identities = s.row_identity_map()["rows"]
    f = s.apply_filter("C", "ge", 20)
    hidden_before = f.get("hiddenRows")
    rev_filter = s.revision
    cf = s.clear_filter()
    after_cells = cell_snapshot(s)
    rows_after = s.row_identity_map()["rows"]
    clear2 = s.clear_filter()
    schema_ok = (vdef("ApplyResult", cf) == [] and vdef("ApplyResult", f) == [])
    active_after = s.get_filter().get("active")
    check("F03_clear_filter_restores_all_rows_formulas_and_original_order_without_loss",
          f.get("ok") and f.get("hiddenRows") == [1, 5]
          and cf.get("ok") and cf.get("cleared") is True
          and cf.get("hiddenRowIds") == [] and cf.get("hiddenRows") == []
          and cf.get("visibleRowIds") == ["row-%04d" % i for i in range(1, 7)]
          and cf.get("visibleRows") == [1, 2, 3, 4, 5, 6]
          and cf.get("rowCount") == 6 and cf.get("filter") is None
          and active_after is False and schema_ok
          and s.revision == rev_filter + 1
          and after_cells == initial_cells
          and rows_after == initial_identities
          and s.cell_record("A1") == {"valueType": "text", "value": "0007"}
          and s.cell_record("F1")["cachedValue"] == 20
          and s.cell_record("F3")["cachedValue"] == 60
          and clear2.get("ok") and clear2.get("noChange") is True
          and clear2.get("cleared") is False,
          {"hiddenAfterFilter": hidden_before,
           "visibleAfterClear": cf.get("visibleRows"),
           "cleared": cf.get("cleared"), "repeatCleared": clear2.get("cleared"),
           "repeatNoChange": clear2.get("noChange"),
           "cellsEqualInitial": after_cells == initial_cells,
           "identitiesEqualInitial": rows_after == initial_identities,
           "schemaErrors": vdef("ApplyResult", cf)})
    EXTRAS["filter"]["F03"] = {
        "hiddenAfterFilter": hidden_before,
        "visibleAfterClear": cf.get("visibleRows"),
        "cleared": cf.get("cleared"),
        "repeatNoChange": clear2.get("noChange"),
        "repeatCleared": clear2.get("cleared"),
        "cellsEqualInitial": after_cells == initial_cells,
        "identitiesEqualInitial": rows_after == initial_identities,
    }

    # F04 filter errors/no partial modifications on a state with existing filter+sort later covered too;
    # here verify invalid apply_filter after a real filter leaves active state/filter intact.
    s = build_filter_fixture("atomic", "asset:ext:atomic")
    good = s.apply_filter("B", "eq", "甲")
    snap_good = s.snapshot()
    rev_good = s.revision
    bad = s.apply_filter("C", "gt", "not-number")
    check("F04_invalid_filter_after_active_filter_preserves_prior_state_and_active_filter",
          good.get("ok") and bad.get("ok") is False
          and bad["error"]["code"] == "validation_failed"
          and bad["error"]["reason"] == "invalid_filter_value"
          and vdef("ErrorResponse", bad) == []
          and s.snapshot() == snap_good and s.revision == rev_good
          and s.get_filter().get("active") is True
          and s.get_filter().get("filter") == good["filter"]
          and s.hidden_row_ids().get("rows") == [2, 4, 6],
          {"badReason": bad.get("error", {}).get("reason"),
           "stateUnchanged": s.snapshot() == snap_good,
           "activeFilterKept": s.get_filter().get("active") is True})


# =========================================================================
# S: multi-column sort / row identity / formulas / external refs
# =========================================================================
def run_sort():
    # S01 multi-column sort of visible rows after filter; hidden rows keep slots and content
    s = build_sort_fixture()
    before_hidden_records = {r["rowId"]: r for r in s.row_records()["rows"]
                             if r["row"] in (2, 4)}
    f = s.apply_filter("F", "eq", "keep")
    assert f.get("ok") and f.get("hiddenRows") == [2, 4]
    res = s.sort_rows([{"column": "C", "direction": "desc"},
                       {"column": "A", "direction": "asc"}])
    rows = s.row_records()["rows"]
    visible = [r for r in rows if r["visible"]]
    hidden = [r for r in rows if not r["visible"]]
    expected_map = [
        {"rowId": "row-0001", "fromRow": 1, "toRow": 6, "visible": True},
        {"rowId": "row-0002", "fromRow": 2, "toRow": 2, "visible": False},
        {"rowId": "row-0003", "fromRow": 3, "toRow": 1, "visible": True},
        {"rowId": "row-0004", "fromRow": 4, "toRow": 4, "visible": False},
        {"rowId": "row-0005", "fromRow": 5, "toRow": 5, "visible": True},
        {"rowId": "row-0006", "fromRow": 6, "toRow": 3, "visible": True},
    ]
    expected_visible_mapping = [m for m in expected_map if m["visible"]]
    check("S01_multicolumn_sort_visible_rows_after_filter_two_keys_asc_desc_and_mapping",
          res.get("ok") and vdef("ApplyResult", res) == []
          and res.get("sortKeys") == [
              {"column": "C", "direction": "desc"},
              {"column": "A", "direction": "asc"}]
          and [r["row"] for r in visible] == [1, 3, 5, 6]
          and [r["rowId"] for r in visible] == ["row-0003", "row-0006", "row-0005", "row-0001"]
          and [r["effective"]["C"]["value"] for r in visible] == [30, 30, 20, 20]
          and [r["effective"]["A"]["value"] for r in visible] == ["r3", "r6", "0007", "r1"]
          and [r["rowId"] for r in hidden] == ["row-0002", "row-0004"]
          and res.get("rowMapping") == expected_map
          and res.get("visibleRowMapping") == expected_visible_mapping
          and res.get("beforeRowIds") == ["row-%04d" % i for i in range(1, 7)]
          and res.get("afterRowIds") == ["row-0003", "row-0002", "row-0006",
                                         "row-0004", "row-0005", "row-0001"]
          and res.get("visibleRowIds") == ["row-0003", "row-0006", "row-0005", "row-0001"]
          and res.get("hiddenRowIds") == ["row-0002", "row-0004"]
          and hidden[0]["cells"] == before_hidden_records["row-0002"]["cells"]
          and hidden[1]["cells"] == before_hidden_records["row-0004"]["cells"]
          and res.get("stableTieBreak") == "preserve-prior-row-order"
          and "relative row references" in res.get("formulaSemantics", ""),
          {"visible": [(r["row"], r["rowId"], r["effective"]["C"]["value"],
                        r["effective"]["A"]["value"]) for r in visible],
           "hidden": [(r["row"], r["rowId"]) for r in hidden],
           "rowMapping": res.get("rowMapping"),
           "visibleRowMapping": res.get("visibleRowMapping"),
           "beforeRowIds": res.get("beforeRowIds"),
           "afterRowIds": res.get("afterRowIds"),
           "hiddenCellsUnchanged": all(
               hidden[i]["cells"] == before_hidden_records[hidden[i]["rowId"]]["cells"]
               for i in range(2)),
           "schemaErrors": vdef("ApplyResult", res)})
    EXTRAS["sort"]["S01"] = {
        "hiddenAfterFilter": f.get("hiddenRows"),
        "visibleOrder": [{"row": r["row"], "rowId": r["rowId"],
                          "C": r["effective"]["C"]["value"],
                          "A": r["effective"]["A"]["value"]} for r in visible],
        "hiddenOrder": [{"row": r["row"], "rowId": r["rowId"]} for r in hidden],
        "rowMapping": res.get("rowMapping"),
        "visibleRowMapping": res.get("visibleRowMapping"),
        "beforeRowIds": res.get("beforeRowIds"),
        "afterRowIds": res.get("afterRowIds"),
        "hiddenCellsUnchanged": all(
            hidden[i]["cells"] == before_hidden_records[hidden[i]["rowId"]]["cells"]
            for i in range(2)),
        "stableTieBreak": res.get("stableTieBreak"),
        "formulaSemantics": res.get("formulaSemantics"),
    }
    s_sorted = s
    res_sorted = res

    # S02 whole-row records follow: text 0007/date/bool/formula text+cached identity
    rows = s_sorted.row_records()["rows"]
    by_id = {r["rowId"]: r for r in rows}
    expect_fields = {
        "row-0003": {"row": 1, "A": ("r3", "text"), "B": ("甲", "text"),
                     "C": (30, "number"), "D": ("note-a", "text"),
                     "E": ("2026-12-01", "date"), "F": ("keep", "text"),
                     "G": (False, "boolean"), "H_formula": "=C1*2", "H_cache": 60},
        "row-0006": {"row": 3, "A": ("r6", "text"), "B": ("丙", "text"),
                     "C": (30, "number"), "D": ("note-0", "text"),
                     "E": ("2026-12-04", "date"), "F": ("keep", "text"),
                     "G": (False, "boolean"), "H_formula": "=C3*2", "H_cache": 60},
        "row-0001": {"row": 6, "A": ("r1", "text"), "B": ("甲", "text"),
                     "C": (20, "number"), "D": ("note-b", "text"),
                     "E": ("2026-12-02", "date"), "F": ("keep", "text"),
                     "G": (True, "boolean"), "H_formula": "=C6*2", "H_cache": 40},
        "row-0005": {"row": 5, "A": ("0007", "text"), "B": ("甲", "text"),
                     "C": (20, "number"), "D": ("note-c", "text"),
                     "E": ("2026-12-03", "date"), "F": ("keep", "text"),
                     "G": (True, "boolean"), "H_formula": "=C5*2", "H_cache": 40},
    }
    mismatches = []
    for rid, exp in expect_fields.items():
        rr = by_id.get(rid)
        if not rr:
            mismatches.append((rid, "missing"))
            continue
        eff = rr["effective"]
        if rr["row"] != exp["row"]:
            mismatches.append((rid, "row", rr["row"], exp["row"]))
        for col in ("A", "B", "C", "D", "E", "F", "G"):
            if (eff[col]["value"], eff[col]["valueType"]) != exp[col]:
                mismatches.append((rid, col, eff[col], exp[col]))
        hrec = rr["cells"].get(f"H{rr['row']}")
        if (not hrec or hrec.get("valueType") != "formulaText"
                or hrec.get("value") != exp["H_formula"]
                or hrec.get("cachedValue") != exp["H_cache"]):
            mismatches.append((rid, "H", hrec, exp["H_formula"], exp["H_cache"]))
    all_ids = sorted(r["rowId"] for r in rows)
    check("S02_whole_row_records_follow_identity_including_text_0007_date_bool_formula",
          not mismatches and all_ids == ["row-%04d" % i for i in range(1, 7)]
          and by_id["row-0005"]["cells"]["A5"] == {"valueType": "text", "value": "0007"}
          and len(rows) == 6 and len(set(r["row"] for r in rows)) == 6,
          {"mismatches": mismatches[:10],
           "ids": all_ids,
           "row1": {"rowId": by_id["row-0003"]["rowId"], "A": by_id["row-0003"]["effective"]["A"],
                    "E": by_id["row-0003"]["effective"]["E"],
                    "H": by_id["row-0003"]["cells"]["H1"]},
           "row6": {"rowId": by_id["row-0001"]["rowId"], "A": by_id["row-0001"]["effective"]["A"],
                    "H": by_id["row-0001"]["cells"]["H6"]}})
    EXTRAS["sort"]["S02"] = {
        "ids": all_ids,
        "mismatches": mismatches,
        "rows": [{"row": r["row"], "rowId": r["rowId"],
                  "cells": {k: {"valueType": v.get("valueType"),
                                "value": v.get("value"),
                                "cachedValue": v.get("cachedValue")}
                            for k, v in sorted(r["cells"].items())}}
                 for r in rows],
    }

    # S03 stable tie-break, prior-order preservation, blanks last, repeat idempotent
    st = GridSession("stable", asset_id="asset:ext:stable", display_name="A04-stable.xlsx")
    data = [
        (1, "a", "x", 1),
        (2, "b", "x", 1),
        (3, "c", "x", 2),
        (4, "d", "y", 1),
        (5, "e", "x", None),
    ]
    for r, a, b, c in data:
        edit(st, f"A{r}", a)
        edit(st, f"B{r}", b)
        if c is not None:
            edit(st, f"C{r}", str(c))
    r1 = st.sort_rows([{"column": "C", "direction": "asc"}])
    order1 = [rid for rid in r1.get("afterRowIds", [])]
    expect1 = ["row-0001", "row-0002", "row-0004", "row-0003", "row-0005"]
    r2 = st.sort_rows([{"column": "B", "direction": "asc"}])
    order2 = r2.get("afterRowIds", [])
    # after r1 physical ids: [1,2,4,3,5]; stable sort B asc keeps x relative (1,2,3,5) and y last
    expect2 = ["row-0001", "row-0002", "row-0003", "row-0005", "row-0004"]
    r3 = st.sort_rows([{"column": "C", "direction": "desc"}])
    order3 = r3.get("afterRowIds", [])
    # current order before r3: [1(x,C1),2(x,C1),3(x,C2),5(x,blank),4(y,C1)]
    # desc non-empty: row3(C2), then C1 ties in prior order row1,row2,row4, then blank row5 last
    expect3 = ["row-0003", "row-0001", "row-0002", "row-0004", "row-0005"]
    snap_before_repeat = st.snapshot()
    row_ids_before_repeat = [r["rowId"] for r in st.row_identity_map()["rows"]]
    r4 = st.sort_rows([{"column": "C", "direction": "desc"}])
    check("S03_stable_multipass_tiebreak_blanks_last_asc_desc_and_repeat_no_data_loss",
          order1 == expect1 and order2 == expect2 and order3 == expect3
          and r1.get("ok") and r2.get("ok") and r3.get("ok") and r4.get("ok")
          and r4.get("afterRowIds") == expect3
          and r4.get("beforeRowIds") == expect3
          and all(m["fromRow"] == m["toRow"] for m in r4.get("rowMapping", []))
          and [r["rowId"] for r in st.row_identity_map()["rows"]] == row_ids_before_repeat
          and len(set(row_ids_before_repeat)) == 5
          and vdef("ApplyResult", r3) == [],
          {"ascC": order1, "thenBasc": order2, "descC": order3,
           "repeatSame": r4.get("afterRowIds") == expect3,
           "repeatMappingIdentity": all(m["fromRow"] == m["toRow"] for m in r4.get("rowMapping", [])),
           "expected": {"ascC": expect1, "thenBasc": expect2, "descC": expect3}})
    EXTRAS["sort"]["S03"] = {
        "ascC": order1, "thenBasc": order2, "descC": order3,
        "repeatAfter": r4.get("afterRowIds"),
        "repeatMappingIdentity": all(m["fromRow"] == m["toRow"] for m in r4.get("rowMapping", [])),
        "repeatNoDataLoss": [r["rowId"] for r in st.row_identity_map()["rows"]] == row_ids_before_repeat,
    }

    # S04 formula semantics: translation by delta, absolute/mixed refs, recalc, error rollback
    fs = build_formula_fixture()
    ff = fs.apply_filter("I", "eq", "keep")
    assert ff.get("ok") and ff.get("hiddenRows") == [1]
    fsrt = fs.sort_rows([{"column": "B", "direction": "asc"}])
    fr = fs.row_records()["rows"]
    fid = {r["rowId"]: r for r in fr}
    formulas = {}
    for r in fr:
        for col in ("D", "E", "F", "G", "H"):
            rec = r["cells"].get(f"{col}{r['row']}")
            if rec:
                formulas[f"{col}{r['row']}"] = {"formula": rec["value"],
                                                "cached": rec["cachedValue"],
                                                "rowId": r["rowId"],
                                                "visible": r["visible"]}
    expected_formulas = {
        "D2": ("=C2*$B$1", 40),  # orig row3 (C20) moved to slot2
        "D3": ("=C3*$B$1", 60),  # orig row4 (C30) moved to slot3
        "D4": ("=C4*$B$1", 20),  # orig row2 (C10) moved to slot4
        "D5": ("=C5*$B$1", 80),  # orig row5 stays slot5
        "E4": ("=$C$2+$B$1", 22),  # absolute ref text unchanged; physical C2=20 => 22
        "F2": ("=C2+C3", 50),      # orig row3 F3 =C3+C4 translated -1 => C2+C3 =20+30
        "G4": ("=C4+C5", 50),      # orig row2 G2 =C2+C3 translated +2 => C4+C5 =10+40
        "H1": ("=C2+C4", 30),      # hidden unmoved formula recalculated: C2=20 + C4=10
    }
    f_ok = True
    f_bad = []
    for addr, (exp_text, exp_val) in expected_formulas.items():
        got = formulas.get(addr)
        if not got or got["formula"] != exp_text or got["cached"] != exp_val:
            f_ok = False
            f_bad.append((addr, got, (exp_text, exp_val)))
    # Formula failure/rollback: moving row2 (=A1) to row1 translates A1 -> A0 (invalid)
    rb = GridSession("rollback", asset_id="asset:ext:rollback", display_name="A04-rb.xlsx")
    edit(rb, "A1", "2")
    edit(rb, "B1", "keep")
    edit(rb, "A2", "1")
    edit(rb, "B2", "keep")
    edit(rb, "C2", "=A1")
    rb_snap = rb.snapshot()
    rb_rev = rb.revision
    rb_undo = len(rb.undo_stack)
    rb_res = rb.sort_rows([{"column": "A", "direction": "asc"}])
    rollback_ok = (rb_res.get("ok") is False
                   and rb_res["error"]["code"] == "invalid_ref"
                   and rb_res["error"]["reason"] == "invalid_ref"
                   and vdef("ErrorResponse", rb_res) == []
                   and rb.snapshot() == rb_snap and rb.revision == rb_rev
                   and len(rb.undo_stack) == rb_undo
                   and rb.cell_record("C2")["value"] == "=A1")
    check("S04_formula_translation_absolute_mixed_recalc_hidden_and_invalid_rollback",
          fsrt.get("ok") and vdef("ApplyResult", fsrt) == [] and f_ok and not f_bad
          and fsrt.get("visibleRows") == [2, 3, 4, 5]
          and fsrt.get("hiddenRows") == [1]
          and fid["row-0001"]["visible"] is False
          and fid["row-0001"]["cells"].get("A1")["value"] == "const"
          and formulas["D4"]["rowId"] == "row-0002"
          and formulas["F2"]["rowId"] == "row-0003"
          and rollback_ok,
          {"visibleRows": fsrt.get("visibleRows"),
           "hiddenRows": fsrt.get("hiddenRows"),
           "formulas": formulas,
           "formulaMismatches": f_bad,
           "rollback": {"ok": rb_res.get("ok"),
                        "code": rb_res.get("error", {}).get("code"),
                        "reason": rb_res.get("error", {}).get("reason"),
                        "stateUnchanged": rb.snapshot() == rb_snap,
                        "schemaValid": vdef("ErrorResponse", rb_res) == []}})
    EXTRAS["sort"]["S04"] = {
        "visibleRows": fsrt.get("visibleRows"),
        "hiddenRows": fsrt.get("hiddenRows"),
        "formulas": formulas,
        "formulaMismatches": f_bad,
        "rollback": {"ok": rb_res.get("ok"), "code": rb_res.get("error", {}).get("code"),
                     "reason": rb_res.get("error", {}).get("reason"),
                     "stateUnchanged": rb.snapshot() == rb_snap},
    }

    # S05 external references preserved/reconciled through filter+sort
    eng = LinkEngine("ext-a04-links")
    hub = GridLinkHub(eng)
    src = GridSession("ext-src", asset_id="asset:ext:src", display_name="ext-src.xlsx",
                      link_hub=hub)
    hub.bind_alias("ext-src.xlsx", "asset:ext:src")
    for r in range(1, 7):
        edit(src, f"A{r}", f"s{r}")
        edit(src, f"B{r}", str(r * 10))
    dst = GridSession("ext-dst", asset_id="asset:ext:dst", display_name="ext-dst.xlsx",
                      link_hub=hub)
    edit(dst, "A1", "const")
    edit(dst, "B1", "2")
    edit(dst, "C1", "0")
    edit(dst, "I1", "const")
    for i, (bm, cv) in enumerate([(30, 10), (10, 20), (20, 30), (40, 40)], start=2):
        edit(dst, f"A{i}", f"r{i}")
        edit(dst, f"B{i}", str(bm))
        edit(dst, f"C{i}", str(cv))
        edit(dst, f"I{i}", "keep")
    edit(dst, "D2", "=SUM([ext-src.xlsx]Sheet1!$B$1:$B$6)")
    edit(dst, "D3", "=[ext-src.xlsx]Sheet1!B3")
    initial_d2 = dst.cell_record("D2")
    initial_d3 = dst.cell_record("D3")
    ext_filter = dst.apply_filter("I", "eq", "keep")
    ext_sort = dst.sort_rows([{"column": "B", "direction": "asc"}])
    # Sort expected: ordered sources row3(B10)->slot2, row4(B20)->slot3, row2(B30)->slot4, row5(B40)->slot5
    d4 = dst.cell_record("D4")  # orig row2 moved +2
    d2 = dst.cell_record("D2")  # orig row3 moved -1
    updates_after_sort = dst.external_update_count
    # Source change B2 20->99 auto-propagates via GridLinkHub: relative moved target D2 -> 99; absolute D4 -> 289
    edit(src, "B2", "99")
    d2b = dst.cell_record("D2")
    d4b = dst.cell_record("D4")
    count_after_change = dst.external_update_count
    refresh1 = dst.refresh_external_refs()
    d2c = dst.cell_record("D2")
    d4c = dst.cell_record("D4")
    count_after_refresh = dst.external_update_count
    check("S05_external_references_absolute_relative_preserved_reconciled_and_auto_updated_once",
          initial_d2["cachedValue"] == 210 and initial_d3["cachedValue"] == 30
          and ext_filter.get("ok") and ext_sort.get("ok")
          and vdef("ApplyResult", ext_sort) == []
          and ext_sort.get("visibleRows") == [2, 3, 4, 5]
          and d2 is not None and d2.get("value") == "=[ext-src.xlsx]Sheet1!B2"
          and d2.get("cachedValue") == 20
          and d4 is not None and d4.get("value") == "=SUM([ext-src.xlsx]Sheet1!$B$1:$B$6)"
          and d4.get("cachedValue") == 210
          and d2b.get("cachedValue") == 99 and d4b.get("cachedValue") == 289
          and count_after_change == updates_after_sort + 2
          and refresh1.get("ok") and count_after_refresh == count_after_change
          and d2c.get("cachedValue") == 99 and d4c.get("cachedValue") == 289
          and all(x.get("skipped") is True and x.get("reason") == "up_to_date"
                  for x in refresh1.get("refreshed", []))
          and len(refresh1.get("refreshed", [])) == 2
          and dst.get_filter().get("active") is True
          and dst.hidden_row_ids().get("rows") == [1]
          and dst.cell_record("D4")["value"] == "=SUM([ext-src.xlsx]Sheet1!$B$1:$B$6)",
          {"initial": [initial_d2, initial_d3],
           "afterSort": {"D2": d2, "D4": d4,
                         "visibleRows": ext_sort.get("visibleRows")},
           "afterSourceChange": {"D2": d2b, "D4": d4b,
                                 "updatesAfterSort": updates_after_sort,
                                 "updatesAfterChange": count_after_change,
                                 "refresh1": refresh1.get("refreshed"),
                                 "updatesAfterRefresh": count_after_refresh},
           "schemaErrors": vdef("ApplyResult", ext_sort)})
    EXTRAS["sort"]["S05"] = {
        "initial": {"D2": initial_d2, "D3": initial_d3},
        "afterSort": {"D2": d2, "D4": d4, "visibleRows": ext_sort.get("visibleRows"),
                      "rowMapping": ext_sort.get("visibleRowMapping")},
        "afterSourceChange": {"D2": d2b, "D4": d4b,
                              "updatesAfterSort": updates_after_sort,
                              "updatesAfterChange": count_after_change,
                              "refresh1": refresh1.get("refreshed"),
                              "updatesAfterRefresh": count_after_refresh},
    }
    # return sorted fixture for flow tests? C01 builds fresh fixture


# =========================================================================
# C: combined flow / snapshot / undo-redo / interaction
# =========================================================================
def run_flow():
    # C01 full filter -> sort -> clear policy
    s = build_sort_fixture("flow", "asset:ext:flow")
    f = s.apply_filter("F", "eq", "keep")
    srt = s.sort_rows([{"column": "C", "direction": "desc"},
                       {"column": "A", "direction": "asc"}])
    after_sort_snap = s.snapshot()
    last_sort = after_sort_snap["viewState"]["Sheet1"]["lastSort"]
    cf = s.clear_filter()
    rows = s.row_records()["rows"]
    # clear keeps current physical row order: sorted visible slots + hidden rows at original slots
    expected_after_clear = [
        (1, "row-0003", "r3"), (2, "row-0002", "r2"), (3, "row-0006", "r6"),
        (4, "row-0004", "r4"), (5, "row-0005", "0007"), (6, "row-0001", "r1"),
    ]
    got_after_clear = [(r["row"], r["rowId"], r["effective"]["A"]["value"]) for r in rows]
    vis = s.visible_row_ids()
    hid = s.hidden_row_ids()
    state_after = s.snapshot()["viewState"]["Sheet1"]
    check("C01_filter_sort_clear_policy_keeps_sorted_visible_slots_hidden_slots_no_loss",
          f.get("ok") and srt.get("ok") and cf.get("ok") and cf.get("cleared") is True
          and vdef("ApplyResult", cf) == []
          and got_after_clear == expected_after_clear
          and vis.get("rows") == [1, 2, 3, 4, 5, 6]
          and hid.get("rowIds") == [] and hid.get("rows") == []
          and len(rows) == 6 and len(set(r["rowId"] for r in rows)) == 6
          and [r["rowId"] for r in rows] == [x[1] for x in expected_after_clear]
          and state_after["filter"] is None
          and state_after["sort"] == {"keys": [{"column": "C", "direction": "desc"},
                                                {"column": "A", "direction": "asc"}]}
          and state_after["lastSort"] == last_sort
          and s.cell_record("H1")["cachedValue"] == 60
          and s.cell_record("H2")["cachedValue"] == 40
          and s.cell_record("H3")["cachedValue"] == 60
          and s.cell_record("H4")["cachedValue"] == 20
          and s.cell_record("H5")["cachedValue"] == 40
          and s.cell_record("H6")["cachedValue"] == 40
          and s.cell_record("A5") == {"valueType": "text", "value": "0007"}
          and s.cell_record("E1") == {"valueType": "date", "value": "2026-12-01"},
          {"afterClear": [{"row": r["row"], "rowId": r["rowId"],
                           "A": r["effective"]["A"]["value"]} for r in rows],
           "expected": expected_after_clear,
           "visibleRows": vis.get("rows"), "hiddenRows": hid.get("rows"),
           "filterState": state_after["filter"],
           "sortState": state_after["sort"],
           "lastSortPreserved": state_after["lastSort"] == last_sort,
           "formulaValues": {f"H{r}": s.cell_record(f"H{r}")["cachedValue"]
                             for r in range(1, 7)},
           "schemaErrors": vdef("ApplyResult", cf)})
    EXTRAS["flow"]["C01"] = {
        "filterHiddenRows": f.get("hiddenRows"),
        "sortedVisibleRows": srt.get("visibleRows"),
        "sortedVisibleRowIds": srt.get("visibleRowIds"),
        "sortedRowMapping": srt.get("visibleRowMapping"),
        "afterClearRows": [{"row": r["row"], "rowId": r["rowId"],
                            "A": r["effective"]["A"]["value"]} for r in rows],
        "clearPolicy": "clear_filter removes the filter; visible rows keep their sorted physical slots and previously hidden rows remain in their original slots, so all rows become visible in current physical order without undo of sort",
        "formulaValuesAfterClear": {f"H{r}": s.cell_record(f"H{r}")["cachedValue"] for r in range(1, 7)},
        "lastSortPreserved": state_after["lastSort"] == last_sort,
    }
    # sort again after clear sorts all six rows by B asc? optional check
    s_all = s.sort_rows([{"column": "B", "direction": "asc"}, {"column": "C", "direction": "asc"}])
    EXTRAS["flow"]["C01"]["sortAfterClearOk"] = bool(s_all.get("ok"))

    # C02 snapshot/reopen + STORE draft resume preserves filter/sort/rowIdentities/mapping
    snap = after_sort_snap
    snap_json = json.dumps(snap, ensure_ascii=False, sort_keys=True)
    reopened = GridSession("reopened", asset_id="asset:ext:reopened",
                           display_name="A04-sort.xlsx", snapshot=snap)
    snap2 = reopened.snapshot()
    reopened_records_ok = True
    # compare records/effective on sorted snapshot by constructing independent pre-clear session
    s_check = build_sort_fixture("check", "asset:ext:check")
    s_check.apply_filter("F", "eq", "keep")
    s_check.sort_rows([{"column": "C", "direction": "desc"},
                       {"column": "A", "direction": "asc"}])
    if reopened.snapshot() != s_check.snapshot():
        reopened_records_ok = False
    if reopened.visible_row_ids().get("rowIds") != s_check.visible_row_ids().get("rowIds"):
        reopened_records_ok = False
    if reopened.hidden_row_ids().get("rowIds") != s_check.hidden_row_ids().get("rowIds"):
        reopened_records_ok = False
    if reopened.row_identity_map() != s_check.row_identity_map():
        reopened_records_ok = False
    if reopened.row_records() != s_check.row_records():
        reopened_records_ok = False
    if reopened.get_filter() != s_check.get_filter():
        reopened_records_ok = False
    # snapshot from clear state reopened and clear filter? (snap before clear still has filter)
    # STORE draft: persist sorted/filtered snapshot through ProjectStore, resume in fresh store, verify
    sandbox = WORKDIR / "store-sandbox"
    fixed_clock = lambda: "2026-12-17T00:00:00Z"  # noqa: E731
    store = ProjectStore(sandbox, clock=fixed_clock)
    store_text = s_check.workbook.snapshot_json()
    reg = store.register_asset("original/A04-sort.xlsx", store_text,
                               format="grid.workbook.v1", title="A04-sort.xlsx")
    opened = store.open_session(reg["assetId"], read_only=False, title="A04-sort.xlsx")
    from_store = GridSession.open_from_store(store, reg["assetId"],
                                             workbook_id="store-a04",
                                             display_name="A04-sort.xlsx")
    # open_from_store loads committed revision content (register asset content); verify reopened state
    draft = from_store.persist_draft()
    store2 = ProjectStore(sandbox, clock=fixed_clock)
    resumed = GridSession.resume_from_store(store2, from_store.store_session_id,
                                            workbook_id="store-a04",
                                            display_name="A04-sort.xlsx")
    store_ok = (reg.get("ok") and opened.get("ok") and draft.get("ok")
                and from_store.snapshot() == s_check.snapshot()
                and resumed.snapshot() == s_check.snapshot()
                and resumed.visible_row_ids().get("rowIds") == ["row-0003", "row-0006", "row-0005", "row-0001"]
                and resumed.hidden_row_ids().get("rowIds") == ["row-0002", "row-0004"]
                and resumed.snapshot()["viewState"]["Sheet1"]["lastSort"] == last_sort
                and store2.recovery_report().get("originalWriteEnabled") is False)
    check("C02_filter_sort_snapshot_store_draft_reopen_preserves_layout_state_and_mapping",
          reopened_records_ok and snap2 == snap
          and snap2.get("viewState", {}).get("Sheet1", {}).get("filter", {}).get("hiddenRowIds") == ["row-0002", "row-0004"]
          and snap2.get("viewState", {}).get("Sheet1", {}).get("lastSort") == last_sort
          and snap2["rowIdentities"]["Sheet1"]["rows"] == {
              "1": "row-0003", "2": "row-0002", "3": "row-0006",
              "4": "row-0004", "5": "row-0005", "6": "row-0001"}
          and store_ok
          and json.loads(snap_json) == snap,
          {"reopenEqual": snap2 == snap, "recordsQueriesEqual": reopened_records_ok,
           "rowIdentitySnapshot": snap2.get("rowIdentities", {}).get("Sheet1", {}),
           "filterSnapshot": snap2.get("viewState", {}).get("Sheet1", {}).get("filter"),
           "lastSortPreserved": snap2.get("viewState", {}).get("Sheet1", {}).get("lastSort") == last_sort,
           "storeDraftResumeEqual": store_ok,
           "originalWriteEnabled": store2.recovery_report().get("originalWriteEnabled")})
    EXTRAS["flow"]["C02"] = {
        "reopenEqual": snap2 == snap,
        "recordsQueriesEqual": reopened_records_ok,
        "rowIdentitySnapshot": snap2.get("rowIdentities", {}).get("Sheet1", {}),
        "filterSnapshot": snap2.get("viewState", {}).get("Sheet1", {}).get("filter"),
        "lastSort": snap2.get("viewState", {}).get("Sheet1", {}).get("lastSort"),
        "storeDraftResumeEqual": store_ok,
        "originalWriteEnabled": store2.recovery_report().get("originalWriteEnabled"),
    }

    # C03 undo/redo chain filter -> sort -> clear
    s = build_sort_fixture("undo", "asset:ext:undo")
    initial_snap = s.snapshot()
    f1 = s.apply_filter("F", "eq", "keep")
    snap_filter = s.snapshot()
    s1 = s.sort_rows([{"column": "C", "direction": "desc"},
                      {"column": "A", "direction": "asc"}])
    snap_sort = s.snapshot()
    c1 = s.clear_filter()
    snap_clear = s.snapshot()
    revs = [s.revision]
    u_clear = s.undo()
    snap_undo_clear = s.snapshot()
    revs.append(s.revision)
    u_sort = s.undo()
    snap_undo_sort = s.snapshot()
    revs.append(s.revision)
    u_filter = s.undo()
    snap_undo_filter = s.snapshot()
    revs.append(s.revision)
    red_filter = s.redo()
    snap_redo_filter = s.snapshot()
    red_sort = s.redo()
    snap_redo_sort = s.snapshot()
    red_clear = s.redo()
    snap_redo_clear = s.snapshot()
    undo_schema_ok = (vdef("UndoResult", u_clear) == [] and vdef("UndoResult", u_sort) == []
                      and vdef("UndoResult", u_filter) == []
                      and vdef("ApplyResult", f1) == [] and vdef("ApplyResult", s1) == []
                      and vdef("ApplyResult", c1) == [])
    check("C03_undo_redo_filter_sort_clear_exact_snapshot_restoration_and_pact_schemas",
          undo_schema_ok and snap_clear != snap_sort
          and snap_undo_clear == snap_sort
          and snap_undo_sort == snap_filter
          and snap_undo_filter == initial_snap
          and snap_redo_filter == snap_filter
          and snap_redo_sort == snap_sort
          and snap_redo_clear == snap_clear
          and len(set(revs)) == 4
          and s.get_filter().get("active") is False,
          {"undoResultSchema": [vdef("UndoResult", x) == [] for x in (u_clear, u_sort, u_filter)],
           "snapUndoClearEqSort": snap_undo_clear == snap_sort,
           "snapUndoSortEqFilter": snap_undo_sort == snap_filter,
           "snapUndoFilterEqInitial": snap_undo_filter == initial_snap,
           "snapRedoFilterEqFilter": snap_redo_filter == snap_filter,
           "snapRedoSortEqSort": snap_redo_sort == snap_sort,
           "snapRedoClearEqClear": snap_redo_clear == snap_clear,
           "revisions": revs})
    EXTRAS["flow"]["C03"] = {
        "undoSchemaAllValid": undo_schema_ok,
        "undoClearRestoresSort": snap_undo_clear == snap_sort,
        "undoSortRestoresFilter": snap_undo_sort == snap_filter,
        "undoFilterRestoresInitial": snap_undo_filter == initial_snap,
        "redoFilter": snap_redo_filter == snap_filter,
        "redSort": snap_redo_sort == snap_sort,
        "redoClear": snap_redo_clear == snap_clear,
        "revisions": revs,
    }

    # C04 interaction with selection/edit after filter+sort
    s = build_sort_fixture("edit", "asset:ext:edit")
    f = s.apply_filter("F", "eq", "keep")
    srt = s.sort_rows([{"column": "C", "direction": "desc"},
                       {"column": "A", "direction": "asc"}])
    sel_before = s.select_cell("C1")  # row1 visible, now rowId row-0003 (orig r3, C30)
    snap_sorted = s.snapshot()
    ed = s.edit_cell("C1", "50")
    h1_after = s.cell_record("H1")
    rec_after_edit = s.row_records()["rows"][0]
    undo_edit = s.undo()
    check("C04_edit_visible_row_after_filter_sort_recalculates_preserves_view_state_and_undo",
          sel_before.get("ok") and srt.get("ok") and ed.get("ok")
          and vdef("ApplyResult", ed) == [] and vdef("UndoResult", undo_edit) == []
          and h1_after.get("value") == "=C1*2" and h1_after.get("cachedValue") == 100
          and rec_after_edit["rowId"] == "row-0003" and rec_after_edit["visible"] is True
          and s.get_filter().get("active") is True
          and s.snapshot()["viewState"]["Sheet1"]["filter"]["hiddenRowIds"] == ["row-0002", "row-0004"]
          and s.snapshot()["viewState"]["Sheet1"]["lastSort"] == snap_sorted["viewState"]["Sheet1"]["lastSort"]
          and undo_edit.get("ok") and s.cell_record("C1") == {"valueType": "number", "value": 30}
          and s.cell_record("H1").get("cachedValue") == 60
          and s.snapshot()["viewState"]["Sheet1"]["filter"]["hiddenRowIds"] == ["row-0002", "row-0004"]
          and s.snapshot()["viewState"]["Sheet1"]["lastSort"] == snap_sorted["viewState"]["Sheet1"]["lastSort"]
          and s.selection_info()["sheet"] == "Sheet1",
          {"selectedRange": s.selection_info().get("range"),
           "editedC1": {"value": 50, "cachedH1": h1_after.get("cachedValue")},
           "row1IdentityAfterEdit": rec_after_edit["rowId"],
           "filterKept": s.get_filter().get("active"),
           "undoRestoredC1": s.cell_record("C1"),
           "undoRestoredH1": s.cell_record("H1"),
           "viewStateKeptAfterUndo": s.snapshot()["viewState"]["Sheet1"]["filter"] is not None,
           "schemas": [vdef("ApplyResult", ed) == [], vdef("UndoResult", undo_edit) == []]})
    EXTRAS["flow"]["C04"] = {
        "editedRowId": rec_after_edit["rowId"],
        "editedValue": 50,
        "formulaAfterEdit": h1_after,
        "filterKept": True,
        "viewStateKeptAfterUndo": True,
        "undoRestored": {"C1": s.cell_record("C1"), "H1": s.cell_record("H1")},
    }

    # C05 capability diff / external unverified report
    rep = a04_capability_report()
    caps = rep["capabilities"]
    statuses = {c["id"]: c["status"] for c in caps}
    check("C05_a04_capability_diff_4_1_1_1_external_unverified_no_launch",
          rep["profile"]["profileId"] == "excel-filter-sort-v1"
          and rep["profile"]["referenceKind"] == "internal-headless-profile"
          and rep["profile"]["task"] == "EXT-A04"
          and rep["summary"] == {"supported": 4, "limited_degradation": 1,
                                 "unsupported": 1, "unverified_external": 1}
          and rep["total"] == 7 and len(caps) == 7
          and statuses == {
              "a04_filter_hide_query_clear": "supported",
              "a04_multicolumn_stable_sort_visible": "supported",
              "a04_whole_row_identity_formula_external": "supported",
              "a04_snapshot_undo_atomic_errors": "supported",
              "a04_single_condition_stateless_filter_and_used_range_sort": "limited_degradation",
              "a04_native_excel_autofilter_table_objects_and_extended_sorts": "unsupported",
              "a04_real_excel_wps_desktop_comparison_gui": "unverified_external"}
          and rep["disclaimer"] == ("A04 仅内部无头范围；real Excel/WPS comparison/GUI/shortcuts/filter dropdown/print "
                                    "未验（unverified_external），未启动任何外部桌面软件。")
          and rep["unverifiedExternal"]["verified"] is False
          and "no Excel/WPS/GUI launch" in rep["unverifiedExternal"]["policy"]
          and "no real user workbook/config read or written" in rep["unverifiedExternal"]["policy"]
          and "not launched" in rep["unverifiedExternal"]["softwareStatement"]
          and rep["unverifiedExternal"]["profiles"] == ["Excel", "WPS"]
          and all(c.get("publicApi") and c.get("note") for c in caps),
          {"profile": rep["profile"], "summary": rep["summary"],
           "statuses": statuses, "disclaimer": rep["disclaimer"],
           "unverifiedExternal": rep["unverifiedExternal"]})
    EXTRAS["capabilities"] = rep


# =========================================================================
# U / A: Unicode/characters edge + adapter compatibility
# =========================================================================
def run_edge():
    s = GridSession("unicode", asset_id="asset:ext:unicode", display_name="A04-unicode.xlsx")
    rows = [
        (1, "苹果", 10),
        (2, "banana", 2),
        (3, "Banana", 1),
        (4, "0007", 7),
        (5, "éclair", None),
    ]
    for r, a, b in rows:
        edit(s, f"A{r}", a)
        if b is not None:
            edit(s, f"B{r}", str(b))
    sort_a = s.sort_rows([{"column": "A", "direction": "asc"}])
    order_a = sort_a.get("afterRowIds", [])
    expect_a = ["row-0004", "row-0003", "row-0002", "row-0005", "row-0001"]
    # contains Chinese / casefold text / numeric / empty / 0007 preserved
    fs1 = build_filter_fixture("unicode-filter", "asset:ext:uf")
    c_zh = fs1.apply_filter("B", "contains", "丙")
    c_an = fs1.apply_filter("A", "contains", "0007")
    c_num = fs1.apply_filter("C", "gt", 5)
    c_empty = fs1.apply_filter("G", "is_empty")
    # date sorting fixture
    ds = GridSession("dates", asset_id="asset:ext:dates", display_name="A04-dates.xlsx")
    for r, d in [(1, "2026-12-03"), (2, "2026-12-01"), (3, "2026-12-02")]:
        typed(ds, f"A{r}", d, "date")
        edit(ds, f"B{r}", str(r))
    dsort = ds.sort_rows([{"column": "A", "direction": "asc"}])
    # multi-letter column AA
    aa = GridSession("col-aa", asset_id="asset:ext:aa", display_name="A04-col-aa.xlsx")
    edit(aa, "AA1", "5")
    edit(aa, "AA2", "15")
    edit(aa, "AA3", "25")
    aa_filter = aa.apply_filter("AA", "gt", 10)
    aa_sort = aa.sort_rows([{"column": "AA", "direction": "desc"}])
    # mixed type column deterministic ordering: number < date < text < boolean < error < empty
    ms = GridSession("mixed", asset_id="asset:ext:mixed", display_name="A04-mixed.xlsx")
    edit(ms, "A1", "text")
    edit(ms, "A2", "5")
    typed(ms, "A3", "2026-12-01", "date")
    typed(ms, "A4", True, "boolean")
    edit(ms, "A5", "=1/0")  # error #VALUE! or #DIV/0? test effective type error
    edit(ms, "B6", "row6")  # A6 intentionally empty: row 6 exists as a row record with blank sort cell
    msort = ms.sort_rows([{"column": "A", "direction": "asc"}])
    mix_order = msort.get("afterRowIds", [])
    expect_mix = ["row-0002", "row-0003", "row-0001", "row-0004", "row-0005", "row-0006"]
    c_num_visible = [1, 2, 3, 4, 5, 6]
    c_empty_visible = [2, 5]
    ok_unicode = (
        sort_a.get("ok") and order_a == expect_a
        and s.cell_record("A1") == {"valueType": "text", "value": "0007"}
        and c_zh.get("ok") and c_zh.get("visibleRows") == [6]
        and c_an.get("ok") and c_an.get("visibleRows") == [1]
        and c_num.get("ok") and c_num.get("visibleRows") == c_num_visible
        and c_empty.get("ok") and c_empty.get("visibleRows") == c_empty_visible
        and dsort.get("ok") and dsort.get("afterRowIds") == ["row-0002", "row-0003", "row-0001"]
        and aa_filter.get("ok") and aa_filter.get("visibleRows") == [2, 3]
        and aa_filter.get("hiddenRows") == [1]
        and aa_sort.get("ok") and msort.get("ok") and mix_order == expect_mix
        and vdef("ApplyResult", sort_a) == [] and vdef("ApplyResult", msort) == []
    )
    # Mixed error formula: workbook formula '=1/0' may evaluate #VALUE!? check effective type is error/invalid
    mix_types = [(r["row"], r["effective"].get("A", {}).get("valueType"),
                  r["effective"].get("A", {}).get("value")) for r in ms.row_records()["rows"]]
    ms_eff_types = {r["row"]: r["effective"].get("A", {}) for r in ms.row_records()["rows"]}
    check("U01_unicode_casefold_0007_date_empty_multi_letter_column_mixed_type_sort",
          ok_unicode and s.cell_record("A1") == {"valueType": "text", "value": "0007"}
          and s.cell_record("B1") == {"valueType": "number", "value": 7}
          and s.cell_record("A4") == {"valueType": "text", "value": "éclair"}
          and ms.cell_record("A1") == {"valueType": "number", "value": 5}
          and ms.cell_record("A2") == {"valueType": "date", "value": "2026-12-01"}
          and ms.cell_record("A3") == {"valueType": "text", "value": "text"}
          and ms.cell_record("A4") == {"valueType": "boolean", "value": True}
          and ms.cell_record("A5")["valueType"] == "formulaText"
          and ms_eff_types[5] == {"value": "#DIV/0!", "valueType": "error"}
          and ms.cell_record("A6") is None,
          {"sortA": order_a, "expectedA": expect_a,
           "chineseContainsVisible": c_zh.get("visibleRows"),
           "text0007Preserved": s.cell_record("A1"),
           "dateSort": dsort.get("afterRowIds"),
           "columnAAFilter": {"visibleRows": aa_filter.get("visibleRows"),
                              "hiddenRows": aa_filter.get("hiddenRows")},
           "mixedTypeOrder": mix_order, "expectedMixed": expect_mix,
           "mixedTypes": mix_types,
           "mixedEffectiveA": ms_eff_types,
           "schemaErrors": vdef("ApplyResult", sort_a)})
    EXTRAS["edge"]["U01"] = {
        "unicodeSortAsc": order_a, "expectedAsc": expect_a,
        "text0007Preserved": s.cell_record("A1"),
        "chineseContainsVisible": c_zh.get("visibleRows"),
        "text0007ContainsVisible": c_an.get("visibleRows"),
        "numericGtVisible": c_num.get("visibleRows"),
        "emptyFilterVisible": c_empty.get("visibleRows"),
        "dateSort": dsort.get("afterRowIds"),
        "multiLetterColumnFilter": {"visibleRows": aa_filter.get("visibleRows"),
                                    "hiddenRows": aa_filter.get("hiddenRows"),
                                    "sort": aa_sort.get("ok")},
        "mixedTypeOrder": mix_order, "expectedMixed": expect_mix,
        "mixedTypes": mix_types,
    }

    # A01 adapter compatibility: sorted snapshot (with extra EXT keys) still serializes to xlsx and reopens sorted cells
    compat = build_sort_fixture("compat", "asset:ext:compat")
    cf = compat.apply_filter("F", "eq", "keep")
    cs = compat.sort_rows([{"column": "C", "direction": "desc"},
                           {"column": "A", "direction": "asc"}])
    snap = compat.snapshot()
    ser = serialize_snapshot(snap, "xlsx")
    op = open_bytes(ser["bytes"], "xlsx") if ser.get("ok") else {}
    cells = (op.get("snapshot") or {}).get("sheets", [{}])[0].get("cells", {}) if op.get("ok") else {}
    # Note sorted H formulas and row order; xlsx cell A1 is rowId row-0003 record r3, A3 r6, A5 0007, A6 r1
    adapter_ok = (
        cf.get("ok") and cs.get("ok") and ser.get("ok") and op.get("ok")
        and cells.get("A1") == {"valueType": "text", "value": "r3"}
        and cells.get("A2") == {"valueType": "text", "value": "r2"}
        and cells.get("A3") == {"valueType": "text", "value": "r6"}
        and cells.get("A5") == {"valueType": "text", "value": "0007"}
        and cells.get("C1") == {"valueType": "number", "value": 30}
        and cells.get("H1", {}).get("value") == "=C1*2"
        and cells.get("H1", {}).get("cachedValue") == 60
        and cells.get("E1") == {"valueType": "date", "value": "2026-12-01"}
        and cells.get("G1") == {"valueType": "boolean", "value": False}
    )
    check("A01_adapter_compat_sorted_snapshot_with_ext_keys_exports_reopens_physical_rows",
          adapter_ok and "viewState" in snap and "rowIdentities" in snap,
          {"serializeOk": ser.get("ok"), "reopenOk": op.get("ok"),
           "sortedPhysicalA": [cells.get(f"A{r}") for r in range(1, 7)],
           "C1": cells.get("C1"), "H1": cells.get("H1"),
           "extraSnapshotKeys": sorted(k for k in snap if k not in ("schema", "displayName", "sheets")),
           "serBytes": ser.get("byteLength")})
    EXTRAS["edge"]["A01"] = {
        "serializeOk": ser.get("ok"), "reopenOk": op.get("ok"),
        "sortedPhysicalA": [cells.get(f"A{r}") for r in range(1, 7)],
        "C1": cells.get("C1"), "H1": cells.get("H1"),
        "E1": cells.get("E1"), "G1": cells.get("G1"),
        "extraSnapshotKeys": sorted(k for k in snap if k not in ("schema", "displayName", "sheets")),
        "serializedBytes": ser.get("byteLength"), "serializedSha256": ser.get("sha256"),
    }


def main():
    global WORKDIR, OUT_DIR, SCHEMA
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
    WORKDIR, OUT_DIR = workdir, out_dir
    SCHEMA = json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))
    run_boundary()
    run_filter()
    run_sort()
    run_flow()
    run_edge()
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-A04", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": ("A04 filter hide/query/clear; multi-column stable sort of visible rows; "
                  "whole-row identity + formula/external reference semantics; snapshot/store "
                  "reopen; undo/redo; errors; unicode/boundary/adapter compatibility; "
                  "internal headless scope only, real Excel/WPS unverified"),
        "results": RESULTS,
    }
    (out_dir / "02-ext-a04-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scenarios = {
        "03-a04-filter.json": {
            "task": "EXT-A04",
            "scenario": "A04 filter: hide rows by column/condition/value without deleting rows/values/formulas/identities; operators/type semantics; clear restores all rows; errors atomic",
            "result": EXTRAS["filter"],
        },
        "04-a04-multisort-identity-formula.json": {
            "task": "EXT-A04",
            "scenario": "A04 multi-column stable sort of visible rows after filter; whole-row identity mapping; text 0007/date/bool/formula follow; formula translation/recalc; external references preserved/reconciled",
            "result": EXTRAS["sort"],
        },
        "05-a04-filter-sort-clear-snapshot-errors.json": {
            "task": "EXT-A04",
            "scenario": "A04 filter+sort+clear policy; snapshot and STORE draft reopen; undo/redo chain; edit interaction; invalid filter/sort error envelopes atomic",
            "result": {"flow": EXTRAS["flow"], "errors": EXTRAS["flow"].get("errorCases", {})},
        },
        "06-a04-unicode-boundary-static.json": {
            "task": "EXT-A04",
            "scenario": "A04 Unicode/casefold/0007/date/empty/multi-letter-column/mixed-type edge cases; legacy snapshot compatibility; xlsx adapter compatibility with sorted snapshot; static boundary checks",
            "result": {"edge": EXTRAS["edge"],
                       "static": {"gridFiles": sorted(p.name for p in (ROOT / "editors/grid").glob("*.py")),
                                  "extraSnapshotKeys": EXTRAS["edge"]["A01"]["extraSnapshotKeys"]}},
        },
        "07-a04-capabilities-external.json": {
            "task": "EXT-A04",
            "scenario": "A04 capability diff (supported 4 / limited_degradation 1 / unsupported 1 / unverified_external 1) and external unverified report (no Excel/WPS/GUI launch)",
            "result": EXTRAS["capabilities"],
        },
    }
    for name, obj in scenarios.items():
        (out_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print("SUMMARY EXT-A04 pass=%d fail=%d contractVersion=%s" % (passed, failed, CONTRACT_VERSION))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
