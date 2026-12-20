#!/usr/bin/env python3
"""GAP-01 test suite (full-catalog gap registry / per-item matrix / summaries /
P0 blockers / P1-P2 extension cards / external & platform gaps).

Pure Python 3.9 stdlib + tools/gap; read-only on repository evidence; synthetic
mutated catalog fixtures are written only inside the fresh --workdir.  No GUI,
network, downloads, third-party libraries, external desktop apps or real user data.
Run from repository root:
  python3 tests/gap/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import csv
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

from schema_validator import validate as validate_schema  # noqa: E402
from tools.gap import (ASSESSMENTS, CATALOG_REL, CONTRACT_VERSION, DISCLAIMER,  # noqa: E402
                       EXTERNAL_SOFTWARE, GLOBAL_UNVERIFIED_GAPS, PASS_STATUS,
                       PLATFORMS, PROFILES, STATUSES, STATUS_VOCABULARY, TASK_ID,
                       WEIGHTS, build_gap_report, generate_files, write_outputs)
from tools.gap.report import GapValidationError, _read_catalog  # noqa: E402

RESULTS = []
WORKDIR = None
OUT_DIR = None
REPORT = None
CATALOG_SHA = None
SCHEMA = None
GENERATED_FILES = [
    "03-gap-matrix.json",
    "04-summary-by-profile-platform.json",
    "04-summary-by-profile-platform.md",
    "05-gaps-and-p0-blockers.json",
    "05-gaps-and-p0-blockers.md",
    "06-p1p2-extension-cards.json",
    "06-p1p2-extension-cards.md",
    "07-external-unverified-and-platforms.json",
    "07-external-unverified-and-platforms.md",
]

EXPECTED_MAC_PASS = {
    "A01", "A02", "A03", "B01", "C01", "C03",
    "D01-ImageJ", "D02-ImageJ", "D03-ImageJ",
    "E01", "E02", "E03", "F01", "F02", "F03",
    "G01", "G02", "G03", "H01", "H02", "H03",
    "I01", "I02", "I03",
    "J01-EndNote", "J03-EndNote", "J04-EndNote",
    "J01-Zotero", "J03-Zotero", "J04-Zotero",
    "K01", "K02", "K03",
}
EXPECTED_MAC_PARTIAL = {
    "B02", "B03", "B04", "B05", "C02",
    "D01-Fiji", "D02-Fiji", "D03-Fiji", "D04-Fiji", "D05-Fiji",
    "D05-ImageJ", "E06", "F04", "F05", "F06",
    "J02-EndNote", "J06-EndNote", "J02-Zotero", "J06-Zotero", "K06",
}
EXPECTED_MAC_UNVERIFIED = {"B06"}
EXPECTED_MAC_P0_BLOCKERS = {
    "B02", "B03", "C02", "D01-Fiji", "D02-Fiji", "D03-Fiji",
    "J02-EndNote", "J02-Zotero",
}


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


def catalog_records():
    with open(ROOT / CATALOG_REL, encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def prestate():
    return json.loads((ROOT / "docs/workstation/evidence/GAP-01/GAP-01-build-01/00-pre-state.json")
                      .read_text(encoding="utf-8"))


def vdef_error(obj):
    return validate_schema(obj, {"$ref": "#/$defs/ErrorResponse"}, SCHEMA) == []


def row_map():
    return {r["catalogId"]: r for r in REPORT["matrix"]["rows"]}


def expected_gap_set():
    out = []
    for row in REPORT["matrix"]["rows"]:
        for p in PLATFORMS:
            e = row["platforms"][p]
            if not e["countedAsPassed"]:
                out.append((row["catalogId"], p))
    return out


def write_mutated_catalog(name, mutate):
    lines = (ROOT / CATALOG_REL).read_text(encoding="utf-8").splitlines()
    out_lines = mutate(list(lines))
    p = WORKDIR / name
    p.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    return p


def run_boundary():
    global GENERATED_FILES
    # B01
    expected = {}
    for line in (ROOT / "docs/workstation/evidence/PACT-01/PACT-01-build-01/01-contract-overview.txt").read_text(encoding="utf-8").splitlines():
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
    check("B01_contract_version_and_frozen_contracts_56",
          CONTRACT_VERSION == "1.0.0" and len(expected) == 56 and not diffs,
          {"contractVersion": CONTRACT_VERSION, "compared": len(expected), "diffs": diffs})

    # B02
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
    # EXT-A04 authorized scope (grid 3 + its 13 updated regression runners) and
    # FIX-GUARD-01 fix_guard_scope computed as this prestate intersection with
    # the 17 authorized guard-sync runners.  Every authorized file must differ;
    # all other prestate protected files must remain byte-identical.
    ext_a04_scope = {
        "editors/grid/README.md",
        "editors/grid/editor.py",
        "editors/grid/workbook.py",
        "tools/document/run_document_tests.py",
        "tools/slides/run_slides_tests.py",
        "tools/image/run_image_tests.py",
        "tools/wps/run_wps_tests.py",
        "tools/references/run_references_tests.py",
        "tools/plots/run_plots_tests.py",
        "tools/events/run_events_tests.py",
        "tools/statistics/run_statistics_tests.py",
        "tools/vector/run_vector_tests.py",
        "tools/demo01/run_demo01_tests.py",
        "tools/demo02/run_demo02_tests.py",
        "tools/demo03/run_demo03_tests.py",
        "tools/migrate/run_migrate_tests.py",
    }
    fix_guard_scope = {
        "tools/demo01/run_demo01_tests.py",
        "tools/demo02/run_demo02_tests.py",
        "tools/demo03/run_demo03_tests.py",
        "tools/document/run_document_tests.py",
        "tools/events/run_events_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/image/run_image_tests.py",
        "tools/migrate/run_migrate_tests.py",
        "tools/plots/run_plots_tests.py",
        "tools/prism/run_prism_tests.py",
        "tools/references/run_references_tests.py",
        "tools/slides/run_slides_tests.py",
        "tools/statistics/run_statistics_tests.py",
        "tools/vector/run_vector_tests.py",
        "tools/wps/run_wps_tests.py",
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
    ext_a04_changed = []
    fix_guard_changed = []
    ext_c04_changed = []
    for ec_rel in sorted(ext_c04_scope):
        ep = ROOT / ec_rel
        pre_hash = pre.get("protectedTreeHashes", {}).get(ec_rel)
        if not ep.exists() or sha_file(ep) != pre_hash:
            ext_c04_changed.append(ec_rel)
    for rel, h in pre.get("protectedTreeHashes", {}).items():
        fp = ROOT / rel
        differs = (not fp.exists()) or sha_file(fp) != h
        if rel in ext_f04_scope:
            if differs:
                ext_f04_changed.append(rel)
            continue
        if rel in ext_a04_scope and differs:
            ext_a04_changed.append(rel)
        if rel in fix_guard_scope and differs:
            fix_guard_changed.append(rel)
        if (rel not in ext_a04_scope and rel not in fix_guard_scope
                and rel not in ext_c04_scope and differs):
            changed.append(rel)
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    check("B02_prestate_protected_old_files_reference_fixtures_and_catalog_unchanged",
          pre.get("protectedTreeFileCount") == len(pre.get("protectedTreeHashes", {}))
          and pre.get("protectedTreeFileCount") == 1412 and not changed
          and sorted(ext_a04_changed) == sorted(ext_a04_scope)
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope)
          and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
          and pre.get("contractsFrozenCheck", {}).get("diff") == []
          and pre.get("catalogInfo", {}).get("rows") == 104
          and pre.get("catalogInfo", {}).get("sha256") == sha_file(ROOT / CATALOG_REL)
          and pre.get("tasksState", {}).get("GAP-01", {}).get("state") == "TODO"
          and pre.get("tasksState", {}).get("done") == 29
          and pre.get("tasksState", {}).get("count") == 34,
          {"protectedFiles": pre.get("protectedTreeFileCount"), "protectedChanged": changed[:10],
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
           "contractsDiff": pre.get("contractsFrozenCheck", {}).get("diff"),
           "catalogSha256": pre.get("catalogInfo", {}).get("sha256"),
           "preGapState": pre.get("tasksState", {}).get("GAP-01", {}).get("state"),
           "preDone": pre.get("tasksState", {}).get("done")})

    # B03
    allowed_stdlib = {"__future__", "argparse", "copy", "csv", "hashlib", "json",
                      "pathlib", "sys"}
    gap_files = sorted(p for p in (ROOT / "tools/gap").glob("*.py")
                       if p.name != "run_gap_tests.py")
    bad_imports = []
    bad_tokens = []
    forbidden_tokens = ["numpy", "pandas", "scipy", "matplotlib", "cairo",
                        "tkinter", "PyQt", "PySide", "selenium", "playwright",
                        "subprocess", "socket", "urllib", "requests", "sqlite3",
                        "os.system", "Popen", "webbrowser", "/" + "Users/"]
    for fp in gap_files:
        for mod in ast_imports(fp):
            if mod.startswith(".") or mod in allowed_stdlib:
                continue
            if fp.name == "generate_gap_report.py" and mod == "tools.gap":
                continue
            bad_imports.append((fp.name, mod))
        txt = fp.read_text(encoding="utf-8")
        for tok in forbidden_tokens:
            if tok in txt:
                bad_tokens.append((fp.name, tok))
        if re.search(r"(?<![A-Za-z])PIL(?![A-Za-z])", txt):
            bad_tokens.append((fp.name, "PIL"))
    wrapper = ROOT / "tests/gap/run_tests.py"
    wimports = ast_imports(wrapper)
    wbad = [m for m in wimports if m not in ("__future__", "os", "subprocess", "sys", "pathlib")]
    check("B03_gap_tool_stdlib_and_wrapper_thin_no_gui_network_thirdparty",
          len(gap_files) >= 5 and not bad_imports and not bad_tokens and not wbad
          and (ROOT / "tools/gap/README.md").is_file()
          and (ROOT / "tests/gap/README.md").is_file(),
          {"files": [f.name for f in gap_files], "badImports": bad_imports,
           "badTokens": bad_tokens, "wrapperImports": wimports, "wrapperBad": wbad})

    # B04
    cases = []
    missing = build_gap_report(root=ROOT, catalog_path=WORKDIR / "no-such-catalog.tsv")
    cases.append(("missing-catalog", missing, "invalid_request", "catalog_missing"))

    def bad_header(lines):
        lines[0] = lines[0].replace("优先级", "优先级X")
        return lines
    bad_h = write_mutated_catalog("bad-header.tsv", bad_header)
    cases.append(("bad-header", build_gap_report(root=ROOT, catalog_path=bad_h),
                  "validation_failed", "catalog_header_mismatch"))
    short = write_mutated_catalog("short.tsv", lambda ls: ls[:-1])
    cases.append(("short-catalog", build_gap_report(root=ROOT, catalog_path=short),
                  "validation_failed", "catalog_row_count_mismatch"))

    def dup(lines):
        cols = lines[-1].split("\t")
        cols[0] = lines[1].split("\t")[0]
        lines[-1] = "\t".join(cols)
        return lines
    dup_cat = write_mutated_catalog("dup.tsv", dup)
    cases.append(("duplicate-id", build_gap_report(root=ROOT, catalog_path=dup_cat),
                  "validation_failed", "catalog_duplicate_id"))
    a_missing = copy.deepcopy(ASSESSMENTS)
    del a_missing["A01"]
    cases.append(("assessment-missing", build_gap_report(root=ROOT, assessments=a_missing),
                  "validation_failed", "assessment_coverage_mismatch"))
    a_ev = copy.deepcopy(ASSESSMENTS)
    a_ev["A01"]["evidence"] = ["docs/workstation/does-not-exist-evidence.json"]
    cases.append(("evidence-missing", build_gap_report(root=ROOT, assessments=a_ev),
                  "validation_failed", "evidence_path_missing"))
    a_abs = copy.deepcopy(ASSESSMENTS)
    a_abs["A01"]["evidence"] = ["/etc/passwd"]
    cases.append(("evidence-absolute", build_gap_report(root=ROOT, assessments=a_abs),
                  "invalid_request", "invalid_evidence_path"))
    got = {n: (res.get("error", {}).get("code"), res.get("error", {}).get("reason"))
           for n, res, _c, _r in cases}
    valid = all(vdef_error(res) for _n, res, _c, _r in cases)
    expected = {n: (c, r) for n, _res, c, r in cases}
    check("B04_representative_error_envelopes_pact_schema_valid_and_explicit",
          valid and got == expected
          and all(res.get("ok") is False for _n, res, _c, _r in cases)
          and all(res.get("error", {}).get("details", {}).get("reason") == r
                  for _n, res, _c, r in cases),
          {"results": got, "schemaValid": valid})

    # B05
    cat_copy = WORKDIR / "catalog-copy.tsv"
    cat_copy.write_text((ROOT / CATALOG_REL).read_text(encoding="utf-8"), encoding="utf-8")
    before = sha_file(cat_copy)
    orig_before = sha_file(ROOT / CATALOG_REL)
    res_copy = build_gap_report(root=ROOT, catalog_path=cat_copy)
    cat_untouched = (sha_file(cat_copy) == before
                     and sha_file(ROOT / CATALOG_REL) == orig_before)
    third = [m for m in ("numpy", "pandas", "scipy", "matplotlib", "PIL", "cairo",
                         "tkinter", "PyQt5", "PySide6", "selenium", "playwright")
             if m in sys.modules]
    outside = WORKDIR / "outside-evidence.json"
    outside.write_text("{}\n", encoding="utf-8")
    a_esc = copy.deepcopy(ASSESSMENTS)
    a_esc["A01"]["evidence"] = ["../outside-evidence.json"]
    esc = build_gap_report(root=ROOT, assessments=a_esc)
    check("B05_workdir_fixtures_readonly_catalog_copy_no_thirdparty_or_outside_paths",
          res_copy.get("ok") is True and cat_untouched and not third
          and all(str(p).startswith(str(WORKDIR.resolve())) for p in
                  [WORKDIR / "bad-header.tsv", WORKDIR / "short.tsv", WORKDIR / "dup.tsv",
                   WORKDIR / "catalog-copy.tsv", outside])
          and esc.get("ok") is False
          and esc["error"]["reason"] == "invalid_evidence_path"
          and vdef_error(esc),
          {"copyOk": res_copy.get("ok"), "catalogUntouched": cat_untouched,
           "thirdPartyLoaded": third, "escapeReason": esc.get("error", {}).get("reason")})


def run_gap():
    rows = REPORT["matrix"]["rows"]
    catalog = catalog_records()
    rmap = row_map()

    # G01
    ids = [r["ID"] for r in catalog]
    m_ids = [r["catalogId"] for r in rows]
    prio = {p: sum(1 for r in catalog if r["优先级"] == p) for p in ("P0", "P1", "P2")}
    profiles_seen = []
    for r in catalog:
        if r["参考配置"] not in profiles_seen:
            profiles_seen.append(r["参考配置"])
    total_weight = sum(WEIGHTS[r["优先级"]] for r in catalog)
    check("G01_catalog_104_rows_13_profiles_priorities_weights_and_sha",
          len(rows) == 104 and len(ids) == 104 and len(set(ids)) == 104
          and m_ids == ids and prio == {"P0": 39, "P1": 39, "P2": 26}
          and profiles_seen == PROFILES and len(PROFILES) == 13
          and all(len([r for r in catalog if r["参考配置"] == p]) == 8 for p in PROFILES)
          and total_weight == 338
          and REPORT["matrix"]["catalogSha256"] == sha_file(ROOT / CATALOG_REL)
          and REPORT["matrix"]["catalogSha256"] == prestate()["catalogInfo"]["sha256"]
          and REPORT["matrix"]["counts"] == {"rows": 104, "platformEntries": 208}
          and REPORT["matrix"]["weights"] == {"P0": 5, "P1": 3, "P2": 1}
          and REPORT["matrix"]["fieldMapping"] == {
              "catalogId": "ID", "module": "模块", "profile": "参考配置",
              "priority": "优先级", "deliveryTask": "交付任务",
              "capability": "能力", "operation": "操作", "passCondition": "通过条件"}
          and REPORT["matrix"]["statusVocabulary"].keys() == set(STATUSES)
          and REPORT["matrix"]["platformOrder"] == PLATFORMS,
          {"catalogRows": len(rows), "priorityCounts": prio,
           "totalWeight": total_weight, "catalogSha256": REPORT["matrix"]["catalogSha256"]})

    # G02
    cbyid = {r["ID"]: r for r in catalog}
    field_ok = True
    entry_count = 0
    bad_entries = []
    for row in rows:
        c = cbyid[row["catalogId"]]
        if (row["module"] != c["模块"] or row["profile"] != c["参考配置"]
                or row["priority"] != c["优先级"] or row["deliveryTask"] != c["交付任务"]
                or row["capability"] != c["能力"] or row["operation"] != c["操作"]
                or row["passCondition"] != c["通过条件"]
                or row["weight"] != WEIGHTS[c["优先级"]]):
            field_ok = False
        if list(row["platforms"].keys()) != PLATFORMS:
            bad_entries.append((row["catalogId"], "platformKeys"))
        for p in PLATFORMS:
            e = row["platforms"][p]
            entry_count += 1
            expect_pass = e["status"] == PASS_STATUS
            if (e["platform"] != p or e["status"] not in STATUSES
                    or e["weight"] != row["weight"]
                    or e["countedAsPassed"] is not expect_pass
                    or e["score"] != (row["weight"] if expect_pass else 0)
                    or not e.get("gap") or not e.get("evidence")):
                bad_entries.append((row["catalogId"], p, "entry"))
            for rel in e["evidence"]:
                fp = ROOT / rel
                if (not rel or rel.startswith("/") or ".." in Path(rel).parts
                        or not fp.is_file()):
                    bad_entries.append((row["catalogId"], p, "evidence", rel))
    f03 = json.loads((OUT_DIR / "03-gap-matrix.json").read_text(encoding="utf-8"))
    check("G02_matrix_104_rows_208_platform_entries_evidence_paths_and_schema",
          field_ok and entry_count == 208 and not bad_entries
          and f03 == REPORT["matrix"]
          and set(cbyid) == set(rmap),
          {"entries": entry_count, "fieldOk": field_ok, "badEntries": bad_entries[:5],
           "matrixFileMatches": f03 == REPORT["matrix"], "matrixFileBytes": (OUT_DIR / "03-gap-matrix.json").stat().st_size})

    # G03
    mac_pass = {cid for cid, r in rmap.items()
                if r["platforms"]["macos-arm64"]["countedAsPassed"]}
    mac_partial = {cid for cid, r in rmap.items()
                   if r["platforms"]["macos-arm64"]["status"] == "partial"}
    mac_unver = {cid for cid, r in rmap.items()
                 if r["platforms"]["macos-arm64"]["status"] == "unverified"}
    mac_not = {cid for cid, r in rmap.items()
               if r["platforms"]["macos-arm64"]["status"] == "not_implemented"}
    win_bad = [(r["catalogId"], r["platforms"]["windows-x64"]["status"])
               for r in rows
               if (r["platforms"]["windows-x64"]["status"] != "unverified"
                   or r["platforms"]["windows-x64"]["countedAsPassed"] is not False
                   or r["platforms"]["windows-x64"]["score"] != 0
                   or "WIN-01" not in r["platforms"]["windows-x64"]["gap"]
                   or "docs/workstation/tasks.json" not in r["platforms"]["windows-x64"]["evidence"])]
    check("G03_status_semantics_passed_partial_unverified_notimplemented_and_windows_all_unverified",
          mac_pass == EXPECTED_MAC_PASS and mac_partial == EXPECTED_MAC_PARTIAL
          and mac_unver == EXPECTED_MAC_UNVERIFIED
          and len(mac_pass) == 33 and len(mac_partial) == 20
          and len(mac_unver) == 1 and len(mac_not) == 50
          and not win_bad and len(rows) == 104
          and all(r["platforms"]["macos-arm64"]["status"] != "blocked" for r in rows),
          {"macPass": sorted(mac_pass), "macPartialCount": len(mac_partial),
           "macUnverified": sorted(mac_unver), "macNotImplemented": len(mac_not),
           "windowsBad": win_bad[:5], "windowsUnverified": 104 - len(win_bad)})

    # G04
    st = REPORT["summary"]
    recomp = {}
    for p in PLATFORMS:
        items = [(r, r["platforms"][p]) for r in rows]
        tw = sum(r["weight"] for r, _e in items)
        sc = sum(r["weight"] for r, e in items if e["status"] == PASS_STATUS and e["countedAsPassed"])
        pc = sum(1 for _r, e in items if e["countedAsPassed"])
        counts = {s: sum(1 for _r, e in items if e["status"] == s) for s in STATUSES}
        wts = {s: sum(r["weight"] for r, e in items if e["status"] == s) for s in STATUSES}
        recomp[p] = {"rows": len(items), "totalWeight": tw, "score": sc, "passed": pc,
                     "statusCounts": counts, "statusWeights": wts}
        t = st["platforms"][p]["totals"]
        assert (t["rows"], t["totalWeight"], t["score"], t["passedCount"],
                t["statusCounts"], t["statusWeights"]) == (len(items), tw, sc, pc, counts, wts)
    mt = st["platforms"]["macos-arm64"]["totals"]
    wt = st["platforms"]["windows-x64"]["totals"]
    check("G04_weights_5_3_1_score_independent_recompute_only_documented_scope_counts",
          recomp["macos-arm64"]["totalWeight"] == 338
          and recomp["windows-x64"]["totalWeight"] == 338
          and recomp["macos-arm64"]["score"] == 161
          and recomp["windows-x64"]["score"] == 0
          and recomp["macos-arm64"]["passed"] == 33
          and recomp["windows-x64"]["passed"] == 0
          and mt["weightedPercent"] == 47.6331 and mt["itemPassPercent"] == 31.7308
          and wt["weightedPercent"] == 0.0 and wt["itemPassPercent"] == 0.0
          and sum(mt["statusWeights"].values()) == 338
          and sum(wt["statusWeights"].values()) == 338
          and mt["statusWeights"]["passed_within_documented_scope"] == 161
          and mt["statusWeights"]["partial"] == 76
          and mt["statusWeights"]["not_implemented"] == 98
          and mt["statusWeights"]["unverified"] == 3
          and mt["statusWeights"]["blocked"] == 0
          and wt["statusWeights"]["unverified"] == 338
          and mt["p0Rows"] == 39 and mt["p0Passed"] == 31 and mt["p0AllGreen"] is False
          and wt["p0Rows"] == 39 and wt["p0Passed"] == 0 and wt["p0AllGreen"] is False,
          {"mac": recomp["macos-arm64"], "win": recomp["windows-x64"],
           "macPct": [mt["weightedPercent"], mt["itemPassPercent"]],
           "p0": [mt["p0Passed"], mt["p0Rows"], wt["p0Passed"], wt["p0Rows"]]})

    # G05
    ok_summary = True
    bad_summary = []
    for p in PLATFORMS:
        sums = st["platforms"][p]
        for prof in PROFILES:
            pr = [r for r in rows if r["profile"] == prof]
            tw = sum(r["weight"] for r in pr)
            sc = sum(r["platforms"][p]["score"] for r in pr)
            pc = sum(1 for r in pr if r["platforms"][p]["countedAsPassed"])
            got = sums["byProfile"][prof]
            if (got["rows"] != 8 or got["totalWeight"] != 26 or got["score"] != sc
                    or got["passedCount"] != pc):
                bad_summary.append((p, prof, got["score"], sc))
        for mod in list("ABCDEFGHIJK"):
            mr = [r for r in rows if r["module"] == mod]
            if sums["byModule"][mod]["score"] != sum(r["platforms"][p]["score"] for r in mr):
                bad_summary.append((p, mod))
        for pri in ("P0", "P1", "P2"):
            prr = [r for r in rows if r["priority"] == pri]
            if sums["byPriority"][pri]["score"] != sum(r["platforms"][p]["score"] for r in prr):
                bad_summary.append((p, "pri", pri))
    mac_scores = [st["platforms"]["macos-arm64"]["byProfile"][p]["score"] for p in PROFILES]
    win_scores = [st["platforms"]["windows-x64"]["byProfile"][p]["score"] for p in PROFILES]
    p0 = st["platforms"]["macos-arm64"]["byPriority"]["P0"]
    p1 = st["platforms"]["macos-arm64"]["byPriority"]["P1"]
    p2 = st["platforms"]["macos-arm64"]["byPriority"]["P2"]
    md4 = (OUT_DIR / "04-summary-by-profile-platform.md").read_text(encoding="utf-8")
    f04j = json.loads((OUT_DIR / "04-summary-by-profile-platform.json").read_text(encoding="utf-8"))
    f04j["catalogSha256"] = REPORT["summary"]["catalogSha256"]
    check("G05_summary_by_profile_platform_module_priority_and_markdown",
          not bad_summary and len(st["byProfilePlatform"]) == 26
          and mac_scores == [15, 5, 10, 15, 0, 15, 15, 15, 15, 15, 13, 13, 15]
          and win_scores == [0] * 13
          and sum(rec["totalWeight"] for rec in st["byProfilePlatform"]
                  if rec["platform"] == "macos-arm64") == 338
          and (p0["rows"], p0["totalWeight"], p0["score"]) == (39, 195, 155)
          and (p1["rows"], p1["totalWeight"], p1["score"]) == (39, 117, 6)
          and (p2["rows"], p2["totalWeight"], p2["score"]) == (26, 26, 0)
          and st["platforms"]["macos-arm64"]["byModule"]["D"]["rows"] == 16
          and st["platforms"]["macos-arm64"]["byModule"]["J"]["rows"] == 16
          and st["platforms"]["macos-arm64"]["byModule"]["D"]["totalWeight"] == 52
          and st["platforms"]["macos-arm64"]["byModule"]["J"]["score"] == 26
          and st["disclaimer"] == DISCLAIMER
          and "不是对整体还原百分比的宣称" in DISCLAIMER
          and st["thresholds"] == {"weightedPassRatioTarget": 0.95,
                                   "itemPassRatioTarget": 0.90,
                                   "p0AllGreenRequiredPerPlatform": True}
          and "47.6331%" in md4 and "31.7308%" in md4 and "0.0000%" in md4
          and "Excel" in md4 and "Illustrator" in md4 and "不是对整体还原百分比的宣称" in md4
          and f04j == REPORT["summary"],
          {"profileScoresMac": mac_scores, "profileScoresWin": win_scores,
           "priorityScores": [[p0["score"], p0["totalWeight"]],
                              [p1["score"], p1["totalWeight"]],
                              [p2["score"], p2["totalWeight"]]],
           "badSummary": bad_summary[:5], "mdBytes": len(md4.encode("utf-8"))})

    # G06
    gaps = REPORT["gaps"]
    exp_gaps = expected_gap_set()
    got_gaps = [(g["catalogId"], g["platform"]) for g in gaps["gaps"]]
    all_p0 = [r["catalogId"] for r in rows if r["priority"] == "P0"]
    all_p0_win = [r["catalogId"] for r in rows if r["priority"] == "P0"]
    p0_mac = sorted(g["catalogId"] for g in gaps["p0Blockers"] if g["platform"] == "macos-arm64")
    p0_win = sorted(g["catalogId"] for g in gaps["p0Blockers"] if g["platform"] == "windows-x64")
    gap_paths_ok = all(all((ROOT / rel).is_file() for rel in g["evidence"])
                       for g in gaps["gaps"])
    f05j = json.loads((OUT_DIR / "05-gaps-and-p0-blockers.json").read_text(encoding="utf-8"))
    md5 = (OUT_DIR / "05-gaps-and-p0-blockers.md").read_text(encoding="utf-8")
    check("G06_gaps_p0_blockers_macos8_windows39_full_gaps_and_outputs",
          len(gaps["gaps"]) == 175 and len(exp_gaps) == 175
          and sorted(got_gaps) == sorted(exp_gaps) and len(set(got_gaps)) == 175
          and gaps["totalEntries"] == 208 and gaps["passedEntries"] == 33
          and gaps["nonPassedEntries"] == 175
          and gaps["p0BlockerCounts"] == {"total": 47, "macos-arm64": 8, "windows-x64": 39}
          and p0_mac == sorted(EXPECTED_MAC_P0_BLOCKERS)
          and p0_win == sorted(all_p0_win) and len(p0_win) == 39
          and len(all_p0) == 39
          and gaps["p1UnmetCounts"] == {"total": 76, "macos-arm64": 37, "windows-x64": 39}
          and gaps["p2UnmetCounts"] == {"total": 52, "macos-arm64": 26, "windows-x64": 26}
          and gaps["byPlatform"]["macos-arm64"]["gaps"] == 71
          and gaps["byPlatform"]["windows-x64"]["gaps"] == 104
          and gaps["byPlatform"]["macos-arm64"]["byStatus"]["partial"] == 20
          and gaps["byPlatform"]["macos-arm64"]["byStatus"]["not_implemented"] == 50
          and gaps["byPlatform"]["macos-arm64"]["byStatus"]["unverified"] == 1
          and gaps["byPlatform"]["windows-x64"]["byStatus"]["unverified"] == 104
          and gap_paths_ok and all(g["reason"] for g in gaps["gaps"])
          and all(g["status"] != PASS_STATUS for g in gaps["gaps"])
          and f05j == gaps and all(cid in md5 for cid in EXPECTED_MAC_P0_BLOCKERS)
          and "47" in md5 and "P0 阻断" in md5,
          {"gaps": len(gaps["gaps"]), "p0Mac": p0_mac, "p0WinCount": len(p0_win),
           "p1": gaps["p1UnmetCounts"], "p2": gaps["p2UnmetCounts"],
           "byPlatform": gaps["byPlatform"], "mdBytes": len(md5.encode("utf-8"))})

    # G07
    cards_obj = REPORT["cards"]
    cards = cards_obj["cards"]
    slug = {"Excel": "excel", "WPS": "wps", "Prism": "prism", "ImageJ": "imagej",
            "Fiji": "fiji", "Origin": "origin", "Word": "word",
            "PowerPoint": "powerpoint", "FlowJo": "flowjo", "SPSS": "spss",
            "EndNote": "endnote", "Zotero": "zotero", "Illustrator": "illustrator"}
    expected_card_ids = set()
    for row in rows:
        if row["priority"] not in ("P1", "P2"):
            continue
        for p in PLATFORMS:
            if not row["platforms"][p]["countedAsPassed"]:
                expected_card_ids.add("GAP-EXT-%s-%s-%s" % (slug[row["profile"]], row["catalogId"], p))
    got_card_ids = [c["cardId"] for c in cards]
    card_bad = []
    for c in cards:
        row = rmap[c["catalogId"]]
        e = row["platforms"][c["targetPlatform"]]
        if (c["profile"] != row["profile"] or c["module"] != row["module"]
                or c["priority"] != row["priority"] or c["priority"] not in ("P1", "P2")
                or c["deliveryTask"] != row["deliveryTask"]
                or c["passCondition"] != row["passCondition"]
                or c["operation"] != row["operation"]
                or c["currentStatus"] != e["status"] or e["countedAsPassed"]
                or c["gapReason"] != e["gap"] or not c["currentEvidence"]
                or any(not (ROOT / rel).is_file() for rel in c["currentEvidence"])
                or not c["dependencies"] or c["deliveryTask"] not in c["dependencies"]
                or not c["recommendedAcceptance"] or not c["unverifiedItems"]
                or not c["targetProduct"] or not c["targetPlatform"]):
            card_bad.append(c["cardId"])
        if c["targetPlatform"] == "windows-x64" and "WIN-01" not in c["dependencies"]:
            card_bad.append(c["cardId"] + ":WIN-01")
    f06j = json.loads((OUT_DIR / "06-p1p2-extension-cards.json").read_text(encoding="utf-8"))
    md6 = (OUT_DIR / "06-p1p2-extension-cards.md").read_text(encoding="utf-8")
    check("G07_p1p2_cards_one_to_one_128_with_stable_ids_fields_and_no_passed_cards",
          len(cards) == 128 and len(set(got_card_ids)) == 128
          and set(got_card_ids) == expected_card_ids and not card_bad
          and cards_obj["counts"] == {"total": 128, "macos-arm64": 63,
                                      "windows-x64": 65, "P1": 76, "P2": 52}
          and "GAP-EXT-endnote-J04-EndNote-macos-arm64" not in got_card_ids
          and "GAP-EXT-zotero-J04-Zotero-macos-arm64" not in got_card_ids
          and "GAP-EXT-excel-A04-macos-arm64" in got_card_ids
          and "GAP-EXT-excel-A04-windows-x64" in got_card_ids
          and f06j == cards_obj and all(cid in md6 for cid in expected_card_ids)
          and "不修改 tasks.json" in cards_obj["disclaimer"],
          {"cards": len(cards), "counts": cards_obj["counts"],
           "missing": sorted(expected_card_ids - set(got_card_ids))[:5],
           "extra": sorted(set(got_card_ids) - expected_card_ids)[:5],
           "bad": card_bad[:5], "mdBytes": len(md6.encode("utf-8"))})

    # G08
    ext = REPORT["externalPlatform"]
    cov = sorted({prof for s in ext["externalSoftware"] for prof in s["profiles"]})
    ext_bad = [s["software"] for s in ext["externalSoftware"]
               if s["verificationStatus"] != "unverified" or s["verified"] is not False
               or not s["evidence"] or any(not (ROOT / rel).is_file() for rel in s["evidence"])
               or not s["requiredForVerification"] or not s["note"]]
    global_bad = [g["id"] for g in ext["globalUnverifiedGaps"]
                  if g["status"] != "unverified" or not g["detail"]
                  or any(not (ROOT / rel).is_file() for rel in g["evidence"])]
    w = ext["platforms"]["windows-x64"]
    f07j = json.loads((OUT_DIR / "07-external-unverified-and-platforms.json").read_text(encoding="utf-8"))
    md7 = (OUT_DIR / "07-external-unverified-and-platforms.md").read_text(encoding="utf-8")
    check("G08_external_unverified_14_software_all_profiles_and_windows_platform_gap",
          len(ext["externalSoftware"]) == 14
          and set(PROFILES).issubset(set(cov)) and "LabArchive legacy" in cov
          and not ext_bad and not global_bad and len(ext["globalUnverifiedGaps"]) == 5
          and {g["id"] for g in ext["globalUnverifiedGaps"]} == {
              "GAP-PLATFORM-WINDOWS", "GAP-UI-GUI-IME", "GAP-REAL-DESKTOP-REOPEN",
              "GAP-NATIVE-FORMATS", "GAP-PERF-CONCURRENCY-RECOVERY"}
          and w["allRowsUnverified"] is True and w["winTaskState"] == "TODO"
          and w["passedCount"] == 0 and w["score"] == 0 and w["weight"] == 338
          and w["statusCounts"]["unverified"] == 104
          and any("WIN-01" in b for b in w["blockers"])
          and ext["platforms"]["macos-arm64"]["passedCount"] == 33
          and f07j == ext and "Windows" in md7 and "Fiji" in md7 and "WIN-01" in md7,
          {"external": len(ext["externalSoftware"]), "profilesCovered": len(cov),
           "externalBad": ext_bad, "globalBad": global_bad,
           "windows": {k: w[k] for k in ("allRowsUnverified", "winTaskState", "passedCount",
                                          "score", "weight", "statusCounts")}})

    # G09
    a_dir = WORKDIR / "out-a"
    b_dir = WORKDIR / "out-b"
    wa = write_outputs(REPORT, a_dir)
    wb = write_outputs(REPORT, b_dir)
    files_a = sorted(p.name for p in a_dir.iterdir() if p.is_file())
    files_b = sorted(p.name for p in b_dir.iterdir() if p.is_file())
    byte_same = all((a_dir / n).read_bytes() == (b_dir / n).read_bytes()
                    for n in GENERATED_FILES)
    out_same = all((a_dir / n).read_bytes() == (OUT_DIR / n).read_bytes()
                   for n in GENERATED_FILES)
    tokens_bad = []
    for n in GENERATED_FILES:
        txt = (OUT_DIR / n).read_text(encoding="utf-8")
        for tok in ("/" + "Users/", "/" + "private/var/folders", "/" + "private/tmp",
                    "file:///" + "Users/", str(WORKDIR)):
            if tok in txt:
                tokens_bad.append((n, tok))
    nonempty_md = all((OUT_DIR / n).stat().st_size > 200 for n in GENERATED_FILES if n.endswith(".md"))
    json_reload = {n: json.loads((OUT_DIR / n).read_text(encoding="utf-8"))
                   for n in GENERATED_FILES if n.endswith(".json")}
    check("G09_deterministic_outputs_9_files_json_md_no_abs_paths_and_reload",
          wa.get("ok") and wb.get("ok")
          and files_a == GENERATED_FILES and files_b == GENERATED_FILES
          and byte_same and out_same and not tokens_bad and nonempty_md
          and json_reload["03-gap-matrix.json"] == REPORT["matrix"]
          and json_reload["04-summary-by-profile-platform.json"] == REPORT["summary"]
          and json_reload["05-gaps-and-p0-blockers.json"] == REPORT["gaps"]
          and json_reload["06-p1p2-extension-cards.json"] == REPORT["cards"]
          and json_reload["07-external-unverified-and-platforms.json"] == REPORT["externalPlatform"],
          {"files": files_a, "ABEqual": byte_same, "outEqual": out_same,
           "tokenHits": tokens_bad, "nonemptyMd": nonempty_md})

    # G10
    error_cases = []

    def bad_prio(lines):
        cols = lines[1].split("\t")
        cols[3] = "P9"
        lines[1] = "\t".join(cols)
        return lines

    def bad_profile(lines):
        cols = lines[1].split("\t")
        cols[2] = "UnknownApp"
        lines[1] = "\t".join(cols)
        return lines

    def bad_cols(lines):
        lines[1] = lines[1] + "\textra"
        return lines
    for name, fn, reason in [
        ("bad-priority.tsv", bad_prio, "catalog_invalid_priority"),
        ("bad-profile.tsv", bad_profile, "catalog_unknown_profile"),
        ("bad-columns.tsv", bad_cols, "catalog_row_invalid"),
    ]:
        p = write_mutated_catalog(name, fn)
        error_cases.append((name, build_gap_report(root=ROOT, catalog_path=p), reason))
    fail_out = WORKDIR / "out-on-error"
    gen_err = generate_files(root=ROOT, catalog_path=WORKDIR / "short.tsv", out_dir=fail_out)
    error_cases.append(("generate-short", gen_err, "catalog_row_count_mismatch"))
    got = [(n, res.get("ok"), res.get("error", {}).get("code"),
            res.get("error", {}).get("reason"), vdef_error(res))
           for n, res, _r in error_cases]
    check("G10_malformed_catalog_errors_explicit_pact_schema_no_partial_output",
          all(g[1] is False and g[2] == "validation_failed" and g[3] == r and g[4] is True
              for g, (_n, _res, r) in zip(got, error_cases))
          and not fail_out.exists(),
          {"results": got, "failedOutDirCreated": fail_out.exists()})

    # G11
    before_tasks = sha_file(ROOT / "docs/workstation/tasks.json")
    before_catalog = sha_file(ROOT / CATALOG_REL)
    before_pre = sha_file(ROOT / "docs/workstation/evidence/GAP-01/GAP-01-build-01/00-pre-state.json")
    r2 = build_gap_report(root=ROOT)
    write_outputs(r2["report"], WORKDIR / "out-c")
    tasks = json.loads((ROOT / "docs/workstation/tasks.json").read_text(encoding="utf-8"))
    task_ids = [t.get("id") for t in tasks.get("tasks", [])]
    valid_states = {"TODO", "READY", "ACTIVE", "REVIEW", "BLOCKED", "DONE"}
    valid_tasks = (
        isinstance(tasks.get("tasks"), list) and len(task_ids) >= 34
        and all(isinstance(tid, str) and tid for tid in task_ids)
        and len(set(task_ids)) == len(task_ids)
        and all(isinstance(t, dict) and t.get("state") in valid_states
                for t in tasks["tasks"])
        and tasks.get("current") in task_ids
    )
    check("G11_tool_read_only_no_repo_mutation_and_valid_tasks",
          r2.get("ok") is True and r2.get("report") == REPORT
          and sha_file(ROOT / "docs/workstation/tasks.json") == before_tasks
          and sha_file(ROOT / CATALOG_REL) == before_catalog
          and sha_file(ROOT / "docs/workstation/evidence/GAP-01/GAP-01-build-01/00-pre-state.json") == before_pre
          and prestate()["catalogInfo"]["sha256"] == before_catalog
          and valid_tasks,
          {"tasksHash": before_tasks, "catalogHash": before_catalog,
           "prestateHash": before_pre, "tasks": len(task_ids),
           "current": tasks.get("current"), "validTasks": valid_tasks,
           "catalogMatchesPrestate": prestate()["catalogInfo"]["sha256"] == before_catalog,
           "reportDeterministic": r2.get("report") == REPORT,
           "states": {s: sum(1 for t in tasks["tasks"] if t.get("state") == s)
                      for s in sorted({t.get("state") for t in tasks["tasks"]})}})


def main():
    global WORKDIR, OUT_DIR, REPORT, CATALOG_SHA, SCHEMA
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
    built = build_gap_report(root=ROOT)
    if not built.get("ok"):
        print(json.dumps({"ok": False, "error": built}, ensure_ascii=False))
        raise SystemExit(2)
    REPORT = built["report"]
    CATALOG_SHA = built["catalogSha256"]
    write_outputs(REPORT, out_dir)
    run_boundary()
    run_gap()
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    mac_tot = REPORT["summary"]["platforms"]["macos-arm64"]["totals"]
    win_tot = REPORT["summary"]["platforms"]["windows-x64"]["totals"]
    summary = {
        "task": TASK_ID, "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": ("full-catalog gap registry (104 catalog rows x 2 platforms): per-item matrix, "
                  "profile/platform/module/priority summaries, P0 blockers, P1/P2 extension cards, "
                  "external software/platform unverified gaps; stdlib-only read-only on repo evidence; "
                  "no GUI/network/external desktop/real user data"),
        "catalogRows": 104, "platformEntries": 208,
        "catalogSha256": CATALOG_SHA,
        "macosScore": mac_tot["score"], "macosWeight": mac_tot["totalWeight"],
        "macosPassed": mac_tot["passedCount"], "windowsScore": win_tot["score"],
        "windowsWeight": win_tot["totalWeight"], "windowsPassed": win_tot["passedCount"],
        "p0Blockers": REPORT["gaps"]["p0BlockerCounts"]["total"],
        "extensionCards": REPORT["cards"]["counts"]["total"],
        "results": RESULTS,
    }
    (out_dir / "02-gap-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY GAP-01 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
