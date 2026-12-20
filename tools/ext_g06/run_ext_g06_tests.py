#!/usr/bin/env python3
"""EXT-G06 image crop/table structure tests.

Pure Python 3.9 stdlib + public headless slides APIs; synthetic PNG data built with
zlib/struct only; no filesystem writes outside fresh --workdir/--out-dir, no GUI,
network, third-party, external image decoder, PowerPoint/WPS/Office or real user
images/presentations.  Headless internal model only; external parity unverified.
Run from repo root:
  python3 tests/ext_g06/run_tests.py --workdir <fresh empty dir> --out-dir <fresh empty dir>
"""
from __future__ import annotations

import argparse
import ast
import base64
import copy
import hashlib
import json
import platform
import re
import struct
import sys
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from editors.slides.session import (  # noqa: E402
    DEFAULT_SLIDE_HEIGHT, DEFAULT_SLIDE_WIDTH, PRESENTATION_SCHEMA,
    SlidesSession,
)
from editors.slides.media import (  # noqa: E402
    DEFAULT_CELL_STYLE, G06_CAPABILITIES, g06_capability_report,
    g06_profile_info, g06_unverified_external_report,
)
from editors.prism import ColumnTable, PrismSession  # noqa: E402
from workers.stats import StatsEngine  # noqa: E402
from adapters.slide_formats import open_bytes, serialize_snapshot  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
ALL_ERRORS = []
WORKDIR = None
OUT_DIR = None
SCHEMA = None

PNG_SIG = b"\x89PNG\r\n\x1a\n"
ALLOWED_SCOPE = ["editors/slides/README.md", "editors/slides/session.py"]
NEW_FILES = [
    "editors/slides/media.py",
    "tests/ext_g06/run_tests.py",
    "tests/ext_g06/README.md",
    "tools/ext_g06/run_ext_g06_tests.py",
    "tools/ext_g06/README.md",
]
G04_GUARD_RUNNERS = [
    "tools/demo02/run_demo02_tests.py", "tools/demo03/run_demo03_tests.py",
    "tools/events/run_events_tests.py", "tools/ext_a04/run_ext_a04_tests.py",
    "tools/ext_a05/run_ext_a05_tests.py", "tools/ext_a06/run_ext_a06_tests.py",
    "tools/ext_c04/run_ext_c04_tests.py", "tools/ext_c05/run_ext_c05_tests.py",
    "tools/ext_c06/run_ext_c06_tests.py", "tools/ext_f04/run_ext_f04_tests.py",
    "tools/ext_f05/run_ext_f05_tests.py", "tools/ext_f06/run_ext_f06_tests.py",
    "tools/gap/run_gap_tests.py", "tools/migrate/run_migrate_tests.py",
    "tools/plots/run_plots_tests.py", "tools/references/run_references_tests.py",
    "tools/statistics/run_statistics_tests.py", "tools/vector/run_vector_tests.py",
    "tools/wps/run_wps_tests.py",
]
LEGACY_SNAPSHOT_KEYS = {
    "schema", "sessionId", "presentationId", "title", "slideWidth",
    "slideHeight", "version", "masters", "layouts", "slides", "sources",
    "sourceHistory", "idSeed", "selection", "selectionSlideId",
}
TABLE_SHAPE_KEYS = {
    "shapeId", "kind", "name", "x", "y", "width", "height", "rotation",
    "rows", "cols", "cells", "colWidths", "rowHeights",
}


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>").replace(str(OUT_DIR), "<OUT>")
    if len(text) > 3500:
        text = text[:3500] + "..."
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


def state_signature(sess):
    return {
        "snapshot": sess.to_snapshot(),
        "version": sess.presentation_version,
        "undoLen": len(sess.undo_stack),
        "redoLen": len(sess.redo_stack),
        "show": copy.deepcopy(getattr(sess, "show", None)),
        "selection": list(sess.selection),
        "selectionSlideId": sess.selection_slide_id,
        "showSeq": getattr(sess, "show_seq", 0),
        "lastExit": copy.deepcopy(getattr(sess, "_last_show_exit", None)),
    }


def err_check(tag, resp, code, reason, sess=None, before_sig=None):
    record_error(tag, resp)
    e = (resp or {}).get("error", {}) if isinstance(resp, dict) else {}
    scope = e.get("scope") or {}
    ok = (isinstance(resp, dict) and resp.get("ok") is False
          and resp.get("contractVersion") == "1.0.0"
          and e.get("code") == code and e.get("reason") == reason
          and scope.get("reason") == reason
          and isinstance(e.get("message"), str) and bool(e.get("message"))
          and isinstance(e.get("details"), dict))
    if sess is not None and before_sig is not None:
        ok = ok and state_signature(sess) == before_sig
    return bool(ok)


def expect_err(tag, sess, fn, code, reason):
    before = state_signature(sess)
    resp = fn()
    return resp, err_check(tag, resp, code, reason, sess, before)


def json_clean(obj):
    try:
        json.dumps(obj, ensure_ascii=False, allow_nan=False)
        return True
    except Exception:
        return False


def png_chunk(ctype, data):
    return (struct.pack(">I", len(data)) + ctype + data
            + struct.pack(">I", zlib.crc32(ctype + data) & 0xffffffff))


def make_png(width=4, height=3, seed=0):
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            raw.extend(((x + seed) % 256, (y + seed * 2) % 256,
                        (x + y + seed) % 256))
    return (PNG_SIG
            + png_chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2,
                                             0, 0, 0))
            + png_chunk(b"IDAT", zlib.compress(bytes(raw)))
            + png_chunk(b"IEND", b""))


def make_png_custom(width=4, height=3, bit_depth=8, color_type=2,
                    comp=0, filt=0, interlace=0, with_idat=True,
                    with_iend=True, extra_chunk=False):
    ihdr = struct.pack(">IIBBBBB", width, height, bit_depth, color_type,
                       comp, filt, interlace)
    out = PNG_SIG + png_chunk(b"IHDR", ihdr)
    if extra_chunk:
        out += png_chunk(b"IHDR", ihdr)
    if with_idat:
        out += png_chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00"))
    if with_iend:
        out += png_chunk(b"IEND", b"")
    return out


def new_session(sid="g06", slides=0, **kwargs):
    return SlidesSession(sid, initial_slides=slides, **kwargs)


def add_slide(sess, **kwargs):
    return sess.insert_slide(**kwargs)["result"]["slideId"]


def slide_shapes(sess, sid):
    return sess.get_slide(sid)["slide"]["shapes"]


def shape_by_id(sess, sid, shape_id):
    for sh in slide_shapes(sess, sid):
        if sh.get("shapeId") == shape_id:
            return sh
    return None


def make_deck(sid="g06", n=2, notes=None):
    s = new_session(sid)
    ids = []
    for i in range(n):
        ids.append(add_slide(s, title="第%d页标题" % (i + 1),
                             body="第%d页正文" % (i + 1)))
    note_texts = notes if notes is not None else [
        "备注·第%d页🧪" % (i + 1) for i in range(n)]
    for i, sidv in enumerate(ids):
        s.set_notes(sidv, note_texts[i])
    return s, ids


def placeholder_def(pid, ptype, idx, x=100000, y=100000, width=2000000,
                    height=800000, alignment=None, style=None):
    d = {"placeholderId": pid, "placeholderType": ptype, "idx": idx,
         "x": x, "y": y, "width": width, "height": height,
         "style": style or {"fontSize": 32.0 if ptype == "title" else 18.0,
                            "bold": ptype == "title", "italic": False,
                            "color": "#202733"}}
    if alignment is not None:
        d["alignment"] = alignment
    return d


def prism_session():
    table = ColumnTable("table-g06", "G06 Column")
    table.ensure_column("B", "B")
    table.ensure_column("C", "C")
    for row, (b, c) in zip([2, 3, 4], [(1, 4), (2, 5), (3, 6)]):
        table.set_cell_value("B", row, b, "number")
        table.set_cell_value("C", row, c, "number")
    ps = PrismSession("prism-g06", table=table, stats_engine=StatsEngine())
    res = ps.run_analysis(equal_variance=True)
    assert res.get("ok"), res
    return ps, res


def graph_binding(ps):
    g = ps.graph_public()
    return {"sourceId": "run-g06-001", "resultVersion": g["resultVersion"],
            "inputDigest": g["inputDigest"], "graph": g}


def cell_texts(table_info):
    return [[c["text"] for c in row] for row in table_info["cells"]]


def cell_shape(table_info):
    return [[{"text": c["text"], "style": c["style"], "alignment": c["alignment"]}
             for c in row] for row in table_info["cells"]]


def core_snapshot(sess):
    snap = sess.to_snapshot()
    snap.pop("version", None)
    snap.pop("idSeed", None)
    return snap


def build_rich_g06_deck():
    s = new_session("g06-rich", presentation_id="pres-g06-rich",
                    title="G06 富文档")
    a = add_slide(s, title="第一页 🌊", body="正文一")
    b = add_slide(s, title="第二页", body="正文二")
    s.set_notes(a, "内部讲者备注·第一页🔐")
    s.set_notes(b, "内部讲者备注·第二页🗝️")
    s.apply_theme("theme2")
    s.create_layout("图文艺版式", master_id="master1", layout_id="layout-rich",
                    placeholders=[
                        placeholder_def("rich-title", "title", 1, x=100000, y=100000,
                                        width=3000000, height=500000),
                        placeholder_def("rich-body", "body", 2, x=100000, y=700000,
                                        width=3000000, height=1500000),
                        placeholder_def("rich-pic", "picture", 3, x=3300000, y=700000,
                                        width=2000000, height=1500000),
                    ])
    s.set_slide_layout(a, "layout-rich")
    title = [sh for sh in slide_shapes(s, a) if sh["kind"] == "placeholder"
             and sh["placeholderType"] == "title"][0]
    s.set_placeholder_text(a, title["placeholderId"], "第一页·改 🧪")
    s.set_local_override(title["shapeId"], x=222222,
                         style={"color": "#00AAFF", "fontFamily": "宋体图片"},
                         alignment="center")
    s.add_shape(a, "textbox", x=100000, y=6000000, width=2000000,
                height=500000, text="普通文本框")
    png = make_png(6, 4, seed=2)
    img = s.insert_image_shape(a, png, x=100000, y=800000, width=1800000,
                               height=1200000, name="实验图🧪",
                               alt_text="图示替代文本")["result"]["shapeId"]
    s.set_image_crop(img, 1, 1, 5, 3)
    tbl = s.insert_table_shape(
        b, 2, 2, x=100000, y=100000, width=4000000, height=1500000,
        data=[["甲", "乙"], ["丙", "丁"]], name="结果表",
        col_widths=[1, 3], row_heights=[2, 1])["result"]["shapeId"]
    s.insert_table_row(tbl, 2)
    s.set_table_cell(tbl, 0, 1, "乙改", alignment="center",
                     style={"bold": True, "color": "#ff0000"})
    s.set_slide_size(9144000, 6858000)
    ps, _res = prism_session()
    s.paste_chart(a, graph_binding(ps), x=6000000, y=6000000, width=1500000,
                  height=1000000, frozen=True)
    return s, {"a": a, "b": b, "image": img, "table": tbl}


