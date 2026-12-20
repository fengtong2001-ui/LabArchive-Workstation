#!/usr/bin/env python3
"""MOD-E test suite (Origin-style plots editor + deterministic linear fit worker).

Pure Python 3.9 standard library plus existing MOD-A GridSession public API and the
new editors/plots + workers/plots packages.  No GUI/Origin launch, no network, no
downloads/installs, no filesystem/database access in the new modules.  Run from
repository root:
  python3 tests/plots/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import math
import platform
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from editors.grid import GridSession  # noqa: E402
from editors.plots import (CAPABILITIES, CONTRACT_VERSION, PROFILE_ID, ROLES,  # noqa: E402
                           PlotSession, capability_diff, unverified_external_report)
from schema_validator import validate as validate_schema  # noqa: E402
from workers.plots import (LinearFitEngine, canonical_json, linear_least_squares,  # noqa: E402
                           sha256_hex)

RESULTS = []
EXTRAS = {}
WORKDIR = None
TOL_A = 1e-10
TOL_R = 1e-8


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>")
    if len(text) > 1400:
        text = text[:1400] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:320]) if detail else ""))
    return bool(ok)


def close(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= TOL_A + TOL_R * abs(float(b))


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def prestate():
    return json.loads((ROOT / "docs/workstation/evidence/MOD-E/MOD-E-build-01/00-pre-state.json")
                      .read_text(encoding="utf-8"))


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


class CountingFitEngine:
    """Test-only wrapper counting fit port calls without changing results."""

    def __init__(self, delegate=None):
        self.delegate = delegate or LinearFitEngine()
        self.calls = 0
        self.requests = []

    def fit(self, request):
        self.calls += 1
        self.requests.append(copy.deepcopy(request))
        return self.delegate.fit(request)

    def analyze(self, request):
        return self.fit(request)


def base_session(engine=None, session_id="plots-base"):
    session = PlotSession(session_id=session_id,
                          fit_engine=engine if engine is not None else LinearFitEngine())
    fx = session.add_field(name="x", values=[0, 1, 2], unit="s", role="x")["fieldId"]
    fy = session.add_field(name="y", values=[1, 3, 5], unit="V", role="y")["fieldId"]
    fe = session.add_field(name="err", values=[0.1, 0.2, 0.3], unit="V", role="error")["fieldId"]
    curve_id = session.add_curve(fx, fy, fe, name="Signal")["result"]["curveId"]
    return session, fx, fy, fe, curve_id


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version_and_frozen_contracts_56",
          CONTRACT_VERSION == "1.0.0",
          {"contractVersion": CONTRACT_VERSION})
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
        "tools/demo02/run_demo02_tests.py",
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
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    check("B03_prestate_protected_old_files_and_reference_fixtures_unchanged",
          pre.get("protectedTreeFileCount") == len(pre.get("protectedTreeHashes", {}))
          and pre.get("protectedTreeFileCount", 0) > 1200 and not changed
          and ext_a04_required.issubset(set(ext_a04_changed))
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope)
          and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs,
          {"protectedFiles": pre.get("protectedTreeFileCount"), "changedCount": len(changed),
           "changedSample": changed[:10],
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed), "referenceCompared": len(ref_diffs) + 7,
           "referenceDiffs": ref_diffs})

    allowed_stdlib_editors = {"__future__", "copy", "hashlib", "json", "math", "re"}
    bad_editor_imports = []
    editor_files = sorted((ROOT / "editors/plots").glob("*.py"))
    for fp in editor_files:
        for mod in ast_imports(fp):
            if mod.startswith("."):
                continue
            if mod in allowed_stdlib_editors:
                continue
            bad_editor_imports.append((fp.name, mod))
    forbidden_tokens = [
        "numpy", "scipy", "matplotlib", "pandas", "tkinter", "PyQt", "PySide",
        "subprocess", "socket", "sqlite3", "urllib", "requests", "openpyxl",
        "python-pptx", "python-docx", "os.system", "Popen", "Origin.app",
        "/Applications/Origin", "read_bytes(", "write_bytes(", "open(",
    ]
    bad_tokens = []
    for fp in editor_files + sorted((ROOT / "workers/plots").glob("*.py")):
        text = fp.read_text(encoding="utf-8")
        for tok in forbidden_tokens:
            if tok in text:
                bad_tokens.append((str(fp.relative_to(ROOT)), tok))
    check("B04_editor_imports_stdlib_and_same_package_only_no_storage_gui_tokens",
          len(editor_files) >= 5 and not bad_editor_imports and not bad_tokens,
          {"editorFiles": [f.name for f in editor_files],
           "badEditorImports": bad_editor_imports, "badTokens": bad_tokens})

    allowed_stdlib_workers = {"__future__", "copy", "hashlib", "json", "math"}
    worker_files = sorted((ROOT / "workers/plots").glob("*.py"))
    bad_worker_imports = []
    for fp in worker_files:
        for mod in ast_imports(fp):
            if mod.startswith("."):
                continue
            if mod in allowed_stdlib_workers:
                continue
            bad_worker_imports.append((fp.name, mod))
    worker_tokens_bad = []
    for fp in worker_files:
        text = fp.read_text(encoding="utf-8")
        for tok in ["numpy", "scipy", "matplotlib", "pandas", "tkinter", "PyQt",
                    "subprocess", "socket", "sqlite3", "urllib", "requests",
                    "open(", "read_bytes(", "write_bytes("]:
            if tok in text:
                worker_tokens_bad.append((fp.name, tok))
    check("B05_worker_imports_stdlib_and_self_only_no_third_party_io",
          len(worker_files) >= 3 and not bad_worker_imports and not worker_tokens_bad,
          {"workerFiles": [f.name for f in worker_files],
           "badWorkerImports": bad_worker_imports, "badTokens": worker_tokens_bad})

    wrapper = ROOT / "tests/plots/run_tests.py"
    wrapper_imports = ast_imports(wrapper)
    wrapper_bad = [m for m in wrapper_imports
                   if m not in ("__future__", "os", "subprocess", "sys", "pathlib")]
    check("B06_thin_wrapper_stdlib_only_and_readme_exists",
          not wrapper_bad and (ROOT / "tests/plots/README.md").is_file()
          and (ROOT / "editors/plots/README.md").is_file()
          and (ROOT / "workers/plots/README.md").is_file(),
          {"wrapperImports": wrapper_imports, "wrapperBad": wrapper_bad})

    # Representative error envelopes must validate against frozen PACT schema.
    no_engine = PlotSession(session_id="plots-no-engine")
    fx = no_engine.add_field(name="x", values=[0, 1, 2], role="x")["fieldId"]
    fy = no_engine.add_field(name="y", values=[1, 3, 5], role="y")["fieldId"]
    cid = no_engine.add_curve(fx, fy)["result"]["curveId"]
    err_no_engine = no_engine.linear_fit(cid)
    err_bad_role = no_engine.set_field_role(fx, "bogus")
    err_bad_axis = no_engine.update_axis("x-axis-0001", min=5, max=5)
    err_bad_style = no_engine.update_curve(cid, style={"lineWidth": 99})
    envelopes = [err_no_engine, err_bad_role, err_bad_axis, err_bad_style]
    validity = [vdef(schema, "ErrorResponse", env) == [] for env in envelopes]
    check("B07_error_envelopes_pact_schema_valid_and_engine_not_imported_by_editor",
          all(validity) and all(env.get("ok") is False for env in envelopes)
          and err_no_engine["error"]["reason"] == "no_fit_engine"
          and err_bad_role["error"]["reason"] == "invalid_role"
          and err_bad_axis["error"]["reason"] == "invalid_axis_range"
          and err_bad_style["error"]["reason"] == "invalid_line_width",
          {"valid": validity,
           "reasons": [env["error"]["reason"] for env in envelopes],
           "codes": [env["error"]["code"] for env in envelopes]})


# =========================================================================
# E01: column roles, stable field IDs, MOD-A worksheet wrapper
# =========================================================================
def run_e01(schema):
    grid = GridSession("plots-e01-grid", display_name="Raw.xlsx",
                       session_id="grid-e01", sheet_name="Raw")
    headers = ["Time", "Signal", "Err"]
    data = [[0, 1, 0.1], [1, 3, 0.2], [2, 5, 0.3]]
    for ci, header in enumerate(headers):
        res = grid.set_cell_value("%s1" % chr(65 + ci), header, "text")
        assert res.get("ok")
    for ri, row in enumerate(data):
        for ci, val in enumerate(row):
            res = grid.set_cell_value("%s%d" % (chr(65 + ci), ri + 2), val, "number")
            assert res.get("ok")
    grid_snap = copy.deepcopy(grid.snapshot())
    columns = {
        "Time": [grid.cell_value("A%d" % r, "Raw") for r in (2, 3, 4)],
        "Signal": [grid.cell_value("B%d" % r, "Raw") for r in (2, 3, 4)],
        "Err": [grid.cell_value("C%d" % r, "Raw") for r in (2, 3, 4)],
    }
    session = PlotSession(session_id="plots-e01", fit_engine=LinearFitEngine())
    f_x = session.add_field(name="Time", values=columns["Time"], unit="s", role="x")
    f_y = session.add_field(name="Signal", values=columns["Signal"], unit="V", role="y")
    f_e = session.add_field(name="Err", values=columns["Err"], unit="V", role="error")
    field_x, field_y, field_err = f_x["fieldId"], f_y["fieldId"], f_e["fieldId"]
    curve = session.add_curve(field_x, field_y, field_err, name="Signal curve")
    curve_id = curve["result"]["curveId"]
    series = session.curve_series(curve_id)
    stored = session.get_curve(curve_id)["curve"]
    check("E01_01_mod_a_columns_to_stable_field_ids_roles_and_curve_binding",
          grid.snapshot() == grid_snap
          and f_x["ok"] and f_y["ok"] and f_e["ok"]
          and field_x == "field-0001" and field_y == "field-0002"
          and field_err == "field-0003"
          and f_x["field"]["role"] == "x" and f_y["field"]["role"] == "y"
          and f_e["field"]["role"] == "error"
          and columns == {"Time": [0, 1, 2], "Signal": [1, 3, 5],
                          "Err": [0.1, 0.2, 0.3]}
          and curve.get("ok") and stored["xFieldId"] == field_x
          and stored["yFieldId"] == field_y and stored["yerrFieldId"] == field_err
          and stored["kind"] == "data" and stored["name"] == "Signal curve"
          and series["ok"] and series["x"] == [0.0, 1.0, 2.0]
          and series["y"] == [1.0, 3.0, 5.0]
          and series["yerr"] == [0.1, 0.2, 0.3]
          and series["xFieldId"] == field_x and series["yFieldId"] == field_y
          and series["yerrFieldId"] == field_err
          and len(series["points"]) == 3
          and session.summary()["fieldCount"] == 3
          and session.summary()["axisCount"] == 2
          and session.summary()["layerCount"] == 1
          and session.summary()["curveCount"] == 1
          and session.list_fields()["roleMeanings"]["error"].startswith("Y error-bar"),
          {"gridHeaders": headers, "gridColumnsRead": columns,
           "gridUnchanged": grid.snapshot() == grid_snap,
           "fields": session.list_fields()["fields"],
           "curve": stored, "series": {k: series.get(k) for k in
                                       ("kind", "xFieldId", "yFieldId", "yerrFieldId",
                                        "x", "y", "yerr", "points")},
           "summary": session.summary()})
    EXTRAS["e01"] = {"worksheetColumns": columns, "fieldIds": [field_x, field_y, field_err],
                     "curve": stored,
                     "series": {k: series.get(k) for k in
                                ("x", "y", "yerr", "points", "xFieldId", "yFieldId",
                                 "yerrFieldId")},
                     "gridUnchanged": grid.snapshot() == grid_snap}

    reverse_order = [field_err, field_y, field_x]
    reordered = session.reorder_fields(reverse_order)
    after_reorder_series = session.curve_series(curve_id)
    moved = session.move_field(field_err, 1)
    after_move_series = session.curve_series(curve_id)
    role_guard = session.set_field_role(field_x, "y")
    role_guard_schema = vdef(schema, "ErrorResponse", role_guard)
    snap = copy.deepcopy(session.to_snapshot())
    reopened = PlotSession.from_snapshot(copy.deepcopy(snap),
                                         fit_engine=LinearFitEngine(),
                                         session_id="plots-e01-reopen")
    re_snap = reopened.to_snapshot()
    snap_cmp = copy.deepcopy(snap)
    re_cmp = copy.deepcopy(re_snap)
    snap_cmp.pop("sessionId", None)
    re_cmp.pop("sessionId", None)
    reopened_series = reopened.curve_series(curve_id)
    reopen_order_before_add = list(reopened.summary()["fieldOrder"])
    new_field = reopened.add_field(name="extra", values=[9, 8, 7], role="ignore")
    check("E01_02_field_reorder_and_snapshot_keep_curve_mapping_and_data",
          reordered.get("ok") and reordered["fieldOrder"] == reverse_order
          and moved.get("ok") and moved["fieldOrder"] == [field_y, field_err, field_x]
          and after_reorder_series["x"] == [0.0, 1.0, 2.0]
          and after_reorder_series["y"] == [1.0, 3.0, 5.0]
          and after_reorder_series["yerr"] == [0.1, 0.2, 0.3]
          and after_move_series["x"] == [0.0, 1.0, 2.0]
          and after_move_series["y"] == [1.0, 3.0, 5.0]
          and after_move_series["xFieldId"] == field_x
          and after_move_series["yFieldId"] == field_y
          and after_move_series["yerrFieldId"] == field_err
          and session.get_field(field_x)["field"]["role"] == "x"
          and role_guard.get("ok") is False
          and role_guard["error"]["code"] == "validation_failed"
          and role_guard["error"]["reason"] == "role_in_use"
          and role_guard_schema == []
          and re_cmp == snap_cmp
          and reopened_series["x"] == [0.0, 1.0, 2.0]
          and reopened_series["yerr"] == [0.1, 0.2, 0.3]
          and reopened_series["xFieldId"] == field_x
          and reopen_order_before_add == [field_y, field_err, field_x]
          and new_field.get("ok") and new_field["fieldId"] == "field-0004"
          and "sessionId" not in snap_cmp,
          {"reorderedOrder": reordered.get("fieldOrder"),
           "movedOrder": moved.get("fieldOrder"),
           "seriesAfterMove": {k: after_move_series.get(k) for k in
                               ("x", "y", "yerr", "xFieldId", "yFieldId", "yerrFieldId")},
           "roleGuard": role_guard,
           "snapshotReopenEqual": re_cmp == snap_cmp,
           "reopenFieldOrder": reopen_order_before_add,
           "reopenSeries": {k: reopened_series.get(k) for k in ("x", "y", "yerr")},
           "nextFieldId": new_field.get("fieldId")})

    # Invalid roles, duplicates, error values, lengths and orders return PACT errors.
    s = PlotSession(session_id="plots-e01-errors", fit_engine=LinearFitEngine())
    xid = s.add_field(name="x", values=[0, 1], role="x")["fieldId"]
    yid = s.add_field(name="y", values=[1, 2], role="y")["fieldId"]
    other = s.add_field(name="other", values=[5, 6], role="ignore")["fieldId"]
    before_err = copy.deepcopy(s.to_snapshot())
    e1 = s.add_field(role="bad-role")
    e2 = s.add_field(field_id=xid, name="dup", values=[0], role="ignore")
    e3 = s.add_field(name="bad-err", values=[0, -1], role="error")
    e4 = s.add_curve("missing-x", yid)
    e5 = s.add_curve(yid, xid)
    e6 = s.add_curve(xid, yid, yerr_field_id=other)
    s.add_field(name="short-y", values=[9], role="y")
    y_short = "field-0004"
    e7 = s.add_curve(xid, y_short)
    e8 = s.reorder_fields([xid, yid])
    e9 = s.set_field_role(xid, "bogus")
    errs = [e1, e2, e3, e4, e5, e6, e7, e8, e9]
    schema_valid = all(vdef(schema, "ErrorResponse", env) == [] for env in errs)
    reasons = [env["error"]["reason"] for env in errs]
    check("E01_03_role_duplicate_length_order_errors_and_no_partial_state",
          all(env.get("ok") is False for env in errs) and schema_valid
          and reasons == ["invalid_role", "duplicate_field_id", "invalid_error_values",
                          "field_not_found", "role_mismatch", "role_mismatch",
                          "length_mismatch", "invalid_field_order", "invalid_role"]
          and s.summary()["fieldCount"] == 4
          and s.summary()["curveCount"] == 0
          and s.get_field(xid)["field"]["role"] == "x"
          and s.to_snapshot()["fields"][yid]["values"] == [1.0, 2.0]
          and before_err["curves"] == {},
          {"errors": [{"code": env["error"]["code"], "reason": env["error"]["reason"]}
                      for env in errs],
           "schemaValid": schema_valid, "summary": s.summary()})
    EXTRAS.setdefault("e01", {})["errors"] = {
        "reasons": reasons, "schemaValid": schema_valid,
        "summary": s.summary()}


# =========================================================================
# E02: axis/layer/curve edits and independent undo
# =========================================================================
def run_e02(schema):
    session, fx, fy, fe, curve_id = base_session(session_id="plots-e02")
    fields_before = copy.deepcopy(session.list_fields()["fields"])
    series_before = copy.deepcopy(session.curve_series(curve_id))
    y_axis_before = copy.deepcopy(session.get_axis("y-axis-0001")["axis"])
    x_axis_default = copy.deepcopy(session.get_axis("x-axis-0001")["axis"])
    axis_edit = session.update_axis("x-axis-0001", title="Time", unit="s",
                                    min=-0.5, max=2.5, tickMajor=0.5,
                                    tickMinor=0.25, position="top")
    x_axis_edited = session.get_axis("x-axis-0001")["axis"]
    y_axis_after = session.get_axis("y-axis-0001")["axis"]
    fields_after_axis = session.list_fields()["fields"]
    und_axis = session.undo()
    x_axis_undone = session.get_axis("x-axis-0001")["axis"]
    red_axis = session.redo()
    x_axis_redone = session.get_axis("x-axis-0001")["axis"]
    # Independent sequence: axis edit -> curve style edit -> undo curve leaves axis edit
    style_edit = session.update_curve(
        curve_id, style={"color": "#00AA00", "lineStyle": "dash", "lineWidth": 2.0,
                         "symbol": "triangle", "symbolSize": 9.0},
        legend={"visible": False, "label": "Signal (styled)"})
    curve_styled = session.get_curve(curve_id)["curve"]
    und_curve = session.undo()
    curve_unstyled = session.get_curve(curve_id)["curve"]
    x_axis_after_curve_undo = session.get_axis("x-axis-0001")["axis"]
    und_axis_after = session.undo()
    x_axis_fully_undone = session.get_axis("x-axis-0001")["axis"]
    fields_after = session.list_fields()["fields"]
    check("E02_01_axis_and_curve_style_edit_independently_undoable_data_raw_untouched",
          axis_edit.get("ok") and x_axis_edited["title"] == "Time"
          and x_axis_edited["unit"] == "s" and close(x_axis_edited["min"], -0.5)
          and close(x_axis_edited["max"], 2.5)
          and close(x_axis_edited["tickMajor"], 0.5)
          and close(x_axis_edited["tickMinor"], 0.25)
          and x_axis_edited["position"] == "top"
          and y_axis_after == y_axis_before
          and fields_after_axis == fields_before
          and session.curve_series(curve_id)["x"] == series_before["x"]
          and und_axis.get("ok") and x_axis_undone == x_axis_default
          and red_axis.get("ok") and x_axis_redone == x_axis_edited
          and style_edit.get("ok") and curve_styled["style"] == {
              "color": "#00AA00", "lineStyle": "dash", "lineWidth": 2.0,
              "symbol": "triangle", "symbolSize": 9.0, "errorBars": True}
          and curve_styled["legend"] == {"visible": False, "label": "Signal (styled)"}
          and curve_styled["xFieldId"] == fx and curve_styled["yFieldId"] == fy
          and curve_styled["yerrFieldId"] == fe
          and und_curve.get("ok") and curve_unstyled["style"] == series_before["style"]
          and curve_unstyled["legend"] == series_before["legend"]
          and x_axis_after_curve_undo == x_axis_edited
          and und_axis_after.get("ok")
          and x_axis_fully_undone == x_axis_default
          and fields_after == fields_before
          and session.curve_series(curve_id)["y"] == [1.0, 3.0, 5.0],
          {"axisEdited": x_axis_edited, "axisDefault": x_axis_default,
           "yAxisUnchanged": y_axis_after == y_axis_before,
           "curveStyled": {"style": curve_styled["style"], "legend": curve_styled["legend"]},
           "curveUnstyled": {"style": curve_unstyled["style"],
                             "legend": curve_unstyled["legend"]},
           "axisAfterCurveUndo": x_axis_after_curve_undo,
           "axisFullyUndone": x_axis_fully_undone == x_axis_default,
           "rawFieldsEqual": fields_after == fields_before,
           "seriesEqual": session.curve_series(curve_id)["x"] == [0.0, 1.0, 2.0]
           and session.curve_series(curve_id)["y"] == [1.0, 3.0, 5.0]})
    EXTRAS["e02"] = {"axisEdited": x_axis_edited, "axisDefault": x_axis_default,
                     "curveStyled": curve_styled,
                     "undoCurve": curve_unstyled,
                     "axisAfterCurveUndo": x_axis_after_curve_undo}

    s2, fx2, fy2, fe2, c2 = base_session(session_id="plots-e02-errors")
    before = copy.deepcopy(s2.to_snapshot())
    errs = [
        s2.update_axis("x-axis-0001", min=5, max=5),
        s2.update_axis("x-axis-0001", tickMajor=0),
        s2.update_axis("x-axis-0001", tickMinor=5, tickMajor=2),
        s2.update_axis("x-axis-0001", bogus=1),
        s2.update_axis("missing-axis", min=0, max=1),
        s2.update_curve(c2, style={"color": "red"}),
        s2.update_curve(c2, style={"lineStyle": "wavy"}),
        s2.update_curve(c2, style={"lineWidth": 0}),
        s2.update_curve(c2, style={"symbol": "star"}),
        s2.update_curve(c2, style={"errorBars": "yes"}),
        s2.update_curve(c2, legend={"visible": 1}),
        s2.update_curve(c2, legend={"extra": True}),
        s2.update_curve(c2),
        s2.update_layer("layer-0001", bogus=True),
        s2.update_layer("layer-0001", visible="yes"),
        s2.update_layer("missing-layer", name="x"),
    ]
    schema_valid = all(vdef(schema, "ErrorResponse", env) == [] for env in errs)
    reasons = [env["error"]["reason"] for env in errs]
    check("E02_02_axis_curve_layer_validation_errors_leave_state_unchanged",
          all(env.get("ok") is False for env in errs) and schema_valid
          and reasons == [
              "invalid_axis_range", "invalid_tick_spacing", "invalid_tick_spacing",
              "invalid_axis_property", "axis_not_found", "invalid_color",
              "invalid_line_style", "invalid_line_width", "invalid_symbol",
              "invalid_error_bars", "invalid_legend", "invalid_legend", "empty_patch",
              "invalid_layer_property", "invalid_layer_flag", "layer_not_found"]
          and s2.to_snapshot() == before,
          {"reasons": reasons, "schemaValid": schema_valid,
           "stateUnchanged": s2.to_snapshot() == before})

    s3, fx3, fy3, fe3, c3 = base_session(session_id="plots-e02-multi")
    x2 = s3.add_axis(kind="x", title="X2", unit="ms", min=0, max=20,
                     tickMajor=5, tickMinor=1)
    y2 = s3.add_axis(kind="y", title="Y2", unit="mV", min=0, max=40,
                     tickMajor=10, tickMinor=2)
    x2_id, y2_id = x2["result"]["axisId"], y2["result"]["axisId"]
    layer2 = s3.add_layer(name="Layer 2", x_axis_id=x2_id, y_axis_id=y2_id)
    layer2_id = layer2["result"]["layerId"]
    x2_field = s3.add_field(name="x2", values=[0, 1, 2], unit="ms", role="x")["fieldId"]
    y2_field = s3.add_field(name="y2", values=[10, 20, 30], unit="mV", role="y")["fieldId"]
    c4 = s3.add_curve(x2_field, y2_field, layer_id=layer2_id, name="Second layer curve")
    c4_id = c4["result"]["curveId"]
    s3.update_axis(x2_id, min=-5, max=25)
    s3.update_axis(y2_id, min=0, max=50)
    s3.update_curve(c4_id, style={"color": "#7B5EA7", "lineStyle": "dot", "symbol": "diamond"},
                    legend={"label": "Layer2 Series"})
    layer2_axis_x_before = copy.deepcopy(s3.get_axis(x2_id)["axis"])
    layer2_axis_y_before = copy.deepcopy(s3.get_axis(y2_id)["axis"])
    layer2_curve_before = copy.deepcopy(s3.get_curve(c4_id)["curve"])
    layer2_series_before = copy.deepcopy(s3.curve_series(c4_id))
    layer1_before = copy.deepcopy(s3.get_axis("x-axis-0001")["axis"])
    # edit layer1 only
    s3.update_axis("x-axis-0001", min=-2, max=4)
    s3.update_curve(c3, style={"color": "#CC0000", "symbol": "square"})
    layer1_axis_after = s3.get_axis("x-axis-0001")["axis"]
    layer1_curve_after = s3.get_curve(c3)["curve"]
    layer2_axes_unchanged = (
        s3.get_axis(x2_id)["axis"] == layer2_axis_x_before
        and s3.get_axis(y2_id)["axis"] == layer2_axis_y_before)
    layer2_curve_unchanged = s3.get_curve(c4_id)["curve"] == layer2_curve_before
    s3.update_layer(layer2_id, name="Secondary", visible=False, legendVisible=False)
    layer2_obj = next(l for l in s3.list_layers()["layers"] if l["layerId"] == layer2_id)
    und_layer = s3.undo()
    layer2_restored = next(l for l in s3.list_layers()["layers"]
                           if l["layerId"] == layer2_id)
    layer1_after_all = s3.get_curve(c3)["curve"]
    check("E02_03_multi_layer_multi_axis_basic_isolation_and_layer_properties",
          x2.get("ok") and y2.get("ok") and layer2.get("ok")
          and x2_id != "x-axis-0001" and y2_id != "y-axis-0001"
          and layer2_id == "layer-0002"
          and s3.summary()["axisCount"] == 4 and s3.summary()["layerCount"] == 2
          and s3.summary()["curveCount"] == 2
          and layer2_axes_unchanged and layer2_curve_unchanged
          and layer1_axis_after["min"] == -2.0 and layer1_axis_after["max"] == 4.0
          and layer1_axis_after != layer1_before
          and layer1_curve_after["style"]["color"] == "#CC0000"
          and layer2_obj["name"] == "Secondary"
          and layer2_obj["visible"] is False and layer2_obj["legendVisible"] is False
          and len(layer2_obj["curves"]) == 1
          and layer2_obj["curves"][0]["curveId"] == c4_id
          and layer2_obj["curves"][0]["xFieldId"] == x2_field
          and layer2_obj["curves"][0]["yFieldId"] == y2_field
          and und_layer.get("ok")
          and layer2_restored["name"] == "Layer 2"
          and layer2_restored["visible"] is True
          and layer2_restored["legendVisible"] is True
          and layer1_after_all["style"]["color"] == "#CC0000"
          and layer1_after_all["style"]["symbol"] == "square"
          and s3.curve_series(c4_id)["x"] == layer2_series_before["x"]
          and s3.curve_series(c4_id)["y"] == layer2_series_before["y"]
          and s3.list_fields()["fieldOrder"] == [fx3, fy3, fe3, x2_field, y2_field],
          {"axisOrder": s3.summary()["axisOrder"],
           "layerOrder": s3.summary()["layerOrder"],
           "curveOrder": s3.summary()["curveOrder"],
           "layer2AxisX": layer2_axis_x_before,
           "layer2AxisY": layer2_axis_y_before,
           "layer1AxisAfter": layer1_axis_after,
           "layer2Curve": layer2_curve_before,
           "layer2Updated": {"name": layer2_obj["name"], "visible": layer2_obj["visible"],
                             "legendVisible": layer2_obj["legendVisible"]},
           "layer2RestoredAfterUndo": {
               "name": layer2_restored["name"], "visible": layer2_restored["visible"],
               "legendVisible": layer2_restored["legendVisible"]},
           "layer2AxisIsolation": layer2_axes_unchanged,
           "layer2CurveIsolation": layer2_curve_unchanged,
           "layer1CurveAfterAll": layer1_after_all.get("style")})
    EXTRAS["e02"]["multiLayer"] = {
        "axisOrder": s3.summary()["axisOrder"],
        "layerOrder": s3.summary()["layerOrder"],
        "curveOrder": s3.summary()["curveOrder"],
        "layer2AxisX": layer2_axis_x_before, "layer2AxisY": layer2_axis_y_before,
        "layer1AxisAfter": layer1_axis_after,
        "layer2Curve": layer2_curve_before,
        "layer2Updated": {"name": layer2_obj["name"], "visible": layer2_obj["visible"]},
        "layer2Restored": {"name": layer2_restored["name"],
                           "visible": layer2_restored["visible"]},
    }


# =========================================================================
# E03: deterministic linear fit, isolation, weights/ranges/exclusions, snapshot
# =========================================================================
def run_e03(schema):
    session, fx, fy, fe, curve_id = base_session(session_id="plots-e03")
    raw_before = copy.deepcopy(session.list_fields()["fields"])
    fit = session.linear_fit(curve_id)
    fit_curve_id = fit.get("fitCurveId")
    fit_id = fit.get("fitId")
    records = fit.get("residuals") or []
    fit_record = session.get_fit(fit_id) if fit_id else {"ok": False}
    fit_curve = session.curve_series(fit_curve_id) if fit_curve_id else {"ok": False}
    check("E03_01_fixture_slope2_intercept1_residuals_zero_fit_record_and_fit_curve",
          fit.get("ok")
          and close(fit["values"]["slope"], 2.0)
          and close(fit["values"]["intercept"], 1.0)
          and close(fit["values"]["rSquared"], 1.0)
          and close(fit["values"]["sse"], 0.0)
          and fit["values"]["n"] == 3 and fit["values"]["df"] == 1
          and close(fit["values"]["xMean"], 1.0) and close(fit["values"]["yMean"], 3.0)
          and [pt["index"] for pt in records] == [0, 1, 2]
          and all(close(pt["residual"], 0.0) for pt in records)
          and [pt["fitted"] for pt in records] == [1.0, 3.0, 5.0]
          and fit.get("curveId") == curve_id
          and fit.get("fieldXId") == fx and fit.get("fieldYId") == fy
          and fit.get("fitCurveId") not in (None, curve_id)
          and fit.get("fitRecord", {}).get("pointsUsed") == [0, 1, 2]
          and fit.get("fitRecord", {}).get("exclusions") == []
          and fit.get("parameters", {}).get("weighted") is False
          and fit.get("parameters", {}).get("xRange") is None
          and fit.get("parameters", {}).get("inclusive") is True
          and str(fit.get("inputDigest", "")).startswith("sha256:")
          and len(fit.get("inputDigest", "")) == 71
          and fit.get("engine", {}).get("name") == "labarchive.workers.plots.linear_fit"
          and fit.get("engine", {}).get("version") == "1.0.0"
          and fit_record.get("ok") and fit_record["fit"]["values"] == fit["values"]
          and fit_record["fit"]["residuals"] == records
          and fit_record["fit"]["fieldXId"] == fx
          and fit_record["fit"]["fieldYId"] == fy
          and fit_record["fit"]["inputs"]["x"] == [0.0, 1.0, 2.0]
          and fit.get("documentVersion") == fit.get("plotVersion")
          and session.get_curve(fit_curve_id)["curve"]["kind"] == "fit"
          and session.get_curve(fit_curve_id)["curve"]["fitId"] == fit_id
          and session.get_curve(fit_curve_id)["curve"]["xFieldId"] == fx
          and session.get_curve(fit_curve_id)["curve"]["yFieldId"] == fy
          and fit_curve.get("ok") and fit_curve["kind"] == "fit"
          and fit_curve["x"] == [0.0, 2.0] and fit_curve["y"] == [1.0, 5.0]
          and close(fit_curve["slope"], 2.0) and close(fit_curve["intercept"], 1.0)
          and session.summary()["curveCount"] == 2
          and session.summary()["fitCurveCount"] == 1
          and session.summary()["fitCount"] == 1
          and session.list_fields()["fields"] == raw_before,
          {"fit": {k: fit.get(k) for k in
                   ("fitId", "fitCurveId", "curveId", "fieldXId", "fieldYId",
                    "values", "parameters", "inputDigest", "plotVersion",
                    "method", "methodLabel", "engine")},
           "residuals": records,
           "fitRecord": fit.get("fitRecord"),
           "fitCurve": {k: fit_curve.get(k) for k in
                        ("kind", "fitId", "x", "y", "slope", "intercept", "style")},
           "fieldsUnchanged": session.list_fields()["fields"] == raw_before})
    EXTRAS["e03"] = {
        "fixture": {"x": [0, 1, 2], "y": [1, 3, 5],
                    "values": fit.get("values"), "residuals": records,
                    "fit": {k: fit.get(k) for k in
                            ("fitId", "fitCurveId", "curveId", "fieldXId", "fieldYId",
                             "parameters", "inputDigest", "plotVersion", "method",
                             "methodLabel", "engine", "precision")},
                    "fitRecord": fit.get("fitRecord"),
                    "fitCurveSeries": {k: fit_curve.get(k) for k in
                                       ("kind", "x", "y", "slope", "intercept", "style")},
                    "rawFields": raw_before},
        "capabilities": None,
    }

    # Isolation: style edits do not refit or touch fit record/other layer ranges
    cnt = CountingFitEngine()
    s2, fx2, fy2, fe2, c2 = base_session(engine=cnt, session_id="plots-e03-isolation")
    x2 = s2.add_axis(kind="x", title="shared?", min=-5, max=5, tickMajor=1)
    y2 = s2.add_axis(kind="y", title="other Y", min=10, max=30, tickMajor=5)
    x2_id, y2_id = x2["result"]["axisId"], y2["result"]["axisId"]
    l2 = s2.add_layer(name="Other layer", x_axis_id=x2_id, y_axis_id=y2_id)
    l2_id = l2["result"]["layerId"]
    c2_id = s2.add_curve(fx2, fy2, fe2, layer_id=l2_id, name="Other curve")["result"]["curveId"]
    s2.update_curve(c2_id, style={"color": "#7B5EA7"}, legend={"label": "Other"})
    f2 = s2.linear_fit(c2)
    fit2_id, fit_curve2_id = f2["fitId"], f2["fitCurveId"]
    fit2_record_before = copy.deepcopy(s2.get_fit(fit2_id)["fit"])
    layer2_layers_before = copy.deepcopy(s2.list_layers()["layers"])
    layer2_axes_before = copy.deepcopy(
        [a for a in s2.list_axes()["axes"] if a["axisId"] in (x2_id, y2_id)])
    raw2_before = copy.deepcopy(s2.list_fields()["fields"])
    calls_after_fit = cnt.calls
    style1 = s2.update_curve(fit_curve2_id,
                             style={"color": "#00AA00", "lineStyle": "dot", "lineWidth": 3.0},
                             legend={"label": "Linear fit styled"})
    style2 = s2.update_curve(c2, style={"color": "#CC0000", "symbol": "diamond"},
                             name="Data styled")
    axis1 = s2.update_axis("x-axis-0001", min=-1.0, max=3.0)
    fit2_record_after = copy.deepcopy(s2.get_fit(fit2_id)["fit"])
    fit_curve_after = s2.curve_series(fit_curve2_id)
    other_layer_unchanged = (
        [a for a in s2.list_axes()["axes"] if a["axisId"] in (x2_id, y2_id)]
        == layer2_axes_before
        and [l for l in s2.list_layers()["layers"] if l["layerId"] == l2_id]
        == [l for l in layer2_layers_before if l["layerId"] == l2_id])
    und_axis = s2.undo()
    fit_style_after_axis_undo = s2.get_curve(fit_curve2_id)["curve"]["style"]
    und_data = s2.undo()
    fit_style_after_data_undo = s2.get_curve(fit_curve2_id)["curve"]["style"]
    und_fit = s2.undo()
    fit_style_after_fit_undo = s2.get_curve(fit_curve2_id)["curve"]["style"]
    fit_series_style_after_fit_undo = s2.curve_series(fit_curve2_id)["style"]["color"]
    fit2_record_after_undo = copy.deepcopy(s2.get_fit(fit2_id)["fit"])
    red_fit = s2.redo()
    red_data = s2.redo()
    red_axis = s2.redo()
    check("E03_02_style_axis_edits_do_not_refit_or_change_fit_record_and_other_layer",
          style1.get("ok") and style2.get("ok") and axis1.get("ok")
          and cnt.calls == calls_after_fit == 1
          and f2.get("ok") and f2["values"]["slope"] == 2.0
          and fit2_record_after == fit2_record_before
          and fit2_record_after_undo == fit2_record_before
          and fit_curve_after["style"]["color"] == "#00AA00"
          and fit_curve_after["legend"]["label"] == "Linear fit styled"
          and fit_curve_after["x"] == [0.0, 2.0]
          and fit_curve_after["y"] == [1.0, 5.0]
          and s2.get_curve(c2)["curve"]["name"] == "Data styled"
          and s2.get_curve(c2)["curve"]["style"]["color"] == "#CC0000"
          and other_layer_unchanged
          and s2.list_fields()["fields"] == raw2_before
          and s2.get_fit(fit2_id)["fit"]["plotVersion"] == f2["plotVersion"]
          and und_axis.get("ok") and und_data.get("ok") and und_fit.get("ok")
          and fit_style_after_axis_undo["color"] == "#00AA00"
          and fit_style_after_data_undo["color"] == "#00AA00"
          and fit_style_after_fit_undo["color"] == "#D9534F"
          and fit_series_style_after_fit_undo == "#D9534F"
          and red_fit.get("ok") and red_data.get("ok") and red_axis.get("ok")
          and s2.get_curve(fit_curve2_id)["curve"]["style"]["color"] == "#00AA00"
          and s2.get_curve(c2)["curve"]["style"]["color"] == "#CC0000"
          and s2.get_axis("x-axis-0001")["axis"]["min"] == -1.0
          and s2.get_axis("x-axis-0001")["axis"]["max"] == 3.0
          and s2.summary()["fitCount"] == 1,
          {"engineCalls": cnt.calls, "styleEditOk": style1.get("ok"),
           "fitRecordBefore": fit2_record_before["values"],
           "fitRecordAfter": fit2_record_after["values"],
           "fitCurveStyled": {k: fit_curve_after.get(k) for k in
                              ("style", "legend", "x", "y", "slope", "intercept")},
           "otherLayerUnchanged": other_layer_unchanged,
           "layer1AxisAfter": s2.get_axis("x-axis-0001")["axis"],
           "otherAxes": [a for a in s2.list_axes()["axes"]
                         if a["axisId"] in (x2_id, y2_id)],
           "undoSequenceStyles": [fit_style_after_axis_undo, fit_style_after_data_undo,
                                  fit_style_after_fit_undo],
           "redoStyle": s2.get_curve(fit_curve2_id)["curve"]["style"]})
    EXTRAS["e03"]["isolation"] = {
        "engineCalls": cnt.calls, "fitRecord": fit2_record_before,
        "fitCurveAfter": {k: fit_curve_after.get(k) for k in
                          ("style", "legend", "x", "y", "slope", "intercept")},
        "otherLayerUnchanged": other_layer_unchanged,
        "layer1AxisAfter": s2.get_axis("x-axis-0001")["axis"],
        "otherAxes": [a for a in s2.list_axes()["axes"] if a["axisId"] in (x2_id, y2_id)],
        "undoSequenceStyles": [fit_style_after_axis_undo, fit_style_after_data_undo,
                               fit_style_after_fit_undo],
    }

    # Weighted noisy fit hand-check: y=[1,2,4], weights [1,1,4]
    ws = PlotSession(session_id="plots-e03-weighted", fit_engine=LinearFitEngine())
    wx = ws.add_field(name="x", values=[0, 1, 2], role="x")["fieldId"]
    wy = ws.add_field(name="y", values=[1, 2, 4], role="y")["fieldId"]
    wc = ws.add_curve(wx, wy, name="noisy line")["result"]["curveId"]
    unweighted = ws.linear_fit(wc, label="unweighted")
    weighted = ws.linear_fit(wc, weights=[1, 1, 4], label="weighted")
    wres = weighted.get("residuals") or []
    ures = unweighted.get("residuals") or []
    exp_fitted = [17.0 / 21.0, 50.0 / 21.0, 83.0 / 21.0]
    exp_res = [4.0 / 21.0, -8.0 / 21.0, 1.0 / 21.0]
    check("E03_03_weighted_unweighted_noisy_fit_hand_checked_tolerance",
          unweighted.get("ok") and weighted.get("ok")
          and close(unweighted["values"]["slope"], 1.5)
          and close(unweighted["values"]["intercept"], 5.0 / 6.0)
          and close(unweighted["values"]["sse"], 1.0 / 6.0)
          and [round(v, 12) for v in [p["residual"] for p in ures]]
          == [round(v, 12) for v in [1.0 / 6.0, -1.0 / 3.0, 1.0 / 6.0]]
          and close(weighted["values"]["slope"], 11.0 / 7.0)
          and close(weighted["values"]["intercept"], 17.0 / 21.0)
          and close(weighted["values"]["sse"], 4.0 / 21.0)
          and all(close(wres[i]["fitted"], exp_fitted[i]) for i in range(3))
          and all(close(wres[i]["residual"], exp_res[i]) for i in range(3))
          and [wres[i]["weight"] for i in range(3)] == [1.0, 1.0, 4.0]
          and close(sum(p["weightedSquaredResidual"] for p in wres), 4.0 / 21.0)
          and weighted["parameters"]["weighted"] is True
          and unweighted["parameters"]["weighted"] is False
          and weighted["inputs"]["weights"] == [1, 1, 4]
          and weighted["fitId"] != unweighted["fitId"],
          {"unweighted": {"values": unweighted.get("values"),
                          "residuals": unweighted.get("residuals")},
           "weighted": {"values": weighted.get("values"),
                        "residuals": weighted.get("residuals"),
                        "parameters": weighted.get("parameters"),
                        "expectedSlope": 11.0 / 7.0,
                        "expectedIntercept": 17.0 / 21.0,
                        "expectedSse": 4.0 / 21.0}})
    EXTRAS["e03"]["weighted"] = {
        "unweighted": {k: unweighted.get(k) for k in
                       ("values", "parameters", "residuals", "inputDigest")},
        "weighted": {k: weighted.get(k) for k in
                     ("values", "parameters", "residuals", "inputDigest", "fitRecord")}
    }

    # Range + weight + missing exclusions and residual table
    ex = PlotSession(session_id="plots-e03-exclusions", fit_engine=LinearFitEngine())
    ex_x = ex.add_field(name="x", values=[0, 1, 2, 3, 4], role="x")["fieldId"]
    ex_y = ex.add_field(name="y", values=[1, 3, 5, 7, 100], role="y")["fieldId"]
    ex_c = ex.add_curve(ex_x, ex_y)["result"]["curveId"]
    ex_fit = ex.linear_fit(ex_c, weights=[1, 1, 0, 1, 1],
                           x_range={"min": 0, "max": 3})
    ex_res = ex_fit.get("residuals") or []
    ex_excl = ex_fit.get("exclusions") or []
    mx = ex.add_field(name="mx", values=[0, 1, None, 3, 4], role="x")["fieldId"]
    my = ex.add_field(name="my", values=[1, 3, 5, 7, 9], role="y")["fieldId"]
    mc = ex.add_curve(mx, my)["result"]["curveId"]
    missing_fit = ex.linear_fit(mc)
    missing_res = missing_fit.get("residuals") or []
    missing_excl = missing_fit.get("exclusions") or []
    check("E03_04_weights_range_missing_value_exclusions_and_residual_table",
          ex_fit.get("ok") and close(ex_fit["values"]["slope"], 2.0)
          and close(ex_fit["values"]["intercept"], 1.0)
          and ex_fit["values"]["n"] == 3
          and ex_fit["fitRecord"]["pointsUsed"] == [0, 1, 3]
          and [p["index"] for p in ex_res] == [0, 1, 3]
          and all(close(p["residual"], 0.0) for p in ex_res)
          and [(e["index"], e["reason"]) for e in ex_excl]
          == [(2, "invalid_weight"), (4, "out_of_range")]
          and ex_fit["parameters"]["weighted"] is True
          and ex_fit["parameters"]["xRange"] == {"min": 0.0, "max": 3.0}
          and ex_fit["parameters"]["inclusive"] is True
          and ex_fit["inputRange"]["xRange"] == {"min": 0.0, "max": 3.0}
          and len(ex_fit["fitRecord"]["exclusions"]) == 2
          and missing_fit.get("ok") and close(missing_fit["values"]["slope"], 2.0)
          and close(missing_fit["values"]["intercept"], 1.0)
          and missing_fit["values"]["n"] == 4
          and missing_fit["fitRecord"]["pointsUsed"] == [0, 1, 3, 4]
          and [(e["index"], e["reason"]) for e in missing_excl]
          == [(2, "missing_value")]
          and [p["index"] for p in missing_res] == [0, 1, 3, 4]
          and all(close(p["residual"], 0.0) for p in missing_res),
          {"rangeWeighted": {k: ex_fit.get(k) for k in
                             ("values", "parameters", "inputRange", "residuals",
                              "exclusions", "inputDigest")},
           "missingValue": {k: missing_fit.get(k) for k in
                            ("values", "parameters", "residuals", "exclusions",
                             "inputDigest")}})
    EXTRAS["e03"]["controls"] = {
        "rangeWeighted": {k: ex_fit.get(k) for k in
                          ("values", "parameters", "inputRange", "residuals",
                           "exclusions", "inputDigest", "fitRecord")},
        "missingValue": {k: missing_fit.get(k) for k in
                         ("values", "parameters", "residuals", "exclusions",
                          "inputDigest", "fitRecord")},
    }

    # Error boundaries / no partial fits
    no_eng = PlotSession(session_id="plots-e03-no-engine")
    nx = no_eng.add_field(name="x", values=[0, 1, 2], role="x")["fieldId"]
    ny = no_eng.add_field(name="y", values=[1, 3, 5], role="y")["fieldId"]
    nc = no_eng.add_curve(nx, ny)["result"]["curveId"]
    e_no_engine = no_eng.linear_fit(nc)
    err_s = PlotSession(session_id="plots-e03-errors", fit_engine=LinearFitEngine())
    exf = err_s.add_field(name="x", values=[0, 1, 2], role="x")["fieldId"]
    eyf = err_s.add_field(name="y", values=[1, 3, 5], role="y")["fieldId"]
    ec = err_s.add_curve(exf, eyf)["result"]["curveId"]
    ok_first = err_s.linear_fit(ec, fit_id="fit-9000")
    fit_curve_id = ok_first.get("fitCurveId")
    fit_count_before_errors = err_s.summary()["fitCount"]
    e_unknown = err_s.linear_fit("curve-missing")
    e_fit_curve = err_s.linear_fit(fit_curve_id)
    e_bad_range = err_s.linear_fit(ec, x_range={"min": 3, "max": 1})
    e_insufficient = err_s.linear_fit(ec, x_range={"min": 0, "max": 0})
    e_dup_fit = err_s.linear_fit(ec, fit_id="fit-9000")
    e_len = err_s.linear_fit(ec, weights=[1, 2])
    zs = PlotSession(session_id="plots-e03-zero", fit_engine=LinearFitEngine())
    zx = zs.add_field(name="x", values=[1, 1, 1], role="x")["fieldId"]
    zy = zs.add_field(name="y", values=[1, 2, 3], role="y")["fieldId"]
    zc = zs.add_curve(zx, zy)["result"]["curveId"]
    e_zero = zs.linear_fit(zc)
    errs = [e_no_engine, e_unknown, e_fit_curve, e_bad_range, e_insufficient,
            e_dup_fit, e_len, e_zero]
    schema_valid = all(vdef(schema, "ErrorResponse", env) == [] for env in errs)
    reasons = [(env["error"]["code"], env["error"]["reason"]) for env in errs]
    check("E03_05_fit_errors_pact_schema_no_partial_records_or_curve_mutation",
          all(env.get("ok") is False for env in errs) and schema_valid
          and reasons == [
              ("invalid_request", "no_fit_engine"),
              ("not_found", "curve_not_found"),
              ("invalid_request", "fit_requires_data_curve"),
              ("validation_failed", "invalid_range"),
              ("validation_failed", "insufficient_points"),
              ("validation_failed", "duplicate_fit_id"),
              ("validation_failed", "length_mismatch"),
              ("validation_failed", "zero_x_variance")]
          and err_s.summary()["fitCount"] == fit_count_before_errors == 1
          and zs.summary()["fitCount"] == 0 and zs.summary()["fitCurveCount"] == 0
          and no_eng.summary()["fitCount"] == 0
          and ok_first.get("fitId") == "fit-9000"
          and err_s.get_curve(ec)["curve"]["kind"] == "data"
          and err_s.list_axes()["axes"] == PlotSession().list_axes()["axes"],
          {"reasons": reasons, "schemaValid": schema_valid,
           "errorSessionFitCount": err_s.summary()["fitCount"],
           "zeroVarianceFitCount": zs.summary()["fitCount"],
           "zeroVarianceCurves": zs.summary()["curveCount"],
           "noEngineFitCount": no_eng.summary()["fitCount"]})
    EXTRAS["e03"]["errors"] = {"reasons": reasons, "schemaValid": schema_valid,
                               "errorSessionSummary": err_s.summary(),
                               "zeroVarianceSummary": zs.summary()}

    # Snapshot / reopen with fits, fit curve style, multi-layer/axis
    snap_s, sfx, sfy, sfe, sc = base_session(session_id="plots-e03-snap")
    sfit = snap_s.linear_fit(sc, weights=[1, 2, 1], x_range={"min": 0, "max": 2})
    sfit_curve = sfit["fitCurveId"]
    snap_s.update_curve(sfit_curve, style={"color": "#123456", "lineStyle": "dashdot"},
                        legend={"visible": True, "label": "Chosen fit"})
    snap_s.update_axis("x-axis-0001", min=-2, max=4, unit="s", title="X snap")
    snap = copy.deepcopy(snap_s.to_snapshot())
    new_engine = CountingFitEngine()
    reopened = PlotSession.from_snapshot(copy.deepcopy(snap), fit_engine=new_engine,
                                         session_id="plots-e03-reopen")
    reopened_snap = reopened.to_snapshot()
    s_norm = copy.deepcopy(snap)
    r_norm = copy.deepcopy(reopened_snap)
    s_norm.pop("sessionId", None)
    r_norm.pop("sessionId", None)
    fit_before = copy.deepcopy(snap_s.get_fit(sfit["fitId"])["fit"])
    fit_after = reopened.get_fit(sfit["fitId"])["fit"]
    fit_curve_after = reopened.curve_series(sfit_curve)
    old_version = reopened.document_version
    reopened_undo_depth_initial = reopened.summary()["undoDepth"]
    reopened_axis_before_edit = copy.deepcopy(reopened.get_axis("x-axis-0001")["axis"])
    edit_after = reopened.update_axis("x-axis-0001", min=-3, max=5)
    next_fit = reopened.linear_fit(sc, fit_id=None)
    check("E03_06_snapshot_reopen_preserves_fit_records_curves_and_counters",
          r_norm == s_norm
          and fit_after == fit_before
          and fit_after["method"] == "linear_least_squares"
          and fit_after["residuals"] == sfit["residuals"]
          and fit_after["parameters"] == sfit["parameters"]
          and fit_curve_after["style"]["color"] == "#123456"
          and fit_curve_after["legend"]["label"] == "Chosen fit"
          and fit_curve_after["x"] == [0.0, 2.0]
          and reopened_axis_before_edit["min"] == -2.0
          and reopened_axis_before_edit["max"] == 4.0
          and reopened.list_fields()["fieldOrder"] == [sfx, sfy, sfe]
          and reopened_undo_depth_initial == 0
          and edit_after.get("ok")
          and reopened.document_version != old_version
          and int(reopened.document_version[1:]) > int(old_version[1:])
          and next_fit.get("ok") and next_fit["fitId"] == "fit-0002"
          and new_engine.calls == 1
          and next_fit["fitCurveId"] == "fit-curve-0003",
          {"snapshotReopenEqual": r_norm == s_norm,
           "fitRecordEqual": fit_after == fit_before,
           "fitCurveAfter": {k: fit_curve_after.get(k) for k in
                             ("style", "legend", "x", "y", "slope", "intercept")},
           "documentVersion": [old_version, reopened.document_version],
           "nextFitId": next_fit.get("fitId"),
           "nextFitCurveId": next_fit.get("fitCurveId"),
           "engineCallsAfterReopen": new_engine.calls,
           "reopenSummary": reopened.summary()})
    EXTRAS["e03"]["snapshot"] = {
        "snapshotReopenEqual": r_norm == s_norm,
        "fitRecord": fit_after,
        "fitCurveAfter": {k: fit_curve_after.get(k) for k in
                          ("style", "legend", "x", "y", "slope", "intercept")},
        "oldVersion": old_version, "newVersion": reopened.document_version,
        "nextFitId": next_fit.get("fitId"),
        "nextFitCurveId": next_fit.get("fitCurveId"),
        "engineCalls": new_engine.calls,
    }


# =========================================================================
# P: worker port direct checks
# =========================================================================
def run_worker(schema):
    engine = LinearFitEngine()
    inp = {"schema": "plots.fit-input.v1", "curveId": "curve-0001",
           "fieldX": "field-0001", "fieldY": "field-0002",
           "x": [0, 1, 2], "y": [1, 3, 5], "weights": None, "xRange": None}
    req = {"contractVersion": "1.0.0", "sessionId": "plots-worker",
           "requestId": "req-1", "runId": "run-1",
           "method": "linear_least_squares",
           "params": {"weighted": False, "xRange": None}, "input": inp}
    expected_digest = "sha256:" + sha256_hex(canonical_json(inp))
    res = engine.fit(req)
    bad_ver = engine.fit(dict(req, contractVersion="2.0.0"))
    bad_method = engine.fit(dict(req, method="polynomial_fit"))
    bad_input = engine.fit(dict(req, input={"schema": "wrong"}))
    bad_schema = [vdef(schema, "ErrorResponse", env) for env in (bad_ver, bad_method, bad_input)]
    check("P01_linear_fit_engine_port_request_digest_outputs_and_errors",
          res.get("ok") and res.get("status") == "succeeded"
          and res.get("method") == "linear_least_squares"
          and res.get("methodLabel") == "ordinary linear least squares"
          and res.get("inputDigest") == expected_digest
          and res.get("inputVersions") == {"input": expected_digest}
          and res.get("engine", {}).get("name") == "labarchive.workers.plots.linear_fit"
          and res.get("engine", {}).get("version") == "1.0.0"
          and close(res["values"]["slope"], 2.0)
          and close(res["values"]["intercept"], 1.0)
          and len(res.get("outputs") or []) == 6
          and res.get("fitRecord", {}).get("fieldX") == "field-0001"
          and res.get("fitRecord", {}).get("fieldY") == "field-0002"
          and len(res.get("residuals") or []) == 3
          and res.get("exclusions") == []
          and bad_ver.get("ok") is False
          and bad_ver["error"]["code"] == "unsupported_version"
          and bad_method["error"]["code"] == "unsupported_operation"
          and bad_method["error"]["reason"] == "unsupported_method"
          and bad_input["error"]["code"] == "invalid_request"
          and bad_input["error"]["reason"] == "invalid_input_snapshot"
          and bad_schema == [[], [], []]
          and engine.call_count == 1 and engine.run_counter == 1,
          {"values": res.get("values"), "inputDigest": res.get("inputDigest"),
           "expectedDigest": expected_digest,
           "engine": res.get("engine"), "paramsDigest": res.get("paramsDigest"),
           "errors": [(e["error"]["code"], e["error"]["reason"])
                      for e in (bad_ver, bad_method, bad_input)],
           "schemaValid": bad_schema == [[], [], []],
           "callCount": engine.call_count})
    EXTRAS.setdefault("e03", {})["workerPort"] = {
        "values": res.get("values"), "engine": res.get("engine"),
        "inputDigest": res.get("inputDigest"), "paramsDigest": res.get("paramsDigest"),
        "residuals": res.get("residuals"), "fitRecord": res.get("fitRecord"),
        "errorCodes": [e["error"]["code"] for e in (bad_ver, bad_method, bad_input)],
        "schemaValid": bad_schema == [[], [], []],
    }


# =========================================================================
# C: capabilities / external unverified
# =========================================================================
def run_capabilities():
    diff = capability_diff()
    by_id = {c["id"]: c for c in diff["capabilities"]}
    probe = capability_diff()
    probe["capabilities"][0]["status"] = "MUTATED"
    diff2 = capability_diff()
    check_args = (
        "C01_capability_diff_roles_declared_and_counts",
        diff["profile"]["profileId"] == PROFILE_ID
        and diff["profile"]["referenceKind"] == "internal-reference-profile"
        and set(diff["roles"].keys()) == {"x", "y", "error", "ignore"}
        and list(ROLES) == ["x", "y", "error", "ignore"]
        and diff["summary"] == {"supported": 3, "limited_degradation": 1,
                                "unsupported": 4, "unverified_external": 1}
        and diff["total"] == 9 == len(CAPABILITIES)
        and by_id["E01_column_roles"]["status"] == "supported"
        and by_id["E02_layer_axis_editing"]["status"] == "supported"
        and by_id["E03_linear_least_squares_fit"]["status"] == "supported"
        and by_id["E06_fit_controls_weighted_range_residuals"]["status"] == "limited_degradation"
        and all(by_id[k]["status"] == "unsupported"
                for k in ("E04_multiplot_overlay_shared_axis_sync",
                          "E05_matrix_heatmap_contour", "E07_templates_batch_graphs",
                          "E08_3d_surface_and_native_origin_exchange"))
        and by_id["origin_desktop_native_opj_opju_exchange"]["status"] == "unverified_external"
        and all(item.get("note") and "publicApi" in item for item in diff["capabilities"])
        and diff2["capabilities"][0]["status"] == "supported",
        {"profile": diff["profile"], "roles": diff["roles"],
         "summary": diff["summary"], "total": diff["total"],
         "statuses": {c["id"]: c["status"] for c in diff["capabilities"]},
         "mutationIsolated": diff2["capabilities"][0]["status"] == "supported"})
    check(*check_args)
    ext = unverified_external_report()
    check("C02_external_unverified_report_origin_no_launch_native_unverified",
          ext.get("verified") is False
          and ext.get("profileId") == PROFILE_ID
          and "Origin" in ext.get("policy", "")
          and "no download/install" in ext.get("policy", "")
          and "no user Origin" in ext.get("policy", "")
          and "not installed/downloaded/launched" in ext.get("softwareStatement", "")
          and ext.get("nativeFormats") == [".opj", ".opju"]
          and all(v is False for v in ext.get("features", {}).values())
          and "Origin" in ext.get("requiredForVerification", ""),
          {"report": copy.deepcopy(ext)})
    EXTRAS["capabilities"] = {
        "capabilityDiff": diff,
        "externalReport": copy.deepcopy(ext),
        "workerPort": EXTRAS.get("e03", {}).get("workerPort"),
    }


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
    run_e01(schema)
    run_e02(schema)
    run_e03(schema)
    run_worker(schema)
    run_capabilities()
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MOD-E", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "headless Origin-style plots: E01 roles/stable field mapping, E02 axis/layer/curve editing isolation, E03 deterministic linear fit + weighted/range/exclusions/residual table; no GUI/Origin/native OPJ",
        "results": RESULTS,
    }
    (out_dir / "02-plots-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scenario_map = {
        "03-e01-column-roles.json": {
            "task": "MOD-E", "scenario": "E01 column roles X/Y/error, MOD-A worksheet wrapper, stable field IDs and reorder mapping",
            "result": EXTRAS.get("e01", {}),
        },
        "04-e02-layer-axis-editing.json": {
            "task": "MOD-E", "scenario": "E02 axis range/ticks/unit edit, curve style/legend edit independent undo, multi-layer/multi-axis basic isolation",
            "result": EXTRAS.get("e02", {}),
        },
        "05-e03-linear-fit.json": {
            "task": "MOD-E", "scenario": "E03 deterministic linear fit (x=0,1,2 y=1,3,5 -> slope 2 intercept 1 residual 0), style isolation, weighted/range/missing exclusions residual table, errors and snapshot reopen",
            "result": EXTRAS.get("e03", {}),
        },
        "06-capabilities-fit-controls.json": {
            "task": "MOD-E", "scenario": "capability diff (Origin-style internal profile, roles, E01-E03/E06/E04-E08/native external) and linear fit worker port details",
            "result": EXTRAS.get("capabilities", {}),
        },
        "07-external-unverified.json": {
            "task": "MOD-E", "scenario": "Origin desktop/native OPJ/OPJU/GUI external unverified report",
            "result": EXTRAS.get("capabilities", {}).get("externalReport", {}),
        },
    }
    for name, obj in scenario_map.items():
        (out_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print("SUMMARY MOD-E pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
