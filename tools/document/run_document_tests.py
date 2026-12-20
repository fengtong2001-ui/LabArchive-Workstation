#!/usr/bin/env python3
"""MOD-F document/field/graph/DOCX tests (F01-F03, Q06, STORE hooks, boundaries).

Stdlib only; headless; run from repository root via tests/document/run_tests.py or:
  python3 tools/document/run_document_tests.py --workdir <fresh> --out-dir <fresh>
"""
from __future__ import annotations

import argparse
import ast
import base64
import hashlib
import io
import json
import math
import platform
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from adapters.doc_formats import capabilities, open_bytes, serialize_snapshot  # noqa: E402
from core.project import ProjectStore  # noqa: E402
from editors.document import (DOC_SCHEMA, DocumentSession, extract_graph_summary,  # noqa: E402
                              png_info, render_graph_png)
from editors.prism import ColumnTable, PrismSession  # noqa: E402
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


def close(a, b):
    return abs(a - b) <= TOL_A + TOL_R * abs(b)


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def prism_session():
    table = ColumnTable("table-s1", "S1 Column")
    table.ensure_column("B", "B")
    table.ensure_column("C", "C")
    for row, (b, c) in zip([2, 3, 4], [(1, 4), (2, 5), (3, 6)]):
        table.set_cell_value("B", row, b, "number")
        table.set_cell_value("C", row, c, "number")
    ps = PrismSession("prism-s1", table=table, stats_engine=StatsEngine())
    res = ps.run_analysis(equal_variance=True)
    assert res.get("ok"), res
    return ps, res


def field_binding(res, version=None, value=None):
    return {"sourceId": "run-s1-001",
            "resultVersion": version or res["resultVersion"],
            "inputDigest": res["inputDigest"],
            "value": res["values"]["pValue"] if value is None else value,
            "method": res["method"],
            "parameters": res["parameters"],
            "inputRefs": [{"locator": "Raw!B2:B4"}, {"locator": "Raw!C2:C4"}],
            "sourceLocator": "Raw!B2:B4"}


def graph_binding(ps):
    g = ps.graph_public()
    return {"sourceId": "run-s1-001", "resultVersion": g["resultVersion"],
            "inputDigest": g["inputDigest"], "graph": g}


def source_payload(ps):
    r = ps.result_public()
    g = ps.graph_public()
    return {"sourceId": "run-s1-001", "resultVersion": r["resultVersion"],
            "inputDigest": r["inputDigest"], "value": r["values"]["pValue"],
            "method": r["method"], "parameters": r["parameters"],
            "inputRefs": [{"locator": "Raw!B2:B4"}, {"locator": "Raw!C2:C4"}],
            "sourceLocator": "Raw!B2:B4", "graph": g}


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
    pre = json.loads((ROOT / "docs/workstation/evidence/MOD-F/MOD-F-build-01/00-pre-state.json").read_text(encoding="utf-8"))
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
    changed = []
    ext_a04_changed = []
    for rel, h in pre.get("protectedTreeHashes", {}).items():
        p = ROOT / rel
        differs = (not p.exists()) or sha_file(p) != h
        if rel in ext_a04_scope:
            if differs:
                ext_a04_changed.append(rel)
            continue
        if rel in fix_guard_scope:
            continue
        if rel in ext_c04_scope:
            continue
        if differs:
            changed.append(rel)
    check("B03_protected_existing_files_unchanged",
          len(pre.get("protectedTreeHashes", {})) >= 600 and not changed
          and ext_a04_required.issubset(set(ext_a04_changed))
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope),
          {"compared": len(pre.get("protectedTreeHashes", {})), "diffs": changed[:10],
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed)})
    doc_changed = [p for p, h in pre.get("docReferenceHashes", {}).items()
                   if not (ROOT / p).exists() or sha_file(ROOT / p) != h]
    check("B04_ref01_document_reference_evidence_unchanged",
          len(pre.get("docReferenceHashes", {})) == 4 and not doc_changed,
          {"diffs": doc_changed})

    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "openpyxl", "python-docx",
                        "docx2python", "tkinter", "PyQt", "PySide", "scipy", "numpy"]

    def scan_imports(base, allowed_std, allowed_first_party, forbid_first):
        bad, hits = [], []
        for fp in sorted((ROOT / base).rglob("*.py")):
            text = fp.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(fp))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        top = a.name.split(".")[0]
                        if top in forbid_first:
                            bad.append((str(fp.relative_to(ROOT)), a.name))
                        elif top not in allowed_std and top not in allowed_first_party:
                            bad.append((str(fp.relative_to(ROOT)), a.name))
                elif isinstance(node, ast.ImportFrom):
                    if node.level > 0:
                        continue
                    top = (node.module or "").split(".")[0]
                    if top in forbid_first:
                        bad.append((str(fp.relative_to(ROOT)), node.module))
                    elif top not in allowed_std and top not in allowed_first_party:
                        bad.append((str(fp.relative_to(ROOT)), node.module))
            for tok in forbidden_tokens:
                if tok in text:
                    hits.append((str(fp.relative_to(ROOT)), tok))
        return bad, hits

    bad_ed, hits_ed = scan_imports(
        "editors/document",
        {"__future__", "base64", "copy", "hashlib", "json", "math", "re", "struct", "zlib"},
        {"editors"}, {"workers", "core", "shell", "hosts", "adapters"})
    check("B05_document_editor_stdlib_only_no_worker_core_ui",
          not bad_ed and not hits_ed, {"badImports": bad_ed, "forbiddenHits": hits_ed})
    bad_ad, hits_ad = scan_imports(
        "adapters/doc_formats",
        {"__future__", "base64", "hashlib", "io", "json", "re", "zipfile"},
        {"adapters"}, {"editors", "workers", "core", "shell", "hosts"})
    check("B06_docx_adapter_stdlib_only_no_editor_core_ui",
          not bad_ad and not hits_ad, {"badImports": bad_ad, "forbiddenHits": hits_ad})
    fs_imports = []
    for base in ["editors/document", "adapters/doc_formats"]:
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
    check("B07_no_direct_filesystem_imports_in_document_editor_adapter", not fs_imports, fs_imports)
    errors = {e["code"] for e in json.loads((ROOT / "contracts/errors.json").read_text(encoding="utf-8"))["errors"]}
    used = {"invalid_request", "invalid_command", "not_found", "validation_failed",
            "unsupported_format", "unsupported_capability", "read_only", "idempotency_conflict"}
    check("B08_error_codes_exist_in_frozen_contract", used.issubset(errors), sorted(used - errors))
    caps = capabilities()
    check("B09_docx_capabilities_mark_external_word_reopen_unverified",
          caps.get("formats", {}).get("docx", {}).get("level") == "minimal-ooxml-subset"
          and "unverified" in caps.get("externalWordReopen", "")
          and caps.get("noEngineSdk") is True,
          {"externalWordReopen": caps.get("externalWordReopen")})
    return {"contractsCompared": len(expected), "protectedCompared": len(pre.get("protectedTreeHashes", {}))}