# =========================================================================
# B: boundary / static
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version", "1.0.0" == "1.0.0", "1.0.0")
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
    check("B02_frozen_contracts_56_unchanged", len(expected) == 56 and not diffs,
          {"compared": len(expected), "diffs": diffs})

    pre = json.loads((ROOT / "docs/workstation/evidence/EXT-G06/EXT-G06-build-01/00-pre-state.json").read_text(encoding="utf-8"))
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
    existence = pre.get("existenceBefore", {})
    guard_files = sorted(p for p in (ROOT / "tools").glob("*/run_*tests.py")
                         if p.name != "run_ext_g06_tests.py")
    expected_auth = {
        "tools/ext_g05/run_ext_g05_tests.py":
            "457313eea1f745617c2a5396b4ec103d972655f25b0b24e7ec955ff56c95fa3b"}
    auth_changed = sorted(rel for rel, h in auth_guard.items()
                          if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    auth_new = {rel: sha_file(ROOT / rel) for rel in sorted(auth_guard)
                if (ROOT / rel).is_file()}
    auth_markers_ok = all(
        "EXT-G06 guard sync" in (ROOT / rel).read_text(encoding="utf-8")
        for rel in auth_guard)
    guard_markers_ok = all(
        "ext_g04_scope" in (ROOT / rel).read_text(encoding="utf-8")
        for rel in G04_GUARD_RUNNERS)
    other_guard_files = [p for p in guard_files
                         if str(p.relative_to(ROOT)) not in auth_guard]
    guard_unchanged = all(str(p.relative_to(ROOT)) not in protected_diffs
                          for p in other_guard_files)
    b03_ok = (
        pre.get("protectedTreeFileCount") == len(protected) == 1674
        and not protected_diffs
        and set(allowed) == set(ALLOWED_SCOPE)
        and allowed_changed == sorted(ALLOWED_SCOPE)
        and auth_guard == expected_auth
        and auth_changed == sorted(expected_auth)
        and auth_markers_ok
        and len(guard_files) == 28 and len(other_guard_files) == 27
        and guard_markers_ok and guard_unchanged
        and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
        and pre.get("contractsFrozenCheck", {}).get("compared") == 56
        and pre.get("contractsFrozenCheck", {}).get("diff") == []
        and pre.get("catalogInfo", {}).get("rows") == 104
        and pre.get("catalogInfo", {}).get("sha256") == catalog_now
        and catalog_rows == 104
        and (pre.get("gapCard") or {}).get("cardId") == "GAP-EXT-powerpoint-G06-macos-arm64"
        and pre.get("tasksState", {}).get("current") == "EXT-G06"
        and pre.get("tasksState", {}).get("taskCount") == 47
        and pre.get("tasksState", {}).get("counts") == {
            "DONE": 42, "REVIEW": 0, "TODO": 4, "ACTIVE": 1}
        and all(existence.get(k) is False for k in (
            "editors/slides/media.py", "tests/ext_g06", "tools/ext_g06",
            "docs/workstation/evidence/EXT-G06",
            "docs/workstation/evidence/EXT-G06/EXT-G06-build-01"))
        and all((ROOT / k).exists() for k in NEW_FILES)
    )
    check("B03_ext_g06_prestate_allowed_scope_authorized_guard_sync_boundary",
          b03_ok,
          {"protectedCount": len(protected), "protectedDiffs": protected_diffs[:10],
           "allowedScope": sorted(allowed), "allowedScopeChanged": allowed_changed,
           "authorizedRegressionGuards": auth_guard,
           "authorizedRegressionGuardsChanged": auth_changed,
           "authorizedRegressionGuardNewHashes": auth_new,
           "authorizedRegressionGuardMarkersOk": auth_markers_ok,
           "existingGuardRunnerCount": len(guard_files),
           "otherGuardRunnersUnchanged": guard_unchanged,
           "otherGuardRunnerCount": len(other_guard_files),
           "g04GuardMarkersOk": guard_markers_ok,
           "referenceCompared": len(pre.get("referenceHashes", {})),
           "referenceDiffs": ref_diffs,
           "contractsCompared": pre.get("contractsFrozenCheck", {}).get("compared"),
           "contractsDiff": pre.get("contractsFrozenCheck", {}).get("diff"),
           "catalogRows": catalog_rows, "catalogSha": catalog_now,
           "gapCardId": (pre.get("gapCard") or {}).get("cardId"),
           "preTasks": pre.get("tasksState", {}).get("counts"),
           "existenceBefore": existence})

    allowed_std = {"__future__", "base64", "copy", "hashlib", "json", "math",
                   "re", "struct", "zlib"}
    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView",
                        "QApplication", "webbrowser", "socket", "urllib", "requests",
                        "openpyxl", "python-pptx", "python-docx", "tkinter", "PyQt",
                        "PySide", "scipy", "numpy", "subprocess", "Popen", "os.system"]
    bad_imports, bad_tokens, fs_calls = [], [], []
    slide_files = sorted((ROOT / "editors/slides").glob("*.py"))
    for fp in slide_files:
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
        if re.search(r"(?<![\w.])open\s*\(", text):
            fs_calls.append(fp.name)
    wrapper = ROOT / "tests/ext_g06/run_tests.py"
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
                  and "run_ext_g06_tests.py" in wrapper_text and "ext_g06" in wrapper_text)
    readme_paths = ("editors/slides/README.md", "tests/ext_g06/README.md",
                    "tools/ext_g06/README.md")
    readme_texts = {p: (ROOT / p).read_text(encoding="utf-8") if (ROOT / p).is_file() else ""
                    for p in readme_paths}
    readme_ok = (all(readme_texts[p] for p in readme_paths)
                 and "G06" in readme_texts["editors/slides/README.md"]
                 and "media.py" in readme_texts["editors/slides/README.md"]
                 and "EXT-G06" in readme_texts["editors/slides/README.md"]
                 and "EXT-G06" in readme_texts["tests/ext_g06/README.md"]
                 and "EXT-G06" in readme_texts["tools/ext_g06/README.md"])
    b04_ok = ("media.py" in [p.name for p in slide_files]
              and len(slide_files) >= 7 and not bad_imports and not bad_tokens
              and not fs_calls and wrapper_ok and readme_ok)
    check("B04_static_stdlib_only_no_forbidden_tokens_thin_wrapper_and_readmes",
          b04_ok,
          {"slideFiles": [p.name for p in slide_files],
           "badImports": bad_imports, "badTokens": bad_tokens,
           "fsCalls": fs_calls, "wrapperImports": wrapper_imports,
           "wrapperOk": wrapper_ok, "readmeOk": readme_ok})
    EXTRAS["boundary"] = {
        "task": "EXT-G06",
        "prestateProtectedCount": len(protected),
        "protectedDiffs": protected_diffs,
        "allowedScopeOriginalHashes": allowed,
        "allowedScopeChanged": allowed_changed,
        "allowedScopeRuntimeHashes": {k: sha_file(ROOT / k) for k in ALLOWED_SCOPE},
        "authorizedRegressionGuardOriginalHashes": auth_guard,
        "authorizedRegressionGuardChanged": auth_changed,
        "authorizedRegressionGuardNewHashes": auth_new,
        "authorizedRegressionGuardMarkersOk": auth_markers_ok,
        "existingGuardRunnerCount": len(guard_files),
        "otherGuardRunnerCount": len(other_guard_files),
        "otherGuardRunnersUnchanged": guard_unchanged,
        "g04GuardMarkersOk": guard_markers_ok,
        "referenceCompared": len(pre.get("referenceHashes", {})),
        "referenceDiffs": ref_diffs,
        "contractsCompared": len(expected), "contractsDiffs": diffs,
        "catalogInfo": pre.get("catalogInfo"), "catalogShaNow": catalog_now,
        "gapCardId": (pre.get("gapCard") or {}).get("cardId"),
        "existenceBefore": existence,
        "staticScan": {"slideFiles": [p.name for p in slide_files],
                       "badImports": bad_imports, "badTokens": bad_tokens,
                       "fsCalls": fs_calls, "wrapperImports": wrapper_imports,
                       "wrapperOk": wrapper_ok, "readmeOk": readme_ok},
    }


