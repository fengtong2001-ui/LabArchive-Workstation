#!/usr/bin/env python3
"""EXT-F06 Word citations, captions, TOC and cross-references tests.

Pure Python 3.9 stdlib + public headless document APIs; no filesystem writes outside
fresh --workdir/--out-dir, no GUI/network/third-party/Word/WPS/external desktop or
real user documents/config. Headless internal model only; external parity unverified.
Run from repository root:
  python3 tests/ext_f06/run_tests.py --workdir <fresh empty dir> --out-dir <fresh empty dir>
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
from editors.document.outline import (  # noqa: E402
    F06_CAPABILITIES, REFS_SCHEMA, f06_capability_report, f06_profile_info,
    f06_unverified_external_report,
)
from editors.document.envelope import CONTRACT_VERSION  # noqa: E402
from editors.prism import ColumnTable, PrismSession  # noqa: E402
from workers.stats import StatsEngine  # noqa: E402
from adapters.doc_formats.docx_subset import serialize_docx  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
ALL_ERRORS = []
WORKDIR = None
OUT_DIR = None
SCHEMA = None
ALLOWED_SCOPE = ["editors/document/README.md", "editors/document/session.py"]
NEW_FILES = ["editors/document/outline.py", "tests/ext_f06/run_tests.py",
             "tests/ext_f06/README.md", "tools/ext_f06/run_ext_f06_tests.py",
             "tools/ext_f06/README.md"]
LEGACY_SNAPSHOT_KEYS = {
    "schema", "sessionId", "documentId", "title", "version", "pageUnits",
    "pageCapacity", "styles", "blocks", "fields", "comments", "header",
    "sources", "bookmarks",
}
_GRAPH_BINDING = None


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


def fresh(sid="f06", units=24, capacity=8):
    return DocumentSession(sid, page_units=units, page_capacity=capacity)


def para(sess, text, style="Normal", bookmark=None):
    return (sess.insert_paragraph(text, style, bookmark=bookmark).get("result") or {}).get("blockId")


def graph_binding():
    global _GRAPH_BINDING
    if _GRAPH_BINDING is None:
        table = ColumnTable("table-f06", "S1")
        table.ensure_column("B", "B")
        table.ensure_column("C", "C")
        for row, (b, c) in zip([2, 3, 4], [(1, 4), (2, 5), (3, 6)]):
            table.set_cell_value("B", row, b, "number")
            table.set_cell_value("C", row, c, "number")
        ps = PrismSession("prism-f06", table=table, stats_engine=StatsEngine())
        res = ps.run_analysis(equal_variance=True)
        g = ps.graph_public()
        _GRAPH_BINDING = {"sourceId": "run-f06", "resultVersion": g["resultVersion"],
                          "inputDigest": g["inputDigest"], "graph": g}
    return copy.deepcopy(_GRAPH_BINDING)


def page_map(doc):
    res = doc.page_plan()
    idx_to_num = {p["pageIndex"]: p["pageNumber"] for p in res.get("pages") or []}
    out = {}
    for bid, span in (res.get("blockSpans") or {}).items():
        out[bid] = idx_to_num.get(span.get("startPage"), span.get("startPage"))
    return out


def snap_body(snap):
    return {k: copy.deepcopy(v) for k, v in snap.items() if k != "version"}


def err_detail(resp):
    e = (resp or {}).get("error") or {}
    return {"code": e.get("code"), "reason": (e.get("scope") or {}).get("reason")}


def make_items():
    return [
        {"key": "smith2024", "authors": ["Smith, J."], "year": 2024,
         "title": "Alpha Study", "journal": "Nature"},
        {"key": "wang2023", "authors": ["Wang, L.", "Li, M."], "year": 2023,
         "title": "Beta Study", "journal": "Science"},
        {"key": "zhao2022", "authors": ["Zhao, Q.", "Sun, R.", "Mu, S."], "year": 2022,
         "title": "Gamma Study", "journal": "Cell"},
        {"key": "smith2020", "authors": ["Smith, J."], "year": 2020,
         "title": "Old Study", "journal": "Nature"},
        {"key": "unused", "authors": ["No, One"], "year": 2019,
         "title": "Unused Study", "journal": "None"},
    ]


def make_xref_doc(sid="f06-x"):
    d = fresh(sid, units=20, capacity=6)
    pref = para(d, "参见")
    h1 = para(d, "第一章 标题", "Heading1", bookmark="chap1")
    h2 = para(d, "1.1 小节", "Heading2", bookmark="sec2")
    t1 = d.insert_table([["A", "B"], ["1", "2"]], caption_title="数据表")["result"]["blockId"]
    t2 = d.insert_table([["A", "B"], ["3", "4"]], caption_title="自定义表",
                        bookmark="custom_tbl")["result"]["blockId"]
    img1 = d.insert_graph(graph_binding(), caption_title="第一图")["result"]["blockId"]
    img2 = d.insert_graph(graph_binding(), caption_title="显式图",
                          bookmark="my_fig")["result"]["blockId"]
    ids = {"pref": pref, "h1": h1, "h2": h2, "t1": t1, "t2": t2,
           "img1": img1, "img2": img2, "refs": {}}

    def add(target, kind):
        off = len(d.paragraph_text(pref))
        res = d.insert_cross_reference(pref, off, target, kind)
        ids["refs"][res["refId"]] = res
        return res
    x1 = add(t1, "number")
    x2 = add("custom_tbl", "full")
    x3 = add(t1, "text")
    x4 = add(h1, "number")
    x5 = add("chap1", "full")
    x6 = add("sec2", "number")
    x7 = add(img1, "number")
    x8 = add("my_fig", "full")
    x9 = add(h1, "page")
    return d, ids


def build_rich_f06_doc():
    d = DocumentSession("f06-s02", document_id="doc-f06-s02", title="F06重开",
                        page_units=12, page_capacity=4)
    items = make_items()
    d.set_citation_items(items)
    h1 = para(d, "第一章 引言", "Heading1", bookmark="ch1")
    p1 = para(d, "正文甲")
    c1 = d.insert_citation(p1, 0, ["smith2024"], style="numeric")
    leg = d.add_comment(p1, "旧批注", "审稿甲", "甲")
    d.add_comment_range(p1, 0, len(d.paragraph_text(p1)) if False else 3,
                        "引用范围批注", "审稿乙", "乙")
    d.reply_to_comment("c2", "范围回复", "回复者", "回")
    d.add_section_break(after_block_id=p1)
    d.update_section("section-0002", orientation="landscape",
                     header_text="页眉 {page}/{pages}", footer_text="页脚 {sectionPage}/{sectionPages}",
                     page_numbering={"mode": "restart", "start": 5, "format": "decimal"})
    h2 = para(d, "第二章 方法", "Heading2", bookmark="ch2")
    p2 = para(d, "正文乙")
    c2 = d.insert_citation(p2, 0, ["wang2023", "smith2024"], style="author-year")
    t1 = d.insert_table([["A", "B"], ["1", "2"]], caption_title="数据表")["result"]["blockId"]
    img1 = d.insert_graph(graph_binding(), caption_title="图一")["result"]["blockId"]
    p3 = para(d, "参见")
    x1 = d.insert_cross_reference(p3, 2, img1, "number")
    x2 = d.insert_cross_reference(p3, x1["end"], t1, "full")
    x3 = d.insert_cross_reference(p3, x2["end"], h2, "page")
    bib_num = d.insert_bibliography(style="numeric", title="参考文献", bib_id="bn")
    bib_ay = d.insert_bibliography(style="author-year", title="文献", bib_id="ba")
    toc = d.insert_toc(before_block_id=h1, levels=[1, 2, 3], title="目录", toc_id="toc1")
    return d, {"h1": h1, "h2": h2, "p1": p1, "p2": p2, "p3": p3, "t1": t1,
               "img1": img1, "c1": c1["citationId"], "c2": c2["citationId"],
               "x1": x1["refId"], "x2": x2["refId"], "x3": x3["refId"],
               "bib_num": bib_num["bibId"], "bib_ay": bib_ay["bibId"],
               "toc": toc["tocId"]}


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

    pre = json.loads((ROOT / "docs/workstation/evidence/EXT-F06/EXT-F06-build-01/00-pre-state.json")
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
        "tools/ext_f05/run_ext_f05_tests.py",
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
    b03_ok = (pre.get("protectedTreeFileCount") == len(protected) == 1612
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
              and (pre.get("gapCard") or {}).get("cardId") == "GAP-EXT-word-F06-macos-arm64"
              and all(pre.get("existenceBefore", {}).get(k) is False
                      for k in ("editors/document/outline.py", "tools/ext_f06", "tests/ext_f06"))
              and all((ROOT / k).exists() for k in NEW_FILES))
    check("B03_ext_f06_prestate_allowed_scope_no_guard_edits_boundary", b03_ok,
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
    wrapper = ROOT / "tests/ext_f06/run_tests.py"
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
                  and "run_ext_f06_tests.py" in wrapper_text and "ext_f06" in wrapper_text)
    readme_paths = ("editors/document/README.md", "tests/ext_f06/README.md",
                    "tools/ext_f06/README.md")
    readme_texts = {p: (ROOT / p).read_text(encoding="utf-8") if (ROOT / p).is_file() else ""
                    for p in readme_paths}
    readme_ok = (all(readme_texts[p] for p in readme_paths)
                 and "F06" in readme_texts["editors/document/README.md"]
                 and "outline.py" in readme_texts["editors/document/README.md"]
                 and "EXT-F06" in readme_texts["tests/ext_f06/README.md"]
                 and "EXT-F06" in readme_texts["tools/ext_f06/README.md"])
    b04_ok = ("outline.py" in [p.name for p in doc_files] and len(doc_files) >= 7
              and not bad_imports and not bad_tokens and wrapper_ok and readme_ok)
    check("B04_static_stdlib_only_no_forbidden_tokens_thin_wrapper_and_readmes", b04_ok,
          {"documentFiles": [p.name for p in doc_files],
           "badImports": bad_imports, "badTokens": bad_tokens,
           "wrapperImports": wrapper_imports, "wrapperOk": wrapper_ok,
           "readmeOk": readme_ok})
    EXTRAS["boundary"] = {
        "task": "EXT-F06",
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


# ---------------- M: block move / numbering ----------------
def run_move_tests(schema):
    d = fresh("f06-m01", units=30, capacity=8)
    p1 = para(d, "A块")
    p2 = para(d, "B块")
    p3 = para(d, "C块")
    mv1 = d.move_block(p3, after_block_id=p1)
    order1 = [b["id"] for b in d.blocks]
    mv2 = d.move_block(p1, before_block_id=p2)
    order2 = [b["id"] for b in d.blocks]
    mv3 = d.move_block(p3, index=2)
    order3 = [b["id"] for b in d.blocks]
    mv4 = d.move_block(p1, index=0)
    m01_ok = (mv1.get("ok") and mv1["result"]["fromIndex"] == 2
              and mv1["result"]["toIndex"] == 1 and order1 == [p1, p3, p2]
              and mv2.get("ok") and order2 == [p3, p1, p2]
              and mv3.get("ok") and order3 == [p1, p2, p3]
              and mv4.get("ok") and mv4.get("noChange") is True
              and [b["id"] for b in d.blocks] == [p1, p2, p3]
              and [d.paragraph_text(b) for b in (p1, p2, p3)] == ["A块", "B块", "C块"])
    base = copy.deepcopy(d.to_snapshot())
    base_ver = d.document_version
    base_undo = len(d.undo_stack)
    bad_cases = [
        ("M01_unknown_block", lambda: d.move_block("p_missing", index=0),
         "not_found", "block_not_found"),
        ("M01_unknown_after", lambda: d.move_block(p1, after_block_id="p_missing"),
         "not_found", "block_not_found"),
        ("M01_unknown_before", lambda: d.move_block(p1, before_block_id="p_missing"),
         "not_found", "block_not_found"),
        ("M01_after_self", lambda: d.move_block(p1, after_block_id=p1),
         "validation_failed", "invalid_block_move"),
        ("M01_before_self", lambda: d.move_block(p1, before_block_id=p1),
         "validation_failed", "invalid_block_move"),
        ("M01_both_targets", lambda: d.move_block(p3, after_block_id=p1, before_block_id=p2),
         "validation_failed", "invalid_move_target"),
        ("M01_after_and_index", lambda: d.move_block(p3, after_block_id=p1, index=0),
         "validation_failed", "invalid_move_target"),
        ("M01_no_target", lambda: d.move_block(p3),
         "validation_failed", "invalid_move_target"),
        ("M01_index_negative", lambda: d.move_block(p3, index=-1),
         "validation_failed", "invalid_block_move"),
        ("M01_index_high", lambda: d.move_block(p3, index=4),
         "validation_failed", "invalid_block_move"),
        ("M01_index_float", lambda: d.move_block(p3, index=1.5),
         "validation_failed", "invalid_block_move"),
        ("M01_index_bool", lambda: d.move_block(p3, index=True),
         "validation_failed", "invalid_block_move"),
    ]
    ok = True
    details = []
    for tag, fn, code, reason in bad_cases:
        resp = fn()
        details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            ok = False
        if (d.to_snapshot() != base or d.document_version != base_ver
                or len(d.undo_stack) != base_undo):
            ok = False
    d2 = fresh("f06-m01b", units=30, capacity=8)
    a = para(d2, "A")
    b = para(d2, "B")
    sb = d2.add_section_break(after_block_id=a)["result"]["blockId"]
    d2b = copy.deepcopy(d2.to_snapshot())
    sb_err = d2.move_block(sb, index=0)
    sb_ok = (err_check("M01_move_section_break", sb_err,
                       "validation_failed", "section_break_move_unsupported")
             and d2.to_snapshot() == d2b)
    d3 = fresh("f06-m01c", units=30, capacity=8)
    x = para(d3, "X")
    sb3 = d3.add_section_break()["result"]["blockId"]
    y = para(d3, "Y")
    d3b = copy.deepcopy(d3.to_snapshot())
    lead_err = d3.move_block(x, after_block_id=y)
    lead_ok = (err_check("M01_leading_section_break", lead_err,
                         "validation_failed", "section_break_at_start")
               and d3.to_snapshot() == d3b)
    m01_ok = m01_ok and ok and sb_ok and lead_ok
    check("M01_move_block_after_before_index_boundaries_self_break_guards", m01_ok,
          {"order1": order1, "order2": order2, "order3": order3,
           "noChange": mv4.get("noChange"), "errors": details,
           "sectionBreakMove": err_detail(sb_err),
           "leadingBreak": err_detail(lead_err)})

    d4 = fresh("f06-m02", units=20, capacity=6)
    intro = para(d4, "说明段", bookmark="intro_bm")
    d4.add_comment(intro, "旧批注", "审稿甲", "甲")
    bind = {"sourceId": "s-f06", "resultVersion": "r1", "inputDigest": "sha256:aaa",
            "value": 0.5, "method": "m", "parameters": {}, "inputRefs": [],
            "sourceLocator": "Raw!B2"}
    fld = d4.insert_field(bind, frozen=False, field_name="pValue", label="P",
                          in_paragraph_id=intro)["result"]
    img1 = d4.insert_graph(graph_binding(), caption_title="图甲", bookmark="my_fig")["result"]["blockId"]
    img2 = d4.insert_graph(graph_binding(), caption_title="图乙")["result"]["blockId"]
    tbl1 = d4.insert_table([["A", "B"], ["1", "2"]], caption_title="表甲",
                           bookmark="my_tbl")["result"]["blockId"]
    tbl2 = d4.insert_table([["A", "B"], ["3", "4"]], caption_title="表乙")["result"]["blockId"]
    before_ids = [b["id"] for b in d4.blocks]
    d4.move_block(img2, before_block_id=img1)
    b_img1 = d4._find_block(img1)[1]
    b_img2 = d4._find_block(img2)[1]
    d4.move_block(tbl1, after_block_id=tbl2)
    b_tbl1 = d4._find_block(tbl1)[1]
    b_tbl2 = d4._find_block(tbl2)[1]
    figs = {b["id"]: (b["figureNumber"], b["bookmark"], b.get("caption"))
            for b in d4.blocks if b["type"] == "image"}
    tbls = {b["id"]: (b["tableNumber"], b["bookmark"], b.get("caption"))
            for b in d4.blocks if b["type"] == "table"}
    m02_ok = (set(before_ids) == set(b["id"] for b in d4.blocks)
              and b_img2["figureNumber"] == 1 and b_img2["bookmark"] == "fig_1"
              and b_img2.get("caption") == "图 1 图乙"
              and b_img1["figureNumber"] == 2 and b_img1["bookmark"] == "my_fig"
              and b_img1.get("caption") == "图 2 图甲"
              and b_tbl2["tableNumber"] == 1 and b_tbl2["bookmark"] == "tbl_1"
              and b_tbl2.get("caption") == "表 1 表乙"
              and b_tbl1["tableNumber"] == 2 and b_tbl1["bookmark"] == "my_tbl"
              and b_tbl1.get("caption") == "表 2 表甲"
              and d4.comments[0]["targetBlockId"] == intro
              and d4.fields[fld["fieldId"]]["paragraphId"] == intro
              and "intro_bm" in d4.bookmarks()
              and len(d4.bookmarks()) == len(set(d4.bookmarks())))
    check("M02_move_tables_images_updates_captions_bookmarks_and_keeps_refs", m02_ok,
          {"figures": figs, "tables": tbls, "bookmarks": d4.bookmarks(),
           "fieldParagraph": d4.fields[fld["fieldId"]]["paragraphId"],
           "commentTarget": d4.comments[0]["targetBlockId"]})

    d5 = fresh("f06-m03", units=12, capacity=4)
    pa = para(d5, "第一节块内容")
    sb5 = d5.add_section_break()["result"]["blockId"]
    d5.update_section("section-0002", orientation="landscape")
    pb = para(d5, "第二节块内容")
    plan0 = d5.page_plan()
    secs0 = [(s["sectionId"], s["blockIds"]) for s in plan0["sections"]]
    mv5 = d5.move_block(pb, before_block_id=sb5)
    plan1 = d5.page_plan()
    secs1 = [(s["sectionId"], s["blockIds"]) for s in plan1["sections"]]
    orientations1 = [p["orientation"] for p in plan1["pages"]]
    undo5 = d5.undo()
    plan2 = d5.page_plan()
    redo5 = d5.redo()
    secs3 = [(s["sectionId"], s["blockIds"]) for s in d5.page_plan()["sections"]]
    m03_ok = (mv5.get("ok") and secs0 == [("section-0001", [pa]), ("section-0002", [pb])]
              and secs1 == [("section-0001", [pa, pb]), ("section-0002", [])]
              and orientations1 == ["portrait", "landscape"]
              and plan1["pageCount"] == plan0["pageCount"] == 2
              and undo5.get("ok") and secs0 == [(s["sectionId"], s["blockIds"])
                                                for s in plan2["sections"]]
              and redo5.get("ok") and secs3 == secs1)
    check("M03_move_across_section_boundary_updates_block_ownership_and_page_plan", m03_ok,
          {"before": secs0, "after": secs1, "pageOrientations": orientations1,
           "pageCount": plan1["pageCount"], "undoRedo": [bool(undo5.get("ok")),
                                                         bool(redo5.get("ok"))]})
    EXTRAS["blockMoveNumbering"] = {
        "M01": {"order1": order1, "order2": order2, "order3": order3,
                "noChange": mv4.get("noChange"), "errors": details,
                "leadingBreakError": err_detail(lead_err)},
        "M02": {"figures": {k: {"number": v[0], "bookmark": v[1], "caption": v[2]}
                            for k, v in figs.items()},
                "tables": {k: {"number": v[0], "bookmark": v[1], "caption": v[2]}
                           for k, v in tbls.items()},
                "bookmarks": d4.bookmarks(),
                "commentTargetStable": d4.comments[0]["targetBlockId"] == intro,
                "fieldParagraphStable": d4.fields[fld["fieldId"]]["paragraphId"] == intro},
        "M03": {"before": secs0, "after": secs1,
                "orientations": orientations1, "pageCount": plan1["pageCount"]},
    }


# ---------------- C: citations / bibliography ----------------
def run_citation_tests(schema):
    d = fresh("f06-c01")
    items = make_items()
    res = d.set_citation_items(items)
    listed = d.list_citation_items()
    snap = d.to_snapshot()
    c01_base_ok = (res.get("ok") and res.get("count") == 5
                   and [it["key"] for it in listed["items"]]
                   == ["smith2024", "wang2023", "zhao2022", "smith2020", "unused"]
                   and listed["items"][0] == {
                       "key": "smith2024", "authors": ["Smith, J."], "year": 2024,
                       "title": "Alpha Study", "journal": "Nature"}
                   and listed["items"][1]["journal"] == "Science"
                   and set(snap) == LEGACY_SNAPSHOT_KEYS | {"documentRefs"}
                   and snap["documentRefs"]["schema"] == REFS_SCHEMA
                   and set(snap["documentRefs"]) == {"schema", "items", "citations",
                                                      "crossRefs", "tocs",
                                                      "bibliographies"})
    # replace/modify/remove unused
    mod = copy.deepcopy(items)
    for it in mod:
        if it["key"] == "smith2024":
            it["title"] = "Alpha Revised"
            it["year"] = 2025
    mod = [it for it in mod if it["key"] != "unused"]
    mod.append({"id": "new2021", "authors": ["New, A."], "year": 2021,
                "title": "新条目", "container": "中文期刊"})
    res2 = d.set_citation_items(mod)
    items2 = d.list_citation_items()["items"]
    mod_ok = (res2.get("ok") and len(items2) == 5
              and any(it["key"] == "smith2024" and it["year"] == 2025
                      and it["title"] == "Alpha Revised" for it in items2)
              and any(it["key"] == "new2021" and it["journal"] == "中文期刊"
                      for it in items2)
              and all(it["key"] != "unused" for it in items2))
    base = copy.deepcopy(d.to_snapshot())
    base_ver = d.document_version
    base_undo = len(d.undo_stack)
    bad_items = [
        ("C01_not_list", "x", "validation_failed", "invalid_citation_item"),
        ("C01_item_not_object", ["x"], "validation_failed", "invalid_citation_item"),
        ("C01_unknown_field", [{"key": "k1", "authors": ["A"], "year": 2020,
                                "title": "T", "extra": 1}],
         "validation_failed", "invalid_citation_item"),
        ("C01_duplicate_key", [
            {"key": "k1", "authors": ["A"], "year": 2020, "title": "T"},
            {"key": "k1", "authors": ["B"], "year": 2021, "title": "U"}],
         "validation_failed", "duplicate_citation_key"),
        ("C01_empty_key", [{"key": "", "authors": ["A"], "year": 2020, "title": "T"}],
         "validation_failed", "invalid_citation_key"),
        ("C01_whitespace_key", [{"key": "a b", "authors": ["A"], "year": 2020, "title": "T"}],
         "validation_failed", "invalid_citation_key"),
        ("C01_long_key", [{"key": "k" * 65, "authors": ["A"], "year": 2020, "title": "T"}],
         "validation_failed", "citation_key_too_long"),
        ("C01_authors_not_list", [{"key": "k1", "authors": "A", "year": 2020, "title": "T"}],
         "validation_failed", "invalid_citation_item"),
        ("C01_authors_empty", [{"key": "k1", "authors": [], "year": 2020, "title": "T"}],
         "validation_failed", "invalid_citation_item"),
        ("C01_author_not_string", [{"key": "k1", "authors": [123], "year": 2020, "title": "T"}],
         "validation_failed", "invalid_citation_item"),
        ("C01_author_empty", [{"key": "k1", "authors": ["  "], "year": 2020, "title": "T"}],
         "validation_failed", "invalid_citation_item"),
        ("C01_author_long", [{"key": "k1", "authors": ["a" * 81], "year": 2020, "title": "T"}],
         "validation_failed", "author_too_long"),
        ("C01_year_bool", [{"key": "k1", "authors": ["A"], "year": True, "title": "T"}],
         "validation_failed", "invalid_citation_item"),
        ("C01_year_float", [{"key": "k1", "authors": ["A"], "year": 2024.0, "title": "T"}],
         "validation_failed", "invalid_citation_item"),
        ("C01_year_string", [{"key": "k1", "authors": ["A"], "year": "2024", "title": "T"}],
         "validation_failed", "invalid_citation_item"),
        ("C01_year_zero", [{"key": "k1", "authors": ["A"], "year": 0, "title": "T"}],
         "validation_failed", "invalid_citation_item"),
        ("C01_year_high", [{"key": "k1", "authors": ["A"], "year": 10000, "title": "T"}],
         "validation_failed", "invalid_citation_item"),
        ("C01_title_empty", [{"key": "k1", "authors": ["A"], "year": 2020, "title": ""}],
         "validation_failed", "invalid_citation_item"),
        ("C01_title_long", [{"key": "k1", "authors": ["A"], "year": 2020, "title": "t" * 301}],
         "validation_failed", "citation_title_too_long"),
        ("C01_journal_bad", [{"key": "k1", "authors": ["A"], "year": 2020, "title": "T",
                              "journal": 123}], "validation_failed", "invalid_citation_item"),
        ("C01_journal_long", [{"key": "k1", "authors": ["A"], "year": 2020, "title": "T",
                               "journal": "j" * 201}], "validation_failed", "journal_too_long"),
        ("C01_key_id_conflict", [{"key": "k1", "id": "k2", "authors": ["A"],
                                  "year": 2020, "title": "T"}],
         "validation_failed", "invalid_citation_item"),
        ("C01_journal_container_conflict", [{"key": "k1", "authors": ["A"], "year": 2020,
                                             "title": "T", "journal": "J1", "container": "J2"}],
         "validation_failed", "invalid_citation_item"),
    ]
    ok = True
    details = []
    for tag, bad, code, reason in bad_items:
        resp = d.set_citation_items(bad)
        details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            ok = False
        if (d.to_snapshot() != base or d.document_version != base_ver
                or len(d.undo_stack) != base_undo):
            ok = False
    c01_ok = c01_base_ok and mod_ok and ok
    check("C01_citation_items_register_modify_alias_unicode_and_invalid_errors_atomic", c01_ok,
          {"count": listed["count"], "itemSample": listed["items"][:2],
           "modified": items2, "errors": details,
           "atomic": d.to_snapshot() == base})
    EXTRAS["citationsBibliography"] = {"C01": {
        "keys": [it["key"] for it in items2], "errors": details,
        "snapshotSchema": snap["documentRefs"]["schema"]}}

    d2 = fresh("f06-c02")
    pq1 = para(d2, "abcdef")
    pq2 = para(d2, "ghijkl")
    pq3 = para(d2, "mnopqr")
    d2.set_citation_items(make_items())
    c1 = d2.insert_citation(pq1, 2, ["smith2024"])
    c2 = d2.insert_citation(pq2, 1, ["wang2023", "smith2024"])
    c3 = d2.insert_citation(pq3, 2, ["zhao2022", "wang2023"])
    c4 = d2.insert_citation(pq3, c3["end"], ["smith2024"])
    txts_before_delete = (d2.paragraph_text(pq1), d2.paragraph_text(pq2),
                          d2.paragraph_text(pq3))
    bib = d2.insert_bibliography(style="numeric", title="参考文献", bib_id="bib-num")
    b_entries = bib["entries"]
    b_text = bib["displayText"]
    cits = d2.list_citations()["citations"]
    c02_ok = (c1.get("ok") and c1.get("citationId") == "cit1"
              and c1.get("displayText") == "[1]" and c1.get("start") == 2
              and c1.get("end") == 5 and txts_before_delete[0] == "ab[1]cdef"
              and c2.get("displayText") == "[1,2]" and txts_before_delete[1] == "g[1,2]hijkl"
              and c3.get("displayText") == "[2,3]" and txts_before_delete[2] == "mn[2,3][1]opqr"
              and c4.get("displayText") == "[1]"
              and [c["displayText"] for c in cits] == ["[1]", "[1,2]", "[2,3]", "[1]"]
              and len(b_entries) == 3
              and [e["key"] for e in b_entries] == ["smith2024", "wang2023", "zhao2022"]
              and [e["number"] for e in b_entries] == [1, 2, 3]
              and b_entries[0]["text"] == "[1] Smith, J. (2024). Alpha Study. Nature."
              and b_entries[1]["text"] == "[2] Wang, L.; Li, M. (2023). Beta Study. Science."
              and b_entries[2]["text"] == "[3] Zhao, Q.; Sun, R.; Mu, S. (2022). Gamma Study. Cell."
              and b_text.startswith("参考文献\n[1] Smith, J.")
              and d2.paragraph_text(bib["blockId"]) == b_text
              and all(e["key"] != "unused" for e in b_entries))
    delc = d2.delete_citation("cit2")
    cits2 = d2.list_citations()["citations"]
    bib2 = d2.get_bibliography("bib-num")["bibliography"]
    c02b_ok = (delc.get("ok") and d2.paragraph_text(pq2) == "ghijkl"
               and [c["citationId"] for c in cits2] == ["cit1", "cit3", "cit4"]
               and [c["displayText"] for c in cits2] == ["[1]", "[2,3]", "[1]"]
               and [e["key"] for e in bib2["entries"]] == ["smith2024", "zhao2022", "wang2023"]
               and [e["number"] for e in bib2["entries"]] == [1, 2, 3]
               and d2.paragraph_text(bib["blockId"]) == bib2["displayText"]
               and d2.get_citation("cit2")["ok"] is False)
    base2 = copy.deepcopy(d2.to_snapshot())
    ver2 = d2.document_version
    in_use = d2.set_citation_items([it for it in make_items() if it["key"] != "smith2024"])
    in_use_ok = (err_check("C02_remove_cited_key", in_use, "validation_failed",
                           "citation_key_in_use")
                 and d2.to_snapshot() == base2 and d2.document_version == ver2)
    # remove uncited unused item allowed
    allowed_remove = d2.set_citation_items([it for it in make_items() if it["key"] != "unused"])
    c02c_ok = allowed_remove.get("ok") and len(allowed_remove.get("items", [])) == 4
    c02_ok = c02_ok and c02b_ok and in_use_ok and c02c_ok
    check("C02_numeric_citations_first_appearance_repeated_keys_delete_bibliography_sync", c02_ok,
          {"beforeDelete": txts_before_delete, "citations": cits,
           "bibEntries": b_entries,
           "afterDelete": {"texts": [d2.paragraph_text(pq1), d2.paragraph_text(pq2),
                                     d2.paragraph_text(pq3)],
                           "citations": cits2, "bibKeys": [e["key"] for e in bib2["entries"]]},
           "removeCitedKey": err_detail(in_use)})
    EXTRAS["citationsBibliography"]["C02"] = {
        "beforeDelete": txts_before_delete, "citations": cits, "bibEntries": b_entries,
        "afterDelete": {"texts": [d2.paragraph_text(pq1), d2.paragraph_text(pq2),
                                  d2.paragraph_text(pq3)],
                        "citations": cits2, "bibEntries": bib2["entries"]},
        "removeCitedKeyError": err_detail(in_use)}

    d3 = fresh("f06-c03")
    q1 = para(d3, "x")
    q2 = para(d3, "y")
    q3 = para(d3, "z")
    items3 = make_items()
    d3.set_citation_items(items3)
    a1 = d3.insert_citation(q1, 0, ["smith2024"], style="author-year")
    a2 = d3.insert_citation(q1, a1["end"], ["wang2023", "smith2024"], style="author-year")
    a3 = d3.insert_citation(q2, 0, ["zhao2022", "smith2020"], style="author-year")
    a4 = d3.insert_citation(q2, a3["end"], ["smith2024"], style="numeric")
    a5 = d3.insert_citation(q3, 0, ["smith2024", "smith2020"], style="author-year")
    bnum = d3.insert_bibliography(style="numeric", title="References", bib_id="bn")
    bay = d3.insert_bibliography(style="author-year", title="文献", bib_id="ba")
    c03_ok = (a1.get("displayText") == "(Smith, 2024)"
              and a2.get("displayText") == "(Wang & Li, 2023; Smith, 2024)"
              and a3.get("displayText") == "(Zhao et al., 2022; Smith, 2020)"
              and a4.get("displayText") == "[1]"
              and a5.get("displayText") == "(Smith, 2024; Smith, 2020)"
              and d3.paragraph_text(q1) == "(Smith, 2024)(Wang & Li, 2023; Smith, 2024)x"
              and d3.paragraph_text(q2) == "(Zhao et al., 2022; Smith, 2020)[1]y"
              and d3.paragraph_text(q3) == "(Smith, 2024; Smith, 2020)z"
              and [e["key"] for e in bnum["entries"]]
              == ["smith2024", "wang2023", "zhao2022", "smith2020"]
              and [e["number"] for e in bnum["entries"]] == [1, 2, 3, 4]
              and [e["key"] for e in bay["entries"]]
              == ["smith2020", "smith2024", "wang2023", "zhao2022"]
              and all(e["number"] is None for e in bay["entries"])
              and bay["entries"][0]["text"] == "Smith, J. (2020). Old Study. Nature."
              and bay["entries"][1]["text"] == "Smith, J. (2024). Alpha Study. Nature."
              and bay["entries"][2]["text"] == "Wang, L.; Li, M. (2023). Beta Study. Science."
              and bay["entries"][3]["text"]
              == "Zhao, Q.; Sun, R.; Mu, S. (2022). Gamma Study. Cell."
              and d3.paragraph_text(bay["blockId"]) == bay["displayText"]
              and d3.paragraph_text(bnum["blockId"]) == bnum["displayText"])
    mod_items = copy.deepcopy(items3)
    for it in mod_items:
        if it["key"] == "smith2024":
            it["year"] = 2025
            it["title"] = "Alpha Revised"
    upd = d3.set_citation_items(mod_items)
    c03b_ok = (upd.get("ok")
               and d3.get_citation("cit1")["citation"]["displayText"] == "(Smith, 2025)"
               and d3.paragraph_text(q1).startswith("(Smith, 2025)")
               and any(e["key"] == "smith2024" and e["year"] == 2025
                       and "Alpha Revised" in e["text"]
                       for e in d3.get_bibliography("bn")["bibliography"]["entries"])
               and any(e["key"] == "smith2024" and e["year"] == 2025
                       and e["number"] is None
                       for e in d3.get_bibliography("ba")["bibliography"]["entries"]))
    style_bad = d3.set_citation_style("cit1", "apa")
    style_ok = (err_check("C03_bad_style", style_bad, "validation_failed",
                          "invalid_citation_style")
                and d3.get_citation("cit1")["citation"]["displayText"] == "(Smith, 2025)")
    c03_ok = c03_ok and c03b_ok and style_ok
    check("C03_author_year_rules_bibliography_styles_modify_items_and_errors", c03_ok,
          {"authorYearDisplays": [a1["displayText"], a2["displayText"],
                                  a3["displayText"], a4["displayText"],
                                  a5["displayText"]],
           "bibNumericKeys": [e["key"] for e in bnum["entries"]],
           "bibAuthorYearKeys": [e["key"] for e in bay["entries"]],
           "afterModify": {"cit1": d3.get_citation("cit1")["citation"]["displayText"],
                           "bibNumeric": d3.get_bibliography("bn")["bibliography"]["entries"]},
           "badStyle": err_detail(style_bad)})
    EXTRAS["citationsBibliography"]["C03"] = {
        "displays": [a1["displayText"], a2["displayText"], a3["displayText"],
                     a4["displayText"], a5["displayText"]],
        "bibNumeric": bnum["entries"], "bibAuthorYear": bay["entries"],
        "afterModifyCit1": d3.get_citation("cit1")["citation"],
        "badStyle": err_detail(style_bad)}

    d4 = fresh("f06-c04")
    r1 = para(d4, "abc")
    d4.set_citation_items(make_items())
    c1b = d4.insert_citation(r1, 0, ["smith2024"])
    bib1 = d4.insert_bibliography(style="numeric", title="参考文献", bib_id="bib1")
    bib2 = d4.insert_bibliography(style="author-year", title="文献", bib_id="bib2")
    d4.insert_table([["A", "B"], ["1", "2"]], caption_title="表")
    tbl = [b["id"] for b in d4.blocks if b["type"] == "table"][0]
    bind = {"sourceId": "s-f06-c04", "resultVersion": "r1", "inputDigest": "sha256:aaa",
            "value": 0.5, "method": "m", "parameters": {}, "inputRefs": [],
            "sourceLocator": "Raw!B2"}
    fld = d4.insert_field(bind, frozen=False, field_name="pValue", label="P")["result"]
    base4 = copy.deepcopy(d4.to_snapshot())
    ver4 = d4.document_version
    undo4 = len(d4.undo_stack)
    bad_cases = [
        ("C04_unknown_key", lambda: d4.insert_citation(r1, len(d4.paragraph_text(r1)), ["nope"]),
         "not_found", "citation_key_not_found"),
        ("C04_keys_not_list", lambda: d4.insert_citation(r1, 0, "smith2024"),
         "validation_failed", "invalid_citation_keys"),
        ("C04_keys_empty", lambda: d4.insert_citation(r1, 0, []),
         "validation_failed", "invalid_citation_keys"),
        ("C04_keys_non_string", lambda: d4.insert_citation(r1, 0, [123]),
         "validation_failed", "invalid_citation_key"),
        ("C04_keys_duplicate", lambda: d4.insert_citation(r1, 0, ["smith2024", "smith2024"]),
         "validation_failed", "duplicate_citation_key"),
        ("C04_bad_style", lambda: d4.insert_citation(r1, 0, ["smith2024"], style="apa"),
         "validation_failed", "invalid_citation_style"),
        ("C04_offset_negative", lambda: d4.insert_citation(r1, -1, ["smith2024"]),
         "validation_failed", "invalid_reference_offset"),
        ("C04_offset_bool", lambda: d4.insert_citation(r1, True, ["smith2024"]),
         "validation_failed", "invalid_reference_offset"),
        ("C04_offset_float", lambda: d4.insert_citation(r1, 0.5, ["smith2024"]),
         "validation_failed", "invalid_reference_offset"),
        ("C04_offset_high", lambda: d4.insert_citation(r1, 99, ["smith2024"]),
         "validation_failed", "invalid_reference_offset"),
        ("C04_block_unknown", lambda: d4.insert_citation("p_missing", 0, ["smith2024"]),
         "not_found", "block_not_found"),
        ("C04_block_non_paragraph", lambda: d4.insert_citation(tbl, 0, ["smith2024"]),
         "validation_failed", "invalid_reference_anchor"),
        ("C04_field_paragraph", lambda: d4.insert_citation(fld["paragraphId"], 0, ["smith2024"]),
         "validation_failed", "field_paragraph_not_editable"),
        ("C04_offset_inside_anchor", lambda: d4.insert_citation(r1, 1, ["smith2024"]),
         "validation_failed", "reference_anchor_conflict"),
        ("C04_duplicate_citation_id", lambda: d4.insert_citation(
            r1, len(d4.paragraph_text(r1)), ["smith2024"], citation_id="cit1"),
         "validation_failed", "duplicate_citation_id"),
        ("C04_empty_citation_id", lambda: d4.insert_citation(
            r1, len(d4.paragraph_text(r1)), ["smith2024"], citation_id=""),
         "validation_failed", "invalid_citation_id"),
        ("C04_bad_bib_style", lambda: d4.insert_bibliography(style="apa"),
         "validation_failed", "invalid_citation_style"),
        ("C04_bad_bib_title", lambda: d4.insert_bibliography(title=123),
         "validation_failed", "invalid_title"),
        ("C04_long_bib_title", lambda: d4.insert_bibliography(title="x" * 201),
         "validation_failed", "invalid_title"),
        ("C04_empty_bib_id", lambda: d4.insert_bibliography(bib_id=""),
         "validation_failed", "invalid_bibliography_id"),
        ("C04_dup_bib_id", lambda: d4.insert_bibliography(bib_id="bib1"),
         "validation_failed", "duplicate_bibliography_id"),
        ("C04_bib_unknown_pos", lambda: d4.insert_bibliography(after_block_id="p_missing"),
         "not_found", "block_not_found"),
        ("C04_bib_both_pos", lambda: d4.insert_bibliography(after_block_id=r1,
                                                            before_block_id=r1),
         "validation_failed", "invalid_block_move"),
        ("C04_managed_block", lambda: d4.insert_citation(
            bib1["blockId"], 0, ["smith2024"]),
         "validation_failed", "reference_managed_block"),
        ("C04_delete_unknown_cit", lambda: d4.delete_citation("cit999"),
         "not_found", "citation_not_found"),
        ("C04_get_unknown_cit", lambda: d4.get_citation("cit999"),
         "not_found", "citation_not_found"),
        ("C04_get_unknown_bib", lambda: d4.get_bibliography("bib999"),
         "not_found", "bibliography_not_found"),
    ]
    ok = True
    details = []
    for tag, fn, code, reason in bad_cases:
        resp = fn()
        details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            ok = False
        if (d4.to_snapshot() != base4 or d4.document_version != ver4
                or len(d4.undo_stack) != undo4):
            ok = False
    shift = d4.insert_text_at(r1, 0, "X")
    cit_after = d4.get_citation("cit1")["citation"]
    conflict = d4.insert_text_at(r1, cit_after["start"] + 1, "Y")
    split = d4.split_paragraph(r1, cit_after["start"])
    edit_ok = (shift.get("ok") and cit_after["start"] == 1 and cit_after["end"] == 4
               and d4.paragraph_text(r1) == "X[1]abc"
               and err_check("C04_edit_inside_anchor", conflict, "validation_failed",
                             "reference_anchor_conflict")
               and err_check("C04_split_anchor_conflict", split, "validation_failed",
                             "reference_anchor_conflict"))
    c04_ok = ok and edit_ok and len([b for b in d4.blocks
                                     if b.get("type") == "paragraph"]) >= 3
    check("C04_citation_bibliography_errors_multiple_bibs_text_edit_conflict_atomic", c04_ok,
          {"errors": details, "multipleBibs": [bib1["bibId"], bib2["bibId"]],
           "afterInsertBeforeAnchor": {"text": d4.paragraph_text(r1),
                                       "citation": cit_after},
           "conflicts": [err_detail(conflict), err_detail(split)]})
    EXTRAS["citationsBibliography"]["C04"] = {
        "errors": details, "afterInsertBeforeAnchor": {"text": d4.paragraph_text(r1),
                                                       "citation": cit_after},
        "conflicts": [err_detail(conflict), err_detail(split)]}


# ---------------- X: cross references ----------------
def run_crossref_tests(schema):
    d, ids = make_xref_doc("f06-x01")
    xrefs = d.list_cross_references()["crossRefs"]
    pref_text = d.paragraph_text(ids["pref"])
    expected_displays = [
        "表 1", "表 2 自定义表", "数据表", "第 1 章", "第 1 章 第一章 标题",
        "第 1.1 节", "图 1", "图 2 显式图",
    ]
    pm = page_map(d)
    expected_displays.append(str(pm[ids["h1"]]))
    x01_ok = (len(xrefs) == 9
              and [r["displayText"] for r in xrefs[:8]] == expected_displays[:8]
              and xrefs[8]["displayText"] == expected_displays[8]
              and all(r["broken"] is False for r in xrefs)
              and all(r["blockId"] == ids["pref"] for r in xrefs)
              and all(pref_text[r["start"]:r["end"]] == r["displayText"] for r in xrefs)
              and [r["start"] for r in xrefs] == sorted(r["start"] for r in xrefs)
              and all(xrefs[i]["end"] <= xrefs[i + 1]["start"] for i in range(len(xrefs) - 1))
              and xrefs[0]["kind"] == "number" and xrefs[1]["kind"] == "full"
              and xrefs[2]["kind"] == "text" and xrefs[8]["kind"] == "page"
              and d.get_cross_reference("xref1")["crossReference"] == xrefs[0]
              and json_clean(d.list_cross_references()))
    check("X01_crossref_figure_table_heading_text_full_page_and_queries", x01_ok,
          {"prefText": pref_text,
           "displays": [r["displayText"] for r in xrefs],
           "refs": [{"refId": r["refId"], "targetBlockId": r["targetBlockId"],
                     "kind": r["kind"], "start": r["start"], "end": r["end"]}
                    for r in xrefs]})

    d2, ids2 = make_xref_doc("f06-x02")
    d2.move_block(ids2["img2"], before_block_id=ids2["img1"])
    img1b = d2._find_block(ids2["img1"])[1]
    img2b = d2._find_block(ids2["img2"])[1]
    xr_after_img = {r["refId"]: r["displayText"]
                    for r in d2.list_cross_references()["crossRefs"]}
    d2.move_block(ids2["t2"], before_block_id=ids2["t1"])
    tbl1b = d2._find_block(ids2["t1"])[1]
    tbl2b = d2._find_block(ids2["t2"])[1]
    xr_after_tbl = {r["refId"]: r["displayText"]
                    for r in d2.list_cross_references()["crossRefs"]}
    d2.move_block(ids2["h2"], before_block_id=ids2["h1"])
    xr_after_h = {r["refId"]: r["displayText"]
                  for r in d2.list_cross_references()["crossRefs"]}
    pref_text2 = d2.paragraph_text(ids2["pref"])
    x02_ok = (img2b["figureNumber"] == 1 and img2b["bookmark"] == "my_fig"
              and img2b["caption"] == "图 1 显式图"
              and img1b["figureNumber"] == 2 and img1b["bookmark"] == "fig_2"
              and img1b["caption"] == "图 2 第一图"
              and xr_after_img["xref7"] == "图 2"
              and xr_after_img["xref8"] == "图 1 显式图"
              and tbl2b["tableNumber"] == 1 and tbl2b["bookmark"] == "custom_tbl"
              and tbl2b["caption"] == "表 1 自定义表"
              and tbl1b["tableNumber"] == 2 and tbl1b["bookmark"] == "tbl_2"
              and tbl1b["caption"] == "表 2 数据表"
              and xr_after_tbl["xref1"] == "表 2"
              and xr_after_tbl["xref2"] == "表 1 自定义表"
              and xr_after_tbl["xref3"] == "数据表"
              and xr_after_h["xref4"] == "第 2 章"
              and xr_after_h["xref5"] == "第 2 章 第一章 标题"
              and xr_after_h["xref6"] == "第 1.1 节"
              and all(r["displayText"] == pref_text2[r["start"]:r["end"]]
                      for r in d2.list_cross_references()["crossRefs"])
              and DocumentSession.from_snapshot(
                  json.loads(json.dumps(d2.to_snapshot()))).to_snapshot()
              == d2.to_snapshot())
    check("X02_move_images_tables_headings_updates_crossrefs_and_snapshot_valid", x02_ok,
          {"afterImgMove": {"xref7": xr_after_img["xref7"],
                            "xref8": xr_after_img["xref8"],
                            "img1": [img1b["figureNumber"], img1b["bookmark"], img1b["caption"]],
                            "img2": [img2b["figureNumber"], img2b["bookmark"], img2b["caption"]]},
           "afterTableMove": {"xref1": xr_after_tbl["xref1"],
                              "xref2": xr_after_tbl["xref2"],
                              "tbl1": [tbl1b["tableNumber"], tbl1b["bookmark"]],
                              "tbl2": [tbl2b["tableNumber"], tbl2b["bookmark"]]},
           "afterHeadingMove": {"xref4": xr_after_h["xref4"],
                                "xref5": xr_after_h["xref5"],
                                "xref6": xr_after_h["xref6"]}})

    d3 = DocumentSession("f06-x03", page_units=12, page_capacity=4)
    h1 = para(d3, "第一章 标题", "Heading1", bookmark="ch1")
    para(d3, "填充内容需要换行")
    para(d3, "更多填充内容")
    d3.add_section_break()
    d3.update_section("section-0002", orientation="landscape",
                      header_text="节页眉 {page}", footer_text="节页脚",
                      page_numbering={"mode": "restart", "start": 5, "format": "decimal"})
    h2 = para(d3, "第二章 标题", "Heading1", bookmark="ch2")
    pref = para(d3, "页码:")
    off = len(d3.paragraph_text(pref))
    p2 = d3.insert_cross_reference(pref, off, "ch2", "page")
    p1 = d3.insert_cross_reference(pref, p2["end"], h1, "page")
    n2 = d3.insert_cross_reference(pref, p1["end"], "ch2", "number")
    pm3 = page_map(d3)
    expected_p2 = str(pm3[h2])
    expected_p1 = str(pm3[h1])
    page_ok1 = (d3.get_cross_reference(p2["refId"])["crossReference"]["displayText"] == expected_p2
                and str(5) == expected_p2
                and d3.get_cross_reference(p1["refId"])["crossReference"]["displayText"] == expected_p1
                and d3.get_cross_reference(n2["refId"])["crossReference"]["displayText"] == "第 2 章")
    d3.update_section("section-0002", page_numbering={"mode": "restart", "start": 9,
                                                      "format": "decimal"})
    pm3b = page_map(d3)
    expected_p2b = str(pm3b[h2])
    page_ok2 = expected_p2b == "9" \
        and d3.get_cross_reference(p2["refId"])["crossReference"]["displayText"] == "9" \
        and "9" in d3.paragraph_text(pref)
    snap_before_del = copy.deepcopy(d3.to_snapshot())
    del_h2 = d3.delete_block(h2)
    xr_del = {r["refId"]: r for r in d3.list_cross_references()["crossRefs"]}
    broken_ok = (del_h2.get("ok")
                 and xr_del[p2["refId"]]["broken"] is True
                 and xr_del[p2["refId"]]["displayText"] == "[失效交叉引用: ch2]"
                 and xr_del[n2["refId"]]["broken"] is True
                 and d3.paragraph_text(pref).count("[失效交叉引用: ch2]") == 2
                 and xr_del[p1["refId"]]["broken"] is False
                 and d3.to_snapshot()["documentRefs"] is not None)
    undo_del = d3.undo()
    restored = {r["refId"]: r for r in d3.list_cross_references()["crossRefs"]}
    undo_ok = (undo_del.get("ok") and snap_body(d3.to_snapshot()) == snap_body(snap_before_del)
               and restored[p2["refId"]]["broken"] is False
               and restored[p2["refId"]]["displayText"] == "9")
    redo_del = d3.redo()
    redo_ok = (redo_del.get("ok")
               and {r["refId"]: r for r in d3.list_cross_references()["crossRefs"]}[p2["refId"]]["broken"] is True)
    # style-change broken and recovery on h1
    d3.undo()  # restore h2
    h1ref = d3.insert_cross_reference(pref, len(d3.paragraph_text(pref)), "ch1", "number")
    d3.set_paragraph_style(h1, "Normal")
    style_broken = d3.get_cross_reference(h1ref["refId"])["crossReference"]
    d3.set_paragraph_style(h1, "Heading1")
    style_restored = d3.get_cross_reference(h1ref["refId"])["crossReference"]
    style_ok = (style_broken["broken"] is True
                and style_broken["displayText"] == "[失效交叉引用: ch1]"
                and style_restored["broken"] is False
                and style_restored["displayText"] == "第 1 章"
                and DocumentSession.from_snapshot(
                    json.loads(json.dumps(d3.to_snapshot()))).to_snapshot()
                == d3.to_snapshot())
    x03_ok = page_ok1 and page_ok2 and broken_ok and undo_ok and redo_ok and style_ok
    check("X03_crossref_pages_f04_sections_target_delete_broken_undo_and_style_change", x03_ok,
          {"pageBefore": {"h1": expected_p1, "h2": expected_p2},
           "pageAfterRestart9": expected_p2b,
           "broken": {"p2": xr_del[p2["refId"]], "p1": xr_del[p1["refId"]]},
           "styleBroken": style_broken, "styleRestored": style_restored,
           "undoRedo": [bool(undo_ok), bool(redo_ok)]})

    d4 = fresh("f06-x04")
    p1t = para(d4, "abc")
    h = para(d4, "标题", "Heading1", bookmark="head")
    d4.insert_table([["A", "B"], ["1", "2"]], caption_title="表")
    tbl = [b["id"] for b in d4.blocks if b["type"] == "table"][0]
    bind = {"sourceId": "s-f06-x04", "resultVersion": "r1", "inputDigest": "sha256:aaa",
            "value": 0.5, "method": "m", "parameters": {}, "inputRefs": [],
            "sourceLocator": "Raw!B2"}
    fld = d4.insert_field(bind, frozen=False, field_name="pValue", label="P")["result"]
    x1 = d4.insert_cross_reference(p1t, 0, h, "number")
    x2 = d4.insert_cross_reference(p1t, x1["end"], h, "full")
    base4 = copy.deepcopy(d4.to_snapshot())
    ver4 = d4.document_version
    undo4 = len(d4.undo_stack)
    bad_cases = [
        ("X04_unknown_target", lambda: d4.insert_cross_reference(
            p1t, len(d4.paragraph_text(p1t)), "nope"), "not_found",
         "reference_target_not_found"),
        ("X04_normal_paragraph_target", lambda: d4.insert_cross_reference(
            p1t, len(d4.paragraph_text(p1t)), p1t), "validation_failed",
         "invalid_cross_reference_target"),
        ("X04_empty_target", lambda: d4.insert_cross_reference(
            p1t, len(d4.paragraph_text(p1t)), ""), "validation_failed",
         "invalid_cross_reference_target"),
        ("X04_non_string_target", lambda: d4.insert_cross_reference(
            p1t, len(d4.paragraph_text(p1t)), 123), "validation_failed",
         "invalid_cross_reference_target"),
        ("X04_self_target", lambda: d4.insert_cross_reference(
            h, 0, h, "number"), "validation_failed", "cross_reference_self"),
        ("X04_bad_kind", lambda: d4.insert_cross_reference(
            p1t, len(d4.paragraph_text(p1t)), h, "bogus"), "validation_failed",
         "invalid_cross_reference_kind"),
        ("X04_offset_negative", lambda: d4.insert_cross_reference(p1t, -1, h),
         "validation_failed", "invalid_reference_offset"),
        ("X04_offset_bool", lambda: d4.insert_cross_reference(p1t, True, h),
         "validation_failed", "invalid_reference_offset"),
        ("X04_offset_float", lambda: d4.insert_cross_reference(p1t, 1.5, h),
         "validation_failed", "invalid_reference_offset"),
        ("X04_offset_high", lambda: d4.insert_cross_reference(p1t, 99, h),
         "validation_failed", "invalid_reference_offset"),
        ("X04_anchor_unknown", lambda: d4.insert_cross_reference("p_missing", 0, h),
         "not_found", "block_not_found"),
        ("X04_anchor_non_paragraph", lambda: d4.insert_cross_reference(tbl, 0, h),
         "validation_failed", "invalid_reference_anchor"),
        ("X04_anchor_field", lambda: d4.insert_cross_reference(fld["paragraphId"], 0, h),
         "validation_failed", "field_paragraph_not_editable"),
        ("X04_offset_inside_anchor", lambda: d4.insert_cross_reference(p1t, 1, h),
         "validation_failed", "reference_anchor_conflict"),
        ("X04_dup_ref_id", lambda: d4.insert_cross_reference(
            p1t, len(d4.paragraph_text(p1t)), h, "number", reference_id="xref1"),
         "validation_failed", "duplicate_reference_id"),
        ("X04_empty_ref_id", lambda: d4.insert_cross_reference(
            p1t, len(d4.paragraph_text(p1t)), h, "number", reference_id=""),
         "validation_failed", "invalid_reference_id"),
        ("X04_delete_unknown", lambda: d4.delete_cross_reference("xref999"),
         "not_found", "reference_not_found"),
        ("X04_get_unknown", lambda: d4.get_cross_reference("xref999"),
         "not_found", "reference_not_found"),
        ("X04_split_anchor_conflict", lambda: d4.split_paragraph(p1t, 0),
         "validation_failed", "reference_anchor_conflict"),
        ("X04_text_edit_inside_anchor", lambda: d4.insert_text_at(p1t, 1, "Z"),
         "validation_failed", "reference_anchor_conflict"),
    ]
    ok = True
    details = []
    for tag, fn, code, reason in bad_cases:
        resp = fn()
        details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            ok = False
        if (d4.to_snapshot() != base4 or d4.document_version != ver4
                or len(d4.undo_stack) != undo4):
            ok = False
    delx = d4.delete_cross_reference("xref1")
    after_del_text = d4.paragraph_text(p1t)
    rest = d4.list_cross_references()["crossRefs"]
    edit_before = d4.insert_text_at(p1t, 0, "前")
    rest2 = d4.list_cross_references()["crossRefs"]
    x04_ok = (ok and delx.get("ok") and len(rest) == 1
              and rest[0]["refId"] == "xref2"
              and after_del_text == "第 1 章 标题abc"
              and rest[0]["displayText"] == "第 1 章 标题"
              and after_del_text[rest[0]["start"]:rest[0]["end"]] == rest[0]["displayText"]
              and edit_before.get("ok") and d4.paragraph_text(p1t) == "前第 1 章 标题abc"
              and rest2[0]["start"] == rest[0]["start"] + 1
              and rest2[0]["end"] == rest[0]["end"] + 1
              and d4.paragraph_text(p1t)[rest2[0]["start"]:rest2[0]["end"]]
              == rest2[0]["displayText"])
    check("X04_crossref_errors_self_badkind_anchor_conflicts_and_delete_edit", x04_ok,
          {"errors": details, "afterDelete": {"text": after_del_text, "refs": rest},
           "afterEditBefore": {"text": d4.paragraph_text(p1t), "refs": rest2}})
    EXTRAS["crossReferences"] = {
        "X01": {"text": pref_text,
                "refs": [{"refId": r["refId"], "targetBlockId": r["targetBlockId"],
                          "targetRef": r["targetRef"], "kind": r["kind"],
                          "displayText": r["displayText"], "start": r["start"],
                          "end": r["end"]} for r in xrefs]},
        "X02": {"afterImgMove": {"img1": [img1b["figureNumber"], img1b["bookmark"]],
                                 "img2": [img2b["figureNumber"], img2b["bookmark"]],
                                 "xref7": xr_after_img["xref7"],
                                 "xref8": xr_after_img["xref8"]},
                "afterTableMove": {"tbl1": [tbl1b["tableNumber"], tbl1b["bookmark"]],
                                   "tbl2": [tbl2b["tableNumber"], tbl2b["bookmark"]],
                                   "xref1": xr_after_tbl["xref1"],
                                   "xref2": xr_after_tbl["xref2"]},
                "afterHeadingMove": {"xref4": xr_after_h["xref4"],
                                     "xref5": xr_after_h["xref5"],
                                     "xref6": xr_after_h["xref6"]}},
        "X03": {"pageBefore": {"h1": expected_p1, "h2": expected_p2},
                "pageAfterRestart9": expected_p2b,
                "brokenAfterDelete": {"p2": xr_del[p2["refId"]],
                                      "p1": xr_del[p1["refId"]]},
                "styleBroken": style_broken, "styleRestored": style_restored,
                "undoRedo": [bool(undo_ok), bool(redo_ok)]},
        "X04": {"errors": details,
                "afterDelete": {"text": after_del_text, "refs": rest},
                "afterEditBefore": {"text": d4.paragraph_text(p1t), "refs": rest2}},
    }


# ---------------- T: TOC ----------------
def toc_expected_text(title, entries):
    lines = []
    if title:
        lines.append(title)
    for e in entries:
        lines.append(f"{'  ' * (e['level'] - 1)}{e['text']} .... {e['page']}")
    return "\n".join(lines)


def run_toc_tests(schema):
    d = fresh("f06-t01", units=20, capacity=4)
    h1 = para(d, "第一章 引言", "Heading1", bookmark="ch1")
    h2 = para(d, "1.1 背景", "Heading2", bookmark="sec1")
    h3 = para(d, "1.1.1 细节", "Heading3")
    empty_h = para(d, "", "Heading1")
    h5 = para(d, "第二章 方法", "Heading1", bookmark="ch2")
    toc1 = d.insert_toc(after_block_id=h3, levels=[1, 2, 3], title="目录")
    toc1_rec = toc1["toc"]
    pm = page_map(d)
    exp_toc1_entries = [
        {"level": 1, "text": "第一章 引言", "blockId": h1, "bookmark": "ch1", "page": pm[h1]},
        {"level": 2, "text": "1.1 背景", "blockId": h2, "bookmark": "sec1", "page": pm[h2]},
        {"level": 3, "text": "1.1.1 细节", "blockId": h3, "bookmark": None, "page": pm[h3]},
        {"level": 1, "text": "", "blockId": empty_h, "bookmark": None, "page": pm[empty_h]},
        {"level": 1, "text": "第二章 方法", "blockId": h5, "bookmark": "ch2", "page": pm[h5]},
    ]
    toc2 = d.insert_toc(after_block_id=h5, levels=[1], title="", toc_id="toc-min")
    toc2_rec = toc2["toc"]
    pm2 = page_map(d)
    exp_toc2_entries = [
        {"level": 1, "text": "第一章 引言", "blockId": h1, "bookmark": "ch1", "page": pm2[h1]},
        {"level": 1, "text": "", "blockId": empty_h, "bookmark": None, "page": pm2[empty_h]},
        {"level": 1, "text": "第二章 方法", "blockId": h5, "bookmark": "ch2", "page": pm2[h5]},
    ]
    t01_ok = (toc1.get("ok") and toc1_rec["tocId"] == "toc1"
              and toc1_rec["entries"][0]["blockId"] == h1
              and [(e["level"], e["text"], e["blockId"]) for e in toc1_rec["entries"]]
              == [(1, "第一章 引言", h1), (2, "1.1 背景", h2),
                  (3, "1.1.1 细节", h3), (1, "", empty_h), (1, "第二章 方法", h5)]
              and all(e["page"] == pm[e["blockId"]] for e in toc1_rec["entries"])
              and toc1_rec["displayText"] == toc_expected_text("目录", toc1_rec["entries"])
              and d.paragraph_text(toc1["blockId"]) == toc1_rec["displayText"]
              and toc2.get("ok") and toc2_rec["tocId"] == "toc-min"
              and [e["level"] for e in toc2_rec["entries"]] == [1, 1, 1]
              and [e["text"] for e in toc2_rec["entries"]] == ["第一章 引言", "", "第二章 方法"]
              and toc2_rec["displayText"] == toc_expected_text("", toc2_rec["entries"])
              and d.paragraph_text(toc2["blockId"]) == toc2_rec["displayText"]
              and [t["tocId"] for t in d.list_tocs()["tocs"]] == ["toc1", "toc-min"]
              and d.get_toc("toc1")["toc"] == toc1_rec
              and len(d.list_tocs()["tocs"]) == 2
              and all(e["blockId"] not in (toc1["blockId"], toc2["blockId"])
                      for e in toc1_rec["entries"]))
    # empty doc TOCs incl empty title
    de = fresh("f06-t01e")
    t0 = de.insert_toc(title="空目录")
    t1 = de.insert_toc(title="", levels=[1])
    empty_ok = (t0.get("ok") and t0["toc"]["entries"] == []
                and t0["toc"]["displayText"] == "空目录"
                and de.paragraph_text(t0["blockId"]) == "空目录"
                and t1.get("ok") and t1["toc"]["entries"] == []
                and t1["toc"]["displayText"] == ""
                and de.paragraph_text(t1["blockId"]) == ""
                and len(de.list_tocs()["tocs"]) == 2)
    t01_ok = t01_ok and empty_ok
    check("T01_toc_generation_levels_bookmarks_pages_multiple_tocs_empty_doc", t01_ok,
          {"toc1Entries": toc1_rec["entries"], "toc1Text": toc1_rec["displayText"],
           "toc2Entries": toc2_rec["entries"], "toc2Text": toc2_rec["displayText"],
           "tocOrder": [t["tocId"] for t in d.list_tocs()["tocs"]]})

    d2 = fresh("f06-t02", units=10, capacity=2)
    h1 = para(d2, "标题甲", "Heading1", bookmark="ha")
    f1 = para(d2, "一二三四五六七八九十")
    h2 = para(d2, "标题乙", "Heading1", bookmark="hb")
    f2 = para(d2, "甲乙丙丁戊己庚辛壬癸")
    h3 = para(d2, "标题丙", "Heading2", bookmark="hc")
    f3 = para(d2, "子丑寅卯辰巳午未申酉")
    toc = d2.insert_toc(before_block_id=h1, levels=[1, 2, 3], title="目录")
    toc_id = toc["tocId"]
    pm = page_map(d2)
    initial_entries = d2.get_toc(toc_id)["toc"]["entries"]
    initial_ok = ([e["text"] for e in initial_entries] == ["标题甲", "标题乙", "标题丙"]
                  and [e["level"] for e in initial_entries] == [1, 1, 2]
                  and all(e["page"] == pm[e["blockId"]] for e in initial_entries)
                  and d2.paragraph_text(toc["blockId"])
                  == d2.get_toc(toc_id)["toc"]["displayText"])
    mv = d2.move_block(h3, before_block_id=h1)
    pm2 = page_map(d2)
    entries_moved = d2.get_toc(toc_id)["toc"]["entries"]
    moved_ok = (mv.get("ok")
                and [e["blockId"] for e in entries_moved] == [h3, h1, h2]
                and [e["level"] for e in entries_moved] == [2, 1, 1]
                and all(e["page"] == pm2[e["blockId"]] for e in entries_moved))
    edit_h1 = d2.insert_text_at(h1, len(d2.paragraph_text(h1)), "改")
    entries_edit = d2.get_toc(toc_id)["toc"]["entries"]
    edit_ok = (edit_h1.get("ok")
               and any(e["blockId"] == h1 and e["text"] == "标题甲改" for e in entries_edit)
               and d2.paragraph_text(toc["blockId"])
               == toc_expected_text("目录", entries_edit))
    st1 = d2.set_paragraph_style(h2, "Heading3")
    entries_style = d2.get_toc(toc_id)["toc"]["entries"]
    st2 = d2.set_paragraph_style(h3, "Normal")
    entries_removed = d2.get_toc(toc_id)["toc"]["entries"]
    st3 = d2.set_paragraph_style(h3, "Heading1")
    entries_restored = d2.get_toc(toc_id)["toc"]["entries"]
    style_ok = (st1.get("ok")
                and any(e["blockId"] == h2 and e["level"] == 3 for e in entries_style)
                and st2.get("ok") and all(e["blockId"] != h3 for e in entries_removed)
                and st3.get("ok")
                and any(e["blockId"] == h3 and e["level"] == 1 for e in entries_restored))
    delh1 = d2.delete_block(h1)
    entries_del = d2.get_toc(toc_id)["toc"]["entries"]
    del_ok = delh1.get("ok") and all(e["blockId"] != h1 for e in entries_del)
    undo_del = d2.undo()
    entries_undo = d2.get_toc(toc_id)["toc"]["entries"]
    undo_ok = (undo_del.get("ok")
               and any(e["blockId"] == h1 and e["text"] == "标题甲改"
                       for e in entries_undo))
    newh = para(d2, "新增标题", "Heading1", bookmark="hd")
    entries_new = d2.get_toc(toc_id)["toc"]["entries"]
    new_ok = any(e["blockId"] == newh and e["text"] == "新增标题" for e in entries_new)
    pm3 = page_map(d2)
    pages_ok = all(e["page"] == pm3[e["blockId"]] for e in entries_new)
    upd = d2.update_fields()
    t02_ok = (initial_ok and moved_ok and edit_ok and style_ok and del_ok and undo_ok
              and new_ok and pages_ok and upd.get("ok"))
    check("T02_heading_move_edit_restyle_delete_insert_and_pages_sync", t02_ok,
          {"initial": {"entries": [(e["text"], e["level"], e["page"]) for e in initial_entries]},
           "afterMove": {"order": [e["blockId"] for e in entries_moved],
                         "levels": [e["level"] for e in entries_moved],
                         "pages": [e["page"] for e in entries_moved]},
           "afterEdit": [e["text"] for e in entries_edit],
           "afterStyle": {"levels": [e["level"] for e in entries_style],
                          "removedIds": [e["blockId"] for e in entries_removed],
                          "restoredLevels": [e["level"] for e in entries_restored]},
           "afterDeleteUndo": {"deletedIds": [e["blockId"] for e in entries_del],
                               "undoHasH1": any(e["blockId"] == h1 for e in entries_undo)},
           "newHeadingInToc": new_ok,
           "pagesMatchPagePlan": pages_ok,
           "summary": upd.get("summary")})

    d3 = DocumentSession("f06-t03", page_units=12, page_capacity=4)
    h1 = para(d3, "第一节 标题", "Heading1", bookmark="s1")
    p1 = para(d3, "引用:")
    items = make_items()
    d3.set_citation_items(items)
    c1 = d3.insert_citation(p1, len(d3.paragraph_text(p1)), ["smith2024"])
    f1 = para(d3, "第一节填充内容比较长需要换行", "Normal")
    f2 = para(d3, "第二节前填充内容比较长", "Normal")
    sb = d3.add_section_break()["result"]["blockId"]
    d3.update_section("section-0002", orientation="landscape",
                      header_text="页眉 {page}/{pages}", footer_text="页脚 {sectionPage}/{sectionPages}",
                      page_numbering={"mode": "restart", "start": 5, "format": "decimal"})
    h2 = para(d3, "第二节 标题", "Heading1", bookmark="s2")
    c2 = d3.insert_citation(h2, len(d3.paragraph_text(h2)), ["smith2024", "wang2023"],
                            style="numeric")
    p2 = para(d3, "页码:")
    x1 = d3.insert_cross_reference(p2, len(d3.paragraph_text(p2)), h2, "page")
    toc = d3.insert_toc(before_block_id=h1, levels=[1, 2], title="目录", toc_id="toc1")
    bib = d3.insert_bibliography(style="numeric", title="参考文献", bib_id="bib1")
    pm3 = page_map(d3)
    toc_rec = d3.get_toc("toc1")["toc"]
    t03_ok = (c1.get("ok") and c2.get("ok") and x1.get("ok") and toc.get("ok") and bib.get("ok")
              and h2 and d3.paragraph_text(h2) == "第二节 标题[1,2]"
              and [e["blockId"] for e in toc_rec["entries"]] == [h1, h2]
              and [e["text"] for e in toc_rec["entries"]] == ["第一节 标题", "第二节 标题[1,2]"]
              and all(e["page"] == pm3[e["blockId"]] for e in toc_rec["entries"])
              and pm3[h2] == 5
              and d3.get_cross_reference(x1["refId"])["crossReference"]["displayText"] == "5"
              and [e["key"] for e in bib["entries"]] == ["smith2024", "wang2023"]
              and len(d3.page_plan()["sections"]) == 2
              and d3.page_plan()["sections"][1]["orientation"] == "landscape"
              and d3.page_plan()["sections"][1]["headerText"] == "页眉 {page}/{pages}")
    d3.update_section("section-0002", page_numbering={"mode": "restart", "start": 9,
                                                      "format": "decimal"})
    pm3b = page_map(d3)
    toc_rec_b = d3.get_toc("toc1")["toc"]
    t03b_ok = (all(e["page"] == pm3b[e["blockId"]] for e in toc_rec_b["entries"])
               and pm3b[h2] == 9
               and d3.get_cross_reference(x1["refId"])["crossReference"]["displayText"] == "9"
               and d3.paragraph_text(toc["blockId"])
               == toc_expected_text("目录", toc_rec_b["entries"])
               and DocumentSession.from_snapshot(
                   json.loads(json.dumps(d3.to_snapshot()))).to_snapshot()
               == d3.to_snapshot())
    t03_ok = t03_ok and t03b_ok
    check("T03_toc_and_crossref_pages_with_f04_sections_orientation_restart_and_coexist", t03_ok,
          {"tocEntries": toc_rec["entries"], "pageMap": {"h1": pm3[h1], "h2": pm3[h2]},
           "afterRestart9": {"tocPages": [e["page"] for e in toc_rec_b["entries"]],
                             "crossRef": d3.get_cross_reference(x1["refId"])["crossReference"]["displayText"],
                             "h2Page": pm3b[h2]},
           "sectionCount": len(d3.page_plan()["sections"])})
    EXTRAS["tocPageNumbers"] = {
        "T01": {"toc1Entries": toc1_rec["entries"], "toc1Text": toc1_rec["displayText"],
                "toc2Entries": toc2_rec["entries"], "toc2Text": toc2_rec["displayText"]},
        "T02": {"initial": {"entries": initial_entries},
                "afterMove": {"order": [e["blockId"] for e in entries_moved],
                              "levels": [e["level"] for e in entries_moved],
                              "pages": [e["page"] for e in entries_moved]},
                "afterEdit": [e["text"] for e in entries_edit],
                "afterStyle": {"levels": [e["level"] for e in entries_style],
                               "removed": [e["blockId"] for e in entries_removed],
                               "restored": [e["level"] for e in entries_restored]},
                "newHeading": new_ok, "pagesMatch": pages_ok,
                "summary": upd.get("summary")},
        "T03": {"tocEntries": toc_rec["entries"],
                "pageMap": {"h1": pm3[h1], "h2": pm3[h2]},
                "afterRestart9": {"tocPages": [e["page"] for e in toc_rec_b["entries"]],
                                  "crossRef": d3.get_cross_reference(x1["refId"])["crossReference"]["displayText"],
                                  "h2Page": pm3b[h2]},
                "sections": [{"sectionId": s["sectionId"], "orientation": s["orientation"],
                              "pageNumbering": s["pageNumbering"]}
                             for s in d3.page_plan()["sections"]]},
    }


# ---------------- S: snapshots / validation / undo ----------------
def run_snapshot_undo_tests(schema):
    legacy = DocumentSession("f06-s01", page_units=28, page_capacity=9)
    lp = para(legacy, "旧正文")
    legacy.set_header("旧页眉", "Header")
    legacy.add_comment(lp, "旧批注", "审稿甲", "甲")
    legacy.insert_table([["A", "B"], ["1", "2"]], caption_title="旧表")
    snap = legacy.to_snapshot()
    reopened = DocumentSession.from_snapshot(json.loads(json.dumps(snap)))
    export_old = legacy.export_snapshot()
    legacy_ok = (set(snap) == LEGACY_SNAPSHOT_KEYS and "documentRefs" not in snap
                 and reopened.to_snapshot() == snap and reopened.f06 is None
                 and set(export_old) == {"schema", "documentId", "title", "styles",
                                         "header", "comments", "blocks", "bookmarks"}
                 and "documentRefs" not in export_old)
    d = DocumentSession("f06-s01b", page_units=20, page_capacity=6)
    p = para(d, "DocumentRefs触发")
    d.add_section_break()
    d.add_comment_range(p, 0, 4, "范围批注")
    d.reply_to_comment("c1", "回复")
    snap_before = d.to_snapshot()
    no_refs_ok = (set(snap_before) == LEGACY_SNAPSHOT_KEYS | {"sections", "review"}
                  and "documentRefs" not in snap_before)
    first_f06 = d.set_citation_items(make_items())
    snap_after = d.to_snapshot()
    after_ok = (first_f06.get("ok")
                and set(snap_after) == LEGACY_SNAPSHOT_KEYS | {"sections", "review", "documentRefs"}
                and snap_after["documentRefs"]["schema"] == REFS_SCHEMA
                and "documentRefs" not in d.export_snapshot())
    undo_first = d.undo()
    undo_ok = (undo_first.get("ok") and snap_body(d.to_snapshot()) == snap_body(snap_before)
               and "documentRefs" not in d.to_snapshot() and d.f06 is None)
    redo_first = d.redo()
    redo_ok = redo_first.get("ok") and "documentRefs" in d.to_snapshot()
    s01_ok = legacy_ok and no_refs_ok and after_ok and undo_ok and redo_ok
    check("S01_legacy_snapshot_shape_and_optional_documentRefs_only_when_used", s01_ok,
          {"legacyKeys": sorted(snap), "noRefsKeys": sorted(snap_before),
           "afterKeys": sorted(snap_after),
           "undoRemovedRefs": "documentRefs" not in snap_before,
           "redoRestoredRefs": "documentRefs" in d.to_snapshot()})

    rich, ids = build_rich_f06_doc()
    plan = rich.page_plan()
    snap_rich = copy.deepcopy(rich.to_snapshot())
    re = DocumentSession.from_snapshot(json.loads(json.dumps(snap_rich, allow_nan=False)))
    plan2 = re.page_plan()
    parity = (re.to_snapshot() == snap_rich and plan2["planDigest"] == plan["planDigest"]
              and plan2["pages"] == plan["pages"] and plan2["sections"] == plan["sections"]
              and re.list_citations() == rich.list_citations()
              and re.list_cross_references() == rich.list_cross_references()
              and re.list_tocs() == rich.list_tocs()
              and re.list_bibliographies() == rich.list_bibliographies()
              and re.list_comments() == rich.list_comments()
              and re.comment_thread("c2") == rich.comment_thread("c2")
              and re.paragraph_texts() == rich.paragraph_texts())
    next_cit = re.insert_citation(ids["p2"], len(re.paragraph_text(ids["p2"])), ["zhao2022"])
    next_xref = re.insert_cross_reference(ids["p3"], len(re.paragraph_text(ids["p3"])),
                                          "ch1", "number")
    next_bib = re.insert_bibliography(style="numeric", bib_id="bn2")
    next_toc = re.insert_toc(levels=[1], toc_id="toc2")
    del_cit = re.delete_citation(ids["c2"])
    move_h = re.move_block(ids["h2"], before_block_id=ids["h1"])
    pm_after = page_map(re)
    toc_after = re.get_toc("toc1")["toc"]
    continue_ok = (next_cit.get("ok") and next_cit.get("citationId") == "cit3"
                   and next_xref.get("ok") and next_xref.get("refId") == "xref4"
                   and next_bib.get("ok") and next_bib.get("bibId") == "bn2"
                   and next_toc.get("ok") and next_toc.get("tocId") == "toc2"
                   and del_cit.get("ok") and ids["c2"] not in [
                       c["citationId"] for c in re.list_citations()["citations"]]
                   and move_h.get("ok")
                   and [e["blockId"] for e in toc_after["entries"]][:1] == [ids["h2"]]
                   and all(e["page"] == pm_after[e["blockId"]] for e in toc_after["entries"])
                   and DocumentSession.from_snapshot(
                       json.loads(json.dumps(re.to_snapshot()))).to_snapshot()
                   == re.to_snapshot())
    s02_ok = parity and continue_ok
    check("S02_reopen_rich_f06_f04_f05_parity_continue_editing_ids_and_valid_snapshot", s02_ok,
          {"snapshotKeys": sorted(snap_rich),
           "planDigest": plan["planDigest"],
           "paragraphsEqual": re.paragraph_texts() == rich.paragraph_texts(),
           "tocsEqual": re.list_tocs() == rich.list_tocs(),
           "continued": {"citation": next_cit.get("citationId"),
                         "crossRef": next_xref.get("refId"),
                         "bib": next_bib.get("bibId"), "toc": next_toc.get("tocId"),
                         "movedHeadingFirst": toc_after["entries"][0]["blockId"]
                         if toc_after["entries"] else None},
           "tocPagesMatch": all(e["page"] == pm_after[e["blockId"]]
                                for e in toc_after["entries"])})

    # Strict invalid documentRefs snapshot validation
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

    def refs(b):
        return b["documentRefs"]
    cases = [
        ("refs_not_object", lambda b: b.__setitem__("documentRefs", "bad")),
        ("refs_wrong_schema", lambda b: refs(b).__setitem__("schema", "doc.refs.v0")),
        ("refs_extra_key", lambda b: refs(b).__setitem__("extra", 1)),
        ("refs_missing_key", lambda b: refs(b).pop("bibliographies")),
        ("items_not_list", lambda b: refs(b).__setitem__("items", {})),
        ("item_unknown_field", lambda b: refs(b)["items"][0].__setitem__("x", 1)),
        ("item_duplicate_key", lambda b: refs(b)["items"][1].__setitem__("key", refs(b)["items"][0]["key"])),
        ("item_empty_title", lambda b: refs(b)["items"][0].__setitem__("title", "")),
        ("item_bad_year", lambda b: refs(b)["items"][0].__setitem__("year", True)),
        ("citations_not_list", lambda b: refs(b).__setitem__("citations", {})),
        ("citation_extra_field", lambda b: refs(b)["citations"][0].__setitem__("x", 1)),
        ("citation_missing_field", lambda b: refs(b)["citations"][0].pop("style")),
        ("citation_dup_id", lambda b: refs(b)["citations"][1].__setitem__("citationId", refs(b)["citations"][0]["citationId"])),
        ("citation_keys_empty", lambda b: refs(b)["citations"][0].__setitem__("keys", [])),
        ("citation_key_missing", lambda b: refs(b)["citations"][0].__setitem__("keys", ["nope"])),
        ("citation_bad_style", lambda b: refs(b)["citations"][0].__setitem__("style", "apa")),
        ("citation_offsets_bad", lambda b: refs(b)["citations"][0].update({"start": -1})),
        ("citation_end_le_start", lambda b: refs(b)["citations"][0].update({"start": 2, "end": 2})),
        ("citation_display_text_len", lambda b: refs(b)["citations"][0].__setitem__("displayText", "[11]")),
        ("citation_block_missing", lambda b: refs(b)["citations"][0].__setitem__("blockId", "p_missing")),
        ("citation_block_non_paragraph", lambda b: refs(b)["citations"][0].__setitem__("blockId", next(
            x["id"] for x in b["blocks"] if x.get("type") != "paragraph"))),
        ("citation_block_field", lambda b: next(
            x for x in b["blocks"] if x["id"] == refs(b)["citations"][0]["blockId"]
        ).__setitem__("runs", [{"type": "field", "fieldId": "fld1"}])),
        ("crossrefs_not_list", lambda b: refs(b).__setitem__("crossRefs", {})),
        ("crossref_extra_field", lambda b: refs(b)["crossRefs"][0].__setitem__("x", 1)),
        ("crossref_missing_field", lambda b: refs(b)["crossRefs"][0].pop("broken")),
        ("crossref_dup_id", lambda b: refs(b)["crossRefs"][1].__setitem__("refId", refs(b)["crossRefs"][0]["refId"])),
        ("crossref_bad_kind", lambda b: refs(b)["crossRefs"][0].__setitem__("kind", "bogus")),
        ("crossref_broken_non_bool", lambda b: refs(b)["crossRefs"][0].__setitem__("broken", "no")),
        ("crossref_empty_target", lambda b: refs(b)["crossRefs"][0].__setitem__("targetBlockId", "")),
        ("crossref_empty_target_ref", lambda b: refs(b)["crossRefs"][0].__setitem__("targetRef", "")),
        ("crossref_missing_target_broken_false", lambda b: refs(b)["crossRefs"][0].__setitem__("targetBlockId", "t_missing")),
        ("crossref_valid_target_broken_true", lambda b: refs(b)["crossRefs"][0].__setitem__("broken", True)),
        ("crossref_invalid_target_nonbroken", lambda b: refs(b)["crossRefs"][0].__setitem__("targetBlockId", ids["p3"])),
        ("crossref_block_missing", lambda b: refs(b)["crossRefs"][0].__setitem__("blockId", "p_missing")),
        ("crossref_display_mismatch", lambda b: refs(b)["crossRefs"][0].__setitem__("displayText", "图 99")),
        ("tocs_not_list", lambda b: refs(b).__setitem__("tocs", {})),
        ("toc_extra_field", lambda b: refs(b)["tocs"][0].__setitem__("x", 1)),
        ("toc_missing_field", lambda b: refs(b)["tocs"][0].pop("entries")),
        ("toc_dup_id", lambda b: refs(b)["tocs"].append(copy.deepcopy(refs(b)["tocs"][0]))),
        ("toc_block_missing", lambda b: refs(b)["tocs"][0].__setitem__("blockId", "p_missing")),
        ("toc_levels_empty", lambda b: refs(b)["tocs"][0].__setitem__("levels", [])),
        ("toc_levels_bad", lambda b: refs(b)["tocs"][0].__setitem__("levels", [1, 4])),
        ("toc_title_bad", lambda b: refs(b)["tocs"][0].__setitem__("title", 123)),
        ("toc_title_long", lambda b: refs(b)["tocs"][0].__setitem__("title", "x" * 201)),
        ("toc_entries_not_list", lambda b: refs(b)["tocs"][0].__setitem__("entries", {})),
        ("toc_entry_bad_level", lambda b: refs(b)["tocs"][0]["entries"][0].__setitem__("level", 3)),
        ("toc_entry_missing_heading", lambda b: refs(b)["tocs"][0]["entries"][0].__setitem__("blockId", "p_missing")),
        ("toc_entry_page_negative", lambda b: refs(b)["tocs"][0]["entries"][0].__setitem__("page", -1)),
        ("toc_entry_bookmark_bad", lambda b: refs(b)["tocs"][0]["entries"][0].__setitem__("bookmark", 1)),
        ("toc_display_mismatch", lambda b: refs(b)["tocs"][0].__setitem__("displayText", "wrong")),
        ("bibs_not_list", lambda b: refs(b).__setitem__("bibliographies", {})),
        ("bib_extra_field", lambda b: refs(b)["bibliographies"][0].__setitem__("x", 1)),
        ("bib_missing_field", lambda b: refs(b)["bibliographies"][0].pop("entries")),
        ("bib_dup_id", lambda b: refs(b)["bibliographies"][1].__setitem__("bibId", refs(b)["bibliographies"][0]["bibId"])),
        ("bib_block_missing", lambda b: refs(b)["bibliographies"][0].__setitem__("blockId", "p_missing")),
        ("bib_title_bad", lambda b: refs(b)["bibliographies"][0].__setitem__("title", 123)),
        ("bib_style_bad", lambda b: refs(b)["bibliographies"][0].__setitem__("style", "apa")),
        ("bib_entries_not_list", lambda b: refs(b)["bibliographies"][0].__setitem__("entries", {})),
        ("bib_entry_extra", lambda b: refs(b)["bibliographies"][0]["entries"][0].__setitem__("x", 1)),
        ("bib_entry_key_missing", lambda b: refs(b)["bibliographies"][0]["entries"][0].__setitem__("key", "nope")),
        ("bib_entry_number_bad", lambda b: refs(b)["bibliographies"][0]["entries"][0].__setitem__("number", None)),
        ("bib_entry_author_year_number", lambda b: refs(b)["bibliographies"][1]["entries"][0].__setitem__("number", 1)),
        ("bib_entry_text_empty", lambda b: refs(b)["bibliographies"][0]["entries"][0].__setitem__("text", "")),
        ("bib_display_mismatch", lambda b: refs(b)["bibliographies"][0].__setitem__("displayText", "wrong")),
    ]
    strict_ok = all(bad_snap(tag, fn) for tag, fn in cases)
    s03_ok = strict_ok and len(cases) >= 60
    check("S03_strict_documentRefs_snapshot_validation_rejects_malformed_structures", s03_ok,
          {"caseCount": len(cases),
           "rejectedCount": sum(1 for x in invalid if x["rejected"]),
           "allInputUnchanged": all(x["inputUnchanged"] for x in invalid),
           "failed": [x for x in invalid if not x["rejected"] or not x["inputUnchanged"]][:5]})

    d4 = fresh("f06-s04", units=20, capacity=6)
    p = para(d4, "正文")
    h1 = para(d4, "甲标题", "Heading1", bookmark="h1")
    h2 = para(d4, "乙标题", "Heading1", bookmark="h2")
    t = d4.insert_table([["A", "B"], ["1", "2"]], caption_title="表")["result"]["blockId"]
    base = copy.deepcopy(d4.to_snapshot())
    initial_undo_len = len(d4.undo_stack)
    states = [base]
    r_set = d4.set_citation_items(make_items())
    states.append(copy.deepcopy(d4.to_snapshot()))
    r_cit = d4.insert_citation(p, 0, ["smith2024"])
    states.append(copy.deepcopy(d4.to_snapshot()))
    r_xref = d4.insert_cross_reference(p, r_cit["end"], h1, "number")
    states.append(copy.deepcopy(d4.to_snapshot()))
    r_toc = d4.insert_toc(levels=[1], title="目录")
    states.append(copy.deepcopy(d4.to_snapshot()))
    r_bib = d4.insert_bibliography(style="numeric", title="参考文献")
    states.append(copy.deepcopy(d4.to_snapshot()))
    r_move = d4.move_block(h2, before_block_id=h1)
    states.append(copy.deepcopy(d4.to_snapshot()))
    r_xmove = d4.move_block(t, before_block_id=p)
    states.append(copy.deepcopy(d4.to_snapshot()))
    undo_ok = True
    for idx in range(len(states) - 1, 0, -1):
        u = d4.undo()
        if not u.get("ok") or snap_body(d4.to_snapshot()) != snap_body(states[idx - 1]):
            undo_ok = False
            break
    base_ok = len(d4.undo_stack) == initial_undo_len and "documentRefs" not in d4.to_snapshot() \
        and d4.f06 is None
    redo_ok = True
    for idx in range(1, len(states)):
        rd = d4.redo()
        if not rd.get("ok") or snap_body(d4.to_snapshot()) != snap_body(states[idx]):
            redo_ok = False
            break
    final_snap = copy.deepcopy(d4.to_snapshot())
    ver_before_err = d4.document_version
    undo_len_before_err = len(d4.undo_stack)
    err_cases = [
        ("S04_bad_move", lambda: d4.move_block(t, before_block_id=t), "validation_failed",
         "invalid_block_move"),
        ("S04_bad_citation", lambda: d4.insert_citation(p, 0, ["nope"]), "not_found",
         "citation_key_not_found"),
        ("S04_bad_toc", lambda: d4.insert_toc(levels=[9]), "validation_failed",
         "invalid_toc_levels"),
    ]
    errs_ok = True
    for tag, fn, code, reason in err_cases:
        resp = fn()
        if not err_check(tag, resp, code, reason):
            errs_ok = False
        if d4.to_snapshot() != final_snap or d4.document_version != ver_before_err \
                or len(d4.undo_stack) != undo_len_before_err:
            errs_ok = False
    s04_ok = (r_set.get("ok") and r_cit.get("ok") and r_xref.get("ok") and r_toc.get("ok")
              and r_bib.get("ok") and r_move.get("ok") and r_xmove.get("ok")
              and undo_ok and base_ok and redo_ok and errs_ok
              and d4.paragraph_text(p) == "[1]第 2 章正文")
    check("S04_undo_redo_sequence_move_citation_crossref_toc_bib_and_error_atomic", s04_ok,
          {"steps": len(states) - 1, "undoOk": bool(undo_ok), "baseRestored": bool(base_ok),
           "redoOk": bool(redo_ok), "finalTextP": d4.paragraph_text(p),
           "errorsAtomic": bool(errs_ok)})
    EXTRAS["snapshotUndoErrors"] = {
        "S01": {"legacyKeys": sorted(snap), "noRefsKeys": sorted(snap_before),
                "afterKeys": sorted(snap_after)},
        "S02": {"keys": sorted(snap_rich), "planDigest": plan["planDigest"],
                "continued": {"citation": next_cit.get("citationId"),
                              "crossRef": next_xref.get("refId"),
                              "bib": next_bib.get("bibId"),
                              "toc": next_toc.get("tocId")},
                "tocEntriesAfter": toc_after["entries"]},
        "S03": {"caseCount": len(cases), "invalid": invalid},
        "S04": {"steps": len(states) - 1, "undoOk": bool(undo_ok),
                "baseRestored": bool(base_ok), "redoOk": bool(redo_ok),
                "finalTextP": d4.paragraph_text(p), "errorsAtomic": bool(errs_ok)},
    }


# ---------------- U: unicode / boundary / coexist / errors ----------------
def run_unicode_boundary_tests(schema):
    d = fresh("f06-u01")
    items = [
        {"key": "zhang2024", "authors": ["张三"], "year": 2024, "title": "中文研究一",
         "journal": "实验学报"},
        {"key": "li2023", "authors": ["李四", "王五"], "year": 2023, "title": "双作者研究",
         "journal": "科学通报"},
        {"key": "zhao2022", "authors": ["赵六", "钱七", "孙八"], "year": 2022,
         "title": "三作者研究", "journal": "化学杂志"},
        {"key": "zhang2020", "authors": ["张三"], "year": 2020, "title": "同一作者旧作",
         "journal": "实验学报"},
        {"key": "k" * 64, "authors": ["作" * 80], "year": 2021,
         "title": "题" * 300, "journal": "刊" * 200},
    ]
    res = d.set_citation_items(items)
    p = para(d, "📊甲乙")
    c1 = d.insert_citation(p, 1, ["zhang2024"], style="numeric")
    c2 = d.insert_citation(p, c1["end"], ["li2023", "zhao2022"], style="author-year")
    c3 = d.insert_citation(p, c2["end"], ["zhang2024", "zhang2020"], style="author-year")
    p_text = d.paragraph_text(p)
    h = para(d, "第一章 🧪 中文标题", "Heading1", bookmark="zh")
    toc = d.insert_toc(levels=[1], title="目" * 200, toc_id="toc-zh")
    bib = d.insert_bibliography(style="author-year", title="", bib_id="bib-zh")
    p2 = para(d2 := d, "交叉引用")
    xr = d.insert_cross_reference(p2, 0, "zh", "full")
    snap = copy.deepcopy(d.to_snapshot())
    data = json.dumps(snap, ensure_ascii=False, allow_nan=False)
    reopened = DocumentSession.from_snapshot(json.loads(data))
    base = copy.deepcopy(d.to_snapshot())
    ver = d.document_version
    undo_len = len(d.undo_stack)
    err_cases = [
        ("U01_author_81", lambda: d.set_citation_items(
            items + [{"key": "k2", "authors": ["作" * 81], "year": 2020, "title": "T"}]),
         "validation_failed", "author_too_long"),
        ("U01_title_301", lambda: d.set_citation_items(
            items + [{"key": "k2", "authors": ["A"], "year": 2020, "title": "题" * 301}]),
         "validation_failed", "citation_title_too_long"),
        ("U01_journal_201", lambda: d.set_citation_items(
            items + [{"key": "k2", "authors": ["A"], "year": 2020, "title": "T",
                      "journal": "刊" * 201}]), "validation_failed", "journal_too_long"),
        ("U01_toc_title_201", lambda: d.insert_toc(title="目" * 201),
         "validation_failed", "invalid_title"),
        ("U01_toc_levels_invalid", lambda: d.insert_toc(levels=[0]),
         "validation_failed", "invalid_toc_levels"),
        ("U01_toc_levels_non_list", lambda: d.insert_toc(levels=1),
         "validation_failed", "invalid_toc_levels"),
        ("U01_toc_dup_id", lambda: d.insert_toc(toc_id="toc-zh"),
         "validation_failed", "duplicate_toc_id"),
        ("U01_toc_bad_pos", lambda: d.insert_toc(after_block_id="p_missing"),
         "not_found", "block_not_found"),
        ("U01_toc_both_pos", lambda: d.insert_toc(after_block_id=h, before_block_id=p),
         "validation_failed", "invalid_block_move"),
        ("U01_update_unknown_toc", lambda: d.update_toc("toc-missing"),
         "not_found", "toc_not_found"),
        ("U01_delete_unknown_toc", lambda: d.delete_toc("toc-missing"),
         "not_found", "toc_not_found"),
        ("U01_delete_unknown_bib", lambda: d.delete_bibliography("bib-missing"),
         "not_found", "bibliography_not_found"),
    ]
    ok = True
    details = []
    for tag, fn, code, reason in err_cases:
        resp = fn()
        details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            ok = False
        if (d.to_snapshot() != base or d.document_version != ver
                or len(d.undo_stack) != undo_len):
            ok = False
    u01_ok = (res.get("ok")
              and c1.get("displayText") == "[1]" and c1.get("start") == 1
              and c1.get("end") == 4
              and c2.get("displayText") == "(李四 & 王五, 2023; 赵六 et al., 2022)"
              and c3.get("displayText") == "(张三, 2024; 张三, 2020)"
              and p_text == "📊[1](李四 & 王五, 2023; 赵六 et al., 2022)(张三, 2024; 张三, 2020)甲乙"
              and toc.get("ok") and toc["toc"]["entries"][0]["text"] == "第一章 🧪 中文标题"
              and toc["toc"]["entries"][0]["page"] == page_map(d)[h]
              and toc["toc"]["title"] == "目" * 200
              and bib.get("ok") and len(bib["entries"]) == 4
              and any(e["key"] == "zhang2024"
                      and e["text"] == "张三 (2024). 中文研究一. 实验学报."
                      for e in bib["entries"])
              and any(e["key"] == "li2023"
                      and e["text"] == "李四; 王五 (2023). 双作者研究. 科学通报."
                      for e in bib["entries"])
              and all(e["number"] is None for e in bib["entries"])
              and d.paragraph_text(bib["blockId"]) == bib["displayText"]
              and xr.get("ok") and xr.get("displayText") == "第 1 章 第一章 🧪 中文标题"
              and xr.get("start") == 0
              and reopened.to_snapshot() == snap and json_clean(snap)
              and ok)
    check("U01_unicode_emoji_chinese_citations_toc_bib_crossref_and_boundaries", u01_ok,
          {"pText": p_text, "displays": [c1.get("displayText"), c2.get("displayText"),
                                         c3.get("displayText")],
           "tocEntry": toc.get("toc", {}).get("entries", []),
           "bibEntries": bib.get("entries", []),
           "crossRef": xr.get("displayText"),
           "errors": details})

    # U02 F04/F05/field coexistence + aggregate error audit
    d2 = DocumentSession("f06-u02", page_units=20, page_capacity=4)
    p1 = para(d2, "正文")
    h1 = para(d2, "第一节 标题", "Heading1", bookmark="s1")
    items2 = make_items()
    d2.set_citation_items(items2)
    c1 = d2.insert_citation(p1, len(d2.paragraph_text(p1)), ["smith2024"])
    d2.add_comment(p1, "旧批注", "审稿甲", "甲")
    d2.add_comment_range(p1, 2, 4, "范围批注", "审稿乙", "乙")
    d2.reply_to_comment("c2", "回复批注", "回复者", "回")
    d2.enable_track_changes(True, author="修订者")
    insrev = d2.insert_text_at(p1, 0, "修")
    after_f05 = d2.paragraph_text(p1)
    cit_after = d2.get_citation("cit1")["citation"]
    d2.add_section_break(after_block_id=h1)
    d2.update_section("section-0002", orientation="landscape",
                      header_text="页眉 {page}/{pages}", footer_text="页脚",
                      page_numbering={"mode": "restart", "start": 3,
                                      "format": "decimal"})
    h2 = para(d2, "第二节 标题", "Heading1", bookmark="s2")
    p2 = para(d2, "页码引用")
    xr1 = d2.insert_cross_reference(p2, len(d2.paragraph_text(p2)), h2, "page")
    toc1 = d2.insert_toc(before_block_id=h1, levels=[1, 2], title="目录", toc_id="toc1")
    bib1 = d2.insert_bibliography(style="numeric", title="参考文献", bib_id="bib1")
    intro = para(d2, "统计结果")
    bind = {"sourceId": "s-f06-u02", "resultVersion": "r1", "inputDigest": "sha256:aaa",
            "value": 0.12345678901, "method": "m", "parameters": {}, "inputRefs": [],
            "sourceLocator": "Raw!B2"}
    fid = d2.insert_field(bind, frozen=False, field_name="pValue", label="P",
                          in_paragraph_id=intro)["result"]["fieldId"]
    d2.publish_source({"sourceId": "s-f06-u02", "resultVersion": "r2",
                       "inputDigest": "sha256:bbb", "value": 0.5, "method": "m",
                       "parameters": {}, "inputRefs": [], "sourceLocator": "Raw!B2"})
    stale = d2.field_display(fid)
    ref = d2.refresh_dynamic()
    fresh_f = d2.field_display(fid)
    pm2 = page_map(d2)
    toc_rec = d2.get_toc("toc1")["toc"]
    snap2 = copy.deepcopy(d2.to_snapshot())
    reopened2 = DocumentSession.from_snapshot(json.loads(json.dumps(snap2)))
    re_plan = reopened2.page_plan()
    # aggregate audit on separate rich doc
    audit_doc, aid = build_rich_f06_doc()
    base_audit = copy.deepcopy(audit_doc.to_snapshot())
    ver_audit = audit_doc.document_version
    plan_audit = audit_doc.page_plan()["planDigest"]
    undo_audit = len(audit_doc.undo_stack)
    audit_calls = [
        ("U02_unknown_item_key", lambda: audit_doc.insert_citation(
            aid["p1"], len(audit_doc.paragraph_text(aid["p1"])), ["nope"]),
         "not_found", "citation_key_not_found"),
        ("U02_bad_toc_level", lambda: audit_doc.insert_toc(levels=[9]),
         "validation_failed", "invalid_toc_levels"),
        ("U02_dup_toc", lambda: audit_doc.insert_toc(toc_id="toc1"),
         "validation_failed", "duplicate_toc_id"),
        ("U02_bad_crossref_kind", lambda: audit_doc.insert_cross_reference(
            aid["p3"], len(audit_doc.paragraph_text(aid["p3"])), aid["t1"], "bogus"),
         "validation_failed", "invalid_cross_reference_kind"),
        ("U02_bad_bib_style", lambda: audit_doc.insert_bibliography(style="apa"),
         "validation_failed", "invalid_citation_style"),
        ("U02_bad_move", lambda: audit_doc.move_block(aid["h1"], index=999),
         "validation_failed", "invalid_block_move"),
        ("U02_remove_cited_item", lambda: audit_doc.set_citation_items([]),
         "validation_failed", "citation_key_in_use"),
        ("U02_bad_reply", lambda: audit_doc.reply_to_comment("c999", "x"),
         "not_found", "comment_not_found"),
        ("U02_bad_revision", lambda: audit_doc.accept_revision("rev999"),
         "not_found", "revision_not_found"),
        ("U02_snapshot_errors", lambda: None, None, None),
    ]
    audit_ok = True
    audit_details = []
    for tag, fn, code, reason in audit_calls:
        if tag == "U02_snapshot_errors":
            continue
        resp = fn()
        audit_details.append({"tag": tag, **err_detail(resp)})
        if not err_check(tag, resp, code, reason):
            audit_ok = False
        if (audit_doc.to_snapshot() != base_audit
                or audit_doc.document_version != ver_audit
                or audit_doc.page_plan()["planDigest"] != plan_audit
                or len(audit_doc.undo_stack) != undo_audit):
            audit_ok = False
    reasons_all = sorted(set((item["response"].get("error") or {}).get("reason")
                             for item in ALL_ERRORS))
    codes_all = sorted(set((item["response"].get("error") or {}).get("code")
                           for item in ALL_ERRORS))
    all_clean = all(json_clean(item["response"]) for item in ALL_ERRORS)
    audit_ok = audit_ok and len(ALL_ERRORS) >= 90 and len(reasons_all) >= 35 and all_clean
    u02_ok = (after_f05 == "修正文[1]"
              and cit_after["start"] == 3 and cit_after["end"] == 6
              and insrev.get("ok") and d2.list_revisions(status="pending")["count"] == 1
              and d2.paragraph_text(h2) == "第二节 标题"
              and [e["blockId"] for e in toc_rec["entries"]] == [h1, h2]
              and all(e["page"] == pm2[e["blockId"]] for e in toc_rec["entries"])
              and d2.get_cross_reference(xr1["refId"])["crossReference"]["displayText"]
              == str(pm2[h2])
              and bib1.get("ok") and [e["key"] for e in bib1["entries"]] == ["smith2024"]
              and stale["stale"] is True and stale["display"] == "P = [待刷新：绑定 r1，源 r2]"
              and ref.get("ok") and fresh_f["display"] == "P = 0.50000000000"
              and reopened2.to_snapshot() == snap2
              and re_plan["planDigest"] == d2.page_plan()["planDigest"]
              and len(d2.page_plan()["sections"]) == 2
              and d2.page_plan()["sections"][1]["orientation"] == "landscape"
              and audit_ok)
    check("U02_f04_f05_fields_coexist_and_error_corpus_pact_schema_atomic", u02_ok,
          {"afterF05": {"text": after_f05, "citation": cit_after,
                        "pendingRevisions": d2.list_revisions(status="pending")["count"]},
           "tocEntries": toc_rec["entries"],
           "crossRefPage": d2.get_cross_reference(xr1["refId"])["crossReference"]["displayText"],
           "fieldStale": stale["display"], "fieldFresh": fresh_f["display"],
           "reopenedEqual": reopened2.to_snapshot() == snap2,
           "recordedErrors": len(ALL_ERRORS), "reasonCount": len(reasons_all),
           "codes": codes_all, "allCleanJson": all_clean,
           "auditErrors": audit_details})
    EXTRAS["unicodeBoundary"] = {
        "U01": {"pText": p_text,
                "displays": [c1.get("displayText"), c2.get("displayText"),
                             c3.get("displayText")],
                "toc": {"title": "目" * 200, "entries": toc["toc"]["entries"]},
                "bibEntries": bib["entries"], "crossRef": xr.get("displayText"),
                "errors": details},
        "U02": {"afterF05": {"text": after_f05, "citation": cit_after,
                             "pendingRevisions": d2.list_revisions(status="pending")["count"]},
                "tocEntries": toc_rec["entries"],
                "crossRefPage": d2.get_cross_reference(xr1["refId"])["crossReference"]["displayText"],
                "fieldStale": stale["display"], "fieldFresh": fresh_f["display"],
                "recordedErrors": len(ALL_ERRORS), "reasons": reasons_all,
                "codes": codes_all, "allCleanJson": all_clean,
                "auditErrors": audit_details},
    }


# ---------------- A: capabilities / external ----------------
def run_capability_tests(schema):
    rep = f06_capability_report()
    profile = rep.get("profile") or {}
    caps = rep.get("capabilities") or []
    ids = [c.get("id") for c in caps]
    expected_ids = [
        "f06_block_move_caption_bookmark_sync", "f06_citations_bibliography_sync",
        "f06_cross_references_sync", "f06_automatic_toc_page_numbers",
        "f06_refs_snapshot_undo_legacy_shape", "f06_format_and_manuscript_scope_limits",
        "f06_native_word_wps_fields_and_gui", "f06_real_word_wps_reopen_update_parity",
        "f06_real_gui_visual_parity",
    ]
    expected_status = {
        "f06_block_move_caption_bookmark_sync": "supported",
        "f06_citations_bibliography_sync": "supported",
        "f06_cross_references_sync": "supported",
        "f06_automatic_toc_page_numbers": "supported",
        "f06_refs_snapshot_undo_legacy_shape": "supported",
        "f06_format_and_manuscript_scope_limits": "limited_degradation",
        "f06_native_word_wps_fields_and_gui": "unsupported",
        "f06_real_word_wps_reopen_update_parity": "unverified_external",
        "f06_real_gui_visual_parity": "unverified_external",
    }
    expected_summary = {"supported": 5, "limited_degradation": 1,
                        "unsupported": 1, "unverified_external": 2}
    a01_ok = (profile.get("profileId") == "word-citations-toc-crossrefs-f06-headless"
              and profile.get("task") == "EXT-F06" and profile.get("catalogId") == "F06"
              and profile.get("gapCardId") == "GAP-EXT-word-F06-macos-arm64"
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
              and any("DOCX" in c.get("note", "") and "no Word" in c.get("note", "")
                      for c in caps if c.get("id") == "f06_format_and_manuscript_scope_limits")
              and rep.get("unsupportedCodes") == {
                  "f06_native_word_wps_fields_and_gui": "unsupported",
                  "f06_real_word_wps_reopen_update_parity": "unverified_external",
                  "f06_real_gui_visual_parity": "unverified_external"}
              and isinstance(rep.get("disclaimer"), str) and bool(rep.get("disclaimer"))
              and f06_profile_info() == profile
              and [c.get("status") for c in F06_CAPABILITIES]
              == [expected_status[i] for i in expected_ids])
    first_title = caps[0]["title"] if caps else None
    rep["capabilities"][0]["title"] = "mutated"
    mutation_safe = f06_capability_report()["capabilities"][0]["title"] == first_title
    a01_ok = a01_ok and mutation_safe
    check("A01_f06_capability_report_profile_counts_statuses_and_limits", a01_ok,
          {"profile": profile, "summary": rep.get("summary"), "total": rep.get("total"),
           "capabilityIds": ids, "statuses": [c.get("status") for c in caps],
           "unsupportedCodes": rep.get("unsupportedCodes"),
           "mutationIsolated": bool(mutation_safe)})

    ext = f06_unverified_external_report()
    expected_features = {
        "wordWpsCitationFieldUpdateParity": False,
        "wordWpsBibliographyStyleFormattingParity": False,
        "wordWpsTOCPageNumberUpdateParity": False,
        "wordWpsCrossRefREFSEQUpdateParity": False,
        "nativeDocxCitationTOCQueryFieldsWriteBack": False,
        "citationManagerLibraryIntegrationParity": False,
        "guiLiteratureTOCInteraction": False,
        "visualAcceptance": False,
    }
    ext_ok = (ext.get("verified") is False and ext.get("features") == expected_features
              and ext.get("profileId") == "word-citations-toc-crossrefs-f06-headless"
              and isinstance(ext.get("policy"), str) and "no " in ext.get("policy", "").lower()
              and isinstance(ext.get("softwareStatement"), str)
              and "not downloaded" in ext.get("softwareStatement", "").lower()
              and isinstance(ext.get("noLaunchStatement"), str) and bool(ext.get("noLaunchStatement"))
              and isinstance(ext.get("requiredForVerification"), str)
              and bool(ext.get("requiredForVerification"))
              and ext.get("nativeFormats") == [".docx", ".doc", ".rtf", ".odt"])
    ext_copy = copy.deepcopy(ext)
    ext["features"]["wordWpsCitationFieldUpdateParity"] = True
    ext_isolated = f06_unverified_external_report() == ext_copy
    d, ids2 = build_rich_f06_doc()
    d.set_header("旧式页眉", "Header")
    es = d.export_snapshot()
    data, parts, warnings = serialize_docx(es)
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = zf.namelist()
    doc_xml = zf.read("word/document.xml").decode("utf-8")
    hdr_xml = zf.read("word/header1.xml").decode("utf-8")
    comments_xml = zf.read("word/comments.xml").decode("utf-8")
    par_texts = [d.paragraph_text(b["id"]) for b in d.blocks if b["type"] == "paragraph"]
    exp_cit = d.get_citation(ids2["c1"])["citation"]["displayText"]
    exp_toc_title = "目录"
    exp_bib = "Smith, J. (2024). Alpha Study. Nature."
    docx_ok = (es.get("schema") == "doc.document.v1" and "documentRefs" not in es
               and "review" not in es and "sections" not in es
               and es["header"] == {"text": "旧式页眉", "style": "Header"}
               and isinstance(data, (bytes, bytearray)) and len(data) > 1000
               and parts == sorted(parts) and not warnings
               and "word/document.xml" in parts and "word/header1.xml" in parts
               and "word/comments.xml" in parts
               and "旧式页眉" in hdr_xml and "旧批注" in comments_xml
               and exp_cit in doc_xml and exp_toc_title in doc_xml
               and exp_bib in doc_xml
               and "w:instrText" not in doc_xml and "w:fldSimple" not in doc_xml
               and "w:sdt" not in doc_xml and "w:ins" not in doc_xml
               and "w:del" not in doc_xml
               and all(t[:4] in doc_xml or t in doc_xml or len(t) > 0 for t in par_texts))
    a02_ok = ext_ok and ext_isolated and docx_ok
    check("A02_external_unverified_report_and_legacy_docx_flat_text_ignores_f06", a02_ok,
          {"externalVerified": ext_copy.get("verified"),
           "externalFeatures": ext_copy.get("features"),
           "externalMutationIsolated": bool(ext_isolated),
           "exportKeys": sorted(es), "docxParts": parts,
           "docxWarnings": warnings,
           "docxHasCitation": exp_cit in doc_xml,
           "docxHasToc": exp_toc_title in doc_xml,
           "docxHasBibliography": exp_bib in doc_xml,
           "docxHasFieldMarkup": any(t in doc_xml for t in (
               "w:instrText", "w:fldSimple", "w:sdt")),
           "docxHasTrackedMarkup": ("w:ins" in doc_xml or "w:del" in doc_xml)})
    EXTRAS["capabilities"] = {
        "capabilityReport": {"profile": profile, "summary": rep.get("summary"),
                             "total": rep.get("total"), "capabilityIds": ids,
                             "statuses": [c.get("status") for c in caps],
                             "unsupportedCodes": rep.get("unsupportedCodes"),
                             "disclaimer": rep.get("disclaimer")},
        "externalReport": ext_copy,
        "legacyDocx": {"exportKeys": sorted(es), "parts": parts,
                       "warnings": warnings,
                       "hasCitation": exp_cit in doc_xml,
                       "hasToc": exp_toc_title in doc_xml,
                       "hasBibliography": exp_bib in doc_xml,
                       "hasFieldMarkup": any(t in doc_xml for t in (
                           "w:instrText", "w:fldSimple", "w:sdt")),
                       "hasTrackedMarkup": ("w:ins" in doc_xml or "w:del" in doc_xml)},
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
    b05_ok = (len(ALL_ERRORS) >= 90 and not invalid and all_clean
              and set(codes).issubset(allowed_codes) and len(reasons) >= 35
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
    run_move_tests(SCHEMA)
    run_citation_tests(SCHEMA)
    run_crossref_tests(SCHEMA)
    run_toc_tests(SCHEMA)
    run_snapshot_undo_tests(SCHEMA)
    run_unicode_boundary_tests(SCHEMA)
    run_capability_tests(SCHEMA)
    run_error_schema_check(SCHEMA)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-F06",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "F06 headless block move numbering sync, citation items/citations/bibliography, cross-references, automatic TOC with F04 section pages, optional documentRefs snapshot/strict validation/undo, PACT errors, capabilities/external report",
        "results": RESULTS,
    }
    (out_dir / "02-ext-f06-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    outputs = [
        ("03-f06-block-move-numbering.json", "blockMoveNumbering",
         "F06 block move, caption/bookmark/section ownership sync and atomic errors"),
        ("04-f06-citations-bibliography.json", "citationsBibliography",
         "F06 citation items, numeric/author-year citations, bibliography and errors"),
        ("05-f06-cross-references.json", "crossReferences",
         "F06 cross-references, target move/delete/style sync, page numbers and errors"),
        ("06-f06-toc-page-numbers.json", "tocPageNumbers",
         "F06 automatic TOC entries/pages, heading edits/moves and F04 section pages"),
        ("07-f06-snapshot-undo-errors.json", "snapshotUndoErrors",
         "F06 optional documentRefs snapshot, reopen parity, strict validation and undo/redo"),
        ("08-f06-unicode-boundary-static.json", "unicodeBoundary",
         "F06 unicode/boundaries, F04/F05/field coexist and error corpus audit"),
        ("09-f06-capabilities-external.json", "capabilities",
         "F06 capability report, external unverified report and legacy DOCX flat export"),
        ("10-boundary-guard.json", "boundary",
         "EXT-F06 prestate/allowed scope/no-guard-edits boundary and static scan"),
    ]
    for fname, key, scenario in outputs:
        (out_dir / fname).write_text(
            json.dumps({"task": "EXT-F06", "scenario": scenario,
                        "result": EXTRAS.get(key, {})},
                       ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
    print("SUMMARY EXT-F06 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