# =========================================================================
# F01: text/styles/hierarchy, Chinese input, cross-page paste, pagination
# =========================================================================
def run_f01(schema):
    s = DocumentSession("doc-f01", page_capacity=8)
    # style hierarchy validation
    h3 = s.resolve_style("Heading3")
    h1 = s.resolve_style("Heading1")
    cap = s.resolve_style("Caption")
    style_ok = (h3["chain"] == ["Normal", "Heading1", "Heading2", "Heading3"]
                and h3["level"] == 3 and h3["fontSize"] == 12 and h3["bold"] is True
                and h1["level"] == 1 and h1["fontSize"] == 16
                and h3["fontSize"] < h1["fontSize"] and h1["keepWithNext"] is True
                and cap["italic"] is True)
    custom = s.define_style("Subhead", based_on="Heading2", font_size=13.5, italic=True)
    cyc1 = s.define_style("LoopA", based_on="Normal")
    cyc2 = s.define_style("LoopB", based_on="LoopA")
    cyc3 = s.define_style("LoopA", based_on="LoopB")
    check("F01_01_style_hierarchy_resolution_and_cycle_rejection",
          style_ok and custom.get("ok")
          and s.resolve_style("Subhead")["basedOn"] == "Heading2"
          and s.resolve_style("Subhead")["fontSize"] == 13.5
          and cyc1.get("ok") and cyc2.get("ok") and cyc3.get("ok") is False
          and "LoopA" in s.styles and s.styles["LoopA"]["basedOn"] == "Normal",
          {"h3Chain": h3["chain"], "h3Level": h3["level"], "cycleError": cyc3.get("error", {}).get("code")})
    # Chinese input + insertion at cursor + undo/redo
    p = s.insert_paragraph("实验记录 2026", "Normal")
    pid = p["result"]["blockId"]
    s.set_cursor(pid, len("实验记录"))
    ins = s.insert_text("：中文输入测试")
    text1 = s.paragraph_text(pid)
    u = s.undo()
    text_undo = s.paragraph_text(pid)
    r = s.redo()
    text_redo = s.paragraph_text(pid)
    check("F01_02_chinese_text_insert_cursor_undo_redo",
          ins.get("ok") and text1 == "实验记录：中文输入测试 2026"
          and u.get("ok") and text_undo == "实验记录 2026"
          and r.get("ok") and text_redo == text1,
          {"text": text1, "undoText": text_undo})
    badstyle = s.insert_paragraph("x", "NoSuchStyle")
    check("F01_03_invalid_style_rejected",
          badstyle.get("ok") is False and badstyle["error"]["code"] == "invalid_request",
          {"error": badstyle.get("error", {}).get("code")})
    # style changes + paragraph order
    s.insert_paragraph("标题段落", "Title")
    s.insert_paragraph("一级标题", "Heading1")
    s.insert_paragraph("二级标题", "Heading2")
    s.insert_paragraph("正文段落", "Normal")
    h2_id = [x["id"] for x in s.paragraph_texts() if x["text"] == "二级标题"][0]
    setst = s.set_paragraph_style(h2_id, "Heading3")
    texts = [x["text"] for x in s.paragraph_texts()]
    check("F01_04_paragraph_styles_order_and_style_change",
          setst.get("ok") and texts[-4:] == ["标题段落", "一级标题", "二级标题", "正文段落"]
          and s.paragraph_texts()[-2]["style"] == "Heading3"
          and s.resolve_style(s.paragraph_texts()[-4]["style"])["level"] == 0,
          {"order": texts[-4:], "style": s.paragraph_texts()[-2]["style"]})
    # split paragraph preserves style & content order
    s.set_cursor(pid, 4)
    sp = s.split_paragraph(pid, 4)
    check("F01_05_split_paragraph_preserves_style_and_order",
          sp.get("ok") and s.paragraph_text(pid) == "实验记录"
          and s.paragraph_text(sp["result"]["secondBlockId"]) == "：中文输入测试 2026"
          and s.paragraph_texts()[0]["style"] == "Normal",
          {"first": s.paragraph_text(pid), "second": s.paragraph_text(sp["result"]["secondBlockId"])})
    # heading keepWithNext legal pagination
    k = DocumentSession("doc-keep", page_capacity=6)
    ids = []
    for i in range(5):
        ids.append(k.insert_paragraph(f"填充段落{i}", "Normal")["result"]["blockId"])
    head = k.insert_paragraph("方法标题", "Heading1")["result"]["blockId"]
    follow = k.insert_paragraph("标题后的正文首行", "Normal")["result"]["blockId"]
    lay = k.layout()
    spans = lay["blockSpans"]
    check("F01_06_heading_keep_with_next_not_orphaned",
          spans[head]["startPage"] == spans[follow]["startPage"]
          and spans[head]["startPage"] == 2
          and all(len(pg["items"]) > 0 for pg in lay["pages"]),
          {"headPage": spans[head]["startPage"], "followPage": spans[follow]["startPage"],
           "pages": lay["pageCount"]})
    # cross-page copy/paste including page break; undo restores layout and content
    x = DocumentSession("doc-xpage", page_capacity=5)
    ids = [x.insert_paragraph("甲段", "Normal")["result"]["blockId"],
           x.insert_paragraph("乙段", "Heading2")["result"]["blockId"],
           x.insert_page_break()["result"]["blockId"],
           x.insert_paragraph("跨页后的丙段", "Normal")["result"]["blockId"],
           x.insert_paragraph("丁段", "Normal")["result"]["blockId"]]
    before_texts = [t["text"] for t in x.paragraph_texts()]
    before_layout = x.layout()
    cp = x.copy_range(ids[0], ids[4])
    pasted = x.paste_blocks_after(ids[4], cp.get("blocks") or [])
    after_texts = [t["text"] for t in x.paragraph_texts()]
    after_layout = x.layout()
    inserted_ids = pasted["result"]["insertedBlockIds"]
    pasted_styles = [x.paragraph_texts()[i]["style"] for i in range(len(x.paragraph_texts()))
                     if x.paragraph_texts()[i]["id"] in inserted_ids]
    undo = x.undo()
    undo_texts = [t["text"] for t in x.paragraph_texts()]
    undo_layout = x.layout()
    check("F01_07_cross_page_paste_preserves_content_breaks_styles_and_undo",
          cp.get("ok") and pasted.get("ok") and len(inserted_ids) == 5
          and after_texts == before_texts + before_texts
          and "Normal" in pasted_styles and "Heading2" in pasted_styles
          and after_layout["pageCount"] > before_layout["pageCount"]
          and all(len(pg["items"]) > 0 for pg in after_layout["pages"])
          and undo.get("ok") and undo_texts == before_texts
          and undo_layout["pageCount"] == before_layout["pageCount"],
          {"beforePages": before_layout["pageCount"], "afterPages": after_layout["pageCount"],
           "undoPages": undo_layout["pageCount"], "inserted": len(inserted_ids)})
    # explicit page breaks never produce blank pages (including at top/consecutive)
    pb = DocumentSession("doc-pb", page_capacity=5)
    pb.insert_paragraph("第一页内容", "Normal")
    pb.insert_page_break()
    pb.insert_paragraph("第二页内容", "Normal")
    pb.insert_page_break()
    pb.insert_paragraph("第三页内容", "Normal")
    pb_top = DocumentSession("doc-pbtop", page_capacity=5)
    pb_top.insert_page_break()
    pb_top.insert_paragraph("页首分页后正文", "Normal")
    check("F01_08_page_breaks_legal_no_blank_pages",
          pb.page_count() == 3 and pb_top.page_count() == 1
          and all(len(pg["items"]) > 0 for pg in pb.layout()["pages"])
          and len(pb_top.layout()["pages"][0]["items"]) == 1,
          {"pages3": pb.page_count(), "topPages": pb_top.page_count()})
    # delete block + undo
    d = DocumentSession("doc-del", page_capacity=6)
    a = d.insert_paragraph("待删除段", "Normal")["result"]["blockId"]
    d.insert_paragraph("保留段", "Normal")
    d.add_comment(a, "删除后批注应清理", "审阅者", "R")
    deleted = d.delete_block(a)
    check("F01_09_delete_block_removes_attached_comment_and_undo_restores",
          deleted.get("ok") and d.paragraph_texts()[0]["text"] == "保留段"
          and d.comments == [] and d.undo().get("ok")
          and d.paragraph_texts()[0]["text"] == "待删除段"
          and len(d.comments) == 1,
          {"commentsAfterDelete": len(d.comments)})
    EXTRAS["f01"] = {
        "styleChain": h3["chain"], "styleLevels": {"Heading1": h1["level"], "Heading3": h3["level"]},
        "chineseText": text1, "split": ["实验记录", "：中文输入测试 2026"],
        "keepWithNext": {"headingPage": spans[head]["startPage"],
                         "followingPage": spans[follow]["startPage"],
                         "pageCount": lay["pageCount"]},
        "crossPagePaste": {"beforePages": before_layout["pageCount"],
                           "afterPages": after_layout["pageCount"],
                           "undoPages": undo_layout["pageCount"],
                           "insertedBlocks": inserted_ids, "texts": after_texts},
    }
    return s


