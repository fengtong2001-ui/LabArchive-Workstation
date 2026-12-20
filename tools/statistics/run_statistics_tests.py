#!/usr/bin/env python3
"""MOD-I test suite (SPSS-style statistics workspace + workers.statistics).

Pure Python 3.9 standard library; synthetic fixture files are written only
inside the fresh --workdir.  No GUI/SPSS launch, no network, no downloads or
third-party dependencies.  Run from repository root:
  python3 tests/statistics/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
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

from editors.statistics import (CAPABILITIES, CONTRACT_VERSION, PROFILE_ID,  # noqa: E402
                                StatisticsSession, capability_diff,
                                unverified_external_report)
from schema_validator import validate as validate_schema  # noqa: E402
from workers.statistics import (DESCRIPTIVE_SCHEMA, FREQUENCY_SCHEMA,  # noqa: E402
                                WORKER_NAME, WORKER_VERSION, StatisticsEngine)

RESULTS = []
EXTRAS = {}
WORKDIR = None
TOL_A = 1e-9
TOL_R = 1e-8

Q04_FIXTURE = {
    "fixtureId": "Q04-fixed-score-column",
    "task": "MOD-I",
    "scenario": "Q04",
    "variable": {
        "name": "score",
        "dataType": "numeric",
        "measure": "scale",
        "decimals": 0,
        "width": 8,
        "label": "分数",
        "values": [1, 3, None, 99],
        "valueLabels": [
            {"value": 1, "label": "低"},
            {"value": 3, "label": "高"},
            {"value": 99, "label": "用户缺失"},
        ],
        "userMissing": [{"kind": "discrete", "values": [99]}],
    },
}


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>")
    if len(text) > 1400:
        text = text[:1400] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:320]) if detail else ""))
    return bool(ok)


def close(a, b, tol=TOL_A):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol + TOL_R * abs(float(b))


def sha_bytes(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json")
                      .read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def prestate():
    return json.loads((ROOT / "docs/workstation/evidence/MOD-I/MOD-I-build-01/00-pre-state.json")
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


def norm_snapshot(snap):
    x = copy.deepcopy(snap)
    x.pop("sessionId", None)
    return x


def fixture_path():
    return Path(WORKDIR) / "fixtures" / "q04-variable.json"


def load_fixture():
    return json.loads(fixture_path().read_text(encoding="utf-8"))


def make_q04_session(engine=None, session_id="stats-test"):
    data = load_fixture()["variable"]
    session = StatisticsSession(session_id=session_id,
                                stats_engine=engine if engine is not None
                                else StatisticsEngine())
    added = session.add_variable(
        data["name"], data["values"], data_type=data["dataType"],
        measure=data["measure"], decimals=data["decimals"], width=data["width"],
        label=data["label"], value_labels=data["valueLabels"],
        user_missing=data["userMissing"])
    if not added.get("ok"):
        raise AssertionError("failed to load Q04 fixture: %r" % (added,))
    return session, added["variable"]["variableId"], added


def worker_request(values, **overrides):
    req = {
        "contractVersion": CONTRACT_VERSION,
        "variableId": "var-0001",
        "variableName": "score",
        "dataType": "numeric",
        "values": values,
        "userMissing": [],
        "valueLabels": [],
        "labelDisplay": False,
        "parameters": {},
    }
    req.update(overrides)
    return req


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
                if expected.get(rel) != sha_bytes(p.read_bytes()):
                    diffs.append(rel)
    check("B02_frozen_contracts_unchanged_56_files",
          len(expected) == 56 and not diffs,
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
        "tools/events/run_events_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/image/run_image_tests.py",
        "tools/plots/run_plots_tests.py",
        "tools/prism/run_prism_tests.py",
        "tools/references/run_references_tests.py",
        "tools/slides/run_slides_tests.py",
        "tools/wps/run_wps_tests.py",
    }
    fix_guard_changed = []
    for fg_rel in sorted(fix_guard_scope):
        gp = ROOT / fg_rel
        pre_hash = pre.get("protectedTreeHashes", {}).get(fg_rel)
        if not gp.exists() or sha_bytes(gp.read_bytes()) != pre_hash:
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
        if not ep.exists() or sha_bytes(ep.read_bytes()) != pre_hash:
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
        differs = not p.exists() or sha_bytes(p.read_bytes()) != h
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
                 if not (ROOT / rel).exists()
                 or sha_bytes((ROOT / rel).read_bytes()) != h]
    check("B03_prestate_protected_old_files_and_reference_fixtures_unchanged",
          pre.get("protectedTreeFileCount") == len(pre.get("protectedTreeHashes", {}))
          and pre.get("protectedTreeFileCount", 0) > 1200 and not changed
          and ext_a04_required.issubset(set(ext_a04_changed))
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope)
          and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
          and pre.get("contractsFrozenCheck", {}).get("diff") == [],
          {"protectedFiles": pre.get("protectedTreeFileCount"),
           "changedCount": len(changed), "changedSample": changed[:10],
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed),
           "referenceCompared": len(pre.get("referenceHashes", {})),
           "referenceDiffs": ref_diffs,
           "contractsDiff": pre.get("contractsFrozenCheck", {}).get("diff")})

    allowed_editor_stdlib = {"__future__", "copy", "hashlib", "json", "math"}
    editor_files = sorted((ROOT / "editors/statistics").glob("*.py"))
    bad_editor = []
    for fp in editor_files:
        for mod in ast_imports(fp):
            if mod.startswith(".") or mod in allowed_editor_stdlib:
                continue
            bad_editor.append((fp.name, mod))
    forbidden = [
        "numpy", "pandas", "scipy", "matplotlib", "tkinter", "PyQt", "PySide",
        "subprocess", "socket", "sqlite3", "urllib", "requests", "open(",
        "read_bytes(", "write_bytes(", "Path(", "os.system", "Popen",
        "SPSS.app", "/Applications/IBM SPSS", "IBMCorp", "spssengine",
    ]
    editor_tokens = []
    for fp in editor_files:
        text = fp.read_text(encoding="utf-8")
        for tok in forbidden:
            if tok in text:
                editor_tokens.append((fp.name, tok))
    check("B04_editor_statistics_imports_stdlib_and_same_package_only_no_io_gui",
          len(editor_files) >= 4 and not bad_editor and not editor_tokens,
          {"editorFiles": [f.name for f in editor_files],
           "badImports": bad_editor, "badTokens": editor_tokens})

    allowed_worker_stdlib = {"__future__", "copy", "hashlib", "json", "math"}
    worker_files = sorted((ROOT / "workers/statistics").glob("*.py"))
    bad_worker = []
    for fp in worker_files:
        for mod in ast_imports(fp):
            if mod.startswith(".") or mod in allowed_worker_stdlib:
                continue
            bad_worker.append((fp.name, mod))
    worker_tokens = []
    for fp in worker_files:
        text = fp.read_text(encoding="utf-8")
        for tok in forbidden + ["open(", "pathlib", "os."]:
            if tok in text:
                worker_tokens.append((fp.name, tok))
    check("B05_worker_statistics_imports_stdlib_and_self_only_no_io_gui",
          len(worker_files) >= 3 and not bad_worker and not worker_tokens,
          {"workerFiles": [f.name for f in worker_files],
           "badImports": bad_worker, "badTokens": worker_tokens})

    wrapper = ROOT / "tests/statistics/run_tests.py"
    wrapper_imports = ast_imports(wrapper)
    wrapper_bad = [m for m in wrapper_imports
                   if m not in ("__future__", "os", "subprocess", "sys", "pathlib")]
    check("B06_thin_wrapper_stdlib_only_and_readmes_exist",
          not wrapper_bad and (ROOT / "tests/statistics/README.md").is_file()
          and (ROOT / "editors/statistics/README.md").is_file()
          and (ROOT / "workers/statistics/README.md").is_file(),
          {"wrapperImports": wrapper_imports, "wrapperBad": wrapper_bad})

    s = StatisticsSession(session_id="stats-errors")
    s.add_variable("x", [1, 2, 3])
    envs = [
        s.get_variable("var-missing"),
        s.add_variable("X", [1, 2, 3]),
        s.apply_filter({"variableId": "var-0001", "operator": "bogus",
                        "value": 1}),
        s.recode_to_new_variable("var-0001", "x2", [{"from": 1, "to": 10}],
                                 else_rule="error"),
        s.get_output("out-missing"),
        s.run_descriptive("var-0001"),
    ]
    valid = [vdef(schema, "ErrorResponse", e) == [] for e in envs]
    check("B07_error_envelopes_pact_schema_valid",
          all(valid) and all(e.get("ok") is False for e in envs)
          and envs[0]["error"]["reason"] == "variable_not_found"
          and envs[1]["error"]["reason"] == "duplicate_variable_name"
          and envs[2]["error"]["reason"] == "invalid_filter_operator"
          and envs[3]["error"]["reason"] == "unmapped_recode_value"
          and envs[4]["error"]["reason"] == "output_not_found"
          and envs[5]["error"]["reason"] == "stats_engine_not_injected",
          {"valid": valid,
           "reasons": [e["error"]["reason"] for e in envs],
           "codes": [e["error"]["code"] for e in envs]})

    fp = fixture_path()
    fp.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(Q04_FIXTURE, ensure_ascii=False, indent=2) + "\n"
    fp.write_text(raw, encoding="utf-8")
    h_before = sha_bytes(fp.read_bytes())
    loaded = load_fixture()
    third = [m for m in ("numpy", "pandas", "scipy", "matplotlib", "tkinter",
                         "PyQt5", "PyQt6", "PySide6")
             if m in sys.modules]
    check("B08_synthetic_fixture_in_workdir_and_no_third_party_gui_modules",
          loaded == Q04_FIXTURE and sha_bytes(fp.read_bytes()) == h_before
          and sha_text(raw) == h_before and not third
          and sorted(p.name for p in fp.parent.iterdir()) == ["q04-variable.json"],
          {"fixture": "fixtures/q04-variable.json", "sha256": h_before,
           "bytes": len(raw.encode("utf-8")), "thirdPartyModules": third})


# =========================================================================
# W: workers.statistics direct checks
# =========================================================================
def run_worker(schema):
    engine = StatisticsEngine()
    labels = [{"value": 1, "label": "低"}, {"value": 3, "label": "高"},
              {"value": 99, "label": "用户缺失"}]
    missing = [{"kind": "discrete", "values": [99]}]
    req = worker_request([1, 3, None, 99], userMissing=missing,
                         valueLabels=labels)
    desc = engine.descriptive(req)
    freq = engine.frequency(req)
    desc_repeat = engine.descriptive(copy.deepcopy(req))
    req_no_missing = worker_request([1, 3, None, 99], userMissing=[],
                                    valueLabels=labels)
    desc_plain = engine.descriptive(req_no_missing)
    freq_plain = engine.frequency(req_no_missing)
    req_lab = worker_request([1, 3, None, 99], userMissing=missing,
                             valueLabels=labels, labelDisplay=True)
    freq_lab = engine.frequency(req_lab)
    val99 = [c for c in freq_plain.get("validCategories", []) if c.get("value") == 99]
    check("W01_worker_descriptive_frequency_q04_missing_and_label_semantics",
          desc.get("ok") and freq.get("ok")
          and desc.get("schema") == DESCRIPTIVE_SCHEMA
          and freq.get("schema") == FREQUENCY_SCHEMA
          and desc.get("engine") == {"name": WORKER_NAME, "version": WORKER_VERSION}
          and desc.get("validN") == 2 and desc.get("missingN") == 2
          and desc.get("userMissingN") == 1 and desc.get("systemMissingN") == 1
          and desc.get("totalN") == 4 and close(desc.get("mean"), 2.0)
          and close(desc.get("sum"), 4.0) and close(desc.get("median"), 2.0)
          and close(desc.get("variance"), 2.0)
          and close(desc.get("stdDev"), math.sqrt(2.0))
          and desc.get("runId") == desc_repeat.get("runId")
          and desc.get("inputDigest") == desc_repeat.get("inputDigest")
          and desc.get("parameters", {}).get("missingRules") == missing
          and freq.get("validN") == 2 and freq.get("missingN") == 2
          and [(c["value"], c["count"], c["label"], c["display"])
               for c in freq.get("validCategories", [])]
          == [(1, 1, "低", "1"), (3, 1, "高", "3")]
          and [(c["value"], c["count"], c["missingKind"])
               for c in freq.get("missingCategories", [])] == [(99, 1, "user")]
          and freq.get("systemMissingCount") == 1
          and freq.get("validCategories", [{}, {}])[0].get("percentOfValid") == 0.5
          and desc_plain.get("validN") == 3 and desc_plain.get("missingN") == 1
          and close(desc_plain.get("mean"), 103.0 / 3.0)
          and desc_plain.get("userMissingN") == 0
          and desc_plain.get("systemMissingN") == 1
          and freq_plain.get("missingCategories") == []
          and len(freq_plain.get("validCategories", [])) == 3
          and bool(val99) and val99[0]["count"] == 1 and val99[0]["display"] == "99"
          and val99[0]["value"] == 99
          and [(c["value"], c["display"]) for c in freq_lab.get("validCategories", [])]
          == [(1, "低"), (3, "高")]
          and [(c["value"], c["display"]) for c in freq_lab.get("missingCategories", [])]
          == [(99, "用户缺失")]
          and freq_lab.get("rawValuesDigest") == freq.get("rawValuesDigest"),
          {"desc": {k: desc.get(k) for k in ("schema", "validN", "missingN",
                                              "mean", "sum", "median", "variance",
                                              "stdDev", "runId", "inputDigest")},
           "freq": {k: freq.get(k) for k in ("validN", "missingN", "validCategories",
                                              "missingCategories", "systemMissingCount")},
           "plain": {"validN": desc_plain.get("validN"),
                     "missingN": desc_plain.get("missingN"),
                     "mean": desc_plain.get("mean")},
           "labeled99": val99[:1]})

    engine2 = StatisticsEngine()
    r_all = engine2.descriptive(worker_request([90, 95, 100, 50, None]))
    r_range = engine2.descriptive(worker_request(
        [90, 95, 100, 50, None],
        userMissing=[{"kind": "range", "min": 90, "max": 100, "inclusive": True}]))
    req_zero = worker_request([None, 99],
                              userMissing=[{"kind": "discrete", "values": [99]}])
    r_zero = engine2.descriptive(req_zero)
    fzero = engine2.frequency(req_zero)
    sreq = worker_request(["a", "b", "NA", "a", None], dataType="string",
                          variableName="group",
                          userMissing=[{"kind": "discrete", "values": ["NA"]}],
                          valueLabels=[{"value": "a", "label": "甲"}],
                          labelDisplay=True)
    fs = engine2.frequency(sreq)
    check("W02_worker_range_missing_zero_valid_string_and_single_valid_variance",
          r_all.get("ok") and r_all.get("validN") == 4
          and r_all.get("missingN") == 1
          and close(r_all.get("mean"), 335.0 / 4.0)
          and r_range.get("ok") and r_range.get("validN") == 1
          and r_range.get("missingN") == 4
          and r_range.get("userMissingN") == 3 and r_range.get("systemMissingN") == 1
          and close(r_range.get("mean"), 50.0) and close(r_range.get("median"), 50.0)
          and r_range.get("variance") is None and r_range.get("stdDev") is None
          and r_zero.get("ok") and r_zero.get("validN") == 0
          and r_zero.get("missingN") == 2 and r_zero.get("mean") is None
          and r_zero.get("min") is None and r_zero.get("max") is None
          and r_zero.get("median") is None and r_zero.get("variance") is None
          and r_zero.get("stdDev") is None and close(r_zero.get("sum"), 0.0)
          and fzero.get("ok") and fzero.get("validN") == 0
          and fzero.get("validCategories") == []
          and fzero.get("systemMissingCount") == 1
          and fs.get("ok") and fs.get("validN") == 3 and fs.get("missingN") == 2
          and [(c["value"], c["count"], c["display"])
               for c in fs.get("validCategories", [])]
          == [("a", 2, "甲"), ("b", 1, "b")]
          and [(c["value"], c["count"]) for c in fs.get("missingCategories", [])]
          == [("NA", 1)]
          and fs.get("systemMissingCount") == 1,
          {"all": {"validN": r_all.get("validN"), "mean": r_all.get("mean")},
           "range": {"validN": r_range.get("validN"), "missingN": r_range.get("missingN"),
                     "mean": r_range.get("mean"), "variance": r_range.get("variance")},
           "zero": {"validN": r_zero.get("validN"), "mean": r_zero.get("mean")},
           "string": {"validN": fs.get("validN"),
                      "validCategories": fs.get("validCategories"),
                      "missingCategories": fs.get("missingCategories")}})

    bad_envs = [
        ("bad-type", engine.run("not-a-dict")),
        ("missing-version", engine.descriptive({"variableId": "var-0001",
                                                "values": [1]})),
        ("bad-major", engine.descriptive(worker_request([1], contractVersion="2.0.0"))),
        ("bad-method", engine.run({"contractVersion": "1.0.0",
                                   "method": "crosstab", "variableId": "var-0001"})),
        ("non-numeric", engine.descriptive(worker_request(["a", "b"],
                                                          dataType="string"))),
        ("bad-range", engine.descriptive(worker_request(
            [1], userMissing=[{"kind": "range", "min": 9, "max": 1}]))),
        ("bad-rule-kind", engine.frequency(worker_request(
            [1], userMissing=[{"kind": "weird"}]))),
        ("bad-value-type", engine.descriptive(worker_request(["x", 1]))),
        ("bad-label-type", engine.frequency(worker_request(
            [1], valueLabels=[{"value": "1", "label": "x"}]))),
        ("bad-labels-kind", engine.frequency(worker_request([1], valueLabels="x"))),
    ]
    valid = [vdef(schema, "ErrorResponse", e) == [] for _, e in bad_envs]
    expected = {
        "bad-type": ("invalid_request", "invalid_request"),
        "missing-version": ("invalid_request", "invalid_contract_version"),
        "bad-major": ("unsupported_version", "unsupported_version"),
        "bad-method": ("unsupported_operation", "unsupported_method"),
        "non-numeric": ("type_mismatch", "non_numeric_variable"),
        "bad-range": ("validation_failed", "invalid_missing_range"),
        "bad-rule-kind": ("validation_failed", "invalid_missing_rule"),
        "bad-value-type": ("type_mismatch", "value_type_mismatch"),
        "bad-label-type": ("type_mismatch", "value_label_type_mismatch"),
        "bad-labels-kind": ("validation_failed", "invalid_value_labels"),
    }
    got = {name: (res.get("error", {}).get("code"),
                  res.get("error", {}).get("reason")) for name, res in bad_envs}
    check("W03_worker_error_envelopes_schema_valid_and_unsupported_capabilities",
          all(valid) and all(res.get("ok") is False for _, res in bad_envs)
          and all(got[k] == expected[k] for k in expected),
          {"schemaValid": valid, "got": got})


# =========================================================================
# I01: variable dictionary / value labels / missing rules
# =========================================================================
def run_i01(schema):
    session = StatisticsSession(session_id="stats-i01", stats_engine=StatisticsEngine())
    added = session.add_variable(
        "score", [1, 3, None, 99], data_type="numeric", measure="scale",
        decimals=0, width=8, label="分数",
        value_labels=[{"value": 1, "label": "低"}, {"value": 3, "label": "高"},
                      {"value": 99, "label": "用户缺失"}],
        user_missing=[{"kind": "discrete", "values": [99]}])
    var = added.get("variable", {})
    vv = session.variable_view()
    lv = session.list_variables()
    got = session.get_variable("var-0001")
    before_bad = session.to_snapshot()
    bad_ops = [
        ("dup-name", session.add_variable("score", [1, 2, 3, 4]),
         "validation_failed", "duplicate_variable_name"),
        ("dup-name-case", session.add_variable("SCORE", [1, 2, 3, 4]),
         "validation_failed", "duplicate_variable_name"),
        ("bad-label-type", session.add_variable(
            "other", [1, 2, 3, 4],
            value_labels=[{"value": "x", "label": "bad"}]),
         "type_mismatch", "value_label_type_mismatch"),
        ("bad-label-empty", session.add_variable(
            "other", [1, 2, 3, 4], value_labels=[{"value": 1, "label": " "}]),
         "validation_failed", "invalid_value_label"),
        ("bad-missing-kind", session.add_variable(
            "other", [1, 2, 3, 4], user_missing=[{"kind": "magic"}]),
         "validation_failed", "invalid_missing_rule"),
        ("bad-missing-range", session.add_variable(
            "other", [1, 2, 3, 4],
            user_missing=[{"kind": "range", "min": 9, "max": 1}]),
         "validation_failed", "invalid_missing_range"),
        ("bad-row-count", session.add_variable("other", [1, 2]),
         "validation_failed", "row_count_mismatch"),
        ("bad-value-type", session.add_variable("other", [1, "x", 3, 4]),
         "type_mismatch", "value_type_mismatch"),
        ("bad-measure", session.update_variable("var-0001", {"measure": "ratio"}),
         "validation_failed", "invalid_measure"),
        ("bad-decimals", session.set_decimals("var-0001", 99),
         "validation_failed", "invalid_decimals"),
        ("protected-name", session.update_variable("var-0001", {"name": "renamed"}),
         "validation_failed", "invalid_variable_property"),
        ("protected-type", session.update_variable("var-0001", {"dataType": "string"}),
         "validation_failed", "invalid_variable_property"),
        ("bad-label-dup", session.set_value_labels(
            "var-0001", [{"value": 1, "label": "a"}, {"value": 1, "label": "b"}]),
         "validation_failed", "duplicate_value_label"),
        ("bad-missing-dup", session.set_user_missing(
            "var-0001", [{"kind": "discrete", "values": [99, 99.0]}]),
         "validation_failed", "duplicate_missing_value"),
    ]
    bad_valid = [vdef(schema, "ErrorResponse", res) == [] for _, res, _c, _r in bad_ops]
    bad_reasons = {n: (res.get("error", {}).get("code"),
                       res.get("error", {}).get("reason"))
                   for n, res, _c, _r in bad_ops}
    after_bad = session.to_snapshot()
    check("I01_01_variable_dictionary_metadata_labels_missing_and_invalid_errors_no_partial_change",
          added.get("ok") and var.get("variableId") == "var-0001"
          and var.get("dictionaryId") == "dict-0001"
          and var.get("name") == "score" and var.get("dataType") == "numeric"
          and var.get("measure") == "scale" and var.get("decimals") == 0
          and var.get("width") == 8 and var.get("label") == "分数"
          and var.get("valueLabels") == [
              {"value": 1, "label": "低"}, {"value": 3, "label": "高"},
              {"value": 99, "label": "用户缺失"}]
          and var.get("userMissing") == [{"kind": "discrete", "values": [99]}]
          and var.get("provenance", {}).get("kind") == "source"
          and lv.get("count") == 1 and lv.get("variableIds") == ["var-0001"]
          and vv.get("dictionarySchema") == "statistics.dictionary.v1"
          and vv.get("dictionaryId") == "dict-0001"
          and vv.get("variables", [{}])[0].get("variableId") == "var-0001"
          and got.get("variable", {}).get("name") == "score"
          and all(bad_valid)
          and all(bad_reasons[n] == (c, r) for n, res, c, r in bad_ops)
          and after_bad == before_bad,
          {"variable": {k: var.get(k) for k in ("variableId", "dictionaryId", "name",
                                                "dataType", "measure", "decimals",
                                                "width", "label", "valueLabels",
                                                "userMissing", "provenance")},
           "badReasons": bad_reasons,
           "schemaValid": bad_valid, "snapshotUnchanged": after_bad == before_bad})

    session2, vid, _ = make_q04_session(session_id="stats-i01-view")
    digest0 = session2.raw_values_digest()
    dv0 = session2.data_view()
    vv0 = session2.variable_view()
    rows0 = copy.deepcopy(dv0["rows"])
    raw_matrix0 = session2.raw_values_matrix()
    toggle_bad = session2.set_value_label_display("yes")
    t1 = session2.set_value_label_display(True)
    dv1 = session2.data_view()
    vv1 = session2.variable_view()
    disp1 = [r["display"]["var-0001"] for r in dv1["rows"]]
    vals1 = [r["values"]["var-0001"] for r in dv1["rows"]]
    raw1 = session2.raw_values_matrix()
    same_view = session2.set_view_mode("variable")
    cur = session2.current_view()
    back = session2.set_view_mode("data")
    dv2 = session2.data_view(include_hidden=True)
    t0 = session2.set_value_label_display(False)
    dv3 = session2.data_view()
    disp3 = [r["display"]["var-0001"] for r in dv3["rows"]]
    check("I01_02_value_label_display_and_view_switch_only_change_display_not_raw_values",
          t1.get("ok") is True and t0.get("ok") is True
          and vdef(schema, "ErrorResponse", toggle_bad) == []
          and toggle_bad.get("error", {}).get("reason") == "invalid_label_display"
          and [r["display"]["var-0001"] for r in dv0["rows"]] == ["1", "3", ".", "99"]
          and disp1 == ["低", "高", ".", "用户缺失"]
          and vals1 == [1, 3, None, 99] and raw1 == raw_matrix0
          and t1.get("rawValuesDigest") == digest0 == t0.get("rawValuesDigest")
          and session2.raw_values_digest() == digest0
          and dv1["rawValuesDigest"] == vv1["rawValuesDigest"] == digest0
          and all(r["values"] == rows0[i]["values"]
                  and r["rowId"] == rows0[i]["rowId"]
                  and r["display"] == dv1["rows"][i]["display"]
                  for i, r in enumerate(dv1["rows"]))
          and vv1["variables"] == vv0["variables"]
          and same_view.get("ok") and same_view.get("viewMode") == "variable"
          and cur.get("view") == "variable"
          and cur.get("variables") == vv0["variables"]
          and cur.get("rawValuesDigest") == digest0
          and back.get("ok") and back.get("viewMode") == "data"
          and disp3 == ["1", "3", ".", "99"]
          and [r["values"]["var-0001"] for r in dv3["rows"]] == [1, 3, None, 99]
          and [r["values"]["var-0001"] for r in dv2["rows"]] == [1, 3, None, 99]
          and dv0["rowCount"] == vv0["rowCount"] == 4,
          {"displayOff": [r["display"]["var-0001"] for r in dv0["rows"]],
           "displayOn": disp1, "rawValues": vals1,
           "digestUnchanged": session2.raw_values_digest() == digest0,
           "variableViewEqual": vv1["variables"] == vv0["variables"],
           "viewModes": [same_view.get("viewMode"), cur.get("view"),
                         back.get("viewMode")]})

    s3, _vid3, _ = make_q04_session(session_id="stats-i01-undo")
    base_snap = s3.to_snapshot()
    base_digest = s3.raw_values_digest()
    upd = s3.update_variable("var-0001", {"measure": "ordinal", "decimals": 2,
                                         "label": "更新分数"})
    upd_var = s3.get_variable("var-0001").get("variable", {})
    u1 = s3.undo()
    after_undo = s3.get_variable("var-0001").get("variable", {})
    r1 = s3.redo()
    after_redo = s3.get_variable("var-0001").get("variable", {})
    s3.set_value_labels("var-0001", [{"value": 1, "label": "新低"}])
    s3.set_user_missing("var-0001", [])
    m_removed = s3.get_variable("var-0001").get("variable", {})
    u2 = s3.undo()
    u3 = s3.undo()
    after_two_undo = s3.get_variable("var-0001").get("variable", {})
    snap_after_undo = s3.to_snapshot()
    reopened = StatisticsSession.from_snapshot(
        copy.deepcopy(snap_after_undo), stats_engine=StatisticsEngine(),
        session_id="stats-i01-reopen")
    norm_equal = norm_snapshot(reopened.to_snapshot()) == norm_snapshot(snap_after_undo)
    reopen_var = reopened.get_variable("var-0001").get("variable", {})
    redone = reopened.redo()
    re_var = reopened.get_variable("var-0001").get("variable", {})
    re_digest = reopened.raw_values_digest()
    check("I01_03_dictionary_updates_undo_redo_and_snapshot_reopen",
          upd.get("ok") and upd_var.get("measure") == "ordinal"
          and upd_var.get("decimals") == 2 and upd_var.get("label") == "更新分数"
          and upd_var.get("valueLabels") == base_snap["variables"]["var-0001"]["valueLabels"]
          and u1.get("ok") and after_undo.get("measure") == "scale"
          and after_undo.get("decimals") == 0 and after_undo.get("label") == "分数"
          and r1.get("ok") and after_redo.get("measure") == "ordinal"
          and after_redo.get("label") == "更新分数"
          and m_removed.get("userMissing") == []
          and u2.get("ok") and u3.get("ok")
          and after_two_undo.get("userMissing") == [
              {"kind": "discrete", "values": [99]}]
          and after_two_undo.get("valueLabels") == [
              {"value": 1, "label": "低"}, {"value": 3, "label": "高"},
              {"value": 99, "label": "用户缺失"}]
          and after_two_undo.get("measure") == "ordinal"
          and after_two_undo.get("decimals") == 2
          and s3.raw_values_digest() == base_digest
          and norm_equal and reopen_var == after_two_undo
          and redone.get("ok") and re_var.get("valueLabels") == [
              {"value": 1, "label": "新低"}]
          and reopened.raw_values_digest() == base_digest
          and re_digest == base_digest,
          {"updated": {k: upd_var.get(k) for k in ("measure", "decimals", "label")},
           "afterUndo": {k: after_undo.get(k) for k in ("measure", "decimals", "label")},
           "afterRedo": {k: after_redo.get(k) for k in ("measure", "decimals", "label")},
           "afterTwoUndo": {"userMissing": after_two_undo.get("userMissing"),
                            "valueLabels": after_two_undo.get("valueLabels"),
                            "measure": after_two_undo.get("measure")},
           "snapshotReopenEqual": norm_equal,
           "reopenAfterRedo": {"valueLabels": re_var.get("valueLabels"),
                               "userMissing": re_var.get("userMissing")},
           "rawDigestUnchanged": re_digest == base_digest})
    EXTRAS["i01"] = {"variable": {k: var.get(k) for k in
                                   ("variableId", "dictionaryId", "name", "dataType",
                                    "measure", "decimals", "width", "label",
                                    "valueLabels", "userMissing")},
                     "displayOff": [r["display"]["var-0001"] for r in dv0["rows"]],
                     "displayOn": disp1,
                     "digestUnchangedOnDisplayToggle": True,
                     "invalidDictionaryErrors": bad_reasons,
                     "snapshotReopenEqual": norm_equal}


# =========================================================================
# I02: filter / recode
# =========================================================================
def run_i02(schema):
    session, vid, _ = make_q04_session(session_id="stats-i02-filter")
    raw0 = session.raw_values_matrix()
    digest0 = session.raw_values_digest()
    f = session.apply_filter({"variableId": "var-0001", "operator": "ge",
                              "value": 3}, name="score>=3")
    dv = session.data_view()
    gf = session.get_filter()
    snap_after_filter = session.to_snapshot()
    invalids = [
        ("unknown-var", session.apply_filter({"variableId": "var-404",
                                              "operator": "eq", "value": 1}),
         "not_found", "variable_not_found"),
        ("bad-op", session.apply_filter({"variableId": "var-0001",
                                         "operator": "bogus", "value": 1}),
         "validation_failed", "invalid_filter_operator"),
        ("bad-value-type", session.apply_filter({"variableId": "var-0001",
                                                 "operator": "eq", "value": "x"}),
         "type_mismatch", "filter_value_type_mismatch"),
        ("null-value", session.apply_filter({"variableId": "var-0001",
                                             "operator": "eq", "value": None}),
         "type_mismatch", "filter_value_type_mismatch"),
        ("empty-and", session.apply_filter({"op": "and", "conditions": []}),
         "validation_failed", "invalid_filter_condition"),
        ("bad-op-value", session.apply_filter({"variableId": "var-0001",
                                               "operator": "is_missing",
                                               "value": 1}),
         "validation_failed", "invalid_filter_condition"),
    ]
    inv_ok = all(res.get("ok") is False and res["error"]["code"] == c
                 and res["error"]["reason"] == r
                 and vdef(schema, "ErrorResponse", res) == []
                 for _n, res, c, r in invalids)
    inv_reasons = {n: (res.get("error", {}).get("code"),
                       res.get("error", {}).get("reason"))
                   for n, res, _c, _r in invalids}
    snap_after_invalid = session.to_snapshot()
    cleared = session.clear_filter()
    dv_all = session.data_view()
    raw_after = session.raw_values_matrix()
    sys_missing = session.apply_filter({"variableId": "var-0001",
                                        "operator": "is_system_missing"})
    sys_ids = session.visible_row_ids()
    session.clear_filter()
    user_missing = session.apply_filter({"variableId": "var-0001",
                                         "operator": "is_user_missing"})
    user_ids = session.visible_row_ids()
    session.clear_filter()
    valid_filter = session.apply_filter({"variableId": "var-0001",
                                         "operator": "is_valid"})
    valid_ids = session.visible_row_ids()
    session.clear_filter()
    combo = session.apply_filter({
        "op": "or",
        "conditions": [
            {"variableId": "var-0001", "operator": "is_system_missing"},
            {"variableId": "var-0001", "operator": "in", "value": [1]},
        ]})
    combo_ids = session.visible_row_ids()
    cleared2 = session.clear_filter()
    check("I02_01_conditional_filter_hides_rows_without_deleting_and_clear_restores",
          f.get("ok") and f.get("rowCount") == 4 and f.get("visibleRowCount") == 1
          and f.get("hiddenRowIds") == ["row-0001", "row-0003", "row-0004"]
          and f.get("visibleRowIds") == ["row-0002"]
          and f.get("filter", {}).get("filterId") == "filter-0001"
          and dv.get("rowCount") == 4 and dv.get("visibleRowCount") == 1
          and [r["rowId"] for r in dv["rows"]] == ["row-0002"]
          and [r["values"]["var-0001"] for r in dv["rows"]] == [3]
          and gf.get("active") is True
          and gf.get("hiddenRowIds") == ["row-0001", "row-0003", "row-0004"]
          and session.raw_values_matrix() == raw0
          and session.raw_values_digest() == digest0
          and inv_ok and inv_reasons["bad-op"] == ("validation_failed",
                                                    "invalid_filter_operator")
          and snap_after_invalid == snap_after_filter
          and cleared.get("ok") and cleared.get("cleared") is True
          and cleared.get("visibleRowCount") == 4
          and cleared.get("hiddenRowIds") == []
          and dv_all.get("rowCount") == 4 and dv_all.get("visibleRowCount") == 4
          and [r["rowId"] for r in dv_all["rows"]] == [
              "row-0001", "row-0002", "row-0003", "row-0004"]
          and [r["values"]["var-0001"] for r in dv_all["rows"]] == [1, 3, None, 99]
          and raw_after == raw0 and session.raw_values_digest() == digest0
          and sys_missing.get("ok") and sys_ids == ["row-0003"]
          and user_missing.get("ok") and user_ids == ["row-0004"]
          and valid_filter.get("ok") and valid_ids == ["row-0001", "row-0002"]
          and combo.get("ok") and combo_ids == ["row-0001", "row-0003"]
          and cleared2.get("ok") and session.visible_row_ids() == [
              "row-0001", "row-0002", "row-0003", "row-0004"],
          {"filter": f.get("filter"), "visibleRowIds": f.get("visibleRowIds"),
           "invalidCases": inv_reasons,
           "specialSelections": {"system": sys_ids, "user": user_ids,
                                 "valid": valid_ids, "combo": combo_ids},
           "rawValuesDigest": session.raw_values_digest()})

    s, src_id, _ = make_q04_session(session_id="stats-i02-recode")
    src_before = s.get_variable(src_id).get("variable", {})
    src_values_before = [r["values"][src_id] for r in s.rows]
    filt = s.apply_filter({"variableId": src_id, "operator": "is_valid"})
    rec = s.recode_to_new_variable(
        src_id, "score_recoded",
        [{"from": 1, "to": 10},
         {"kind": "range", "min": 3, "max": 99, "to": 30}],
        else_rule="error", label="重编码分数")
    new_var = rec.get("variable", {})
    new_id = new_var.get("variableId")
    data = s.data_view(include_hidden=True)
    new_values = [r["values"].get(new_id) for r in data["rows"]]
    src_after = s.get_variable(src_id).get("variable", {})
    src_values_after = [r["values"][src_id] for r in data["rows"]]
    hist = s.recode_history()
    prov = new_var.get("provenance", {})
    reloaded = s.get_variable(new_id).get("variable", {})
    check("I02_02_recode_to_new_variable_preserves_source_provenance_and_mapping",
          filt.get("ok") and rec.get("ok") and new_id == "var-0002"
          and new_values == [10, 30, None, 30]
          and src_values_after == src_values_before == [1, 3, None, 99]
          and src_after == src_before
          and prov.get("kind") == "recode"
          and prov.get("sourceVariableId") == "var-0001"
          and prov.get("sourceVariableName") == "score"
          and prov.get("mapping") == [
              {"kind": "discrete", "from": 1, "to": 10},
              {"kind": "range", "min": 3, "max": 99, "minInclusive": True,
               "maxInclusive": True, "to": 30}]
          and prov.get("elseRule") == "error"
          and prov.get("affectedRows") == 4 and prov.get("matchedRows") == 3
          and prov.get("elseRows") == 0 and prov.get("systemMissingRows") == 1
          and prov.get("parametersDigest", "").startswith("sha256:")
          and rec.get("parametersDigest") == prov.get("parametersDigest")
          and rec.get("sourceVariableId") == "var-0001"
          and new_var.get("name") == "score_recoded"
          and new_var.get("label") == "重编码分数"
          and new_var.get("dictionaryId") == "dict-0001"
          and new_var.get("measure") == src_before.get("measure")
          and new_var.get("decimals") == src_before.get("decimals")
          and reloaded == new_var
          and hist.get("count") == 1
          and hist.get("history", [{}])[0].get("recodeId") == "recode-0001"
          and hist.get("history", [{}])[0].get("outputVariableId") == "var-0002"
          and hist.get("history", [{}])[0].get("parametersDigest") == prov.get("parametersDigest")
          and hist.get("history", [{}])[0].get("mapping") == prov.get("mapping"),
          {"newVariable": {k: new_var.get(k) for k in
                           ("variableId", "name", "label", "dataType", "measure",
                            "decimals", "provenance")},
           "newValues": new_values, "sourceValues": src_values_after,
           "history": hist.get("history"),
           "filterHiddenWhileRecoding": filt.get("hiddenRowIds")})

    s2, _sid2, _ = make_q04_session(session_id="stats-i02-invalid")
    snap_before = s2.to_snapshot()
    bad_recodes = [
        ("unknown-source", s2.recode_to_new_variable(
            "var-404", "x_new", [{"from": 1, "to": 2}], else_rule="copy"),
         "not_found", "variable_not_found"),
        ("dup-name", s2.recode_to_new_variable(
            "var-0001", "score", [{"from": 1, "to": 2}], else_rule="system_missing"),
         "validation_failed", "duplicate_variable_name"),
        ("overlap", s2.recode_to_new_variable(
            "var-0001", "x_new",
            [{"kind": "range", "min": 1, "max": 5, "to": 1},
             {"from": 3, "to": 2}], else_rule="system_missing"),
         "validation_failed", "overlapping_recode_rules"),
        ("dup-rule", s2.recode_to_new_variable(
            "var-0001", "x_new",
            [{"from": 1, "to": 10}, {"from": 1, "to": 20}], else_rule="system_missing"),
         "validation_failed", "duplicate_recode_rule"),
        ("bad-target-type", s2.recode_to_new_variable(
            "var-0001", "x_new", [{"from": 1, "to": "bad"}],
            else_rule="system_missing"),
         "type_mismatch", "recode_target_type_mismatch"),
        ("bad-else-type", s2.recode_to_new_variable(
            "var-0001", "x_new", [{"from": 1, "to": 10}],
            else_rule="not-a-keyword"),
         "type_mismatch", "recode_target_type_mismatch"),
        ("unmatched", s2.recode_to_new_variable(
            "var-0001", "x_new", [{"from": 1, "to": 10}], else_rule="error"),
         "validation_failed", "unmapped_recode_value"),
        ("copy-type", s2.recode_to_new_variable(
            "var-0001", "x_new", [{"from": 1, "to": "10"}],
            else_rule="copy", data_type="string"),
         "type_mismatch", "recode_copy_type_mismatch"),
        ("mapping-not-list", s2.recode_to_new_variable(
            "var-0001", "x_new", {"from": 1}, else_rule="system_missing"),
         "validation_failed", "invalid_recode_mapping"),
        ("bad-range", s2.recode_to_new_variable(
            "var-0001", "x_new",
            [{"kind": "range", "min": 9, "max": 1, "to": 1}],
            else_rule="system_missing"),
         "validation_failed", "invalid_recode_mapping"),
        ("bad-new-labels", s2.recode_to_new_variable(
            "var-0001", "x_new", [{"from": 1, "to": 10}],
            else_rule="system_missing",
            value_labels=[{"value": "x", "label": "bad"}]),
         "type_mismatch", "value_label_type_mismatch"),
    ]
    bad_valid = [vdef(schema, "ErrorResponse", res) == []
                 for _n, res, _c, _r in bad_recodes]
    bad_reasons = {n: (res.get("error", {}).get("code"),
                       res.get("error", {}).get("reason"))
                   for n, res, _c, _r in bad_recodes}
    bad_ok = all(bad_reasons[n] == (c, r) for n, _res, c, r in bad_recodes)
    snap_after = s2.to_snapshot()
    good = s2.recode_to_new_variable(
        "var-0001", "score_missing_else",
        [{"from": 1, "to": 10}], else_rule="system_missing")
    good2 = s2.recode_to_new_variable(
        "var-0001", "score_copy_else",
        [{"from": 1, "to": 10}, {"from": 3, "to": 30}], else_rule="copy")
    vals_good = [r["values"]["var-0002"] for r in s2.rows]
    vals_good2 = [r["values"]["var-0003"] for r in s2.rows]
    check("I02_03_invalid_recode_errors_and_no_partial_change",
          bad_ok and all(bad_valid) and snap_after == snap_before
          and good.get("ok") and good.get("variable", {}).get("variableId") == "var-0002"
          and vals_good == [10, None, None, None]
          and good2.get("ok") and good2.get("variable", {}).get("variableId") == "var-0003"
          and vals_good2 == [10, 30, None, 99]
          and s2.recode_history().get("count") == 2
          and [r["values"]["var-0001"] for r in s2.rows] == [1, 3, None, 99],
          {"invalid": bad_reasons,
           "schemaValid": bad_valid, "snapshotUnchanged": snap_after == snap_before,
           "nextValidIds": [good.get("variable", {}).get("variableId"),
                            good2.get("variable", {}).get("variableId")],
           "elseSystemMissingValues": vals_good, "elseCopyValues": vals_good2})

    s3, _id3, _ = make_q04_session(session_id="stats-i02-snap")
    flt = s3.apply_filter({"variableId": "var-0001", "operator": "eq",
                           "value": 1}, name="score=1")
    rc = s3.recode_to_new_variable(
        "var-0001", "score_group", [{"from": 1, "to": 10},
                                    {"from": 3, "to": 30}],
        else_rule="system_missing")
    nid = rc.get("variable", {}).get("variableId")
    digest_s3 = s3.raw_values_digest()
    snap = s3.to_snapshot()
    reopened = StatisticsSession.from_snapshot(copy.deepcopy(snap),
                                               stats_engine=StatisticsEngine(),
                                               session_id="stats-i02-reopen")
    norm_eq = norm_snapshot(reopened.to_snapshot()) == norm_snapshot(snap)
    re_visible = reopened.data_view()
    re_all = reopened.data_view(include_hidden=True)
    re_vals = [r["values"][nid] for r in re_all["rows"]]
    re_prov = reopened.get_variable(nid).get("variable", {}).get("provenance", {})
    desc = reopened.run_descriptive(nid)
    out_node = desc.get("node", {}) if desc.get("ok") else {}
    undo1 = reopened.undo()
    undo1_data = reopened.data_view(include_hidden=True)
    undo2 = reopened.undo()
    undo2_state = reopened.get_filter()
    redo1 = reopened.redo()
    redo1_state = reopened.get_filter()
    redo2 = reopened.redo()
    redo2_data = reopened.data_view(include_hidden=True)
    cleared = reopened.clear_filter()
    after_clear = reopened.data_view()
    undo_clear = reopened.undo()
    restored_filter = reopened.get_filter()
    check("I02_04_filter_recode_undo_redo_snapshot_reopen_and_continue",
          flt.get("ok") and rc.get("ok") and nid == "var-0002"
          and norm_eq and re_prov.get("sourceVariableId") == "var-0001"
          and [r["rowId"] for r in re_visible["rows"]] == ["row-0001"]
          and re_vals == [10, 30, None, None]
          and reopened.raw_values_digest() == digest_s3
          and desc.get("ok") and out_node.get("validN") == 1
          and close(out_node.get("mean"), 10.0)
          and out_node.get("parameters", {}).get("filterId") == "filter-0001"
          and out_node.get("parameters", {}).get("inputRowIds") == ["row-0001"]
          and undo1.get("ok") and undo1.get("filterActive") is True
          and undo1.get("variableCount") == 1
          and len(undo1_data["rows"]) == 4
          and all(nid not in r["values"] for r in undo1_data["rows"])
          and undo2.get("ok") and undo2.get("filterActive") is False
          and undo2_state.get("active") is False
          and redo1.get("ok") and redo1_state.get("active") is True
          and redo1_state.get("hiddenRowIds") == ["row-0002", "row-0003", "row-0004"]
          and redo2.get("ok") and redo2_data["rows"][0]["values"][nid] == 10
          and [r["values"][nid] for r in redo2_data["rows"]] == [10, 30, None, None]
          and cleared.get("ok") and cleared.get("cleared") is True
          and after_clear.get("visibleRowCount") == 4
          and [r["rowId"] for r in after_clear["rows"]] == [
              "row-0001", "row-0002", "row-0003", "row-0004"]
          and [r["values"]["var-0001"] for r in after_clear["rows"]]
          == [1, 3, None, 99]
          and undo_clear.get("ok") and restored_filter.get("active") is True,
          {"snapshotReopenEqual": norm_eq,
           "reopenedVisibleRows": [r["rowId"] for r in re_visible["rows"]],
           "reopenedRecodedValues": re_vals,
           "descriptiveOnFiltered": {"outputId": desc.get("outputId"),
                                     "validN": out_node.get("validN"),
                                     "mean": out_node.get("mean"),
                                     "inputRowIds": out_node.get("parameters", {}).get("inputRowIds")},
           "undoSteps": [undo1.get("undone"), undo2.get("undone")],
           "redoSteps": [redo1.get("redone"), redo2.get("redone")],
           "afterClearVisible": after_clear.get("visibleRowCount"),
           "undoClearFilterActive": restored_filter.get("active")})
    EXTRAS["i02"] = {
        "filter": {"first": f.get("filter"), "hiddenRowIds": f.get("hiddenRowIds"),
                   "visibleRowIds": f.get("visibleRowIds"),
                   "specialSelections": {"system": sys_ids, "user": user_ids,
                                         "valid": valid_ids, "combo": combo_ids},
                   "clearVisibleRows": [r["rowId"] for r in dv_all["rows"]],
                   "rawValuesAfterClear": [r["values"]["var-0001"]
                                           for r in dv_all["rows"]],
                   "invalidErrors": inv_reasons},
        "recode": {"newVariable": new_var, "newValues": new_values,
                   "sourceValues": src_values_after,
                   "history": hist.get("history")},
        "invalidRecodeErrors": bad_reasons,
        "snapshotReopen": {"equal": norm_eq, "visibleRows": [
            r["rowId"] for r in re_visible["rows"]],
            "recodedValues": re_vals, "filterActive": True},
    }


# =========================================================================
# Q04: fixed fixture completeness + output traceability
# =========================================================================
def run_q04(schema):
    session, vid, _ = make_q04_session(session_id="stats-q04")
    digest0 = session.raw_values_digest()
    desc1 = session.run_descriptive(vid)
    freq1 = session.run_frequency(vid)
    n1 = desc1.get("node", {})
    f1 = freq1.get("node", {})
    f1r = freq1.get("output", {}).get("result", {})
    bad_van = session.run_descriptive("var-999")
    no_engine_session = StatisticsSession(session_id="stats-no-engine")
    no_engine_session.add_variable("score", [1, 3, None, 99], decimals=0)
    no_engine = no_engine_session.run_frequency("var-0001")
    check("Q04_01_user_missing_99_gives_valid2_missing2_mean2_then_removing_rule_keeps_raw99",
          desc1.get("ok") and n1.get("validN") == 2 and n1.get("missingN") == 2
          and n1.get("userMissingN") == 1 and n1.get("systemMissingN") == 1
          and n1.get("totalN") == 4 and close(n1.get("mean"), 2.0)
          and close(n1.get("sum"), 4.0) and close(n1.get("median"), 2.0)
          and close(n1.get("min"), 1.0) and close(n1.get("max"), 3.0)
          and close(n1.get("variance"), 2.0)
          and close(n1.get("stdDev"), math.sqrt(2.0))
          and desc1.get("outputId") == "out-0001"
          and freq1.get("ok") and freq1.get("outputId") == "out-0002"
          and f1.get("validN") == 2 and f1.get("missingN") == 2
          and [(c["value"], c["count"], c["display"])
               for c in f1r.get("validCategories", [])]
          == [(1, 1, "1"), (3, 1, "3")]
          and [(c["value"], c["count"], c["display"], c["missingKind"])
               for c in f1r.get("missingCategories", [])]
          == [(99, 1, "99", "user")]
          and f1r.get("systemMissingCount") == 1
          and vdef(schema, "ErrorResponse", bad_van) == []
          and bad_van.get("error", {}).get("reason") == "variable_not_found"
          and vdef(schema, "ErrorResponse", no_engine) == []
          and no_engine.get("error", {}).get("code") == "unsupported_capability"
          and no_engine.get("error", {}).get("reason") == "stats_engine_not_injected",
          {"withUserMissing99": {
              "outputId": desc1.get("outputId"), "validN": n1.get("validN"),
              "missingN": n1.get("missingN"), "userMissingN": n1.get("userMissingN"),
              "systemMissingN": n1.get("systemMissingN"), "totalN": n1.get("totalN"),
              "mean": n1.get("mean"), "sum": n1.get("sum"), "min": n1.get("min"),
              "max": n1.get("max"), "median": n1.get("median"),
              "variance": n1.get("variance"), "stdDev": n1.get("stdDev")},
           "frequencyWithUserMissing99": {
               "validCategories": f1r.get("validCategories"),
               "missingCategories": f1r.get("missingCategories"),
               "systemMissingCount": f1r.get("systemMissingCount")},
           "badVariableError": bad_van.get("error", {}).get("reason"),
           "noEngineError": no_engine.get("error", {}).get("reason")})

    changed = session.set_user_missing(vid, [])
    dv = session.data_view()
    raw_after = [r["values"][vid] for r in dv["rows"]]
    desc2 = session.run_descriptive(vid)
    freq2 = session.run_frequency(vid)
    n2 = desc2.get("node", {})
    f2r = freq2.get("output", {}).get("result", {})
    check("Q04_02_remove_99_missing_rule_raw99_kept_valid3_missing1_mean_34_333_frequency",
          changed.get("ok") and raw_after == [1, 3, None, 99]
          and session.raw_values_digest() == digest0
          and [r["display"][vid] for r in dv["rows"]] == ["1", "3", ".", "99"]
          and desc2.get("ok") and desc2.get("outputId") == "out-0003"
          and n2.get("validN") == 3 and n2.get("missingN") == 1
          and n2.get("userMissingN") == 0 and n2.get("systemMissingN") == 1
          and n2.get("totalN") == 4 and close(n2.get("mean"), 103.0 / 3.0, 1e-9)
          and close(n2.get("sum"), 103.0) and close(n2.get("min"), 1.0)
          and close(n2.get("max"), 99.0) and close(n2.get("median"), 3.0)
          and freq2.get("ok") and freq2.get("outputId") == "out-0004"
          and f2r.get("validN") == 3 and f2r.get("missingN") == 1
          and [(c["value"], c["count"])
               for c in f2r.get("validCategories", [])] == [(1, 1), (3, 1), (99, 1)]
          and f2r.get("missingCategories") == []
          and f2r.get("systemMissingCount") == 1,
          {"afterRemovingRule": {"rawValues": raw_after,
                                 "rawDigestUnchanged": session.raw_values_digest() == digest0,
                                 "display": [r["display"][vid] for r in dv["rows"]],
                                 "validN": n2.get("validN"), "missingN": n2.get("missingN"),
                                 "mean": n2.get("mean"), "sum": n2.get("sum"),
                                 "median": n2.get("median")},
           "frequencyAfterRemovingRule": {
               "validCategories": f2r.get("validCategories"),
               "missingCategories": f2r.get("missingCategories"),
               "systemMissingCount": f2r.get("systemMissingCount")}})

    tree = session.output_tree()
    listing = session.list_outputs()
    out1 = session.get_output("out-0001")
    out2 = session.get_output("out-0002")
    loc1 = session.locate_output("out-0001")
    loc2 = session.locate_output("out-0002")
    by_var = session.outputs_for_variable(vid)
    bad_out = session.locate_output("out-404")
    lab_on = session.set_value_label_display(True)
    flab = session.run_frequency(vid)
    flab_res = flab.get("output", {}).get("result", {})
    digest_after_label = session.raw_values_digest()
    lab_off = session.set_value_label_display(False)
    fcode = session.run_frequency(vid)
    fcode_res = fcode.get("output", {}).get("result", {})
    children = tree.get("root", {}).get("children", [])
    check("Q04_03_output_tree_nodes_trace_variable_params_and_label_display_keeps_raw",
          tree.get("ok") and tree.get("schema") == "statistics.output-tree.v1"
          and tree.get("root", {}).get("nodeId") == "output-root"
          and len(children) == 4
          and [c["outputId"] for c in children] == [
              "out-0001", "out-0002", "out-0003", "out-0004"]
          and all(c.get("variableId") == "var-0001" and "parameters" in c
                  and "validN" in c and "missingN" in c for c in children)
          and all(c.get("dictionaryId") == "dict-0001" for c in children)
          and children[0].get("mean") == 2.0 and children[0].get("validN") == 2
          and children[0].get("missingN") == 2
          and children[0].get("parameters", {}).get("missingRules") == [
              {"kind": "discrete", "values": [99]}]
          and close(children[2].get("mean"), 103.0 / 3.0, 1e-9)
          and children[2].get("parameters", {}).get("missingRules") == []
          and children[1].get("validCategoryCount") == 2
          and children[1].get("missingCategoryCount") == 1
          and children[3].get("validCategoryCount") == 3
          and children[3].get("missingCategoryCount") == 0
          and out1.get("ok") and out1.get("output", {}).get("node") == children[0]
          and out1.get("output", {}).get("result", {}).get("engine") == {
              "name": WORKER_NAME, "version": WORKER_VERSION}
          and out2.get("ok") and out2.get("output", {}).get("result", {}).get("schema")
          == FREQUENCY_SCHEMA
          and listing.get("count") == 4
          and [o["outputId"] for o in listing.get("outputs", [])] == [
              "out-0001", "out-0002", "out-0003", "out-0004"]
          and loc1.get("ok") and loc1.get("outputId") == "out-0001"
          and loc1.get("variableId") == "var-0001"
          and loc1.get("variableName") == "score"
          and loc1.get("dictionaryId") == "dict-0001"
          and loc1.get("mean") == 2.0 and loc1.get("validN") == 2
          and loc1.get("missingN") == 2
          and loc1.get("engine") == {"name": WORKER_NAME, "version": WORKER_VERSION}
          and loc1.get("runId", "").startswith("stats-run-")
          and loc1.get("inputDigest", "").startswith("sha256:")
          and loc1.get("parameters", {}).get("missingRules") == [
              {"kind": "discrete", "values": [99]}]
          and loc1.get("parameters", {}).get("inputRowIds") == [
              "row-0001", "row-0002", "row-0003", "row-0004"]
          and loc1.get("variable", {}).get("userMissing") == []
          and loc1.get("node") == children[0]
          and loc2.get("kind") == "frequency"
          and loc2.get("parameters", {}).get("labelDisplay") is False
          and by_var.get("ok") and by_var.get("outputIds") == [
              "out-0001", "out-0002", "out-0003", "out-0004"]
          and vdef(schema, "ErrorResponse", bad_out) == []
          and bad_out.get("error", {}).get("reason") == "output_not_found"
          and lab_on.get("ok") and flab.get("ok")
          and flab.get("outputId") == "out-0005"
          and [(c["value"], c["label"], c["display"])
               for c in flab_res.get("validCategories", [])]
          == [(1, "低", "低"), (3, "高", "高"), (99, "用户缺失", "用户缺失")]
          and flab_res.get("missingCategories") == []
          and digest_after_label == digest0 and lab_off.get("ok")
          and fcode.get("ok") and fcode.get("outputId") == "out-0006"
          and [(c["value"], c["display"])
               for c in fcode_res.get("validCategories", [])]
          == [(1, "1"), (3, "3"), (99, "99")]
          and session.raw_values_digest() == digest0
          and [r["values"][vid] for r in session.data_view()["rows"]] == [1, 3, None, 99],
          {"treeRoot": tree.get("root", {}).get("nodeId"),
           "childIds": [c["outputId"] for c in children],
           "out1Node": children[0],
           "locateOut1": {k: loc1.get(k) for k in
                          ("outputId", "variableId", "variableName", "dictionaryId",
                           "parameters", "engine", "runId", "inputDigest", "validN",
                           "missingN", "mean")},
           "labeledFrequency": flab_res.get("validCategories"),
           "codeFrequency": [{"value": c["value"], "display": c["display"]}
                             for c in fcode_res.get("validCategories", [])],
           "rawDigestUnchanged": session.raw_values_digest() == digest0})

    s, id4, _ = make_q04_session(session_id="stats-q04-snap")
    o1 = s.run_descriptive(id4)
    s.set_user_missing(id4, [])
    o2 = s.run_descriptive(id4)
    u = s.undo()
    o3 = s.run_descriptive(id4)
    r = s.redo()
    snap = s.to_snapshot()
    reopened = StatisticsSession.from_snapshot(copy.deepcopy(snap),
                                               stats_engine=StatisticsEngine(),
                                               session_id="stats-q04-reopen")
    norm_eq = norm_snapshot(reopened.to_snapshot()) == norm_snapshot(snap)
    re_outputs = reopened.list_outputs()
    re_means = [o.get("mean") for o in re_outputs.get("outputs", [])]
    re_o4 = reopened.run_descriptive(id4)
    re_raw = [rw["values"][id4] for rw in reopened.data_view()["rows"]]
    re_undo = reopened.undo()
    re_missing_after_undo = reopened.get_variable(id4).get("variable", {}).get("userMissing")
    re_snap = reopened.to_snapshot()
    list200 = StatisticsSession.from_snapshot(copy.deepcopy(re_snap),
                                              stats_engine=StatisticsEngine(),
                                              session_id="stats-q04-reopen-2")
    norm_eq2 = norm_snapshot(list200.to_snapshot()) == norm_snapshot(re_snap)
    check("Q04_04_missing_rule_undo_redo_snapshot_reopen_outputs_preserved",
          o1.get("ok") and o2.get("ok") and o3.get("ok") and u.get("ok") and r.get("ok")
          and o1.get("node", {}).get("mean") == 2.0
          and close(o2.get("node", {}).get("mean"), 103.0 / 3.0, 1e-9)
          and o3.get("node", {}).get("mean") == 2.0
          and norm_eq and re_outputs.get("count") == 3
          and len(re_means) == 3 and close(re_means[0], 2.0)
          and close(re_means[1], 103.0 / 3.0, 1e-9)
          and close(re_means[2], 2.0)
          and re_o4.get("ok") and re_o4.get("outputId") == "out-0004"
          and close(re_o4.get("node", {}).get("mean"), 103.0 / 3.0, 1e-9)
          and re_raw == [1, 3, None, 99]
          and re_undo.get("ok") and re_missing_after_undo == [
              {"kind": "discrete", "values": [99]}]
          and norm_eq2 and list200.list_outputs().get("count") == 4
          and re_undo.get("rawValuesDigest") == list200.raw_values_digest(),
          {"descriptiveMeans": [o1.get("node", {}).get("mean"),
                                o2.get("node", {}).get("mean"),
                                o3.get("node", {}).get("mean")],
           "reopenedOutputCount": re_outputs.get("count"),
           "reopenedOutputMeans": re_means,
           "reopenedNewOutputMean": re_o4.get("node", {}).get("mean"),
           "reopenedRawValues": re_raw,
           "snapshotReopenEqual": norm_eq,
           "undoAfterReopenRestoresMissing": re_missing_after_undo,
           "secondReopenEqual": norm_eq2})
    EXTRAS["q04"] = {
        "fixture": load_fixture(),
        "withUserMissing99": {"descriptiveNode": children[0],
                              "frequencyResult": f1r},
        "afterRemovingRule": {"rawValues": [1, 3, None, 99],
                              "descriptiveNode": children[2],
                              "frequencyResult": f2r},
        "outputTree": tree,
        "locateOut1": {k: loc1.get(k) for k in
                       ("outputId", "variableId", "variableName", "dictionaryId",
                        "parameters", "engine", "runId", "inputDigest", "validN",
                        "missingN", "mean", "userMissingN", "systemMissingN")},
        "labelDisplay": {"on": flab_res.get("validCategories"),
                         "off": fcode_res.get("validCategories")},
        "snapshotReopenEqual": norm_eq,
        "reopenedOutputMeans": re_means,
        "reopenedNewOutputMean": re_o4.get("node", {}).get("mean"),
        "undoAfterReopenRestoresMissing": re_missing_after_undo,
    }


# =========================================================================
# C: capabilities / external unverified
# =========================================================================
def run_capabilities(schema):
    diff = capability_diff()
    probe = copy.deepcopy(diff)
    probe["capabilities"][0]["status"] = "MUTATED"
    probe["summary"]["supported"] = 99
    got = capability_diff()
    supported_ids = [c["id"] for c in diff["capabilities"] if c["status"] == "supported"]
    limited_ids = [c["id"] for c in diff["capabilities"]
                   if c["status"] == "limited_degradation"]
    unsupported_ids = [c["id"] for c in diff["capabilities"]
                       if c["status"] == "unsupported"]
    unverified_ids = [c["id"] for c in diff["capabilities"]
                      if c["status"] == "unverified_external"]
    check("C01_capability_diff_counts_boundaries_and_deep_copy_isolation",
          diff["profile"]["profileId"] == PROFILE_ID
          and diff["profile"]["referenceKind"] == "internal-reference-profile"
          and "not installed/downloaded/launched" in diff["profile"]["desktopSoftware"]
          and diff["summary"] == {"supported": 3, "limited_degradation": 1,
                                  "unsupported": 5, "unverified_external": 1}
          and diff["total"] == 10 == len(CAPABILITIES)
          and supported_ids == ["I01_variable_dictionary",
                                "I02_data_preparation_filter_recode",
                                "I03_frequency_descriptive_output"]
          and limited_ids == ["stats_basic_subset_and_missing_rules"]
          and unsupported_ids == ["I04_crosstabs", "I05_regression_models",
                                  "I06_syntax_replay", "I07_complex_designs",
                                  "I08_sav_zsav_output_exchange"]
          and unverified_ids == [
              "spss_desktop_native_files_output_viewer_external"]
          and all(item.get("note") and "publicApi" in item for item in diff["capabilities"])
          and diff["unsupportedCodes"].get("I04_crosstabs") == "unsupported_capability"
          and diff["unsupportedCodes"].get(
              "spss_desktop_native_files_output_viewer_external")
          == "unverified_external"
          and got["summary"] == {"supported": 3, "limited_degradation": 1,
                                 "unsupported": 5, "unverified_external": 1}
          and got["capabilities"][0]["status"] == "supported",
          {"profile": diff["profile"], "summary": diff["summary"],
           "supported": supported_ids, "limited": limited_ids,
           "unsupported": unsupported_ids, "unverified": unverified_ids,
           "deepCopyIsolated": got["summary"] == diff["summary"]})
    ext = unverified_external_report()
    check("C02_external_unverified_spss_no_launch_and_native_files_not_verified",
          ext.get("verified") is False and ext.get("profileId") == PROFILE_ID
          and "no IBM SPSS Statistics/SPSS desktop or GUI launch" in ext.get("policy", "")
          and "no download/install" in ext.get("policy", "")
          and "no user SPSS data/syntax/output/config read or write"
          in ext.get("policy", "")
          and "not installed/downloaded/launched" in ext.get("softwareStatement", "")
          and ext.get("nativeFormats") == [".sav", ".zsav", ".spv"]
          and all(v is False for v in ext.get("features", {}).values())
          and set(ext.get("features", {}).keys()) == {
              "desktopReopen", "nativeSavRoundTrip", "nativeZsavRoundTrip",
              "spvOutputViewer", "crosstabsTests", "regressionModels",
              "syntaxReplay", "complexDesigns", "outputExport"}
          and "SPSS" in ext.get("requiredForVerification", "")
          and "did not launch" in ext.get("noLaunchStatement", ""),
          {"report": copy.deepcopy(ext)})
    EXTRAS["capabilities"] = {"capabilityDiff": diff,
                              "externalReport": copy.deepcopy(ext)}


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
    run_worker(schema)
    run_i01(schema)
    run_i02(schema)
    run_q04(schema)
    run_capabilities(schema)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MOD-I", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "headless SPSS-style statistics workspace: I01 variable dictionary/value labels/user missing, I02 view filter + recode to new variable, I03 frequency/descriptive output + Q04; injected workers.statistics; no GUI/SPSS/native SAV/ZSAV/SPV",
        "results": RESULTS,
    }
    (out_dir / "02-statistics-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scenario_map = {
        "03-i01-variable-dictionary.json": {
            "task": "MOD-I",
            "scenario": "I01 variable dictionary metadata, value labels display-only toggle, user missing rules, invalid dictionary errors and snapshot reopen",
            "result": EXTRAS.get("i01", {}),
        },
        "04-i02-data-preparation.json": {
            "task": "MOD-I",
            "scenario": "I02 conditional view filter (hide not delete, clear restores), recode to new variable with provenance, invalid recodes and snapshot reopen",
            "result": EXTRAS.get("i02", {}),
        },
        "05-i03-q04-output.json": {
            "task": "MOD-I",
            "scenario": "I03/Q04 fixed fixture [1,3,null,99]: 99 user missing -> valid 2 missing 2 mean 2; removing rule keeps raw 99 -> valid 3 missing 1 mean 103/3; output tree traceability and label display",
            "result": EXTRAS.get("q04", {}),
        },
        "06-capabilities.json": {
            "task": "MOD-I",
            "scenario": "spss-style capability diff and missing/value-label semantics",
            "result": EXTRAS.get("capabilities", {}).get("capabilityDiff", {}),
        },
        "07-external-unverified.json": {
            "task": "MOD-I",
            "scenario": "IBM SPSS Statistics desktop/native SAV/ZSAV/SPV external unverified report",
            "result": EXTRAS.get("capabilities", {}).get("externalReport", {}),
        },
    }
    for name, obj in scenario_map.items():
        (out_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print("SUMMARY MOD-I pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
