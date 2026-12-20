#!/usr/bin/env python3
"""DEMO-01 headless limited integration test suite (S1 + T01–T06 integration subsets).

Pure stdlib, no GUI/Office/WPS/recording, no network, no file writes outside the fresh
--workdir (and its temp test roots).  Run from repository root:
  python3 tests/demo01/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from adapters.grid_formats import serialize_snapshot as serialize_xlsx  # noqa: E402
from core.links import EventReplayer, LinkEngine  # noqa: E402
from core.project import ProjectStore  # noqa: E402
from demo.s1 import (INPUT_REFS, S1Workflow, ResilientStatsEngine, find_doc_refs,  # noqa: E402
                     recovery_hint, result_summary)
from demo.s1.artifacts import (build_prism_session, build_workbook_session,  # noqa: E402
                               export_workbook, sha256_bytes, verify_docx_export,
                               verify_xlsx_export)
from demo.s1.bindings import field_binding, graph_binding, source_payload  # noqa: E402
from demo.s1.panes import DocPaneEditor, GridPaneEditor  # noqa: E402
from editors.document import DocumentSession  # noqa: E402
from editors.grid import GridLinkHub, GridSession  # noqa: E402
from editors.prism import PrismSession  # noqa: E402
from hosts.fileio import (CONTRACT_VERSION, GLOBAL_ORIGINAL_WRITE_ENABLED,  # noqa: E402
                          FileTransactionManager, canonical_json)
from hosts.headless import HeadlessHost  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402
from shell import WorkbenchShell  # noqa: E402
from workers.stats import StatsEngine  # noqa: E402

RESULTS = []
EXTRAS = {}
WORKDIR = None
CHILD = ROOT / "tools/demo01/crash_child.py"


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>")
    if len(text) > 1500:
        text = text[:1500] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:360]) if detail else ""))
    return bool(ok)


def close(a, b, tol_a=1e-10, tol_r=1e-8):
    return abs(float(a) - float(b)) <= tol_a + tol_r * abs(float(b))


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def make_persist(sess, prefix):
    state = {"n": 0}

    def persist():
        state["n"] += 1
        return sess.persist_draft(command_id="%s-save-%d" % (prefix, state["n"]))
    return persist


def list_backups(root):
    out = []
    for r, ds, fs in os.walk(root):
        if os.path.basename(r) == ".labarchive_backups":
            for f in sorted(fs):
                fp = Path(r) / f
                out.append({"path": fp.relative_to(root).as_posix(),
                            "sha256": sha_file(fp), "bytes": fp.stat().st_size,
                            "modeOctal": format(fp.stat().st_mode & 0o777, "04o")})
    return sorted(out, key=lambda x: x["path"])


def read_journal(root):
    path = Path(root) / ".labarchive_txn" / "journal.jsonl"
    if not path.is_file():
        return []
    entries = []
    prev = "0" * 64
    for line in path.read_text(encoding="utf-8").splitlines():
        doc = json.loads(line)
        base = {"seq": doc["seq"], "type": doc["type"], "data": doc["data"]}
        expect = hashlib.sha256((prev + "|" + canonical_json(base)).encode("utf-8")).hexdigest()
        entries.append({"seq": doc["seq"], "type": doc["type"],
                        "chainOk": doc["prevHash"] == prev and doc["checksum"] == expect})
        prev = doc["checksum"]
    return entries


def receipt_summary(receipt, root):
    out = {"ok": bool(receipt.get("ok")), "txId": receipt.get("txId"),
           "status": receipt.get("status"),
           "idempotentReplay": receipt.get("idempotentReplay"),
           "backupDirs": receipt.get("backupDirs"),
           "journalPath": receipt.get("journalPath"), "items": []}
    for it in receipt.get("items") or []:
        fp = Path(root) / it["backupPath"]
        out["items"].append({
            "index": it.get("index"), "path": it.get("path"), "status": it.get("status"),
            "oldFingerprint": it.get("oldFingerprint"),
            "newFingerprint": it.get("newFingerprint"), "size": it.get("size"),
            "modeOctal": it.get("modeOctal"), "backupPath": it.get("backupPath"),
            "backupExists": fp.is_file(),
            "backupMatchesOld": (fp.is_file() and "sha256:" + sha_file(fp) == it.get("oldFingerprint")),
        })
    return out


def run_child(args_list):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run([sys.executable, str(CHILD)] + args_list, cwd=str(ROOT),
                          env=env, capture_output=True, text=True, timeout=60)


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version_and_global_gate",
          CONTRACT_VERSION == "1.0.0" and GLOBAL_ORIGINAL_WRITE_ENABLED is False,
          {"contractVersion": CONTRACT_VERSION, "globalOriginalWrite": GLOBAL_ORIGINAL_WRITE_ENABLED})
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
    pre = json.loads((ROOT / "docs/workstation/evidence/DEMO-01/DEMO-01-build-01/00-pre-state.json")
                     .read_text(encoding="utf-8"))
    # FIX-DOCVER-01 is authorized to change only these document module/test paths;
    # all other DEMO-01 prestate protected files must remain byte-identical.
    fix_docver_scope = {
        "editors/document/session.py", "tests/document/run_tests.py",
        "tests/document/README.md", "tools/document/run_document_tests.py",
    }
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
        "tools/document/run_document_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/prism/run_prism_tests.py",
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
    # EXT-F04 authorized existing document scope = this prestate intersection;
    # README.md is uncovered by earlier scopes and must actually change.
    ext_f04_scope = {
        "editors/document/README.md",
    }
    ext_f04_changed = []
    changed = []
    scope_changed = []
    ext_a04_changed = []
    for rel, h in pre.get("protectedTreeHashes", {}).items():
        p = ROOT / rel
        differs = (not p.exists()) or sha_file(p) != h
        if rel in fix_docver_scope:
            if differs:
                scope_changed.append(rel)
            continue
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
    check("B03_protected_existing_files_unchanged",
          len(pre.get("protectedTreeHashes", {})) >= 1000 and not changed
          and "editors/document/session.py" in scope_changed
          and ext_a04_required.issubset(set(ext_a04_changed))
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope),
          {"compared": len(pre.get("protectedTreeHashes", {})), "diffs": changed[:10],
           "authorizedFixDocverScope": sorted(fix_docver_scope),
           "authorizedScopeChanged": sorted(scope_changed),
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed),
           "note": "FIX-DOCVER-01 and EXT-A04 authorized scopes only; all other DEMO-01 prestate files unchanged"})
    rules = json.loads((ROOT / "tools/arch/arch-rules.json").read_text(encoding="utf-8"))
    allowed_std = set(rules["stdlibWhitelist"])
    allowed_first = {"contracts", "core", "shell", "hosts", "editors", "adapters", "workers"}
    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "tkinter", "PyQt", "PySide", "AppKit", "socket", "urllib", "requests",
                        "aiohttp", "flask", "django", "univer",
                        "onlyoffice", "scrapy", "selenium", "playwright"]
    bad_imports = []
    bad_tokens = []
    for fp in sorted((ROOT / "demo").rglob("*.py")):
        text = fp.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top not in allowed_std and top not in allowed_first and top != "demo":
                        bad_imports.append((str(fp.relative_to(ROOT)), a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                if top not in allowed_std and top not in allowed_first and top != "demo":
                    bad_imports.append((str(fp.relative_to(ROOT)), node.module))
        for tok in forbidden_tokens:
            if tok in text:
                bad_tokens.append((str(fp.relative_to(ROOT)), tok))
    wrapper = ROOT / "tests/demo01/run_tests.py"
    wrapper_tree = ast.parse(wrapper.read_text(encoding="utf-8"))
    wrapper_imports = []
    for node in ast.walk(wrapper_tree):
        if isinstance(node, ast.Import):
            wrapper_imports.extend(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            wrapper_imports.append((node.module or "").split(".")[0])
    wrapper_bad = [x for x in wrapper_imports
                   if x not in {"__future__", "os", "subprocess", "sys", "pathlib"}]
    check("B04_demo_static_imports_stdlib_whitelist_and_no_gui_network_tokens",
          not bad_imports and not bad_tokens and not wrapper_bad,
          {"badImports": bad_imports, "forbiddenTokenHits": bad_tokens,
           "wrapperBadImports": wrapper_bad})
    probe = ResilientStatsEngine()
    probe.fail_next("exception")
    err = probe.analyze({})
    hint = recovery_hint(err)
    check("B05_resilience_error_envelope_schema_and_recovery_hint",
          not vdef(schema, "ErrorResponse", err)
          and err["error"]["code"] == "internal_error"
          and err["error"]["recoverable"] is True
          and "retry" in err["error"]["actions"]
          and hint["code"] == "internal_error" and "retry" in hint["actions"]
          and bool(hint["hint"]),
          {"schemaErrors": vdef(schema, "ErrorResponse", err),
           "error": {"code": err["error"]["code"], "actions": err["error"]["actions"]},
           "hint": hint["hint"]})


# =========================================================================
# S1 main flow
# =========================================================================
def run_s1(schema, workdir: Path):
    w = S1Workflow(workdir / "s1-main")
    init_state = w.snapshot_state()
    frozen_init = w.frozen_invariants()
    init_dyn_loc = w.doc.locate_field(w.doc_refs["dynamicFieldId"]).get("locate", {})
    init_frz_loc = w.doc.locate_field(w.doc_refs["frozenFieldId"]).get("locate", {})
    init_imgs = {g["blockId"]: g for g in w.doc.graph_images()}
    r1 = w.prism.result_public()

    # S1_01: same-name distinct files/assets and initial values
    same_workbook_names = (w.originals["grid_main"].name == w.originals["grid_distractor"].name == "G1.xlsx"
                           and w.originals["grid_main"].parent != w.originals["grid_distractor"].parent)
    same_report_names = (w.originals["doc_main"].name == w.originals["doc_distractor"].name == "report.docx"
                         and w.originals["doc_main"].parent != w.originals["doc_distractor"].parent)
    distinct_hashes = (w.initial_file_hashes["grid_main"] != w.initial_file_hashes["grid_distractor"]
                       and w.initial_file_hashes["doc_main"] != w.initial_file_hashes["doc_distractor"])
    asset_titles = [w.store.get_asset(aid).get("asset", {}).get("title")
                    for aid in ("asset:grid:G1-main", "asset:grid:G1-distractor",
                                "asset:doc:S1-main", "asset:doc:S1-distractor")]
    check("S1_01_same_name_files_distinct_identities_and_initial_data",
          same_workbook_names and same_report_names and distinct_hashes
          and w.grid.cell_value("B4", "Raw") == 3 and w.grid.cell_value("C4", "Raw") == 6
          and w.grid_distractor.cell_value("B4", "Raw") == 30
          and w.grid_distractor.cell_value("C4", "Raw") == 60
          and asset_titles == ["G1.xlsx", "G1.xlsx", "report.docx", "report.docx"]
          and w.initial_gate_state is False
          and all(w.original_snapshots[k]["modeOctal"] == "0640" for k in w.original_snapshots),
          {"files": {k: w.originals[k].name for k in w.originals},
           "gridHash": w.initial_file_hashes["grid_main"][:16],
           "distractorHash": w.initial_file_hashes["grid_distractor"][:16],
           "assetTitles": asset_titles, "mode": "0640"})

    # S1_02: initial Prism r1 / Link frozen / document frozen copies
    schema_errors = vdef(schema, "RunResult", w.prism.result)
    frozen_ok = (
        close(r1["values"]["pValue"], 0.02131164113)
        and close(r1["values"]["pValue"], 0.02131164112875673)
        and r1["values"]["mean1"] == 2.0 and r1["values"]["mean2"] == 5.0
        and r1["values"]["df"] == 4 and close(r1["values"]["t"], -3.6742346141747673)
        and r1["resultVersion"] == "r1" and w.initial_prism_version == "r1"
        and frozen_init["frozenFieldDisplay"] == "P = 0.02131164113（冻结副本，来源 r1）"
        and frozen_init["frozenFieldVersion"] == "r1" and frozen_init["frozenFieldStale"] is False
        and frozen_init["frozenGraphCaption"] == "图 2 两组均值（冻结副本，来源 r1）"
        and frozen_init["frozenGraphVersion"] == "r1" and frozen_init["frozenGraphMeans"] == [2.0, 5.0]
        and frozen_init["frozenLinkVersion"] == "r1" and frozen_init["frozenLinkFrozen"] is True
        and frozen_init["frozenLinkStale"] is False
        and close(frozen_init["frozenLinkPValue"], 0.02131164112875673)
        and frozen_init["frozenPrismVersion"] == "r1"
        and w.initial_store_revisions == {"grid": "r1", "prism": "r1", "doc": "r1"}
        and not schema_errors)
    check("S1_02_initial_r1_analysis_matches_plan_and_frozen_copies_point_r1",
          frozen_ok,
          {"pValue": r1["values"]["pValue"], "t": r1["values"]["t"], "df": r1["values"]["df"],
           "means": [r1["values"]["mean1"], r1["values"]["mean2"]],
           "resultVersion": r1["resultVersion"], "storeRevisions": w.initial_store_revisions,
           "schemaErrors": schema_errors, "frozen": {
               "field": frozen_init["frozenFieldDisplay"], "linkVersion": frozen_init["frozenLinkVersion"],
               "linkStale": frozen_init["frozenLinkStale"]}})
    EXTRAS["frozenInitial"] = frozen_init
    EXTRAS["initialPrism"] = {"resultVersion": r1["resultVersion"],
                              "inputDigest": r1["inputDigest"],
                              "values": r1["values"], "parameters": r1["parameters"]}

    # S1_03: document fields/graph locators initially r1
    check("S1_03_initial_doc_dynamic_frozen_fields_graph_locate_metadata",
          init_dyn_loc.get("sourceRefs") == ["Raw!B2:B4", "Raw!C2:C4"]
          and init_frz_loc.get("sourceRefs") == ["Raw!B2:B4", "Raw!C2:C4"]
          and init_dyn_loc.get("inputVersion") == "r1"
          and init_dyn_loc.get("inputDigest") == r1["inputDigest"]
          and init_frz_loc.get("inputVersion") == "r1"
          and init_frz_loc.get("frozen") is True
          and init_dyn_loc.get("method") == "ttest_independent_two_sample"
          and init_dyn_loc.get("parameters", {}).get("equal_variance") is True
          and init_dyn_loc.get("parameters", {}).get("alternative") == "two-sided"
          and init_imgs[w.doc_refs["dynamicGraphId"]]["caption"] == "图 1 两组均值"
          and init_imgs[w.doc_refs["frozenGraphId"]]["caption"] == "图 2 两组均值（冻结副本，来源 r1）"
          and init_imgs[w.doc_refs["dynamicGraphId"]]["series"][0]["mean"] == 2.0
          and init_imgs[w.doc_refs["dynamicGraphId"]]["series"][1]["mean"] == 5.0
          and frozen_init["dynamicFieldDisplay"] == "P = 0.02131164113",
          {"dynamicLocate": init_dyn_loc, "frozenLocate": init_frz_loc,
           "captions": [init_imgs[w.doc_refs["dynamicGraphId"]]["caption"],
                        init_imgs[w.doc_refs["frozenGraphId"]]["caption"]]})

    # S1_04: edit B4 3 -> 6, LINK stale then recompute, frozen/distractor/originals intact
    edit = w.edit_b4(6)
    st_after_edit = w.snapshot_state()
    frozen_after_edit = w.frozen_invariants()
    pr2 = w.prism.result_public()
    edit_ok = (
        st_after_edit["grid"]["B4"] == 6
        and st_after_edit["grid"]["distractorB4"] == 30
        and edit["link"]["staleBefore"] is True
        and edit["link"]["submitted"].get("status") == "succeeded"
        and edit["link"]["submitted"].get("applied") is True
        and edit["link"]["nodeAfter"]["stale"] is False
        and edit["link"]["nodeAfter"]["value"]["pValue"] is not None
        and close(pr2["values"]["pValue"], 0.28786413473)
        and close(pr2["values"]["pValue"], 0.2878641347266906)
        and pr2["values"]["mean1"] == 3.0 and pr2["values"]["mean2"] == 5.0
        and pr2["values"]["df"] == 4 and close(pr2["values"]["t"], -1.224744871391589)
        and pr2["resultVersion"] == "r2"
        and w.originals_unchanged() is True and w.distractor_unchanged() is True
        and frozen_after_edit["frozenFieldDisplay"] == frozen_init["frozenFieldDisplay"]
        and frozen_after_edit["frozenFieldVersion"] == "r1"
        and st_after_edit["link"]["frozenVersion"] == "r1"
        and st_after_edit["link"]["frozenPValue"] == frozen_init["frozenLinkPValue"]
        and st_after_edit["link"]["frozenFrozen"] is True
        and st_after_edit["link"]["frozenStale"] is False
        and close(w.prism.get_frozen(0)["frozen"]["result"]["values"]["pValue"],
                  0.02131164112875673)
        and edit["doc"]["staleFieldDisplay"] == "P = [待刷新：绑定 r1，源 r2]"
        and edit["doc"]["staleFieldValue"] is None
        and edit["doc"]["staleGraphStale"] is True
        and "待刷新" in edit["doc"]["staleGraphCaption"]
        and edit["doc"]["refreshFieldsUpdated"] == 1
        and edit["doc"]["refreshImagesUpdated"] == 1
        and edit["doc"]["freshFieldDisplay"] == "P = 0.28786413473"
        and edit["doc"]["freshFieldVersion"] == "r2"
        and edit["doc"]["freshFieldStale"] is False
        and close(edit["doc"]["freshFieldValue"], pr2["values"]["pValue"])
        and edit["doc"]["freshGraphVersion"] == "r2"
        and edit["doc"]["freshGraphMeans"] == [3.0, 5.0]
        and edit["doc"]["freshGraphStale"] is False
        and edit["doc"]["freshGraphPng"] != init_imgs[w.doc_refs["dynamicGraphId"]]["pngSha256"]
        and edit["doc"]["frozenFieldDisplay"] == frozen_init["frozenFieldDisplay"]
        and edit["doc"]["frozenFieldVersion"] == "r1"
        and edit["doc"]["frozenGraphVersion"] == "r1"
        and edit["doc"]["frozenGraphMeans"] == [2.0, 5.0]
        and edit["doc"]["frozenGraphPng"] == frozen_init["frozenGraphPng"]
        and edit["drafts"]["round"] == 1
        and all(edit["drafts"][k]["draftRev"] == 1 for k in ("grid", "prism", "doc"))
        and not vdef(schema, "RunResult", w.prism.result)
    )
    check("S1_04_edit_b4_6_link_stale_recompute_r2_and_frozen_distractor_originals_intact",
          edit_ok,
          {"gridB4": st_after_edit["grid"]["B4"], "linkStaleBefore": edit["link"]["staleBefore"],
           "linkStatus": edit["link"]["submitted"].get("status"),
           "prismP": pr2["values"]["pValue"], "prismVersion": pr2["resultVersion"],
           "docFresh": edit["doc"]["freshFieldDisplay"], "graphMeans": edit["doc"]["freshGraphMeans"],
           "frozen": edit["doc"]["frozenFieldDisplay"], "originalsUnchanged": w.originals_unchanged()})
    EXTRAS["editB4"] = {
        "grid": edit["gridEdit"], "prism": edit["prismEdit"],
        "link": {"staleBefore": edit["link"]["staleBefore"],
                 "jobId": edit["link"]["job"].get("jobId"),
                 "status": edit["link"]["submitted"].get("status"),
                 "applied": edit["link"]["submitted"].get("applied"),
                 "nodeAfter": edit["link"]["nodeAfter"]},
        "doc": edit["doc"], "drafts": edit["drafts"],
        "stateAfter": {"grid": st_after_edit["grid"], "prism": st_after_edit["prism"],
                       "document": st_after_edit["document"], "link": st_after_edit["link"]},
    }

    # S1_06: undo restores initial values; frozen/distractor/originals unchanged
    undo = w.undo()
    st_undo = w.snapshot_state()
    pr3 = w.prism.result_public()
    undo_ok = (
        st_undo["grid"]["B4"] == 3 and st_undo["grid"]["distractorB4"] == 30
        and close(pr3["values"]["pValue"], 0.02131164113)
        and pr3["resultVersion"] == "r3" and pr3["values"]["mean1"] == 2.0
        and pr3["values"]["mean2"] == 5.0 and pr3["values"]["df"] == 4
        and undo["doc"]["freshFieldDisplay"] == "P = 0.02131164113"
        and undo["doc"]["freshFieldVersion"] == "r3"
        and undo["doc"]["freshGraphMeans"] == [2.0, 5.0]
        and undo["doc"]["freshGraphVersion"] == "r3"
        and undo["doc"]["frozenFieldDisplay"] == frozen_init["frozenFieldDisplay"]
        and undo["doc"]["frozenFieldVersion"] == "r1"
        and undo["doc"]["frozenGraphMeans"] == [2.0, 5.0]
        and undo["doc"]["frozenGraphPng"] == frozen_init["frozenGraphPng"]
        and w.originals_unchanged() and w.distractor_unchanged()
        and st_undo["link"]["frozenVersion"] == "r1"
        and st_undo["link"]["frozenStale"] is False
        and undo["drafts"]["round"] == 2
        and close(w.prism.get_frozen(0)["frozen"]["result"]["values"]["pValue"],
                  0.02131164112875673)
    )
    check("S1_06_undo_restores_initial_values_frozen_distractor_originals_unchanged",
          undo_ok,
          {"gridB4": st_undo["grid"]["B4"], "prismP": pr3["values"]["pValue"],
           "prismVersion": pr3["resultVersion"], "docField": undo["doc"]["freshFieldDisplay"],
           "docVersion": undo["doc"]["freshFieldVersion"],
           "frozen": undo["doc"]["frozenFieldDisplay"],
           "originalsUnchanged": w.originals_unchanged(), "distractorUnchanged": w.distractor_unchanged()})
    EXTRAS["undo"] = {"grid": undo["gridUndo"], "prism": undo["prismUndo"],
                      "doc": undo["doc"], "drafts": undo["drafts"],
                      "stateAfter": {"grid": st_undo["grid"], "prism": st_undo["prism"],
                                     "document": st_undo["document"], "link": st_undo["link"]}}

    # S1_07: redo restores new values and publishes impact plan (only selected targets)
    redo = w.redo()
    st_redo = w.snapshot_state()
    pr4 = w.prism.result_public()
    plan = w.impact_plan()
    final = w.export_final()
    selected_targets = [x["target"] for x in plan["selected"]]
    excluded_targets = [x["target"] for x in plan["excluded"]]
    redo_ok = (
        st_redo["grid"]["B4"] == 6 and st_redo["grid"]["distractorB4"] == 30
        and close(pr4["values"]["pValue"], 0.28786413473)
        and pr4["resultVersion"] == "r4"
        and redo["doc"]["freshFieldDisplay"] == "P = 0.28786413473"
        and redo["doc"]["freshFieldVersion"] == "r4"
        and redo["doc"]["freshGraphMeans"] == [3.0, 5.0]
        and redo["doc"]["freshGraphVersion"] == "r4"
        and redo["doc"]["frozenFieldDisplay"] == frozen_init["frozenFieldDisplay"]
        and redo["doc"]["frozenGraphPng"] == frozen_init["frozenGraphPng"]
        and w.originals_unchanged() and w.distractor_unchanged()
        and selected_targets == ["originals/G1.xlsx", "originals/report.docx"]
        and all(x["changesContent"] and x["currentMatchesBase"] for x in plan["selected"])
        and plan["affected"]["dynamicFieldVersion"] == "r4"
        and plan["affected"]["dynamicGraphVersion"] == "r4"
        and plan["affected"]["prismResultVersion"] == "r4"
        and plan["frozen"]["frozenFieldVersion"] == "r1"
        and plan["frozen"]["frozenGraphVersion"] == "r1"
        and plan["frozen"]["frozenLinkVersion"] == "r1"
        and plan["frozen"]["frozenPrismVersion"] == "r1"
        and "originals/distractor/G1.xlsx" in excluded_targets
        and "originals/distractor/report.docx" in excluded_targets
        and "sandbox/" in excluded_targets
        and "frozen copies" in excluded_targets
        and redo["drafts"]["round"] == 3
        and w.current_store_revisions() == {"grid": "r1", "prism": "r1", "doc": "r1"}
    )
    check("S1_07_redo_restores_new_values_impact_plan_only_selected_targets",
          redo_ok,
          {"gridB4": st_redo["grid"]["B4"], "prismP": pr4["values"]["pValue"],
           "prismVersion": pr4["resultVersion"], "docField": redo["doc"]["freshFieldDisplay"],
           "selected": selected_targets, "excluded": excluded_targets,
           "originalsUnchanged": w.originals_unchanged()})
    EXTRAS["redo"] = {"grid": redo["gridRedo"], "prism": redo["prismRedo"],
                      "doc": redo["doc"], "drafts": redo["drafts"],
                      "stateAfter": {"grid": st_redo["grid"], "prism": st_redo["prism"],
                                     "document": st_redo["document"], "link": st_redo["link"]}}
    EXTRAS["impactPlan"] = plan

    # S1_08: confirm write through IO-01 transaction, backups, receipts, journal
    coord_calls = []

    def coordinator(full_path, rel_path, op):
        coord_calls.append(rel_path)
        op()

    receipt = w.confirm_write("s1-confirm-main", final=final, coordinator=coordinator)
    r_summary = receipt_summary(receipt, w.root)
    backups = list_backups(w.root)
    journal = read_journal(w.root)
    disk_grid = w.originals["grid_main"].read_bytes()
    disk_doc = w.originals["doc_main"].read_bytes()
    confirm_ok = (
        receipt.get("ok") and receipt.get("idempotentReplay") is False
        and receipt.get("status") == "committed"
        and len(receipt.get("items") or []) == 2
        and all(x.get("status") == "replaced" for x in r_summary["items"])
        and all(x["backupMatchesOld"] for x in r_summary["items"])
        and disk_grid == final["grid_bytes"] and disk_doc == final["doc_bytes"]
        and sha_file(w.originals["grid_main"]) == final["grid_sha256"]
        and sha_file(w.originals["doc_main"]) == final["doc_sha256"]
        and coord_calls == ["originals/G1.xlsx", "originals/report.docx"]
        and [e["type"] for e in journal] == ["intent", "item", "item", "confirm"]
        and all(e["chainOk"] for e in journal)
        and len(backups) == 2
        and any(b["sha256"] == w.initial_file_hashes["grid_main"] for b in backups)
        and any(b["sha256"] == w.initial_file_hashes["doc_main"] for b in backups)
        and all(b["modeOctal"] == "0640" for b in backups)
        and w.distractor_unchanged()
        and (w.originals["grid_main"].stat().st_mode & 0o777) == 0o640
        and (w.originals["doc_main"].stat().st_mode & 0o777) == 0o640
        and w.originals["grid_distractor"].read_bytes() != disk_grid
        and w.originals["doc_distractor"].read_bytes() != disk_doc
    )
    check("S1_08_confirm_write_io_transaction_backups_receipts_journal_and_only_selected",
          confirm_ok,
          {"txId": receipt.get("txId"), "items": r_summary["items"],
           "journalTypes": [e["type"] for e in journal], "backups": backups,
           "coordinatorCalls": coord_calls, "distractorUnchanged": w.distractor_unchanged()})

    # S1_09: idempotent replay same key, same payload -> no new writes/backups/journal
    journal_len = len(journal)
    backups_before_replay = list_backups(w.root)
    replay = w.confirm_write("s1-confirm-main", final=final)
    replay_ok = (
        replay.get("ok") and replay.get("idempotentReplay") is True
        and replay.get("txId") == receipt.get("txId")
        and replay.get("items") == receipt.get("items")
        and len(read_journal(w.root)) == journal_len
        and list_backups(w.root) == backups_before_replay
        and w.originals["grid_main"].read_bytes() == final["grid_bytes"]
        and w.originals["doc_main"].read_bytes() == final["doc_bytes"]
        and w.distractor_unchanged()
    )
    check("S1_09_confirm_idempotent_replay_same_receipt_no_extra_writes",
          replay_ok,
          {"txId": replay.get("txId"), "idempotentReplay": replay.get("idempotentReplay"),
           "journalLenStable": len(read_journal(w.root)) == journal_len,
           "backupsStable": list_backups(w.root) == backups_before_replay})
    EXTRAS["confirm"] = {
        "plan": plan, "receipt": r_summary, "replay": {
            "ok": replay.get("ok"), "txId": replay.get("txId"),
            "idempotentReplay": replay.get("idempotentReplay"),
            "journalStable": len(read_journal(w.root)) == journal_len,
            "backupsStable": list_backups(w.root) == backups_before_replay},
        "backups": backups, "journalTypes": [e["type"] for e in journal],
        "coordinatorCalls": coord_calls,
        "targetsNow": {"originals/G1.xlsx": sha_file(w.originals["grid_main"]),
                       "originals/report.docx": sha_file(w.originals["doc_main"])},
        "distractorUnchanged": w.distractor_unchanged(),
    }

    # S1_10: export XLSX/DOCX structure/part verification on confirmed files
    gx = verify_xlsx_export(w.originals["grid_main"].read_bytes(), "G1.xlsx",
                            {"B2": 1, "B3": 2, "B4": 6, "C2": 4, "C3": 5, "C4": 6})
    imgs_final = {g["blockId"]: g for g in w.doc.graph_images()}
    pngs = [imgs_final[w.doc_refs["dynamicGraphId"]]["pngSha256"],
            imgs_final[w.doc_refs["frozenGraphId"]]["pngSha256"]]
    dx = verify_docx_export(w.originals["doc_main"].read_bytes(), expected_texts=[
        "实验档案工作站 S1 合成报告", "P = 0.28786413473",
        "P = 0.02131164113（冻结副本，来源 r1）", "图 1 两组均值",
        "图 2 两组均值（冻结副本，来源 r1）", "表 1 Raw 原始数据表",
        "Raw!B2:B4", "Raw!C2:C4", "实验档案工作站 · S1 合成报告（页眉）"],
        expected_png_hashes=pngs)
    export_ok = (
        gx["zipOk"] and gx["requiredPartsPresent"] and gx["adapterOk"]
        and gx["allExpectedCellsMatch"] and gx["sheetNames"] == ["Raw"]
        and gx["workbookXmlHasRaw"] and gx["sheetXmlHasSheetData"]
        and gx["sha256"] == final["grid_sha256"]
        and dx["zipOk"] and dx["requiredPartsPresent"] and dx["adapterOk"]
        and dx["mediaCount"] == 2 and dx["mediaHashesMatch"] and dx["allExpectedTexts"]
        and dx["documentDrawings"] == 2 and dx["tableRows"] == 4
        and dx["headerHasTitle"] and dx["commentsAuthors"]
        and dx["relsHasImageTargets"]
        and dx["adapterImageCount"] == 2 and dx["adapterTableCount"] == 1
        and dx["adapterHasParagraphTitle"] and dx["adapterHasFrozenText"]
        and dx["sha256"] == final["doc_sha256"]
        and "unverified" in dx["externalWordReopen"]
        and sha_file(w.originals["grid_main"]) == gx["sha256"]
        and sha_file(w.originals["doc_main"]) == dx["sha256"]
    )
    check("S1_10_export_xlsx_docx_zip_parts_xml_structure_and_reopen_adapter_verified",
          export_ok,
          {"xlsx": {"parts": gx["parts"], "sha256": gx["sha256"],
                    "bytes": gx["byteLength"], "cells": gx["cells"]},
           "docx": {"parts": dx["parts"], "sha256": dx["sha256"], "bytes": dx["byteLength"],
                    "drawings": dx["documentDrawings"], "tableRows": dx["tableRows"],
                    "mediaCount": dx["mediaCount"], "mediaHashesMatch": dx["mediaHashesMatch"],
                    "externalWordReopen": dx["externalWordReopen"]}})
    EXTRAS["export"] = {"xlsx": gx, "docx": dx,
                        "confirmedHashes": {"originals/G1.xlsx": sha_file(w.originals["grid_main"]),
                                            "originals/report.docx": sha_file(w.originals["doc_main"])},
                        "note": "ZIP/XML/part and adapter re-read checks only; external Word/WPS/Excel reopen was not run"}

    # S1_11: STORE final revisions, close, reopen from disk, locators/no dangling relations
    commits = w.commit_final_revisions()
    ro = w.close_and_reopen()
    vr = w.validate_reopened(ro)
    reopen_ok = (
        all(commits[k]["committedRevision"] == "r2" and commits[k]["previousRevision"] == "r1"
            and commits[k]["idempotentReplay"] is True and commits[k]["replaySameRevision"]
            for k in ("grid", "prism", "doc"))
        and vr["reopenedGridB4"] == 6 and vr["reopenedGridSnapshotMatches"] is True
        and vr["prismOk"] is True and close(vr["prismPValue"], 0.28786413473)
        and vr["prismMeans"] == [3.0, 5.0] and vr["prismDf"] == 4
        and vr["paramsOk"] is True
        and vr["dynamicFieldDisplay"] == "P = 0.28786413473"
        and vr["dynamicFieldVersion"] == vr["prismResultVersion"] == "r4"
        and vr["dynamicFieldStale"] is False
        and vr["dynamicDigestOk"] is True and vr["dynamicVersionOk"] is True
        and vr["dynamicGraphVersion"] == "r4" and vr["dynamicGraphStale"] is False
        and vr["dynamicGraphMeans"] == [3.0, 5.0]
        and vr["frozenFieldDisplay"] == "P = 0.02131164113（冻结副本，来源 r1）"
        and vr["frozenFieldVersion"] == "r1" and vr["frozenVersionOk"] is True
        and vr["frozenDigestOk"] is True and vr["frozenFieldValue"] is not None
        and close(vr["frozenFieldValue"], 0.02131164112875673)
        and vr["frozenLinkMatches"] is True
        and close(vr["r1PrismPValue"], 0.02131164112875673)
        and vr["frozenPrismVersion"] == "r1"
        and close(vr["frozenPrismPValue"], 0.02131164112875673)
        and vr["locatorsAllResolved"] is True and vr["sourceRefsMatch"] is True
        and vr["sourceRegistryOk"] is True
        and vr["dynamicLocator"].get("sourceRefs") == ["Raw!B2:B4", "Raw!C2:C4"]
        and vr["dynamicLocator"].get("inputVersion") == "r4"
        and vr["frozenLocator"].get("inputVersion") == "r1"
        and vr["dynamicLocator"].get("inputDigest") == vr["dynamicFieldDigest"]
        and vr["frozenLocator"].get("inputDigest") == vr["r1PrismDigest"]
        and vr["frozenGraphVersion"] == "r1" and vr["frozenGraphMeans"] == [2.0, 5.0]
        and vr["graphsDiffer"] is True
        and vr["currentStoreRevisions"] == {"grid": "r2", "prism": "r2", "doc": "r2"}
        and vr["disposedDraftErrorCode"] == "session_disposed"
        and vr["disposedDraftActions"] == ["reconnect"]
        and vr["originalWriteEnabled"] is False and vr["globalOriginalWriteEnabled"] is False
    )
    check("S1_11_store_commit_close_reopen_field_locate_digests_and_no_dangling_relations",
          reopen_ok,
          {"commits": {k: commits[k]["committedRevision"] for k in commits},
           "reopenedB4": vr["reopenedGridB4"], "prismP": vr["prismPValue"],
           "prismVersion": vr["prismResultVersion"],
           "dynamic": {"display": vr["dynamicFieldDisplay"], "version": vr["dynamicFieldVersion"],
                       "digestOk": vr["dynamicDigestOk"], "locator": vr["dynamicLocator"]},
           "frozen": {"display": vr["frozenFieldDisplay"], "version": vr["frozenFieldVersion"],
                      "digestOk": vr["frozenDigestOk"], "linkMatches": vr["frozenLinkMatches"]},
           "locatorsAllResolved": vr["locatorsAllResolved"],
           "currentStoreRevisions": vr["currentStoreRevisions"],
           "disposedDraftError": [vr["disposedDraftErrorCode"], vr["disposedDraftActions"]]})
    EXTRAS["reopen"] = {"commits": commits, "checks": vr}

    # S1_12: external modification conflict rejects whole batch and never overwrites
    wc = S1Workflow(workdir / "s1-conflict")
    wc.edit_b4(6)
    final_c = wc.export_final()
    plan_c = wc.impact_plan(final_c)
    grid_before = sha_file(wc.originals["grid_main"])
    external_bytes = b"EXTERNAL-REPORT-MODIFIED-BY-OTHER-PROCESS\n"
    wc.originals["doc_main"].write_bytes(external_bytes)
    ext_hash = sha_file(wc.originals["doc_main"])
    conflict = wc.confirm_write("s1-conflict-key", final=final_c)
    err = conflict.get("error") or {}
    hint = recovery_hint(conflict)
    after_grid = sha_file(wc.originals["grid_main"])
    after_doc = wc.originals["doc_main"].read_bytes()
    conflict_ok = (
        conflict.get("ok") is False and err.get("code") == "fingerprint_mismatch"
        and err.get("recoverable") is True
        and err.get("actions") == ["compare", "reload", "saveAs"]
        and not vdef(schema, "ErrorResponse", conflict)
        and after_grid == grid_before
        and after_doc == external_bytes and sha_file(wc.originals["doc_main"]) == ext_hash
        and not (wc.root / ".labarchive_txn").exists()
        and list_backups(wc.root) == []
        and wc.distractor_unchanged()
        and "compare" in hint["actions"] and "reload" in hint["actions"]
        and "saveAs" in hint["actions"] and bool(hint["hint"])
    )
    check("S1_12_external_modification_conflict_rejects_batch_no_overwrite_no_side_effects",
          conflict_ok,
          {"error": {"code": err.get("code"), "reason": err.get("reason"),
                     "recoverable": err.get("recoverable"), "actions": err.get("actions")},
           "hint": hint["hint"], "gridPreserved": after_grid == grid_before,
           "externalReportPreserved": after_doc == external_bytes,
           "backups": list_backups(wc.root),
           "journalExists": (wc.root / ".labarchive_txn").exists()})
    EXTRAS["conflict"] = {
        "error": {"code": err.get("code"), "reason": err.get("reason"),
                  "recoverable": err.get("recoverable"), "actions": err.get("actions"),
                  "message": err.get("message")},
        "hint": hint, "planTargets": [x["target"] for x in plan_c["selected"]],
        "gridPreserved": after_grid == grid_before,
        "externalReportPreserved": after_doc == external_bytes,
        "backups": list_backups(wc.root),
        "journalExists": (wc.root / ".labarchive_txn").exists(),
    }
    EXTRAS["s1InitialState"] = init_state


# =========================================================================
# T01: same-name four panes integration subset (real GridSession + STORE drafts)
# =========================================================================
def run_t01(schema, workdir: Path):
    base = workdir / "t01"
    (base / "dirA").mkdir(parents=True, exist_ok=True)
    (base / "dirB").mkdir(parents=True, exist_ok=True)
    seed_a = build_workbook_session((1, 2, 3), (4, 5, 6), display_name="G1.xlsx",
                                    asset_id="asset:seed:t01a", session_id="seed-t01a")
    seed_b = build_workbook_session((10, 20, 30), (40, 50, 60), display_name="G1.xlsx",
                                    asset_id="asset:seed:t01b", session_id="seed-t01b")
    xa = serialize_xlsx(seed_a.snapshot(), "xlsx")
    xb = serialize_xlsx(seed_b.snapshot(), "xlsx")
    pa = base / "dirA" / "G1.xlsx"
    pb = base / "dirB" / "G1.xlsx"
    pa.write_bytes(xa["bytes"])
    pb.write_bytes(xb["bytes"])
    pa.chmod(0o640)
    pb.chmod(0o640)
    ha, hb = sha_file(pa), sha_file(pb)
    store = ProjectStore(base / "sandbox", clock=lambda: "2026-12-16T15:00:00Z")
    store.register_asset("dirA/G1.xlsx", content=seed_a.workbook.snapshot_json(),
                         format="grid.workbook.v1", title="G1.xlsx", fingerprint=ha,
                         asset_id="asset:grid:t01-a")
    store.register_asset("dirB/G1.xlsx", content=seed_b.workbook.snapshot_json(),
                         format="grid.workbook.v1", title="G1.xlsx", fingerprint=hb,
                         asset_id="asset:grid:t01-b")
    ga = GridSession.open_from_store(store, "asset:grid:t01-a", workbook_id="t01-a",
                                     display_name="G1.xlsx", session_id="t01-a")
    gb = GridSession.open_from_store(store, "asset:grid:t01-b", workbook_id="t01-b",
                                     display_name="G1.xlsx", session_id="t01-b")
    ed_a = GridPaneEditor(ga, "sess-t01-a", cell="A2", persist=make_persist(ga, "t01-a"))
    ed_b = GridPaneEditor(gb, "sess-t01-b", cell="A2", persist=make_persist(gb, "t01-b"))
    shell = WorkbenchShell()
    shell.register_session("sess-t01-a", ed_a)
    shell.register_session("sess-t01-b", ed_b)
    panes = []
    for pid, sid in (("pA1", "sess-t01-a"), ("pB1", "sess-t01-b"),
                     ("pA2", "sess-t01-a"), ("pB2", "sess-t01-b")):
        res = shell.open_pane(sid, pane_id=pid, title="G1.xlsx")
        if not res.get("ok"):
            raise RuntimeError("open_pane failed: " + str(res))
        panes.append(pid)
    host = HeadlessHost(shell)
    sess_of_pane = {"pA1": "a", "pA2": "a", "pB1": "b", "pB2": "b"}
    editors = {"a": ed_a, "b": ed_b}
    sessions = {"a": ga, "b": gb}
    tokens = {"a": [], "b": []}
    redo_stack = {"a": [], "b": []}

    def expected(side):
        return "".join(tokens[side])

    all_titles = [shell.layout.get(p).title for p in panes]
    focus_fail = cross_write = lost_chars = edit_errors = 0
    save_errors = undo_errors = redo_errors = 0
    edits = saves = undos = redos = 0
    rounds = []
    disk_unchanged_all = True
    for r in range(12):
        slot = r % 4
        pane = panes[slot]
        side = sess_of_pane[pane]
        other = "b" if side == "a" else "a"
        f = host.press_key(str(slot + 1), ["Alt"])
        if not (f.get("ok") and shell.focus_state()["focusedPaneId"] == pane
                and shell.focus_state()["focusVisible"] is True):
            focus_fail += 1
        token = "[%02d]" % r
        res = host.type_text(token)
        edits += 1
        if not res.get("ok"):
            edit_errors += 1
        tokens[side].append(token)
        redo_stack[side] = []
        if editors[side].content() != expected(side):
            lost_chars += 1
        if editors[other].content() != expected(other):
            cross_write += 1
        # both views of the focused session read the same authoritative content
        for p in panes:
            if sess_of_pane[p] == side and shell.view_info(p).get("content") != expected(side):
                cross_write += 1
            if sess_of_pane[p] == other and shell.view_info(p).get("content") != expected(other):
                cross_write += 1
        # save every 4th round's token (r=2,6,10)
        if r % 4 == 2:
            before_counts = {s: editors[s].save_count for s in ("a", "b")}
            before_revs = {s: store.session_info(sessions[s].store_session_id).get("draftRev")
                           for s in ("a", "b")}
            sres = host.press_key("s", ["Mod"])
            saves += 1
            if not (sres.get("ok") and sres.get("sessionId") == ("sess-t01-" + side)
                    and editors[side].save_count == before_counts[side] + 1
                    and editors[other].save_count == before_counts[other]
                    and store.session_info(sessions[side].store_session_id).get("draftRev")
                    > before_revs[side]
                    and store.session_info(sessions[other].store_session_id).get("draftRev")
                    == before_revs[other]):
                save_errors += 1
        # undo then redo on r=5,11
        if r % 3 == 2:
            tok = tokens[side].pop()
            redo_stack[side].append(tok)
            u = host.press_key("z", ["Mod"])
            undos += 1
            if not (u.get("ok") and editors[side].content() == expected(side)
                    and editors[other].content() == expected(other)):
                undo_errors += 1
            if r % 6 == 5:
                tok2 = redo_stack[side].pop()
                tokens[side].append(tok2)
                rd = host.press_key("z", ["Mod", "Shift"])
                redos += 1
                if not (rd.get("ok") and editors[side].content() == expected(side)
                        and editors[other].content() == expected(other)):
                    redo_errors += 1
        if sha_file(pa) != ha or sha_file(pb) != hb:
            disk_unchanged_all = False
        rounds.append({"r": r, "pane": pane, "side": side, "a": expected("a"),
                       "b": expected("b")})
    focus_fail_all = focus_fail
    check("T01_01_same_name_four_panes_focus_keyboard_and_zero_cross_write",
          len(panes) == 4 and all_titles == ["G1.xlsx"] * 4
          and len(shell.layout) == 4 and focus_fail == 0 and cross_write == 0
          and lost_chars == 0 and edit_errors == 0
          and ed_a.display_name == ed_b.display_name == "G1.xlsx",
          {"panes": panes, "titles": all_titles, "rounds": 12,
           "focusFailures": focus_fail, "crossWrites": cross_write,
           "lostChars": lost_chars, "editErrors": edit_errors,
           "finalA": expected("a"), "finalB": expected("b")})
    check("T01_02_save_undo_redo_only_focused_session_originals_untouched",
          saves == 3 and undos == 4 and redos == 2
          and save_errors == 0 and undo_errors == 0 and redo_errors == 0
          and disk_unchanged_all and sha_file(pa) == ha and sha_file(pb) == hb
          and ed_a.saved_revision >= 0 and ed_b.saved_revision >= 0,
          {"edits": edits, "saves": saves, "undos": undos, "redos": redos,
           "saveErrors": save_errors, "undoErrors": undo_errors, "redoErrors": redo_errors,
           "originalsUnchanged": sha_file(pa) == ha and sha_file(pb) == hb,
           "saveCounts": {"a": ed_a.save_count, "b": ed_b.save_count}})
    # close focused pA1 -> compaction, subscribers drop, session retained; edit on pA2; reopen via Mod+T
    host.press_key("1", ["Alt"])
    close_res = host.press_key("w", ["Mod"])
    order_after_close = shell.pane_order()
    focus_after_close = shell.focus_state()["focusedPaneId"]
    focus_visible_after_close = shell.focus_state()["focusVisible"]
    subs_after_close = {"a": ed_a.subscriber_count(), "b": ed_b.subscriber_count()}
    host.press_key("2", ["Alt"])  # now pA2 is slot 2? order [pB1,pA2,pB2] so slot 2 = pA2
    typed_after_close = host.type_text("[closed-view]")
    tokens["a"].append("[closed-view]")
    after_close_content_ok = (ed_a.content() == expected("a")
                              and ed_b.content() == expected("b"))
    reopen_res = host.press_key("t", ["Mod"])
    order_after_reopen = shell.pane_order()
    reopened_pane = order_after_reopen[-1] if order_after_reopen else None
    reopened_info = shell.view_info(reopened_pane) if reopened_pane else {}
    subs_after_reopen = {"a": ed_a.subscriber_count(), "b": ed_b.subscriber_count()}
    host.type_text("[reopened]")
    tokens["a"].append("[reopened]")
    edited_after_reopen_ok = (ed_a.content() == expected("a")
                              and ed_b.content() == expected("b"))
    t01_ok3 = (
        close_res.get("ok") and order_after_close == ["pB1", "pA2", "pB2"]
        and focus_after_close == "pB1" and focus_visible_after_close is True
        and subs_after_close == {"a": 1, "b": 2}
        and typed_after_close.get("ok") and after_close_content_ok
        and reopened_pane is not None and reopened_pane not in ("pB1", "pA2", "pB2")
        and order_after_reopen == ["pB1", "pA2", "pB2", reopened_pane]
        and reopen_res.get("ok") and reopen_res.get("reopenedSessionId") == "sess-t01-a"
        and reopened_info.get("sessionId") == "sess-t01-a"
        and reopened_info.get("title") == "G1.xlsx"
        and reopened_info.get("content") == "".join(tokens["a"][:-1])
        and subs_after_reopen == {"a": 2, "b": 2}
        and after_close_content_ok and edited_after_reopen_ok
        and sha_file(pa) == ha and sha_file(pb) == hb
    )
    check("T01_03_close_compacts_focus_subs_and_mod_t_reopen_reads_current",
          t01_ok3,
          {"orderAfterClose": order_after_close, "focusAfterClose": focus_after_close,
           "subsAfterClose": subs_after_close, "orderAfterReopen": order_after_reopen,
           "reopenedSession": reopen_res.get("reopenedSessionId"),
           "reopenedContent": reopened_info.get("content"),
           "subsAfterReopen": subs_after_reopen,
           "originalsUnchanged": sha_file(pa) == ha and sha_file(pb) == hb})
    EXTRAS["t01"] = {
        "panes": panes, "titles": all_titles, "rounds": 12,
        "edits": edits, "saves": saves, "undos": undos, "redos": redos,
        "focusFailures": focus_fail_all, "crossWrites": cross_write,
        "lostChars": lost_chars, "saveErrors": save_errors,
        "undoErrors": undo_errors, "redoErrors": redo_errors,
        "roundsSummary": rounds,
        "closeReopen": {
            "orderAfterClose": order_after_close, "focusAfterClose": focus_after_close,
            "subsAfterClose": subs_after_close, "orderAfterReopen": order_after_reopen,
            "reopenedPane": reopened_pane, "reopenedSession": reopen_res.get("reopenedSessionId"),
            "subsAfterReopen": subs_after_reopen, "originalsUnchanged": sha_file(pa) == ha and sha_file(pb) == hb,
        },
        "fileHashes": {"dirA/G1.xlsx": ha, "dirB/G1.xlsx": hb},
    }


# =========================================================================
# T02: 20 changes + out-of-order results + duplicates + unrelated untouched
# =========================================================================
def run_t02(schema, workdir: Path):
    w = S1Workflow(workdir / "t02")
    eng = w.link_engine
    # unrelated pair in the same link engine must never be recomputed
    eng.add_node("unrelated:source", {"v": 7}, kind="value", asset_id="asset:unrelated")
    eng.add_node("unrelated:analysis", {"pValue": 0.5}, kind="analysis", asset_id="asset:unrelated")
    eng.add_link("unrelated:source", "unrelated:analysis", mode="reference")
    unrelated_before = eng.node_state("unrelated:analysis")
    doc_snapshot_before_edits = w.doc.snapshot_json()
    applied_before = eng.applied_result_count
    stale_before = eng.stale_result_count
    dup_before = eng.duplicate_result_count
    values = [4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 6]
    pending = []
    for i, val in enumerate(values):
        g = w.grid.edit_cell("B4", str(val))
        if not g.get("ok"):
            raise RuntimeError("T02 grid edit failed: " + str(g))
        stale_now = eng.node_state("analysis:s1").get("stale")
        job = eng.begin_recompute("analysis:s1", params=w.prism.parameters,
                                  engine_name="labarchive.workers.stats", seed=i)
        pe = w.prism.set_cell("B", 4, str(val))
        if not (job.get("ok") and pe.get("ok") and pe.get("analysisStatus") == "succeeded"):
            raise RuntimeError("T02 recompute build failed: %s %s" % (job, pe))
        pending.append({
            "index": i, "value": val, "job": job, "staleBeforeSubmit": bool(stale_now),
            "summary": result_summary(w.prism),
            "prismP": w.prism.result_public()["values"]["pValue"],
            "prismVersion": w.prism.result_public()["resultVersion"],
        })
    # out-of-order submissions: all older jobs arrive after later edits (stale), latest last
    order = [0, 5, 10, 15, 12, 3, 18, 7, 2, 8, 14, 17, 11, 6, 4, 16, 13, 9, 1, 19]
    submit_results = {}
    stale_applied_false = 0
    for idx in order:
        item = pending[idx]
        res = eng.submit_result(item["job"]["runId"], item["summary"],
                                result_id="t02-run-%02d" % idx)
        submit_results[idx] = res
        if idx != 19:
            if (res.get("ok") and res.get("status") == "stale" and res.get("applied") is False
                    and res.get("historyOnly") is True):
                stale_applied_false += 1
    latest = submit_results[19]
    node_after_latest = eng.node_state("analysis:s1")
    events_before_dups = len(eng.events)
    version_before_dups = node_after_latest.get("version")
    dup_latest = eng.submit_result(pending[19]["job"]["runId"], pending[19]["summary"],
                                   result_id="t02-run-19")
    dup_old = eng.submit_result(pending[0]["job"]["runId"], pending[0]["summary"],
                                result_id="t02-run-00")
    events_after_dups = len(eng.events)
    node_after_dups = eng.node_state("analysis:s1")
    # duplicate event replay in EventReplayer
    replayer = EventReplayer("demo-s1-links")
    unique_events = list(eng.events)
    first_pass = replayer.ingest_all(unique_events)
    second_pass = replayer.ingest_all(unique_events[-5:])
    dup_replay_count = replayer.duplicates
    replayer_no_gap = not replayer.needs_snapshot and not replayer.gaps
    # publish latest legal result once to document; frozen/unrelated must stay untouched
    doc_snapshot_before_publish = w.doc.snapshot_json()
    doc_version_before_publish = w.doc.document_version
    doc_pub = w.publish_and_refresh_doc()
    pr_final = w.prism.result_public()
    frozen_after = w.frozen_invariants()
    frozen_init_png = EXTRAS["frozenInitial"]["frozenGraphPng"]
    unrelated_after = eng.node_state("unrelated:analysis")
    # document was untouched during the 20 grid/prism edits, then one publish+refresh step
    doc_version_after_publish = w.doc.document_version
    doc_version_before_seq = int(doc_version_before_publish.lstrip("r"))
    doc_version_after_seq = int(doc_version_after_publish.lstrip("r"))
    doc_version_monotonic = (doc_version_after_seq == doc_version_before_seq + 2)
    doc_untouched_during_edits = (doc_snapshot_before_edits == doc_snapshot_before_publish)
    t02_ok1 = (
        len(pending) == 20 and w.grid.cell_value("B4", "Raw") == 6
        and close(pr_final["values"]["pValue"], 0.28786413473)
        and pr_final["resultVersion"] == "r21"
        and all(p["staleBeforeSubmit"] is True for p in pending)
        and stale_applied_false == 19
        and latest.get("ok") and latest.get("status") == "succeeded"
        and latest.get("applied") is True
        and node_after_latest.get("stale") is False
        and close(node_after_latest.get("value", {}).get("pValue"), pr_final["values"]["pValue"])
        and eng.applied_result_count - applied_before == 1
        and eng.stale_result_count - stale_before == 19
        and node_after_latest.get("lastAppliedRunId") == pending[19]["job"]["runId"]
    )
    check("T02_01_20_sequential_edits_out_of_order_results_only_latest_applied",
          t02_ok1,
          {"edits": 20, "latestGridB4": w.grid.cell_value("B4", "Raw"),
           "finalPrismP": pr_final["values"]["pValue"],
           "prismVersion": pr_final["resultVersion"],
           "oldJobsStale": stale_applied_false, "newAppliedDelta":
               eng.applied_result_count - applied_before,
           "staleDelta": eng.stale_result_count - stale_before,
           "lastAppliedRunId": node_after_latest.get("lastAppliedRunId")})
    t02_ok2 = (
        dup_latest.get("duplicateIgnored") is True and dup_latest.get("ok") is True
        and dup_latest.get("applied") is False
        and dup_old.get("duplicateIgnored") is True and dup_old.get("applied") is False
        and len(eng.events) == events_before_dups
        and node_after_dups.get("version") == version_before_dups
        and eng.applied_result_count - applied_before == 1
        and dup_replay_count == 5 and replayer_no_gap
        and len(replayer.applied) == len(unique_events)
        and all(x.get("accepted") is True for x in first_pass)
        and all(x.get("duplicate") is True for x in second_pass)
    )
    check("T02_02_duplicate_results_and_events_ignored_no_duplicate_writes",
          t02_ok2,
          {"duplicateLatest": {"duplicateIgnored": dup_latest.get("duplicateIgnored"),
                               "applied": dup_latest.get("applied")},
           "duplicateOld": {"duplicateIgnored": dup_old.get("duplicateIgnored"),
                            "applied": dup_old.get("applied")},
           "eventsStable": len(eng.events) == events_before_dups,
           "nodeVersionStable": node_after_dups.get("version") == version_before_dups,
           "replayerDuplicates": dup_replay_count,
           "replayerApplied": len(replayer.applied), "replayerNoGap": replayer_no_gap})
    t02_ok3 = (
        doc_pub["freshFieldDisplay"] == "P = 0.28786413473"
        and doc_pub["freshFieldVersion"] == "r21"
        and doc_pub["freshFieldStale"] is False
        and doc_pub["freshGraphVersion"] == "r21"
        and doc_pub["freshGraphMeans"] == [3.0, 5.0]
        and doc_untouched_during_edits is True and doc_version_monotonic is True
        and frozen_after["frozenFieldDisplay"] == "P = 0.02131164113（冻结副本，来源 r1）"
        and frozen_after["frozenFieldVersion"] == "r1"
        and frozen_after["frozenGraphPng"] == frozen_init_png
        and frozen_after["frozenLinkVersion"] == "r1"
        and frozen_after["frozenPrismPValue"] is not None
        and close(frozen_after["frozenPrismPValue"], 0.02131164112875673)
        and unrelated_after.get("computeCount") == 0
        and unrelated_after.get("value") == unrelated_before.get("value")
        and unrelated_after.get("version") == unrelated_before.get("version")
        and unrelated_after.get("stale") is False
        and w.distractor_unchanged() and w.originals_unchanged()
    )
    check("T02_03_document_only_latest_legal_result_frozen_unrelated_distractor_untouched",
          t02_ok3,
          {"docField": doc_pub["freshFieldDisplay"], "docFieldVersion": doc_pub["freshFieldVersion"],
           "docVersionBeforePublish": doc_version_before_publish,
           "docVersionAfterPublish": doc_version_after_publish,
           "docVersionMonotonic": doc_version_monotonic,
           "docUntouchedDuringEdits": doc_untouched_during_edits,
           "frozen": frozen_after["frozenFieldDisplay"],
           "unrelatedComputeCount": unrelated_after.get("computeCount"),
           "unrelatedVersion": unrelated_after.get("version"),
           "distractorUnchanged": w.distractor_unchanged(),
           "originalsUnchanged": w.originals_unchanged()})
    EXTRAS["t02"] = {
        "edits": 20, "values": values, "finalGridB4": w.grid.cell_value("B4", "Raw"),
        "finalPrismVersion": pr_final["resultVersion"],
        "finalPrismP": pr_final["values"]["pValue"],
        "finalPrismMeans": [pr_final["values"]["mean1"], pr_final["values"]["mean2"]],
        "oldJobsStale": stale_applied_false, "submitOrder": order,
        "latestRunId": pending[19]["job"]["runId"],
        "appliedDelta": eng.applied_result_count - applied_before,
        "staleDelta": eng.stale_result_count - stale_before,
        "duplicateDelta": eng.duplicate_result_count - dup_before,
        "nodeHistoryCount": node_after_dups.get("historyCount"),
        "duplicates": {"latest": dup_latest.get("duplicateIgnored"),
                       "old": dup_old.get("duplicateIgnored"),
                       "eventsStable": len(eng.events) == events_before_dups,
                       "replayerDuplicates": dup_replay_count,
                       "replayerNoGap": replayer_no_gap},
        "document": {"freshFieldDisplay": doc_pub["freshFieldDisplay"],
                     "freshFieldVersion": doc_pub["freshFieldVersion"],
                     "freshGraphVersion": doc_pub["freshGraphVersion"],
                     "freshGraphMeans": doc_pub["freshGraphMeans"],
                     "docVersionBeforePublish": doc_version_before_publish,
                     "docVersionAfterPublish": doc_version_after_publish,
                     "docVersionMonotonic": doc_version_monotonic,
                     "docUntouchedDuringEdits": doc_untouched_during_edits},
        "frozen": frozen_after,
        "unrelated": {"computeCount": unrelated_after.get("computeCount"),
                      "version": unrelated_after.get("version"),
                      "value": unrelated_after.get("value")},
        "distractorUnchanged": w.distractor_unchanged(),
        "originalsUnchanged": w.originals_unchanged(),
    }


# =========================================================================
# T03: cycle, delete column/invalidation/rebind, external change conflict
# =========================================================================
def run_t03(schema, workdir: Path):
    # 1) cross-workbook formula cycle via GridLinkHub/LinkEngine -> concrete path, atomic
    base = workdir / "t03-cycle"
    base.mkdir(parents=True, exist_ok=True)
    eng = LinkEngine("t03-cycle-links")
    hub = GridLinkHub(eng)
    src = GridSession("t03-src", asset_id="asset:t03:src", display_name="cycle-src.xlsx",
                      session_id="t03-src", link_hub=hub, sheet_name="Raw")
    dst = GridSession("t03-dst", asset_id="asset:t03:dst", display_name="cycle-dst.xlsx",
                      session_id="t03-dst", link_hub=hub, sheet_name="Raw")
    hub.bind_alias("cycle-src.xlsx", "asset:t03:src")
    hub.bind_alias("cycle-dst.xlsx", "asset:t03:dst")
    for sess in (src, dst):
        sess.set_cell_value("B2", 1, "number")
        sess.set_cell_value("B3", 2, "number")
        sess.set_cell_value("B4", 3, "number")
    formula = dst.edit_cell("D2", "=SUM([cycle-src.xlsx]Raw!B2:B4)")
    links_before = len(eng.graph.links)
    events_before = len(eng.events)
    src_before = src.snapshot()
    dst_before = dst.snapshot()
    cyc = src.edit_cell("B3", "=[cycle-dst.xlsx]Raw!D2")
    path = (cyc.get("error") or {}).get("details", {}).get("path")
    cyc_ok = (
        formula.get("ok") and cyc.get("ok") is False
        and cyc["error"]["code"] == "cycle_detected"
        and isinstance(path, list) and len(path) >= 3 and path[0] == path[-1]
        and "asset:t03:src:Raw!B3" in path and "asset:t03:dst:Raw!D2" in path
        and not vdef(schema, "ErrorResponse", cyc)
        and len(eng.graph.links) == links_before
        and len(eng.events) == events_before
        and src.snapshot() == src_before and dst.snapshot() == dst_before
    )
    check("T03_01_cycle_detected_concrete_path_atomic_rollback_no_blind_link",
          cyc_ok,
          {"cyclePath": path, "linksStable": len(eng.graph.links) == links_before,
           "eventsStable": len(eng.events) == events_before,
           "errorCode": cyc.get("error", {}).get("code")})

    # 2) deleted column invalidates linked chain; late result rejected; explicit rebind needed
    w = S1Workflow(workdir / "t03-main")
    # add a document-facing field node linked from analysis to model a downstream consumer
    w.link_engine.add_node("field:pValue", {"value": 0.02131164113}, kind="field",
                           asset_id="asset:doc:S1-main")
    add_fld_link = w.link_engine.add_link("analysis:s1", "field:pValue", mode="reference")
    source_node = "%s:Raw!B4" % w.grid.asset_id
    # open a job before invalidation so its late result can be tested
    job_before = w.link_engine.begin_recompute(
        "analysis:s1", params=w.prism.parameters, engine_name="labarchive.workers.stats", seed=0)
    node_before_inv = w.link_engine.node_state("analysis:s1")
    frozen_before = w.link_engine.node_state("analysis:s1:frozen")
    inv = w.link_engine.invalidate(
        source_node, "column_deleted",
        details={"deletedColumn": "B", "selector": "Raw!B2:B4"},
        candidates=["Raw!C2:C4"])
    node_after_inv = w.link_engine.node_state("analysis:s1")
    field_after_inv = w.link_engine.node_state("field:pValue")
    resolved = w.link_engine.resolve("analysis:s1")
    recompute_after = w.link_engine.begin_recompute("analysis:s1")
    late = w.link_engine.submit_result(job_before["runId"], result_summary(w.prism),
                                       result_id="late-after-invalidated")
    node_after_late = w.link_engine.node_state("analysis:s1")
    frozen_after_inv = w.link_engine.node_state("analysis:s1:frozen")
    upgrade_fail = w.link_engine.upgrade_frozen("analysis:s1:frozen", "user", "while invalidated")
    reb = w.link_engine.rebind_node(
        source_node, new_selector={"kind": "sheet.range", "sheet": "Raw", "range": "B2:B4"},
        new_fingerprint="sha256:" + "b" * 64, note="user reselected after column deletion")
    node_after_rebind = w.link_engine.node_state("analysis:s1")
    inv_ok = (
        add_fld_link.get("ok") and inv.get("ok") and inv.get("invalidated") is True
        and "analysis:s1" in inv.get("affected", [])
        and "field:pValue" in inv.get("affected", [])
        and "analysis:s1:frozen" not in inv.get("affected", [])
        and node_after_inv.get("invalidated", {}).get("reason") == "column_deleted"
        and field_after_inv.get("invalidated", {}).get("reason") == "column_deleted"
        and node_before_inv.get("stale") is False and node_after_inv.get("stale") is True
        and resolved.get("ok") is False and resolved["error"]["code"] == "ref_invalidated"
        and resolved["error"]["recoverable"] is True
        and resolved["error"]["actions"] == ["compare", "reload", "reselect"]
        and recompute_after.get("ok") is False
        and recompute_after["error"]["code"] == "ref_invalidated"
        and late.get("ok") and late.get("status") == "stale"
        and late.get("applied") is False and late.get("historyOnly") is True
        and node_after_late.get("version") == node_after_inv.get("version")
        and node_after_late.get("value") == node_after_inv.get("value")
        and frozen_after_inv.get("value") == frozen_before.get("value")
        and frozen_after_inv.get("stale") is False
        and frozen_after_inv.get("invalidated") is None
        and upgrade_fail.get("ok") is False
        and upgrade_fail["error"]["code"] == "ref_invalidated"
        and reb.get("ok") and reb.get("rebound") is True
        and reb["audit"]["type"] == "rebind"
        and node_after_rebind.get("invalidated") is None
        and "analysis:s1" in reb.get("affected", [])
        and node_after_rebind.get("stale") is True
        and not vdef(schema, "ErrorResponse", resolved)
        and not vdef(schema, "ErrorResponse", upgrade_fail)
    )
    check("T03_02_delete_column_invalidates_chain_stops_late_result_requires_explicit_rebind",
          inv_ok,
          {"deletedNode": source_node, "affected": inv.get("affected"),
           "invalidatedReason": node_after_inv.get("invalidated", {}).get("reason"),
           "resolveError": resolved.get("error", {}).get("code"),
           "lateResult": {"status": late.get("status"), "applied": late.get("applied"),
                          "historyOnly": late.get("historyOnly")},
           "frozenPreserved": frozen_after_inv.get("value") == frozen_before.get("value"),
           "upgradeError": upgrade_fail.get("error", {}).get("code"),
           "rebindAuditSeq": reb.get("audit", {}).get("seq")})

    # 3) external rename/change: conflict reported, non-frozen invalidated, frozen survives
    old_fp = w.original_snapshots["grid_main"]["fingerprint"]
    new_fp = "sha256:" + "e" * 64
    ext = w.link_engine.report_external_change(
        "asset:grid:G1-main", new_fp, locator="originals/G1-renamed.xlsx",
        old_fingerprint=old_fp)
    # source still invalidated? report_external_change invalidates all non-frozen nodes of asset
    src_res = w.link_engine.resolve(source_node)
    frozen_link_after_ext = w.link_engine.node_state("analysis:s1:frozen")
    frozen_doc_after_ext = w.frozen_invariants()
    ext_ok = (
        ext.get("ok") and ext.get("overwritten") is False
        and ext["conflict"]["oldFingerprint"] == old_fp
        and ext["conflict"]["newFingerprint"] == new_fp
        and ext["conflict"]["locator"] == "originals/G1-renamed.xlsx"
        and ext.get("affectedCount", 0) >= 1
        and source_node in ext.get("affected", [])
        and "analysis:s1" in ext.get("affected", [])
        and "analysis:s1:frozen" not in ext.get("affected", [])
        and src_res.get("ok") is False and src_res["error"]["code"] == "ref_invalidated"
        and src_res["error"]["recoverable"] is True
        and "compare" in src_res["error"]["actions"]
        and "reload" in src_res["error"]["actions"]
        and "reselect" in src_res["error"]["actions"]
        and frozen_link_after_ext.get("invalidated") is None
        and frozen_link_after_ext.get("value") == frozen_before.get("value")
        and frozen_link_after_ext.get("stale") is False
        and frozen_doc_after_ext["frozenFieldDisplay"] == "P = 0.02131164113（冻结副本，来源 r1）"
        and w.originals_unchanged() is True
        and not vdef(schema, "ErrorResponse", src_res)
    )
    check("T03_03_external_change_reports_conflict_no_overwrite_frozen_survives",
          ext_ok,
          {"conflict": ext.get("conflict"), "affectedCount": ext.get("affectedCount"),
           "sourceError": src_res.get("error", {}).get("code"),
           "frozenStale": frozen_link_after_ext.get("stale"),
           "frozenValue": frozen_link_after_ext.get("value", {}).get("pValue"),
           "originalsUnchanged": w.originals_unchanged()})
    EXTRAS["t03"] = {
        "cycle": {"rejected": cyc.get("error", {}).get("code"), "path": path,
                  "linksStable": len(eng.graph.links) == links_before,
                  "eventsStable": len(eng.events) == events_before},
        "deletedColumn": {
            "invalidateAffected": inv.get("affected"),
            "invalidatedReason": node_after_inv.get("invalidated", {}).get("reason"),
            "resolveError": resolved.get("error", {}).get("code"),
            "lateResult": {"status": late.get("status"), "applied": late.get("applied"),
                           "historyOnly": late.get("historyOnly")},
            "frozenPreserved": frozen_after_inv.get("value") == frozen_before.get("value"),
            "upgradeError": upgrade_fail.get("error", {}).get("code"),
            "rebind": {"ok": reb.get("ok"), "auditType": reb.get("audit", {}).get("type"),
                       "auditSeq": reb.get("audit", {}).get("seq"),
                       "affected": reb.get("affected")}},
        "externalChange": {
            "conflict": ext.get("conflict"), "overwritten": ext.get("overwritten"),
            "affected": ext.get("affected"), "affectedCount": ext.get("affectedCount"),
            "sourceError": src_res.get("error", {}).get("code"),
            "sourceActions": src_res.get("error", {}).get("actions"),
            "frozenStale": frozen_link_after_ext.get("stale"),
            "frozenInvalidated": frozen_link_after_ext.get("invalidated"),
            "frozenValue": frozen_link_after_ext.get("value")},
    }


# =========================================================================
# T04: prepare / replace / log_confirm crash injection x10 + unsafe recovery
# =========================================================================
def run_t04(schema, workdir: Path):
    tmpl = S1Workflow(workdir / "t04-template")
    tmpl.edit_b4(6)
    tmpl.undo()
    tmpl.redo()
    final = tmpl.export_final()
    old_grid = tmpl.originals["grid_main"].read_bytes()
    old_doc = tmpl.originals["doc_main"].read_bytes()
    new_grid = final["grid_bytes"]
    new_doc = final["doc_bytes"]
    old_fp_grid = tmpl.base_fingerprints["grid_main"]
    old_fp_doc = tmpl.base_fingerprints["doc_main"]
    stages = [("prepare", "T04_01_prepare_crash_10x_confirmed_old_kept_retry_ok"),
              ("replace", "T04_02_replace_crash_10x_recover_rollback_retry_ok"),
              ("log_confirm", "T04_03_log_confirm_crash_10x_idempotent_replay")]
    stage_extras = {}
    for stage, cid in stages:
        details = []
        passed = 0
        for i in range(10):
            root = workdir / "t04" / ("%s-%02d" % (stage, i))
            (root / "originals").mkdir(parents=True, exist_ok=True)
            (root / "payload").mkdir(parents=True, exist_ok=True)
            (root / "originals/G1.xlsx").write_bytes(old_grid)
            (root / "originals/report.docx").write_bytes(old_doc)
            (root / "originals/G1.xlsx").chmod(0o640)
            (root / "originals/report.docx").chmod(0o640)
            (root / "payload/G1.xlsx").write_bytes(new_grid)
            (root / "payload/report.docx").write_bytes(new_doc)
            key = "t04-%s-%02d" % (stage, i)
            child = run_child(["--root", str(root), "--stage", stage, "--key", key,
                               "--grid-new", str(root / "payload/G1.xlsx"),
                               "--doc-new", str(root / "payload/report.docx")])
            j_after_crash = read_journal(root)
            state_dir_after_crash = (root / ".labarchive_txn").exists()
            backups_after_crash = list_backups(root)
            after_grid = sha_file(root / "originals/G1.xlsx")
            after_doc = sha_file(root / "originals/report.docx")
            mgr = FileTransactionManager(root)
            rec = mgr.recover_pending()
            rec_grid = sha_file(root / "originals/G1.xlsx")
            rec_doc = sha_file(root / "originals/report.docx")
            backups_after_rec = list_backups(root)
            items = [{"path": "originals/G1.xlsx", "data": new_grid,
                      "expected_fingerprint": old_fp_grid},
                     {"path": "originals/report.docx", "data": new_doc,
                      "expected_fingerprint": old_fp_doc}]
            retry = mgr.commit_batch(items, idempotency_key=key)
            j_final = read_journal(root)
            retry_backups = list_backups(root)
            ok = False
            if stage == "prepare":
                ok = (
                    child.returncode == 17 and after_grid == sha_bytes(old_grid)
                    and after_doc == sha_bytes(old_doc)
                    and state_dir_after_crash is False
                    and backups_after_crash == []
                    and rec.get("ok") and rec.get("recovered") == []
                    and rec.get("conflicts") == [] and rec.get("pending") == 0
                    and retry.get("ok") and retry.get("idempotentReplay") is False
                    and sha_file(root / "originals/G1.xlsx") == sha_bytes(new_grid)
                    and sha_file(root / "originals/report.docx") == sha_bytes(new_doc)
                    and len(retry_backups) == 2
                    and any(b["sha256"] == sha_bytes(old_grid) for b in retry_backups)
                    and [e["type"] for e in j_final] == ["intent", "item", "item", "confirm"]
                    and all(e["chainOk"] for e in j_final)
                )
            elif stage == "replace":
                ok = (
                    child.returncode == 17 and after_grid == sha_bytes(new_grid)
                    and after_doc == sha_bytes(old_doc)
                    and [e["type"] for e in j_after_crash] == ["intent", "item"]
                    and rec.get("ok") and rec.get("pending") == 0
                    and rec.get("conflicts") == []
                    and len(rec.get("recovered", [])) == 1
                    and rec["recovered"][0].get("status") == "rolled_back"
                    and rec_grid == sha_bytes(old_grid) and rec_doc == sha_bytes(old_doc)
                    and any(b["sha256"] == sha_bytes(old_grid) for b in backups_after_rec)
                    and retry.get("ok") and retry.get("idempotentReplay") is False
                    and sha_file(root / "originals/G1.xlsx") == sha_bytes(new_grid)
                    and sha_file(root / "originals/report.docx") == sha_bytes(new_doc)
                    and [e["type"] for e in j_final] == ["intent", "item", "rollback",
                                                         "intent", "item", "item", "confirm"]
                    and all(e["chainOk"] for e in j_final)
                )
            else:
                ok = (
                    child.returncode == 17
                    and after_grid == sha_bytes(new_grid) and after_doc == sha_bytes(new_doc)
                    and [e["type"] for e in j_after_crash] == ["intent", "item", "item", "confirm"]
                    and rec.get("ok") and rec.get("pending") == 0
                    and rec.get("conflicts") == [] and rec.get("recovered") == []
                    and rec_grid == sha_bytes(new_grid) and rec_doc == sha_bytes(new_doc)
                    and any(b["sha256"] == sha_bytes(old_grid) for b in backups_after_rec)
                    and retry.get("ok") and retry.get("idempotentReplay") is True
                    and retry.get("txId") == "tx-1"
                    and retry.get("items") and len(retry.get("items")) == 2
                    and [e["type"] for e in j_final] == ["intent", "item", "item", "confirm"]
                    and len(retry_backups) == len(backups_after_rec)
                    and all(e["chainOk"] for e in j_final)
                )
            if ok:
                passed += 1
            details.append({
                "iter": i, "ok": ok, "childRc": child.returncode,
                "afterCrash": {"grid": "new" if after_grid == sha_bytes(new_grid) else "old" if after_grid == sha_bytes(old_grid) else "other",
                               "doc": "new" if after_doc == sha_bytes(new_doc) else "old" if after_doc == sha_bytes(old_doc) else "other"},
                "journalAfterCrash": [e["type"] for e in j_after_crash],
                "recover": {"recoveredCount": len(rec.get("recovered", [])),
                            "conflicts": len(rec.get("conflicts", [])),
                            "pending": rec.get("pending"),
                            "statuses": [x.get("status") for x in rec.get("recovered", [])]},
                "retry": {"ok": retry.get("ok"),
                          "idempotentReplay": retry.get("idempotentReplay"),
                          "txId": retry.get("txId")},
                "journalFinal": [e["type"] for e in j_final],
                "backupsFinal": len(retry_backups),
            })
        check(cid, passed == 10 and len(details) == 10,
              {"iterations": len(details), "passed": passed,
               "sample": details[0], "failure": next((d for d in details if not d["ok"]), None)})
        stage_extras[stage] = {"iterations": len(details), "passed": passed,
                               "perIteration": details}

    # T04_04: replace crash followed by external modification -> stop rollback, keep both
    root = workdir / "t04-unsafe"
    (root / "originals").mkdir(parents=True, exist_ok=True)
    (root / "payload").mkdir(parents=True, exist_ok=True)
    (root / "originals/G1.xlsx").write_bytes(old_grid)
    (root / "originals/report.docx").write_bytes(old_doc)
    (root / "originals/G1.xlsx").chmod(0o640)
    (root / "originals/report.docx").chmod(0o640)
    (root / "payload/G1.xlsx").write_bytes(new_grid)
    (root / "payload/report.docx").write_bytes(new_doc)
    child = run_child(["--root", str(root), "--stage", "replace", "--key", "t04-unsafe",
                       "--grid-new", str(root / "payload/G1.xlsx"),
                       "--doc-new", str(root / "payload/report.docx")])
    after_crash_grid = sha_file(root / "originals/G1.xlsx")
    external = b"EXTERNAL-AFTER-T04-CRASH\n"
    (root / "originals/G1.xlsx").write_bytes(external)
    ext_hash = sha_file(root / "originals/G1.xlsx")
    mgr = FileTransactionManager(root)
    rec = mgr.recover_pending()
    after_rec_grid = (root / "originals/G1.xlsx").read_bytes()
    after_rec_doc = sha_file(root / "originals/report.docx")
    backups = list_backups(root)
    journal = read_journal(root)
    conflict = (rec.get("conflicts") or [{}])[0]
    unsafe_ok = (
        child.returncode == 17 and after_crash_grid == sha_bytes(new_grid)
        and rec.get("ok") and conflict.get("reason") == "external_modified_after_crash"
        and conflict.get("path") == "originals/G1.xlsx"
        and after_rec_grid == external and sha_file(root / "originals/G1.xlsx") == ext_hash
        and after_rec_doc == sha_bytes(old_doc)
        and any(b["sha256"] == sha_bytes(old_grid) for b in backups)
        and any(e["type"] == "conflict" for e in journal) and all(e["chainOk"] for e in journal)
    )
    check("T04_04_unsafe_recovery_stops_on_external_modification_keeps_backups",
          unsafe_ok,
          {"conflict": conflict, "externalBytesPreserved": after_rec_grid == external,
           "reportStillOld": after_rec_doc == sha_bytes(old_doc),
           "backups": [b["path"] for b in backups],
           "journalTypes": [e["type"] for e in journal]})
    EXTRAS["t04"] = {"stages": stage_extras,
                     "unsafeRecovery": {
                         "conflict": {k: conflict.get(k) for k in
                                      ("path", "reason", "oldFingerprint", "newFingerprint",
                                       "currentFingerprint", "backupPath")},
                         "externalBytesPreserved": after_rec_grid == external,
                         "reportStillOld": after_rec_doc == sha_bytes(old_doc),
                         "backupPreserved": any(b["sha256"] == sha_bytes(old_grid) for b in backups),
                         "journalTypes": [e["type"] for e in journal]}}


# =========================================================================
# T05: engine crash / missing dependency / read-only target; others editable + recovery
# =========================================================================
def run_t05(schema, workdir: Path):
    base = workdir / "t05"
    base.mkdir(parents=True, exist_ok=True)
    resilient = ResilientStatsEngine(StatsEngine())
    prism = PrismSession("prism-t05", stats_engine=resilient, analysis_columns=["B", "C"])
    pr_init = prism.paste_columns("1\t4\n2\t5\n3\t6", column_ids=("B", "C"),
                                  column_names=("B", "C"), start_row=2)
    r1 = prism.run_analysis(equal_variance=True, alternative="two-sided", alpha=0.05)
    grid = build_workbook_session(display_name="G1.xlsx", asset_id="asset:t05:grid",
                                  session_id="grid-t05")
    doc = DocumentSession("doc-t05", document_id="doc-t05", title="T05 报告")
    para = doc.insert_paragraph("正文：", "Normal", bookmark="body")["result"]["blockId"]
    payload = source_payload(prism)
    field_info = doc.insert_field(field_binding(payload), field_name="pValue", label="P",
                                  after_block_id=para)
    fid = field_info["result"]["fieldId"]
    doc.publish_source(payload)
    doc.set_cursor(para, len(doc.paragraph_text(para)))
    init_doc_ok = r1.get("ok") and pr_init.get("ok") and field_info.get("ok")
    # 1) engine exception
    resilient.fail_next("exception")
    edit_fail = prism.set_cell("B", 4, "6")
    err1_resp = edit_fail.get("analysisError") or {}
    err1 = err1_resp.get("error") or {}
    hint1 = recovery_hint(err1_resp)
    grid_edit_during_fail = grid.set_cell_value("B4", 6, "number")
    doc.set_cursor(para, len(doc.paragraph_text(para)))
    doc_edit_during_fail = doc.insert_text("继续编辑")
    doc_text_after_edit = doc.paragraph_text(para)
    prism_result_error = prism.result_public()
    exception_ok = (
        init_doc_ok and edit_fail.get("ok") is True
        and edit_fail.get("analysisStatus") == "failed"
        and err1.get("code") == "internal_error" and err1.get("recoverable") is True
        and err1.get("actions") == ["retry"] and err1.get("reason") == "engine_exception"
        and prism_result_error.get("ok") is False
        and prism_result_error.get("error", {}).get("code") == "internal_error"
        and not vdef(schema, "ErrorResponse", prism_result_error)
        and grid_edit_during_fail.get("ok") and grid.cell_value("B4", "Raw") == 6
        and doc_edit_during_fail.get("ok") and "继续编辑" in doc_text_after_edit
        and hint1["recoverable"] is True and "retry" in hint1["actions"] and bool(hint1["hint"])
    )
    resilient.clear_failure()
    retry1 = prism.run_analysis(equal_variance=True, alternative="two-sided", alpha=0.05)
    pub1 = doc.publish_source(source_payload(prism))
    ref1 = doc.refresh_dynamic()
    field_after_retry = doc.field_display(fid)
    exception_ok = exception_ok and (
        retry1.get("ok") and close(retry1["values"]["pValue"], 0.28786413473)
        and pub1.get("ok") and ref1.get("ok")
        and field_after_retry.get("display") == "P = 0.28786413473"
        and "继续编辑" in doc.paragraph_text(para)
    )
    check("T05_01_engine_exception_contained_other_panes_editable_and_retry_recovers",
          exception_ok,
          {"analysisError": {"code": err1.get("code"), "reason": err1.get("reason"),
                             "actions": err1.get("actions")},
           "otherPanes": {"gridB4": grid.cell_value("B4", "Raw"),
                          "docHasEdit": "继续编辑" in doc_text_after_edit},
           "retry": {"ok": retry1.get("ok"), "pValue": retry1.get("values", {}).get("pValue")},
           "docFieldRecovered": field_after_retry.get("display"), "hint": hint1["hint"]})

    # 2) missing dependency
    resilient.fail_next("missing_dependency")
    edit_missing = prism.set_cell("B", 4, "7")
    err2_resp = edit_missing.get("analysisError") or {}
    err2 = err2_resp.get("error") or {}
    hint2 = recovery_hint(err2_resp)
    grid_edit2 = grid.set_cell_value("B4", 7, "number")
    doc.set_cursor(para, len(doc.paragraph_text(para)))
    doc_edit2 = doc.insert_text("仍可编辑")
    resilient.clear_failure()
    retry2 = prism.run_analysis(equal_variance=True, alternative="two-sided", alpha=0.05)
    pub2 = doc.publish_source(source_payload(prism))
    ref2 = doc.refresh_dynamic()
    field_after_missing = doc.field_display(fid)
    missing_ok = (
        edit_missing.get("ok") is True and edit_missing.get("analysisStatus") == "failed"
        and err2.get("code") == "internal_error" and err2.get("recoverable") is True
        and err2.get("actions") == ["retry"] and err2.get("reason") == "missing_dependency"
        and err2.get("details", {}).get("dependency") == "stats-backend"
        and not vdef(schema, "ErrorResponse", err2_resp)
        and grid_edit2.get("ok") and grid.cell_value("B4", "Raw") == 7
        and doc_edit2.get("ok") and "仍可编辑" in doc.paragraph_text(para)
        and retry2.get("ok") and pub2.get("ok") and ref2.get("ok")
        and close(field_after_missing.get("value"), retry2["values"]["pValue"])
        and field_after_missing.get("display") == "P = %.11f" % retry2["values"]["pValue"]
        and "retry" in hint2["actions"] and hint2["recoverable"] is True
    )
    check("T05_02_missing_dependency_structured_error_other_panes_editable_recovery",
          missing_ok,
          {"analysisError": {"code": err2.get("code"), "reason": err2.get("reason"),
                             "actions": err2.get("actions"),
                             "dependency": err2.get("details", {}).get("dependency")},
           "otherPanes": {"gridB4": grid.cell_value("B4", "Raw"),
                          "docHasEdit": "仍可编辑" in doc.paragraph_text(para)},
           "retry": {"ok": retry2.get("ok"), "pValue": retry2.get("values", {}).get("pValue")},
           "docFieldRecovered": field_after_missing.get("display"), "hint": hint2["hint"]})

    # 3) read-only file / directory via IO-01 on synthetic copies; others still editable
    ro_root = workdir / "t05-ro"
    (ro_root / "originals").mkdir(parents=True, exist_ok=True)
    ro_seed = build_workbook_session(display_name="G1.xlsx", asset_id="asset:ro", session_id="ro")
    ro_xlsx = serialize_xlsx(ro_seed.snapshot(), "xlsx")
    ro_file = ro_root / "originals/G1.xlsx"
    ro_file.write_bytes(ro_xlsx["bytes"])
    ro_file.chmod(0o444)
    ro_hash = sha_file(ro_file)
    ro_mgr = FileTransactionManager(ro_root)
    snap_ro = ro_mgr.read_snapshot("originals/G1.xlsx")
    ro_err = ro_mgr.write_file("originals/G1.xlsx", b"SHOULD-NOT-WRITE",
                               expected_fingerprint=snap_ro["snapshot"]["fingerprint"],
                               idempotency_key="t05-ro-file")
    ro_hint = recovery_hint(ro_err)
    ro_dir = ro_root / "locked"
    ro_dir.mkdir()
    ro_df = ro_dir / "data.txt"
    ro_df.write_text("locked", encoding="utf-8")
    ro_df.chmod(0o640)
    ro_dir.chmod(0o500)
    try:
        ro_mgr2 = FileTransactionManager(ro_root)
        snap_dir = ro_mgr2.read_snapshot("locked/data.txt")
        dir_err = ro_mgr2.write_file("locked/data.txt", b"NO",
                                     expected_fingerprint=snap_dir["snapshot"]["fingerprint"],
                                     idempotency_key="t05-ro-dir")
        dir_hint = recovery_hint(dir_err)
        dir_bytes_unchanged = ro_df.read_bytes() == b"locked"
    finally:
        ro_dir.chmod(0o700)
    # other panes still editable using the same real grid/doc sessions
    grid_after_ro = grid.set_cell_value("B4", 8, "number")
    doc.set_cursor(para, len(doc.paragraph_text(para)))
    doc_after_ro = doc.insert_text("只读不影响草稿")
    ro_ok = (
        ro_err.get("ok") is False and ro_err["error"]["code"] == "permission_denied"
        and ro_err["error"]["reason"] == "target_not_writable"
        and not vdef(schema, "ErrorResponse", ro_err)
        and sha_file(ro_file) == ro_hash
        and not (ro_root / ".labarchive_txn").exists()
        and dir_err.get("ok") is False and dir_err["error"]["code"] == "permission_denied"
        and dir_err["error"]["reason"] == "directory_not_writable"
        and not vdef(schema, "ErrorResponse", dir_err)
        and dir_bytes_unchanged and not (ro_root / ".labarchive_txn").exists()
        and "另存为" in ro_hint["hint"] and "另存为" in dir_hint["hint"]
        and grid_after_ro.get("ok") and grid.cell_value("B4", "Raw") == 8
        and doc_after_ro.get("ok") and "只读不影响草稿" in doc.paragraph_text(para)
    )
    check("T05_03_readonly_file_and_directory_rejected_no_overwrite_other_panes_editable",
          ro_ok,
          {"fileError": {"code": ro_err.get("error", {}).get("code"),
                         "reason": ro_err.get("error", {}).get("reason")},
           "dirError": {"code": dir_err.get("error", {}).get("code"),
                        "reason": dir_err.get("error", {}).get("reason")},
           "fileUnchanged": sha_file(ro_file) == ro_hash,
           "dirFileUnchanged": dir_bytes_unchanged,
           "otherPanes": {"gridB4": grid.cell_value("B4", "Raw"),
                          "docHasEdit": "只读不影响草稿" in doc.paragraph_text(para)},
           "hints": {"file": ro_hint["hint"], "dir": dir_hint["hint"]}})
    EXTRAS["t05"] = {
        "engineException": {"error": {"code": err1.get("code"), "reason": err1.get("reason"),
                                      "actions": err1.get("actions")},
                            "otherPanesEditable": True,
                            "retryPValue": retry1.get("values", {}).get("pValue"),
                            "recoveredField": field_after_retry.get("display"),
                            "hint": hint1["hint"]},
        "missingDependency": {"error": {"code": err2.get("code"), "reason": err2.get("reason"),
                                        "actions": err2.get("actions"),
                                        "dependency": err2.get("details", {}).get("dependency")},
                              "otherPanesEditable": True,
                              "retryPValue": retry2.get("values", {}).get("pValue"),
                              "recoveredField": field_after_missing.get("display"),
                              "hint": hint2["hint"]},
        "readOnly": {"fileError": [ro_err.get("error", {}).get("code"),
                                   ro_err.get("error", {}).get("reason")],
                     "dirError": [dir_err.get("error", {}).get("code"),
                                  dir_err.get("error", {}).get("reason")],
                     "fileUnchanged": sha_file(ro_file) == ro_hash,
                     "dirFileUnchanged": dir_bytes_unchanged,
                     "otherPanesEditable": True,
                     "hints": [ro_hint["hint"], dir_hint["hint"]]},
    }


# =========================================================================
# T06: keyboard + Chinese IME subset using real DocumentSession via shell
# =========================================================================
def run_t06(schema, workdir: Path):
    base = workdir / "t06"
    base.mkdir(parents=True, exist_ok=True)
    doc = DocumentSession("doc-t06", document_id="doc-t06", title="T06 报告")
    body_id = doc.insert_paragraph("正文：", "Normal", bookmark="body")["result"]["blockId"]
    doc_ed = DocPaneEditor(doc, "sess-t06-doc", body_id, display_name="report.docx")
    grid = build_workbook_session(display_name="G1.xlsx", asset_id="asset:t06:grid",
                                  session_id="t06-grid")
    grid_ed = GridPaneEditor(grid, "sess-t06-grid", cell="A2", display_name="G1.xlsx")
    shell = WorkbenchShell()
    shell.register_session("sess-t06-doc", doc_ed)
    shell.register_session("sess-t06-grid", grid_ed)
    shell.open_pane("sess-t06-doc", pane_id="pDoc", title="report.docx")
    shell.open_pane("sess-t06-grid", pane_id="pGrid", title="G1.xlsx")
    host = HeadlessHost(shell)
    initial_doc_text = doc_ed.content()
    # focus grid via keyboard, type, back to doc
    f_grid = host.press_key("2", ["Alt"])
    typed_grid = host.type_text("X")
    focus_grid_ok = (f_grid.get("ok") and shell.focus_state()["focusedPaneId"] == "pGrid"
                     and shell.focus_state()["focusVisible"] is True
                     and typed_grid.get("ok") and grid_ed.content() == "X"
                     and doc_ed.content() == initial_doc_text)
    f_doc = host.press_key("1", ["Alt"])
    # IME composition with shortcuts suppressed
    start = host.ime_start()
    u1 = host.ime_update("zhong")
    u2 = host.ime_update("wen")
    before_ime = {"doc": doc_ed.content(), "grid": grid_ed.content(),
                  "order": shell.pane_order(), "focus": shell.focus_state()["focusedPaneId"],
                  "saves": [doc_ed.save_count, grid_ed.save_count]}
    suppressed = []
    for key, mods in (("s", ["Mod"]), ("tab", ["Ctrl"]), ("w", ["Mod"]),
                      ("2", ["Alt"]), ("z", ["Mod"])):
        sr = host.press_key(key, mods)
        suppressed.append({"key": key, "mods": mods, "ok": sr.get("ok"),
                           "handled": sr.get("handled"), "suppressed": sr.get("suppressed"),
                           "reason": sr.get("reason")})
    during_ok = (
        start.get("ok") and u1.get("ok") and u2.get("ok") and u2.get("buffer") == "zhongwen"
        and doc_ed.content() == before_ime["doc"] and grid_ed.content() == before_ime["grid"]
        and shell.pane_order() == before_ime["order"]
        and shell.focus_state()["focusedPaneId"] == before_ime["focus"]
        and [doc_ed.save_count, grid_ed.save_count] == before_ime["saves"]
        and all(x["suppressed"] is True and x["handled"] is False
                and x["reason"] == "ime_composing" for x in suppressed)
    )
    commit = host.ime_commit("中文")
    after_commit_text = doc_ed.content()
    commit_ok = (
        commit.get("ok") and commit.get("insertedLength") == 2
        and commit.get("composing") is False
        and shell.focus_state()["focusedPaneId"] == "pDoc"
        and shell.focus_state()["focusVisible"] is True
        and after_commit_text.count("中文") == 1
        and after_commit_text.startswith(initial_doc_text)
        and grid_ed.content() == "X"
    )
    check("T06_01_keyboard_focus_and_ime_composition_guard_real_editors",
          focus_grid_ok and during_ok and commit_ok,
          {"keyboardFocus": focus_grid_ok,
           "imeComposition": {"buffer": u2.get("buffer"), "suppressed": suppressed,
                              "unchangedDuringComposition": during_ok},
           "commit": {"insertedLength": commit.get("insertedLength"),
                      "docText": after_commit_text, "gridContent": grid_ed.content()}})
    # undo/redo Chinese commit through shell on real DocumentSession
    undo = host.press_key("z", ["Mod"])
    after_undo = doc_ed.content()
    redo = host.press_key("z", ["Mod", "Shift"])
    after_redo = doc_ed.content()
    undo_ok = (
        undo.get("ok") and undo.get("sessionId") == "sess-t06-doc"
        and after_undo == initial_doc_text and "中文" not in after_undo
        and redo.get("ok") and after_redo == after_commit_text
        and after_redo.count("中文") == 1 and doc_ed.undo_applied == 1
        and doc_ed.redo_applied == 1
    )
    # IME cancel and save focused only + dialog Esc layer
    start2 = host.ime_start()
    host.ime_update("quxiao")
    cancel = host.ime_cancel()
    cancel_ok = (start2.get("ok") and cancel.get("ok")
                 and cancel.get("composing") is False
                 and doc_ed.content() == after_redo)
    saves_before = {"doc": doc_ed.save_count, "grid": grid_ed.save_count}
    save_doc = host.press_key("s", ["Mod"])
    saves_after_doc = {"doc": doc_ed.save_count, "grid": grid_ed.save_count}
    host.press_key("2", ["Alt"])
    save_grid = host.press_key("s", ["Mod"])
    saves_after_grid = {"doc": doc_ed.save_count, "grid": grid_ed.save_count}
    host.press_key("1", ["Alt"])
    dlg = host.menu_command("dialog.open")
    suppressed_save = host.press_key("s", ["Mod"])
    esc = host.press_key("escape")
    dialog_ok = (
        dlg.get("ok") and shell.focus_state().get("focusedPaneId") == "pDoc"
        and suppressed_save.get("suppressed") is True
        and suppressed_save.get("reason") == "dialog_modal"
        and doc_ed.save_count == saves_after_grid["doc"]
        and esc.get("ok") and esc.get("layer") == "dialog"
        and shell.focus_state()["focusedPaneId"] == "pDoc"
        and shell.focus_state()["focusVisible"] is True
    )
    # keyboard cycle focus visible then back
    cyc = host.press_key("tab", ["Ctrl"])
    cyc_focus = shell.focus_state()
    back = host.press_key("tab", ["Ctrl", "Shift"])
    cycle_ok = (cyc.get("ok") and cyc_focus["focusedPaneId"] == "pGrid"
                and cyc_focus["focusVisible"] is True
                and back.get("ok") and shell.focus_state()["focusedPaneId"] == "pDoc"
                and shell.focus_state()["focusVisible"] is True)
    check("T06_02_ime_commit_chinese_undo_redo_and_ime_cancel_real_document",
          undo_ok and cancel_ok,
          {"beforeCommit": initial_doc_text, "afterCommit": after_commit_text,
           "afterUndo": after_undo, "afterRedo": after_redo,
           "undoApplied": doc_ed.undo_applied, "redoApplied": doc_ed.redo_applied,
           "imeCancelLeavesContent": cancel_ok})
    check("T06_03_save_only_focused_dialog_escape_and_keyboard_cycle_focus_visible",
          dialog_ok and cycle_ok and saves_before["doc"] == 0
          and saves_after_doc == {"doc": 1, "grid": 0}
          and saves_after_grid == {"doc": 1, "grid": 1}
          and save_doc.get("ok") and save_grid.get("ok"),
          {"savesAfterDoc": saves_after_doc, "savesAfterGrid": saves_after_grid,
           "dialogEscapeFocus": shell.focus_state()["focusedPaneId"],
           "dialogOk": dialog_ok, "keyboardCycleOk": cycle_ok})
    suppressed_counts = {}
    for entry in host.log:
        if entry.get("suppressed"):
            reason = entry.get("reason")
            suppressed_counts[reason] = suppressed_counts.get(reason, 0) + 1
    EXTRAS["t06"] = {
        "initialDocText": initial_doc_text, "typedGrid": grid_ed.content(),
        "imeBuffer": u2.get("buffer"),
        "suppressedShortcutsDuringIme": suppressed,
        "suppressedReasonCounts": suppressed_counts,
        "commit": {"insertedLength": commit.get("insertedLength"),
                   "docText": after_commit_text, "gridContent": grid_ed.content()},
        "undo": {"ok": undo.get("ok"), "docText": after_undo},
        "redo": {"ok": redo.get("ok"), "docText": after_redo},
        "imeCancel": {"ok": cancel.get("ok"), "docText": doc_ed.content()},
        "saves": {"afterDoc": saves_after_doc, "afterGrid": saves_after_grid},
        "dialogEscapeOk": dialog_ok, "keyboardCycleOk": cycle_ok,
        "focusVisibleFinal": shell.focus_state()["focusVisible"],
        "hostLogCount": len(host.log),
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
    run_s1(schema, workdir)
    run_t01(schema, workdir)
    run_t02(schema, workdir)
    run_t03(schema, workdir)
    run_t04(schema, workdir)
    run_t05(schema, workdir)
    run_t06(schema, workdir)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "DEMO-01", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "headless limited S1 integration: grid+stats/graph+document+links+store+fileio+shell, T01-T06 subsets",
        "results": RESULTS,
    }
    (out_dir / "02-demo01-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scenario_map = {
        "03-s1-main-flow.json": {
            "task": "DEMO-01", "scenario": "S1 main flow: initial r1, edit B4 3->6, stale/refresh, undo/redo, frozen copies and distractors untouched",
            "result": {
                "initialPrism": EXTRAS.get("initialPrism"),
                "frozenInitial": EXTRAS.get("frozenInitial"),
                "editB4": EXTRAS.get("editB4"),
                "undo": EXTRAS.get("undo"),
                "redo": EXTRAS.get("redo"),
                "impactPlan": EXTRAS.get("impactPlan"),
            }},
        "04-s1-confirm-io.json": {
            "task": "DEMO-01", "scenario": "S1 confirm write via IO-01 transaction, backups/receipts/journal, idempotent replay, external conflict rejection",
            "result": {"confirm": EXTRAS.get("confirm"), "conflict": EXTRAS.get("conflict")}},
        "05-s1-export-verify.json": {
            "task": "DEMO-01", "scenario": "Confirmed S1 XLSX and DOCX ZIP parts/XML/structure and adapter re-read verification",
            "result": EXTRAS.get("export")},
        "06-s1-reopen-locate.json": {
            "task": "DEMO-01", "scenario": "STORE final revisions, close/reopen, field locate Raw!B2:B4 and input versions, digest/locator no-dangling checks",
            "result": EXTRAS.get("reopen")},
        "07-t01-t02.json": {
            "task": "DEMO-01", "scenario": "T01 same-name four panes integration subset; T02 20 changes/out-of-order/duplicates/unrelated",
            "result": {"t01": EXTRAS.get("t01"), "t02": EXTRAS.get("t02")}},
        "08-t03-to-t06.json": {
            "task": "DEMO-01", "scenario": "T03 cycle/delete-column/external change; T04 three crash stages x10 + unsafe recovery; T05 engine/dependency/read-only resilience; T06 keyboard+IME subset",
            "result": {"t03": EXTRAS.get("t03"), "t04": EXTRAS.get("t04"),
                       "t05": EXTRAS.get("t05"), "t06": EXTRAS.get("t06")}},
    }
    for name, obj in scenario_map.items():
        (out_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print("SUMMARY DEMO-01 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