# =========================================================================
# F02: dynamic/frozen fields, precision, locate, stale/refresh, reopen
# =========================================================================
def run_f02(schema):
    ps, r1 = prism_session()
    doc = DocumentSession("doc-f02")
    doc.insert_paragraph("统计结果：", "Normal")
    intro_id = doc.paragraph_texts()[0]["id"]
    b1 = field_binding(r1)
    inserted = doc.insert_field(b1, field_name="pValue", label="P", in_paragraph_id=intro_id)
    fid = inserted["result"]["fieldId"]
    disp = doc.field_display(fid)
    loc = doc.locate_field(fid)
    para_text = doc.paragraph_text(intro_id)
    check("F02_01_inline_dynamic_field_precision_11_decimals_and_source_metadata",
          inserted.get("ok") and disp.get("ok")
          and disp["display"] == "P = 0.02131164113"
          and disp["dynamic"] is True and disp["frozen"] is False and disp["stale"] is False
          and close(disp["value"], r1["values"]["pValue"])
          and disp["bindingVersion"] == r1["resultVersion"]
          and disp["precision"]["decimals"] == 11
          and para_text == "统计结果：P = 0.02131164113"
          and loc["locate"]["sourceRefs"] == ["Raw!B2:B4", "Raw!C2:C4"]
          and loc["locate"]["inputVersion"] == r1["resultVersion"]
          and loc["locate"]["inputDigest"] == r1["inputDigest"]
          and loc["locate"]["method"] == "ttest_independent_two_sample"
          and loc["locate"]["parameters"]["equal_variance"] is True,
          {"display": disp.get("display"), "locate": loc.get("locate")})
    frozen = doc.freeze_field(fid)
    fid_frz = frozen["result"]["fieldId"]
    disp_frz = doc.field_display(fid_frz)
    loc_frz = doc.locate_field(fid_frz)
    check("F02_02_frozen_field_keeps_source_version_and_marked_display",
          frozen.get("ok")
          and disp_frz["display"] == "P = 0.02131164113（冻结副本，来源 r1）"
          and disp_frz["frozen"] is True and disp_frz["dynamic"] is False
          and disp_frz["stale"] is False and close(disp_frz["value"], r1["values"]["pValue"])
          and loc_frz["locate"]["frozen"] is True
          and loc_frz["locate"]["inputVersion"] == "r1",
          {"display": disp_frz.get("display"), "frozen": disp_frz.get("frozen")})
    # edit source B4 -> r2; publish marks dynamic stale; old value must not masquerade
    edit = ps.set_cell("B", 4, "6")
    r2 = ps.result_public()
    pub = doc.publish_source(source_payload(ps))
    stale_disp = doc.field_display(fid)
    stale_para = doc.paragraph_text(intro_id)
    stale_loc = doc.locate_field(fid)
    frz_after_pub = doc.field_display(fid_frz)
    check("F02_03_source_change_marks_dynamic_field_stale_without_showing_old_value",
          edit.get("ok") and pub.get("ok") and stale_disp["stale"] is True
          and stale_disp["display"] == "P = [待刷新：绑定 r1，源 r2]"
          and stale_disp["value"] is None and "0.02131164113" not in stale_disp["display"]
          and "0.02131164113" not in stale_para
          and stale_loc["locate"]["stale"] is True
          and stale_loc["locate"]["pendingVersion"] == "r2"
          and stale_loc["locate"]["inputVersion"] == "r1"
          and frz_after_pub["display"] == "P = 0.02131164113（冻结副本，来源 r1）",
          {"staleDisplay": stale_disp.get("display"), "staleValue": stale_disp.get("value"),
           "para": stale_para})
    ref = doc.refresh_dynamic()
    fresh = doc.field_display(fid)
    fresh_loc = doc.locate_field(fid)
    frz_now = doc.field_display(fid_frz)
    check("F02_04_refresh_dynamic_updates_value_version_and_locate_precision",
          ref.get("ok") and ref["fieldsUpdated"] and
          any(x["fieldId"] == fid and x["fromVersion"] == "r1" and x["toVersion"] == "r2"
              for x in ref["fieldsUpdated"])
          and fresh["stale"] is False
          and fresh["display"] == "P = 0.28786413473"
          and close(fresh["value"], r2["values"]["pValue"])
          and fresh["bindingVersion"] == r2["resultVersion"]
          and doc.paragraph_text(intro_id) == "统计结果：P = 0.28786413473"
          and fresh_loc["locate"]["inputVersion"] == r2["resultVersion"]
          and fresh_loc["locate"]["inputDigest"] == r2["inputDigest"]
          and fresh_loc["locate"]["sourceRefs"] == ["Raw!B2:B4", "Raw!C2:C4"]
          and frz_now["display"] == "P = 0.02131164113（冻结副本，来源 r1）"
          and close(frz_now["value"], r1["values"]["pValue"]),
          {"display": fresh.get("display"), "locate": fresh_loc.get("locate")})
    # undo source -> r3 values r1; refresh dynamic again; frozen stays r1
    undo_src = ps.undo()
    r3 = ps.result_public()
    doc.publish_source(source_payload(ps))
    doc.refresh_dynamic()
    after_undo = doc.field_display(fid)
    frz_final = doc.field_display(fid_frz)
    check("F02_05_source_undo_refresh_restores_dynamic_value_frozen_unchanged",
          undo_src.get("ok") and after_undo["stale"] is False
          and after_undo["display"] == "P = 0.02131164113"
          and close(after_undo["value"], r1["values"]["pValue"])
          and after_undo["bindingVersion"] == r3["resultVersion"]
          and close(frz_final["value"], r1["values"]["pValue"])
          and frz_final["bindingVersion"] == "r1"
          and frz_final["display"] == "P = 0.02131164113（冻结副本，来源 r1）",
          {"dynamicVersion": after_undo.get("bindingVersion"),
           "frozenVersion": frz_final.get("bindingVersion")})
    # reopen snapshot preserves dynamic/frozen behavior, stale state and locators
    snap = doc.to_snapshot()
    reopened = DocumentSession.from_snapshot(snap)
    ro_dyn = reopened.field_display(fid)
    ro_frz = reopened.field_display(fid_frz)
    ro_loc = reopened.locate_field(fid)
    check("F02_06_reopen_preserves_dynamic_frozen_fields_and_locators",
          ro_dyn["display"] == "P = 0.02131164113"
          and ro_dyn["bindingVersion"] == r3["resultVersion"]
          and ro_frz["display"] == "P = 0.02131164113（冻结副本，来源 r1）"
          and ro_frz["frozen"] is True
          and ro_loc["locate"]["sourceRefs"] == ["Raw!B2:B4", "Raw!C2:C4"]
          and reopened.paragraph_text(intro_id) == "统计结果：P = 0.02131164113",
          {"dynamic": ro_dyn.get("display"), "frozen": ro_frz.get("display")})
    # frozen field still readable/unchanged after reopen + source publish/refresh
    doc2 = reopened
    ps2, _ = prism_session()
    ps2.set_cell("B", 4, "6")
    doc2.publish_source(source_payload(ps2))
    doc2.refresh_dynamic()
    check("F02_07_reopened_frozen_field_readable_after_new_source_update",
          doc2.field_display(fid_frz)["display"] == "P = 0.02131164113（冻结副本，来源 r1）"
          and doc2.field_display(fid)["display"] == "P = 0.28786413473"
          and doc2.locate_field(fid_frz)["locate"]["inputVersion"] == "r1"
          and doc2.locate_field(fid)["locate"]["inputVersion"] == "r2",
          {"frozen": doc2.field_display(fid_frz)["display"],
           "dynamic": doc2.field_display(fid)["display"]})
    EXTRAS["f02"] = {
        "dynamicR1": {"display": "P = 0.02131164113", "value": r1["values"]["pValue"],
                      "version": r1["resultVersion"], "digest": r1["inputDigest"]},
        "stale": {"display": "P = [待刷新：绑定 r1，源 r2]", "value": None},
        "dynamicR2": {"display": "P = 0.28786413473", "value": r2["values"]["pValue"],
                      "version": r2["resultVersion"], "digest": r2["inputDigest"]},
        "frozen": {"display": "P = 0.02131164113（冻结副本，来源 r1）",
                   "value": r1["values"]["pValue"], "version": "r1"},
        "locate": fresh_loc["locate"],
        "afterUndo": {"display": after_undo["display"], "version": after_undo["bindingVersion"]},
    }
    return doc


