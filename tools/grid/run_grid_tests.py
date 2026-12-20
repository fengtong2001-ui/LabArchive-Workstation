#!/usr/bin/env python3
"""MOD-A grid editor tests: A01 selection/edit/paste/undo, A02 formulas/fill,
A03 cross-file references via LINK-01, Q05 same-name workbooks, format adapter,
STORE-01 draft/commit integration and boundary checks (stdlib only, headless).

Run from repository root:
  python3 tests/grid/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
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
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from adapters.grid_formats import AdapterError, capabilities, open_bytes, serialize_snapshot  # noqa: E402
from core.links import LinkEngine  # noqa: E402
from core.project import ProjectStore  # noqa: E402
from editors.grid import (  # noqa: E402
    CONTRACT_VERSION, GridLinkHub, GridSession, Workbook, translate_formula,
)
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if len(text) > 1200:
        text = text[:1200] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:360]) if detail else ""))
    return bool(ok)


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(Path(path).read_bytes())


def load_schema():
    return json.loads((ROOT / "contracts" / "schemas" / "pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def strip_none(d):
    return {k: v for k, v in d.items() if v is not None}


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version", CONTRACT_VERSION == "1.0.0", CONTRACT_VERSION)
    # Frozen contracts 56 files unchanged
    ev = ROOT / "docs/workstation/evidence/PACT-01/PACT-01-build-01/01-contract-overview.txt"
    expected = {}
    for line in ev.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and len(parts[0]) == 64:
            expected[parts[2].strip()] = parts[0]
    diffs = []
    for base in ["contracts", "tests/contracts"]:
        for p in sorted((ROOT / base).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                rel = str(p.relative_to(ROOT))
                if expected.get(rel) != sha_file(p):
                    diffs.append(rel)
    check("B02_frozen_contracts_unchanged", len(expected) == 56 and not diffs,
          {"compared": len(expected), "diffs": diffs})
    # protected pre-MOD-A files unchanged (from evidence pre-state)
    pre_path = ROOT / "docs/workstation/evidence/MOD-A/MOD-A-build-01/00-pre-state.json"
    pre = json.loads(pre_path.read_text(encoding="utf-8"))
    changed = []
    for rel, h in pre.get("protectedTreeHashes", {}).items():
        p = ROOT / rel
        if not p.exists() or sha_file(p) != h:
            changed.append(rel)
    check("B03_protected_existing_files_unchanged",
          len(pre.get("protectedTreeHashes", {})) >= 400 and not changed,
          {"compared": len(pre.get("protectedTreeHashes", {})), "diffs": changed[:10]})
    # static import whitelist for editors/grid and adapters/grid_formats
    def scan_imports(base, allowed_std, allowed_first_party, forbidden_tokens):
        bad = []
        hits = []
        for fp in sorted((ROOT / base).rglob("*.py")):
            text = fp.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(fp))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        top = a.name.split(".")[0]
                        if top not in allowed_std and top not in allowed_first_party:
                            bad.append((str(fp.relative_to(ROOT)), a.name))
                elif isinstance(node, ast.ImportFrom):
                    if node.level > 0:
                        continue
                    top = (node.module or "").split(".")[0]
                    if top not in allowed_std and top not in allowed_first_party:
                        bad.append((str(fp.relative_to(ROOT)), node.module))
            for tok in forbidden_tokens:
                if tok in text:
                    hits.append((str(fp.relative_to(ROOT)), tok))
        return bad, hits

    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "openpyxl", "docx", "pptx"]
    bad_ed, hits_ed = scan_imports(
        "editors/grid",
        {"__future__", "copy", "hashlib", "json", "math", "re", "typing"},
        {"editors"}, forbidden_tokens)
    check("B04_editor_stdlib_only_no_core_shell_hosts_adapter",
          not bad_ed and not hits_ed,
          {"badImports": bad_ed, "guiOrNetworkHits": hits_ed})
    bad_ad, hits_ad = scan_imports(
        "adapters/grid_formats",
        {"__future__", "csv", "hashlib", "io", "json", "re", "typing", "zipfile"},
        {"adapters"}, forbidden_tokens)
    check("B05_adapter_pure_stdlib_no_editor_core_gui",
          not bad_ad and not hits_ad,
          {"badImports": bad_ad, "guiOrNetworkHits": hits_ad})
    # no filesystem write APIs in editor/adapter implementation sources
    fs_imports = []
    for base in ["editors/grid", "adapters/grid_formats"]:
        for fp in sorted((ROOT / base).rglob("*.py")):
            tree = ast.parse(fp.read_text(encoding="utf-8"), filename=str(fp))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        if a.name.split(".")[0] in {"os", "pathlib", "tempfile", "shutil"}:
                            fs_imports.append((str(fp.relative_to(ROOT)), a.name))
                elif isinstance(node, ast.ImportFrom):
                    if (node.module or "").split(".")[0] in {"os", "pathlib", "tempfile", "shutil"}:
                        fs_imports.append((str(fp.relative_to(ROOT)), node.module))
    check("B06_no_direct_filesystem_imports_in_editor_adapter", not fs_imports, fs_imports)
    # frozen errors code compatibility
    errors = {e["code"] for e in json.loads((ROOT / "contracts/errors.json").read_text(encoding="utf-8"))["errors"]}
    used = {"invalid_request", "invalid_command", "invalid_ref", "cycle_detected",
            "unsupported_format", "unsupported_capability", "read_only", "validation_failed"}
    check("B07_error_codes_exist_in_frozen_contract", used.issubset(errors),
          sorted(used - errors))
    # template translation unit check (absolute/mixed/relative)
    try:
        t1 = translate_formula("=A1+$B2+C$3+$D$4", 2, 3)
        t2 = translate_formula("=SUM(A1:B2)+[src.xlsx]Raw!C3", 1, 1)
        ok_t = (t1 == "=D3+$B4+F$3+$D$4"
                and t2 == "=SUM(B2:C3)+[src.xlsx]Raw!D4")
    except Exception as exc:
        ok_t = False
        t1 = t2 = str(exc)
    check("B08_formula_translation_relative_mixed_absolute", ok_t, {"t1": t1, "t2": t2})
    return {"contractsCompared": len(expected), "protectedCompared": len(pre.get("protectedTreeHashes", {}))}


# =========================================================================
# A01: selection, double-click edit, extend, paste rectangle, undo, text 0007
# =========================================================================
def run_a01(schema):
    s = GridSession("a01", asset_id="asset:a01", display_name="A01.xlsx")
    # double-click editing state + text 0007 preservation
    b = s.begin_edit("A1")
    u = s.update_edit("0007")
    before_commit = s.cell_record("A1")
    c = s.commit_edit()
    rec_a1 = s.cell_record("A1")
    check("A01_01_double_click_edit_commits_without_mutating_before_commit",
          b.get("ok") and b.get("editing") is True and u.get("ok") and before_commit is None
          and c.get("ok") and rec_a1 == {"valueType": "text", "value": "0007"}
          and s.editing is None,
          {"beforeCommit": before_commit, "after": rec_a1})
    # numeric canonical converted, text marker preserves, invalid number-looking text stays text
    s.edit_cell("A2", "3")
    s.edit_cell("A3", "'007")
    s.edit_cell("A4", "0")
    s.edit_cell("A5", "1.5")
    s.edit_cell("B1", "alpha")
    s.edit_cell("B2", "=A2*3")
    check("A01_02_text_number_0007_not_converted_numeric_canonical_converted",
          s.cell_record("A1") == {"valueType": "text", "value": "0007"}
          and s.cell_record("A2") == {"valueType": "number", "value": 3}
          and s.cell_record("A3") == {"valueType": "text", "value": "007"}
          and s.cell_record("A4") == {"valueType": "number", "value": 0}
          and s.cell_record("A5") == {"valueType": "number", "value": 1.5}
          and s.cell_record("B1") == {"valueType": "text", "value": "alpha"}
          and s.cell_record("B2")["cachedValue"] == 9,
          {"A1": s.cell_record("A1"), "A2": s.cell_record("A2"), "B2": s.cell_record("B2")})
    # Shift extend selection
    s.select_cell("B2")
    ext = s.extend_selection_to("C4")
    info = s.selection_info()
    check("A01_03_shift_extend_selection_range",
          ext.get("ok") and info["anchor"] == "B2" and info["focus"] == "C4"
          and info["range"] == "B2:C4"
          and info["bounds"] == {"startRow": 2, "startColumn": 2, "endRow": 4, "endColumn": 3},
          info)
    # copy A1:B2 rectangle and paste at D4
    before_all = {f"Sheet1!{a}": s.cell_record(a) for a in [f"{c}{r}" for r in range(1, 6) for c in "ABCDEFG"]}
    s.select_range("A1:B2")
    cp = s.copy_selection()
    s.select_cell("D4")
    pasted = s.paste_clipboard()
    after_paste = {f"Sheet1!{a}": s.cell_record(a) for a in [f"{c}{r}" for r in range(1, 6) for c in "ABCDEFG"]}
    changed_keys = sorted(k for k in after_paste if after_paste[k] != before_all.get(k))
    check("A01_04_paste_rectangle_only_target_region_and_types_preserved",
          cp.get("ok") and pasted.get("ok") and changed_keys == [
              "Sheet1!D4", "Sheet1!D5", "Sheet1!E4", "Sheet1!E5"]
          and s.cell_record("D4") == {"valueType": "text", "value": "0007"}
          and s.cell_record("D5") == {"valueType": "number", "value": 3}
          and s.cell_record("E4") == {"valueType": "text", "value": "alpha"}
          and s.cell_record("E5")["value"] == "=D5*3"
          and s.cell_record("E5")["cachedValue"] == 9
          and not vdef(schema, "ApplyResult", pasted),
          {"changed": changed_keys, "D4": s.cell_record("D4"), "E5": s.cell_record("E5"),
           "schemaErrors": vdef(schema, "ApplyResult", pasted)})
    # undo paste restores exact target region and leaves everything else untouched
    undone = s.undo()
    after_undo = {f"Sheet1!{a}": s.cell_record(a) for a in [f"{c}{r}" for r in range(1, 6) for c in "ABCDEFG"]}
    undo_ok = all(after_undo[k] == before_all[k] for k in before_all)
    check("A01_05_undo_restores_pasted_rectangle_and_apply_contracts",
          undone.get("ok") and undo_ok
          and not vdef(schema, "UndoResult", undone)
          and undone.get("restoredRange", {}).get("range") == "Sheet1!D4:E5"
          and len(pasted.get("inverse", [])) == 4
          and pasted["events"][0]["type"] == "DatasetChanged"
          and not vdef(schema, "Event", pasted["events"][0]),
          {"undoSchemaErrors": vdef(schema, "UndoResult", undone),
           "revision": undone.get("nextRev"), "restored": undone.get("restoredRange")})
    # redo restores paste; then undo again to leave clean
    redone = s.redo()
    check("A01_06_redo_restores_paste",
          redone.get("ok") and s.cell_record("D4") == {"valueType": "text", "value": "0007"}
          and s.cell_record("E5")["cachedValue"] == 9
          and not vdef(schema, "ApplyResult", redone),
          {"schemaErrors": vdef(schema, "ApplyResult", redone)})
    s.undo()
    # paste matrix with an empty source cell clears destination cells in target region; undo restores
    s.set_cell_value("H2", "keep", "text")
    s.set_cell_value("H3", "keep2", "text")
    # build clipboard matrix 2x2 with empty at top-right by copying A1:B1? let's copy F2:G3 where G2 empty
    s.set_cell_value("F2", "F2val", "text")
    s.select_range("F2:G3")
    s.copy_selection()
    s.select_cell("H2")
    p2 = s.paste_clipboard()
    check("A01_07_paste_clears_empty_source_cells_within_rectangle_only",
          p2.get("ok") and s.cell_record("H2") == {"valueType": "text", "value": "F2val"}
          and s.cell_record("H3") is None and s.cell_record("I2") is None
          and s.cell_record("I3") is None,
          {"H2": s.cell_record("H2"), "H3": s.cell_record("H3")})
    s.undo()
    check("A01_08_undo_restores_cleared_destination_cells",
          s.cell_record("H2") == {"valueType": "text", "value": "keep"}
          and s.cell_record("H3") == {"valueType": "text", "value": "keep2"},
          {"H2": s.cell_record("H2"), "H3": s.cell_record("H3")})
    # date explicit type preserved separate from number-looking text
    d = s.set_cell_value("A6", "2026-12-16", "date")
    check("A01_09_date_cell_typed_and_text_0007_intact",
          d.get("ok") and s.cell_record("A6") == {"valueType": "date", "value": "2026-12-16"}
          and s.cell_record("A1") == {"valueType": "text", "value": "0007"}
          and not vdef(schema, "ApplyResult", d),
          {"date": s.cell_record("A6")})
    # empty undo stack error envelope
    e = GridSession("empty", asset_id="asset:empty")
    err = e.undo()
    check("A01_10_empty_undo_stack_error_contract",
          err.get("ok") is False and err["error"]["code"] == "invalid_command"
          and err["error"]["reason"] == "empty_undo_stack"
          and not vdef(schema, "ErrorResponse", err),
          {"errorCode": err.get("error", {}).get("code")})
    # cancel edit does not mutate
    s.begin_edit("J1")
    s.update_edit("discard-me")
    canc = s.cancel_edit()
    check("A01_11_cancel_edit_leaves_cell_unchanged",
          canc.get("ok") and s.cell_record("J1") is None and s.editing is None,
          {"J1": s.cell_record("J1")})
    # selection outside anchor not affected by edit; simple formula edit contract
    ed = s.edit_cell("K1", "=A1+1")
    check("A01_12_apply_result_contract_and_text_not_coerced_in_arithmetic",
          ed.get("ok") and not vdef(schema, "ApplyResult", ed)
          and s.cell_record("K1")["valueType"] == "formulaText"
          and s.cell_record("K1")["cachedType"] == "error"
          and s.cell_record("K1")["cachedValue"] == "#VALUE!"
          and s.cell_record("A1") == {"valueType": "text", "value": "0007"},
          {"K1": s.cell_record("K1")})
    EXTRAS["a01"] = {
        "selectedRectangle": "A1:B2", "pastedAt": "D4",
        "pastedCells": {"D4": s.cell_record("D4"), "D5": s.cell_record("D5")},
        "pastedUndoRestored": undo_ok,
        "text0007": s.cell_record("A1"),
        "extensionRange": info["range"],
        "revision": s.revision,
    }
    return s


# =========================================================================
# A02: formulas, relative/mixed/absolute refs, fill, cached values, cycles
# =========================================================================
def run_a02(schema):
    f = GridSession("a02", asset_id="asset:a02", display_name="A02.xlsx")
    for cell, val in [("A1", 1), ("A2", 2), ("A3", 3), ("C1", 10)]:
        f.set_cell_value(cell, val, "number")
    r0 = f.edit_cell("B1", "=A1*$C$1")
    b1 = f.cell_record("B1")
    fill = f.fill_range("B1", "B1:B3")
    b1, b2, b3 = [f.cell_record(c) for c in ["B1", "B2", "B3"]]
    check("A02_01_formula_text_and_cached_value",
          r0.get("ok") and b1["valueType"] == "formulaText" and b1["value"] == "=A1*$C$1"
          and b1["cachedValue"] == 10 and b1["cachedType"] == "number"
          and not vdef(schema, "ApplyResult", r0),
          {"B1": b1})
    check("A02_02_fill_down_relative_with_absolute_lock",
          fill.get("ok") and [b["value"] for b in (b1, b2, b3)]
          == ["=A1*$C$1", "=A2*$C$1", "=A3*$C$1"]
          and [b["cachedValue"] for b in (b1, b2, b3)] == [10, 20, 30]
          and fill.get("filledRange") == "Sheet1!B1:B3"
          and not vdef(schema, "ApplyResult", fill),
          {"B": [(b["value"], b["cachedValue"]) for b in (b1, b2, b3)],
           "schemaErrors": vdef(schema, "ApplyResult", fill)})
    # edit input A2 -> dependent cache recalculated; formula text unchanged
    f.set_cell_value("A2", 4, "number")
    b2 = f.cell_record("B2")
    check("A02_03_input_change_updates_cached_value_once",
          b2["value"] == "=A2*$C$1" and b2["cachedValue"] == 40
          and f.cell_record("B1")["cachedValue"] == 10
          and f.cell_record("B3")["cachedValue"] == 30,
          {"B2": b2})
    # mixed refs fill right and down
    g = GridSession("a02mixed", asset_id="asset:a02mixed")
    g.set_cell_value("A2", 2, "number")
    g.set_cell_value("B1", 100, "number")
    g.set_cell_value("C1", 200, "number")
    g.set_cell_value("A3", 3, "number")
    g.edit_cell("E2", "=$A2+B$1")
    fr = g.fill_range("E2", "E2:F2")
    fd = g.fill_range("E2", "E2:E3")
    e2, f2, e3 = [g.cell_record(c) for c in ["E2", "F2", "E3"]]
    check("A02_04_fill_right_and_down_mixed_refs",
          fr.get("ok") and fd.get("ok")
          and [e2["value"], f2["value"], e3["value"]]
          == ["=$A2+B$1", "=$A2+C$1", "=$A3+B$1"]
          and [e2["cachedValue"], f2["cachedValue"], e3["cachedValue"]] == [102, 202, 103],
          {"E2": e2["value"], "F2": f2["value"], "E3": e3["value"],
           "cached": [e2["cachedValue"], f2["cachedValue"], e3["cachedValue"]]})
    # completely relative refs fill down/right
    h = GridSession("a02rel", asset_id="asset:a02rel")
    for cell, val in [("A1", 1), ("B1", 2), ("A2", 10), ("B2", 20)]:
        h.set_cell_value(cell, val, "number")
    h.edit_cell("D1", "=A1+B1")
    h.fill_range("D1", "D1:E1")
    h.fill_range("D1", "D1:D2")
    check("A02_05_relative_refs_fill_block",
          h.cell_record("D1")["value"] == "=A1+B1"
          and h.cell_record("E1")["value"] == "=B1+C1"
          and h.cell_record("D2")["value"] == "=A2+B2"
          and h.cell_record("D1")["cachedValue"] == 3
          and h.cell_record("D2")["cachedValue"] == 30,
          {c: h.cell_record(c) for c in ["D1", "E1", "D2"]})
    # SUM / AVERAGE / MAX functions and range dependency
    s = GridSession("a02fn", asset_id="asset:a02fn")
    for cell, val in [("A1", 2), ("A2", 4), ("A3", 6)]:
        s.set_cell_value(cell, val, "number")
    s.edit_cell("B1", "=SUM(A1:A3)")
    s.edit_cell("B2", "=AVERAGE(A1:A3)")
    s.edit_cell("B3", "=MAX(A1:A3)")
    before_fn = [s.cell_record(c)["cachedValue"] for c in ["B1", "B2", "B3"]]
    s.set_cell_value("A3", 12, "number")
    after_fn = [s.cell_record(c)["cachedValue"] for c in ["B1", "B2", "B3"]]
    check("A02_06_sum_average_max_ranges_and_cache_refresh",
          before_fn == [12, 4, 6] and after_fn == [18, 6, 12],
          {"before": before_fn, "after": after_fn})
    # formula text with spaces preserved through translation
    sp = GridSession("a02space", asset_id="asset:a02space")
    sp.set_cell_value("A1", 1, "number")
    sp.set_cell_value("A2", 2, "number")
    sp.edit_cell("B1", "= A1 + 1")
    sp.fill_range("B1", "B1:B2")
    check("A02_07_formula_text_preserved_whitespace_and_relative_shift",
          sp.cell_record("B1")["value"] == "= A1 + 1"
          and sp.cell_record("B2")["value"] == "= A2 + 1"
          and [sp.cell_record("B1")["cachedValue"], sp.cell_record("B2")["cachedValue"]] == [2, 3],
          {"B1": sp.cell_record("B1"), "B2": sp.cell_record("B2")})
    # invalid syntax and unknown function rejected, no mutation
    q = GridSession("a02bad", asset_id="asset:a02bad")
    q.set_cell_value("A1", 5, "number")
    rev_before = q.revision
    bad1 = q.edit_cell("B1", "=SUM(")
    bad2 = q.edit_cell("B1", "=NOSUCHFN(A1)")
    check("A02_08_invalid_formula_and_unknown_function_rejected_atomically",
          bad1.get("ok") is False and bad1["error"]["code"] == "invalid_request"
          and bad2.get("ok") is False and bad2["error"]["code"] == "unsupported_operation"
          and q.cell_record("B1") is None and q.revision == rev_before
          and not vdef(schema, "ErrorResponse", bad1)
          and not vdef(schema, "ErrorResponse", bad2),
          {"bad1": bad1.get("error", {}).get("code"), "bad2": bad2.get("error", {}).get("code")})
    # local cycle path and atomic rollback
    cy = GridSession("a02cycle", asset_id="asset:a02cycle")
    ok1 = cy.edit_cell("A1", "=B1")
    ok2 = cy.edit_cell("B1", "=A1")
    state_before = cy.snapshot()
    check("A02_09_local_cycle_rejected_with_concrete_path_no_mutation",
          ok1.get("ok") and ok2.get("ok") is False
          and ok2["error"]["code"] == "cycle_detected"
          and ok2["error"]["details"]["path"] == ["Sheet1!A1", "Sheet1!B1", "Sheet1!A1"]
          and not vdef(schema, "ErrorResponse", ok2)
          and cy.snapshot() == state_before,
          {"path": ok2.get("error", {}).get("details", {}).get("path")})
    # range cycle detection
    cy2 = GridSession("a02cycle2", asset_id="asset:a02cycle2")
    cy2.edit_cell("A1", "=SUM(B1:B2)")
    cy2.edit_cell("B1", "=A1")
    cy2.set_cell_value("B2", 1, "number")
    rng = cy2.edit_cell("B2", "=A1")
    check("A02_10_range_dependency_cycle_rejected",
          rng.get("ok") is False and rng["error"]["code"] == "cycle_detected"
          and "Sheet1!B2" in rng["error"]["details"]["path"]
          and cy2.cell_record("B2") == {"valueType": "number", "value": 1},
          {"path": rng.get("error", {}).get("details", {}).get("path")})
    # formula fill that would translate ref out of bounds is rejected atomically
    oob = GridSession("a02oob", asset_id="asset:a02oob")
    oob.edit_cell("B2", "=A1")
    before_oob = oob.snapshot()
    r_oob = oob.fill_range("B2", "B1:B2")
    # B1,B2 is target containing source? source B2 not inside B1:B2 yes; vertical fill upward target extends above
    check("A02_11_fill_out_of_bounds_formula_ref_rejected_without_partial_write",
          r_oob.get("ok") is False and r_oob["error"]["code"] == "invalid_ref"
          and oob.snapshot() == before_oob,
          {"error": r_oob.get("error", {}).get("code"), "details": r_oob.get("error", {}).get("details")})
    EXTRAS["a02"] = {
        "fillDown": [f.cell_record(c) for c in ["B1", "B2", "B3"]],
        "mixedRefs": [e2["value"], f2["value"], e3["value"]],
        "rangeCyclePath": ok2.get("error", {}).get("details", {}).get("path"),
        "functionsAfter": after_fn,
    }
    return f


# =========================================================================
# A03: cross-window/cross-file reference via LINK-01
# =========================================================================
def run_a03(schema):
    eng = LinkEngine("mod-a-links")
    hub = GridLinkHub(eng)
    src = GridSession("src", asset_id="asset:src", display_name="src.xlsx",
                      link_hub=hub, sheet_name="Raw")
    dst = GridSession("dst", asset_id="asset:dst", display_name="dst.xlsx",
                      link_hub=hub, sheet_name="Raw")
    hub.bind_alias("src.xlsx", "asset:src")
    hub.bind_alias("dst.xlsx", "asset:dst")
    src.set_cell_value("B2", 3, "number")
    src.set_cell_value("B4", 5, "number")
    res = dst.edit_cell("D2", "=SUM([src.xlsx]Raw!B2:B4)")
    links_after_formula = len(eng.graph.links)
    d2_initial = dst.cell_record("D2")
    check("A03_01_external_formula_evaluates_and_registers_links",
          res.get("ok") and d2_initial["value"] == "=SUM([src.xlsx]Raw!B2:B4)"
          and d2_initial["cachedValue"] == 8 and d2_initial["cachedType"] == "number"
          and links_after_formula == 3
          and len(hub.target_links.get("asset:dst:Raw!D2", {})) == 3,
          {"D2": d2_initial, "links": links_after_formula})
    # cross-window pick builds reference formula from source selection
    src.select_range("B2:B2")
    picked = dst.pick_external_reference("E2", src)
    check("A03_02_pick_external_reference_from_other_pane_selection",
          picked.get("ok") and picked.get("pickedReference") == "=[src.xlsx]Raw!B2"
          and dst.cell_record("E2")["cachedValue"] == 3
          and len(eng.graph.links) == 4,
          {"picked": picked.get("pickedReference"), "E2": dst.cell_record("E2")})
    # remove pick from main counts by overwriting E2? keep it; source edit will update both D2 and E2
    events_before = len(eng.events)
    upd = src.set_cell_value("B4", 6, "number")
    d2_after = dst.cell_record("D2")
    new_events = [e for e in eng.events[events_before:]]
    d2_runs = [e for e in new_events if e["type"] == "RunCompleted"
               and "asset:dst:Raw!D2" in json.dumps(e.get("payload", {}))]
    d2_log = [x for x in dst.external_update_log if x["cell"] == "D2"]
    check("A03_03_source_change_updates_target_exactly_once_with_event",
          upd.get("ok") and d2_after["cachedValue"] == 9
          and len(d2_log) == 1 and d2_log[0]["from"]["cachedValue"] == 8
          and d2_log[0]["to"]["cachedValue"] == 9
          and dst.external_update_count == 1  # only D2 (E2 depends on B2, unchanged)
          and len(d2_runs) >= 1
          and src.cell_record("B4") == {"valueType": "number", "value": 6},
          {"D2": d2_after, "externalUpdates": dst.external_update_count,
           "d2Updates": len(d2_log), "runEvents": len(d2_runs)})
    # refresh again is idempotent: no change, no extra event
    count_before = dst.external_update_count
    ev_before = len(eng.events)
    refr = dst.refresh_external_refs()
    check("A03_04_refresh_when_up_to_date_is_noop",
          refr.get("ok") and dst.external_update_count == count_before
          and len(eng.events) == ev_before
          and all(x.get("skipped") for x in refr.get("refreshed", [])),
          {"refreshed": refr.get("refreshed")})
    # undo source edit restores source and target cached value
    undo = src.undo()
    d2_undo = dst.cell_record("D2")
    check("A03_05_source_undo_restores_target_cache_and_undo_contract",
          undo.get("ok") and src.cell_record("B4") == {"valueType": "number", "value": 5}
          and d2_undo["cachedValue"] == 8
          and dst.external_update_count == count_before + 1
          and not vdef(schema, "UndoResult", undo),
          {"B4": src.cell_record("B4"), "D2": d2_undo,
           "externalUpdates": dst.external_update_count})
    # cycle through LINK-01: source referencing derived target rejects with concrete path
    links_before_cycle = len(eng.graph.links)
    ev_before_cycle = len(eng.events)
    src_before_cycle = src.snapshot()
    dst_before_cycle = dst.snapshot()
    cyc = src.edit_cell("B3", "=[dst.xlsx]Raw!D2")
    path = cyc.get("error", {}).get("details", {}).get("path")
    check("A03_06_cross_file_cycle_returns_concrete_path_atomic_rollback",
          cyc.get("ok") is False and cyc["error"]["code"] == "cycle_detected"
          and isinstance(path, list) and len(path) >= 3
          and path[0] == path[-1] and "asset:dst:Raw!D2" in path
          and "asset:src:Raw!B3" in path
          and not vdef(schema, "ErrorResponse", cyc)
          and len(eng.graph.links) == links_before_cycle
          and src.snapshot() == src_before_cycle
          and dst.snapshot() == dst_before_cycle
          and len(eng.events) == ev_before_cycle,
          {"path": path, "links": len(eng.graph.links)})
    # unknown alias rejected without state change
    unk = dst.edit_cell("F2", "=[missing.xlsx]Raw!A1")
    check("A03_07_unknown_external_alias_rejected",
          unk.get("ok") is False and unk["error"]["code"] == "invalid_ref"
          and dst.cell_record("F2") is None
          and not vdef(schema, "ErrorResponse", unk),
          {"error": unk.get("error", {}).get("code")})
    # LINK engine state: source nodes hold latest values, target node is derived value
    d2_node = eng.node_state("asset:dst:Raw!D2")
    b4_node = eng.node_state("asset:src:Raw!B4")
    check("A03_08_link_nodes_reflect_latest_values",
          d2_node.get("ok") and d2_node["value"] == {"value": 8, "valueType": "number"}
          and b4_node.get("ok") and b4_node["value"] == {"value": 5, "valueType": "number"}
          and len(eng.graph.links) == 4,
          {"targetNode": d2_node.get("value"), "sourceB4": b4_node.get("value")})
    EXTRAS["a03"] = {
        "formula": d2_initial["value"], "initialLinks": links_after_formula,
        "afterSourceEdit": d2_after, "afterUndo": d2_undo,
        "externalUpdates": dst.external_update_count,
        "cyclePath": path, "linksAfterRollback": len(eng.graph.links),
        "refreshLogTail": hub.refresh_log[-5:],
        "pickFormula": picked.get("pickedReference"),
    }
    return {"src": src, "dst": dst, "engine": eng, "hub": hub}


# =========================================================================
# Q05: same-name workbooks, typed cells, edit one file leaves other summary unchanged
# =========================================================================
def _fixture_workbook(display_name, values):
    wb = GridSession("fixture", asset_id="asset:fixture", display_name=display_name)
    for addr, value, vtype in values:
        wb.set_cell_value(addr, value, vtype)
    return wb


def run_q05(schema, workdir: Path):
    dir_a = workdir / "dirA"
    dir_b = workdir / "dirB"
    dir_a.mkdir(parents=True, exist_ok=True)
    dir_b.mkdir(parents=True, exist_ok=True)
    cells_a = [("A1", "编号", "text"), ("A2", "0007", "text"), ("A3", "2026-12-16", "date"),
               ("B2", 3, "number"), ("B3", "=B2*2", "formulaText")]
    cells_b = [("A1", "编号", "text"), ("A2", "0007", "text"), ("A3", "2026-12-16", "date"),
               ("B2", 5, "number"), ("B3", "=B2*2", "formulaText")]
    wb_for_a = _fixture_workbook("G1.xlsx", cells_a)
    wb_for_b = _fixture_workbook("G1.xlsx", cells_b)
    ser_a = serialize_snapshot(wb_for_a.snapshot(), "xlsx")
    ser_b = serialize_snapshot(wb_for_b.snapshot(), "xlsx")
    path_a = dir_a / "G1.xlsx"
    path_b = dir_b / "G1.xlsx"
    path_a.write_bytes(ser_a["bytes"])
    path_b.write_bytes(ser_b["bytes"])
    hash_a_pre, hash_b_pre = sha_file(path_a), sha_file(path_b)
    check("Q05_01_same_name_workbooks_distinct_files",
          path_a.name == path_b.name == "G1.xlsx" and path_a.parent != path_b.parent
          and hash_a_pre != hash_b_pre and ser_a.get("ok") and ser_b.get("ok"),
          {"name": path_a.name, "hashA": hash_a_pre[:16], "hashB": hash_b_pre[:16]})
    op_a = open_bytes(path_a.read_bytes(), "xlsx", "G1.xlsx")
    op_b = open_bytes(path_b.read_bytes(), "xlsx", "G1.xlsx")
    a = GridSession("A", asset_id="asset:grid:A", display_name="G1.xlsx", snapshot=op_a["snapshot"])
    b = GridSession("B", asset_id="asset:grid:B", display_name="G1.xlsx", snapshot=op_b["snapshot"])
    cells = a.snapshot()["sheets"][0]["cells"]
    check("Q05_02_text_number_date_formula_empty_cells_preserved",
          op_a.get("ok") and op_b.get("ok")
          and cells["A2"] == {"valueType": "text", "value": "0007"}
          and cells["A3"] == {"valueType": "date", "value": "2026-12-16"}
          and cells["B3"]["value"] == "=B2*2" and cells["B3"]["cachedValue"] == 6
          and cells["B3"]["cachedType"] == "number"
          and "D5" not in cells and a.cell_record("D5") is None
          and a.cell_value("B2") == 3 and b.cell_value("B2") == 5,
          {"A2": cells["A2"], "A3": cells["A3"], "B3": cells["B3"],
           "emptyD5": a.cell_record("D5")})
    sum_a_before = a.summary()
    sum_b_before = b.summary()
    check("Q05_03_distinct_workbook_summaries",
          sum_a_before["sha256"] != sum_b_before["sha256"]
          and sum_a_before["displayName"] == sum_b_before["displayName"] == "G1.xlsx",
          {"shaA": sum_a_before["sha256"][:16], "shaB": sum_b_before["sha256"][:16]})
    edit = a.set_cell_value("B2", 6, "number")
    sum_a_after = a.summary()
    sum_b_after = b.summary()
    check("Q05_04_edit_one_file_changes_only_target_summary",
          edit.get("ok") and sum_a_after["sha256"] != sum_a_before["sha256"]
          and sum_b_after == sum_b_before and sum_b_after["sha256"] == sum_b_before["sha256"]
          and a.cell_record("B3")["cachedValue"] == 12
          and a.cell_record("A2") == {"valueType": "text", "value": "0007"}
          and a.cell_record("A3") == {"valueType": "date", "value": "2026-12-16"}
          and b.cell_record("A2") == {"valueType": "text", "value": "0007"}
          and b.cell_record("B3")["cachedValue"] == 10
          and b.cell_record("D5") is None
          and not vdef(schema, "ApplyResult", edit),
          {"A_changed": sum_a_after["sha256"] != sum_a_before["sha256"],
           "B_unchanged": sum_b_after == sum_b_before,
           "A_B3": a.cell_record("B3"), "B_B3": b.cell_record("B3")})
    # round-trip updated workbook and confirm original temp files untouched
    ser_a2 = serialize_snapshot(a.snapshot(), "xlsx")
    op_a2 = open_bytes(ser_a2["bytes"], "xlsx", "G1.xlsx") if ser_a2.get("ok") else {}
    cells_a2 = (op_a2.get("snapshot") or {}).get("sheets", [{}])[0].get("cells", {})
    check("Q05_05_updated_workbook_xlsx_roundtrip_preserves_types_and_caches",
          ser_a2.get("ok") and op_a2.get("ok")
          and cells_a2.get("A2") == {"valueType": "text", "value": "0007"}
          and cells_a2.get("A3") == {"valueType": "date", "value": "2026-12-16"}
          and cells_a2.get("B2") == {"valueType": "number", "value": 6}
          and cells_a2.get("B3", {}).get("value") == "=B2*2"
          and cells_a2.get("B3", {}).get("cachedValue") == 12
          and cells_a2.get("B3", {}).get("cachedType") == "number"
          and "D5" not in cells_a2
          and sha_file(path_a) == hash_a_pre and sha_file(path_b) == hash_b_pre,
          {"roundtripCells": sorted(cells_a2), "origUnchanged":
           sha_file(path_a) == hash_a_pre and sha_file(path_b) == hash_b_pre})
    # adapter explicit unsupported_format and unsupported_capability (no silent loss)
    code_tests = {}
    for fmt, data in [("docx", b"PK\x03\x04fake-docx"), ("xls", b"fake-xls"),
                      ("ods", b"fake-ods"), ("pdf", b"%PDF-1.4")]:
        r = open_bytes(data, fmt)
        code_tests[fmt] = (r.get("ok"), r.get("error", {}).get("code"),
                           not vdef(schema, "ErrorResponse", r))
    check("Q05_06_unsupported_formats_explicit_unsupported_format",
          all(not ok and code == "unsupported_format" and schema_ok
              for ok, code, schema_ok in code_tests.values()),
          code_tests)
    bad = open_bytes(b"not a zip", "xlsx")
    check("Q05_07_malformed_xlsx_is_explicit_invalid_request",
          bad.get("ok") is False and bad["error"]["code"] == "invalid_request"
          and not vdef(schema, "ErrorResponse", bad),
          {"error": bad.get("error", {}).get("code")})
    # macros zip rejected explicit unsupported_capability, not silently dropped
    buf = __import__("io").BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("xl/vbaProject.bin", b"macro")
        zf.writestr("xl/workbook.xml", "<workbook/>")
        zf.writestr("xl/_rels/workbook.xml.rels", "<Relationships/>")
    mac = open_bytes(buf.getvalue(), "xlsx")
    check("Q05_08_xlsx_macro_part_explicitly_rejected",
          mac.get("ok") is False and mac["error"]["code"] == "unsupported_capability"
          and "macros" in json.dumps(mac["error"].get("details", {})),
          {"error": mac.get("error", {}).get("code"), "details": mac["error"].get("details")})
    # complex repo fixture rejected explicitly (styles/drawings unsupported) and hash unchanged
    fixture = ROOT / "fixtures" / "复制预览.xlsx"
    fixture_hash = sha_file(fixture)
    complex_res = open_bytes(fixture.read_bytes(), "xlsx", "复制预览.xlsx")
    check("Q05_09_complex_fixture_explicit_downgrade_no_data_loss",
          complex_res.get("ok") is False
          and complex_res["error"]["code"] == "unsupported_capability"
          and sha_file(fixture) == fixture_hash
          and complex_res.get("snapshot") is None,
          {"error": complex_res.get("error", {}).get("code"),
           "details": complex_res.get("error", {}).get("details")})
    # CSV/TSV text roundtrip keeps 0007 as text; typed export rejected explicitly
    t = GridSession("csv", asset_id="asset:csv", display_name="t.csv")
    t.edit_cell("A1", "0007")
    t.edit_cell("B2", "hello, world")
    csv_ser = serialize_snapshot(t.snapshot(), "csv")
    csv_op = open_bytes(csv_ser.get("bytes", b""), "csv", "t.csv") if csv_ser.get("ok") else {}
    cells_csv = (csv_op.get("snapshot") or {}).get("sheets", [{}])[0].get("cells", {})
    tsv_ser = serialize_snapshot(t.snapshot(), "tsv")
    tsv_op = open_bytes(tsv_ser.get("bytes", b""), "tsv", "t.tsv") if tsv_ser.get("ok") else {}
    cells_tsv = (tsv_op.get("snapshot") or {}).get("sheets", [{}])[0].get("cells", {})
    typed_csv = serialize_snapshot(a.snapshot(), "csv")
    check("Q05_10_csv_tsv_text_roundtrip_and_typed_export_explicit_rejection",
          csv_ser.get("ok") and csv_op.get("ok")
          and cells_csv.get("A1") == {"valueType": "text", "value": "0007"}
          and cells_csv.get("B2") == {"valueType": "text", "value": "hello, world"}
          and tsv_ser.get("ok") and tsv_op.get("ok")
          and cells_tsv.get("A1") == {"valueType": "text", "value": "0007"}
          and typed_csv.get("ok") is False
          and typed_csv["error"]["code"] == "unsupported_capability"
          and not vdef(schema, "ErrorResponse", typed_csv),
          {"csv": cells_csv, "typedCsvError": typed_csv.get("error", {}).get("code")})
    EXTRAS["q05"] = {
        "sameName": "G1.xlsx", "hashA": hash_a_pre, "hashB": hash_b_pre,
        "summaryABefore": sum_a_before["sha256"], "summaryAAfter": sum_a_after["sha256"],
        "summaryB": sum_b_before["sha256"],
        "cellsA": a.cell_record("A2"), "dateA": a.cell_record("A3"),
        "formulaA": a.cell_record("B3"), "emptyA_D5": a.cell_record("D5"),
        "unsupportedFormats": {k: v[1] for k, v in code_tests.items()},
        "complexFixtureError": complex_res.get("error", {}).get("code"),
    }
    return {"a": a, "b": b, "path_a": path_a, "path_b": path_b}


# =========================================================================
# STORE-01 integration: draft, restart recovery, commit, original write closed
# =========================================================================
def run_store(schema, workdir: Path):
    base = workdir / "store_case"
    original_dir = base / "original"
    original_dir.mkdir(parents=True, exist_ok=True)
    original_file = original_dir / "G1.xlsx"
    wb = _fixture_workbook("G1.xlsx", [
        ("A1", "编号", "text"), ("A2", "0007", "text"), ("A3", "2026-12-16", "date"),
        ("B2", 3, "number"), ("B3", "=B2*2", "formulaText"),
    ])
    ser = serialize_snapshot(wb.snapshot(), "xlsx")
    original_file.write_bytes(ser["bytes"])
    original_hash = sha_file(original_file)
    sandbox = base / "sandbox"
    fixed = lambda: "2026-12-16T10:00:00Z"  # noqa: E731
    store = ProjectStore(sandbox, clock=fixed)
    snapshot_text = wb.workbook.snapshot_json()
    reg = store.register_asset(locator="original/G1.xlsx", content=snapshot_text,
                               format="grid.workbook.v1", fingerprint=original_hash,
                               title="G1.xlsx", asset_id="asset:grid:store")
    check("ST01_register_grid_asset_in_sandbox_contract_valid",
          reg.get("ok") and not vdef(schema, "Asset", reg["asset"])
          and not vdef(schema, "Revision", reg["revision"])
          and store.ORIGINAL_WRITE_ENABLED is False,
          {"assetId": reg.get("assetId"), "revisionId": reg.get("revisionId")})
    gs = GridSession.open_from_store(store, "asset:grid:store")
    check("ST02_open_from_store_restores_typed_cells",
          gs.cell_record("A2") == {"valueType": "text", "value": "0007"}
          and gs.cell_record("A3") == {"valueType": "date", "value": "2026-12-16"}
          and gs.cell_record("B3")["cachedValue"] == 6
          and gs.store_session_id and gs.store_base_rev == "r1",
          {"baseRev": gs.store_base_rev, "sessionId": gs.store_session_id})
    edit = gs.set_cell_value("C1", "draft-note", "text")
    draft = gs.persist_draft()
    types = [json.loads(line)["type"] for line in (sandbox / "tx" / "log.jsonl").read_text(encoding="utf-8").splitlines()]
    check("ST03_draft_edit_persisted_through_store_log",
          edit.get("ok") and draft.get("ok") and draft.get("draftRev") == 1
          and types[-1] == "draft.edit" and sha_file(original_file) == original_hash,
          {"draftRev": draft.get("draftRev"), "lastLogType": types[-1]})
    # simulate restart: new ProjectStore on same sandbox resumes the confirmed draft session
    store2 = ProjectStore(sandbox, clock=fixed)
    info2 = store2.session_info(gs.store_session_id)
    gs2 = GridSession.resume_from_store(store2, gs.store_session_id)
    check("ST04_confirmed_draft_survives_store_restart",
          info2.get("ok") and info2.get("draftRev") == 1
          and info2.get("draftText") == gs.workbook.snapshot_json()
          and gs2.cell_record("C1") == {"valueType": "text", "value": "draft-note"}
          and gs2.cell_record("A2") == {"valueType": "text", "value": "0007"}
          and gs2.store_base_rev == "r1",
          {"C1": gs2.cell_record("C1"), "baseRev": gs2.store_base_rev})
    # commit through STORE-01; idempotent replay; original fixture file untouched
    commit = gs2.commit_to_store("idem-grid-q05-1")
    new_rev = store2.get_revision("asset:grid:store")
    commit2 = gs2.commit_to_store("idem-grid-q05-1")
    gate = store2.attempt_original_write("asset:grid:store", "should-not-write")
    check("ST05_commit_publishes_revision_and_original_write_still_closed",
          commit.get("ok") and commit.get("committedRevision") == "r2"
          and new_rev.get("ok") and new_rev.get("revisionId") == "r2"
          and commit2.get("ok") and commit2.get("idempotentReplay") is True
          and commit2.get("committedRevision") == "r2"
          and gate.get("ok") is False and gate["error"]["code"] == "read_only"
          and gate["error"]["reason"] == "original_write_disabled"
          and not vdef(schema, "ErrorResponse", gate)
          and sha_file(original_file) == original_hash,
          {"commit": commit.get("committedRevision"),
           "replay": commit2.get("idempotentReplay"),
           "originalUntouched": sha_file(original_file) == original_hash})
    store3 = ProjectStore(sandbox, clock=fixed)
    reopened = GridSession.open_from_store(store3, "asset:grid:store")
    rev_content = store3.get_revision("asset:grid:store")
    reopened_snap = json.loads(rev_content.get("content", "{}"))
    check("ST06_committed_revision_reopens_with_same_cells",
          reopened.cell_record("C1") == {"valueType": "text", "value": "draft-note"}
          and reopened.cell_record("A2") == {"valueType": "text", "value": "0007"}
          and reopened.cell_record("B3")["cachedValue"] == 6
          and reopened_snap.get("sheets", [{}])[0].get("cells", {}).get("C1")
          == {"valueType": "text", "value": "draft-note"}
          and store3.recovery_report().get("originalWriteEnabled") is False,
          {"reopenedC1": reopened.cell_record("C1"),
           "storedRevision": rev_content.get("revisionId")})
    # log records in expected order and sandbox containment
    log_types = [json.loads(line)["type"] for line in
                 (sandbox / "tx" / "log.jsonl").read_text(encoding="utf-8").splitlines()]
    check("ST07_store_log_sequence_and_sandbox_only",
          log_types[:5] == ["project.init", "asset.register", "session.open",
                            "draft.edit", "revision.commit"]
          and log_types.count("revision.commit") == 1
          and log_types.count("draft.edit") >= 1
          and sorted(p.name for p in base.iterdir()) == ["original", "sandbox"]
          and sha_file(original_file) == original_hash,
          {"logTypes": log_types})
    EXTRAS["store"] = {
        "logTypes": log_types, "commitRevision": commit.get("committedRevision"),
        "originalWriteEnabled": store3.ORIGINAL_WRITE_ENABLED,
        "gateCode": gate["error"]["code"], "originalHashUnchanged": sha_file(original_file) == original_hash,
    }
    return gs2


def main():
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
    schema = load_schema()

    boundary = run_boundary(schema)
    a01 = run_a01(schema)
    a02 = run_a02(schema)
    a03 = run_a03(schema)
    q05 = run_q05(schema, workdir)
    store = run_store(schema, workdir)

    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MOD-A", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "A01 selection/edit/paste/undo, A02 formula/fill, A03 cross-file links, Q05 same-name workbooks, format adapter, STORE-01 hooks",
        "capabilities": capabilities(),
        "results": RESULTS,
    }
    (out_dir / "02-grid-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "03-a01-selection-edit.json").write_text(
        json.dumps({"task": "MOD-A", "scenario": "A01 selection/double-click edit/Shift extend/paste rectangle/undo/text 0007",
                    "result": EXTRAS["a01"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "04-a02-formula-fill.json").write_text(
        json.dumps({"task": "MOD-A", "scenario": "A02 relative/mixed/absolute refs, fill, cached values, cycles",
                    "result": EXTRAS["a02"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "05-a03-crossfile.json").write_text(
        json.dumps({"task": "MOD-A", "scenario": "A03 cross-window/cross-file reference via LINK-01",
                    "result": EXTRAS["a03"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "06-q05-samenames.json").write_text(
        json.dumps({"task": "MOD-A", "scenario": "Q05 two same-name workbooks, typed cells, summary isolation, explicit format downgrade",
                    "result": EXTRAS["q05"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "07-store-draft-commit.json").write_text(
        json.dumps({"task": "MOD-A", "scenario": "STORE-01 draft/restart/commit hooks, original write closed",
                    "result": EXTRAS["store"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY MOD-A pass=%d fail=%d contractVersion=%s" % (passed, failed, CONTRACT_VERSION))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