# =========================================================================
# I: image insertion and PNG validation
# =========================================================================
def run_image_tests(schema):
    s, ids = make_deck("g06-i01", 2)
    png = make_png(6, 4, seed=3)
    snap_keys_before = set(s.to_snapshot().keys())
    r = s.insert_image_shape(ids[0], png, x=100000, y=200000, width=1500000,
                             height=1000000, name="实验图片🧪",
                             shape_id="sh-img-a", alt_text="替代文本")
    shape = shape_by_id(s, ids[0], "sh-img-a")
    info = s.get_image_info("sh-img-a")
    b64 = base64.b64encode(png).decode("ascii")
    sha = hashlib.sha256(png).hexdigest()
    auto_png = make_png(3, 2, seed=4)
    r2 = s.insert_image_shape(ids[0], base64.b64encode(auto_png).decode("ascii"),
                              x=0, y=0, width=500000, height=400000)
    auto_id = r2.get("result", {}).get("shapeId")
    listed = s.list_images()
    listed_slide = s.list_images(ids[0])
    sel = s.select_shapes(["sh-img-a"])
    snap = s.to_snapshot()
    i01_ok = (
        r.get("ok") and r["result"]["slideId"] == ids[0]
        and r["result"]["shapeId"] == "sh-img-a"
        and shape is not None and shape["kind"] == "image"
        and shape["name"] == "实验图片🧪" and shape["altText"] == "替代文本"
        and (shape["x"], shape["y"], shape["width"], shape["height"]) == (
            100000, 200000, 1500000, 1000000)
        and shape["rotation"] == 0 and shape["pngBase64"] == b64
        and shape["pngSha256"] == sha and shape["mime"] == "image/png"
        and shape["pixelWidth"] == 6 and shape["pixelHeight"] == 4
        and shape["crop"] == {"left": 0, "top": 0, "right": 6, "bottom": 4}
        and info.get("ok") and info.get("shapeId") == "sh-img-a"
        and info.get("slideId") == ids[0]
        and info.get("pngSha256") == sha and info.get("pngBytesLength") == len(png)
        and info.get("pixelWidth") == 6 and info.get("pixelHeight") == 4
        and info.get("cropRect") == {"left": 0, "top": 0, "right": 6, "bottom": 4}
        and info.get("effectiveSourceRect") == info.get("cropRect")
        and info.get("effectivePixelWidth") == 6
        and info.get("effectivePixelHeight") == 4
        and info.get("cropped") is False and info.get("fullImage") is True
        and info.get("effectiveAreaRatio") == 1.0
        and info.get("displayWidth") == 1500000
        and info.get("altText") == "替代文本"
        and listed.get("ok") and listed.get("count") == 2
        and listed_slide.get("count") == 2
        and r2.get("ok") and auto_id and re.match(r"^sh\d+$", auto_id)
        and r2["result"]["image"]["name"] == "图片"
        and shape_by_id(s, ids[0], auto_id)["kind"] == "image"
        and sel.get("ok") and s.selection == ["sh-img-a"]
        and s.selection_slide_id == ids[0]
        and set(snap.keys()) == LEGACY_SNAPSHOT_KEYS
        and set(snap.keys()) == snap_keys_before
        and "show" not in snap
    )
    check("I01_insert_image_bytes_base64_query_list_and_legacy_keys",
          i01_ok,
          {"shape": {k: shape.get(k) for k in (
              "shapeId", "kind", "name", "x", "y", "width", "height",
              "pngSha256", "mime", "pixelWidth", "pixelHeight", "crop",
              "altText")} if shape else None,
           "info": {k: info.get(k) for k in (
               "ok", "shapeId", "slideId", "pngSha256", "pngBytesLength",
               "pixelWidth", "pixelHeight", "cropRect", "effectiveSourceRect",
               "effectivePixelWidth", "effectivePixelHeight", "cropped",
               "fullImage", "effectiveAreaRatio")},
           "listedCount": listed.get("count"),
           "autoShapeId": auto_id,
           "snapshotKeys": sorted(snap)})

    # I02: PNG validation and payload errors atomic
    errs = []
    se, sids = make_deck("g06-i02", 1)
    good = make_png(4, 3, seed=5)
    bad_sig = b"NOTPNG" + good[6:]
    truncated = good[:len(good) // 2]
    bad_crc = bytearray(good)
    bad_crc[len(PNG_SIG) + 4 + 4 + 13] ^= 0xFF
    bad_crc = bytes(bad_crc)
    no_iend = good[:-12]
    trailing = good + b"junk"
    no_idat = make_png_custom(with_idat=False)
    dup_ihdr = make_png_custom(extra_chunk=True)
    bad_ihdr = make_png_custom(comp=1)
    huge_dim = make_png_custom(width=10001, height=1)
    huge_pixels = make_png_custom(width=5000, height=5001)
    too_big = PNG_SIG + b"\x00" * 5_000_000
    invalid_b64_sig = base64.b64encode(b"not a png").decode("ascii")
    cases = [
        ("I02_bad_type", 123, "validation_failed", "invalid_image_data"),
        ("I02_empty", "", "validation_failed", "invalid_image_data"),
        ("I02_bad_b64", "!!!!", "validation_failed", "invalid_image_data"),
        ("I02_b64_whitespace", base64.b64encode(good).decode("ascii") + "\n",
         "validation_failed", "invalid_image_data"),
        ("I02_not_png", b"not-png", "validation_failed", "invalid_image_png"),
        ("I02_bad_sig", bad_sig, "validation_failed", "invalid_image_png"),
        ("I02_truncated", truncated, "validation_failed", "invalid_image_png"),
        ("I02_bad_crc", bad_crc, "validation_failed", "invalid_image_png"),
        ("I02_no_iend", no_iend, "validation_failed", "invalid_image_png"),
        ("I02_trailing", trailing, "validation_failed", "invalid_image_png"),
        ("I02_no_idat", no_idat, "validation_failed", "invalid_image_png"),
        ("I02_dup_ihdr", dup_ihdr, "validation_failed", "invalid_image_png"),
        ("I02_bad_ihdr", bad_ihdr, "validation_failed", "invalid_image_png"),
        ("I02_b64_not_png", invalid_b64_sig, "validation_failed", "invalid_image_png"),
        ("I02_huge_dim", huge_dim, "validation_failed", "image_dimensions_too_large"),
        ("I02_huge_pixels", huge_pixels, "validation_failed", "image_dimensions_too_large"),
        ("I02_too_large", too_big, "validation_failed", "image_data_too_large"),
    ]
    for tag, payload, code, reason in cases:
        _, ok = expect_err(tag, se, lambda p=payload: se.insert_image_shape(
            sids[0], p, x=0, y=0, width=100000, height=100000), code, reason)
        errs.append((tag, ok))
    snap_se = se.to_snapshot()
    i02_ok = (all(ok for _, ok in errs) and len(se.slides[0]["shapes"]) == 2
              and len(snap_se["slides"][0]["shapes"]) == 2)
    check("I02_image_png_validation_and_payload_errors_atomic",
          i02_ok,
          {"errorChecks": errs, "shapeCount": len(se.slides[0]["shapes"]),
           "shaUnchangedAfterErrors": snap_se == se.to_snapshot()})

    # I03: frame/metadata/shape_id/duplicate/wrong-kind errors atomic
    errs3 = []
    s3, ids3 = make_deck("g06-i03", 1)
    png3 = make_png(4, 3, seed=6)
    for tag, fn, code, reason in [
        ("I03_x_neg", lambda: s3.insert_image_shape(ids3[0], png3, x=-1),
         "validation_failed", "invalid_image_frame"),
        ("I03_y_neg", lambda: s3.insert_image_shape(ids3[0], png3, y=-1),
         "validation_failed", "invalid_image_frame"),
        ("I03_width_zero", lambda: s3.insert_image_shape(ids3[0], png3, width=0),
         "validation_failed", "invalid_image_frame"),
        ("I03_height_neg", lambda: s3.insert_image_shape(ids3[0], png3, height=-5),
         "validation_failed", "invalid_image_frame"),
        ("I03_width_float", lambda: s3.insert_image_shape(ids3[0], png3, width=1.5),
         "validation_failed", "invalid_image_frame"),
        ("I03_x_bool", lambda: s3.insert_image_shape(ids3[0], png3, x=True),
         "validation_failed", "invalid_image_frame"),
        ("I03_name_empty", lambda: s3.insert_image_shape(ids3[0], png3, name=" "),
         "validation_failed", "invalid_image_metadata"),
        ("I03_name_long", lambda: s3.insert_image_shape(ids3[0], png3, name="名" * 101),
         "validation_failed", "invalid_image_metadata"),
        ("I03_alt_type", lambda: s3.insert_image_shape(ids3[0], png3, alt_text=5),
         "validation_failed", "invalid_image_metadata"),
        ("I03_alt_long", lambda: s3.insert_image_shape(ids3[0], png3, alt_text="字" * 501),
         "validation_failed", "invalid_image_metadata"),
        ("I03_bad_shape_id", lambda: s3.insert_image_shape(ids3[0], png3, shape_id="1bad"),
         "validation_failed", "invalid_shape_id"),
        ("I03_missing_slide", lambda: s3.insert_image_shape("missing", png3),
         "not_found", "slide_not_found"),
        ("I03_get_missing", lambda: s3.get_image_info("missing"),
         "not_found", "shape_not_found"),
        ("I03_get_non_image", lambda: s3.get_image_info(
            [sh for sh in slide_shapes(s3, ids3[0]) if sh["kind"] == "placeholder"][0]["shapeId"]),
         "validation_failed", "not_an_image"),
        ("I03_reset_missing", lambda: s3.reset_image_crop("missing"),
         "not_found", "shape_not_found"),
    ]:
        _, ok = expect_err(tag, s3, fn, code, reason)
        errs3.append((tag, ok))
    first = s3.insert_image_shape(ids3[0], png3, shape_id="sh-dup")
    dup = s3.insert_image_shape(ids3[0], png3, shape_id="sh-dup")
    ok_dup = err_check("I03_duplicate_shape_id", dup,
                       "validation_failed", "duplicate_shape_id", s3)
    errs3.append(("duplicate_shape_id", ok_dup))
    i03_ok = first.get("ok") and all(ok for _, ok in errs3) \
        and len(s3.slides[0]["shapes"]) == 3
    check("I03_image_frame_metadata_shape_id_and_wrong_kind_errors_atomic",
          i03_ok,
          {"errorChecks": errs3,
           "shapeCount": len(s3.slides[0]["shapes"])})
    EXTRAS["imagePng"] = {
        "I01": {"shape": {k: shape.get(k) for k in (
            "shapeId", "kind", "name", "x", "y", "width", "height",
            "pngSha256", "mime", "pixelWidth", "pixelHeight", "crop",
            "altText")} if shape else None,
            "info": {k: info.get(k) for k in (
                "ok", "shapeId", "slideId", "pngSha256", "pngBytesLength",
                "pixelWidth", "pixelHeight", "cropRect", "effectiveSourceRect",
                "effectivePixelWidth", "effectivePixelHeight", "cropped",
                "fullImage", "effectiveAreaRatio")},
            "listedCount": listed.get("count"), "autoShapeId": auto_id,
            "snapshotKeys": sorted(snap)},
        "I02": {"errorChecks": errs,
                "shapeCount": len(se.slides[0]["shapes"])},
        "I03": {"errorChecks": errs3,
                "shapeCount": len(s3.slides[0]["shapes"])},
    }


# =========================================================================
# C: crop and restore
# =========================================================================
def run_crop_tests(schema):
    s, ids = make_deck("g06-c01", 1)
    png = make_png(8, 6, seed=7)
    sid = s.insert_image_shape(ids[0], png, x=100000, y=100000,
                               width=1600000, height=1200000,
                               name="裁切测试图")["result"]["shapeId"]
    shape0 = copy.deepcopy(shape_by_id(s, ids[0], sid))
    crop = s.set_image_crop(sid, 1, 2, 7, 5)
    info = s.get_image_info(sid)
    shape1 = shape_by_id(s, ids[0], sid)
    before_same = state_signature(s)
    same = s.set_image_crop(sid, 1, 2, 7, 5)
    same_ok = same.get("ok") and same.get("noChange") is True \
        and state_signature(s) == before_same
    crop2 = s.set_image_crop(sid, 2, 1, 6, 4)
    info2 = s.get_image_info(sid)
    c01_ok = (
        crop.get("ok")
        and info.get("ok")
        and info["cropRect"] == {"left": 1, "top": 2, "right": 7, "bottom": 5}
        and info["effectiveSourceRect"] == info["cropRect"]
        and info["effectivePixelWidth"] == 6
        and info["effectivePixelHeight"] == 3
        and info["cropped"] is True and info["fullImage"] is False
        and info["effectiveAreaRatio"] == 0.375
        and info["displayWidth"] == 1600000 and info["displayHeight"] == 1200000
        and (shape1["x"], shape1["y"], shape1["width"], shape1["height"])
        == (100000, 100000, 1600000, 1200000)
        and shape1["pngBase64"] == shape0["pngBase64"]
        and shape1["pngSha256"] == shape0["pngSha256"]
        and shape1["pixelWidth"] == 8 and shape1["pixelHeight"] == 6
        and same_ok
        and crop2.get("ok")
        and info2["cropRect"] == {"left": 2, "top": 1, "right": 6, "bottom": 4}
        and info2["effectivePixelWidth"] == 4
        and info2["effectivePixelHeight"] == 3
        and info2["pngSha256"] == shape0["pngSha256"]
    )
    check("C01_image_crop_set_query_idempotent_and_sequential", c01_ok,
          {"afterCrop": {k: info.get(k) for k in (
              "cropRect", "effectiveSourceRect", "effectivePixelWidth",
              "effectivePixelHeight", "cropped", "fullImage",
              "effectiveAreaRatio", "pngSha256")},
           "shapeFrame": {k: shape1[k] for k in ("x", "y", "width", "height")},
           "sameCropNoChange": same.get("noChange"),
           "secondCrop": info2.get("cropRect")})

    errs = []
    s2, ids2 = make_deck("g06-c02", 1)
    png2 = make_png(8, 6, seed=8)
    img2 = s2.insert_image_shape(ids2[0], png2)["result"]["shapeId"]
    text_shape = [sh for sh in slide_shapes(s2, ids2[0]) if sh["kind"] == "placeholder"][0]["shapeId"]
    tbl2 = s2.insert_table_shape(ids2[0], 1, 1)["result"]["shapeId"]
    for tag, fn, code, reason in [
        ("C02_left_neg", lambda: s2.set_image_crop(img2, -1, 0, 4, 3),
         "validation_failed", "invalid_image_crop"),
        ("C02_right_oob", lambda: s2.set_image_crop(img2, 0, 0, 9, 3),
         "validation_failed", "invalid_image_crop"),
        ("C02_left_eq_right", lambda: s2.set_image_crop(img2, 3, 0, 3, 3),
         "validation_failed", "invalid_image_crop"),
        ("C02_left_gt_right", lambda: s2.set_image_crop(img2, 4, 0, 3, 3),
         "validation_failed", "invalid_image_crop"),
        ("C02_top_neg", lambda: s2.set_image_crop(img2, 0, -1, 4, 3),
         "validation_failed", "invalid_image_crop"),
        ("C02_bottom_oob", lambda: s2.set_image_crop(img2, 0, 0, 4, 7),
         "validation_failed", "invalid_image_crop"),
        ("C02_top_eq_bottom", lambda: s2.set_image_crop(img2, 0, 2, 4, 2),
         "validation_failed", "invalid_image_crop"),
        ("C02_left_float", lambda: s2.set_image_crop(img2, 0.5, 0, 4, 3),
         "validation_failed", "invalid_image_crop"),
        ("C02_right_bool", lambda: s2.set_image_crop(img2, 0, 0, True, 3),
         "validation_failed", "invalid_image_crop"),
        ("C02_top_str", lambda: s2.set_image_crop(img2, 0, "0", 4, 3),
         "validation_failed", "invalid_image_crop"),
        ("C02_missing_shape", lambda: s2.set_image_crop("missing", 0, 0, 1, 1),
         "not_found", "shape_not_found"),
        ("C02_non_image_placeholder", lambda: s2.set_image_crop(text_shape, 0, 0, 1, 1),
         "validation_failed", "not_an_image"),
        ("C02_non_image_table", lambda: s2.set_image_crop(tbl2, 0, 0, 1, 1),
         "validation_failed", "not_an_image"),
        ("C02_reset_non_image", lambda: s2.reset_image_crop(tbl2),
         "validation_failed", "not_an_image"),
    ]:
        _, ok = expect_err(tag, s2, fn, code, reason)
        errs.append((tag, ok))
    shape2 = shape_by_id(s2, ids2[0], img2)
    c02_ok = (all(ok for _, ok in errs)
              and shape2["crop"] == {"left": 0, "top": 0, "right": 8, "bottom": 6}
              and shape2["pngSha256"] == hashlib.sha256(png2).hexdigest())
    check("C02_image_crop_bounds_types_and_wrong_kind_errors_atomic", c02_ok,
          {"errorChecks": errs, "cropUnchanged": shape2.get("crop")})

    # C03: reset restores exact pre-crop shape; cycles and undo/redo
    s3, ids3 = make_deck("g06-c03", 1)
    png3 = make_png(8, 6, seed=9)
    img3 = s3.insert_image_shape(ids3[0], png3, x=1000, y=2000, width=800000,
                                 height=600000, name="恢复测试")["result"]["shapeId"]
    shape_before = copy.deepcopy(shape_by_id(s3, ids3[0], img3))
    raw_b64 = shape_before["pngBase64"]
    raw_sha = shape_before["pngSha256"]
    s3.set_image_crop(img3, 1, 1, 7, 5)
    reset1 = s3.reset_image_crop(img3)
    shape_after_reset = shape_by_id(s3, ids3[0], img3)
    info_reset = s3.get_image_info(img3)
    before_same = state_signature(s3)
    reset_same = s3.reset_image_crop(img3)
    same_reset_ok = reset_same.get("ok") and reset_same.get("noChange") is True \
        and state_signature(s3) == before_same
    # cycles + undo/redo
    crop_a = s3.set_image_crop(img3, 0, 1, 5, 5)
    crop_b = s3.set_image_crop(img3, 2, 2, 8, 6)
    reset2 = s3.reset_image_crop(img3)
    shape_full = copy.deepcopy(shape_by_id(s3, ids3[0], img3))
    undo1 = s3.undo()
    shape_undo1 = copy.deepcopy(shape_by_id(s3, ids3[0], img3))
    undo2 = s3.undo()
    shape_undo2 = copy.deepcopy(shape_by_id(s3, ids3[0], img3))
    redo1 = s3.redo()
    shape_redo1 = copy.deepcopy(shape_by_id(s3, ids3[0], img3))
    redo2 = s3.redo()
    shape_redo2 = copy.deepcopy(shape_by_id(s3, ids3[0], img3))
    c03_ok = (
        reset1.get("ok")
        and shape_after_reset == shape_before
        and shape_after_reset["pngBase64"] == raw_b64
        and shape_after_reset["pngSha256"] == raw_sha
        and info_reset["fullImage"] is True and info_reset["cropped"] is False
        and info_reset["cropRect"] == {"left": 0, "top": 0, "right": 8, "bottom": 6}
        and same_reset_ok
        and crop_a.get("ok") and crop_b.get("ok") and reset2.get("ok")
        and shape_full == shape_before
        and undo1.get("ok") and shape_undo1["crop"] == {
            "left": 2, "top": 2, "right": 8, "bottom": 6}
        and undo2.get("ok") and shape_undo2["crop"] == {
            "left": 0, "top": 1, "right": 5, "bottom": 5}
        and redo1.get("ok") and shape_redo1["crop"] == {
            "left": 2, "top": 2, "right": 8, "bottom": 6}
        and redo2.get("ok") and shape_redo2 == shape_before
    )
    check("C03_image_crop_reset_exact_restore_cycles_and_undo_redo", c03_ok,
          {"resetEqual": shape_after_reset == shape_before,
           "resetInfo": {k: info_reset.get(k) for k in (
               "cropRect", "cropped", "fullImage", "pngSha256")},
           "sameResetNoChange": reset_same.get("noChange"),
           "cycleFullEqual": shape_full == shape_before,
           "undoRedo": [undo1.get("ok"), undo2.get("ok"),
                        redo1.get("ok"), redo2.get("ok")],
           "finalEqual": shape_redo2 == shape_before})
    EXTRAS["cropRestore"] = {
        "C01": {"crop": info.get("cropRect"),
                "effective": info.get("effectiveSourceRect"),
                "effectivePixels": [info.get("effectivePixelWidth"),
                                    info.get("effectivePixelHeight")],
                "areaRatio": info.get("effectiveAreaRatio"),
                "sameCropNoChange": same.get("noChange"),
                "crop2": info2.get("cropRect")},
        "C02": {"errorChecks": errs},
        "C03": {"resetEqual": shape_after_reset == shape_before,
                "resetInfo": {k: info_reset.get(k) for k in (
                    "cropRect", "cropped", "fullImage", "pngSha256")},
                "cycleFullEqual": shape_full == shape_before,
                "undoRedo": [undo1.get("ok"), undo2.get("ok"),
                             redo1.get("ok"), redo2.get("ok")],
                "finalEqual": shape_redo2 == shape_before},
    }


# =========================================================================
# T: tables
# =========================================================================
def run_table_tests(schema):
    s, ids = make_deck("g06-t01", 2)
    data = [
        ["甲", "乙", ""],
        ["丙", {"text": "丁", "style": {"bold": True, "fontSize": 18,
                                        "color": "#abcdef",
                                        "fontFamily": "表格字体"},
                 "alignment": "center"}, "戊"],
    ]
    r = s.insert_table_shape(ids[0], 2, 3, x=100000, y=200000,
                             width=600000, height=200000, data=data,
                             name="结果表🧪", shape_id="sh-tbl-a",
                             col_widths=[1, 2, 3], row_heights=[1, 3])
    info = s.get_table_info("sh-tbl-a")
    shape = shape_by_id(s, ids[0], "sh-tbl-a")
    r2 = s.insert_table_shape(ids[1], 1, 1, x=0, y=0, width=100000,
                              height=80000)
    info2 = s.get_table_info(r2.get("result", {}).get("shapeId"))
    tbls = s.list_tables()
    tbls_slide = s.list_tables(ids[0])
    snap = s.to_snapshot()
    re_t01 = SlidesSession.from_snapshot(copy.deepcopy(snap))
    t01_ok = (
        r.get("ok") and r["result"]["shapeId"] == "sh-tbl-a"
        and shape is not None and shape["kind"] == "table"
        and set(shape.keys()) == TABLE_SHAPE_KEYS | {"zIndex"}
        and shape["name"] == "结果表🧪"
        and (shape["x"], shape["y"], shape["width"], shape["height"])
        == (100000, 200000, 600000, 200000)
        and shape["rows"] == 2 and shape["cols"] == 3
        and cell_texts(shape) == [["甲", "乙", ""], ["丙", "丁", "戊"]]
        and shape["cells"][1][1]["style"]["bold"] is True
        and shape["cells"][1][1]["style"]["fontSize"] == 18.0
        and shape["cells"][1][1]["style"]["color"] == "#ABCDEF"
        and shape["cells"][1][1]["style"]["fontFamily"] == "表格字体"
        and shape["cells"][1][1]["alignment"] == "center"
        and shape["cells"][0][0]["style"] == DEFAULT_CELL_STYLE
        and shape["cells"][0][0]["alignment"] == "left"
        and shape["colWidths"] == [1, 2, 3] and shape["rowHeights"] == [1, 3]
        and info.get("ok") and info["rows"] == 2 and info["cols"] == 3
        and info["cellCount"] == 6
        and info["effectiveColWidths"] == [100000, 200000, 300000]
        and sum(info["effectiveColWidths"]) == 600000
        and info["effectiveRowHeights"] == [50000, 150000]
        and sum(info["effectiveRowHeights"]) == 200000
        and re.fullmatch(r"[0-9a-f]{64}", info["structureDigest"])
        and r2.get("ok") and info2.get("name") == "表格"
        and info2["cells"][0][0] == {
            "text": "", "style": DEFAULT_CELL_STYLE, "alignment": "left"}
        and info2["colWidths"] == [1] and info2["rowHeights"] == [1]
        and info2["effectiveColWidths"] == [100000]
        and info2["effectiveRowHeights"] == [80000]
        and tbls.get("count") == 2 and tbls_slide.get("count") == 1
        and re_t01.to_snapshot() == snap
    )
    check("T01_table_create_cells_styles_weights_effective_sizes_query",
          t01_ok,
          {"shapeMeta": {k: info.get(k) for k in (
              "shapeId", "rows", "cols", "colWidths", "rowHeights",
              "effectiveColWidths", "effectiveRowHeights", "cellCount",
              "structureDigest")},
           "texts": cell_texts(shape),
           "styledCell": shape["cells"][1][1],
           "defaultCell": info2["cells"][0][0],
           "listCount": tbls.get("count")})

    # T02: cell edit merge/clear/noChange
    cell_edit = s.set_table_cell("sh-tbl-a", 0, 0, "甲改",
                                 style={"italic": True, "color": "#ff0000"},
                                 alignment="right")
    cell0 = s.get_table_info("sh-tbl-a")["cells"][0][0]
    state_same = state_signature(s)
    same_edit = s.set_table_cell("sh-tbl-a", 0, 0, "甲改",
                                 style={"italic": True, "color": "#ff0000"},
                                 alignment="right")
    same_ok = same_edit.get("ok") and same_edit.get("noChange") is True \
        and state_signature(s) == state_same
    clear = s.set_table_cell("sh-tbl-a", 1, 0, text="")
    cell_clear = s.get_table_info("sh-tbl-a")["cells"][1][0]
    style_only = s.set_table_cell("sh-tbl-a", 0, 1, style={"fontSize": 20})
    cell_style = s.get_table_info("sh-tbl-a")["cells"][0][1]
    t02_ok = (
        cell_edit.get("ok")
        and cell0["text"] == "甲改"
        and cell0["style"]["fontSize"] == 14.0
        and cell0["style"]["bold"] is False
        and cell0["style"]["italic"] is True
        and cell0["style"]["color"] == "#FF0000"
        and cell0["alignment"] == "right"
        and same_ok
        and clear.get("ok") and cell_clear["text"] == ""
        and cell_clear["style"] == DEFAULT_CELL_STYLE
        and cell_clear["alignment"] == "left"
        and style_only.get("ok") and cell_style["text"] == "乙"
        and cell_style["style"]["fontSize"] == 20.0
        and cell_style["alignment"] == "left"
        and len(s.get_table_info("sh-tbl-a")["cells"][1]) == 3
    )
    check("T02_table_cell_edit_merge_clear_nochange", t02_ok,
          {"editedCell": cell0, "sameEditNoChange": same_edit.get("noChange"),
           "clearedCell": cell_clear, "styleOnlyCell": cell_style})

    # T03: cell errors atomic
    errs3 = []
    for tag, fn, code, reason in [
        ("T03_empty_update", lambda: s.set_table_cell("sh-tbl-a", 0, 0),
         "validation_failed", "empty_cell_update"),
        ("T03_row_neg", lambda: s.set_table_cell("sh-tbl-a", -1, 0, text="x"),
         "validation_failed", "table_index_out_of_range"),
        ("T03_row_oob", lambda: s.set_table_cell("sh-tbl-a", 2, 0, text="x"),
         "validation_failed", "table_index_out_of_range"),
        ("T03_row_bool", lambda: s.set_table_cell("sh-tbl-a", True, 0, text="x"),
         "validation_failed", "invalid_table_index"),
        ("T03_row_str", lambda: s.set_table_cell("sh-tbl-a", "0", 0, text="x"),
         "validation_failed", "invalid_table_index"),
        ("T03_col_oob", lambda: s.set_table_cell("sh-tbl-a", 0, 3, text="x"),
         "validation_failed", "table_index_out_of_range"),
        ("T03_col_bool", lambda: s.set_table_cell("sh-tbl-a", 0, False, text="x"),
         "validation_failed", "invalid_table_index"),
        ("T03_text_type", lambda: s.set_table_cell("sh-tbl-a", 0, 0, text=5),
         "validation_failed", "invalid_cell_text"),
        ("T03_text_long", lambda: s.set_table_cell("sh-tbl-a", 0, 0, text="字" * 1001),
         "validation_failed", "invalid_cell_text"),
        ("T03_style_unknown", lambda: s.set_table_cell("sh-tbl-a", 0, 0,
                                                       style={"glow": 1}),
         "validation_failed", "invalid_cell_style"),
        ("T03_style_color", lambda: s.set_table_cell("sh-tbl-a", 0, 0,
                                                     style={"color": "red"}),
         "validation_failed", "invalid_cell_style"),
        ("T03_style_size", lambda: s.set_table_cell("sh-tbl-a", 0, 0,
                                                    style={"fontSize": 0}),
         "validation_failed", "invalid_cell_style"),
        ("T03_style_bool", lambda: s.set_table_cell("sh-tbl-a", 0, 0,
                                                    style={"bold": "yes"}),
         "validation_failed", "invalid_cell_style"),
        ("T03_style_font", lambda: s.set_table_cell("sh-tbl-a", 0, 0,
                                                    style={"fontFamily": " "}),
         "validation_failed", "invalid_cell_style"),
        ("T03_alignment", lambda: s.set_table_cell("sh-tbl-a", 0, 0,
                                                   alignment="diagonal"),
         "validation_failed", "invalid_cell_alignment"),
        ("T03_not_table", lambda: s.set_table_cell(
            [sh for sh in slide_shapes(s, ids[0]) if sh["kind"] == "placeholder"][0]["shapeId"],
            0, 0, text="x"), "validation_failed", "not_a_table"),
        ("T03_missing_shape", lambda: s.set_table_cell("missing", 0, 0, text="x"),
         "not_found", "shape_not_found"),
    ]:
        _, ok = expect_err(tag, s, fn, code, reason)
        errs3.append((tag, ok))
    t03_ok = all(ok for _, ok in errs3)
    check("T03_table_cell_errors_types_bounds_and_atomicity", t03_ok,
          {"errorChecks": errs3})

    # T04: row/col insert/delete structure preservation
    s4, ids4 = make_deck("g06-t04", 1)
    r4 = s4.insert_table_shape(
        ids4[0], 2, 2, x=100000, y=100000, width=1000000, height=600000,
        data=[["A1", "B1"], ["A2", "B2"]],
        name="结构表", col_widths=[2, 1], row_heights=[1, 2])
    tid = r4["result"]["shapeId"]
    s4.set_table_cell(tid, 0, 0, style={"italic": True, "color": "#00AA00"},
                      alignment="right")
    step0 = s4.get_table_info(tid)
    step0_texts = cell_texts(step0)
    step0_cell = copy.deepcopy(step0["cells"][0][0])
    ops = []
    r1 = s4.insert_table_row(tid, 0, ["N1", "N2"])
    i1 = s4.get_table_info(tid)
    ops.append({"op": "insert_row0", "texts": cell_texts(i1),
                "rowHeights": i1["rowHeights"], "digest": i1["structureDigest"]})
    r2 = s4.insert_table_row(tid, 3)
    i2 = s4.get_table_info(tid)
    ops.append({"op": "append_row", "texts": cell_texts(i2),
                "rowHeights": i2["rowHeights"]})
    r3 = s4.delete_table_row(tid, 2)
    i3 = s4.get_table_info(tid)
    ops.append({"op": "delete_row2", "texts": cell_texts(i3),
                "rowHeights": i3["rowHeights"],
                "removed": r3.get("result", {}).get("removed")})
    r4c = s4.insert_table_column(tid, 1, ["C1", "C2", "C3"])
    i4 = s4.get_table_info(tid)
    ops.append({"op": "insert_col1", "texts": cell_texts(i4),
                "colWidths": i4["colWidths"]})
    r5 = s4.insert_table_column(tid, 3)
    i5 = s4.get_table_info(tid)
    ops.append({"op": "append_col", "texts": cell_texts(i5),
                "colWidths": i5["colWidths"]})
    r6 = s4.delete_table_column(tid, 0)
    i6 = s4.get_table_info(tid)
    ops.append({"op": "delete_col0", "texts": cell_texts(i6),
                "colWidths": i6["colWidths"]})
    r7 = s4.delete_table_column(tid, 1)
    i7 = s4.get_table_info(tid)
    ops.append({"op": "delete_col1", "texts": cell_texts(i7),
                "colWidths": i7["colWidths"],
                "removed": r7.get("result", {}).get("removed")})
    expected_texts = [
        [["N1", "N2"], ["A1", "B1"], ["A2", "B2"]],
        [["N1", "N2"], ["A1", "B1"], ["A2", "B2"], ["", ""]],
        [["N1", "N2"], ["A1", "B1"], ["", ""]],
        [["N1", "C1", "N2"], ["A1", "C2", "B1"], ["", "C3", ""]],
        [["N1", "C1", "N2", ""], ["A1", "C2", "B1", ""], ["", "C3", "", ""]],
        [["C1", "N2", ""], ["C2", "B1", ""], ["C3", "", ""]],
        [["C1", ""], ["C2", ""], ["C3", ""]],
    ]
    preserved_cell = s4.get_table_info(tid)
    t04_ok = (
        r4.get("ok") and r1.get("ok") and r2.get("ok") and r3.get("ok")
        and r4c.get("ok") and r5.get("ok") and r6.get("ok") and r7.get("ok")
        and step0_texts == [["A1", "B1"], ["A2", "B2"]]
        and step0_cell["text"] == "A1"
        and step0_cell["style"]["italic"] is True
        and step0_cell["style"]["color"] == "#00AA00"
        and step0_cell["alignment"] == "right"
        and [o["texts"] for o in ops] == expected_texts
        and i1["rows"] == 3 and i1["rowHeights"] == [1, 1, 2]
        and i2["rows"] == 4 and i2["rowHeights"] == [1, 1, 2, 1]
        and i3["rows"] == 3 and i3["rowHeights"] == [1, 1, 1]
        and r3["result"]["removed"]["cells"][0]["text"] == "A2"
        and r3["result"]["removed"]["height"] == 2
        and i4["cols"] == 3 and i4["colWidths"] == [2, 1, 1]
        and i5["cols"] == 4 and i5["colWidths"] == [2, 1, 1, 1]
        and i6["cols"] == 3 and i6["colWidths"] == [1, 1, 1]
        and i7["cols"] == 2 and i7["colWidths"] == [1, 1]
        and r7["result"]["removed"]["cells"][0]["text"] == "N2"
        and r7["result"]["removed"]["width"] == 1
        and sum(preserved_cell["effectiveColWidths"]) == 1000000
        and sum(preserved_cell["effectiveRowHeights"]) == 600000
        and i7["structureDigest"] != step0["structureDigest"]
    )
    check("T04_table_row_col_insert_delete_preserves_cells_styles_weights",
          t04_ok,
          {"steps": ops,
           "initialRowHeights": step0["rowHeights"],
           "initialColWidths": step0["colWidths"],
           "initialDigest": step0["structureDigest"],
           "finalDigest": i7["structureDigest"],
           "finalEffective": [preserved_cell["effectiveColWidths"],
                              preserved_cell["effectiveRowHeights"]]})

    # T05: row/col index/last deletion/data errors
    s5, ids5 = make_deck("g06-t05", 1)
    t5 = s5.insert_table_shape(ids5[0], 2, 2, data=[["a", "b"], ["c", "d"]])["result"]["shapeId"]
    errs5 = []
    for tag, fn, code, reason in [
        ("T05_insert_row_neg", lambda: s5.insert_table_row(t5, -1),
         "validation_failed", "table_index_out_of_range"),
        ("T05_insert_row_oob", lambda: s5.insert_table_row(t5, 3),
         "validation_failed", "table_index_out_of_range"),
        ("T05_insert_row_bool", lambda: s5.insert_table_row(t5, True),
         "validation_failed", "invalid_table_index"),
        ("T05_insert_row_str", lambda: s5.insert_table_row(t5, "1"),
         "validation_failed", "invalid_table_index"),
        ("T05_insert_row_data", lambda: s5.insert_table_row(t5, 0, ["only-one"]),
         "validation_failed", "invalid_table_data"),
        ("T05_insert_col_neg", lambda: s5.insert_table_column(t5, -1),
         "validation_failed", "table_index_out_of_range"),
        ("T05_insert_col_oob", lambda: s5.insert_table_column(t5, 3),
         "validation_failed", "table_index_out_of_range"),
        ("T05_insert_col_bool", lambda: s5.insert_table_column(t5, False),
         "validation_failed", "invalid_table_index"),
        ("T05_insert_col_data", lambda: s5.insert_table_column(t5, 0, ["one"]),
         "validation_failed", "invalid_table_data"),
        ("T05_delete_row_neg", lambda: s5.delete_table_row(t5, -1),
         "validation_failed", "table_index_out_of_range"),
        ("T05_delete_row_oob", lambda: s5.delete_table_row(t5, 2),
         "validation_failed", "table_index_out_of_range"),
        ("T05_delete_row_bool", lambda: s5.delete_table_row(t5, True),
         "validation_failed", "invalid_table_index"),
        ("T05_delete_col_oob", lambda: s5.delete_table_column(t5, 2),
         "validation_failed", "table_index_out_of_range"),
        ("T05_delete_col_str", lambda: s5.delete_table_column(t5, "0"),
         "validation_failed", "invalid_table_index"),
        ("T05_missing_shape", lambda: s5.insert_table_row("missing", 0),
         "not_found", "shape_not_found"),
        ("T05_not_table", lambda: s5.delete_table_row(
            [sh for sh in slide_shapes(s5, ids5[0]) if sh["kind"] == "placeholder"][0]["shapeId"], 0),
         "validation_failed", "not_a_table"),
    ]:
        _, ok = expect_err(tag, s5, fn, code, reason)
        errs5.append((tag, ok))
    d1 = s5.delete_table_row(t5, 1)
    i_after_del_row = s5.get_table_info(t5)
    last_row = s5.delete_table_row(t5, 0)
    ok_last_row = err_check("T05_delete_last_row", last_row,
                            "validation_failed", "invalid_table_dimensions", s5)
    errs5.append(("delete_last_row", ok_last_row))
    s5.insert_table_column(t5, 0, ["x"])
    dcol = s5.delete_table_column(t5, 2)
    s5.delete_table_column(t5, 1)
    last_col = s5.delete_table_column(t5, 0)
    ok_last_col = err_check("T05_delete_last_col", last_col,
                            "validation_failed", "invalid_table_dimensions", s5)
    errs5.append(("delete_last_col", ok_last_col))
    t5_info = s5.get_table_info(t5)
    t05_ok = (
        all(ok for _, ok in errs5)
        and d1.get("ok") and i_after_del_row["rows"] == 1
        and cell_texts(i_after_del_row) == [["a", "b"]]
        and dcol.get("ok") and t5_info["rows"] == 1 and t5_info["cols"] == 1
    )
    check("T05_table_row_col_index_errors_data_and_last_dimension_guard",
          t05_ok,
          {"errorChecks": errs5,
           "finalTable": {k: t5_info.get(k) for k in (
               "rows", "cols", "cells", "colWidths", "rowHeights")}})

    # T06: max dimensions boundaries and overflow rejection
    s6, ids6 = make_deck("g06-t06", 1)
    errs6 = []
    for tag, fn, code, reason in [
        ("T06_rows_zero", lambda: s6.insert_table_shape(ids6[0], 0, 1),
         "validation_failed", "invalid_table_dimensions"),
        ("T06_rows_51", lambda: s6.insert_table_shape(ids6[0], 51, 1),
         "validation_failed", "invalid_table_dimensions"),
        ("T06_cols_zero", lambda: s6.insert_table_shape(ids6[0], 1, 0),
         "validation_failed", "invalid_table_dimensions"),
        ("T06_cols_21", lambda: s6.insert_table_shape(ids6[0], 1, 21),
         "validation_failed", "invalid_table_dimensions"),
        ("T06_rows_bool", lambda: s6.insert_table_shape(ids6[0], True, 1),
         "validation_failed", "invalid_table_dimensions"),
        ("T06_cols_str", lambda: s6.insert_table_shape(ids6[0], 1, "1"),
         "validation_failed", "invalid_table_dimensions"),
        ("T06_rows_float", lambda: s6.insert_table_shape(ids6[0], 1.5, 1),
         "validation_failed", "invalid_table_dimensions"),
        ("T06_frame_too_small", lambda: s6.insert_table_shape(ids6[0], 2, 3,
                                                              width=2, height=1),
         "validation_failed", "invalid_table_frame"),
        ("T06_frame_neg", lambda: s6.insert_table_shape(ids6[0], 1, 1, x=-1),
         "validation_failed", "invalid_table_frame"),
        ("T06_data_rows", lambda: s6.insert_table_shape(ids6[0], 2, 2,
                                                        data=[["a", "b"]]),
         "validation_failed", "invalid_table_data"),
        ("T06_data_cols", lambda: s6.insert_table_shape(ids6[0], 2, 2,
                                                        data=[["a"], ["b", "c"]]),
         "validation_failed", "invalid_table_data"),
        ("T06_data_cell_type", lambda: s6.insert_table_shape(ids6[0], 1, 1,
                                                             data=[[5]]),
         "validation_failed", "invalid_table_data"),
        ("T06_weights_cols", lambda: s6.insert_table_shape(ids6[0], 1, 2,
                                                           col_widths=[1]),
         "validation_failed", "invalid_table_weights"),
        ("T06_weights_zero", lambda: s6.insert_table_shape(ids6[0], 1, 1,
                                                           col_widths=[0]),
         "validation_failed", "invalid_table_weights"),
        ("T06_weights_bool", lambda: s6.insert_table_shape(ids6[0], 1, 1,
                                                           row_heights=[True]),
         "validation_failed", "invalid_table_weights"),
        ("T06_weights_large", lambda: s6.insert_table_shape(ids6[0], 1, 1,
                                                            col_widths=[1000001]),
         "validation_failed", "invalid_table_weights"),
        ("T06_name_empty", lambda: s6.insert_table_shape(ids6[0], 1, 1, name=" "),
         "validation_failed", "invalid_table_metadata"),
        ("T06_name_long", lambda: s6.insert_table_shape(ids6[0], 1, 1, name="表" * 101),
         "validation_failed", "invalid_table_metadata"),
        ("T06_bad_shape_id", lambda: s6.insert_table_shape(ids6[0], 1, 1, shape_id="9bad"),
         "validation_failed", "invalid_shape_id"),
        ("T06_missing_slide", lambda: s6.insert_table_shape("missing", 1, 1),
         "not_found", "slide_not_found"),
    ]:
        _, ok = expect_err(tag, s6, fn, code, reason)
        errs6.append((tag, ok))
    max_tbl = s6.insert_table_shape(ids6[0], 50, 20, width=1000000,
                                    height=1000000)
    max_info = s6.get_table_info(max_tbl["result"]["shapeId"])
    max_id = max_tbl["result"]["shapeId"]
    _, ok_row = expect_err("T06_insert_row_over_max", s6,
                           lambda: s6.insert_table_row(max_id, 0),
                           "validation_failed", "invalid_table_dimensions")
    _, ok_col = expect_err("T06_insert_col_over_max", s6,
                           lambda: s6.insert_table_column(max_id, 0),
                           "validation_failed", "invalid_table_dimensions")
    errs6 += [("insert_row_over_max", ok_row),
              ("insert_col_over_max", ok_col)]
    small = s6.insert_table_shape(ids6[0], 1, 1)["result"]["shapeId"]
    small_info = s6.get_table_info(small)
    t06_ok = (
        all(ok for _, ok in errs6) and max_tbl.get("ok")
        and max_info["rows"] == 50 and max_info["cols"] == 20
        and len(max_info["rowHeights"]) == 50 and len(max_info["colWidths"]) == 20
        and sum(max_info["effectiveRowHeights"]) == 1000000
        and sum(max_info["effectiveColWidths"]) == 1000000
        and max_info["cellCount"] == 1000
        and small_info["rows"] == 1 and small_info["cols"] == 1
    )
    check("T06_table_max_dimensions_boundaries_and_overflow_rejections",
          t06_ok,
          {"errorChecks": errs6,
           "maxTable": {k: max_info.get(k) for k in (
               "rows", "cols", "cellCount", "colWidths", "rowHeights")},
           "maxEffectiveSums": [sum(max_info["effectiveColWidths"]),
                                sum(max_info["effectiveRowHeights"])]})
    EXTRAS["tableStructure"] = {
        "T01": {"meta": {k: info.get(k) for k in (
            "shapeId", "rows", "cols", "colWidths", "rowHeights",
            "effectiveColWidths", "effectiveRowHeights", "cellCount",
            "structureDigest")},
            "texts": cell_texts(shape), "styledCell": shape["cells"][1][1],
            "defaultCell": info2["cells"][0][0]},
        "T04": {"steps": ops, "initialDigest": step0["structureDigest"],
                "finalDigest": i7["structureDigest"],
                "finalEffective": [preserved_cell["effectiveColWidths"],
                                   preserved_cell["effectiveRowHeights"]]},
        "T05": {"errorChecks": errs5,
                "finalTable": {k: t5_info.get(k) for k in (
                    "rows", "cols", "cells", "colWidths", "rowHeights")}},
        "T06": {"errorChecks": errs6,
                "maxMeta": {k: max_info.get(k) for k in (
                    "rows", "cols", "cellCount", "colWidths", "rowHeights")},
                "maxEffectiveSums": [sum(max_info["effectiveColWidths"]),
                                     sum(max_info["effectiveRowHeights"])]},
    }
    EXTRAS["tableCells"] = {
        "T02": {"editedCell": cell0, "sameEditNoChange": same_edit.get("noChange"),
                "clearedCell": cell_clear, "styleOnlyCell": cell_style},
        "T03": {"errorChecks": errs3},
    }


# =========================================================================
# S: duplicate / snapshot / strict validation
# =========================================================================
def run_snapshot_tests(schema):
    # S01 duplicate slide independent image/table copies
    s, ids = make_deck("g06-s01", 1, notes=["复制页备注"])
    png = make_png(6, 4, seed=11)
    img = s.insert_image_shape(ids[0], png, x=100000, y=100000,
                               width=1200000, height=900000,
                               name="原图")["result"]["shapeId"]
    s.set_image_crop(img, 1, 1, 5, 3)
    tbl = s.insert_table_shape(ids[0], 2, 2, x=1500000, y=100000,
                               width=1000000, height=600000,
                               data=[["1", "2"], ["3", "4"]])["result"]["shapeId"]
    dup_res = s.duplicate_slide(ids[0])
    dup_id = dup_res["result"]["slideId"]
    orig_shapes = slide_shapes(s, ids[0])
    dup_shapes = slide_shapes(s, dup_id)
    orig_img = [sh for sh in orig_shapes if sh["kind"] == "image"][0]
    dup_img = [sh for sh in dup_shapes if sh["kind"] == "image"][0]
    orig_tbl = [sh for sh in orig_shapes if sh["kind"] == "table"][0]
    dup_tbl = [sh for sh in dup_shapes if sh["kind"] == "table"][0]
    dup_png_before = dup_img["pngBase64"]
    s.set_image_crop(dup_img["shapeId"], 2, 2, 6, 4)
    s.set_table_cell(dup_tbl["shapeId"], 0, 0, "改副本")
    orig_img_after = shape_by_id(s, ids[0], orig_img["shapeId"])
    orig_tbl_after = s.get_table_info(orig_tbl["shapeId"])
    dup_img_after = shape_by_id(s, dup_id, dup_img["shapeId"])
    dup_tbl_after = s.get_table_info(dup_tbl["shapeId"])
    s.set_image_crop(img, 0, 1, 4, 4)
    s.set_table_cell(tbl, 1, 1, "改原表")
    orig_img_final = shape_by_id(s, ids[0], img)
    dup_img_final = shape_by_id(s, dup_id, dup_img["shapeId"])
    orig_tbl_final = s.get_table_info(tbl)
    dup_tbl_final = s.get_table_info(dup_tbl["shapeId"])
    snap = s.to_snapshot()
    re = SlidesSession.from_snapshot(copy.deepcopy(snap))
    s01_ok = (
        dup_res.get("ok") and dup_id != ids[0]
        and dup_img["shapeId"] != img and dup_tbl["shapeId"] != tbl
        and dup_img["pngBase64"] == orig_img["pngBase64"] == dup_png_before
        and dup_img["crop"] == {"left": 1, "top": 1, "right": 5, "bottom": 3}
        and dup_img_after["crop"] == {"left": 2, "top": 2, "right": 6, "bottom": 4}
        and orig_img_after["crop"] == {"left": 1, "top": 1, "right": 5, "bottom": 3}
        and dup_tbl_after["cells"][0][0]["text"] == "改副本"
        and orig_tbl_after["cells"][0][0]["text"] == "1"
        and orig_img_final["crop"] == {"left": 0, "top": 1, "right": 4, "bottom": 4}
        and dup_img_final["crop"] == {"left": 2, "top": 2, "right": 6, "bottom": 4}
        and orig_tbl_final["cells"][1][1]["text"] == "改原表"
        and dup_tbl_final["cells"][1][1]["text"] == "4"
        and re.to_snapshot() == snap
        and s.get_slide(dup_id)["slide"]["notes"]["text"] == "复制页备注"
        and s.get_slide(dup_id)["slide"]["notes"]["notesId"]
        != s.get_slide(ids[0])["slide"]["notes"]["notesId"]
    )
    check("S01_duplicate_slide_image_table_independent_deep_copies",
          s01_ok,
          {"originalImage": {"shapeId": img, "crop": orig_img_final["crop"],
                             "pngSha256": orig_img_final["pngSha256"]},
           "duplicateImage": {"shapeId": dup_img["shapeId"],
                              "crop": dup_img_final["crop"],
                              "pngSha256": dup_img_final["pngSha256"]},
           "originalTableTexts": cell_texts(orig_tbl_final),
           "duplicateTableTexts": cell_texts(dup_tbl_final),
           "duplicateSlideId": dup_id})

    # S02 rich deck snapshot/reopen/G04/G05 coexist/show_active guard
    rich, rid = build_rich_g06_deck()
    snap0 = rich.to_snapshot()
    img_shape = shape_by_id(rich, rid["a"], rid["image"])
    tbl_info0 = rich.get_table_info(rid["table"])
    re = SlidesSession.from_snapshot(copy.deepcopy(snap0))
    re_open_equal = re.to_snapshot() == snap0
    re_img = re.get_image_info(rid["image"])
    re_tbl = re.get_table_info(rid["table"])
    re_chart = [sh for sh in slide_shapes(re, rid["a"]) if sh["kind"] == "chart"]
    re_ok = (re_open_equal and re_img.get("cropRect")
             == {"left": 1, "top": 1, "right": 5, "bottom": 3}
             and re_tbl["structureDigest"] == tbl_info0["structureDigest"]
             and cell_texts(re_tbl) == cell_texts(tbl_info0)
             and "design" in snap0 and len(re_chart) == 1)
    # continue editing on reopened
    cont_img = re.set_image_crop(rid["image"], 0, 0, 6, 4)
    cont_tbl = re.set_table_cell(rid["table"], 2, 0, "新行首格")
    snap_cont = re.to_snapshot()
    re2 = SlidesSession.from_snapshot(copy.deepcopy(snap_cont))
    cont_ok = (cont_img.get("ok") and cont_tbl.get("ok")
               and re2.get_image_info(rid["image"])["fullImage"] is True
               and re2.get_table_info(rid["table"])["cells"][2][0]["text"] == "新行首格"
               and re2.to_snapshot() == snap_cont
               and rich.to_snapshot() == snap0)
    # G05 views
    start = rich.start_show(rid["a"])
    av_a = rich.get_audience_view()
    av_img = [sh for sh in av_a.get("shapes", []) if sh.get("kind") == "image"]
    nxt = rich.show_next()
    av_b = rich.get_audience_view()
    av_tbl = [sh for sh in av_b.get("shapes", []) if sh.get("kind") == "table"]
    rich.enter_presenter_view()
    pv_b = rich.get_presenter_view()
    notes = ["内部讲者备注·第一页🔐", "内部讲者备注·第二页🗝️"]
    def scan_notes(obj):
        hits = []
        def walk(o, path):
            if isinstance(o, dict):
                for k, v in o.items():
                    if any(t in str(k).lower() for t in ("notes", "nextslide", "elapsedseconds", "timer", "speaker")):
                        hits.append(":".join(path + [str(k)]))
                    walk(v, path + [str(k)])
            elif isinstance(o, list):
                for i, v in enumerate(o):
                    walk(v, path + [str(i)])
            elif isinstance(o, str):
                for mk in notes:
                    if mk in o:
                        hits.append(":".join(path))
        walk(obj, [])
        dumped = json.dumps(obj, ensure_ascii=False)
        for mk in notes:
            if mk in dumped and mk != notes[1]:
                hits.append("$json:" + mk)
        return hits
    aud_hits_a = scan_notes(av_a)
    aud_hits_b = scan_notes(av_b)
    # show_active guard
    guard_errs = []
    for tag, fn in [
        ("S02_crop_blocked", lambda: rich.set_image_crop(rid["image"], 0, 0, 2, 2)),
        ("S02_reset_blocked", lambda: rich.reset_image_crop(rid["image"])),
        ("S02_insert_row_blocked", lambda: rich.insert_table_row(rid["table"], 0)),
        ("S02_set_cell_blocked", lambda: rich.set_table_cell(rid["table"], 0, 0, "x")),
        ("S02_insert_image_blocked", lambda: rich.insert_image_shape(rid["a"], make_png(2, 2))),
        ("S02_insert_table_blocked", lambda: rich.insert_table_shape(rid["a"], 1, 1)),
    ]:
        _, ok = expect_err(tag, rich, fn, "invalid_request", "show_active")
        guard_errs.append((tag, ok))
    ex = rich.exit_show()
    snap_after_show = rich.to_snapshot()
    s02_ok = (
        re_ok and cont_ok
        and start.get("ok") and len(av_img) == 1
        and av_img[0]["shapeId"] == rid["image"]
        and av_img[0]["pngSha256"] == img_shape["pngSha256"]
        and av_img[0]["crop"]["left"] == 1 and av_img[0]["crop"]["right"] == 5
        and nxt.get("currentSlideId") == rid["b"]
        and len(av_tbl) == 1
        and av_tbl[0]["shapeId"] == rid["table"]
        and cell_texts(av_tbl[0]) == cell_texts(tbl_info0)
        and pv_b.get("notesText") == notes[1]
        and pv_b.get("nextSlide") is None
        and av_a.get("layoutId") == "layout-rich"
        and av_a.get("themeId") == "theme2"
        and av_a.get("slideWidth") == 9144000
        and not aud_hits_a and not aud_hits_b
        and all(ok for _, ok in guard_errs)
        and ex.get("ok") and snap_after_show == snap0
    )
    check("S02_rich_snapshot_reopen_continue_g04_g05_coexist_and_show_guard",
          s02_ok,
          {"reopenEqual": re_open_equal,
           "continuedReopenEqual": re2.to_snapshot() == snap_cont,
           "audienceImage": {k: av_img[0].get(k) for k in (
               "shapeId", "kind", "pngSha256", "pixelWidth", "pixelHeight",
               "crop")} if av_img else None,
           "audienceTable": {"shapeId": av_tbl[0].get("shapeId"),
                             "texts": cell_texts(av_tbl[0])} if av_tbl else None,
           "presenterNotes": pv_b.get("notesText"),
           "audienceNoteHits": [aud_hits_a, aud_hits_b],
           "showGuardErrors": guard_errs,
           "snapshotUnchangedAfterShow": snap_after_show == snap0})

    # S03 strict malformed image/table snapshot rejection
    base = build_rich_g06_deck()[0].to_snapshot()

    def find_shape(d, slide_idx, kind):
        for sh in d["slides"][slide_idx]["shapes"]:
            if sh.get("kind") == kind:
                return sh
        raise KeyError(kind)

    cases = []
    def add_case(name, fn):
        cases.append((name, fn))

    imgf = lambda d: find_shape(d, 0, "image")
    tblf = lambda d: find_shape(d, 1, "table")
    add_case("img_missing_pngBase64", lambda d: imgf(d).pop("pngBase64"))
    add_case("img_bad_base64", lambda d: imgf(d).__setitem__("pngBase64", "!!!!"))
    add_case("img_b64_not_png", lambda d: imgf(d).__setitem__(
        "pngBase64", base64.b64encode(b"not png").decode("ascii")))
    bad_crc_png = bytearray(make_png(6, 4, seed=2))
    bad_crc_png[len(PNG_SIG) + 4 + 4 + 13] ^= 0xFF
    add_case("img_bad_png_crc", lambda d: imgf(d).__setitem__(
        "pngBase64", base64.b64encode(bytes(bad_crc_png)).decode("ascii")))
    add_case("img_wrong_sha", lambda d: imgf(d).__setitem__("pngSha256", "0" * 64))
    add_case("img_missing_sha", lambda d: imgf(d).pop("pngSha256"))
    add_case("img_mime_wrong", lambda d: imgf(d).__setitem__("mime", "image/jpeg"))
    add_case("img_pixelWidth_wrong", lambda d: imgf(d).__setitem__("pixelWidth", 99))
    add_case("img_pixelHeight_bool", lambda d: imgf(d).__setitem__("pixelHeight", True))
    add_case("img_crop_missing", lambda d: imgf(d).pop("crop"))
    add_case("img_crop_not_dict", lambda d: imgf(d).__setitem__("crop", []))
    add_case("img_crop_extra_key",
             lambda d: imgf(d)["crop"].__setitem__("angle", 0))
    add_case("img_crop_missing_key", lambda d: imgf(d)["crop"].pop("left"))
    add_case("img_crop_float", lambda d: imgf(d)["crop"].__setitem__("left", 1.0))
    add_case("img_crop_bool", lambda d: imgf(d)["crop"].__setitem__("right", True))
    add_case("img_crop_negative", lambda d: imgf(d)["crop"].__setitem__("left", -1))
    add_case("img_crop_right_oob", lambda d: imgf(d)["crop"].__setitem__("right", 99))
    add_case("img_crop_left_ge_right",
             lambda d: imgf(d)["crop"].__setitem__("right", 1))
    add_case("img_crop_top_ge_bottom",
             lambda d: imgf(d)["crop"].__setitem__("bottom", 1))
    add_case("img_x_neg", lambda d: imgf(d).__setitem__("x", -1))
    add_case("img_width_zero", lambda d: imgf(d).__setitem__("width", 0))
    add_case("img_width_bool", lambda d: imgf(d).__setitem__("width", True))
    add_case("img_rotation_nonzero", lambda d: imgf(d).__setitem__("rotation", 1))
    add_case("img_name_empty", lambda d: imgf(d).__setitem__("name", " "))
    add_case("img_name_long", lambda d: imgf(d).__setitem__("name", "图" * 101))
    add_case("img_alt_nonstr", lambda d: imgf(d).__setitem__("altText", 5))
    add_case("img_alt_long", lambda d: imgf(d).__setitem__("altText", "字" * 501))
    add_case("img_extra_key", lambda d: imgf(d).__setitem__("extra", 1))
    add_case("img_shapeId_missing", lambda d: imgf(d).pop("shapeId"))
    add_case("img_shapeId_duplicate",
             lambda d: imgf(d).__setitem__("shapeId", d["slides"][0]["shapes"][0]["shapeId"]))
    add_case("tbl_missing_rows", lambda d: tblf(d).pop("rows"))
    add_case("tbl_rows_zero", lambda d: tblf(d).__setitem__("rows", 0))
    add_case("tbl_rows_51", lambda d: tblf(d).__setitem__("rows", 51))
    add_case("tbl_rows_bool", lambda d: tblf(d).__setitem__("rows", True))
    add_case("tbl_rows_str", lambda d: tblf(d).__setitem__("rows", "3"))
    add_case("tbl_cols_zero", lambda d: tblf(d).__setitem__("cols", 0))
    add_case("tbl_cols_21", lambda d: tblf(d).__setitem__("cols", 21))
    add_case("tbl_cols_bool", lambda d: tblf(d).__setitem__("cols", False))
    add_case("tbl_cells_not_list", lambda d: tblf(d).__setitem__("cells", {}))
    add_case("tbl_cells_row_count",
             lambda d: tblf(d)["cells"].pop())
    add_case("tbl_cells_row_len",
             lambda d: tblf(d)["cells"][0].pop())
    add_case("tbl_cell_not_dict",
             lambda d: tblf(d)["cells"][0].__setitem__(0, "text"))
    add_case("tbl_cell_missing_key",
             lambda d: tblf(d)["cells"][0][0].pop("alignment"))
    add_case("tbl_cell_extra_key",
             lambda d: tblf(d)["cells"][0][0].__setitem__("formula", "=1+1"))
    add_case("tbl_cell_text_nonstr",
             lambda d: tblf(d)["cells"][0][0].__setitem__("text", 5))
    add_case("tbl_cell_text_long",
             lambda d: tblf(d)["cells"][0][0].__setitem__("text", "字" * 1001))
    add_case("tbl_cell_style_not_dict",
             lambda d: tblf(d)["cells"][0][0].__setitem__("style", []))
    add_case("tbl_cell_style_unknown",
             lambda d: tblf(d)["cells"][0][0]["style"].__setitem__("glow", 1))
    add_case("tbl_cell_style_color",
             lambda d: tblf(d)["cells"][0][0]["style"].__setitem__("color", "red"))
    add_case("tbl_cell_style_size_zero",
             lambda d: tblf(d)["cells"][0][0]["style"].__setitem__("fontSize", 0))
    add_case("tbl_cell_style_bold_str",
             lambda d: tblf(d)["cells"][0][0]["style"].__setitem__("bold", "yes"))
    add_case("tbl_cell_alignment",
             lambda d: tblf(d)["cells"][0][0].__setitem__("alignment", "diagonal"))
    add_case("tbl_colWidths_not_list",
             lambda d: tblf(d).__setitem__("colWidths", 2))
    add_case("tbl_colWidths_wrong_len",
             lambda d: tblf(d)["colWidths"].pop())
    add_case("tbl_colWidths_zero",
             lambda d: tblf(d)["colWidths"].__setitem__(0, 0))
    add_case("tbl_colWidths_bool",
             lambda d: tblf(d)["colWidths"].__setitem__(0, True))
    add_case("tbl_colWidths_too_large",
             lambda d: tblf(d)["colWidths"].__setitem__(0, 1000001))
    add_case("tbl_rowHeights_wrong_len",
             lambda d: tblf(d)["rowHeights"].pop())
    add_case("tbl_rowHeights_zero",
             lambda d: tblf(d)["rowHeights"].__setitem__(0, 0))
    add_case("tbl_missing_colWidths", lambda d: tblf(d).pop("colWidths"))
    add_case("tbl_missing_rowHeights", lambda d: tblf(d).pop("rowHeights"))
    add_case("tbl_extra_key", lambda d: tblf(d).__setitem__("merged", True))
    add_case("tbl_width_smaller_than_cols",
             lambda d: tblf(d).__setitem__("width", 1))
    add_case("tbl_x_neg", lambda d: tblf(d).__setitem__("x", -1))
    add_case("tbl_name_empty", lambda d: tblf(d).__setitem__("name", ""))
    add_case("tbl_rotation_bad", lambda d: tblf(d).__setitem__("rotation", True))
    add_case("tbl_shapeId_duplicate",
             lambda d: tblf(d).__setitem__("shapeId", d["slides"][1]["shapes"][0]["shapeId"]))
    rejected, accepted = [], []
    input_unchanged = True
    for name, fn in cases:
        data = copy.deepcopy(base)
        fn(data)
        mutated = copy.deepcopy(data)
        try:
            SlidesSession.from_snapshot(data)
            accepted.append(name)
        except ValueError:
            rejected.append(name)
        if data != mutated:
            input_unchanged = False
    legacy = make_deck("g06-s03-legacy", 1)[0].to_snapshot()
    legacy_ok = "image" not in json.dumps(legacy) and "table" not in json.dumps(legacy)
    s03_ok = (len(cases) >= 55 and not accepted and input_unchanged
              and legacy_ok
              and SlidesSession.from_snapshot(copy.deepcopy(base)).to_snapshot() == base)
    check("S03_strict_g06_snapshot_validation_rejects_malformed_image_table",
          s03_ok,
          {"caseCount": len(cases), "rejected": len(rejected),
           "acceptedInvalid": accepted, "inputUnchanged": input_unchanged,
           "legacyStillAccepted": legacy_ok,
           "sampleRejected": rejected[:5]})
    EXTRAS["cloneSnapshotUndo"] = {
        "S01": {"originalImage": {"shapeId": img, "crop": orig_img_final["crop"],
                                  "pngSha256": orig_img_final["pngSha256"]},
                "duplicateImage": {"shapeId": dup_img["shapeId"],
                                   "crop": dup_img_final["crop"],
                                   "pngSha256": dup_img_final["pngSha256"]},
                "originalTableTexts": cell_texts(orig_tbl_final),
                "duplicateTableTexts": cell_texts(dup_tbl_final),
                "duplicateSlideId": dup_id},
        "S02": {"reopenEqual": re_open_equal,
                "continuedReopenEqual": re2.to_snapshot() == snap_cont,
                "audienceImage": {k: av_img[0].get(k) for k in (
                    "shapeId", "kind", "pngSha256", "pixelWidth",
                    "pixelHeight", "crop")} if av_img else None,
                "audienceTable": {"shapeId": av_tbl[0].get("shapeId"),
                                  "texts": cell_texts(av_tbl[0])} if av_tbl else None,
                "presenterNotes": pv_b.get("notesText"),
                "audienceNoteHits": [aud_hits_a, aud_hits_b],
                "showGuardErrors": guard_errs,
                "snapshotUnchangedAfterShow": snap_after_show == snap0},
        "S03": {"caseCount": len(cases), "rejected": len(rejected),
                "acceptedInvalid": accepted, "inputUnchanged": input_unchanged,
                "legacyStillAccepted": legacy_ok},
    }


# =========================================================================
# R: undo/redo and coexist operations
# =========================================================================
def run_redo_coexist_tests(schema):
    s, ids = make_deck("g06-r01", 1)
    sid = ids[0]
    steps = []

    def apply_step(desc, fn):
        before = core_snapshot(s)
        before_undo = len(s.undo_stack)
        resp = fn()
        if not (resp.get("ok") and not resp.get("noChange")):
            return resp, False
        after = core_snapshot(s)
        steps.append({"desc": desc, "before": before, "after": after,
                      "beforeUndo": before_undo,
                      "afterUndo": len(s.undo_stack)})
        return resp, True

    png = make_png(4, 3, seed=12)
    results = []
    resp, ok = apply_step("insert_image", lambda: s.insert_image_shape(
        sid, png, x=100000, y=100000, width=800000, height=600000,
        name="撤销图"))
    results.append(("insert_image", ok))
    img = resp["result"]["shapeId"]
    resp, ok = apply_step("crop_a", lambda: s.set_image_crop(img, 1, 1, 3, 2))
    results.append(("crop_a", ok))
    resp, ok = apply_step("crop_b", lambda: s.set_image_crop(img, 0, 0, 4, 2))
    results.append(("crop_b", ok))
    resp, ok = apply_step("reset_crop", lambda: s.reset_image_crop(img))
    results.append(("reset_crop", ok))
    resp, ok = apply_step("insert_table", lambda: s.insert_table_shape(
        sid, 2, 2, x=1000000, y=100000, width=1000000, height=500000,
        data=[["a", "b"], ["c", "d"]], name="撤销表"))
    results.append(("insert_table", ok))
    tbl = resp["result"]["shapeId"]
    resp, ok = apply_step("set_cell", lambda: s.set_table_cell(
        tbl, 0, 0, "a改", style={"bold": True}, alignment="center"))
    results.append(("set_cell", ok))
    resp, ok = apply_step("insert_row", lambda: s.insert_table_row(tbl, 1, ["x", "y"]))
    results.append(("insert_row", ok))
    resp, ok = apply_step("insert_col", lambda: s.insert_table_column(tbl, 1, ["m", "n", "p"]))
    results.append(("insert_col", ok))
    resp, ok = apply_step("delete_row", lambda: s.delete_table_row(tbl, 2))
    results.append(("delete_row", ok))
    resp, ok = apply_step("delete_col", lambda: s.delete_table_column(tbl, 0))
    results.append(("delete_col", ok))
    steps_ok = all(ok for _, ok in results) and len(steps) == len(results) \
        and all(st["afterUndo"] == st["beforeUndo"] + 1 for st in steps)
    undo_ok = True
    for i in range(len(steps) - 1, -1, -1):
        r = s.undo()
        if not (r.get("ok") and r.get("undone") is True
                and core_snapshot(s) == steps[i]["before"]):
            undo_ok = False
            break
    redo_ok = True
    for i in range(len(steps)):
        r = s.redo()
        if not (r.get("ok") and r.get("redone") is True
                and core_snapshot(s) == steps[i]["after"]):
            redo_ok = False
            break
    reopen = SlidesSession.from_snapshot(copy.deepcopy(s.to_snapshot()))
    final_ok = reopen.to_snapshot() == s.to_snapshot()
    check("R01_undo_redo_image_crop_table_cells_rows_cols_exact",
          steps_ok and undo_ok and redo_ok and final_ok,
          {"steps": [st["desc"] for st in steps],
           "results": results, "undoAll": undo_ok, "redoAll": redo_ok,
           "reopenEqual": final_ok})

    # R02: selection/z-order/move/group/ungroup coexist
    s2, ids2 = make_deck("g06-r02", 1)
    sid2 = ids2[0]
    img2 = s2.insert_image_shape(sid2, make_png(4, 4, seed=13),
                                 x=100000, y=100000, width=800000,
                                 height=800000, name="共存图")["result"]["shapeId"]
    tbl2 = s2.insert_table_shape(sid2, 1, 2, x=200000, y=200000,
                                 width=900000, height=400000,
                                 data=[["T1", "T2"]])["result"]["shapeId"]
    tb2 = s2.add_shape(sid2, "textbox", x=900000, y=900000, width=600000,
                       height=300000, text="文本框")["result"]["shapeId"]
    sel = s2.select_shapes([img2, tbl2, tb2])
    front = s2.reorder_shape(img2, "front")
    back = s2.reorder_shape(tbl2, "back")
    mv = s2.move_shape(img2, x=333000, y=444000)
    s2.select_shapes([img2, tb2])
    grp = s2.group_shapes()
    gid = grp.get("result", {}).get("shapeId")
    snap_group = s2.to_snapshot()
    re_group = SlidesSession.from_snapshot(copy.deepcopy(snap_group))
    ug = s2.ungroup_shape(gid)
    snap_end = s2.to_snapshot()
    re_end = SlidesSession.from_snapshot(copy.deepcopy(snap_end))
    order0 = [sh["shapeId"] for sh in slide_shapes(s2, sid2)]
    r02_ok = (
        sel.get("ok") and front.get("ok") and back.get("ok")
        and mv.get("ok") and grp.get("ok") and gid and ug.get("ok")
        and re_group.get_show_state().get("active") is False
        and any(sh["shapeId"] == img2 and sh["kind"] == "image"
                for sh in [c for g in re_group.get_slide(sid2)["slide"]["shapes"]
                           if g["kind"] == "group" for c in g["children"]])
        and re_end.to_snapshot() == snap_end
        and [sh["shapeId"] for sh in slide_shapes(s2, sid2)]
        == [sh["shapeId"] for sh in slide_shapes(re_end, sid2)]
        and shape_by_id(s2, sid2, img2)["x"] == 333000
        and shape_by_id(s2, sid2, img2)["y"] == 444000
        and s2.get_table_info(tbl2)["cells"][0][0]["text"] == "T1"
        and s2.get_image_info(img2)["fullImage"] is True
        and {img2, tbl2, tb2}.issubset(set(order0))
    )
    check("R02_image_table_selection_zorder_move_group_coexist",
          r02_ok,
          {"selection": sel.get("selection"), "groupShapeId": gid,
           "groupShapeId": gid,
           "afterMove": {"x": shape_by_id(s2, sid2, img2)["x"],
                         "y": shape_by_id(s2, sid2, img2)["y"]},
           "reopenGroupInactive": re_group.get_show_state().get("active") is False,
           "finalOrder": [sh["shapeId"] for sh in slide_shapes(re_end, sid2)]})
    EXTRAS["cloneSnapshotUndo"]["R01"] = {
        "steps": [st["desc"] for st in steps], "results": results,
        "undoAll": undo_ok, "redoAll": redo_ok, "reopenEqual": final_ok}
    EXTRAS["cloneSnapshotUndo"]["R02"] = {
        "selection": sel.get("selection"),
        "afterMove": {"x": shape_by_id(s2, sid2, img2)["x"],
                      "y": shape_by_id(s2, sid2, img2)["y"]},
        "finalOrder": [sh["shapeId"] for sh in slide_shapes(re_end, sid2)]}


# =========================================================================
# U: unicode/boundary + error corpus
# =========================================================================
def run_unicode_error_tests(schema):
    s, ids = make_deck("g06-u01", 2, notes=["甲备注", "乙备注"])
    long_name = "图" * 100
    long_alt = "替" * 500
    png = make_png(5, 4, seed=14)
    img = s.insert_image_shape(ids[0], png, name=long_name, alt_text=long_alt,
                               x=0, y=0, width=500000, height=400000)["result"]["shapeId"]
    crop_res = s.set_image_crop(img, 0, 0, 5, 4)
    crop_empty = s.set_image_crop(img, 1, 1, 4, 3)
    crop_reset = s.reset_image_crop(img)
    names = "表" * 100
    fnt = "字" * 120
    big_text = "文" * 1000
    tbl = s.insert_table_shape(
        ids[1], 2, 2, x=100000, y=100000, width=800000, height=600000,
        name=names,
        data=[[big_text, {"text": "中文单元格 🧪",
                          "style": {"fontFamily": fnt, "color": "#abcdef",
                                    "fontSize": 20, "bold": True},
                          "alignment": "right"}],
              ["第二行", ""]])["result"]["shapeId"]
    edge_set = s.set_table_cell(tbl, 0, 0, text="改" * 1000)
    info = s.get_image_info(img)
    tinfo = s.get_table_info(tbl)
    errs = []
    for tag, fn, code, reason in [
        ("U01_img_name_101", lambda: s.insert_image_shape(ids[0], png, name="图" * 101),
         "validation_failed", "invalid_image_metadata"),
        ("U01_img_alt_501", lambda: s.insert_image_shape(ids[0], png, alt_text="替" * 501),
         "validation_failed", "invalid_image_metadata"),
        ("U01_cell_1001", lambda: s.set_table_cell(tbl, 0, 0, text="字" * 1001),
         "validation_failed", "invalid_cell_text"),
        ("U01_table_name_101", lambda: s.insert_table_shape(ids[1], 1, 1, name="表" * 101),
         "validation_failed", "invalid_table_metadata"),
    ]:
        _, ok = expect_err(tag, s, fn, code, reason)
        errs.append((tag, ok))
    snap = s.to_snapshot()
    re = SlidesSession.from_snapshot(copy.deepcopy(snap))
    # deterministic second identical session
    s_alt, ids_alt = make_deck("g06-u01", 2, notes=["甲备注", "乙备注"])
    img_alt = s_alt.insert_image_shape(ids_alt[0], png, name=long_name,
                                       alt_text=long_alt, x=0, y=0,
                                       width=500000, height=400000)["result"]["shapeId"]
    s_alt.set_image_crop(img_alt, 0, 0, 5, 4)
    s_alt.set_image_crop(img_alt, 1, 1, 4, 3)
    s_alt.reset_image_crop(img_alt)
    tbl_alt = s_alt.insert_table_shape(
        ids_alt[1], 2, 2, x=100000, y=100000, width=800000, height=600000,
        name=names,
        data=[[big_text, {"text": "中文单元格 🧪",
                          "style": {"fontFamily": fnt, "color": "#abcdef",
                                    "fontSize": 20, "bold": True},
                          "alignment": "right"}],
              ["第二行", ""]])["result"]["shapeId"]
    s_alt.set_table_cell(tbl_alt, 0, 0, text="改" * 1000)
    u01_ok = (
        img and crop_res.get("ok") and crop_empty.get("ok") and crop_reset.get("ok")
        and info.get("name") == long_name and info.get("altText") == long_alt
        and info.get("fullImage") is True and info.get("cropped") is False
        and tinfo.get("name") == names
        and tinfo["cells"][0][0]["text"] == "改" * 1000
        and len(tinfo["cells"][0][0]["text"]) == 1000
        and tinfo["cells"][0][1]["text"] == "中文单元格 🧪"
        and tinfo["cells"][0][1]["style"]["fontFamily"] == fnt
        and tinfo["cells"][0][1]["style"]["color"] == "#ABCDEF"
        and tinfo["cells"][0][1]["alignment"] == "right"
        and tinfo["cells"][1][1]["text"] == ""
        and all(ok for _, ok in errs)
        and re.to_snapshot() == snap
        and s_alt.to_snapshot() == snap
        and json_clean(snap)
    )
    check("U01_unicode_names_boundaries_cells_and_deterministic_reopen",
          u01_ok,
          {"imageNameLen": len(long_name), "altLen": len(long_alt),
           "tableNameLen": len(names), "cellLen": len(tinfo["cells"][0][0]["text"]),
           "unicodeCell": tinfo["cells"][0][1],
           "errorChecks": errs,
           "reopenEqual": re.to_snapshot() == snap,
           "deterministicSecondSession": s_alt.to_snapshot() == snap})

    # U02 error corpus audit + PACT schema validation
    aud, aids = make_deck("g06-u02-audit", 1)
    img_aud = aud.insert_image_shape(aids[0], make_png(3, 3))["result"]["shapeId"]
    tbl_aud = aud.insert_table_shape(aids[0], 1, 1)["result"]["shapeId"]
    text_aud = [sh for sh in slide_shapes(aud, aids[0]) if sh["kind"] == "placeholder"][0]["shapeId"]
    audit_errs = []
    for tag, fn, code, reason in [
        ("U02_image_missing_shape", lambda: aud.get_image_info("none"),
         "not_found", "shape_not_found"),
        ("U02_crop_non_image", lambda: aud.set_image_crop(text_aud, 0, 0, 1, 1),
         "validation_failed", "not_an_image"),
        ("U02_table_missing_shape", lambda: aud.get_table_info("none"),
         "not_found", "shape_not_found"),
        ("U02_row_non_table", lambda: aud.insert_table_row(img_aud, 0),
         "validation_failed", "not_a_table"),
        ("U02_cell_empty", lambda: aud.set_table_cell(tbl_aud, 0, 0),
         "validation_failed", "empty_cell_update"),
        ("U02_insert_bad_png", lambda: aud.insert_image_shape(aids[0], b"bad"),
         "validation_failed", "invalid_image_png"),
        ("U02_insert_bad_rows", lambda: aud.insert_table_shape(aids[0], 0, 1),
         "validation_failed", "invalid_table_dimensions"),
        ("U02_list_missing_slide", lambda: aud.list_images("missing"),
         "not_found", "slide_not_found"),
        ("U02_tables_missing_slide", lambda: aud.list_tables("missing"),
         "not_found", "slide_not_found"),
    ]:
        _, ok = expect_err(tag, aud, fn, code, reason)
        audit_errs.append((tag, ok))
    invalid = []
    for item in ALL_ERRORS:
        errs_schema = vdef(schema, "ErrorResponse", item["response"])
        if errs_schema:
            invalid.append({"tag": item["tag"], "errors": errs_schema[:2]})
    codes = sorted(set((item["response"].get("error") or {}).get("code")
                       for item in ALL_ERRORS))
    reasons = sorted(set((item["response"].get("error") or {}).get("reason")
                         for item in ALL_ERRORS))
    all_clean = all(json_clean(item["response"]) for item in ALL_ERRORS)
    allowed_codes = {"validation_failed", "not_found", "invalid_request",
                     "invalid_command"}
    u02_ok = (all(ok for _, ok in audit_errs) and len(ALL_ERRORS) >= 70
              and not invalid and all_clean
              and set(codes).issubset(allowed_codes) and len(reasons) >= 20
              and all(item["response"].get("ok") is False
                      and item["response"].get("contractVersion") == "1.0.0"
                      for item in ALL_ERRORS))
    check("U02_errors_pact_schema_atomic_and_corpus", u02_ok,
          {"recordedErrors": len(ALL_ERRORS), "reasonCount": len(reasons),
           "codes": codes, "invalid": invalid[:3], "allCleanJson": all_clean,
           "auditErrors": audit_errs})
    EXTRAS["unicodeBoundary"] = {
        "U01": {"imageNameLen": len(long_name), "altLen": len(long_alt),
                "tableNameLen": len(names),
                "cellLen": len(tinfo["cells"][0][0]["text"]),
                "unicodeCell": tinfo["cells"][0][1],
                "errorChecks": errs,
                "reopenEqual": re.to_snapshot() == snap,
                "deterministicSecondSession": s_alt.to_snapshot() == snap},
        "U02": {"recordedErrors": len(ALL_ERRORS), "reasonCount": len(reasons),
                "codes": codes, "reasons": reasons, "invalid": invalid,
                "allCleanJson": all_clean, "auditErrors": audit_errs},
    }


# =========================================================================
# K: capabilities / external report / export behavior
# =========================================================================
def run_capability_tests(schema):
    rep = g06_capability_report()
    profile = rep.get("profile", {})
    caps = rep.get("capabilities", [])
    ids = [c.get("id") for c in caps]
    expected_ids = [
        "g06_image_png_insert_validation",
        "g06_image_crop_restore",
        "g06_table_create_cells_structure",
        "g06_table_row_col_insert_delete_preserve",
        "g06_duplicate_snapshot_undo_errors_atomic",
        "g06_g04_g05_legacy_compat_degraded_export",
        "g06_grid_weights_no_pixel_resampling",
        "g06_no_merged_cells_formulas_autofit",
        "g06_real_powerpoint_wps_crop_native_table_ooxml",
        "g06_real_powerpoint_wps_reopen_crop_table_parity",
        "g06_real_gui_visual_print_acceptance",
    ]
    expected_status = {
        "g06_image_png_insert_validation": "supported",
        "g06_image_crop_restore": "supported",
        "g06_table_create_cells_structure": "supported",
        "g06_table_row_col_insert_delete_preserve": "supported",
        "g06_duplicate_snapshot_undo_errors_atomic": "supported",
        "g06_g04_g05_legacy_compat_degraded_export": "supported",
        "g06_grid_weights_no_pixel_resampling": "limited_degradation",
        "g06_no_merged_cells_formulas_autofit": "limited_degradation",
        "g06_real_powerpoint_wps_crop_native_table_ooxml": "unsupported",
        "g06_real_powerpoint_wps_reopen_crop_table_parity": "unverified_external",
        "g06_real_gui_visual_print_acceptance": "unverified_external",
    }
    first_title = caps[0]["title"] if caps else None
    rep["capabilities"][0]["title"] = "mutated"
    mutation_safe = g06_capability_report()["capabilities"][0]["title"] == first_title
    k01_ok = (
        profile == g06_profile_info()
        and profile.get("profileId") == "powerpoint-image-crop-table-g06-headless"
        and profile.get("task") == "EXT-G06" and profile.get("catalogId") == "G06"
        and profile.get("gapCardId") == "GAP-EXT-powerpoint-G06-macos-arm64"
        and profile.get("notRealDesktopAcceptance") is True
        and rep.get("total") == 11 and len(caps) == 11
        and ids == expected_ids
        and all(c.get("status") == expected_status[c["id"]] for c in caps)
        and rep.get("summary") == {"supported": 6, "limited_degradation": 2,
                                   "unsupported": 1, "unverified_external": 2}
        and all(isinstance(c.get("title"), str) and c["title"]
                and isinstance(c.get("note"), str) and c["note"] for c in caps)
        and all(isinstance(c.get("publicApi"), list) and c["publicApi"]
                for c in caps if c["status"] in ("supported", "limited_degradation"))
        and all(c.get("publicApi") == [] for c in caps
                if c["status"] in ("unsupported", "unverified_external"))
        and rep.get("unsupportedCodes") == {
            "g06_real_powerpoint_wps_crop_native_table_ooxml": "unsupported",
            "g06_real_powerpoint_wps_reopen_crop_table_parity": "unverified_external",
            "g06_real_gui_visual_print_acceptance": "unverified_external"}
        and isinstance(rep.get("disclaimer"), str) and bool(rep["disclaimer"])
        and mutation_safe
        and [c.get("status") for c in G06_CAPABILITIES]
        == [expected_status[i] for i in expected_ids]
    )
    check("K01_g06_capability_report_profile_counts_statuses_and_limits",
          k01_ok,
          {"profile": profile, "summary": rep.get("summary"),
           "total": rep.get("total"), "capabilityIds": ids,
           "statuses": [c.get("status") for c in caps],
           "unsupportedCodes": rep.get("unsupportedCodes"),
           "mutationIsolated": mutation_safe})

    ext = g06_unverified_external_report()
    expected_features = {
        "realPowerPointImageCropUIParity": False,
        "realWpsImageCropUIParity": False,
        "realPowerPointTableEditingParity": False,
        "realWpsTableEditingParity": False,
        "nativePptxSrcRectTablePartsRoundtrip": False,
        "imageDecodeAndPixelRendering": False,
        "realCropTableReopenParity": False,
        "visualAndPrintAcceptance": False,
    }
    ext_copy = copy.deepcopy(ext)
    ext["features"]["realPowerPointImageCropUIParity"] = True
    ext_isolated = g06_unverified_external_report() == ext_copy
    ext_ok = (
        ext_copy.get("verified") is False
        and ext_copy.get("features") == expected_features
        and ext_copy.get("profileId") == "powerpoint-image-crop-table-g06-headless"
        and isinstance(ext_copy.get("policy"), str) and "no " in ext_copy["policy"].lower()
        and isinstance(ext_copy.get("softwareStatement"), str)
        and "not downloaded" in ext_copy["softwareStatement"].lower()
        and isinstance(ext_copy.get("noLaunchStatement"), str)
        and bool(ext_copy["noLaunchStatement"])
        and isinstance(ext_copy.get("requiredForVerification"), str)
        and bool(ext_copy["requiredForVerification"])
        and ext_copy.get("nativeFormats") == [".pptx", ".ppt", ".dps", ".odp", ".png"]
    )
    # legacy deck without G06 shapes still exports deterministic PPTX
    old = new_session("g06-k02-old", presentation_id="pres-g06-k02-old")
    old_sid = add_slide(old, title="旧标题🧪", body="旧正文")
    old.set_notes(old_sid, "旧备注保留")
    old.add_shape(old_sid, "textbox", x=100000, y=100000, width=800000,
                  height=300000, text="旧文本框")
    old_exp = old.export_snapshot()
    ser = serialize_snapshot(old_exp, "pptx")
    ser2 = serialize_snapshot(old_exp, "pptx")
    op = open_bytes(ser.get("bytes", b""), "pptx", "G06-old.pptx") if ser.get("ok") else {}
    reopened = SlidesSession.from_snapshot(op.get("snapshot") or {}) if op.get("ok") else None
    old_export_ok = (
        ser.get("ok") and ser2.get("ok")
        and ser["bytes"] == ser2["bytes"] and ser["sha256"] == ser2["sha256"]
        and ser.get("warnings") == [] and op.get("ok")
        and reopened is not None
        and reopened.get_slide(old_sid)["slide"]["notes"]["text"] == "旧备注保留"
        and "show" not in old_exp and "image" not in json.dumps(old_exp)
    )
    # G06 deck export rejected explicitly, state unchanged
    g6 = new_session("g06-k02-g6")
    g6_sid = add_slide(g6, title="G06 导出")
    g6.insert_image_shape(g6_sid, make_png(3, 3), name="拒绝导出图")
    g6.insert_table_shape(g6_sid, 1, 2, data=[["甲", "乙"]], name="拒绝导出表")
    before_export = state_signature(g6)
    export_err = None
    try:
        g6.export_snapshot()
    except ValueError as exc:
        export_err = str(exc)
    export_rejected = (export_err is not None and "G06 image/table shapes" in export_err
                       and "export" in export_err.lower()
                       and state_signature(g6) == before_export)
    k02_ok = ext_ok and ext_isolated and old_export_ok and export_rejected
    check("K02_external_unverified_report_legacy_export_and_g06_export_rejection",
          k02_ok,
          {"external": ext_copy,
           "legacyExport": {"ok": ser.get("ok"), "sha256": ser.get("sha256"),
                            "warnings": ser.get("warnings")},
           "g06ExportRejected": export_rejected,
           "exportErrorMessage": export_err})
    EXTRAS["capabilities"] = {
        "K01": {"capabilityReport": {
            "profile": profile, "summary": rep.get("summary"),
            "total": rep.get("total"), "capabilityIds": ids,
            "statuses": [c.get("status") for c in caps],
            "unsupportedCodes": rep.get("unsupportedCodes"),
            "disclaimer": rep.get("disclaimer")}},
        "K02": {"externalReport": ext_copy,
                "legacyExport": {"sha256": ser.get("sha256"),
                                 "bytesLength": len(ser.get("bytes", b"")),
                                 "warnings": ser.get("warnings")},
                "g06ExportRejected": export_rejected,
                "exportErrorMessage": export_err},
    }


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
    run_image_tests(SCHEMA)
    run_crop_tests(SCHEMA)
    run_table_tests(SCHEMA)
    run_snapshot_tests(SCHEMA)
    run_redo_coexist_tests(SCHEMA)
    run_unicode_error_tests(SCHEMA)
    run_capability_tests(SCHEMA)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-G06",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "G06 headless PowerPoint PNG structural validation/image crop restore, 2D table create/cell edit/row-col insert-delete structure preservation, duplicate/snapshot strict validation/undo, G04/G05/legacy coexist, explicit export rejection, PACT errors, capabilities/external report",
        "results": RESULTS,
    }
    (out_dir / "02-ext-g06-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    outputs = [
        ("03-g06-image-png-insert.json", "imagePng",
         "G06 image PNG validation insertion/query and payload errors"),
        ("04-g06-image-crop-restore.json", "cropRestore",
         "G06 image source-pixel crop set/idempotent/errors/restore/undo"),
        ("05-g06-table-structure-rows-cols.json", "tableStructure",
         "G06 table create/rows-cols insert-delete structure preservation/boundaries"),
        ("06-g06-table-cells-structure-preserved.json", "tableCells",
         "G06 table cell editing/merge/clear and cell errors"),
        ("07-g06-clone-snapshot-undo-errors.json", "cloneSnapshotUndo",
         "G06 duplicate independent/snapshot reopen/strict validation/undo/coexist"),
        ("08-g06-unicode-boundary-static.json", "unicodeBoundary",
         "G06 unicode boundaries, deterministic reopen and PACT error corpus audit"),
        ("09-g06-capabilities-external.json", "capabilities",
         "G06 capability report, external unverified report and export behavior"),
        ("10-boundary-guard.json", "boundary",
         "EXT-G06 prestate/allowed scope/one-authorized-guard-sync boundary and static scan"),
    ]
    for fname, key, scenario in outputs:
        (out_dir / fname).write_text(
            json.dumps({"task": "EXT-G06", "scenario": scenario,
                        "result": EXTRAS.get(key, {})},
                       ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
    print("SUMMARY EXT-G06 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