# =========================================================================
# F03: dynamic/frozen graph images, caption/bookmark, export images
# =========================================================================
def run_f03(schema):
    ps, r1 = prism_session()
    doc = DocumentSession("doc-f03")
    gb1 = graph_binding(ps)
    ins = doc.insert_graph(gb1, caption_title="两组均值")
    img_dyn = ins["result"]["blockId"]
    dyn0 = doc.graph_images()[0]
    png0 = base64.b64decode(doc._find_block(img_dyn)[1]["pngBase64"])
    info0 = png_info(png0)
    check("F03_01_dynamic_graph_insert_caption_bookmark_and_png",
          ins.get("ok") and ins["result"]["caption"] == "图 1 两组均值"
          and ins["result"]["bookmark"] == "fig_1" and ins["result"]["figureNumber"] == 1
          and dyn0["kind"] == "dynamic" and dyn0["frozen"] is False and dyn0["stale"] is False
          and dyn0["bindingVersion"] == r1["resultVersion"]
          and dyn0["inputDigest"] == r1["inputDigest"]
          and dyn0["pngSha256"] == info0["sha256"]
          and info0["width"] == 96 and info0["height"] == 64
          and [round(s["mean"], 3) for s in dyn0["series"]] == [2.0, 5.0],
          {"caption": ins["result"].get("caption"), "figure": ins["result"].get("figureNumber"),
           "png": info0, "means": [s["mean"] for s in dyn0["series"]]})
    fr = doc.freeze_graph_image(img_dyn)
    img_frz = fr["result"]["blockId"]
    grap = doc.graph_images()
    check("F03_02_frozen_copy_separate_caption_bookmark_and_same_bytes",
          fr.get("ok") and fr["result"]["caption"] == "图 2 两组均值（冻结副本，来源 r1）"
          and fr["result"]["bookmark"] == "fig_2" and fr["result"]["figureNumber"] == 2
          and len(grap) == 2 and grap[1]["frozen"] is True
          and grap[1]["pngSha256"] == grap[0]["pngSha256"]
          and doc.bookmarks() == ["fig_1", "fig_2"],
          {"captions": [g["caption"] for g in grap], "bookmarks": doc.bookmarks()})
    # publish source edit r2: dynamic stale placeholder, frozen unchanged
    ps.set_cell("B", 4, "6")
    doc.publish_source(source_payload(ps))
    stale_imgs = doc.graph_images()
    pub_dyn = stale_imgs[0]
    pub_frz = stale_imgs[1]
    stale_png = doc.effective_image_png(doc._find_block(img_dyn)[1])
    check("F03_03_source_change_marks_dynamic_image_stale_frozen_unchanged",
          pub_dyn["stale"] is True and "待刷新" in pub_dyn["caption"]
          and png_info(stale_png)["sha256"] != pub_dyn["pngSha256"]
          and pub_frz["stale"] is False
          and pub_frz["pngSha256"] == dyn0["pngSha256"]
          and pub_frz["bindingVersion"] == "r1"
          and pub_frz["caption"] == "图 2 两组均值（冻结副本，来源 r1）"
          and [round(s["mean"], 3) for s in pub_frz["series"]] == [2.0, 5.0],
          {"dynamicStale": pub_dyn["stale"], "dynamicCaption": pub_dyn["caption"],
           "frozenSha": pub_frz["pngSha256"][:12]})
    ref = doc.refresh_dynamic()
    upd = doc.graph_images()
    check("F03_04_refresh_dynamic_updates_graph_version_and_png_preserving_frozen",
          ref.get("ok") and upd[0]["stale"] is False
          and upd[0]["bindingVersion"] == "r2" and upd[0]["kind"] == "dynamic"
          and upd[0]["inputDigest"] != upd[1]["inputDigest"]
          and upd[0]["pngSha256"] != upd[1]["pngSha256"]
          and upd[0]["pngSha256"] != dyn0["pngSha256"]
          and [round(s["mean"], 3) for s in upd[0]["series"]] == [3.0, 5.0]
          and upd[0]["series"][0]["points"][2]["value"] == 6
          and upd[1]["frozen"] is True and upd[1]["pngSha256"] == dyn0["pngSha256"]
          and upd[1]["bindingVersion"] == "r1"
          and [round(s["mean"], 3) for s in upd[1]["series"]] == [2.0, 5.0],
          {"dynamic": {"version": upd[0]["bindingVersion"], "sha": upd[0]["pngSha256"][:12],
                        "means": [s["mean"] for s in upd[0]["series"]]},
           "frozen": {"version": upd[1]["bindingVersion"], "sha": upd[1]["pngSha256"][:12],
                      "means": [s["mean"] for s in upd[1]["series"]]}})
    ps.undo()
    doc.publish_source(source_payload(ps))
    doc.refresh_dynamic()
    after_undo = doc.graph_images()
    check("F03_05_undo_source_refresh_restores_dynamic_graph_frozen_still_r1",
          after_undo[0]["bindingVersion"] == "r3"
          and after_undo[0]["pngSha256"] not in (dyn0["pngSha256"], upd[0]["pngSha256"])
          and [round(s["mean"], 3) for s in after_undo[0]["series"]] == [2.0, 5.0]
          and after_undo[1]["bindingVersion"] == "r1"
          and after_undo[1]["pngSha256"] == dyn0["pngSha256"]
          and after_undo[1]["caption"] == "图 2 两组均值（冻结副本，来源 r1）",
          {"dynamic": {"version": after_undo[0]["bindingVersion"],
                       "sha": after_undo[0]["pngSha256"][:12],
                       "means": [s["mean"] for s in after_undo[0]["series"]]},
           "frozen": {"version": after_undo[1]["bindingVersion"],
                      "sha": after_undo[1]["pngSha256"][:12]}})
    # export DOCX preserves both visible images; re-open adapter sees 2 PNGs
    ser = serialize_snapshot(doc.export_snapshot(), "docx")
    ok_zip = False
    media_ok = False
    if ser.get("ok"):
        try:
            with zipfile.ZipFile(io.BytesIO(ser["bytes"])) as zf:
                names = zf.namelist()
                media = sorted(n for n in names if n.startswith("word/media/"))
                docxml = zf.read("word/document.xml").decode("utf-8")
                ok_zip = (len(media) == 2 and docxml.count("<w:drawing>") == 2
                          and docxml.count("r:embed=") == 2)
                media_bytes = {n: zf.read(n) for n in media}
                dyn_png = doc.effective_image_png(doc._find_block(img_dyn)[1])
                frz_png = doc.effective_image_png(doc._find_block(img_frz)[1])
                media_ok = (sorted(media_bytes.values()) == sorted([dyn_png, frz_png])
                            and all(b.startswith(b"\x89PNG") for b in media_bytes.values()))
        except Exception:
            ok_zip = media_ok = False
    op = open_bytes(ser.get("bytes", b""), "docx", "F03.docx") if ser.get("ok") else {}
    imgs_open = [b for b in (op.get("snapshot") or {}).get("blocks", []) if b.get("type") == "image"]
    check("F03_06_docx_export_contains_two_visible_png_images_and_reopens",
          ser.get("ok") and ok_zip and media_ok and op.get("ok") and len(imgs_open) == 2
          and all(b.get("imageSha256") in {g["pngSha256"] for g in after_undo} for b in imgs_open)
          and any("冻结副本" in b.get("caption", "") for b in imgs_open),
          {"parts": [p for p in ser.get("parts", []) if "media" in p],
           "reopenedImages": [(b.get("caption"), b.get("imageSha256", "")[:10]) for b in imgs_open]})
    bad = doc.insert_graph({"sourceId": "x", "resultVersion": "r1", "inputDigest": "sha256:x"})
    check("F03_07_invalid_graph_binding_rejected",
          bad.get("ok") is False and bad["error"]["code"] == "invalid_request",
          {"error": bad.get("error", {}).get("code")})
    EXTRAS["f03"] = {
        "dynamicInitial": {"caption": "图 1 两组均值", "bookmark": "fig_1",
                           "pngSha256": dyn0["pngSha256"], "version": "r1",
                           "means": [s["mean"] for s in dyn0["series"]]},
        "frozen": {"caption": "图 2 两组均值（冻结副本，来源 r1）", "bookmark": "fig_2",
                   "pngSha256": dyn0["pngSha256"], "version": "r1",
                   "means": [s["mean"] for s in dyn0["series"]]},
        "dynamicR2": {"caption": upd[0]["caption"], "pngSha256": upd[0]["pngSha256"],
                      "version": "r2", "means": [s["mean"] for s in upd[0]["series"]]},
        "dynamicUndoR3": {"pngSha256": after_undo[0]["pngSha256"], "version": "r3",
                          "means": [s["mean"] for s in after_undo[0]["series"]]},
        "docxMedia": [p for p in ser.get("parts", []) if "media" in p],
        "graphPublicSample": {"dynamic": after_undo[0], "frozen": after_undo[1]},
    }
    return doc


