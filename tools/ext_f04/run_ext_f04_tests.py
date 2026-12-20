#!/usr/bin/env python3
"""EXT-F04 Word sections, headers/footers, page numbers and landscape pages tests.

Pure Python 3.9 stdlib + public headless document APIs; no filesystem writes outside
fresh --workdir/--out-dir, no GUI/network/third-party/Word/WPS/external desktop or
real user documents/config. Headless internal model only; external parity unverified.
Run from repository root:
  python3 tests/ext_f04/run_tests.py --workdir <fresh empty dir> --out-dir <fresh empty dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import io
import json
import platform
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from editors.document.session import DocumentSession  # noqa: E402
from editors.document.sections import (  # noqa: E402
    F04_CAPABILITIES, PAGE_PLAN_SCHEMA, SECTIONS_SCHEMA,
    f04_capability_report, f04_profile_info, f04_unverified_external_report,
)
from editors.document.envelope import (  # noqa: E402
    CONTRACT_VERSION, canonical_json, sha256_hex,
)
from editors.document.layout import compute_layout  # noqa: E402
from adapters.doc_formats.docx_subset import serialize_docx  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
ALL_ERRORS = []
WORKDIR = None
OUT_DIR = None
SCHEMA = None
PRESTATE = None
ALLOWED_SCOPE = ["editors/document/README.md", "editors/document/session.py"]
AUTHORIZED_GUARD_RUNNERS = [
    "tools/demo01/run_demo01_tests.py", "tools/demo02/run_demo02_tests.py",
    "tools/demo03/run_demo03_tests.py", "tools/events/run_events_tests.py",
    "tools/ext_a04/run_ext_a04_tests.py", "tools/ext_a05/run_ext_a05_tests.py",
    "tools/ext_a06/run_ext_a06_tests.py", "tools/ext_c04/run_ext_c04_tests.py",
    "tools/ext_c05/run_ext_c05_tests.py", "tools/ext_c06/run_ext_c06_tests.py",
    "tools/fileio/run_fileio_tests.py", "tools/gap/run_gap_tests.py",
    "tools/image/run_image_tests.py", "tools/migrate/run_migrate_tests.py",
    "tools/plots/run_plots_tests.py", "tools/references/run_references_tests.py",
    "tools/slides/run_slides_tests.py", "tools/statistics/run_statistics_tests.py",
    "tools/vector/run_vector_tests.py", "tools/wps/run_wps_tests.py",
]
LEGACY_SNAPSHOT_KEYS = {
    "schema", "sessionId", "documentId", "title", "version", "pageUnits",
    "pageCapacity", "styles", "blocks", "fields", "comments", "header",
    "sources", "bookmarks",
}
REQUIRED_PAGE_KEYS = [
    "pageIndex", "sectionId", "sectionIndex", "orientation", "pageNumber",
    "displayPageNumber", "headerText", "footerText", "blockIds", "firstBlockId",
    "lastBlockId", "isSectionFirstPage", "sectionPageNumber", "pageDigest",
]
DEFAULT_MARGINS = {"top": 72.0, "bottom": 72.0, "left": 72.0, "right": 72.0}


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


def err_check(tag, resp, code, reason):
    record_error(tag, resp)
    e = (resp or {}).get("error", {}) if isinstance(resp, dict) else {}
    scope = e.get("scope") or {}
    return (isinstance(resp, dict) and resp.get("ok") is False
            and resp.get("contractVersion") == "1.0.0"
            and e.get("code") == code and e.get("reason") == reason
            and scope.get("reason") == reason
            and isinstance(e.get("message"), str) and bool(e.get("message"))
            and isinstance(e.get("details"), dict))


def json_clean(obj):
    try:
        json.dumps(obj, ensure_ascii=False, allow_nan=False)
        return True
    except Exception:
        return False


def fresh(sid="f04", units=24, capacity=8):
    return DocumentSession(sid, page_units=units, page_capacity=capacity)


def para(sess, text, style="Normal", bookmark=None):
    res = sess.insert_paragraph(text, style, bookmark=bookmark)
    return (res.get("result") or {}).get("blockId")


def page_keys_ok(page):
    return all(k in page for k in REQUIRED_PAGE_KEYS)


def recompute_page_digest(page):
    body = {k: v for k, v in page.items() if k != "pageDigest"}
    return "sha256:" + sha256_hex(canonical_json(body))


PLAN_PAYLOAD_KEYS = [
    "schema", "pageCount", "pages", "sections", "bodyBlockCount",
    "sectionBreakCount", "blockSpans", "tableSplits", "sectionBreakIds",
    "pageMetrics",
]


def recompute_plan_digest(plan):
    body = {k: plan[k] for k in PLAN_PAYLOAD_KEYS if k in plan}
    return "sha256:" + sha256_hex(canonical_json(body))


def legacy_layout_ok(sess):
    before = copy.deepcopy(sess.blocks)
    lay = sess.layout()
    direct = compute_layout(copy.deepcopy(sess.blocks), sess.resolve_style,
                            sess.page_units, sess.page_capacity)
    plan = sess.page_plan()
    return (lay == direct and lay["pageCount"] == sess.page_count() == plan["pageCount"]
            and plan["sections"][0]["sectionId"] == "section-0001"
            and len(plan["sections"]) == 1
            and before == sess.blocks and "sections" not in sess.to_snapshot())


# ---------------- boundary ----------------
def run_boundary(schema):
    global PRESTATE
    check("B01_contract_version", CONTRACT_VERSION == "1.0.0", CONTRACT_VERSION)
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
    check("B02_frozen_contracts_56_unchanged", len(expected) == 56 and not diffs,
          {"compared": len(expected), "diffs": diffs})

    pre = json.loads((ROOT / "docs/workstation/evidence/EXT-F04/EXT-F04-build-01/00-pre-state.json")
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
    protected_diffs = [rel for rel, h in protected.items()
                       if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    allowed = pre.get("allowedScopeOriginalHashes", {})
    allowed_changed = sorted(rel for rel, h in allowed.items()
                             if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    auth_guard = pre.get("authorizedRegressionGuardOriginalHashes", {})
    auth_changed = sorted(rel for rel, h in auth_guard.items()
                          if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    auth_new = {rel: sha_file(ROOT / rel) for rel in sorted(auth_guard)
                if (ROOT / rel).is_file()}
    auth_markers_ok = all(
        "EXT-F04" in (ROOT / rel).read_text(encoding="utf-8")
        and "ext_f04_scope" in (ROOT / rel).read_text(encoding="utf-8")
        for rel in AUTHORIZED_GUARD_RUNNERS)
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    catalog_now = sha_file(ROOT / "docs/workstation/catalog.tsv")
    catalog_rows = len((ROOT / "docs/workstation/catalog.tsv").read_text(encoding="utf-8").splitlines()) - 1
    new_files = ("editors/document/sections.py", "tools/ext_f04", "tests/ext_f04")
    b03_ok = (pre.get("protectedTreeFileCount") == len(protected) == 1551
              and not protected_diffs
              and set(allowed) == set(ALLOWED_SCOPE)
              and allowed_changed == sorted(ALLOWED_SCOPE)
              and set(auth_guard) == set(AUTHORIZED_GUARD_RUNNERS)
              and auth_changed == sorted(AUTHORIZED_GUARD_RUNNERS)
              and auth_markers_ok
              and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
              and pre.get("contractsFrozenCheck", {}).get("compared") == 56
              and pre.get("contractsFrozenCheck", {}).get("diff") == []
              and pre.get("catalogInfo", {}).get("rows") == 104
              and pre.get("catalogInfo", {}).get("sha256") == catalog_now
              and catalog_rows == 104
              and (pre.get("gapCard") or {}).get("cardId") == "GAP-EXT-word-F04-macos-arm64"
              and all(pre.get("existenceBefore", {}).get(k) is False for k in new_files)
              and all((ROOT / k).exists() for k in new_files))
    check("B03_ext_f04_prestate_allowed_scope_authorized_guard_boundary", b03_ok,
          {"protectedCount": len(protected), "protectedDiffs": protected_diffs[:10],
           "allowedScope": sorted(allowed), "allowedScopeChanged": allowed_changed,
           "authorizedGuardRunners": sorted(auth_guard),
           "authorizedGuardOriginalHashes": auth_guard,
           "authorizedGuardNewHashes": auth_new,
           "authorizedGuardChanged": auth_changed,
           "authorizedGuardMarkersOk": auth_markers_ok,
           "referenceCompared": len(pre.get("referenceHashes", {})),
           "referenceDiffs": ref_diffs,
           "contractsCompared": pre.get("contractsFrozenCheck", {}).get("compared"),
           "contractsDiff": pre.get("contractsFrozenCheck", {}).get("diff"),
           "catalogRows": catalog_rows, "catalogSha": catalog_now,
           "gapCardId": (pre.get("gapCard") or {}).get("cardId"),
           "existenceBefore": pre.get("existenceBefore")})

    allowed_std = {"__future__", "base64", "copy", "hashlib", "json", "math",
                   "re", "struct", "zlib"}
    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView",
                        "QApplication", "webbrowser", "socket", "urllib", "requests",
                        "openpyxl", "python-docx", "docx2python", "tkinter", "PyQt",
                        "PySide", "scipy", "numpy"]
    bad_imports, bad_tokens = [], []
    doc_files = sorted((ROOT / "editors/document").glob("*.py"))
    for fp in doc_files:
        text = fp.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top not in allowed_std:
                        bad_imports.append((fp.name, a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                if top not in allowed_std:
                    bad_imports.append((fp.name, node.module))
        for tok in forbidden_tokens:
            if tok in text:
                bad_tokens.append((fp.name, tok))
    wrapper = ROOT / "tests/ext_f04/run_tests.py"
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
                  and "run_ext_f04_tests.py" in wrapper_text and "ext_f04" in wrapper_text)
    readme_paths = ("editors/document/README.md", "tests/ext_f04/README.md",
                    "tools/ext_f04/README.md")
    readme_texts = {p: (ROOT / p).read_text(encoding="utf-8") if (ROOT / p).is_file() else ""
                    for p in readme_paths}
    readme_ok = (all(readme_texts[p] for p in readme_paths)
                 and "F04" in readme_texts["editors/document/README.md"]
                 and "sections.py" in readme_texts["editors/document/README.md"]
                 and "EXT-F04" in readme_texts["tests/ext_f04/README.md"]
                 and "EXT-F04" in readme_texts["tools/ext_f04/README.md"])
    b04_ok = ("sections.py" in [p.name for p in doc_files] and len(doc_files) >= 5
              and not bad_imports and not bad_tokens and wrapper_ok and readme_ok)
    check("B04_static_stdlib_only_no_forbidden_tokens_thin_wrapper_and_readmes", b04_ok,
          {"documentFiles": [p.name for p in doc_files],
           "badImports": bad_imports, "badTokens": bad_tokens,
           "wrapperImports": wrapper_imports, "wrapperOk": wrapper_ok,
           "readmeOk": readme_ok})
    EXTRAS["boundary"] = {
        "task": "EXT-F04",
        "prestateProtectedCount": len(protected),
        "protectedDiffs": protected_diffs,
        "allowedScopeOriginalHashes": allowed,
        "allowedScopeChanged": allowed_changed,
        "authorizedRegressionGuardOriginalHashes": auth_guard,
        "authorizedRegressionGuardNewHashes": auth_new,
        "authorizedRegressionGuardChanged": auth_changed,
        "authorizedRegressionGuardMarkersOk": auth_markers_ok,
        "referenceCompared": len(pre.get("referenceHashes", {})),
        "referenceDiffs": ref_diffs,
        "contractsCompared": len(expected), "contractsDiffs": diffs,
        "catalogInfo": pre.get("catalogInfo"), "catalogShaNow": catalog_now,
        "gapCardId": (pre.get("gapCard") or {}).get("cardId"),
        "existenceBefore": pre.get("existenceBefore"),
        "staticScan": {"documentFiles": [p.name for p in doc_files],
                       "badImports": bad_imports, "badTokens": bad_tokens,
                       "wrapperImports": wrapper_imports, "wrapperOk": wrapper_ok,
                       "readmeOk": readme_ok},
    }


# ---------------- S: sections / breaks / blocks ----------------
def run_sections_tests(schema):
    d = fresh("f04-s01", units=24, capacity=8)
    p1 = para(d, "第一段")
    p2 = para(d, "第二段")
    p3 = para(d, "第三段")
    init = d.list_sections()
    sec0 = init["sections"][0]
    initial_ok = (init.get("ok") and init.get("count") == 1
                  and sec0["sectionId"] == "section-0001" and sec0.get("order") == 1
                  and sec0.get("name") == "" and sec0["orientation"] == "portrait"
                  and sec0["margins"] == DEFAULT_MARGINS
                  and sec0["headerText"] == "" and sec0["footerText"] == ""
                  and sec0["pageNumbering"] == {"mode": "restart", "start": 1, "format": "decimal"}
                  and sec0["blockIds"] == [p1, p2, p3] and sec0["pageCount"] == 1
                  and "sections" not in d.to_snapshot())
    b1 = d.add_section_break(after_block_id=p1)
    sb1 = (b1.get("result") or {}).get("blockId")
    b1_ok = (b1.get("ok") and sb1 and b1.get("sectionBreakId") == sb1
             and b1.get("sectionId") == "section-0002"
             and (b1.get("result") or {}).get("sectionIds") == ["section-0001", "section-0002"])
    secs1 = d.list_sections()
    b1_state = ([s["sectionId"] for s in secs1["sections"]] == ["section-0001", "section-0002"]
                and secs1["sections"][0]["blockIds"] == [p1]
                and secs1["sections"][1]["blockIds"] == [p2, p3]
                and secs1["sections"][1]["pageNumbering"] == {"mode": "continue", "start": None, "format": "decimal"}
                and secs1["sectionBreakIds"] == [sb1])
    b2 = d.add_section_break(before_block_id=p3)
    sb2 = (b2.get("result") or {}).get("blockId")
    secs2 = d.list_sections()
    b2_state = (b2.get("ok") and [s["sectionId"] for s in secs2["sections"]]
                == ["section-0001", "section-0002", "section-0003"]
                and [s["blockIds"] for s in secs2["sections"]] == [[p1], [p2], [p3]]
                and secs2["sectionBreakIds"] == [sb1, sb2]
                and [b["type"] for b in d.blocks]
                == ["paragraph", "section_break", "paragraph", "section_break", "paragraph"])
    b3 = d.add_section_break()
    sb3 = (b3.get("result") or {}).get("blockId")
    secs3 = d.list_sections()
    snap3 = d.to_snapshot()
    b3_state = (b3.get("ok") and [s["sectionId"] for s in secs3["sections"]]
                == ["section-0001", "section-0002", "section-0003", "section-0004"]
                and [s["blockIds"] for s in secs3["sections"]] == [[p1], [p2], [p3], []]
                and secs3["sectionBreakIds"] == [sb1, sb2, sb3]
                and secs3["pageCount"] == 4
                and "sections" in snap3 and snap3["sections"]["schema"] == SECTIONS_SCHEMA
                and len(snap3["sections"]["sections"]) == 4
                and snap3["header"] == {"text": "", "style": "Header"})
    s01_ok = initial_ok and b1_ok and b1_state and b2_state and b3_state
    check("S01_add_section_break_positions_partitions_defaults_stable_ids", s01_ok,
          {"initial": {"count": init.get("count"), "sectionId": sec0.get("sectionId"),
                       "blockIds": sec0.get("blockIds")},
           "afterBreak1": {"blockId": sb1, "sectionIds": [s["sectionId"] for s in secs1["sections"]],
                           "blockIds": [s["blockIds"] for s in secs1["sections"]]},
           "afterBreak2": {"blockId": sb2, "blockIds": [s["blockIds"] for s in secs2["sections"]]},
           "afterEndBreak": {"blockId": sb3, "sectionIds": [s["sectionId"] for s in secs3["sections"]],
                             "blockIds": [s["blockIds"] for s in secs3["sections"]],
                             "pageCount": secs3["pageCount"]},
           "breakIds": secs3["sectionBreakIds"]})

    d2 = fresh("f04-s02", units=20, capacity=6)
    q1 = para(d2, "第一节第一段")
    q2 = para(d2, "第二节第一段")
    q3 = para(d2, "第二节第二段")
    r1 = d2.add_section_break(after_block_id=q1)
    sb1b = r1["result"]["blockId"]
    r2 = d2.add_section_break(after_block_id=sb1b)
    sb2b = r2["result"]["blockId"]
    sid_new = r2["result"]["sectionId"]
    secs_b = d2.list_sections()
    plan_b = d2.page_plan()
    consec_ok = ([s["sectionId"] for s in secs_b["sections"]]
                 == ["section-0001", "section-0003", "section-0002"]
                 and [s["blockIds"] for s in secs_b["sections"]] == [[q1], [], [q2, q3]]
                 and secs_b["sectionBreakIds"] == [sb1b, sb2b]
                 and plan_b["pageCount"] == 3
                 and [p["blockIds"] for p in plan_b["pages"]] == [[q1], [], [q2, q3]])
    before_del = copy.deepcopy(d2.to_snapshot())
    del1 = d2.delete_block(sb1b)
    merge_ok = (del1.get("ok") and del1["result"].get("deleted") == sb1b
                and del1["result"].get("removedSectionId") == sid_new
                and [s["sectionId"] for s in d2.list_sections()["sections"]]
                == ["section-0001", "section-0002"]
                and [s["blockIds"] for s in d2.list_sections()["sections"]]
                == [[q1], [q2, q3]])
    undo1 = d2.undo()
    undo_ok = (undo1.get("ok") and d2.to_snapshot()["blocks"] == before_del["blocks"]
               and d2.to_snapshot()["sections"] == before_del["sections"]
               and d2.page_plan()["planDigest"] == plan_b["planDigest"])
    redo1 = d2.redo()
    redo_ok = (redo1.get("ok")
               and [s["sectionId"] for s in d2.list_sections()["sections"]]
               == ["section-0001", "section-0002"])
    del2 = d2.delete_block(sb2b)
    merge2_ok = (del2.get("ok") and del2["result"].get("removedSectionId") == "section-0002"
                 and [s["sectionId"] for s in d2.list_sections()["sections"]] == ["section-0001"]
                 and d2.list_sections()["sections"][0]["blockIds"] == [q1, q2, q3])
    d3 = fresh("f04-s02b", units=20, capacity=6)
    t1 = para(d3, "开头段")
    para(d3, "后段")
    d3.add_section_break(after_block_id=t1)
    snap3_before = copy.deepcopy(d3.to_snapshot())
    bad_del = d3.delete_block(t1)
    guard_ok = (err_check("S02_delete_first_block_before_section_break", bad_del,
                          "validation_failed", "section_break_at_start")
                and d3.to_snapshot() == snap3_before)
    bad_copy = d3.copy_range(t1, d3.blocks[-1]["id"])
    copy_ok = (err_check("S02_copy_range_with_section_break", bad_copy,
                         "unsupported_operation", "copy_complex_block")
               and d3.to_snapshot() == snap3_before)
    s02_ok = consec_ok and merge_ok and undo_ok and redo_ok and merge2_ok and guard_ok and copy_ok
    check("S02_consecutive_breaks_empty_section_delete_merge_undo_redo_guard", s02_ok,
          {"consecutiveSections": [s["sectionId"] for s in secs_b["sections"]],
           "consecutiveBlockIds": [s["blockIds"] for s in secs_b["sections"]],
           "planPageBlockIds": [p["blockIds"] for p in plan_b["pages"]],
           "deleteResult": del1.get("result"), "undoOk": bool(undo_ok), "redoOk": bool(redo_ok),
           "secondDeleteResult": del2.get("result"), "guardOk": bool(guard_ok),
           "copyBreakRejected": bool(copy_ok)})

    d4 = fresh("f04-s03", units=24, capacity=8)
    para(d4, "封面正文")
    d4.add_section_break()
    para(d4, "附页正文")
    r = d4.update_section("section-0002", orientation="landscape",
                          margins={"top": 36, "bottom": 36, "left": 54.5, "right": 54.5},
                          header_text="附页页眉 {page}", footer_text="附页页脚",
                          page_numbering={"mode": "restart", "start": 4, "format": "decimal"},
                          name="  横向附表  ")
    exp_margins = {"top": 36.0, "bottom": 36.0, "left": 54.5, "right": 54.5}
    r1_ok = (r.get("ok") and r.get("sectionId") == "section-0002"
             and r.get("changedFields") == sorted(["orientation", "margins", "headerText",
                                                   "footerText", "pageNumbering", "name"])
             and r["section"]["orientation"] == "landscape"
             and r["section"]["margins"] == exp_margins
             and r["section"]["headerText"] == "附页页眉 {page}"
             and r["section"]["footerText"] == "附页页脚"
             and r["section"]["pageNumbering"] == {"mode": "restart", "start": 4, "format": "decimal"}
             and r["section"]["name"] == "横向附表")
    r2 = d4.update_section("section-0002", margins={"top": 72})
    r2_ok = (r2.get("ok") and r2["changedFields"] == ["margins"]
             and r2["section"]["margins"] == {"top": 72.0, "bottom": 36.0, "left": 54.5, "right": 54.5})
    r3 = d4.update_section("section-0001", title="封面节")
    r3_ok = (r3.get("ok") and r3["changedFields"] == ["name"]
             and r3["section"]["name"] == "封面节")
    r4a = d4.set_section_header_footer("section-0001", header_text="封面页眉", footer_text="节脚")
    r4b = d4.set_section_header_footer("section-0001", footer_text="")
    r4_ok = (r4a.get("ok") and r4b.get("ok") and r4b["changedFields"] == ["footerText"]
             and r4b["section"]["headerText"] == "封面页眉" and r4b["section"]["footerText"] == "")
    r5 = d4.set_section_orientation("section-0002", "portrait")
    r6 = d4.set_section_margins("section-0002", {"left": 72})
    r7 = d4.set_page_numbering("section-0002", restart_at=7)
    r8 = d4.set_section_page_numbering("section-0002", continue_from_previous=True)
    r5_8_ok = (r5.get("ok") and r5["section"]["orientation"] == "portrait"
               and r6.get("ok") and r6["section"]["margins"]["left"] == 72.0
               and r7.get("ok") and r7["section"]["pageNumbering"] == {"mode": "restart", "start": 7, "format": "decimal"}
               and r8.get("ok") and r8["section"]["pageNumbering"] == {"mode": "continue", "start": None, "format": "decimal"})
    noop_before = copy.deepcopy(d4.to_snapshot())
    r9 = d4.update_section("section-0002")
    r10 = d4.update_section("section-0002", orientation="portrait")
    noop_ok = (r9.get("ok") and r9.get("noChange") is True and r9.get("changedFields") == []
               and r10.get("ok") and r10.get("noChange") is True
               and r10.get("changedFields") == []
               and d4.to_snapshot() == noop_before)
    gsec = d4.get_section("section-0002")
    lsec = [s for s in d4.list_sections()["sections"] if s["sectionId"] == "section-0002"][0]
    slay = d4.section_layout("section-0002")
    api_ok = (gsec.get("ok") and gsec["section"] == lsec
              and slay.get("ok") and slay["section"] == lsec
              and all(p["sectionId"] == "section-0002" for p in slay["pages"])
              and slay["pageCount"] == len(slay["pages"]))
    s03_ok = r1_ok and r2_ok and r3_ok and r4_ok and r5_8_ok and noop_ok and api_ok
    check("S03_update_section_settings_aliases_no_change_and_section_views", s03_ok,
          {"updatedSection": r["section"], "changedFields": r.get("changedFields"),
           "marginsPartial": r2["section"]["margins"],
           "titleAlias": r3["section"]["name"],
           "headerFooter": {"header": r4b["section"]["headerText"],
                            "footer": r4b["section"]["footerText"]},
           "numberingRestart": r7["section"]["pageNumbering"],
           "numberingContinue": r8["section"]["pageNumbering"],
           "noChange": {"response": r9.get("noChange"), "fields": r9.get("changedFields")},
           "sectionLayoutPages": slay.get("pageCount")})

    d5 = fresh("f04-s04", units=24, capacity=8)
    v1 = para(d5, "校验段一")
    para(d5, "校验段二")
    d5.add_section_break()
    d5.update_section("section-0002", header_text="有效页眉", name="有效节")
    v2 = para(d5, "校验段三")
    base = copy.deepcopy(d5.to_snapshot())
    base_plan = d5.page_plan()["planDigest"]
    base_undo, base_redo = len(d5.undo_stack), len(d5.redo_stack)

    def unchanged():
        return (d5.to_snapshot() == base and d5.page_plan()["planDigest"] == base_plan
                and len(d5.undo_stack) == base_undo and len(d5.redo_stack) == base_redo)

    cases = [
        ("S04_orientation_invalid", lambda: d5.update_section("section-0002", orientation="diagonal"),
         "validation_failed", "invalid_orientation"),
        ("S04_margins_negative", lambda: d5.update_section("section-0002", margins={"top": -1}),
         "validation_failed", "invalid_margins"),
        ("S04_margins_unknown_field", lambda: d5.update_section("section-0002", margins={"gutter": 1}),
         "validation_failed", "invalid_margins"),
        ("S04_margins_bool", lambda: d5.update_section("section-0002", margins={"top": True}),
         "validation_failed", "invalid_margins"),
        ("S04_margins_nan", lambda: d5.update_section("section-0002", margins={"top": float("nan")}),
         "validation_failed", "invalid_margins"),
        ("S04_margins_inf", lambda: d5.update_section("section-0002", margins={"top": float("inf")}),
         "validation_failed", "invalid_margins"),
        ("S04_header_non_string", lambda: d5.update_section("section-0002", header_text=123),
         "validation_failed", "invalid_header_footer"),
        ("S04_header_too_long", lambda: d5.update_section("section-0002", header_text="页" * 257),
         "validation_failed", "header_footer_too_long"),
        ("S04_footer_bad_placeholder", lambda: d5.update_section("section-0002", footer_text="{mystery}"),
         "validation_failed", "invalid_header_footer_placeholder"),
        ("S04_numbering_format", lambda: d5.update_section(
            "section-0002", page_numbering={"mode": "restart", "start": 1, "format": "roman"}),
         "validation_failed", "invalid_page_number_format"),
        ("S04_numbering_mode", lambda: d5.update_section(
            "section-0002", page_numbering={"mode": "weird", "start": 1, "format": "decimal"}),
         "validation_failed", "invalid_page_numbering"),
        ("S04_numbering_continue_start", lambda: d5.update_section(
            "section-0002", page_numbering={"mode": "continue", "start": 3, "format": "decimal"}),
         "validation_failed", "invalid_page_numbering"),
        ("S04_numbering_start_zero", lambda: d5.set_page_numbering("section-0002", restart_at=0),
         "validation_failed", "invalid_page_numbering"),
        ("S04_numbering_both", lambda: d5.set_page_numbering(
            "section-0002", restart_at=2, continue_from_previous=True),
         "validation_failed", "invalid_page_numbering"),
        ("S04_numbering_continue_false", lambda: d5.set_page_numbering(
            "section-0002", continue_from_previous=False),
         "validation_failed", "invalid_page_numbering"),
        ("S04_name_too_long", lambda: d5.update_section("section-0002", name="节" * 81),
         "validation_failed", "section_name_too_long"),
        ("S04_name_title_conflict", lambda: d5.update_section("section-0002", name="甲", title="乙"),
         "validation_failed", "invalid_section_name"),
        ("S04_unknown_field", lambda: d5.configure_section("section-0002", bogus=1),
         "validation_failed", "unknown_section_field"),
        ("S04_unknown_section", lambda: d5.update_section("section-9999", orientation="landscape"),
         "not_found", "section_not_found"),
        ("S04_unknown_get_section", lambda: d5.get_section("section-9999"),
         "not_found", "section_not_found"),
        ("S04_unknown_section_layout", lambda: d5.section_layout("section-9999"),
         "not_found", "section_not_found"),
        ("S04_break_both_positions", lambda: d5.add_section_break(
            after_block_id=v1, before_block_id=v2),
         "validation_failed", "invalid_section_break_position"),
        ("S04_break_unknown_block", lambda: d5.add_section_break(after_block_id="p_missing"),
         "not_found", "block_not_found"),
        ("S04_break_before_first", lambda: d5.add_section_break(before_block_id=v1),
         "validation_failed", "section_break_at_start"),
    ]
    errs_ok = True
    reasons = []
    for tag, fn, code, reason in cases:
        resp = fn()
        reasons.append({"tag": tag, "code": (resp.get("error") or {}).get("code"),
                        "reason": ((resp.get("error") or {}).get("scope") or {}).get("reason")})
        if not err_check(tag, resp, code, reason):
            errs_ok = False
        if not unchanged():
            errs_ok = False
    empty_doc = fresh("f04-s04-empty", units=24, capacity=8)
    empty_before = copy.deepcopy(empty_doc.to_snapshot())
    empty_err = empty_doc.add_section_break()
    empty_ok = (err_check("S04_empty_doc_break", empty_err,
                          "validation_failed", "section_break_at_start")
                and empty_doc.to_snapshot() == empty_before)
    s04_ok = errs_ok and empty_ok and unchanged()
    check("S04_invalid_section_break_numbering_header_errors_pact_atomic", s04_ok,
          {"errorCount": len(cases) + 1, "allAtomic": bool(errs_ok and unchanged()),
           "reasons": reasons,
           "emptyDocError": ((empty_err.get("error") or {}).get("scope") or {}).get("reason")})
    EXTRAS["sectionsBlocks"] = {
        "S01": {"initialSectionId": sec0.get("sectionId"),
                "initialBlockIds": sec0.get("blockIds"),
                "breakBlockIds": [sb1, sb2, sb3],
                "finalSectionIds": [s["sectionId"] for s in secs3["sections"]],
                "finalSectionBlockIds": [s["blockIds"] for s in secs3["sections"]],
                "finalPageCount": secs3["pageCount"]},
        "S02": {"consecutiveSectionIds": [s["sectionId"] for s in secs_b["sections"]],
                "consecutiveBlockIds": [s["blockIds"] for s in secs_b["sections"]],
                "planPageBlockIds": [p["blockIds"] for p in plan_b["pages"]],
                "deleteMerge": del1.get("result"), "secondDeleteMerge": del2.get("result"),
                "undoRestored": bool(undo_ok), "redoRestored": bool(redo_ok),
                "startBreakGuard": {
                    "error": ((bad_del.get("error") or {}).get("scope") or {}).get("reason"),
                    "stateUnchanged": d3.to_snapshot() == snap3_before},
                "copyBreakGuard": {
                    "error": ((bad_copy.get("error") or {}).get("scope") or {}).get("reason"),
                    "stateUnchanged": d3.to_snapshot() == snap3_before}},
        "S03": {"section": r.get("section"), "changedFields": r.get("changedFields"),
                "partialMargins": r2.get("section", {}).get("margins"),
                "titleAlias": r3.get("section", {}).get("name"),
                "headerFooter": {"headerText": r4b.get("section", {}).get("headerText"),
                                 "footerText": r4b.get("section", {}).get("footerText")},
                "restart": r7.get("section", {}).get("pageNumbering"),
                "continue": r8.get("section", {}).get("pageNumbering"),
                "noChange": r9.get("noChange"),
                "sectionLayoutPages": slay.get("pageCount")},
        "S04": {"errors": reasons, "allAtomic": bool(errs_ok and unchanged()),
                "emptyDocError": ((empty_err.get("error") or {}).get("scope") or {}).get("reason")},
    }


# ---------------- H: headers / footers / placeholders ----------------
def run_headers_footers_tests(schema):
    d = fresh("f04-h01", units=10, capacity=2)
    a = para(d, "一二三四五六七八九十")
    b = para(d, "甲乙丙丁戊己庚辛壬癸")
    br = d.add_section_break()
    para(d, "子丑寅卯辰巳午未申酉")
    c = d.blocks[-1]["id"]
    set1 = d.set_section_header_footer(
        "section-0001", header_text="实验档案·第一章 {sectionPage}/{sectionPages}（总 {page}/{pages}）",
        footer_text="页脚：第 {page} 页")
    set2 = d.set_section_header_footer("section-0002", header_text="第二章 页眉", footer_text="")
    plan = d.page_plan()
    pages = plan["pages"]
    h01_ok = (set1.get("ok") and set2.get("ok") and len(pages) == 3
              and pages[0]["headerText"] == "实验档案·第一章 1/2（总 1/3）"
              and pages[0]["footerText"] == "页脚：第 1 页"
              and pages[1]["headerText"] == "实验档案·第一章 2/2（总 2/3）"
              and pages[1]["footerText"] == "页脚：第 2 页"
              and pages[2]["headerText"] == "第二章 页眉"
              and pages[2]["footerText"] == ""
              and plan["sections"][0]["headerText"] == "实验档案·第一章 {sectionPage}/{sectionPages}（总 {page}/{pages}）"
              and plan["sections"][0]["blockIds"] == [a, b]
              and plan["sections"][1]["blockIds"] == [c]
              and plan["bodyBlockCount"] == 3 and plan["sectionBreakCount"] == 1
              and len(d.blocks) == 4 and [blk["type"] for blk in d.blocks]
              == ["paragraph", "paragraph", "section_break", "paragraph"]
              and [t["id"] for t in d.paragraph_texts()] == [a, b, c]
              and all("页眉" not in t["text"] and "页脚" not in t["text"]
                      for t in d.paragraph_texts())
              and all("页眉" not in blk.get("text", "") and "页脚" not in blk.get("text", "")
                      for blk in d.to_snapshot()["blocks"]))
    clear = d.set_section_header_footer("section-0001", footer_text="")
    set3 = d.set_section_header_footer("section-0002", footer_text="尾页页脚")
    plan2 = d.page_plan()
    clear_ok = (clear.get("ok") and clear["changedFields"] == ["footerText"]
                and plan2["pages"][0]["footerText"] == ""
                and plan2["pages"][1]["footerText"] == ""
                and plan2["pages"][0]["headerText"] == "实验档案·第一章 1/2（总 1/3）"
                and set3.get("ok") and plan2["pages"][2]["footerText"] == "尾页页脚")
    h01_ok = h01_ok and clear_ok
    check("H01_per_section_unicode_headers_footers_clearing_render_and_excluded_from_body", h01_ok,
          {"pageCount": plan["pageCount"], "pages": [
              {"pageIndex": p["pageIndex"], "sectionId": p["sectionId"],
               "headerText": p["headerText"], "footerText": p["footerText"],
               "blockIds": p["blockIds"]} for p in pages],
           "afterClear": [p["footerText"] for p in plan2["pages"]],
           "blocks": [blk["type"] for blk in d.blocks],
           "bodyBlockCount": plan["bodyBlockCount"]})

    d2 = fresh("f04-h02", units=20, capacity=6)
    para(d2, "占位符测试")
    ok_headers = []
    for text, expected in [
        ("字面量 {{page}} 和 }} 实际 {page}/{pages}/{sectionPage}/{sectionPages}",
         "字面量 {page} 和 } 实际 1/1/1/1"),
        ("{{ {page} }}", "{ 1 }"),
        ("页" * 256, "页" * 256),
    ]:
        res = d2.set_section_header_footer("section-0001", header_text=text)
        rendered = d2.page_plan()["pages"][0]["headerText"]
        ok_headers.append(bool(res.get("ok") and rendered == expected))
    foot = d2.set_section_header_footer("section-0001", footer_text="F {{x}} {sectionPage}")
    ok_foot = foot.get("ok") and d2.page_plan()["pages"][0]["footerText"] == "F {x} 1"
    base = copy.deepcopy(d2.to_snapshot())
    base_plan = d2.page_plan()["planDigest"]
    bad_cases = [
        ("H02_header_257", lambda: d2.set_section_header_footer(
            "section-0001", header_text="页" * 257), "header_footer_too_long"),
        ("H02_header_non_string", lambda: d2.set_section_header_footer(
            "section-0001", header_text=123), "invalid_header_footer"),
        ("H02_header_unknown", lambda: d2.set_section_header_footer(
            "section-0001", header_text="页眉 {foo}"), "invalid_header_footer_placeholder"),
        ("H02_header_unterminated", lambda: d2.set_section_header_footer(
            "section-0001", header_text="页眉 {page"), "invalid_header_footer_placeholder"),
        ("H02_footer_unmatched", lambda: d2.set_section_header_footer(
            "section-0001", footer_text="页脚 } 尾"), "invalid_header_footer_placeholder"),
        ("H02_footer_unknown", lambda: d2.set_section_header_footer(
            "section-0001", footer_text="{unknown}"), "invalid_header_footer_placeholder"),
    ]
    bad_ok = True
    bad_detail = []
    for tag, fn, reason in bad_cases:
        resp = fn()
        bad_detail.append({"tag": tag, "code": (resp.get("error") or {}).get("code"),
                           "reason": ((resp.get("error") or {}).get("scope") or {}).get("reason")})
        if not err_check(tag, resp, "validation_failed", reason):
            bad_ok = False
        if d2.to_snapshot() != base or d2.page_plan()["planDigest"] != base_plan:
            bad_ok = False
    h02_ok = all(ok_headers) and ok_foot and bad_ok
    check("H02_placeholders_escapes_limits_type_errors_atomic", h02_ok,
          {"renderedSamples": [x if not (isinstance(x, str) and len(x) > 20) else "<256 chars>" for x in ok_headers],
           "footerRendered": ok_foot, "badCases": bad_detail,
           "stateUnchanged": d2.to_snapshot() == base})

    d3 = fresh("f04-h03", units=20, capacity=6)
    para(d3, "旧文档正文")
    legacy_keys = set(d3.to_snapshot())
    sh1 = d3.set_header("旧页眉 实验", "Header")
    legacy_ok = (sh1.get("ok") and d3.header == {"text": "旧页眉 实验", "style": "Header"}
                 and legacy_keys == LEGACY_SNAPSHOT_KEYS
                 and "sections" not in d3.to_snapshot()
                 and d3.to_snapshot()["header"] == {"text": "旧页眉 实验", "style": "Header"}
                 and d3.page_plan()["pages"][0]["headerText"] == "旧页眉 实验"
                 and d3.page_plan()["sections"][0]["headerText"] == "旧页眉 实验")
    sh2 = d3.set_header("第 {page} 页", "Header")
    template_ok = (sh2.get("ok") and d3.header["text"] == "第 {page} 页"
                   and d3.to_snapshot()["header"]["text"] == "第 {page} 页"
                   and d3.page_plan()["pages"][0]["headerText"] == "第 1 页"
                   and d3.export_snapshot()["header"] == {"text": "第 {page} 页", "style": "Header"})
    before_bad = copy.deepcopy(d3.to_snapshot())
    bad_style = d3.set_header("x", "MissingStyle")
    bad_ph = d3.set_header("坏 {nope}", "Header")
    bad_ok = (err_check("H03_bad_header_style", bad_style, "invalid_request", "style_not_found")
              and err_check("H03_bad_header_placeholder", bad_ph,
                            "validation_failed", "invalid_header_footer_placeholder")
              and d3.to_snapshot() == before_bad)
    d3.add_section_break()
    sec_after = d3.list_sections()["sections"]
    inherit_ok = (sec_after[0]["headerText"] == "第 {page} 页"
                  and sec_after[1]["headerText"] == "" and len(sec_after) == 2)
    sh3 = d3.set_header("统一页眉", "Header")
    sec_mid = d3.list_sections()["sections"]
    mirror_ok = (sh3.get("ok") and d3.header == {"text": "统一页眉", "style": "Header"}
                 and sec_mid[0]["headerText"] == "统一页眉"
                 and sec_mid[1]["headerText"] == "")
    sec2_set = d3.set_section_header_footer("section-0002", header_text="第二节页眉",
                                            footer_text="第二节页脚")
    plan3 = d3.page_plan()
    pages3 = plan3["pages"]
    export3 = d3.export_snapshot()
    compat_ok = (sec2_set.get("ok") and d3.header == {"text": "统一页眉", "style": "Header"}
                 and export3["header"] == {"text": "统一页眉", "style": "Header"}
                 and len(pages3) >= 2
                 and pages3[0]["headerText"] == "统一页眉" and pages3[0]["footerText"] == ""
                 and any(pg["sectionId"] == "section-0002"
                         and pg["headerText"] == "第二节页眉"
                         and pg["footerText"] == "第二节页脚" for pg in pages3)
                 and d3.paragraph_texts()[0]["text"] == "旧文档正文")
    h03_ok = legacy_ok and template_ok and bad_ok and inherit_ok and mirror_ok and compat_ok
    check("H03_legacy_set_header_doc_header_first_section_and_docx_single_header", h03_ok,
          {"legacyHeader": d3.header, "legacySnapshotKeys": sorted(legacy_keys),
           "templateHeader": d3.to_snapshot()["header"],
           "exportHeader": export3["header"],
           "firstPageHeader": pages3[0]["headerText"] if pages3 else None,
           "secondSectionHeaders": [
               {"pageIndex": p["pageIndex"], "sectionId": p["sectionId"],
                "headerText": p["headerText"], "footerText": p["footerText"]}
               for p in pages3 if p["sectionId"] == "section-0002"][:3],
           "inheritOk": bool(inherit_ok), "mirrorOk": bool(mirror_ok),
           "badAtomic": d3.to_snapshot() != before_bad})
    EXTRAS["headersFootersNumbers"] = {
        "H01": {"pages": [{"pageIndex": p["pageIndex"], "sectionId": p["sectionId"],
                           "headerText": p["headerText"], "footerText": p["footerText"],
                           "blockIds": p["blockIds"]} for p in pages],
                "afterClear": [p["footerText"] for p in plan2["pages"]],
                "bodyBlockCount": plan["bodyBlockCount"],
                "sectionBreakCount": plan["sectionBreakCount"]},
        "H02": {"renderedSamples": [x if not (isinstance(x, str) and len(x) > 20) else "<256 chars>"
                                    for x in ok_headers],
                "footerRendered": ok_foot, "errors": bad_detail},
        "H03": {"legacyHeader": {"text": "统一页眉", "style": "Header"},
                "snapshotHeader": export3["header"],
                "firstPageHeader": pages3[0]["headerText"] if pages3 else None,
                "section2HeaderFooter": [{"headerText": p["headerText"],
                                          "footerText": p["footerText"]}
                                         for p in pages3 if p["sectionId"] == "section-0002"],
                "inheritOk": bool(inherit_ok), "mirrorOk": bool(mirror_ok)},
    }


# ---------------- N: page numbering ----------------
def make_numbering_doc(sid="f04-num", units=10, capacity=2):
    d = DocumentSession(sid, page_units=units, page_capacity=capacity)
    a = para(d, "一二三四五六七八九十")
    b = para(d, "甲乙丙丁戊己庚辛壬癸")
    sb1 = d.add_section_break()["result"]["blockId"]
    sb2 = d.add_section_break()["result"]["blockId"]
    c = para(d, "子丑寅卯辰巳午未申酉")
    e = para(d, "戌亥子丑寅卯辰巳午未")
    return d, {"p": [a, b, c, e], "breaks": [sb1, sb2]}


def numbering_lists(plan):
    return [[p["pageNumber"] for p in plan["pages"] if p["sectionId"] == s["sectionId"]]
            for s in plan["sections"]]


def run_page_numbering_tests(schema):
    d, ids = make_numbering_doc("f04-n01")
    counts = [s["pageCount"] for s in d.page_plan()["sections"]]
    set_restart = d.set_page_numbering("section-0001", restart_at=5)
    plan = d.page_plan()
    lists = numbering_lists(plan)
    displays = [p["displayPageNumber"] for p in plan["pages"]]
    n01_ok = (counts == [2, 1, 2] and set_restart.get("ok")
              and lists == [[5, 6], [7], [8, 9]]
              and displays == ["5", "6", "7", "8", "9"]
              and all(isinstance(p["pageNumber"], int) for p in plan["pages"])
              and all(p["pageNumberFormat"] == "decimal" for p in plan["pages"])
              and all(p["displayPageNumber"] == str(p["pageNumber"]) for p in plan["pages"]))
    reset = d.set_page_numbering("section-0001", restart_at=1)
    lists_reset = numbering_lists(d.page_plan())
    upd = d.update_section("section-0001", page_numbering={"mode": "restart", "start": 10, "format": "decimal"})
    lists_upd = numbering_lists(d.page_plan())
    before = copy.deepcopy(d.to_snapshot())
    bad_fmt = d.update_section("section-0001", page_numbering={"mode": "restart", "start": 1, "format": "roman"})
    bad_start = d.set_page_numbering("section-0001", restart_at=True)
    bad_start2 = d.update_section("section-0001", page_numbering={"mode": "restart", "start": 1.5, "format": "decimal"})
    bad_cont = d.update_section("section-0001", page_numbering={"mode": "continue", "start": 4, "format": "decimal"})
    bad_ok = (err_check("N01_format_roman", bad_fmt, "validation_failed", "invalid_page_number_format")
              and err_check("N01_start_bool", bad_start, "validation_failed", "invalid_page_numbering")
              and err_check("N01_start_float", bad_start2, "validation_failed", "invalid_page_numbering")
              and err_check("N01_continue_with_start", bad_cont, "validation_failed", "invalid_page_numbering")
              and d.to_snapshot() == before)
    n01_ok = (n01_ok and reset.get("ok") and lists_reset == [[1, 2], [3], [4, 5]]
              and upd.get("ok") and lists_upd == [[10, 11], [12], [13, 14]] and bad_ok)
    check("N01_restart_start_decimal_display_and_invalid_numbering_atomic", n01_ok,
          {"pageCounts": counts, "restartAt5": lists, "displays": displays,
           "reset1": lists_reset, "restart10": lists_upd,
           "errors": {"format": ((bad_fmt.get("error") or {}).get("scope") or {}).get("reason"),
                      "startBool": ((bad_start.get("error") or {}).get("scope") or {}).get("reason"),
                      "startFloat": ((bad_start2.get("error") or {}).get("scope") or {}).get("reason"),
                      "continueStart": ((bad_cont.get("error") or {}).get("scope") or {}).get("reason")},
           "stateUnchanged": d.to_snapshot() == before})

    d2, _ = make_numbering_doc("f04-n02")
    default_plan = d2.page_plan()
    default_lists = numbering_lists(default_plan)
    d2.update_section("section-0002", page_numbering={"mode": "restart", "start": 20, "format": "decimal"})
    restart_lists = numbering_lists(d2.page_plan())
    d2.set_page_numbering("section-0001", restart_at=7)
    after_sec1 = numbering_lists(d2.page_plan())
    d2.update_section("section-0002", page_numbering={"mode": "continue", "start": None, "format": "decimal"})
    cont_plan = d2.page_plan()
    cont_lists = numbering_lists(cont_plan)
    d2.update_section("section-0001", page_numbering={"mode": "continue", "start": None, "format": "decimal"})
    first_cont_plan = d2.page_plan()
    first_lists = numbering_lists(first_cont_plan)
    pages = cont_plan["pages"]
    flags_ok = (len(pages) == 5
                and [p["pageIndex"] for p in pages] == [1, 2, 3, 4, 5]
                and [p["sectionId"] for p in pages]
                == ["section-0001", "section-0001", "section-0002", "section-0003", "section-0003"]
                and [p["sectionIndex"] for p in pages] == [1, 1, 2, 3, 3]
                and [p["sectionPageNumber"] for p in pages] == [1, 2, 1, 1, 2]
                and [p["sectionPageCount"] for p in pages] == [2, 2, 1, 2, 2]
                and [p["isSectionFirstPage"] for p in pages] == [True, False, True, True, False]
                and [p["isSectionLastPage"] for p in pages] == [False, True, True, False, True]
                and [p["isDocumentFirstPage"] for p in pages] == [True, False, False, False, False]
                and [p["isDocumentLastPage"] for p in pages] == [False, False, False, False, True]
                and all(page_keys_ok(p) for p in pages))
    n02_ok = (default_lists == [[1, 2], [3], [4, 5]]
              and restart_lists == [[1, 2], [20], [21, 22]]
              and after_sec1 == [[7, 8], [20], [21, 22]]
              and cont_lists == [[7, 8], [9], [10, 11]]
              and first_lists == [[1, 2], [3], [4, 5]]
              and flags_ok)
    check("N02_continue_restart_across_sections_empty_section_flags", n02_ok,
          {"default": default_lists, "sec2Restart20": restart_lists,
           "sec1Restart7": after_sec1, "sec2Continue": cont_lists,
           "firstSectionContinue": first_lists,
           "pages": [{"pageIndex": p["pageIndex"], "sectionId": p["sectionId"],
                      "sectionPageNumber": p["sectionPageNumber"],
                      "pageNumber": p["pageNumber"], "blockIds": p["blockIds"],
                      "isSectionFirstPage": p["isSectionFirstPage"]} for p in pages]})

    d3, _ = make_numbering_doc("f04-n03")
    d3.set_section_header_footer("section-0001",
                                 header_text="H {page}/{pages} S {sectionPage}/{sectionPages}",
                                 footer_text="F {page}")
    d3.set_section_header_footer("section-0002", header_text="空节 {page}/{pages}",
                                 footer_text="SF {sectionPage}/{sectionPages}")
    d3.set_section_header_footer("section-0003",
                                 header_text="尾 {page}/{pages} {sectionPage}/{sectionPages}",
                                 footer_text="")
    plan_a = d3.page_plan()
    snap_a = copy.deepcopy(d3.to_snapshot())
    plan_a2 = d3.page_plan()
    headers_a = [p["headerText"] for p in plan_a["pages"]]
    footers_a = [p["footerText"] for p in plan_a["pages"]]
    before_edit = copy.deepcopy(d3.to_snapshot())
    deterministic_ok = (plan_a["planDigest"] == plan_a2["planDigest"]
                        and plan_a["pages"] == plan_a2["pages"]
                        and d3.to_snapshot() == before_edit)
    d3.set_page_numbering("section-0001", restart_at=10)
    plan_b = d3.page_plan()
    headers_b = [p["headerText"] for p in plan_b["pages"]]
    page_digest_ok = all(p["pageDigest"] == recompute_page_digest(p) for p in plan_b["pages"])
    plan_digest_ok = plan_b["planDigest"] == recompute_plan_digest(plan_b)
    n03_ok = (headers_a == ["H 1/5 S 1/2", "H 2/5 S 2/2", "空节 3/5",
                            "尾 4/5 1/2", "尾 5/5 2/2"]
              and footers_a == ["F 1", "F 2", "SF 1/1", "", ""]
              and headers_b == ["H 10/5 S 1/2", "H 11/5 S 2/2", "空节 12/5",
                                "尾 13/5 1/2", "尾 14/5 2/2"]
              and numbering_lists(plan_b) == [[10, 11], [12], [13, 14]]
              and all(p["headerText"].find("{") < 0 and p["footerText"].find("{") < 0
                      for p in plan_b["pages"])
              and page_digest_ok and plan_digest_ok and deterministic_ok
              and plan_a["planDigest"] != plan_b["planDigest"]
              and plan_a["pages"][0]["pageDigest"] != plan_b["pages"][0]["pageDigest"]
              and recompute_plan_digest(plan_a) == plan_a["planDigest"])
    check("N03_placeholder_semantics_numbering_edits_page_and_plan_digests", n03_ok,
          {"headersDefault": headers_a, "footersDefault": footers_a,
           "headersRestart10": headers_b,
           "numbersRestart10": numbering_lists(plan_b),
           "planDigestDefault": plan_a["planDigest"],
           "planDigestRestart10": plan_b["planDigest"],
           "pageDigestsRecomputed": bool(page_digest_ok),
           "planDigestRecomputed": bool(plan_digest_ok),
           "stateUnchangedOnRead": bool(deterministic_ok)})
    EXTRAS["headersFootersNumbers"].update({
        "N01": {"pageCounts": counts, "restartAt5": lists, "displays": displays,
                "reset1": lists_reset, "restart10": lists_upd},
        "N02": {"default": default_lists, "sec2Restart20": restart_lists,
                "sec1Restart7": after_sec1, "sec2Continue": cont_lists,
                "firstSectionContinue": first_lists,
                "pageNumbers": [p["pageNumber"] for p in pages],
                "sectionPageNumbers": [p["sectionPageNumber"] for p in pages]},
        "N03": {"headersDefault": headers_a, "footersDefault": footers_a,
                "headersRestart10": headers_b,
                "planDigestDefault": plan_a["planDigest"],
                "planDigestRestart10": plan_b["planDigest"],
                "pageDigestFirstDefault": plan_a["pages"][0]["pageDigest"],
                "pageDigestFirstRestart10": plan_b["pages"][0]["pageDigest"]},
    })


# ---------------- L: landscape / pagination ----------------
def run_landscape_pagination_tests(schema):
    d = fresh("f04-l01", units=24, capacity=8)
    p1 = para(d, "A" * 120)
    p2 = para(d, "B" * 120)
    sb = d.add_section_break()["result"]["blockId"]
    d.update_section("section-0002", orientation="landscape")
    p3 = para(d, "C" * 120)
    p4 = para(d, "D" * 120)
    plan = d.page_plan()
    pages = plan["pages"]
    secs = plan["sections"]
    spans = plan["blockSpans"]
    l01_ok = (plan["schema"] == PAGE_PLAN_SCHEMA and plan["pageCount"] == 4
              and plan["pageMetrics"] == {
                  "portrait": {"unitsPerLine": 24, "lineCapacity": 8},
                  "landscape": {"unitsPerLine": 48, "lineCapacity": 4}}
              and [s["sectionId"] for s in secs] == ["section-0001", "section-0002"]
              and [s["orientation"] for s in secs] == ["portrait", "landscape"]
              and [s["blockIds"] for s in secs] == [[p1, p2], [p3, p4]]
              and [s["pageCount"] for s in secs] == [2, 2]
              and [s["firstPageIndex"] for s in secs] == [1, 3]
              and [s["lastPageIndex"] for s in secs] == [2, 4]
              and [s["pageNumbers"] for s in secs] == [[1, 2], [3, 4]]
              and [s["unitsPerLine"] for s in secs] == [24, 48]
              and [s["lineCapacity"] for s in secs] == [8, 4]
              and [p["pageIndex"] for p in pages] == [1, 2, 3, 4]
              and [p["sectionId"] for p in pages] == ["section-0001", "section-0001",
                                                      "section-0002", "section-0002"]
              and [p["orientation"] for p in pages] == ["portrait", "portrait",
                                                         "landscape", "landscape"]
              and [p["pageNumber"] for p in pages] == [1, 2, 3, 4]
              and [p["layout"] for p in pages] == [
                  {"unitsPerLine": 24, "lineCapacity": 8},
                  {"unitsPerLine": 24, "lineCapacity": 8},
                  {"unitsPerLine": 48, "lineCapacity": 4},
                  {"unitsPerLine": 48, "lineCapacity": 4}]
              and [p["blockIds"] for p in pages] == [[p1], [p2], [p3], [p4]]
              and [p["firstBlockId"] for p in pages] == [p1, p2, p3, p4]
              and [p["lastBlockId"] for p in pages] == [p1, p2, p3, p4]
              and [p["items"][0]["lines"] for p in pages] == [5, 5, 3, 3]
              and [p["isSectionFirstPage"] for p in pages] == [True, False, True, False]
              and spans[p1]["startPage"] == 1 and spans[p1]["endPage"] == 1
              and spans[p1]["lines"] == 5 and spans[p1]["sectionId"] == "section-0001"
              and spans[p2]["startPage"] == 2 and spans[p2]["endPage"] == 2
              and spans[p2]["lines"] == 5
              and spans[p3]["startPage"] == 3 and spans[p3]["endPage"] == 3
              and spans[p3]["localStartPage"] == 1 and spans[p3]["lines"] == 3
              and spans[p3]["sectionId"] == "section-0002" and spans[p3]["sectionIndex"] == 2
              and spans[p4]["startPage"] == 4 and spans[p4]["endPage"] == 4
              and spans[p4]["localStartPage"] == 2 and spans[p4]["lines"] == 3
              and all(page_keys_ok(p) for p in pages)
              and len({p["pageDigest"] for p in pages}) == 4
              and plan["bodyBlockCount"] == 4 and plan["sectionBreakCount"] == 1
              and plan["sectionBreakIds"] == [sb])
    check("L01_mixed_portrait_landscape_capacity_page_order_blocks_and_spans", l01_ok,
          {"pageCount": plan["pageCount"], "pageMetrics": plan["pageMetrics"],
           "sections": [{"sectionId": s["sectionId"], "orientation": s["orientation"],
                         "blockIds": s["blockIds"], "pageCount": s["pageCount"],
                         "pageNumbers": s["pageNumbers"], "unitsPerLine": s["unitsPerLine"],
                         "lineCapacity": s["lineCapacity"]} for s in secs],
           "pages": [{"pageIndex": p["pageIndex"], "orientation": p["orientation"],
                      "pageNumber": p["pageNumber"], "blockIds": p["blockIds"],
                      "layout": p["layout"]} for p in pages],
           "spans": {bid: {"startPage": spans[bid]["startPage"],
                           "endPage": spans[bid]["endPage"],
                           "localStartPage": spans[bid]["localStartPage"],
                           "lines": spans[bid]["lines"]} for bid in (p1, p2, p3, p4)}})

    d2 = fresh("f04-l02", units=20, capacity=8)
    rows1 = [["R%dC1" % i, "R%dC2" % i] for i in range(10)]
    t1 = d2.insert_table(rows1, caption_title="纵向数据表", header_row=True,
                         bookmark="tbl_long")["result"]["blockId"]
    sb2 = d2.add_section_break()["result"]["blockId"]
    d2.update_section("section-0002", orientation="landscape")
    rows2 = [["L%dC1" % i, "L%dC2" % i] for i in range(6)]
    t2 = d2.insert_table(rows2, caption_title="横向附表", header_row=True,
                         bookmark="tbl_wide")["result"]["blockId"]
    plan2 = d2.page_plan()
    pages2 = plan2["pages"]
    splits = plan2["tableSplits"]
    spans2 = plan2["blockSpans"]
    l02_ok = (plan2["pageCount"] == 4 and len(splits) == 2
              and splits[0]["tableId"] == t1 and splits[0]["sectionId"] == "section-0001"
              and splits[0]["sectionIndex"] == 1
              and splits[0]["startPage"] == 1 and splits[0]["endPage"] == 2
              and splits[0]["localStartPage"] == 1 and splits[0]["localEndPage"] == 2
              and [pr["page"] for pr in splits[0]["pageRows"]] == [1, 2]
              and [pr["localPage"] for pr in splits[0]["pageRows"]] == [1, 2]
              and [r for pr in splits[0]["pageRows"] for r in pr["rows"]] == list(range(10))
              and splits[1]["tableId"] == t2 and splits[1]["sectionId"] == "section-0002"
              and splits[1]["sectionIndex"] == 2
              and splits[1]["startPage"] == 3 and splits[1]["endPage"] == 4
              and splits[1]["localStartPage"] == 1 and splits[1]["localEndPage"] == 2
              and [pr["page"] for pr in splits[1]["pageRows"]] == [3, 4]
              and [pr["localPage"] for pr in splits[1]["pageRows"]] == [1, 2]
              and [r for pr in splits[1]["pageRows"] for r in pr["rows"]] == list(range(6))
              and spans2[t1]["startPage"] == 1 and spans2[t1]["endPage"] == 2
              and spans2[t1]["sectionId"] == "section-0001"
              and spans2[t2]["startPage"] == 3 and spans2[t2]["endPage"] == 4
              and spans2[t2]["localStartPage"] == 1 and spans2[t2]["localEndPage"] == 2
              and spans2[t2]["sectionId"] == "section-0002"
              and [p["blockIds"] for p in pages2] == [[t1], [t1], [t2], [t2]]
              and [p["orientation"] for p in pages2] == ["portrait", "portrait",
                                                         "landscape", "landscape"]
              and [p["pageNumber"] for p in pages2] == [1, 2, 3, 4]
              and any(it["kind"] == "table_header_repeat" for it in pages2[1]["items"])
              and any(it["kind"] == "table_header_repeat" for it in pages2[3]["items"])
              and any(it["kind"] == "table_caption" for it in pages2[0]["items"])
              and any(it["kind"] == "table_caption" for it in pages2[2]["items"])
              and pages2[2]["layout"] == {"unitsPerLine": 40, "lineCapacity": 4}
              and plan2["sectionBreakIds"] == [sb2]
              and d2.bookmarks() == ["tbl_long", "tbl_wide"]
              and plan2["planDigest"] == d2.page_plan()["planDigest"])
    check("L02_table_splits_across_sections_landscape_global_offsets_headers", l02_ok,
          {"pageCount": plan2["pageCount"],
           "splits": [{"tableId": s["tableId"], "sectionId": s["sectionId"],
                       "startPage": s["startPage"], "endPage": s["endPage"],
                       "localStartPage": s["localStartPage"],
                       "localEndPage": s["localEndPage"],
                       "pageRows": [{"page": pr["page"], "localPage": pr["localPage"],
                                     "rows": pr["rows"]} for pr in s["pageRows"]]}
                      for s in splits],
           "pages": [{"pageIndex": p["pageIndex"], "orientation": p["orientation"],
                      "pageNumber": p["pageNumber"], "blockIds": p["blockIds"],
                      "itemKinds": [it["kind"] for it in p["items"]]} for p in pages2],
           "bookmarks": d2.bookmarks()})

    empty_doc = fresh("f04-l03a", units=30, capacity=7)
    plain_doc = fresh("f04-l03b", units=30, capacity=7)
    para(plain_doc, "标题段落", "Heading1")
    para(plain_doc, "正文内容包含中文与English mixed text 1234567890 " * 3, "Normal")
    plain_doc.insert_page_break()
    para(plain_doc, "分页后的正文段落", "Normal")
    plain_doc.insert_table([["A", "B"], ["1", "2"], ["3", "4"], ["5", "6"],
                            ["7", "8"], ["9", "10"], ["11", "12"], ["13", "14"]],
                           caption_title="旧表格", header_row=True)
    long_doc = fresh("f04-l03c", units=10, capacity=3)
    para(long_doc, "这是一个会跨多行且可能超过单页容量的长段落" * 6, "Normal")
    legacy_ok = all(legacy_layout_ok(s) for s in (empty_doc, plain_doc, long_doc))
    legacy_detail = [
        {"name": name, "pageCount": s.page_count(),
         "layoutPageCount": s.layout()["pageCount"],
         "planPageCount": s.page_plan()["pageCount"]}
        for name, s in (("empty", empty_doc), ("plain", plain_doc), ("long", long_doc))]

    d3 = fresh("f04-l03d", units=10, capacity=2)
    para(d3, "一二三四五六七八九十")
    para(d3, "甲乙丙丁戊己庚辛壬癸")
    d3.add_section_break()
    c3 = para(d3, "子丑寅卯辰巳午未申酉")
    plan_a = d3.page_plan()
    snap_a = copy.deepcopy(d3.to_snapshot())
    plan_a2 = d3.page_plan()
    read_deterministic = (plan_a["planDigest"] == plan_a2["planDigest"]
                          and plan_a["pages"] == plan_a2["pages"]
                          and d3.to_snapshot() == snap_a)
    p4 = para(d3, "戌亥子丑寅卯辰巳午未")
    plan_b = d3.page_plan()
    edit_ok = (plan_b["pageCount"] == 4 and plan_a["pageCount"] == 3
               and plan_b["planDigest"] != plan_a["planDigest"]
               and d3.document_version != snap_a["version"])
    undo_edit = d3.undo()
    after_undo = d3.page_plan()
    undo_ok = (undo_edit.get("ok") and after_undo["planDigest"] == plan_a["planDigest"]
               and after_undo["pageCount"] == 3
               and d3.to_snapshot()["blocks"] == snap_a["blocks"]
               and d3.to_snapshot()["sections"] == snap_a["sections"])
    redo_edit = d3.redo()
    redo_ok = (redo_edit.get("ok") and d3.page_plan()["planDigest"] == plan_b["planDigest"]
               and d3.page_plan()["pageCount"] == 4)
    hdr_res = d3.set_section_header_footer("section-0002", header_text="新页眉 {page}")
    plan_h = d3.page_plan()
    header_ok = (hdr_res.get("ok") and plan_h["planDigest"] != plan_b["planDigest"]
                 and plan_h["pageCount"] == 4
                 and any(p["headerText"] == "新页眉 3" for p in plan_h["pages"]))
    undo_h = d3.undo()
    undo_h_ok = undo_h.get("ok") and d3.page_plan()["planDigest"] == plan_b["planDigest"]
    land_res = d3.update_section("section-0002", orientation="landscape")
    plan_l = d3.page_plan()
    landscape_ok = (land_res.get("ok") and plan_l["pageCount"] == 4
                    and plan_l["planDigest"] != plan_b["planDigest"]
                    and all(p["orientation"] == "landscape" and p["layout"] == {
                        "unitsPerLine": 20, "lineCapacity": 1}
                            for p in plan_l["pages"] if p["sectionId"] == "section-0002")
                    and plan_l["blockSpans"][c3]["lines"] == 1
                    and plan_l["blockSpans"][p4]["lines"] == 1
                    and plan_b["blockSpans"][c3]["lines"] == 2)
    num_res = d3.set_page_numbering("section-0002", restart_at=9)
    plan_n = d3.page_plan()
    numbering_ok = (num_res.get("ok") and plan_n["pageCount"] == 4
                    and numbering_lists(plan_n) == [[1, 2], [9, 10]])
    noop_before = copy.deepcopy(d3.to_snapshot())
    noop_res = d3.set_page_numbering("section-0002", restart_at=9)
    noop_ok = (noop_res.get("ok") and noop_res.get("noChange") is True
               and d3.to_snapshot() == noop_before and d3.page_plan()["planDigest"] == plan_n["planDigest"])
    l03_ok = (legacy_ok and read_deterministic and edit_ok and undo_ok and redo_ok
              and header_ok and undo_h_ok and landscape_ok and numbering_ok and noop_ok)
    check("L03_legacy_layout_pagecount_preserved_and_edits_undo_redo_recompute", l03_ok,
          {"legacy": legacy_detail,
           "pageCounts": {"initial": plan_a["pageCount"], "afterInsert": plan_b["pageCount"]},
           "digests": {"initial": plan_a["planDigest"], "afterInsert": plan_b["planDigest"],
                       "afterHeader": plan_h["planDigest"], "afterLandscape": plan_l["planDigest"],
                       "afterNumbering": plan_n["planDigest"]},
           "checks": {"readDeterministic": bool(read_deterministic), "edit": bool(edit_ok),
                      "undo": bool(undo_ok), "redo": bool(redo_ok), "header": bool(header_ok),
                      "undoHeader": bool(undo_h_ok), "landscape": bool(landscape_ok),
                      "numbering": bool(numbering_ok), "noop": bool(noop_ok)}})
    EXTRAS["landscapePagination"] = {
        "L01": {"pageCount": plan["pageCount"], "pageMetrics": plan["pageMetrics"],
                "sections": [{"sectionId": s["sectionId"], "orientation": s["orientation"],
                              "blockIds": s["blockIds"], "pageNumbers": s["pageNumbers"],
                              "unitsPerLine": s["unitsPerLine"],
                              "lineCapacity": s["lineCapacity"]} for s in secs],
                "pages": [{"pageIndex": p["pageIndex"], "orientation": p["orientation"],
                           "pageNumber": p["pageNumber"], "blockIds": p["blockIds"],
                           "layout": p["layout"],
                           "itemLines": [it["lines"] for it in p["items"]]} for p in pages]},
        "L02": {"pageCount": plan2["pageCount"],
                "splits": [{"tableId": s["tableId"], "sectionId": s["sectionId"],
                            "startPage": s["startPage"], "endPage": s["endPage"],
                            "localStartPage": s["localStartPage"],
                            "localEndPage": s["localEndPage"],
                            "pageRows": [{"page": pr["page"], "localPage": pr["localPage"],
                                          "rows": pr["rows"]} for pr in s["pageRows"]]}
                           for s in splits],
                "pages": [{"pageIndex": p["pageIndex"], "orientation": p["orientation"],
                           "pageNumber": p["pageNumber"], "blockIds": p["blockIds"],
                           "itemKinds": [it["kind"] for it in p["items"]]} for p in pages2]},
        "L03": {"legacy": legacy_detail,
                "digests": {"initial": plan_a["planDigest"], "afterInsert": plan_b["planDigest"],
                            "afterHeader": plan_h["planDigest"],
                            "afterLandscape": plan_l["planDigest"],
                            "afterNumbering": plan_n["planDigest"]},
                "pageCounts": {"initial": plan_a["pageCount"],
                               "afterInsert": plan_b["pageCount"]},
                "flags": {"legacy": bool(legacy_ok), "readDeterministic": bool(read_deterministic),
                          "edit": bool(edit_ok), "undo": bool(undo_ok), "redo": bool(redo_ok),
                          "header": bool(header_ok), "undoHeader": bool(undo_h_ok),
                          "landscape": bool(landscape_ok), "numbering": bool(numbering_ok),
                          "noop": bool(noop_ok)}},
    }


# ---------------- R: snapshot / reopen / legacy compatibility ----------------
def build_reopen_doc():
    d = DocumentSession("f04-r02", document_id="doc-f04-r02", title="F04重开",
                        page_units=12, page_capacity=4)
    a = para(d, "重开第一节第一段内容很长很长很长", bookmark="sec1_bm")
    b = para(d, "重开第一节第二段")
    d.add_comment(a, "批注保留", "审阅者", "R")
    d.add_section_break(after_block_id=b)
    d.update_section("section-0002", orientation="landscape",
                     margins={"top": 20, "bottom": 30, "left": 40, "right": 50},
                     header_text="横节页眉 {page}/{pages} 节内 {sectionPage}/{sectionPages}",
                     footer_text="横节页脚 {page}",
                     page_numbering={"mode": "restart", "start": 5, "format": "decimal"},
                     name="横向数据节")
    para(d, "横节正文一")
    d.insert_table([["列1", "列2"], ["1", "2"], ["3", "4"]],
                   caption_title="重开表", bookmark="tbl_f04")
    d.add_section_break()
    d.update_section("section-0003", header_text="尾节页眉 {page} {sectionPage}",
                     footer_text="尾节页脚", margins={"left": 10, "right": 12}, name="尾节")
    para(d, "尾节正文一二三四五六七八九十")
    return d


def run_snapshot_reopen_tests(schema):
    legacy = DocumentSession("f04-r01a", page_units=28, page_capacity=9)
    lp = para(legacy, "旧快照正文")
    legacy.set_header("旧页眉", "Header")
    legacy.add_comment(lp, "旧批注", "审阅者", "R")
    legacy.insert_table([["A", "B"], ["1", "2"]], caption_title="旧表")
    snap = legacy.to_snapshot()
    json_snap = json.loads(legacy.snapshot_json())
    reopened_legacy = DocumentSession.from_snapshot(json.loads(json.dumps(snap)))
    legacy_ok = (set(snap) == LEGACY_SNAPSHOT_KEYS and "sections" not in snap
                 and snap["schema"] == "doc.document.v1"
                 and snap["header"] == {"text": "旧页眉", "style": "Header"}
                 and snap["pageUnits"] == 28 and snap["pageCapacity"] == 9
                 and json_snap == snap
                 and reopened_legacy.to_snapshot() == snap
                 and "sections" not in reopened_legacy.to_snapshot()
                 and reopened_legacy.page_plan()["sections"][0]["headerText"] == "旧页眉")
    f = DocumentSession("f04-r01b", page_units=20, page_capacity=6)
    para(f, "显式F04正文")
    upd = f.update_section("section-0001", orientation="landscape", header_text="横向页眉")
    snap_f = f.to_snapshot()
    explicit_ok = (upd.get("ok") and set(snap_f) == LEGACY_SNAPSHOT_KEYS | {"sections"}
                   and snap_f["sections"]["schema"] == SECTIONS_SCHEMA
                   and len(snap_f["sections"]["sections"]) == 1
                   and snap_f["sections"]["sections"][0]["orientation"] == "landscape"
                   and snap_f["sections"]["sections"][0]["headerText"] == "横向页眉"
                   and snap_f["header"]["text"] == "横向页眉")
    f.undo()
    undo_snap = f.to_snapshot()
    undo_ok = (set(undo_snap) == LEGACY_SNAPSHOT_KEYS and "sections" not in undo_snap
               and undo_snap["header"]["text"] == "")
    f2 = DocumentSession("f04-r01c", page_units=20, page_capacity=6)
    para(f2, "分节快照")
    f2.add_section_break()
    snap_f2 = f2.to_snapshot()
    break_snap_ok = (set(snap_f2) == LEGACY_SNAPSHOT_KEYS | {"sections"}
                     and len(snap_f2["sections"]["sections"]) == 2
                     and [b["type"] for b in snap_f2["blocks"]]
                     == ["paragraph", "section_break"])
    r01_ok = legacy_ok and explicit_ok and undo_ok and break_snap_ok
    check("R01_optional_sections_key_only_for_f04_legacy_snapshot_shape_exact", r01_ok,
          {"legacyKeys": sorted(snap), "expectedLegacyKeys": sorted(LEGACY_SNAPSHOT_KEYS),
           "explicitKeys": sorted(snap_f),
           "explicitSectionsSchema": snap_f.get("sections", {}).get("schema"),
           "explicitSectionIds": [s["sectionId"] for s in snap_f.get("sections", {}).get("sections", [])],
           "undoRemovesSectionsKey": "sections" not in undo_snap,
           "legacyReopenEqual": reopened_legacy.to_snapshot() == snap})

    d = build_reopen_doc()
    plan = d.page_plan()
    snap = copy.deepcopy(d.to_snapshot())
    data = json.loads(json.dumps(snap, ensure_ascii=False, allow_nan=False))
    reopened = DocumentSession.from_snapshot(data)
    plan2 = reopened.page_plan()
    secs_orig = d.list_sections()["sections"]
    secs_new = reopened.list_sections()["sections"]
    page_digest_ok = all(p["pageDigest"] == recompute_page_digest(p) for p in plan2["pages"])
    plan_digest_ok = plan2["planDigest"] == recompute_plan_digest(plan2)
    parity_ok = (plan["planDigest"] == plan2["planDigest"]
                 and plan["pages"] == plan2["pages"]
                 and plan["sections"] == plan2["sections"]
                 and plan["blockSpans"] == plan2["blockSpans"]
                 and plan["tableSplits"] == plan2["tableSplits"]
                 and secs_orig == secs_new and len(secs_new) == 3
                 and reopened.to_snapshot() == snap
                 and reopened.to_snapshot()["comments"] == snap["comments"]
                 and reopened.to_snapshot()["bookmarks"] == snap["bookmarks"]
                 and [s["orientation"] for s in secs_new] == ["portrait", "landscape", "portrait"]
                 and [s["pageNumbering"] for s in secs_new] == [
                     {"mode": "restart", "start": 1, "format": "decimal"},
                     {"mode": "restart", "start": 5, "format": "decimal"},
                     {"mode": "continue", "start": None, "format": "decimal"}]
                 and [s["margins"] for s in secs_new] == [
                     DEFAULT_MARGINS,
                     {"top": 20.0, "bottom": 30.0, "left": 40.0, "right": 50.0},
                     {"top": 72.0, "bottom": 72.0, "left": 10.0, "right": 12.0}]
                 and secs_new[1]["name"] == "横向数据节" and secs_new[1]["headerText"]
                 == "横节页眉 {page}/{pages} 节内 {sectionPage}/{sectionPages}"
                 and secs_new[1]["footerText"] == "横节页脚 {page}"
                 and all(page_keys_ok(p) for p in plan2["pages"])
                 and page_digest_ok and plan_digest_ok
                 and len(plan2["pages"]) >= 3)
    for sec in secs_new:
        g = reopened.get_section(sec["sectionId"])
        if not (g.get("ok") and g["section"] == sec):
            parity_ok = False
    sl = reopened.section_layout("section-0002")
    parity_ok = parity_ok and sl.get("ok") and sl["section"] == secs_new[1] and all(
        p["sectionId"] == "section-0002" for p in sl["pages"])
    for p in plan2["pages"]:
        sec = next(s for s in secs_new if s["sectionId"] == p["sectionId"])
        if p["orientation"] != sec["orientation"]:
            parity_ok = False
        if "{page}" in p["headerText"] or "{pages}" in p["headerText"] or "{sectionPage}" in p["headerText"]:
            parity_ok = False
        if "{page}" in p["footerText"] or "{sectionPage}" in p["footerText"]:
            parity_ok = False
    sec2_pages = [p for p in plan2["pages"] if p["sectionId"] == "section-0002"]
    parity_ok = parity_ok and bool(sec2_pages) and all(
        p["orientation"] == "landscape" and p["layout"] == {"unitsPerLine": 24, "lineCapacity": 2}
        and p["pageNumberFormat"] == "decimal" for p in sec2_pages)
    sec2_nums = [p["pageNumber"] for p in sec2_pages]
    parity_ok = parity_ok and sec2_nums == list(range(5, 5 + len(sec2_nums)))
    sec3_pages = [p for p in plan2["pages"] if p["sectionId"] == "section-0003"]
    parity_ok = parity_ok and bool(sec3_pages) and sec3_pages[0]["pageNumber"] == (
        sec2_nums[-1] + 1 if sec2_nums else 1)
    check("R02_reopen_sections_headers_footers_numbering_orientation_page_plan_parity", parity_ok,
          {"sectionIds": [s["sectionId"] for s in secs_new],
           "orientations": [s["orientation"] for s in secs_new],
           "numbering": [s["pageNumbering"] for s in secs_new],
           "pageCount": plan2["pageCount"],
           "pageNumbers": [p["pageNumber"] for p in plan2["pages"]],
           "pageOrientation": [p["orientation"] for p in plan2["pages"]],
           "headerTexts": [p["headerText"] for p in plan2["pages"]],
           "footerTexts": [p["footerText"] for p in plan2["pages"]],
           "planDigest": plan2["planDigest"],
           "snapshotEqual": reopened.to_snapshot() == snap,
           "blockSpansEqual": plan["blockSpans"] == plan2["blockSpans"],
           "tableSplitsEqual": plan["tableSplits"] == plan2["tableSplits"],
           "pageDigestsRecomputed": bool(page_digest_ok),
           "planDigestRecomputed": bool(plan_digest_ok)})

    base = DocumentSession("f04-r03", page_units=20, page_capacity=6)
    para(base, "严格快照正文")
    base.add_section_break()
    para(base, "第二节正文")
    base.update_section("section-0002", orientation="landscape", header_text="节页眉 {page}",
                        footer_text="节页脚", margins={"top": 10, "bottom": 11, "left": 12, "right": 13},
                        page_numbering={"mode": "restart", "start": 3, "format": "decimal"},
                        name="严格节")
    good = copy.deepcopy(base.to_snapshot())
    valid_reopen = DocumentSession.from_snapshot(copy.deepcopy(good))
    valid_ok = valid_reopen.page_plan()["planDigest"] == base.page_plan()["planDigest"]
    bad_snapshots = []

    def add_bad(tag, mutate):
        bad = copy.deepcopy(good)
        mutate(bad)
        before = copy.deepcopy(bad)
        raised = False
        try:
            DocumentSession.from_snapshot(bad)
        except ValueError:
            raised = True
        except Exception:
            raised = False
        bad_snapshots.append({"tag": tag, "rejected": raised, "inputUnchanged": bad == before})
        return raised and bad == before

    def add_extra_section(b):
        b["sections"]["sections"].append(
            dict(copy.deepcopy(b["sections"]["sections"][1]), sectionId="section-0009"))

    strict_ok = all([
        add_bad("wrong_schema", lambda b: b["sections"].__setitem__("schema", "doc.sections.v0")),
        add_bad("extra_container_field", lambda b: b["sections"].__setitem__("extra", 1)),
        add_bad("empty_sections", lambda b: b["sections"].__setitem__("sections", [])),
        add_bad("extra_record_field", lambda b: b["sections"]["sections"][0].__setitem__("foo", 1)),
        add_bad("missing_record_field", lambda b: b["sections"]["sections"][0].pop("margins")),
        add_bad("duplicate_section_id", lambda b: b["sections"]["sections"][1].__setitem__("sectionId", "section-0001")),
        add_bad("invalid_section_id", lambda b: b["sections"]["sections"][0].__setitem__("sectionId", "sec-1")),
        add_bad("invalid_orientation", lambda b: b["sections"]["sections"][0].__setitem__("orientation", "sideways")),
        add_bad("negative_margin", lambda b: b["sections"]["sections"][0]["margins"].__setitem__("top", -1)),
        add_bad("missing_margin_key", lambda b: b["sections"]["sections"][0]["margins"].pop("right")),
        add_bad("unknown_margin_key", lambda b: b["sections"]["sections"][0]["margins"].__setitem__("gutter", 1)),
        add_bad("bad_placeholder", lambda b: b["sections"]["sections"][0].__setitem__("headerText", "{bad}")),
        add_bad("long_header", lambda b: b["sections"]["sections"][0].__setitem__("headerText", "x" * 257)),
        add_bad("non_string_header", lambda b: b["sections"]["sections"][0].__setitem__("headerText", 123)),
        add_bad("bad_number_format", lambda b: b["sections"]["sections"][0]["pageNumbering"].__setitem__("format", "roman")),
        add_bad("bad_number_mode", lambda b: b["sections"]["sections"][0]["pageNumbering"].__setitem__("mode", "weird")),
        add_bad("continue_with_start", lambda b: b["sections"]["sections"][0]["pageNumbering"].update(
            {"mode": "continue", "start": 2})),
        add_bad("restart_zero", lambda b: b["sections"]["sections"][0]["pageNumbering"].__setitem__("start", 0)),
        add_bad("section_count_too_small", lambda b: b["sections"]["sections"].pop()),
        add_bad("section_count_too_large", add_extra_section),
        add_bad("break_at_start", lambda b: (
            b["blocks"].insert(0, {"type": "section_break", "id": "sb_start"}) or add_extra_section(b))),
        add_bad("no_sections_with_break", lambda b: b.pop("sections")),
        add_bad("blocks_not_list", lambda b: b.__setitem__("blocks", {})),
        add_bad("block_missing_id", lambda b: b["blocks"].append({"type": "paragraph"})),
        add_bad("duplicate_block_id", lambda b: b["blocks"].append(copy.deepcopy(b["blocks"][0]))),
    ])
    es = base.export_snapshot()
    export_ok = (es["schema"] == "doc.document.v1" and "sections" not in es
                 and es["header"] == {"text": "", "style": "Header"}
                 and all(b.get("type") != "section_break" for b in es["blocks"])
                 and [b.get("type") for b in es["blocks"]]
                 == ["paragraph", "page_break", "paragraph"])
    r03_ok = valid_ok and strict_ok and export_ok
    check("R03_strict_snapshot_validation_and_legacy_export_snapshot_mapping", r03_ok,
          {"validReopen": bool(valid_ok),
           "rejectedCount": sum(1 for b in bad_snapshots if b["rejected"]),
           "allInputsUnchanged": all(b["inputUnchanged"] for b in bad_snapshots),
           "badSnapshots": bad_snapshots,
           "exportBlockTypes": [b.get("type") for b in es["blocks"]],
           "exportHeader": es["header"]})
    EXTRAS["snapshotCompat"] = {
        "R01": {"legacyKeys": sorted(snap), "explicitKeys": sorted(snap_f),
                "explicitSectionIds": [s["sectionId"] for s in snap_f["sections"]["sections"]],
                "undoRemovedSections": "sections" not in undo_snap,
                "legacyReopenEqual": reopened_legacy.to_snapshot() == snap},
        "R02": {"sectionIds": [s["sectionId"] for s in secs_new],
                "orientations": [s["orientation"] for s in secs_new],
                "numbering": [s["pageNumbering"] for s in secs_new],
                "names": [s["name"] for s in secs_new],
                "pageCount": plan2["pageCount"],
                "pageNumbers": [p["pageNumber"] for p in plan2["pages"]],
                "pageOrientation": [p["orientation"] for p in plan2["pages"]],
                "headerTexts": [p["headerText"] for p in plan2["pages"]],
                "footerTexts": [p["footerText"] for p in plan2["pages"]],
                "planDigest": plan2["planDigest"],
                "snapshotEqual": reopened.to_snapshot() == snap,
                "pagesEqual": plan["pages"] == plan2["pages"],
                "blockSpansEqual": plan["blockSpans"] == plan2["blockSpans"],
                "tableSplitsEqual": plan["tableSplits"] == plan2["tableSplits"]},
        "R03": {"validReopen": bool(valid_ok), "badSnapshots": bad_snapshots,
                "exportBlockTypes": [b.get("type") for b in es["blocks"]],
                "exportHeader": es["header"]},
    }


# ---------------- U: unicode / boundary / errors / existing features ----------------
def build_unicode_doc(sid):
    d = DocumentSession(sid, page_units=12, page_capacity=3)
    para(d, "Unicode 正文：实验档案 · café · テスト · العربية", bookmark="uni_bm")
    sec1 = d.update_section("section-0001", title="封面·章节 §1",
                            header_text="页眉 {page} — 实验档案 №① テスト العربية",
                            footer_text="页脚 {sectionPage}/{sectionPages} ✓",
                            margins={"top": 0, "bottom": 1000, "left": 0.0, "right": 1000.0},
                            orientation="portrait")
    br = d.add_section_break()
    para(d, "横向正文 📊 数据")
    sec2 = d.update_section("section-0002", orientation="landscape",
                            name="节" * 80,
                            header_text="横向附表 📊 页 {page}/{pages}",
                            footer_text="横节 {sectionPage}/{sectionPages}",
                            page_numbering={"mode": "restart", "start": 999999, "format": "decimal"},
                            margins={"top": 1.5, "bottom": 2.5, "left": 3.5, "right": 4.5})
    plan = d.page_plan()
    return d, {"break": br["result"]["blockId"], "sec1": sec1, "sec2": sec2, "plan": plan}


def run_unicode_boundary_error_tests(schema):
    d, meta = build_unicode_doc("f04-u01")
    d_b, meta_b = build_unicode_doc("f04-u01-clone")
    plan = meta["plan"]
    secs = plan["sections"]
    pages = plan["pages"]
    header256 = d.set_section_header_footer("section-0001", header_text="页" * 256)
    plan256 = d.page_plan()
    data = json.dumps(d.to_snapshot(), ensure_ascii=False, allow_nan=False)
    reopened = DocumentSession.from_snapshot(json.loads(data))
    unicode_ok = (meta["sec1"].get("ok") and meta["sec2"].get("ok")
                  and secs[0]["name"] == "封面·章节 §1"
                  and secs[0]["margins"] == {"top": 0.0, "bottom": 1000.0, "left": 0.0, "right": 1000.0}
                  and secs[0]["orientation"] == "portrait"
                  and secs[1]["name"] == "节" * 80 and secs[1]["orientation"] == "landscape"
                  and secs[1]["margins"] == {"top": 1.5, "bottom": 2.5, "left": 3.5, "right": 4.5}
                  and secs[1]["pageNumbering"] == {"mode": "restart", "start": 999999, "format": "decimal"}
                  and pages[0]["headerText"] == "页眉 1 — 实验档案 №① テスト العربية"
                  and pages[0]["footerText"] == "页脚 1/%d ✓" % secs[0]["pageCount"]
                  and any(p["sectionId"] == "section-0002" and p["headerText"]
                          == "横向附表 📊 页 999999/%d" % plan["pageCount"]
                          and p["footerText"] == "横节 1/1" for p in pages)
                  and meta["plan"]["planDigest"] == meta_b["plan"]["planDigest"]
                  and meta["plan"]["pages"] == meta_b["plan"]["pages"]
                  and "Unicode" in d.paragraph_texts()[0]["text"]
                  and "📊" in d.paragraph_texts()[1]["text"]
                  and header256.get("ok")
                  and d.list_sections()["sections"][0]["headerText"] == "页" * 256
                  and plan256["pages"][0]["headerText"] == "页" * 256
                  and reopened.to_snapshot() == d.to_snapshot()
                  and json_clean(d.to_snapshot()))
    check("U01_unicode_headers_footers_names_boundary_margins_and_determinism", unicode_ok,
          {"sectionNames": [s["name"] for s in secs],
           "sectionMargins": [s["margins"] for s in secs],
           "headerTexts": [p["headerText"] for p in pages],
           "footerTexts": [p["footerText"] for p in pages],
           "startPage": secs[1]["pageNumbering"]["start"],
           "maxHeaderLength": len(d.list_sections()["sections"][0]["headerText"]),
           "planDigest": meta["plan"]["planDigest"],
           "cloneDigestEqual": meta["plan"]["planDigest"] == meta_b["plan"]["planDigest"]})

    d2 = fresh("f04-u02", units=16, capacity=5)
    x1 = para(d2, "错误审计正文一")
    para(d2, "错误审计正文二")
    d2.add_section_break(after_block_id=x1)
    d2.update_section("section-0002", header_text="审计页眉 {page}", orientation="landscape",
                      name="审计节")
    base = copy.deepcopy(d2.to_snapshot())
    base_plan = d2.page_plan()["planDigest"]
    base_undo, base_redo = len(d2.undo_stack), len(d2.redo_stack)
    audit_cases = [
        ("U02_orientation_uppercase", lambda: d2.update_section(
            "section-0002", orientation="LANDSCAPE"), "validation_failed", "invalid_orientation"),
        ("U02_margin_below_zero", lambda: d2.update_section(
            "section-0002", margins={"top": -0.0001}), "validation_failed", "invalid_margins"),
        ("U02_margin_above_max", lambda: d2.update_section(
            "section-0002", margins={"bottom": 1000.0001}), "validation_failed", "invalid_margins"),
        ("U02_margin_inf", lambda: d2.update_section(
            "section-0002", margins={"top": float("inf")}), "validation_failed", "invalid_margins"),
        ("U02_header_257_unicode", lambda: d2.set_section_header_footer(
            "section-0002", header_text="页" * 257), "validation_failed", "header_footer_too_long"),
        ("U02_name_81_unicode", lambda: d2.update_section(
            "section-0002", name="节" * 81), "validation_failed", "section_name_too_long"),
        ("U02_name_non_string", lambda: d2.update_section(
            "section-0002", name=42), "validation_failed", "invalid_section_name"),
        ("U02_start_string", lambda: d2.update_section(
            "section-0002", page_numbering={"mode": "restart", "start": "1", "format": "decimal"}),
         "validation_failed", "invalid_page_numbering"),
        ("U02_start_negative", lambda: d2.set_page_numbering(
            "section-0002", restart_at=-5), "validation_failed", "invalid_page_numbering"),
        ("U02_format_upper_roman", lambda: d2.update_section(
            "section-0002", page_numbering={"mode": "restart", "start": 1, "format": "upperRoman"}),
         "validation_failed", "invalid_page_number_format"),
        ("U02_header_unterminated", lambda: d2.update_section(
            "section-0002", header_text="页眉 {page"), "validation_failed",
         "invalid_header_footer_placeholder"),
        ("U02_unknown_section_field", lambda: d2.configure_section(
            "section-0002", gutter=2), "validation_failed", "unknown_section_field"),
        ("U02_break_after_missing", lambda: d2.add_section_break(
            after_block_id="p_nope"), "not_found", "block_not_found"),
    ]
    audit_ok = True
    audit_detail = []
    for tag, fn, code, reason in audit_cases:
        resp = fn()
        audit_detail.append({"tag": tag, "code": (resp.get("error") or {}).get("code"),
                             "reason": ((resp.get("error") or {}).get("scope") or {}).get("reason")})
        if not err_check(tag, resp, code, reason):
            audit_ok = False
        if (d2.to_snapshot() != base or d2.page_plan()["planDigest"] != base_plan
                or len(d2.undo_stack) != base_undo or len(d2.redo_stack) != base_redo):
            audit_ok = False
    empty = fresh("f04-u02-empty", units=16, capacity=5)
    empty_snap = copy.deepcopy(empty.to_snapshot())
    empty_resp = empty.add_section_break()
    if not err_check("U02_empty_doc_break", empty_resp, "validation_failed", "section_break_at_start"):
        audit_ok = False
    if empty.to_snapshot() != empty_snap:
        audit_ok = False
    reasons_all = sorted(set((item["response"].get("error") or {}).get("reason")
                             for item in ALL_ERRORS))
    codes_all = sorted(set((item["response"].get("error") or {}).get("code")
                           for item in ALL_ERRORS))
    all_clean = all(json_clean(item["response"]) for item in ALL_ERRORS)
    audit_ok = audit_ok and len(ALL_ERRORS) >= 40 and all_clean
    check("U02_error_corpus_pact_shape_reasons_and_atomic_no_version_change", audit_ok,
          {"recordedErrors": len(ALL_ERRORS), "reasonCount": len(reasons_all),
           "codes": codes_all, "allCleanJson": all_clean,
           "auditErrors": audit_detail,
           "stateUnchanged": d2.to_snapshot() == base,
           "versionUnchanged": d2.document_version == base["version"]})
    EXTRAS["unicodeBoundaryErrors"] = {
        "U01": {"sectionNames": [s["name"] for s in secs],
                "sectionMargins": [s["margins"] for s in secs],
                "headerTexts": [p["headerText"] for p in pages],
                "footerTexts": [p["footerText"] for p in pages],
                "planDigest": meta["plan"]["planDigest"],
                "cloneDigestEqual": meta["plan"]["planDigest"] == meta_b["plan"]["planDigest"],
                "maxHeaderLength": 256},
        "U02": {"recordedErrors": len(ALL_ERRORS), "reasons": reasons_all,
                "codes": codes_all, "allCleanJson": all_clean,
                "atomic": d2.to_snapshot() == base and d2.document_version == base["version"]},
    }

    d3 = fresh("f04-u03", units=12, capacity=4)
    intro = para(d3, "统计结果", bookmark="intro_bm")
    bind = {"sourceId": "src-f04", "resultVersion": "r1", "inputDigest": "sha256:aaa",
            "value": 0.02131164112875673, "method": "linear", "parameters": {"x": 1},
            "inputRefs": [{"locator": "Raw!B2:B4"}], "sourceLocator": "Raw!B2:B4"}
    ins_dyn = d3.insert_field(bind, frozen=False, field_name="pValue", label="P",
                              in_paragraph_id=intro)
    ins_frz = d3.insert_field(bind, frozen=True, field_name="pValue", label="P",
                              in_paragraph_id=intro)
    fid_dyn = ins_dyn["result"]["fieldId"]
    fid_frz = ins_frz["result"]["fieldId"]
    sb = d3.add_section_break(after_block_id=intro)["result"]["blockId"]
    d3.update_section("section-0002", orientation="landscape",
                      header_text="字段页眉 {page}", footer_text="字段页脚")
    tbl = d3.insert_table([["A", "B"], ["1", "2"]], caption_title="编号表",
                          bookmark="tbl_u03")["result"]["blockId"]
    cm = d3.add_comment(intro, "批注随节保留", "审阅者", "R")
    init_dyn = d3.field_display(fid_dyn)
    init_frz = d3.field_display(fid_frz)
    src2 = {"sourceId": "src-f04", "resultVersion": "r2", "inputDigest": "sha256:bbb",
            "value": 0.5, "method": "linear", "parameters": {"x": 2},
            "inputRefs": [{"locator": "Raw!B2:B4"}], "sourceLocator": "Raw!B2:B4"}
    pub = d3.publish_source(src2)
    stale_dyn = d3.field_display(fid_dyn)
    stale_frz = d3.field_display(fid_frz)
    ref = d3.refresh_dynamic()
    fresh_dyn = d3.field_display(fid_dyn)
    fresh_frz = d3.field_display(fid_frz)
    pre_f04 = copy.deepcopy(d3.to_snapshot())
    d3.update_section("section-0002", margins={"top": 33}, name="字段横向节")
    d3.delete_block(sb)
    after_del = d3.to_snapshot()
    d3.undo()
    after_undo = d3.to_snapshot()
    plan3 = d3.page_plan()
    reopened3 = DocumentSession.from_snapshot(json.loads(json.dumps(d3.to_snapshot())))
    u03_ok = (ins_dyn.get("ok") and ins_frz.get("ok")
              and init_dyn["display"] == "P = 0.02131164113" and init_dyn["stale"] is False
              and init_frz["display"] == "P = 0.02131164113（冻结副本，来源 r1）"
              and cm.get("ok") and len(d3.comments) == 1
              and d3.comments[0]["targetBlockId"] == intro
              and d3.bookmarks() == ["intro_bm", "tbl_u03"]
              and d3._find_block(tbl)[1].get("caption") == "表 1 编号表"
              and pub.get("ok") and any(x["fieldId"] == fid_dyn for x in pub.get("staleFields", []))
              and stale_dyn["stale"] is True and stale_dyn["value"] is None
              and stale_dyn["display"] == "P = [待刷新：绑定 r1，源 r2]"
              and stale_frz["stale"] is False
              and stale_frz["display"] == "P = 0.02131164113（冻结副本，来源 r1）"
              and ref.get("ok") and fresh_dyn["display"] == "P = 0.50000000000"
              and fresh_dyn["stale"] is False and fresh_dyn["bindingVersion"] == "r2"
              and fresh_frz["display"] == "P = 0.02131164113（冻结副本，来源 r1）"
              and fresh_frz["bindingVersion"] == "r1"
              and after_del["fields"] == pre_f04["fields"]
              and after_del["sources"] == pre_f04["sources"]
              and after_del["comments"] == pre_f04["comments"]
              and after_del["bookmarks"] == pre_f04["bookmarks"]
              and after_del["blocks"] == [b for b in pre_f04["blocks"] if b["id"] != sb]
              and after_undo["blocks"] == pre_f04["blocks"]
              and after_undo["fields"] == pre_f04["fields"]
              and reopened3.field_display(fid_dyn)["display"] == "P = 0.50000000000"
              and reopened3.field_display(fid_frz)["display"] == "P = 0.02131164113（冻结副本，来源 r1）"
              and reopened3.to_snapshot()["comments"] == pre_f04["comments"]
              and reopened3.to_snapshot()["bookmarks"] == pre_f04["bookmarks"]
              and plan3["bodyBlockCount"] == 2 and len(plan3["sections"]) == 2
              and any(p["sectionId"] == "section-0002" for p in plan3["pages"]))
    check("U03_fields_stale_refresh_bookmarks_comments_table_numbering_with_f04", u03_ok,
          {"dynamicInitial": init_dyn["display"], "frozenInitial": init_frz["display"],
           "dynamicStale": stale_dyn["display"], "frozenAfterPublish": stale_frz["display"],
           "dynamicRefreshed": fresh_dyn["display"],
           "frozenRefreshed": fresh_frz["display"],
           "bookmarks": d3.bookmarks(),
           "comments": len(d3.comments),
           "sectionIds": [s["sectionId"] for s in d3.list_sections()["sections"]],
           "planDigest": plan3["planDigest"],
           "sectionsPreservedAfterDeleteUndo": "sections" in after_undo})
    EXTRAS["unicodeBoundaryErrors"]["U03"] = {
        "dynamicInitial": init_dyn["display"], "frozenInitial": init_frz["display"],
        "dynamicStale": stale_dyn["display"], "frozenAfterPublish": stale_frz["display"],
        "dynamicRefreshed": fresh_dyn["display"],
        "frozenRefreshed": fresh_frz["display"],
        "bookmarks": d3.bookmarks(), "commentCount": len(d3.comments),
        "tableCaption": d3._find_block(tbl)[1].get("caption"),
        "planDigest": plan3["planDigest"],
    }


# ---------------- A: capabilities / external report ----------------
def run_capability_tests(schema):
    rep = f04_capability_report()
    profile = rep.get("profile") or {}
    caps = rep.get("capabilities") or []
    ids = [c.get("id") for c in caps]
    expected_ids = [
        "f04_sections_and_section_breaks", "f04_section_headers_footers_placeholders",
        "f04_page_numbering", "f04_landscape_section_pagination",
        "f04_snapshot_reopen_and_legacy_shape", "f04_layout_metric_scope_limitations",
        "f04_native_word_sections_headers_footers_gui",
        "f04_real_word_wps_reopen_parity", "f04_real_gui_ruler_print_visual_parity",
    ]
    expected_status = {
        "f04_sections_and_section_breaks": "supported",
        "f04_section_headers_footers_placeholders": "supported",
        "f04_page_numbering": "supported",
        "f04_landscape_section_pagination": "supported",
        "f04_snapshot_reopen_and_legacy_shape": "supported",
        "f04_layout_metric_scope_limitations": "limited_degradation",
        "f04_native_word_sections_headers_footers_gui": "unsupported",
        "f04_real_word_wps_reopen_parity": "unverified_external",
        "f04_real_gui_ruler_print_visual_parity": "unverified_external",
    }
    expected_summary = {"supported": 5, "limited_degradation": 1,
                        "unsupported": 1, "unverified_external": 2}
    a01_ok = (profile.get("profileId") == "word-sections-page-setup-f04-headless"
              and profile.get("task") == "EXT-F04" and profile.get("catalogId") == "F04"
              and profile.get("gapCardId") == "GAP-EXT-word-F04-macos-arm64"
              and profile.get("referenceKind") == "internal-headless-profile"
              and profile.get("notRealDesktopAcceptance") is True
              and rep.get("summary") == expected_summary and rep.get("total") == len(caps) == 9
              and ids == expected_ids
              and all(c.get("status") == expected_status[c.get("id")] for c in caps)
              and all(isinstance(c.get("title"), str) and c.get("title")
                      and isinstance(c.get("note"), str) and c.get("note") for c in caps)
              and all(isinstance(c.get("publicApi"), list) and c.get("publicApi")
                      for c in caps if c.get("status") == "supported")
              and all(c.get("publicApi") is None for c in caps
                      if c.get("status") != "supported")
              and any("DOCX" in c.get("note", "") and "ignore" in c.get("note", "")
                      for c in caps if c.get("id") == "f04_layout_metric_scope_limitations")
              and rep.get("unsupportedCodes") == {
                  "f04_native_word_sections_headers_footers_gui": "unsupported",
                  "f04_real_word_wps_reopen_parity": "unverified_external",
                  "f04_real_gui_ruler_print_visual_parity": "unverified_external"}
              and isinstance(rep.get("disclaimer"), str) and bool(rep.get("disclaimer"))
              and f04_profile_info() == profile
              and [c.get("status") for c in F04_CAPABILITIES]
              == [expected_status[i] for i in expected_ids])
    first_title = caps[0]["title"] if caps else None
    rep["capabilities"][0]["title"] = "mutated"
    mutation_safe = f04_capability_report()["capabilities"][0]["title"] == first_title
    a01_ok = a01_ok and mutation_safe
    check("A01_f04_capability_report_profile_counts_statuses_and_limits", a01_ok,
          {"profile": profile, "summary": rep.get("summary"), "total": rep.get("total"),
           "capabilityIds": ids,
           "statuses": [c.get("status") for c in caps],
           "unsupportedCodes": rep.get("unsupportedCodes"),
           "mutationIsolated": bool(mutation_safe)})

    ext = f04_unverified_external_report()
    expected_features = {
        "wordWpsSectionPageOrderParity": False,
        "wordWpsOrientationPageSetupParity": False,
        "wordWpsHeaderFooterPlaceholderParity": False,
        "wordWpsPageNumberingRestartContinueParity": False,
        "nativeDocxSectionsHeadersFootersFootersWriteBack": False,
        "realWordLayoutAndPrinterOutputParity": False,
        "guiRulerPageSetupInteraction": False,
        "inputMethodVisualAcceptance": False,
    }
    ext_ok = (ext.get("verified") is False and ext.get("features") == expected_features
              and ext.get("profileId") == "word-sections-page-setup-f04-headless"
              and isinstance(ext.get("policy"), str) and "no " in ext.get("policy", "").lower()
              and isinstance(ext.get("softwareStatement"), str)
              and "not downloaded" in ext.get("softwareStatement", "").lower()
              and isinstance(ext.get("noLaunchStatement"), str) and bool(ext.get("noLaunchStatement"))
              and isinstance(ext.get("requiredForVerification"), str)
              and bool(ext.get("requiredForVerification"))
              and ext.get("nativeFormats") == [".docx", ".doc", ".rtf", ".odt"])
    ext_copy = copy.deepcopy(ext)
    ext["features"]["wordWpsSectionPageOrderParity"] = True
    ext_isolated = f04_unverified_external_report() == ext_copy

    d = DocumentSession("f04-a02", page_units=20, page_capacity=6)
    a = para(d, "第一段正文")
    para(d, "第二段正文")
    d.set_header("旧式页眉", "Header")
    d.add_section_break(after_block_id=a)
    d.update_section("section-0002", orientation="landscape",
                     header_text="第二节页眉 {page}", footer_text="第二节页脚 {sectionPage}",
                     page_numbering={"mode": "restart", "start": 5, "format": "decimal"},
                     margins={"top": 10, "bottom": 10, "left": 10, "right": 10})
    es = d.export_snapshot()
    es_ok = (es.get("schema") == "doc.document.v1" and "sections" not in es
             and es.get("header") == {"text": "旧式页眉", "style": "Header"}
             and all(blk.get("type") != "section_break" for blk in es.get("blocks", []))
             and [blk.get("type") for blk in es.get("blocks", [])]
             == ["paragraph", "page_break", "paragraph"])
    data, parts, warnings = serialize_docx(es)
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = zf.namelist()
    doc_xml = zf.read("word/document.xml").decode("utf-8")
    hdr_xml = zf.read("word/header1.xml").decode("utf-8")
    docx_ok = (isinstance(data, (bytes, bytearray)) and len(data) > 1000
               and parts == sorted(parts) and not warnings
               and "word/header1.xml" in parts
               and not any(n.startswith("word/footer") for n in names)
               and doc_xml.count("<w:sectPr") == 1
               and "w:orient" not in doc_xml
               and '<w:br w:type="page"/>' in doc_xml
               and 'w:pgSz w:w="11906" w:h="16838"' in doc_xml
               and "旧式页眉" in hdr_xml and "第二节页眉" not in hdr_xml
               and "第二节页脚" not in hdr_xml and "第二节页脚" not in doc_xml)
    a02_ok = ext_ok and ext_isolated and es_ok and docx_ok
    check("A02_external_unverified_report_and_legacy_docx_ignores_f04", a02_ok,
          {"externalVerified": ext_copy.get("verified"),
           "externalFeatures": ext_copy.get("features"),
           "externalMutationIsolated": bool(ext_isolated),
           "exportBlockTypes": [blk.get("type") for blk in es.get("blocks", [])],
           "exportHeader": es.get("header"),
           "docxParts": parts, "docxWarnings": warnings,
           "docxHeaderHasLegacy": "旧式页眉" in hdr_xml,
           "docxHeaderHasSecondSection": "第二节页眉" in hdr_xml,
           "docxSectPrCount": doc_xml.count("<w:sectPr"),
           "docxHasPageBreak": '<w:br w:type="page"/>' in doc_xml,
           "docxPortraitPgSz": 'w:pgSz w:w="11906" w:h="16838"' in doc_xml})
    EXTRAS["capabilities"] = {
        "capabilityReport": {"profile": profile, "summary": rep.get("summary"),
                             "total": rep.get("total"), "capabilityIds": ids,
                             "statuses": [c.get("status") for c in caps],
                             "unsupportedCodes": rep.get("unsupportedCodes"),
                             "disclaimer": rep.get("disclaimer")},
        "externalReport": ext_copy,
        "legacyDocx": {"exportBlockTypes": [blk.get("type") for blk in es.get("blocks", [])],
                       "exportHeader": es.get("header"),
                       "parts": parts, "warnings": warnings,
                       "documentXmlSectPrCount": doc_xml.count("<w:sectPr"),
                       "documentXmlHasOrient": "w:orient" in doc_xml,
                       "documentXmlHasPageBreak": '<w:br w:type="page"/>' in doc_xml,
                       "headerXmlHasLegacyHeader": "旧式页眉" in hdr_xml,
                       "headerXmlHasSec2Header": "第二节页眉" in hdr_xml},
    }


def run_error_schema_check(schema):
    invalid = []
    for item in ALL_ERRORS:
        errs = vdef(schema, "ErrorResponse", item["response"])
        if errs:
            invalid.append({"tag": item["tag"], "errors": errs[:3]})
    codes = sorted(set((item["response"].get("error") or {}).get("code")
                       for item in ALL_ERRORS))
    reasons = sorted(set((item["response"].get("error") or {}).get("reason")
                         for item in ALL_ERRORS))
    all_clean = all(json_clean(item["response"]) for item in ALL_ERRORS)
    allowed_codes = {
        "validation_failed", "not_found", "invalid_request", "invalid_command",
        "unsupported_operation", "unsupported_capability", "invalid_capability",
        "unsupported_format",
    }
    b05_ok = (len(ALL_ERRORS) >= 45 and not invalid and all_clean
              and set(codes).issubset(allowed_codes) and len(reasons) >= 16
              and all(item["response"].get("ok") is False
                      and item["response"].get("contractVersion") == "1.0.0"
                      for item in ALL_ERRORS))
    check("B05_all_recorded_errors_pact_1_0_0_error_response_schema_valid", b05_ok,
          {"errorCount": len(ALL_ERRORS), "invalid": invalid[:5],
           "codes": codes, "reasonCount": len(reasons), "reasons": reasons,
           "allCleanJson": all_clean})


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
    run_sections_tests(SCHEMA)
    run_headers_footers_tests(SCHEMA)
    run_page_numbering_tests(SCHEMA)
    run_landscape_pagination_tests(SCHEMA)
    run_snapshot_reopen_tests(SCHEMA)
    run_unicode_boundary_error_tests(SCHEMA)
    run_capability_tests(SCHEMA)
    run_error_schema_check(SCHEMA)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-F04",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "F04 headless ordered sections, per-section headers/footers, page numbering restart/continue, landscape section-aware pagination, snapshot/reopen, PACT errors, capabilities/external report",
        "results": RESULTS,
    }
    (out_dir / "02-ext-f04-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    outputs = [
        ("03-f04-sections-blocks.json", "sectionsBlocks",
         "F04 ordered sections, break positions, merge/undo, settings and atomic errors"),
        ("04-f04-headers-footers-page-numbers.json", "headersFootersNumbers",
         "F04 headers/footers/placeholders, numbering restart/continue, digests and legacy header"),
        ("05-f04-landscape-section-pagination.json", "landscapePagination",
         "F04 mixed portrait/landscape page plan, table splits and legacy layout parity"),
        ("06-f04-snapshot-reopen-compat.json", "snapshotCompat",
         "F04 optional sections key, reopen parity, strict validation and legacy export mapping"),
        ("07-f04-unicode-boundary-errors.json", "unicodeBoundaryErrors",
         "F04 unicode/boundaries, error corpus audit and existing fields/bookmarks/comments"),
        ("08-f04-capabilities-external.json", "capabilities",
         "F04 capability report, external unverified report and legacy DOCX behavior"),
        ("09-boundary-guard.json", "boundary",
         "EXT-F04 prestate/allowed scope/authorized guard runner boundary and static scan"),
    ]
    for fname, key, scenario in outputs:
        (out_dir / fname).write_text(
            json.dumps({"task": "EXT-F04", "scenario": scenario,
                        "result": EXTRAS.get(key, {})},
                       ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
    print("SUMMARY EXT-F04 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
