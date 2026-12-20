#!/usr/bin/env python3
"""EXT-F05 Word review: range comments, reply threads and tracked revisions tests.

Pure Python 3.9 stdlib + public headless document APIs; no filesystem writes outside
fresh --workdir/--out-dir, no GUI/network/third-party/Word/WPS/external desktop or
real user documents/config. Headless internal model only; external parity unverified.
Run from repository root:
  python3 tests/ext_f05/run_tests.py --workdir <fresh empty dir> --out-dir <fresh empty dir>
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
from editors.document.review import (  # noqa: E402
    F05_CAPABILITIES, REVIEW_SCHEMA, f05_capability_report, f05_profile_info,
    f05_unverified_external_report,
)
from editors.document.envelope import CONTRACT_VERSION, canonical_json, sha256_hex  # noqa: E402
from adapters.doc_formats.docx_subset import serialize_docx  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
ALL_ERRORS = []
WORKDIR = None
OUT_DIR = None
SCHEMA = None
ALLOWED_SCOPE = ["editors/document/README.md", "editors/document/session.py"]
NEW_FILES = ["editors/document/review.py", "tests/ext_f05/run_tests.py",
             "tests/ext_f05/README.md", "tools/ext_f05/run_ext_f05_tests.py",
             "tools/ext_f05/README.md"]
LEGACY_SNAPSHOT_KEYS = {
    "schema", "sessionId", "documentId", "title", "version", "pageUnits",
    "pageCapacity", "styles", "blocks", "fields", "comments", "header",
    "sources", "bookmarks",
}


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


def fresh(sid="f05", units=24, capacity=8):
    return DocumentSession(sid, page_units=units, page_capacity=capacity)


def para(sess, text, style="Normal", bookmark=None):
    return (sess.insert_paragraph(text, style, bookmark=bookmark).get("result") or {}).get("blockId")


def err_detail(resp):
    e = (resp or {}).get("error") or {}
    return {"code": e.get("code"), "reason": (e.get("scope") or {}).get("reason")}


def comment_by_id(doc, cid):
    res = doc.get_comment(cid)
    return res.get("comment") if res.get("ok") else None


# ---------------- boundary ----------------
def run_boundary(schema):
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

    pre = json.loads((ROOT / "docs/workstation/evidence/EXT-F05/EXT-F05-build-01/00-pre-state.json")
                     .read_text(encoding="utf-8"))
    # EXT-G04 transparent guard sync: per this prestate intersection, the slides files
    # and guard runners changed by EXT-G04 must actually differ; their hashes are
    # refreshed in-memory only so the existing generic protected scan ignores exactly
    # these authoritative EXT-G04 files while all other prestate files stay unchanged.
    ext_g04_scope = {
        "editors/slides/README.md",
        "editors/slides/session.py",
        "tools/demo02/run_demo02_tests.py",
        "tools/demo03/run_demo03_tests.py",
        "tools/events/run_events_tests.py",
        "tools/ext_a04/run_ext_a04_tests.py",
        "tools/ext_a05/run_ext_a05_tests.py",
        "tools/ext_a06/run_ext_a06_tests.py",
        "tools/ext_c04/run_ext_c04_tests.py",
        "tools/ext_c05/run_ext_c05_tests.py",
        "tools/ext_c06/run_ext_c06_tests.py",
        "tools/ext_f04/run_ext_f04_tests.py",
        "tools/gap/run_gap_tests.py",
        "tools/migrate/run_migrate_tests.py",
        "tools/plots/run_plots_tests.py",
        "tools/references/run_references_tests.py",
        "tools/statistics/run_statistics_tests.py",
        "tools/vector/run_vector_tests.py",
        "tools/wps/run_wps_tests.py",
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
    protected = pre.get("protectedTreeHashes", {})
    protected_diffs = [rel for rel, h in protected.items()
                       if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    allowed = pre.get("allowedScopeOriginalHashes", {})
    allowed_changed = sorted(rel for rel, h in allowed.items()
                             if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    auth_guard = pre.get("authorizedRegressionGuardOriginalHashes", {})
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    catalog_now = sha_file(ROOT / "docs/workstation/catalog.tsv")
    catalog_rows = len((ROOT / "docs/workstation/catalog.tsv").read_text(encoding="utf-8").splitlines()) - 1
    b03_ok = (pre.get("protectedTreeFileCount") == len(protected) == 1591
              and not protected_diffs
              and set(allowed) == set(ALLOWED_SCOPE)
              and allowed_changed == sorted(ALLOWED_SCOPE)
              and auth_guard == {}
              and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
              and pre.get("contractsFrozenCheck", {}).get("compared") == 56
              and pre.get("contractsFrozenCheck", {}).get("diff") == []
              and pre.get("catalogInfo", {}).get("rows") == 104
              and pre.get("catalogInfo", {}).get("sha256") == catalog_now
              and catalog_rows == 104
              and (pre.get("gapCard") or {}).get("cardId") == "GAP-EXT-word-F05-macos-arm64"
              and all(pre.get("existenceBefore", {}).get(k) is False
                      for k in ("editors/document/review.py", "tools/ext_f05", "tests/ext_f05"))
              and all((ROOT / k).exists() for k in NEW_FILES))
    check("B03_ext_f05_prestate_allowed_scope_no_guard_edits_boundary", b03_ok,
          {"protectedCount": len(protected), "protectedDiffs": protected_diffs[:10],
           "allowedScope": sorted(allowed), "allowedScopeChanged": allowed_changed,
           "authorizedRegressionGuards": auth_guard,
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
    wrapper = ROOT / "tests/ext_f05/run_tests.py"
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
                  and "run_ext_f05_tests.py" in wrapper_text and "ext_f05" in wrapper_text)
    readme_paths = ("editors/document/README.md", "tests/ext_f05/README.md",
                    "tools/ext_f05/README.md")
    readme_texts = {p: (ROOT / p).read_text(encoding="utf-8") if (ROOT / p).is_file() else ""
                    for p in readme_paths}
    readme_ok = (all(readme_texts[p] for p in readme_paths)
                 and "F05" in readme_texts["editors/document/README.md"]
                 and "review.py" in readme_texts["editors/document/README.md"]
                 and "EXT-F05" in readme_texts["tests/ext_f05/README.md"]
                 and "EXT-F05" in readme_texts["tools/ext_f05/README.md"])
    b04_ok = ("review.py" in [p.name for p in doc_files] and len(doc_files) >= 6
              and not bad_imports and not bad_tokens and wrapper_ok and readme_ok)
    check("B04_static_stdlib_only_no_forbidden_tokens_thin_wrapper_and_readmes", b04_ok,
          {"documentFiles": [p.name for p in doc_files],
           "badImports": bad_imports, "badTokens": bad_tokens,
           "wrapperImports": wrapper_imports, "wrapperOk": wrapper_ok,
           "readmeOk": readme_ok})
    EXTRAS["boundary"] = {
        "task": "EXT-F05",
        "prestateProtectedCount": len(protected),
        "protectedDiffs": protected_diffs,
        "allowedScopeOriginalHashes": allowed,
        "allowedScopeChanged": allowed_changed,
        "authorizedRegressionGuardOriginalHashes": auth_guard,
        "referenceCompared": len(pre.get("referenceHashes", {})),
        "referenceDiffs": ref_diffs,
        "contractsCompared": pre.get("contractsFrozenCheck", {}).get("compared"),
        "contractsDiffs": pre.get("contractsFrozenCheck", {}).get("diff"),
        "catalogInfo": pre.get("catalogInfo"), "catalogShaNow": catalog_now,
        "gapCardId": (pre.get("gapCard") or {}).get("cardId"),
        "existenceBefore": pre.get("existenceBefore"),
        "staticScan": {"documentFiles": [p.name for p in doc_files],
                       "badImports": bad_imports, "badTokens": bad_tokens,
                       "wrapperImports": wrapper_imports, "wrapperOk": wrapper_ok,
                       "readmeOk": readme_ok},
    }


# ---------------- C: range comments / authors ----------------
def run_comment_tests(schema):
    d = fresh("f05-c01")
    p1 = para(d, "甲乙丙丁戊己庚辛壬癸")
    p2 = para(d, "abcdefghij")
    snap0 = d.to_snapshot()
    legacy = d.add_comment(p1, "旧批注", "审稿甲", "甲")
    legacy_result = legacy.get("result") or {}
    legacy_record = copy.deepcopy(d.comments[0]) if d.comments else {}
    legacy_ok = (legacy.get("ok") and set(legacy_result) == {"commentId", "targetBlockId"}
                 and legacy_result.get("commentId") == "c1"
                 and legacy_result.get("targetBlockId") == p1
                 and legacy_record == {"commentId": "c1", "author": "审稿甲",
                                       "initials": "甲", "text": "旧批注",
                                       "targetBlockId": p1}
                 and d._find_block(p1)[1].get("commentRefs") == ["c1"]
                 and set(snap0) == LEGACY_SNAPSHOT_KEYS and "review" not in snap0
                 and "review" not in d.to_snapshot()
                 and d.export_snapshot()["comments"] == [legacy_record])
    rng = d.add_comment_range(p1, 2, 5, "范围批注 🧪", "审稿乙", "乙")
    view = d.get_comment("c2")
    range_ok = (rng.get("ok") and rng.get("commentId") == "c2"
                and rng.get("selectedText") == "丙丁戊"
                and rng["comment"]["blockId"] == p1
                and rng["comment"]["start"] == 2 and rng["comment"]["end"] == 5
                and rng["comment"]["author"] == "审稿乙"
                and rng["comment"]["initials"] == "乙"
                and rng["comment"]["selectedText"] == "丙丁戊"
                and view.get("ok") and view["comment"]["selectedText"] == "丙丁戊"
                and view["comment"]["currentText"] == "丙丁戊"
                and view["comment"]["stale"] is False
                and view["comment"]["orphaned"] is False
                and view["comment"]["range"] == {
                    "blockId": p1, "start": 2, "end": 5,
                    "selectedText": "丙丁戊", "currentText": "丙丁戊"}
                and d.comments == [legacy_record]
                and len(d.to_snapshot()["review"]["comments"]) == 1
                and d.to_snapshot()["review"]["commentOrder"] == ["c1", "c2"])
    kw = d.add_comment(block_id=p2, start=1, end=4, text="关键字范围",
                       author="作者丙", initials="丙")
    listed = d.list_comments()
    c01_ok = legacy_ok and range_ok and kw.get("ok") and kw.get("commentId") == "c3" \
        and kw.get("selectedText") == "bcd" \
        and listed.get("count") == 3 \
        and [c["commentId"] for c in listed["comments"]] == ["c1", "c2", "c3"] \
        and listed["comments"][2]["range"]["blockId"] == p2 \
        and listed["comments"][2]["range"]["selectedText"] == "bcd"
    check("C01_legacy_comment_shape_and_exact_range_author_unicode", c01_ok,
          {"legacyResult": legacy_result, "legacyRecord": legacy_record,
           "rangeComment": rng.get("comment"),
           "selectedText": rng.get("selectedText"),
           "keywordRange": kw.get("comment"),
           "commentOrder": d.to_snapshot()["review"]["commentOrder"]})

    d2 = fresh("f05-c02")
    q1 = para(d2, "ABCDEF")
    q2 = para(d2, "abcdef")
    c1 = d2.add_comment_range(q1, 0, 3, "c1")
    c2 = d2.add_comment_range(q2, 0, 3, "c2")
    c3 = d2.add_comment(q1, "legacy", "作者丙", "丙")
    c4 = d2.add_comment_range(q1, 1, 4, "c4")
    lc = d2.get_comment("c1")["comment"]
    lc2 = d2.get_comment("c2")["comment"]
    lc4 = d2.get_comment("c4")["comment"]
    by_block1 = d2.list_comments(block_id=q1)
    by_block2 = d2.list_comments(block_id=q2)
    c02_ok = (c1.get("ok") and c2.get("ok") and c3.get("ok") and c4.get("ok")
              and lc["selectedText"] == "ABC" and lc["blockId"] == q1
              and lc2["selectedText"] == "abc" and lc2["blockId"] == q2
              and lc4["selectedText"] == "BCD" and lc4["blockId"] == q1
              and lc["currentText"] == "ABC" and lc2["currentText"] == "abc"
              and [c["commentId"] for c in d2.list_comments()["comments"]]
              == ["c1", "c2", "c3", "c4"]
              and [c["commentId"] for c in by_block1["comments"]] == ["c1", "c3", "c4"]
              and [c["commentId"] for c in by_block2["comments"]] == ["c2"]
              and d2.get_comment("c3")["comment"]["anchor"]
              == {"type": "block", "blockId": q1}
              and d2.comments == [{"commentId": "c3", "author": "作者丙",
                                   "initials": "丙", "text": "legacy",
                                   "targetBlockId": q1}]
              and json_clean(d2.list_comments()))
    check("C02_multiple_comments_same_offsets_blocks_do_not_cross_or_mix", c02_ok,
          {"commentOrder": [c["commentId"] for c in d2.list_comments()["comments"]],
           "block1Comments": [c["commentId"] for c in by_block1["comments"]],
           "block2Comments": [c["commentId"] for c in by_block2["comments"]],
           "selected": {"c1": lc["selectedText"], "c2": lc2["selectedText"],
                        "c4": lc4["selectedText"]},
           "legacyComments": d2.comments})

    d3 = fresh("f05-c03")
    t1 = para(d3, "甲乙丙丁")
    t2 = para(d3, "戊己庚辛")
    d3.add_comment_range(t1, 1, 3, "范围一")
    d3.add_comment_range(t2, 1, 3, "范围二")
    d3.add_comment(t1, "旧锚批注", "审稿甲", "甲")
    d3.insert_text_at(t2, 0, "X")
    after_t2 = d3.paragraph_text(t2)
    c1v = d3.get_comment("c1")["comment"]
    c2v = d3.get_comment("c2")["comment"]
    stale_rules = (after_t2 == "X戊己庚辛"
                   and c1v["selectedText"] == "乙丙" and c1v["currentText"] == "乙丙"
                   and c1v["stale"] is False and c1v["orphaned"] is False
                   and c2v["selectedText"] == "己庚" and c2v["currentText"] == "戊己"
                   and c2v["stale"] is True and c2v["orphaned"] is False
                   and c2v["blockId"] == t2)
    pre_del = copy.deepcopy(d3.to_snapshot())
    deleted = d3.delete_block(t1)
    orphans = [c for c in d3.list_comments()["comments"] if c["commentId"] == "c1"][0]
    legacy_gone = all(c["commentId"] != "c3" for c in d3.comments)
    orphan_ok = (deleted.get("ok") and legacy_gone
                 and orphans["orphaned"] is True and orphans["stale"] is True
                 and orphans["currentText"] == ""
                 and orphans["blockId"] == t1
                 and all(c["commentId"] != "c1" for c in []))
    undo_ok = d3.undo().get("ok") and d3.to_snapshot()["blocks"] == pre_del["blocks"] \
        and d3.to_snapshot()["review"] == pre_del["review"] \
        and d3.to_snapshot()["comments"] == pre_del["comments"]
    restored = d3.get_comment("c1")["comment"]
    orphan_undo_ok = (restored["orphaned"] is False and restored["stale"] is False
                      and restored["currentText"] == "乙丙"
                      and len(d3.comments) == 1 and d3.comments[0]["commentId"] == "c3")
    c03_ok = stale_rules and orphan_ok and undo_ok and orphan_undo_ok
    check("C03_edit_stale_immutable_anchor_and_delete_block_orphan_undo", c03_ok,
          {"afterEditT2": after_t2, "c1": {"selected": c1v["selectedText"],
                                           "current": c1v["currentText"],
                                           "stale": c1v["stale"]},
           "c2": {"selected": c2v["selectedText"],
                  "current": c2v["currentText"], "stale": c2v["stale"]},
           "afterDelete": {"orphaned": orphans["orphaned"], "stale": orphans["stale"],
                           "blockId": orphans["blockId"],
                           "legacyComments": len(d3.comments)},
           "undoRestored": bool(orphan_undo_ok)})

    d4 = fresh("f05-c04")
    u1 = para(d4, "abcdef")
    d4.add_comment_range(u1, 1, 3, "已有范围")
    d4.insert_table([["A", "B"], ["1", "2"]], caption_title="表")
    tbl = [b["id"] for b in d4.blocks if b["type"] == "table"][0]
    base = copy.deepcopy(d4.to_snapshot())
    base_ver = d4.document_version
    base_undo = len(d4.undo_stack)
    cases = [
        ("C04_start_negative", lambda: d4.add_comment_range(u1, -1, 2, "x"),
         "validation_failed", "invalid_comment_range"),
        ("C04_end_le_start", lambda: d4.add_comment_range(u1, 3, 2, "x"),
         "validation_failed", "invalid_comment_range"),
        ("C04_end_beyond", lambda: d4.add_comment_range(u1, 0, 99, "x"),
         "validation_failed", "invalid_comment_range"),
        ("C04_start_float", lambda: d4.add_comment_range(u1, 1.5, 2, "x"),
         "validation_failed", "invalid_comment_range"),
        ("C04_start_bool", lambda: d4.add_comment_range(u1, True, 2, "x"),
         "validation_failed", "invalid_comment_range"),
        ("C04_zero_length", lambda: d4.add_comment_range(u1, 0, 0, "x"),
         "validation_failed", "invalid_comment_range"),
        ("C04_empty_text", lambda: d4.add_comment_range(u1, 0, 1, "   "),
         "validation_failed", "empty_comment_text"),
        ("C04_non_string_text", lambda: d4.add_comment_range(u1, 0, 1, 123),
         "validation_failed", "invalid_comment_text"),
        ("C04_long_text", lambda: d4.add_comment_range(u1, 0, 1, "x" * 2001),
         "validation_failed", "comment_text_too_long"),
        ("C04_empty_author", lambda: d4.add_comment_range(u1, 0, 1, "x", author=""),
         "validation_failed", "empty_author"),
        ("C04_non_string_author", lambda: d4.add_comment_range(u1, 0, 1, "x", author=123),
         "validation_failed", "invalid_author"),
        ("C04_long_author", lambda: d4.add_comment_range(u1, 0, 1, "x", author="作" * 81),
         "validation_failed", "author_too_long"),
        ("C04_empty_initials", lambda: d4.add_comment_range(u1, 0, 1, "x", initials=""),
         "validation_failed", "empty_initials"),
        ("C04_long_initials", lambda: d4.add_comment_range(u1, 0, 1, "x", initials="x" * 17),
         "validation_failed", "initials_too_long"),
        ("C04_unknown_block", lambda: d4.add_comment_range("p_missing", 0, 1, "x"),
         "not_found", "block_not_found"),
        ("C04_non_paragraph_block", lambda: d4.add_comment_range(tbl, 0, 1, "x"),
         "validation_failed", "invalid_comment_anchor"),
        ("C04_duplicate_comment_id", lambda: d4.add_comment_range(u1, 0, 1, "x", comment_id="c1"),
         "validation_failed", "duplicate_comment_id"),
        ("C04_missing_range_end", lambda: d4.add_comment(u1, "x", start=1),
         "validation_failed", "invalid_comment_range"),
        ("C04_both_target_args", lambda: d4.add_comment(u1, "x", block_id="p_other"),
         "validation_failed", "invalid_comment_target"),
        ("C04_bad_comment_id", lambda: d4.add_comment_range(u1, 0, 1, "x", comment_id=""),
         "validation_failed", "invalid_comment_id"),
        ("C04_legacy_empty_text", lambda: d4.add_comment(u1, ""),
         "validation_failed", "empty_comment_text"),
        ("C04_legacy_empty_author", lambda: d4.add_comment(u1, "x", ""),
         "validation_failed", "empty_author"),
        ("C04_legacy_empty_initials", lambda: d4.add_comment(u1, "x", "甲", ""),
         "validation_failed", "empty_initials"),
    ]
    ok = True
    details = []
    for tag, fn, code, reason in cases:
        resp = fn()
        details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            ok = False
        if (d4.to_snapshot() != base or d4.document_version != base_ver
                or len(d4.undo_stack) != base_undo):
            ok = False
    c04_ok = ok
    check("C04_invalid_range_author_text_duplicate_errors_atomic", c04_ok,
          {"errorCount": len(cases), "allAtomic": d4.to_snapshot() == base,
           "errors": details})
    EXTRAS["commentsRanges"] = {
        "C01": {"legacyResult": legacy_result, "legacyRecord": legacy_record,
                "rangeComment": rng.get("comment"),
                "keywordRange": kw.get("comment"),
                "commentOrder": d.to_snapshot()["review"]["commentOrder"]},
        "C02": {"commentOrder": [c["commentId"] for c in d2.list_comments()["comments"]],
                "block1": [c["commentId"] for c in by_block1["comments"]],
                "block2": [c["commentId"] for c in by_block2["comments"]],
                "selected": {"c1": lc["selectedText"], "c2": lc2["selectedText"],
                             "c4": lc4["selectedText"]}},
        "C03": {"afterEditT2": after_t2,
                "c1": {"selectedText": c1v["selectedText"],
                       "currentText": c1v["currentText"], "stale": c1v["stale"]},
                "c2": {"selectedText": c2v["selectedText"],
                       "currentText": c2v["currentText"], "stale": c2v["stale"]},
                "orphan": {"orphaned": orphans["orphaned"], "stale": orphans["stale"],
                           "blockId": orphans["blockId"], "legacyRemoved": legacy_gone},
                "undoRestored": bool(orphan_undo_ok)},
        "C04": {"errors": details, "allAtomic": d4.to_snapshot() == base},
    }


# ---------------- R: reply threads ----------------
def run_reply_tests(schema):
    d = fresh("f05-r01")
    p1 = para(d, "甲乙丙丁戊")
    p2 = para(d, "abcdefg")
    d.add_comment(p1, "旧根批注", "作者甲", "甲")
    d.add_comment_range(p1, 1, 4, "范围根批注", "作者乙", "乙")
    d.add_comment_range(p2, 0, 3, "第二根批注", "作者丙", "丙")
    r1 = d.reply_to_comment("c1", "旧根回复1", "回复者甲", "甲")
    r2 = d.reply_to_comment("c2", "范围回复1", "回复者乙", "乙")
    r3 = d.reply_to_comment("c2", "范围回复2", "回复者丙", "丙", reply_id="reply-custom")
    r4 = d.reply_to_comment("rp2", "对回复的回复", "回复者丁", "丁")
    thread_legacy = d.comment_thread("c1")
    thread_range = d.comment_thread("c2")
    thread_from_reply = d.comment_thread("rp2")
    list_all = d.list_comments()
    r01_ok = (r1.get("ok") and r1.get("replyId") == "rp1"
              and r1.get("rootCommentId") == "c1" and r1.get("parentCommentId") == "c1"
              and r2.get("ok") and r2.get("replyId") == "rp2"
              and r3.get("ok") and r3.get("replyId") == "reply-custom"
              and r4.get("ok") and r4.get("replyId") == "rp3"
              and r4.get("rootCommentId") == "c2" and r4.get("parentCommentId") == "rp2"
              and [x["replyId"] for x in thread_legacy["replies"]] == ["rp1"]
              and thread_legacy["replies"][0]["text"] == "旧根回复1"
              and [x["replyId"] for x in thread_range["replies"]]
              == ["rp2", "reply-custom", "rp3"]
              and [x["parentCommentId"] for x in thread_range["replies"]]
              == ["c2", "c2", "rp2"]
              and [x["sequence"] for x in thread_range["replies"]] == [1, 2, 3]
              and thread_from_reply["rootCommentId"] == "c2"
              and thread_from_reply["replyCount"] == 3
              and thread_from_reply["replies"] == thread_range["replies"]
              and list_all["count"] == 3
              and [c["commentId"] for c in list_all["comments"]] == ["c1", "c2", "c3"]
              and list_all["comments"][0]["replyCount"] == 1
              and list_all["comments"][1]["replyCount"] == 3
              and list_all["comments"][2]["replyCount"] == 0
              and d.get_comment("c2")["replies"] == thread_range["replies"]
              and json_clean(thread_range) and json_clean(list_all))
    check("R01_replies_root_reply_to_reply_flatten_order_and_queries", r01_ok,
          {"legacyThread": {"root": thread_legacy["rootCommentId"],
                            "replies": [x["replyId"] for x in thread_legacy["replies"]]},
           "rangeThread": {"root": thread_range["rootCommentId"],
                           "replies": [{"replyId": x["replyId"],
                                        "parent": x["parentCommentId"],
                                        "sequence": x["sequence"]} for x in thread_range["replies"]]},
           "threadFromReply": {"root": thread_from_reply["rootCommentId"],
                               "replyCount": thread_from_reply["replyCount"]},
           "list": [{"commentId": c["commentId"], "replyCount": c["replyCount"]}
                    for c in list_all["comments"]]})

    d2 = fresh("f05-r02")
    q1 = para(d2, "第一段正文")
    q2 = para(d2, "Second paragraph")
    d2.add_comment_range(q1, 0, 2, "第一根")
    d2.add_comment_range(q2, 0, 6, "第二根")
    d2.add_comment(q1, "旧根", "旧作者", "旧")
    a = d2.reply_to_comment("c1", "一回复1")
    b = d2.reply_to_comment("c2", "二回复1")
    c = d2.reply_to_comment("c3", "三回复1")
    e = d2.reply_to_comment("c1", "一回复2")
    f = d2.reply_to_comment("rp1", "一回复2的子回复")
    t1 = d2.comment_thread("c1")
    t2 = d2.comment_thread("c2")
    t3 = d2.comment_thread("c3")
    filtered1 = d2.list_comments(block_id=q1)
    r02_ok = (a.get("ok") and b.get("ok") and c.get("ok") and e.get("ok") and f.get("ok")
              and [x["replyId"] for x in t1["replies"]] == ["rp1", "rp4", "rp5"]
              and [x["text"] for x in t1["replies"]] == ["一回复1", "一回复2", "一回复2的子回复"]
              and [x["replyId"] for x in t2["replies"]] == ["rp2"]
              and t2["replies"][0]["text"] == "二回复1"
              and [x["replyId"] for x in t3["replies"]] == ["rp3"]
              and t3["replies"][0]["text"] == "三回复1"
              and t1["rootCommentId"] == "c1" and t2["rootCommentId"] == "c2"
              and t3["rootCommentId"] == "c3"
              and [cid["commentId"] for cid in filtered1["comments"]] == ["c1", "c3"]
              and [c["replyCount"] for c in filtered1["comments"]] == [3, 1]
              and [cid["replyCount"] for cid in d2.list_comments()["comments"]] == [3, 1, 1]
              and json_clean(filtered1))
    check("R02_multiple_threads_isolated_legacy_and_range_and_block_filter", r02_ok,
          {"thread1": [{"replyId": x["replyId"], "parent": x["parentCommentId"],
                        "text": x["text"]} for x in t1["replies"]],
           "thread2": [{"replyId": x["replyId"], "text": x["text"]} for x in t2["replies"]],
           "thread3": [{"replyId": x["replyId"], "text": x["text"]} for x in t3["replies"]],
           "filteredBlock1": [c["commentId"] for c in filtered1["comments"]],
           "replyCounts": [c["replyCount"] for c in d2.list_comments()["comments"]]})

    d3 = fresh("f05-r03")
    v1 = para(d3, "回复错误测试")
    d3.add_comment_range(v1, 0, 2, "根批注")
    d3.reply_to_comment("c1", "有效回复")
    base = copy.deepcopy(d3.to_snapshot())
    base_ver = d3.document_version
    base_undo = len(d3.undo_stack)
    cases = [
        ("R03_unknown_comment", lambda: d3.reply_to_comment("c999", "x"),
         "not_found", "comment_not_found"),
        ("R03_unknown_reply_target", lambda: d3.reply_to_comment("rp999", "x"),
         "not_found", "comment_not_found"),
        ("R03_non_string_comment_id", lambda: d3.reply_to_comment(123, "x"),
         "not_found", "comment_not_found"),
        ("R03_empty_text", lambda: d3.reply_to_comment("c1", "   "),
         "validation_failed", "empty_reply_text"),
        ("R03_non_string_text", lambda: d3.reply_to_comment("c1", 123),
         "validation_failed", "invalid_reply_text"),
        ("R03_long_text", lambda: d3.reply_to_comment("c1", "x" * 2001),
         "validation_failed", "reply_text_too_long"),
        ("R03_empty_author", lambda: d3.reply_to_comment("c1", "x", author=""),
         "validation_failed", "empty_author"),
        ("R03_bad_author_type", lambda: d3.reply_to_comment("c1", "x", author=123),
         "validation_failed", "invalid_author"),
        ("R03_long_author", lambda: d3.reply_to_comment("c1", "x", author="甲" * 81),
         "validation_failed", "author_too_long"),
        ("R03_empty_initials", lambda: d3.reply_to_comment("c1", "x", initials=""),
         "validation_failed", "empty_initials"),
        ("R03_long_initials", lambda: d3.reply_to_comment("c1", "x", initials="x" * 17),
         "validation_failed", "initials_too_long"),
        ("R03_duplicate_reply_id", lambda: d3.reply_to_comment("c1", "x", reply_id="rp1"),
         "validation_failed", "duplicate_reply_id"),
        ("R03_bad_reply_id", lambda: d3.reply_to_comment("c1", "x", reply_id=""),
         "validation_failed", "invalid_reply_id"),
        ("R03_reply_id_collides_comment", lambda: d3.reply_to_comment("c1", "x", reply_id="c1"),
         "validation_failed", "duplicate_reply_id"),
    ]
    ok = True
    details = []
    for tag, fn, code, reason in cases:
        resp = fn()
        details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            ok = False
        if (d3.to_snapshot() != base or d3.document_version != base_ver
                or len(d3.undo_stack) != base_undo):
            ok = False
    r03_ok = ok
    check("R03_invalid_reply_errors_duplicate_unknown_atomic", r03_ok,
          {"errorCount": len(cases), "allAtomic": d3.to_snapshot() == base,
           "errors": details})
    EXTRAS["repliesThreads"] = {
        "R01": {"legacyThread": [{"replyId": x["replyId"], "text": x["text"]}
                                 for x in thread_legacy["replies"]],
                "rangeThread": [{"replyId": x["replyId"], "root": x["rootCommentId"],
                                 "parent": x["parentCommentId"], "text": x["text"],
                                 "sequence": x["sequence"]} for x in thread_range["replies"]],
                "threadFromReply": thread_from_reply["rootCommentId"]},
        "R02": {"thread1": [x["replyId"] for x in t1["replies"]],
                "thread2": [x["replyId"] for x in t2["replies"]],
                "thread3": [x["replyId"] for x in t3["replies"]],
                "filteredBlock1": [c["commentId"] for c in filtered1["comments"]]},
        "R03": {"errors": details, "allAtomic": d3.to_snapshot() == base},
    }


# ---------------- T: tracked revisions ----------------
def rev_summary(rev):
    return {"revisionId": rev["revisionId"], "author": rev["author"],
            "type": rev["type"], "blockId": rev["blockId"],
            "start": rev["start"], "end": rev["end"], "text": rev["text"],
            "status": rev["status"]}


def pending_revs(doc):
    return doc.list_revisions(status="pending")["revisions"]


def run_tracked_revision_tests(schema):
    d = fresh("f05-t01")
    p1 = para(d, "abcdef")
    default_track = d.get_track_changes()
    noop = d.enable_track_changes(False)
    t01_default_ok = (default_track.get("ok") and default_track["trackChanges"] is False
                      and default_track["reviewAuthor"] == "审阅者"
                      and default_track["pendingRevisionCount"] == 0
                      and default_track["reviewUsed"] is False
                      and noop.get("ok") and noop.get("noChange") is True
                      and d.review is None and "review" not in d.to_snapshot())
    on = d.enable_track_changes(True, author="审稿甲")
    ins = d.insert_text_at(p1, 1, "XY")
    delr = d.delete_text(p1, 4, 6)
    rep = d.replace_text(p1, 0, 1, "Z")
    revs = d.list_revisions()["revisions"]
    expected = [
        {"revisionId": "rev1", "author": "审稿甲", "type": "insert",
         "blockId": p1, "start": 2, "end": 4, "text": "XY", "status": "pending"},
        {"revisionId": "rev2", "author": "审稿甲", "type": "delete",
         "blockId": p1, "start": 5, "end": 7, "text": "cd", "status": "pending"},
        {"revisionId": "rev3", "author": "审稿甲", "type": "delete",
         "blockId": p1, "start": 1, "end": 2, "text": "a", "status": "pending"},
        {"revisionId": "rev4", "author": "审稿甲", "type": "insert",
         "blockId": p1, "start": 0, "end": 1, "text": "Z", "status": "pending"},
    ]
    after_all = d.paragraph_text(p1)
    off = d.enable_track_changes(False)
    untracked = d.insert_text_at(p1, 0, "Q")
    shifted = d.list_revisions()["revisions"]
    expected_shifted = [
        {"revisionId": "rev1", "author": "审稿甲", "type": "insert",
         "blockId": p1, "start": 3, "end": 5, "text": "XY", "status": "pending"},
        {"revisionId": "rev2", "author": "审稿甲", "type": "delete",
         "blockId": p1, "start": 6, "end": 8, "text": "cd", "status": "pending"},
        {"revisionId": "rev3", "author": "审稿甲", "type": "delete",
         "blockId": p1, "start": 2, "end": 3, "text": "a", "status": "pending"},
        {"revisionId": "rev4", "author": "审稿甲", "type": "insert",
         "blockId": p1, "start": 1, "end": 2, "text": "Z", "status": "pending"},
    ]
    t01_ok = (t01_default_ok and on.get("ok") and on.get("trackChanges") is True
              and on.get("reviewAuthor") == "审稿甲"
              and ins.get("ok") and ins.get("revisionId") == "rev1"
              and delr.get("ok") and delr.get("revisionId") == "rev2"
              and delr.get("paragraphText") == "aXYbcdef"
              and rep.get("ok") and rep.get("revisionIds") == ["rev3", "rev4"]
              and after_all == "ZaXYbcdef"
              and revs == expected
              and off.get("ok") and off.get("trackChanges") is False
              and off.get("pendingRevisionCount") == 4
              and untracked.get("ok") and untracked.get("tracked") is False
              and d.paragraph_text(p1) == "QZaXYbcdef"
              and shifted == expected_shifted
              and d.list_revisions()["count"] == 4)
    check("T01_tracking_toggle_insert_delete_replace_visible_semantics_and_offsets", t01_ok,
          {"defaultTrack": {"trackChanges": default_track["trackChanges"],
                            "reviewUsed": default_track["reviewUsed"]},
           "textAfterInsertDeleteReplace": after_all,
           "revisionsBeforeDisable": revs,
           "textAfterDisableUntrackedInsert": d.paragraph_text(p1),
           "revisionsAfterShift": shifted})

    d2 = fresh("f05-t02")
    q1 = para(d2, "abcdef")
    q2 = para(d2, "123456")
    d2.enable_track_changes(True, author="作者甲")
    i1 = d2.insert_text_at(q1, 1, "X")
    d2.set_review_author("作者乙")
    i2 = d2.insert_text_at(q2, 0, "Y")
    i3 = d2.delete_text(q2, 2, 4)
    d2.set_review_author("作者丙")
    i4 = d2.insert_text_at(q1, 0, "Z")
    d2.set_review_author("作者丁")
    i5 = d2.insert_text_at(q1, 1, "W")
    revs2 = d2.list_revisions()["revisions"]
    p1_revs = [r for r in revs2 if r["blockId"] == q1]
    p2_revs = [r for r in revs2 if r["blockId"] == q2]
    t02_expected_p1 = [
        {"revisionId": "rev1", "author": "作者甲", "type": "insert",
         "blockId": q1, "start": 3, "end": 4, "text": "X", "status": "pending"},
        {"revisionId": "rev4", "author": "作者丙", "type": "insert",
         "blockId": q1, "start": 0, "end": 1, "text": "Z", "status": "pending"},
        {"revisionId": "rev5", "author": "作者丁", "type": "insert",
         "blockId": q1, "start": 1, "end": 2, "text": "W", "status": "pending"},
    ]
    t02_expected_p2 = [
        {"revisionId": "rev2", "author": "作者乙", "type": "insert",
         "blockId": q2, "start": 0, "end": 1, "text": "Y", "status": "pending"},
        {"revisionId": "rev3", "author": "作者乙", "type": "delete",
         "blockId": q2, "start": 2, "end": 4, "text": "23", "status": "pending"},
    ]
    t02_ok = (i1.get("ok") and i2.get("ok") and i3.get("ok") and i4.get("ok") and i5.get("ok")
              and d2.paragraph_text(q1) == "ZWaXbcdef"
              and d2.paragraph_text(q2) == "Y123456"
              and p1_revs == t02_expected_p1 and p2_revs == t02_expected_p2
              and [r["revisionId"] for r in revs2] == ["rev1", "rev2", "rev3", "rev4", "rev5"]
              and i1["revision"]["author"] == "作者甲"
              and i2["revision"]["author"] == "作者乙"
              and i4["revision"]["author"] == "作者丙"
              and i5["revision"]["author"] == "作者丁"
              and all(r["status"] == "pending" for r in revs2))
    check("T02_multi_author_multi_block_independent_ranges_and_adjacent_edits", t02_ok,
          {"p1Text": d2.paragraph_text(q1), "p2Text": d2.paragraph_text(q2),
           "p1Revisions": p1_revs, "p2Revisions": p2_revs})

    d3 = fresh("f05-t03")
    s1 = para(d3, "hello")
    s2 = para(d3, "world")
    d3.enable_track_changes(True, author="作者甲")
    d3.set_cursor(s1, 0)
    old_ins1 = d3.insert_text("Hi")
    d3.set_cursor(s1, 5)
    old_ins2 = d3.insert_text("!")
    track_text = d3.paragraph_text(s1)
    revs_a = d3.list_revisions()["revisions"]
    d3.enable_track_changes(False)
    d3.set_cursor(s1, 0)
    old_untracked = d3.insert_text("X")
    revs_b = d3.list_revisions()["revisions"]
    new_para = d3.insert_paragraph("新增段落", "Normal")
    revs_c = d3.list_revisions()["revisions"]
    split_fresh = d3.split_paragraph(s2, 2)
    t03_ok = (old_ins1.get("ok") and old_ins1["result"].get("revisionId") == "rev1"
              and old_ins2.get("ok") and old_ins2["result"].get("revisionId") == "rev2"
              and track_text == "Hihel!lo"
              and [r["revisionId"] for r in revs_a] == ["rev1", "rev2"]
              and revs_a[0]["start"] == 0 and revs_a[0]["end"] == 2
              and revs_a[1]["start"] == 5 and revs_a[1]["end"] == 6
              and old_untracked.get("ok")
              and "revisionId" not in (old_untracked.get("result") or {})
              and d3.paragraph_text(s1) == "XHihel!lo"
              and [(r["revisionId"], r["start"], r["end"]) for r in revs_b]
              == [("rev1", 1, 3), ("rev2", 6, 7)]
              and new_para.get("ok")
              and [r["revisionId"] for r in revs_c] == ["rev1", "rev2"]
              and split_fresh.get("ok")
              and len(d3.list_revisions()["revisions"]) == 2
              and d3.get_track_changes()["trackChanges"] is False)
    check("T03_existing_insert_text_tracked_untracked_and_structural_ops_not_tracked", t03_ok,
          {"trackedCursorText": track_text, "textAfterUntracked": d3.paragraph_text(s1),
           "revisionsTracked": revs_a, "revisionsAfterUntracked": revs_b,
           "revisionCountAfterParagraphSplit": len(d3.list_revisions()["revisions"])})

    d4 = fresh("f05-t04")
    f1 = para(d4, "abcdef")
    f2 = para(d4, "abcdef")
    d4.enable_track_changes(True, author="作者甲")
    d4.insert_text_at(f1, 1, "XY")
    d4.insert_table([["A", "B"], ["1", "2"]], caption_title="表")
    tbl = [b["id"] for b in d4.blocks if b["type"] == "table"][0]
    bind = {"sourceId": "s-f05", "resultVersion": "r1", "inputDigest": "sha256:aaa",
            "value": 0.5, "method": "m", "parameters": {}, "inputRefs": [],
            "sourceLocator": "Raw!B2"}
    fld = d4.insert_field(bind, frozen=False, field_name="pValue", label="P")["result"]
    base = copy.deepcopy(d4.to_snapshot())
    base_ver = d4.document_version
    base_undo = len(d4.undo_stack)
    cases = [
        ("T04_insert_inside_revision", lambda: d4.insert_text_at(f1, 2, "Y"),
         "validation_failed", "revision_overlap"),
        ("T04_delete_overlap_revision", lambda: d4.delete_text(f1, 1, 3),
         "validation_failed", "revision_overlap"),
        ("T04_replace_overlap_revision", lambda: d4.replace_text(f1, 0, 2, "Q"),
         "validation_failed", "revision_overlap"),
        ("T04_insert_bad_offset_high", lambda: d4.insert_text_at(f2, 99, "Y"),
         "validation_failed", "invalid_text_range"),
        ("T04_insert_bad_offset_negative", lambda: d4.insert_text_at(f2, -1, "Y"),
         "validation_failed", "invalid_text_range"),
        ("T04_insert_bad_offset_bool", lambda: d4.insert_text_at(f2, True, "Y"),
         "validation_failed", "invalid_text_range"),
        ("T04_insert_unknown_block", lambda: d4.insert_text_at("p_missing", 0, "Y"),
         "not_found", "block_not_found"),
        ("T04_insert_non_paragraph", lambda: d4.insert_text_at(tbl, 0, "Y"),
         "validation_failed", "invalid_text_target"),
        ("T04_insert_field_paragraph", lambda: d4.insert_text_at(fld["paragraphId"], 0, "Y"),
         "validation_failed", "field_paragraph_not_editable"),
        ("T04_insert_empty", lambda: d4.insert_text_at(f2, 0, ""),
         "validation_failed", "empty_text"),
        ("T04_insert_non_string", lambda: d4.insert_text_at(f2, 0, 123),
         "validation_failed", "invalid_text"),
        ("T04_delete_zero_length", lambda: d4.delete_text(f2, 3, 3),
         "validation_failed", "invalid_text_range"),
        ("T04_delete_reversed", lambda: d4.delete_text(f2, 2, 1),
         "validation_failed", "invalid_text_range"),
        ("T04_delete_beyond", lambda: d4.delete_text(f2, 0, 99),
         "validation_failed", "invalid_text_range"),
        ("T04_replace_reversed", lambda: d4.replace_text(f2, 2, 1, "x"),
         "validation_failed", "invalid_text_range"),
        ("T04_replace_non_string", lambda: d4.replace_text(f2, 0, 2, 123),
         "validation_failed", "invalid_text"),
        ("T04_enable_non_bool", lambda: d4.enable_track_changes("yes"),
         "validation_failed", "invalid_track_changes_flag"),
        ("T04_enable_empty_author", lambda: d4.enable_track_changes(True, author=""),
         "validation_failed", "empty_author"),
        ("T04_set_author_non_string", lambda: d4.set_review_author(123),
         "validation_failed", "invalid_author"),
        ("T04_set_author_empty", lambda: d4.set_review_author("   "),
         "validation_failed", "empty_author"),
        ("T04_set_author_long", lambda: d4.set_review_author("作" * 81),
         "validation_failed", "author_too_long"),
        ("T04_delete_block_pending", lambda: d4.delete_block(f1),
         "validation_failed", "revision_conflict"),
        ("T04_split_pending", lambda: d4.split_paragraph(f1, 0),
         "validation_failed", "revision_conflict"),
    ]
    ok = True
    details = []
    for tag, fn, code, reason in cases:
        resp = fn()
        details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            ok = False
        if (d4.to_snapshot() != base or d4.document_version != base_ver
                or len(d4.undo_stack) != base_undo):
            ok = False
    t04_ok = ok
    check("T04_invalid_tracked_ops_overlap_ranges_blocks_fields_atomic", t04_ok,
          {"errorCount": len(cases), "allAtomic": d4.to_snapshot() == base,
           "errors": details})
    EXTRAS["trackedRevisions"] = {
        "T01": {"textAfterInsertDeleteReplace": after_all, "revisions": revs,
                "textAfterDisableUntrackedInsert": d.paragraph_text(p1),
                "shiftedRevisions": shifted},
        "T02": {"p1Text": d2.paragraph_text(q1), "p2Text": d2.paragraph_text(q2),
                "p1Revisions": p1_revs, "p2Revisions": p2_revs},
        "T03": {"trackedCursorText": track_text, "revisionsTracked": revs_a,
                "textAfterUntracked": d3.paragraph_text(s1),
                "revisionsAfterUntracked": revs_b,
                "revisionCountAfterStructural": len(d3.list_revisions()["revisions"])},
        "T04": {"errors": details, "allAtomic": d4.to_snapshot() == base},
    }


# ---------------- A: accept / reject / undo ----------------
def run_accept_reject_tests(schema):
    d = fresh("f05-a01")
    p1 = para(d, "abcdef")
    d.enable_track_changes(True, author="作者甲")
    d.insert_text_at(p1, 1, "X")
    d.insert_text_at(p1, 4, "Y")
    d.delete_text(p1, 2, 4)
    before = d.paragraph_text(p1)
    acc1 = d.accept_revision("rev1")
    after_acc1 = d.paragraph_text(p1)
    rej2 = d.reject_revision("rev2")
    after_rej2 = d.paragraph_text(p1)
    rej3 = d.reject_revision("rev3")
    after_rej3 = d.paragraph_text(p1)
    d2 = fresh("f05-a01b")
    q1 = para(d2, "abcd")
    d2.enable_track_changes(True, author="甲")
    d2.delete_text(q1, 1, 3)
    acc_del = d2.accept_revision("rev1")
    text_acc_del = d2.paragraph_text(q1)
    d3 = fresh("f05-a01c")
    r1 = para(d3, "abcd")
    d3.enable_track_changes(True, author="甲")
    d3.insert_text_at(r1, 0, "X")
    d3.delete_text(r1, 2, 3)
    rej_ins = d3.reject_revision("rev1")
    text_rej_ins = d3.paragraph_text(r1)
    rej_del = d3.reject_revision("rev2")
    text_rej_del = d3.paragraph_text(r1)
    a01_ok = (before == "aXbcYdef"
              and acc1.get("ok") and acc1.get("status") == "accepted"
              and acc1.get("revision")["type"] == "insert"
              and acc1.get("pendingRevisionCount") == 2
              and after_acc1 == "aXbcYdef"
              and rej2.get("ok") and rej2.get("status") == "rejected"
              and after_rej2 == "aXbcdef"
              and rej3.get("ok") and rej3.get("status") == "rejected"
              and after_rej3 == "aXbcdef" and rej3.get("pendingRevisionCount") == 0
              and acc_del.get("ok") and text_acc_del == "ad"
              and rej_ins.get("ok") and text_rej_ins == "abcd"
              and rej_del.get("ok") and text_rej_del == "abcd"
              and [r["status"] for r in d3.list_revisions()["revisions"]]
              == ["rejected", "rejected"])
    check("A01_accept_reject_insert_and_delete_single_effects", a01_ok,
          {"before": before, "afterAcceptInsert": after_acc1,
           "afterRejectInsert": after_rej2, "afterRejectDelete": after_rej3,
           "acceptDeleteText": text_acc_del, "rejectInsertText": text_rej_ins,
           "rejectDeleteText": text_rej_del})

    dm = fresh("f05-a02")
    m1 = para(dm, "abc")
    m2 = para(dm, "123")
    dm.enable_track_changes(True, author="混合作者")
    dm.insert_text_at(m1, 0, "I")
    dm.insert_text_at(m1, 2, "J")
    dm.delete_text(m1, 3, 4)
    dm.delete_text(m2, 0, 1)
    dm.insert_text_at(m2, 1, "K")
    # current visible m1 = "IaJbc", m2 = "1K23"; revs:
    # rev1 insert I m1[0,1]; rev2 insert J m1[2,3]; rev3 delete b m1[3,4];
    # rev4 delete 1 m2[0,1]; rev5 insert K m2[1,2]
    snap_before_accept = copy.deepcopy(dm.to_snapshot())
    accept_single = dm.accept_revision("rev3")
    snap_accepted = copy.deepcopy(dm.to_snapshot())
    after_accept_text = (dm.paragraph_text(m1), dm.paragraph_text(m2))
    undo1 = dm.undo()
    snap_undo = copy.deepcopy(dm.to_snapshot())
    redo1 = dm.redo()
    snap_redo = copy.deepcopy(dm.to_snapshot())
    undo_redo_ok = (accept_single.get("ok") and after_accept_text == ("IaJc", "1K23")
                    and undo1.get("ok")
                    and snap_undo["blocks"] == snap_before_accept["blocks"]
                    and snap_undo["review"] == snap_before_accept["review"]
                    and snap_undo["comments"] == snap_before_accept["comments"]
                    and redo1.get("ok")
                    and snap_redo["blocks"] == snap_accepted["blocks"]
                    and snap_redo["review"] == snap_accepted["review"])
    accept_all = dm.accept_all_revisions()
    after_all = (dm.paragraph_text(m1), dm.paragraph_text(m2))
    statuses_all = [r["status"] for r in dm.list_revisions()["revisions"]]
    pending_all = dm.get_track_changes()["pendingRevisionCount"]
    accept_all_ok = (accept_all.get("ok") and accept_all.get("resolvedCount") == 4
                     and set(accept_all.get("accepted", []))
                     == {"rev1", "rev2", "rev4", "rev5"}
                     and after_all == ("IaJc", "K23")
                     and pending_all == 0
                     and all(s == "accepted" for s in statuses_all))
    undo_all = dm.undo()
    undo_all_ok = (undo_all.get("ok")
                   and dm.paragraph_text(m1) == "IaJc"
                   and dm.paragraph_text(m2) == "1K23"
                   and dm.get_track_changes()["pendingRevisionCount"] == 4
                   and [r["status"] for r in dm.list_revisions()["revisions"]]
                   == ["pending", "pending", "accepted", "pending", "pending"])

    dr = fresh("f05-a02r")
    r1 = para(dr, "abc")
    r2 = para(dr, "123")
    dr.enable_track_changes(True, author="拒绝作者")
    dr.insert_text_at(r1, 0, "I")
    dr.delete_text(r1, 2, 3)
    dr.insert_text_at(r2, 1, "J")
    dr.delete_text(r2, 3, 4)
    # r1 "Iabc": rev1 insert I[0,1], rev2 delete b[2,3]
    # r2 "1J23": rev3 insert J[1,2], rev4 delete 3[3,4]
    snap_rej_before = copy.deepcopy(dr.to_snapshot())
    reject_all = dr.reject_all_revisions()
    rej_all_ok = (reject_all.get("ok") and reject_all.get("resolvedCount") == 4
                  and set(reject_all.get("rejected", []))
                  == {"rev1", "rev2", "rev3", "rev4"}
                  and dr.paragraph_text(r1) == "abc"
                  and dr.paragraph_text(r2) == "123"
                  and dr.get_track_changes()["pendingRevisionCount"] == 0
                  and all(r["status"] == "rejected" for r in dr.list_revisions()["revisions"]))
    undo_rej = dr.undo()
    undo_rej_ok = (undo_rej.get("ok")
                   and dr.paragraph_text(r1) == "Iabc"
                   and dr.paragraph_text(r2) == "1J23"
                   and dr.to_snapshot()["blocks"] == snap_rej_before["blocks"]
                   and dr.to_snapshot()["review"] == snap_rej_before["review"])
    redo_rej = dr.redo()
    redo_rej_ok = (redo_rej.get("ok") and dr.paragraph_text(r1) == "abc"
                   and dr.paragraph_text(r2) == "123"
                   and dr.get_track_changes()["pendingRevisionCount"] == 0)
    a02_ok = (undo_redo_ok and accept_all_ok and undo_all_ok
              and rej_all_ok and undo_rej_ok and redo_rej_ok)
    check("A02_accept_then_undo_redo_and_accept_all_reject_all_mixed", a02_ok,
          {"acceptSingle": {"text": after_accept_text,
                            "undoRestored": snap_undo["review"] == snap_before_accept["review"],
                            "redoRestored": snap_redo["review"] == snap_accepted["review"]},
           "acceptAll": {"text": after_all, "resolved": accept_all.get("resolvedCount"),
                         "ids": accept_all.get("accepted"), "statuses": statuses_all},
           "undoAcceptAllPending": dm.get_track_changes()["pendingRevisionCount"],
           "rejectAll": {"text": (dr.paragraph_text(r1), dr.paragraph_text(r2)),
                         "resolved": reject_all.get("resolvedCount"),
                         "ids": reject_all.get("rejected")},
           "undoRedoRejectAll": [bool(undo_rej_ok), bool(redo_rej_ok)]})

    da = fresh("f05-a03")
    a1 = para(da, "abcdef")
    da.enable_track_changes(True, author="作者甲")
    da.insert_text_at(a1, 0, "X")
    da.accept_revision("rev1")
    base = copy.deepcopy(da.to_snapshot())
    base_ver = da.document_version
    base_undo = len(da.undo_stack)
    cases = [
        ("A03_accept_repeat", lambda: da.accept_revision("rev1"),
         "validation_failed", "revision_already_resolved"),
        ("A03_reject_resolved", lambda: da.reject_revision("rev1"),
         "validation_failed", "revision_already_resolved"),
        ("A03_unknown_revision", lambda: da.accept_revision("rev999"),
         "not_found", "revision_not_found"),
        ("A03_non_string_revision_id", lambda: da.reject_revision(123),
         "validation_failed", "invalid_revision_id"),
        ("A03_empty_revision_id", lambda: da.accept_revision(""),
         "validation_failed", "invalid_revision_id"),
        ("A03_list_bad_status", lambda: da.list_revisions(status="bogus"),
         "validation_failed", "invalid_revision_status"),
        ("A03_list_bad_block", lambda: da.list_revisions(block_id=123),
         "validation_failed", "invalid_revision_target"),
    ]
    ok = True
    details = []
    for tag, fn, code, reason in cases:
        resp = fn()
        details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            ok = False
        if (da.to_snapshot() != base or da.document_version != base_ver
                or len(da.undo_stack) != base_undo):
            ok = False
    # corrupt pending revisions
    dc = fresh("f05-a03c")
    c1 = para(dc, "abcdef")
    dc.enable_track_changes(True, author="作者甲")
    dc.delete_text(c1, 1, 3)
    dc.review["revisions"][0]["text"] = "ZZ"
    corrupt_base = copy.deepcopy(dc.to_snapshot())
    corrupt_resp = dc.accept_revision("rev1")
    corrupt_ok = (err_check("A03_corrupt_delete_revision", corrupt_resp,
                            "validation_failed", "revision_corrupt")
                  and dc.to_snapshot() == corrupt_base
                  and dc.list_revisions()["revisions"][0]["status"] == "pending")
    dc2 = fresh("f05-a03d")
    c2 = para(dc2, "abcdef")
    dc2.enable_track_changes(True, author="作者甲")
    dc2.delete_text(c2, 1, 3)
    dc2.insert_text_at(c2, 0, "X")
    dc2.review["revisions"][0]["text"] = "YY"  # corrupt first delete
    corrupt_all_base = copy.deepcopy(dc2.to_snapshot())
    corrupt_all = dc2.accept_all_revisions()
    corrupt_all_ok = (err_check("A03_corrupt_accept_all_atomic", corrupt_all,
                                "validation_failed", "revision_corrupt")
                      and dc2.to_snapshot() == corrupt_all_base
                      and [r["status"] for r in dc2.list_revisions()["revisions"]]
                      == ["pending", "pending"])
    no_pending = fresh("f05-a03e")
    no_pending_ok = (no_pending.accept_all_revisions().get("noChange") is True
                     and no_pending.reject_all_revisions().get("noChange") is True
                     and no_pending.review is None)
    a03_ok = ok and corrupt_ok and corrupt_all_ok and no_pending_ok
    check("A03_repeat_unknown_corrupt_revisions_atomic_and_empty_all_nochange", a03_ok,
          {"errors": details, "corruptSingle": bool(corrupt_ok),
           "corruptAllAtomic": bool(corrupt_all_ok),
           "emptyAllNoChange": bool(no_pending_ok)})
    EXTRAS["acceptRejectUndo"] = {
        "A01": {"before": before, "afterAcceptInsert": after_acc1,
                "afterRejectInsert": after_rej2, "afterRejectDelete": after_rej3,
                "acceptDeleteText": text_acc_del,
                "rejectInsertText": text_rej_ins, "rejectDeleteText": text_rej_del},
        "A02": {"acceptSingle": {"text": list(after_accept_text),
                                 "status": "accepted"},
                "acceptAll": {"text": list(after_all), "resolved": accept_all.get("resolvedCount"),
                              "ids": accept_all.get("accepted"), "statuses": statuses_all},
                "rejectAll": {"text": [dr.paragraph_text(r1), dr.paragraph_text(r2)],
                              "resolved": reject_all.get("resolvedCount"),
                              "ids": reject_all.get("rejected")},
                "undoRedo": {"acceptSingle": bool(undo_redo_ok),
                             "acceptAll": bool(undo_all_ok),
                             "rejectAll": [bool(undo_rej_ok), bool(redo_rej_ok)]}},
        "A03": {"errors": details, "corruptSingle": bool(corrupt_ok),
                "corruptAll": bool(corrupt_all_ok),
                "emptyAllNoChange": bool(no_pending_ok)},
    }


# ---------------- S: snapshot / reopen / legacy DOCX ----------------
def build_review_rich_doc():
    d = DocumentSession("f05-s02", document_id="doc-f05-s02", title="F05审阅重开",
                        page_units=20, page_capacity=6)
    p1 = para(d, "甲乙丙丁")
    p2 = para(d, "abcdef")
    d.add_comment(p1, "旧批注保留", "审稿甲", "甲")
    d.add_comment_range(p1, 1, 3, "范围批注文本", "审稿乙", "乙")
    d.add_comment_range(p2, 0, 2, "第二范围批注", "审稿丙", "丙")
    d.reply_to_comment("c1", "旧批注回复", "回复者甲", "甲")
    d.reply_to_comment("c2", "范围批注回复", "回复者乙", "乙")
    d.reply_to_comment("rp2", "对回复的回复", "回复者丙", "丙")
    d.enable_track_changes(True, author="修订甲")
    d.insert_text_at(p1, 0, "新")
    d.delete_text(p2, 1, 3)
    d.replace_text(p2, 0, 1, "Z")
    d.accept_revision("rev4")
    return d, {"p1": p1, "p2": p2}


def run_snapshot_tests(schema):
    legacy = DocumentSession("f05-s01", page_units=28, page_capacity=9)
    lp = para(legacy, "旧无审阅功能正文")
    legacy.add_comment(lp, "旧批注", "旧作者", "旧")
    snap = legacy.to_snapshot()
    json_snap = json.loads(legacy.snapshot_json())
    reopened = DocumentSession.from_snapshot(json.loads(json.dumps(snap)))
    export_old = legacy.export_snapshot()
    s01_ok = (set(snap) == LEGACY_SNAPSHOT_KEYS and "review" not in snap
              and snap["comments"] == [{"commentId": "c1", "author": "旧作者",
                                        "initials": "旧", "text": "旧批注",
                                        "targetBlockId": lp}]
              and json_snap == snap
              and reopened.to_snapshot() == snap and reopened.review is None
              and set(export_old) == {"schema", "documentId", "title", "styles",
                                      "header", "comments", "blocks", "bookmarks"}
              and export_old["comments"] == snap["comments"])
    f = DocumentSession("f05-s01b", page_units=20, page_capacity=6)
    fp = para(f, "新功能触发可选键")
    f.add_comment_range(fp, 0, 2, "新范围批注")
    snap_f = f.to_snapshot()
    s01b_ok = (set(snap_f) == LEGACY_SNAPSHOT_KEYS | {"review"}
               and snap_f["review"]["schema"] == REVIEW_SCHEMA
               and set(snap_f["review"]) == {"schema", "trackChanges", "reviewAuthor",
                                             "comments", "replies", "revisions",
                                             "commentOrder"}
               and len(snap_f["review"]["comments"]) == 1
               and snap_f["review"]["commentOrder"] == ["c1"]
               and snap_f["comments"] == [])
    s01_ok = s01_ok and s01b_ok
    check("S01_legacy_snapshot_shape_exact_and_optional_review_key_only_when_used", s01_ok,
          {"legacyKeys": sorted(snap), "legacyReopenEqual": reopened.to_snapshot() == snap,
           "exportKeys": sorted(export_old), "explicitKeys": sorted(snap_f),
           "reviewCommentOrder": snap_f["review"]["commentOrder"]})

    d, ids = build_review_rich_doc()
    plan_before = d.page_plan()
    snap_rich = copy.deepcopy(d.to_snapshot())
    data = json.loads(json.dumps(snap_rich, ensure_ascii=False, allow_nan=False))
    re = DocumentSession.from_snapshot(data)
    plan_after = re.page_plan()
    parity = (re.to_snapshot() == snap_rich
              and re.list_comments() == d.list_comments()
              and re.comment_thread("c2") == d.comment_thread("c2")
              and re.get_track_changes() == d.get_track_changes()
              and re.list_revisions() == d.list_revisions()
              and re.paragraph_texts() == d.paragraph_texts()
              and plan_after["planDigest"] == plan_before["planDigest"])
    old_before = json.loads(json.dumps(snap_rich))
    continued = re.accept_revision("rev2")
    after_continue = re.paragraph_text(ids["p2"])
    next_comment = re.add_comment_range(ids["p1"], 0, 1, "重开后新批注")
    next_reply = re.reply_to_comment("c2", "重开后新回复")
    next_rev_doc = re.insert_text_at(ids["p1"], 0, "后")
    id_ok = (continued.get("ok") and after_continue == "Zadef"
             and next_comment.get("ok") and next_comment.get("commentId") == "c4"
             and next_reply.get("ok") and next_reply.get("replyId") == "rp4"
             and next_rev_doc.get("ok") and next_rev_doc.get("revisionId") == "rev5")
    undo_continue = re.undo()  # undo next_rev_doc
    # strict invalid snapshots
    invalid = []

    def bad_snap(tag, mutate):
        bad = copy.deepcopy(snap_rich)
        mutate(bad)
        before = copy.deepcopy(bad)
        raised = False
        try:
            DocumentSession.from_snapshot(bad)
        except ValueError:
            raised = True
        except Exception:
            raised = False
        invalid.append({"tag": tag, "rejected": raised,
                        "inputUnchanged": bad == before})
        return raised and bad == before

    strict_cases = [
        ("review_not_object", lambda b: b.__setitem__("review", "bad")),
        ("wrong_schema", lambda b: b["review"].__setitem__("schema", "doc.review.v0")),
        ("extra_key", lambda b: b["review"].__setitem__("extra", 1)),
        ("missing_key", lambda b: b["review"].pop("commentOrder")),
        ("track_flag_non_bool", lambda b: b["review"].__setitem__("trackChanges", "yes")),
        ("author_empty", lambda b: b["review"].__setitem__("reviewAuthor", "")),
        ("author_long", lambda b: b["review"].__setitem__("reviewAuthor", "甲" * 81)),
        ("comments_not_list", lambda b: b["review"].__setitem__("comments", {})),
        ("comment_extra_field", lambda b: b["review"]["comments"][0].__setitem__("extra", 1)),
        ("comment_missing_field", lambda b: b["review"]["comments"][0].pop("selectedText")),
        ("comment_duplicate_id", lambda b: b["review"]["comments"][1].__setitem__("commentId", "c2")),
        ("comment_collides_legacy", lambda b: b["review"]["comments"][0].__setitem__("commentId", "c1")),
        ("comment_bad_block", lambda b: b["review"]["comments"][0].__setitem__("blockId", "")),
        ("comment_bad_offsets", lambda b: b["review"]["comments"][0].update({"start": 3, "end": 2})),
        ("comment_negative_offsets", lambda b: b["review"]["comments"][0].update({"start": -1, "end": 2})),
        ("comment_bool_offsets", lambda b: b["review"]["comments"][0].update({"start": True, "end": 2})),
        ("comment_empty_text", lambda b: b["review"]["comments"][0].__setitem__("text", "")),
        ("comment_long_text", lambda b: b["review"]["comments"][0].__setitem__("text", "x" * 2001)),
        ("comment_empty_author", lambda b: b["review"]["comments"][0].__setitem__("author", "")),
        ("comment_empty_initials", lambda b: b["review"]["comments"][0].__setitem__("initials", "")),
        ("comment_empty_selected", lambda b: b["review"]["comments"][0].__setitem__("selectedText", "")),
        ("comment_bad_status", lambda b: b["review"]["comments"][0].__setitem__("status", "resolved")),
        ("comment_order_missing_id", lambda b: b["review"].__setitem__("commentOrder", ["c1", "c2"])),
        ("comment_order_dup", lambda b: b["review"].__setitem__("commentOrder", ["c1", "c2", "c3", "c3"])),
        ("comment_order_not_list", lambda b: b["review"].__setitem__("commentOrder", "c1")),
        ("replies_not_list", lambda b: b["review"].__setitem__("replies", {})),
        ("reply_extra_field", lambda b: b["review"]["replies"][0].__setitem__("extra", 1)),
        ("reply_missing_field", lambda b: b["review"]["replies"][0].pop("text")),
        ("reply_duplicate_id", lambda b: b["review"]["replies"][1].__setitem__("replyId", "rp1")),
        ("reply_unknown_root", lambda b: b["review"]["replies"][0].__setitem__("rootCommentId", "c999")),
        ("reply_unknown_parent", lambda b: b["review"]["replies"][2].__setitem__("parentCommentId", "rp999")),
        ("reply_empty_text", lambda b: b["review"]["replies"][0].__setitem__("text", "")),
        ("reply_empty_author", lambda b: b["review"]["replies"][0].__setitem__("author", "")),
        ("reply_empty_initials", lambda b: b["review"]["replies"][0].__setitem__("initials", "")),
        ("revisions_not_list", lambda b: b["review"].__setitem__("revisions", {})),
        ("revision_extra_field", lambda b: b["review"]["revisions"][0].__setitem__("extra", 1)),
        ("revision_missing_field", lambda b: b["review"]["revisions"][0].pop("status")),
        ("revision_duplicate_id", lambda b: b["review"]["revisions"][1].__setitem__("revisionId", "rev1")),
        ("revision_bad_type", lambda b: b["review"]["revisions"][0].__setitem__("type", "move")),
        ("revision_bad_status", lambda b: b["review"]["revisions"][0].__setitem__("status", "maybe")),
        ("revision_bad_author", lambda b: b["review"]["revisions"][0].__setitem__("author", "")),
        ("revision_bad_block", lambda b: b["review"]["revisions"][0].__setitem__("blockId", "")),
        ("revision_bad_offsets", lambda b: b["review"]["revisions"][0].update({"start": 2, "end": 1})),
        ("revision_bool_offsets", lambda b: b["review"]["revisions"][0].update({"start": True, "end": 2})),
        ("revision_text_len_mismatch", lambda b: b["review"]["revisions"][0].__setitem__("text", "xx")),
        ("revision_empty_text", lambda b: b["review"]["revisions"][0].__setitem__("text", "")),
        ("pending_missing_block", lambda b: b["review"]["revisions"][0].__setitem__("blockId", "p_missing")),
        ("pending_text_mismatch", lambda b: b["review"]["revisions"][0].__setitem__("text", "错")),
        ("pending_overlap", lambda b: b["review"]["revisions"][1].update(
            {"start": 1, "end": 3, "text": "ab"})),
    ]
    strict_ok = all(bad_snap(tag, fn) for tag, fn in strict_cases)
    s02_ok = parity and id_ok and strict_ok and undo_continue.get("ok")
    check("S02_reopen_parity_continue_editing_and_strict_review_snapshot_validation", s02_ok,
          {"sectionKeys": sorted(snap_rich),
           "legacyComments": snap_rich["comments"],
           "rangeComments": [c["commentId"] for c in snap_rich["review"]["comments"]],
           "replies": [r["replyId"] for r in snap_rich["review"]["replies"]],
           "revisions": [{"revisionId": r["revisionId"], "status": r["status"],
                          "start": r["start"], "end": r["end"], "text": r["text"]}
                         for r in snap_rich["review"]["revisions"]],
           "reopenParity": bool(parity),
           "continued": {"acceptText": after_continue,
                         "newComment": next_comment.get("commentId"),
                         "newReply": next_reply.get("replyId"),
                         "newRevision": next_rev_doc.get("revisionId")},
           "invalidCount": sum(1 for x in invalid if x["rejected"]),
           "invalidTotal": len(invalid),
           "invalid": [x for x in invalid if not x["rejected"] or not x["inputUnchanged"]][:5]})

    # DOCX legacy export ignores review parts but keeps legacy comments.xml
    d3, ids3 = build_review_rich_doc()
    es = d3.export_snapshot()
    export_ok = ("review" not in es and "sections" not in es
                 and es["comments"] == [{"commentId": "c1", "author": "审稿甲",
                                         "initials": "甲", "text": "旧批注保留",
                                         "targetBlockId": ids3["p1"]}]
                 and all(b.get("type") != "section_break" for b in es["blocks"]))
    data_x, parts, warnings = serialize_docx(es)
    zf = zipfile.ZipFile(io.BytesIO(data_x))
    names = zf.namelist()
    comments_xml = zf.read("word/comments.xml").decode("utf-8")
    doc_xml = zf.read("word/document.xml").decode("utf-8")
    docx_ok = (parts == sorted(parts) and not warnings
               and "word/comments.xml" in parts and "word/header1.xml" in parts
               and "旧批注保留" in comments_xml and "审稿甲" in comments_xml
               and "范围批注文本" not in comments_xml
               and "范围批注回复" not in comments_xml
               and "对回复的回复" not in comments_xml
               and "w:ins" not in doc_xml and "w:del" not in doc_xml
               and comments_xml.count("<w:comment ") == 1)
    s03_ok = export_ok and docx_ok
    check("S03_legacy_export_and_docx_comments_only_new_review_not_exported", s03_ok,
          {"exportKeys": sorted(es), "exportComments": es["comments"],
           "docxParts": parts, "commentsXmlCommentCount": comments_xml.count("<w:comment "),
           "commentsHasLegacy": "旧批注保留" in comments_xml,
           "commentsHasRange": "范围批注文本" in comments_xml,
           "commentsHasReply": "范围批注回复" in comments_xml,
           "documentHasTrackedMarkup": ("w:ins" in doc_xml or "w:del" in doc_xml)})
    EXTRAS["snapshotCompatErrors"] = {
        "S01": {"legacyKeys": sorted(snap), "explicitKeys": sorted(snap_f),
                "reviewCommentOrder": snap_f["review"]["commentOrder"]},
        "S02": {"reopenParity": bool(parity), "snapshotEqual": True,
                "continued": {"acceptText": after_continue,
                              "newComment": next_comment.get("commentId"),
                              "newReply": next_reply.get("replyId"),
                              "newRevision": next_rev_doc.get("revisionId")},
                "invalidSnapshots": invalid,
                "strictOk": bool(strict_ok)},
        "S03": {"exportKeys": sorted(es), "comments": es["comments"],
                "docxParts": parts, "commentsXmlCommentCount": comments_xml.count("<w:comment "),
                "hasRangeInComments": "范围批注文本" in comments_xml,
                "hasReplyInComments": "范围批注回复" in comments_xml,
                "hasTrackedMarkup": ("w:ins" in doc_xml or "w:del" in doc_xml)},
    }


# ---------------- U: unicode / boundary / coexistence / errors ----------------
def run_unicode_boundary_tests(schema):
    d = fresh("f05-u01")
    p = para(d, "实验📊数据abc")
    rng = d.add_comment_range(p, 2, 4, "批注📊中文", "审稿人·α", "α")
    rp = d.reply_to_comment("c1", "回复✓日本語", "回复人·β", "β")
    d.enable_track_changes(True, author="修订人·γ")
    ins4000 = d.insert_text_at(p, len(d.paragraph_text(p)), "修" * 4000)
    revs = d.list_revisions()["revisions"]
    snap_before_a80 = copy.deepcopy(d.to_snapshot())
    data = json.dumps(snap_before_a80, ensure_ascii=False, allow_nan=False)
    reopened = DocumentSession.from_snapshot(json.loads(data))
    # boundary accepts 80/16 and rejects 81/17; 2000/2001 comments/replies
    a80 = d.add_comment_range(p, 0, 1, "x" * 2000, "作" * 80, "初" * 16)
    a80_ok = a80.get("ok")
    base = copy.deepcopy(d.to_snapshot())
    base_ver = d.document_version
    base_undo = len(d.undo_stack)
    long_cases = [
        ("U01_author_81", lambda: d.add_comment_range(p, 0, 1, "x", "作" * 81, "甲"),
         "validation_failed", "author_too_long"),
        ("U01_initials_17", lambda: d.add_comment_range(p, 0, 1, "x", "甲", "x" * 17),
         "validation_failed", "initials_too_long"),
        ("U01_comment_2001", lambda: d.add_comment_range(p, 0, 1, "x" * 2001, "甲", "甲"),
         "validation_failed", "comment_text_too_long"),
        ("U01_reply_2001", lambda: d.reply_to_comment("c1", "x" * 2001, "甲", "甲"),
         "validation_failed", "reply_text_too_long"),
        ("U01_revision_4001", lambda: d.insert_text_at(p, 0, "修" * 4001),
         "validation_failed", "revision_text_too_long"),
    ]
    ok = True
    details = []
    for tag, fn, code, reason in long_cases:
        resp = fn()
        details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            ok = False
        if (d.to_snapshot() != base or d.document_version != base_ver
                or len(d.undo_stack) != base_undo):
            ok = False
    u01_ok = (rng.get("ok") and rng.get("selectedText") == "📊数"
              and rp.get("ok") and rp["reply"]["text"] == "回复✓日本語"
              and ins4000.get("ok") and ins4000.get("revisionId") == "rev1"
              and len(revs) == 1 and revs[0]["text"] == "修" * 4000
              and revs[0]["author"] == "修订人·γ"
              and d.get_comment("c1")["comment"]["selectedText"] == "📊数"
              and d.get_comment("c1")["comment"]["currentText"] == "📊数"
              and reopened.to_snapshot() == snap_before_a80
              and a80_ok and ok and json_clean(d.to_snapshot()))
    check("U01_unicode_codepoint_offsets_authors_and_length_boundaries", u01_ok,
          {"selectedText": rng.get("selectedText"),
           "replyText": rp.get("reply", {}).get("text"),
           "revisionAuthor": revs[0]["author"] if revs else None,
           "revisionTextLength": len(revs[0]["text"]) if revs else 0,
           "boundaryAccepted": {"author80": True, "initials16": True,
                                "comment2000": True, "reply2000": True,
                                "revision4000": len(revs[0]["text"]) if revs else 0},
           "errors": details})

    d2 = DocumentSession("f05-u02", page_units=12, page_capacity=4)
    a = para(d2, "第一节正文")
    d2.add_section_break()
    b = para(d2, "第二节正文内容测试数据a")
    d2.update_section("section-0002", orientation="landscape",
                      header_text="页眉 {page}/{pages}", footer_text="页脚 {sectionPage}/{sectionPages}",
                      page_numbering={"mode": "restart", "start": 5, "format": "decimal"})
    d2.add_comment(a, "旧节批注", "审稿甲", "甲")
    plan0 = d2.page_plan()
    c = d2.add_comment_range(b, 1, 3, "横向节范围批注", "审稿乙", "乙")
    rp2 = d2.reply_to_comment(c["commentId"], "横向节回复", "审稿丙", "丙")
    plan1 = d2.page_plan()
    d2.enable_track_changes(True, author="修订甲")
    ins = d2.insert_text_at(b, 0, "修")
    plan2 = d2.page_plan()
    acc = d2.accept_revision("rev1")
    plan3 = d2.page_plan()
    # field stale/refresh coexistence
    intro = para(d2, "统计结果")
    bind = {"sourceId": "s-f05-u02", "resultVersion": "r1", "inputDigest": "sha256:aaa",
            "value": 0.12345678901, "method": "m", "parameters": {}, "inputRefs": [],
            "sourceLocator": "Raw!B2"}
    fid = d2.insert_field(bind, frozen=False, field_name="pValue", label="P",
                          in_paragraph_id=intro)["result"]["fieldId"]
    fid_f = d2.insert_field(bind, frozen=True, field_name="pValue", label="P",
                            in_paragraph_id=intro)["result"]["fieldId"]
    d2.publish_source({"sourceId": "s-f05-u02", "resultVersion": "r2",
                       "inputDigest": "sha256:bbb", "value": 0.5, "method": "m",
                       "parameters": {}, "inputRefs": [], "sourceLocator": "Raw!B2"})
    stale = d2.field_display(fid)
    ref = d2.refresh_dynamic()
    fresh_f = d2.field_display(fid)
    frozen_f = d2.field_display(fid_f)
    # delete section break while pending? no pending after accept; add pending on b and try delete b
    d2.delete_text(b, 0, 1)
    pend = d2.list_revisions(status="pending")["revisions"]
    base2 = copy.deepcopy(d2.to_snapshot())
    del_b = d2.delete_block(b)
    del_conflict = err_check("U02_delete_block_pending_revision", del_b,
                             "validation_failed", "revision_conflict")
    u02_ok = (c.get("ok") and rp2.get("ok") and ins.get("ok") and acc.get("ok")
              and plan0["planDigest"] == plan1["planDigest"]
              and plan1["pages"] == plan0["pages"]
              and plan1["sections"] == plan0["sections"]
              and plan2["planDigest"] != plan1["planDigest"]
              and plan2["pageCount"] == plan0["pageCount"]
              and plan3["planDigest"] == plan2["planDigest"]
              and plan3["sections"] == plan0["sections"]
              and plan0["pageCount"] >= 2
              and any(p["sectionId"] == "section-0002" and p["orientation"] == "landscape"
                      and p["pageNumberFormat"] == "decimal" for p in plan3["pages"])
              and stale["stale"] is True and stale["display"] == "P = [待刷新：绑定 r1，源 r2]"
              and ref.get("ok") and fresh_f["display"] == "P = 0.50000000000"
              and frozen_f["display"] == "P = 0.12345678901（冻结副本，来源 r1）"
              and len(pend) == 1 and pend[0]["type"] == "delete"
              and del_conflict and d2.to_snapshot() == base2)
    check("U02_f04_sections_page_plan_fields_and_pending_revision_coexistence", u02_ok,
          {"pageCount": plan0["pageCount"], "planDigests": [plan0["planDigest"],
                                                              plan1["planDigest"],
                                                              plan2["planDigest"],
                                                              plan3["planDigest"]],
           "sectionSettings": [{"sectionId": s["sectionId"],
                                "orientation": s["orientation"],
                                "pageNumbering": s["pageNumbering"]}
                               for s in plan3["sections"]],
           "fieldStale": stale["display"], "fieldFresh": fresh_f["display"],
           "frozenField": frozen_f["display"],
           "pendingDeleteConflict": bool(del_conflict)})

    # U03 aggregate error audit atomicity on rich doc
    d3, ids3 = build_review_rich_doc()
    base3 = copy.deepcopy(d3.to_snapshot())
    base_ver3 = d3.document_version
    base_plan3 = d3.page_plan()["planDigest"]
    base_undo3 = len(d3.undo_stack)
    audit_calls = [
        ("U03_range_negative", lambda: d3.add_comment_range(ids3["p1"], -1, 1, "x"),
         "validation_failed", "invalid_comment_range"),
        ("U03_range_empty_text", lambda: d3.add_comment_range(ids3["p1"], 0, 1, " "),
         "validation_failed", "empty_comment_text"),
        ("U03_reply_unknown", lambda: d3.reply_to_comment("c999", "x"),
         "not_found", "comment_not_found"),
        ("U03_reply_empty", lambda: d3.reply_to_comment("c2", ""),
         "validation_failed", "empty_reply_text"),
        ("U03_track_non_bool", lambda: d3.enable_track_changes(1),
         "validation_failed", "invalid_track_changes_flag"),
        ("U03_author_empty", lambda: d3.set_review_author(""),
         "validation_failed", "empty_author"),
        ("U03_insert_overlap", lambda: d3.insert_text_at(ids3["p2"], 3, "x"),
         "validation_failed", "revision_overlap"),
        ("U03_delete_partial_block", lambda: d3.delete_block(ids3["p2"]),
         "validation_failed", "revision_conflict"),
        ("U03_resolved_accept_repeat", lambda: d3.accept_revision("rev4"),
         "validation_failed", "revision_already_resolved"),
        ("U03_unknown_revision", lambda: d3.reject_revision("rev999"),
         "not_found", "revision_not_found"),
    ]
    audit_ok = True
    audit_details = []
    for tag, fn, code, reason in audit_calls:
        resp = fn()
        audit_details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            audit_ok = False
        if (d3.to_snapshot() != base3 or d3.document_version != base_ver3
                or d3.page_plan()["planDigest"] != base_plan3
                or len(d3.undo_stack) != base_undo3):
            audit_ok = False
    reasons_all = sorted(set((item["response"].get("error") or {}).get("reason")
                             for item in ALL_ERRORS))
    codes_all = sorted(set((item["response"].get("error") or {}).get("code")
                           for item in ALL_ERRORS))
    all_clean = all(json_clean(item["response"]) for item in ALL_ERRORS)
    audit_ok = audit_ok and len(ALL_ERRORS) >= 70 and len(reasons_all) >= 25 and all_clean
    check("U03_error_corpus_pact_shape_json_clean_and_atomicity", audit_ok,
          {"recordedErrors": len(ALL_ERRORS), "reasonCount": len(reasons_all),
           "codes": codes_all, "allCleanJson": all_clean,
           "auditErrors": audit_details,
           "stateUnchanged": d3.to_snapshot() == base3,
           "versionUnchanged": d3.document_version == base_ver3})
    EXTRAS["unicodeBoundary"] = {
        "U01": {"selectedText": rng.get("selectedText"),
                "replyText": rp.get("reply", {}).get("text"),
                "revisionAuthor": revs[0]["author"] if revs else None,
                "revisionTextLength": len(revs[0]["text"]) if revs else 0,
                "errors": details},
        "U02": {"pageCount": plan0["pageCount"],
                "planDigests": {"beforeReview": plan0["planDigest"],
                                "afterCommentsReplies": plan1["planDigest"],
                                "afterTrackedInsert": plan2["planDigest"],
                                "afterAccept": plan3["planDigest"]},
                "sectionOrientations": [s["orientation"] for s in plan3["sections"]],
                "fieldStale": stale["display"], "fieldRefreshed": fresh_f["display"],
                "frozenField": frozen_f["display"],
                "pendingDeleteBlockConflict": bool(del_conflict)},
        "U03": {"recordedErrors": len(ALL_ERRORS), "reasons": reasons_all,
                "codes": codes_all, "allCleanJson": all_clean,
                "auditAtomic": d3.to_snapshot() == base3},
    }


# ---------------- K: capabilities / external ----------------
def run_capability_tests(schema):
    rep = f05_capability_report()
    profile = rep.get("profile") or {}
    caps = rep.get("capabilities") or []
    ids = [c.get("id") for c in caps]
    expected_ids = [
        "f05_range_comments_authors_unicode", "f05_reply_threads",
        "f05_tracked_revisions_insert_delete_replace", "f05_accept_reject_undo_redo",
        "f05_review_snapshot_reopen_legacy_shape", "f05_layout_and_structural_scope_limits",
        "f05_native_word_wps_review_parts_gui", "f05_real_word_wps_reopen_parity",
        "f05_real_gui_review_pane_visual_parity",
    ]
    expected_status = {
        "f05_range_comments_authors_unicode": "supported",
        "f05_reply_threads": "supported",
        "f05_tracked_revisions_insert_delete_replace": "supported",
        "f05_accept_reject_undo_redo": "supported",
        "f05_review_snapshot_reopen_legacy_shape": "supported",
        "f05_layout_and_structural_scope_limits": "limited_degradation",
        "f05_native_word_wps_review_parts_gui": "unsupported",
        "f05_real_word_wps_reopen_parity": "unverified_external",
        "f05_real_gui_review_pane_visual_parity": "unverified_external",
    }
    expected_summary = {"supported": 5, "limited_degradation": 1,
                        "unsupported": 1, "unverified_external": 2}
    k01_ok = (profile.get("profileId") == "word-review-comments-track-changes-f05-headless"
              and profile.get("task") == "EXT-F05" and profile.get("catalogId") == "F05"
              and profile.get("gapCardId") == "GAP-EXT-word-F05-macos-arm64"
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
                      for c in caps if c.get("id") == "f05_layout_and_structural_scope_limits")
              and rep.get("unsupportedCodes") == {
                  "f05_native_word_wps_review_parts_gui": "unsupported",
                  "f05_real_word_wps_reopen_parity": "unverified_external",
                  "f05_real_gui_review_pane_visual_parity": "unverified_external"}
              and isinstance(rep.get("disclaimer"), str) and bool(rep.get("disclaimer"))
              and f05_profile_info() == profile
              and [c.get("status") for c in F05_CAPABILITIES]
              == [expected_status[i] for i in expected_ids])
    first_title = caps[0]["title"] if caps else None
    rep["capabilities"][0]["title"] = "mutated"
    mutation_safe = f05_capability_report()["capabilities"][0]["title"] == first_title
    k01_ok = k01_ok and mutation_safe
    check("K01_f05_capability_report_profile_counts_statuses_and_limits", k01_ok,
          {"profile": profile, "summary": rep.get("summary"), "total": rep.get("total"),
           "capabilityIds": ids, "statuses": [c.get("status") for c in caps],
           "unsupportedCodes": rep.get("unsupportedCodes"),
           "mutationIsolated": bool(mutation_safe)})

    ext = f05_unverified_external_report()
    expected_features = {
        "wordWpsCommentRangeAuthorParity": False,
        "wordWpsReplyThreadReopenParity": False,
        "wordWpsTrackedInsertDeleteReplaceParity": False,
        "wordWpsAcceptRejectUndoRedoParity": False,
        "nativeDocxCommentsRepliesRevisionsWriteBack": False,
        "reviewPaneBalloonsLayoutParity": False,
        "guiAuthorMetadataInteraction": False,
        "visualAcceptance": False,
    }
    ext_ok = (ext.get("verified") is False and ext.get("features") == expected_features
              and ext.get("profileId") == "word-review-comments-track-changes-f05-headless"
              and isinstance(ext.get("policy"), str) and "no " in ext.get("policy", "").lower()
              and isinstance(ext.get("softwareStatement"), str)
              and "not downloaded" in ext.get("softwareStatement", "").lower()
              and isinstance(ext.get("noLaunchStatement"), str) and bool(ext.get("noLaunchStatement"))
              and isinstance(ext.get("requiredForVerification"), str)
              and bool(ext.get("requiredForVerification"))
              and ext.get("nativeFormats") == [".docx", ".doc", ".rtf", ".odt"])
    ext_copy = copy.deepcopy(ext)
    ext["features"]["wordWpsCommentRangeAuthorParity"] = True
    ext_isolated = f05_unverified_external_report() == ext_copy

    d, ids = build_review_rich_doc()
    d.set_header("旧式页眉", "Header")
    es = d.export_snapshot()
    data, parts, warnings = serialize_docx(es)
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = zf.namelist()
    comments_xml = zf.read("word/comments.xml").decode("utf-8")
    doc_xml = zf.read("word/document.xml").decode("utf-8")
    hdr_xml = zf.read("word/header1.xml").decode("utf-8")
    docx_ok = (es.get("schema") == "doc.document.v1" and "review" not in es
               and "sections" not in es
               and es["header"] == {"text": "旧式页眉", "style": "Header"}
               and es["comments"] == [{"commentId": "c1", "author": "审稿甲",
                                       "initials": "甲", "text": "旧批注保留",
                                       "targetBlockId": ids["p1"]}]
               and isinstance(data, (bytes, bytearray)) and len(data) > 1000
               and parts == sorted(parts) and not warnings
               and "word/comments.xml" in parts and "word/header1.xml" in parts
               and not any(n.startswith("word/footer") for n in names)
               and comments_xml.count("<w:comment ") == 1
               and "旧批注保留" in comments_xml and "审稿甲" in comments_xml
               and "范围批注文本" not in comments_xml
               and "范围批注回复" not in comments_xml
               and "w:ins" not in doc_xml and "w:del" not in doc_xml
               and "旧式页眉" in hdr_xml)
    k02_ok = ext_ok and ext_isolated and docx_ok
    check("K02_external_unverified_report_and_legacy_docx_ignores_f05_review", k02_ok,
          {"externalVerified": ext_copy.get("verified"),
           "externalFeatures": ext_copy.get("features"),
           "externalMutationIsolated": bool(ext_isolated),
           "exportKeys": sorted(es), "exportComments": es["comments"],
           "docxParts": parts, "docxWarnings": warnings,
           "commentsXmlCommentCount": comments_xml.count("<w:comment "),
           "commentsHasLegacy": "旧批注保留" in comments_xml,
           "commentsHasRange": "范围批注文本" in comments_xml,
           "commentsHasReply": "范围批注回复" in comments_xml,
           "documentHasTrackedMarkup": ("w:ins" in doc_xml or "w:del" in doc_xml),
           "headerHasLegacy": "旧式页眉" in hdr_xml})
    EXTRAS["capabilities"] = {
        "capabilityReport": {"profile": profile, "summary": rep.get("summary"),
                             "total": rep.get("total"), "capabilityIds": ids,
                             "statuses": [c.get("status") for c in caps],
                             "unsupportedCodes": rep.get("unsupportedCodes"),
                             "disclaimer": rep.get("disclaimer")},
        "externalReport": ext_copy,
        "legacyDocx": {"exportKeys": sorted(es), "comments": es["comments"],
                       "parts": parts, "warnings": warnings,
                       "commentsXmlCommentCount": comments_xml.count("<w:comment "),
                       "commentsHasLegacy": "旧批注保留" in comments_xml,
                       "commentsHasRange": "范围批注文本" in comments_xml,
                       "commentsHasReply": "范围批注回复" in comments_xml,
                       "documentHasTrackedMarkup": ("w:ins" in doc_xml or "w:del" in doc_xml),
                       "headerHasLegacy": "旧式页眉" in hdr_xml},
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
        "unsupported_operation", "unsupported_capability", "unsupported_format",
    }
    b05_ok = (len(ALL_ERRORS) >= 70 and not invalid and all_clean
              and set(codes).issubset(allowed_codes) and len(reasons) >= 25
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
    run_comment_tests(SCHEMA)
    run_reply_tests(SCHEMA)
    run_tracked_revision_tests(SCHEMA)
    run_accept_reject_tests(SCHEMA)
    run_snapshot_tests(SCHEMA)
    run_unicode_boundary_tests(SCHEMA)
    run_capability_tests(SCHEMA)
    run_error_schema_check(SCHEMA)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-F05",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "F05 headless range comments/authors, reply threads, tracked insert/delete/replace revisions, accept/reject/undo/redo, optional review snapshot/reopen, PACT errors, capabilities/external report",
        "results": RESULTS,
    }
    (out_dir / "02-ext-f05-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    outputs = [
        ("03-f05-comments-ranges-authors.json", "commentsRanges",
         "F05 range comments, authors, multiple blocks, stale/orphan and atomic errors"),
        ("04-f05-replies-threads.json", "repliesThreads",
         "F05 reply roots, reply-to-reply flattening, thread isolation and atomic errors"),
        ("05-f05-tracked-revisions.json", "trackedRevisions",
         "F05 tracking toggle, insert/delete/replace revisions, multi-author and offsets"),
        ("06-f05-accept-reject-undo.json", "acceptRejectUndo",
         "F05 accept/reject single/all, accept-then-undo/redo and corrupt revision errors"),
        ("07-f05-snapshot-reopen-compat-errors.json", "snapshotCompatErrors",
         "F05 optional review snapshot, reopen parity, strict validation and legacy DOCX behavior"),
        ("08-f05-unicode-boundary-static.json", "unicodeBoundary",
         "F05 unicode/boundaries, F04/field coexistence and error corpus audit"),
        ("09-f05-capabilities-external.json", "capabilities",
         "F05 capability report, external unverified report and legacy DOCX behavior"),
        ("10-boundary-guard.json", "boundary",
         "EXT-F05 prestate/allowed scope/no-guard-edits boundary and static scan"),
    ]
    for fname, key, scenario in outputs:
        (out_dir / fname).write_text(
            json.dumps({"task": "EXT-F05", "scenario": scenario,
                        "result": EXTRAS.get(key, {})},
                       ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
    print("SUMMARY EXT-F05 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