# =========================================================================
# Q06: report with graph, Chinese, header, comment, cross-page table; DOCX
# =========================================================================
def build_report(ps, r1):
    doc = DocumentSession("doc-q06", page_capacity=14)
    doc.set_header("实验档案工作站 · S1 合成报告（页眉）", "Header")
    doc.insert_paragraph("实验档案科研工作站 S1 报告", "Title", bookmark="title")
    doc.insert_paragraph("本报告为合成测试样例，不含任何真实实验内容。", "Normal")
    method = doc.insert_paragraph("方法：对 Raw!B2:B4 与 Raw!C2:C4 做独立双样本双侧等方差 t 检验。", "Normal",
                                  bookmark="methods")["result"]["blockId"]
    doc.insert_paragraph("方法说明", "Heading1")
    doc.insert_paragraph("统计显著性由 P 值字段动态引用。", "Heading2", bookmark="results")
    doc.insert_paragraph("统计结果：", "Normal")
    p_text = [b for b in doc.paragraph_texts() if b["text"] == "统计结果："][0]["id"]
    fid = doc.insert_field(field_binding(r1), field_name="pValue", label="P",
                           in_paragraph_id=p_text)["result"]["fieldId"]
    doc.insert_field(field_binding(r1), frozen=True, field_name="pValue", label="P")
    doc.insert_graph(graph_binding(ps), caption_title="两组均值（动态）")
    doc.insert_graph(graph_binding(ps), frozen=True, caption_title="两组均值")
    rows = [["组别", "数值"]] + [[f"B{i}", str(i)] for i in range(1, 13)] + [["C1", "4"], ["C2", "5"], ["C3", "6"]]
    doc.insert_table(rows, caption_title="原始数据表", header_row=True)
    doc.add_comment(method, "请核对检验方法与排除项。", "审稿人甲", "甲")
    doc.add_comment(p_text, "P 值字段需能双击定位到 Raw!B2:B4。", "审稿人乙", "乙")
    return doc, fid, method, p_text


