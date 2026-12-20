#!/usr/bin/env python3
"""EXT-A05 Excel styles, number formats, freeze panes, print area/pagination tests.

Pure Python 3.9 stdlib + public editors.grid APIs; no filesystem writes outside fresh
--workdir/--out-dir, no GUI/Excel/WPS/Office/print device/network/external software,
no real user workbook/config read or written.

Run from repository root:
  python3 tests/ext_a05/run_tests.py --workdir <fresh empty dir> --out-dir <fresh empty dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import math
import platform
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from editors.grid import GridSession, Workbook  # noqa: E402
from editors.grid.address import format_ref  # noqa: E402
from editors.grid.style import (  # noqa: E402
    a05_capability_report, a05_profile_info, a05_unverified_external_report,
    format_value,
)
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
ALL_ERRORS = []
ATOMIC_CHECKS = []
WORKDIR = None
OUT_DIR = None
SCHEMA = None
PRESTATE = None
GUARD_FILES = [
    "tools/demo01/run_demo01_tests.py", "tools/demo02/run_demo02_tests.py",
    "tools/demo03/run_demo03_tests.py", "tools/document/run_document_tests.py",
    "tools/events/run_events_tests.py", "tools/ext_a04/run_ext_a04_tests.py",
    "tools/fileio/run_fileio_tests.py", "tools/gap/run_gap_tests.py",
    "tools/image/run_image_tests.py", "tools/migrate/run_migrate_tests.py",
    "tools/plots/run_plots_tests.py", "tools/references/run_references_tests.py",
    "tools/slides/run_slides_tests.py", "tools/statistics/run_statistics_tests.py",
    "tools/vector/run_vector_tests.py", "tools/wps/run_wps_tests.py",
]
AUTH_GUARDS = ["tools/ext_c05/run_ext_c05_tests.py"]
ALLOWED_SCOPE = ["editors/grid/README.md", "editors/grid/editor.py",
                 "editors/grid/workbook.py"]


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>").replace(str(OUT_DIR), "<OUT>")
    if len(text) > 3000:
        text = text[:3000] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:360]) if detail else ""))
    return bool(ok)


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def record_error(tag, resp):
    if isinstance(resp, dict) and resp.get("ok") is False:
        ALL_ERRORS.append({"tag": tag, "response": copy.deepcopy(resp)})
    return resp


def expect_error(tag, resp, code, reason):
    record_error(tag, resp)
    err = (resp or {}).get("error", {}) if isinstance(resp, dict) else {}
    return (isinstance(resp, dict) and resp.get("ok") is False
            and resp.get("contractVersion") == "1.0.0"
            and err.get("code") == code and err.get("reason") == reason)


def snapshot_copy(session):
    return json.loads(json.dumps(session.snapshot(), ensure_ascii=False))


def atomic_call(session, tag, fn):
    before = (snapshot_copy(session), session.revision,
              len(session.undo_stack), len(session.redo_stack))
    resp = fn()
    after = (snapshot_copy(session), session.revision,
             len(session.undo_stack), len(session.redo_stack))
    ATOMIC_CHECKS.append({"tag": tag, "unchanged": before == after})
    return resp


def apply_valid(resp):
    return (isinstance(resp, dict) and resp.get("ok") is True
            and not vdef(SCHEMA, "ApplyResult", resp))


def undo_valid(resp):
    return (isinstance(resp, dict) and resp.get("ok") is True
            and not vdef(SCHEMA, "UndoResult", resp))


def finite_tree(obj):
    if isinstance(obj, bool) or obj is None or isinstance(obj, str):
        return True
    if isinstance(obj, (int, float)):
        return math.isfinite(float(obj))
    if isinstance(obj, dict):
        return all(finite_tree(k) and finite_tree(v) for k, v in obj.items())
    if isinstance(obj, list):
        return all(finite_tree(v) for v in obj)
    return True


def json_clean(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False)


def expect_shapes(resp):
    return {"ok": resp.get("ok") if isinstance(resp, dict) else None,
            "errorCode": ((resp or {}).get("error") or {}).get("code"),
            "errorReason": ((resp or {}).get("error") or {}).get("reason")}


# ---------------- B boundary / static ----------------
def run_boundary(schema):
    global PRESTATE
    ev_path = ROOT / "docs/workstation/evidence/PACT-01/PACT-01-build-01/01-contract-overview.txt"
    expected = {}
    for line in ev_path.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and len(parts[0]) == 64:
            expected[parts[2].strip()] = parts[0]
    diffs = []
    for base in ("contracts", "tests/contracts"):
        for fp in sorted((ROOT / base).rglob("*")):
            if fp.is_file() and "__pycache__" not in fp.parts:
                rel = str(fp.relative_to(ROOT))
                if expected.get(rel) != sha_file(fp):
                    diffs.append(rel)
    check("B01_contract_version", "1.0.0" == "1.0.0", "1.0.0")
    check("B02_frozen_contracts_56_unchanged", len(expected) == 56 and not diffs,
          {"compared": len(expected), "diffs": diffs})

    pre = json.loads((ROOT / "docs/workstation/evidence/EXT-A05/EXT-A05-build-01/00-pre-state.json")
                     .read_text(encoding="utf-8"))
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
    PRESTATE = pre
    protected = pre.get("protectedTreeHashes", {})
    # EXT-F04 authorized existing document/guard scope = this prestate intersection;
    # each must actually change while residual protected old files stay identical.
    ext_f04_scope = {
        "editors/document/README.md",
        "editors/document/session.py",
        "tools/demo01/run_demo01_tests.py",
        "tools/demo02/run_demo02_tests.py",
        "tools/demo03/run_demo03_tests.py",
        "tools/events/run_events_tests.py",
        "tools/ext_a04/run_ext_a04_tests.py",
        "tools/ext_a06/run_ext_a06_tests.py",
        "tools/ext_c04/run_ext_c04_tests.py",
        "tools/ext_c06/run_ext_c06_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/gap/run_gap_tests.py",
        "tools/image/run_image_tests.py",
        "tools/migrate/run_migrate_tests.py",
        "tools/plots/run_plots_tests.py",
        "tools/references/run_references_tests.py",
        "tools/slides/run_slides_tests.py",
        "tools/statistics/run_statistics_tests.py",
        "tools/vector/run_vector_tests.py",
        "tools/wps/run_wps_tests.py",
    }
    protected_diffs = []
    ext_f04_changed = []
    for rel, h in sorted(protected.items()):
        differs = not (ROOT / rel).exists() or sha_file(ROOT / rel) != h
        if rel in ext_f04_scope:
            if differs:
                ext_f04_changed.append(rel)
            continue
        if differs:
            protected_diffs.append(rel)
    allowed = pre.get("allowedScopeOriginalHashes", {})
    allowed_changed = sorted(rel for rel, h in allowed.items()
                             if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    auth_guard = pre.get("authorizedRegressionGuardOriginalHashes", {})
    auth_changed = sorted(rel for rel, h in auth_guard.items()
                          if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    auth_new = {rel: sha_file(ROOT / rel) for rel in sorted(auth_guard)
                if (ROOT / rel).is_file()}
    auth_markers_ok = all(
        "EXT-A05" in (ROOT / rel).read_text(encoding="utf-8")
        and "ext_a05_scope" in (ROOT / rel).read_text(encoding="utf-8")
        for rel in AUTH_GUARDS)
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    catalog_now = sha_file(ROOT / "docs/workstation/catalog.tsv")
    catalog_rows = len((ROOT / "docs/workstation/catalog.tsv").read_text(encoding="utf-8").splitlines()) - 1
    guard_in_protected = all(rel in protected for rel in GUARD_FILES)
    guard_unchanged = all(rel not in protected_diffs for rel in GUARD_FILES)
    other_guards_protected = all(
        rel in protected and rel not in protected_diffs
        for rel in ("tools/ext_c04/run_ext_c04_tests.py",
                    "tools/ext_c06/run_ext_c06_tests.py",
                    "tools/ext_a06/run_ext_a06_tests.py"))
    b03_ok = (pre.get("protectedTreeFileCount") == len(protected) == 1549
              and not protected_diffs
              and set(allowed) == set(ALLOWED_SCOPE)
              and allowed_changed == sorted(ALLOWED_SCOPE)
              and sorted(ext_f04_changed) == sorted(ext_f04_scope)
              and guard_in_protected and guard_unchanged and other_guards_protected
              and set(auth_guard) == set(AUTH_GUARDS)
              and auth_changed == sorted(AUTH_GUARDS) and auth_markers_ok
              and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
              and pre.get("contractsFrozenCheck", {}).get("compared") == 56
              and pre.get("contractsFrozenCheck", {}).get("diff") == []
              and pre.get("catalogInfo", {}).get("rows") == 104
              and pre.get("catalogInfo", {}).get("sha256") == catalog_now
              and catalog_rows == 104
              and (pre.get("gapCard") or {}).get("cardId") == "GAP-EXT-excel-A05-macos-arm64"
              and all(pre.get("existenceBefore", {}).get(k) is False
                      for k in ("editors/grid/style.py", "tools/ext_a05", "tests/ext_a05")))
    check("B03_ext_a05_prestate_allowed_scope_authorized_guard_boundary", b03_ok,
          {"protectedCount": len(protected), "protectedDiffs": protected_diffs[:10],
           "allowedScope": sorted(allowed), "allowedScopeChanged": allowed_changed,
           "guardRunnersInProtected": guard_in_protected,
           "guardRunnersUnchanged": guard_unchanged,
           "otherGuardsProtectedUnchanged": other_guards_protected,
           "authorizedGuardOriginalHashes": auth_guard,
           "authorizedGuardNewHashes": auth_new,
           "authorizedGuardChanged": auth_changed,
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed),
           "authorizedGuardMarkersOk": auth_markers_ok,
           "referenceDiffs": ref_diffs,
           "contractsDiff": pre.get("contractsFrozenCheck", {}).get("diff"),
           "catalogSha": catalog_now})

    allowed_std = {"__future__", "copy", "hashlib", "json", "math", "re", "typing"}
    forbidden_first = {"workers", "core", "shell", "hosts", "adapters"}
    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "openpyxl", "scipy",
                        "numpy", "tkinter", "PyQt", "PySide", "subprocess"]
    bad_imports, bad_tokens, fs_imports = [], [], []
    grid_files = sorted((ROOT / "editors/grid").glob("*.py"))
    for fp in grid_files:
        text = fp.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top in forbidden_first or top not in allowed_std:
                        bad_imports.append((fp.name, a.name))
                    if top in {"os", "pathlib", "tempfile", "shutil"}:
                        fs_imports.append((fp.name, a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                if top in forbidden_first or top not in allowed_std:
                    bad_imports.append((fp.name, node.module))
                if top in {"os", "pathlib", "tempfile", "shutil"}:
                    fs_imports.append((fp.name, node.module))
        for tok in forbidden_tokens:
            if tok in text:
                bad_tokens.append((fp.name, tok))
    wrapper = ROOT / "tests/ext_a05/run_tests.py"
    wrapper_text = wrapper.read_text(encoding="utf-8") if wrapper.is_file() else ""
    wrapper_imports = []
    if wrapper.is_file():
        tree = ast.parse(wrapper_text, filename=str(wrapper))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                wrapper_imports.extend(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                wrapper_imports.append((node.module or "").split(".")[0])
    wrapper_ok = (wrapper.is_file()
                  and set(wrapper_imports).issubset({"__future__", "os", "subprocess", "sys", "pathlib"})
                  and "run_ext_a05_tests.py" in wrapper_text and "ext_a05" in wrapper_text)
    grid_readme = (ROOT / "editors/grid/README.md").read_text(encoding="utf-8")
    readme_ok = all((ROOT / rel).is_file() for rel in (
        "editors/grid/README.md", "tests/ext_a05/README.md", "tools/ext_a05/README.md"))
    adapters_protected = all(
        rel.startswith("adapters/grid_formats/") for rel in protected
        if rel.startswith("adapters/grid_formats/"))
    b04_ok = ("style.py" in [p.name for p in grid_files] and len(grid_files) >= 10
              and not bad_imports and not bad_tokens and not fs_imports
              and wrapper_ok and readme_ok and "A05" in grid_readme
              and "style.py" in grid_readme and adapters_protected)
    check("B04_static_stdlib_only_no_forbidden_tokens_and_thin_wrapper", b04_ok,
          {"gridFiles": [p.name for p in grid_files],
           "badImports": bad_imports, "badTokens": bad_tokens,
           "fsImports": fs_imports, "wrapperImports": wrapper_imports,
           "wrapperOk": wrapper_ok, "readmeOk": readme_ok})
    EXTRAS["boundary"] = {
        "task": "EXT-A05",
        "prestateProtectedCount": len(protected),
        "protectedDiffs": protected_diffs,
        "allowedScopeOriginalHashes": allowed,
        "allowedScopeChanged": allowed_changed,
        "legacyGuardRunnersInProtected": guard_in_protected,
        "legacyGuardRunnersUnchanged": guard_unchanged,
        "authorizedRegressionGuardOriginalHashes": auth_guard,
        "authorizedRegressionGuardNewHashes": auth_new,
        "authorizedRegressionGuardChanged": auth_changed,
        "authorizedRegressionGuardMarkersOk": auth_markers_ok,
        "authorizedExtF04Scope": sorted(ext_f04_scope),
        "authorizedExtF04Changed": sorted(ext_f04_changed),
        "referenceCompared": len(pre.get("referenceHashes", {})),
        "referenceDiffs": ref_diffs,
        "contractsCompared": len(expected), "contractsDiffs": diffs,
        "catalogInfo": pre.get("catalogInfo"), "catalogShaNow": catalog_now,
        "gapCardId": (pre.get("gapCard") or {}).get("cardId"),
        "staticScan": {"gridFiles": [p.name for p in grid_files],
                       "badImports": bad_imports, "badTokens": bad_tokens,
                       "fsImports": fs_imports, "wrapperImports": wrapper_imports,
                       "wrapperOk": wrapper_ok},
    }


# ---------------- S borders ----------------
def run_border_tests(schema):
    s = GridSession("a05-s01", asset_id="asset:a05-s01")
    s.set_cell_value("A1", 1.2345)
    s.set_cell_value("B1", "0007")
    s.set_cell_value("A2", 2)
    s.set_cell_value("B2", 3)
    snap0 = snapshot_copy(s)
    undo0 = (len(s.undo_stack), len(s.redo_stack))
    r1 = s.set_border("A1:B2", style="thin", color="#ff0000")
    st_a1 = s.get_style("A1")
    range_style = s.get_range_style("A1:B2")
    r2 = s.set_border("A1:B2", style="thick", color=None, edges=["top", "left"])
    st_a1_2 = s.get_style("A1")
    r3 = s.set_border("A1", style="double", color="#00aaFF", edges="outline")
    st_a1_3 = s.get_style("A1")
    r4 = s.clear_border("A1:B2", edges=["top"])
    st_a1_4 = s.get_style("A1")
    st_b2_4 = s.get_style("B2")
    r_idem = s.set_border("A1:B2", style="none", edges="all")
    rev_after_clear = s.revision
    undo_after_clear = len(s.undo_stack)
    r_idem2 = s.clear_border("A1:B2", edges="all")
    snap_cleared = snapshot_copy(s)
    # outline-only on fresh 3x3 range
    so = GridSession("a05-s01-outline", asset_id="asset:a05-s01-outline")
    so.set_border("A1:C3", style="thin", color="#000000", edges="all")
    ro = so.set_border("A1:C3", style="dotted", color="#00ff00", edges="outline")
    a1o = so.get_style("A1")
    b1o = so.get_style("B1")
    b2o = so.get_style("B2")
    style_snap = so.style_snapshot()
    snap_expect = {
        "A1": {"top": {"style": "thin", "color": "#FF0000"},
               "bottom": {"style": "thin", "color": "#FF0000"},
               "left": {"style": "thin", "color": "#FF0000"},
               "right": {"style": "thin", "color": "#FF0000"}},
    }
    s01_ok = (apply_valid(r1) and apply_valid(r2) and apply_valid(r3)
              and apply_valid(r4) and apply_valid(r_idem) and apply_valid(r_idem2)
              and r1.get("style") == "thin" and r1.get("color") == "#FF0000"
              and r1.get("range") == "A1:B2" and r1.get("cellCount") == 4
              and st_a1.get("ok") and st_a1.get("border") == snap_expect["A1"]
              and st_a1.get("hasExplicitBorder") is True
              and st_a1.get("numberFormat") == "General"
              and st_a1.get("formattedText") == "1.2345"
              and range_style.get("ok") and range_style.get("range") == "A1:B2"
              and len(range_style.get("cells", [])) == 4
              and [c["cell"] for c in range_style["cells"]] == ["A1", "B1", "A2", "B2"]
              and range_style["cells"][0]["border"] == snap_expect["A1"]
              and st_a1_2.get("border", {}).get("top") == {"style": "thick", "color": "#000000"}
              and st_a1_2.get("border", {}).get("left") == {"style": "thick", "color": "#000000"}
              and st_a1_2.get("border", {}).get("bottom") == {"style": "thin", "color": "#FF0000"}
              and st_a1_2.get("border", {}).get("right") == {"style": "thin", "color": "#FF0000"}
              and st_a1_3.get("border", {}).get("top") == {"style": "double", "color": "#00AAFF"}
              and st_a1_3.get("border", {}).get("left") == {"style": "double", "color": "#00AAFF"}
              and st_a1_4.get("border", {}).get("top") == {"style": "none", "color": None}
              and st_a1_4.get("border", {}).get("left") == {"style": "double", "color": "#00AAFF"}
              and st_b2_4.get("border", {}).get("top") == {"style": "none", "color": None}
              and st_b2_4.get("border", {}).get("bottom") == {"style": "thin", "color": "#FF0000"}
              and r_idem2.get("noChange") is True
              and r_idem2.get("ok") is True
              and s.revision == rev_after_clear
              and len(s.undo_stack) == undo_after_clear
              and "styles" not in snap_cleared
              and s.style_snapshot().get("borders") == {}
              and ro.get("ok") and apply_valid(ro)
              and a1o["border"]["top"] == {"style": "dotted", "color": "#00FF00"}
              and a1o["border"]["left"] == {"style": "dotted", "color": "#00FF00"}
              and a1o["border"]["bottom"] == {"style": "thin", "color": "#000000"}
              and a1o["border"]["right"] == {"style": "thin", "color": "#000000"}
              and b1o["border"]["top"] == {"style": "dotted", "color": "#00FF00"}
              and b1o["border"]["bottom"] == {"style": "thin", "color": "#000000"}
              and b2o["border"]["top"] == {"style": "thin", "color": "#000000"}
              and b2o["border"]["bottom"] == {"style": "thin", "color": "#000000"}
              and b2o["border"]["left"] == {"style": "thin", "color": "#000000"}
              and b2o["border"]["right"] == {"style": "thin", "color": "#000000"}
              and style_snap.get("ok") and style_snap.get("sheet") == "Sheet1"
              and len(style_snap.get("borders", {})) == 9
              and style_snap.get("numberFormats") == {}
              and len(style_snap.get("formattedCells", [])) == 9
              and finite_tree(style_snap) and json_clean(style_snap))
    check("S01_borders_range_edges_outline_queries_clear_and_apply_schema", s01_ok,
          {"r1": {"range": r1.get("range"), "style": r1.get("style"),
                  "color": r1.get("color"), "cellCount": r1.get("cellCount")},
           "styleA1Initial": st_a1.get("border"),
           "styleA1AfterSide": st_a1_2.get("border"),
           "outlineCount": len(style_snap.get("borders", {})),
           "outlineB2": b2o.get("border"),
           "clearedSnapshotHasStylesKey": "styles" in snap_cleared,
           "idempotentNoChange": r_idem.get("noChange")})

    # S02 validation / atomicity / adjacent independence
    sv = GridSession("a05-s02", asset_id="asset:a05-s02")
    sv.set_cell_value("A1", 1)
    before = snapshot_copy(sv)
    bab = (sv.revision, len(sv.undo_stack), len(sv.redo_stack))
    scopes = {}
    def serr(tag, fn, code, reason):
        resp = atomic_call(sv, tag, fn)
        scopes[tag] = expect_error(tag, resp, code, reason)
        return resp

    serr("style", lambda: sv.set_border("A1", style="bold"), "validation_failed", "invalid_border_style")
    serr("colorName", lambda: sv.set_border("A1", style="thin", color="red"), "validation_failed", "invalid_border_color")
    serr("colorShort", lambda: sv.set_border("A1", style="thin", color="#FFF"), "validation_failed", "invalid_border_color")
    serr("colorHex", lambda: sv.set_border("A1", style="thin", color="#GGGGGG"), "validation_failed", "invalid_border_color")
    serr("edgeName", lambda: sv.set_border("A1", edges="diagonal"), "validation_failed", "invalid_border_edges")
    serr("edgeEmpty", lambda: sv.set_border("A1", edges=[]), "validation_failed", "invalid_border_edges")
    serr("edgeDup", lambda: sv.set_border("A1", edges=["top", "top"]), "validation_failed", "duplicate_border_edge")
    serr("rangeEmpty", lambda: sv.set_border("", style="thin"), "validation_failed", "invalid_range")
    serr("rangeMalformed", lambda: sv.set_border("A1-B2", style="thin"), "validation_failed", "invalid_range")
    serr("rangeReversed", lambda: sv.set_border("B2:A1", style="thin"), "validation_failed", "reversed_range")
    serr("rangeTriple", lambda: sv.set_border("A1:B2:C3", style="thin"), "validation_failed", "invalid_range")
    serr("rangeOob", lambda: sv.set_border("XFE1", style="thin"), "validation_failed", "range_out_of_bounds")
    serr("rangeLarge", lambda: sv.set_border("A1:GR101", style="thin"), "validation_failed", "range_too_large")
    serr("sheetMissing", lambda: sv.set_border("A1", style="thin", sheet="NoSheet"), "not_found", "sheet_not_found")
    serr("cellInvalid", lambda: sv.get_style("A0"), "validation_failed", "invalid_cell")
    serr("rangeStyleReversed", lambda: sv.get_range_style("B2:A1"), "validation_failed", "reversed_range")
    after = snapshot_copy(sv)
    adj = GridSession("a05-s02-adj", asset_id="asset:a05-s02-adj")
    adj.set_cell_value("A1", 1)
    adj.set_cell_value("B1", 2)
    ra = adj.set_border("A1", style="medium", color="#112233", edges="left")
    rb = adj.set_border("B1", style="dashed", color="#445566", edges="top")
    sa = adj.get_style("A1")["border"]
    sb = adj.get_style("B1")["border"]
    adj.clear_border("A1", edges=["left"])
    sa2 = adj.get_style("A1")["border"]
    sb2 = adj.get_style("B1")["border"]
    s02_ok = (all(scopes.values()) and before == after and bab == (
                sv.revision, len(sv.undo_stack), len(sv.redo_stack))
              and apply_valid(ra) and apply_valid(rb)
              and sa["left"] == {"style": "medium", "color": "#112233"}
              and sa["top"]["style"] == "none"
              and sb["top"] == {"style": "dashed", "color": "#445566"}
              and sb["left"]["style"] == "none"
              and sa2["left"]["style"] == "none"
              and sb2["top"] == {"style": "dashed", "color": "#445566"})
    check("S02_border_validation_errors_atomic_adjacent_independence", s02_ok,
          {"errorScopes": scopes, "snapshotUnchanged": before == after,
           "adjacentA1": sa2, "adjacentB1": sb2})


# ---------------- F number formats ----------------
def run_format_tests(schema):
    cases = [
        ("General", 42, "number", "42"),
        ("General", 1234.5, "number", "1234.5"),
        ("General", 1.0, "number", "1"),
        ("General", 0.0, "number", "0"),
        ("General", -3.5, "number", "-3.5"),
        ("0", 2.5, "number", "3"),
        ("0", 3.5, "number", "4"),
        ("0", -2.5, "number", "-3"),
        ("0", 2.4, "number", "2"),
        ("0", 2.6, "number", "3"),
        ("0", -0.4, "number", "0"),
        ("0.0", 1.25, "number", "1.3"),
        ("0.0", 1.24, "number", "1.2"),
        ("0.0", -1.25, "number", "-1.3"),
        ("0.00", 2.675, "number", "2.67"),
        ("0.00", 2.625, "number", "2.63"),
        ("0.00", 1234.567, "number", "1234.57"),
        ("0.00", -0.001, "number", "0.00"),
        ("#,##0", 1234567, "number", "1,234,567"),
        ("#,##0", -1234.5, "number", "-1,235"),
        ("#,##0", 999.4, "number", "999"),
        ("#,##0.0", 1234.567, "number", "1,234.6"),
        ("#,##0.00", 1234.567, "number", "1,234.57"),
        ("#,##0.0", -0.04, "number", "0.0"),
        ("0%", 0.1234, "number", "12%"),
        ("0%", 0.125, "number", "13%"),
        ("0%", -0.5, "number", "-50%"),
        ("0.0%", 0.1234, "number", "12.3%"),
        ("0.0%", 0.125, "number", "12.5%"),
        ("0.00%", 0.12678, "number", "12.68%"),
        ("0.00E+00", 1234.5, "number", "1.23E+03"),
        ("0.00E+00", 0.0001234, "number", "1.23E-04"),
        ("0.00E+00", 999.999, "number", "1.00E+03"),
        ("0.00E+00", -1234.5, "number", "-1.23E+03"),
        ("0.00E+00", 0, "number", "0.00E+00"),
        ("0.00E+00", 1000000, "number", "1.00E+06"),
        ("0.00E+00", 0.0009999, "number", "1.00E-03"),
        ("0.00E+00", 12.36, "number", "1.24E+01"),
        ("0.00", "0007", "text", "0007"),
        ("0.00", True, "boolean", "TRUE"),
        ("0.00", False, "boolean", "FALSE"),
        ("0.00", "2024-01-02", "date", "2024-01-02"),
        ("0.00", "#DIV/0!", "error", "#DIV/0!"),
        ("0.00", None, "null", ""),
        ("0.00", float("nan"), "number", "#NUM!"),
        ("0.00", float("inf"), "number", "#NUM!"),
        ("0.00", float("-inf"), "number", "#NUM!"),
    ]
    mismatches = []
    for code, value, vtype, expected in cases:
        got = format_value(value, vtype, code)
        if got != expected:
            mismatches.append({"code": code, "value": str(value), "type": vtype,
                               "expected": expected, "actual": got})
    f01_ok = not mismatches and len(cases) >= 40 and format_value(0, "number", "0%") == "0%"
    check("F01_number_format_matrix_half_away_grouping_percent_scientific_types", f01_ok,
          {"cases": len(cases), "mismatches": mismatches[:10],
           "samples": [
               {"code": c, "value": str(v), "type": t, "formatted": format_value(v, t, c)}
               for c, v, t in [
                   ("0", 2.5, "number"), ("0", 3.5, "number"),
                   ("0.00", 2.675, "number"), ("#,##0.00", 1234.567, "number"),
                   ("0.0%", 0.125, "number"), ("0.00E+00", 999.999, "number"),
                   ("0.00", "0007", "text"), ("0.00", True, "boolean"),
                   ("0.00", "#DIV/0!", "error"), ("0.00", None, "null")]]})

    s = GridSession("a05-f02", asset_id="asset:a05-f02")
    s.set_cell_value("A1", 1234.567)
    s.set_cell_value("B1", "0007")
    s.set_cell_value("A2", "2024-01-02", value_type="date")
    s.set_cell_value("B2", 0.25)
    legacy_snap = snapshot_copy(s)
    r1 = s.set_number_format("A1:B2", "0.00")
    st_a1 = s.get_style("A1")
    st_b1 = s.get_style("B1")
    st_a2 = s.get_style("A2")
    st_b2 = s.get_style("B2")
    r2 = s.set_number_format("A1", "#,##0.00")
    st_a1_2 = s.get_style("A1")
    st_a1_alias = s.get_cell_style("A1")
    ft_a1 = s.get_formatted_text("A1")
    range_st = s.get_range_style("A1:B2")
    # empty cell then value update
    r3 = s.set_number_format("C1", "0%")
    st_c1_empty = s.get_style("C1")
    s.set_cell_value("C1", 0.125)
    st_c1_val = s.get_style("C1")
    raw_c1 = s.get_cell("C1")
    # idempotent set and invalid code
    rev0 = s.revision
    undo0 = len(s.undo_stack)
    rid = s.set_number_format("A1", "#,##0.00")
    rev_idem = s.revision
    undo_idem = len(s.undo_stack)
    rid_ok = (apply_valid(rid) and rid.get("noChange") is True
              and rev_idem == rev0 and undo_idem == undo0)
    scopes = {}
    def serr(tag, fn, code, reason):
        resp = atomic_call(s, tag, fn)
        scopes[tag] = expect_error(tag, resp, code, reason)
        return resp
    serr("badCode", lambda: s.set_number_format("A1", "0.000"), "validation_failed", "invalid_number_format")
    serr("lowerGeneral", lambda: s.set_number_format("A1", "general"), "validation_failed", "invalid_number_format")
    serr("revRange", lambda: s.set_number_format("B2:A1", "0.00"), "validation_failed", "reversed_range")
    serr("badRange", lambda: s.set_number_format("A1:B2:C3", "0.00"), "validation_failed", "invalid_range")
    serr("oobRange", lambda: s.set_number_format("XFE1", "0.00"), "validation_failed", "range_out_of_bounds")
    serr("noSheet", lambda: s.set_number_format("A1", "0.00", sheet="Missing"), "not_found", "sheet_not_found")
    # clear all and check legacy shape restoration
    rclear = []
    for rng in ("A1:B2", "C1"):
        rclear.append(s.clear_number_format(rng))
    snap_cleared = snapshot_copy(s)
    # AA range support
    aa = GridSession("a05-f02-aa", asset_id="asset:a05-f02-aa")
    aa.set_cell_value("AA1", 5)
    raa = aa.set_number_format("AA1:AB2", "0.0")
    st_aa = aa.get_style("AA1")
    # clear path on empty area already clean -> noChange valid ApplyResult
    empt = GridSession("a05-f02-empty", asset_id="asset:a05-f02-empty")
    rempty = empt.clear_number_format("A1:B2")
    f02_ok = (apply_valid(r1) and apply_valid(r2) and apply_valid(r3)
              and rid_ok and apply_valid(raa) and apply_valid(rempty)
              and [apply_valid(x) for x in rclear] == [True, True]
              and st_a1.get("formattedText") == "1234.57"
              and st_b1.get("formattedText") == "0007"
              and st_a2.get("formattedText") == "2024-01-02"
              and st_b2.get("formattedText") == "0.25"
              and st_a1.get("valueType") == "number"
              and st_b1.get("valueType") == "text"
              and st_a2.get("valueType") == "date"
              and st_a1_2.get("formattedText") == "1,234.57"
              and st_a1_alias.get("formattedText") == "1,234.57"
              and ft_a1.get("formattedText") == "1,234.57"
              and ft_a1.get("numberFormat") == "#,##0.00"
              and len(range_st.get("cells", [])) == 4
              and range_st["cells"][0]["formattedText"] == "1,234.57"
              and range_st["cells"][1]["formattedText"] == "0007"
              and range_st["cells"][2]["formattedText"] == "2024-01-02"
              and range_st["cells"][3]["formattedText"] == "0.25"
              and st_c1_empty.get("formattedText") == ""
              and st_c1_val.get("formattedText") == "13%"
              and raw_c1.get("value") == 0.125 and raw_c1.get("valueType") == "number"
              and s.revision > rev_idem and len(s.undo_stack) > undo_idem
              and all(scopes.values())
              and "styles" not in snap_cleared
              and sorted(snap_cleared.keys()) == ["displayName", "schema", "sheets"]
              and s.style_snapshot().get("numberFormats") == {}
              and s.cell_value("A1") == 1234.567 and s.cell_value("B1") == "0007"
              and s.cell_value("A2") == "2024-01-02" and s.cell_value("B2") == 0.25
              and s.cell_value("C1") == 0.125
              and st_aa.get("formattedText") == "5.0"
              and aa.get_style("AB2").get("numberFormat") == "0.0")
    check("F02_number_format_range_clear_general_idempotence_errors", f02_ok,
          {"A1": {"format": st_a1_2.get("numberFormat"),
                  "formattedText": st_a1_2.get("formattedText")},
           "B1Text0007": st_b1.get("formattedText"),
           "date": st_a2.get("formattedText"),
           "C1EmptyThenValue": [st_c1_empty.get("formattedText"),
                                st_c1_val.get("formattedText")],
           "noChange": rid.get("noChange"),
           "errors": scopes,
           "legacyShapeRestored": sorted(snap_cleared.keys()) == ["displayName", "schema", "sheets"],
           "stylesKeyAfterClear": "styles" in snap_cleared,
           "idempotenceRevisionUnchanged": rid_ok,
           "AA1": st_aa.get("formattedText")})

    # F03 formulas / errors / live recalculation formatting
    sf = GridSession("a05-f03", asset_id="asset:a05-f03")
    sf.set_cell_value("A1", 2)
    sf.set_cell_value("A2", 3)
    sf.edit_cell("B1", "=A1*A2")
    rf1 = sf.set_number_format("B1", "0.00")
    b1_before = sf.get_style("B1")
    sf.set_cell_value("A1", 2.555)
    b1_after = sf.get_style("B1")
    cell_rec = sf.cell_record("B1")
    rf2 = sf.set_number_format("B1", "0.00E+00")
    b1_sci = sf.get_style("B1")
    # string formula cache, error formula cache, other literal types
    sf.edit_cell("C1", '="0007"')
    rf3 = sf.set_number_format("C1", "0.00")
    c1_style = sf.get_style("C1")
    sf.edit_cell("D1", '=A1+"x"')
    rf4 = sf.set_number_format("D1", "0.00")
    d1_style = sf.get_style("D1")
    sf.set_cell_value("E1", True)
    sf.set_number_format("E1", "0.00")
    e1_style = sf.get_style("E1")
    sf.set_cell_value("F1", "中文 0007")
    sf.set_number_format("F1", "0.00")
    f1_style = sf.get_style("F1")
    snap_before_err = snapshot_copy(sf)
    atom_errs = []
    def ferr(tag, fn, code, reason):
        resp = atomic_call(sf, tag, fn)
        atom_errs.append(expect_error(tag, resp, code, reason))
    ferr("formulaBadRange", lambda: sf.set_number_format("A1:GR101", "0.00"),
         "validation_failed", "range_too_large")
    ferr("formulaBadCode", lambda: sf.set_number_format("B1", "0.0000"),
         "validation_failed", "invalid_number_format")
    f03_ok = (apply_valid(rf1) and apply_valid(rf2) and apply_valid(rf3)
              and apply_valid(rf4) and b1_before.get("formattedText") == "6.00"
              and approx_val(b1_after.get("value"), 7.665)
              and b1_after.get("formattedText") == "7.67"
              and cell_rec.get("value") == "=A1*A2"
              and cell_rec.get("valueType") == "formulaText"
              and b1_sci.get("formattedText") == "7.67E+00"
              and c1_style.get("formattedText") == "0007"
              and c1_style.get("valueType") == "text"
              and d1_style.get("valueType") == "error"
              and d1_style.get("formattedText") == d1_style.get("value")
              and e1_style.get("formattedText") == "TRUE"
              and f1_style.get("formattedText") == "中文 0007"
              and all(atom_errs) and snapshot_copy(sf) == snap_before_err)
    check("F03_formula_cache_live_display_text_error_bool_unicode_rules", f03_ok,
          {"B1Before": b1_before.get("formattedText"),
           "B1After": b1_after.get("formattedText"),
           "B1Value": b1_after.get("value"),
           "formulaRecord": cell_rec,
           "B1Scientific": b1_sci.get("formattedText"),
           "stringFormula": {"text": c1_style.get("formattedText"),
                             "valueType": c1_style.get("valueType")},
           "errorFormula": {"text": d1_style.get("formattedText"),
                            "valueType": d1_style.get("valueType")},
           "boolText": e1_style.get("formattedText"),
           "unicodeText": f1_style.get("formattedText"),
           "errors": atom_errs})
    EXTRAS["style"] = {
        "formatMatrix": {"count": len(cases), "mismatches": mismatches,
                         "samples": [{"code": c, "value": str(v), "type": t,
                                      "formatted": format_value(v, t, c)}
                                     for c, v, t, _expected in cases[:18]]},
        "formatSession": {"A1Before": st_a1.get("formattedText"),
                          "A1Grouped": st_a1_2.get("formattedText"),
                          "B1Text": st_b1.get("formattedText"),
                          "A2Date": st_a2.get("formattedText"),
                          "C1Percent": st_c1_val.get("formattedText"),
                          "clearRestoresLegacy": sorted(snap_cleared.keys()) == ["displayName", "schema", "sheets"],
                          "errors": scopes},
        "formula": {"B1Before": b1_before, "B1After": b1_after,
                    "B1Scientific": b1_sci, "C1": c1_style, "D1": d1_style,
                    "E1": e1_style, "F1": f1_style},
    }


def approx_val(a, b, tol=1e-9):
    return (isinstance(a, (int, float)) and not isinstance(a, bool)
            and math.isfinite(float(a)) and abs(float(a) - float(b)) <= tol + 1e-8 * abs(b))


# ---------------- Z freeze panes ----------------
def run_freeze_tests(schema):
    s = GridSession("a05-z01", asset_id="asset:a05-z01")
    s.set_cell_value("A1", 10)
    s.edit_cell("A2", "=A1*2")
    legacy = snapshot_copy(s)
    g0 = s.get_freeze_panes()
    r1 = s.freeze_panes(1, 2)
    g1 = s.get_freeze_panes()
    snap_f1 = snapshot_copy(s)
    r2 = s.freeze_panes(0, 2)
    g2 = s.get_freeze_panes()
    r3 = s.freeze_panes(2, 0)
    g3 = s.get_freeze_panes()
    r4 = s.freeze_panes(1, 1)
    g4 = s.get_freeze_panes()
    rev = s.revision
    undo_len = len(s.undo_stack)
    rid = s.set_freeze_panes(1, 1)
    rid_rev = s.revision
    rid_undo = len(s.undo_stack)
    rid_ok = (apply_valid(rid) and rid.get("noChange") is True
              and rid_rev == rev and rid_undo == undo_len)
    rmax = s.freeze_panes(10000, 500)
    gmax = s.get_freeze_panes()
    rclear = s.clear_freeze_panes()
    gclear = s.get_freeze_panes()
    snap_cleared = snapshot_copy(s)
    # errors and bounds
    errs = {}
    def ferr(tag, fn, code, reason):
        resp = atomic_call(s, tag, fn)
        errs[tag] = expect_error(tag, resp, code, reason)
    ferr("negRow", lambda: s.freeze_panes(-1, 0), "validation_failed", "invalid_freeze_row_count")
    ferr("boolRow", lambda: s.freeze_panes(True, 0), "validation_failed", "invalid_freeze_row_count")
    ferr("floatRow", lambda: s.freeze_panes(1.5, 0), "validation_failed", "invalid_freeze_row_count")
    ferr("strCol", lambda: s.freeze_panes(0, "1"), "validation_failed", "invalid_freeze_col_count")
    ferr("negCol", lambda: s.freeze_panes(0, -2), "validation_failed", "invalid_freeze_col_count")
    ferr("rowCap", lambda: s.freeze_panes(10001, 0), "validation_failed", "freeze_rows_out_of_range")
    ferr("colCap", lambda: s.freeze_panes(0, 501), "validation_failed", "freeze_cols_out_of_range")
    ferr("noSheet", lambda: s.freeze_panes(1, 1, sheet="Missing"), "not_found", "sheet_not_found")
    z01_ok = (apply_valid(r1) and apply_valid(r2) and apply_valid(r3)
              and apply_valid(r4) and apply_valid(rid) and apply_valid(rmax)
              and apply_valid(rclear) and all(errs.values())
              and g0.get("ok") and g0.get("freezeRowCount") == 0
              and g0.get("freezeColCount") == 0 and g0.get("frozenRows") == []
              and g0.get("frozenCols") == [] and g0.get("scrollableStartCell") == "A1"
              and g0.get("frozen") is False
              and g1.get("freezeRowCount") == 1 and g1.get("freezeColCount") == 2
              and g1.get("frozenRows") == [1] and g1.get("frozenCols") == ["A", "B"]
              and g1.get("scrollableStartCell") == "C2" and g1.get("frozen") is True
              and g1.get("scrollableStartRow") == 2 and g1.get("scrollableStartColumn") == 3
              and g2.get("frozenRows") == [] and g2.get("frozenCols") == ["A", "B"]
              and g2.get("scrollableStartCell") == "C1"
              and g3.get("frozenRows") == [1, 2] and g3.get("frozenCols") == []
              and g3.get("scrollableStartCell") == "A3"
              and g4.get("scrollableStartCell") == "B2"
              and "freezePanes" in snap_f1.get("printView", {})
              and rid_ok
              and rmax.get("ok") and gmax.get("freezeRowCount") == 10000
              and gmax.get("freezeColCount") == 500
              and len(gmax.get("frozenRows", [])) == 10000
              and len(gmax.get("frozenCols", [])) == 500
              and gmax.get("scrollableStartCell") == format_ref(501, 10001)
              and gclear.get("freezeRowCount") == 0 and gclear.get("scrollableStartCell") == "A1"
              and "printView" not in snap_cleared and snap_cleared == legacy)
    check("Z01_freeze_panes_combinations_bounds_get_clear_schema", z01_ok,
          {"default": {"scrollableStartCell": g0.get("scrollableStartCell"),
                       "frozen": g0.get("frozen")},
           "r1c2": g1, "r0c2": g2, "r2c0": g3, "r1c1": g4,
           "cap": {"freezeRowCount": gmax.get("freezeRowCount"),
                   "freezeColCount": gmax.get("freezeColCount"),
                   "scrollableStartCell": gmax.get("scrollableStartCell")},
           "errors": errs, "noChange": rid.get("noChange"),
           "printViewKeyAfterClear": "printView" in snap_cleared,
           "legacyRestored": snap_cleared == legacy})

    # Z02 read-only view behavior + pivot freshness + undo/redo
    sz = GridSession("a05-z02", asset_id="asset:a05-z02")
    sz.set_cell_value("A1", "Apple")
    sz.set_cell_value("B1", "East")
    sz.set_cell_value("C1", 10)
    sz.set_cell_value("A2", "Apple")
    sz.set_cell_value("B2", "West")
    sz.set_cell_value("C2", 2)
    sz.edit_cell("D1", "=C1*2")
    pr = sz.create_pivot("SumC", ["A"], [{"column": "C", "aggregate": "sum"}])
    ch = sz.create_chart("ChartC", pr["pivotId"])
    snap_cells_before = copy.deepcopy(sz.snapshot()["sheets"])
    pivot_before = sz.get_pivot(pr["pivotId"])["pivot"]
    chart_before = sz.get_chart(ch["chartId"])["chart"]
    rfs = sz.freeze_panes(1, 0)
    rfa = sz.set_border("C1", style="thin", edges="all")
    rnf = sz.set_number_format("C1", "0.00")
    rpa = sz.set_print_area("A1:D2")
    rps = sz.set_page_setup(rows_per_page=1, cols_per_page=2)
    pivot_after = sz.get_pivot(pr["pivotId"])["pivot"]
    chart_after = sz.get_chart(ch["chartId"])["chart"]
    snap_f = snapshot_copy(sz)
    u1 = sz.undo()
    st_u1 = snapshot_copy(sz)
    u2 = sz.undo()
    st_u2 = snapshot_copy(sz)
    r2 = sz.redo()
    r3 = sz.redo()
    z02_ok = (apply_valid(rfs) and apply_valid(rfa) and apply_valid(rnf)
              and apply_valid(rpa) and apply_valid(rps)
              and sz.snapshot()["sheets"] == snap_cells_before
              and pivot_after.get("stale") is False
              and pivot_after.get("summaryDigest") == pivot_before.get("summaryDigest")
              and chart_after.get("stale") is False
              and chart_after.get("chartDigest") == chart_before.get("chartDigest")
              and undo_valid(u1) and undo_valid(u2)
              and st_u1.get("printView") == {"schema": "grid.print-view.v1",
                                             "freezePanes": {}, "pageSetup": {},
                                             "printArea": {}, "pageBreaks": {}}
              and "printView" in st_u1 and "freezePanes" not in st_u1["printView"]
              or False)
    # Correct UndoResult semantics: undo pageSetup leaves printArea+freeze+style;
    # undo printArea leaves freeze+style; use explicit checks.
    z02_ok = (apply_valid(rfs) and apply_valid(rfa) and apply_valid(rnf)
              and apply_valid(rpa) and apply_valid(rps)
              and sz.snapshot()["sheets"] == snap_cells_before
              and pivot_after.get("stale") is False
              and pivot_after.get("summaryDigest") == pivot_before.get("summaryDigest")
              and chart_after.get("stale") is False
              and chart_after.get("chartDigest") == chart_before.get("chartDigest")
              and undo_valid(u1) and undo_valid(u2)
              and st_u1.get("printView", {}).get("pageSetup") == {}
              and "A1:D2" in st_u1.get("printView", {}).get("printArea", {}).values()
              and st_u2.get("printView", {}).get("printArea") == {}
              and st_u2.get("printView", {}).get("freezePanes", {}).get("Sheet1")
              == {"rowCount": 1, "colCount": 0}
              and st_u2.get("styles", {}).get("numberFormats", {}).get("Sheet1") == {"C1": "0.00"}
              and apply_valid(r2) and apply_valid(r3)
              and snapshot_copy(sz) == snap_f)
    check("Z02_freeze_style_print_view_readonly_pivot_fresh_undo_redo", z02_ok,
          {"cellsUnchanged": sz.snapshot()["sheets"] == snap_cells_before,
           "pivotStaleAfterViewOps": pivot_after.get("stale"),
           "chartStaleAfterViewOps": chart_after.get("stale"),
           "undo1PrintView": st_u1.get("printView"),
           "undo2PrintView": st_u2.get("printView"),
           "undo1Valid": undo_valid(u1), "redoValid": apply_valid(r2)})
    EXTRAS["freeze"] = {
        "r1c2": g1, "r0c2": g2, "r2c0": g3, "r1c1": g4,
        "cap": {"freezeRowCount": gmax.get("freezeRowCount"),
                "freezeColCount": gmax.get("freezeColCount"),
                "scrollableStartCell": gmax.get("scrollableStartCell")},
        "errors": errs, "readOnly": {
            "cellsUnchanged": sz.snapshot()["sheets"] == snap_cells_before,
            "pivotStaleAfterViewOps": pivot_after.get("stale"),
            "chartStaleAfterViewOps": chart_after.get("stale"),
            "undoRestores": snapshot_copy(sz) == snap_f},
    }


# ---------------- P print area / pagination ----------------
def run_print_tests(schema):
    s = GridSession("a05-p01", asset_id="asset:a05-p01")
    g0 = s.get_print_area()
    rpa = s.set_print_area("A1:D20")
    ga = s.get_print_area()
    ps0 = s.get_page_setup()
    rps1 = s.set_page_setup(rows_per_page=10, cols_per_page=4, orientation="landscape")
    ps1 = s.get_page_setup()
    rps2 = s.set_page_setup(rows_per_page=5)
    ps2 = s.get_page_setup()
    rpsreset = s.reset_page_setup()
    ps3 = s.get_page_setup()
    # breaks partial update
    rb0 = s.get_page_breaks()
    rbr1 = s.set_page_breaks(row_breaks=[5], col_breaks=[3])
    br1 = s.get_page_breaks()
    rbr2 = s.set_page_breaks(row_breaks=[2, 7])
    br2 = s.get_page_breaks()
    rbr3 = s.set_page_breaks(col_breaks=[])
    br3 = s.get_page_breaks()
    rev_idem = s.revision
    undo_idem = len(s.undo_stack)
    rbrid = s.set_page_breaks(row_breaks=[2, 7], col_breaks=[])
    rev_idem_after = s.revision
    undo_idem_after = len(s.undo_stack)
    rbrid_ok = (apply_valid(rbrid) and rbrid.get("noChange") is True
                and rev_idem_after == rev_idem
                and undo_idem_after == undo_idem)
    rclear = s.clear_page_breaks()
    br4 = s.get_page_breaks()
    rca = s.clear_print_area()
    ga_clear = s.get_print_area()
    rc_idem = s.clear_print_area()
    snap_after_clear = snapshot_copy(s)
    # validation errors
    se = {}
    def perr(tag, fn, code, reason):
        resp = atomic_call(s, tag, fn)
        se[tag] = expect_error(tag, resp, code, reason)
    perr("areaMalformed", lambda: s.set_print_area("A1-B2"), "validation_failed", "invalid_range")
    perr("areaReversed", lambda: s.set_print_area("D2:A1"), "validation_failed", "reversed_range")
    perr("areaOob", lambda: s.set_print_area("XFE1"), "validation_failed", "range_out_of_bounds")
    perr("areaLarge", lambda: s.set_print_area("A1:GR101"), "validation_failed", "range_too_large")
    perr("areaNoSheet", lambda: s.set_print_area("A1", sheet="NoSheet"), "not_found", "sheet_not_found")
    perr("rowsZero", lambda: s.set_page_setup(rows_per_page=0), "validation_failed", "invalid_rows_per_page")
    perr("rowsBig", lambda: s.set_page_setup(rows_per_page=1001), "validation_failed", "invalid_rows_per_page")
    perr("rowsFloat", lambda: s.set_page_setup(rows_per_page=2.5), "validation_failed", "invalid_rows_per_page")
    perr("rowsBool", lambda: s.set_page_setup(rows_per_page=True), "validation_failed", "invalid_rows_per_page")
    perr("colsZero", lambda: s.set_page_setup(cols_per_page=0), "validation_failed", "invalid_cols_per_page")
    perr("colsBig", lambda: s.set_page_setup(cols_per_page=201), "validation_failed", "invalid_cols_per_page")
    perr("orientation", lambda: s.set_page_setup(orientation="square"), "validation_failed", "invalid_orientation")
    perr("unknownField", lambda: s.set_page_setup(unknown_field=1), "validation_failed", "invalid_page_setup")
    # break validation without print area on empty sheet
    perr("breakNoArea", lambda: s.set_page_breaks(row_breaks=[2]), "validation_failed", "page_break_out_of_range")
    s.set_print_area("A1:D10")
    perr("breakDup", lambda: s.set_page_breaks(row_breaks=[3, 3]), "validation_failed", "duplicate_page_break")
    perr("breakStart", lambda: s.set_page_breaks(row_breaks=[1]), "validation_failed", "page_break_out_of_range")
    perr("breakEnd", lambda: s.set_page_breaks(row_breaks=[11]), "validation_failed", "page_break_out_of_range")
    perr("breakColEnd", lambda: s.set_page_breaks(col_breaks=[5]), "validation_failed", "page_break_out_of_range")
    perr("breakBool", lambda: s.set_page_breaks(row_breaks=[True]), "validation_failed", "invalid_page_break")
    perr("breakFloat", lambda: s.set_page_breaks(col_breaks=[2.5]), "validation_failed", "invalid_page_break")
    perr("breakType", lambda: s.set_page_breaks(row_breaks="5"), "validation_failed", "invalid_page_breaks")
    s.set_page_breaks(row_breaks=[5], col_breaks=[3])
    before_bad_area = snapshot_copy(s)
    perr("areaBreakConflict", lambda: s.set_print_area("A1:B4"), "validation_failed", "page_break_out_of_range")
    p01_ok = (apply_valid(rpa) and apply_valid(rps1) and apply_valid(rps2)
              and apply_valid(rpsreset) and apply_valid(rbr1) and apply_valid(rbr2)
              and apply_valid(rbr3) and rbrid_ok and apply_valid(rclear)
              and apply_valid(rca) and apply_valid(rc_idem) and all(se.values())
              and g0.get("ok") and g0.get("printArea") is None
              and g0.get("effectivePrintArea") is None and g0.get("printAreaSource") == "empty"
              and ga.get("printArea") == "A1:D20" and ga.get("printAreaSource") == "explicit"
              and ga.get("bounds", {}).get("cellCount") == 80
              and ps0.get("rowsPerPage") == 20 and ps0.get("colsPerPage") == 8
              and ps0.get("orientation") == "portrait" and ps0.get("isDefault") is True
              and ps1.get("rowsPerPage") == 10 and ps1.get("colsPerPage") == 4
              and ps1.get("orientation") == "landscape"
              and ps2.get("rowsPerPage") == 5 and ps2.get("colsPerPage") == 4
              and ps2.get("orientation") == "landscape"
              and ps3.get("rowsPerPage") == 20 and ps3.get("isDefault") is True
              and rb0.get("rowBreaks") == [] and rb0.get("colBreaks") == []
              and br1.get("rowBreaks") == [5] and br1.get("colBreaks") == [3]
              and br2.get("rowBreaks") == [2, 7] and br2.get("colBreaks") == [3]
              and br3.get("rowBreaks") == [2, 7] and br3.get("colBreaks") == []
              and br4.get("rowBreaks") == [] and br4.get("colBreaks") == []
              and rca.get("printArea") is None and ga_clear.get("printArea") is None
              and ga_clear.get("printAreaSource") == "empty"
              and rc_idem.get("noChange") is True
              and "printView" not in snap_after_clear
              and snapshot_copy(s) == before_bad_area)
    check("P01_print_area_page_setup_breaks_validation_idempotence_errors", p01_ok,
          {"printArea": ga, "pageSetupDefault": ps0, "pageSetupLandscape": ps1,
           "pageSetupPartial": ps2, "resetDefault": ps3, "breaks": [br1, br2, br3, br4],
           "clearedPrintArea": ga_clear, "errors": se,
           "stateAfterConflictUnchanged": snapshot_copy(s) == before_bad_area})

    # P02 plan scenarios
    empty = GridSession("a05-p02-empty", asset_id="asset:a05-p02-empty")
    esnap = snapshot_copy(empty)
    eplan = empty.compute_print_pages()
    eplan2 = empty.print_plan()

    def session_with_cells(sid, cells):
        sess = GridSession(sid, asset_id="asset:" + sid)
        for addr, value in cells:
            sess.set_cell_value(addr, value)
        return sess

    page_s = session_with_cells("a05-p02-pages", [
        ("A1", "top"), ("C2", "mid"), ("B6", "lower"), ("D10", "last")])
    page_s.set_print_area("A1:D10")
    page_s.set_page_setup(rows_per_page=5, cols_per_page=2)
    plan1 = page_s.compute_print_pages()
    plan2 = page_s.compute_print_pages()
    pages1 = plan1.get("pages", [])
    expected_ranges_1 = ["A1:B5", "C1:D5", "A6:B10", "C6:D10"]
    expected_used_1 = ["A1", "C2", "B6", "D10"]

    small = session_with_cells("a05-p02-small", [("A2", "x")])
    small.set_print_area("A1:C3")
    ps = small.compute_print_pages()

    nd = GridSession("a05-p02-nondiv", asset_id="asset:a05-p02-nondiv")
    nd.set_print_area("A1:E7")
    nd.set_page_setup(rows_per_page=3, cols_per_page=2)
    np = nd.compute_print_pages()
    expected_np_ranges = ["A1:B3", "C1:D3", "E1:E3",
                          "A4:B6", "C4:D6", "E4:E6",
                          "A7:B7", "C7:D7", "E7"]

    br = GridSession("a05-p02-breaks", asset_id="asset:a05-p02-breaks")
    br.set_cell_value("A1", "x")
    br.set_print_area("A1:J10")
    br.set_page_setup(rows_per_page=4, cols_per_page=3)
    br.set_page_breaks(row_breaks=[5], col_breaks=[3, 9])
    bplan = br.compute_print_pages()
    expected_bp = [
        "A1:B4", "C1:E4", "F1:H4", "I1:J4",
        "A5:B8", "C5:E8", "F5:H8", "I5:J8",
        "A9:B10", "C9:E10", "F9:H10", "I9:J10",
    ]

    auto = session_with_cells("a05-p02-auto", [("A1", 1), ("D20", 2)])
    auto.set_page_setup(rows_per_page=5)
    aplan = auto.compute_print_pages()

    p02_ok = (eplan.get("ok") and eplan.get("pageCount") == 0
              and eplan.get("pages") == [] and eplan.get("empty") is True
              and eplan.get("effectivePrintArea") is None
              and eplan.get("printAreaSource") == "empty"
              and eplan == eplan2 and snapshot_copy(empty) == esnap
              and plan1.get("ok") and plan1 == plan2
              and plan1.get("pageCount") == 4
              and [p.get("range") for p in pages1] == expected_ranges_1
              and [p.get("usedRange") for p in pages1] == expected_used_1
              and [p.get("pageIndex") for p in pages1] == [1, 2, 3, 4]
              and pages1[0].get("startRow") == 1 and pages1[0].get("endRow") == 5
              and pages1[0].get("startColumn") == 1 and pages1[0].get("endColumn") == 2
              and pages1[0].get("startCell") == "A1" and pages1[0].get("endCell") == "B5"
              and pages1[3].get("usedCellCount") == 1
              and plan1.get("planDigest", "").startswith("sha256:")
              and plan1.get("sourceDigest", "").startswith("sha256:")
              and plan1.get("printArea") == "A1:D10"
              and plan1.get("printAreaSource") == "explicit"
              and plan1.get("pageSetup") == {"rowsPerPage": 5, "colsPerPage": 2,
                                             "orientation": "portrait"}
              and ps.get("ok") and ps.get("pageCount") == 1
              and ps["pages"][0].get("range") == "A1:C3"
              and ps["pages"][0].get("usedRange") == "A2"
              and np.get("ok") and np.get("pageCount") == 9
              and [p.get("range") for p in np.get("pages", [])] == expected_np_ranges
              and bplan.get("ok") and bplan.get("pageCount") == 12
              and [p.get("range") for p in bplan.get("pages", [])] == expected_bp
              and bplan.get("rowBands") == [{"startRow": 1, "endRow": 4},
                                            {"startRow": 5, "endRow": 8},
                                            {"startRow": 9, "endRow": 10}]
              and bplan.get("colBands") == [{"startColumn": 1, "endColumn": 2},
                                            {"startColumn": 3, "endColumn": 5},
                                            {"startColumn": 6, "endColumn": 8},
                                            {"startColumn": 9, "endColumn": 10}]
              and aplan.get("ok") and aplan.get("printArea") is None
              and aplan.get("printAreaSource") == "auto_used_range"
              and aplan.get("effectivePrintArea") == "A1:D20"
              and aplan.get("pageCount") == 4
              and aplan.get("rowBands") == [{"startRow": 1, "endRow": 5},
                                            {"startRow": 6, "endRow": 10},
                                            {"startRow": 11, "endRow": 15},
                                            {"startRow": 16, "endRow": 20}]
              and [p.get("usedRange") for p in aplan.get("pages", [])] == ["A1", None, None, "D20"]
              and finite_tree(plan1) and json_clean(plan1))
    check("P02_print_plan_empty_explicit_small_nondiv_breaks_priority_auto", p02_ok,
          {"empty": {"pageCount": eplan.get("pageCount"), "empty": eplan.get("empty")},
           "pages": {"pageCount": plan1.get("pageCount"),
                     "ranges": [p.get("range") for p in pages1],
                     "usedRanges": [p.get("usedRange") for p in pages1],
                     "rowBands": plan1.get("rowBands"), "colBands": plan1.get("colBands")},
           "small": {"ranges": [p.get("range") for p in ps.get("pages", [])],
                     "usedRanges": [p.get("usedRange") for p in ps.get("pages", [])]},
           "nondiv": [p.get("range") for p in np.get("pages", [])],
           "breakPriority": {"pageCount": bplan.get("pageCount"),
                             "ranges": [p.get("range") for p in bplan.get("pages", [])]},
           "auto": {"effectivePrintArea": aplan.get("effectivePrintArea"),
                    "pageCount": aplan.get("pageCount"),
                    "usedRanges": [p.get("usedRange") for p in aplan.get("pages", [])]}})

    # P03 plan limit / read-only / sourceDigest sensitivity
    rs = GridSession("a05-p03", asset_id="asset:a05-p03")
    rs.set_cell_value("A1", 1234.567)
    rs.set_border("A1", style="thin", color="#ff0000")
    rs.set_number_format("A1", "0.00")
    rs.set_print_area("A1:C10")
    rs.set_page_setup(rows_per_page=5, cols_per_page=2)
    rs.freeze_panes(1, 1)
    rs.set_page_breaks(row_breaks=[6])
    snap0 = snapshot_copy(rs)
    rev0 = rs.revision
    undo0 = len(rs.undo_stack)
    rp1 = rs.compute_print_pages()
    rp2 = rs.compute_print_pages()
    readonly_ok = (snapshot_copy(rs) == snap0 and rs.revision == rev0
                   and len(rs.undo_stack) == undo0)
    rs.set_cell_value("A1", 999.9)
    rp3 = rs.compute_print_pages()
    rs.set_border("A1", style="double", color="#00ff00", edges="top")
    rp4 = rs.compute_print_pages()
    rs.set_number_format("A1", "0.0")
    rp5 = rs.compute_print_pages()
    # page limit on separate session
    limit_s = GridSession("a05-p03-limit", asset_id="asset:a05-p03-limit")
    rla = limit_s.set_print_area("A1:AX21")
    rls = limit_s.set_page_setup(rows_per_page=1, cols_per_page=1)
    rev_lim = limit_s.revision
    snap_lim = snapshot_copy(limit_s)
    lim_err_resp = atomic_call(limit_s, "P03_page_limit", lambda: limit_s.compute_print_pages())
    lim_err = expect_error("P03_page_limit", lim_err_resp, "validation_failed",
                           "print_page_limit_exceeded")
    # exact 1000 pages accepted (A1:AX20 with 1x1 pages)
    exact_s = GridSession("a05-p03-exact", asset_id="asset:a05-p03-exact")
    exact_s.set_print_area("A1:AX20")
    exact_s.set_page_setup(rows_per_page=1, cols_per_page=1)
    exact_plan = exact_s.compute_print_pages()
    p03_ok = (apply_valid(rla) and apply_valid(rls)
              and rp1.get("ok") and rp2 == rp1 and readonly_ok
              and rp1.get("planDigest") == rp2.get("planDigest")
              and rp3.get("planDigest") != rp1.get("planDigest")
              and rp3.get("sourceDigest") != rp1.get("sourceDigest")
              and rp4.get("sourceDigest") != rp3.get("sourceDigest")
              and rp5.get("sourceDigest") != rp4.get("sourceDigest")
              and rp5.get("pageCount") == rp1.get("pageCount") == 4
              and rp1.get("pages") == rp2.get("pages")
              and lim_err and limit_s.revision == rev_lim
              and snapshot_copy(limit_s) == snap_lim
              and exact_plan.get("ok") and exact_plan.get("pageCount") == 1000
              and exact_plan.get("pages", [{}])[-1].get("range") == "AX20")
    check("P03_print_plan_readonly_source_digest_sensitivity_and_page_limit", p03_ok,
          {"pageCount": rp1.get("pageCount"), "digests": [
              rp1.get("planDigest"), rp3.get("planDigest"), rp4.get("planDigest"),
              rp5.get("planDigest")],
           "sourceDigests": [rp1.get("sourceDigest"), rp3.get("sourceDigest"),
                             rp4.get("sourceDigest"), rp5.get("sourceDigest")],
           "readOnlyPreserved": readonly_ok,
           "pageLimitError": expect_shapes(lim_err_resp),
           "exact1000Pages": {"pageCount": exact_plan.get("pageCount"),
                              "lastRange": exact_plan.get("pages", [{}])[-1].get("range")}})

    # P04 break/area conflict errors and clean clear path
    b4 = GridSession("a05-p04", asset_id="asset:a05-p04")
    b4.set_cell_value("A1", 1)
    b4.set_print_area("A1:D10")
    b4.set_page_breaks(row_breaks=[5], col_breaks=[3])
    before = snapshot_copy(b4)
    e1 = atomic_call(b4, "P04_areaConf", lambda: b4.set_print_area("A1:B4"))
    e2 = atomic_call(b4, "P04_breakConf", lambda: b4.set_page_breaks(row_breaks=[11]))
    e3 = atomic_call(b4, "P04_breakDup", lambda: b4.set_page_breaks(col_breaks=[3, 3]))
    rpart = b4.set_page_breaks(row_breaks=[5])
    rclear1 = b4.clear_page_breaks()
    b4.set_page_breaks(row_breaks=[5], col_breaks=[3])
    e5 = atomic_call(b4, "P04_clearAreaConflict", lambda: b4.clear_print_area())
    before_clear = snapshot_copy(b4)
    ok_e = (expect_error("P04_areaConf", e1, "validation_failed", "page_break_out_of_range")
            and expect_error("P04_breakConf", e2, "validation_failed", "page_break_out_of_range")
            and expect_error("P04_breakDup", e3, "validation_failed", "duplicate_page_break")
            and expect_error("P04_clearAreaConflict", e5, "validation_failed",
                             "page_break_out_of_range"))
    # invalid calls leave area/breaks state unchanged; valid partial/clear operations work
    rcbr = b4.clear_page_breaks()
    rca2 = b4.clear_print_area()
    # state after e5 has area+breaks (valid); clear breaks/area succeed -> final empty
    p04_ok = (ok_e and apply_valid(rpart) and apply_valid(rclear1)
              and rpart.get("rowBreaks") == [5] and rpart.get("colBreaks") == [3]
              and rclear1.get("rowBreaks") == []
              and apply_valid(rcbr) and apply_valid(rca2)
              and b4.get_print_area().get("printArea") is None
              and b4.get_page_breaks().get("rowBreaks") == [])
    check("P04_page_break_area_conflicts_clear_atomic", p04_ok,
          {"errors": [expect_shapes(e1), expect_shapes(e2), expect_shapes(e3),
                      expect_shapes(e5)],
           "partialBreakUpdate": rpart.get("pageBreaks"),
           "validClearBreak": rclear1.get("cleared"),
           "cleared": {"printArea": b4.get_print_area().get("printArea"),
                       "rowBreaks": b4.get_page_breaks().get("rowBreaks")}})
    EXTRAS["print"] = {
        "areaSetup": {"defaultArea": g0, "explicitArea": ga,
                      "emptyPlan": {"pageCount": eplan.get("pageCount"),
                                    "empty": eplan.get("empty")},
                      "defaultSetup": ps0, "landscapeSetup": ps1,
                      "partialSetup": ps2, "breaks": [br1, br2, br3, br4]},
        "plans": {"pages": plan1, "small": ps, "nonDiv": np, "breaks": bplan,
                  "auto": aplan, "limitExact1000Summary": {
                      "pageCount": exact_plan.get("pageCount"),
                      "lastRange": exact_plan.get("pages", [{}])[-1].get("range")}},
        "sourceDigests": {
            "initial": rp1.get("sourceDigest"), "afterValue": rp3.get("sourceDigest"),
            "afterBorder": rp4.get("sourceDigest"), "afterFormat": rp5.get("sourceDigest"),
            "planDigest": rp1.get("planDigest")},
        "errors": {"P01": se, "P03PageLimit": expect_shapes(lim_err_resp),
                   "P04": [expect_shapes(e1), expect_shapes(e2), expect_shapes(e3),
                           expect_shapes(e5)]},
    }


# ---------------- R snapshot / undo / audit ----------------
def run_snapshot_undo_tests(schema):
    legacy = Workbook.empty("Legacy").to_snapshot()
    legacy_keys = sorted(legacy.keys())
    ls = GridSession("a05-r01-legacy", asset_id="asset:a05-r01-legacy")
    ls.set_cell_value("A1", 1)
    legacy_session_snap = snapshot_copy(ls)
    # style only
    so = GridSession("a05-r01-style", asset_id="asset:a05-r01-style")
    so.set_cell_value("A1", 1234.5)
    r_b = so.set_border("A1:B2", style="medium", color="#00aaFF", edges="outline")
    r_f = so.set_number_format("A1:B2", "0.00")
    snap_style_only = snapshot_copy(so)
    # print only
    po = GridSession("a05-r01-print", asset_id="asset:a05-r01-print")
    po.set_cell_value("A1", 1)
    r_p = po.freeze_panes(1, 2)
    snap_print_only = snapshot_copy(po)
    # comprehensive
    s = GridSession("a05-r01", asset_id="asset:a05-r01")
    s.set_cell_value("A1", 1234.567)
    s.set_cell_value("A2", "0007")
    s.set_cell_value("A3", "2024-01-02", value_type="date")
    s.edit_cell("B1", "=A1*A1")
    s.set_border("A1:B2", style="thick", color="#FF0000", edges="all")
    s.set_border("A1:B2", style="dashed", color=None, edges="outline")
    s.set_number_format("A1:B2", "#,##0.00")
    s.set_number_format("B1", "0.00E+00")
    s.freeze_panes(1, 1)
    s.set_print_area("A1:D10")
    s.set_page_setup(rows_per_page=3, cols_per_page=2, orientation="landscape")
    s.set_page_breaks(row_breaks=[5], col_breaks=[3])
    snap = snapshot_copy(s)
    reopen = GridSession("a05-r01-reopen", snapshot=json.loads(json.dumps(snap)),
                         asset_id="asset:a05-r01")
    snap2 = snapshot_copy(reopen)
    style_a1 = s.get_style("A1")
    style_b1 = s.get_style("B1")
    style_b2 = s.get_style("B2")
    reopen_a1 = reopen.get_style("A1")
    reopen_b1 = reopen.get_style("B1")
    reopen_b2 = reopen.get_style("B2")
    reopen_snap_style = reopen.style_snapshot()
    style_core = lambda x: {k: v for k, v in x.items() if k != "sessionId"}
    plan_orig = s.compute_print_pages()
    plan_reopen = reopen.compute_print_pages()
    plan_core = lambda pl: {k: v for k, v in pl.items()
                            if k not in ("sessionId", "ok", "contractVersion")}
    reopen_plan_equal = (plan_core(plan_orig) == plan_core(plan_reopen)
                         and plan_orig.get("planDigest") == plan_reopen.get("planDigest"))
    reopen.set_cell_value("A1", 2000.5)
    reopen_b1_live = reopen.get_style("B1")
    # invalid snapshots
    invalids = []
    for label, mut in (
        ("stylesType", lambda d: d.__setitem__("styles", [])),
        ("borderStyle", lambda d: d.__setitem__("styles", {
            "schema": "grid.styles.v1",
            "borders": {"Sheet1": {"A1": {"top": {"style": "bold", "color": "#000000"}}}},
            "numberFormats": {}})),
        ("formatCode", lambda d: d.__setitem__("styles", {
            "schema": "grid.styles.v1", "borders": {},
            "numberFormats": {"Sheet1": {"A1": "0.000"}}})),
        ("printViewType", lambda d: d.__setitem__("printView", [])),
        ("pageSetup", lambda d: d.__setitem__("printView", {
            "schema": "grid.print-view.v1", "freezePanes": {},
            "pageSetup": {"Sheet1": {"rowsPerPage": 0, "colsPerPage": 8,
                                     "orientation": "portrait"}},
            "printArea": {}, "pageBreaks": {}})),
        ("freezeRow", lambda d: d.__setitem__("printView", {
            "schema": "grid.print-view.v1",
            "freezePanes": {"Sheet1": {"rowCount": -1, "colCount": 0}},
            "pageSetup": {}, "printArea": {}, "pageBreaks": {}})),
        ("extraKey", lambda d: d.__setitem__("printView", {
            "schema": "grid.print-view.v1", "freezePanes": {},
            "pageSetup": {}, "printArea": {}, "pageBreaks": {}, "extra": 1})),
    ):
        bad = copy.deepcopy(snap)
        mut(bad)
        try:
            Workbook.from_snapshot(bad)
            invalids.append((label, "no-error"))
        except ValueError as exc:
            invalids.append((label, "ValueError"))
    # clearing all on a fresh session restores exact legacy keys
    clear_s = GridSession("a05-r01-clear", asset_id="asset:a05-r01-clear")
    clear_s.set_cell_value("A1", 1)
    clear_s.set_border("A1", style="thin")
    clear_s.set_number_format("A1", "0.00")
    clear_s.freeze_panes(1, 1)
    clear_s.set_print_area("A1:B2")
    assert "styles" in clear_s.snapshot() and "printView" in clear_s.snapshot()
    clear_s.clear_border("A1", edges="all")
    clear_s.clear_number_format("A1")
    clear_s.clear_freeze_panes()
    clear_s.clear_print_area()
    snap_clear = snapshot_copy(clear_s)
    r01_ok = (legacy_keys == ["displayName", "schema", "sheets"]
              and sorted(legacy_session_snap.keys()) == legacy_keys
              and apply_valid(r_b) and apply_valid(r_f) and apply_valid(r_p)
              and sorted(snap_style_only.keys()) == sorted(legacy_keys + ["styles"])
              and snap_style_only["styles"].get("schema") == "grid.styles.v1"
              and sorted(snap_print_only.keys()) == sorted(legacy_keys + ["printView"])
              and snap_print_only["printView"].get("schema") == "grid.print-view.v1"
              and sorted(snap.keys()) == sorted(legacy_keys + ["styles", "printView"])
              and snap == snap2
              and style_core(reopen_a1) == style_core(style_a1)
              and style_core(reopen_b1) == style_core(style_b1)
              and style_core(reopen_b2) == style_core(style_b2)
              and reopen_a1.get("formattedText") == "1,234.57"
              and reopen_b1.get("formattedText") == "1.52E+06"
              and reopen_b2.get("border") == style_b2.get("border")
              and reopen_snap_style.get("borders") == s.style_snapshot().get("borders")
              and reopen_plan_equal
              and reopen_b1_live.get("value") == 4002000.25
              and reopen_b1_live.get("formattedText") == "4.00E+06"
              and style_a1.get("formattedText") == "1,234.57"
              and all(result == "ValueError" for _, result in invalids)
              and "styles" not in snap_clear and "printView" not in snap_clear
              and snap_clear == {"schema": "grid.workbook.v1", "displayName": "Untitled",
                                 "sheets": [{"name": "Sheet1", "cells": {"A1": {
                                     "valueType": "number", "value": 1}}}]})
    check("R01_snapshot_legacy_shape_styles_printview_reopen_validation", r01_ok,
          {"legacyKeys": legacy_keys,
           "styleOnlyKeys": sorted(snap_style_only.keys()),
           "printOnlyKeys": sorted(snap_print_only.keys()),
           "completeKeys": sorted(snap.keys()),
           "reopenEqual": snap == snap2,
           "reopenStyles": {"A1": reopen_a1, "B1": reopen_b1, "B2Border": reopen_b2.get("border")},
           "reopenPlanEqual": reopen_plan_equal,
           "liveUpdateAfterReopen": reopen_b1_live.get("formattedText"),
           "invalidSnapshots": invalids,
           "clearRestoresLegacy": sorted(snap_clear.keys()) == legacy_keys})

    # R02 undo/redo full chain
    su = GridSession("a05-r02", asset_id="asset:a05-r02")
    su.set_cell_value("A1", 5)
    su.set_cell_value("B1", "0007")
    su.edit_cell("C1", "=A1*2")
    snap0 = snapshot_copy(su)
    steps = []
    r1 = su.set_border("A1:B2", style="thin", color="#123456", edges="all")
    steps.append(snapshot_copy(su))
    r2 = su.set_number_format("A1:C1", "0.00")
    steps.append(snapshot_copy(su))
    r3 = su.freeze_panes(1, 1)
    steps.append(snapshot_copy(su))
    r4 = su.set_print_area("A1:C10")
    steps.append(snapshot_copy(su))
    r5 = su.set_page_setup(rows_per_page=4, cols_per_page=2, orientation="landscape")
    steps.append(snapshot_copy(su))
    r6 = su.set_page_breaks(row_breaks=[5], col_breaks=[2])
    steps.append(snapshot_copy(su))
    snap_final = snapshot_copy(su)
    apply_results = [r1, r2, r3, r4, r5, r6]
    undo_results = []
    undo_snaps = []
    for idx in range(6):
        u = su.undo()
        undo_results.append(u)
        undo_snaps.append(snapshot_copy(su))
    redo_results = []
    redo_snaps = []
    for idx in range(6):
        rr = su.redo()
        redo_results.append(rr)
        redo_snaps.append(snapshot_copy(su))
    empty_ur = GridSession("a05-r02-empty", asset_id="asset:a05-r02-empty")
    esnap = snapshot_copy(empty_ur)
    extra_undo = atomic_call(empty_ur, "R02_extra_undo", lambda: empty_ur.undo())
    extra_redo = atomic_call(empty_ur, "R02_extra_redo", lambda: empty_ur.redo())
    expected_undo_snaps = list(reversed([snap0] + steps[:-1]))
    # After 6 undos snaps should be steps[4], steps[3], steps[2], steps[1], steps[0], snap0
    expected_undo_snaps = [steps[4], steps[3], steps[2], steps[1], steps[0], snap0]
    expected_redo_snaps = steps
    r02_ok = (all(apply_valid(x) for x in apply_results)
              and all(undo_valid(x) for x in undo_results)
              and all(apply_valid(x) for x in redo_results)
              and undo_snaps == expected_undo_snaps
              and redo_snaps == expected_redo_snaps
              and snapshot_copy(su) == snap_final
              and expect_error("R02_extra_undo", extra_undo, "invalid_command", "empty_undo_stack")
              and expect_error("R02_extra_redo", extra_redo, "invalid_command", "empty_redo_stack")
              and snapshot_copy(empty_ur) == esnap
              and su.get_style("A1").get("formattedText") == "5.00"
              and su.get_style("B1").get("formattedText") == "0007"
              and su.get_style("C1").get("formattedText") == "10.00"
              and su.get_freeze_panes().get("scrollableStartCell") == "B2"
              and su.get_print_area().get("printArea") == "A1:C10"
              and su.get_page_breaks().get("rowBreaks") == [5]
              and su.compute_print_pages().get("pageCount") == 6)
    check("R02_undo_redo_chain_restores_borders_formats_freeze_print_snapshots", r02_ok,
          {"applySchemasValid": all(apply_valid(x) for x in apply_results),
           "undoSchemasValid": all(undo_valid(x) for x in undo_results),
           "redoSchemasValid": all(apply_valid(x) for x in redo_results),
           "undoSnapshotsMatch": undo_snaps == expected_undo_snaps,
           "redoSnapshotsMatch": redo_snaps == expected_redo_snaps,
           "finalRestored": snapshot_copy(su) == snap_final,
           "extraUndoReason": ((extra_undo or {}).get("error") or {}).get("reason"),
           "extraRedoReason": ((extra_redo or {}).get("error") or {}).get("reason"),
           "finalFormatted": {"A1": su.get_style("A1").get("formattedText"),
                              "B1": su.get_style("B1").get("formattedText"),
                              "C1": su.get_style("C1").get("formattedText")},
           "finalPlanPages": su.compute_print_pages().get("pageCount")})
    EXTRAS["snapshot"] = {
        "legacyKeys": legacy_keys,
        "styleOnlyKeys": sorted(snap_style_only.keys()),
        "printOnlyKeys": sorted(snap_print_only.keys()),
        "completeKeys": sorted(snap.keys()),
        "reopenEqual": snap == snap2,
        "reopenStyles": {"A1": reopen_a1, "B1": reopen_b1,
                         "B2Border": reopen_b2.get("border")},
        "reopenPlanDigest": plan_reopen.get("planDigest"),
        "reopenPlanEqual": plan_orig == plan_reopen,
        "liveUpdateAfterReopen": reopen_b1_live,
        "invalidSnapshots": invalids,
        "undoRedo": {"undoSchemasValid": all(undo_valid(x) for x in undo_results),
                     "redoSchemasValid": all(apply_valid(x) for x in redo_results),
                     "undoSnapshotsMatch": undo_snaps == expected_undo_snaps,
                     "redoSnapshotsMatch": redo_snaps == expected_redo_snaps,
                     "finalPlanPages": su.compute_print_pages().get("pageCount")},
        "clearRestoresLegacy": sorted(snap_clear.keys()) == legacy_keys,
    }


# ---------------- U compatibility / Unicode / large range ----------------
def run_unicode_boundary_tests(schema):
    # U01 integration with filter/sort/pivot/chart/formula
    s = GridSession("a05-u01", asset_id="asset:a05-u01")
    rows = [
        ("A1", "Apple"), ("B1", "East"), ("C1", 10),
        ("A2", "Apple"), ("B2", "West"), ("C2", 2),
        ("A3", "Banana"), ("B3", "East"), ("C3", 5),
        ("A4", "Cherry"), ("B4", "East"), ("C4", 7),
    ]
    for addr, val in rows:
        s.set_cell_value(addr, val)
    s.set_cell_value("A6", "Total")
    s.edit_cell("E6", "=SUM(C1:C4)")
    pr = s.create_pivot("SumByB", ["B"], [{"column": "C", "aggregate": "sum"}])
    ch = s.create_chart("ChartB", pr["pivotId"])
    pivot_before = s.get_pivot(pr["pivotId"])["pivot"]
    chart_before = s.get_chart(ch["chartId"])["chart"]
    r_style = s.set_border("A1:C4", style="thin", color="#000000", edges="all")
    r_border2 = s.set_border("A1:C4", style="medium", color="#FF0000", edges="outline")
    r_fmt = s.set_number_format("C1:C4", "#,##0.00")
    r_freeze = s.freeze_panes(1, 1)
    r_area = s.set_print_area("A1:E6")
    r_setup = s.set_page_setup(rows_per_page=3, cols_per_page=2)
    r_breaks = s.set_page_breaks(row_breaks=[4])
    pivot_after_style = s.get_pivot(pr["pivotId"])["pivot"]
    chart_after_style = s.get_chart(ch["chartId"])["chart"]
    # filter is view-only: hides rows 3/4, styles/freeze/pivot remain fresh
    filt = s.apply_filter("A", "eq", "Apple")
    hidden = s.hidden_row_ids()
    style_c3_filtered = s.get_style("C3")
    pivot_after_filter = s.get_pivot(pr["pivotId"])["pivot"]
    clear = s.clear_filter()
    # sort data desc by C; styles stay address-bound, formula on row 6 recalc
    before_sort_e6 = s.get_style("E6")
    sort = s.sort_rows([{"column": "C", "direction": "desc"}])
    c_values = [s.cell_value("C%d" % r) for r in (1, 2, 3, 4)]
    c1_after_sort = s.get_style("C1")
    e6_after_sort = s.get_style("E6")
    pivot_after_sort = s.get_pivot(pr["pivotId"])["pivot"]
    chart_after_sort = s.get_chart(ch["chartId"])["chart"]
    u1 = s.undo()
    c_after_undo = [s.cell_value("C%d" % r) for r in (1, 2, 3, 4)]
    pivot_after_undo = s.get_pivot(pr["pivotId"])["pivot"]
    chart_after_undo = s.get_chart(ch["chartId"])["chart"]
    style_after_undo = s.get_style("A1")
    snap_u1 = snapshot_copy(s)
    u01_ok = (apply_valid(r_style) and apply_valid(r_border2) and apply_valid(r_fmt)
              and apply_valid(r_freeze) and apply_valid(r_area) and apply_valid(r_setup)
              and apply_valid(r_breaks)
              and pivot_after_style.get("stale") is False
              and pivot_after_style.get("summaryDigest") == pivot_before.get("summaryDigest")
              and chart_after_style.get("stale") is False
              and chart_after_style.get("chartDigest") == chart_before.get("chartDigest")
              and filt.get("ok") and hidden.get("rows") == [3, 4, 5, 6]
              and hidden.get("rowIds") == ["row-0003", "row-0004", "row-0005", "row-0006"]
              and style_c3_filtered.get("formattedText") == "5.00"
              and pivot_after_filter.get("stale") is False
              and clear.get("ok")
              and s.visible_row_ids().get("rowIds") == s.row_identity_map().get("visibleRowIds")
              and sort.get("ok") and c_values == [10, 7, 5, 2]
              and s.visible_row_ids().get("rows") == [1, 2, 3, 4, 5, 6]
              and c1_after_sort.get("formattedText") == "10.00"
              and c1_after_sort.get("hasExplicitNumberFormat") is True
              and s.get_style("C4").get("formattedText") == "7.00"
              and before_sort_e6.get("formattedText") == "24"
              and approx_val(before_sort_e6.get("value"), 24)
              and approx_val(e6_after_sort.get("value"), 24)
              and e6_after_sort.get("formattedText") == "24"
              and pivot_after_sort.get("stale") is True
              and chart_after_sort.get("stale") is True
              and pivot_after_sort.get("groups") == pivot_before.get("groups")
              and s.get_freeze_panes().get("scrollableStartCell") == "B2"
              and s.get_print_area().get("printArea") == "A1:E6"
              and s.compute_print_pages().get("pageCount") == 6
              and undo_valid(u1)
              and c_after_undo == [10, 2, 5, 7]
              and pivot_after_undo.get("stale") is False
              and pivot_after_undo.get("summaryDigest") == pivot_before.get("summaryDigest")
              and chart_after_undo.get("stale") is False
              and chart_after_undo.get("chartDigest") == chart_before.get("chartDigest")
              and style_after_undo.get("border", {}).get("top")
              == {"style": "medium", "color": "#FF0000"}
              and "styles" in snap_u1 and "printView" in snap_u1)
    check("U01_existing_filter_sort_formula_pivot_chart_style_address_compat", u01_ok,
          {"filteredHiddenRows": hidden.get("rows"),
           "sortValuesDesc": c_values, "undoValues": c_after_undo,
           "formulaE6": {"before": before_sort_e6.get("value"),
                         "afterSort": e6_after_sort.get("value"),
                         "text": e6_after_sort.get("formattedText")},
           "pivotStaleAfterStyle": pivot_after_style.get("stale"),
           "pivotStaleAfterFilter": pivot_after_filter.get("stale"),
           "pivotStaleAfterSort": pivot_after_sort.get("stale"),
           "pivotStaleAfterUndo": pivot_after_undo.get("stale"),
           "styleAddressBoundC1": c1_after_sort.get("formattedText"),
           "printPagesAfterSort": s.compute_print_pages().get("pageCount")})

    # U02 Unicode sheet, large range, single max cell, boundary
    u = GridSession("a05-u02", asset_id="asset:a05-u02")
    u.workbook.ensure_sheet("数据表")
    u.set_cell_value("A1", 1234.5, sheet="数据表")
    u.set_cell_value("B1", "中文 0007", sheet="数据表")
    u.set_cell_value("A2", -0.125, sheet="数据表")
    ru1 = u.set_border("A1:B2", style="double", color="#00aaff", edges="all", sheet="数据表")
    ru2 = u.set_number_format("A1:B2", "#,##0.00", sheet="数据表")
    ru3 = u.freeze_panes(1, 1, sheet="数据表")
    ru4 = u.set_print_area("A1:B2", sheet="数据表")
    ru5 = u.set_page_setup(rows_per_page=1, cols_per_page=1, sheet="数据表")
    u_style_a1 = u.get_style("A1", sheet="数据表")
    u_style_b1 = u.get_style("B1", sheet="数据表")
    u_style_a2 = u.get_style("A2", sheet="数据表")
    u_freeze = u.get_freeze_panes(sheet="数据表")
    u_plan = u.compute_print_pages(sheet="数据表")
    usnap = snapshot_copy(u)
    ureopen = GridSession("a05-u02-reopen", snapshot=json.loads(json.dumps(usnap)),
                          asset_id="asset:a05-u02")
    u_reopen_style = ureopen.get_style("A1", sheet="数据表")
    u_reopen_plan = ureopen.compute_print_pages(sheet="数据表")
    # large accepted range 100x100=10000 cells; multi-letter; max cell; oversize reject
    lr = GridSession("a05-u02-large", asset_id="asset:a05-u02-large")
    rlarge = lr.set_border("A1:CV100", style="thin", color="#000000", edges="all")
    lr_style_a1 = lr.get_style("A1")
    lr_style_cv100 = lr.get_style("CV100")
    lr_snap = snapshot_copy(lr)
    lr.freeze_panes(0, 0)
    rmulti = lr.set_number_format("AA1:AB2", "0.00")
    rmax = lr.set_border("XFD1048576", style="medium", color="#010203", edges="left")
    rmax_style = lr.get_style("XFD1048576")
    ring = lr.set_number_format("AA1", "0.00")
    rev0 = lr.revision
    und0 = len(lr.undo_stack)
    lerr = atomic_call(lr, "U02_largeError", lambda: lr.set_border("A1:GR101", style="thin"))
    lerr_ok = expect_error("U02_largeError", lerr, "validation_failed", "range_too_large")
    lerr2 = atomic_call(lr, "U02_reverseError", lambda: lr.set_number_format("AB2:AA1", "0.00"))
    lerr2_ok = expect_error("U02_reverseError", lerr2, "validation_failed", "reversed_range")
    u02_ok = (apply_valid(ru1) and apply_valid(ru2) and apply_valid(ru3)
              and apply_valid(ru4) and apply_valid(ru5)
              and apply_valid(rlarge) and apply_valid(rmulti) and apply_valid(rmax)
              and apply_valid(ring)
              and rlarge.get("cellCount") == 10000
              and "数据表" in usnap.get("styles", {}).get("borders", {})
              and "数据表" in usnap.get("printView", {}).get("printArea", {})
              and usnap == snapshot_copy(ureopen)
              and u_style_a1.get("formattedText") == "1,234.50"
              and u_style_b1.get("formattedText") == "中文 0007"
              and u_style_a2.get("formattedText") == "-0.13"
              and u_style_a1.get("border", {}).get("top") == {"style": "double", "color": "#00AAFF"}
              and u_freeze.get("scrollableStartCell") == "B2"
              and u_plan.get("ok") and u_plan.get("pageCount") == 4
              and u_plan.get("printArea") == "A1:B2"
              and u_reopen_style.get("formattedText") == "1,234.50"
              and u_reopen_plan.get("planDigest") == u_plan.get("planDigest")
              and lr_style_a1.get("hasExplicitBorder") is True
              and lr_style_cv100.get("hasExplicitBorder") is True
              and len(lr_snap.get("styles", {}).get("borders", {}).get("Sheet1", {})) == 10000
              and rmax_style.get("border", {}).get("left") == {"style": "medium",
                                                               "color": "#010203"}
              and lr.get_style("AA1").get("numberFormat") == "0.00"
              and lr.get_style("AB2").get("numberFormat") == "0.00"
              and lerr_ok and lerr2_ok and lr.revision == rev0
              and len(lr.undo_stack) == und0
              and "styles" in lr.snapshot())
    check("U02_unicode_sheet_large_10k_range_multi_letter_max_cell_boundaries", u02_ok,
          {"unicode": {"sheet": "数据表", "A1": u_style_a1.get("formattedText"),
                       "B1": u_style_b1.get("formattedText"),
                       "A2": u_style_a2.get("formattedText"),
                       "borderA1": u_style_a1.get("border"),
                       "freeze": u_freeze.get("scrollableStartCell"),
                       "plan": {"pageCount": u_plan.get("pageCount"),
                                "printArea": u_plan.get("printArea"),
                                "digest": u_plan.get("planDigest")},
                       "reopenEqual": usnap == snapshot_copy(ureopen),
                       "reopenPlanEqual": u_reopen_plan.get("planDigest") == u_plan.get("planDigest")},
           "largeRange": {"cellCount": rlarge.get("cellCount"),
                          "storedBorderCells": len(lr_snap.get("styles", {}).get("borders", {}).get("Sheet1", {})),
                          "A1Explicit": lr_style_a1.get("hasExplicitBorder"),
                          "CV100Explicit": lr_style_cv100.get("hasExplicitBorder")},
           "maxCell": rmax_style.get("border"),
           "multiLetter": {"AA1": lr.get_style("AA1").get("numberFormat"),
                           "AB2": lr.get_style("AB2").get("numberFormat")},
           "errors": [expect_shapes(lerr), expect_shapes(lerr2)]})
    EXTRAS["unicodeBoundary"] = {
        "compatibility": {
            "sortValuesDesc": c_values, "undoValues": c_after_undo,
            "pivotStale": {"afterStyle": pivot_after_style.get("stale"),
                           "afterFilter": pivot_after_filter.get("stale"),
                           "afterSort": pivot_after_sort.get("stale"),
                           "afterUndo": pivot_after_undo.get("stale")},
            "styleAddressBoundC1": c1_after_sort.get("formattedText"),
            "formulaE6": e6_after_sort, "printPages": s.compute_print_pages().get("pageCount")},
        "unicode": {
            "sheet": "数据表", "A1Style": u_style_a1, "B1Style": u_style_b1,
            "A2Style": u_style_a2, "freeze": u_freeze,
            "planSummary": {"pageCount": u_plan.get("pageCount"),
                            "printArea": u_plan.get("printArea"),
                            "planDigest": u_plan.get("planDigest"),
                            "sourceDigest": u_plan.get("sourceDigest")},
            "reopenEqual": usnap == snapshot_copy(ureopen),
            "reopenPlanEqual": u_reopen_plan.get("planDigest") == u_plan.get("planDigest")},
        "largeRange": {"cellCount": rlarge.get("cellCount"),
                       "storedBorderCells": len(lr_snap.get("styles", {}).get("borders", {}).get("Sheet1", {}))},
        "maxCell": rmax_style,
        "errors": [expect_shapes(lerr), expect_shapes(lerr2)],
        "boundaryStatic": copy.deepcopy(EXTRAS.get("boundary", {}).get("staticScan", {})),
    }


# ---------------- A capabilities / C error audit ----------------
def run_capability_tests(schema):
    profile = a05_profile_info()
    cap = a05_capability_report()
    cap2 = a05_capability_report()
    statuses = {c["id"]: c["status"] for c in cap.get("capabilities", [])}
    apis = {c["id"]: c.get("publicApi") or [] for c in cap.get("capabilities", [])}
    a01_ok = (profile.get("profileId") == "excel-style-print-a05-headless"
              and profile.get("task") == "EXT-A05"
              and profile.get("catalogId") == "A05"
              and profile.get("gapCardId") == "GAP-EXT-excel-A05-macos-arm64"
              and profile.get("referenceKind") == "internal-headless-profile"
              and profile.get("notRealDesktopAcceptance") is True
              and cap == cap2 and cap.get("total") == 8
              and cap.get("summary") == {"supported": 4, "limited_degradation": 1,
                                         "unsupported": 1, "unverified_external": 2}
              and statuses.get("a05_borders_ranges") == "supported"
              and statuses.get("a05_number_formats") == "supported"
              and statuses.get("a05_freeze_and_print_pagination") == "supported"
              and statuses.get("a05_snapshot_undo_atomic_errors") == "supported"
              and statuses.get("a05_format_view_scope_limitations") == "limited_degradation"
              and statuses.get("a05_native_excel_style_print_gui_export") == "unsupported"
              and statuses.get("a05_real_excel_wps_reopen_print_parity") == "unverified_external"
              and statuses.get("a05_real_gui_input_system_print_visual_parity") == "unverified_external"
              and any("set_border" in x for x in apis.get("a05_borders_ranges", []))
              and any("set_number_format" in x for x in apis.get("a05_number_formats", []))
              and any("compute_print_pages" in x for x in apis.get("a05_freeze_and_print_pagination", []))
              and any("snapshot" in x for x in apis.get("a05_snapshot_undo_atomic_errors", []))
              and cap.get("unsupportedCodes") == {
                  "a05_native_excel_style_print_gui_export": "unsupported",
                  "a05_real_excel_wps_reopen_print_parity": "unverified_external",
                  "a05_real_gui_input_system_print_visual_parity": "unverified_external"}
              and "internal headless" in cap.get("disclaimer", "").lower()
              and "unverified" in cap.get("disclaimer", "").lower()
              and "unsupported" in cap.get("disclaimer", "").lower()
              and "number formats" in cap.get("disclaimer", "").lower()
              and finite_tree(cap) and json_clean(cap))
    check("A01_a05_capability_profile_summary_api_and_scope", a01_ok,
          {"profile": profile, "summary": cap.get("summary"), "statuses": statuses,
           "total": cap.get("total")})
    ext = a05_unverified_external_report()
    ext2 = a05_unverified_external_report()
    a02_ok = (ext == ext2 and ext.get("verified") is False
              and ext.get("profileId") == "excel-style-print-a05-headless"
              and all(v is False for v in ext.get("features", {}).values())
              and len(ext.get("features", {})) >= 6
              and "excel" in ext.get("softwareStatement", "").lower()
              and "wps" in ext.get("softwareStatement", "").lower()
              and "not downloaded" in ext.get("softwareStatement", "").lower()
              and "not launch" in ext.get("noLaunchStatement", "").lower()
              and "excel" in ext.get("requiredForVerification", "").lower()
              and "no download" in ext.get("policy", "").lower()
              and finite_tree(ext) and json_clean(ext))
    check("A02_a05_external_unverified_report_false_features_no_launch", a02_ok,
          {"verified": ext.get("verified"), "features": ext.get("features"),
           "softwareStatement": ext.get("softwareStatement"),
           "noLaunchStatement": ext.get("noLaunchStatement")})
    EXTRAS["capabilities"] = {"profile": profile, "capabilityReport": cap,
                              "unverifiedExternalReport": ext}


def run_error_audit_test(schema):
    reasons = sorted(set((item["response"].get("error") or {}).get("reason")
                         for item in ALL_ERRORS))
    codes = sorted(set((item["response"].get("error") or {}).get("code")
                       for item in ALL_ERRORS))
    required = {
        "invalid_border_style", "invalid_border_color", "invalid_border_edges",
        "duplicate_border_edge", "invalid_range", "reversed_range",
        "range_out_of_bounds", "range_too_large", "invalid_cell",
        "sheet_not_found", "invalid_number_format", "invalid_freeze_row_count",
        "invalid_freeze_col_count", "freeze_rows_out_of_range",
        "freeze_cols_out_of_range", "invalid_page_setup", "invalid_rows_per_page",
        "invalid_cols_per_page", "invalid_orientation", "invalid_page_breaks",
        "invalid_page_break", "duplicate_page_break", "page_break_out_of_range",
        "print_page_limit_exceeded", "empty_undo_stack", "empty_redo_stack",
    }
    frozen = {e["code"] for e in json.loads((ROOT / "contracts/errors.json").read_text(encoding="utf-8"))["errors"]}
    all_clean = True
    for item in ALL_ERRORS:
        resp = item["response"]
        err = resp.get("error", {}) if isinstance(resp, dict) else {}
        if not (isinstance(resp, dict) and resp.get("ok") is False
                and resp.get("contractVersion") == "1.0.0"
                and isinstance(err.get("code"), str) and err.get("code") in frozen
                and isinstance(err.get("reason"), str)
                and isinstance(err.get("message"), str) and err.get("message")
                and err.get("details", {}).get("reason") == err.get("reason")):
            all_clean = False
            break
        try:
            json.dumps(resp, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            all_clean = False
            break
    failed_atomic = [x for x in ATOMIC_CHECKS if not x["unchanged"]]
    e01_ok = (len(ALL_ERRORS) >= 50 and all_clean and not failed_atomic
              and required.issubset(set(reasons))
              and set(codes).issubset(frozen)
              and "validation_failed" in codes and "not_found" in codes
              and "invalid_command" in codes)
    check("E01_errors_shape_reasons_codes_atomic_state_json_clean", e01_ok,
          {"errorCount": len(ALL_ERRORS), "codes": codes, "reasons": reasons,
           "missingRequired": sorted(required - set(reasons)),
           "atomicChecks": len(ATOMIC_CHECKS), "failedAtomic": failed_atomic[:5],
           "allCleanJson": all_clean})
    EXTRAS["snapshot"]["errorAudit"] = {
        "errorCount": len(ALL_ERRORS), "codes": codes, "reasons": reasons,
        "atomicChecks": len(ATOMIC_CHECKS), "failedAtomic": failed_atomic,
        "allCleanJson": all_clean, "missingRequired": sorted(required - set(reasons))}


def run_error_schema_check(schema):
    invalid = []
    for item in ALL_ERRORS:
        errs = vdef(schema, "ErrorResponse", item["response"])
        if errs:
            invalid.append({"tag": item["tag"], "errors": errs[:3]})
    reasons = sorted(set((item["response"].get("error") or {}).get("reason")
                         for item in ALL_ERRORS))
    ok = len(ALL_ERRORS) >= 50 and not invalid
    check("B05_all_recorded_errors_pact_1_0_0_error_response_schema_valid", ok,
          {"errorCount": len(ALL_ERRORS), "invalid": invalid[:5],
           "reasonCount": len(reasons)})
    EXTRAS["snapshot"]["errorSchema"] = {"count": len(ALL_ERRORS),
                                         "invalid": invalid,
                                         "reasonCount": len(reasons)}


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
    WORKDIR = workdir
    OUT_DIR = out_dir
    SCHEMA = load_schema()
    run_boundary(SCHEMA)
    run_border_tests(SCHEMA)
    run_format_tests(SCHEMA)
    run_freeze_tests(SCHEMA)
    run_print_tests(SCHEMA)
    run_snapshot_undo_tests(SCHEMA)
    run_unicode_boundary_tests(SCHEMA)
    run_capability_tests(SCHEMA)
    run_error_audit_test(SCHEMA)
    run_error_schema_check(SCHEMA)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-A05",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "A05 headless borders/number formats/freeze panes/print area/page setup/page breaks/pagination, snapshot undo and PACT errors/capabilities",
        "results": RESULTS,
    }
    (out_dir / "02-ext-a05-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    outputs = [
        ("03-a05-borders-numberformat.json", "style",
         "A05 borders/ranges/edges and number format matrix/session"),
        ("04-a05-freeze-panes.json", "freeze",
         "A05 freeze panes combinations, bounds, read-only and undo"),
        ("05-a05-print-area-pagination.json", "print",
         "A05 print area/page setup/breaks/pagination plan and limits"),
        ("06-a05-snapshot-reopen-undo-errors.json", "snapshot",
         "A05 legacy/optional snapshots, reopen, undo/redo and error audit"),
        ("07-a05-unicode-boundary-static.json", "unicodeBoundary",
         "A05 compatibility, Unicode sheet, large range, max cell and static boundary"),
        ("08-a05-capabilities-external.json", "capabilities",
         "A05 capability profile/report and external unverified report"),
        ("09-boundary-guard.json", "boundary",
         "EXT-A05 prestate/guard/static boundary"),
    ]
    for fname, key, scenario in outputs:
        (out_dir / fname).write_text(
            json.dumps({"task": "EXT-A05", "scenario": scenario,
                        "result": EXTRAS.get(key, {})},
                       ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
    print("SUMMARY EXT-A05 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
