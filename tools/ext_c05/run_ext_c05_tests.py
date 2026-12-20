#!/usr/bin/env python3
"""EXT-C05 Prism ANOVA and multiple comparisons test suite (stdlib + public APIs).

Covers C05 internal headless extension:
- B: contracts, prestate/guard boundary, static imports/forbidden tokens, thin wrapper
- O: one-way fixed-sample ANOVA (SS/df/MS/F/p/eta squared), t-test F=t^2 baseline,
  F/t distribution checks, grouped-table extraction, boundaries and errors
- T: balanced two-way ANOVA, interaction, SS decomposition, effects, invalid designs
- M: multiple comparisons (Bonferroni/Holm), family, ranks/ties, rejection threshold,
  subset pairs, source forms and errors
- I: grouped source read-only, unsupported column/XY kinds, legacy snapshot shape
- E: all recorded errors PACT ErrorResponse schema, reasons and atomicity
- U: Unicode/Chinese groups/factors, boundaries, deterministic digests
- A: C05 capability profile/report and external-unverified report (verified=false)

Run from repository root:
  python3 tests/ext_c05/run_tests.py --workdir <fresh empty dir> --out-dir <fresh empty dir>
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

from editors.prism import (  # noqa: E402
    ANOVA_ONE_WAY_SCHEMA, ANOVA_TWO_WAY_SCHEMA, COMPARISONS_SCHEMA,
    AnovaError, CONTRACT_VERSION, PrismSession, c05_capability_report,
    c05_profile_info, c05_unverified_external_report, compare_means, f_survival,
    multiple_comparisons, one_way_anova, t_two_sided_p, two_way_anova,
)
from schema_validator import validate as validate_schema  # noqa: E402
from workers.stats import StatsEngine, p_two_sided as worker_two_sided_p  # noqa: E402

RESULTS = []
EXTRAS = {}
ALL_ERRORS = []
WORKDIR = None
OUT_DIR = None
SCHEMA = None
PRESTATE = None
O05_DATA = {}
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
AUTH_GUARDS = ["tools/ext_a06/run_ext_a06_tests.py"]
ALLOWED_SCOPE = ["editors/prism/__init__.py", "editors/prism/README.md",
                 "editors/prism/session.py"]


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


def approx(a, b, tol=1e-9):
    return (isinstance(a, (int, float)) and not isinstance(a, bool)
            and math.isfinite(float(a))
            and abs(float(a) - float(b)) <= tol + 1e-8 * abs(float(b)))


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


def snapshot_copy(session):
    return json.loads(json.dumps(session.to_snapshot(), ensure_ascii=False))


# ---------------- grouped session fixture ----------------
def make_grouped_c05_session(sid="c05-grouped"):
    s = PrismSession(sid)
    res = s.create_table(
        "grouped", name="C05 Grouped", table_id="table-c05-g",
        groups=[
            {"name": "对照组", "subcolumns": [{"name": "r1"}, {"name": "r2"},
                                             {"name": "note", "valueType": "text"}]},
            {"name": "处理组", "subcolumns": [{"name": "r1"}, {"name": "r2"}]},
        ])
    assert res.get("ok"), res
    lay = res["layout"]
    gids = [g["groupId"] for g in lay["groups"]]
    subs_ctrl = lay["groupToSubcolumns"][gids[0]]
    subs_trt = lay["groupToSubcolumns"][gids[1]]
    # Control usable: r1 rows 1=1, 2=3(excluded), 3=5; r2 rows 1=2, 2=4, 3 empty;
    # text note rows 1="备注", 2="abc" skipped as non-numeric, row 3 empty.
    for addr, value in [((gids[0], subs_ctrl[0], 1), 1), ((gids[0], subs_ctrl[0], 2), 3),
                        ((gids[0], subs_ctrl[0], 3), 5), ((gids[0], subs_ctrl[1], 1), 2),
                        ((gids[0], subs_ctrl[1], 2), 4)]:
        assert s.set_subcolumn_value(*addr, value).get("ok")
    assert s.set_subcolumn_text(gids[0], subs_ctrl[2], 1, "备注").get("ok")
    assert s.set_subcolumn_text(gids[0], subs_ctrl[2], 2, "abc").get("ok")
    assert s.exclude_subcolumn_cell(gids[0], subs_ctrl[0], 2).get("ok")
    for row, a, b in ((1, 10, 20), (2, 12, 22), (3, 14, 24)):
        assert s.set_subcolumn_value(gids[1], subs_trt[0], row, a).get("ok")
        assert s.set_subcolumn_value(gids[1], subs_trt[1], row, b).get("ok")
    return s, lay, gids


def two_way_base_cells():
    return [
        {"a": "A1", "b": "B1", "values": [1, 2]},
        {"a": "A1", "b": "B2", "values": [3, 4]},
        {"a": "A2", "b": "B1", "values": [5, 6]},
        {"a": "A2", "b": "B2", "values": [9, 10]},
    ]


def two_way_base_design():
    return {
        "factorA": {"name": "Factor A", "levels": ["A1", "A2"]},
        "factorB": {"name": "Factor B", "levels": ["B1", "B2"]},
        "cells": two_way_base_cells(),
    }


# ---------------- boundary ----------------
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
    check("B01_contract_version", CONTRACT_VERSION == "1.0.0", CONTRACT_VERSION)
    check("B02_frozen_contracts_56_unchanged", len(expected) == 56 and not diffs,
          {"compared": len(expected), "diffs": diffs})

    pre = json.loads((ROOT / "docs/workstation/evidence/EXT-C05/EXT-C05-build-01/00-pre-state.json")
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
    # EXT-A05 authorized scope: A05 modifies these 3 existing editors/grid files.
    # This C05 guard transparently allows exactly these files to change (verifying
    # they actually differ from the C05 prestate) while every other protected old
    # file remains identical. No C05 assertion IDs/counts are changed.
    ext_a05_scope = {
        "editors/grid/README.md", "editors/grid/editor.py",
        "editors/grid/workbook.py",
    }
    # EXT-F04 authorized existing document/guard scope = this prestate intersection;
    # these files must actually change and all other protected files stay identical.
    ext_f04_scope = {
        "editors/document/README.md",
        "editors/document/session.py",
        "tools/demo01/run_demo01_tests.py",
        "tools/demo02/run_demo02_tests.py",
        "tools/demo03/run_demo03_tests.py",
        "tools/events/run_events_tests.py",
        "tools/ext_a04/run_ext_a04_tests.py",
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
    ext_f04_changed = []
    protected_diffs = []
    ext_a05_changed = []
    for rel, h in protected.items():
        differs = not (ROOT / rel).exists() or sha_file(ROOT / rel) != h
        if rel in ext_a05_scope:
            if differs:
                ext_a05_changed.append(rel)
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
    auth_guard = pre.get("authorizedRegressionGuardOriginalHashes", {})
    auth_changed = sorted(rel for rel, h in auth_guard.items()
                          if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    auth_new = {rel: sha_file(ROOT / rel) for rel in sorted(auth_guard)
                if (ROOT / rel).is_file()}
    auth_markers_ok = all(
        "EXT-C05" in (ROOT / rel).read_text(encoding="utf-8")
        and "ext_c05_scope" in (ROOT / rel).read_text(encoding="utf-8")
        for rel in AUTH_GUARDS)
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    catalog_now = sha_file(ROOT / "docs/workstation/catalog.tsv")
    catalog_rows = len((ROOT / "docs/workstation/catalog.tsv").read_text(encoding="utf-8").splitlines()) - 1
    guard_in_protected = all(rel in protected for rel in GUARD_FILES)
    guard_unchanged = all(rel not in protected_diffs for rel in GUARD_FILES)
    ext_guard_protected = "tools/ext_c04/run_ext_c04_tests.py" in protected and "tools/ext_c06/run_ext_c06_tests.py" in protected
    b03_ok = (pre.get("protectedTreeFileCount") == len(protected) == 1529
              and not protected_diffs
              and sorted(ext_a05_changed) == sorted(ext_a05_scope)
              and sorted(ext_f04_changed) == sorted(ext_f04_scope)
              and set(allowed) == set(ALLOWED_SCOPE)
              and allowed_changed == sorted(ALLOWED_SCOPE)
              and guard_in_protected and guard_unchanged and ext_guard_protected
              and set(auth_guard) == set(AUTH_GUARDS)
              and auth_changed == sorted(AUTH_GUARDS) and auth_markers_ok
              and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
              and pre.get("contractsFrozenCheck", {}).get("compared") == 56
              and pre.get("contractsFrozenCheck", {}).get("diff") == []
              and pre.get("catalogInfo", {}).get("rows") == 104
              and pre.get("catalogInfo", {}).get("sha256") == catalog_now
              and catalog_rows == 104
              and (pre.get("gapCard") or {}).get("cardId") == "GAP-EXT-prism-C05-macos-arm64"
              and all(pre.get("existenceBefore", {}).get(k) is False
                      for k in ("editors/prism/anova.py", "tools/ext_c05", "tests/ext_c05")))
    check("B03_ext_c05_prestate_allowed_scope_authorized_guard_boundary", b03_ok,
          {"protectedCount": len(protected), "protectedDiffs": protected_diffs[:10],
           "allowedScope": sorted(allowed), "allowedScopeChanged": allowed_changed,
           "guardRunnersInProtected": guard_in_protected,
           "guardRunnersUnchanged": guard_unchanged,
           "authorizedExtA05Scope": sorted(ext_a05_scope),
           "authorizedExtA05Changed": sorted(ext_a05_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed),
           "authorizedGuardOriginalHashes": auth_guard,
           "authorizedGuardNewHashes": auth_new,
           "authorizedGuardChanged": auth_changed,
           "authorizedGuardMarkersOk": auth_markers_ok,
           "referenceDiffs": ref_diffs,
           "contractsDiff": pre.get("contractsFrozenCheck", {}).get("diff"),
           "catalogSha": catalog_now})

    allowed_std = {"__future__", "copy", "hashlib", "json", "math", "re"}
    forbidden_first = {"workers", "core", "shell", "hosts", "adapters"}
    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "openpyxl", "scipy",
                        "numpy", "tkinter", "PyQt", "PySide"]
    bad_imports, bad_tokens, fs_imports = [], [], []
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
    wrapper = ROOT / "tests/ext_c05/run_tests.py"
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
                  and "run_ext_c05_tests.py" in wrapper_text and "ext_c05" in wrapper_text)
    readme_ok = all((ROOT / rel).is_file() for rel in (
        "editors/prism/README.md", "tests/ext_c05/README.md", "tools/ext_c05/README.md"))
    prism_readme = (ROOT / "editors/prism/README.md").read_text(encoding="utf-8")
    b04_ok = ("anova.py" in [p.name for p in prism_files] and len(prism_files) >= 8
              and not bad_imports and not bad_tokens and not fs_imports
              and wrapper_ok and readme_ok and "C05" in prism_readme
              and "anova.py" in prism_readme)
    check("B04_static_stdlib_only_no_forbidden_tokens_and_thin_wrapper", b04_ok,
          {"prismFiles": [p.name for p in prism_files],
           "badImports": bad_imports, "badTokens": bad_tokens,
           "fsImports": fs_imports, "wrapperImports": wrapper_imports,
           "wrapperOk": wrapper_ok, "readmeOk": readme_ok})
    EXTRAS["boundary"] = {
        "task": "EXT-C05",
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
        "staticScan": {"prismFiles": [p.name for p in prism_files],
                       "badImports": bad_imports, "badTokens": bad_tokens,
                       "fsImports": fs_imports, "wrapperImports": wrapper_imports,
                       "wrapperOk": wrapper_ok},
    }


# ---------------- one-way tests ----------------
def run_oneway_tests(schema):
    groups = [
        {"name": "G1", "values": [1, 2, 3]},
        {"name": "G2", "values": [4, 5, 6, 7]},
        {"name": "G3", "values": [8, 9]},
    ]
    resp = one_way_anova(groups)
    r = resp.get("result", {}) if resp.get("ok") else {}
    gs = r.get("groups", [])
    expected_p = f_survival(21.0, 2, 6)
    o01_ok = (resp.get("ok") and r.get("schema") == ANOVA_ONE_WAY_SCHEMA
              and r.get("analysisType") == "one_way_anova"
              and r.get("method") == "one_way_anova_fixed_samples"
              and r.get("source") == {"kind": "explicit"}
              and r.get("k") == 3 and r.get("N") == 9
              and approx(r.get("grandMean"), 5.0)
              and approx(r.get("ssBetween"), 52.5)
              and approx(r.get("ssWithin"), 7.5)
              and approx(r.get("ssTotal"), 60.0)
              and r.get("dfBetween") == 2 and r.get("dfWithin") == 6
              and r.get("dfTotal") == 8
              and approx(r.get("msBetween"), 26.25)
              and approx(r.get("msWithin"), 1.25)
              and approx(r.get("F"), 21.0)
              and approx(r.get("pValue"), expected_p)
              and approx(r.get("etaSquared"), 0.875)
              and approx(r.get("effectSize", {}).get("value"), 0.875)
              and r.get("effectSize", {}).get("formula") == "ssBetween/ssTotal"
              and approx(r.get("ssBetween") + r.get("ssWithin"), r.get("ssTotal"))
              and approx(r.get("msBetween"), r.get("ssBetween") / r.get("dfBetween"))
              and approx(r.get("msWithin"), r.get("ssWithin") / r.get("dfWithin"))
              and approx(r.get("F"), r.get("msBetween") / r.get("msWithin"))
              and [g.get("groupId") for g in gs] == ["group-0001", "group-0002", "group-0003"]
              and [g.get("n") for g in gs] == [3, 4, 2]
              and [g.get("mean") for g in gs] == [2.0, 5.5, 8.5]
              and approx(gs[0].get("ssWithin"), 2.0)
              and approx(gs[1].get("ssWithin"), 5.0)
              and approx(gs[2].get("ssWithin"), 0.5)
              and approx(gs[0].get("sd"), 1.0)
              and r.get("inputDigest", "").startswith("sha256:")
              and r.get("resultDigest", "").startswith("sha256:")
              and resp.get("resultDigest") == r.get("resultDigest")
              and finite_tree(r) and json_clean(r))
    resp2 = one_way_anova(copy.deepcopy(groups))
    o01_ok = o01_ok and resp2.get("result") == r
    sess = PrismSession("c05-o01")
    snap0 = snapshot_copy(sess)
    sresp = sess.run_one_way_anova(groups)
    o01_ok = (o01_ok and sresp.get("ok") and sresp.get("sessionId") == "c05-o01"
              and sresp.get("result") == r and snapshot_copy(sess) == snap0)
    check("O01_one_way_explicit_groups_ss_df_ms_f_p_eta_and_identities", o01_ok,
          {"k": r.get("k"), "N": r.get("N"), "ssBetween": r.get("ssBetween"),
           "ssWithin": r.get("ssWithin"), "ssTotal": r.get("ssTotal"),
           "dfBetween": r.get("dfBetween"), "dfWithin": r.get("dfWithin"),
           "msBetween": r.get("msBetween"), "msWithin": r.get("msWithin"),
           "F": r.get("F"), "pValue": r.get("pValue"),
           "etaSquared": r.get("etaSquared"), "groups": [
               {"name": g.get("name"), "n": g.get("n"), "mean": g.get("mean"),
                "ssWithin": g.get("ssWithin"), "sd": g.get("sd")} for g in gs],
           "resultDigest": r.get("resultDigest")})

    # O02: k=2 one-way F == pooled-variance t^2 and p matches workers/stats t-test.
    ts = PrismSession("c05-ttest-baseline", stats_engine=StatsEngine())
    pasted = ts.paste_columns("1\t4\n2\t5\n3\t6", ("B", "C"), start_row=2)
    tr = ts.run_analysis(equal_variance=True) if pasted.get("ok") else {}
    tv = tr.get("values", {}) if tr.get("ok") else {}
    t_val = tv.get("t")
    p_val = tv.get("pValue")
    df_t = tv.get("df")
    worker_p = worker_two_sided_p(abs(float(t_val)), df_t) if isinstance(t_val, (int, float)) else None
    ow2 = one_way_anova([{"name": "A", "values": [1, 2, 3]},
                         {"name": "B", "values": [4, 5, 6]}])
    r2 = ow2.get("result", {}) if ow2.get("ok") else {}
    o02_ok = (pasted.get("ok") and tr.get("ok")
              and isinstance(t_val, (int, float)) and isinstance(p_val, (int, float))
              and df_t == 4 and approx(t_val, -3.6742346141747673)
              and ow2.get("ok") and approx(r2.get("F"), t_val * t_val)
              and approx(r2.get("F"), 13.5)
              and r2.get("dfBetween") == 1 and r2.get("dfWithin") == df_t
              and approx(r2.get("pValue"), p_val, 1e-11)
              and approx(r2.get("pValue"), worker_p, 1e-11)
              and abs(r2.get("pValue") - 0.02131164112875673) <= 1e-12
              and approx(r2.get("etaSquared"), 13.5 / (13.5 + 4.0)))
    check("O02_two_group_F_equals_t_squared_and_p_matches_workers_stats", o02_ok,
          {"t": t_val, "df_t": df_t, "tSquared": t_val * t_val if t_val is not None else None,
           "workersP": worker_p, "anovaF": r2.get("F"), "dfWithin": r2.get("dfWithin"),
           "anovaP": r2.get("pValue"), "etaSquared": r2.get("etaSquared")})

    # O03: F/t distribution critical values, monotonicity and error guards.
    f_crit_1 = f_survival(4.9646027, 1, 10)
    f_crit_2 = f_survival(3.6823203, 2, 15)
    f_crit_3 = f_survival(3.0983912, 3, 20)
    p_zero = f_survival(0.0, 2, 6)
    p_1 = f_survival(1.0, 2, 6)
    p_5 = f_survival(5.0, 2, 6)
    p_tiny = f_survival(1e12, 1, 4)
    t_crit = t_two_sided_p(2.7764451051977987, 4)
    t_sym = t_two_sided_p(-2.7764451051977987, 4)
    t_zero = t_two_sided_p(0.0, 4)
    dist_errors = {}
    for tag, fn in (("negF", lambda: f_survival(-1.0, 1, 4)),
                    ("zeroDf1", lambda: f_survival(1.0, 0, 4)),
                    ("badDf2", lambda: f_survival(1.0, 2, -1)),
                    ("nanF", lambda: f_survival(float("nan"), 1, 4)),
                    ("zeroTdf", lambda: t_two_sided_p(1.0, 0)),
                    ("nanT", lambda: t_two_sided_p(float("nan"), 4))):
        try:
            fn()
            dist_errors[tag] = None
        except AnovaError as exc:
            dist_errors[tag] = exc.reason
    o03_ok = (approx(f_crit_1, 0.05, 1e-8) and approx(f_crit_2, 0.05, 1e-8)
              and approx(f_crit_3, 0.05, 1e-8)
              and p_zero == 1.0 and p_1 > p_5 > p_tiny >= 0.0
              and 0.0 <= p_tiny <= 1.0 and math.isfinite(p_tiny)
              and approx(t_crit, 0.05, 1e-8) and approx(t_sym, t_crit, 1e-12)
              and t_zero == 1.0
              and dist_errors == {"negF": "invalid_f_value", "zeroDf1": "invalid_df",
                                  "badDf2": "invalid_df", "nanF": "invalid_f_value",
                                  "zeroTdf": "invalid_df", "nanT": "invalid_t_value"})
    check("O03_f_t_distribution_critical_monotonic_symmetry_bounds", o03_ok,
          {"fCriticalP": [f_crit_1, f_crit_2, f_crit_3],
           "fMonotonic": [p_zero, p_1, p_5, p_tiny],
           "tCriticalP": t_crit, "tSymmetricP": t_sym, "tZeroP": t_zero,
           "errors": dist_errors})

    # O04: invalid inputs, zero within variance, N<=k, singleton group, equal means.
    e = {}
    e["notList"] = record_error("O04_not_list", one_way_anova("bad"))
    e["oneGroup"] = record_error("O04_one_group", one_way_anova([{"name": "A", "values": [1, 2]}]))
    e["badObj"] = record_error("O04_bad_group", one_way_anova([2, {"name": "B", "values": [2, 3]}]))
    e["blankName"] = record_error("O04_blank_name", one_way_anova(
        [{"name": " ", "values": [1, 2]}, {"name": "B", "values": [2, 3]}]))
    e["longName"] = record_error("O04_long_name", one_way_anova(
        [{"name": "A" * 81, "values": [1, 2]}, {"name": "B", "values": [2, 3]}]))
    e["dupName"] = record_error("O04_dup_name", one_way_anova(
        [{"name": "Same", "values": [1, 2]}, {"name": "same", "values": [2, 3]}]))
    e["dupId"] = record_error("O04_dup_id", one_way_anova(
        [{"name": "A", "groupId": "g1", "values": [1, 2]},
         {"name": "B", "groupId": "g1", "values": [2, 3]}]))
    e["badValues"] = record_error("O04_bad_values", one_way_anova(
        [{"name": "A", "values": "x"}, {"name": "B", "values": [2, 3]}]))
    e["emptyGroup"] = record_error("O04_empty_group", one_way_anova(
        [{"name": "A", "values": []}, {"name": "B", "values": [2, 3]}]))
    e["nonNumeric"] = record_error("O04_non_numeric", one_way_anova(
        [{"name": "A", "values": [1, "2"]}, {"name": "B", "values": [2, 3]}]))
    e["boolValue"] = record_error("O04_bool_value", one_way_anova(
        [{"name": "A", "values": [1, True]}, {"name": "B", "values": [2, 3]}]))
    e["nan"] = record_error("O04_nan", one_way_anova(
        [{"name": "A", "values": [1, float("nan")]}, {"name": "B", "values": [2, 3]}]))
    e["inf"] = record_error("O04_inf", one_way_anova(
        [{"name": "A", "values": [float("inf"), 1]}, {"name": "B", "values": [2, 3]}]))
    e["dfZero"] = record_error("O04_df_zero", one_way_anova(
        [{"name": "A", "values": [1]}, {"name": "B", "values": [2]}]))
    e["zeroWithin"] = record_error("O04_zero_within", one_way_anova(
        [{"name": "A", "values": [1, 1]}, {"name": "B", "values": [2, 2]}]))
    e["overflow"] = record_error("O04_overflow", one_way_anova(
        [{"name": "A", "values": [1e308, 1e308]},
         {"name": "B", "values": [-1e308, -1e308]}]))
    expected_errs = {
        "notList": ("validation_failed", "invalid_groups"),
        "oneGroup": ("validation_failed", "invalid_group_count"),
        "badObj": ("validation_failed", "invalid_group"),
        "blankName": ("validation_failed", "invalid_group_name"),
        "longName": ("validation_failed", "invalid_group_name"),
        "dupName": ("validation_failed", "duplicate_group_name"),
        "dupId": ("validation_failed", "duplicate_group_id"),
        "badValues": ("validation_failed", "invalid_group_values"),
        "emptyGroup": ("validation_failed", "empty_group_values"),
        "nonNumeric": ("validation_failed", "non_numeric_value"),
        "boolValue": ("validation_failed", "non_numeric_value"),
        "nan": ("validation_failed", "non_finite_value"),
        "inf": ("validation_failed", "non_finite_value"),
        "dfZero": ("validation_failed", "invalid_degrees_of_freedom"),
        "zeroWithin": ("validation_failed", "zero_within_variance"),
        "overflow": ("validation_failed", "numeric_overflow"),
    }
    errs_ok = all(expect_error("O04_" + tag, resp, code, reason)
                  for tag, resp in e.items()
                  for code, reason in [expected_errs[tag]])
    # singleton group allowed when N > k
    single = one_way_anova([{"name": "OnlyOne", "values": [1]},
                            {"name": "Pair", "values": [2, 4]}])
    sr = single.get("result", {}) if single.get("ok") else {}
    single_ok = (single.get("ok") and sr.get("N") == 3 and sr.get("k") == 2
                 and sr.get("dfWithin") == 1 and approx(sr.get("ssBetween"), 8.0 / 3.0)
                 and approx(sr.get("ssWithin"), 2.0)
                 and approx(sr.get("F"), 4.0 / 3.0)
                 and approx(sr.get("etaSquared"), 4.0 / 7.0)
                 and approx(sr.get("pValue"), f_survival(4.0 / 3.0, 1, 1))
                 and finite_tree(sr))
    equal = one_way_anova([{"name": "A", "values": [1, 3]},
                           {"name": "B", "values": [1, 3]}])
    er = equal.get("result", {}) if equal.get("ok") else {}
    equal_ok = (equal.get("ok") and approx(er.get("ssBetween"), 0.0)
                and approx(er.get("msWithin"), 2.0) and er.get("F") == 0.0
                and er.get("pValue") == 1.0 and er.get("etaSquared") == 0.0)
    neg = one_way_anova([{"name": "Neg1", "values": [-10, -8, -6]},
                         {"name": "Neg2", "values": [-4, -2, 0]},
                         {"name": "Neg3", "values": [-3, -2, -1]}])
    nr = neg.get("result", {}) if neg.get("ok") else {}
    neg_ok = (neg.get("ok") and nr.get("grandMean") == -4.0
              and nr.get("F", -1) >= 0 and 0.0 <= nr.get("pValue", -1) <= 1.0
              and finite_tree(nr))
    extreme = one_way_anova([{"name": "Low", "values": [0.0, 0.001, 0.002]},
                             {"name": "High", "values": [1000.0, 1000.001, 1000.002]}])
    xr = extreme.get("result", {}) if extreme.get("ok") else {}
    extreme_ok = (extreme.get("ok") and xr.get("F", 0) > 1e6
                  and 0.0 <= xr.get("pValue", -1) < 1e-9 and finite_tree(xr)
                  and json_clean(xr))
    o04_ok = errs_ok and single_ok and equal_ok and neg_ok and extreme_ok
    check("O04_one_way_errors_zero_variance_single_sample_equal_means_bounds", o04_ok,
          {"errors": {tag: (resp.get("error", {}).get("code"),
                            resp.get("error", {}).get("reason"))
                      for tag, resp in e.items()},
           "singleton": {"F": sr.get("F"), "pValue": sr.get("pValue"),
                         "ssBetween": sr.get("ssBetween"), "ssWithin": sr.get("ssWithin")},
           "equalMeans": {"F": er.get("F"), "pValue": er.get("pValue")},
           "negativeMeans": {"grandMean": nr.get("grandMean"), "F": nr.get("F"),
                             "pValue": nr.get("pValue")},
           "extreme": {"F": xr.get("F"), "pValue": xr.get("pValue")}})

    # O05: one-way from C04 Grouped table, skipped state diagnostics, read-only,
    # and multiple-comparison raw p equals one-way p for k=2.
    gsess, glay, gids = make_grouped_c05_session("c05-o05")
    snap_before = snapshot_copy(gsess)
    doc_before = gsess.document_version
    graph_before = copy.deepcopy(gsess.graph_public())
    undo_before = (len(gsess.undo_stack), len(gsess.redo_stack))
    gp_resp = gsess.run_one_way_anova()
    gp = gp_resp.get("result", {}) if gp_resp.get("ok") else {}
    p_ctrl = 1 + 5 + 2 + 4
    ctrl_vals = [1.0, 5.0, 2.0, 4.0]
    trt_vals = [10.0, 12.0, 14.0, 20.0, 22.0, 24.0]
    mean_ctrl = sum(ctrl_vals) / len(ctrl_vals)
    mean_trt = sum(trt_vals) / len(trt_vals)
    ss_ctrl = sum((x - mean_ctrl) ** 2 for x in ctrl_vals)
    ss_trt = sum((x - mean_trt) ** 2 for x in trt_vals)
    grand = (sum(ctrl_vals) + sum(trt_vals)) / (len(ctrl_vals) + len(trt_vals))
    ss_between_expected = (len(ctrl_vals) * (mean_ctrl - grand) ** 2
                           + len(trt_vals) * (mean_trt - grand) ** 2)
    ss_within_expected = ss_ctrl + ss_trt
    f_expected = (ss_between_expected / 1.0) / (ss_within_expected / 8.0)
    p_expected = f_survival(f_expected, 1, 8)
    gps = gp.get("groups", []) if gp else []
    ctrl_counts = gps[0].get("sourceCounts", {}) if gps else {}
    trt_counts = gps[1].get("sourceCounts", {}) if len(gps) > 1 else {}
    gmulti_resp = gsess.run_multiple_comparisons()
    gm = gmulti_resp.get("result", {}) if gmulti_resp.get("ok") else {}
    gcmp = gm.get("comparisons", [{}])[0] if gm else {}
    o05_ok = (gp_resp.get("ok") and gp.get("source", {}).get("kind") == "grouped_table"
              and gp.get("source", {}).get("tableId") == "table-c05-g"
              and gp.get("source", {}).get("tableName") == "C05 Grouped"
              and gp.get("source", {}).get("rowCount") == 3
              and gp.get("k") == 2 and gp.get("N") == 10
              and [g.get("name") for g in gps] == ["对照组", "处理组"]
              and [g.get("n") for g in gps] == [4, 6]
              and approx(gps[0].get("mean"), 3.0) and approx(gps[1].get("mean"), 17.0)
              and approx(ss_ctrl, 10.0) and approx(ss_trt, 166.0)
              and approx(gp.get("ssBetween"), 470.4)
              and approx(gp.get("ssWithin"), 176.0)
              and approx(gp.get("ssTotal"), 646.4)
              and gp.get("dfBetween") == 1 and gp.get("dfWithin") == 8
              and approx(gp.get("F"), 470.4 / 22.0)
              and approx(gp.get("F"), f_expected)
              and approx(gp.get("pValue"), p_expected)
              and ctrl_counts == {"rawCellCount": 9, "usableValues": 4, "excludedCells": 1,
                                  "emptyCells": 2, "nonNumericValues": 2,
                                  "nonFiniteValues": 0}
              and trt_counts == {"rawCellCount": 6, "usableValues": 6, "excludedCells": 0,
                                 "emptyCells": 0, "nonNumericValues": 0,
                                 "nonFiniteValues": 0}
              and gmulti_resp.get("ok") and gm.get("family", {}).get("m") == 1
              and gm.get("family", {}).get("type") == "all_pairwise"
              and gm.get("source", {}).get("kind") == "grouped_table"
              and approx(gcmp.get("meanDifference"), 3.0 - 17.0)
              and approx(gcmp.get("standardError"), math.sqrt(22.0 * (1.0 / 4.0 + 1.0 / 6.0)))
              and approx(gcmp.get("rawPValue"), gp.get("pValue"), 1e-10)
              and gcmp.get("df") == 8 and gcmp.get("reject") is True
              and snapshot_copy(gsess) == snap_before
              and gsess.document_version == doc_before
              and copy.deepcopy(gsess.graph_public()) == graph_before
              and (len(gsess.undo_stack), len(gsess.redo_stack)) == undo_before
              and gsess.result is None and finite_tree(gp))
    check("O05_one_way_grouped_source_skips_diagnostics_and_readonly", o05_ok,
          {"k": gp.get("k"), "N": gp.get("N"), "F": gp.get("F"),
           "pValue": gp.get("pValue"), "etaSquared": gp.get("etaSquared"),
           "groups": [{"name": g.get("name"), "n": g.get("n"), "mean": g.get("mean"),
                       "ssWithin": g.get("ssWithin"),
                       "sourceCounts": g.get("sourceCounts")} for g in gps],
           "source": gp.get("source"),
           "groupedMultiple": {"family": gm.get("family"),
                               "comparison": gcmp}})
    O05_DATA.clear()
    O05_DATA.update({"oneWay": copy.deepcopy(gp), "multiple": copy.deepcopy(gm),
                     "p": gp.get("pValue")})
    EXTRAS["oneway"] = {
        "explicit": {"result": r, "invariants": {
            "ssBetween": r.get("ssBetween"), "ssWithin": r.get("ssWithin"),
            "ssTotal": r.get("ssTotal"), "dfBetween": r.get("dfBetween"),
            "dfWithin": r.get("dfWithin"), "dfTotal": r.get("dfTotal"),
            "msBetween": r.get("msBetween"), "msWithin": r.get("msWithin"),
            "F": r.get("F"), "pValue": r.get("pValue"),
            "etaSquared": r.get("etaSquared")}},
        "ttestBaseline": {"t": t_val, "df": df_t, "tSquared": t_val * t_val,
                          "workersP": worker_p, "anovaF": r2.get("F"),
                          "anovaP": r2.get("pValue"), "dfWithin": r2.get("dfWithin")},
        "distribution": {"fCriticalP": [f_crit_1, f_crit_2, f_crit_3],
                         "fMonotonic": [p_zero, p_1, p_5, p_tiny],
                         "tCriticalP": t_crit, "tSymmetricP": t_sym,
                         "tZeroP": t_zero, "errors": dist_errors},
        "edgeSuccess": {"singleton": sr, "equalMeans": er,
                        "negativeMeans": nr, "extreme": xr},
        "invalidErrors": {tag: {"code": resp.get("error", {}).get("code"),
                                "reason": resp.get("error", {}).get("reason")}
                          for tag, resp in e.items()},
    }


# ---------------- two-way tests ----------------
def run_twoway_tests(schema):
    design = two_way_base_design()
    resp = two_way_anova(design)
    r = resp.get("result", {}) if resp.get("ok") else {}
    p_a = f_survival(100.0, 1, 4)
    p_b = f_survival(36.0, 1, 4)
    p_ab = f_survival(4.0, 1, 4)
    t01_ok = (resp.get("ok") and r.get("schema") == ANOVA_TWO_WAY_SCHEMA
              and r.get("analysisType") == "two_way_anova"
              and r.get("design") == {"designType": "two_factor_between_between_balanced",
                                      "balanced": True, "a": 2, "b": 2,
                                      "replicatesPerCell": 2, "totalN": 8,
                                      "cellCount": 4}
              and r.get("grandMean") == 5.0
              and approx(r.get("ssA"), 50.0) and approx(r.get("ssB"), 18.0)
              and approx(r.get("ssAB"), 2.0) and approx(r.get("ssError"), 2.0)
              and approx(r.get("ssTotal"), 72.0)
              and r.get("dfA") == 1 and r.get("dfB") == 1 and r.get("dfAB") == 1
              and r.get("dfError") == 4 and r.get("dfTotal") == 7
              and approx(r.get("msA"), 50.0) and approx(r.get("msB"), 18.0)
              and approx(r.get("msAB"), 2.0) and approx(r.get("msError"), 0.5)
              and approx(r.get("FA"), 100.0) and approx(r.get("FB"), 36.0)
              and approx(r.get("FAB"), 4.0)
              and approx(r.get("pValueA"), p_a) and approx(r.get("pValueB"), p_b)
              and approx(r.get("pValueAB"), p_ab)
              and approx(r.get("ssA") + r.get("ssB") + r.get("ssAB") + r.get("ssError"),
                         r.get("ssTotal"))
              and r.get("ssDecomposition", {}).get("identity")
              == "ssA + ssB + ssAB + ssError = ssTotal"
              and [c.get("cellId") for c in r.get("cells", [])]
              == ["cell-0001-0001", "cell-0001-0002", "cell-0002-0001", "cell-0002-0002"]
              and [c.get("mean") for c in r.get("cells", [])] == [1.5, 3.5, 5.5, 9.5]
              and [lv.get("mean") for lv in r.get("factorA", {}).get("levels", [])] == [2.5, 7.5]
              and [lv.get("mean") for lv in r.get("factorB", {}).get("levels", [])] == [3.5, 6.5]
              and [lv.get("n") for lv in r.get("factorA", {}).get("levels", [])] == [4, 4]
              and [lv.get("n") for lv in r.get("factorB", {}).get("levels", [])] == [4, 4]
              and r.get("source") == {"kind": "explicit_balanced_cells"}
              and r.get("inputDigest", "").startswith("sha256:")
              and r.get("resultDigest", "").startswith("sha256:")
              and resp.get("resultDigest") == r.get("resultDigest")
              and finite_tree(r) and json_clean(r))
    s = PrismSession("c05-t01")
    snap0 = snapshot_copy(s)
    sresp = s.run_two_way_anova(design)
    t01_ok = (t01_ok and sresp.get("ok") and sresp.get("result") == r
              and sresp.get("sessionId") == "c05-t01" and snapshot_copy(s) == snap0)
    check("T01_two_way_balanced_ss_df_ms_f_p_interaction_known_values", t01_ok,
          {"ss": {"A": r.get("ssA"), "B": r.get("ssB"), "AB": r.get("ssAB"),
                  "Error": r.get("ssError"), "Total": r.get("ssTotal")},
           "df": {"A": r.get("dfA"), "B": r.get("dfB"), "AB": r.get("dfAB"),
                  "Error": r.get("dfError"), "Total": r.get("dfTotal")},
           "ms": {"A": r.get("msA"), "B": r.get("msB"), "AB": r.get("msAB"),
                  "Error": r.get("msError")},
           "F": {"A": r.get("FA"), "B": r.get("FB"), "AB": r.get("FAB")},
           "p": {"A": r.get("pValueA"), "B": r.get("pValueB"), "AB": r.get("pValueAB")},
           "resultDigest": r.get("resultDigest")})

    # T02: nested mapping == list; shuffled cells deterministic; 3x2 n=3 design df.
    nested_design = {
        "factorA": {"name": "Factor A", "levels": ["A1", "A2"]},
        "factorB": {"name": "Factor B", "levels": ["B1", "B2"]},
        "cells": {
            "A1": {"B1": [1, 2], "B2": [3, 4]},
            "A2": {"B1": [5, 6], "B2": [9, 10]},
        },
    }
    shuffled_cells = list(reversed(two_way_base_cells()))
    shuffled_design = {"factorA": {"name": "Factor A", "levels": ["A1", "A2"]},
                       "factorB": {"name": "Factor B", "levels": ["B1", "B2"]},
                       "cells": shuffled_cells}
    nested_resp = two_way_anova(nested_design)
    shuffled_resp = two_way_anova(shuffled_design)
    cells32 = []
    nested32 = {"A1": {}, "A2": {}, "A3": {}}
    for ai in range(3):
        aname = "A%d" % (ai + 1)
        for bi in range(2):
            bname = "B%d" % (bi + 1)
            base = float(ai * 10 + bi * 2)
            vals = [base - 1.0, base, base + 1.0]
            cells32.append({"a": aname, "b": bname, "values": vals})
            nested32[aname][bname] = vals
    d32 = {"factorA": {"name": "Factor A", "levels": ["A1", "A2", "A3"]},
           "factorB": {"name": "Factor B", "levels": ["B1", "B2"]},
           "cells": cells32}
    d32_nested = {"factorA": {"name": "Factor A", "levels": ["A1", "A2", "A3"]},
                  "factorB": {"name": "Factor B", "levels": ["B1", "B2"]},
                  "cells": nested32}
    r32_resp = two_way_anova(d32)
    r32n_resp = two_way_anova(d32_nested)
    r32 = r32_resp.get("result", {}) if r32_resp.get("ok") else {}
    t02_ok = (nested_resp.get("ok") and shuffled_resp.get("ok")
              and nested_resp.get("result") == r
              and shuffled_resp.get("result") == r
              and r32_resp.get("ok") and r32n_resp.get("ok")
              and r32.get("design", {}).get("a") == 3
              and r32.get("design", {}).get("b") == 2
              and r32.get("design", {}).get("replicatesPerCell") == 3
              and r32.get("design", {}).get("totalN") == 18
              and r32.get("design", {}).get("cellCount") == 6
              and r32.get("dfA") == 2 and r32.get("dfB") == 1
              and r32.get("dfAB") == 2 and r32.get("dfError") == 12
              and r32.get("dfTotal") == 17
              and approx(r32.get("ssA") + r32.get("ssB") + r32.get("ssAB")
                         + r32.get("ssError"), r32.get("ssTotal"))
              and approx(r32.get("msError"), 1.0)
              and r32.get("resultDigest") == r32n_resp.get("result", {}).get("resultDigest")
              and finite_tree(r32))
    check("T02_two_way_nested_mapping_shuffled_cells_and_3x2_design", t02_ok,
          {"nestedEqualsList": nested_resp.get("result") == r,
           "shuffledEqualsList": shuffled_resp.get("result") == r,
           "design3x2": r32.get("design"), "df3x2": [r32.get("dfA"), r32.get("dfB"),
                                                     r32.get("dfAB"), r32.get("dfError"),
                                                     r32.get("dfTotal")],
           "nested3x2EqualsList": r32_resp.get("result") == r32n_resp.get("result")})

    # T03: invalid designs and zero error variance.
    def design_with_cells(cells, fa=None, fb=None):
        return {"factorA": fa or {"name": "Factor A", "levels": ["A1", "A2"]},
                "factorB": fb or {"name": "Factor B", "levels": ["B1", "B2"]},
                "cells": cells}

    te = {}
    te["notDict"] = record_error("T03_not_dict", two_way_anova([1, 2]))
    te["missingFactor"] = record_error("T03_missing_factor", two_way_anova(
        {"factorA": ["A1", "A2"], "cells": two_way_base_cells()}))
    te["badFactor"] = record_error("T03_bad_factor", two_way_anova(
        {"factorA": "bad", "factorB": ["B1", "B2"], "cells": two_way_base_cells()}))
    te["oneLevel"] = record_error("T03_one_level", two_way_anova(
        design_with_cells([], fa=["A1"])))
    te["dupLevel"] = record_error("T03_dup_level", two_way_anova(
        design_with_cells(two_way_base_cells(), fa=["A1", "a1"])))
    te["badCells"] = record_error("T03_bad_cells", two_way_anova(
        {"factorA": ["A1", "A2"], "factorB": ["B1", "B2"], "cells": None}))
    te["badCellObj"] = record_error("T03_bad_cell_obj", two_way_anova(
        design_with_cells([1])))
    te["badCellValues"] = record_error("T03_bad_cell_values", two_way_anova(
        design_with_cells([{"a": "A1", "b": "B1", "values": "x"},
                           {"a": "A1", "b": "B2", "values": [1, 2]},
                           {"a": "A2", "b": "B1", "values": [3, 4]},
                           {"a": "A2", "b": "B2", "values": [5, 6]}])))
    te["unknownLevel"] = record_error("T03_unknown_level", two_way_anova(
        design_with_cells([{"a": "ZZ", "b": "B1", "values": [1, 2]},
                           {"a": "A1", "b": "B2", "values": [3, 4]},
                           {"a": "A2", "b": "B1", "values": [5, 6]},
                           {"a": "A2", "b": "B2", "values": [7, 8]}])))
    te["missingCell"] = record_error("T03_missing_cell", two_way_anova(
        design_with_cells(two_way_base_cells()[:3])))
    te["duplicateCell"] = record_error("T03_duplicate_cell", two_way_anova(
        design_with_cells(two_way_base_cells() + [two_way_base_cells()[0]])))
    te["unequalReps"] = record_error("T03_unequal_reps", two_way_anova(
        design_with_cells([{"a": "A1", "b": "B1", "values": [1, 2, 99]},
                           {"a": "A1", "b": "B2", "values": [3, 4]},
                           {"a": "A2", "b": "B1", "values": [5, 6]},
                           {"a": "A2", "b": "B2", "values": [7, 8]}])))
    te["nOne"] = record_error("T03_n_one", two_way_anova(
        design_with_cells([{"a": "A1", "b": "B1", "values": [1]},
                           {"a": "A1", "b": "B2", "values": [3]},
                           {"a": "A2", "b": "B1", "values": [5]},
                           {"a": "A2", "b": "B2", "values": [7]}])))
    te["nZero"] = record_error("T03_n_zero", two_way_anova(
        design_with_cells([{"a": "A1", "b": "B1", "values": []},
                           {"a": "A1", "b": "B2", "values": [3, 4]},
                           {"a": "A2", "b": "B1", "values": [5, 6]},
                           {"a": "A2", "b": "B2", "values": [7, 8]}])))
    te["nonNumeric"] = record_error("T03_non_numeric", two_way_anova(
        design_with_cells([{"a": "A1", "b": "B1", "values": [1, "2"]},
                           {"a": "A1", "b": "B2", "values": [3, 4]},
                           {"a": "A2", "b": "B1", "values": [5, 6]},
                           {"a": "A2", "b": "B2", "values": [7, 8]}])))
    te["boolValue"] = record_error("T03_bool_value", two_way_anova(
        design_with_cells([{"a": "A1", "b": "B1", "values": [1, True]},
                           {"a": "A1", "b": "B2", "values": [3, 4]},
                           {"a": "A2", "b": "B1", "values": [5, 6]},
                           {"a": "A2", "b": "B2", "values": [7, 8]}])))
    te["nan"] = record_error("T03_nan", two_way_anova(
        design_with_cells([{"a": "A1", "b": "B1", "values": [1, float("nan")]},
                           {"a": "A1", "b": "B2", "values": [3, 4]},
                           {"a": "A2", "b": "B1", "values": [5, 6]},
                           {"a": "A2", "b": "B2", "values": [7, 8]}])))
    te["inf"] = record_error("T03_inf", two_way_anova(
        design_with_cells([{"a": "A1", "b": "B1", "values": [float("inf"), 2]},
                           {"a": "A1", "b": "B2", "values": [3, 4]},
                           {"a": "A2", "b": "B1", "values": [5, 6]},
                           {"a": "A2", "b": "B2", "values": [7, 8]}])))
    te["zeroError"] = record_error("T03_zero_error", two_way_anova(
        design_with_cells([{"a": "A1", "b": "B1", "values": [1, 1]},
                           {"a": "A1", "b": "B2", "values": [2, 2]},
                           {"a": "A2", "b": "B1", "values": [3, 3]},
                           {"a": "A2", "b": "B2", "values": [4, 4]}])))
    texpected = {
        "notDict": "invalid_design", "missingFactor": "missing_factor",
        "badFactor": "invalid_factor", "oneLevel": "insufficient_factor_levels",
        "dupLevel": "duplicate_factor_level", "badCells": "invalid_cells",
        "badCellObj": "invalid_cells", "badCellValues": "invalid_cell_values",
        "unknownLevel": "unknown_factor_level", "missingCell": "missing_cell",
        "duplicateCell": "duplicate_cell", "unequalReps": "unequal_replicates",
        "nOne": "insufficient_replicates", "nZero": "empty_cell_values",
        "nonNumeric": "non_numeric_value", "boolValue": "non_numeric_value",
        "nan": "non_finite_value", "inf": "non_finite_value",
        "zeroError": "zero_error_variance", "overflow": "numeric_overflow",
    }
    te["overflow"] = record_error("T03_overflow", two_way_anova(
        design_with_cells([{"a": "A1", "b": "B1", "values": [1e308, -1e308]},
                           {"a": "A1", "b": "B2", "values": [1e308, -1e308]},
                           {"a": "A2", "b": "B1", "values": [1e308, -1e308]},
                           {"a": "A2", "b": "B2", "values": [1e308, -1e308]}])))
    t03_ok = all(expect_error("T03_" + tag, resp, "validation_failed", reason)
                 for tag, resp in te.items() for reason in [texpected[tag]])
    tsess = PrismSession("c05-t03")
    tsnap = snapshot_copy(tsess)
    tsess_bad = tsess.run_two_way_anova(design_with_cells(two_way_base_cells()[:3]))
    record_error("T03_session_atomic", tsess_bad)
    t03_ok = (t03_ok and expect_error("T03_session_atomic", tsess_bad,
                                      "validation_failed", "missing_cell")
              and snapshot_copy(tsess) == tsnap)
    check("T03_two_way_invalid_unbalanced_replicates_types_zero_error_atomic", t03_ok,
          {"errors": {tag: (resp.get("error", {}).get("code"),
                            resp.get("error", {}).get("reason"))
                      for tag, resp in te.items()},
           "sessionSnapshotUnchanged": snapshot_copy(tsess) == tsnap})

    # T04: effect sizes, partial eta squared and decomposition identities.
    eff = r.get("effectSizes", {})
    t04_ok = (eff.get("A", {}).get("partialEtaSquared") == r.get("partialEtaSquaredA")
              and eff.get("B", {}).get("partialEtaSquared") == r.get("partialEtaSquaredB")
              and eff.get("AB", {}).get("partialEtaSquared") == r.get("partialEtaSquaredAB")
              and approx(r.get("partialEtaSquaredA"), 50.0 / (50.0 + 2.0))
              and approx(r.get("partialEtaSquaredB"), 18.0 / (18.0 + 2.0))
              and approx(r.get("partialEtaSquaredAB"), 2.0 / (2.0 + 2.0))
              and approx(r.get("etaSquaredA"), 50.0 / 72.0)
              and approx(r.get("etaSquaredB"), 18.0 / 72.0)
              and approx(r.get("etaSquaredAB"), 2.0 / 72.0)
              and eff.get("A", {}).get("partialEtaSquaredFormula") == "ssA/(ssA+ssError)"
              and eff.get("B", {}).get("partialEtaSquaredFormula") == "ssB/(ssB+ssError)"
              and eff.get("AB", {}).get("partialEtaSquaredFormula") == "ssAB/(ssAB+ssError)"
              and eff.get("A", {}).get("etaSquaredFormula") == "ssA/ssTotal"
              and eff.get("B", {}).get("etaSquaredFormula") == "ssB/ssTotal"
              and eff.get("AB", {}).get("etaSquaredFormula") == "ssAB/ssTotal"
              and approx(eff.get("A", {}).get("pValue"), p_a)
              and approx(eff.get("B", {}).get("pValue"), p_b)
              and approx(eff.get("AB", {}).get("pValue"), p_ab)
              and r.get("dfA") + r.get("dfB") + r.get("dfAB") + r.get("dfError")
              == r.get("dfTotal")
              and r.get("design", {}).get("totalN") - 1 == r.get("dfTotal")
              and approx(r.get("ssDecomposition", {}).get("componentSum"), 72.0)
              and approx(r.get("ssDecomposition", {}).get("ssTotal"), 72.0)
              and finite_tree(eff) and json_clean(eff))
    check("T04_two_way_partial_eta_eta_effect_sizes_and_decomposition", t04_ok,
          {"partialEtaSquared": {"A": r.get("partialEtaSquaredA"),
                                 "B": r.get("partialEtaSquaredB"),
                                 "AB": r.get("partialEtaSquaredAB")},
           "etaSquared": {"A": r.get("etaSquaredA"), "B": r.get("etaSquaredB"),
                          "AB": r.get("etaSquaredAB")},
           "ssDecomposition": r.get("ssDecomposition"),
           "dfTotalIdentity": [r.get("dfA"), r.get("dfB"), r.get("dfAB"),
                               r.get("dfError"), r.get("dfTotal")]})
    EXTRAS["twoway"] = {
        "result": r,
        "nestedEqualsList": nested_resp.get("result") == r,
        "shuffledEqualsList": shuffled_resp.get("result") == r,
        "design3x2": {"result": r32, "nestedEqualsList": r32_resp.get("result") == r32n_resp.get("result")},
        "invalidErrors": {tag: {"code": resp.get("error", {}).get("code"),
                                "reason": resp.get("error", {}).get("reason")}
                          for tag, resp in te.items()},
        "sessionAtomicSnapshotUnchanged": snapshot_copy(tsess) == tsnap,
    }


# ---------------- multiple comparisons tests ----------------
def manual_holm(raw_ps):
    m = len(raw_ps)
    order = sorted(range(m), key=lambda idx: (raw_ps[idx], idx))
    ranks = [0] * m
    adjusted = [0.0] * m
    running = 0.0
    for rank, idx in enumerate(order, 1):
        ranks[idx] = rank
        candidate = min(1.0, raw_ps[idx] * float(m - rank + 1))
        if candidate < running:
            candidate = running
        running = candidate
        adjusted[idx] = candidate
    return ranks, adjusted


def run_comparison_tests(schema):
    groups = [{"name": "A", "values": [1, 2, 3]},
              {"name": "B", "values": [4, 5, 6]},
              {"name": "C", "values": [7, 8, 9]}]
    ow_resp = one_way_anova(groups)
    ow = ow_resp.get("result", {}) if ow_resp.get("ok") else {}
    bonf_resp = compare_means(groups, method="bonferroni", alpha=0.05)
    holm_resp = compare_means(ow, method="holm", alpha=0.05)
    b = bonf_resp.get("result", {}) if bonf_resp.get("ok") else {}
    h = holm_resp.get("result", {}) if holm_resp.get("ok") else {}
    bc = b.get("comparisons", [])
    hc = h.get("comparisons", [])
    raw_manual = []
    for comp in bc:
        ga, gb = comp["groupA"], comp["groupB"]
        diff = ga["mean"] - gb["mean"]
        se = math.sqrt(ow.get("msWithin", 0) * (1.0 / ga["n"] + 1.0 / gb["n"]))
        t_stat = diff / se
        raw_p = worker_two_sided_p(t_stat, ow.get("dfWithin", 1))
        raw_manual.append({"diff": diff, "se": se, "t": t_stat, "rawP": raw_p})
    b_expected = [min(1.0, x["rawP"] * 3.0) for x in raw_manual]
    h_ranks, h_expected = manual_holm([x["rawP"] for x in raw_manual])
    m01_ok = (bonf_resp.get("ok") and holm_resp.get("ok")
              and b.get("schema") == COMPARISONS_SCHEMA
              and b.get("analysisType") == "multiple_comparisons"
              and b.get("correctionMethod") == "bonferroni"
              and b.get("alpha") == 0.05
              and b.get("family") == {"type": "all_pairwise",
                                      "definition": "all k(k-1)/2 unordered pairwise comparisons among k groups",
                                      "k": 3, "m": 3, "familySize": 3,
                                      "comparisonCount": 3, "allPairwise": True,
                                      "pairOrder": "original_group_order"}
              and b.get("comparisonCount") == 3 and b.get("k") == 3
              and b.get("N") == 9 and b.get("dfWithin") == 6
              and approx(b.get("msWithin"), 1.0)
              and b.get("correction", {}).get("rejectionRule")
              == "adjustedPValue <= alpha"
              and b.get("methodDetails", {}).get("df") == 6
              and [c.get("comparisonId") for c in bc]
              == ["cmp-0001", "cmp-0002", "cmp-0003"]
              and [(c["groupA"]["name"], c["groupB"]["name"]) for c in bc]
              == [("A", "B"), ("A", "C"), ("B", "C")]
              and [c.get("differenceDirection") for c in bc] == ["groupA - groupB"] * 3
              and all(approx(c["meanDifference"], raw_manual[i]["diff"])
                      and approx(c["standardError"], raw_manual[i]["se"])
                      and approx(c["t"], raw_manual[i]["t"])
                      and approx(c["rawPValue"], raw_manual[i]["rawP"], 1e-11)
                      and c["df"] == 6
                      and approx(c["rawPValue"], worker_two_sided_p(c["t"], 6), 1e-11)
                      and approx(c["adjustedPValue"], b_expected[i], 1e-12)
                      and c["rawPValue"] <= c["adjustedPValue"] <= 1.0
                      and c["reject"] is (c["adjustedPValue"] <= 0.05)
                      for i, c in enumerate(bc))
              and [c.get("rank") for c in bc] == manual_holm([x["rawP"] for x in raw_manual])[0]
              and all(approx(c["adjustedPValue"], h_expected[i], 1e-12)
                      and c["rank"] == h_ranks[i]
                      and approx(c["alphaThreshold"], 0.05 / (3 - h_ranks[i] + 1))
                      and c["reject"] is (c["adjustedPValue"] <= 0.05)
                      for i, c in enumerate(hc))
              and h.get("correction", {}).get("rejectionRule")
              == "adjustedPValue <= alpha"
              and h.get("family", {}).get("m") == 3
              and finite_tree(b) and finite_tree(h) and json_clean(b) and json_clean(h))
    check("M01_multiple_comparisons_all_pairs_bonferroni_holm_formulas_ranks", m01_ok,
          {"bonferroni": {"correctionMethod": b.get("correctionMethod"),
                          "family": b.get("family"),
                          "comparisons": [
                              {"id": c.get("comparisonId"),
                               "groupA": c.get("groupA"),
                               "groupB": c.get("groupB"),
                               "meanDifference": c.get("meanDifference"),
                               "standardError": c.get("standardError"),
                               "t": c.get("t"), "df": c.get("df"),
                               "rawPValue": c.get("rawPValue"),
                               "rank": c.get("rank"),
                               "adjustedPValue": c.get("adjustedPValue"),
                               "reject": c.get("reject")} for c in bc]},
           "holm": {"correctionMethod": h.get("correctionMethod"),
                    "comparisons": [
                        {"id": c.get("comparisonId"), "rank": c.get("rank"),
                         "rawPValue": c.get("rawPValue"),
                         "adjustedPValue": c.get("adjustedPValue"),
                         "alphaThreshold": c.get("alphaThreshold"),
                         "reject": c.get("reject")} for c in hc]}})

    # M02: ties, deterministic rank order, monotonic Holm, <= rejection boundary.
    tie_groups = [{"name": "A", "values": [-1, 1]},
                  {"name": "B", "values": [0, 2]},
                  {"name": "C", "values": [1, 3]},
                  {"name": "D", "values": [2, 4]}]
    tie_h_resp = compare_means(tie_groups, method="holm", alpha=0.05)
    tie_b_resp = compare_means(tie_groups, method="bonferroni", alpha=0.05)
    th = tie_h_resp.get("result", {}) if tie_h_resp.get("ok") else {}
    tb = tie_b_resp.get("result", {}) if tie_b_resp.get("ok") else {}
    thc = th.get("comparisons", [])
    tbc = tb.get("comparisons", [])
    tie_manual_ranks, tie_manual_adj = manual_holm([c.get("rawPValue", 0.0) for c in thc])
    tie_p_sort = sorted(range(len(thc)), key=lambda idx: (thc[idx].get("rawPValue", 0.0), idx))
    tie_ranks_expected = [4, 2, 1, 5, 3, 6]
    # boundary exact <=: pick pair A-D (index 2), adjusted p < 1
    adj_boundary = thc[2].get("adjustedPValue") if len(thc) > 2 else None
    at_boundary = compare_means(tie_groups, method="holm", alpha=adj_boundary) if (
        isinstance(adj_boundary, (int, float)) and 0 < adj_boundary < 1) else {}
    below_boundary = compare_means(tie_groups, method="holm",
                                   alpha=math.nextafter(adj_boundary, 0.0)) if (
        isinstance(adj_boundary, (int, float)) and 0 < adj_boundary < 1) else {}
    at_cmp = at_boundary.get("result", {}).get("comparisons", []) if at_boundary.get("ok") else []
    below_cmp = below_boundary.get("result", {}).get("comparisons", []) if below_boundary.get("ok") else []
    b_adj_boundary = tbc[2].get("adjustedPValue") if len(tbc) > 2 else None
    bonf_at = compare_means(tie_groups, method="bonferroni", alpha=b_adj_boundary) if (
        isinstance(b_adj_boundary, (int, float)) and 0 < b_adj_boundary < 1) else {}
    bonf_below = compare_means(tie_groups, method="bonferroni",
                               alpha=math.nextafter(b_adj_boundary, 0.0)) if (
        isinstance(b_adj_boundary, (int, float)) and 0 < b_adj_boundary < 1) else {}
    m02_ok = (tie_h_resp.get("ok") and tie_b_resp.get("ok")
              and th.get("family", {}).get("m") == 6
              and th.get("family", {}).get("familySize") == 6
              and len(thc) == 6
              and [c.get("rank") for c in thc] == tie_ranks_expected
              and all(c.get("rank") == tie_manual_ranks[i]
                      and approx(c.get("adjustedPValue"), tie_manual_adj[i], 1e-12)
                      and c.get("reject") is (c.get("adjustedPValue") <= 0.05)
                      for i, c in enumerate(thc))
              and approx(thc[0]["rawPValue"], thc[3]["rawPValue"], 1e-14)
              and approx(thc[0]["rawPValue"], thc[5]["rawPValue"], 1e-14)
              and approx(thc[1]["rawPValue"], thc[4]["rawPValue"], 1e-14)
              and approx(thc[0]["adjustedPValue"], thc[3]["adjustedPValue"], 1e-14)
              and approx(thc[0]["adjustedPValue"], thc[5]["adjustedPValue"], 1e-14)
              and approx(thc[1]["adjustedPValue"], thc[4]["adjustedPValue"], 1e-14)
              and all(thc[tie_p_sort[i]]["rawPValue"] <= thc[tie_p_sort[i + 1]]["rawPValue"]
                      for i in range(5))
              and all(thc[tie_p_sort[i]]["adjustedPValue"] <= thc[tie_p_sort[i + 1]]["adjustedPValue"]
                      for i in range(5))
              and all(approx(c.get("adjustedPValue"),
                             min(1.0, c.get("rawPValue", 0) * 6.0), 1e-12)
                      for c in tbc)
              and isinstance(adj_boundary, (int, float)) and 0 < adj_boundary < 1
              and len(at_cmp) == 6 and len(below_cmp) == 6
              and at_cmp[2].get("reject") is True and below_cmp[2].get("reject") is False
              and bonf_at.get("ok") and bonf_below.get("ok")
              and bonf_at["result"]["comparisons"][2].get("reject") is True
              and bonf_below["result"]["comparisons"][2].get("reject") is False
              and tie_h_resp.get("resultDigest")
              == compare_means(copy.deepcopy(tie_groups), method="holm", alpha=0.05).get("resultDigest"))
    check("M02_holm_ties_deterministic_rank_monotonic_rejection_boundary", m02_ok,
          {"rawPs": [c.get("rawPValue") for c in thc],
           "ranks": [c.get("rank") for c in thc],
           "adjustedHolm": [c.get("adjustedPValue") for c in thc],
           "adjustedBonf": [c.get("adjustedPValue") for c in tbc],
           "boundary": {"alpha": adj_boundary,
                        "atReject": at_cmp[2].get("reject") if len(at_cmp) > 2 else None,
                        "belowReject": below_cmp[2].get("reject") if len(below_cmp) > 2 else None,
                        "bonfAlpha": b_adj_boundary,
                        "bonfAtReject": (bonf_at.get("result", {}).get("comparisons", [{}])[2].get("reject")
                                         if bonf_at.get("ok") else None),
                        "bonfBelowReject": (bonf_below.get("result", {}).get("comparisons", [{}])[2].get("reject")
                                            if bonf_below.get("ok") else None)}})

    # M03: subset family, rejected-set relation, invalid alpha/method/pairs/errors.
    sub_resp = compare_means(groups, method="holm", alpha=0.05,
                             pairs=[["C", "A"], {"groupA": "B", "groupB": "C"}])
    sub = sub_resp.get("result", {}) if sub_resp.get("ok") else {}
    subc = sub.get("comparisons", [])
    sub_raw = [c.get("rawPValue", 0.0) for c in subc]
    sub_ranks, sub_adj = manual_holm(sub_raw)
    me = {}
    me["unknownGroup"] = record_error("M03_unknown_group", compare_means(
        groups, pairs=[["A", "Missing"]]))
    me["duplicatePair"] = record_error("M03_duplicate_pair", compare_means(
        groups, pairs=[["A", "B"], ["B", "A"]]))
    me["sameGroup"] = record_error("M03_same_group", compare_means(
        groups, pairs=[["A", "A"]]))
    me["badPairShape"] = record_error("M03_bad_pair_shape", compare_means(
        groups, pairs=[["A"]]))
    me["emptyPairs"] = record_error("M03_empty_pairs", compare_means(
        groups, pairs=[]))
    me["badPairsType"] = record_error("M03_bad_pairs_type", compare_means(
        groups, pairs="x"))
    me["badPairObj"] = record_error("M03_bad_pair_obj", compare_means(
        groups, pairs=[{"groupA": "A"}]))
    for idx, bad_alpha in enumerate([0, 1, -0.1, float("nan"), float("inf"),
                                     "0.05", True]):
        me["alpha_%d" % idx] = record_error("M03_alpha_%d" % idx,
                                            compare_means(groups, alpha=bad_alpha))
    for idx, bad_method in enumerate(["tukey", "none", None, 1]):
        me["method_%d" % idx] = record_error("M03_method_%d" % idx,
                                             compare_means(groups, method=bad_method))
    me["conflict"] = record_error("M03_conflict", compare_means(
        groups, method="bonferroni", correction_method="holm"))
    me["badSource"] = record_error("M03_bad_source", compare_means({"x": 1}))
    me["malformedOneWay"] = record_error("M03_malformed_one_way", compare_means(
        {"schema": ANOVA_ONE_WAY_SCHEMA, "groups": [{"groupId": "g", "name": "A",
                                                     "n": 2, "mean": 1}],
         "dfWithin": 1, "msWithin": 1.0, "N": 2, "k": 1}))
    me["oneGroupList"] = record_error("M03_one_group_list", compare_means(
        [{"name": "A", "values": [1, 2]}]))
    me["zeroWithin"] = record_error("M03_zero_within", compare_means(
        [{"name": "A", "values": [1, 1]}, {"name": "B", "values": [2, 2]}]))
    expected_me = {
        "unknownGroup": ("validation_failed", "unknown_group"),
        "duplicatePair": ("validation_failed", "duplicate_comparison_pair"),
        "sameGroup": ("validation_failed", "invalid_comparison_pair"),
        "badPairShape": ("validation_failed", "invalid_comparison_pair"),
        "emptyPairs": ("validation_failed", "invalid_comparison_pairs"),
        "badPairsType": ("validation_failed", "invalid_comparison_pairs"),
        "badPairObj": ("validation_failed", "invalid_comparison_pair"),
        "alpha_0": ("validation_failed", "invalid_alpha"),
        "alpha_1": ("validation_failed", "invalid_alpha"),
        "alpha_2": ("validation_failed", "invalid_alpha"),
        "alpha_3": ("validation_failed", "invalid_alpha"),
        "alpha_4": ("validation_failed", "invalid_alpha"),
        "alpha_5": ("validation_failed", "invalid_alpha"),
        "alpha_6": ("validation_failed", "invalid_alpha"),
        "method_0": ("validation_failed", "invalid_correction_method"),
        "method_1": ("validation_failed", "invalid_correction_method"),
        "method_2": ("validation_failed", "invalid_correction_method"),
        "method_3": ("validation_failed", "invalid_correction_method"),
        "conflict": ("validation_failed", "conflicting_correction_method"),
        "badSource": ("validation_failed", "invalid_comparison_source"),
        "malformedOneWay": ("validation_failed", "invalid_one_way_result"),
        "oneGroupList": ("validation_failed", "invalid_group_count"),
        "zeroWithin": ("validation_failed", "zero_within_variance"),
    }
    sub_ok = (sub_resp.get("ok") and sub.get("family", {}).get("type") == "explicit_subset"
              and sub.get("family", {}).get("m") == 2
              and "explicit requested subset" in sub.get("family", {}).get("definition", "")
              and sub.get("family", {}).get("pairOrder") == "requested"
              and len(subc) == 2
              and (subc[0]["groupA"]["name"], subc[0]["groupB"]["name"]) == ("C", "A")
              and (subc[1]["groupA"]["name"], subc[1]["groupB"]["name"]) == ("B", "C")
              and approx(subc[0]["meanDifference"], 6.0)
              and approx(subc[1]["meanDifference"], -3.0)
              and [c.get("rank") for c in subc] == sub_ranks
              and all(approx(c.get("adjustedPValue"), sub_adj[i], 1e-12)
                      and c.get("reject") is (c.get("adjustedPValue") <= 0.05)
                      for i, c in enumerate(subc)))
    method_ok = all(expect_error("M03_" + tag, resp, code, reason)
                    for tag, resp in me.items()
                    for code, reason in [expected_me[tag]])
    # alias correction_method equals canonical method
    alias = compare_means(groups, correction_method="bonferroni", alpha=0.05)
    alias_ok = alias.get("ok") and alias.get("result") == b
    # rejection set relation across alphas
    rel_ok = True
    rel_records = []
    for alpha in (0.05, 0.01, 0.001):
        rb = compare_means(groups, method="bonferroni", alpha=alpha).get("result", {})
        rh = compare_means(groups, method="holm", alpha=alpha).get("result", {})
        cb = rb.get("comparisons", [])
        ch = rh.get("comparisons", [])
        same = len(cb) == len(ch) == 3
        for i in range(min(len(cb), len(ch))):
            if cb[i].get("reject") and not ch[i].get("reject"):
                same = False
            if ch[i].get("adjustedPValue", 2) > cb[i].get("adjustedPValue", -1) + 1e-12:
                same = False
        if rh.get("rejectedCount", -1) < rb.get("rejectedCount", 1):
            same = False
        rel_records.append({"alpha": alpha, "bonfRejected": rb.get("rejectedCount"),
                            "holmRejected": rh.get("rejectedCount"), "ok": same})
        rel_ok = rel_ok and same
    m03_ok = sub_ok and method_ok and alias_ok and rel_ok
    check("M03_multiple_subset_family_errors_and_rejection_set_relation", m03_ok,
          {"subset": {"family": sub.get("family"), "comparisons": subc},
           "errors": {tag: (resp.get("error", {}).get("code"),
                            resp.get("error", {}).get("reason"))
                      for tag, resp in me.items()},
           "aliasEqualsMethod": alias_ok, "rejectionSetRelation": rel_records})

    # M04: source forms (groups / result dict / ok envelope) identical, determinism.
    direct = compare_means(groups, method="holm", alpha=0.05)
    via_result = compare_means(ow, method="holm", alpha=0.05)
    via_envelope = compare_means(ow_resp, method="holm", alpha=0.05)
    via_multiple = multiple_comparisons(groups, method="holm", alpha=0.05)
    m04_ok = (direct.get("ok") and via_result.get("ok") and via_envelope.get("ok")
              and via_multiple.get("ok")
              and direct.get("result") == via_result.get("result")
              and direct.get("result") == via_envelope.get("result")
              and direct.get("resultDigest") == via_multiple.get("resultDigest")
              and via_result.get("result", {}).get("oneWayResultDigest") == ow.get("resultDigest")
              and direct.get("result", {}).get("inputDigest", "").startswith("sha256:")
              and direct.get("result", {}).get("resultDigest", "").startswith("sha256:")
              and direct.get("result", {}).get("methodDetails", {}).get("meanDifference")
              == "groupA.mean - groupB.mean"
              and direct.get("result", {}).get("methodDetails", {}).get("tStatistic")
              == "meanDifference / standardError"
              and finite_tree(direct.get("result")) and json_clean(direct.get("result")))
    check("M04_comparison_source_forms_group_result_envelope_identical_deterministic", m04_ok,
          {"directDigest": direct.get("resultDigest"),
           "viaResultDigest": via_result.get("resultDigest"),
           "viaEnvelopeDigest": via_envelope.get("resultDigest"),
           "viaMultipleDigest": via_multiple.get("resultDigest"),
           "oneWayResultDigest": ow.get("resultDigest")})
    EXTRAS["comparisons"] = {
        "bonferroni": b, "holm": h,
        "subset": {"result": sub},
        "ties": {"holm": th, "bonferroni": tb},
        "rejectionBoundary": {"alpha": adj_boundary,
                              "atReject": at_cmp[2].get("reject") if len(at_cmp) > 2 else None,
                              "belowReject": below_cmp[2].get("reject") if len(below_cmp) > 2 else None},
        "errors": {tag: {"code": resp.get("error", {}).get("code"),
                         "reason": resp.get("error", {}).get("reason")}
                   for tag, resp in me.items()},
        "sourceFormDigests": {"direct": direct.get("resultDigest"),
                              "viaResult": via_result.get("resultDigest"),
                              "viaEnvelope": via_envelope.get("resultDigest"),
                              "viaMultiple": via_multiple.get("resultDigest")},
    }


# ---------------- grouped/unsupported/read-only/snapshot tests ----------------
def run_grouped_and_io_tests(schema):
    # Column and XY session tables are unsupported for session-sourced ANOVA.
    c = PrismSession("c05-col")
    c.paste_columns("1\t2\n3\t4", ("A", "B"), start_row=1)
    csnap = snapshot_copy(c)
    cg = [{"name": "C1", "values": [1, 2, 3]}, {"name": "C2", "values": [4, 5, 6]}]
    ce1 = record_error("I01_column_one_way", c.run_one_way_anova())
    ce2 = record_error("I01_column_compare", c.run_multiple_comparisons())
    ce3 = record_error("I01_column_compare_alias", c.compare_means())
    explicit_on_col = c.run_one_way_anova(cg)
    explicit_cmp_on_col = c.compare_means(cg)
    col_ok = (expect_error("I01_column_one_way", ce1, "unsupported_operation",
                           "unsupported_table_kind_for_anova")
              and ce1.get("error", {}).get("details", {}).get("tableKind") == "column"
              and expect_error("I01_column_compare", ce2, "unsupported_operation",
                               "unsupported_table_kind_for_anova")
              and expect_error("I01_column_compare_alias", ce3, "unsupported_operation",
                               "unsupported_table_kind_for_anova")
              and explicit_on_col.get("ok") and explicit_cmp_on_col.get("ok")
              and snapshot_copy(c) == csnap)

    xy = PrismSession("c05-xy")
    xres = xy.create_table("xy", name="C05 XY", table_id="table-c05-x",
                           x_column={"name": "X"}, y_columns=[{"name": "Y"}])
    xysnap = snapshot_copy(xy)
    xe1 = record_error("I01_xy_one_way", xy.run_one_way_anova())
    xe2 = record_error("I01_xy_compare", xy.run_multiple_comparisons())
    xy_ok = (xres.get("ok")
             and expect_error("I01_xy_one_way", xe1, "unsupported_operation",
                              "unsupported_table_kind_for_anova")
             and xe1.get("error", {}).get("details", {}).get("tableKind") == "xy"
             and expect_error("I01_xy_compare", xe2, "unsupported_operation",
                              "unsupported_table_kind_for_anova")
             and snapshot_copy(xy) == xysnap)

    # Grouped all-empty group -> empty_group_values; single group -> invalid_group_count.
    empty = PrismSession("c05-empty")
    ev = empty.create_table("grouped", name="Empty", groups=[
        {"name": "E1", "subcolumns": [{"name": "r1"}]},
        {"name": "E2", "subcolumns": [{"name": "r1"}]}])
    esnap = snapshot_copy(empty)
    ee = record_error("I01_empty_grouped", empty.run_one_way_anova())
    empty_ok = (ev.get("ok") and expect_error("I01_empty_grouped", ee,
                                               "validation_failed", "empty_group_values")
                and snapshot_copy(empty) == esnap)
    one = PrismSession("c05-one-group")
    ov = one.create_table("grouped", name="One", groups=[
        {"name": "Only", "subcolumns": [{"name": "r1"}, {"name": "r2"}]}])
    olay = ov.get("layout", {}) if ov.get("ok") else {}
    ogid = olay.get("groups", [{}])[0].get("groupId", "group-0001")
    osubs = olay.get("groupToSubcolumns", {}).get(ogid, [])
    if len(osubs) >= 2:
        one.set_subcolumn_value(ogid, osubs[0], 1, 1)
        one.set_subcolumn_value(ogid, osubs[1], 2, 2)
        one.set_subcolumn_value(ogid, osubs[0], 2, 3)
    one_snap = snapshot_copy(one)
    oe = record_error("I01_single_grouped", one.run_one_way_anova())
    one_group_ok = (expect_error("I01_single_grouped", oe, "validation_failed",
                                 "invalid_group_count")
                    and snapshot_copy(one) == one_snap)

    # Grouped zero within variance.
    zw = PrismSession("c05-zw")
    zv = zw.create_table("grouped", name="ZW", groups=[
        {"name": "Z1", "subcolumns": [{"name": "r1"}, {"name": "r2"}]},
        {"name": "Z2", "subcolumns": [{"name": "r1"}, {"name": "r2"}]}])
    zlay = zv.get("layout", {})
    zg = [g["groupId"] for g in zlay.get("groups", [])]
    if len(zg) == 2:
        for gi, val in ((0, 1), (1, 2)):
            for sid in zlay["groupToSubcolumns"][zg[gi]]:
                for row in (1, 2):
                    zw.set_subcolumn_value(zg[gi], sid, row, val)
    zsnap = snapshot_copy(zw)
    ze = record_error("I01_zero_within_grouped", zw.run_one_way_anova())
    zw_ok = (expect_error("I01_zero_within_grouped", ze, "validation_failed",
                          "zero_within_variance")
             and snapshot_copy(zw) == zsnap)

    # Legacy 13-key snapshot shape unchanged and reopen still runs C05 read-only.
    shape = PrismSession("c05-shape")
    shape_keys = sorted(shape.to_snapshot().keys())
    shape_ok = shape_keys == sorted([
        "schema", "sessionId", "table", "analysisColumns", "parameters",
        "analysisStarted", "graph", "documentVersion", "versionCounter",
        "runCounter", "result", "resultError", "frozen"])
    gsess, glay, gids = make_grouped_c05_session("c05-reopen")
    before = gsess.run_one_way_anova()
    snap = gsess.to_snapshot()
    reopened = PrismSession.from_snapshot(snap, stats_engine=StatsEngine(),
                                          session_id="c05-reopen2")
    reopened_resp = reopened.run_one_way_anova()
    reopen_ok = (before.get("ok") and reopened_resp.get("ok")
                 and reopened_resp.get("result") == before.get("result")
                 and sorted(snap.keys()) == shape_keys)
    i01_ok = (col_ok and xy_ok and empty_ok and one_group_ok and zw_ok
              and shape_ok and reopen_ok
              and O05_DATA.get("oneWay", {}).get("N") == 10
              and O05_DATA.get("multiple", {}).get("family", {}).get("m") == 1)
    check("I01_unsupported_kinds_empty_groups_and_legacy_snapshot_reopen", i01_ok,
          {"columnUnsupported": [ce1.get("error", {}).get("reason"),
                                 ce2.get("error", {}).get("reason"),
                                 ce3.get("error", {}).get("reason")],
           "columnExplicitStillWorks": explicit_on_col.get("ok") and explicit_cmp_on_col.get("ok"),
           "xyUnsupported": [xe1.get("error", {}).get("reason"),
                             xe2.get("error", {}).get("reason")],
           "groupedEmptyError": ee.get("error", {}).get("reason"),
           "groupedSingleGroupError": oe.get("error", {}).get("reason"),
           "groupedZeroWithinError": ze.get("error", {}).get("reason"),
           "snapshotTopLevelKeys": shape_keys,
           "reopenResultEqual": reopened_resp.get("result") == before.get("result"),
           "snapshotUnchangedOnSuccess": True})
    EXTRAS["groupedErrors"] = {
        "groupedOneWay": copy.deepcopy(O05_DATA.get("oneWay", {})),
        "groupedMultiple": copy.deepcopy(O05_DATA.get("multiple", {})),
        "unsupported": {
            "column": {"oneWay": {"code": ce1.get("error", {}).get("code"),
                                  "reason": ce1.get("error", {}).get("reason")},
                       "compare": {"code": ce2.get("error", {}).get("code"),
                                   "reason": ce2.get("error", {}).get("reason")},
                       "explicitStillWorks": explicit_on_col.get("ok") and explicit_cmp_on_col.get("ok")},
            "xy": {"oneWay": {"code": xe1.get("error", {}).get("code"),
                              "reason": xe1.get("error", {}).get("reason")},
                   "compare": {"code": xe2.get("error", {}).get("code"),
                               "reason": xe2.get("error", {}).get("reason")}},
            "groupedEmpty": ee.get("error", {}).get("reason"),
            "groupedSingleGroup": oe.get("error", {}).get("reason"),
            "groupedZeroWithin": ze.get("error", {}).get("reason"),
        },
        "snapshotShape": {"topLevelKeys": shape_keys,
                          "reopenResultEqual": reopened_resp.get("result") == before.get("result"),
                          "keysCount": len(shape_keys)},
    }


# ---------------- unicode / boundaries ----------------
def run_unicode_boundary_tests(schema):
    # U01: Unicode/Chinese names, custom IDs, casefold group references, deterministic.
    ugroups = [
        {"name": "对照组", "values": [-2, -1, 0]},
        {"name": "处理组", "values": [4, 5, 6]},
        {"name": "安慰剂组", "values": [1, 2, 3]},
    ]
    uresp1 = one_way_anova(ugroups)
    uresp2 = one_way_anova(copy.deepcopy(ugroups))
    ur = uresp1.get("result", {}) if uresp1.get("ok") else {}
    ucmp = compare_means(ur, method="holm", pairs=[["处理组", "对照组"],
                                                   {"groupA": "安慰剂组", "groupB": "处理组"}])
    ucmp_r = ucmp.get("result", {}) if ucmp.get("ok") else {}
    ucmpc = ucmp_r.get("comparisons", [])
    # two-way Chinese factors/levels/nested mapping
    cn_design = {
        "factorA": {"name": "剂量", "levels": ["低剂量", "高剂量"]},
        "factorB": {"name": "性别", "levels": ["男", "女"]},
        "cells": {
            "低剂量": {"男": [1, 2], "女": [3, 4]},
            "高剂量": {"男": [5, 6], "女": [9, 10]},
        },
    }
    cn_resp = two_way_anova(cn_design)
    cn = cn_resp.get("result", {}) if cn_resp.get("ok") else {}
    cn_resp2 = two_way_anova(copy.deepcopy(cn_design))
    # casefold Latin names resolution
    latin_groups = [{"name": "Alpha", "values": [1, 2, 3]},
                    {"name": "Beta", "values": [4, 5, 6]},
                    {"name": "Gamma", "values": [7, 8, 9]}]
    latin_cmp = compare_means(latin_groups, pairs=[["beta", "ALPHA"], {"groupA": "gAmMa",
                                                                      "groupB": "Beta"}])
    latin_r = latin_cmp.get("result", {}) if latin_cmp.get("ok") else {}
    latin_c = latin_r.get("comparisons", [])
    custom_id = one_way_anova([{"name": "甲", "groupId": "组-1", "values": [1, 2, 3]},
                               {"name": "乙", "groupId": "组-2", "values": [4, 5, 6]}])
    custom_r = custom_id.get("result", {}) if custom_id.get("ok") else {}
    u01_ok = (uresp1.get("ok") and ur == uresp2.get("result")
              and [g.get("name") for g in ur.get("groups", [])]
              == ["对照组", "处理组", "安慰剂组"]
              and [g.get("groupId") for g in ur.get("groups", [])]
              == ["group-0001", "group-0002", "group-0003"]
              and ucmp.get("ok") and ucmp_r.get("family", {}).get("m") == 2
              and [(c["groupA"]["name"], c["groupB"]["name"]) for c in ucmpc]
              == [("处理组", "对照组"), ("安慰剂组", "处理组")]
              and approx(ucmpc[0].get("meanDifference"), 5.0 - (-1.0))
              and cn_resp.get("ok") and cn == cn_resp2.get("result")
              and cn.get("factorA", {}).get("name") == "剂量"
              and cn.get("factorB", {}).get("name") == "性别"
              and [lv.get("name") for lv in cn.get("factorA", {}).get("levels", [])]
              == ["低剂量", "高剂量"]
              and [lv.get("name") for lv in cn.get("factorB", {}).get("levels", [])]
              == ["男", "女"]
              and [c.get("a") for c in cn.get("cells", [])]
              == ["低剂量", "低剂量", "高剂量", "高剂量"]
              and latin_cmp.get("ok")
              and [(c["groupA"]["name"], c["groupB"]["name"]) for c in latin_c]
              == [("Beta", "Alpha"), ("Gamma", "Beta")]
              and custom_id.get("ok")
              and [g.get("groupId") for g in custom_r.get("groups", [])]
              == ["组-1", "组-2"]
              and finite_tree(ur) and finite_tree(cn) and json_clean(ur)
              and json_clean(cn) and json_clean(ucmp_r))
    check("U01_unicode_chinese_names_custom_ids_casefold_reference_determinism", u01_ok,
          {"unicodeOneWay": {"groupNames": ur.get("groupNames"),
                             "groupIds": ur.get("groupIds"), "F": ur.get("F"),
                             "pValue": ur.get("pValue"),
                             "resultDigest": ur.get("resultDigest")},
           "unicodeComparisons": {"family": ucmp_r.get("family"),
                                  "comparisons": [
                                      {"groupA": c["groupA"]["name"],
                                       "groupB": c["groupB"]["name"],
                                       "meanDifference": c.get("meanDifference"),
                                       "rawPValue": c.get("rawPValue"),
                                       "adjustedPValue": c.get("adjustedPValue")}
                                      for c in ucmpc]},
           "unicodeTwoWay": {"factorA": cn.get("factorA"),
                             "factorB": cn.get("factorB"),
                             "cells": [{"a": c.get("a"), "b": c.get("b"),
                                        "mean": c.get("mean")} for c in cn.get("cells", [])]},
           "casefoldRefs": [(c["groupA"]["name"], c["groupB"]["name"]) for c in latin_c],
           "customIds": custom_r.get("groupIds")})

    # U02: boundary lengths, big/small/negative/equal/extreme samples, JSON finite.
    long_name = "名" * 80
    long_id = "g" * 64
    long_ok = one_way_anova([{"name": long_name, "groupId": long_id,
                              "values": [1, 2, 3]},
                             {"name": "短", "values": [4, 5, 6]}])
    lr = long_ok.get("result", {}) if long_ok.get("ok") else {}
    ue = {}
    ue["name81"] = record_error("U02_name81", one_way_anova(
        [{"name": "名" * 81, "values": [1, 2]}, {"name": "B", "values": [3, 4]}]))
    ue["id65"] = record_error("U02_id65", one_way_anova(
        [{"name": "A", "groupId": "g" * 65, "values": [1, 2]},
         {"name": "B", "values": [3, 4]}]))
    ue["level81"] = record_error("U02_level81", two_way_anova(
        two_way_base_design() | {"factorA": {"name": "Factor A",
                                             "levels": ["A" * 81, "A2"]}}))
    big_groups = [
        {"name": "大样本1", "values": [0.01 * i for i in range(60)]},
        {"name": "大样本2", "values": [2.0 + 0.02 * i for i in range(60)]},
        {"name": "大样本3", "values": [-1.0 + 0.015 * i for i in range(60)]},
    ]
    big = one_way_anova(big_groups)
    big_r = big.get("result", {}) if big.get("ok") else {}
    tiny = one_way_anova([{"name": "T1", "values": [1e-9, 2e-9]},
                          {"name": "T2", "values": [3e-9, 4e-9]}])
    tiny_r = tiny.get("result", {}) if tiny.get("ok") else {}
    large_offset = one_way_anova([{"name": "L1", "values": [1e12, 1e12 + 1, 1e12 + 2]},
                                  {"name": "L2", "values": [1e12 + 5, 1e12 + 6, 1e12 + 7]}])
    large_r = large_offset.get("result", {}) if large_offset.get("ok") else {}
    u02_ok = (long_ok.get("ok") and lr.get("groupNames", [None])[0] == long_name
              and lr.get("groupIds", [None])[0] == long_id
              and expect_error("U02_name81", ue["name81"], "validation_failed",
                               "invalid_group_name")
              and expect_error("U02_id65", ue["id65"], "validation_failed",
                               "invalid_group_id")
              and expect_error("U02_level81", ue["level81"], "validation_failed",
                               "invalid_factor_level")
              and big.get("ok") and big_r.get("N") == 180
              and big_r.get("dfBetween") == 2 and big_r.get("dfWithin") == 177
              and 0.0 <= big_r.get("pValue", -1) <= 1.0 and finite_tree(big_r)
              and tiny.get("ok") and tiny_r.get("F", 0) > 0
              and 0.0 <= tiny_r.get("pValue", -1) <= 1.0 and finite_tree(tiny_r)
              and large_offset.get("ok") and large_r.get("F", 0) > 0
              and 0.0 <= large_r.get("pValue", -1) <= 1.0 and finite_tree(large_r)
              and json.dumps([big_r, tiny_r, large_r], ensure_ascii=False,
                             allow_nan=False))
    check("U02_boundary_lengths_big_small_large_offset_finite_json", u02_ok,
          {"longNameAccepted": len(lr.get("groupNames", [""])[0]) if lr else 0,
           "longIdAccepted": len(lr.get("groupIds", [""])[0]) if lr else 0,
           "errors": {tag: resp.get("error", {}).get("reason") for tag, resp in ue.items()},
           "bigSample": {"N": big_r.get("N"), "df": [big_r.get("dfBetween"),
                                                      big_r.get("dfWithin")],
                         "F": big_r.get("F"), "pValue": big_r.get("pValue")},
           "tiny": {"F": tiny_r.get("F"), "pValue": tiny_r.get("pValue")},
           "largeOffset": {"F": large_r.get("F"), "pValue": large_r.get("pValue")}})
    EXTRAS["unicodeBoundary"] = {
        "unicode": {"oneWay": ur, "comparisons": ucmp_r,
                    "twoWay": cn, "casefold": latin_r,
                    "customIds": custom_r.get("groupIds")},
        "boundaries": {"longNameAccepted": len(long_name), "longIdAccepted": len(long_id),
                       "errors": {tag: resp.get("error", {}).get("reason")
                                  for tag, resp in ue.items()},
                       "big": big_r, "tiny": tiny_r, "largeOffset": large_r},
        "boundaryStatic": copy.deepcopy(EXTRAS.get("boundary", {}).get("staticScan", {})),
    }


# ---------------- capability / external report ----------------
def run_capability_tests(schema):
    profile = c05_profile_info()
    cap = c05_capability_report()
    cap2 = c05_capability_report()
    statuses = {c["id"]: c["status"] for c in cap.get("capabilities", [])}
    supported_apis = {c["id"]: c.get("publicApi") for c in cap.get("capabilities", [])}
    a01_ok = (profile.get("profileId") == "prism-anova-c05-headless"
              and profile.get("task") == "EXT-C05"
              and profile.get("catalogId") == "C05"
              and profile.get("gapCardId") == "GAP-EXT-prism-C05-macos-arm64"
              and profile.get("referenceKind") == "internal-headless-profile"
              and profile.get("notRealDesktopAcceptance") is True
              and cap == cap2 and cap.get("total") == 8
              and cap.get("summary") == {"supported": 4, "limited_degradation": 1,
                                         "unsupported": 1, "unverified_external": 2}
              and statuses.get("c05_one_way_anova_fixed_samples") == "supported"
              and statuses.get("c05_two_way_anova_balanced_fixed_cells") == "supported"
              and statuses.get("c05_multiple_comparisons_bonferroni_holm") == "supported"
              and statuses.get("c05_f_t_distribution_p_values_and_effect_sizes") == "supported"
              and statuses.get("c05_scope_limitations") == "limited_degradation"
              and statuses.get("c05_prism_native_models_gui_annotations") == "unsupported"
              and statuses.get("c05_real_prism_desktop_numeric_parity") == "unverified_external"
              and statuses.get("c05_full_dataset_tolerance_and_visual_gui_export_parity") == "unverified_external"
              and "one_way_anova" in (supported_apis.get("c05_one_way_anova_fixed_samples") or [])
              and "two_way_anova" in (supported_apis.get("c05_two_way_anova_balanced_fixed_cells") or [])
              and "compare_means" in (supported_apis.get("c05_multiple_comparisons_bonferroni_holm") or [])
              and "f_survival" in (supported_apis.get("c05_f_t_distribution_p_values_and_effect_sizes") or [])
              and "f_survival" in (supported_apis.get("c05_f_t_distribution_p_values_and_effect_sizes") or [])
              and cap.get("unsupportedCodes") == {
                  "c05_prism_native_models_gui_annotations": "unsupported",
                  "c05_real_prism_desktop_numeric_parity": "unverified_external",
                  "c05_full_dataset_tolerance_and_visual_gui_export_parity": "unverified_external"}
              and "internal headless" in cap.get("disclaimer", "").lower()
              and "bonferroni" in cap.get("disclaimer", "").lower()
              and "unverified" in cap.get("disclaimer", "").lower()
              and "unsupported" in cap.get("disclaimer", "").lower()
              and finite_tree(cap) and json_clean(cap))
    check("A01_c05_capability_profile_capabilities_summary_and_scope", a01_ok,
          {"profile": profile, "summary": cap.get("summary"), "statuses": statuses,
           "total": cap.get("total"), "unsupportedCodes": cap.get("unsupportedCodes")})
    ext = c05_unverified_external_report()
    ext2 = c05_unverified_external_report()
    a02_ok = (ext == ext2 and ext.get("verified") is False
              and ext.get("profileId") == "prism-anova-c05-headless"
              and all(v is False for v in ext.get("features", {}).values())
              and len(ext.get("features", {})) >= 6
              and "prism" in ext.get("softwareStatement", "").lower()
              and "spss" in ext.get("softwareStatement", "").lower()
              and "not downloaded" in ext.get("softwareStatement", "").lower()
              and "not launch" in ext.get("noLaunchStatement", "").lower()
              and "prism" in ext.get("requiredForVerification", "").lower()
              and "no download" in ext.get("policy", "").lower()
              and finite_tree(ext) and json_clean(ext))
    check("A02_c05_external_unverified_report_false_features_no_launch", a02_ok,
          {"verified": ext.get("verified"), "features": ext.get("features"),
           "softwareStatement": ext.get("softwareStatement"),
           "noLaunchStatement": ext.get("noLaunchStatement")})
    EXTRAS["capabilities"] = {"profile": profile, "capabilityReport": cap,
                              "unverifiedExternalReport": ext}


# ---------------- errors audit / schema ----------------
def run_error_audit_test(schema):
    reasons = sorted(set((item["response"].get("error") or {}).get("reason")
                         for item in ALL_ERRORS))
    codes = sorted(set((item["response"].get("error") or {}).get("code")
                       for item in ALL_ERRORS))
    required = {
        "invalid_groups", "invalid_group_count", "invalid_group", "invalid_group_name",
        "duplicate_group_name", "duplicate_group_id", "invalid_group_values",
        "empty_group_values", "non_numeric_value", "non_finite_value",
        "invalid_degrees_of_freedom", "zero_within_variance", "numeric_overflow",
        "invalid_design", "missing_factor", "invalid_factor", "insufficient_factor_levels",
        "duplicate_factor_level", "invalid_cells", "invalid_cell_values",
        "unknown_factor_level", "missing_cell", "duplicate_cell", "unequal_replicates",
        "insufficient_replicates", "empty_cell_values", "zero_error_variance",
        "unknown_group", "duplicate_comparison_pair", "invalid_comparison_pair",
        "invalid_comparison_pairs", "invalid_alpha", "invalid_correction_method",
        "conflicting_correction_method", "invalid_comparison_source",
        "invalid_one_way_result", "unsupported_table_kind_for_anova",
        "invalid_group_id", "invalid_factor_level",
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
    e01_ok = (len(ALL_ERRORS) >= 45 and all_clean
              and required.issubset(set(reasons))
              and set(codes).issubset(frozen)
              and "validation_failed" in codes and "unsupported_operation" in codes)
    check("E01_all_recorded_errors_shape_reasons_codes_and_atomic_json", e01_ok,
          {"errorCount": len(ALL_ERRORS), "codeCount": len(codes),
           "reasons": reasons, "missingRequired": sorted(required - set(reasons)),
           "allCleanJson": all_clean})
    EXTRAS["groupedErrors"]["errorAudit"] = {
        "errorCount": len(ALL_ERRORS), "reasons": reasons, "codes": codes,
        "allCleanJson": all_clean, "missingRequired": sorted(required - set(reasons))}


def run_error_schema_check(schema):
    invalid = []
    for item in ALL_ERRORS:
        errs = vdef(schema, "ErrorResponse", item["response"])
        if errs:
            invalid.append({"tag": item["tag"], "errors": errs[:3]})
    reasons = sorted(set((item["response"].get("error") or {}).get("reason")
                         for item in ALL_ERRORS))
    ok = len(ALL_ERRORS) >= 45 and not invalid
    check("B05_all_recorded_errors_pact_1_0_0_error_response_schema_valid", ok,
          {"errorCount": len(ALL_ERRORS), "invalid": invalid[:5],
           "reasonCount": len(reasons)})
    EXTRAS["groupedErrors"]["errorSchema"] = {"count": len(ALL_ERRORS),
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
    run_oneway_tests(SCHEMA)
    run_twoway_tests(SCHEMA)
    run_comparison_tests(SCHEMA)
    run_grouped_and_io_tests(SCHEMA)
    run_unicode_boundary_tests(SCHEMA)
    run_capability_tests(SCHEMA)
    run_error_audit_test(SCHEMA)
    run_error_schema_check(SCHEMA)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-C05",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "C05 headless one-way and balanced two-way fixed-sample ANOVA, Bonferroni/Holm multiple comparisons, F/t p-values/effect sizes, grouped source, PACT errors, capabilities/external report",
        "results": RESULTS,
    }
    (out_dir / "02-ext-c05-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    outputs = [
        ("03-c05-oneway-anova.json", "oneway",
         "C05 one-way ANOVA SS/df/MS/F/p/eta squared, t-test baseline, distribution and boundaries"),
        ("04-c05-twoway-anova.json", "twoway",
         "C05 balanced two-way ANOVA SS/df/F/p/effect sizes and invalid designs"),
        ("05-c05-multiple-comparisons.json", "comparisons",
         "C05 multiple comparisons Bonferroni/Holm family, ranks, ties, thresholds and subsets"),
        ("06-c05-grouped-source-and-errors.json", "groupedErrors",
         "C05 grouped source extraction, unsupported kinds, snapshot/errors audit"),
        ("07-c05-unicode-boundary-static.json", "unicodeBoundary",
         "C05 Unicode/Chinese names/boundaries and boundary static checks"),
        ("08-c05-capabilities-external.json", "capabilities",
         "C05 capability profile/report and external unverified report"),
        ("09-boundary-guard.json", "boundary",
         "EXT-C05 prestate/guard/static boundary"),
    ]
    for fname, key, scenario in outputs:
        (out_dir / fname).write_text(
            json.dumps({"task": "EXT-C05", "scenario": scenario,
                        "result": EXTRAS.get(key, {})},
                       ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
    print("SUMMARY EXT-C05 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