def run_q06(schema):
    ps, r1 = prism_session()
    doc, fid, method_id, p_text = build_report(ps, r1)
    lay = doc.layout()
    fig_nums = [b["figureNumber"] for b in doc.blocks if b["type"] == "image"]
    bookmarks = doc.bookmarks()
    valid_bm, dup_bm = doc.validate_bookmarks()
    texts = [t["text"] for t in doc.paragraph_texts()]
    check("Q06_01_report_structure_order_styles_figures_bookmarks",
          texts[0] == "实验档案科研工作站 S1 报告" and "本报告为合成测试样例，不含任何真实实验内容。" in texts
          and any("统计结果：P = 0.02131164113" == t for t in texts)
          and "P = 0.02131164113（冻结副本，来源 r1）" in texts
          and fig_nums == [1, 2] and valid_bm and not dup_bm
          and {"title", "methods", "results", "fig_1", "fig_2", "tbl_1"}.issubset(set(bookmarks))
          and doc.paragraph_order()[0]["style"] == "Title"
          and doc.resolve_style("Heading2")["basedOn"] == "Heading1"
          and doc.resolve_style("Heading2")["level"] == 2
          and doc.header["text"].startswith("实验档案工作站") and len(doc.comments) == 2,
          {"figures": fig_nums, "bookmarks": bookmarks, "pages": lay["pageCount"],
           "comments": len(doc.comments)})
    check("Q06_02_cross_page_table_splits_and_pages_nonempty",
          len(lay["tableSplits"]) >= 1
          and lay["tableSplits"][0]["tableId"] == "t1"
          and lay["tableSplits"][0]["endPage"] > lay["tableSplits"][0]["startPage"]
          and len(lay["tableSplits"][0]["pageRows"]) >= 2
          and lay["pageCount"] >= 2
          and all(len(pg["items"]) > 0 for pg in lay["pages"]),
          {"pageCount": lay["pageCount"], "tableSplits": lay["tableSplits"]})
    # internal reopen: structure, pages, figure numbers, bookmarks, styles, fields
    snap = doc.to_snapshot()
    re = DocumentSession.from_snapshot(snap)
    rel = re.layout()
    check("Q06_03_internal_reopen_matches_order_pages_figures_bookmarks_styles",
          [t["text"] for t in re.paragraph_texts()] == texts
          and re.paragraph_order() == doc.paragraph_order()
          and rel["pageCount"] == lay["pageCount"]
          and rel["tableSplits"] == lay["tableSplits"]
          and [b["figureNumber"] for b in re.blocks if b["type"] == "image"] == fig_nums
          and re.bookmarks() == bookmarks
          and re.header == doc.header and re.comments == doc.comments
          and re.styles == doc.styles
          and [b.get("rows") for b in re.blocks if b["type"] == "table"]
          == [b.get("rows") for b in doc.blocks if b["type"] == "table"]
          and re.field_display(fid)["display"] == "P = 0.02131164113",
          {"reopenPages": rel["pageCount"], "reopenBookmarks": re.bookmarks()})
    # frozen objects readable after reopen; update source r2, dynamic updates, frozen stays
    ps.set_cell("B", 4, "6")
    re.publish_source(source_payload(ps))
    re.refresh_dynamic()
    dyn_f = re.field_display(fid)
    frozen_fids = [k for k, v in re.fields.items() if v.get("frozen")]
    frz_f = re.field_display(frozen_fids[0])
    imgs = re.graph_images()
    check("Q06_04_reopened_frozen_objects_readable_and_separate_after_update",
          dyn_f["display"] == "P = 0.28786413473" and dyn_f["bindingVersion"] == "r2"
          and frz_f["display"] == "P = 0.02131164113（冻结副本，来源 r1）"
          and frz_f["bindingVersion"] == "r1"
          and imgs[0]["bindingVersion"] == "r2"
          and [round(s["mean"], 3) for s in imgs[0]["series"]] == [3.0, 5.0]
          and imgs[1]["frozen"] is True and imgs[1]["bindingVersion"] == "r1"
          and [round(s["mean"], 3) for s in imgs[1]["series"]] == [2.0, 5.0]
          and imgs[1]["pngSha256"] != imgs[0]["pngSha256"]
          and re.locate_field(frozen_fids[0])["locate"]["inputVersion"] == "r1"
          and re.locate_field(fid)["locate"]["inputVersion"] == "r2",
          {"dynamicField": dyn_f["display"], "frozenField": frz_f["display"],
           "images": [(i["caption"], i["bindingVersion"], i["pngSha256"][:10]) for i in imgs]})
    # DOCX export structure and part-level checks
    exported = re.export_snapshot()
    ser = serialize_snapshot(exported, "docx")
    parts = {}
    zip_ok = False
    docxml = styles_xml = hdr_xml = comments_xml = rels_xml = ""
    if ser.get("ok"):
        with zipfile.ZipFile(io.BytesIO(ser["bytes"])) as zf:
            parts = {n: zf.read(n) for n in zf.namelist()}
            docxml = parts.get("word/document.xml", b"").decode("utf-8", "replace")
            styles_xml = parts.get("word/styles.xml", b"").decode("utf-8", "replace")
            hdr_xml = parts.get("word/header1.xml", b"").decode("utf-8", "replace")
            comments_xml = parts.get("word/comments.xml", b"").decode("utf-8", "replace")
            rels_xml = parts.get("word/_rels/document.xml.rels", b"").decode("utf-8", "replace")
            zip_ok = True
    required = ["[Content_Types].xml", "_rels/.rels", "word/document.xml", "word/styles.xml",
                "word/header1.xml", "word/comments.xml", "word/media/image1.png",
                "word/media/image2.png"]
    png_hashes = {n: png_info(parts[n])["sha256"] for n in
                  ["word/media/image1.png", "word/media/image2.png"]} if all(n in parts for n in
                  ["word/media/image1.png", "word/media/image2.png"]) else {}
    img_hashes = [img["pngSha256"] for img in re.graph_images()]
    check("Q06_05_docx_zip_parts_required_images_and_visible_drawings",
          ser.get("ok") and zip_ok and all(p in parts for p in required)
          and len([n for n in parts if n.startswith("word/media/")]) == 2
          and sorted(png_hashes.values()) == sorted(img_hashes)
          and docxml.count("<w:drawing>") == 2 and docxml.count("r:embed=") == 2
          and 'Target="media/image1.png"' in rels_xml and 'Target="media/image2.png"' in rels_xml,
          {"parts": sorted(parts), "mediaHashes": png_hashes,
           "imageBlockHashes": img_hashes})
    bookmark_hits = {name: (f'w:name="{name}"' in docxml) for name in bookmarks}
    check("Q06_06_docx_xml_structure_chinese_styles_header_comments_bookmarks_table",
          ser.get("ok") and "实验档案科研工作站 S1 报告" in docxml
          and "方法：对 Raw!B2:B4 与 Raw!C2:C4 做独立双样本双侧等方差 t 检验。" in docxml
          and "P = 0.28786413473" in docxml
          and "P = 0.02131164113（冻结副本，来源 r1）" in docxml
          and 'w:val="Title"' in docxml and 'w:val="Heading1"' in docxml
          and 'w:val="Heading2"' in docxml and 'w:val="Caption"' in docxml
          and "图 1 两组均值（动态）" in docxml
          and "图 2 两组均值（冻结副本，来源 r1）" in docxml
          and "表 1 原始数据表" in docxml
          and all(bookmark_hits.values())
          and docxml.count("<w:tr>") == 16 and "<w:tblHeader/>" in docxml
          and "commentReference" in docxml and "commentRangeStart" in docxml
          and "实验档案工作站 · S1 合成报告（页眉）" in hdr_xml
          and "审稿人甲" in comments_xml and "请核对检验方法与排除项。" in comments_xml
          and "审稿人乙" in comments_xml and "P 值字段需能双击定位到 Raw!B2:B4。" in comments_xml
          and 'w:styleId="Heading2"' in styles_xml and 'w:basedOn w:val="Heading1"' in styles_xml,
          {"bookmarksInDocx": bookmark_hits, "rows": docxml.count("<w:tr>"),
           "hasChinese": "实验档案科研工作站 S1 报告" in docxml})
    # adapter re-read structure
    op = open_bytes(ser.get("bytes", b""), "docx", "Q06-report.docx") if ser.get("ok") else {}
    osnap = op.get("snapshot") or {}
    op_paras = [b.get("text") for b in osnap.get("blocks", []) if b.get("type") == "paragraph"]
    op_imgs = [b for b in osnap.get("blocks", []) if b.get("type") == "image"]
    op_tbls = [b for b in osnap.get("blocks", []) if b.get("type") == "table"]
    op_style = osnap.get("styles", {}).get("Heading2", {})
    check("Q06_07_adapter_read_docx_structure_roundtrip",
          op.get("ok") and osnap.get("header", {}).get("text", "").startswith("实验档案工作站")
          and len(osnap.get("comments", [])) == 2
          and {c.get("author") for c in osnap.get("comments", [])} == {"审稿人甲", "审稿人乙"}
          and "实验档案科研工作站 S1 报告" in op_paras
          and "方法：对 Raw!B2:B4 与 Raw!C2:C4 做独立双样本双侧等方差 t 检验。" in op_paras
          and len(op_imgs) == 2 and len(op_tbls) == 1
          and len(op_tbls[0]["rows"]) == 16 and op_tbls[0]["headerRow"] is True
          and op_style.get("basedOn") == "Heading1"
          and {"title", "methods", "results", "fig_1", "fig_2", "tbl_1"}.issubset(set(osnap.get("bookmarks", [])))
          and all(i.get("imageSha256") in img_hashes for i in op_imgs),
          {"paragraphs": len(op_paras), "images": len(op_imgs), "tables": len(op_tbls),
           "comments": osnap.get("comments"), "bookmarks": osnap.get("bookmarks")})
    # opaque unknown part preserved on read/write; explicit rejection of unsupported features
    opaque_payload = b"OPAQUE-CUSTOM-PART-1234567890\x00\x01"
    opaque_ok = False
    if ser.get("ok"):
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(ser["bytes"]), "r") as zi, zipfile.ZipFile(buf, "w") as zo:
            for info in zi.infolist():
                zo.writestr(info.filename, zi.read(info.filename))
            zo.writestr("word/custom/opaque.bin", opaque_payload)
        injected = buf.getvalue()
        o1 = open_bytes(injected, "docx", "opaque.docx")
        pres = o1.get("preservedParts") or {}
        o2 = serialize_snapshot(o1.get("snapshot"), "docx", preserved_parts=pres) if o1.get("ok") else {}
        part_after = None
        if o2.get("ok"):
            with zipfile.ZipFile(io.BytesIO(o2["bytes"])) as zf:
                part_after = zf.read("word/custom/opaque.bin") if "word/custom/opaque.bin" in zf.namelist() else None
        opaque_ok = (o1.get("ok") and "word/custom/opaque.bin" in pres
                     and base64.b64decode(pres["word/custom/opaque.bin"]) == opaque_payload
                     and any(w.get("code") == "opaque_part_preserved" for w in o1.get("warnings", []))
                     and part_after == opaque_payload)
    check("Q06_08_unknown_docx_parts_preserved_opaque_roundtrip",
          opaque_ok, {"opaquePartPreserved": opaque_ok})
    # unsupported format / macros / tracked changes / malformed
    badpdf = open_bytes(b"%PDF-1.4", "pdf")
    baddoc = open_bytes(b"x", "doc")
    malformed = open_bytes(b"not a zip", "docx")
    macro_ok = rev_ok = False
    if ser.get("ok"):
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(ser["bytes"]), "r") as zi, zipfile.ZipFile(buf, "w") as zo:
            for info in zi.infolist():
                zo.writestr(info.filename, zi.read(info.filename))
            zo.writestr("word/vbaProject.bin", b"macro")
        m = open_bytes(buf.getvalue(), "docx")
        macro_ok = (m.get("ok") is False and m["error"]["code"] == "unsupported_capability"
                    and m["error"]["details"].get("feature") == "macros")
        buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(ser["bytes"]), "r") as zi, zipfile.ZipFile(buf, "w") as zo:
            for info in zi.infolist():
                data = zi.read(info.filename)
                if info.filename == "word/document.xml":
                    data = data.replace(b"<w:body>",
                                        b'<w:body><w:ins w:id="1" w:author="x"><w:r><w:t>x</w:t></w:r></w:ins>', 1)
                zo.writestr(info.filename, data)
        rv = open_bytes(buf.getvalue(), "docx")
        rev_ok = (rv.get("ok") is False and rv["error"]["code"] == "unsupported_capability"
                  and rv["error"]["details"].get("feature") == "tracked_insertions")
    check("Q06_09_unsupported_formats_macros_tracked_changes_malformed_rejected",
          badpdf.get("ok") is False and badpdf["error"]["code"] == "unsupported_format"
          and baddoc.get("ok") is False and baddoc["error"]["code"] == "unsupported_format"
          and malformed.get("ok") is False and malformed["error"]["code"] == "invalid_request"
          and macro_ok and rev_ok
          and not vdef(schema, "ErrorResponse", badpdf)
          and not vdef(schema, "ErrorResponse", malformed),
          {"pdf": badpdf.get("error", {}).get("code"),
           "malformed": malformed.get("error", {}).get("code"),
           "macro": macro_ok, "tracked": rev_ok})
    EXTRAS["q06"] = {
        "report": {"title": "实验档案科研工作站 S1 报告",
                   "paragraphCount": len(texts), "pageCount": lay["pageCount"],
                   "figureNumbers": fig_nums, "bookmarks": bookmarks,
                   "comments": doc.comments, "header": doc.header["text"],
                   "tableRows": 16, "tableSplits": lay["tableSplits"]},
        "reopen": {"pages": rel["pageCount"], "bookmarks": re.bookmarks(),
                   "dynamicField": dyn_f["display"], "frozenField": frz_f["display"],
                   "images": [(i["caption"], i["bindingVersion"], i["pngSha256"])
                              for i in imgs]},
        "docx": {"parts": sorted(parts), "pngHashes": png_hashes,
                 "xmlLevel": "structure/part-level only; external Word/WPS reopen unverified",
                 "capabilities": capabilities()},
    }
    return doc, re


