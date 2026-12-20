#!/usr/bin/env python3
"""LINK-01 tests: pure-memory three-node graph, four paste modes, T02 delayed/out-of-order
results & event replay, T03 cycle/invalidated/external-change/rebind (stdlib only, no GUI).

Run from repository root:
  python3 tests/links/run_tests.py --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import platform
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from core.links import CONTRACT_VERSION, EventReplayer, LinkEngine  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if len(text) > 800:
        text = text[:800] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:320]) if detail else ""))
    return bool(ok)


def load_schema():
    return json.loads((ROOT / "contracts" / "schemas" / "pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sel_sheet_range(rng="B2:B4", sheet="Raw"):
    return {"kind": "sheet.range", "sheet": sheet, "range": rng}


def sel_cell(cell="B4", sheet="Raw"):
    return {"kind": "sheet.cell", "sheet": sheet, "cell": cell}


def sel_analysis(field="pValue", run="run-s1-001"):
    return {"kind": "analysis.field", "runId": run, "field": field}


def sel_doc(paragraph="p-12"):
    return {"kind": "document.text", "paragraphId": paragraph}


# =========================================================================
# L: boundary checks
# =========================================================================
def run_boundary(schema):
    check("L01_contract_version", CONTRACT_VERSION == "1.0.0", CONTRACT_VERSION)
    allowed = {"__future__", "copy", "dataclasses", "typing", "hashlib", "json"}
    forbidden = {"core", "shell", "hosts", "tkinter", "PyQt5", "PyQt6", "PySide6", "AppKit",
                 "WebKit", "objc", "subprocess", "socket", "urllib", "http", "requests",
                 "openpyxl", "docx", "pptx", "univer", "os", "pathlib", "tempfile", "shutil"}
    bad = []
    for fp in sorted((ROOT / "core" / "links").glob("*.py")):
        tree = ast.parse(fp.read_text(encoding="utf-8"), filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top in forbidden or top not in allowed:
                        bad.append((fp.name, a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0:
                    top = (node.module or "").split(".")[0]
                    if top in forbidden or top not in allowed:
                        bad.append((fp.name, node.module))
    check("L02_core_links_pure_memory_stdlib_only", not bad, bad)
    tokens = ["tkinter", "PyQt", "PySide", "AppKit", "NSApplication", "NSWindow", "WKWebView",
              "osascript", "subprocess", "webbrowser", "QApplication"]
    hits = []
    for fp in sorted((ROOT / "core" / "links").glob("*.py")):
        txt = fp.read_text(encoding="utf-8")
        for t in tokens:
            if t in txt:
                hits.append((str(fp.relative_to(ROOT)), t))
    check("L03_no_gui_launch_tokens", not hits, hits)
    # frozen contracts + untouched core/project, shell, hosts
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
    check("L04_frozen_contracts_unchanged", not diffs and len(expected) == 56,
          {"compared": len(expected), "diffs": diffs})
    pre = json.loads((ROOT / "docs/workstation/evidence/LINK-01/LINK-01-build-01/00-pre-state.json").read_text(encoding="utf-8"))
    changed_existing = []
    for rel, h in pre.get("coreProjectShellHostsHashes", {}).items():
        p = ROOT / rel
        if not p.exists() or sha_file(p) != h:
            changed_existing.append(rel)
    check("L05_core_project_shell_hosts_untouched", not changed_existing,
          {"compared": len(pre.get("coreProjectShellHostsHashes", {})), "diffs": changed_existing})
    return {"contractsCompared": len(expected)}


# =========================================================================
# G: three-node graph single modification + frozen basics
# =========================================================================
def run_three_node(schema):
    eng = LinkEngine("link-three-node")
    check("G01_add_three_nodes_and_unrelated",
          eng.add_node("source", {"B4": 3, "B": [1, 2, 3], "C": [4, 5, 6]}, kind="source",
                       asset_id="asset:G1:main", selector=sel_sheet_range()).get("ok")
          and eng.add_node("analysis", {"pValue": 0.021311641128756387, "df": 4}, kind="analysis",
                           asset_id="asset:G1:main", selector=sel_analysis()).get("ok")
          and eng.add_node("field", {"text": "P = 0.02131164113"}, kind="field",
                           asset_id="asset:report:main", selector=sel_doc()).get("ok")
          and eng.add_node("other", {"unrelated": True}, kind="source",
                           asset_id="asset:other:main", selector=sel_sheet_range("A1:A2", "Other")).get("ok"))
    l1 = eng.add_link("source", "analysis", mode="reference")
    l2 = eng.add_link("analysis", "field", mode="reference")
    link_errs = []
    for res in (l1, l2):
        if res.get("ok"):
            link_errs.extend(vdef(schema, "Link", res["link"]))
    order = eng.graph.topological_order()
    check("G02_links_valid_and_topo_order",
          l1.get("ok") and l2.get("ok") and not link_errs
          and order.index("source") < order.index("analysis") < order.index("field"),
          {"links": [l1.get("linkId"), l2.get("linkId")], "order": order})

    # single source modification -> only reachable derived nodes stale, in topo order
    res = eng.write("source", {"B4": 6, "B": [1, 2, 6], "C": [4, 5, 6]}, expected_version=1)
    ev_errs = vdef(schema, "Event", res.get("event", {}))
    check("G03_single_modification_marks_only_downstream_stale",
          res.get("ok") and res.get("version") == 2
          and res.get("affected") == ["analysis", "field"]
          and eng.graph.nodes["analysis"].stale is True
          and eng.graph.nodes["field"].stale is True
          and eng.graph.nodes["other"].stale is False
          and eng.graph.nodes["other"].version == 1
          and eng.graph.nodes["source"].stale is False
          and not ev_errs and res["event"]["type"] == "DatasetChanged",
          {"affected": res.get("affected"), "eventErrors": ev_errs})

    # display-only edit on dynamic reference target allowed; direct value write refused
    disp_ver_before = eng.graph.nodes["field"].version
    d = eng.set_display("field", "precision", 3)
    w = eng.write("field", {"text": "hack"})
    w_errs = vdef(schema, "ErrorResponse", w)
    check("G04_reference_display_only_and_read_only_value",
          d.get("ok") and eng.graph.nodes["field"].value == {"text": "P = 0.02131164113"}
          and eng.graph.nodes["field"].version == disp_ver_before
          and eng.graph.nodes["field"].display.get("precision") == 3
          and w.get("ok") is False and w["error"]["code"] == "read_only"
          and w["error"]["reason"] == "reference_read_only" and not w_errs
          and eng.graph.nodes["source"].display == {},
          {"writeCode": w.get("error", {}).get("code"), "reason": w.get("error", {}).get("reason")})

    # recompute analysis with latest source version; field remains stale until recomputed
    job_a = eng.begin_recompute("analysis", params={"test": "ttest", "twoSided": True})
    r_a = eng.submit_result(job_a["runId"], {"pValue": 0.2878641347266906, "df": 4})
    r_a_errs = vdef(schema, "RunResult", r_a)
    check("G05_recompute_analysis_version_binding",
          job_a.get("ok") and job_a["inputVersions"] == {"source": "v2"}
          and r_a.get("ok") and r_a.get("status") == "succeeded"
          and r_a.get("applied") is True and r_a.get("historyOnly") is False
          and eng.graph.nodes["analysis"].value["pValue"] == 0.2878641347266906
          and eng.graph.nodes["analysis"].version == 2
          and eng.graph.nodes["analysis"].stale is False
          and eng.graph.nodes["field"].stale is True
          and eng.graph.nodes["source"].value["B4"] == 6
          and not r_a_errs,
          {"inputVersions": job_a.get("inputVersions"), "status": r_a.get("status")})
    job_f = eng.begin_recompute("field")
    r_f = eng.submit_result(job_f["runId"], {"text": "P = 0.28786413473"})
    check("G06_recompute_field_full_input_vector_and_display_preserved",
          job_f["inputVersions"] == {"analysis": "v2", "source": "v2"}
          and r_f.get("status") == "succeeded" and r_f.get("applied") is True
          and eng.graph.nodes["field"].value == {"text": "P = 0.28786413473"}
          and eng.graph.nodes["field"].version == 2
          and eng.graph.nodes["field"].stale is False
          and eng.graph.nodes["field"].display.get("precision") == 3
          and eng.graph.nodes["other"].version == 1
          and not vdef(schema, "RunResult", r_f),
          {"fieldInputs": job_f.get("inputVersions"), "fieldVersion": eng.graph.nodes["field"].version})

    # frozen snapshot of derived node: fixed value, refuses write/recompute, explicit upgrade audited
    fr = eng.paste("analysis", "frozen", new_id="frozen_analysis")
    ferrs = vdef(schema, "Link", fr.get("link", {}))
    frozen_initial = copy.deepcopy(eng.graph.nodes["frozen_analysis"].value)
    frozen_initial_version = eng.graph.nodes["frozen_analysis"].version
    eng.write("source", {"B4": 3, "B": [1, 2, 3], "C": [4, 5, 6]})
    # recompute analysis to new latest
    job2 = eng.begin_recompute("analysis")
    eng.submit_result(job2["runId"], {"pValue": 0.021311641128756387, "df": 4})
    frozen_before_upgrade = copy.deepcopy(eng.graph.nodes["frozen_analysis"].value)
    fresh_frozen_ok = (frozen_before_upgrade == frozen_initial
                       and eng.graph.nodes["frozen_analysis"].version == frozen_initial_version
                       and frozen_initial != eng.graph.nodes["analysis"].value)
    fw = eng.write("frozen_analysis", {"pValue": 9})
    frc = eng.begin_recompute("frozen_analysis")
    up = eng.upgrade_frozen("frozen_analysis", "user:alice", "refresh after explicit confirmation")
    up_ev = eng.events[-1]
    check("G07_frozen_snapshot_semantics_and_upgrade",
          fr.get("ok") and not ferrs and fr["link"]["mode"] == "frozen"
          and fresh_frozen_ok
          and eng.graph.nodes["frozen_analysis"].frozen is True
          and fw.get("ok") is False and fw["error"]["code"] == "frozen_target"
          and frc.get("ok") is False and frc["error"]["code"] == "frozen_target"
          and up.get("ok") and up["snapshotVersion"] == 2
          and up["value"] == {"pValue": 0.021311641128756387, "df": 4}
          and up["audit"]["type"] == "frozen_upgrade"
          and up["audit"]["requestedBy"] == "user:alice"
          and up["audit"]["reason"] == "refresh after explicit confirmation"
          and up["audit"]["fromSourceVersion"] == up["audit"]["toSourceVersion"] - 1
          and up_ev["type"] == "RevisionCommitted" and not vdef(schema, "Event", up_ev),
          {"snapshotVersion": up.get("snapshotVersion"), "audit": up.get("audit")})
    return {
        "topoOrder": order,
        "singleEditAffected": res.get("affected"),
        "analysisInputVersions": job_a.get("inputVersions"),
        "fieldInputVersions": job_f.get("inputVersions"),
        "frozenAudit": up.get("audit"),
        "eventCount": len(eng.events),
    }


# =========================================================================
# P: four paste modes
# =========================================================================
def run_four_pastes(schema):
    eng = LinkEngine("link-paste")
    eng.add_node("src", {"B": [1, 2, 3]}, kind="source", asset_id="asset:G1:main",
                 selector=sel_sheet_range())
    details = {}

    # 1) normal copy: independent clone, no link, edits isolated both directions
    c = eng.paste("src", "copy", new_id="copy1")
    details["copy"] = {"linkId": c.get("linkId"), "independent": c.get("independent")}
    links_before = len(eng.graph.links)
    ok_copy = (c.get("ok") and c.get("mode") == "copy" and c.get("linkId") is None
               and c.get("independent") is True and len(eng.graph.links) == links_before == 0
               and eng.graph.nodes["copy1"].value == {"B": [1, 2, 3]}
               and not eng.graph.in_links.get("copy1"))
    w1 = eng.write("src", {"B": [1, 2, 4]})
    ok_copy = ok_copy and eng.graph.nodes["copy1"].value == {"B": [1, 2, 3]} \
        and eng.graph.nodes["copy1"].version == 1 and not eng.graph.nodes["copy1"].stale
    w2 = eng.write("copy1", {"B": [9]})
    ok_copy = ok_copy and w1.get("ok") and w2.get("ok") and w2.get("affectedCount") == 0 \
        and eng.graph.nodes["src"].value == {"B": [1, 2, 4]} \
        and eng.graph.nodes["copy1"].value == {"B": [9]}
    check("P01_copy_independent_no_link", ok_copy,
          {"copyLink": c.get("linkId"), "src": eng.graph.nodes["src"].value,
           "copy": eng.graph.nodes["copy1"].value})

    # 2) dynamic reference: one-way read, display-only target edits, source edit marks stale
    r = eng.paste("src", "reference", new_id="ref1")
    r_errs = vdef(schema, "Link", r.get("link", {}))
    ok_ref = (r.get("ok") and r.get("mode") == "reference" and r.get("linkId")
              and not r_errs and r["link"]["mode"] == "reference")
    rw = eng.write("ref1", {"B": [0]})
    disp = eng.set_display("ref1", "prefix", "B=")
    w3 = eng.write("src", {"B": [1, 2, 5]})
    ok_ref = ok_ref and rw.get("ok") is False and rw["error"]["code"] == "read_only" \
        and rw["error"]["reason"] == "reference_read_only" \
        and disp.get("ok") and eng.graph.nodes["ref1"].version == 1 \
        and eng.graph.nodes["ref1"].display.get("prefix") == "B=" \
        and eng.graph.nodes["src"].display == {} \
        and w3.get("ok") and "ref1" in w3.get("affected", []) \
        and eng.graph.nodes["ref1"].stale is True \
        and eng.graph.nodes["ref1"].value == {"B": [1, 2, 4]}  # last trusted until recompute
    job = eng.begin_recompute("ref1")
    rr = eng.submit_result(job["runId"], {"B": [1, 2, 5], "derived": True})
    ok_ref = ok_ref and job.get("ok") and job["inputVersions"] == {"src": "v3"} \
        and rr.get("status") == "succeeded" and rr.get("applied") is True \
        and eng.graph.nodes["ref1"].value == {"B": [1, 2, 5], "derived": True} \
        and eng.graph.nodes["ref1"].stale is False \
        and eng.graph.nodes["ref1"].display.get("prefix") == "B=" \
        and eng.graph.nodes["src"].value == {"B": [1, 2, 5]}
    check("P02_reference_one_way_display_only_and_stale", ok_ref,
          {"refLink": r.get("linkId"), "staleBeforeRecompute": True})
    details["reference"] = {"linkId": r.get("linkId"), "schemasOk": not r_errs}

    # 3) shared editing: one authoritative dataset, version check on writes, copies unaffected
    sh = eng.paste("src", "shared", new_id="share1")
    sh_errs = vdef(schema, "Link", sh.get("link", {}))
    ds_id = sh.get("sharedDataset")
    ds_ver = eng.graph.shared_datasets[ds_id]["version"] if ds_id else None
    stale_conflict = eng.write("share1", {"B": [7]}, expected_version=(ds_ver or 0) + 5)
    conflict_errs = vdef(schema, "ErrorResponse", stale_conflict)
    ok_shared = (sh.get("ok") and sh.get("mode") == "shared" and not sh_errs
                 and ds_id in eng.graph.shared_datasets
                 and set(eng.graph.shared_datasets[ds_id]["views"]) == {"src", "share1"}
                 and eng.graph.nodes["src"].shared_dataset == ds_id
                 and eng.graph.nodes["share1"].shared_dataset == ds_id
                 and eng.graph.nodes["src"].version == ds_ver
                 and eng.graph.nodes["share1"].version == ds_ver
                 and stale_conflict.get("ok") is False
                 and stale_conflict["error"]["code"] == "version_conflict"
                 and stale_conflict["error"]["recoverable"] is True
                 and stale_conflict["error"]["actions"] == ["compare", "reload", "saveAs"]
                 and not conflict_errs)
    share_write = eng.write("share1", {"B": [8, 9]}, expected_version=ds_ver)
    new_ver = ds_ver + 1 if ds_ver else None
    ok_shared = ok_shared and share_write.get("ok") and share_write.get("version") == new_ver \
        and eng.graph.nodes["src"].value == {"B": [8, 9]} \
        and eng.graph.nodes["share1"].value == {"B": [8, 9]} \
        and eng.graph.nodes["src"].version == new_ver \
        and eng.graph.nodes["share1"].version == new_ver \
        and eng.graph.nodes["copy1"].value == {"B": [9]} \
        and eng.graph.nodes["copy1"].stale is False \
        and eng.graph.nodes["ref1"].stale is True  # reference on src view sees shared update stale
    # second shared write through original src view propagates back to share1
    share_write2 = eng.write("src", {"B": [10]}, expected_version=new_ver)
    ok_shared = ok_shared and share_write2.get("ok") \
        and eng.graph.nodes["share1"].value == {"B": [10]} \
        and eng.graph.nodes["share1"].version == new_ver + 1
    check("P03_shared_authority_version_check_and_views", ok_shared,
          {"datasetId": ds_id, "views": sorted(eng.graph.shared_datasets[ds_id]["views"]) if ds_id else None,
           "version": eng.graph.shared_datasets[ds_id]["version"] if ds_id else None})
    details["shared"] = {"datasetId": ds_id, "version": eng.graph.shared_datasets[ds_id]["version"] if ds_id else None}

    # 4) frozen snapshot: fixed value, no propagation, refuses writes, explicit upgrade audit
    fr = eng.paste("share1", "frozen", new_id="frozen1")
    fr_errs = vdef(schema, "Link", fr.get("link", {}))
    snap_val = copy.deepcopy(eng.graph.nodes["frozen1"].value)
    snap_ver = eng.graph.nodes["frozen1"].version
    eng.write("share1", {"B": [11]}, expected_version=eng.graph.shared_datasets[ds_id]["version"])
    ok_frozen = (fr.get("ok") and fr.get("mode") == "frozen" and not fr_errs
                 and eng.graph.nodes["frozen1"].frozen is True
                 and eng.graph.nodes["frozen1"].value == snap_val
                 and eng.graph.nodes["frozen1"].version == snap_ver
                 and eng.graph.nodes["frozen1"].stale is False
                 and eng.graph.nodes["frozen1"].frozen_from["sourceVersion"] < eng.graph.nodes["share1"].version)
    fw = eng.write("frozen1", {"B": [0]})
    up = eng.upgrade_frozen("frozen1", "user:bob", "manual refresh")
    ok_frozen = ok_frozen and fw.get("ok") is False and fw["error"]["code"] == "frozen_target" \
        and up.get("ok") and eng.graph.nodes["frozen1"].value == {"B": [11]} \
        and up["audit"]["requestedBy"] == "user:bob" and up["audit"]["reason"] == "manual refresh" \
        and up["snapshotVersion"] == snap_ver + 1
    check("P04_frozen_snapshot_no_propagation_and_upgrade", ok_frozen,
          {"snapshotBefore": snap_val, "upgradedVersion": up.get("snapshotVersion"),
           "audit": up.get("audit")})
    details["frozen"] = {"linkId": fr.get("linkId"), "audit": up.get("audit")}
    return details


# =========================================================================
# T02: 20 changes, out-of-order results, duplicate events, unrelated untouched
# =========================================================================
def mock_p(b4):
    return {"pValue": round(0.02 + (b4 - 3) * 0.05, 6), "df": 4, "b4": b4}


def run_t02(schema):
    eng = LinkEngine("link-t02")
    eng.add_node("source", {"B4": 3, "B": [1, 2, 3], "C": [4, 5, 6]}, kind="source",
                 asset_id="asset:G1:main", selector=sel_sheet_range())
    eng.add_node("analysis", mock_p(3), kind="analysis", asset_id="asset:G1:main",
                 selector=sel_analysis())
    eng.add_node("field", {"text": "P = 0.020000"}, kind="field",
                 asset_id="asset:report:main", selector=sel_doc())
    eng.add_node("other", {"unrelated": 1}, kind="source", asset_id="asset:other:main",
                 selector=sel_sheet_range("A1:A2", "Other"))
    eng.add_node("other_derived", {"value": 0}, kind="analysis", asset_id="asset:other:main",
                 selector=sel_analysis("value", "run-other"))
    eng.add_link("source", "analysis", mode="reference")
    eng.add_link("analysis", "field", mode="reference")
    eng.add_link("other", "other_derived", mode="reference")
    eng.write("other", {"unrelated": 2})  # make other_derived stale once then leave it alone
    # reset other_derived stale by applying a valid result so we can check no recompute later
    oj = eng.begin_recompute("other_derived")
    eng.submit_result(oj["runId"], {"value": 2})
    other_ver_before = eng.graph.nodes["other_derived"].version
    other_compute_before = eng.graph.nodes["other_derived"].compute_count
    other_stale_before = eng.graph.nodes["other_derived"].stale

    changes = []
    jobs = {}
    for i in range(1, 21):
        b4 = 3 + i
        w = eng.write("source", {"B4": b4, "B": [1, 2, b4], "C": [4, 5, 6]})
        job = eng.begin_recompute("analysis", params={"test": "ttest_independent"})
        jobs[i] = {"jobId": job["runId"], "inputVersions": job["inputVersions"],
                   "expectedP": mock_p(b4)["pValue"]}
        changes.append({"i": i, "b4": b4, "sourceVersion": w.get("version"),
                        "affected": w.get("affected"), "jobInputs": job["inputVersions"]})
    # old field job bound to analysis v1 (stale once latest analysis applies)
    field_old_job = eng.begin_recompute("field")
    assert field_old_job.get("ok"), field_old_job
    field_old_inputs = field_old_job["inputVersions"]
    source_final_version = eng.graph.nodes["source"].version
    analysis_before_ver = eng.graph.nodes["analysis"].version
    analysis_before_val = copy.deepcopy(eng.graph.nodes["analysis"].value)
    history_before = len(eng.history)
    events_before_delivery = len(eng.events)

    # deliver 18 old jobs (1..17, 19) before latest: all stale, no value changes
    delivery_trace = []
    stale_before_latest = 0
    for i in list(range(1, 18)) + [19]:
        job = jobs[i]
        r = eng.submit_result(job["jobId"], mock_p(3 + i))
        errs = vdef(schema, "RunResult", r)
        applied_ok = (r.get("status") == "stale" and r.get("applied") is False
                      and r.get("historyOnly") is True and not errs)
        if applied_ok:
            stale_before_latest += 1
        delivery_trace.append({"i": i, "status": r.get("status"), "applied": r.get("applied"),
                               "historyOnly": r.get("historyOnly")})
    analysis_after_stale_ok = (
        copy.deepcopy(eng.graph.nodes["analysis"].value) == analysis_before_val
        and eng.graph.nodes["analysis"].version == analysis_before_ver
    )
    # deliver latest job 20 -> applied
    latest_job = jobs[20]
    r_latest = eng.submit_result(latest_job["jobId"], mock_p(3 + 20))
    latest_errs = vdef(schema, "RunResult", r_latest)
    # late old job 18 arrives AFTER latest -> must not overwrite latest
    late_r = eng.submit_result(jobs[18]["jobId"], mock_p(3 + 18))
    # duplicate delivery of latest job -> ignored, no new write/event
    events_after_late = len(eng.events)
    hist_after_late = len(eng.history)
    ver_after_latest = eng.graph.nodes["analysis"].version
    dup_latest = eng.submit_result(latest_job["jobId"], mock_p(3 + 20))
    events_after_dup_latest = len(eng.events)
    history_after_dup_latest = len(eng.history)
    # field: old job (bound to analysis v1) must now be stale; new job applies latest text
    r_field_old = eng.submit_result(field_old_job["runId"], {"text": "P = 0.270000"})
    hist_after_field_old = len(eng.history)
    field_new_job = eng.begin_recompute("field")
    field_new_inputs = field_new_job["inputVersions"]
    latest_text = f"P = {mock_p(23)['pValue']:.6f}"
    r_field_new = eng.submit_result(field_new_job["runId"], {"text": latest_text})
    # duplicate stale field old job ignored (no extra history/event)
    hist_field_after_new = len(eng.graph.nodes["field"].history)
    events_field_after_new = len(eng.events)
    dup_field_old = eng.submit_result(field_old_job["runId"], {"text": "P = 0.270000"})

    # events: replay full list twice, dedupe; drop-one-gap check
    event_errors = [e for ev in eng.events for e in vdef(schema, "Event", ev)]
    replayer = EventReplayer(eng.session_id)
    first_pass = replayer.ingest_all(eng.events)
    applied_first = len(replayer.applied)
    second_pass = replayer.ingest_all(eng.events)
    dup_count = replayer.duplicates
    gap_replayer = EventReplayer(eng.session_id)
    gap_reset = gap_replayer.ingest(eng.events[1]) if len(eng.events) > 1 else {}
    seqs = [e["seq"] for e in eng.events]

    ok_t02 = (
        len(changes) == 20 and source_final_version == 21
        and all(c["affected"] == ["analysis", "field"] for c in changes)
        and all(c["jobInputs"] == {"source": f"v{c['sourceVersion']}"} for c in changes)
        and stale_before_latest == 18
        and analysis_after_stale_ok  # stale results never changed current value/version
        and latest_job["inputVersions"] == {"source": "v21"}
        and r_latest.get("status") == "succeeded" and r_latest.get("applied") is True
        and r_latest.get("historyOnly") is False and not latest_errs
        and eng.graph.nodes["analysis"].value == mock_p(23)
        and eng.graph.nodes["analysis"].version == analysis_before_ver + 1
        and eng.graph.nodes["analysis"].stale is False
        and late_r.get("status") == "stale" and late_r.get("applied") is False
        and eng.graph.nodes["analysis"].value == mock_p(23)
        and dup_latest.get("duplicateIgnored") is True and dup_latest.get("applied") is False
        and events_after_dup_latest == events_after_late
        and history_after_dup_latest == hist_after_late
        and len(eng.history) == hist_after_field_old == 20
        and eng.graph.nodes["analysis"].version == ver_after_latest
        and len(eng.graph.nodes["analysis"].history) == 19  # 18 + late old
        and r_field_old.get("status") == "stale" and r_field_old.get("applied") is False
        and field_old_inputs == {"analysis": "v1", "source": "v21"}
        and field_new_inputs == {"analysis": "v2", "source": "v21"}
        and r_field_new.get("status") == "succeeded" and r_field_new.get("applied") is True
        and not vdef(schema, "RunResult", r_field_new)
        and eng.graph.nodes["field"].value == {"text": latest_text}
        and eng.graph.nodes["field"].version == 2
        and eng.graph.nodes["field"].stale is False
        and dup_field_old.get("duplicateIgnored") is True
        and len(eng.graph.nodes["field"].history) == hist_field_after_new  # 1 stale only
        and len(eng.events) == events_field_after_new
        and not event_errors
        and applied_first == len(eng.events) and len(replayer.applied) == applied_first
        and dup_count == len(eng.events)
        and seqs == list(range(1, len(seqs) + 1))
        and gap_reset.get("gap") is True and gap_replayer.needs_snapshot is True
        and eng.graph.nodes["other"].version == 2
        and eng.graph.nodes["other_derived"].version == other_ver_before
        and eng.graph.nodes["other_derived"].compute_count == other_compute_before
        and eng.graph.nodes["other_derived"].stale is other_stale_before
        and eng.graph.nodes["other_derived"].value == {"value": 2}
        and eng.graph.nodes["other_derived"].history == []
    )
    check("T02_20_changes_out_of_order_duplicates_and_unrelated", ok_t02,
          {"sourceVersion": source_final_version,
           "staleBeforeLatest": stale_before_latest,
           "appliedResults": eng.applied_result_count, "staleResults": eng.stale_result_count,
           "duplicates": eng.duplicate_result_count,
           "analysisValue": eng.graph.nodes["analysis"].value,
           "fieldValue": eng.graph.nodes["field"].value,
           "otherVersion": eng.graph.nodes["other_derived"].version,
           "events": len(eng.events), "eventReplayDuplicates": dup_count})
    # split a few focused checks for clarity
    check("T02_latest_valid_display_only",
          eng.graph.nodes["analysis"].value == mock_p(23)
          and eng.graph.nodes["analysis"].version == 2
          and eng.graph.nodes["field"].value == {"text": latest_text}
          and eng.graph.nodes["field"].version == 2,
          {"analysisVersion": eng.graph.nodes["analysis"].version,
           "fieldVersion": eng.graph.nodes["field"].version})
    check("T02_duplicate_events_and_results_deduped",
          dup_count == len(eng.events) and dup_latest.get("duplicateIgnored") is True
          and dup_field_old.get("duplicateIgnored") is True
          and len(eng.history) == hist_after_field_old == 20
          and len(eng.graph.nodes["field"].history) == 1
          and applied_first == len(eng.events),
          {"events": len(eng.events), "duplicates": dup_count})
    check("T02_unrelated_not_recomputed",
          eng.graph.nodes["other_derived"].version == other_ver_before
          and eng.graph.nodes["other_derived"].compute_count == other_compute_before
          and eng.graph.nodes["other_derived"].history == [],
          {"otherDerivedVersion": eng.graph.nodes["other_derived"].version,
           "otherDerivedComputeCount": eng.graph.nodes["other_derived"].compute_count})
    return {
        "changes": changes,
        "deliveryTrace": delivery_trace,
        "latestJob": latest_job,
        "latestResult": {"status": r_latest.get("status"), "applied": r_latest.get("applied"),
                         "value": mock_p(23)},
        "lateOldJob": {"jobId": jobs[18]["jobId"], "status": late_r.get("status"),
                       "applied": late_r.get("applied"), "historyOnly": late_r.get("historyOnly")},
        "duplicateLatest": {"duplicateIgnored": dup_latest.get("duplicateIgnored"),
                            "applied": dup_latest.get("applied")},
        "field": {"oldJobStatus": r_field_old.get("status"), "newJobInputs": field_new_inputs,
                  "value": eng.graph.nodes["field"].value,
                  "staleHistory": len(eng.graph.nodes["field"].history)},
        "eventCount": len(eng.events),
        "events": [{"seq": e["seq"], "eventId": e["eventId"], "type": e["type"],
                    "runId": e.get("runId"), "nextRev": e.get("nextRev")} for e in eng.events],
        "eventReplay": {"appliedFirstPass": applied_first, "replayDuplicates": dup_count,
                        "gapDetected": gap_reset.get("gap", False)},
        "unrelated": {"nodeVersion": eng.graph.nodes["other_derived"].version,
                      "computeCount": eng.graph.nodes["other_derived"].compute_count},
    }


# =========================================================================
# T03: cycle path, invalidation (delete column/ambiguous/external change), explicit rebind
# =========================================================================
def build_chain(eng, asset="asset:G1:main", suffix=""):
    src = "source" + suffix
    ana = "analysis" + suffix
    fld = "field" + suffix
    eng.add_node(src, {"B": [1, 2, 3]}, kind="source", asset_id=asset, selector=sel_sheet_range())
    eng.add_node(ana, {"pValue": 0.021311641128756387}, kind="analysis", asset_id=asset, selector=sel_analysis())
    eng.add_node(fld, {"text": "P = 0.02131164113"}, kind="field", asset_id="asset:report:main", selector=sel_doc())
    eng.add_link(src, ana, mode="reference")
    eng.add_link(ana, fld, mode="reference")
    return src, ana, fld


def run_t03(schema):
    eng = LinkEngine("link-t03")
    # --- cycle detection ---
    for nid in ["A", "B", "C", "D"]:
        eng.add_node(nid, {"n": nid}, kind="source", asset_id="asset:cycle",
                     selector=sel_sheet_range("A1:A2", nid))
    l_ab = eng.add_link("A", "B", mode="reference")
    l_bc = eng.add_link("B", "C", mode="reference")
    before_links = len(eng.graph.links)
    before_state = {n: (copy.deepcopy(eng.graph.nodes[n].value), eng.graph.nodes[n].version) for n in ["A", "B", "C", "D"]}
    cyc = eng.add_link("C", "A", mode="reference")
    cyc_errs = vdef(schema, "ErrorResponse", cyc)
    cyc_self = eng.add_link("A", "A", mode="reference")
    ok_cycle = (
        cyc.get("ok") is False and cyc["error"]["code"] == "cycle_detected"
        and cyc["error"]["recoverable"] is False and cyc["error"]["actions"] == ["none"]
        and cyc["error"]["details"]["path"] == ["C", "A", "B", "C"]
        and not cyc_errs and len(eng.graph.links) == before_links
        and all((eng.graph.nodes[n].value, eng.graph.nodes[n].version) == before_state[n] for n in ["A", "B", "C", "D"])
        and cyc_self.get("ok") is False and cyc_self["error"]["code"] == "cycle_detected"
        and cyc_self["error"]["details"]["path"] == ["A", "A"]
        and len(eng.graph.links) == before_links
    )
    l_cd = eng.add_link("C", "D", mode="reference")
    ok_cycle = ok_cycle and l_cd.get("ok") is True
    rm = eng.remove_link(l_bc["linkId"])
    l_ca = eng.add_link("C", "A", mode="reference")
    ok_cycle = ok_cycle and rm.get("ok") and l_ca.get("ok") is True
    check("T03_cycle_detection_path_no_edge_no_state_change", ok_cycle,
          {"path": cyc.get("error", {}).get("details", {}).get("path"),
           "selfPath": cyc_self.get("error", {}).get("details", {}).get("path"),
           "linksBefore": before_links, "linksAfter": len(eng.graph.links)})

    # --- delete column invalidation + late result rejected + explicit rebind ---
    eng2 = LinkEngine("link-t03-invalid")
    src, ana, fld = build_chain(eng2)
    frozen = eng2.paste(ana, "frozen", new_id="frozen_chain")
    # make field display property
    eng2.set_display(fld, "precision", 5)
    initial_ana_job = eng2.begin_recompute(ana)
    initial_fld_job = eng2.begin_recompute(fld)
    # pending job on analysis captured before invalidation
    pending_job = eng2.begin_recompute(ana)
    trusted = {"source": copy.deepcopy(eng2.graph.nodes[src].value),
               "analysis": copy.deepcopy(eng2.graph.nodes[ana].value),
               "field": copy.deepcopy(eng2.graph.nodes[fld].value),
               "frozen": copy.deepcopy(eng2.graph.nodes["frozen_chain"].value)}
    inv = eng2.invalidate(src, "column_deleted", details={"deletedColumn": "B", "selector": "Raw!B2:B4"})
    inv_ev = eng2.events[-1]
    res_src = eng2.resolve(src)
    res_errs = vdef(schema, "ErrorResponse", res_src)
    rec_ana = eng2.begin_recompute(ana)
    late = eng2.submit_result(pending_job["runId"], {"pValue": 0.999})
    late_errs = vdef(schema, "RunResult", late)
    ok_delete = (
        inv.get("ok") and inv.get("invalidated") is True
        and inv.get("reason") == "column_deleted"
        and inv.get("affected") == [ana, fld]
        and eng2.graph.nodes[src].invalidated["reason"] == "column_deleted"
        and eng2.graph.nodes[ana].invalidated["reason"] == "column_deleted"
        and eng2.graph.nodes[fld].invalidated["reason"] == "column_deleted"
        and eng2.graph.nodes["frozen_chain"].invalidated is None
        and eng2.graph.nodes["frozen_chain"].value == trusted["frozen"]
        and eng2.graph.nodes[src].value == trusted["source"]
        and eng2.graph.nodes[ana].value == trusted["analysis"]
        and eng2.graph.nodes[fld].value == trusted["field"]
        and res_src.get("ok") is False and res_src["error"]["code"] == "ref_invalidated"
        and res_src["error"]["recoverable"] is True
        and res_src["error"]["actions"] == ["compare", "reload", "reselect"]
        and not res_errs
        and rec_ana.get("ok") is False and rec_ana["error"]["code"] == "ref_invalidated"
        and late.get("status") == "stale" and late.get("applied") is False
        and late.get("historyOnly") is True and not late_errs
        and eng2.graph.nodes[ana].value == trusted["analysis"]
        and eng2.graph.nodes[ana].stale is True
        and inv_ev["type"] == "LinkChanged"
        and eng2.upgrade_frozen("frozen_chain", "user:alice", "must fail while source invalidated").get("ok") is False
    )
    check("T03_delete_column_invalidates_chain_keeps_last_trusted", ok_delete,
          {"affected": inv.get("affected"), "resolveCode": res_src.get("error", {}).get("code"),
           "lateStatus": late.get("status")})
    # explicit rebind: user reselects new range; no auto reconnect, audit recorded
    reb = eng2.rebind_node(src, new_selector=sel_sheet_range("C2:C4", "Raw"),
                           new_object_id="range:Raw!C2:C4",
                           new_fingerprint="sha256:" + "a" * 64,
                           note="user reselected C2:C4 after column delete")
    reb_ok = (reb.get("ok") and reb.get("rebound") is True and reb.get("requiresRecompute") is True
              and reb["audit"]["type"] == "rebind" and reb["audit"]["seq"] >= 1
              and eng2.graph.nodes[src].invalidated is None
              and eng2.graph.nodes[ana].invalidated is None
              and eng2.graph.nodes[fld].invalidated is None
              and eng2.graph.nodes[ana].stale is True and eng2.graph.nodes[fld].stale is True
              and eng2.graph.nodes[src].value == trusted["source"])
    r_res = eng2.resolve(src)
    r_job = eng2.begin_recompute(ana)
    r_res_ana = eng2.submit_result(r_job["runId"], {"pValue": 0.2878641347266906})
    r_job_f = eng2.begin_recompute(fld)
    r_res_f = eng2.submit_result(r_job_f["runId"], {"text": "P = 0.28786413473"})
    reb_ok = reb_ok and r_res.get("ok") and r_res["valid"] is True \
        and r_job.get("ok") and r_job["inputVersions"] == {src: "v1"} \
        and r_res_ana.get("status") == "succeeded" and r_res_ana.get("applied") is True \
        and eng2.graph.nodes[ana].value == {"pValue": 0.2878641347266906} \
        and r_res_f.get("status") == "succeeded" and r_res_f.get("applied") is True \
        and eng2.graph.nodes[fld].value == {"text": "P = 0.28786413473"} \
        and eng2.graph.nodes[fld].display.get("precision") == 5
    check("T03_explicit_rebind_audited_and_recompute_recovers", reb_ok,
          {"audit": reb.get("audit", {}).get("seq"), "analysis": eng2.graph.nodes[ana].value,
           "field": eng2.graph.nodes[fld].value})

    # --- ambiguous match requires reselect; no blind reconnect ---
    amb = eng2.mark_ambiguous(src, ["Raw!C2:C4", "Raw!C2:D4"])
    amb_resolve = eng2.resolve(src)
    amb_job = eng2.begin_recompute(ana)
    ok_ambig = (amb.get("ok") and amb["reason"] == "ambiguous_column_match"
                and amb["candidates"] == ["Raw!C2:C4", "Raw!C2:D4"]
                and amb_resolve.get("ok") is False
                and amb_resolve["error"]["code"] == "ref_invalidated"
                and amb_resolve["error"]["actions"] == ["compare", "reload", "reselect"]
                and amb_resolve["error"]["details"]["candidates"] == ["Raw!C2:C4", "Raw!C2:D4"]
                and amb_job.get("ok") is False and amb_job["error"]["code"] == "ref_invalidated"
                and eng2.graph.nodes[ana].invalidated["reason"] == "ambiguous_column_match")
    reb2 = eng2.rebind_node(src, new_selector=sel_sheet_range("C2:C4", "Raw"),
                            note="user chose first candidate")
    ok_ambig = ok_ambig and reb2.get("ok") and eng2.resolve(src).get("ok")
    check("T03_ambiguous_match_requires_explicit_reselect", ok_ambig,
          {"candidates": amb_resolve.get("error", {}).get("details", {}).get("candidates"),
           "resolve": "explicit rebind clears"})

    # --- external rename/file change: conflict, no blind overwrite, frozen stays readable ---
    eng3 = LinkEngine("link-t03-external")
    s3, a3, f3 = build_chain(eng3, asset="asset:G1:main")
    fr3 = eng3.paste(a3, "frozen", new_id="frozen3")
    old_fp = "sha256:" + "1" * 64
    new_fp = "sha256:" + "2" * 64
    eng3.graph.asset_fingerprints["asset:G1:main"] = old_fp
    pending3 = eng3.begin_recompute(a3)
    before_vals = {"s": copy.deepcopy(eng3.graph.nodes[s3].value),
                   "a": copy.deepcopy(eng3.graph.nodes[a3].value),
                   "f": copy.deepcopy(eng3.graph.nodes[f3].value),
                   "fr": copy.deepcopy(eng3.graph.nodes["frozen3"].value)}
    ext = eng3.report_external_change("asset:G1:main", new_fp, locator="G1-renamed.xlsx",
                                      old_fingerprint=old_fp)
    ext_res = eng3.resolve(s3)
    ext_late = eng3.submit_result(pending3["runId"], {"pValue": 0.777})
    ok_ext = (
        ext.get("ok") and ext.get("overwritten") is False
        and ext["conflict"]["oldFingerprint"] == old_fp
        and ext["conflict"]["newFingerprint"] == new_fp
        and ext["conflict"]["locator"] == "G1-renamed.xlsx"
        and s3 in ext.get("affected", []) and a3 in ext.get("affected", [])
        and eng3.graph.nodes[s3].invalidated["reason"] == "external_change"
        and eng3.graph.nodes[a3].invalidated["reason"] == "external_change"
        and eng3.graph.nodes["frozen3"].invalidated is None
        and eng3.graph.nodes["frozen3"].value == before_vals["fr"]
        and eng3.resolve("frozen3").get("ok") is True
        and eng3.graph.nodes[s3].value == before_vals["s"]
        and eng3.graph.nodes[a3].value == before_vals["a"]
        and eng3.graph.nodes[f3].value == before_vals["f"]
        and ext_res.get("ok") is False and ext_res["error"]["code"] == "ref_invalidated"
        and ext_late.get("status") == "stale" and ext_late.get("applied") is False
        and eng3.resolve("frozen3").get("value") == before_vals["fr"]
    )
    check("T03_external_change_conflict_no_overwrite_frozen_survives", ok_ext,
          {"conflict": ext.get("conflict"), "affected": ext.get("affected"),
           "frozenAvailable": eng3.resolve("frozen3").get("ok")})
    return {
        "cycle": {"rejected": True, "path": cyc.get("error", {}).get("details", {}).get("path"),
                  "selfPath": cyc_self.get("error", {}).get("details", {}).get("path"),
                  "linksBefore": before_links, "linksAfter": len(eng.graph.links)},
        "deleteColumn": {"affected": inv.get("affected"),
                         "resolveCode": res_src.get("error", {}).get("code"),
                         "lateStatus": late.get("status"), "auditSeq": reb["audit"]["seq"]},
        "ambiguous": {"candidates": amb["candidates"], "resolvedByRebind": True},
        "externalChange": {"conflict": ext.get("conflict"), "affected": ext.get("affected"),
                           "lateStatus": ext_late.get("status"),
                           "frozenStillReadable": bool(eng3.resolve("frozen3").get("ok"))},
        "auditLog": eng2.graph.audits,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    out_dir = Path(args.out_dir).resolve()
    if out_dir.exists() and any(out_dir.iterdir()):
        raise SystemExit("out-dir must be fresh/empty: " + str(out_dir))
    out_dir.mkdir(parents=True, exist_ok=True)
    schema = load_schema()

    boundary = run_boundary(schema)
    three = run_three_node(schema)
    pastes = run_four_pastes(schema)
    t02 = run_t02(schema)
    t03 = run_t03(schema)

    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "LINK-01", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed, "results": RESULTS,
    }
    (out_dir / "02-link-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "03-three-node-and-paste.json").write_text(
        json.dumps({"task": "LINK-01", "scenario": "three-node single modification + four paste modes",
                    "boundary": boundary, "threeNode": three, "fourPastes": pastes},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "04-t02-replay.json").write_text(
        json.dumps({"task": "LINK-01", "scenario": "T02 20 changes out-of-order results duplicate events unrelated untouched",
                    "result": t02}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "05-t03-conflicts.json").write_text(
        json.dumps({"task": "LINK-01", "scenario": "T03 cycle/invalidation/ambiguous/external change/rebind",
                    "result": t03}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY LINK-01 pass=%d fail=%d contractVersion=%s" % (passed, failed, CONTRACT_VERSION))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
