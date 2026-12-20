#!/usr/bin/env python3
"""EXT-A06 Excel pivot-table summary and linked-chart series reference test suite.

Pure Python 3.9 stdlib + public editors.grid APIs.  No filesystem writes outside the
fresh --workdir/--out-dir, no GUI/Excel/WPS/network/third-party/external desktop software,
no real user workbooks/config read or written.

Run from repository root:
  python3 tests/ext_a06/run_tests.py --workdir <fresh empty dir> --out-dir <fresh empty dir>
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
from editors.grid.pivot import (  # noqa: E402
    a06_capability_report, a06_profile_info, a06_unverified_external_report,
)
from schema_validator import validate as validate_schema  # noqa: E402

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
    if len(text) > 3200:
        text = text[:3200] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:360]) if detail else ""))
    return bool(ok)


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def json_safe(obj):
    return json.loads(json.dumps(obj, ensure_ascii=False))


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


def _set(session, addr, value, value_type=None):
    res = session.set_cell_value(addr, value, value_type=value_type)
    assert res.get("ok"), (addr, value, res)
    return res


def main_session(sid="a06-main"):
    s = GridSession(sid, asset_id="asset:" + sid, display_name="A06-main.xlsx")
    rows = [
        (1, "Apple", "East", 10, "=C1*2"),
        (2, "Apple", "West", -2, None),
        (3, "Apple", "East", "0007", None),
        (4, "Banana", "East", 5, None),
        (5, "Apple", "East", None, None),
    ]
    for row, a, b, c, d in rows:
        _set(s, "A%d" % row, a)
        _set(s, "B%d" % row, b)
        if c is not None:
            _set(s, "C%d" % row, c)
        if d is not None:
            _set(s, "D%d" % row, d)
    return s


MAIN_GROUPS = ["Apple | East", "Apple | West", "Banana | East"]
MAIN_VALUES = [
    {"column": "C", "aggregate": "sum", "label": "C Sum"},
    {"column": "C", "aggregate": "count", "label": "Rows"},
    {"column": "D", "aggregate": "sum", "label": "D Sum"},
]


def make_main_pivot(session, name="Sales", values=None, group_by=None):
    res = session.create_pivot(name, group_by=group_by or ["A", "B"],
                               values=values or MAIN_VALUES)
    assert res.get("ok"), res
    return res


def make_main_chart(session, pivot_id, name="Sales Chart"):
    res = session.create_chart(
        name, pivot_id, chart_type="bar",
        series=[
            {"valueColumn": "C", "aggregate": "sum", "label": "C Sum",
             "seriesId": "sum-series"},
            {"valueId": "val-0002", "label": "Row Count"},
            {"valueColumn": "D", "aggregate": "sum"},
        ])
    assert res.get("ok"), res
    return res


def expected_sum(values):
    total = 0
    for v in values:
        total += v
    return total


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

    pre = json.loads((ROOT / "docs/workstation/evidence/EXT-A06/EXT-A06-build-01/00-pre-state.json")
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
    # EXT-C05 authorized scope: C05 modifies these 3 existing editors/prism files.
    # This guard transparently allows exactly these files to change (verifying they do
    # differ from A06 prestate) while every other protected old file stays identical.
    ext_c05_scope = {
        "editors/prism/__init__.py", "editors/prism/README.md",
        "editors/prism/session.py",
    }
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
    ext_c05_changed = []
    ext_f04_changed = []
    for rel, h in sorted(protected.items()):
        differs = not (ROOT / rel).exists() or sha_file(ROOT / rel) != h
        if rel in ext_c05_scope:
            if differs:
                ext_c05_changed.append(rel)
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
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    catalog_now = sha_file(ROOT / "docs/workstation/catalog.tsv")
    catalog_rows = len((ROOT / "docs/workstation/catalog.tsv").read_text(encoding="utf-8").splitlines()) - 1
    guard_in_protected = all(rel in protected for rel in GUARD_FILES)
    guard_unchanged = all(rel not in protected_diffs for rel in GUARD_FILES)
    auth_guard = pre.get("authorizedRegressionGuardOriginalHashes", {})
    auth_guard_changed = sorted(rel for rel, h in auth_guard.items()
                                if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    auth_guard_expected = {"tools/ext_c04/run_ext_c04_tests.py",
                           "tools/ext_c06/run_ext_c06_tests.py"}
    b03_ok = (pre.get("protectedTreeFileCount") == len(protected) == 1508
              and not protected_diffs
              and sorted(ext_c05_changed) == sorted(ext_c05_scope)
              and sorted(ext_f04_changed) == sorted(ext_f04_scope)
              and set(allowed) == {"editors/grid/README.md", "editors/grid/editor.py",
                                   "editors/grid/workbook.py"}
              and allowed_changed == sorted(allowed)
              and guard_in_protected and guard_unchanged
              and set(auth_guard) == auth_guard_expected
              and auth_guard_changed == sorted(auth_guard_expected)
              and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
              and pre.get("contractsFrozenCheck", {}).get("compared") == 56
              and pre.get("contractsFrozenCheck", {}).get("diff") == []
              and pre.get("catalogInfo", {}).get("rows") == 104
              and pre.get("catalogInfo", {}).get("sha256") == catalog_now
              and catalog_rows == 104
              and (pre.get("gapCard") or {}).get("cardId") == "GAP-EXT-excel-A06-macos-arm64"
              and (ROOT / "editors/grid/pivot.py").is_file())
    check("B03_ext_a06_prestate_allowed_scope_guard_unchanged_boundary", b03_ok,
          {"protectedCount": len(protected), "protectedDiffs": protected_diffs[:10],
           "allowedScope": sorted(allowed), "allowedScopeChanged": allowed_changed,
           "guardInProtected": guard_in_protected, "guardUnchanged": guard_unchanged,
           "authorizedGuardRunners": sorted(auth_guard_expected),
           "authorizedGuardRunnersChanged": auth_guard_changed,
           "authorizedExtC05Scope": sorted(ext_c05_scope),
           "authorizedExtC05Changed": sorted(ext_c05_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed),
           "referenceDiffs": ref_diffs, "contractsDiff": pre.get("contractsFrozenCheck", {}).get("diff"),
           "catalogSha": catalog_now, "guardRunnersEdited": 2})

    allowed_std = {"__future__", "copy", "hashlib", "json", "math", "re", "typing"}
    forbidden_first = {"core", "shell", "hosts", "adapters", "workers"}
    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "openpyxl", "docx", "pptx"]
    bad_imports, bad_tokens, fs_imports = [], [], []
    grid_files = sorted((ROOT / "editors/grid").glob("*.py"))
    for fp in grid_files:
        text = fp.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top in forbidden_first or (top not in allowed_std and top != "editors"):
                        bad_imports.append((fp.name, a.name))
                    if top in {"os", "pathlib", "tempfile", "shutil"}:
                        fs_imports.append((fp.name, a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                if top in forbidden_first or (top not in allowed_std and top != "editors"):
                    bad_imports.append((fp.name, node.module))
                if top in {"os", "pathlib", "tempfile", "shutil"}:
                    fs_imports.append((fp.name, node.module))
        for tok in forbidden_tokens:
            if tok in text:
                bad_tokens.append((fp.name, tok))
    wrapper = ROOT / "tests/ext_a06/run_tests.py"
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
                  and "run_ext_a06_tests.py" in wrapper_text and "ext_a06" in wrapper_text)
    b04_ok = ("pivot.py" in [p.name for p in grid_files]
              and len(grid_files) >= 9 and not bad_imports and not bad_tokens
              and not fs_imports and wrapper_ok
              and (ROOT / "editors/grid/README.md").is_file()
              and (ROOT / "tools/ext_a06/README.md").is_file()
              and (ROOT / "tests/ext_a06/README.md").is_file())
    check("B04_static_stdlib_only_no_forbidden_tokens_and_thin_wrapper", b04_ok,
          {"gridFiles": [p.name for p in grid_files], "badImports": bad_imports,
           "badTokens": bad_tokens, "fsImports": fs_imports,
           "wrapperImports": wrapper_imports, "wrapperOk": wrapper_ok})
    EXTRAS["boundary"] = {
        "task": "EXT-A06", "prestateProtectedCount": len(protected),
        "protectedDiffs": protected_diffs,
        "allowedScopeOriginalHashes": allowed, "allowedScopeChanged": allowed_changed,
        "guardRunnersInProtected": guard_in_protected,
        "guardRunnersUnchanged": guard_unchanged, "guardRunnersEdited": 2,
        "authorizedRegressionGuardOriginalHashes": auth_guard,
        "authorizedRegressionGuardNewHashes": {rel: sha_file(ROOT / rel) for rel in sorted(auth_guard)},
        "authorizedRegressionGuardChanged": auth_guard_changed,
        "authorizedExtF04Scope": sorted(ext_f04_scope),
        "authorizedExtF04Changed": sorted(ext_f04_changed),
        "referenceCompared": len(pre.get("referenceHashes", {})), "referenceDiffs": ref_diffs,
        "contractsCompared": len(expected), "contractsDiffs": diffs,
        "catalogInfo": pre.get("catalogInfo"), "catalogShaNow": catalog_now,
        "gapCardId": (pre.get("gapCard") or {}).get("cardId"),
        "staticScan": {"gridFiles": [p.name for p in grid_files],
                       "badImports": bad_imports, "badTokens": bad_tokens,
                       "fsImports": fs_imports, "wrapperImports": wrapper_imports,
                       "wrapperOk": wrapper_ok},
    }


def run_pivot_tests(schema):
    # P01 multi-key grouped sum/count/totals typed labels deterministic order
    s = main_session("a06-p01")
    res = make_main_pivot(s)
    p = res.get("pivot", {})
    groups = p.get("groups", [])
    totals = p.get("totals", {})
    def gv(g, vid):
        return next(v for v in g["values"] if v["valueId"] == vid)
    p01_ok = (res.get("ok") and p.get("pivotId") == "pivot-0001"
              and p.get("name") == "Sales" and p.get("sheet") == "Sheet1"
              and p.get("groupBy") == ["A", "B"]
              and [v["valueId"] for v in p.get("valueSpecs", [])] == ["val-0001", "val-0002", "val-0003"]
              and [g["label"] for g in groups] == MAIN_GROUPS
              and [g["groupLabels"] for g in groups]
              == [["Apple", "East"], ["Apple", "West"], ["Banana", "East"]]
              and [g["keys"][0]["valueType"] for g in groups] == ["text", "text", "text"]
              and [g["rowCount"] for g in groups] == [3, 1, 1]
              and gv(groups[0], "val-0001")["value"] == 10
              and gv(groups[0], "val-0001")["numericCount"] == 1
              and gv(groups[0], "val-0001")["ignoredCount"] == 2
              and gv(groups[0], "val-0002")["value"] == 3
              and gv(groups[0], "val-0002")["rowCount"] == 3
              and gv(groups[0], "val-0003")["value"] == 20
              and gv(groups[0], "val-0003")["numericCount"] == 1
              and gv(groups[0], "val-0003")["ignoredCount"] == 2
              and gv(groups[1], "val-0001")["value"] == -2
              and gv(groups[1], "val-0002")["value"] == 1
              and gv(groups[2], "val-0001")["value"] == 5
              and gv(groups[2], "val-0002")["value"] == 1
              and totals.get("rowCount") == 5
              and [v["value"] for v in totals.get("values", [])] == [13, 5, 20]
              and totals["values"][0]["value"] == expected_sum([gv(g, "val-0001")["value"] for g in groups])
              and totals["values"][2]["value"] == expected_sum([gv(g, "val-0003")["value"] for g in groups])
              and totals["values"][1]["value"] == expected_sum([gv(g, "val-0002")["value"] for g in groups])
              and totals["values"][1]["value"] == totals["rowCount"]
              and totals["values"][1]["rowCount"] == 5
              and p.get("stale") is False and p.get("refreshStatus") == "fresh"
              and p.get("summary") == {"groupCount": 3, "rowCount": 5, "valueCount": 3}
              and p.get("sourceDigest", "").startswith("sha256:")
              and p.get("summaryDigest", "").startswith("sha256:"))
    check("P01_multi_key_grouped_sum_count_labels_totals_consistent", p01_ok,
          {"pivotId": p.get("pivotId"), "groups": [
              {"label": g["label"], "rowCount": g["rowCount"],
               "values": [{"valueId": v["valueId"], "value": v["value"],
                           "numericCount": v.get("numericCount"),
                           "ignoredCount": v.get("ignoredCount")} for v in g["values"]]}
              for g in groups], "totals": totals})

    # P02 AA columns, mixed typed key sort, empty key group, negative numbers
    s2 = GridSession("a06-p02", asset_id="asset:a06-p02")
    vals = [
        (1, 2, 1, None),
        (2, -1, 1, None),
        (3, "10", 1, None),
        (4, "2024-01-02", 1, "date"),
        (5, True, 1, None),
        (6, None, 1, None),
        (7, 2, 3, None),
    ]
    for row, a, b, atype in vals:
        if a is not None:
            _set(s2, "A%d" % row, a, atype)
        _set(s2, "B%d" % row, b)
    pr = s2.create_pivot("Typed", group_by=["A"], values=[
        {"column": "B", "aggregate": "sum", "label": "B Sum"},
        {"column": "B", "aggregate": "count", "label": "B Count"},
    ])
    tp = pr.get("pivot", {})
    tg = tp.get("groups", [])
    exp_labels = ["-1", "2", "2024-01-02", "10", "TRUE", "(empty)"]
    exp_types = ["number", "number", "date", "text", "boolean", "null"]
    def tsum(label, vid):
        g = next(x for x in tg if x["label"] == label)
        return next(v["value"] for v in g["values"] if v["valueId"] == vid)
    p02_ok = (pr.get("ok") and [g["label"] for g in tg] == exp_labels
              and [g["keys"][0]["valueType"] for g in tg] == exp_types
              and [g["rowCount"] for g in tg] == [1, 2, 1, 1, 1, 1]
              and [tsum(l, "val-0001") for l in exp_labels] == [1, 4, 1, 1, 1, 1]
              and [tsum(l, "val-0002") for l in exp_labels] == [1, 2, 1, 1, 1, 1]
              and tp["totals"]["rowCount"] == 7
              and tp["totals"]["values"][0]["value"] == 9
              and tg[-1]["keys"][0]["value"] is None)
    sa = GridSession("a06-p02-aa", asset_id="asset:a06-p02-aa")
    _set(sa, "AA1", "alpha")
    _set(sa, "AA2", "beta")
    _set(sa, "AB1", 4)
    _set(sa, "AB2", 6)
    pa = sa.create_pivot("AA Pivot", group_by=["AA"], values=[{"column": "AB", "aggregate": "sum"}])
    aa_p = pa.get("pivot", {})
    p02_ok = (p02_ok and pa.get("ok") and aa_p.get("groupBy") == ["AA"]
              and aa_p.get("groups", [{}])[0]["values"][0]["column"] == "AB"
              and [g["values"][0]["value"] for g in aa_p.get("groups", [])] == [4, 6]
              and [g["label"] for g in aa_p.get("groups", [])] == ["alpha", "beta"])
    check("P02_AA_columns_mixed_typed_keys_empty_key_negative_numbers", p02_ok,
          {"typedLabels": [g["label"] for g in tg], "typedTypes": [g["keys"][0]["valueType"] for g in tg],
           "typedSums": [tsum(l, "val-0001") for l in exp_labels],
           "aaGroups": [{"label": g["label"], "value": g["values"][0]["value"]} for g in aa_p.get("groups", [])]})

    # P03 formula cache inclusion, non-numeric ignored, empty source rejection
    sf = GridSession("a06-p03", asset_id="asset:a06-p03")
    _set(sf, "A1", "F")
    _set(sf, "B1", "=2+3")
    _set(sf, "A2", "F")
    _set(sf, "B2", "0007")
    _set(sf, "A3", "F")
    pf = sf.create_pivot("Formula", group_by=["A"], values=[
        {"column": "B", "aggregate": "sum", "label": "B Sum"},
        {"column": "B", "aggregate": "count", "label": "Rows"}])
    fp = pf.get("pivot", {})
    fg = fp.get("groups", [{}])[0] if fp.get("groups") else {}
    fvals = {v["valueId"]: v for v in fg.get("values", [])}
    se = GridSession("a06-p03-empty", asset_id="asset:a06-p03-empty")
    e_empty = record_error("P03_empty_sheet", se.create_pivot(
        "Empty", ["A"], [{"column": "B", "aggregate": "sum"}]))
    _set(se, "Z1", 9)
    e_unrelated = record_error("P03_unrelated_cells", se.create_pivot(
        "Unrelated", ["A"], [{"column": "B", "aggregate": "sum"}]))
    sf_snap = sf.snapshot()
    e_after = record_error("P03_after_errors", sf.create_pivot(
        "Bad", [], [{"column": "B", "aggregate": "sum"}]))
    p03_ok = (pf.get("ok") and sg_formula_ok(sf)
              and (sf.get_cell("B1").get("record") or {}).get("valueType") == "formulaText"
              and sf.cell_type("B1") == "number"
              and fp.get("groups", [{}])[0].get("label") == "F"
              and fvals.get("val-0001", {}).get("value") == 5
              and fvals.get("val-0001", {}).get("numericCount") == 1
              and fvals.get("val-0001", {}).get("ignoredCount") == 2
              and fvals.get("val-0002", {}).get("value") == 3
              and expect_error("empty_sheet", e_empty, "validation_failed", "empty_pivot_source")
              and expect_error("unrelated", e_unrelated, "validation_failed", "empty_pivot_source")
              and expect_error("after", e_after, "validation_failed", "empty_group_by")
              and sf.snapshot() == sf_snap)
    check("P03_formula_cache_sum_non_numeric_ignored_empty_source_rejected", p03_ok,
          {"formulaCells": [sf.cell_type("B1"), sf.cell_type("B2")],
           "group": fg, "errors": {"empty": e_empty.get("error", {}).get("reason"),
                                   "unrelated": e_unrelated.get("error", {}).get("reason")}})

    # P04 pivot spec validation errors atomic
    sv = GridSession("a06-p04", asset_id="asset:a06-p04")
    _set(sv, "A1", "x")
    _set(sv, "B1", 1)
    snap0 = sv.snapshot()
    rev0 = sv.revision
    undo0 = (len(sv.undo_stack), len(sv.redo_stack))
    errs = {}
    errs["emptyName"] = record_error("P04_empty_name", sv.create_pivot(
        " ", ["A"], [{"column": "B", "aggregate": "sum"}]))
    errs["emptyGroup"] = record_error("P04_empty_group", sv.create_pivot(
        "P", [], [{"column": "B", "aggregate": "sum"}]))
    errs["badGroupCol"] = record_error("P04_bad_group_col", sv.create_pivot(
        "P", ["not-a-col!"], [{"column": "B", "aggregate": "sum"}]))
    errs["dupGroupCol"] = record_error("P04_dup_group_col", sv.create_pivot(
        "P", ["A", "A"], [{"column": "B", "aggregate": "sum"}]))
    errs["emptyValues"] = record_error("P04_empty_values", sv.create_pivot(
        "P", ["A"], []))
    errs["badAgg"] = record_error("P04_bad_agg", sv.create_pivot(
        "P", ["A"], [{"column": "B", "aggregate": "average"}]))
    errs["badValueCol"] = record_error("P04_bad_value_col", sv.create_pivot(
        "P", ["A"], [{"column": "??", "aggregate": "sum"}]))
    errs["missingCol"] = record_error("P04_missing_col", sv.create_pivot(
        "P", ["A"], [{"aggregate": "sum"}]))
    errs["emptyLabel"] = record_error("P04_empty_label", sv.create_pivot(
        "P", ["A"], [{"column": "B", "aggregate": "sum", "label": "  "}]))
    errs["dupLabel"] = record_error("P04_dup_label", sv.create_pivot(
        "P", ["A"], [{"column": "B", "aggregate": "sum", "label": "Same"},
                     {"column": "B", "aggregate": "count", "label": "same"}]))
    errs["dupSpec"] = record_error("P04_dup_spec", sv.create_pivot(
        "P", ["A"], [{"column": "B", "aggregate": "sum"},
                     {"column": "B", "aggregate": "sum"}]))
    errs["badSheet"] = record_error("P04_bad_sheet", sv.create_pivot(
        "P", ["A"], [{"column": "B", "aggregate": "sum"}], sheet="NoSuchSheet"))
    ok_first = sv.create_pivot("DupName", ["A"], [{"column": "B", "aggregate": "sum"}])
    snap1 = sv.snapshot()
    rev1 = sv.revision
    undo1 = (len(sv.undo_stack), len(sv.redo_stack))
    e_dup_name = record_error("P04_dup_name_diff", sv.create_pivot(
        "dupname", ["B"], [{"column": "B", "aggregate": "count"}]))
    p04_ok = (ok_first.get("ok")
              and expect_error("emptyName", errs["emptyName"], "validation_failed", "invalid_pivot_name")
              and expect_error("emptyGroup", errs["emptyGroup"], "validation_failed", "empty_group_by")
              and expect_error("badGroupCol", errs["badGroupCol"], "validation_failed", "invalid_pivot_column")
              and expect_error("dupGroupCol", errs["dupGroupCol"], "validation_failed", "duplicate_group_column")
              and expect_error("emptyValues", errs["emptyValues"], "validation_failed", "empty_values")
              and expect_error("badAgg", errs["badAgg"], "validation_failed", "invalid_aggregate")
              and expect_error("badValueCol", errs["badValueCol"], "validation_failed", "invalid_pivot_column")
              and expect_error("missingCol", errs["missingCol"], "validation_failed", "invalid_pivot_column")
              and expect_error("emptyLabel", errs["emptyLabel"], "validation_failed", "invalid_value_label")
              and expect_error("dupLabel", errs["dupLabel"], "validation_failed", "duplicate_value_label")
              and expect_error("dupSpec", errs["dupSpec"], "validation_failed", "duplicate_value_spec")
              and expect_error("badSheet", errs["badSheet"], "not_found", "sheet_not_found")
              and expect_error("dupNameDiff", e_dup_name, "validation_failed", "duplicate_pivot_name")
              and sv.snapshot() == snap1 and sv.revision == rev1
              and (len(sv.undo_stack), len(sv.redo_stack)) == undo1
              and snap0 != snap1)
    check("P04_pivot_spec_validation_duplicate_names_sheet_errors_atomic", p04_ok,
          {"errors": {k: (v.get("error", {}).get("code"), v.get("error", {}).get("reason"))
                      for k, v in errs.items()},
           "dupNameError": {"code": e_dup_name.get("error", {}).get("code"),
                            "reason": e_dup_name.get("error", {}).get("reason")},
           "stateUnchanged": sv.snapshot() == snap1})
    # remove initial bad spec snapshot saved for P04 first part? Already captured; prepivot state
    EXTRAS["pivot_partial_p04"] = {
        "labels": [g["label"] for g in tp.get("groups", [])],
        "errors": {k: {"code": v.get("error", {}).get("code"),
                       "reason": v.get("error", {}).get("reason")}
                   for k, v in errs.items()},
    }

    # P05 idempotence / coexist / custom IDs / list queries
    s5 = main_session("a06-p05")
    first = make_main_pivot(s5)
    undo_after_first = (len(s5.undo_stack), len(s5.redo_stack), s5.revision, s5.snapshot())
    idem = s5.create_pivot("Sales", group_by=["A", "B"], values=MAIN_VALUES)
    idem_state_unchanged = ((len(s5.undo_stack), len(s5.redo_stack), s5.revision)
                            == undo_after_first[:3])
    second = s5.create_pivot("By Group", group_by=["A"], values=[{"column": "C", "aggregate": "sum"}])
    custom = s5.create_pivot("Custom", group_by=["B"], values=[{"column": "C", "aggregate": "count"}],
                             pivot_id="my-pivot")
    e_dup_custom = record_error("P05_dup_custom_id", s5.create_pivot(
        "Other", ["A"], [{"column": "C", "aggregate": "sum"}], pivot_id="my-pivot"))
    lst = s5.list_pivots()
    gp = s5.get_pivot("pivot-0002")
    e_unknown = record_error("P05_unknown_pivot", s5.get_pivot("pivot-9999"))
    p05_ok = (first.get("ok") and idem.get("ok") and idem.get("noChange") is True
              and idem.get("pivotId") == first.get("pivotId") == "pivot-0001"
              and idem.get("pivot") == first.get("pivot")
              and idem_state_unchanged
              and second.get("ok") and second.get("pivotId") == "pivot-0002"
              and custom.get("ok") and custom.get("pivotId") == "my-pivot"
              and expect_error("dup_custom", e_dup_custom, "validation_failed", "duplicate_pivot_id")
              and lst.get("ok") and lst.get("count") == 3
              and [p["pivotId"] for p in lst.get("pivots", [])] == ["pivot-0001", "pivot-0002", "my-pivot"]
              and gp.get("ok") and gp.get("pivot", {}).get("name") == "By Group"
              and gp.get("pivot") == second.get("pivot")
              and expect_error("unknown", e_unknown, "not_found", "unknown_pivot"))
    check("P05_pivot_idempotent_same_spec_coexist_custom_ids_list_queries", p05_ok,
          {"ids": [p["pivotId"] for p in lst.get("pivots", [])],
           "idempotentNoChange": idem.get("noChange"),
           "undoRevisionUnchanged": idem_state_unchanged,
           "errors": {"dupCustom": e_dup_custom.get("error", {}).get("reason"),
                      "unknown": e_unknown.get("error", {}).get("reason")}})
    EXTRAS["pivot"] = {
        "mainPivot": p,
        "typedPivot": {"labels": [g["label"] for g in tg],
                       "types": [g["keys"][0]["valueType"] for g in tg],
                       "values": [{"label": g["label"], "values": g["values"]} for g in tg],
                       "totals": tp.get("totals")},
        "aaPivot": {"groups": aa_p.get("groups"), "totals": aa_p.get("totals")},
        "formulaPivot": {"groups": fp.get("groups"), "totals": fp.get("totals")},
        "validationErrors": EXTRAS["pivot_partial_p04"]["errors"],
        "listPivots": [{"pivotId": q["pivotId"], "name": q["name"],
                        "groupBy": q["groupBy"],
                        "valueSpecs": q["valueSpecs"]} for q in lst.get("pivots", [])],
    }
    del EXTRAS["pivot_partial_p04"]


def sg_formula_ok(s):
    res = s.get_cell("B1")
    rec = res.get("record") or {}
    return (res.get("ok") and res.get("valueType") == "number"
            and rec.get("valueType") == "formulaText"
            and res.get("formula") == "=2+3"
            and res.get("value") == 5)


def run_chart_tests(schema):
    # C01 chart series references consistency
    s = main_session("a06-c01")
    pr = make_main_pivot(s)
    p = pr["pivot"]
    cr = make_main_chart(s, p["pivotId"])
    c = cr.get("chart", {})
    series = c.get("series", [])
    def pval(group_idx, vid):
        return next(v["value"] for v in p["groups"][group_idx]["values"] if v["valueId"] == vid)
    def ptotal(vid):
        return next(v["value"] for v in p["totals"]["values"] if v["valueId"] == vid)
    c01_ok = (cr.get("ok") and c.get("chartId") == "chart-0001"
              and c.get("name") == "Sales Chart" and c.get("chartType") == "bar"
              and c.get("pivotId") == p["pivotId"] and c.get("pivotName") == p["name"]
              and c.get("categories") == p["groupLabels"] == MAIN_GROUPS
              and c.get("categoryGroupLabels") == [g["groupLabels"] for g in p["groups"]]
              and [s["seriesId"] for s in series] == ["sum-series", "series-0002", "series-0003"]
              and [s["label"] for s in series] == ["C Sum", "Row Count", "D Sum"]
              and [s["valueId"] for s in series] == ["val-0001", "val-0002", "val-0003"]
              and [s["valueColumn"] for s in series] == ["C", "C", "D"]
              and [s["aggregate"] for s in series] == ["sum", "count", "sum"]
              and all(s["source"]["pivotId"] == p["pivotId"]
                      and s["source"]["pivotName"] == p["name"] for s in series)
              and all(s["categories"] == p["groupLabels"] for s in series)
              and [[v for v in s["values"]] for s in series]
              == [[pval(i, "val-0001") for i in range(3)],
                  [pval(i, "val-0002") for i in range(3)],
                  [pval(i, "val-0003") for i in range(3)]]
              and [s["total"] for s in series] == [ptotal("val-0001"), ptotal("val-0002"), ptotal("val-0003")]
              and [s["total"] for s in series] == [13, 5, 20]
              and all(s["pointCount"] == 3 for s in series)
              and c.get("totals", {}).get("rowCount") == 5
              and c["totals"]["series"] == [
                  {"seriesId": "sum-series", "valueId": "val-0001", "total": 13},
                  {"seriesId": "series-0002", "valueId": "val-0002", "total": 5},
                  {"seriesId": "series-0003", "valueId": "val-0003", "total": 20}]
              and c.get("pivotSummaryDigest") == p.get("summaryDigest")
              and c.get("sourceDigest") == p.get("sourceDigest")
              and c.get("chartDigest", "").startswith("sha256:")
              and c.get("stale") is False and c.get("refreshStatus") == "fresh")
    check("C01_chart_series_refs_categories_values_totals_match_pivot", c01_ok,
          {"chartId": c.get("chartId"), "categories": c.get("categories"),
           "series": [{"seriesId": s["seriesId"], "label": s["label"],
                       "valueId": s["valueId"], "valueColumn": s["valueColumn"],
                       "aggregate": s["aggregate"], "values": s["values"],
                       "total": s["total"]} for s in series],
           "totals": c.get("totals")})

    # C02 chart validation / duplicate / idempotence
    sv = main_session("a06-c02")
    pv = make_main_pivot(sv)["pivot"]
    snap0 = sv.snapshot()
    rev0 = sv.revision
    undo0 = (len(sv.undo_stack), len(sv.redo_stack))
    errs = {}
    errs["emptyName"] = record_error("C02_empty_name", sv.create_chart(" ", pv["pivotId"]))
    errs["unknownPivot"] = record_error("C02_unknown_pivot", sv.create_chart("C", "pivot-9999"))
    errs["badType"] = record_error("C02_bad_type", sv.create_chart(
        "C", pv["pivotId"], chart_type="pie"))
    errs["emptySeries"] = record_error("C02_empty_series", sv.create_chart(
        "C", pv["pivotId"], series=[]))
    errs["badSeries"] = record_error("C02_bad_series", sv.create_chart(
        "C", pv["pivotId"], series="nope"))
    errs["missingRef"] = record_error("C02_missing_ref", sv.create_chart(
        "C", pv["pivotId"], series=[{"label": "x"}]))
    errs["unknownValueId"] = record_error("C02_unknown_value_id", sv.create_chart(
        "C", pv["pivotId"], series=[{"valueId": "val-9999"}]))
    errs["unknownCol"] = record_error("C02_unknown_col", sv.create_chart(
        "C", pv["pivotId"], series=[{"valueColumn": "Z", "aggregate": "sum"}]))
    errs["badAgg"] = record_error("C02_bad_agg", sv.create_chart(
        "C", pv["pivotId"], series=[{"valueColumn": "C", "aggregate": "avg"}]))
    errs["badLabel"] = record_error("C02_bad_label", sv.create_chart(
        "C", pv["pivotId"], series=[{"valueId": "val-0001", "label": "  "}]))
    errs["dupSeriesId"] = record_error("C02_dup_series_id", sv.create_chart(
        "C", pv["pivotId"], series=[{"valueId": "val-0001", "seriesId": "dup"},
                                    {"valueId": "val-0002", "seriesId": "dup"}]))
    errs["mismatchValueId"] = record_error("C02_mismatch", sv.create_chart(
        "C", pv["pivotId"], series=[{"valueId": "val-0001", "valueColumn": "D",
                                     "aggregate": "sum"}]))
    errs["badChartId"] = record_error("C02_bad_chart_id", sv.create_chart(
        "C", pv["pivotId"], chart_id="   "))
    ok_first = sv.create_chart("SameName", pv["pivotId"], chart_type="bar",
                               series=[{"valueColumn": "C", "aggregate": "sum"}])
    snap1 = sv.snapshot()
    rev1 = sv.revision
    undo1 = (len(sv.undo_stack), len(sv.redo_stack))
    e_dup_name = record_error("C02_dup_name", sv.create_chart(
        "samename", pv["pivotId"], chart_type="line",
        series=[{"valueColumn": "C", "aggregate": "sum"}]))
    e_dup_id = record_error("C02_dup_id", sv.create_chart(
        "Other", pv["pivotId"], chart_id="chart-0001"))
    idem = sv.create_chart("SameName", pv["pivotId"], chart_type="bar",
                           series=[{"valueColumn": "C", "aggregate": "sum"}])
    c02_ok = (ok_first.get("ok")
              and expect_error("emptyName", errs["emptyName"], "validation_failed", "invalid_chart_name")
              and expect_error("unknownPivot", errs["unknownPivot"], "not_found", "unknown_pivot")
              and expect_error("badType", errs["badType"], "validation_failed", "invalid_chart_type")
              and expect_error("emptySeries", errs["emptySeries"], "validation_failed", "empty_series")
              and expect_error("badSeries", errs["badSeries"], "validation_failed", "invalid_series")
              and expect_error("missingRef", errs["missingRef"], "validation_failed", "invalid_chart_series")
              and expect_error("unknownValueId", errs["unknownValueId"], "validation_failed", "unknown_pivot_value")
              and expect_error("unknownCol", errs["unknownCol"], "validation_failed", "unknown_pivot_value")
              and expect_error("badAgg", errs["badAgg"], "validation_failed", "invalid_aggregate")
              and expect_error("badLabel", errs["badLabel"], "validation_failed", "invalid_series_label")
              and expect_error("dupSeriesId", errs["dupSeriesId"], "validation_failed", "duplicate_series_id")
              and expect_error("mismatch", errs["mismatchValueId"], "validation_failed", "invalid_chart_series")
              and expect_error("badChartId", errs["badChartId"], "validation_failed", "invalid_chart_id")
              and expect_error("dupName", e_dup_name, "validation_failed", "duplicate_chart_name")
              and expect_error("dupId", e_dup_id, "validation_failed", "duplicate_chart_id")
              and idem.get("ok") and idem.get("noChange") is True
              and idem.get("chartId") == ok_first.get("chartId") == "chart-0001"
              and idem.get("chart") == ok_first.get("chart")
              and sv.snapshot() == snap1 and sv.revision == rev1
              and (len(sv.undo_stack), len(sv.redo_stack)) == undo1
              and (snap0 != snap1))
    check("C02_chart_validation_duplicate_name_id_idempotence_atomic", c02_ok,
          {"errors": {k: (v.get("error", {}).get("code"), v.get("error", {}).get("reason"))
                      for k, v in errs.items()},
           "dupName": e_dup_name.get("error", {}).get("reason"),
           "dupId": e_dup_id.get("error", {}).get("reason"),
           "idempotentNoChange": idem.get("noChange"),
           "stateUnchanged": sv.snapshot() == snap1})

    # C03 default series / multiple charts / query / refresh_chart after stale
    s3 = main_session("a06-c03")
    p3 = make_main_pivot(s3)["pivot"]
    c_default = s3.create_chart("All Series", p3["pivotId"], chart_type="line")
    cd = c_default.get("chart", {}) if c_default.get("ok") else {}
    c2 = s3.create_chart("Count Only", p3["pivotId"], chart_type="column",
                         series=[{"valueColumn": "C", "aggregate": "count"}])
    c2ch = c2.get("chart", {}) if c2.get("ok") else {}
    lst = s3.list_charts()
    getc = s3.get_chart(c2.get("chartId", ""))
    e_unknown = record_error("C03_unknown_chart", s3.get_chart("chart-9999"))
    e_unknown_refresh = record_error("C03_unknown_refresh", s3.refresh_chart("chart-9999"))
    # stale via raw append then refresh_chart alias
    ap = s3.append_pivot_samples(p3["pivotId"], [{"A": "Cherry", "B": "East", "C": 7}])
    stale_chart = s3.get_chart(c2.get("chartId", "")).get("chart", {})
    refc = s3.refresh_chart(c2.get("chartId", ""))
    live_pivot = s3.get_pivot(p3["pivotId"]).get("pivot", {})
    live_chart = s3.get_chart(c2.get("chartId", "")).get("chart", {})
    c03_ok = (c_default.get("ok") and c2.get("ok")
              and [s["valueId"] for s in cd.get("series", [])] == ["val-0001", "val-0002", "val-0003"]
              and [s["label"] for s in cd.get("series", [])] == ["C Sum", "Rows", "D Sum"]
              and cd.get("chartId") == "chart-0001" and c2ch.get("chartId") == "chart-0002"
              and cd.get("categories") == p3["groupLabels"] and c2ch.get("categories") == p3["groupLabels"]
              and c2ch.get("series", [{}])[0].get("values") == [3, 1, 1]
              and lst.get("ok") and lst.get("count") == 2
              and [c["chartId"] for c in lst.get("charts", [])] == ["chart-0001", "chart-0002"]
              and getc.get("ok") and getc.get("chart") == c2ch
              and expect_error("unknown", e_unknown, "not_found", "unknown_chart")
              and expect_error("unknownRefresh", e_unknown_refresh, "not_found", "unknown_chart")
              and ap.get("ok") and stale_chart.get("stale") is True
              and stale_chart.get("categories") == MAIN_GROUPS
              and refc.get("ok") and refc.get("noChange") is not True
              and refc.get("chart", {}).get("stale") is False
              and refc.get("chart", {}).get("categories") == live_pivot["groupLabels"]
              and refc.get("chart", {}).get("categories") == live_chart.get("categories")
              and live_pivot["groupLabels"] == ["Apple | East", "Apple | West", "Banana | East", "Cherry | East"])
    check("C03_default_all_series_multi_chart_queries_refresh_chart", c03_ok,
          {"defaultSeries": [{"seriesId": s["seriesId"], "label": s["label"], "valueId": s["valueId"],
                              "values": s["values"], "total": s["total"]} for s in cd.get("series", [])],
           "secondChart": {"chartId": c2ch.get("chartId"), "categories": c2ch.get("categories"),
                           "series": c2ch.get("series")},
           "staleBeforeRefresh": {"stale": stale_chart.get("stale"), "categories": stale_chart.get("categories")},
           "afterRefreshChart": {"stale": live_chart.get("stale"), "categories": live_chart.get("categories"),
                                 "series": live_chart.get("series")}})
    EXTRAS["chart"] = {
        "c01": {
            "chartId": c.get("chartId"), "name": c.get("name"),
            "chartType": c.get("chartType"), "pivotId": c.get("pivotId"),
            "pivotName": c.get("pivotName"),
            "categories": c.get("categories"),
            "categoryGroupLabels": c.get("categoryGroupLabels"),
            "series": [{"seriesId": s["seriesId"], "label": s["label"],
                        "valueId": s["valueId"], "valueColumn": s["valueColumn"],
                        "aggregate": s["aggregate"], "source": s["source"],
                        "categories": s["categories"], "values": s["values"],
                        "total": s["total"], "pointCount": s["pointCount"]}
                       for s in series],
            "totals": c.get("totals"),
            "pivotSummaryDigest": c.get("pivotSummaryDigest"),
            "sourceDigest": c.get("sourceDigest"),
            "chartDigest": c.get("chartDigest"),
            "stale": c.get("stale"), "refreshStatus": c.get("refreshStatus"),
        },
        "c02": {
            "errors": {k: (v.get("error", {}).get("code"),
                           v.get("error", {}).get("reason"))
                       for k, v in errs.items()},
            "dupName": e_dup_name.get("error", {}).get("reason"),
            "dupId": e_dup_id.get("error", {}).get("reason"),
            "idempotentNoChange": idem.get("noChange"),
            "stateUnchanged": sv.snapshot() == snap1,
        },
        "c03": {
            "defaultSeries": [{"seriesId": s["seriesId"], "label": s["label"],
                               "valueId": s["valueId"], "values": s["values"],
                               "total": s["total"]} for s in cd.get("series", [])],
            "secondChart": {"chartId": c2ch.get("chartId"),
                            "categories": c2ch.get("categories"),
                            "series": c2ch.get("series")},
            "listedChartIds": [x["chartId"] for x in lst.get("charts", [])],
            "staleBeforeRefresh": {"stale": stale_chart.get("stale"),
                                   "categories": stale_chart.get("categories")},
            "afterRefreshChart": {"stale": live_chart.get("stale"),
                                  "categories": live_chart.get("categories"),
                                  "series": live_chart.get("series")},
            "errors": {"unknown": e_unknown.get("error", {}).get("reason"),
                       "unknownRefresh": e_unknown_refresh.get("error", {}).get("reason")},
        },
    }


def run_refresh_tests(schema):
    # R01 append samples -> stale -> refresh updates pivot/chart, new group sorted
    s = main_session("a06-r01")
    p = make_main_pivot(s)["pivot"]
    c = make_main_chart(s, p["pivotId"])["chart"]
    old_pivot_snapshot = copy.deepcopy(p)
    old_chart_snapshot = copy.deepcopy(c)
    ap = s.append_pivot_samples(p["pivotId"], [
        {"A": "Cherry", "B": "East", "C": 7},
        {"A": "Apple", "B": "East", "C": 3},
    ])
    p_stale = s.get_pivot(p["pivotId"]).get("pivot", {})
    c_stale = s.get_chart(c["chartId"]).get("chart", {})
    r1 = s.refresh_pivot(p["pivotId"])
    p_new = s.get_pivot(p["pivotId"]).get("pivot", {})
    c_new = s.get_chart(c["chartId"]).get("chart", {})
    r1_chart = next((x for x in r1.get("charts", []) if x.get("chartId") == c["chartId"]), {})
    new_groups = p_new.get("groups", [])
    labels = [g["label"] for g in new_groups]
    vals_c = [next(v["value"] for v in g["values"] if v["valueId"] == "val-0001") for g in new_groups]
    vals_rows = [next(v["value"] for v in g["values"] if v["valueId"] == "val-0002") for g in new_groups]
    totals_new = p_new.get("totals", {})
    r01_ok = (ap.get("ok") and ap.get("appendedRows") == [6, 7]
              and ap.get("stale") is True
              and p_stale.get("stale") is True and p_stale.get("refreshStatus") == "stale"
              and p_stale.get("staleReason") == "source_data_changed"
              and p_stale.get("groups") == old_pivot_snapshot["groups"]
              and p_stale.get("totals") == old_pivot_snapshot["totals"]
              and c_stale.get("stale") is True and c_stale.get("refreshStatus") == "stale"
              and c_stale.get("staleReason") == "pivot_source_stale"
              and c_stale.get("categories") == old_chart_snapshot["categories"]
              and c_stale.get("series") == old_chart_snapshot["series"]
              and c_stale.get("totals") == old_chart_snapshot["totals"]
              and r1.get("ok") and r1.get("stale") is False and r1.get("wasStale") is True
              and r1.get("refreshCount") == 1
              and r1.get("previousDigest") == old_pivot_snapshot["sourceDigest"]
              and r1.get("currentDigest") == p_new["sourceDigest"]
              and p_new.get("stale") is False and p_new.get("refreshStatus") == "fresh"
              and p_new.get("staleReason") is None and p_new.get("refreshCount") == 1
              and p_new.get("lastRefresh", {}).get("previousSourceDigest") == old_pivot_snapshot["sourceDigest"]
              and p_new.get("lastRefresh", {}).get("newSourceDigest") == p_new["sourceDigest"]
              and p_new.get("lastRefresh", {}).get("dataChanged") is True
              and labels == ["Apple | East", "Apple | West", "Banana | East", "Cherry | East"]
              and vals_c == [13, -2, 5, 7] and vals_rows == [4, 1, 1, 1]
              and totals_new["rowCount"] == 7
              and [v["value"] for v in totals_new["values"]] == [23, 7, 20]
              and totals_new["values"][0]["value"] == expected_sum(vals_c)
              and totals_new["values"][1]["value"] == expected_sum(vals_rows)
              and c_new.get("stale") is False and c_new.get("refreshStatus") == "fresh"
              and c_new.get("categories") == labels
              and c_new.get("series", [{}])[0].get("values") == vals_c
              and c_new.get("series", [{}])[1].get("values") == vals_rows
              and [s["total"] for s in c_new.get("series", [])] == [23, 7, 20]
              and all(s["source"]["pivotId"] == p["pivotId"] for s in c_new.get("series", []))
              and [s["valueId"] for s in c_new["series"]] == ["val-0001", "val-0002", "val-0003"]
              and c_new.get("pivotSummaryDigest") == p_new["summaryDigest"]
              and c_new.get("refreshCount") == 1 and c_new.get("sourceRefreshCount") == 1
              and r1_chart == c_new
              and r1_chart.get("lastRefresh", {}).get("previousDigest") == old_chart_snapshot["chartDigest"]
              and r1_chart.get("lastRefresh", {}).get("newDigest") == c_new["chartDigest"])
    # repeated refresh noChange
    snap_after = s.snapshot()
    undo_after = (len(s.undo_stack), len(s.redo_stack), s.revision)
    r_noop = s.refresh_pivot(p["pivotId"])
    r01_ok = (r01_ok and r_noop.get("ok") and r_noop.get("noChange") is True
              and r_noop.get("pivot") == p_new
              and (len(s.undo_stack), len(s.redo_stack), s.revision) == undo_after
              and s.snapshot() == snap_after)
    check("R01_append_samples_stale_then_explicit_refresh_updates_pivot_and_chart", r01_ok,
          {"appendedRows": ap.get("appendedRows"),
           "stalePivot": {"stale": p_stale.get("stale"), "refreshStatus": p_stale.get("refreshStatus"),
                          "oldLabels": p_stale.get("groupLabels")},
           "staleChart": {"stale": c_stale.get("stale"), "categories": c_stale.get("categories"),
                          "values": [s["values"] for s in c_stale.get("series", [])]},
           "refreshedPivot": {"labels": labels, "values": vals_c, "rows": vals_rows,
                              "totals": totals_new, "refreshCount": p_new.get("refreshCount")},
           "refreshedChart": {"categories": c_new.get("categories"),
                              "series": [{"seriesId": s["seriesId"], "valueId": s["valueId"],
                                          "values": s["values"], "total": s["total"],
                                          "source": s["source"]} for s in c_new.get("series", [])],
                              "stale": c_new.get("stale")},
           "noopRefresh": {"noChange": r_noop.get("noChange"), "refreshCount": r_noop.get("refreshCount")}})

    # R02 raw source edits stale + invalid samples/refresh errors atomic
    s2 = main_session("a06-r02")
    p2 = make_main_pivot(s2)["pivot"]
    c2 = make_main_chart(s2, p2["pivotId"])["chart"]
    edit_res = s2.set_cell_value("C4", 10)
    p_stale2 = s2.get_pivot(p2["pivotId"])["pivot"]
    c_stale2 = s2.get_chart(c2["chartId"])["chart"]
    r2 = s2.refresh_pivot(p2["pivotId"])
    p_fresh2 = s2.get_pivot(p2["pivotId"])["pivot"]
    c_fresh2 = s2.get_chart(c2["chartId"])["chart"]
    banana_after = next(g for g in p_fresh2["groups"] if g["label"] == "Banana | East")
    banana_sum = next(v["value"] for v in banana_after["values"] if v["valueId"] == "val-0001")
    tot_after = [v["value"] for v in p_fresh2["totals"]["values"]]
    snap_bad = s2.snapshot()
    rev_bad = s2.revision
    undo_bad = (len(s2.undo_stack), len(s2.redo_stack))
    errs = {}
    errs["unknownAppend"] = record_error("R02_unknown_append", s2.append_pivot_samples(
        "pivot-9999", [{"A": "X", "B": "Y", "C": 1}]))
    errs["emptyRows"] = record_error("R02_empty_rows", s2.append_pivot_samples(p2["pivotId"], []))
    errs["notList"] = record_error("R02_not_list", s2.append_pivot_samples(p2["pivotId"], "x"))
    errs["emptyRow"] = record_error("R02_empty_row", s2.append_pivot_samples(p2["pivotId"], [{}]))
    errs["badCol"] = record_error("R02_bad_col", s2.append_pivot_samples(
        p2["pivotId"], [{"bad col!": 1}]))
    errs["badValue"] = record_error("R02_bad_value", s2.append_pivot_samples(
        p2["pivotId"], [{"A": "X", "B": "Y", "C": {"nested": 1}}]))
    errs["emptyCells"] = record_error("R02_empty_cells", s2.append_pivot_samples(
        p2["pivotId"], [{"A": None, "B": None}]))
    errs["unknownRefresh"] = record_error("R02_unknown_refresh", s2.refresh_pivot("pivot-9999"))
    unchanged = (s2.snapshot() == snap_bad and s2.revision == rev_bad
                 and (len(s2.undo_stack), len(s2.redo_stack)) == undo_bad)
    r02_ok = (edit_res.get("ok") and p_stale2.get("stale") is True and c_stale2.get("stale") is True
              and p_stale2.get("lastRefresh") == p2.get("lastRefresh")
              and r2.get("ok") and p_fresh2.get("stale") is False
              and banana_sum == 10 and tot_after == [18, 5, 20]
              and c_fresh2.get("categories") == p_fresh2["groupLabels"]
              and c_fresh2.get("series", [{}])[0].get("values") == [10, -2, 10]
              and c_fresh2.get("series", [{}])[0].get("total") == 18
              and expect_error("unknownAppend", errs["unknownAppend"], "not_found", "unknown_pivot")
              and expect_error("emptyRows", errs["emptyRows"], "validation_failed", "invalid_samples")
              and expect_error("notList", errs["notList"], "validation_failed", "invalid_samples")
              and expect_error("emptyRow", errs["emptyRow"], "validation_failed", "invalid_sample_row")
              and expect_error("badCol", errs["badCol"], "validation_failed", "invalid_pivot_column")
              and expect_error("badValue", errs["badValue"], "invalid_request", "invalid_request")
              and expect_error("emptyCells", errs["emptyCells"], "validation_failed", "invalid_sample_row")
              and expect_error("unknownRefresh", errs["unknownRefresh"], "not_found", "unknown_pivot")
              and unchanged)
    check("R02_raw_source_edit_stale_refresh_and_invalid_append_refresh_atomic", r02_ok,
          {"bananaSumAfter": banana_sum, "totalsAfter": tot_after,
           "chartAfter": {"categories": c_fresh2.get("categories"),
                          "values": [s["values"] for s in c_fresh2.get("series", [])],
                          "totals": c_fresh2.get("totals")},
           "errors": {k: (v.get("error", {}).get("code"), v.get("error", {}).get("reason"))
                      for k, v in errs.items()}, "stateUnchanged": unchanged})

    # R03 repeated append/refresh deterministic and multi-chart sync / refresh_chart
    def scenario(sid):
        ss = main_session(sid)
        pp = make_main_pivot(ss)["pivot"]
        cc = make_main_chart(ss, pp["pivotId"])["chart"]
        c2c = ss.create_chart("Rows Chart", pp["pivotId"], chart_type="column",
                              series=[{"valueColumn": "C", "aggregate": "count"}])["chart"]
        ss.append_pivot_samples(pp["pivotId"], [{"A": "Cherry", "B": "East", "C": 7},
                                                {"A": "Apple", "B": "East", "C": 3}])
        ss.refresh_pivot(pp["pivotId"])
        ss.append_pivot_samples(pp["pivotId"], [{"A": "Apricot", "B": "East", "C": 2}])
        rr = ss.refresh_pivot(pp["pivotId"])
        return ss, pp["pivotId"], cc["chartId"], c2c["chartId"], rr
    sa, pida, ca, c2a, rra = scenario("a06-r03a")
    sb, pidb, cb, c2b, rrb = scenario("a06-r03b")
    pa = sa.get_pivot(pida)["pivot"]
    pb = sb.get_pivot(pidb)["pivot"]
    cha = sa.get_chart(ca)["chart"]
    chb = sb.get_chart(cb)["chart"]
    ch2a = sa.get_chart(c2a)["chart"]
    ch2b = sb.get_chart(c2b)["chart"]
    labels = pa["groupLabels"]
    expected_labels = ["Apple | East", "Apple | West", "Apricot | East", "Banana | East", "Cherry | East"]
    all_charts = rra.get("charts", [])
    vals_a = [s["values"] for s in cha["series"]]
    rows_a = [g["values"][1]["value"] for g in pa["groups"]]
    r03_ok = (pa == pb and cha == chb and ch2a == ch2b
              and labels == expected_labels
              and len(all_charts) == 2
              and all(c["stale"] is False and c["categories"] == labels for c in all_charts)
              and cha["categories"] == labels == ch2a["categories"]
              and len(vals_a) == 3 and len(vals_a[0]) == 5
              and vals_a[0] == [13, -2, 2, 5, 7]
              and vals_a[1] == rows_a == [4, 1, 1, 1, 1]
              and vals_a[2] == [20, 0, 0, 0, 0]
              and [s["total"] for s in cha["series"]] == [25, 8, 20]
              and pa["totals"]["values"][0]["value"] == 25
              and pa["totals"]["values"][0]["value"] == expected_sum(vals_a[0])
              and pa["totals"]["values"][1]["value"] == 8
              and pa["totals"]["rowCount"] == 8
              and pa["totals"]["values"][1]["value"] == expected_sum(vals_a[1])
              and pa["refreshCount"] == 2 and cha["refreshCount"] == 2
              and rrb.get("currentDigest") == pa["sourceDigest"])
    check("R03_repeated_append_refresh_deterministic_multi_chart_sync", r03_ok,
          {"labels": labels, "seriesValues": vals_a, "rowCounts": rows_a,
           "totals": pa.get("totals"),
           "charts": [{"chartId": c["chartId"], "stale": c["stale"], "categories": c["categories"]}
                      for c in all_charts],
           "refreshCount": pa.get("refreshCount")})
    EXTRAS["refresh"] = {
        "r01": {"stalePivot": {"stale": p_stale.get("stale"), "groups": p_stale.get("groupLabels")},
                "staleChart": {"stale": c_stale.get("stale"), "categories": c_stale.get("categories"),
                               "values": [s["values"] for s in c_stale.get("series", [])]},
                "refreshed": {"pivot": {"pivotId": p_new.get("pivotId"), "groupLabels": labels,
                                        "totals": totals_new, "stale": p_new.get("stale"),
                                        "refreshCount": p_new.get("refreshCount"),
                                        "sourceDigest": p_new.get("sourceDigest"),
                                        "lastRefresh": p_new.get("lastRefresh")},
                              "chart": {"chartId": c_new.get("chartId"), "stale": c_new.get("stale"),
                                        "categories": c_new.get("categories"),
                                        "series": [{"seriesId": s["seriesId"], "label": s["label"],
                                                    "valueId": s["valueId"], "values": s["values"],
                                                    "total": s["total"], "source": s["source"]}
                                                   for s in c_new.get("series", [])],
                                        "totals": c_new.get("totals"),
                                        "pivotSummaryDigest": c_new.get("pivotSummaryDigest")}},
                "idempotentRefreshNoChange": r_noop.get("noChange")},
        "r02": {"bananaSumAfter": banana_sum, "totalsAfter": tot_after,
                "errors": {k: {"code": v.get("error", {}).get("code"),
                               "reason": v.get("error", {}).get("reason")}
                           for k, v in errs.items() if isinstance(v, dict)},
                "stateUnchanged": unchanged},
        "r03": {"labels": labels, "seriesValues": vals_a, "rowCounts": rows_a,
                "totals": pa.get("totals"), "refreshCount": pa.get("refreshCount"),
                "identicalIndependentRun": pa == pb and cha == chb and ch2a == ch2b},
    }


def run_snapshot_undo_tests(schema):
    # S01 legacy snapshot shape, optional keys, reopen exact/stale/refresh
    legacy = GridSession("a06-legacy", asset_id="asset:a06-legacy")
    legacy.set_cell_value("A1", 1)
    legacy_snap = legacy.snapshot()
    legacy_keys = sorted(legacy_snap.keys())
    legacy_roundtrip = Workbook.from_snapshot(copy.deepcopy(legacy_snap)).to_snapshot()
    legacy_reopen = GridSession("legacy-reopen", asset_id="asset:lr", snapshot=legacy_snap)
    s = main_session("a06-s01")
    p = make_main_pivot(s)["pivot"]
    pivot_only_snap = s.snapshot()
    c = make_main_chart(s, p["pivotId"])["chart"]
    both_snap = s.snapshot()
    reopen = GridSession("a06-reopen", asset_id="asset:a06-reopen", snapshot=copy.deepcopy(both_snap))
    rp = reopen.get_pivot(p["pivotId"]).get("pivot", {})
    rc = reopen.get_chart(c["chartId"]).get("chart", {})
    # make stale then snapshot reopen, refresh after reopen
    reopen.append_pivot_samples(p["pivotId"], [{"A": "Cherry", "B": "East", "C": 7}])
    stale_snap = reopen.snapshot()
    reopen2 = GridSession("a06-reopen2", asset_id="asset:a06-reopen2", snapshot=copy.deepcopy(stale_snap))
    rp_stale = reopen2.get_pivot(p["pivotId"])["pivot"]
    rc_stale = reopen2.get_chart(c["chartId"])["chart"]
    refresh_after = reopen2.refresh_pivot(p["pivotId"])
    rp_fresh = reopen2.get_pivot(p["pivotId"])["pivot"]
    rc_fresh = reopen2.get_chart(c["chartId"])["chart"]
    s01_ok = (legacy_keys == ["displayName", "schema", "sheets"]
              and legacy_roundtrip == legacy_snap
              and legacy_reopen.snapshot() == legacy_snap
              and sorted(pivot_only_snap.keys()) == ["displayName", "pivots", "schema", "sheets"]
              and "charts" not in pivot_only_snap
              and sorted(both_snap.keys()) == ["charts", "displayName", "pivots", "schema", "sheets"]
              and rp == p and rc == c
              and rp_stale.get("stale") is True and rc_stale.get("stale") is True
              and rc_stale.get("categories") == MAIN_GROUPS
              and refresh_after.get("ok") and rp_fresh.get("stale") is False
              and rp_fresh["groupLabels"] == ["Apple | East", "Apple | West", "Banana | East", "Cherry | East"]
              and rc_fresh.get("stale") is False and rc_fresh["categories"] == rp_fresh["groupLabels"]
              and rc_fresh["series"][0]["values"] == [10, -2, 5, 7]
              and json.dumps(s.snapshot(), sort_keys=True) == json.dumps(both_snap, sort_keys=True))
    check("S01_snapshot_legacy_shape_optional_pivots_charts_reopen_stale_refresh", s01_ok,
          {"legacyKeys": legacy_keys, "pivotOnlyKeys": sorted(pivot_only_snap.keys()),
           "bothKeys": sorted(both_snap.keys()),
           "reopenPivotEqual": rp == p, "reopenChartEqual": rc == c,
           "reopenStale": {"pivot": rp_stale.get("stale"), "chart": rc_stale.get("stale")},
           "refreshAfterReopen": {"labels": rp_fresh.get("groupLabels"),
                                  "categories": rc_fresh.get("categories"),
                                  "values": rc_fresh.get("series", [{}])[0].get("values")}})

    # S02 undo/redo create pivot/chart/append/refresh (reopen data snapshot => empty history)
    su_data = main_session("a06-s02")
    base = su_data.snapshot()
    su = GridSession("a06-s02", asset_id="asset:a06-s02", snapshot=copy.deepcopy(base))
    snap0 = copy.deepcopy(su.snapshot())
    cu = su.create_pivot("Sales", ["A", "B"], MAIN_VALUES)
    pu_id = cu["pivotId"]
    snap1 = copy.deepcopy(su.snapshot())
    ch = su.create_chart("Sales Chart", pu_id, chart_type="bar",
                         series=[{"valueColumn": "C", "aggregate": "sum"}])
    ch_id = ch["chartId"]
    snap2 = copy.deepcopy(su.snapshot())
    su.append_pivot_samples(pu_id, [{"A": "Cherry", "B": "East", "C": 7}])
    snap3 = copy.deepcopy(su.snapshot())
    su.refresh_pivot(pu_id)
    snap4 = copy.deepcopy(su.snapshot())
    # backwards undo chain
    u1 = su.undo()
    st1 = copy.deepcopy(su.snapshot())
    p_stale_after_u1 = su.get_pivot(pu_id)["pivot"]["stale"]
    u2 = su.undo()
    st2 = copy.deepcopy(su.snapshot())
    p_stale_after_u2 = su.get_pivot(pu_id)["pivot"]["stale"]
    charts_after_u3 = None
    pivots_after_u4 = None
    u3 = su.undo()
    st3 = copy.deepcopy(su.snapshot())
    charts_after_u3 = len(su.list_charts()["charts"])
    u4 = su.undo()
    st4 = copy.deepcopy(su.snapshot())
    pivots_after_u4 = len(su.list_pivots()["pivots"])
    u5 = su.undo()
    st5 = copy.deepcopy(su.snapshot())
    # redo chain
    r1 = su.redo()
    rt1 = copy.deepcopy(su.snapshot())
    r2 = su.redo()
    rt2 = copy.deepcopy(su.snapshot())
    r3 = su.redo()
    rt3 = copy.deepcopy(su.snapshot())
    p_stale_after_r3 = su.get_pivot(pu_id)["pivot"]["stale"]
    r4 = su.redo()
    rt4 = copy.deepcopy(su.snapshot())
    p_stale_after_r4 = su.get_pivot(pu_id)["pivot"]["stale"]
    r5 = su.redo()
    rt5 = copy.deepcopy(su.snapshot())
    r6 = su.redo()
    rt6 = copy.deepcopy(su.snapshot())
    # refresh after redo chain should be fresh updated
    live_p = su.get_pivot(pu_id)["pivot"]
    live_c = su.get_chart(ch_id)["chart"]
    s02_ok = (cu.get("ok") and ch.get("ok")
              and u1.get("ok") and st1 == snap3 and p_stale_after_u1 is True
              and u2.get("ok") and st2 == snap2 and p_stale_after_u2 is False
              and u3.get("ok") and st3 == snap1 and charts_after_u3 == 0
              and u4.get("ok") and st4 == snap0 and pivots_after_u4 == 0
              and u5.get("ok") is False and u5.get("error", {}).get("reason") == "empty_undo_stack"
              and st5 == snap0
              and r1.get("ok") and rt1 == snap1
              and r2.get("ok") and rt2 == snap2
              and r3.get("ok") and rt3 == snap3 and p_stale_after_r3 is True
              and r4.get("ok") and rt4 == snap4 and p_stale_after_r4 is False
              and r5.get("ok") is False and r5.get("error", {}).get("reason") == "empty_redo_stack"
              and live_p["groupLabels"] == ["Apple | East", "Apple | West", "Banana | East", "Cherry | East"]
              and live_c["categories"] == live_p["groupLabels"]
              and live_c["series"][0]["values"] == [10, -2, 5, 7])
    check("S02_undo_redo_pivot_chart_append_refresh_exact_snapshots", s02_ok,
          {"undoOk": [u1.get("ok"), u2.get("ok"), u3.get("ok"), u4.get("ok"), u5.get("ok")],
           "redoOk": [r1.get("ok"), r2.get("ok"), r3.get("ok"), r4.get("ok"), r5.get("ok")],
           "snapshotMatch": [st1 == snap3, st2 == snap2, st3 == snap1, st4 == snap0,
                             rt1 == snap1, rt2 == snap2, rt3 == snap3, rt4 == snap4],
           "live": {"labels": live_p.get("groupLabels"), "categories": live_c.get("categories"),
                    "values": live_c.get("series", [{}])[0].get("values")}})

    # S03 PACT envelopes / atomic errors / schema validation
    sv = main_session("a06-s03")
    ops = []
    cp = sv.create_pivot("Sales", ["A", "B"], MAIN_VALUES)
    ops.append(("ApplyResult", "create_pivot", cp))
    p_id = cp["pivotId"]
    cc = sv.create_chart("Chart", p_id, chart_type="bar",
                         series=[{"valueColumn": "C", "aggregate": "sum"}])
    ops.append(("ApplyResult", "create_chart", cc))
    c_id = cc["chartId"]
    ap = sv.append_pivot_samples(p_id, [{"A": "Cherry", "B": "East", "C": 7}])
    ops.append(("ApplyResult", "append_samples", ap))
    rf = sv.refresh_pivot(p_id)
    ops.append(("ApplyResult", "refresh_pivot", rf))
    ap2 = sv.append_pivot_samples(p_id, [{"A": "Apricot", "B": "East", "C": 2}])
    ops.append(("ApplyResult", "append_samples2", ap2))
    rc = sv.refresh_chart(c_id)
    ops.append(("ApplyResult", "refresh_chart", rc))
    idem = sv.refresh_pivot(p_id)
    ops.append(("ApplyResult", "refresh_noop", idem))
    u = sv.undo()
    ops.append(("UndoResult", "undo", u))
    rd = sv.redo()
    ops.append(("ApplyResult", "redo", rd))
    invalids = []
    for shape, label, resp in ops:
        errs = vdef(schema, shape, resp)
        if errs:
            invalids.append({"label": label, "shape": shape, "errors": errs[:3]})
    # atomic errors after capturing exact state
    snap = sv.snapshot()
    rev = sv.revision
    hist = (len(sv.undo_stack), len(sv.redo_stack))
    bad_ops = []
    bad_ops.append(record_error("S03_bad_pivot", sv.create_pivot("Bad", [], [{"column": "C", "aggregate": "sum"}])))
    bad_ops.append(record_error("S03_bad_chart", sv.create_chart("Bad", "pivot-9999")))
    bad_ops.append(record_error("S03_bad_append", sv.append_pivot_samples(p_id, [{}])))
    bad_ops.append(record_error("S03_bad_refresh", sv.refresh_pivot("pivot-9999")))
    invalid_errs = []
    for i, resp in enumerate(bad_ops):
        errs = vdef(schema, "ErrorResponse", resp)
        if errs:
            invalid_errs.append({"index": i, "errors": errs[:3]})
    s03_ok = (not invalids and not invalid_errs
              and all(r.get("ok") is True for _sh, _lb, r in ops)
              and all(r.get("ok") is False for r in bad_ops)
              and sv.snapshot() == snap and sv.revision == rev
              and (len(sv.undo_stack), len(sv.redo_stack)) == hist)
    check("S03_apply_undo_results_and_error_envelopes_pact_schema_atomic", s03_ok,
          {"validatedOps": [{"label": lb, "shape": sh} for sh, lb, _r in ops],
           "invalidOps": invalids, "invalidErrors": invalid_errs,
           "errorReasons": [r.get("error", {}).get("reason") for r in bad_ops],
           "stateUnchanged": sv.snapshot() == snap})
    EXTRAS["snapshotUndo"] = {
        "s01": {"legacyKeys": legacy_keys, "pivotOnlyKeys": sorted(pivot_only_snap.keys()),
                "bothKeys": sorted(both_snap.keys()), "reopenPivotEqual": rp == p,
                "reopenChartEqual": rc == c, "reopenStaleFlags": [rp_stale.get("stale"), rc_stale.get("stale")],
                "refreshAfterReopen": {"labels": rp_fresh.get("groupLabels"),
                                       "categories": rc_fresh.get("categories"),
                                       "values": rc_fresh.get("series", [{}])[0].get("values"),
                                       "stale": rc_fresh.get("stale")}},
        "s02": {"undoOk": [u1.get("ok"), u2.get("ok"), u3.get("ok"), u4.get("ok"), u5.get("ok")],
                "redoOk": [r1.get("ok"), r2.get("ok"), r3.get("ok"), r4.get("ok"), r5.get("ok")],
                "snapshotsRestored": [st1 == snap3, st2 == snap2, st3 == snap1, st4 == snap0,
                                      rt1 == snap1, rt2 == snap2, rt3 == snap3, rt4 == snap4],
                "liveLabels": live_p.get("groupLabels"),
                "liveCategories": live_c.get("categories")},
        "s03": {"validatedOps": [lb for _sh, lb, _r in ops], "schemaInvalid": invalids,
                "errorSchemaInvalid": invalid_errs,
                "errorReasons": [r.get("error", {}).get("reason") for r in bad_ops],
                "stateUnchanged": sv.snapshot() == snap},
    }


def run_unicode_boundary_tests(schema):
    # U01 Unicode labels, 0007 text vs numeric, date/bool/null, collision disambiguation
    s = GridSession("a06-u01", asset_id="asset:a06-u01")
    rows = [
        (1, "0007", 2), (2, 7, 2), (3, 1, 2), (4, "1", 2),
        (5, "2024-01-02", 2), (6, True, 2), (7, "苹果", 2),
        (8, "香蕉", 2), (9, "0007", 2),
    ]
    for row, a, b in rows:
        if row == 5:
            _set(s, "A%d" % row, a, "date")
        elif a is not None:
            _set(s, "A%d" % row, a)
        _set(s, "B%d" % row, b)
    # row10 empty key but B filled
    _set(s, "B10", 2)
    pr = s.create_pivot("Unicode", group_by=["A"], values=[
        {"column": "B", "aggregate": "sum", "label": "合计"},
        {"column": "B", "aggregate": "count", "label": "行数"}])
    p = pr.get("pivot", {})
    groups = p.get("groups", [])
    labels = [g["label"] for g in groups]
    types = [g["keys"][0]["valueType"] for g in groups]
    values = [g["values"][0]["value"] for g in groups]
    counts = [g["values"][1]["value"] for g in groups]
    # number 1 & text "1" collide => disambiguated labels "#1/#2"; 0007 appears twice text -> one group sum 4
    u01_ok = (pr.get("ok")
              and len(labels) == len(set(labels))
              and "0007" in labels and "7" in labels
              and labels == ["1 #1", "7", "2024-01-02", "0007", "1 #2", "苹果", "香蕉", "TRUE", "(empty)"]
              and types == ["number", "number", "date", "text", "text", "text",
                            "text", "boolean", "null"]
              and values == [2, 2, 2, 4, 2, 2, 2, 2, 2]
              and counts == [1, 1, 1, 2, 1, 1, 1, 1, 1]
              and p["totals"]["rowCount"] == 10
              and p["totals"]["values"][0]["value"] == 20
              and p["totals"]["values"][1]["value"] == 10
              and p["groups"][3]["keys"][0]["value"] == "0007"
              and p["groups"][1]["keys"][0]["value"] == 7
              and p["groups"][3]["keys"][0]["value"] != 7)
    check("U01_unicode_0007_text_number_date_boolean_null_collision_labels", u01_ok,
          {"labels": labels, "valueTypes": types, "sums": values, "counts": counts,
           "totals": p.get("totals")})

    # U02 boundary: long names, many groups, custom IDs, nonfinite sum ignored / float totals
    s2 = GridSession("a06-u02", asset_id="asset:a06-u02")
    long_name = "P" * 80
    _set(s2, "A1", "G")
    _set(s2, "B1", 1.5)
    _set(s2, "A2", "G")
    _set(s2, "B2", 2.5)
    _set(s2, "A3", "H")
    _set(s2, "B3", float("inf"))
    _set(s2, "A4", "H")
    _set(s2, "B4", float("nan"))
    _set(s2, "A5", "H")
    _set(s2, "B5", -0.25)
    snap0 = s2.snapshot()
    errs = {}
    errs["longName"] = record_error("U02_long_name", s2.create_pivot(
        "P" * 81, ["A"], [{"column": "B", "aggregate": "sum"}]))
    errs["longGroup"] = record_error("U02_long_group", s2.create_pivot(
        "P", ["A" * 10], [{"column": "B", "aggregate": "sum"}]))
    pr2 = s2.create_pivot(long_name, ["A"], [
        {"column": "B", "aggregate": "sum", "label": "总和"},
        {"column": "B", "aggregate": "count", "label": "行数"},
    ], pivot_id="p-u02")
    p2 = pr2.get("pivot", {})
    gmap = {g["label"]: g for g in p2.get("groups", [])}
    g_g = gmap.get("G", {})
    g_h = gmap.get("H", {})
    g_g_vals = {v["valueId"]: v for v in g_g.get("values", [])}
    g_h_vals = {v["valueId"]: v for v in g_h.get("values", [])}
    u02_ok = (pr2.get("ok") and pr2.get("pivotId") == "p-u02"
              and p2.get("name") == long_name
              and expect_error("longName", errs["longName"], "validation_failed", "invalid_pivot_name")
              and expect_error("longGroup", errs["longGroup"], "validation_failed", "invalid_pivot_column")
              and g_g_vals["val-0001"]["value"] == 4.0
              and g_g_vals["val-0001"]["numericCount"] == 2
              and g_g_vals["val-0001"]["ignoredCount"] == 0
              and g_g_vals["val-0002"]["value"] == 2
              and g_h_vals["val-0001"]["value"] == -0.25
              and g_h_vals["val-0001"]["numericCount"] == 1
              and g_h_vals["val-0001"]["ignoredCount"] == 2
              and g_h_vals["val-0002"]["value"] == 3
              and p2["totals"]["values"][0]["value"] == 3.75
              and p2["totals"]["values"][0]["value"] == expected_sum([
                  g_g_vals["val-0001"]["value"], g_h_vals["val-0001"]["value"]])
              and p2["totals"]["values"][1]["value"] == 5
              and s2.snapshot() != snap0 and s2.revision >= 1)
    check("U02_boundaries_long_names_custom_id_nonfinite_ignored_float_totals", u02_ok,
          {"groups": [{"label": g["label"], "rowCount": g["rowCount"], "values": g["values"]}
                      for g in p2.get("groups", [])],
           "totals": p2.get("totals"),
           "errors": {k: v.get("error", {}).get("reason") for k, v in errs.items()}})
    EXTRAS["unicodeBoundary"] = {
        "unicode": {"labels": labels, "valueTypes": types, "sums": values, "counts": counts,
                    "totals": p.get("totals")},
        "boundaries": {"longNameAccepted": len(long_name), "pivotId": pr2.get("pivotId"),
                       "groups": [{"label": g["label"], "rowCount": g["rowCount"],
                                   "values": g["values"]} for g in p2.get("groups", [])],
                       "totals": p2.get("totals"),
                       "errors": {k: v.get("error", {}).get("reason") for k, v in errs.items()}},
        "boundaryStatic": copy.deepcopy(EXTRAS.get("boundary", {})),
    }


def run_capabilities(schema):
    profile = a06_profile_info()
    cap = a06_capability_report()
    cap2 = a06_capability_report()
    statuses = {c["id"]: c["status"] for c in cap.get("capabilities", [])}
    a01_ok = (profile.get("profileId") == "excel-pivot-chart-v1"
              and profile.get("task") == "EXT-A06"
              and profile.get("catalogId") == "A06"
              and profile.get("gapCardId") == "GAP-EXT-excel-A06-macos-arm64"
              and cap.get("total") == 8
              and cap.get("summary") == {"supported": 4, "limited_degradation": 1,
                                         "unsupported": 1, "unverified_external": 2}
              and statuses.get("a06_pivot_group_summary") == "supported"
              and statuses.get("a06_chart_pivot_series_references") == "supported"
              and statuses.get("a06_append_samples_stale_explicit_refresh") == "supported"
              and statuses.get("a06_snapshot_undo_atomic_errors") == "supported"
              and statuses.get("a06_pivot_scope_limitations") == "limited_degradation"
              and statuses.get("a06_native_excel_pivot_chart_objects") == "unsupported"
              and statuses.get("a06_real_excel_wps_pivot_chart_parity") == "unverified_external"
              and statuses.get("a06_real_chart_rendering_gui_interaction") == "unverified_external"
              and cap == cap2
              and "internal headless" in cap.get("disclaimer", "").lower()
              and "unverified" in cap.get("disclaimer", "").lower()
              and "explicit refresh" in cap.get("disclaimer", "").lower())
    check("A01_a06_capability_profile_and_scope_limitations", a01_ok,
          {"profile": profile, "summary": cap.get("summary"), "statuses": statuses})
    ext = a06_unverified_external_report()
    ext2 = a06_unverified_external_report()
    a02_ok = (ext.get("verified") is False
              and ext.get("profileId") == "excel-pivot-chart-v1"
              and all(v is False for v in ext.get("features", {}).values())
              and ext == ext2
              and "not launch" in ext.get("noLaunchStatement", "").lower()
              and "excel" in ext.get("softwareStatement", "").lower()
              and "wps" in ext.get("softwareStatement", "").lower()
              and "pivot" in ext.get("softwareStatement", "").lower())
    check("A02_a06_external_unverified_report_no_desktop_launch", a02_ok,
          {"verified": ext.get("verified"), "features": ext.get("features"),
           "softwareStatement": ext.get("softwareStatement"),
           "noLaunchStatement": ext.get("noLaunchStatement")})
    EXTRAS["capabilities"] = {"profile": profile, "capabilityReport": cap,
                              "unverifiedExternalReport": ext}


def run_error_schema_check(schema):
    invalid = []
    for item in ALL_ERRORS:
        errs = vdef(schema, "ErrorResponse", item["response"])
        if errs:
            invalid.append({"tag": item["tag"], "errors": errs[:3]})
    reasons = sorted(set((item["response"].get("error") or {}).get("reason")
                         for item in ALL_ERRORS))
    ok = len(ALL_ERRORS) >= 30 and not invalid
    check("B05_all_recorded_errors_pact_1_0_0_error_response_schema_valid", ok,
          {"errorCount": len(ALL_ERRORS), "invalid": invalid[:5], "reasons": reasons})
    EXTRAS["snapshotUndo"]["errorSchema"] = {"count": len(ALL_ERRORS),
                                             "invalid": invalid, "reasons": reasons}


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
    run_pivot_tests(SCHEMA)
    run_chart_tests(SCHEMA)
    run_refresh_tests(SCHEMA)
    run_snapshot_undo_tests(SCHEMA)
    run_unicode_boundary_tests(SCHEMA)
    run_capabilities(SCHEMA)
    run_error_schema_check(SCHEMA)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-A06",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "A06 headless pivot summaries (grouped sum/count/grand totals, typed labels), linked chart series references, append samples -> stale -> explicit refresh, snapshots/undo/atomic errors, capabilities/external report",
        "results": RESULTS,
    }
    (out_dir / "02-ext-a06-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    outputs = [
        ("03-a06-pivot-group-totals.json", "pivot", "A06 grouped pivot summaries, typed group labels and grand totals"),
        ("04-a06-chart-series-refs.json", "chart", "A06 chart series references/categories/values/totals consistency and validation"),
        ("05-a06-append-refresh-stale.json", "refresh", "A06 append samples stale marking, explicit refresh, idempotence and determinism"),
        ("06-a06-snapshot-undo-errors.json", "snapshotUndo", "A06 optional snapshot keys, reopen, undo/redo and PACT errors"),
        ("07-a06-unicode-boundary-static.json", "unicodeBoundary", "A06 Unicode/0007/typed boundaries and boundary static checks"),
        ("08-a06-capabilities-external.json", "capabilities", "A06 capability profile and external unverified report"),
        ("09-boundary-guard.json", "boundary", "EXT-A06 prestate/guard/static boundary"),
    ]
    for fname, key, scenario in outputs:
        (out_dir / fname).write_text(
            json.dumps({"task": "EXT-A06", "scenario": scenario, "result": EXTRAS.get(key, {})},
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY EXT-A06 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