# =========================================================================
# STORE-01 hooks for document snapshots
# =========================================================================
def run_store(schema, workdir: Path):
    import tempfile
    base = Path(tempfile.mkdtemp(prefix="doc-store-", dir=str(workdir)))
    original = base / "original" / "S1-report.docmodel.json"
    original.parent.mkdir(parents=True, exist_ok=True)
    ps, r1 = prism_session()
    doc = DocumentSession("doc-store")
    doc.set_header("存储页眉")
    doc.insert_paragraph("存储测试 中文正文", "Title")
    fid = doc.insert_field(field_binding(r1), field_name="pValue", label="P")["result"]["fieldId"]
    doc.insert_field(field_binding(r1), frozen=True, field_name="pValue", label="P")
    doc.insert_graph(graph_binding(ps), caption_title="两组均值")
    doc.add_comment("p1", "保存批注", "审阅者", "R")
    text = doc.snapshot_json()
    original.write_text(text, encoding="utf-8")
    orig_hash = sha_file(original)
    sandbox = base / "sandbox"
    store = ProjectStore(sandbox, clock=lambda: "2026-12-16T10:00:00Z")
    reg = store.register_asset("original/S1-report.docmodel.json", content=text,
                               format=DOC_SCHEMA, fingerprint=orig_hash, title="S1 report",
                               asset_id="asset:doc:store")
    gs = DocumentSession.open_from_store(store, "asset:doc:store")
    check("ST01_open_document_from_store_restores_fields_comments_header_graph",
          reg.get("ok") and gs.header["text"] == "存储页眉"
          and len(gs.comments) == 1 and gs.comments[0]["text"] == "保存批注"
          and gs.field_display(fid)["display"] == "P = 0.02131164113"
          and len(gs.graph_images()) == 1 and gs.bookmarks() == ["fig_1"]
          and store.ORIGINAL_WRITE_ENABLED is False,
          {"header": gs.header.get("text"), "comments": len(gs.comments),
           "bookmarks": gs.bookmarks()})
    gs.set_cursor("p1", len(gs.paragraph_text("p1")))
    gs.insert_text("：草稿保存")
    draft = gs.persist_draft()
    check("ST02_document_draft_persisted_sandbox_only",
          draft.get("ok") and draft.get("draftRev") == 1 and sha_file(original) == orig_hash
          and sorted(p.name for p in base.iterdir()) == ["original", "sandbox"],
          {"draftRev": draft.get("draftRev")})
    store2 = ProjectStore(sandbox, clock=lambda: "2026-12-16T10:00:01Z")
    gs2 = DocumentSession.resume_from_store(store2, gs.store_session_id)
    commit = gs2.commit_to_store("idem-doc-q06-1")
    replay = gs2.commit_to_store("idem-doc-q06-1")
    gate = store2.attempt_original_write("asset:doc:store", "nope")
    check("ST03_resume_draft_commit_idempotent_original_write_closed",
          gs2.paragraph_text("p1") == "存储测试 中文正文：草稿保存"
          and gs2.field_display(fid)["display"] == "P = 0.02131164113"
          and commit.get("ok") and commit.get("committedRevision") == "r2"
          and replay.get("ok") and replay.get("idempotentReplay") is True
          and gate.get("ok") is False and gate["error"]["code"] == "read_only"
          and gate["error"]["reason"] == "original_write_disabled"
          and not vdef(schema, "ErrorResponse", gate)
          and sha_file(original) == orig_hash,
          {"commit": commit.get("committedRevision"),
           "replay": replay.get("idempotentReplay"),
           "gate": gate.get("error", {}).get("code")})
    EXTRAS["store"] = {"commit": commit.get("committedRevision"),
                       "replay": replay.get("idempotentReplay"),
                       "originalHashUnchanged": sha_file(original) == orig_hash,
                       "logTypes": [json.loads(l)["type"] for l in
                                    (sandbox / "tx" / "log.jsonl").read_text(encoding="utf-8").splitlines()]}
    return store2


