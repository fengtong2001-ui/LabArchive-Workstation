#!/usr/bin/env python3
"""EXT-C04 Prism grouped/XY/replicate-subcolumn test suite (stdlib + public editor APIs).

Covers C04 internal headless extension:
- B: constants, frozen contracts, prestate/guard boundary, static imports/forbidden tokens
- G: Grouped table creation, replicate subcolumns, cell states, errors
- X: XY table creation, X->Y mapping, empty-X semantics, states/errors
- R: stable mappings reconstruct cells, mapping stable under edits/undo/redo
- P: paired mapping alignment, misalignment rejection without stats engine call/partial state
- C: snapshots/reopen/undo/redo and legacy ColumnTable snapshot compatibility
- U: Unicode/Chinese names, row/value boundaries
- A: C04 capability profile and external-unverified report
- B05: every recorded error response validates as PACT 1.0.0 ErrorResponse

Run from repository root:
  python3 tests/ext_c04/run_tests.py --workdir <fresh empty dir> --out-dir <fresh empty dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import platform
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from editors.prism import (  # noqa: E402
    CONTRACT_VERSION, ColumnTable, GroupedTable, LayoutError, PrismSession,
    XYTable, c04_capability_report, c04_profile_info,
    c04_unverified_external_report, layout_public_for_table, table_from_snapshot,
)
from schema_validator import validate as validate_schema  # noqa: E402
from workers.stats import StatsEngine  # noqa: E402

RESULTS = []
EXTRAS = {}
ALL_ERRORS = []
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


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>").replace(str(OUT_DIR), "<OUT>")
    if len(text) > 2500:
        text = text[:2500] + "..."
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


def expect_error(tag, resp, code, reason, issue_code=None):
    record_error(tag, resp)
    err = (resp or {}).get("error", {}) if isinstance(resp, dict) else {}
    ok = (isinstance(resp, dict) and resp.get("ok") is False
          and resp.get("contractVersion") == "1.0.0"
          and err.get("code") == code and err.get("reason") == reason)
    if issue_code is not None:
        issues = (err.get("details") or {}).get("issues") or []
        codes = [i.get("code") for i in issues if isinstance(i, dict)]
        ok = ok and issue_code in codes
    return ok


def json_safe(obj):
    return json.loads(json.dumps(obj, ensure_ascii=False))


class SpyStatsEngine:
    def __init__(self):
        self.inner = StatsEngine()
        self.calls = []

    def analyze(self, request):
        self.calls.append(copy.deepcopy(request))
        return self.inner.analyze(request)


def make_grouped(session_id="c04-grouped", stats_engine=None, table_id="table-c04-g"):
    engine = stats_engine or SpyStatsEngine()
    s = PrismSession(session_id, stats_engine=engine)
    res = s.create_table(
        "grouped", name="Grouped C04", table_id=table_id,
        groups=[
            {"name": "Control", "subcolumns": [{"name": "Rep 1"}, {"name": "Rep 2"}]},
            {"name": "Treated", "subcolumns": [{"name": "Rep 1"}, {"name": "Rep 2"}]},
        ])
    return s, engine, res


def make_xy(session_id="c04-xy", stats_engine=None, table_id="table-c04-x"):
    engine = stats_engine or SpyStatsEngine()
    s = PrismSession(session_id, stats_engine=engine)
    res = s.create_table(
        "xy", name="XY C04", table_id=table_id,
        x_column={"name": "Time", "valueType": "number"},
        y_columns=[{"name": "Signal 1"}, {"name": "Signal 2"}])
    return s, engine, res


def run_boundary(schema):
    global PRESTATE
    PRIMARY_CALLS = []

    def patched_check(cid, ok, detail=""):
        PRIMARY_CALLS.append(cid)
        return check(cid, ok, detail)

    # B01 / B02 contracts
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
    patched_check("B01_contract_version", CONTRACT_VERSION == "1.0.0", CONTRACT_VERSION)
    patched_check("B02_frozen_contracts_56_unchanged",
                  len(expected) == 56 and not diffs,
                  {"compared": len(expected), "diffs": diffs})

    # B03 prestate / allowed scope / guard sync / references / catalog
    pre = json.loads((ROOT / "docs/workstation/evidence/EXT-C04/EXT-C04-build-01/00-pre-state.json")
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
    # EXT-A06 authorized scope: grid 3 existing files changed by EXT-A06; A06 guard sync
    # verifies they actually differ while every other EXT-C04 prestate protected file stays identical.
    ext_a06_scope = {
        "editors/grid/README.md", "editors/grid/editor.py", "editors/grid/workbook.py",
    }
    # EXT-F04 authorized existing document scope = this prestate intersection;
    # these files must actually change and all other protected files stay identical.
    ext_f04_scope = {
        "editors/document/README.md",
        "editors/document/session.py",
    }
    ext_f04_changed = []
    protected_diffs = []
    ext_a06_changed = []
    for rel, h in pre.get("protectedTreeHashes", {}).items():
        fp = ROOT / rel
        differs = not fp.exists() or sha_file(fp) != h
        if rel in ext_a06_scope:
            if differs:
                ext_a06_changed.append(rel)
            continue
        if rel in ext_f04_scope:
            if differs:
                ext_f04_changed.append(rel)
            continue
        if differs:
            protected_diffs.append(rel)
    allowed = pre.get("allowedScopeOriginalHashes", {})
    allowed_changed = sorted(rel for rel, h in allowed.items()
                             if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    guard_orig = pre.get("authorizedRegressionGuardOriginalHashes", {})
    guard_changed = sorted(rel for rel, h in guard_orig.items()
                           if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    catalog_now = sha_file(ROOT / "docs/workstation/catalog.tsv")
    pre_contracts = pre.get("contractsFrozenCheck", {})
    pre_ok = (pre.get("protectedTreeFileCount") == len(pre.get("protectedTreeHashes", {}))
              and pre.get("protectedTreeFileCount") == 1454 and not protected_diffs
              and sorted(ext_a06_changed) == sorted(ext_a06_scope)
              and sorted(ext_f04_changed) == sorted(ext_f04_scope)
              and set(allowed) == {"editors/prism/__init__.py", "editors/prism/README.md",
                                   "editors/prism/session.py"}
              and allowed_changed == sorted(allowed)
              and set(guard_orig) == set(GUARD_FILES)
              and guard_changed == sorted(GUARD_FILES)
              and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
              and pre_contracts.get("compared") == 56 and pre_contracts.get("diff") == []
              and pre.get("catalogInfo", {}).get("rows") == 104
              and pre.get("catalogInfo", {}).get("sha256") == catalog_now
              and (pre.get("gapCard") or {}).get("cardId") == "GAP-EXT-prism-C04-macos-arm64")
    patched_check("B03_prestate_protected_files_allowed_scope_guards_boundary", pre_ok,
                  {"protectedCount": len(pre.get("protectedTreeHashes", {})),
                   "protectedDiffs": protected_diffs[:10],
                   "allowedScope": sorted(allowed),
                   "allowedScopeChanged": allowed_changed,
                   "guardCount": len(guard_orig), "guardChangedCount": len(guard_changed),
                   "authorizedExtA06Scope": sorted(ext_a06_scope),
                   "authorizedExtA06Changed": sorted(ext_a06_changed),
                   "authorizedExtF04Scope": sorted(ext_f04_scope),
                   "authorizedExtF04Changed": sorted(ext_f04_changed),
                   "referenceDiffs": ref_diffs,
                   "contractsDiff": pre_contracts.get("diff"),
                   "catalogSha": catalog_now})

    # B04 static implementation/wrapper boundary
    allowed_std = {"__future__", "copy", "hashlib", "json", "math", "re"}
    forbidden_first = {"workers", "core", "shell", "hosts", "adapters"}
    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "openpyxl", "scipy",
                        "numpy", "tkinter", "PyQt", "PySide"]
    bad_imports = []
    bad_tokens = []
    fs_imports = []
    prism_files = sorted((ROOT / "editors/prism").glob("*.py"))
    for fp in prism_files:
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
    wrapper = ROOT / "tests/ext_c04/run_tests.py"
    wrapper_imports = []
    if wrapper.is_file():
        tree = ast.parse(wrapper.read_text(encoding="utf-8"), filename=str(wrapper))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                wrapper_imports.extend(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                wrapper_imports.append((node.module or "").split(".")[0])
    wrapper_text = wrapper.read_text(encoding="utf-8") if wrapper.is_file() else ""
    wrapper_ok = (wrapper.is_file()
                  and set(wrapper_imports).issubset(
                      {"__future__", "os", "subprocess", "sys", "pathlib"})
                  and "run_ext_c04_tests.py" in wrapper_text
                  and "ext_c04" in wrapper_text)
    b04_ok = (len(prism_files) >= 6 and not bad_imports and not bad_tokens
              and not fs_imports and wrapper_ok
              and (ROOT / "editors/prism/README.md").is_file())
    patched_check("B04_static_stdlib_only_no_forbidden_tokens_thin_wrapper", b04_ok,
                  {"prismFiles": [p.name for p in prism_files],
                   "badImports": bad_imports, "badTokens": bad_tokens,
                   "fsImports": fs_imports, "wrapperImports": wrapper_imports,
                   "wrapperOk": wrapper_ok})
    EXTRAS["boundary"] = {
        "task": "EXT-C04",
        "prestateProtectedCount": len(pre.get("protectedTreeHashes", {})),
        "protectedDiffs": protected_diffs,
        "allowedScopeOriginalHashes": allowed,
        "allowedScopeChanged": allowed_changed,
        "authorizedRegressionGuardOriginalHashes": guard_orig,
        "authorizedRegressionGuardChanged": guard_changed,
        "authorizedExtF04Scope": sorted(ext_f04_scope),
        "authorizedExtF04Changed": sorted(ext_f04_changed),
        "guardScopeIntersection": {
            rel: sorted(k for k in pre.get("protectedTreeHashes", {})
                        if k.startswith("editors/prism/") or k.startswith("workers/stats/"))
            for rel in sorted(guard_orig)
        },
        "referenceCompared": len(pre.get("referenceHashes", {})),
        "referenceDiffs": ref_diffs,
        "contractsCompared": len(expected),
        "contractsDiffs": diffs,
        "catalogInfo": pre.get("catalogInfo"),
        "catalogShaNow": catalog_now,
        "gapCardId": (pre.get("gapCard") or {}).get("cardId"),
        "staticPrismFiles": [p.name for p in prism_files],
        "staticBadImports": bad_imports,
        "staticBadTokens": bad_tokens,
        "staticFsImports": fs_imports,
        "wrapperImports": wrapper_imports,
        "wrapperOk": wrapper_ok,
    }


def run_grouped(schema):
    s, engine, created = make_grouped()
    layout = created.get("layout", {})
    gmap = s.group_subcolumn_map()
    g1, g2 = [g["groupId"] for g in layout.get("groups", [])]
    subs1 = layout.get("groupToSubcolumns", {}).get(g1, [])
    subs2 = layout.get("groupToSubcolumns", {}).get(g2, [])
    det = json_safe(gmap)
    det2 = json_safe(s.group_subcolumn_map())
    mapping_ok = (created.get("ok") and s._table_kind() == "grouped"
                  and created.get("tableKind") == "grouped"
                  and created.get("tableId") == "table-c04-g"
                  and [g["groupId"] for g in layout.get("groups", [])] == ["group-0001", "group-0002"]
                  and [g["name"] for g in layout.get("groups", [])] == ["Control", "Treated"]
                  and [g["order"] for g in layout.get("groups", [])] == [1, 2]
                  and subs1 == ["sub-0001", "sub-0002"]
                  and subs2 == ["sub-0003", "sub-0004"]
                  and [s["name"] for g in layout["groups"] for s in g["subcolumns"]]
                  == ["Rep 1", "Rep 2", "Rep 1", "Rep 2"]
                  and [s["subcolumnId"] for g in layout["groups"] for s in g["subcolumns"]]
                  == ["sub-0001", "sub-0002", "sub-0003", "sub-0004"]
                  and layout.get("subcolumnToGroup") == {
                      "sub-0001": g1, "sub-0002": g1, "sub-0003": g2, "sub-0004": g2}
                  and det == det2 and gmap.get("ok") is True
                  and gmap.get("tableKind") == "grouped"
                  and layout.get("rows") == []
                  and layout.get("cells") == [])
    check("G01_create_grouped_table_mapping_ids_names_orders", mapping_ok,
          {"layout": layout, "group_subcolumn_map": gmap})

    # G02 operations and three-state semantics
    v1 = s.set_subcolumn_value(g1, subs1[0], 1, 1.5)
    v2 = s.set_subcolumn_value(g1, subs1[0], 2, 2.0)
    v3 = s.set_subcolumn_value(g1, subs1[1], 1, 2.5)
    v4 = s.set_subcolumn_value(g1, subs1[1], 2, 3.0)
    v5 = s.set_subcolumn_value(g2, subs2[0], 1, 3.5)
    v6 = s.set_subcolumn_value(g2, subs2[1], 2, 4.5)
    ex = s.exclude_subcolumn_cell(g1, subs1[0], 1)
    st_ex = s.subcolumn_cell_state(g1, subs1[0], 1)
    inc = s.include_subcolumn_cell(g1, subs1[0], 1)
    st_val = s.subcolumn_cell_state(g1, subs1[0], 1)
    clr = s.clear_subcolumn_cell(g1, subs1[1], 2)
    st_empty = s.subcolumn_cell_state(g1, subs1[1], 2)
    set_none = s.set_subcolumn_value(g1, subs1[1], 2, None)
    layout2 = s.table_layout()
    cells_ok = all(r.get("ok") for r in (v1, v2, v3, v4, v5, v6, ex, inc, clr, set_none))
    g02_ok = (cells_ok
              and ex.get("changed", {}).get("state") == "excluded"
              and st_ex.get("state") == "excluded" and st_ex.get("value") == 1.5
              and inc.get("changed", {}).get("state") == "value"
              and st_val.get("state") == "value" and st_val.get("value") == 1.5
              and clr.get("changed", {}).get("state") == "empty"
              and st_empty.get("state") == "empty" and st_empty.get("value") is None
              and set_none.get("ok") and s.subcolumn_cell_state(g1, subs1[1], 2).get("state") == "empty"
              and s.subcolumn_cell_state(g2, subs2[1], 2).get("value") == 4.5
              and layout2.get("ok") and len(layout2.get("cells", [])) == 2 * 4
              and s.table_layout().get("tableKind") == "grouped")
    check("G02_grouped_cell_write_exclude_include_clear_states", g02_ok,
          {"stateExcluded": st_ex, "stateValue": st_val, "stateEmpty": st_empty})
    EXTRAS["grouped"] = {"create": created, "groupMap": gmap,
                         "stateExcluded": st_ex, "stateValue": st_val,
                         "stateEmpty": st_empty, "engineCalls": len(engine.calls)}

    # G03 invalid operations/atomicity
    snap_before = s.to_snapshot()
    docv_before = s.document_version
    undo_before = (len(s.undo_stack), len(s.redo_stack))
    errs = {}
    errs["unknownGroup"] = record_error("G03_unknown_group", s.set_subcolumn_value("group-9999", subs1[0], 1, 9))
    errs["unknownSub"] = record_error("G03_unknown_subcolumn", s.set_subcolumn_value(g1, "sub-9999", 1, 9))
    errs["wrongGroup"] = record_error("G03_wrong_group_subcolumn", s.set_subcolumn_value(g1, subs2[0], 1, 9))
    errs["rowZero"] = record_error("G03_row_zero", s.set_subcolumn_value(g1, subs1[0], 0, 9))
    errs["rowBool"] = record_error("G03_row_bool", s.set_subcolumn_value(g1, subs1[0], True, 9))
    errs["boolValue"] = record_error("G03_invalid_value_bool", s.set_subcolumn_value(g1, subs1[0], 1, True))
    errs["badKind"] = record_error("G03_invalid_kind", s.create_table("heatmap"))
    errs["badName"] = record_error("G03_invalid_name", s.create_table("grouped", name="  ", groups=[]))
    errs["excludeEmpty"] = record_error("G03_exclude_empty", s.exclude_subcolumn_cell(g1, subs1[1], 2))
    errs["includeEmpty"] = record_error("G03_include_empty", s.include_subcolumn_cell(g1, subs1[1], 2))
    g03_ok = (expect_error("unknownGroup", errs["unknownGroup"], "validation_failed", "unknown_group")
              and expect_error("unknownSub", errs["unknownSub"], "validation_failed", "unknown_subcolumn")
              and expect_error("wrongGroup", errs["wrongGroup"], "validation_failed", "unknown_subcolumn")
              and expect_error("rowZero", errs["rowZero"], "validation_failed", "invalid_row")
              and expect_error("rowBool", errs["rowBool"], "validation_failed", "invalid_row")
              and expect_error("boolValue", errs["boolValue"], "validation_failed", "invalid_cell_value")
              and expect_error("badKind", errs["badKind"], "validation_failed", "invalid_table_kind")
              and expect_error("badName", errs["badName"], "validation_failed", "invalid_table_name")
              and expect_error("excludeEmpty", errs["excludeEmpty"], "validation_failed", "cell_empty")
              and expect_error("includeEmpty", errs["includeEmpty"], "validation_failed", "cell_empty")
              and s.to_snapshot() == snap_before
              and s.document_version == docv_before
              and (len(s.undo_stack), len(s.redo_stack)) == undo_before
              and len(engine.calls) == 0)
    check("G03_grouped_invalid_requests_error_envelopes_atomic", g03_ok,
          {"errors": {k: (v.get("error", {}).get("code"), v.get("error", {}).get("reason"))
                      for k, v in errs.items()},
           "stateUnchanged": s.to_snapshot() == snap_before,
           "historyUnchanged": (len(s.undo_stack), len(s.redo_stack)) == undo_before})

    # G04 invalid layout definitions and missing replicate subcolumn
    sb = PrismSession("c04-grouped-bad", stats_engine=SpyStatsEngine())
    sb_before = sb.to_snapshot()
    lerrs = {}
    lerrs["emptyGroups"] = record_error("G04_empty_groups", sb.create_table("grouped", groups=[]))
    lerrs["groupsType"] = record_error("G04_groups_type", sb.create_table("grouped", groups="x"))
    lerrs["emptyName"] = record_error("G04_empty_group_name", sb.create_table("grouped", groups=[{"name": " ", "subcolumns": [{"name": "r1"}]}]))
    lerrs["dupName"] = record_error("G04_duplicate_group", sb.create_table("grouped", groups=[{"name": "Control", "subcolumns": [{"name": "r1"}]}, {"name": "control", "subcolumns": [{"name": "r1"}]}]))
    lerrs["noSubs"] = record_error("G04_no_replicates", sb.create_table("grouped", groups=[{"name": "Only", "subcolumns": []}]))
    lerrs["dupSub"] = record_error("G04_duplicate_sub", sb.create_table("grouped", groups=[{"name": "Only", "subcolumns": [{"name": "r1"}, {"name": "R1"}]}]))
    lerrs["emptySub"] = record_error("G04_empty_sub", sb.create_table("grouped", groups=[{"name": "Only", "subcolumns": [{"name": ""}]}]))
    lerrs["badType"] = record_error("G04_bad_sub_type", sb.create_table("grouped", groups=[{"name": "Only", "subcolumns": [{"name": "r1", "valueType": "blob"}]}]))
    g04_ok = (expect_error("emptyGroups", lerrs["emptyGroups"], "validation_failed", "empty_groups")
              and expect_error("groupsType", lerrs["groupsType"], "validation_failed", "invalid_layout")
              and expect_error("emptyName", lerrs["emptyName"], "validation_failed", "invalid_group_name")
              and expect_error("dupName", lerrs["dupName"], "validation_failed", "duplicate_group_name")
              and expect_error("noSubs", lerrs["noSubs"], "validation_failed", "missing_replicate_subcolumn")
              and expect_error("dupSub", lerrs["dupSub"], "validation_failed", "duplicate_subcolumn_name")
              and expect_error("emptySub", lerrs["emptySub"], "validation_failed", "invalid_subcolumn_name")
              and expect_error("badType", lerrs["badType"], "validation_failed", "invalid_subcolumn_type")
              and sb.to_snapshot() == sb_before and sb._table_kind() == "column")
    check("G04_grouped_invalid_layout_duplicate_names_missing_replicates", g04_ok,
          {"errors": {k: (v.get("error", {}).get("code"), v.get("error", {}).get("reason"))
                      for k, v in lerrs.items()},
           "stateUnchanged": sb.to_snapshot() == sb_before})


def run_xy(schema):
    sx, engine, created = make_xy()
    layout = created.get("layout", {})
    xid = layout.get("xColumn", {}).get("columnId")
    yids = [s["seriesId"] for s in layout.get("ySeries", [])]
    xres = sx.set_x_value(1, 1.0)
    y1a = sx.set_y_value(yids[0], 1, 10)
    y2a = sx.set_y_value(yids[1], 1, 11)
    xres2 = sx.set_x_value(2, 2.0)
    y1b = sx.set_y_value(yids[0], 2, 20)
    y2b = sx.set_y_value(yids[1], 2, 21)
    xres3 = sx.set_x_value(3, 3.0)
    y1c = sx.set_y_value(yids[0], 3, 30)
    y2c = sx.set_y_value(yids[1], 3, 31)
    l1 = sx.table_layout()
    xy_map = sx.xy_mapping()
    x01_ok = (created.get("ok") and created.get("tableKind") == "xy"
              and created.get("tableId") == "table-c04-x"
              and xid == "x-0001" and yids == ["y-0001", "y-0002"]
              and layout.get("xColumn") == {"columnId": "x-0001", "name": "Time", "valueType": "number"}
              and [s["name"] for s in layout.get("ySeries", [])] == ["Signal 1", "Signal 2"]
              and layout.get("xToY") == {"x-0001": ["y-0001", "y-0002"]}
              and all(r.get("ok") for r in (xres, y1a, y2a, xres2, y1b, y2b, xres3, y1c, y2c))
              and l1.get("ok") and l1.get("tableKind") == "xy"
              and len(l1.get("rowPairing", [])) == 3
              and all(r.get("paired") for r in l1.get("rowPairing", []))
              and xy_map.get("ok") and xy_map.get("xToY") == layout.get("xToY")
              and len(l1.get("cells", [])) == 3 * 3)
    check("X01_create_xy_table_mapping_and_cell_writes", x01_ok,
          {"layout": layout, "xy_mapping": xy_map,
           "rowPairing": l1.get("rowPairing", [])[:2]})

    # X02: write Y on row 4 with empty X; stored but unpaired and rejected
    snap_before = sx.to_snapshot()
    docv_before = sx.document_version
    undo_before = (len(sx.undo_stack), len(sx.redo_stack))
    yonly = sx.set_y_value(yids[0], 4, 40)
    yonly_state = sx.xy_cell_state(yids[0], 4)
    x4_state = sx.xy_cell_state(xid, 4)
    l2 = sx.table_layout().get("layout", {})
    row4 = [r for r in l2.get("rowPairing", []) if r.get("row") == 4]
    pair_bad = sx.validate_paired_mapping()
    snap_mid = sx.to_snapshot()
    docv_mid = sx.document_version
    undo_mid = (len(sx.undo_stack), len(sx.redo_stack))
    pair_bad_run = sx.run_analysis(pairing={})
    atomic_ok = (snap_before != snap_mid
                 and docv_before != docv_mid and undo_before != undo_mid
                 and sx.to_snapshot() == snap_mid
                 and sx.document_version == docv_mid
                 and (len(sx.undo_stack), len(sx.redo_stack)) == undo_mid)
    filled_x = sx.set_x_value(4, 4.0)
    filled_y2 = sx.set_y_value(yids[1], 4, 41)
    pair_now = sx.validate_paired_mapping()
    x02_errors = (
        expect_error("X02_pair_bad", pair_bad, "validation_failed",
                     "paired_alignment_mismatch", "xy_x_value_missing")
        and expect_error("X02_pair_bad_run", pair_bad_run, "validation_failed",
                         "paired_alignment_mismatch", "xy_row_pair_missing")
        and any(i.get("code") == "xy_row_pair_missing"
                for i in (pair_bad.get("error", {}).get("details") or {}).get("issues", []))
        and any(i.get("code") == "xy_row_count_mismatch"
                for i in (pair_bad.get("error", {}).get("details") or {}).get("issues", []))
    )
    x02_ok = (yonly.get("ok") and yonly_state.get("state") == "value"
              and yonly_state.get("value") == 40
              and x4_state.get("state") == "empty"
              and len(row4) == 1 and row4[0].get("paired") is False
              and row4[0].get("xState") == "empty"
              and atomic_ok and x02_errors
              and filled_x.get("ok") and filled_y2.get("ok")
              and pair_now.get("ok") is True and pair_now.get("paired") is True
              and len(engine.calls) == 0)
    check("X02_xy_empty_x_row_stored_unpaired_rejected_then_aligned", x02_ok,
          {"row4": row4, "badError": pair_bad.get("error", {}),
           "atomic": atomic_ok, "engineCalls": len(engine.calls)})

    # X03 states + invalid XY operations/layout errors atomic
    ex = sx.exclude_xy_cell(yids[0], 1)
    st_ex = sx.xy_cell_state(yids[0], 1)
    clr = sx.clear_xy_cell(yids[1], 1)
    st_empty = sx.xy_cell_state(yids[1], 1)
    inc = sx.include_xy_cell(yids[0], 1)
    set_again = sx.set_y_value(yids[1], 1, 11)
    st_ok = sx.xy_cell_state(yids[1], 1)
    bad = {}
    bad["unknownSeries"] = record_error("X03_unknown_series", sx.set_y_value("y-9999", 1, 9))
    bad["unknownColumn"] = record_error("X03_unknown_column", sx.set_xy_value("x-9999", 1, 9))
    bad["rowZero"] = record_error("X03_row_zero", sx.set_x_value(0, 9))
    bad["invalidType"] = record_error("X03_invalid_type", sx.set_y_value(yids[0], 1, "abc", "number"))
    # make row 1 y1 empty to test exclude/include empty, then restore
    sx.clear_xy_cell(yids[0], 1)
    bad["excludeEmpty"] = record_error("X03_exclude_empty", sx.exclude_xy_cell(yids[0], 1))
    bad["includeEmpty"] = record_error("X03_include_empty", sx.include_xy_cell(yids[0], 1))
    sx.set_y_value(yids[0], 1, 10)
    sbad, _, _ = make_xy("c04-xy-bad")
    sb_before = sbad.to_snapshot()
    lay = {}
    lay["missingX"] = record_error("X03_missing_x", sbad.create_table("xy", y_columns=[{"name": "Y"}]))
    lay["emptyY"] = record_error("X03_empty_y", sbad.create_table("xy", x_column={"name": "X"}, y_columns=[]))
    lay["dupName"] = record_error("X03_dup_series", sbad.create_table("xy", x_column={"name": "Same"}, y_columns=[{"name": "same"}]))
    lay["badType"] = record_error("X03_bad_series_type", sbad.create_table("xy", x_column={"name": "X"}, y_columns=[{"name": "Y", "valueType": "date"}]))
    x03_ok = (ex.get("changed", {}).get("state") == "excluded"
              and st_ex.get("state") == "excluded" and st_ex.get("value") == 10
              and clr.get("changed", {}).get("state") == "empty"
              and st_empty.get("state") == "empty" and st_empty.get("value") is None
              and inc.get("changed", {}).get("state") == "value"
              and set_again.get("ok") and st_ok.get("state") == "value" and st_ok.get("value") == 11
              and expect_error("unknownSeries", bad["unknownSeries"], "validation_failed", "unknown_series")
              and expect_error("unknownColumn", bad["unknownColumn"], "validation_failed", "unknown_xy_column")
              and expect_error("rowZero", bad["rowZero"], "validation_failed", "invalid_row")
              and expect_error("invalidType", bad["invalidType"], "validation_failed", "invalid_cell_value")
              and expect_error("excludeEmpty", bad["excludeEmpty"], "validation_failed", "cell_empty")
              and expect_error("includeEmpty", bad["includeEmpty"], "validation_failed", "cell_empty")
              and expect_error("missingX", lay["missingX"], "validation_failed", "invalid_x_column")
              and expect_error("emptyY", lay["emptyY"], "validation_failed", "invalid_y_series")
              and expect_error("dupName", lay["dupName"], "validation_failed", "duplicate_series_name")
              and expect_error("badType", lay["badType"], "validation_failed", "invalid_series_type")
              and sbad.to_snapshot() == sb_before)
    check("X03_xy_states_exclude_clear_include_and_error_boundaries", x03_ok,
          {"stateExcluded": st_ex, "stateEmpty": st_empty, "stateValue": st_ok,
           "layoutErrors": {k: v.get("error", {}).get("reason") for k, v in lay.items()}})
    EXTRAS["xy_replicates"] = {
        "create": created, "xyMapping": xy_map,
        "rowPairingAfterEmptyX": row4, "rowPairingAligned": sx.table_layout().get("layout", {}).get("rowPairing", []),
        "stateExcluded": st_ex, "stateEmpty": st_empty, "stateValue": st_ok,
        "engineCalls": len(engine.calls), "errors": {
            k: v.get("error", {}).get("reason") for k, v in bad.items() if isinstance(v, dict)},
    }


def run_mapping_and_pairing(schema):
    # R01 mapping reconstructs every cell; deterministic IDs
    s, engine, created = make_grouped("c04-map")
    lay = s.table_layout()
    g1, g2 = [g["groupId"] for g in lay["groups"]]
    s1 = lay["groupToSubcolumns"][g1]
    s2 = lay["groupToSubcolumns"][g2]
    for row, vals in ((1, (1.5, 2.5, 3.5, 4.5)), (2, (2.0, 3.0, 4.0, 5.0))):
        s.set_subcolumn_value(g1, s1[0], row, vals[0])
        s.set_subcolumn_value(g1, s1[1], row, vals[1])
        s.set_subcolumn_value(g2, s2[0], row, vals[2])
        s.set_subcolumn_value(g2, s2[1], row, vals[3])
    lay = s.table_layout()
    covers = []
    cells_ok = True
    for cell in lay.get("cells", []):
        expected_group = lay["subcolumnToGroup"][cell["subcolumnId"]]
        group = next(g for g in lay["groups"] if g["groupId"] == expected_group)
        sub = next(x for x in group["subcolumns"] if x["subcolumnId"] == cell["subcolumnId"])
        st = s.subcolumn_cell_state(cell["groupId"], cell["subcolumnId"], cell["row"])
        vl = s.subcolumn_cell_value(cell["groupId"], cell["subcolumnId"], cell["row"])
        covers.append((cell["row"], cell["groupId"], cell["subcolumnId"]))
        if not (cell["groupId"] == expected_group and cell["groupName"] == group["name"]
                and cell["subcolumnName"] == sub["name"]
                and st.get("ok") and st.get("state") == cell["state"]
                and st.get("value") == cell["value"]
                and vl.get("ok") and vl.get("value") == cell["value"]):
            cells_ok = False
    expected_pairs = set((r, gid, sid) for r in lay["rows"]
                         for gid in (g1, g2) for sid in lay["groupToSubcolumns"][gid])
    s_dup, _, created_dup = make_grouped("c04-map-dup")
    dup_layout = s_dup.table_layout().get("layout", {})
    struct_keys = ("tableId", "tableKind", "name", "groups", "groupToSubcolumns",
                   "subcolumnToGroup", "columns")
    r01_ok = (cells_ok and set(covers) == expected_pairs and len(covers) == len(expected_pairs)
              and len(lay["cells"]) == 2 * 4
              and created_dup.get("ok")
              and all(dup_layout.get(k) == lay.get(k) for k in struct_keys)
              and lay.get("rowPairing") and len(lay["rowPairing"]) == 2
              and len(engine.calls) == 0)
    check("R01_replicate_subcolumn_mapping_reconstructs_every_cell", r01_ok,
          {"cellCount": len(lay.get("cells", [])), "uniqueTriples": len(set(covers)),
           "groups": lay.get("groupToSubcolumns")})

    # R02 mapping stable across edits/undo/redo
    s2s, engine2, _ = make_grouped("c04-map-undo")
    l0 = s2s.table_layout().get("layout")
    gg1, gg2 = [g["groupId"] for g in l0["groups"]]
    sub_a = l0["groupToSubcolumns"][gg1][0]
    sub_b = l0["groupToSubcolumns"][gg2][0]
    e1 = s2s.set_subcolumn_value(gg1, sub_a, 1, 11)
    l1 = s2s.table_layout().get("layout")
    e2 = s2s.set_subcolumn_value(gg2, sub_b, 1, 22)
    l2 = s2s.table_layout().get("layout")
    ex = s2s.exclude_subcolumn_cell(gg1, sub_a, 1)
    l3 = s2s.table_layout().get("layout")
    st_ex = s2s.subcolumn_cell_state(gg1, sub_a, 1)
    u1 = s2s.undo()
    l4 = s2s.table_layout().get("layout")
    st_after_undo = s2s.subcolumn_cell_state(gg1, sub_a, 1)
    r1 = s2s.redo()
    l5 = s2s.table_layout().get("layout")
    st_after_redo = s2s.subcolumn_cell_state(gg1, sub_a, 1)
    r02_ok = (all(r.get("ok") for r in (e1, e2, ex, u1, r1))
              and l1["groups"] == l2["groups"] == l3["groups"] == l4["groups"] == l5["groups"]
              and l1["groupToSubcolumns"] == l5["groupToSubcolumns"]
              and st_ex.get("state") == "excluded" and st_ex.get("value") == 11
              and st_after_undo.get("state") == "value" and st_after_undo.get("value") == 11
              and st_after_redo.get("state") == "excluded"
              and s2s.subcolumn_cell_state(gg2, sub_b, 1).get("value") == 22
              and len(engine2.calls) == 0)
    check("R02_mapping_ids_stable_across_edits_undo_redo", r02_ok,
          {"ids": [g["groupId"] for g in l0["groups"]],
           "subcolumns": l0["groupToSubcolumns"],
           "stateExcluded": st_ex, "stateAfterUndo": st_after_undo,
           "stateAfterRedo": st_after_redo})

    # P01 aligned grouped mapping, no engine call
    s, engine, _ = make_grouped("c04-pair-ok")
    lay = s.table_layout()
    g1, g2 = [g["groupId"] for g in lay["groups"]]
    s1 = lay["groupToSubcolumns"][g1]
    s2 = lay["groupToSubcolumns"][g2]
    for row in (1, 2):
        s.set_subcolumn_value(g1, s1[0], row, row)
        s.set_subcolumn_value(g1, s1[1], row, row + 0.5)
        s.set_subcolumn_value(g2, s2[0], row, row + 10)
        s.set_subcolumn_value(g2, s2[1], row, row + 10.5)
    snap0 = s.to_snapshot()
    calls0 = len(engine.calls)
    v1 = s.validate_paired_mapping()
    v2 = s.validate_paired_mapping({"groupIds": [g2, g1]})
    pair = v1.get("pairing", {})
    p01_ok = (v1.get("ok") and v1.get("paired") is True
              and v1.get("engineCalled") is False
              and v1.get("pairedStatisticsSupported") is False
              and pair.get("pairingKind") == "grouped_replicate_pairing"
              and pair.get("groupIds") == [g1, g2]
              and len(pair.get("subcolumnPairs", [])) == 2
              and pair["subcolumnPairs"][0]["left"]["subcolumnId"] == s1[0]
              and pair["subcolumnPairs"][0]["right"]["subcolumnId"] == s2[0]
              and len(pair.get("rowPairing", [])) == 2
              and pair["rowPairing"][0]["row"] == 1
              and len(pair["rowPairing"][0]["pairs"]) == 2
              and v2.get("ok") and v2.get("pairing", {}).get("groupIds") == [g2, g1]
              and v2.get("pairing", {}).get("subcolumnPairs", [])[0]["left"]["subcolumnId"] == s2[0]
              and len(engine.calls) == calls0 and s.to_snapshot() == snap0)
    check("P01_grouped_aligned_pairing_mapping_no_engine_call", p01_ok,
          {"pairing": pair, "reversedOk": v2.get("ok"), "engineCalls": len(engine.calls)})

    # P02 grouped count mismatch rejects validation and run_analysis atomically
    sm = PrismSession("c04-pair-mismatch", stats_engine=SpyStatsEngine())
    cm = sm.create_table("grouped", name="Mismatch", groups=[
        {"name": "A", "subcolumns": [{"name": "r1"}, {"name": "r2"}]},
        {"name": "B", "subcolumns": [{"name": "r1"}]},
    ])
    lm = cm.get("layout", {})
    am, bm = lm["groups"][0]["groupId"], lm["groups"][1]["groupId"]
    asub = lm["groupToSubcolumns"][am][0]
    bsub = lm["groupToSubcolumns"][bm][0]
    sm.set_subcolumn_value(am, asub, 1, 1)
    sm.set_subcolumn_value(bm, bsub, 1, 2)
    snap_b = sm.to_snapshot()
    docv_b = sm.document_version
    undo_b = (len(sm.undo_stack), len(sm.redo_stack))
    result_before = copy.deepcopy(sm.result)
    err_before = copy.deepcopy(sm.result_error)
    spy = sm.stats_engine
    e_val = sm.validate_paired_mapping()
    e_run = sm.run_analysis(pairing={})
    e_run2 = sm.run_analysis(pairing={"groupIds": [am, bm], "subcolumnPairs": [[1, 1]]})
    p02_ok = (expect_error("P02_validate", e_val, "validation_failed",
                           "paired_alignment_mismatch", "paired_subcolumn_count_mismatch")
              and expect_error("P02_run", e_run, "validation_failed",
                               "paired_alignment_mismatch", "paired_subcolumn_count_mismatch")
              and expect_error("P02_run_explicit", e_run2, "validation_failed",
                               "paired_alignment_mismatch", "paired_subcolumn_count_mismatch")
              and len(spy.calls) == 0
              and sm.to_snapshot() == snap_b
              and sm.document_version == docv_b
              and (len(sm.undo_stack), len(sm.redo_stack)) == undo_b
              and sm.result == result_before and sm.result_error == err_before)
    check("P02_grouped_pairing_count_mismatch_rejects_compute_no_engine_atomic", p02_ok,
          {"validateError": e_val.get("error", {}), "runError": e_run.get("error", {}),
           "engineCalls": len(spy.calls), "stateUnchanged": sm.to_snapshot() == snap_b})

    # P03 index out-of-range / duplicate / type incompatibility
    s3, engine3, _ = make_grouped("c04-pair-issues")
    l3 = s3.table_layout()
    g3a, g3b = [g["groupId"] for g in l3["groups"]]
    snap3 = s3.to_snapshot()
    docv3 = s3.document_version
    undo3 = (len(s3.undo_stack), len(s3.redo_stack))
    e_range = s3.validate_paired_mapping({"groupIds": [g3a, g3b],
                                          "subcolumnPairs": [[1, 1], [2, 3]]})
    e_dup = s3.validate_paired_mapping({"groupIds": [g3a, g3b],
                                        "subcolumnPairs": [[1, 1], [1, 2]]})
    e_unknown = s3.validate_paired_mapping({"groupIds": [g3a, "group-9999"]})
    # type incompatible table
    st = PrismSession("c04-pair-type", stats_engine=SpyStatsEngine())
    ct = st.create_table("grouped", groups=[
        {"name": "Num", "subcolumns": [{"name": "r1", "valueType": "number"}]},
        {"name": "Txt", "subcolumns": [{"name": "t1", "valueType": "text"}]},
    ])
    e_type = st.validate_paired_mapping()
    st2 = PrismSession("c04-pair-missing-sub", stats_engine=SpyStatsEngine())
    e_missing_create = st2.create_table("grouped", groups=[
        {"name": "G", "subcolumns": []}])
    e_missing_pair = st.validate_paired_mapping({"groupIds": [ct["layout"]["groups"][0]["groupId"],
                                                              ct["layout"]["groups"][1]["groupId"]],
                                                 "subcolumnPairs": [[1, 2]]})
    p03_ok = (expect_error("P03_range", e_range, "validation_failed",
                           "paired_alignment_mismatch", "pairing_index_out_of_range")
              and expect_error("P03_dup", e_dup, "validation_failed",
                               "paired_alignment_mismatch", "duplicate_pairing_index")
              and expect_error("P03_unknown_group", e_unknown, "validation_failed",
                               "paired_alignment_mismatch", "unknown_pair_group")
              and expect_error("P03_type", e_type, "validation_failed",
                               "paired_alignment_mismatch", "pairing_subcolumn_type_incompatible")
              and expect_error("P03_missing_create", e_missing_create, "validation_failed",
                               "missing_replicate_subcolumn")
              and expect_error("P03_missing_pair", e_missing_pair, "validation_failed",
                               "paired_alignment_mismatch", "pairing_index_out_of_range")
              and len(engine3.calls) == 0 and len(st.stats_engine.calls) == 0
              and len(st2.stats_engine.calls) == 0
              and s3.to_snapshot() == snap3 and s3.document_version == docv3
              and (len(s3.undo_stack), len(s3.redo_stack)) == undo3)
    check("P03_grouped_pairing_index_duplicate_type_and_missing_replicate_rejected", p03_ok,
          {"range": e_range.get("error", {}).get("details", {}).get("issues"),
           "dup": e_dup.get("error", {}).get("details", {}).get("issues"),
           "type": e_type.get("error", {}).get("details", {}).get("issues"),
           "engineCalls": [len(engine3.calls), len(st.stats_engine.calls),
                           len(st2.stats_engine.calls)]})

    # P04 XY pairing missing rows, out-of-range/duplicate, aligned gate, no engine
    sx = PrismSession("c04-pair-xy", stats_engine=SpyStatsEngine())
    cx = sx.create_table("xy", name="XY Pair", x_column={"name": "X"},
                         y_columns=[{"name": "Y1"}, {"name": "Y2"}])
    lx = cx["layout"]
    xid = lx["xColumn"]["columnId"]
    y1, y2 = [s["seriesId"] for s in lx["ySeries"]]
    sx.set_x_value(1, 1)
    sx.set_y_value(y1, 1, 10)
    sx.set_y_value(y2, 1, 11)
    sx.set_x_value(2, 2)
    sx.set_y_value(y1, 2, 20)
    sx.set_y_value(y2, 2, 21)
    aligned = sx.validate_paired_mapping()
    snap_x = sx.to_snapshot()
    docv_x = sx.document_version
    undo_x = (len(sx.undo_stack), len(sx.redo_stack))
    # remove y1 row2 -> row present in X/Y2 but missing Y1; added row3 Y-only -> x missing
    sx.clear_xy_cell(y1, 2)
    sx.set_y_value(y2, 3, 31)
    snap_bad = sx.to_snapshot()
    docv_bad = sx.document_version
    undo_bad = (len(sx.undo_stack), len(sx.redo_stack))
    bad_pair = sx.validate_paired_mapping()
    bad_run = sx.run_analysis(pairing={})
    e_row_range = sx.validate_paired_mapping({"rowIndices": [1, 99]})
    e_row_dup = sx.validate_paired_mapping({"rowIndices": [1, 1]})
    bad_state_kept = (sx.to_snapshot() == snap_bad
                      and sx.document_version == docv_bad
                      and (len(sx.undo_stack), len(sx.redo_stack)) == undo_bad)
    # repair state for aligned run gate check
    sx.set_y_value(y1, 2, 20)
    sx.clear_xy_cell(y2, 3)
    # row 3 has Y1? not set yet; set x3/y1/y2
    sx.set_x_value(3, 3)
    sx.set_y_value(y1, 3, 30)
    sx.set_y_value(y2, 3, 31)
    aligned2 = sx.validate_paired_mapping()
    snap_alg = sx.to_snapshot()
    docv_alg = sx.document_version
    undo_alg = (len(sx.undo_stack), len(sx.redo_stack))
    run_aligned = sx.run_analysis(pairing={})
    p04_ok = (aligned.get("ok") and aligned.get("paired") is True
              and len(aligned.get("pairing", {}).get("pairs", [])) == 4
              and len(aligned.get("pairing", {}).get("rowPairs", [])) == 2
              and expect_error("P04_missing", bad_pair, "validation_failed",
                               "paired_alignment_mismatch", "xy_y_value_missing")
              and expect_error("P04_missing_run", bad_run, "validation_failed",
                               "paired_alignment_mismatch", "xy_x_value_missing")
              and any(i.get("code") == "xy_row_count_mismatch"
                      for i in (bad_pair.get("error", {}).get("details") or {}).get("issues", []))
              and any(i.get("code") == "xy_row_pair_missing"
                      for i in (bad_pair.get("error", {}).get("details") or {}).get("issues", []))
              and expect_error("P04_row_range", e_row_range, "validation_failed",
                               "paired_alignment_mismatch", "pairing_index_out_of_range")
              and expect_error("P04_row_dup", e_row_dup, "validation_failed",
                               "paired_alignment_mismatch", "duplicate_pairing_index")
              and bad_state_kept
              and aligned2.get("ok") and aligned2.get("paired") is True
              and run_aligned.get("ok") is False
              and run_aligned.get("error", {}).get("code") == "unsupported_operation"
              and run_aligned.get("error", {}).get("reason") == "paired_statistics_unverified"
              and sx.to_snapshot() == snap_alg and sx.document_version == docv_alg
              and (len(sx.undo_stack), len(sx.redo_stack)) == undo_alg
              and sx.result is None and sx.result_error is None
              and len(sx.stats_engine.calls) == 0)
    check("P04_xy_pairing_missing_rows_indexes_and_aligned_gate_no_engine", p04_ok,
          {"alignedPairs": len(aligned.get("pairing", {}).get("pairs", [])),
           "badIssues": (bad_pair.get("error", {}).get("details") or {}).get("issues"),
           "alignedRunError": run_aligned.get("error", {}),
           "engineCalls": len(sx.stats_engine.calls)})
    # P05 existing Column result preserved when a pairing request is rejected
    col = PrismSession("c04-pair-col", stats_engine=SpyStatsEngine())
    cpaste = col.paste_columns("1\t4\n2\t5\n3\t6", ("B", "C"), start_row=2)
    cinit = col.run_analysis()
    cpval = (cinit.get("values") or {}).get("pValue")
    calls_before_col = len(col.stats_engine.calls)
    snap_col = col.to_snapshot()
    docv_col = col.document_version
    undo_col = (len(col.undo_stack), len(col.redo_stack))
    e_col_val = col.validate_paired_mapping()
    e_col_run = col.run_analysis(pairing={"groupIds": ["group-0001", "group-0002"]})
    p05_ok = (cpaste.get("ok") and cinit.get("ok") and cpval is not None
              and abs(cpval - 0.02131164112875673) <= 1e-10
              and expect_error("P05_col_validate", e_col_val, "validation_failed",
                               "paired_table_kind_unsupported")
              and expect_error("P05_col_run", e_col_run, "validation_failed",
                               "paired_table_kind_unsupported")
              and len(col.stats_engine.calls) == calls_before_col
              and col.to_snapshot() == snap_col
              and col.document_version == docv_col
              and (len(col.undo_stack), len(col.redo_stack)) == undo_col
              and col.result is not None and col.result.get("ok") is True
              and col.result_error is None
              and col.result_public().get("ok") is True
              and abs(col.result_public()["values"]["pValue"] - cpval) <= 1e-12)
    check("P05_column_existing_result_unchanged_when_pairing_request_rejected", p05_ok,
          {"pValue": cpval, "engineCalls": len(col.stats_engine.calls),
           "documentVersion": col.document_version,
           "resultPreserved": col.result is not None and col.result.get("ok") is True,
           "snapshotUnchanged": col.to_snapshot() == snap_col})
    EXTRAS["mapping_pairing"] = {
        "mappingReconstruct": {"cellCount": 8,
                               "uniqueTriples": len(expected_pairs),
                               "groupMap": l0.get("groupToSubcolumns")},
        "groupedAligned": pair,
        "groupedMismatch": {"validate": e_val.get("error", {}),
                            "run": e_run.get("error", {}),
                            "issues": (e_val.get("error", {}).get("details") or {}).get("issues"),
                            "engineCalls": len(spy.calls)},
        "groupedIssues": {"range": e_range.get("error", {}),
                          "duplicate": e_dup.get("error", {}),
                          "type": e_type.get("error", {}),
                          "missing": e_missing_create.get("error", {})},
        "xyAligned": aligned.get("pairing"),
        "xyMismatch": {"issues": (bad_pair.get("error", {}).get("details") or {}).get("issues"),
                       "run": bad_run.get("error", {}),
                       "engineCalls": len(sx.stats_engine.calls)},
        "xyAlignedRun": run_aligned.get("error", {}),
        "columnExistingResult": {"pValue": cpval,
                                 "engineCalls": len(col.stats_engine.calls),
                                 "resultPreserved": col.result is not None,
                                 "snapshotUnchanged": col.to_snapshot() == snap_col},
    }


def run_snapshots_and_compat(schema):
    # C01 grouped snapshot/reopen and history
    s, engine, _ = make_grouped("c04-snap-g")
    lay = s.table_layout()
    g1, g2 = [g["groupId"] for g in lay["groups"]]
    s1 = lay["groupToSubcolumns"][g1]
    s.set_subcolumn_value(g1, s1[0], 1, 7.5)
    s.set_subcolumn_value(g1, s1[1], 1, 8.5)
    s.exclude_subcolumn_cell(g1, s1[0], 1)
    snap = json.loads(s.snapshot_json())
    snap_det = s.snapshot_json()
    s2 = PrismSession.from_snapshot(snap, stats_engine=SpyStatsEngine())
    snap2 = json.loads(s2.snapshot_json())
    l2 = s2.table_layout()
    st2 = s2.subcolumn_cell_state(g1, s1[0], 1)
    edit2 = s2.include_subcolumn_cell(g1, s1[0], 1)
    u2 = s2.undo()
    re2 = s2.redo()
    struct_keys = ("tableId", "tableKind", "name", "groups", "groupToSubcolumns",
                   "subcolumnToGroup", "columns")
    l2_after = s2.table_layout().get("layout", {})
    mapping_struct_ok = (l2.get("ok")
                         and all(l2.get("layout", {}).get(k) == lay.get("layout", {}).get(k)
                                 for k in struct_keys)
                         and all(l2_after.get(k) == lay.get("layout", {}).get(k)
                                 for k in struct_keys))
    c01_ok = (s.snapshot_json() == snap_det
              and snap.get("table", {}).get("schema") == "prism.grouped-table.v1"
              and snap2 == snap
              and mapping_struct_ok
              and st2.get("state") == "excluded" and st2.get("value") == 7.5
              and edit2.get("ok") and u2.get("ok") and re2.get("ok")
              and s2.subcolumn_cell_state(g1, s1[0], 1).get("state") == "value"
              and len(engine.calls) == 0)
    # create_table undo/redo on fresh session
    sh = PrismSession("c04-history", stats_engine=SpyStatsEngine())
    base = sh.to_snapshot()
    ch = sh.create_table("grouped", name="History", groups=[
        {"name": "A", "subcolumns": [{"name": "r1"}]},
        {"name": "B", "subcolumns": [{"name": "r1"}]}])
    hist_layout = sh.table_layout().get("layout")
    uh = sh.undo()
    kind_after_undo = sh._table_kind()
    redo_h = sh.redo()
    kind_after_redo = sh._table_kind()
    c01_history_ok = (ch.get("ok") and ch.get("tableKind") == "grouped"
                      and uh.get("ok") and kind_after_undo == "column"
                      and redo_h.get("ok") and kind_after_redo == "grouped"
                      and sh.table_layout().get("layout") == hist_layout
                      and base.get("table", {}).get("schema") == "prism.column-table.v1")
    check("C01_grouped_snapshot_reopen_preserves_layout_states_and_history",
          c01_ok and c01_history_ok,
          {"tableSchema": snap.get("table", {}).get("schema"),
           "reopenSnapshotEqual": snap2 == snap,
           "mappingStructEqual": mapping_struct_ok,
           "redoToGrouped": sh._table_kind() == "grouped",
           "historyOk": c01_history_ok})

    # C02 XY snapshot reopen and undo/redo after reopen
    sx, exg, cx = make_xy("c04-snap-xy")
    lx = cx["layout"]
    xid = lx["xColumn"]["columnId"]
    y1, y2 = [y["seriesId"] for y in lx["ySeries"]]
    sx.set_x_value(1, 10)
    sx.set_y_value(y1, 1, 1.5)
    sx.set_y_value(y2, 1, 2.5)
    sx.exclude_xy_cell(y1, 1)
    snapx = json.loads(sx.snapshot_json())
    snapx_det = sx.snapshot_json()
    sx2 = PrismSession.from_snapshot(snapx, stats_engine=SpyStatsEngine())
    snapx2 = json.loads(sx2.snapshot_json())
    lx2 = sx2.table_layout().get("layout")
    lx_now = sx.table_layout().get("layout")
    stx = sx2.xy_cell_state(y1, 1)
    ed = sx2.clear_xy_cell(y1, 1)
    ux = sx2.undo()
    rx = sx2.redo()
    xy_struct_keys = ("tableId", "tableKind", "name", "rows", "xColumn", "ySeries",
                      "xToY", "columns")
    xy_struct_ok = (all(lx2.get(k) == lx_now.get(k) for k in xy_struct_keys))
    c02_ok = (sx.snapshot_json() == snapx_det
              and snapx.get("table", {}).get("schema") == "prism.xy-table.v1"
              and snapx2 == snapx
              and xy_struct_ok
              and stx.get("state") == "excluded" and stx.get("value") == 1.5
              and ed.get("ok") and ux.get("ok") and rx.get("ok")
              and sx2.xy_cell_state(y1, 1).get("state") == "empty"
              and len(exg.calls) == 0)
    check("C02_xy_snapshot_reopen_and_undo_redo_after_reopen", c02_ok,
          {"tableSchema": snapx.get("table", {}).get("schema"),
           "reopenSnapshotEqual": snapx2 == snapx,
           "layoutStructEqual": xy_struct_ok,
           "stateExcluded": stx})

    # C03 legacy Column snapshot exact shape and independent t-test smoke
    col = PrismSession("c04-legacy", stats_engine=StatsEngine())
    paste = col.paste_columns("1\t4\n2\t5\n3\t6", ("B", "C"), start_row=2)
    col_snap = json.loads(col.snapshot_json())
    table_keys = sorted(col_snap.get("table", {}).keys())
    session_keys = sorted(col_snap.keys())
    col2 = PrismSession.from_snapshot(col_snap, stats_engine=StatsEngine())
    col_snap2 = json.loads(col2.snapshot_json())
    col_run = col2.run_analysis()
    pval = (col_run.get("values") or {}).get("pValue") if isinstance(col_run, dict) else None
    c03_ok = (paste.get("ok") and col_snap.get("table", {}).get("schema") == "prism.column-table.v1"
              and table_keys == ["cells", "columns", "name", "rows", "schema", "tableId"]
              and session_keys == sorted([
                  "schema", "sessionId", "table", "analysisColumns", "parameters",
                  "analysisStarted", "graph", "documentVersion", "versionCounter",
                  "runCounter", "result", "resultError", "frozen"])
              and col_snap2 == col_snap and col_run.get("ok") is True
              and pval is not None and abs(pval - 0.02131164112875673) <= 1e-10)
    check("C03_column_legacy_snapshot_exact_shape_and_compat", c03_ok,
          {"tableKeys": table_keys, "sessionKeys": session_keys,
           "reopenSnapshotEqual": col_snap2 == col_snap, "pValue": pval})
    EXTRAS["snapshot_undo_errors"] = {
        "groupedSnapshot": {"tableSchema": snap.get("table", {}).get("schema"),
                            "sessionSchema": snap.get("schema"),
                            "reopenEqual": snap2 == snap,
                            "layoutEqual": l2.get("layout") == lay.get("layout")},
        "xySnapshot": {"tableSchema": snapx.get("table", {}).get("schema"),
                       "reopenEqual": snapx2 == snapx, "stateExcluded": stx},
        "columnLegacy": {"tableSchema": col_snap.get("table", {}).get("schema"),
                         "tableKeys": table_keys, "sessionKeys": session_keys,
                         "reopenEqual": col_snap2 == col_snap, "pValue": pval},
    }


def run_unicode_and_boundaries(schema):
    # U01 unicode/chinese names, single group boundary, multi-group mapping
    su = PrismSession("c04-unicode", stats_engine=SpyStatsEngine())
    r1 = su.create_table("grouped", name="分组数据", table_id="table-u1", groups=[
        {"name": "对照组", "subcolumns": [{"name": "重复 1"}, {"name": "重复 2"}]},
    ])
    l1 = r1.get("layout", {})
    single_group_pair = su.validate_paired_mapping()
    r2 = su.create_table("grouped", name="分组数据 2", table_id="table-u2", groups=[
        {"name": "对照组", "subcolumns": [{"name": "重复 1", "valueType": "number"},
                                         {"name": "重复 2", "valueType": "number"}]},
        {"name": "实验组", "subcolumns": [{"name": "重复 1"}, {"name": "重复 2"}]},
    ])
    l2 = r2.get("layout", {})
    g1, g2 = [g["groupId"] for g in l2["groups"]]
    s1 = l2["groupToSubcolumns"][g1]
    txt = su.set_subcolumn_value(g1, s1[0], 1, 12.5)
    pair_ok = su.validate_paired_mapping()
    snap_uni = json.loads(su.snapshot_json())
    reopen_uni = PrismSession.from_snapshot(snap_uni, stats_engine=SpyStatsEngine())
    u01_ok = (r1.get("ok") and r2.get("ok")
              and l1["name"] == "分组数据"
              and [g["name"] for g in l1["groups"]] == ["对照组"]
              and [s["name"] for s in l1["groups"][0]["subcolumns"]] == ["重复 1", "重复 2"]
              and expect_error("U01_single_group_pair", single_group_pair, "validation_failed",
                               "paired_alignment_mismatch", "paired_group_count_invalid")
              and [g["name"] for g in l2["groups"]] == ["对照组", "实验组"]
              and l2["groups"][0]["subcolumns"][0]["name"] == "重复 1"
              and txt.get("ok") and pair_ok.get("ok") and pair_ok.get("paired") is True
              and reopen_uni.table_layout().get("layout") == su.table_layout().get("layout"))
    check("U01_unicode_chinese_names_single_and_multi_group_boundaries", u01_ok,
          {"singleGroup": l1.get("groups"), "multiGroups": l2.get("groups"),
           "pairOk": pair_ok.get("ok"), "singleGroupError": single_group_pair.get("error", {})})

    # U02 row boundaries and invalid value types / text subcolumn
    sb = PrismSession("c04-boundary", stats_engine=SpyStatsEngine())
    rb = sb.create_table("grouped", name="Boundary", groups=[
        {"name": "A", "subcolumns": [{"name": "n", "valueType": "number"},
                                     {"name": "t", "valueType": "text"}]},
        {"name": "B", "subcolumns": [{"name": "n"}, {"name": "t", "valueType": "text"}]},
    ])
    lb = rb.get("layout", {})
    ga, gb = [g["groupId"] for g in lb["groups"]]
    an, at = lb["groupToSubcolumns"][ga]
    bn, bt = lb["groupToSubcolumns"][gb]
    snap0 = sb.to_snapshot()
    docv0 = sb.document_version
    undo0 = (len(sb.undo_stack), len(sb.redo_stack))
    big_row = sb.set_subcolumn_value(ga, an, 25, 99.5)
    text_set = sb.set_subcolumn_text(ga, at, 1, "中文文本")
    text_state = sb.subcolumn_cell_state(ga, at, 1)
    clear_big = sb.clear_subcolumn_cell(ga, an, 25)
    bad = {}
    snap_before_bad = sb.to_snapshot()
    docv_before_bad = sb.document_version
    undo_before_bad = (len(sb.undo_stack), len(sb.redo_stack))
    bad["neg"] = record_error("U02_negative_row", sb.set_subcolumn_value(ga, an, -1, 1))
    bad["floatRow"] = record_error("U02_float_row", sb.set_subcolumn_value(ga, an, 1.5, 1))
    bad["noneType"] = record_error("U02_bad_value_type", sb.set_subcolumn_value(ga, an, 1, "3", "number"))
    bad["boolVal"] = record_error("U02_bool_value", sb.set_subcolumn_value(ga, an, 1, False))
    bad["textOnNumber"] = record_error("U02_text_number", sb.set_subcolumn_text(ga, an, 1, "abc"))
    bad["listVal"] = record_error("U02_list_value", sb.set_subcolumn_value(ga, an, 1, [1, 2]))
    bad["spacesId"] = record_error("U02_bad_table_id", sb.create_table("grouped", table_id="   ", groups=[]))
    bad["badSub"] = record_error("U02_unknown_sub", sb.set_subcolumn_text(gb, "sub-9999", 1, "x"))
    # pairing type incompatibility inside this table: A.n number paired with B.n number ok,
    # A.t text vs B.t text ok; A.n vs B.t would mismatch if explicit pairing [1,2]
    type_mismatch = sb.validate_paired_mapping({"groupIds": [ga, gb], "subcolumnPairs": [[1, 2], [2, 2]]})
    u02_ok = (big_row.get("ok") and 25 in sb.table_layout().get("rows", [])
              and text_set.get("ok") and text_state.get("state") == "value"
              and text_state.get("value") == "中文文本"
              and clear_big.get("ok")
              and expect_error("neg", bad["neg"], "validation_failed", "invalid_row")
              and expect_error("floatRow", bad["floatRow"], "validation_failed", "invalid_row")
              and expect_error("noneType", bad["noneType"], "validation_failed", "invalid_cell_value")
              and expect_error("boolVal", bad["boolVal"], "validation_failed", "invalid_cell_value")
              and expect_error("textOnNumber", bad["textOnNumber"], "validation_failed", "invalid_cell_value")
              and expect_error("listVal", bad["listVal"], "validation_failed", "invalid_cell_value")
              and expect_error("spacesId", bad["spacesId"], "validation_failed", "invalid_table_id")
              and expect_error("badSub", bad["badSub"], "validation_failed", "unknown_subcolumn")
              and expect_error("typeMismatch", type_mismatch, "validation_failed",
                               "paired_alignment_mismatch", "pairing_subcolumn_type_incompatible"))
    # state after failed calls must remain exactly at the pre-error snapshot
    u02_atomic = (sb.to_snapshot() == snap_before_bad
                  and sb.document_version == docv_before_bad
                  and (len(sb.undo_stack), len(sb.redo_stack)) == undo_before_bad
                  and len(sb.undo_stack) == undo0[0] + 3
                  and len(sb.stats_engine.calls) == 0)
    check("U02_row_boundaries_text_values_invalid_types_atomic", u02_ok and u02_atomic,
          {"textState": text_state, "rows": sb.table_layout().get("rows"),
           "errors": {k: v.get("error", {}).get("reason") for k, v in bad.items() if isinstance(v, dict)},
           "undoDepth": len(sb.undo_stack), "atomic": u02_atomic})
    EXTRAS["unicode_boundary_static"] = {
        "singleGroup": l1, "multiGroup": l2,
        "textState": text_state, "rowsAfterClear": sb.table_layout().get("rows"),
        "typeMismatchIssues": (type_mismatch.get("error", {}).get("details") or {}).get("issues"),
        "boundaryStatic": EXTRAS.pop("boundary", {}),
    }


def run_capabilities(schema):
    profile = c04_profile_info()
    cap = c04_capability_report()
    cap2 = c04_capability_report()
    ext = c04_unverified_external_report()
    statuses = {c["id"]: c["status"] for c in cap.get("capabilities", [])}
    a01_ok = (profile.get("profileId") == "prism-c04-headless"
              and profile.get("task") == "EXT-C04"
              and profile.get("catalogId") == "C04"
              and profile.get("gapCardId") == "GAP-EXT-prism-C04-macos-arm64"
              and cap.get("total") == 7
              and cap.get("summary") == {"supported": 3, "limited_degradation": 0,
                                         "unsupported": 2, "unverified_external": 2}
              and statuses.get("C04_grouped_table_replicate_subcolumns") == "supported"
              and statuses.get("C04_xy_table_row_pairing") == "supported"
              and statuses.get("C04_paired_mapping_validation_rejects_misalignment") == "supported"
              and statuses.get("prism_native_pzfx_exchange") == "unsupported"
              and statuses.get("prism_gui_drag_ime_clipboard_export") == "unsupported"
              and statuses.get("prism_grouped_xy_subcolumns_desktop_parity") == "unverified_external"
              and statuses.get("prism_paired_statistics_numeric") == "unverified_external"
              and cap == cap2
              and ext.get("verified") is False
              and ext.get("profileId") == "prism-c04-headless"
              and all(v is False for v in ext.get("features", {}).values())
              and "not launch" in ext.get("noLaunchStatement", "").lower()
              and "internal headless" in cap.get("disclaimer", "").lower())
    check("A01_c04_capabilities_profile_and_external_unverified_report", a01_ok,
          {"profile": profile, "summary": cap.get("summary"),
           "statuses": statuses, "externalVerified": ext.get("verified"),
           "externalFeatures": ext.get("features")})
    EXTRAS["capabilities_external"] = {
        "profile": profile, "capabilityReport": cap,
        "unverifiedExternalReport": ext,
    }


def run_error_schema_check(schema):
    invalid = []
    for item in ALL_ERRORS:
        resp = item["response"]
        errs = vdef(schema, "ErrorResponse", resp)
        if errs:
            invalid.append({"tag": item["tag"], "errors": errs[:3]})
    codes = sorted(set((item["response"].get("error") or {}).get("reason")
                       for item in ALL_ERRORS))
    ok = len(ALL_ERRORS) >= 20 and not invalid
    check("B05_all_recorded_errors_pact_1_0_0_error_response_schema_valid", ok,
          {"errorCount": len(ALL_ERRORS), "invalid": invalid[:5],
           "reasons": codes})
    if isinstance(EXTRAS.get("snapshot_undo_errors"), dict):
        EXTRAS["snapshot_undo_errors"]["errorSchema"] = {
            "count": len(ALL_ERRORS), "invalid": invalid,
            "reasons": codes, "schemaValid": not invalid,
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
    WORKDIR = workdir
    OUT_DIR = out_dir
    SCHEMA = load_schema()

    run_boundary(SCHEMA)
    run_grouped(SCHEMA)
    run_xy(SCHEMA)
    run_mapping_and_pairing(SCHEMA)
    run_snapshots_and_compat(SCHEMA)
    run_unicode_and_boundaries(SCHEMA)
    run_capabilities(SCHEMA)
    run_error_schema_check(SCHEMA)

    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-C04",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "C04 headless grouped/XY/replicate subcolumns, explicit mappings, pairing misalignment rejection, snapshots/undo/errors, capabilities/external report",
        "results": RESULTS,
    }
    (out_dir / "02-ext-c04-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scenario_files = [
        ("03-c04-grouped.json", "grouped", "C04 grouped table creation, subcolumn states and errors"),
        ("04-c04-xy-replicates.json", "xy_replicates", "C04 XY table, empty-X semantics, mapping and states"),
        ("05-c04-mapping-pairing-reject.json", "mapping_pairing", "C04 mapping reconstruction and paired-mapping rejection"),
        ("06-c04-snapshot-undo-errors.json", "snapshot_undo_errors", "C04 snapshots/reopen/undo/redo, legacy column compat and error schema"),
        ("07-c04-unicode-boundary-static.json", "unicode_boundary_static", "C04 Unicode/row/value boundaries and static checks"),
        ("08-c04-capabilities-external.json", "capabilities_external", "C04 capability profile and unverified external report"),
    ]
    for fname, key, scenario in scenario_files:
        (out_dir / fname).write_text(
            json.dumps({"task": "EXT-C04", "scenario": scenario, "result": EXTRAS.get(key, {})},
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY EXT-C04 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
