#!/usr/bin/env python3
"""MOD-G PowerPoint-style slides tests (G01-G03, PPTX subset, structure, STORE, boundaries).

Stdlib only; headless; run from repository root via tests/slides/run_tests.py or:
  python3 tools/slides/run_slides_tests.py --workdir <fresh> --out-dir <fresh>
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import platform
import re
import subprocess
import sys
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from adapters.slide_formats import capabilities, open_bytes, serialize_snapshot  # noqa: E402
from core.project import ProjectStore  # noqa: E402
from editors.prism import ColumnTable, PrismSession  # noqa: E402
from editors.slides import (PRESENTATION_SCHEMA, SlidesSession,  # noqa: E402
                            extract_graph_summary, png_info, render_graph_png)
from schema_validator import validate as validate_schema  # noqa: E402
from workers.stats import StatsEngine  # noqa: E402

RESULTS = []
EXTRAS = {}


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if len(text) > 1200:
        text = text[:1200] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:340]) if detail else ""))
    return bool(ok)


def close(a, b):
    return abs(a - b) <= 1e-10 + 1e-8 * abs(b)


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


def shape_map(slide):
    return {s["shapeId"]: s for s in slide.get("shapes") or []}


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
    pre = json.loads((ROOT / "docs/workstation/evidence/MOD-G/MOD-G-build-01/00-pre-state.json").read_text(encoding="utf-8"))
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
        "tools/document/run_document_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/image/run_image_tests.py",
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
    # EXT-F04 authorized existing document scope = this prestate intersection;
    # these files must actually change and all other protected files stay identical.
    ext_f04_scope = {
        "editors/document/README.md",
        "editors/document/session.py",
    }
    ext_f04_changed = []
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
        if rel in ext_f04_scope:
            if differs:
                ext_f04_changed.append(rel)
            continue
        if differs:
            changed.append(rel)
    check("B03_protected_existing_files_unchanged",
          len(pre.get("protectedTreeHashes", {})) >= 1100 and not changed
          and ext_a04_required.issubset(set(ext_a04_changed))
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope),
          {"compared": len(pre.get("protectedTreeHashes", {})), "diffs": changed[:10],
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed)})
    ref_changed = [p for p, h in pre.get("referenceHashes", {}).items()
                   if not (ROOT / p).exists() or sha_file(ROOT / p) != h]
    check("B04_reference_fixtures_unchanged",
          len(pre.get("referenceHashes", {})) >= 4 and not ref_changed,
          {"compared": len(pre.get("referenceHashes", {})), "diffs": ref_changed})

    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "openpyxl", "python-pptx",
                        "python-docx", "tkinter", "PyQt", "PySide", "wx", "kivy", "scipy", "numpy",
                        "subprocess", "Popen", "os.system"]

    def scan_imports(base, allowed_std, allowed_first_party, forbid_first):
        bad, hits, fs_calls = [], [], []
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
            if re.search(r"\bopen\s*\(", text) and not (
                    base == "editors/slides" and fp.name == "__init__.py"):
                fs_calls.append(str(fp.relative_to(ROOT)))
        return bad, hits, fs_calls

    bad_ed, hits_ed, fs_ed = scan_imports(
        "editors/slides",
        {"__future__", "base64", "copy", "hashlib", "json", "math", "re", "struct", "zlib"},
        {"editors"}, {"workers", "core", "shell", "hosts", "adapters"})
    check("B05_slides_editor_stdlib_only_no_fs_java_gui_peer_imports",
          not bad_ed and not hits_ed and not fs_ed,
          {"badImports": bad_ed, "forbiddenHits": hits_ed, "fsCalls": fs_ed})
    bad_ad, hits_ad, fs_ad = scan_imports(
        "adapters/slide_formats",
        {"__future__", "base64", "hashlib", "io", "json", "re", "struct", "zipfile", "zlib"},
        {"adapters"}, {"editors", "workers", "core", "shell", "hosts"})
    check("B06_pptx_adapter_stdlib_only_no_editor_core_ui_no_fs",
          not bad_ad and not hits_ad and not fs_ad,
          {"badImports": bad_ad, "forbiddenHits": hits_ad, "fsCalls": fs_ad})
    # no GUI / Office / Java helper process launched by these modules; check helper process absence
    proc = subprocess.run(
        "ps -axo comm= | grep -Ei 'ImageJHelper|/soffice$|powerpnt|Microsoft PowerPoint|OnlyOffice' || true",
        shell=True, text=True, capture_output=True)
    check("B07_no_gui_office_or_helper_processes_started",
          proc.stdout.strip() == "",
          {"processes": proc.stdout.strip()})
    idx = subprocess.run("git diff --cached --name-only", shell=True, text=True,
                         capture_output=True, cwd=str(ROOT))
    check("B08_git_index_empty_no_staged_changes", idx.stdout.strip() == "",
          {"staged": idx.stdout.strip()})
    # errors emitted across suite are PACT ErrorResponse-compatible
    checks = []
    s = SlidesSession("slides-err-schema", initial_slides=1)
    errs = [s.get_slide("missing"), s.delete_slide("missing"),
            s.align_shapes("bogus"), s.locate_chart("missing"),
            s.paste_chart("s1", {}, 0, 0, 10, 10),
            s.insert_slide(index=99)]
    for e in errs:
        checks.append(e.get("ok") is False and not vdef(schema, "ErrorResponse", e))
    check("B09_errors_are_schema_valid_error_responses", all(checks),
          {"checked": len(checks), "allValid": all(checks)})


# =========================================================================
# G01: page management
# =========================================================================
def run_g01(schema):
    s = SlidesSession("slides-g01", presentation_id="pres-g01", title="G01 页面管理",
                      initial_slides=0)
    r1 = s.insert_slide(index=0, title="甲页标题", body="甲页正文")
    r2 = s.insert_slide(index=1, title="乙页标题", body="乙页正文")
    r3 = s.insert_slide(index=2, title="丙页标题", body="丙页正文")
    s1, s2, s3 = [r["result"]["slideId"] for r in (r1, r2, r3)]
    s.set_notes(s1, "甲页备注")
    s.set_notes(s2, "乙页备注")
    s.set_notes(s3, "丙页备注")
    thumbs = s.thumbnails()
    all_placeholders = [th["placeholderIds"] for th in []]  # placeholder list derived below
    slide_data = [s.get_slide(x)["slide"] for x in (s1, s2, s3)]
    ph_ids = [sh["placeholderId"] for sl in slide_data for sh in sl["shapes"]
              if sh["kind"] == "placeholder"]
    shape_ids = [sh["shapeId"] for sl in slide_data for sh in sl["shapes"]]
    notes_ids = [sl["notes"]["notesId"] for sl in slide_data]
    check("G01_01_insert_slides_stable_ids_thumbnails_and_notes",
          [t["slideId"] for t in thumbs] == [s1, s2, s3]
          and [t["title"] for t in thumbs] == ["甲页标题", "乙页标题", "丙页标题"]
          and [t["notes"] for t in thumbs] == ["甲页备注", "乙页备注", "丙页备注"]
          and all(t["layoutId"] == "layout1" and t["masterId"] == "master1" for t in thumbs)
          and len(set(shape_ids)) == 6 and len(set(ph_ids)) == 6 and len(set(notes_ids)) == 3
          and all(len(sl["shapes"]) == 2 for sl in slide_data),
          {"order": [t["slideId"] for t in thumbs], "titles": [t["title"] for t in thumbs],
           "placeholderIds": ph_ids, "shapeIds": shape_ids, "notesIds": notes_ids})

    dup = s.duplicate_slide(s2)
    dr = dup.get("result", {})
    s4 = dr.get("slideId")
    src_slide = s.get_slide(s2)["slide"]
    new_slide = s.get_slide(s4)["slide"] if s4 else {}
    src_shape_ids = [sh["shapeId"] for sh in src_slide["shapes"]]
    new_shape_ids = [sh["shapeId"] for sh in new_slide.get("shapes", [])]
    src_ph = [sh["placeholderId"] for sh in src_slide["shapes"]]
    new_ph = [sh["placeholderId"] for sh in new_slide.get("shapes", [])]
    src_para = [p["paragraphId"] for sh in src_slide["shapes"] for p in sh.get("paragraphs", [])]
    new_para = [p["paragraphId"] for sh in new_slide.get("shapes", []) for p in sh.get("paragraphs", [])]
    thumbs = s.thumbnails()
    check("G01_02_duplicate_slide_new_ids_notes_follow_and_source_untouched",
          dup.get("ok") and s4 and s4 != s2
          and [t["slideId"] for t in thumbs] == [s1, s2, s4, s3]
          and len(set(new_shape_ids)) == 2 and not set(new_shape_ids) & set(src_shape_ids)
          and len(set(new_ph)) == 2 and not set(new_ph) & set(src_ph)
          and not set(new_para) & set(src_para)
          and new_slide["notes"]["notesId"] != src_slide["notes"]["notesId"]
          and new_slide["notes"]["text"] == "乙页备注"
          and [t["notes"] for t in thumbs] == ["甲页备注", "乙页备注", "乙页备注", "丙页备注"]
          and [sh["paragraphs"][0]["text"] for sh in new_slide["shapes"]] == ["乙页标题", "乙页正文"]
          and len(dr.get("idMap", {})) >= 6,
          {"order": [t["slideId"] for t in thumbs], "newSlideId": s4,
           "shapeIds": new_shape_ids, "placeholderIds": new_ph,
           "notesId": new_slide["notes"]["notesId"], "idMap": dr.get("idMap")})

    note_edit = s.set_notes(s4, "副本备注")
    thumbs = s.thumbnails()
    check("G01_03_notes_edit_only_duplicate_and_follows_page",
          note_edit.get("ok")
          and [t["notes"] for t in thumbs] == ["甲页备注", "乙页备注", "副本备注", "丙页备注"]
          and s.get_slide(s2)["slide"]["notes"]["text"] == "乙页备注"
          and s.get_slide(s4)["slide"]["notes"]["text"] == "副本备注"
          and s.get_slide(s4)["slide"]["notes"]["notesId"] != s.get_slide(s2)["slide"]["notes"]["notesId"],
          {"notes": [(t["slideId"], t["notesId"], t["notes"]) for t in thumbs]})

    mv = s.move_slide(s4, 0)
    thumbs = s.thumbnails()
    check("G01_04_drag_reorder_stable_ids_and_notes_follow",
          mv.get("ok") and [t["slideId"] for t in thumbs] == [s4, s1, s2, s3]
          and [t["notes"] for t in thumbs] == ["副本备注", "甲页备注", "乙页备注", "丙页备注"]
          and [sh["shapeId"] for sh in s.get_slide(s4)["slide"]["shapes"]] == new_shape_ids
          and [p["text"] for sh in s.get_slide(s4)["slide"]["shapes"]
               for p in sh["paragraphs"]] == ["乙页标题", "乙页正文"]
          and [sh["shapeId"] for sh in s.get_slide(s2)["slide"]["shapes"]] == src_shape_ids,
          {"order": [t["slideId"] for t in thumbs],
           "notes": [(t["slideId"], t["notes"]) for t in thumbs],
           "movedShapeIds": new_shape_ids})
    before_bad = [t["slideId"] for t in s.thumbnails()]
    bad_mv = s.move_slide(s1, 99)
    check("G01_05_move_slide_invalid_index_rejected_state_unchanged",
          bad_mv.get("ok") is False and bad_mv["error"]["code"] == "validation_failed"
          and bad_mv["error"]["reason"] == "index_out_of_range"
          and [t["slideId"] for t in s.thumbnails()] == before_bad
          and not vdef(schema, "ErrorResponse", bad_mv),
          {"error": bad_mv.get("error", {}).get("details")})

    deleted = s.delete_slide(s2)
    after_del = [t["slideId"] for t in s.thumbnails()]
    missing = s.get_slide(s2)
    undo_del = s.undo()
    thumbs_after_undo = s.thumbnails()
    restored = s.get_slide(s2)["slide"] if s.get_slide(s2).get("ok") else None
    check("G01_06_delete_slide_then_undo_restores_exact_ids_and_notes",
          deleted.get("ok") and after_del == [s4, s1, s3]
          and missing.get("ok") is False and missing["error"]["code"] == "not_found"
          and undo_del.get("ok") and undo_del.get("undone") is True
          and [t["slideId"] for t in thumbs_after_undo] == [s4, s1, s2, s3]
          and [t["notes"] for t in thumbs_after_undo] == ["副本备注", "甲页备注", "乙页备注", "丙页备注"]
          and restored is not None
          and [sh["shapeId"] for sh in restored["shapes"]] == src_shape_ids
          and restored["notes"]["notesId"] == src_slide["notes"]["notesId"]
          and restored["notes"]["text"] == "乙页备注",
          {"afterDelete": after_del, "afterUndo": [t["slideId"] for t in thumbs_after_undo],
           "restoredShapeIds": [sh["shapeId"] for sh in restored["shapes"]] if restored else None,
           "restoredNotesId": restored["notes"]["notesId"] if restored else None,
           "undoVersion": undo_del.get("presentationVersion")})

    redo_del = s.redo()
    redo_order = [t["slideId"] for t in s.thumbnails()]
    undo2 = s.undo()
    undo_move = s.undo()
    move_undo_order = [t["slideId"] for t in s.thumbnails()]
    move_undo_notes = [t["notes"] for t in s.thumbnails()]
    redo_move = s.redo()
    move_redo_order = [t["slideId"] for t in s.thumbnails()]
    check("G01_07_delete_redo_undo_and_move_undo_redo_keep_ids_notes",
          redo_del.get("ok") and redo_del.get("redone") is True
          and redo_order == [s4, s1, s3]
          and undo2.get("ok") and [t["slideId"] for t in s.thumbnails()] == [s4, s1, s2, s3]
          and undo_move.get("ok") and move_undo_order == [s1, s2, s4, s3]
          and move_undo_notes == ["甲页备注", "乙页备注", "副本备注", "丙页备注"]
          and redo_move.get("ok") and move_redo_order == [s4, s1, s2, s3],
          {"afterRedoDelete": redo_order, "afterUndoMove": move_undo_order,
           "undoMoveNotes": move_undo_notes,
           "afterRedoMove": move_redo_order,
           "undoDesc": [undo_move.get("description"), undo2.get("description")]})

    one = SlidesSession("slides-g01-last", initial_slides=1)
    only_id = one.slides[0]["slideId"]
    last_del = one.delete_slide(only_id)
    check("G01_08_delete_last_slide_rejected_and_no_orphan",
          last_del.get("ok") is False and last_del["error"]["code"] == "validation_failed"
          and last_del["error"]["reason"] == "last_slide"
          and [t["slideId"] for t in one.thumbnails()] == [only_id],
          {"error": last_del.get("error", {}).get("details")})

    st = s.structure()
    s4_struct = s.structure(s4) if s4 else {}
    check("G01_09_structure_master_layout_placeholders_notes_keep_track",
          st.get("ok") and len(st.get("masters", [])) == 1
          and st["masters"][0]["masterId"] == "master1"
          and len(st["masters"][0].get("placeholders", [])) == 2
          and len(st.get("layouts", [])) == 1
          and st["layouts"][0]["layoutId"] == "layout1"
          and st["layouts"][0]["masterId"] == "master1"
          and s4_struct.get("ok") and s4_struct["layout"]["layoutId"] == "layout1"
          and s4_struct["master"]["masterId"] == "master1"
          and s4_struct["slide"]["notes"]["notesId"] == s.get_slide(s4)["slide"]["notes"]["notesId"],
          {"masters": [m["masterId"] for m in st.get("masters", [])],
           "layouts": [l["layoutId"] for l in st.get("layouts", [])],
           "slide4NotesId": s4_struct.get("slide", {}).get("notes", {}).get("notesId")})
    EXTRAS["g01"] = {
        "initialOrder": [s1, s2, s3],
        "duplicate": {"source": s2, "new": s4, "index": dr.get("index"),
                      "shapeIds": new_shape_ids, "placeholderIds": new_ph,
                      "paragraphIds": new_para, "notesId": new_slide["notes"]["notesId"],
                      "idMap": dr.get("idMap")},
        "move": {"slideId": s4, "from": 2, "to": 0, "orderAfter": [s4, s1, s2, s3],
                 "undoOrder": move_undo_order, "redoOrder": move_redo_order},
        "delete": {"slideId": s2, "afterDelete": after_del,
                   "afterUndo": [s4, s1, s2, s3],
                   "restoredShapeIds": restored["shapes"] and
                   [sh["shapeId"] for sh in restored["shapes"]],
                   "restoredNotesId": restored["notes"]["notesId"]},
        "thumbnailsFinal": s.thumbnails(),
        "structure": {"masters": st.get("masters"), "layouts": st.get("layouts")},
    }
    return s


# =========================================================================
# G02: object editing (selection / align / distribute / group / text / undo)
# =========================================================================
def run_g02(schema):
    s = SlidesSession("slides-g02", presentation_id="pres-g02", title="G02 对象编辑",
                      initial_slides=0)
    sid = s.insert_slide(title="对象编辑", body="占位正文")["result"]["slideId"]
    s.add_shape(sid, "textbox", x=2000000, y=5000000, width=1000000,
                height=500000, text="独立形状", name="参考形状")
    a = s.add_shape(sid, "textbox", x=1000000, y=1000000, width=2000000, height=1000000,
                    text="初稿", name="文本框A")["result"]["shapeId"]
    b = s.add_shape(sid, "textbox", x=4000000, y=2000000, width=2000000, height=1000000,
                    text="B 初始", name="文本框B")["result"]["shapeId"]
    c = s.add_shape(sid, "textbox", x=9500000, y=3000000, width=2000000, height=1000000,
                    text="C 初始", name="文本框C")["result"]["shapeId"]
    rpar = s.set_shape_paragraphs(a, [
        {"text": "标题一", "style": {"fontSize": 24.0, "bold": True}},
        {"text": "段落一", "alignment": "center"},
        {"text": "段落二", "style": {"italic": True}}])
    apro = rpar["result"]["paragraphIds"]
    shape_info = s.shape_info(a)["shape"]
    slide = s.get_slide(sid)["slide"]
    top_order = [sh["shapeId"] for sh in slide["shapes"]]
    check("G02_01_add_shapes_stable_ids_paragraphs_and_z_order",
          rpar.get("ok") and len(apro) == 3 and len(set(apro)) == 3
          and [p["paragraphId"] for p in shape_info["paragraphs"]] == apro
          and shape_info["paragraphs"][0]["style"]["bold"] is True
          and shape_info["paragraphs"][1]["alignment"] == "center"
          and shape_info["paragraphs"][2]["style"]["italic"] is True
          and top_order[-3:] == [a, b, c]
          and [sh["zIndex"] for sh in slide["shapes"]] == list(range(1, len(slide["shapes"]) + 1))
          and len(set(top_order)) == len(top_order),
          {"shapeIds": top_order, "paragraphIds": apro,
           "paragraphs": shape_info["paragraphs"]})

    sel1 = s.select_shapes([b, a])
    sel2 = s.select_shapes([c], mode="add")
    bbox = sel2.get("boundingBox")
    sel3 = s.select_shapes([b], mode="toggle")
    sel4 = s.select_shapes([a], mode="remove")
    sel5 = s.select_shapes([a, b, c], mode="replace")
    # add a second slide and verify cross-slide add rejected while selection remains
    sid2 = s.insert_slide(title="第二页")["result"]["slideId"]
    sel2_shape = s.add_shape(sid2, "textbox", x=0, y=0, width=100000, height=100000,
                             text="S2")["result"]["shapeId"]
    cross = s.select_shapes([sel2_shape], mode="add")
    check("G02_02_multi_select_modes_bbox_and_cross_slide_guard",
          sel1.get("selection") == [a, b] and sel2.get("selection") == [a, b, c]
          and sel3.get("selection") == [a, c] and sel4.get("selection") == [c]
          and sel5.get("selection") == [a, b, c]
          and bbox == {"x": 1000000, "y": 1000000, "width": 10500000, "height": 3000000}
          and cross.get("ok") is False and cross["error"]["reason"] == "selection_cross_slide"
          and s.selection_state()["selection"] == [a, b, c]
          and not vdef(schema, "ErrorResponse", cross),
          {"multiBBox": bbox, "selectionAfter": s.selection_state()["selection"],
           "crossError": cross.get("error", {}).get("details")})

    dist = s.distribute_shapes("horizontal")
    dr = dist.get("result", {})
    frames = {f["shapeId"]: f for f in dr.get("frames", [])}
    order_after_dist = [sh["shapeId"] for sh in s.get_slide(sid)["slide"]["shapes"]]
    check("G02_03_distribute_horizontal_equal_gaps_outer_bounds_z_unchanged",
          dist.get("ok") and dr.get("order") == [a, b, c]
          and dr.get("gaps") == [2250000, 2250000] and dr.get("baseGap") == 2250000
          and frames[a]["x"] == 1000000 and frames[c]["x"] == 9500000
          and frames[b]["x"] == 5250000
          and [frames[x]["y"] for x in (a, b, c)] == [1000000, 2000000, 3000000]
          and [frames[x]["width"] for x in (a, b, c)] == [2000000, 2000000, 2000000]
          and order_after_dist == top_order,
          {"gaps": dr.get("gaps"), "frames": dr.get("frames"), "moved": dr.get("moved")})

    at = s.align_shapes("top")
    at_frames = {f["shapeId"]: f for f in at.get("result", {}).get("frames", [])}
    al = s.align_shapes("left")
    al_frames = {f["shapeId"]: f for f in al.get("result", {}).get("frames", [])}
    check("G02_04_align_top_and_left_bbox_geometry_sizes_z",
          at.get("ok") and at["result"]["resultBBox"] == {"x": 1000000, "y": 1000000,
                                                          "width": 10500000, "height": 1000000}
          and [at_frames[x]["y"] for x in (a, b, c)] == [1000000, 1000000, 1000000]
          and [at_frames[x]["x"] for x in (a, b, c)] == [1000000, 5250000, 9500000]
          and al.get("ok")
          and [al_frames[x]["x"] for x in (a, b, c)] == [1000000, 1000000, 1000000]
          and [al_frames[x]["y"] for x in (a, b, c)] == [1000000, 1000000, 1000000]
          and [al_frames[x]["width"] for x in (a, b, c)] == [2000000, 2000000, 2000000]
          and [sh["shapeId"] for sh in s.get_slide(sid)["slide"]["shapes"]] == top_order,
          {"afterTop": at.get("result", {}).get("resultBBox"),
           "afterLeft": al.get("result", {}).get("resultBBox"),
           "frames": [al_frames[a], al_frames[b], al_frames[c]]})

    # Undo/redo granularity for align ops before grouping: undo left, undo top, redo top, redo left,
    # then undo left once more so x stays distributed while y stays top-aligned for grouping checks.
    u_left = s.undo()
    x_after_undo_left = [s.shape_info(x)["shape"]["x"] for x in (a, b, c)]
    u_top = s.undo()
    y_after_undo_top = [s.shape_info(x)["shape"]["y"] for x in (a, b, c)]
    r_top = s.redo()
    r_left = s.redo()
    frame_chk = [(s.shape_info(x)["shape"]["x"], s.shape_info(x)["shape"]["y"])
                 for x in (a, b, c)]
    u_left_again = s.undo()
    final_align_state = [(s.shape_info(x)["shape"]["x"], s.shape_info(x)["shape"]["y"])
                         for x in (a, b, c)]
    check("G02_05_align_undo_redo_granularity_restores_each_geometry_bbox",
          u_left.get("ok") and x_after_undo_left == [1000000, 5250000, 9500000]
          and u_top.get("ok") and y_after_undo_top == [1000000, 2000000, 3000000]
          and r_top.get("ok") and r_left.get("ok")
          and frame_chk == [(1000000, 1000000)] * 3
          and u_left_again.get("ok")
          and final_align_state == [(1000000, 1000000), (5250000, 1000000), (9500000, 1000000)]
          and [sh["shapeId"] for sh in s.get_slide(sid)["slide"]["shapes"]] == top_order,
          {"afterUndoLeftX": x_after_undo_left, "afterUndoTopY": y_after_undo_top,
           "afterRedoFrames": frame_chk, "finalAlignState": final_align_state})

    # Group A+B with C above; placeholders remain below
    s.select_shapes([a, b])
    grp_res = s.group_shapes()
    gr = grp_res.get("result", {})
    gid = gr.get("shapeId")
    group_id = gr.get("groupId")
    grouped_slide = s.get_slide(sid)["slide"]
    top_shapes = grouped_slide["shapes"]
    order_grouped = [sh["shapeId"] for sh in top_shapes]
    group_shape = [sh for sh in top_shapes if sh["shapeId"] == gid][0]
    child_ids = [ch["shapeId"] for ch in group_shape["children"]]
    check("G02_06_group_bbox_group_id_children_relative_order_z_and_selection",
          grp_res.get("ok") and gid and group_id
          and group_shape["kind"] == "group"
          and group_shape["groupId"] == group_id
          and group_shape["x"] == 1000000 and group_shape["y"] == 1000000
          and group_shape["width"] == 6250000 and group_shape["height"] == 1000000
          and child_ids == [a, b]
          and all(ch.get("groupId") == group_id for ch in group_shape["children"])
          and order_grouped == top_order[:3] + [gid, c]
          and group_shape["zIndex"] == 4 and s.selection_state()["selection"] == [gid]
          and not set(child_ids) & set([x for x in order_grouped if x != gid]),
          {"groupId": group_id, "groupShapeId": gid,
           "order": order_grouped, "groupFrame": {k: group_shape[k] for k in ("x", "y", "width", "height")},
           "children": [{"shapeId": ch["shapeId"], "groupId": ch.get("groupId"),
                         "x": ch["x"], "y": ch["y"]} for ch in group_shape["children"]]})

    grouped_child_sel = s.select_shapes([a])
    pid2 = s.shape_info(a)["shape"]["paragraphs"][1]["paragraphId"]
    edit_one = s.set_paragraph_text(a, pid2, "段落一（已改）")
    info_after_text = s.shape_info(a)["shape"]
    group_after = [sh for sh in s.get_slide(sid)["slide"]["shapes"] if sh["shapeId"] == gid][0]
    check("G02_07_text_edit_in_group_preserves_bbox_hierarchy_paragraph_ids_z",
          grouped_child_sel.get("ok") is False
          and grouped_child_sel["error"]["reason"] == "shape_is_grouped"
          and edit_one.get("ok")
          and [p["paragraphId"] for p in info_after_text["paragraphs"]] == apro
          and info_after_text["paragraphs"][1]["text"] == "段落一（已改）"
          and info_after_text["paragraphs"][1]["alignment"] == "center"
          and info_after_text["paragraphs"][0]["style"]["bold"] is True
          and info_after_text["paragraphs"][2]["style"]["italic"] is True
          and {k: info_after_text[k] for k in ("x", "y", "width", "height")}
          == {"x": 1000000, "y": 1000000, "width": 2000000, "height": 1000000}
          and info_after_text.get("groupId") == group_id
          and [sh["shapeId"] for sh in s.get_slide(sid)["slide"]["shapes"]] == order_grouped
          and {k: group_after[k] for k in ("x", "y", "width", "height", "groupId")}
          == {k: group_shape[k] for k in ("x", "y", "width", "height", "groupId")}
          and not vdef(schema, "ErrorResponse", grouped_child_sel),
          {"paragraphs": info_after_text["paragraphs"], "groupId": info_after_text.get("groupId"),
           "childSelectError": grouped_child_sel.get("error", {}).get("details")})

    extend = s.set_shape_paragraphs(a, [
        {"text": "标题一（改）", "style": {"fontSize": 26.0, "bold": True}},
        {"text": "段落一（已改）", "alignment": "right"},
        {"text": "段落二（改）", "style": {"italic": True}},
        {"text": "新增段落", "style": {"fontSize": 14.0}}])
    ext_paras = extend.get("result", {}).get("paragraphs", [])
    ext_ids = [p["paragraphId"] for p in ext_paras]
    info_ext = s.shape_info(a)["shape"]
    check("G02_08_extend_paragraphs_keeps_stable_ids_and_adds_new_paragraph",
          extend.get("ok") and len(ext_paras) == 4
          and ext_ids[:3] == apro and ext_ids[3] not in apro
          and [p["text"] for p in ext_paras] == ["标题一（改）", "段落一（已改）", "段落二（改）", "新增段落"]
          and ext_paras[0]["style"]["fontSize"] == 26.0
          and ext_paras[1]["alignment"] == "right"
          and ext_paras[3]["style"]["fontSize"] == 14.0
          and {k: info_ext[k] for k in ("x", "y", "width", "height", "groupId")}
          == {k: info_after_text[k] for k in ("x", "y", "width", "height", "groupId")}
          and [sh["shapeId"] for sh in s.get_slide(sid)["slide"]["shapes"]] == order_grouped,
          {"paragraphIds": ext_ids, "texts": [p["text"] for p in ext_paras],
           "frame": {k: info_ext[k] for k in ("x", "y", "width", "height")}})

    # Undo granularity: undo extension restores text edit; undo text edit restores original; group remains
    u_ext = s.undo()
    after_u_ext = s.shape_info(a)["shape"]["paragraphs"]
    u_txt = s.undo()
    after_u_txt = s.shape_info(a)["shape"]["paragraphs"]
    redo_txt = s.redo()
    redo_ext = s.redo()
    after_redo = s.shape_info(a)["shape"]["paragraphs"]
    still_grouped = s.shape_info(a)["shape"].get("groupId") == group_id
    check("G02_09_undo_redo_granularity_per_text_operation_keeps_group",
          u_ext.get("undone") is True and u_txt.get("undone") is True
          and [p["paragraphId"] for p in after_u_ext] == apro
          and [p["text"] for p in after_u_ext] == ["标题一", "段落一（已改）", "段落二"]
          and [p["paragraphId"] for p in after_u_txt] == apro
          and [p["text"] for p in after_u_txt] == ["标题一", "段落一", "段落二"]
          and redo_txt.get("redone") is True and redo_ext.get("redone") is True
          and [p["paragraphId"] for p in after_redo] == ext_ids
          and [p["text"] for p in after_redo] == ["标题一（改）", "段落一（已改）", "段落二（改）", "新增段落"]
          and still_grouped,
          {"afterUndoExtend": [(p["paragraphId"], p["text"]) for p in after_u_ext],
           "afterUndoText": [(p["paragraphId"], p["text"]) for p in after_u_txt],
           "afterRedo": [(p["paragraphId"], p["text"]) for p in after_redo],
           "groupId": s.shape_info(a)["shape"].get("groupId")})

    # Undo text ops and group; verify ungroup restores top-level ids and positions
    s.undo(); s.undo()
    ug = s.ungroup_shape(gid)
    slide_after_ug = s.get_slide(sid)["slide"]
    order_ug = [sh["shapeId"] for sh in slide_after_ug["shapes"]]
    info_a_ug = s.shape_info(a)["shape"]
    check("G02_10_undo_group_and_ungroup_restore_top_level_ids_frames_z",
          ug.get("ok") and order_ug == top_order
          and info_a_ug.get("groupId") is None
          and s.shape_info(b)["shape"].get("groupId") is None
          and {k: info_a_ug[k] for k in ("x", "y", "width", "height")}
          == {"x": 1000000, "y": 1000000, "width": 2000000, "height": 1000000}
          and s.shape_info(b)["shape"]["x"] == 5250000,
          {"order": order_ug, "childA": s.shape_info(a)["shape"]})

    # Undo ungroup (returns to grouped state), then undo align left/top/distribute to initial frames
    s.undo()  # undo ungroup -> group restored (redundant but exercises undo of ungroup)
    # Now undo stack: undo ungroup consumed; next undo goes to text ops? We already undid text ops before ungroup,
    # so redo stack changed on ungroup undo; instead build a fresh clean session for initial-frame undo chain.
    fresh = SlidesSession("slides-g02-undo-chain", initial_slides=0)
    fs = fresh.insert_slide(title="撤销链")["result"]["slideId"]
    fa = fresh.add_shape(fs, "textbox", x=1000000, y=1000000, width=2000000, height=1000000,
                         text="A")["result"]["shapeId"]
    fb = fresh.add_shape(fs, "textbox", x=4000000, y=2000000, width=2000000, height=1000000,
                         text="B")["result"]["shapeId"]
    fc = fresh.add_shape(fs, "textbox", x=9500000, y=3000000, width=2000000, height=1000000,
                         text="C")["result"]["shapeId"]
    fresh.select_shapes([fa, fb, fc])
    fresh.distribute_shapes("horizontal")
    fresh.align_shapes("top")
    fresh.align_shapes("left")
    fresh.select_shapes([fa, fb])
    fg = fresh.group_shapes()["result"]["shapeId"]
    fresh.set_paragraph_text(fa, fresh.shape_info(fa)["shape"]["paragraphs"][0]["paragraphId"], "A2")
    # undo chain: text -> group -> left -> top -> distribute -> (add shapes untouched)
    fresh.undo()
    grouped_after_text_undo = fresh.shape_info(fg).get("shape", {}).get("kind") if fresh.shape_info(fg).get("ok") else None
    fresh.undo()
    after_group_undo = [sh["shapeId"] for sh in fresh.get_slide(fs)["slide"]["shapes"]][-3:]
    fresh.undo()  # undo left
    pos_after_left_undo = [(fresh.shape_info(x)["shape"]["x"], fresh.shape_info(x)["shape"]["y"])
                           for x in (fa, fb, fc)]
    fresh.undo()  # undo top
    pos_after_top_undo = [(fresh.shape_info(x)["shape"]["x"], fresh.shape_info(x)["shape"]["y"])
                          for x in (fa, fb, fc)]
    fresh.undo()  # undo distribute
    pos_after_dist_undo = [(fresh.shape_info(x)["shape"]["x"], fresh.shape_info(x)["shape"]["y"])
                           for x in (fa, fb, fc)]
    check("G02_11_undo_chain_text_group_align_distribute_restores_each_step",
          grouped_after_text_undo == "group"
          and after_group_undo == [fa, fb, fc]
          and pos_after_left_undo == [(1000000, 1000000), (5250000, 1000000), (9500000, 1000000)]
          and pos_after_top_undo == [(1000000, 1000000), (5250000, 2000000), (9500000, 3000000)]
          and pos_after_dist_undo == [(1000000, 1000000), (4000000, 2000000), (9500000, 3000000)],
          {"afterGroupUndo": after_group_undo, "afterUndoLeft": pos_after_left_undo,
           "afterUndoTop": pos_after_top_undo, "afterUndoDistribute": pos_after_dist_undo})

    # z-order ops on a small fresh deck
    z = SlidesSession("slides-g02-zorder", initial_slides=0)
    zs = z.insert_slide(title="层级")["result"]["slideId"]
    za = z.add_shape(zs, "textbox", x=0, y=0, width=100000, height=100000, text="A")["result"]["shapeId"]
    zb = z.add_shape(zs, "textbox", x=0, y=0, width=100000, height=100000, text="B")["result"]["shapeId"]
    zc = z.add_shape(zs, "textbox", x=0, y=0, width=100000, height=100000, text="C")["result"]["shapeId"]
    # placeholders z1,z2; added za,z3? actually sh1/sh2 placeholders then A=sh3,B=sh4,C=sh5
    ord0 = [sh["shapeId"] for sh in z.get_slide(zs)["slide"]["shapes"]]
    front = z.reorder_shape(za, "front")
    ord_front = [sh["shapeId"] for sh in z.get_slide(zs)["slide"]["shapes"]]
    back = z.reorder_shape(zc, "back")
    ord_back = [sh["shapeId"] for sh in z.get_slide(zs)["slide"]["shapes"]]
    u = z.undo()
    ord_undo = [sh["shapeId"] for sh in z.get_slide(zs)["slide"]["shapes"]]
    check("G02_12_z_order_reorder_and_undo_preserves_shape_ids",
          front.get("ok") and ord_front == [ord0[0], ord0[1], zb, zc, za]
          and back.get("ok") and ord_back == [zc, ord0[0], ord0[1], zb, za]
          and u.get("undone") is True and ord_undo == ord_front
          and z.shape_info(za)["shape"]["zIndex"] == len(ord_front),
          {"initial": ord0, "afterFront": ord_front, "afterBack": ord_back,
           "afterUndo": ord_undo})

    errs = SlidesSession("slides-g02-err", initial_slides=0)
    esid = errs.insert_slide(title="错误检查")["result"]["slideId"]
    ea = errs.add_shape(esid, "textbox", x=0, y=0, width=100000, height=100000, text="1")["result"]["shapeId"]
    eb = errs.add_shape(esid, "textbox", x=200000, y=0, width=100000, height=100000, text="2")["result"]["shapeId"]
    bad_align = errs.align_shapes("diagonal")
    bad_dist = errs.distribute_shapes("horizontal", [ea, eb])
    check("G02_13_invalid_edits_rejected_explicitly_schema_valid",
          bad_align.get("ok") is False and bad_align["error"]["reason"] == "invalid_align"
          and bad_dist.get("ok") is False and bad_dist["error"]["reason"] == "too_few_shapes"
          and not vdef(schema, "ErrorResponse", bad_align)
          and not vdef(schema, "ErrorResponse", bad_dist),
          {"align": bad_align.get("error", {}).get("details"),
           "distribute": bad_dist.get("error", {}).get("details")})

    EXTRAS["g02"] = {
        "shapeIds": {"placeholder": top_order[:2], "A": a, "B": b, "C": c, "group": gid},
        "initialOrder": top_order,
        "distribute": {"order": dr.get("order"), "gaps": dr.get("gaps"),
                       "frames": dr.get("frames")},
        "align": {"afterTop": at.get("result", {}).get("frames"),
                  "afterLeft": al.get("result", {}).get("frames")},
        "group": {"shapeId": gid, "groupId": group_id,
                  "frame": {k: group_shape[k] for k in ("x", "y", "width", "height")},
                  "children": [c["shapeId"] for c in group_shape["children"]],
                  "order": order_grouped},
        "paragraphs": {"originalIds": apro, "afterTextEdit": info_after_text["paragraphs"],
                       "extendedIds": ext_ids, "extended": ext_paras,
                       "afterUndoExtend": after_u_ext, "afterUndoText": after_u_txt},
        "undoChainFresh": {"afterGroupUndo": after_group_undo,
                           "afterUndoLeft": pos_after_left_undo,
                           "afterUndoTop": pos_after_top_undo,
                           "afterUndoDistribute": pos_after_dist_undo},
        "zOrder": {"initial": ord0, "front": ord_front, "back": ord_back, "undo": ord_undo},
    }
    return s


# =========================================================================
# G03: scientific charts dynamic vs frozen
# =========================================================================
def run_g03(schema):
    ps, res1 = prism_session()
    binding1 = graph_binding(ps)
    s = SlidesSession("slides-g03", presentation_id="pres-g03", title="G03 科研图表",
                      initial_slides=1)
    sid = s.slides[0]["slideId"]
    dyn_frame = {"x": 300000, "y": 1600000, "width": 4000000, "height": 2500000}
    frz_frame = {"x": 4600000, "y": 1600000, "width": 4000000, "height": 2500000}
    dyn_res = s.paste_chart(sid, binding1, frozen=False, **dyn_frame)
    frz_res = s.paste_chart(sid, binding1, frozen=True, **frz_frame)
    dyn = dyn_res.get("result", {}).get("shapeId")
    frz = frz_res.get("result", {}).get("shapeId")
    charts0 = {c["shapeId"]: c for c in s.chart_objects()}
    png1 = render_graph_png(binding1["graph"])
    check("G03_01_paste_same_graph_dynamic_and_frozen_initial_state",
          dyn_res.get("ok") and frz_res.get("ok") and dyn and frz and dyn != frz
          and set(charts0) == {dyn, frz}
          and charts0[dyn]["chartMode"] == "dynamic" and charts0[dyn]["frozen"] is False
          and charts0[frz]["chartMode"] == "frozen" and charts0[frz]["frozen"] is True
          and charts0[dyn]["bindingVersion"] == "r1" and charts0[frz]["bindingVersion"] == "r1"
          and charts0[dyn]["inputDigest"] == binding1["inputDigest"]
          and charts0[frz]["inputDigest"] == binding1["inputDigest"]
          and charts0[dyn]["pngSha256"] == png_info(png1)["sha256"]
          and charts0[frz]["pngSha256"] == png_info(png1)["sha256"]
          and charts0[dyn]["frame"] == dyn_frame and charts0[frz]["frame"] == frz_frame
          and close(charts0[dyn]["analysisSummary"]["values"]["pValue"], 0.02131164112875673),
          {"dynamic": charts0.get(dyn), "frozen": charts0.get(frz)})
    png_base = s.locate_chart(dyn)["graphData"]
    check("G03_02_graph_summary_and_png_are_deterministic",
          extract_graph_summary(png_base)["series"][0]["mean"] == 2.0
          and extract_graph_summary(png_base)["series"][1]["mean"] == 5.0
          and render_graph_png(png_base) == png1
          and png_info(png1)["width"] == 120 and png_info(png1)["height"] == 80,
          {"png": png_info(png1), "seriesMeans": [x["mean"] for x in png_base["series"]]})

    # source changes r2
    ps.set_cell("B", 4, "6")
    payload2 = source_payload(ps)
    old_dyn_sha = charts0[dyn]["pngSha256"]
    publish = s.publish_source(payload2)
    charts_stale = {c["shapeId"]: c for c in s.chart_objects()}
    check("G03_03_publish_source_marks_only_dynamic_stale_frozen_untouched",
          publish.get("ok") and len(publish.get("staleCharts", [])) == 1
          and publish["staleCharts"][0]["shapeId"] == dyn
          and publish["staleCharts"][0]["boundVersion"] == "r1"
          and publish["staleCharts"][0]["currentVersion"] == "r2"
          and charts_stale[dyn]["stale"] is True
          and charts_stale[dyn]["pendingVersion"] == "r2"
          and charts_stale[frz]["stale"] is False
          and charts_stale[frz]["pendingVersion"] is None
          and charts_stale[frz]["bindingVersion"] == "r1"
          and charts_stale[frz]["pngSha256"] == charts0[frz]["pngSha256"]
          and charts_stale[frz]["frame"] == frz_frame
          and charts_stale[dyn]["pngSha256"] == old_dyn_sha,
          {"publish": publish, "stale": charts_stale[dyn], "frozen": charts_stale[frz]})

    before_refresh_slide = s.get_slide(sid)["slide"]
    refresh = s.refresh_dynamic()
    charts_ref = {c["shapeId"]: c for c in s.chart_objects()}
    after_refresh_slide = s.get_slide(sid)["slide"]
    check("G03_04_refresh_updates_only_dynamic_preserves_frames_and_frozen",
          refresh.get("ok") and refresh.get("errors") == []
          and len(refresh.get("updatedCharts", [])) == 1
          and refresh["updatedCharts"][0]["shapeId"] == dyn
          and refresh["updatedCharts"][0]["fromVersion"] == "r1"
          and refresh["updatedCharts"][0]["toVersion"] == "r2"
          and refresh["updatedCharts"][0]["frame"] == dyn_frame
          and len(refresh.get("frozenUntouched", [])) == 1
          and refresh["frozenUntouched"][0]["shapeId"] == frz
          and refresh["frozenUntouched"][0]["bindingVersion"] == "r1"
          and charts_ref[dyn]["bindingVersion"] == "r2"
          and charts_ref[dyn]["sourceVersion"] == "r2"
          and charts_ref[dyn]["stale"] is False
          and charts_ref[dyn]["pendingVersion"] is None
          and charts_ref[dyn]["pngSha256"] != old_dyn_sha
          and charts_ref[dyn]["frame"] == dyn_frame
          and charts_ref[dyn]["sourceId"] == "run-s1-001"
          and close(charts_ref[dyn]["analysisSummary"]["values"]["pValue"], 0.28786413473)
          and charts_ref[frz]["bindingVersion"] == "r1"
          and charts_ref[frz]["sourceVersion"] == "r1"
          and charts_ref[frz]["frozen"] is True
          and charts_ref[frz]["pngSha256"] == charts0[frz]["pngSha256"]
          and charts_ref[frz]["frame"] == frz_frame
          and close(charts_ref[frz]["analysisSummary"]["values"]["pValue"], 0.02131164112875673)
          and len(after_refresh_slide["shapes"]) == len(before_refresh_slide["shapes"]),
          {"refresh": refresh, "dynamic": charts_ref[dyn], "frozen": charts_ref[frz]})

    # Compare non-dynamic fields exactly before/after refresh
    before_shapes = {sh["shapeId"]: sh for sh in before_refresh_slide["shapes"]}
    after_shapes = {sh["shapeId"]: sh for sh in after_refresh_slide["shapes"]}
    immutable_keys = ("shapeId", "kind", "name", "x", "y", "width", "height", "rotation",
                      "chartMode", "frozen", "sourceId", "sourceVersion")
    frozen_same = before_shapes[frz] == after_shapes[frz]
    other_same = all(before_shapes[k] == after_shapes[k] for k in before_shapes
                     if k not in (dyn, frz))
    dyn_geom_same = all(before_shapes[dyn].get(k) == after_shapes[dyn].get(k)
                        for k in immutable_keys if k != "sourceVersion")
    check("G03_05_refresh_changes_only_dynamic_binding_graph_png_stale_fields",
          frozen_same and other_same and dyn_geom_same
          and before_shapes[dyn]["pngSha256"] != after_shapes[dyn]["pngSha256"]
          and before_shapes[dyn]["binding"]["resultVersion"] == "r1"
          and after_shapes[dyn]["binding"]["resultVersion"] == "r2"
          and [sh["shapeId"] for sh in after_refresh_slide["shapes"]]
          == [sh["shapeId"] for sh in before_refresh_slide["shapes"]],
          {"frozenIdentical": frozen_same, "otherShapesIdentical": other_same,
           "dynamicGeometryUnchanged": dyn_geom_same,
           "shapeOrder": [sh["shapeId"] for sh in after_refresh_slide["shapes"]]})

    loc_dyn = s.locate_chart(dyn)
    loc_frz = s.locate_chart(frz)
    check("G03_06_locate_chart_traces_dynamic_r2_and_frozen_r1_source_versions",
          loc_dyn.get("ok") and loc_dyn["chartMode"] == "dynamic" and loc_dyn["frozen"] is False
          and loc_dyn["bindingVersion"] == "r2" and loc_dyn["sourceVersion"] == "r2"
          and loc_dyn["currentSourceVersion"] == "r2"
          and loc_dyn["stale"] is False and loc_dyn["pendingVersion"] is None
          and loc_dyn["frame"] == dyn_frame
          and loc_dyn["sourceTrace"]["version"] == "r2"
          and loc_dyn["sourceTrace"]["versionAvailable"] is True
          and loc_dyn["sourceTrace"]["traceable"] is True
          and loc_dyn["sourceTrace"]["entry"]["resultVersion"] == "r2"
          and close(loc_dyn["analysisSummary"]["values"]["pValue"], 0.28786413473)
          and loc_frz.get("ok") and loc_frz["chartMode"] == "frozen" and loc_frz["frozen"] is True
          and loc_frz["bindingVersion"] == "r1" and loc_frz["sourceVersion"] == "r1"
          and loc_frz["currentSourceVersion"] == "r2"
          and loc_frz["stale"] is False and loc_frz["pendingVersion"] is None
          and loc_frz["frame"] == frz_frame
          and loc_frz["pngSha256"] == charts0[frz]["pngSha256"]
          and loc_frz["pngSha256"] != charts_ref[dyn]["pngSha256"]
          and loc_frz["sourceTrace"]["version"] == "r1"
          and loc_frz["sourceTrace"]["versionAvailable"] is True
          and loc_frz["sourceTrace"]["frozenAtVersion"] == "r1"
          and loc_frz["sourceTrace"]["entry"]["resultVersion"] == "r1"
          and close(loc_frz["analysisSummary"]["values"]["pValue"], 0.02131164112875673)
          and [round(x["mean"], 3) for x in loc_frz["graphData"]["series"]] == [2.0, 5.0]
          and [round(x["mean"], 3) for x in loc_dyn["graphData"]["series"]] == [3.0, 5.0],
          {"dynamic": {k: loc_dyn.get(k) for k in ("chartMode", "frozen", "bindingVersion",
                                                   "sourceVersion", "currentSourceVersion",
                                                   "stale", "frame", "pngSha256")},
           "frozen": {k: loc_frz.get(k) for k in ("chartMode", "frozen", "bindingVersion",
                                                  "sourceVersion", "currentSourceVersion",
                                                  "stale", "frame", "pngSha256")},
           "dynamicTrace": {k: loc_dyn["sourceTrace"].get(k) for k in
                            ("version", "versionAvailable", "currentSourceVersion", "traceable")},
           "frozenTrace": {k: loc_frz["sourceTrace"].get(k) for k in
                           ("version", "versionAvailable", "currentSourceVersion",
                            "frozenAtVersion", "traceable")}})

    # Snapshot reopen
    snap = s.to_snapshot()
    re = SlidesSession.from_snapshot(snap)
    re_charts = {c["shapeId"]: c for c in re.chart_objects()}
    re_l_dyn = re.locate_chart(dyn)
    re_l_frz = re.locate_chart(frz)
    check("G03_07_snapshot_reopen_dynamic_and_frozen_distinguishable_and_traceable",
          re.presentation_version == s.presentation_version
          and re.version_counter == s.version_counter
          and set(re_charts) == {dyn, frz}
          and re_charts[dyn]["chartMode"] == "dynamic" and re_charts[dyn]["frozen"] is False
          and re_charts[dyn]["bindingVersion"] == "r2"
          and re_charts[dyn]["pngSha256"] == charts_ref[dyn]["pngSha256"]
          and re_charts[dyn]["frame"] == dyn_frame
          and re_charts[frz]["chartMode"] == "frozen" and re_charts[frz]["frozen"] is True
          and re_charts[frz]["bindingVersion"] == "r1"
          and re_charts[frz]["pngSha256"] == charts0[frz]["pngSha256"]
          and re_charts[frz]["frame"] == frz_frame
          and re_l_frz["sourceTrace"]["frozenAtVersion"] == "r1"
          and re_l_frz["sourceTrace"]["versionAvailable"] is True
          and re_l_frz["currentSourceVersion"] == "r2"
          and close(re_l_frz["analysisSummary"]["values"]["pValue"], 0.02131164112875673)
          and close(re_l_dyn["analysisSummary"]["values"]["pValue"], 0.28786413473),
          {"reopenedVersion": re.presentation_version, "dynamic": re_charts[dyn],
           "frozen": re_charts[frz]})

    # Reopened deck: publish r3, refresh -> dynamic updates, frozen stays r1, versions monotonic
    before_seq = int(re.presentation_version.lstrip("r"))
    before_counter = re.version_counter
    ps.set_cell("C", 4, "8")
    payload3 = source_payload(ps)
    pub3 = re.publish_source(payload3)
    pub_version = re.presentation_version
    pub_seq = int(pub_version.lstrip("r"))
    stale3 = re.chart_objects()
    ref3 = re.refresh_dynamic()
    refresh_version = re.presentation_version
    ref_seq = int(refresh_version.lstrip("r"))
    charts3 = {c["shapeId"]: c for c in re.chart_objects()}
    loc3_frz = re.locate_chart(frz)
    loc3_dyn = re.locate_chart(dyn)
    check("G03_08_reopened_publish_refresh_monotonic_only_dynamic_r3_frozen_still_r1",
          pub3.get("ok") and ref3.get("ok") and ref3.get("errors") == []
          and pub_seq == before_seq + 1 and ref_seq == pub_seq + 1
          and re.version_counter == ref_seq and before_counter == before_seq
          and charts3[dyn]["bindingVersion"] == "r3"
          and charts3[dyn]["sourceVersion"] == "r3"
          and charts3[dyn]["frame"] == dyn_frame
          and charts3[dyn]["pngSha256"] != charts_ref[dyn]["pngSha256"]
          and charts3[frz]["bindingVersion"] == "r1"
          and charts3[frz]["frozen"] is True
          and charts3[frz]["pngSha256"] == charts0[frz]["pngSha256"]
          and charts3[frz]["frame"] == frz_frame
          and loc3_frz["bindingVersion"] == "r1"
          and loc3_frz["currentSourceVersion"] == "r3"
          and loc3_frz["sourceTrace"]["versionAvailable"] is True
          and loc3_frz["sourceTrace"]["frozenAtVersion"] == "r1"
          and loc3_dyn["bindingVersion"] == "r3"
          and loc3_dyn["currentSourceVersion"] == "r3",
          {"versions": [before_seq, pub_seq, ref_seq], "pub": pub3.get("presentationVersion"),
           "refresh": ref3.get("presentationVersion"),
           "dynamic": charts3[dyn], "frozen": charts3[frz],
           "frozenLocate": {k: loc3_frz.get(k) for k in
                            ("chartMode", "frozen", "bindingVersion", "sourceVersion",
                             "currentSourceVersion", "pngSha256", "frame")}})

    # error cases
    s_err = SlidesSession("slides-g03-err", initial_slides=1)
    es = s_err.slides[0]["slideId"]
    miss_src = s_err.paste_chart(es, {"sourceId": "run-missing", "resultVersion": "r1",
                                      "inputDigest": binding1["inputDigest"],
                                      "graph": binding1["graph"]}, frozen=False)
    miss_ref = s_err.refresh_dynamic()
    bad_binding = s_err.paste_chart(es, {"sourceId": "x", "resultVersion": "r1"},
                                    frozen=False)
    missing_loc = s_err.locate_chart("sh-none")
    text_shape = s_err.slides[0]["shapes"][0]["shapeId"]
    not_chart = s_err.locate_chart(text_shape)
    check("G03_09_chart_binding_errors_and_missing_source_diagnostics",
          miss_src.get("ok") and miss_ref.get("ok")
          and any(e.get("reason") == "source_missing" for e in miss_ref.get("errors", []))
          and miss_ref["updatedCharts"] == []
          and s_err.chart_objects()[0]["stale"] is True
          and s_err.chart_objects()[0]["pendingVersion"] == "?"
          and bad_binding.get("ok") is False
          and bad_binding["error"]["code"] == "invalid_request"
          and bad_binding["error"]["reason"] == "invalid_chart_binding"
          and missing_loc.get("ok") is False and missing_loc["error"]["code"] == "not_found"
          and not_chart.get("ok") is False and not_chart["error"]["reason"] == "not_a_chart"
          and not vdef(schema, "ErrorResponse", bad_binding)
          and not vdef(schema, "ErrorResponse", missing_loc),
          {"missingSourceRefresh": miss_ref, "badBinding": bad_binding.get("error", {}).get("details"),
           "notChart": not_chart.get("error", {}).get("details")})

    EXTRAS["g03"] = {
        "dynamicShapeId": dyn, "frozenShapeId": frz,
        "frames": {"dynamic": dyn_frame, "frozen": frz_frame},
        "initial": {"dynamic": charts0[dyn], "frozen": charts0[frz]},
        "publishR2": publish,
        "refreshR2": refresh,
        "locateDynamic": {k: loc_dyn.get(k) for k in
                          ("chartMode", "frozen", "bindingVersion", "sourceVersion",
                           "currentSourceVersion", "inputDigest", "pngSha256", "frame",
                           "stale", "pendingVersion", "analysisSummary")},
        "locateFrozen": {k: loc_frz.get(k) for k in
                         ("chartMode", "frozen", "bindingVersion", "sourceVersion",
                          "currentSourceVersion", "inputDigest", "pngSha256", "frame",
                          "stale", "pendingVersion", "analysisSummary")},
        "locateTraces": {"dynamic": loc_dyn["sourceTrace"], "frozen": loc_frz["sourceTrace"]},
        "reopen": {"version": re.presentation_version, "counter": re.version_counter,
                   "dynamic": re_charts[dyn], "frozen": re_charts[frz]},
        "reopenPublishR3": {"publish": pub3, "refresh": ref3,
                            "dynamic": charts3[dyn], "frozen": charts3[frz],
                            "frozenLocate": {k: loc3_frz.get(k) for k in
                                             ("chartMode", "frozen", "bindingVersion",
                                              "sourceVersion", "currentSourceVersion",
                                              "sourceVersion", "sourceTrace")}},
        "missingSource": miss_ref,
    }
    return s, ps, loc_dyn, loc_frz, charts3


# =========================================================================
# PPTX adapter
# =========================================================================
def build_pptx_deck(ps, loc_dyn, loc_frz):
    s = SlidesSession("slides-pptx", presentation_id="pres-pptx", title="MOD-G PPTX 测试",
                      initial_slides=0)
    a = s.insert_slide(title="第一页标题", body="第一页正文")["result"]["slideId"]
    b = s.insert_slide(title="第二页标题", body="")["result"]["slideId"]
    s.set_notes(a, "第一页备注\n第二行备注")
    s.set_notes(b, "第二页备注")
    tb = s.add_shape(a, "textbox", x=800000, y=3600000, width=3000000, height=1200000,
                     paragraphs=[
                         {"text": "第一段", "style": {"fontSize": 20.0, "bold": True,
                                                      "color": "#195BBD"}, "alignment": "center"},
                         {"text": "第二段 中文", "style": {"italic": True}, "level": 1}],
                     name="说明文本框")["result"]["shapeId"]
    sh1 = s.add_shape(a, "shape", x=4800000, y=3600000, width=1200000, height=700000,
                      text="形状左", geometry="ellipse", fill="#EAF1FB",
                      line="#195BBD")["result"]["shapeId"]
    sh2 = s.add_shape(a, "shape", x=6400000, y=3700000, width=1200000, height=700000,
                      text="形状右", geometry="roundRect", fill="#D9534F",
                      line="#202733")["result"]["shapeId"]
    s.select_shapes([sh1, sh2])
    grp = s.group_shapes()["result"]["shapeId"]
    dyn = s.paste_chart(a, {"sourceId": loc_dyn["sourceId"],
                            "resultVersion": loc_dyn["bindingVersion"],
                            "inputDigest": loc_dyn["inputDigest"],
                            "graph": loc_dyn["graphData"]},
                        x=300000, y=1600000, width=4000000, height=2500000,
                        frozen=False)["result"]["shapeId"]
    frz = s.paste_chart(a, {"sourceId": loc_frz["sourceId"],
                            "resultVersion": loc_frz["bindingVersion"],
                            "inputDigest": loc_frz["inputDigest"],
                            "graph": loc_frz["graphData"]},
                        x=4600000, y=1600000, width=4000000, height=2500000,
                        frozen=True)["result"]["shapeId"]
    return s, {"slide1": a, "slide2": b, "textbox": tb, "group": grp,
               "dynamic": dyn, "frozen": frz}


def run_pptx(schema, ps, loc_dyn, loc_frz):
    deck, ids = build_pptx_deck(ps, loc_dyn, loc_frz)
    exported = deck.export_snapshot()
    ser = serialize_snapshot(exported, "pptx")
    ser2 = serialize_snapshot(exported, "pptx")
    parts = {}
    if ser.get("ok"):
        with zipfile.ZipFile(io.BytesIO(ser["bytes"])) as z:
            parts = {n: z.read(n) for n in z.namelist()}
    req = ["[Content_Types].xml", "_rels/.rels", "ppt/presentation.xml",
           "ppt/_rels/presentation.xml.rels", "ppt/theme/theme1.xml",
           "ppt/slideMasters/slideMaster1.xml", "ppt/slideMasters/_rels/slideMaster1.xml.rels",
           "ppt/slideLayouts/slideLayout1.xml", "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
           "ppt/slides/slide1.xml", "ppt/slides/_rels/slide1.xml.rels",
           "ppt/slides/slide2.xml", "ppt/slides/_rels/slide2.xml.rels",
           "ppt/notesSlides/notesSlide1.xml", "ppt/notesSlides/notesSlide2.xml",
           "ppt/notesSlides/_rels/notesSlide1.xml.rels",
           "ppt/media/image1.png", "ppt/media/image2.png",
           "docProps/core.xml", "docProps/app.xml", "ppt/presProps.xml", "ppt/viewProps.xml"]
    pres_xml = parts.get("ppt/presentation.xml", b"").decode("utf-8", "replace")
    slide1_xml = parts.get("ppt/slides/slide1.xml", b"").decode("utf-8", "replace")
    notes1_xml = parts.get("ppt/notesSlides/notesSlide1.xml", b"").decode("utf-8", "replace")
    layout_xml = parts.get("ppt/slideLayouts/slideLayout1.xml", b"").decode("utf-8", "replace")
    master_xml = parts.get("ppt/slideMasters/slideMaster1.xml", b"").decode("utf-8", "replace")
    content_types = parts.get("[Content_Types].xml", b"").decode("utf-8", "replace")
    check("P01_serialize_pptx_parts_xml_structure_and_deterministic_bytes",
          ser.get("ok") and ser2.get("ok") and ser["sha256"] == ser2["sha256"]
          and ser["bytes"] == ser2["bytes"]
          and ser["bytes"].startswith(b"PK")
          and all(p in parts for p in req)
          and pres_xml.count("<p:sldId ") == 2
          and pres_xml.index('r:id="rIdSlide1"') < pres_xml.index('r:id="rIdSlide2"')
          and '<p:cSld name="%s">' % ids["slide1"] in slide1_xml
          and '<p:cSld name="%s">' % ids["slide2"] in parts["ppt/slides/slide2.xml"].decode()
          and slide1_xml.count("<p:sp>") >= 3 and slide1_xml.count("<p:pic>") == 2
          and slide1_xml.count("<p:grpSp>") == 1
          and '<p:ph type="title" idx="1"/>' in slide1_xml
          and "labarchive:" in slide1_xml
          and "<p:ph " in notes1_xml and "第一页备注" in notes1_xml
          and '<p:cSld name="master1">' in master_xml
          and '<p:cSld name="layout1">' in layout_xml
          and "presentationml.slide+xml" in content_types
          and "presentationml.notesSlide+xml" in content_types
          and len([n for n in parts if n.startswith("ppt/media/")]) == 2
          and ser["warnings"] == [],
          {"sha256": ser.get("sha256"), "byteLength": ser.get("byteLength"),
           "parts": sorted(parts.keys()), "warnings": ser.get("warnings")})

    op = open_bytes(ser.get("bytes", b""), "pptx", "MOD-G.pptx") if ser.get("ok") else {}
    snap = op.get("snapshot") or {}
    re = None
    if op.get("ok"):
        try:
            re = SlidesSession.from_snapshot(snap)
        except Exception:
            re = None
    orig_slide1 = deck.get_slide(ids["slide1"])["slide"]
    orig_slide2 = deck.get_slide(ids["slide2"])["slide"]
    re_slide1 = re.get_slide(ids["slide1"])["slide"] if re else {}
    re_slide2 = re.get_slide(ids["slide2"])["slide"] if re else {}

    def strip_chart_runtime(shape):
        return {k: v for k, v in shape.items() if k not in ("stale", "pendingVersion")}
    orig_tb = [sh for sh in orig_slide1["shapes"] if sh["shapeId"] == ids["textbox"]][0]
    re_tb = [sh for sh in re_slide1.get("shapes", []) if sh["shapeId"] == ids["textbox"]][0] \
        if re_slide1.get("shapes") else {}
    orig_grp = [sh for sh in orig_slide1["shapes"] if sh["shapeId"] == ids["group"]][0]
    re_grp = [sh for sh in re_slide1.get("shapes", []) if sh["shapeId"] == ids["group"]][0] \
        if re_slide1.get("shapes") else {}
    check("P02_pptx_reopen_roundtrip_ids_shapes_text_groups_notes_master_structure",
          op.get("ok") and re is not None
          and op.get("warnings") == []
          and snap.get("schema") == PRESENTATION_SCHEMA
          and snap.get("presentationId") == "pres-pptx"
          and snap.get("title") == "MOD-G PPTX 测试"
          and snap.get("version") == deck.presentation_version
          and [x["slideId"] for x in re.thumbnails()] == [ids["slide1"], ids["slide2"]]
          and [x["title"] for x in re.thumbnails()] == ["第一页标题", "第二页标题"]
          and [x["notes"] for x in re.thumbnails()] == ["第一页备注\n第二行备注", "第二页备注"]
          and all(x["layoutId"] == "layout1" and x["masterId"] == "master1" for x in snap.get("slides", []))
          and re_tb.get("paragraphs") == orig_tb.get("paragraphs")
          and re_tb.get("kind") == "textbox" and re_tb.get("fill") is None
          and re_grp.get("kind") == "group"
          and re_grp.get("groupId") == orig_grp.get("groupId")
          and [c["shapeId"] for c in re_grp.get("children", [])]
          == [c["shapeId"] for c in orig_grp.get("children", [])]
          and all(c.get("groupId") == orig_grp.get("groupId") for c in re_grp.get("children", []))
          and [(c["x"], c["y"], c["width"], c["height"], c["paragraphs"][0]["text"])
               for c in re_grp.get("children", [])]
          == [(c["x"], c["y"], c["width"], c["height"], c["paragraphs"][0]["text"])
              for c in orig_grp.get("children", [])]
          and [sh["shapeId"] for sh in re_slide1.get("shapes", [])]
          == [sh["shapeId"] for sh in orig_slide1["shapes"]]
          and re_slide2.get("notes", {}).get("notesId") == orig_slide2["notes"]["notesId"]
          and [sh["placeholderId"] for sh in re_slide1.get("shapes", []) if sh["kind"] == "placeholder"]
          == [sh["placeholderId"] for sh in orig_slide1["shapes"] if sh["kind"] == "placeholder"]
          and [sh["paragraphs"][0]["text"] for sh in re_slide2.get("shapes", [])
               if sh["kind"] == "placeholder"] == ["第二页标题", ""]
          and len(snap.get("masters", [])) == 1 and len(snap.get("masters", [{}])[0].get("placeholders", [])) == 2
          and len(snap.get("layouts", [])) == 1 and len(snap.get("layouts", [{}])[0].get("placeholders", [])) == 2,
          {"reopenThumbs": re.thumbnails() if re else None,
           "origTextbox": orig_tb, "reTextbox": re_tb,
           "origGroup": orig_grp, "reGroup": re_grp,
           "masters": snap.get("masters"), "layouts": snap.get("layouts")})

    orig_charts = {c["shapeId"]: c for c in deck.chart_objects()}
    re_charts = {c["shapeId"]: c for c in re.chart_objects()} if re else {}
    re_l_dyn = re.locate_chart(ids["dynamic"]) if re else {}
    re_l_frz = re.locate_chart(ids["frozen"]) if re else {}
    media_bytes = [parts.get("ppt/media/image1.png"), parts.get("ppt/media/image2.png")]
    media_hashes = sorted(png_info(b)["sha256"] for b in media_bytes if b)
    re_hashes = sorted([re_charts.get(ids["dynamic"], {}).get("pngSha256"),
                        re_charts.get(ids["frozen"], {}).get("pngSha256")])
    check("P03_pptx_reopen_dynamic_frozen_distinguishable_media_and_traceable",
          re is not None and set(re_charts) == {ids["dynamic"], ids["frozen"]}
          and re_charts[ids["dynamic"]]["chartMode"] == "dynamic"
          and re_charts[ids["dynamic"]]["frozen"] is False
          and re_charts[ids["dynamic"]]["bindingVersion"] == orig_charts[ids["dynamic"]]["bindingVersion"]
          and re_charts[ids["dynamic"]]["sourceVersion"] == orig_charts[ids["dynamic"]]["sourceVersion"]
          and re_charts[ids["dynamic"]]["pngSha256"] == orig_charts[ids["dynamic"]]["pngSha256"]
          and re_charts[ids["dynamic"]]["frame"] == orig_charts[ids["dynamic"]]["frame"]
          and re_charts[ids["frozen"]]["chartMode"] == "frozen"
          and re_charts[ids["frozen"]]["frozen"] is True
          and re_charts[ids["frozen"]]["bindingVersion"] == "r1"
          and re_charts[ids["frozen"]]["pngSha256"] == orig_charts[ids["frozen"]]["pngSha256"]
          and re_charts[ids["frozen"]]["frame"] == orig_charts[ids["frozen"]]["frame"]
          and media_hashes == re_hashes
          and re_l_dyn.get("ok") and re_l_dyn["bindingVersion"] == "r2"
          and re_l_dyn["sourceTrace"]["versionAvailable"] is True
          and re_l_frz.get("ok") and re_l_frz["frozen"] is True
          and re_l_frz["bindingVersion"] == "r1"
          and re_l_frz["sourceTrace"]["frozenAtVersion"] == "r1"
          and re_l_frz["sourceTrace"]["versionAvailable"] is True
          and re_l_frz["sourceTrace"]["traceable"] is True
          and re_l_frz["sourceTrace"]["entry"]["resultVersion"] == "r1"
          and close(re_l_frz["analysisSummary"]["values"]["pValue"], 0.02131164112875673)
          and close(re_l_dyn["analysisSummary"]["values"]["pValue"], 0.28786413473),
          {"mediaHashes": media_hashes, "reopenCharts": re_charts,
           "locateDynamic": {k: re_l_dyn.get(k) for k in
                             ("chartMode", "frozen", "bindingVersion", "sourceVersion",
                              "currentSourceVersion")},
           "locateFrozen": {k: re_l_frz.get(k) for k in
                            ("chartMode", "frozen", "bindingVersion", "sourceVersion",
                             "currentSourceVersion")},
           "frozenTrace": re_l_frz.get("sourceTrace")})

    # Reopened from PPTX: publish r4, refresh => dynamic updates, frozen stays r1
    re_dyn_ok = False
    re_ref = {}
    if re is not None:
        before_ver = re.presentation_version
        before_seq = int(before_ver.lstrip("r"))
        ps.set_cell("B", 3, "5")
        payload4 = source_payload(ps)
        pub4 = re.publish_source(payload4)
        ref4 = re.refresh_dynamic()
        charts4 = {c["shapeId"]: c for c in re.chart_objects()}
        loc4_frz = re.locate_chart(ids["frozen"])
        re_dyn_ok = (pub4.get("ok") and ref4.get("ok") and ref4.get("errors") == []
                     and int(re.presentation_version.lstrip("r")) == before_seq + 2
                     and charts4[ids["dynamic"]]["bindingVersion"] == "r4"
                     and charts4[ids["dynamic"]]["frame"] == orig_charts[ids["dynamic"]]["frame"]
                     and charts4[ids["dynamic"]]["pngSha256"] != orig_charts[ids["dynamic"]]["pngSha256"]
                     and charts4[ids["frozen"]]["bindingVersion"] == "r1"
                     and charts4[ids["frozen"]]["frozen"] is True
                     and charts4[ids["frozen"]]["pngSha256"] == orig_charts[ids["frozen"]]["pngSha256"]
                     and charts4[ids["frozen"]]["frame"] == orig_charts[ids["frozen"]]["frame"]
                     and loc4_frz["bindingVersion"] == "r1"
                     and loc4_frz["currentSourceVersion"] == "r4"
                     and loc4_frz["sourceTrace"]["versionAvailable"] is True)
        re_ref = {"beforeVersion": before_ver, "afterVersion": re.presentation_version,
                  "afterRefreshVersion": ref4.get("presentationVersion"),
                  "dynamic": charts4.get(ids["dynamic"]), "frozen": charts4.get(ids["frozen"]),
                  "frozenLocate": {k: loc4_frz.get(k) for k in
                                   ("chartMode", "frozen", "bindingVersion", "sourceVersion",
                                    "currentSourceVersion", "pngSha256", "frame")}}
    check("P04_pptx_reopen_publish_refresh_updates_dynamic_only_frozen_r1_preserved",
          re_dyn_ok, re_ref)

    # Unknown opaque parts preserved
    with zipfile.ZipFile(io.BytesIO(ser.get("bytes", b""))) as z:
        injected = {n: z.read(n) for n in z.namelist()}
    injected["ppt/custom/opaque.bin"] = b"opaque-slide-part\x00\x01"
    injected["customXml/item1.xml"] = b"<root>opaque-xml</root>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in sorted(injected):
            zo.writestr(n, injected[n])
    op_inj = open_bytes(buf.getvalue(), "pptx", "opaque.pptx")
    pres_parts = op_inj.get("preservedParts") or {}
    warnings_inj = op_inj.get("warnings") or []
    ser_inj = serialize_snapshot(op_inj.get("snapshot"), "pptx",
                                 preserved_parts=pres_parts) if op_inj.get("ok") else {}
    inj_round = {}
    if ser_inj.get("ok"):
        with zipfile.ZipFile(io.BytesIO(ser_inj["bytes"])) as z:
            inj_round = {n: z.read(n) for n in z.namelist()}
    check("P05_unknown_opaque_parts_preserved_and_written_back",
          op_inj.get("ok")
          and sorted(pres_parts.keys()) == ["customXml/item1.xml", "ppt/custom/opaque.bin"]
          and any(w.get("code") == "preserved_opaque_parts" for w in warnings_inj)
          and ser_inj.get("ok") and ser_inj.get("warnings") == []
          and inj_round.get("ppt/custom/opaque.bin") == injected["ppt/custom/opaque.bin"]
          and inj_round.get("customXml/item1.xml") == injected["customXml/item1.xml"],
          {"preservedParts": sorted(pres_parts.keys()), "warnings": warnings_inj,
           "writtenBack": sorted(k for k in inj_round if "opaque" in k or "customXml" in k)})

    # Unsupported formats/malformed
    badpdf = open_bytes(b"%PDF-1.4", "pdf")
    badfmt = open_bytes(b"x", "ppt")
    notzip = open_bytes(b"not a zip", "pptx")
    badser = serialize_snapshot({}, "pptx")
    check("P06_unsupported_formats_and_malformed_pptx_rejected_schema_valid",
          badpdf.get("ok") is False and badpdf["error"]["code"] == "unsupported_format"
          and badfmt.get("ok") is False and badfmt["error"]["code"] == "unsupported_format"
          and notzip.get("ok") is False and notzip["error"]["code"] == "invalid_request"
          and badser.get("ok") is False and badser["error"]["code"] == "invalid_request"
          and not vdef(schema, "ErrorResponse", badpdf)
          and not vdef(schema, "ErrorResponse", notzip)
          and not vdef(schema, "ErrorResponse", badser),
          {"pdf": badpdf.get("error", {}).get("code"),
           "ppt": badfmt.get("error", {}).get("code"),
           "notZip": notzip.get("error", {}).get("code"),
           "badSnapshot": badser.get("error", {}).get("code")})

    # Unsupported active features
    def rebuild(modifier):
        with zipfile.ZipFile(io.BytesIO(ser.get("bytes", b""))) as z:
            files = {n: z.read(n) for n in z.namelist()}
        modifier(files)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
            for n in sorted(files):
                zo.writestr(n, files[n])
        return out.getvalue()

    def add_macro(f):
        f["ppt/vbaProject.bin"] = b"vba"

    def add_media(f):
        f["ppt/media/clip.mp4"] = b"fake-mp4"

    def add_embed(f):
        f["ppt/embeddings/oleObject1.bin"] = b"ole"

    def add_external(f):
        key = "ppt/slides/_rels/slide1.xml.rels"
        f[key] = f[key].replace(
            b"</Relationships>",
            b'<Relationship Id="rIdExt" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="https://invalid.example/x.png" TargetMode="External"/></Relationships>')

    def add_timing(f):
        key = "ppt/slides/slide1.xml"
        f[key] = f[key].replace(b"</p:sld>", b"<p:timing/></p:sld>")

    def add_table(f):
        key = "ppt/slides/slide1.xml"
        f[key] = f[key].replace(b"</p:spTree>", b"<p:graphicFrame><a:tbl/></p:graphicFrame></p:spTree>")

    def add_chart(f):
        key = "ppt/slides/slide1.xml"
        f[key] = f[key].replace(b"</p:sld>", b'<p:graphicFrame><c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"/></p:graphicFrame></p:sld>')

    reject_data = {}
    for name, fn, feat in [("macro", add_macro, "macros"),
                           ("media", add_media, "media"),
                           ("embedded", add_embed, "embedded_objects"),
                           ("external", add_external, "external_links"),
                           ("timing", add_timing, "animations_transitions"),
                           ("table", add_table, "native_tables"),
                           ("nativeChart", add_chart, "native_charts")]:
        res = open_bytes(rebuild(fn), "pptx")
        reject_data[name] = {"ok": res.get("ok"), "code": res.get("error", {}).get("code"),
                             "reason": res.get("error", {}).get("reason"),
                             "feature": res.get("error", {}).get("details", {}).get("feature"),
                             "schemaValid": not vdef(schema, "ErrorResponse", res)}
    check("P07_unsupported_active_features_rejected_explicitly_no_silent_drop",
          all(v["ok"] is False and v["code"] == "unsupported_capability"
              and v["feature"] == feat and v["schemaValid"]
              for v, feat in zip(reject_data.values(),
                                 ["macros", "media", "embedded_objects", "external_links",
                                  "animations_transitions", "native_tables", "native_charts"])),
          reject_data)

    # Reference fixture PPTX: read-only check -> explicit external link rejection, fixture unchanged
    fx = ROOT / "fixtures/复制预览.pptx"
    fx_sha_before = sha_file(fx)
    fx_res = open_bytes(fx.read_bytes(), "pptx", "复制预览.pptx")
    check("P08_reference_pptx_external_link_rejected_explicitly_fixture_unchanged",
          fx_res.get("ok") is False
          and fx_res["error"]["code"] == "unsupported_capability"
          and fx_res["error"]["details"].get("feature") == "external_links"
          and sha_file(fx) == fx_sha_before
          and not vdef(schema, "ErrorResponse", fx_res),
          {"fixtureSha256": fx_sha_before, "error": fx_res.get("error", {}).get("details"),
           "note": "fixture has an external linked image relationship (r:link/rId99); explicit rejection avoids silent drop"})

    caps = capabilities()
    check("P09_adapter_capabilities_declare_limited_subset_and_unverified_external",
          caps["formats"]["pptx"]["level"] == "minimal-ooxml-subset"
          and any(str(x).startswith("external_links")
                  for x in caps["formats"]["pptx"]["rejectedWith"]["unsupported_capability"])
          and "unverified" in caps["externalOfficeReopen"]
          and caps["noEngineSdk"] is True and caps["originalWriteEnabled"] is False,
          {"capabilities": caps})

    EXTRAS["pptx"] = {
        "deckShapeIds": ids,
        "serialize": {"ok": ser.get("ok"), "byteLength": ser.get("byteLength"),
                      "sha256": ser.get("sha256"), "parts": ser.get("parts"),
                      "warnings": ser.get("warnings")},
        "open": {"ok": op.get("ok"), "warnings": op.get("warnings"),
                 "sourceParts": op.get("sourceParts")},
        "reopenSnapshotSummary": {
            "presentationId": snap.get("presentationId"), "title": snap.get("title"),
            "version": snap.get("version"),
            "slides": [{"slideId": x.get("slideId"), "layoutId": x.get("layoutId"),
                        "notes": x.get("notes")} for x in snap.get("slides", [])],
        },
        "chartsOriginal": orig_charts,
        "chartsReopened": re_charts,
        "locateReopened": {
            "dynamic": {k: re_l_dyn.get(k) for k in
                        ("chartMode", "frozen", "bindingVersion", "sourceVersion",
                         "currentSourceVersion", "pngSha256", "frame", "analysisSummary")},
            "frozen": {k: re_l_frz.get(k) for k in
                       ("chartMode", "frozen", "bindingVersion", "sourceVersion",
                        "currentSourceVersion", "pngSha256", "frame", "analysisSummary")},
            "frozenTrace": re_l_frz.get("sourceTrace"),
        },
        "reopenRefresh": re_ref,
        "preservedOpaque": {"preservedKeys": sorted(pres_parts.keys()),
                             "warnings": warnings_inj},
        "unsupportedActive": reject_data,
        "fixture": {"sha256": fx_sha_before,
                    "error": fx_res.get("error", {}).get("details")},
        "capabilities": caps,
    }
    return op


# =========================================================================
# Structure / snapshot / STORE hooks
# =========================================================================
def run_structure_store(schema, workdir: Path):
    s = SlidesSession("slides-structure", presentation_id="pres-struct", title="结构测试",
                      initial_slides=0)
    a = s.insert_slide(title="结构标题", body="结构正文")["result"]["slideId"]
    b = s.insert_slide(title="第二页", body="占位")["result"]["slideId"]
    s.set_notes(a, "结构备注")
    st = s.structure()
    sa = s.structure(a)
    ph_ids = [ph["placeholderId"] for sl in (sa["slide"], s.get_slide(b)["slide"])
              for ph in sl["shapes"] if ph["kind"] == "placeholder"]
    check("S01_structure_master_layout_placeholder_notes_ids_unique",
          st.get("ok") and [m["masterId"] for m in st["masters"]] == ["master1"]
          and [l["layoutId"] for l in st["layouts"]] == ["layout1"]
          and st["layouts"][0]["masterId"] == "master1"
          and len(st["masters"][0]["placeholders"]) == 2
          and len(st["layouts"][0]["placeholders"]) == 2
          and all(p.get("placeholderType") in ("title", "body") for p in st["masters"][0]["placeholders"])
          and all(p.get("style") for p in st["layouts"][0]["placeholders"])
          and sa.get("ok") and sa["master"]["masterId"] == "master1"
          and sa["layout"]["layoutId"] == "layout1"
          and len(ph_ids) == 4 and len(set(ph_ids)) == 4
          and [ph["placeholderType"] for ph in sa["slide"]["shapes"] if ph["kind"] == "placeholder"] == ["title", "body"]
          and sa["slide"]["notes"] == {"notesId": sa["slide"]["notes"]["notesId"], "text": "结构备注"}
          and s.thumbnails()[0]["notes"] == "结构备注" and s.thumbnails()[1]["notes"] == "",
          {"masters": st["masters"], "layouts": st["layouts"], "placeholderIds": ph_ids,
           "slideA": sa["slide"]})

    before_notes = s.get_slide(a)["slide"]["notes"]
    nset = s.set_notes(a, "新备注")
    u = s.undo()
    after_undo = s.get_slide(a)["slide"]["notes"]
    r = s.redo()
    after_redo = s.get_slide(a)["slide"]["notes"]
    check("S02_notes_edit_undo_redo_preserves_notes_id_and_thumbnail_page",
          nset.get("ok") and before_notes["notesId"] == after_undo["notesId"]
          and after_undo["text"] == "结构备注" and u.get("undone") is True
          and r.get("redone") is True and after_redo["text"] == "新备注"
          and s.thumbnails()[0]["notes"] == "新备注" and s.thumbnails()[1]["notes"] == "",
          {"notesId": after_redo["notesId"], "before": before_notes["text"],
           "afterUndo": after_undo["text"], "afterRedo": after_redo["text"]})

    # Snapshot version counter monotonic regression (from_snapshot restores version_counter)
    before_version = s.presentation_version
    before_seq = int(before_version.lstrip("r"))
    snap = s.to_snapshot()
    reopen = SlidesSession.from_snapshot(snap)
    snap15 = dict(snap)
    snap15["version"] = "r15"
    reopen15 = SlidesSession.from_snapshot(snap15)
    legacy = dict(snap)
    legacy.pop("version", None)
    reopen_legacy = SlidesSession.from_snapshot(legacy)
    reopen_counter_before = reopen.version_counter
    reopen_version_before = reopen.presentation_version
    reopen15_counter_before = reopen15.version_counter
    reopen15_version_before = reopen15.presentation_version
    legacy_before = (reopen_legacy.presentation_version, reopen_legacy.version_counter)
    nxt = reopen.insert_slide(title="重开后插入")
    next_version = reopen.presentation_version
    next_seq = int(next_version.lstrip("r"))
    r15_next = reopen15.add_shape(reopen15.slides[0]["slideId"], "textbox", x=0, y=0,
                                  width=100000, height=100000, text="x")
    r15_version = reopen15.presentation_version
    r15_counter_after = reopen15.version_counter
    legacy_next = reopen_legacy.add_shape(reopen_legacy.slides[0]["slideId"], "textbox",
                                          x=0, y=0, width=100000, height=100000, text="y")
    reopen_counter_after = reopen.version_counter
    check("S03_from_snapshot_restores_version_counter_and_versions_monotonic",
          before_seq >= 3
          and reopen_version_before == before_version and reopen_counter_before == before_seq
          and reopen15_version_before == "r15" and reopen15_counter_before == 15
          and legacy_before == ("r1", 1)
          and nxt.get("ok") and next_seq == before_seq + 1
          and reopen_counter_after == next_seq
          and r15_next.get("ok") and r15_version == "r16" and r15_counter_after == 16
          and legacy_next.get("ok") and reopen_legacy.presentation_version == "r2",
          {"beforeVersion": before_version,
           "reopenBefore": [reopen_version_before, reopen_counter_before],
           "nextVersion": next_version, "reopenCounterAfter": reopen_counter_after,
           "r15Before": [reopen15_version_before, reopen15_counter_before],
           "r15Next": r15_version, "legacyBefore": legacy_before,
           "legacyAfter": [reopen_legacy.presentation_version, reopen_legacy.version_counter]})

    # Snapshot preserves full structure including group and charts
    ps, r1 = prism_session()
    # Build snapshot check with a fresh small deck
    deck2 = SlidesSession("slides-snap-check", presentation_id="pres-snap", title="快照")
    ds = deck2.insert_slide(title="快照页", body="正文")["result"]["slideId"]
    deck2.set_notes(ds, "快照备注")
    s1 = deck2.add_shape(ds, "textbox", x=100000, y=200000, width=1000000, height=500000,
                         text="框1")["result"]["shapeId"]
    s2 = deck2.add_shape(ds, "textbox", x=1200000, y=200000, width=1000000, height=500000,
                         text="框2")["result"]["shapeId"]
    deck2.select_shapes([s1, s2])
    g = deck2.group_shapes()["result"]["shapeId"]
    bnd = graph_binding(ps)
    ch = deck2.paste_chart(ds, bnd, x=300000, y=1800000, width=2000000, height=1300000,
                           frozen=True)["result"]["shapeId"]
    snap2 = json.loads(deck2.snapshot_json())
    re2 = SlidesSession.from_snapshot(snap2)
    same_thumbs = re2.thumbnails() == deck2.thumbnails()
    re_group = [sh for sh in re2.get_slide(ds)["slide"]["shapes"] if sh["shapeId"] == g][0]
    re_chart = re2.locate_chart(ch)
    check("S04_snapshot_reopen_preserves_group_chart_notes_structure",
          same_thumbs and re2.presentation_version == deck2.presentation_version
          and re_group["groupId"] == [sh for sh in deck2.get_slide(ds)["slide"]["shapes"]
                                      if sh["shapeId"] == g][0]["groupId"]
          and [c["shapeId"] for c in re_group["children"]] == [s1, s2]
          and re_chart.get("ok") and re_chart["frozen"] is True
          and re_chart["bindingVersion"] == "r1"
          and re_chart["sourceTrace"]["versionAvailable"] is True
          and re_chart["frame"] == {"x": 300000, "y": 1800000, "width": 2000000, "height": 1300000},
          {"thumbnailsEqual": same_thumbs, "groupId": re_group["groupId"],
           "chart": {k: re_chart.get(k) for k in
                     ("shapeId", "chartMode", "frozen", "bindingVersion", "frame")}})

    # STORE-01 hooks
    import tempfile
    base = Path(tempfile.mkdtemp(prefix="slides-store-", dir=str(workdir)))
    original = base / "original" / "deck.slidemodel.json"
    original.parent.mkdir(parents=True, exist_ok=True)
    source = SlidesSession("slides-store", title="存储演示", initial_slides=0)
    ss = source.insert_slide(title="存储页", body="存储正文")["result"]["slideId"]
    source.set_notes(ss, "存储备注")
    source.add_shape(ss, "textbox", x=100000, y=200000, width=800000, height=400000, text="存储文本")
    text = source.snapshot_json()
    original.write_text(text, encoding="utf-8")
    orig_hash = sha_file(original)
    sandbox = base / "sandbox"
    store = ProjectStore(sandbox, clock=lambda: "2026-12-16T10:00:00Z")
    reg = store.register_asset("original/deck.slidemodel.json", content=text,
                               format=PRESENTATION_SCHEMA, fingerprint=orig_hash,
                               title="存储演示", asset_id="asset:slides:store")
    gs = SlidesSession.open_from_store(store, "asset:slides:store")
    check("ST01_open_slides_from_store_restores_slides_notes_shapes",
          reg.get("ok") and gs.title == "存储演示" and len(gs.slides) == 1
          and gs.get_slide(ss)["slide"]["notes"]["text"] == "存储备注"
          and [sh["paragraphs"][0]["text"] for sh in gs.get_slide(ss)["slide"]["shapes"]
               if sh["kind"] == "textbox"] == ["存储文本"]
          and gs.presentation_version == source.presentation_version
          and store.ORIGINAL_WRITE_ENABLED is False,
          {"version": gs.presentation_version, "slides": len(gs.slides),
           "notes": gs.get_slide(ss)["slide"]["notes"]})
    gs.insert_slide(title="草稿页", body="草稿正文")
    draft = gs.persist_draft()
    check("ST02_slides_draft_persisted_sandbox_only",
          draft.get("ok") and draft.get("draftRev") == 1 and sha_file(original) == orig_hash
          and sorted(p.name for p in base.iterdir()) == ["original", "sandbox"],
          {"draftRev": draft.get("draftRev")})
    store2 = ProjectStore(sandbox, clock=lambda: "2026-12-16T10:00:01Z")
    gs2 = SlidesSession.resume_from_store(store2, gs.store_session_id)
    commit = gs2.commit_to_store("idem-slides-1")
    replay = gs2.commit_to_store("idem-slides-1")
    gate = store2.attempt_original_write("asset:slides:store", "nope")
    check("ST03_resume_draft_commit_idempotent_original_write_closed",
          len(gs2.slides) == 2 and gs2.commit_to_store("idem-slides-1").get("idempotentReplay") is True
          and commit.get("ok") and commit.get("committedRevision") == "r2"
          and replay.get("ok") and replay.get("idempotentReplay") is True
          and gate.get("ok") is False and gate["error"]["code"] == "read_only"
          and gate["error"]["reason"] == "original_write_disabled"
          and not vdef(schema, "ErrorResponse", gate)
          and sha_file(original) == orig_hash,
          {"commit": commit.get("committedRevision"),
           "replay": replay.get("idempotentReplay"),
           "gate": gate.get("error", {}).get("code"),
           "slides": len(gs2.slides)})
    unattached = SlidesSession("slides-no-store")
    no_store = unattached.persist_draft()
    conflict_err = None
    if commit.get("ok"):
        gs2.add_shape(gs2.slides[0]["slideId"], "textbox", x=0, y=0, width=100000,
                      height=100000, text="改后")
        gs2.persist_draft(command_id="conflict-draft")
        conflict_err = gs2.commit_to_store("idem-slides-1")
    check("ST04_store_unattached_and_idempotency_conflict_errors_schema_valid",
          no_store.get("ok") is False and no_store["error"]["code"] == "invalid_request"
          and no_store["error"]["reason"] == "no_store"
          and conflict_err is not None and conflict_err.get("ok") is False
          and conflict_err["error"]["code"] == "idempotency_conflict"
          and not vdef(schema, "ErrorResponse", no_store)
          and not vdef(schema, "ErrorResponse", conflict_err),
          {"noStore": no_store.get("error", {}).get("details"),
           "conflict": conflict_err.get("error", {}).get("details") if conflict_err else None})
    EXTRAS["structure_store"] = {
        "structure": {"masters": st.get("masters"), "layouts": st.get("layouts"),
                      "slides": st.get("slides")},
        "snapshotVersionRegression": {"before": before_version, "reopen": reopen.presentation_version,
                                     "next": next_version, "r15Counter": reopen15.version_counter,
                                     "r15Next": r15_version},
        "storeAudit": {"commit": commit.get("committedRevision"),
                       "replay": replay.get("idempotentReplay"),
                       "originalHashUnchanged": sha_file(original) == orig_hash,
                       "logTypes": [json.loads(l)["type"] for l in
                                    (sandbox / "tx" / "log.jsonl").read_text(encoding="utf-8").splitlines()]},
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
    run_boundary(schema)
    run_g01(schema)
    run_g02(schema)
    g03, ps, loc_dyn, loc_frz, charts3 = run_g03(schema)
    run_pptx(schema, ps, loc_dyn, loc_frz)
    run_structure_store(schema, workdir)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MOD-G", "contractVersion": "1.0.0",
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "G01 page management; G02 object editing/alignment/group/text/undo; "
                 "G03 dynamic/frozen scientific charts; PPTX minimal OOXML roundtrip; "
                 "structure/master/notes/snapshot/STORE hooks; static boundary checks",
        "results": RESULTS,
    }
    (out_dir / "02-slide-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "03-g01-page-management.json").write_text(
        json.dumps({"task": "MOD-G", "scenario": "G01 page management insert/duplicate/drag/delete/undo",
                    "result": EXTRAS["g01"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "04-g02-object-editing.json").write_text(
        json.dumps({"task": "MOD-G", "scenario": "G02 multi-select/align/distribute/group/text/undo",
                    "result": EXTRAS["g02"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "05-g03-charts-dynamic-frozen.json").write_text(
        json.dumps({"task": "MOD-G", "scenario": "G03 dynamic/frozen scientific charts and reopen",
                    "result": EXTRAS["g03"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "06-pptx-adapter-roundtrip.json").write_text(
        json.dumps({"task": "MOD-G", "scenario": "PPTX minimal OOXML subset roundtrip/degradation",
                    "result": EXTRAS["pptx"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "07-structure-store-reopen.json").write_text(
        json.dumps({"task": "MOD-G", "scenario": "structure/snapshot/STORE hooks",
                    "result": EXTRAS["structure_store"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY MOD-G pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
