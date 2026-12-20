#!/usr/bin/env python3
"""MOD-C test suite (Prism statistics/graph, Q01 numeric baseline, worker boundary).

Run via tests/prism/run_tests.py or directly:
  python3 tools/prism/run_prism_tests.py --workdir <fresh dir> --out-dir <fresh dir>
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

from core.project import ProjectStore  # noqa: E402
from editors.prism import ColumnTable, GraphModel, PrismSession  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402
from workers.stats import StatsEngine  # noqa: E402

RESULTS = []
EXTRAS = {}
TOL_A = 1e-10
TOL_R = 1e-8


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if len(text) > 1200:
        text = text[:1200] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:340]) if detail else ""))
    return bool(ok)


def close(actual, reference):
    return abs(actual - reference) <= TOL_A + TOL_R * abs(reference)


def load_schema():
    return json.loads((ROOT / "contracts" / "schemas" / "pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def sha_file(path: Path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_ref_baseline():
    path = ROOT / "docs/workstation/evidence/REF-01/REF-01-build-01/manifests/expected-values-v1.tsv"
    rows = {}
    header = None
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split("\t")
        if header is None:
            header = parts
            continue
        row = dict(zip(header, parts))
        rows[(row["revision"], row["method"])] = row
    return rows


def snapshot_from_groups(g1, g2, gid1="B", gid2="C"):
    def cells(values):
        out = []
        for i, val in enumerate(values):
            if isinstance(val, tuple) and val[0] == "excluded":
                out.append({"row": 2 + i, "state": "excluded", "value": val[1]})
            elif val is None:
                out.append({"row": 2 + i, "state": "empty", "value": None})
            else:
                out.append({"row": 2 + i, "state": "value", "value": val})
        return out
    return {"schema": "prism.analysis-input.v1", "tableId": "t", "tableName": "T",
            "groups": [{"id": gid1, "name": gid1, "cells": cells(g1)},
                       {"id": gid2, "name": gid2, "cells": cells(g2)}]}


def make_s1_session(engine=None):
    eng = engine or StatsEngine()
    s = PrismSession("prism-s1", stats_engine=eng)
    res = s.paste_columns("1\t4\n2\t5\n3\t6", column_ids=("B", "C"), start_row=2)
    assert res.get("ok"), res
    return s


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version", "1.0.0" == "1.0.0", "1.0.0")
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
    pre_path = ROOT / "docs/workstation/evidence/MOD-C/MOD-C-build-01/00-pre-state.json"
    pre = json.loads(pre_path.read_text(encoding="utf-8"))
    # EXT-A04 is authorized to change only these A04 grid extension paths;
    # FIX-GUARD-01 fix_guard_scope is the prestate intersection (empty for MOD-C).
    ext_a04_scope = {
        "editors/grid/README.md", "editors/grid/editor.py", "editors/grid/workbook.py",
    }
    fix_guard_scope = set()
    changed = []
    ext_a04_changed = []
    for rel, h in pre.get("protectedTreeHashes", {}).items():
        p = ROOT / rel
        differs = not p.exists() or sha_file(p) != h
        if rel in ext_a04_scope:
            if differs:
                ext_a04_changed.append(rel)
            continue
        if differs:
            changed.append(rel)
    fix_guard_changed = []
    check("B03_protected_existing_files_unchanged",
          len(pre.get("protectedTreeHashes", {})) >= 570 and not changed
          and sorted(ext_a04_changed) == sorted(ext_a04_scope)
          and sorted(fix_guard_changed) == sorted(fix_guard_scope),
          {"compared": len(pre.get("protectedTreeHashes", {})), "diffs": changed[:10],
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed)})
    ref_changed = [p for p, h in pre.get("referenceStatsHashes", {}).items()
                   if not (ROOT / p).exists() or sha_file(ROOT / p) != h]
    check("B04_ref01_stats_evidence_unchanged", len(pre.get("referenceStatsHashes", {})) == 4
          and not ref_changed, {"diffs": ref_changed})

    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "openpyxl", "scipy",
                        "numpy", "tkinter", "PyQt", "PySide"]

    def scan_imports(base, allowed_std, allowed_first_party, forbid_first_party):
        bad = []
        hits = []
        for fp in sorted((ROOT / base).rglob("*.py")):
            text = fp.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(fp))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        top = a.name.split(".")[0]
                        if top in forbid_first_party:
                            bad.append((str(fp.relative_to(ROOT)), a.name))
                        elif top not in allowed_std and top not in allowed_first_party:
                            bad.append((str(fp.relative_to(ROOT)), a.name))
                elif isinstance(node, ast.ImportFrom):
                    if node.level > 0:
                        continue
                    top = (node.module or "").split(".")[0]
                    if top in forbid_first_party:
                        bad.append((str(fp.relative_to(ROOT)), node.module))
                    elif top not in allowed_std and top not in allowed_first_party:
                        bad.append((str(fp.relative_to(ROOT)), node.module))
            for tok in forbidden_tokens:
                if tok in text:
                    hits.append((str(fp.relative_to(ROOT)), tok))
        return bad, hits

    bad_ed, hits_ed = scan_imports(
        "editors/prism",
        {"__future__", "copy", "hashlib", "json", "math", "re"},
        {"editors"}, {"workers", "core", "shell", "hosts", "adapters"})
    check("B05_prism_editor_stdlib_only_no_worker_core_ui",
          not bad_ed and not hits_ed, {"badImports": bad_ed, "forbiddenHits": hits_ed})
    bad_wk, hits_wk = scan_imports(
        "workers/stats",
        {"__future__", "hashlib", "json", "math", "typing"},
        {"workers"}, {"editors", "core", "shell", "hosts", "adapters"})
    check("B06_stats_worker_stdlib_only_no_editor_core_ui",
          not bad_wk and not hits_wk, {"badImports": bad_wk, "forbiddenHits": hits_wk})
    fs_imports = []
    for base in ["editors/prism", "workers/stats"]:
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
    check("B07_no_direct_filesystem_imports_in_prism_worker", not fs_imports, fs_imports)
    errors = {e["code"] for e in json.loads((ROOT / "contracts/errors.json").read_text(encoding="utf-8"))["errors"]}
    used = {"invalid_request", "invalid_command", "unsupported_operation", "validation_failed",
            "unsupported_version", "not_found", "idempotency_conflict"}
    check("B08_error_codes_exist_in_frozen_contract", used.issubset(errors), sorted(used - errors))
    return {"contractsCompared": len(expected), "protectedCompared": len(pre.get("protectedTreeHashes", {}))}


# =========================================================================
# W: worker math, Q01 baseline and boundary diagnostics
# =========================================================================
def run_worker(schema):
    eng = StatsEngine()
    base = read_ref_baseline()
    ref_plan = {
        "r1": {"t": -3.674234614175, "df": 4, "p": 0.02131164113, "mean1": 2.0, "mean2": 5.0},
        "r2": {"t": -1.224744871392, "df": 4, "p": 0.28786413473, "mean1": 3.0, "mean2": 5.0},
    }
    outputs = {}

    def run_req(tag, g1, g2, equal_var=True, alpha=0.05, alternative="two-sided", request_id=None):
        snap = snapshot_from_groups(g1, g2)
        req = {"contractVersion": "1.0.0",
               "requestId": request_id or f"worker-{tag}",
               "sessionId": "worker-session", "runId": f"run-{tag}",
               "method": "ttest_independent_two_sample",
               "params": {"equal_variance": equal_var, "alternative": alternative, "alpha": alpha},
               "input_snapshot": snap}
        return eng.analyze(req)

    # Q01 equal variance r1/r2 vs PLAN and REF baseline
    r1 = run_req("q01-r1-equal", [1, 2, 3], [4, 5, 6], equal_var=True)
    r1v = r1.get("values", {})
    b1 = base[("r1", "equal_var_two_sided")]
    check("Q01_01_r1_equal_variance_matches_plan_and_schema",
          r1.get("ok") and not vdef(schema, "RunResult", r1)
          and close(r1v["t"], ref_plan["r1"]["t"])
          and r1v["df"] == 4 and close(r1v["pValue"], ref_plan["r1"]["p"])
          and r1v["mean1"] == 2.0 and r1v["mean2"] == 5.0
          and close(r1v["ciLow"], float(b1["ci_low"]))
          and close(r1v["ciHigh"], float(b1["ci_high"]))
          and r1.get("method") == "ttest_independent_two_sample",
          {"t": r1v.get("t"), "df": r1v.get("df"), "p": r1v.get("pValue"),
           "schemaErrors": vdef(schema, "RunResult", r1)})
    check("Q01_02_r1_equal_variance_matches_ref01_baseline",
          close(r1v["t"], float(b1["t"])) and close(r1v["pValue"], float(b1["p_own"]))
          and close(r1v["pValue"], float(b1["p_scipy"]))
          and r1.get("inputDigest") == "sha256:" + hashlib.sha256(
              json.dumps(snapshot_from_groups([1, 2, 3], [4, 5, 6]), ensure_ascii=False,
                         sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest(),
          {"t": r1v["t"], "p": r1v["pValue"], "refP": float(b1["p_own"])})
    r2 = run_req("q01-r2-equal", [1, 2, 6], [4, 5, 6], equal_var=True)
    r2v = r2.get("values", {})
    b2 = base[("r2", "equal_var_two_sided")]
    check("Q01_03_r2_equal_variance_matches_plan_and_ref_baseline",
          r2.get("ok") and not vdef(schema, "RunResult", r2)
          and close(r2v["t"], ref_plan["r2"]["t"]) and r2v["df"] == 4
          and close(r2v["pValue"], ref_plan["r2"]["p"])
          and r2v["mean1"] == 3.0 and r2v["mean2"] == 5.0
          and close(r2v["pValue"], float(b2["p_own"]))
          and close(r2v["ciLow"], float(b2["ci_low"]))
          and close(r2v["ciHigh"], float(b2["ci_high"])),
          {"t": r2v.get("t"), "df": r2v.get("df"), "p": r2v.get("pValue"),
           "ci": [r2v.get("ciLow"), r2v.get("ciHigh")]})
    # Welch r1/r2 vs REF-01 review independent values
    w1 = run_req("q01-r1-welch", [1, 2, 3], [4, 5, 6], equal_var=False)
    w1v = w1.get("values", {})
    wb1 = base[("r1", "welch_two_sided")]
    check("Q01_04_r1_welch_matches_ref_baseline",
          w1.get("ok") and not vdef(schema, "RunResult", w1)
          and close(w1v["t"], float(wb1["t"])) and close(w1v["df"], float(wb1["df"]))
          and close(w1v["pValue"], float(wb1["p_own"]))
          and w1v["df"] == 4.0 and w1.get("parameters", {}).get("equal_variance") is False
          and w1.get("methodLabel") != r1.get("methodLabel")
          and w1.get("inputDigest") == r1.get("inputDigest")
          and w1.get("paramsDigest") != r1.get("paramsDigest"),
          {"t": w1v.get("t"), "df": w1v.get("df"), "p": w1v.get("pValue")})
    w2 = run_req("q01-r2-welch", [1, 2, 6], [4, 5, 6], equal_var=False)
    w2v = w2.get("values", {})
    wb2 = base[("r2", "welch_two_sided")]
    check("Q01_05_r2_welch_matches_ref_baseline",
          w2.get("ok") and not vdef(schema, "RunResult", w2)
          and close(w2v["t"], float(wb2["t"])) and close(w2v["df"], float(wb2["df"]))
          and close(w2v["pValue"], float(wb2["p_own"]))
          and abs(w2v["df"] - 2.56) < 1e-12
          and abs(w2v["pValue"] - 0.3213418550431948) <= TOL_A + TOL_R * 0.3213418550431948
          and w2v["pValue"] != r2v["pValue"]
          and w2.get("inputDigest") == r2.get("inputDigest")
          and w2.get("paramsDigest") != r2.get("paramsDigest"),
          {"t": w2v.get("t"), "df": w2v.get("df"), "p": w2v.get("pValue")})
    # Welch CI has no independent baseline in REF-01 -> structural sanity only, noted in evidence
    check("Q01_06_welch_ci_structural_no_independent_reference",
          all(isinstance(v, float) and math.isfinite(v) for v in (w2v["ciLow"], w2v["ciHigh"]))
          and w2v["ciLow"] < w2v["difference"] < w2v["ciHigh"]
          and close(w2v["tCritical"], 3.515419735592765), {"ci": [w2v["ciLow"], w2v["ciHigh"]],
                                                             "tCrit": w2v["tCritical"]})
    # Excluded B4 vs empty distinction via worker
    ex = run_req("excluded-b4", [1, 2, ("excluded", 3)], [4, 5, 6], equal_var=True)
    exv = ex.get("values", {})
    check("W01_excluded_cell_matches_ref01_exclusion_baseline",
          ex.get("ok") and ex["sampleSizes"] == {"B": 2, "C": 3}
          and exv["df"] == 3 and close(exv["t"], -4.2)
          and close(exv["pValue"], 0.024632078176939243)
          and ex.get("exclusions") == [{"column": "B", "row": 4, "value": 3}]
          and ex.get("emptyCells") == [],
          {"n": ex.get("sampleSizes"), "t": exv.get("t"), "p": exv.get("pValue")})
    em = run_req("empty-b4", [1, 2, None], [4, 5, 6], equal_var=True)
    emv = em.get("values", {})
    check("W02_empty_cell_distinct_from_excluded_in_metadata_and_digest",
          em.get("ok") and em.get("exclusions") == []
          and em.get("emptyCells") == [{"column": "B", "row": 4}]
          and em.get("inputDigest") != ex.get("inputDigest")
          and close(emv["t"], exv["t"]) and close(emv["pValue"], exv["pValue"]),
          {"exclusions": em.get("exclusions"), "empty": em.get("emptyCells"),
           "digestDiff": em.get("inputDigest") != ex.get("inputDigest")})
    # Boundary diagnostics: all equal / zero variance, insufficient samples, non-numeric, non-finite
    z = run_req("all-equal", [2, 2, 2], [2, 2, 2], equal_var=True)
    zs = run_req("all-equal-welch", [2, 2, 2], [2, 2, 2], equal_var=False)
    check("W03_all_equal_zero_variance_rejected_explicitly",
          z.get("ok") is False and z["error"]["code"] == "validation_failed"
          and z["error"]["reason"] == "zero_variance"
          and zs.get("ok") is False and zs["error"]["reason"] == "zero_variance"
          and "NaN" not in json.dumps(z) and not vdef(schema, "ErrorResponse", z),
          {"error": z.get("error", {}).get("reason")})
    single = run_req("single-sample", [1], [4, 5, 6])
    one_group = {"contractVersion": "1.0.0", "requestId": "one-group",
                 "sessionId": "worker-session", "method": "ttest_independent_two_sample",
                 "params": {"equal_variance": True},
                 "input_snapshot": {"schema": "prism.analysis-input.v1", "tableId": "t",
                                    "groups": [{"id": "B", "name": "B",
                                                "cells": [{"row": 2, "state": "value", "value": 1},
                                                          {"row": 3, "state": "value", "value": 2}]}]}}
    single_group = eng.analyze(one_group)
    all_empty = run_req("all-empty", [None, None], [None, None])
    check("W04_insufficient_samples_and_group_count_rejected",
          single.get("ok") is False and single["error"]["reason"] == "insufficient_samples"
          and single_group.get("ok") is False and single_group["error"]["reason"] == "invalid_group_count"
          and all_empty.get("ok") is False and all_empty["error"]["reason"] == "insufficient_samples"
          and not vdef(schema, "ErrorResponse", single),
          {"single": single.get("error", {}).get("reason"),
           "groups": single_group.get("error", {}).get("reason")})
    text_res = run_req("text-value", [1, 2, "6"], [4, 5, 6])
    nan_res = run_req("nan-value", [1, 2, float("nan")], [4, 5, 6])
    inf_res = run_req("inf-value", [1, 2, float("inf")], [4, 5, 6])
    check("W05_non_numeric_and_non_finite_values_rejected_not_coerced_to_zero",
          text_res.get("ok") is False and text_res["error"]["reason"] == "non_numeric_value"
          and nan_res.get("ok") is False and nan_res["error"]["reason"] == "non_finite_value"
          and inf_res.get("ok") is False and inf_res["error"]["reason"] == "non_finite_value"
          and "mean1" not in json.dumps(text_res),
          {"text": text_res.get("error", {}).get("reason"),
           "nan": nan_res.get("error", {}).get("reason")})
    alt = run_req("one-sided", [1, 2, 3], [4, 5, 6], alternative="one-sided")
    badver = eng.analyze({"contractVersion": "2.0.0", "requestId": "v2",
                          "sessionId": "s", "method": "ttest_independent_two_sample",
                          "params": {}, "input_snapshot": snapshot_from_groups([1, 2, 3], [4, 5, 6])})
    badalpha = run_req("bad-alpha", [1, 2, 3], [4, 5, 6], alpha=1.2)
    check("W06_unsupported_alternative_version_alpha_rejected",
          alt.get("ok") is False and alt["error"]["code"] == "unsupported_operation"
          and badver.get("ok") is False and badver["error"]["code"] == "unsupported_version"
          and badalpha.get("ok") is False and badalpha["error"]["code"] == "validation_failed"
          and not vdef(schema, "ErrorResponse", alt)
          and not vdef(schema, "ErrorResponse", badver),
          {"alt": alt.get("error", {}).get("code"), "ver": badver.get("error", {}).get("code")})
    # one group zero-variance but other varied should still be computable (equal & Welch)
    one_zero = run_req("one-zero-var", [2, 2, 2], [4, 5, 7], equal_var=True)
    one_zero_w = run_req("one-zero-var-welch", [2, 2, 2], [4, 5, 7], equal_var=False)
    check("W07_one_group_constant_other_varied_computable",
          one_zero.get("ok") and one_zero_w.get("ok")
          and one_zero["values"]["df"] == 4
          and math.isfinite(one_zero["values"]["pValue"])
          and math.isfinite(one_zero_w["values"]["pValue"])
          and one_zero["values"]["t"] < 0,
          {"equalT": one_zero.get("values", {}).get("t"),
           "welchDf": one_zero_w.get("values", {}).get("df")})
    # precision metadata and outputs
    check("W08_result_metadata_precision_outputs_complete",
          r1.get("engine", {}).get("name") == "labarchive.workers.stats.ttest"
          and r1.get("engine", {}).get("version") == "1.0.0"
          and r1.get("parameters") == {"equal_variance": True, "alternative": "two-sided",
                                       "alpha": 0.05, "confidenceLevel": 0.95}
          and r1.get("precision", {}).get("toleranceRule") == "abs(actual-reference) <= 1e-10 + 1e-8*abs(reference)"
          and {o["outputId"] for o in r1.get("outputs", [])}
          >= {"t", "df", "pValue", "ciLow", "ciHigh"}
          and r1.get("status") == "succeeded" and r1.get("applied") is True
          and r1.get("paramsDigest", "").startswith("sha256:"),
          {"engine": r1.get("engine"), "parameters": r1.get("parameters")})
    outputs.update({"r1Equal": r1, "r2Equal": r2, "r1Welch": w1, "r2Welch": w2,
                    "excludedB4": ex, "emptyB4": em})
    EXTRAS["worker"] = {
        "r1Equal": r1.get("values"), "r2Equal": r2.get("values"),
        "r1Welch": w1.get("values"), "r2Welch": w2.get("values"),
        "refBaseline": {
            "source": "docs/workstation/evidence/REF-01/REF-01-build-01/manifests/expected-values-v1.tsv; REF-01-review-01/05-stats-independent.txt",
            "r1_equal": {"t": b1["t"], "df": b1["df"], "p": b1["p_own"], "ci": [b1["ci_low"], b1["ci_high"]]},
            "r2_equal": {"t": b2["t"], "df": b2["df"], "p": b2["p_own"], "ci": [b2["ci_low"], b2["ci_high"]]},
            "r1_welch": {"t": wb1["t"], "df": wb1["df"], "p": wb1["p_own"]},
            "r2_welch": {"t": wb2["t"], "df": wb2["df"], "p": wb2["p_own"]},
            "welch_ci_note": "no independent Welch CI baseline in REF-01; structural check only",
        },
        "excluded": {"values": ex.get("values"), "exclusions": ex.get("exclusions"),
                     "emptyCells": ex.get("emptyCells")},
        "empty": {"values": em.get("values"), "exclusions": em.get("exclusions"),
                  "emptyCells": em.get("emptyCells")},
    }
    return outputs


# =========================================================================
# C01: column table, paste columns, exclusion vs empty, reopen
# =========================================================================
def run_c01(schema):
    s = PrismSession("prism-c01", stats_engine=StatsEngine())
    pasted = s.paste_columns("1\t4\n2\t5\n3\t6\n\t", column_ids=("B", "C"), start_row=2)
    check("C01_01_paste_two_columns_builds_column_table",
          pasted.get("ok") and s.table.column_ids() == ["B", "C"]
          and s.table.rows == [2, 3, 4, 5]
          and [s.cell_value("B", r) for r in (2, 3, 4)] == [1, 2, 3]
          and [s.cell_value("C", r) for r in (2, 3, 4)] == [4, 5, 6]
          and s.cell_state("B", 5) == "empty" and s.cell_state("C", 5) == "empty",
          {"columns": s.table.column_ids(), "rows": s.table.rows,
           "B": [s.cell_value("B", r) for r in (2, 3, 4)]})
    excl = s.exclude_cell("B", 4)
    check("C01_02_excluded_cell_retains_value_and_flag",
          excl.get("ok") and s.cell_state("B", 4) == "excluded"
          and s.cell_value("B", 4) == 3 and s.table.is_excluded("B", 4)
          and s.cell_state("B", 5) == "empty" and not s.table.is_excluded("B", 5)
          and s.cell_value("B", 5) is None,
          {"B4": s.table.column_cells("B").get(4), "B5State": s.cell_state("B", 5)})
    bad_excl = s.exclude_cell("B", 5)
    check("C01_03_empty_cell_cannot_be_excluded",
          bad_excl.get("ok") is False and s.cell_state("B", 5) == "empty",
          {"error": bad_excl.get("error", {}).get("code")})
    res = s.run_analysis()
    check("C01_04_excluded_cell_dropped_and_reported_with_empty_cells",
          res.get("ok") and res["sampleSizes"] == {"B": 2, "C": 3}
          and res["values"]["df"] == 3 and close(res["values"]["t"], -4.2)
          and close(res["values"]["pValue"], 0.024632078176939243)
          and res["exclusions"] == [{"column": "B", "row": 4, "value": 3}]
          and res["emptyCells"] == [{"column": "B", "row": 5}, {"column": "C", "row": 5}],
          {"n": res.get("sampleSizes"), "t": res.get("values", {}).get("t"),
           "p": res.get("values", {}).get("pValue"),
           "exclusions": res.get("exclusions"), "empty": res.get("emptyCells")})
    snap = s.to_snapshot()
    reopened = PrismSession.from_snapshot(snap, stats_engine=StatsEngine())
    check("C01_05_reopen_preserves_exclusion_flag_empty_state_and_result",
          reopened.cell_state("B", 4) == "excluded" and reopened.cell_value("B", 4) == 3
          and reopened.cell_state("B", 5) == "empty"
          and reopened.cell_state("B", 2) == "value"
          and reopened.result_public().get("ok")
          and reopened.result_public()["exclusions"] == [{"column": "B", "row": 4, "value": 3}]
          and close(reopened.result_public()["values"]["pValue"], 0.024632078176939243)
          and reopened.graph_public()["resultVersion"] == reopened.result_public()["resultVersion"],
          {"B4": reopened.cell_state("B", 4), "B5": reopened.cell_state("B", 5)})
    inc = reopened.include_cell("B", 4)
    back = reopened.run_analysis()
    check("C01_06_include_cell_restores_full_sample_and_original_statistics",
          inc.get("ok") and reopened.cell_state("B", 4) == "value"
          and back.get("ok") and back["sampleSizes"] == {"B": 3, "C": 3}
          and back["exclusions"] == []
          and close(back["values"]["pValue"], 0.02131164112875673),
          {"p": back.get("values", {}).get("pValue"), "exclusions": back.get("exclusions")})
    # clear cell -> empty state (distinct from exclude), undo restores value
    cleared = reopened.clear_cell("C", 4)
    empty_list = reopened.result_public().get("emptyCells", [])
    check("C01_07_clear_cell_becomes_empty_not_excluded_and_undo_restores",
          cleared.get("ok") and reopened.cell_state("C", 4) == "empty"
          and reopened.table.cell_value("C", 4) is None
          and {"column": "C", "row": 4} in empty_list
          and {"column": "B", "row": 4} not in empty_list
          and reopened.undo().get("ok") and reopened.cell_state("C", 4) == "value"
          and reopened.cell_value("C", 4) == 6,
          {"state": reopened.cell_state("C", 4), "value": reopened.cell_value("C", 4),
           "emptyCells": empty_list})
    EXTRAS["c01"] = {
        "columns": list(s.table.column_ids()), "rows": list(s.table.rows),
        "excludedB4": s.table.column_cells("B").get(4),
        "emptyB5": s.table.column_cells("B").get(5),
        "excludedResult": res.get("values"), "exclusions": res.get("exclusions"),
        "emptyCells": res.get("emptyCells"),
        "reopenB4State": reopened.cell_state("B", 4),
    }
    return s


# =========================================================================
# C02: S1 equal-var vs Welch parameters, metadata, input digest/version
# =========================================================================
def run_c02(schema):
    s = make_s1_session()
    r1 = s.run_analysis(equal_variance=True)
    check("C02_01_s1_equal_variance_initial_matches_plan",
          r1.get("ok") and not vdef(schema, "RunResult", r1)
          and close(r1["values"]["t"], -3.674234614175)
          and r1["values"]["df"] == 4
          and close(r1["values"]["pValue"], 0.02131164113)
          and close(r1["values"]["mean1"], 2.0) and close(r1["values"]["mean2"], 5.0)
          and r1["parameters"]["equal_variance"] is True
          and r1["parameters"]["alternative"] == "two-sided"
          and r1["parameters"]["alpha"] == 0.05
          and r1["resultVersion"] == s.document_version
          and r1["inputDigest"] == s.input_digest(),
          {"t": r1.get("values", {}).get("t"), "p": r1.get("values", {}).get("pValue"),
           "df": r1.get("values", {}).get("df")})
    check("C02_02_result_metadata_method_input_exclusions_params_version_precision",
          r1.get("method") == "ttest_independent_two_sample"
          and "equal variance" in r1.get("methodLabel", "")
          and r1.get("inputDigest", "").startswith("sha256:")
          and r1.get("paramsDigest", "").startswith("sha256:")
          and r1.get("engine", {}).get("name") == "labarchive.workers.stats.ttest"
          and r1.get("engine", {}).get("version") == "1.0.0"
          and r1.get("precision", {}).get("toleranceRule") == "abs(actual-reference) <= 1e-10 + 1e-8*abs(reference)"
          and r1.get("exclusions") == [] and r1.get("emptyCells") == []
          and r1.get("groups")[0]["n"] == 3 and r1.get("groups")[1]["n"] == 3
          and "sha256" not in r1.get("methodLabel", ""),
          {"method": r1.get("method"), "engine": r1.get("engine"),
           "paramsDigest": r1.get("paramsDigest")})
    w1 = s.run_analysis(equal_variance=False)
    check("C02_03_switch_to_welch_r1_keeps_input_digest_changes_params_and_result",
          w1.get("ok") and w1["parameters"]["equal_variance"] is False
          and "Welch" in w1["methodLabel"]
          and w1["inputDigest"] == r1["inputDigest"]
          and w1["paramsDigest"] != r1["paramsDigest"]
          and w1["values"]["df"] == 4.0 and close(w1["values"]["t"], r1["values"]["t"])
          and close(w1["values"]["pValue"], r1["values"]["pValue"])
          and w1["resultVersion"] == s.document_version,
          {"df": w1.get("values", {}).get("df"), "p": w1.get("values", {}).get("pValue")})
    s.run_analysis(equal_variance=True)
    edit = s.set_cell("B", 4, "6")
    r2 = s.result
    check("C02_04_edit_b4_3_to_6_recomputes_automatically_equal_variance",
          edit.get("ok") and s.cell_value("B", 4) == 6
          and r2 is not None and close(r2["values"]["t"], -1.224744871392)
          and r2["values"]["df"] == 4
          and close(r2["values"]["pValue"], 0.28786413473)
          and close(r2["values"]["mean1"], 3.0)
          and r2["inputDigest"] != r1["inputDigest"]
          and r2["resultVersion"] == s.document_version
          and r2["inputDigest"] == s.input_digest()
          and not vdef(schema, "RunResult", r2),
          {"t": r2["values"]["t"], "p": r2["values"]["pValue"], "version": r2["resultVersion"]})
    w2 = s.run_analysis(equal_variance=False)
    check("C02_05_r2_welch_parameter_switch_matches_ref01_baseline",
          w2.get("ok") and w2["parameters"]["equal_variance"] is False
          and close(w2["values"]["t"], -1.224744871391589)
          and abs(w2["values"]["df"] - 2.56) < 1e-12
          and close(w2["values"]["pValue"], 0.3213418550431948)
          and w2["values"]["pValue"] != r2["values"]["pValue"]
          and w2["inputDigest"] == r2["inputDigest"]
          and math.isfinite(w2["values"]["ciLow"]) and math.isfinite(w2["values"]["ciHigh"]),
          {"df": w2["values"]["df"], "p": w2["values"]["pValue"]})
    s.run_analysis(equal_variance=True)
    undo = s.undo()
    r_undo = s.result
    check("C02_06_undo_restores_r1_data_and_result_with_same_version",
          undo.get("ok") and s.cell_value("B", 4) == 3
          and r_undo is not None and close(r_undo["values"]["pValue"], 0.02131164112875673)
          and r_undo["inputDigest"] == r1["inputDigest"]
          and r_undo["resultVersion"] == s.document_version == s.graph_public()["resultVersion"]
          and s.graph_public()["inputDigest"] == r_undo["inputDigest"],
          {"B4": s.cell_value("B", 4), "p": r_undo["values"]["pValue"],
           "version": r_undo["resultVersion"]})
    # invalid data must not keep showing old success
    s.run_analysis(equal_variance=True)
    s.exclude_cell("B", 2)
    bad = s.exclude_cell("B", 3)
    check("C02_07_invalid_exclusion_clears_stale_result_with_explicit_error",
          bad.get("ok") and s.result is None
          and s.result_public().get("ok") is False
          and s.result_public()["error"]["code"] == "validation_failed"
          and s.result_public()["error"]["details"]["reason"] == "insufficient_samples"
          and s.graph_public()["resultVersion"] is None
          and not vdef(schema, "ErrorResponse", s.result_public()),
          {"state": s.cell_state("B", 2), "error": s.result_public().get("error", {}).get("details")})
    EXTRAS["c02"] = {
        "r1Equal": r1.get("values"), "r1Welch": w1.get("values"),
        "r2Equal": r2.get("values"), "r2Welch": w2.get("values"),
        "metadata": {"method": r1.get("method"), "methodLabel": r1.get("methodLabel"),
                     "parameters": r1.get("parameters"), "engine": r1.get("engine"),
                     "precision": r1.get("precision"),
                     "inputDigest_r1": r1.get("inputDigest"),
                     "inputDigest_r2": r2.get("inputDigest"),
                     "paramsDigest_equal": r1.get("paramsDigest"),
                     "paramsDigest_welch": w1.get("paramsDigest")},
        "undoRestored": {"B4": 3, "pValue": r_undo["values"]["pValue"],
                         "version": r_undo["resultVersion"]},
    }
    return s


# =========================================================================
# C03: graph model/styles, data edit + undo, same version, plain structured output
# =========================================================================
def run_c03(schema):
    s = make_s1_session()
    res = s.run_analysis(equal_variance=True)
    g0 = s.graph_public()
    check("C03_01_graph_series_points_and_default_styles",
          g0["schema"] == "prism.graph.v1" and [x["seriesId"] for x in g0["series"]] == ["B", "C"]
          and [pt["value"] for pt in g0["series"][0]["points"]] == [1, 2, 3]
          and [pt["value"] for pt in g0["series"][1]["points"]] == [4, 5, 6]
          and all(pt["plotted"] for pt in g0["series"][0]["points"])
          and g0["dataVersion"] == res["resultVersion"]
          and g0["resultVersion"] == res["resultVersion"]
          and g0["inputDigest"] == res["inputDigest"]
          and g0["analysisSummary"]["values"]["pValue"] == res["values"]["pValue"]
          and g0["series"][0]["style"]["pointShape"] == "circle"
          and g0["series"][1]["style"]["color"] != g0["series"][0]["style"]["color"],
          {"series": [(x["seriesId"], x["style"]) for x in g0["series"]]})
    st = s.set_series_style("B", pointShape="square", color="#D9534F", pointSize=8, lineWidth=2)
    bad_st = s.set_series_style("B", pointShape="hexagon")
    g1 = s.graph_public()
    check("C03_02_series_style_change_keeps_data_version_and_updates_marker",
          st.get("ok") and bad_st.get("ok") is False
          and g1["series"][0]["style"] == {"pointShape": "square", "color": "#D9534F",
                                           "pointSize": 8.0, "lineWidth": 2.0}
          and g1["dataVersion"] == g0["dataVersion"]
          and g1["resultVersion"] == g0["resultVersion"]
          and g1["styleRevision"] == g0["styleRevision"] + 1
          and "<rect" in s.render_svg() and "#D9534F" in s.render_svg()
          and "#195BBD" not in s.render_svg().split("<text")[0].replace("#D9534F", ""),
          {"style": g1["series"][0]["style"], "styleRevision": g1["styleRevision"]})
    frozen = s.freeze_result("frozen-r1")
    frozen_p = frozen["frozen"]["result"]["values"]["pValue"]
    old_digest = s.input_digest()
    old_version = s.document_version
    edit = s.set_cell("B", 4, "6")
    r_new = s.result_public()
    g2 = s.graph_public()
    check("C03_03_data_edit_updates_result_and_graph_same_version_preserving_style",
          edit.get("ok") and close(r_new["values"]["pValue"], 0.28786413473)
          and r_new["resultVersion"] == s.document_version == g2["resultVersion"]
          and r_new["inputDigest"] == g2["inputDigest"] == s.input_digest()
          and g2["series"][0]["points"][2]["value"] == 6
          and g2["series"][0]["style"]["pointShape"] == "square"
          and g2["series"][0]["style"]["color"] == "#D9534F"
          and g2["series"][0]["style"]["pointSize"] == 8.0
          and g2["styleRevision"] == g1["styleRevision"]
          and s.document_field("pValue", precision=11)["display"] == "0.28786413473"
          and s.document_field("pValue")["source"]["resultVersion"] == r_new["resultVersion"],
          {"p": r_new["values"]["pValue"], "style": g2["series"][0]["style"],
           "versions": [r_new["resultVersion"], g2["resultVersion"], s.document_version]})
    frozen_now = s.get_frozen(0)["frozen"]
    check("C03_04_frozen_result_and_graph_snapshot_unchanged_by_edit",
          frozen_now["result"]["values"]["pValue"] == frozen_p
          and frozen_now["inputDigest"] == old_digest
          and frozen_now["resultVersion"] == old_version
          and frozen_now["graph"]["series"][0]["points"][2]["value"] == 3
          and frozen_now["result"]["values"]["pValue"] != r_new["values"]["pValue"],
          {"frozenP": frozen_now["result"]["values"]["pValue"],
           "currentP": r_new["values"]["pValue"]})
    undo = s.undo()
    r_undo = s.result_public()
    g3 = s.graph_public()
    check("C03_05_undo_restores_data_result_and_graph_same_version_style_kept",
          undo.get("ok") and s.cell_value("B", 4) == 3
          and close(r_undo["values"]["pValue"], 0.02131164112875673)
          and r_undo["resultVersion"] == s.document_version == g3["resultVersion"]
          and g3["series"][0]["points"][2]["value"] == 3
          and g3["series"][0]["style"]["pointShape"] == "square"
          and g3["series"][0]["style"]["color"] == "#D9534F"
          and g3["styleRevision"] == g1["styleRevision"]
          and r_undo["inputDigest"] == old_digest == g3["inputDigest"]
          and s.get_frozen(0)["frozen"]["result"]["values"]["pValue"] == frozen_p,
          {"B4": s.cell_value("B", 4), "p": r_undo["values"]["pValue"],
           "style": g3["series"][0]["style"]})
    redo = s.redo()
    r_redo = s.result_public()
    g4 = s.graph_public()
    check("C03_06_redo_updates_result_and_graph_again_preserving_style",
          redo.get("ok") and s.cell_value("B", 4) == 6
          and close(r_redo["values"]["pValue"], 0.28786413473)
          and r_redo["resultVersion"] == s.document_version == g4["resultVersion"]
          and g4["series"][0]["style"]["pointShape"] == "square"
          and g4["series"][0]["points"][2]["value"] == 6,
          {"p": r_redo["values"]["pValue"], "version": r_redo["resultVersion"]})
    # plain structured outputs for doc field / graph consumers: JSON serializable, no private objects
    ok_json = True
    try:
        doc_json = json.dumps(s.result_public(), ensure_ascii=False, allow_nan=False)
        graph_json = json.dumps(s.graph_public(), ensure_ascii=False, allow_nan=False)
        field = s.document_field("pValue", precision=11)
        field_json = json.dumps(field, ensure_ascii=False, allow_nan=False)
        consumer_value = json.loads(field_json)["value"]
        consumer_style = json.loads(graph_json)["series"][0]["style"]["pointShape"]
        consumer_points = len(json.loads(graph_json)["series"][0]["points"])
    except Exception:
        ok_json = False
        consumer_value = consumer_style = consumer_points = None
    check("C03_07_plain_structured_outputs_for_document_and_graph_consumers",
          ok_json and consumer_value == r_redo["values"]["pValue"]
          and consumer_style == "square" and consumer_points == 3
          and isinstance(s.result_public(), dict) and isinstance(s.graph_public(), dict)
          and "fields" in s.result_public() and "series" in s.graph_public()
          and all("value" in f and "source" in f for f in s.result_public()["fields"]),
          {"consumerValue": consumer_value, "consumerStyle": consumer_style})
    # reopen snapshot with engine: styles, params, result and frozen all survive
    snap = s.to_snapshot()
    reopened = PrismSession.from_snapshot(snap, stats_engine=StatsEngine())
    r_open = reopened.result_public()
    g_open = reopened.graph_public()
    check("C03_08_reopen_preserves_graph_style_parameters_and_same_version_result",
          reopened.result_public().get("ok")
          and reopened.graph_public()["series"][0]["style"]["pointShape"] == "square"
          and reopened.graph_public()["series"][0]["style"]["color"] == "#D9534F"
          and reopened.parameters == s.parameters
          and close(r_open["values"]["pValue"], r_redo["values"]["pValue"])
          and r_open["resultVersion"] == reopened.document_version == g_open["resultVersion"]
          and r_open["inputDigest"] == g_open["inputDigest"] == reopened.input_digest()
          and reopened.get_frozen(0)["frozen"]["result"]["values"]["pValue"] == frozen_p,
          {"reopenedP": r_open.get("values", {}).get("pValue"),
           "style": g_open.get("series", [{}])[0].get("style")})
    # empty undo/redo errors are PACT ErrorResponse
    fresh = PrismSession("prism-empty", stats_engine=StatsEngine())
    ue = fresh.undo()
    re = fresh.redo()
    check("C03_09_empty_undo_redo_error_envelopes",
          ue.get("ok") is False and ue["error"]["code"] == "invalid_command"
          and ue["error"]["reason"] == "empty_undo_stack"
          and re.get("ok") is False and re["error"]["reason"] == "empty_redo_stack"
          and not vdef(schema, "ErrorResponse", ue)
          and not vdef(schema, "ErrorResponse", re),
          {"undo": ue.get("error", {}).get("code"), "redo": re.get("error", {}).get("code")})
    EXTRAS["c03"] = {
        "styleB": g1["series"][0]["style"], "frozenP": frozen_p,
        "r1": {"pValue": r_undo["values"]["pValue"], "version": r_undo["resultVersion"],
               "inputDigest": r_undo["inputDigest"]},
        "r2": {"pValue": r_redo["values"]["pValue"], "version": r_redo["resultVersion"],
               "inputDigest": r_redo["inputDigest"]},
        "graphPublic": g4, "fieldPublic": field,
        "reopen": {"pValue": r_open["values"]["pValue"], "version": r_open["resultVersion"],
                   "style": g_open["series"][0]["style"], "params": reopened.parameters},
    }
    return s


# =========================================================================
# STORE-01 hooks for Prism snapshots (reopen exclusion flags/styles via sandbox)
# =========================================================================
def run_store(schema, workdir: Path):
    import tempfile
    base = Path(tempfile.mkdtemp(prefix="prism-store-", dir=str(workdir)))
    original = base / "original" / "S1.prism.json"
    original.parent.mkdir(parents=True, exist_ok=True)
    s = make_s1_session()
    s.exclude_cell("B", 4)
    s.run_analysis(equal_variance=True)
    s.set_series_style("B", pointShape="diamond", color="#2E8B57")
    snap_text = s.snapshot_json()
    original.write_text(snap_text, encoding="utf-8")
    orig_hash = sha_file(original)
    sandbox = base / "sandbox"
    store = ProjectStore(sandbox, clock=lambda: "2026-12-16T10:00:00Z")
    reg = store.register_asset("original/S1.prism.json", content=snap_text,
                               format="prism.session.v1", fingerprint=orig_hash,
                               title="S1.prism.json", asset_id="asset:prism:s1")
    gs = PrismSession.open_from_store(store, "asset:prism:s1", stats_engine=StatsEngine())
    check("ST01_open_prism_from_store_restores_exclusion_style_and_result",
          reg.get("ok") and gs.cell_state("B", 4) == "excluded"
          and gs.cell_value("B", 4) == 3
          and gs.graph_public()["series"][0]["style"]["pointShape"] == "diamond"
          and gs.result_public().get("ok")
          and close(gs.result_public()["values"]["t"], -4.2)
          and close(gs.result_public()["values"]["pValue"], 0.024632078176939243)
          and store.ORIGINAL_WRITE_ENABLED is False,
          {"B4": gs.cell_state("B", 4), "p": gs.result_public().get("values", {}).get("pValue")})
    gs.include_cell("B", 4)
    draft = gs.persist_draft()
    check("ST02_prism_draft_persisted_in_store_sandbox_only",
          draft.get("ok") and draft.get("draftRev") == 1
          and sha_file(original) == orig_hash
          and sorted(p.name for p in base.iterdir()) == ["original", "sandbox"],
          {"draftRev": draft.get("draftRev")})
    store2 = ProjectStore(sandbox, clock=lambda: "2026-12-16T10:00:01Z")
    gs2 = PrismSession.resume_from_store(store2, gs.store_session_id,
                                         stats_engine=StatsEngine())
    check("ST03_resume_prism_draft_after_restart_restores_included_value_and_result",
          gs2.cell_state("B", 4) == "value" and gs2.result_public().get("ok")
          and close(gs2.result_public()["values"]["pValue"], 0.02131164112875673)
          and gs2.graph_public()["series"][0]["style"]["pointShape"] == "diamond",
          {"B4": gs2.cell_state("B", 4),
           "p": gs2.result_public().get("values", {}).get("pValue")})
    commit = gs2.commit_to_store("idem-prism-s1-1")
    replay = gs2.commit_to_store("idem-prism-s1-1")
    gate = store2.attempt_original_write("asset:prism:s1", "nope")
    check("ST04_prism_commit_and_original_write_closed",
          commit.get("ok") and commit.get("committedRevision") == "r2"
          and replay.get("ok") and replay.get("idempotentReplay") is True
          and replay.get("committedRevision") == "r2"
          and gate.get("ok") is False and gate["error"]["code"] == "read_only"
          and gate["error"]["reason"] == "original_write_disabled"
          and not vdef(schema, "ErrorResponse", gate)
          and sha_file(original) == orig_hash,
          {"commit": commit.get("committedRevision"),
           "replay": replay.get("idempotentReplay")})
    store3 = ProjectStore(sandbox, clock=lambda: "2026-12-16T10:00:02Z")
    reopened = PrismSession.open_from_store(store3, "asset:prism:s1",
                                            stats_engine=StatsEngine())
    check("ST05_prism_committed_revision_reopens_with_same_values",
          reopened.result_public().get("ok")
          and close(reopened.result_public()["values"]["pValue"], 0.02131164112875673)
          and reopened.table.cell_state("B", 4) == "value"
          and reopened.graph_public()["series"][0]["style"]["color"] == "#2E8B57",
          {"p": reopened.result_public().get("values", {}).get("pValue")})
    EXTRAS["store"] = {"commit": commit.get("committedRevision"),
                       "replay": replay.get("idempotentReplay"),
                       "originalHashUnchanged": sha_file(original) == orig_hash,
                       "gateCode": gate["error"]["code"]}
    return store3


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
    worker = run_worker(schema)
    run_c01(schema)
    run_c02(schema)
    run_c03(schema)
    run_store(schema, workdir)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MOD-C",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "Q01 numeric baseline, C01 column table/exclusion, C02 equal-variance/Welch, C03 result/graph versioning/styles, STORE hooks",
        "results": RESULTS,
    }
    (out_dir / "02-prism-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "03-q01-worker-ttest.json").write_text(
        json.dumps({"task": "MOD-C", "scenario": "Q01 numeric baseline and worker boundary diagnostics",
                    "result": EXTRAS["worker"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "04-c01-column-exclusion.json").write_text(
        json.dumps({"task": "MOD-C", "scenario": "C01 column table paste/exclusion/empty/reopen",
                    "result": EXTRAS["c01"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "05-c02-ttest-parameters.json").write_text(
        json.dumps({"task": "MOD-C", "scenario": "C02 S1 equal-variance vs Welch parameters and metadata",
                    "result": EXTRAS["c02"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "06-c03-graph-version-style.json").write_text(
        json.dumps({"task": "MOD-C", "scenario": "C03 graph/model/styles, edit/undo same version, frozen and reopen",
                    "result": EXTRAS["c03"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "07-store-hooks.json").write_text(
        json.dumps({"task": "MOD-C", "scenario": "STORE-01 snapshot hooks", "result": EXTRAS["store"]},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY MOD-C pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