def run_fix_docver(schema):
    """FIX-DOCVER-01 regression: reopen version_counter must not regress document_version."""
    ps, r1 = prism_session()
    doc = DocumentSession("doc-fixdocver")
    doc.insert_paragraph("FIX-DOCVER-01 报告", "Title", bookmark="title")
    intro = doc.insert_paragraph("统计结果：", "Normal")["result"]["blockId"]
    fid = doc.insert_field(field_binding(r1), field_name="pValue", label="P",
                           in_paragraph_id=intro)["result"]["fieldId"]
    doc.insert_graph(graph_binding(ps), caption_title="两组均值")
    before_version = doc.document_version
    before_seq = int(before_version.lstrip("r"))
    before_counter = doc.version_counter
    snap = doc.to_snapshot()
    reopened = DocumentSession.from_snapshot(snap)
    snap15 = dict(snap)
    snap15["version"] = "r15"
    reopened15 = DocumentSession.from_snapshot(snap15)
    legacy = dict(snap)
    legacy.pop("version", None)
    reopened_legacy = DocumentSession.from_snapshot(legacy)
    check("FIXDOC_01_from_snapshot_restores_version_counter_from_version",
          before_seq >= 4 and before_counter == before_seq
          and reopened.document_version == before_version
          and reopened.version_counter == before_seq
          and reopened15.document_version == "r15" and reopened15.version_counter == 15
          and reopened_legacy.document_version == "r1"
          and reopened_legacy.version_counter == 1,
          {"beforeVersion": before_version, "beforeCounter": before_counter,
           "reopenedCounter": reopened.version_counter,
           "r15Counter": reopened15.version_counter,
           "legacy": [reopened_legacy.document_version, reopened_legacy.version_counter]})
    ps.set_cell("B", 4, "6")
    payload = source_payload(ps)
    pub = reopened.publish_source(payload)
    pub_version = reopened.document_version
    pub_seq = int(pub_version.lstrip("r"))
    field_stale = reopened.field_display(fid)
    imgs = reopened.graph_images()
    check("FIXDOC_02_reopened_publish_source_version_increments_no_regression",
          pub.get("ok") and pub_seq == before_seq + 1 and pub_seq > before_seq
          and reopened.version_counter == pub_seq
          and pub.get("documentVersion") == pub_version
          and field_stale.get("stale") is True and field_stale.get("value") is None
          and field_stale.get("display") == "P = [待刷新：绑定 r1，源 r2]"
          and len(imgs) == 1 and imgs[0]["stale"] is True,
          {"baseVersion": before_version, "publishVersion": pub_version,
           "returnedVersion": pub.get("documentVersion"),
           "versionCounter": reopened.version_counter,
           "fieldDisplay": field_stale.get("display"),
           "graphStale": imgs[0]["stale"] if imgs else None})
    ref = reopened.refresh_dynamic()
    ref_version = reopened.document_version
    ref_seq = int(ref_version.lstrip("r"))
    field_fresh = reopened.field_display(fid)
    imgs2 = reopened.graph_images()
    check("FIXDOC_03_reopened_refresh_dynamic_version_continues_monotonic",
          ref.get("ok") and ref_seq == pub_seq + 1 and ref_seq > pub_seq > before_seq
          and reopened.version_counter == ref_seq
          and ref.get("documentVersion") == ref_version
          and field_fresh.get("stale") is False
          and field_fresh.get("display") == "P = 0.28786413473"
          and field_fresh.get("bindingVersion") == "r2"
          and close(field_fresh.get("value"), ps.result_public()["values"]["pValue"])
          and len(imgs2) == 1 and imgs2[0]["stale"] is False
          and imgs2[0]["bindingVersion"] == "r2",
          {"publishVersion": pub_version, "refreshVersion": ref_version,
           "returnedVersion": ref.get("documentVersion"),
           "versionCounter": reopened.version_counter,
           "versionSequence": [before_version, pub_version, ref_version],
           "fieldDisplay": field_fresh.get("display"),
           "fieldVersion": field_fresh.get("bindingVersion")})
    EXTRAS["fix_docver"] = {
        "beforeVersion": before_version, "beforeCounter": before_counter,
        "reopenedCounter": reopened.version_counter,
        "r15SnapshotCounter": reopened15.version_counter,
        "legacySnapshot": [reopened_legacy.document_version, reopened_legacy.version_counter],
        "publishVersion": pub_version, "refreshVersion": ref_version,
        "versionSequence": [before_version, pub_version, ref_version],
        "fieldAfterPublish": field_stale.get("display"),
        "fieldAfterRefresh": field_fresh.get("display"),
    }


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
    run_f01(schema)
    run_f02(schema)
    run_f03(schema)
    run_q06(schema)
    run_store(schema, workdir)
    run_fix_docver(schema)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MOD-F", "contractVersion": "1.0.0",
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "F01 text/style/cross-page paste; F02 dynamic/frozen fields; F03 dynamic/frozen graph DOCX export; Q06 report DOCX structure; STORE hooks",
        "results": RESULTS,
    }
    (out_dir / "02-document-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "03-f01-text-style-pagination.json").write_text(
        json.dumps({"task": "MOD-F", "scenario": "F01 text/styles/cross-page paste/pagination",
                    "result": EXTRAS["f01"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "04-f02-dynamic-fields.json").write_text(
        json.dumps({"task": "MOD-F", "scenario": "F02 dynamic/frozen P field, stale/refresh, locate, reopen",
                    "result": EXTRAS["f02"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "05-f03-graph-images.json").write_text(
        json.dumps({"task": "MOD-F", "scenario": "F03 dynamic/frozen graph images, captions, DOCX media",
                    "result": EXTRAS["f03"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "06-q06-report-docx.json").write_text(
        json.dumps({"task": "MOD-F", "scenario": "Q06 report Chinese/header/comment/cross-page table/figures/bookmarks/styles + DOCX structure",
                    "result": EXTRAS["q06"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "07-store-hooks.json").write_text(
        json.dumps({"task": "MOD-F", "scenario": "STORE-01 snapshot hooks", "result": EXTRAS["store"]},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "08-fix-docver.json").write_text(
        json.dumps({"task": "FIX-DOCVER-01",
                    "scenario": "reopen restores version_counter; publish/refresh monotonic document_version",
                    "result": EXTRAS["fix_docver"]},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY MOD-F pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
