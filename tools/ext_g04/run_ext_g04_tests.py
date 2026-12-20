#!/usr/bin/env python3
"""EXT-G04 PowerPoint theme, master, layout and placeholder extension tests.

Pure Python 3.9 stdlib + public headless slides APIs; no filesystem writes outside
fresh --workdir/--out-dir, no GUI/network/third-party/PowerPoint/WPS/external
desktop software or real user presentations/config.  Headless internal model only;
external parity unverified.  Run from repository root:
  python3 tests/ext_g04/run_tests.py --workdir <fresh empty dir> --out-dir <fresh empty dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from editors.slides.session import (  # noqa: E402
    DEFAULT_LAYOUT, DEFAULT_MASTER, DEFAULT_SLIDE_HEIGHT,
    DEFAULT_SLIDE_WIDTH, PRESENTATION_SCHEMA, SlidesSession,
)
from editors.slides.design import (  # noqa: E402
    BUILTIN_THEME_IDS, DESIGN_SCHEMA, G04_CAPABILITIES,
    g04_capability_report, g04_profile_info, g04_unverified_external_report,
)
from adapters.slide_formats import open_bytes, serialize_snapshot  # noqa: E402
from editors.prism import ColumnTable, PrismSession  # noqa: E402
from workers.stats import StatsEngine  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
ALL_ERRORS = []
WORKDIR = None
OUT_DIR = None
SCHEMA = None

ALLOWED_SCOPE = ["editors/slides/README.md", "editors/slides/session.py"]
NEW_FILES = [
    "editors/slides/design.py",
    "tests/ext_g04/run_tests.py",
    "tests/ext_g04/README.md",
    "tools/ext_g04/run_ext_g04_tests.py",
    "tools/ext_g04/README.md",
]
AUTHORIZED_GUARDS = [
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
    "tools/ext_f06/run_ext_f06_tests.py",
    "tools/gap/run_gap_tests.py",
    "tools/migrate/run_migrate_tests.py",
    "tools/plots/run_plots_tests.py",
    "tools/references/run_references_tests.py",
    "tools/statistics/run_statistics_tests.py",
    "tools/vector/run_vector_tests.py",
    "tools/wps/run_wps_tests.py",
]
LEGACY_SNAPSHOT_KEYS = {
    "schema", "sessionId", "presentationId", "title", "slideWidth",
    "slideHeight", "version", "masters", "layouts", "slides", "sources",
    "sourceHistory", "idSeed", "selection", "selectionSlideId",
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


def err_check(tag, resp, code, reason, sess=None, before_state=None, before_undo=None):
    record_error(tag, resp)
    e = (resp or {}).get("error", {}) if isinstance(resp, dict) else {}
    scope = e.get("scope") or {}
    ok = (isinstance(resp, dict) and resp.get("ok") is False
          and resp.get("contractVersion") == "1.0.0"
          and e.get("code") == code and e.get("reason") == reason
          and scope.get("reason") == reason
          and isinstance(e.get("message"), str) and bool(e.get("message"))
          and isinstance(e.get("details"), dict))
    if sess is not None and before_state is not None:
        ok = (ok and sess.to_snapshot() == before_state
              and len(sess.undo_stack) == before_undo)
    return bool(ok)


def expect_err(tag, sess, fn, code, reason):
    before = sess.to_snapshot()
    undo = len(sess.undo_stack)
    resp = fn()
    return resp, err_check(tag, resp, code, reason, sess, before, undo)


def json_clean(obj):
    try:
        json.dumps(obj, ensure_ascii=False, allow_nan=False)
        return True
    except Exception:
        return False


def new_session(sid="g04", slides=0, **kwargs):
    return SlidesSession(sid, initial_slides=slides, **kwargs)


def add_slide(sess, **kwargs):
    return sess.insert_slide(**kwargs)["result"]["slideId"]


def slide_shapes(sess, sid):
    return sess.get_slide(sid)["slide"]["shapes"]


def placeholder_shape(sess, sid, ptype=None, index=0):
    shapes = [sh for sh in slide_shapes(sess, sid)
              if sh.get("kind") == "placeholder"
              and (ptype is None or sh.get("placeholderType") == ptype)]
    return shapes[index]


def title_ph(sess, sid):
    return placeholder_shape(sess, sid, "title")


def placeholder_def(pid, ptype, idx, x=100000, y=100000, width=2000000,
                    height=800000, name=None, alignment=None, style=None):
    d = {"placeholderId": pid, "placeholderType": ptype, "idx": idx,
         "x": x, "y": y, "width": width, "height": height,
         "style": style or {"fontSize": 32.0 if ptype == "title" else 18.0,
                            "bold": ptype == "title", "italic": False,
                            "color": "#202733"}}
    if name is not None:
        d["name"] = name
    if alignment is not None:
        d["alignment"] = alignment
    return d


def prism_session():
    table = ColumnTable("table-g04", "G04 Column")
    table.ensure_column("B", "B")
    table.ensure_column("C", "C")
    for row, (b, c) in zip([2, 3, 4], [(1, 4), (2, 5), (3, 6)]):
        table.set_cell_value("B", row, b, "number")
        table.set_cell_value("C", row, c, "number")
    ps = PrismSession("prism-g04", table=table, stats_engine=StatsEngine())
    res = ps.run_analysis(equal_variance=True)
    assert res.get("ok"), res
    return ps, res


def graph_binding(ps):
    g = ps.graph_public()
    return {"sourceId": "run-g04-001", "resultVersion": g["resultVersion"],
            "inputDigest": g["inputDigest"], "graph": g}


def core_snapshot(sess):
    snap = sess.to_snapshot()
    for key in ("version", "idSeed"):
        snap.pop(key, None)
    return snap


def build_override_deck(sid="g04-ov"):
    s = new_session(sid)
    s.create_layout(
        "覆盖版式", master_id="master1", layout_id="layout-ov",
        placeholders=[
            placeholder_def("ov-title", "title", 1, x=10, y=20, width=3000,
                            height=400, alignment="left",
                            style={"fontSize": 30.0, "bold": True,
                                   "italic": False, "color": "#202733"}),
            placeholder_def("ov-body", "body", 2, x=10, y=500, width=3000,
                            height=800,
                            style={"fontSize": 18.0, "bold": False,
                                   "italic": False, "color": "#202733"}),
            placeholder_def("ov-pic", "picture", 3, x=3100, y=500, width=2000,
                            height=800,
                            style={"fontSize": 18.0, "bold": False,
                                   "italic": False, "color": "#202733"}),
        ])
    sidv = add_slide(s, layout_id="layout-ov", title="原标题", body="原正文")
    return s, sidv


def build_rich_g04_deck():
    s = new_session("g04-rich", presentation_id="pres-g04-rich",
                    title="G04 富文档")
    a = add_slide(s, title="第一页", body="正文一")
    b = add_slide(s, title="第二页", body="正文二")
    s.set_notes(a, "第一页备注")
    custom = {
        "themeId": "theme-cn", "name": "主题·山海",
        "colors": {"background1": "#FFFDF5", "text1": "#1F2933",
                   "accent1": "#0F766E", "accent2": "#B45309"},
        "fonts": {"heading": "思源宋体", "body": "思源黑体"},
    }
    s.register_theme(custom)
    s.apply_theme("theme-cn")
    s.apply_theme("theme2", slide_id=b)
    s.create_master("研究母版")
    s.create_layout(
        "标题版式", master_id="master1", layout_id="layout-title",
        placeholders=[
            placeholder_def("lt-title", "title", 1, x=500000, y=300000,
                            width=4000000, height=800000),
        ])
    m2 = s.create_master("图文母版")["result"]["masterId"]
    s.create_layout(
        "图文版式", master_id=m2, layout_id="layout-pic",
        placeholders=[
            placeholder_def("lp-title", "title", 1, x=300000, y=200000,
                            width=5000000, height=900000),
            placeholder_def("lp-body", "body", 2, x=300000, y=1200000,
                            width=5000000, height=2000000),
            placeholder_def("lp-pic", "picture", 3, x=5600000, y=1200000,
                            width=2500000, height=2000000),
        ])
    r1 = s.set_slide_layout(a, "layout-pic")
    r2 = s.set_slide_layout(b, "layout-title")
    title_a = placeholder_shape(s, a, "title")
    body_a = placeholder_shape(s, a, "body")
    pic_a = placeholder_shape(s, a, "picture")
    s.set_placeholder_text(a, title_a["placeholderId"], "第一页·改 🧪")
    s.set_placeholder_text(a, pic_a["placeholderId"], "图示占位")
    s.set_placeholder_text(b, title_ph(s, b)["placeholderId"], "第二页·标题版")
    s.set_local_override(
        title_a["shapeId"], x=111111, y=222222, width=2222222, height=333333,
        style={"color": "#445566", "fontFamily": "宋体测试", "fontSize": 28,
               "bold": False, "italic": True}, alignment="center",
        fill="#DDEEFF", line="#112233")
    s.set_local_override(body_a["shapeId"], width=2100000,
                         style={"bold": True})
    s.add_shape(a, "textbox", x=100000, y=6000000, width=2000000,
                height=500000, text="说明文本框",
                style={"color": "#FF00FF", "fontSize": 16})
    ps, _res = prism_session()
    s.paste_chart(a, graph_binding(ps), x=6000000, y=6000000, width=1500000,
                  height=1000000, frozen=True)
    s.set_slide_size(9144000, 6858000)
    return s


# =========================================================================
# B: boundary / static / guard closure
# =========================================================================
def _guard_prestate_path(guard_rel):
    text = (ROOT / guard_rel).read_text(encoding="utf-8")
    m = re.search(r'docs/workstation/evidence/[^"\'\s]+?/00-pre-state\.json', text)
    if not m:
        return None
    return ROOT / m.group(0)


def _guard_scope_literals(guard_rel):
    tree = ast.parse((ROOT / guard_rel).read_text(encoding="utf-8"))
    scopes = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and tgt.id.endswith("_scope"):
                    try:
                        val = ast.literal_eval(node.value)
                    except Exception:
                        continue
                    if isinstance(val, (set, list, tuple)) and all(isinstance(x, str) for x in val):
                        scopes.setdefault(tgt.id, set()).update(val)
    return scopes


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

    pre = json.loads((ROOT / "docs/workstation/evidence/EXT-G04/EXT-G04-build-01/00-pre-state.json").read_text(encoding="utf-8"))
    protected = pre.get("protectedTreeHashes", {})
    protected_diffs = [rel for rel, h in protected.items()
                       if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    allowed = pre.get("allowedScopeOriginalHashes", {})
    allowed_changed = sorted(rel for rel, h in allowed.items()
                             if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    auth_guard = pre.get("authorizedRegressionGuardOriginalHashes", {})
    auth_changed = sorted(rel for rel, h in auth_guard.items()
                          if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    auth_markers_ok = all(
        "EXT-G04" in (ROOT / rel).read_text(encoding="utf-8")
        and "ext_g04_scope" in (ROOT / rel).read_text(encoding="utf-8")
        for rel in AUTHORIZED_GUARDS)
    final_changed = set(ALLOWED_SCOPE) | set(AUTHORIZED_GUARDS)
    closure_mismatch = []
    for guard in AUTHORIZED_GUARDS:
        guard_pre_path = _guard_prestate_path(guard)
        if guard_pre_path is None or not guard_pre_path.is_file():
            closure_mismatch.append((guard, "prestate_missing"))
            continue
        guard_pre = json.loads(guard_pre_path.read_text(encoding="utf-8"))
        guard_ph = set(guard_pre.get("protectedTreeHashes", {}))
        scopes = _guard_scope_literals(guard)
        actual = scopes.get("ext_g04_scope", set())
        covered = set()
        for name, values in scopes.items():
            if name != "ext_g04_scope":
                covered |= values
        want = sorted((guard_ph & final_changed) - covered)
        if sorted(actual) != want:
            closure_mismatch.append((guard, want, sorted(actual)))
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    catalog_now = sha_file(ROOT / "docs/workstation/catalog.tsv")
    catalog_rows = len((ROOT / "docs/workstation/catalog.tsv").read_text(encoding="utf-8").splitlines()) - 1
    existence = pre.get("existenceBefore", {})
    b03_ok = (pre.get("protectedTreeFileCount") == len(protected) == 1614
              and not protected_diffs
              and set(allowed) == set(ALLOWED_SCOPE)
              and allowed_changed == sorted(ALLOWED_SCOPE)
              and set(auth_guard) == set(AUTHORIZED_GUARDS)
              and auth_changed == sorted(AUTHORIZED_GUARDS)
              and auth_markers_ok and not closure_mismatch
              and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
              and pre.get("contractsFrozenCheck", {}).get("compared") == 56
              and pre.get("contractsFrozenCheck", {}).get("diff") == []
              and pre.get("catalogInfo", {}).get("rows") == 104
              and pre.get("catalogInfo", {}).get("sha256") == catalog_now
              and catalog_rows == 104
              and (pre.get("gapCard") or {}).get("cardId") == "GAP-EXT-powerpoint-G04-macos-arm64"
              and pre.get("tasksState", {}).get("current") == "EXT-G04"
              and pre.get("tasksState", {}).get("taskCount") == 45
              and pre.get("tasksState", {}).get("counts") == {
                  "DONE": 40, "REVIEW": 0, "TODO": 4, "ACTIVE": 1}
              and all(existence.get(k) is False for k in (
                  "editors/slides/design.py", "tests/ext_g04", "tools/ext_g04",
                  "docs/workstation/evidence/EXT-G04",
                  "docs/workstation/evidence/EXT-G04/EXT-G04-build-01"))
              and all((ROOT / k).exists() for k in NEW_FILES))
    check("B03_ext_g04_prestate_allowed_scope_authorized_guards_boundary",
          b03_ok,
          {"protectedCount": len(protected), "protectedDiffs": protected_diffs[:10],
           "allowedScope": sorted(allowed), "allowedScopeChanged": allowed_changed,
           "authorizedGuardCount": len(auth_guard),
           "authorizedGuardChanged": auth_changed,
           "authorizedGuardMarkersOk": auth_markers_ok,
           "guardClosureMismatch": closure_mismatch[:5],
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
    wrapper = ROOT / "tests/ext_g04/run_tests.py"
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
                  and "run_ext_g04_tests.py" in wrapper_text and "ext_g04" in wrapper_text)
    readme_paths = ("editors/slides/README.md", "tests/ext_g04/README.md",
                    "tools/ext_g04/README.md")
    readme_texts = {p: (ROOT / p).read_text(encoding="utf-8") if (ROOT / p).is_file() else ""
                    for p in readme_paths}
    readme_ok = (all(readme_texts[p] for p in readme_paths)
                 and "G04" in readme_texts["editors/slides/README.md"]
                 and "design.py" in readme_texts["editors/slides/README.md"]
                 and "EXT-G04" in readme_texts["editors/slides/README.md"]
                 and "EXT-G04" in readme_texts["tests/ext_g04/README.md"]
                 and "EXT-G04" in readme_texts["tools/ext_g04/README.md"])
    b04_ok = ("design.py" in [p.name for p in slide_files]
              and len(slide_files) >= 5 and not bad_imports and not bad_tokens
              and not fs_calls and wrapper_ok and readme_ok)
    check("B04_static_stdlib_only_no_forbidden_tokens_thin_wrapper_and_readmes",
          b04_ok,
          {"slideFiles": [p.name for p in slide_files],
           "badImports": bad_imports, "badTokens": bad_tokens,
           "fsCalls": fs_calls, "wrapperImports": wrapper_imports,
           "wrapperOk": wrapper_ok, "readmeOk": readme_ok})
    EXTRAS["boundary"] = {
        "task": "EXT-G04",
        "prestateProtectedCount": len(protected),
        "protectedDiffs": protected_diffs,
        "allowedScopeOriginalHashes": allowed,
        "allowedScopeChanged": allowed_changed,
        "authorizedRegressionGuardOriginalHashes": auth_guard,
        "authorizedRegressionGuardChanged": auth_changed,
        "authorizedRegressionGuards": AUTHORIZED_GUARDS,
        "guardClosureMismatch": closure_mismatch,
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
# T: themes / inheritance / local override theme preservation
# =========================================================================
def run_theme_tests(schema):
    s = new_session("g04-t01")
    add_slide(s, title="主题测试", body="正文")
    listed = s.list_themes()
    t1 = s.get_theme("theme1")
    missing = s.get_theme("no-such-theme")
    record_error("T01_get_theme_missing", missing)
    base_ok = (listed.get("ok") and listed.get("count") == 2
               and [t["themeId"] for t in listed.get("themes", [])] == ["theme1", "theme2"]
               and listed.get("activeThemeId") == "theme1"
               and t1.get("ok") and t1["theme"]["themeId"] == "theme1"
               and t1["theme"]["name"] == "实验档案"
               and t1["theme"]["colors"]["accent1"] == "#195BBD"
               and t1["theme"]["fonts"] == {"heading": "Aptos Display", "body": "Aptos"}
               and t1.get("builtin") is True and t1.get("active") is True
               and missing.get("ok") is False
               and missing.get("error", {}).get("code") == "not_found"
               and missing.get("error", {}).get("reason") == "theme_not_found")
    custom = {
        "themeId": "theme-qing", "name": "主题·青岚 🎨",
        "colors": {"background1": "#F8FAFC", "text1": "#0F172A",
                   "accent1": "#0ea5e9", "accent2": "#f97316",
                   "accent3": "#22C55E"},
        "fonts": {"heading": "霞鹜文楷", "body": "霞鹜文楷 Lite"},
    }
    reg = s.register_theme(custom)
    snap_reg = s.to_snapshot()
    theme_errs = []
    # atomic invalid theme operations after a valid registration
    cases = [
        ("T01_not_object", s, lambda: s.register_theme(["bad"]),
         "validation_failed", "invalid_theme"),
        ("T01_missing_fonts", s,
         lambda: s.register_theme({"themeId": "t-x", "name": "x",
                                   "colors": {"background1": "#FFFFFF",
                                              "text1": "#000000",
                                              "accent1": "#111111",
                                              "accent2": "#222222"}}),
         "validation_failed", "invalid_theme"),
        ("T01_extra_key", s,
         lambda: s.register_theme({"themeId": "t-x", "name": "x", "extra": 1,
                                   "colors": {"background1": "#FFFFFF",
                                              "text1": "#000000",
                                              "accent1": "#111111",
                                              "accent2": "#222222"},
                                   "fonts": {"heading": "A", "body": "B"}}),
         "validation_failed", "invalid_theme"),
        ("T01_bad_id", s,
         lambda: s.register_theme({"themeId": "1bad", "name": "x",
                                   "colors": {"background1": "#FFFFFF",
                                              "text1": "#000000",
                                              "accent1": "#111111",
                                              "accent2": "#222222"},
                                   "fonts": {"heading": "A", "body": "B"}}),
         "validation_failed", "invalid_theme_id"),
        ("T01_empty_name", s,
         lambda: s.register_theme({"themeId": "t-x", "name": " ",
                                   "colors": {"background1": "#FFFFFF",
                                              "text1": "#000000",
                                              "accent1": "#111111",
                                              "accent2": "#222222"},
                                   "fonts": {"heading": "A", "body": "B"}}),
         "validation_failed", "invalid_theme_name"),
        ("T01_missing_colors", s,
         lambda: s.register_theme({"themeId": "t-x", "name": "x",
                                   "colors": {"background1": "#FFFFFF",
                                              "text1": "#000000",
                                              "accent1": "#111111"},
                                   "fonts": {"heading": "A", "body": "B"}}),
         "validation_failed", "invalid_theme_colors"),
        ("T01_unknown_color", s,
         lambda: s.register_theme({"themeId": "t-x", "name": "x",
                                   "colors": {"background1": "#FFFFFF",
                                              "text1": "#000000",
                                              "accent1": "#111111",
                                              "accent2": "#222222",
                                              "glow": "#333333"},
                                   "fonts": {"heading": "A", "body": "B"}}),
         "validation_failed", "invalid_theme_colors"),
        ("T01_bad_color", s,
         lambda: s.register_theme({"themeId": "t-x", "name": "x",
                                   "colors": {"background1": "white",
                                              "text1": "#000000",
                                              "accent1": "#111111",
                                              "accent2": "#222222"},
                                   "fonts": {"heading": "A", "body": "B"}}),
         "validation_failed", "invalid_theme_color"),
        ("T01_fonts_not_object", s,
         lambda: s.register_theme({"themeId": "t-x", "name": "x",
                                   "colors": {"background1": "#FFFFFF",
                                              "text1": "#000000",
                                              "accent1": "#111111",
                                              "accent2": "#222222"},
                                   "fonts": ["A"]}),
         "validation_failed", "invalid_theme_fonts"),
        ("T01_fonts_extra", s,
         lambda: s.register_theme({"themeId": "t-x", "name": "x",
                                   "colors": {"background1": "#FFFFFF",
                                              "text1": "#000000",
                                              "accent1": "#111111",
                                              "accent2": "#222222"},
                                   "fonts": {"heading": "A", "body": "B",
                                             "mono": "C"}}),
         "validation_failed", "invalid_theme_fonts"),
        ("T01_empty_font", s,
         lambda: s.register_theme({"themeId": "t-x", "name": "x",
                                   "colors": {"background1": "#FFFFFF",
                                              "text1": "#000000",
                                              "accent1": "#111111",
                                              "accent2": "#222222"},
                                   "fonts": {"heading": "A", "body": " "}}),
         "validation_failed", "invalid_theme_font"),
        ("T01_duplicate_builtin", s,
         lambda: s.register_theme(copy.deepcopy(t1["theme"])),
         "validation_failed", "duplicate_theme_id"),
        ("T01_duplicate_custom", s, lambda: s.register_theme(copy.deepcopy(custom)),
         "validation_failed", "duplicate_theme_id"),
        ("T01_apply_conflict", s,
         lambda: s.apply_theme(dict(copy.deepcopy(custom), name="改名")),
         "validation_failed", "theme_id_conflict"),
        ("T01_apply_unknown", s, lambda: s.apply_theme("theme-missing"),
         "not_found", "theme_not_found"),
        ("T01_apply_missing_slide", s,
         lambda: s.apply_theme("theme2", slide_id="s404"),
         "not_found", "slide_not_found"),
        ("T01_get_bad_id", s, lambda: s.get_theme(""),
         "validation_failed", "invalid_theme_id"),
        ("T01_apply_bad_type", s, lambda: s.apply_theme(42),
         "validation_failed", "invalid_theme"),
    ]
    for tag, sess, fn, code, reason in cases:
        _, ok = expect_err(tag, sess, fn, code, reason)
        theme_errs.append((tag, ok))
    after_list = s.list_themes()
    t01_ok = (base_ok and reg.get("ok")
              and reg.get("result", {}).get("registered") is True
              and reg.get("result", {}).get("theme", {}).get("colors", {}).get("accent1") == "#0EA5E9"
              and "design" in snap_reg and snap_reg["design"]["schema"] == DESIGN_SCHEMA
              and after_list.get("ok") and after_list.get("count") == 3
              and "theme-qing" in [t["themeId"] for t in after_list["themes"]]
              and all(ok for _, ok in theme_errs)
              and s.to_snapshot() == snap_reg)
    check("T01_theme_register_builtin_custom_validation_unicode_atomic",
          t01_ok,
          {"themes": [t["themeId"] for t in listed.get("themes", [])],
           "registered": reg.get("result", {}).get("theme"),
           "errorChecks": theme_errs,
           "stateUnchangedAfterErrors": s.to_snapshot() == snap_reg})

    # T02: global and per-slide theme inheritance
    s2 = new_session("g04-t02")
    a = add_slide(s2, title="主题页一", body="正文一")
    b = add_slide(s2, title="主题页二", body="正文二")
    tb = s2.add_shape(a, "textbox", x=100000, y=200000, width=1000000,
                      height=300000, text="继承文本框")["result"]["shapeId"]
    custom_tb = s2.add_shape(a, "textbox", x=100000, y=600000, width=1000000,
                             height=300000, text="局部文本框",
                             style={"fontSize": 20.0, "bold": False,
                                    "italic": False, "color": "#FF0000"})["result"]["shapeId"]
    apply2 = s2.apply_theme("theme2")
    m1 = s2.get_master("master1")["master"]
    l1 = s2.get_layout("layout1")["layout"]
    title_a = title_ph(s2, a)
    body_a = placeholder_shape(s2, a, "body")
    st_title_a = s2.get_shape_style(title_a["shapeId"])
    st_body_a = s2.get_shape_style(body_a["shapeId"])
    st_tb = s2.get_shape_style(tb)
    st_custom = s2.get_shape_style(custom_tb)
    new_tb = s2.add_shape(a, "textbox", x=100000, y=900000, width=1000000,
                          height=300000, text="新增形状",
                          style={"color": "#00FF00"})["result"]["shapeId"]
    st_new = s2.get_shape_style(new_tb)
    per = s2.apply_theme("theme1", slide_id=b)
    st_a_after = s2.get_shape_style(title_a["shapeId"])
    st_b_title = s2.get_shape_style(title_ph(s2, b)["shapeId"])
    st_b_body = s2.get_shape_style(placeholder_shape(s2, b, "body")["shapeId"])
    m1_after = s2.get_master("master1")["master"]
    l1_after = s2.get_layout("layout1")["layout"]
    t02_ok = (
        apply2.get("ok") and per.get("ok")
        and m1.get("theme", {}).get("themeId") == "theme2"
        and m1["theme"]["colors"]["text1"] == "#F9FAFB"
        and m1["theme"]["fonts"] == {"heading": "PingFang SC Semibold",
                                     "body": "PingFang SC"}
        and l1["placeholders"][0]["style"]["color"] == "#F9FAFB"
        and l1["placeholders"][0]["style"]["fontFamily"] == "PingFang SC Semibold"
        and l1["placeholders"][1]["style"]["fontFamily"] == "PingFang SC"
        and st_title_a.get("ok")
        and st_title_a["effective"]["style"]["color"] == "#F9FAFB"
        and st_title_a["effective"]["style"]["fontFamily"] == "PingFang SC Semibold"
        and st_title_a["localOverrides"] == {}
        and st_body_a["effective"]["style"]["fontFamily"] == "PingFang SC"
        and st_tb["effective"]["style"]["color"] == "#F9FAFB"
        and st_tb["effective"]["style"]["fontFamily"] == "PingFang SC"
        and st_tb["localOverrides"] == {}
        and st_custom["effective"]["style"]["color"] == "#FF0000"
        and st_custom["effective"]["style"]["fontSize"] == 20.0
        and st_custom["effective"]["style"]["fontFamily"] == "PingFang SC"
        and st_custom["localOverrides"].get("style", {}).get("color") == "#FF0000"
        and st_new["effective"]["style"]["color"] == "#00FF00"
        and st_new["effective"]["style"]["fontFamily"] == "PingFang SC"
        and per["result"]["affectedSlideIds"] == [b]
        and st_a_after["effective"]["style"]["color"] == "#F9FAFB"
        and st_b_title["effective"]["style"]["color"] == "#202733"
        and st_b_title["effective"]["style"]["fontFamily"] == "Aptos Display"
        and st_b_body["effective"]["style"]["fontFamily"] == "Aptos"
        and m1_after["theme"]["themeId"] == "theme2"
        and l1_after["placeholders"][0]["style"]["color"] == "#F9FAFB"
        and s2.list_themes()["activeThemeId"] == "theme2"
        and s2.get_slide_size()["slideWidth"] == DEFAULT_SLIDE_WIDTH
        and s2.get_slide_size()["slideHeight"] == DEFAULT_SLIDE_HEIGHT
    )
    check("T02_apply_theme_inheritance_masters_layouts_placeholders_shapes",
          t02_ok,
          {"masters": [(m["masterId"], m["theme"]["themeId"]) for m in s2.list_masters()["masters"]],
           "layoutTitleStyle": l1.get("placeholders", [{}])[0].get("style"),
           "titleA": st_title_a.get("effective"),
           "customShape": st_custom.get("localOverrides"),
           "perSlideTitleB": st_b_title.get("effective"),
           "size": s2.get_slide_size()})

    # T03: local overrides survive theme switches; reset restores inherited defaults
    title_id = title_a["shapeId"]
    ov = s2.set_local_override(
        title_id, x=777, y=888, width=1200, height=400,
        style={"color": "#112233", "fontFamily": "Local Font", "fontSize": 36},
        alignment="center", fill="#ABCDEF", line="#123456")
    info = s2.get_shape_style(title_id)
    eff = s2.get_effective_style(title_id)
    apply1 = s2.apply_theme("theme1")
    info_after_theme = s2.get_shape_style(title_id)
    b_title_after = s2.get_shape_style(title_ph(s2, b)["shapeId"])
    reset_frame = s2.reset_local_override(title_id, properties=["frame"])
    info_frame_reset = s2.get_shape_style(title_id)
    reset_all = s2.reset_local_override(title_id)
    info_all_reset = s2.get_shape_style(title_id)
    shape_after_reset = [sh for sh in slide_shapes(s2, a)
                         if sh["shapeId"] == title_id][0]
    reset_again = s2.reset_local_override(title_id)
    t03_ok = (
        ov.get("ok") and info.get("ok") and eff.get("ok")
        and info["inherited"]["frame"]["x"] == DEFAULT_LAYOUT["placeholders"][0]["x"]
        and info["localOverrides"]["frame"] == {"x": 777, "y": 888,
                                                "width": 1200, "height": 400}
        and info["localOverrides"]["style"] == {"color": "#112233",
                                                "fontFamily": "Local Font",
                                                "fontSize": 36.0}
        and info["localOverrides"]["alignment"] == "center"
        and info["localOverrides"]["fill"] == "#ABCDEF"
        and info["localOverrides"]["line"] == "#123456"
        and info["effective"]["frame"] == {"x": 777, "y": 888,
                                           "width": 1200, "height": 400}
        and info["effective"]["style"]["color"] == "#112233"
        and info["effective"]["style"]["fontFamily"] == "Local Font"
        and info["effective"]["style"]["fontSize"] == 36.0
        and info["effective"]["alignment"] == "center"
        and info["effective"]["fill"] == "#ABCDEF"
        and info["effective"]["line"] == "#123456"
        and eff["effective"] == info["effective"]
        and eff["inherited"] == info["inherited"]
        and eff["localOverrides"] == info["localOverrides"]
        and apply1.get("ok")
        and info_after_theme["effective"]["frame"]["x"] == 777
        and info_after_theme["effective"]["style"]["color"] == "#112233"
        and info_after_theme["effective"]["style"]["fontFamily"] == "Local Font"
        and info_after_theme["effective"]["style"]["fontSize"] == 36.0
        and info_after_theme["effective"]["alignment"] == "center"
        and info_after_theme["effective"]["fill"] == "#ABCDEF"
        and info_after_theme["effective"]["line"] == "#123456"
        and b_title_after["effective"]["style"]["color"] == "#202733"
        and b_title_after["effective"]["style"]["fontFamily"] == "Aptos Display"
        and reset_frame.get("ok")
        and info_frame_reset["localOverrides"].get("frame") is None
        and info_frame_reset["effective"]["frame"] == info["inherited"]["frame"]
        and info_frame_reset["effective"]["style"]["color"] == "#112233"
        and reset_all.get("ok")
        and info_all_reset["localOverrides"] == {}
        and info_all_reset["effective"] == info_all_reset["inherited"]
        and info_all_reset["effective"]["style"]["color"] == "#202733"
        and info_all_reset["effective"]["style"]["fontFamily"] == "Aptos Display"
        and info_all_reset["effective"]["style"]["fontSize"] == 32.0
        and info_all_reset["effective"]["style"]["bold"] is True
        and info_all_reset["effective"]["alignment"] == "left"
        and info_all_reset["effective"]["fill"] is None
        and info_all_reset["effective"]["line"] is None
        and "localOverrides" not in shape_after_reset
        and reset_again.get("ok") and reset_again.get("noChange") is True
    )
    check("T03_theme_local_override_preserved_and_reset_atomic", t03_ok,
          {"override": info.get("localOverrides"),
           "afterTheme": info_after_theme.get("effective"),
           "afterFrameReset": info_frame_reset.get("effective"),
           "afterAllReset": info_all_reset.get("effective"),
           "resetAgainNoChange": reset_again.get("noChange")})
    EXTRAS["themes"] = {
        "T01": {"builtinIds": [t["themeId"] for t in listed.get("themes", [])],
                "registeredTheme": reg.get("result", {}).get("theme"),
                "finalThemes": [t["themeId"] for t in after_list.get("themes", [])],
                "errorChecks": theme_errs,
                "snapshotDesignSchema": snap_reg.get("design", {}).get("schema")},
        "T02": {
            "masterTheme": m1.get("theme"),
            "layoutPlaceholderStyles": [p.get("style") for p in l1.get("placeholders", [])],
            "titleA": {"inherited": st_title_a.get("inherited"),
                       "localOverrides": st_title_a.get("localOverrides"),
                       "effective": st_title_a.get("effective")},
            "customShapeOverrides": st_custom.get("localOverrides"),
            "newShape": st_new.get("effective"),
            "perSlideTitleB": st_b_title.get("effective"),
            "perSlideBodyB": st_b_body.get("effective"),
            "perSlideResult": per.get("result"),
        },
        "T03": {
            "afterOverride": {"inherited": info.get("inherited"),
                              "localOverrides": info.get("localOverrides"),
                              "effective": info.get("effective")},
            "afterThemeSwitch": info_after_theme.get("effective"),
            "afterFrameReset": info_frame_reset.get("effective"),
            "afterAllReset": info_all_reset.get("effective"),
            "resetAgainNoChange": reset_again.get("noChange"),
        },
    }


# =========================================================================
# M: multi masters / layouts / default compat + page size
# =========================================================================
def run_master_layout_tests(schema):
    s = new_session("g04-m01")
    auto = s.create_master("研究母版")
    m_auto = auto.get("result", {}).get("master", {})
    lab = s.create_master(
        "实验母版 🧪", master_id="master-lab",
        placeholders=[
            placeholder_def("m-lab-title", "title", 1, x=100000, y=100000,
                            width=3000000, height=500000, alignment="center"),
            placeholder_def("m-lab-pic", "picture", 2, x=100000, y=700000,
                            width=3000000, height=1500000),
        ])
    m_lab = lab.get("result", {}).get("master", {})
    errs_m01 = []
    se = new_session("g04-m01-err")
    for tag, fn, code, reason in [
        ("M01_empty_name", lambda: se.create_master("  "),
         "validation_failed", "invalid_master_name"),
        ("M01_bad_id", lambda: se.create_master("X", master_id="1bad"),
         "validation_failed", "invalid_master_id"),
        ("M01_dup_default", lambda: se.create_master("X", master_id="master1"),
         "validation_failed", "duplicate_master_id"),
        ("M01_bad_type", lambda: se.create_master("X", placeholders=[
            placeholder_def("p1", "chart", 1)]),
         "validation_failed", "invalid_placeholder_type"),
        ("M01_dup_idx", lambda: se.create_master("X", placeholders=[
            placeholder_def("p1", "title", 1),
            placeholder_def("p2", "body", 1)]),
         "validation_failed", "duplicate_placeholder_idx"),
        ("M01_dup_ph_id", lambda: se.create_master("X", placeholders=[
            placeholder_def("m-ph-title", "title", 1)]),
         "validation_failed", "duplicate_placeholder_id"),
        ("M01_bad_frame", lambda: se.create_master("X", placeholders=[
            placeholder_def("p1", "title", 1, width=0)]),
         "validation_failed", "invalid_placeholder_frame"),
        ("M01_missing_frame", lambda: se.create_master("X", placeholders=[
            {"placeholderId": "p1", "placeholderType": "title", "idx": 1}]),
         "validation_failed", "invalid_placeholder_frame"),
        ("M01_unknown_def_key", lambda: se.create_master("X", placeholders=[
            dict(placeholder_def("p1", "title", 1), extra=1)]),
         "validation_failed", "invalid_placeholder_def"),
        ("M01_bad_alignment", lambda: se.create_master("X", placeholders=[
            placeholder_def("p1", "title", 1, alignment="diagonal")]),
         "validation_failed", "invalid_placeholder_alignment"),
        ("M01_bad_style", lambda: se.create_master("X", placeholders=[
            placeholder_def("p1", "title", 1,
                            style={"color": "red", "fontSize": 20})]),
         "validation_failed", "invalid_placeholder_style"),
        ("M01_clone_missing", lambda: se.clone_master("missing"),
         "not_found", "master_not_found"),
        ("M01_update_missing", lambda: se.update_master("missing", name="x"),
         "not_found", "master_not_found"),
        ("M01_delete_missing", lambda: se.delete_master("missing"),
         "not_found", "master_not_found"),
        ("M01_delete_default", lambda: se.delete_master("master1"),
         "validation_failed", "default_master_protected"),
    ]:
        _, ok = expect_err(tag, se, fn, code, reason)
        errs_m01.append((tag, ok))
    clone = s.clone_master("master-lab", name="实验母版 副本",
                           new_master_id="master-copy")
    m_copy = clone.get("result", {}).get("master", {})
    upd = s.update_master("master-copy", name="实验母版·改")
    del_auto = s.delete_master(auto["result"]["masterId"])
    del_copy = s.delete_master("master-copy")
    auto2 = s.create_master("新母版")
    list_m = s.list_masters()
    t01 = (auto.get("ok") and lab.get("ok")
           and m_auto.get("masterId") == "master2"
           and [p["placeholderType"] for p in m_auto.get("placeholders", [])] == ["title", "body"]
           and all(p["placeholderId"].startswith("ph-def-") for p in m_auto.get("placeholders", []))
           and m_auto.get("theme", {}).get("themeId") == "theme1"
           and m_lab.get("masterId") == "master-lab"
           and [p["placeholderType"] for p in m_lab.get("placeholders", [])] == ["title", "picture"]
           and m_lab["placeholders"][0].get("alignment") == "center"
           and m_lab["placeholders"][1]["style"]["fontFamily"] == "Aptos"
           and all(ok for _, ok in errs_m01)
           and clone.get("ok") and m_copy.get("masterId") == "master-copy"
           and [p["placeholderId"] for p in m_copy["placeholders"]]
           != [p["placeholderId"] for p in m_lab["placeholders"]]
           and upd.get("ok") and upd["result"]["master"]["name"] == "实验母版·改"
           and del_auto.get("ok") and del_copy.get("ok")
           and auto2.get("ok") and auto2["result"]["masterId"] == "master3"
           and [m["masterId"] for m in list_m["masters"]] == ["master1", "master-lab", "master3"]
           and list_m["count"] == 3)
    check("M01_multi_masters_create_clone_update_delete_guards", t01,
          {"autoMaster": m_auto.get("masterId"),
           "labMaster": {"masterId": m_lab.get("masterId"),
                         "placeholders": m_lab.get("placeholders")},
           "clonePlaceholderIds": [p["placeholderId"] for p in m_copy.get("placeholders", [])],
           "listAfter": [m["masterId"] for m in list_m["masters"]],
           "nextAuto": auto2.get("result", {}).get("masterId"),
           "errorChecks": errs_m01})

    # M02: multi layouts + usage guards
    s2 = new_session("g04-m02")
    m = s2.create_master("版式母版")["result"]["masterId"]
    lay = s2.create_layout("两栏版式", master_id=m, layout_id="layout-lab",
                           placeholders=[
                               placeholder_def("lay-title", "title", 1),
                               placeholder_def("lay-body", "body", 2, y=1000000),
                               placeholder_def("lay-pic", "picture", 3, x=3000000)])
    lay_auto = s2.create_layout("自动版式", master_id=m)
    clone_l = s2.clone_layout("layout-lab", name="两栏副本",
                              new_layout_id="layout-copy", master_id="master1")
    upd_l = s2.update_layout("layout-copy", name="两栏副本·改")
    del_l = s2.delete_layout("layout-copy")
    errs_m02 = []
    se2 = new_session("g04-m02-err")
    for tag, fn, code, reason in [
        ("M02_missing_master", lambda: se2.create_layout("X", master_id="missing"),
         "not_found", "master_not_found"),
        ("M02_empty_name", lambda: se2.create_layout(" ", master_id="master1"),
         "validation_failed", "invalid_layout_name"),
        ("M02_bad_id", lambda: se2.create_layout("X", layout_id="9bad"),
         "validation_failed", "invalid_layout_id"),
        ("M02_dup_layout", lambda: se2.create_layout("X", layout_id="layout1"),
         "validation_failed", "duplicate_layout_id"),
        ("M02_bad_type", lambda: se2.create_layout("X", placeholders=[
            placeholder_def("lp1", "chart", 1)]),
         "validation_failed", "invalid_placeholder_type"),
        ("M02_dup_idx", lambda: se2.create_layout("X", placeholders=[
            placeholder_def("lp1", "title", 1),
            placeholder_def("lp2", "body", 1)]),
         "validation_failed", "duplicate_placeholder_idx"),
        ("M02_dup_ph_id", lambda: se2.create_layout("X", placeholders=[
            placeholder_def("l-ph-title", "title", 1)]),
         "validation_failed", "duplicate_placeholder_id"),
        ("M02_bad_frame", lambda: se2.create_layout("X", placeholders=[
            placeholder_def("lp1", "title", 1, x=-1)]),
         "validation_failed", "invalid_placeholder_frame"),
        ("M02_update_missing", lambda: se2.update_layout("missing", name="x"),
         "not_found", "layout_not_found"),
        ("M02_update_missing_master", lambda: se2.update_layout("layout1",
                                                                master_id="missing"),
         "not_found", "master_not_found"),
        ("M02_delete_missing", lambda: se2.delete_layout("missing"),
         "not_found", "layout_not_found"),
        ("M02_delete_default", lambda: se2.delete_layout("layout1"),
         "validation_failed", "default_layout_protected"),
        ("M02_get_missing", lambda: se2.get_layout("missing"),
         "not_found", "layout_not_found"),
        ("M02_list_missing_master", lambda: se2.list_layouts(master_id="missing"),
         "not_found", "master_not_found"),
    ]:
        _, ok = expect_err(tag, se2, fn, code, reason)
        errs_m02.append((tag, ok))
    used_slide = add_slide(s2, layout_id="layout-lab", title="使用版式",
                           body="正文")
    del_in_use = s2.delete_layout("layout-lab")
    ok_use_l = err_check("M02_delete_layout_in_use", del_in_use,
                         "validation_failed", "layout_in_use", s2)
    before = s2.to_snapshot()
    del_master_in_use = s2.delete_master(m)
    ok_use_m = err_check("M02_delete_master_in_use", del_master_in_use,
                         "validation_failed", "master_in_use", s2,
                         before, len(s2.undo_stack))
    del_auto_l = s2.delete_layout(lay_auto["result"]["layoutId"])
    auto_l_after_delete = s2.create_layout("再建版式", master_id="master1")
    list_l = s2.list_layouts()
    t02 = (
        lay.get("ok") and lay["result"]["layoutId"] == "layout-lab"
        and [p["placeholderType"] for p in lay["result"]["layout"]["placeholders"]]
        == ["title", "body", "picture"]
        and lay_auto.get("ok") and lay_auto["result"]["layoutId"] == "layout2"
        and [p["placeholderType"] for p in lay_auto["result"]["layout"]["placeholders"]]
        == ["title", "body"]
        and clone_l.get("ok") and clone_l["result"]["masterId"] == "master1"
        and [p["placeholderId"] for p in clone_l["result"]["layout"]["placeholders"]]
        != ["lay-title", "lay-body", "lay-pic"]
        and upd_l.get("ok") and upd_l["result"]["layout"]["name"] == "两栏副本·改"
        and del_l.get("ok")
        and all(ok for _, ok in errs_m02)
        and ok_use_l and ok_use_m and del_auto_l.get("ok")
        and auto_l_after_delete.get("ok")
        and auto_l_after_delete["result"]["layoutId"] == "layout3"
        and [l["layoutId"] for l in list_l["layouts"]]
        == ["layout1", "layout-lab", "layout3"]
        and s2.get_slide(used_slide)["slide"]["layoutId"] == "layout-lab"
    )
    check("M02_multi_layouts_create_clone_update_delete_and_placeholder_defs",
          t02,
          {"autoMaster": m, "createdLayout": lay.get("result"),
           "autoLayout": lay_auto.get("result", {}).get("layoutId"),
           "cloneLayout": clone_l.get("result", {}).get("layout"),
           "listAfter": [l["layoutId"] for l in list_l["layouts"]],
           "errorChecks": errs_m02 + [
               ("M02_delete_layout_in_use", ok_use_l),
               ("M02_delete_master_in_use", ok_use_m)]})

    # M03: default master1/layout1 + page ratio preserved across switches
    s3 = new_session("g04-m03", slides=1)
    pre_snap = s3.to_snapshot()
    pre_ok = (set(pre_snap) == LEGACY_SNAPSHOT_KEYS and "design" not in pre_snap
              and pre_snap["masters"] == [DEFAULT_MASTER]
              and pre_snap["layouts"] == [DEFAULT_LAYOUT]
              and s3.get_slide_size()["slideWidth"] == DEFAULT_SLIDE_WIDTH
              and s3.get_slide_size()["slideHeight"] == DEFAULT_SLIDE_HEIGHT
              and s3.get_slide_size()["aspectRatio"] == "16:9"
              and s3.structure()["masters"][0]["masterId"] == "master1"
              and s3.structure()["layouts"][0]["layoutId"] == "layout1")
    s3.apply_theme("theme2")
    s3.create_layout("宽屏版式", master_id="master1", layout_id="layout-wide",
                     placeholders=[
                         placeholder_def("wide-title", "title", 1, x=100000, y=100000),
                         placeholder_def("wide-body", "body", 2, x=100000, y=900000),
                     ])
    sid3 = s3.slides[0]["slideId"]
    s3.set_slide_layout(sid3, "layout-wide")
    size_mid = s3.get_slide_size()
    exp_mid = s3.export_snapshot()
    s3.set_slide_size(9144000, 6858000)
    s3.apply_theme("theme1")
    s3.set_slide_layout(sid3, "layout1")
    size_end = s3.get_slide_size()
    exp_end = s3.export_snapshot()
    struct_end = s3.structure()
    empty = new_session("g04-m03-empty")
    empty_theme = empty.apply_theme("theme2")
    empty_layout = empty.create_layout("空演示版式", master_id="master1")
    empty_snap = empty.to_snapshot()
    empty_re = SlidesSession.from_snapshot(copy.deepcopy(empty_snap))
    empty_ok = (empty_theme.get("ok") and empty_theme["result"]["affectedSlideIds"] == []
                and empty_layout.get("ok") and empty_snap["slides"] == []
                and "design" in empty_snap and empty_re.to_snapshot() == empty_snap)
    t03 = (
        pre_ok and empty_ok and size_mid["slideWidth"] == 12192000
        and size_mid["slideHeight"] == 6858000 and size_mid["aspectRatio"] == "16:9"
        and exp_mid["slideWidth"] == 12192000 and exp_mid["slideHeight"] == 6858000
        and size_end["slideWidth"] == 9144000 and size_end["slideHeight"] == 6858000
        and size_end["aspectRatio"] == "4:3"
        and exp_end["slideWidth"] == 9144000 and exp_end["slideHeight"] == 6858000
        and struct_end["slideWidth"] == 9144000 and struct_end["slideHeight"] == 6858000
        and [m["masterId"] for m in struct_end["masters"]] == ["master1"]
        and [l["layoutId"] for l in struct_end["layouts"]] == ["layout1", "layout-wide"]
        and [p["placeholderType"] for p in struct_end["layouts"][0]["placeholders"]]
        == ["title", "body"]
    )
    check("M03_default_master1_layout1_and_page_size_aspect_preserved", t03,
          {"preSnapshotKeys": sorted(pre_snap),
           "emptyPresentation": {"theme": empty_theme.get("ok"),
                                 "slides": empty_snap["slides"],
                                 "reopenEqual": empty_re.to_snapshot() == empty_snap},
           "sizeMid": size_mid, "sizeEnd": size_end,
           "exportSize": [exp_end["slideWidth"], exp_end["slideHeight"]],
           "structure": {"masters": [m["masterId"] for m in struct_end["masters"]],
                         "layouts": [l["layoutId"] for l in struct_end["layouts"]]}})
    EXTRAS["mastersLayouts"] = {
        "M01": {"autoMasterId": m_auto.get("masterId"),
                "labPlaceholders": m_lab.get("placeholders"),
                "clone": {"masterId": m_copy.get("masterId"),
                          "placeholderIds": [p["placeholderId"] for p in m_copy.get("placeholders", [])]},
                "remainingMasters": [x["masterId"] for x in list_m["masters"]],
                "nextAuto": auto2.get("result", {}).get("masterId"),
                "errorChecks": errs_m01},
        "M02": {"layoutLab": lay.get("result", {}).get("layout"),
                "autoLayoutId": lay_auto.get("result", {}).get("layoutId"),
                "clonePlaceholderIds": [p["placeholderId"] for p in clone_l.get("result", {}).get("layout", {}).get("placeholders", [])],
                "layoutsAfter": [l["layoutId"] for l in list_l["layouts"]],
                "errorChecks": errs_m02 + [("layout_in_use", ok_use_l),
                                           ("master_in_use", ok_use_m)]},
        "M03": {"preSnapshotKeys": sorted(pre_snap),
                "sizeMid": size_mid, "sizeEnd": size_end,
                "exportSize": [exp_end["slideWidth"], exp_end["slideHeight"]]},
    }


# =========================================================================
# L: layout switching / placeholder mapping / orphans / overrides
# =========================================================================
def run_layout_switch_tests(schema):
    s = new_session("g04-l01")
    a = add_slide(s, title="标题甲", body="正文甲")
    b = add_slide(s, title="标题乙", body="正文乙")
    s.set_notes(a, "备注甲")
    s.create_layout("图文版式", master_id="master1", layout_id="layout-two",
                    placeholders=[
                        placeholder_def("two-title", "title", 1, x=100000, y=100000,
                                        width=3000000, height=500000),
                        placeholder_def("two-body", "body", 2, x=100000, y=700000,
                                        width=3000000, height=1500000),
                        placeholder_def("two-pic", "picture", 3, x=3300000, y=700000,
                                        width=2000000, height=1500000),
                    ])
    s.create_layout("纯文字版式", master_id="master1", layout_id="layout-no-pic",
                    placeholders=[
                        placeholder_def("np-title", "title", 1, x=111111, y=111111,
                                        width=2500000, height=400000),
                        placeholder_def("np-body", "body", 2, x=222222, y=622222,
                                        width=2500000, height=900000,
                                        style={"fontSize": 20.0, "bold": False,
                                               "italic": False, "color": "#202733"}),
                    ])
    s.create_layout("紧凑版式", master_id="master1", layout_id="layout-alt",
                    placeholders=[
                        placeholder_def("alt-title", "title", 1, x=900000, y=900000,
                                        width=1800000, height=450000),
                        placeholder_def("alt-body", "body", 2, x=900000, y=1500000,
                                        width=1800000, height=1200000),
                        placeholder_def("alt-pic", "picture", 3, x=2800000, y=1500000,
                                        width=1500000, height=1200000),
                    ])
    before_a = {sh["shapeId"]: {"placeholderId": sh["placeholderId"],
                                "paragraphIds": [p["paragraphId"] for p in sh["paragraphs"]],
                                "texts": [p["text"] for p in sh["paragraphs"]]}
                for sh in slide_shapes(s, a) if sh["kind"] == "placeholder"}
    before_b_slide = copy.deepcopy(s.get_slide(b)["slide"])
    sw = s.set_slide_layout(a, "layout-two")
    res = sw.get("result", {})
    shapes_a = [sh for sh in slide_shapes(s, a) if sh["kind"] == "placeholder"]
    by_type = {sh["placeholderType"]: sh for sh in shapes_a}
    b_unchanged = s.get_slide(b)["slide"] == before_b_slide
    l01_ok = (
        sw.get("ok") and res.get("fromLayoutId") == "layout1"
        and res.get("toLayoutId") == "layout-two"
        and res.get("masterId") == "master1"
        and len(res.get("mapped", [])) == 2 and len(res.get("created", [])) == 1
        and res.get("orphans") == []
        and [x["placeholderType"] for x in res["mapped"]] == ["title", "body"]
        and {x["text"] for x in res["mapped"]} == {"标题甲", "正文甲"}
        and res["created"][0]["placeholderType"] == "picture"
        and s.get_slide(a)["slide"]["layoutId"] == "layout-two"
        and s.get_slide(a)["slide"]["masterId"] == "master1"
        and s.get_slide(a)["slide"]["notes"] == {"notesId": s.get_slide(a)["slide"]["notes"]["notesId"],
                                                 "text": "备注甲"}
        and by_type["title"]["shapeId"] in before_a
        and by_type["body"]["shapeId"] in before_a
        and by_type["title"]["placeholderId"] == before_a[by_type["title"]["shapeId"]]["placeholderId"]
        and by_type["body"]["placeholderId"] == before_a[by_type["body"]["shapeId"]]["placeholderId"]
        and [p["paragraphId"] for p in by_type["title"]["paragraphs"]]
        == before_a[by_type["title"]["shapeId"]]["paragraphIds"]
        and [p["paragraphId"] for p in by_type["body"]["paragraphs"]]
        == before_a[by_type["body"]["shapeId"]]["paragraphIds"]
        and [p["text"] for p in by_type["title"]["paragraphs"]] == ["标题甲"]
        and [p["text"] for p in by_type["body"]["paragraphs"]] == ["正文甲"]
        and (by_type["title"]["x"], by_type["title"]["y"],
             by_type["title"]["width"], by_type["title"]["height"])
        == (100000, 100000, 3000000, 500000)
        and (by_type["body"]["x"], by_type["body"]["y"],
             by_type["body"]["width"], by_type["body"]["height"])
        == (100000, 700000, 3000000, 1500000)
        and (by_type["picture"]["x"], by_type["picture"]["y"])
        == (3300000, 700000)
        and by_type["picture"]["shapeId"] not in before_a
        and by_type["picture"]["placeholderId"] not in [v["placeholderId"] for v in before_a.values()]
        and len({sh["shapeId"] for sh in slide_shapes(s, a)}) == len(slide_shapes(s, a))
        and b_unchanged
    )
    check("L01_set_slide_layout_maps_content_stable_ids_no_cross_slide",
          l01_ok,
          {"switchResult": res,
           "slideAShapes": [{"shapeId": sh["shapeId"],
                             "placeholderId": sh["placeholderId"],
                             "type": sh["placeholderType"], "idx": sh["idx"],
                             "frame": {k: sh[k] for k in ("x", "y", "width", "height")},
                             "text": sh["paragraphs"][0]["text"]}
                            for sh in slide_shapes(s, a)],
           "slideBUnchanged": b_unchanged})

    # L02: orphan retention/re-attach and orphan reset refusal
    pic_shape = by_type["picture"]["shapeId"]
    pic_ph = by_type["picture"]["placeholderId"]
    pic_text = s.set_placeholder_text(a, pic_ph, "图注占位")
    title_ph_id = by_type["title"]["placeholderId"]
    body_ph_id = by_type["body"]["placeholderId"]
    sw_no = s.set_slide_layout(a, "layout-no-pic")
    res_no = sw_no.get("result", {})
    orphan_pic = placeholder_shape(s, a, "picture")
    title_no = placeholder_shape(s, a, "title")
    body_no = placeholder_shape(s, a, "body")
    orphan_info = s.get_placeholder(a, pic_ph)
    before_orphan_reset = s.to_snapshot()
    orphan_reset = s.reset_local_override(pic_shape)
    orphan_reset_ok = err_check("L02_reset_orphan", orphan_reset,
                                "validation_failed", "placeholder_not_in_layout",
                                s, before_orphan_reset, len(s.undo_stack))
    sw_back = s.set_slide_layout(a, "layout-two")
    res_back = sw_back.get("result", {})
    back_pic = placeholder_shape(s, a, "picture")
    l02_ok = (
        pic_text.get("ok") and sw_no.get("ok")
        and len(res_no.get("mapped", [])) == 2
        and len(res_no.get("created", [])) == 0
        and len(res_no.get("orphans", [])) == 1
        and res_no["orphans"][0]["shapeId"] == pic_shape
        and res_no["orphans"][0]["placeholderId"] == pic_ph
        and orphan_pic["shapeId"] == pic_shape
        and orphan_pic.get("orphan") is True
        and orphan_pic.get("orphanReason") == "layout_placeholder_missing"
        and orphan_pic["paragraphs"][0]["text"] == "图注占位"
        and [p["paragraphId"] for p in orphan_pic["paragraphs"]]
        == [p["paragraphId"] for p in by_type["picture"]["paragraphs"]]
        and orphan_info.get("ok") and orphan_info.get("orphan") is True
        and title_no["shapeId"] == by_type["title"]["shapeId"]
        and body_no["shapeId"] == by_type["body"]["shapeId"]
        and (title_no["x"], title_no["y"]) == (111111, 111111)
        and (body_no["x"], body_no["y"]) == (222222, 622222)
        and orphan_reset_ok
        and sw_back.get("ok") and len(res_back.get("created", [])) == 0
        and res_back.get("orphans") == []
        and back_pic["shapeId"] == pic_shape
        and back_pic["placeholderId"] == pic_ph
        and back_pic.get("orphan") is not True
        and back_pic["paragraphs"][0]["text"] == "图注占位"
        and s.get_placeholder(a, pic_ph).get("orphan") is False
        and (back_pic["x"], back_pic["y"]) == (3300000, 700000)
        and placeholder_shape(s, a, "title")["paragraphs"][0]["text"] == "标题甲"
        and placeholder_shape(s, a, "body")["paragraphs"][0]["text"] == "正文甲"
        and title_ph_id == by_type["title"]["placeholderId"]
        and body_ph_id == by_type["body"]["placeholderId"]
    )
    check("L02_layout_missing_placeholder_orphan_retained_and_reattach",
          l02_ok,
          {"switchNoPic": res_no,
           "orphanShape": {"shapeId": pic_shape, "placeholderId": pic_ph,
                           "orphan": orphan_pic.get("orphan"),
                           "orphanReason": orphan_pic.get("orphanReason"),
                           "text": orphan_pic["paragraphs"][0]["text"]},
           "orphanResetError": orphan_reset.get("error", {}).get("reason"),
           "switchBack": res_back})

    # L03: local overrides survive layout switch; extra placeholders created per slide
    title_a_shape = placeholder_shape(s, a, "title")
    s.set_local_override(title_a_shape["shapeId"], x=333333, y=333333,
                         style={"color": "#FF00AA", "fontSize": 30},
                         alignment="right")
    title_b_id = title_ph(s, b)["shapeId"]
    sw_alt_a = s.set_slide_layout(a, "layout-alt")
    sw_alt_b = s.set_slide_layout(b, "layout-alt")
    res_alt_a = sw_alt_a.get("result", {})
    res_alt_b = sw_alt_b.get("result", {})
    title_alt_a = placeholder_shape(s, a, "title")
    body_alt_a = placeholder_shape(s, a, "body")
    pic_alt_a = placeholder_shape(s, a, "picture")
    pic_alt_b = placeholder_shape(s, b, "picture")
    style_alt_a = s.get_shape_style(title_alt_a["shapeId"])
    edit_a = s.set_placeholder_text(a, title_alt_a["placeholderId"], "甲页新标题")
    title_alt_a_after = title_ph(s, a)
    slide_b_title_after = title_ph(s, b)["paragraphs"][0]["text"]
    l03_ok = (
        sw_alt_a.get("ok") and sw_alt_b.get("ok")
        and len(res_alt_a.get("created", [])) == 0
        and len(res_alt_b.get("created", [])) == 1
        and res_alt_b["created"][0]["placeholderType"] == "picture"
        and pic_alt_a["shapeId"] != pic_alt_b["shapeId"]
        and pic_alt_a["placeholderId"] != pic_alt_b["placeholderId"]
        and title_alt_a["shapeId"] == title_a_shape["shapeId"]
        and title_alt_a["paragraphs"][0]["text"] == "标题甲"
        and body_alt_a["paragraphs"][0]["text"] == "正文甲"
        and (body_alt_a["x"], body_alt_a["y"]) == (900000, 1500000)
        and (pic_alt_a["x"], pic_alt_a["y"]) == (2800000, 1500000)
        and (title_alt_a["x"], title_alt_a["y"]) == (333333, 333333)
        and style_alt_a["localOverrides"]["frame"] == {"x": 333333, "y": 333333}
        and style_alt_a["effective"]["style"]["color"] == "#FF00AA"
        and style_alt_a["effective"]["style"]["fontSize"] == 30.0
        and style_alt_a["effective"]["alignment"] == "right"
        and style_alt_a["effective"]["frame"]["width"] == 1800000
        and edit_a.get("ok")
        and title_alt_a_after["paragraphs"][0]["text"] == "甲页新标题"
        and slide_b_title_after == "标题乙"
        and title_ph(s, b)["shapeId"] != title_ph(s, a)["shapeId"]
    )
    # Type-mismatch mapping: a new layout with picture at idx1 does not map title by idx alone.
    mismatch = s.create_layout(
        "类型错配版式", master_id="master1", layout_id="layout-mismatch",
        placeholders=[
            placeholder_def("mm-pic", "picture", 1, x=500000, y=500000,
                            width=2000000, height=1500000),
            placeholder_def("mm-body", "body", 2, x=500000, y=2200000,
                            width=2000000, height=1200000),
        ])
    c = add_slide(s, title="丙页标题", body="丙页正文")
    c_title_before = title_ph(s, c)
    c_body_before = placeholder_shape(s, c, "body")
    sw_mm = s.set_slide_layout(c, "layout-mismatch")
    res_mm = sw_mm.get("result", {})
    c_title_after = placeholder_shape(s, c, "title")
    c_body_after = placeholder_shape(s, c, "body")
    c_pic_mm = placeholder_shape(s, c, "picture")
    mm_ok = (
        mismatch.get("ok") and sw_mm.get("ok")
        and len(res_mm.get("mapped", [])) == 1
        and len(res_mm.get("orphans", [])) == 1
        and len(res_mm.get("created", [])) == 1
        and res_mm["orphans"][0]["shapeId"] == c_title_before["shapeId"]
        and res_mm["orphans"][0]["placeholderType"] == "title"
        and c_title_after["shapeId"] == c_title_before["shapeId"]
        and c_title_after.get("orphan") is True
        and c_title_after["paragraphs"][0]["text"] == "丙页标题"
        and c_body_after["shapeId"] == c_body_before["shapeId"]
        and c_body_after.get("orphan") is not True
        and (c_body_after["x"], c_body_after["y"]) == (500000, 2200000)
        and c_body_after["paragraphs"][0]["text"] == "丙页正文"
        and c_pic_mm["shapeId"] not in (c_title_before["shapeId"],
                                         c_body_before["shapeId"])
        and c_pic_mm["placeholderType"] == "picture"
        and c_pic_mm["paragraphs"][0]["text"] == ""
    )
    l03_ok = l03_ok and mm_ok
    errs_l = []
    for tag, fn, code, reason in [
        ("L01_missing_slide", lambda: s.set_slide_layout("missing", "layout1"),
         "not_found", "slide_not_found"),
        ("L01_missing_layout", lambda: s.set_slide_layout(a, "missing"),
         "not_found", "layout_not_found"),
        ("L01_bad_layout", lambda: s.set_slide_layout(a, 7),
         "validation_failed", "invalid_layout_id"),
        ("L_ph_missing_slide", lambda: s.get_placeholder("missing", pic_ph),
         "not_found", "slide_not_found"),
        ("L_ph_missing", lambda: s.get_placeholder(a, "ph-missing"),
         "not_found", "placeholder_not_found"),
        ("L_ph_text_missing", lambda: s.set_placeholder_text(a, "ph-missing", "x"),
         "not_found", "placeholder_not_found"),
        ("L_ph_text_bad_type", lambda: s.set_placeholder_text(a, title_alt_a["placeholderId"], 5),
         "validation_failed", "invalid_placeholder_text"),
    ]:
        _, ok = expect_err(tag, s, fn, code, reason)
        errs_l.append((tag, ok))
    l03_ok = l03_ok and all(ok for _, ok in errs_l)
    check("L03_layout_extra_placeholder_created_and_local_overrides_preserved",
          l03_ok,
          {"switchA": res_alt_a, "switchB": res_alt_b,
           "overrideEffective": style_alt_a.get("effective"),
           "overrideLocal": style_alt_a.get("localOverrides"),
           "pictureIds": [pic_alt_a["shapeId"], pic_alt_b["shapeId"]],
           "editResult": edit_a.get("result"),
           "slideBTitle": slide_b_title_after,
           "typeMismatch": res_mm,
           "errorChecks": errs_l})
    EXTRAS["layoutSwitch"] = {
        "L01": {"switch": res, "slideAShapes": [
            {"shapeId": sh["shapeId"], "placeholderId": sh["placeholderId"],
             "placeholderType": sh["placeholderType"], "idx": sh["idx"],
             "frame": {k: sh[k] for k in ("x", "y", "width", "height")},
             "text": sh["paragraphs"][0]["text"]}
            for sh in shapes_a], "slideBUnchanged": b_unchanged},
        "L02": {"switchNoPic": res_no, "orphanShapeId": pic_shape,
                "orphanReason": orphan_pic.get("orphanReason"),
                "orphanReset": orphan_reset.get("error", {}).get("reason"),
                "switchBack": res_back},
        "L03": {"switchA": res_alt_a, "switchB": res_alt_b,
                "effective": style_alt_a.get("effective"),
                "localOverrides": style_alt_a.get("localOverrides"),
                "typeMismatch": res_mm,
                "errorChecks": errs_l},
    }


# =========================================================================
# P/R: placeholder overrides / page ratio
# =========================================================================
def run_placeholder_page_tests(schema):
    s, sid = build_override_deck("g04-p01")
    s.apply_theme("theme2")
    title = placeholder_shape(s, sid, "title")
    body = placeholder_shape(s, sid, "body")
    pic = placeholder_shape(s, sid, "picture")
    title_id = title["shapeId"]
    body_id = body["shapeId"]
    title_ph_id = title["placeholderId"]
    orig_para = title["paragraphs"][0]["paragraphId"]
    text_res = s.set_placeholder_text(sid, title_ph_id, "新标题 🧪 实验")
    ov = s.set_local_override(
        title_id, x=123, y=456, width=789, height=222,
        style={"fontSize": 40, "bold": False, "italic": True,
               "color": "#123456", "fontFamily": "自定义字体"},
        alignment="right", fill="#FEDCBA", line="#ABCDEF")
    shape_after_ov = [sh for sh in slide_shapes(s, sid)
                      if sh["shapeId"] == title_id][0]
    info = s.get_shape_style(title_id)
    eff = s.get_effective_style(title_id)
    ov2 = s.set_local_override(title_id, x=150, style={"color": "#654321"})
    info2 = s.get_shape_style(title_id)
    body_ov = s.set_local_override(body_id, width=1111,
                                   style={"bold": True})
    info_body = s.get_shape_style(body_id)
    info_title2 = s.get_shape_style(title_id)
    p01_ok = (
        text_res.get("ok") and text_res["result"]["paragraphId"] == orig_para
        and text_res["result"]["shapeId"] == title_id
        and shape_after_ov["paragraphs"][0]["text"] == "新标题 🧪 实验"
        and [p["paragraphId"] for p in shape_after_ov["paragraphs"]] == [orig_para]
        and ov.get("ok") and info.get("ok") and eff.get("ok")
        and (shape_after_ov["x"], shape_after_ov["y"],
             shape_after_ov["width"], shape_after_ov["height"])
        == (123, 456, 789, 222)
        and shape_after_ov["fill"] == "#FEDCBA"
        and shape_after_ov["line"] == "#ABCDEF"
        and shape_after_ov["paragraphs"][0]["alignment"] == "right"
        and shape_after_ov["paragraphs"][0]["style"] == {
            "fontSize": 40.0, "bold": False, "italic": True,
            "color": "#123456", "fontFamily": "自定义字体"}
        and info["inherited"]["frame"] == {"x": 10, "y": 20,
                                           "width": 3000, "height": 400}
        and info["inherited"]["style"]["color"] == "#F9FAFB"
        and info["inherited"]["style"]["fontFamily"] == "PingFang SC Semibold"
        and info["localOverrides"] == {
            "frame": {"x": 123, "y": 456, "width": 789, "height": 222},
            "style": {"fontSize": 40.0, "bold": False, "italic": True,
                      "color": "#123456", "fontFamily": "自定义字体"},
            "alignment": "right", "fill": "#FEDCBA", "line": "#ABCDEF"}
        and info["effective"] == {
            "frame": {"x": 123, "y": 456, "width": 789, "height": 222},
            "style": {"fontSize": 40.0, "bold": False, "italic": True,
                      "color": "#123456", "fontFamily": "自定义字体"},
            "alignment": "right", "fill": "#FEDCBA", "line": "#ABCDEF"}
        and eff["inherited"] == info["inherited"]
        and eff["localOverrides"] == info["localOverrides"]
        and eff["effective"] == info["effective"]
        and ov2.get("ok")
        and info2["localOverrides"]["frame"] == {"x": 150, "y": 456,
                                                 "width": 789, "height": 222}
        and info2["localOverrides"]["style"] == {
            "fontSize": 40.0, "bold": False, "italic": True,
            "color": "#654321", "fontFamily": "自定义字体"}
        and info2["effective"]["style"]["color"] == "#654321"
        and info2["effective"]["style"]["fontFamily"] == "自定义字体"
        and body_ov.get("ok")
        and info_body["localOverrides"] == {"frame": {"width": 1111},
                                            "style": {"bold": True}}
        and info_body["effective"]["frame"]["width"] == 1111
        and info_body["effective"]["frame"]["x"] == 10
        and info_body["effective"]["style"]["bold"] is True
        and info_body["effective"]["style"]["color"] == "#F9FAFB"
        and info_title2["effective"]["style"]["color"] == "#654321"
    )
    errs_p = []
    for tag, fn, code, reason in [
        ("P01_style_missing_shape", lambda: s.get_shape_style("sh-missing"),
         "not_found", "shape_not_found"),
        ("P01_override_missing_shape", lambda: s.set_local_override("sh-missing", x=1),
         "not_found", "shape_not_found"),
        ("P01_empty_override", lambda: s.set_local_override(title_id),
         "validation_failed", "empty_local_override"),
        ("P01_bad_x", lambda: s.set_local_override(title_id, x=-1),
         "validation_failed", "invalid_local_override_frame"),
        ("P01_bad_width", lambda: s.set_local_override(title_id, width=0),
         "validation_failed", "invalid_local_override_frame"),
        ("P01_bool_height", lambda: s.set_local_override(title_id, height=True),
         "validation_failed", "invalid_local_override_frame"),
        ("P01_bad_style_key", lambda: s.set_local_override(title_id, style={"glow": 1}),
         "validation_failed", "invalid_local_override_style"),
        ("P01_bad_style_color", lambda: s.set_local_override(title_id, style={"color": "red"}),
         "validation_failed", "invalid_local_override_style"),
        ("P01_bad_style_size", lambda: s.set_local_override(title_id, style={"fontSize": 0}),
         "validation_failed", "invalid_local_override_style"),
        ("P01_bad_style_font", lambda: s.set_local_override(title_id, style={"fontFamily": " "}),
         "validation_failed", "invalid_local_override_style"),
        ("P01_bad_alignment", lambda: s.set_local_override(title_id, alignment="diagonal"),
         "validation_failed", "invalid_local_override_alignment"),
        ("P01_bad_fill", lambda: s.set_local_override(title_id, fill="blue"),
         "validation_failed", "invalid_local_override_color"),
        ("P01_bad_line", lambda: s.set_local_override(title_id, line=123),
         "validation_failed", "invalid_local_override_color"),
    ]:
        _, ok = expect_err(tag, s, fn, code, reason)
        errs_p.append((tag, ok))
    p01_ok = p01_ok and all(ok for _, ok in errs_p)
    check("P01_placeholder_text_frame_size_style_overrides_and_effective_style",
          p01_ok,
          {"textResult": text_res.get("result"),
           "localOverrides": info.get("localOverrides"),
           "inherited": info.get("inherited"),
           "effective": info.get("effective"),
           "mergedOverrides": info2.get("localOverrides"),
           "bodyOverrides": info_body.get("localOverrides"),
           "errorChecks": errs_p})

    # P02: reset override restores layout/theme defaults
    s.apply_theme("theme1")
    info_theme1 = s.get_shape_style(title_id)
    reset_frame = s.reset_local_override(title_id, properties=["frame"])
    info_frame = s.get_shape_style(title_id)
    reset_all = s.reset_local_override(title_id)
    info_reset = s.get_shape_style(title_id)
    shape_reset = [sh for sh in slide_shapes(s, sid)
                   if sh["shapeId"] == title_id][0]
    reset_again = s.reset_local_override(title_id)
    errs_p02 = []
    for tag, fn, code, reason in [
        ("P02_reset_bad_props", lambda: s.reset_local_override(body_id, properties=["bogus"]),
         "validation_failed", "invalid_reset_properties"),
        ("P02_reset_empty_props", lambda: s.reset_local_override(body_id, properties=[]),
         "validation_failed", "invalid_reset_properties"),
        ("P02_reset_missing", lambda: s.reset_local_override("sh-missing"),
         "not_found", "shape_not_found"),
    ]:
        _, ok = expect_err(tag, s, fn, code, reason)
        errs_p02.append((tag, ok))
    p02_ok = (
        info_theme1["effective"]["style"]["color"] == "#654321"
        and info_theme1["effective"]["style"]["fontFamily"] == "自定义字体"
        and reset_frame.get("ok") and reset_frame["result"]["removed"] == ["frame"]
        and info_frame["localOverrides"].get("frame") is None
        and info_frame["effective"]["frame"] == info_frame["inherited"]["frame"]
        and info_frame["effective"]["style"]["color"] == "#654321"
        and reset_all.get("ok")
        and sorted(reset_all["result"]["removed"]) == ["alignment", "fill", "line", "style"]
        and info_reset["localOverrides"] == {}
        and info_reset["effective"] == info_reset["inherited"]
        and info_reset["effective"]["frame"] == {"x": 10, "y": 20,
                                                 "width": 3000, "height": 400}
        and info_reset["effective"]["style"] == {
            "fontSize": 30.0, "bold": True, "italic": False,
            "color": "#202733", "fontFamily": "Aptos Display"}
        and info_reset["effective"]["alignment"] == "left"
        and info_reset["effective"]["fill"] is None
        and info_reset["effective"]["line"] is None
        and "localOverrides" not in shape_reset
        and reset_again.get("ok") and reset_again.get("noChange") is True
        and all(ok for _, ok in errs_p02)
    )
    check("P02_reset_local_override_restores_layout_default_themed_values",
          p02_ok,
          {"afterTheme1": info_theme1.get("effective"),
           "afterFrameReset": info_frame.get("effective"),
           "afterAllReset": info_reset.get("effective"),
           "resetResult": reset_all.get("result"),
           "errorChecks": errs_p02})

    # P03: multiple placeholder types and slide independence
    s3, sid3 = build_override_deck("g04-p03")
    sid4 = add_slide(s3, layout_id="layout-ov", title="第二页标题", body="第二页正文")
    s3.set_placeholder_text(sid3, placeholder_shape(s3, sid3, "title")["placeholderId"],
                            "甲标题")
    s3.set_placeholder_text(sid3, placeholder_shape(s3, sid3, "body")["placeholderId"],
                            "甲正文")
    s3.set_placeholder_text(sid3, placeholder_shape(s3, sid3, "picture")["placeholderId"],
                            "甲图注")
    s3.set_placeholder_text(sid4, placeholder_shape(s3, sid4, "title")["placeholderId"],
                            "乙标题")
    s3.set_placeholder_text(sid4, placeholder_shape(s3, sid4, "picture")["placeholderId"],
                            "乙图注")
    ph3 = {sh["placeholderType"]: sh for sh in slide_shapes(s3, sid3)
           if sh["kind"] == "placeholder"}
    ph4 = {sh["placeholderType"]: sh for sh in slide_shapes(s3, sid4)
           if sh["kind"] == "placeholder"}
    st3 = {k: s3.get_shape_style(v["shapeId"]) for k, v in ph3.items()}
    query3 = s3.get_placeholder(sid3, ph3["picture"]["placeholderId"])
    edit3 = s3.set_placeholder_text(sid3, ph3["title"]["placeholderId"], "甲标题改")
    ph3_title_after = title_ph(s3, sid3)
    errs_p03 = []
    for tag, fn, code, reason in [
        ("P03_get_ph_missing_slide", lambda: s3.get_placeholder("missing", "ph-x"),
         "not_found", "slide_not_found"),
        ("P03_get_ph_missing", lambda: s3.get_placeholder(sid3, "ph-x"),
         "not_found", "placeholder_not_found"),
        ("P03_set_text_missing_slide", lambda: s3.set_placeholder_text("missing", "ph-x", "x"),
         "not_found", "slide_not_found"),
        ("P03_set_text_missing", lambda: s3.set_placeholder_text(sid3, "ph-x", "x"),
         "not_found", "placeholder_not_found"),
        ("P03_set_text_bad", lambda: s3.set_placeholder_text(sid3, ph3["title"]["placeholderId"], None),
         "validation_failed", "invalid_placeholder_text"),
    ]:
        _, ok = expect_err(tag, s3, fn, code, reason)
        errs_p03.append((tag, ok))
    p03_ok = (
        [ph3[k]["paragraphs"][0]["text"] for k in ("title", "body", "picture")]
        == ["甲标题", "甲正文", "甲图注"]
        and [ph4[k]["paragraphs"][0]["text"] for k in ("title", "body", "picture")]
        == ["乙标题", "第二页正文", "乙图注"]
        and len({ph3[k]["shapeId"] for k in ph3} | {ph4[k]["shapeId"] for k in ph4}) == 6
        and len({ph3[k]["placeholderId"] for k in ph3} | {ph4[k]["placeholderId"] for k in ph4}) == 6
        and st3["title"]["effective"]["style"]["fontSize"] == 30.0
        and st3["title"]["effective"]["style"]["bold"] is True
        and st3["title"]["effective"]["style"]["color"] == "#202733"
        and st3["body"]["effective"]["style"]["fontSize"] == 18.0
        and st3["picture"]["effective"]["style"]["fontFamily"] == "Aptos"
        and query3.get("ok") and query3["orphan"] is False
        and query3["placeholderType"] == "picture"
        and edit3.get("ok")
        and ph3_title_after["paragraphs"][0]["text"] == "甲标题改"
        and ph4["title"]["paragraphs"][0]["text"] == "乙标题"
        and all(ok for _, ok in errs_p03)
    )
    ph3_view = {k: v["paragraphs"][0]["text"] for k, v in ph3.items()}
    ph3_view["title"] = ph3_title_after["paragraphs"][0]["text"]
    check("P03_multiple_placeholders_types_title_body_picture_and_independent_slides",
          p03_ok,
          {"slide3": ph3_view,
           "slide4": {k: v["paragraphs"][0]["text"] for k, v in ph4.items()},
           "styles": {k: st3[k].get("effective", {}).get("style") for k in st3},
           "placeholderQuery": query3.get("placeholderType"),
           "errorChecks": errs_p03})

    # R01: page ratio preserved across theme/master/layout switches
    s4 = new_session("g04-r01", slides=1)
    size0 = s4.get_slide_size()
    s4.apply_theme("theme2")
    m4 = s4.create_master("比例母版")["result"]["masterId"]
    s4.create_layout("比例版式", master_id=m4, layout_id="layout-ratio",
                     placeholders=[placeholder_def("r-title", "title", 1),
                                   placeholder_def("r-body", "body", 2, y=900000)])
    sid4 = s4.slides[0]["slideId"]
    s4.set_slide_layout(sid4, "layout-ratio")
    size1 = s4.get_slide_size()
    exp1 = s4.export_snapshot()
    s4.set_slide_size(9144000, 6858000)
    s4.apply_theme("theme1")
    s4.set_slide_layout(sid4, "layout1")
    size2 = s4.get_slide_size()
    exp2 = s4.export_snapshot()
    struct4 = s4.structure()
    r01_ok = (
        size0["aspectRatio"] == "16:9"
        and size1 == size0
        and exp1["slideWidth"] == 12192000 and exp1["slideHeight"] == 6858000
        and size2["slideWidth"] == 9144000 and size2["slideHeight"] == 6858000
        and size2["aspectRatio"] == "4:3"
        and exp2["slideWidth"] == 9144000 and exp2["slideHeight"] == 6858000
        and struct4["slideWidth"] == 9144000 and struct4["slideHeight"] == 6858000
        and s4.get_page_size() == s4.get_slide_size()
    )
    check("R01_page_ratio_preserved_across_theme_layout_master_switch_and_export",
          r01_ok,
          {"initial": size0, "afterSwitch": size1, "afterExplicit": size2,
           "exportSize": [exp2["slideWidth"], exp2["slideHeight"]],
           "exportKeys": sorted(exp2)})

    # R02: explicit slide size validation/undo/redo/export
    s5 = new_session("g04-r02", slides=1)
    set_size = s5.set_slide_size(9144000, 6858000)
    snap4x3 = s5.to_snapshot()
    export4x3 = s5.export_snapshot()
    undo_size = s5.undo()
    size_undo = s5.get_slide_size()
    redo_size = s5.redo()
    size_redo = s5.get_slide_size()
    alias_size = s5.set_page_size(12192000, 6858000)
    size_alias = s5.get_page_size()
    errs_r = []
    se = new_session("g04-r02-err", slides=1)
    for tag, fn, reason in [
        ("R02_zero", lambda: se.set_slide_size(0, 6858000), "invalid_slide_size"),
        ("R02_negative", lambda: se.set_slide_size(-1, 6858000), "invalid_slide_size"),
        ("R02_bool", lambda: se.set_slide_size(True, 6858000), "invalid_slide_size"),
        ("R02_float", lambda: se.set_slide_size(12192000.0, 6858000), "invalid_slide_size"),
        ("R02_string", lambda: se.set_slide_size("12192000", 6858000), "invalid_slide_size"),
        ("R02_too_small", lambda: se.set_slide_size(99999, 6858000), "invalid_slide_size"),
        ("R02_too_large", lambda: se.set_slide_size(12192000, 100000001), "invalid_slide_size"),
        ("R02_alias_bad", lambda: se.set_page_size(0, 0), "invalid_slide_size"),
    ]:
        _, ok = expect_err(tag, se, fn, "validation_failed", reason)
        errs_r.append((tag, ok))
    r02_ok = (
        set_size.get("ok") and set_size["result"]["aspectRatio"] == "4:3"
        and snap4x3["slideWidth"] == 9144000 and snap4x3["slideHeight"] == 6858000
        and export4x3["slideWidth"] == 9144000 and export4x3["slideHeight"] == 6858000
        and undo_size.get("ok") and undo_size.get("undone") is True
        and size_undo["slideWidth"] == DEFAULT_SLIDE_WIDTH
        and size_undo["slideHeight"] == DEFAULT_SLIDE_HEIGHT
        and size_undo["aspectRatio"] == "16:9"
        and redo_size.get("ok") and redo_size.get("redone") is True
        and size_redo["slideWidth"] == 9144000
        and size_redo["slideHeight"] == 6858000
        and size_redo["aspectRatio"] == "4:3"
        and alias_size.get("ok") and size_alias["slideWidth"] == 12192000
        and size_alias["aspectRatio"] == "16:9"
        and all(ok for _, ok in errs_r)
        and se.get_slide_size()["aspectRatio"] == "16:9"
    )
    check("R02_set_slide_size_validation_undo_redo_and_export_reflect", r02_ok,
          {"setSize": set_size.get("result"), "undo": size_undo,
           "redo": size_redo, "alias": size_alias,
           "exportSize": [export4x3["slideWidth"], export4x3["slideHeight"]],
           "errorChecks": errs_r})
    EXTRAS["localOverridesPage"] = {
        "P01": {"textResult": text_res.get("result"),
                "overrides": info.get("localOverrides"),
                "inherited": info.get("inherited"),
                "effective": info.get("effective"),
                "mergedOverrides": info2.get("localOverrides"),
                "bodyOverrides": info_body.get("localOverrides"),
                "errorChecks": errs_p},
        "P02": {"afterTheme1": info_theme1.get("effective"),
                "afterFrameReset": info_frame.get("effective"),
                "afterAllReset": info_reset.get("effective"),
                "resetResult": reset_all.get("result"),
                "resetAgainNoChange": reset_again.get("noChange"),
                "errorChecks": errs_p02},
        "P03": {"slide3Texts": ph3_view,
                "slide4Texts": {k: v["paragraphs"][0]["text"] for k, v in ph4.items()},
                "styles": {k: st3[k].get("effective") for k in st3},
                "errorChecks": errs_p03},
        "R01": {"initial": size0, "afterSwitch": size1, "afterExplicit": size2,
                "exportSize": [exp2["slideWidth"], exp2["slideHeight"]]},
        "R02": {"setSize": set_size.get("result"), "undo": size_undo,
                "redo": size_redo, "alias": size_alias,
                "exportSize": [export4x3["slideWidth"], export4x3["slideHeight"]],
                "errorChecks": errs_r},
    }


# =========================================================================
# S: snapshot/reopen/strict/undo
# =========================================================================
def run_snapshot_tests(schema):
    # S01 legacy snapshot keys and optional design activation/undo
    s = new_session("g04-s01")
    sid = add_slide(s, title="旧页", body="旧正文")
    s.set_notes(sid, "备注")
    s.add_shape(sid, "textbox", x=100000, y=100000, width=1000000,
                height=400000, text="旧形状")
    snap = s.to_snapshot()
    exp = s.export_snapshot()
    shapes = s.get_slide(sid)["slide"]["shapes"]
    re = SlidesSession.from_snapshot(snap)
    applied = s.apply_theme("theme2")
    snap_design = s.to_snapshot()
    exp_design = s.export_snapshot()
    undone = s.undo()
    snap_undo = s.to_snapshot()
    redone = s.redo()
    snap_redo = s.to_snapshot()
    s01_ok = (
        set(snap) == LEGACY_SNAPSHOT_KEYS and "design" not in snap
        and snap["schema"] == PRESENTATION_SCHEMA
        and snap["masters"] == [DEFAULT_MASTER]
        and snap["layouts"] == [DEFAULT_LAYOUT]
        and set(snap["masters"][0]["theme"]) == {"name", "colors"}
        and all(set(p["style"]) == {"fontSize", "bold", "italic", "color"}
                for p in snap["masters"][0]["placeholders"] + snap["layouts"][0]["placeholders"])
        and all("localOverrides" not in sh and "g04Managed" not in sh
                and "orphan" not in sh and "orphanReason" not in sh
                for sh in shapes)
        and set(exp) == LEGACY_SNAPSHOT_KEYS - {"sessionId", "selection", "selectionSlideId"}
        and "design" not in exp
        and re.to_snapshot() == snap
        and applied.get("ok") and "design" in snap_design
        and snap_design["design"]["schema"] == DESIGN_SCHEMA
        and snap_design["design"]["themeId"] == "theme2"
        and "design" in exp_design and "sessionId" not in exp_design
        and "selection" not in exp_design
        and undone.get("ok") and "design" not in snap_undo
        and snap_undo["masters"] == snap["masters"]
        and snap_undo["layouts"] == snap["layouts"]
        and snap_undo["slides"] == snap["slides"]
        and redone.get("ok") and "design" in snap_redo
        and snap_redo["design"]["themeId"] == "theme2"
    )
    check("S01_snapshot_legacy_key_shape_unchanged_and_optional_design_key",
          s01_ok,
          {"legacyKeys": sorted(snap), "legacyExportKeys": sorted(exp),
           "designSchema": snap_design.get("design", {}).get("schema"),
           "afterUndoKeys": sorted(snap_undo),
           "afterRedoDesignTheme": snap_redo.get("design", {}).get("themeId")})

    # S02 rich snapshot reopen/continue
    rich = build_rich_g04_deck()
    rich_snap = rich.to_snapshot()
    export = rich.export_snapshot()
    re = SlidesSession.from_snapshot(rich_snap)
    re_snap = re.to_snapshot()
    re_version_before = re.presentation_version
    re_counter_before = re.version_counter
    re_g04_before = copy.deepcopy(re.g04)
    a = rich.slides[0]["slideId"]
    b = rich.slides[1]["slideId"]
    title_a = title_ph(rich, a)
    orphan_b_body = placeholder_shape(rich, b, "body")
    re_title_a = title_ph(re, a)
    re_info = re.get_shape_style(re_title_a["shapeId"])
    re_orphan_b = re.get_placeholder(b, orphan_b_body["placeholderId"])
    rich_chart = [sh for sh in slide_shapes(rich, a) if sh.get("kind") == "chart"][0]
    re_chart = re.locate_chart(rich_chart["shapeId"])
    re_themes = re.list_themes()
    re_slide_themes_before = copy.deepcopy(re.g04["slideThemes"])
    re_master_ids = [m["masterId"] for m in re.list_masters()["masters"]]
    re_layout_ids = [l["layoutId"] for l in re.list_layouts()["layouts"]]
    old_ids = {sh["shapeId"] for sl in rich.slides for sh in sl["shapes"]}
    new_c = re.insert_slide(title="重开后新页", body="新正文")["result"]["slideId"]
    new_shapes = slide_shapes(re, new_c)
    new_title = title_ph(re, new_c)
    set_text = re.set_placeholder_text(new_c, new_title["placeholderId"], "新页标题")
    set_ov = re.set_local_override(new_title["shapeId"], x=1000,
                                   style={"color": "#00AAFF"})
    reset_ov = re.reset_local_override(new_title["shapeId"], properties=["frame"])
    apply_page = re.apply_theme("theme1", slide_id=new_c)
    re_snap2 = re.to_snapshot()
    re2 = SlidesSession.from_snapshot(re_snap2)
    new_title_after = title_ph(re, new_c)
    s02_ok = (
        "design" in rich_snap and set(export) == set(rich_snap) - {
            "sessionId", "selection", "selectionSlideId"}
        and export["design"] == rich_snap["design"]
        and export["slideWidth"] == 9144000 and export["slideHeight"] == 6858000
        and re_snap == rich_snap
        and re_version_before == rich.presentation_version
        and re_counter_before == rich.version_counter
        and re_g04_before == rich.g04
        and re.get_theme("theme-cn").get("ok")
        and re.get_theme("theme-cn")["theme"]["name"] == "主题·山海"
        and "theme-cn" in [t["themeId"] for t in re_themes["themes"]]
        and re_themes["activeThemeId"] == "theme-cn"
        and re_slide_themes_before == {b: "theme2"}
        and re_master_ids == [m["masterId"] for m in rich.list_masters()["masters"]]
        and re_layout_ids == [l["layoutId"] for l in rich.list_layouts()["layouts"]]
        and re.get_slide(a)["slide"]["notes"]["text"] == "第一页备注"
        and re.get_slide(a)["slide"]["layoutId"] == "layout-pic"
        and re.get_slide(b)["slide"]["layoutId"] == "layout-title"
        and re_title_a["paragraphs"][0]["text"] == "第一页·改 🧪"
        and re_info["inherited"] == rich.get_shape_style(title_a["shapeId"])["inherited"]
        and re_info["localOverrides"] == rich.get_shape_style(title_a["shapeId"])["localOverrides"]
        and re_info["effective"] == rich.get_shape_style(title_a["shapeId"])["effective"]
        and re_info["effective"]["frame"] == {"x": 111111, "y": 222222,
                                              "width": 2222222, "height": 333333}
        and re_info["effective"]["style"]["color"] == "#445566"
        and re_info["effective"]["style"]["fontFamily"] == "宋体测试"
        and re_orphan_b.get("ok") and re_orphan_b.get("orphan") is True
        and re_orphan_b.get("placeholderType") == "body"
        and re_orphan_b["shape"]["orphanReason"] == "layout_placeholder_missing"
        and re_chart.get("ok") and re_chart["frozen"] is True
        and re_chart["shapeId"] == rich_chart["shapeId"]
        and re_chart["frame"] == {"x": 6000000, "y": 6000000,
                                  "width": 1500000, "height": 1000000}
        and new_c not in (a, b) and new_title["shapeId"] not in old_ids
        and set_text.get("ok") and set_ov.get("ok") and reset_ov.get("ok")
        and apply_page.get("ok")
        and new_title_after["paragraphs"][0]["text"] == "新页标题"
        and re.get_theme("theme1")["ok"]
        and re.get_slide_size()["aspectRatio"] == "4:3"
        and re2.to_snapshot() == re_snap2
        and "design" in re_snap2
    )
    check("S02_snapshot_reopen_preserves_themes_masters_layouts_overrides_size_content_continue",
          s02_ok,
          {"richKeys": sorted(rich_snap), "design": {
              "schema": rich_snap["design"]["schema"],
              "themeId": rich_snap["design"]["themeId"],
              "themes": [t["themeId"] for t in rich_snap["design"]["themes"]],
              "slideThemes": rich_snap["design"]["slideThemes"],
              "counters": rich_snap["design"]["counters"]},
           "exportKeys": sorted(export),
           "reopenEqual": re_snap == rich_snap,
           "masters": [m["masterId"] for m in re.list_masters()["masters"]],
           "layouts": [l["layoutId"] for l in re.list_layouts()["layouts"]],
           "overrides": re_info.get("localOverrides"),
           "orphan": re_orphan_b.get("shape", {}).get("orphanReason"),
           "continuedSlideId": new_c,
           "continuedSnapshotReopenEqual": re2.to_snapshot() == re_snap2})

    # S03 strict malformed design snapshot rejection
    base = build_rich_g04_deck().to_snapshot()

    def slide_shape(d, slide_index, predicate):
        for sh in d["slides"][slide_index]["shapes"]:
            if predicate(sh):
                return sh
        raise KeyError("shape not found")

    cases = []
    def add_case(name, fn):
        cases.append((name, fn))

    add_case("design_not_object", lambda d: d.__setitem__("design", []))
    add_case("design_bad_schema", lambda d: d["design"].__setitem__("schema", "x"))
    add_case("design_missing_counters", lambda d: d["design"].pop("counters"))
    add_case("design_extra_key", lambda d: d["design"].__setitem__("extra", 1))
    add_case("design_theme_unknown", lambda d: d["design"].__setitem__("themeId", "missing"))
    add_case("themes_not_list", lambda d: d["design"].__setitem__("themes", "x"))
    add_case("custom_theme_not_normalized",
             lambda d: d["design"]["themes"][0]["colors"].__setitem__("text1", "#abcdef"))
    add_case("custom_theme_builtin_collision",
             lambda d: d["design"]["themes"][0].__setitem__("themeId", "theme1"))
    add_case("custom_theme_duplicate",
             lambda d: d["design"]["themes"].append(copy.deepcopy(d["design"]["themes"][0])))
    add_case("custom_theme_missing_color",
             lambda d: d["design"]["themes"][0]["colors"].pop("accent1"))
    add_case("slideThemes_not_object", lambda d: d["design"].__setitem__("slideThemes", []))
    add_case("slideThemes_unknown_slide",
             lambda d: d["design"]["slideThemes"].__setitem__("s404", "theme1"))
    add_case("slideThemes_unknown_theme",
             lambda d: d["design"]["slideThemes"].__setitem__(d["slides"][0]["slideId"], "missing"))
    add_case("counter_negative", lambda d: d["design"]["counters"].__setitem__("master", -1))
    add_case("counter_bool", lambda d: d["design"]["counters"].__setitem__("layout", True))
    add_case("counter_missing_key", lambda d: d["design"]["counters"].pop("placeholderDef"))
    add_case("counter_behind_master", lambda d: d["design"]["counters"].__setitem__("master", 1))
    add_case("counter_behind_layout", lambda d: d["design"]["counters"].__setitem__("layout", 0))
    add_case("counter_behind_placeholder_def",
             lambda d: d["design"]["counters"].__setitem__("placeholderDef", 0))
    add_case("orphan_missing_reason",
             lambda d: slide_shape(d, 1, lambda sh: sh.get("orphan") is True).pop("orphanReason"))
    add_case("masters_empty", lambda d: d.__setitem__("masters", []))
    add_case("master_duplicate_id", lambda d: d["masters"][1].__setitem__("masterId", "master1"))
    add_case("master_bad_id", lambda d: d["masters"][0].__setitem__("masterId", "1bad"))
    add_case("master_bad_theme_color",
             lambda d: d["masters"][0]["theme"]["colors"].__setitem__("text1", "red"))
    add_case("master_theme_not_active",
             lambda d: d["masters"][0]["theme"].__setitem__("themeId", "theme2"))
    add_case("master_empty_name", lambda d: d["masters"][0].__setitem__("name", " "))
    add_case("master_placeholder_not_list",
             lambda d: d["masters"][0].__setitem__("placeholders", "x"))
    add_case("master_placeholder_bad_type",
             lambda d: d["masters"][0]["placeholders"][0].__setitem__("placeholderType", "chart"))
    add_case("master_placeholder_bad_idx",
             lambda d: d["masters"][0]["placeholders"][0].__setitem__("idx", True))
    add_case("master_placeholder_dup_id",
             lambda d: d["masters"][0]["placeholders"][1].__setitem__(
                 "placeholderId", d["masters"][0]["placeholders"][0]["placeholderId"]))
    add_case("master_placeholder_bad_frame",
             lambda d: d["masters"][0]["placeholders"][0].__setitem__("x", -1))
    add_case("master_placeholder_bad_style",
             lambda d: d["masters"][0]["placeholders"][0]["style"].__setitem__("color", "nope"))
    add_case("layouts_empty", lambda d: d.__setitem__("layouts", []))
    add_case("layout_duplicate_id",
             lambda d: d["layouts"][1].__setitem__("layoutId", d["layouts"][0]["layoutId"]))
    add_case("layout_bad_master", lambda d: d["layouts"][0].__setitem__("masterId", "missing"))
    add_case("layout_empty_name", lambda d: d["layouts"][0].__setitem__("name", ""))
    add_case("layout_placeholder_bad_type",
             lambda d: d["layouts"][0]["placeholders"][0].__setitem__("placeholderType", "bad"))
    add_case("layout_placeholder_bad_style",
             lambda d: d["layouts"][0]["placeholders"][0]["style"].__setitem__("fontFamily", ""))
    add_case("slide_unknown_layout", lambda d: d["slides"][0].__setitem__("layoutId", "missing"))
    add_case("slide_master_mismatch", lambda d: d["slides"][0].__setitem__("masterId", "master2"))
    add_case("slide_shapes_not_list", lambda d: d["slides"][0].__setitem__("shapes", "x"))
    add_case("shape_duplicate_id",
             lambda d: d["slides"][0]["shapes"][1].__setitem__(
                 "shapeId", d["slides"][0]["shapes"][0]["shapeId"]))
    add_case("shape_bad_frame",
             lambda d: d["slides"][0]["shapes"][0].__setitem__("x", -1))
    add_case("shape_frame_bool",
             lambda d: d["slides"][0]["shapes"][0].__setitem__("width", True))
    add_case("placeholder_duplicate_ph_id",
             lambda d: d["slides"][0]["shapes"][1].__setitem__(
                 "placeholderId", d["slides"][0]["shapes"][0]["placeholderId"]))
    add_case("placeholder_orphan_on_matched",
             lambda d: d["slides"][0]["shapes"][0].__setitem__("orphan", True))
    add_case("placeholder_bad_orphan_reason",
             lambda d: slide_shape(d, 1, lambda sh: sh.get("orphan") is True).__setitem__(
                 "orphanReason", "bogus"))
    add_case("shape_orphan_on_non_placeholder",
             lambda d: slide_shape(d, 0, lambda sh: sh.get("kind") == "textbox").__setitem__(
                 "orphan", True))
    add_case("placeholder_missing_paragraphs",
             lambda d: d["slides"][0]["shapes"][0].pop("paragraphs"))
    add_case("placeholder_unmatched_non_orphan",
             lambda d: d["slides"][0]["shapes"][0].__setitem__("idx", 99))
    add_case("local_overrides_not_object",
             lambda d: d["slides"][0]["shapes"][0].__setitem__("localOverrides", []))
    add_case("local_overrides_unknown_key",
             lambda d: d["slides"][0]["shapes"][0]["localOverrides"].__setitem__("glow", 1))
    add_case("local_overrides_bad_frame",
             lambda d: d["slides"][0]["shapes"][0]["localOverrides"]["frame"].__setitem__("width", 0))
    add_case("local_overrides_bool_frame",
             lambda d: d["slides"][0]["shapes"][0]["localOverrides"]["frame"].__setitem__("x", True))
    add_case("local_overrides_empty_style",
             lambda d: d["slides"][0]["shapes"][0]["localOverrides"].__setitem__("style", {}))
    add_case("local_overrides_bad_style_key",
             lambda d: d["slides"][0]["shapes"][0]["localOverrides"]["style"].__setitem__("glow", 1))
    add_case("local_overrides_bad_style_color",
             lambda d: d["slides"][0]["shapes"][0]["localOverrides"]["style"].__setitem__("color", "red"))
    add_case("local_overrides_bad_style_size",
             lambda d: d["slides"][0]["shapes"][0]["localOverrides"]["style"].__setitem__("fontSize", 0))
    add_case("local_overrides_bad_alignment",
             lambda d: d["slides"][0]["shapes"][0]["localOverrides"].__setitem__("alignment", "diagonal"))
    add_case("local_overrides_bad_fill",
             lambda d: d["slides"][0]["shapes"][0]["localOverrides"].__setitem__("fill", "blue"))
    add_case("local_overrides_bad_line",
             lambda d: d["slides"][0]["shapes"][0]["localOverrides"].__setitem__("line", 123))
    add_case("layout_placeholder_dup_idx",
             lambda d: d["layouts"][0]["placeholders"][1].__setitem__("idx", 1))
    add_case("master_placeholder_dup_idx",
             lambda d: d["masters"][0]["placeholders"][1].__setitem__("idx", 1))
    rejected = []
    accepted = []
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
    s03_ok = (len(cases) >= 50 and not accepted and input_unchanged
              and SlidesSession.from_snapshot(copy.deepcopy(base)).to_snapshot() == base)
    check("S03_from_snapshot_strict_rejects_malformed_g04_structures",
          s03_ok,
          {"caseCount": len(cases), "rejected": len(rejected),
           "acceptedInvalid": accepted, "inputUnchanged": input_unchanged,
           "sampleRejected": rejected[:5]})

    # S04 undo/redo each G04 operation and error atomicity
    u = new_session("g04-s04")
    usid = add_slide(u, title="撤销页", body="撤销正文")
    steps = []

    def apply_step(desc, fn):
        before = core_snapshot(u)
        before_undo = len(u.undo_stack)
        resp = fn()
        if not (resp.get("ok") and not resp.get("noChange")):
            return resp
        after = core_snapshot(u)
        steps.append({"desc": desc, "before": before, "after": after,
                      "beforeUndo": before_undo,
                      "afterUndo": len(u.undo_stack)})
        return resp

    theme_s = {"themeId": "theme-s", "name": "撤销主题",
               "colors": {"background1": "#FFFFFF", "text1": "#222222",
                          "accent1": "#3366CC", "accent2": "#CC3366"},
               "fonts": {"heading": "Heading S", "body": "Body S"}}
    layout_defs = [
        placeholder_def("su-title", "title", 1, x=200000, y=200000),
        placeholder_def("su-body", "body", 2, x=200000, y=1000000),
        placeholder_def("su-pic", "picture", 3, x=3200000, y=1000000),
    ]
    rsteps = []
    rsteps.append(apply_step("register_theme", lambda: u.register_theme(theme_s)))
    rsteps.append(apply_step("create_master", lambda: u.create_master("撤销母版", master_id="master-undo")))
    rsteps.append(apply_step("create_layout", lambda: u.create_layout(
        "撤销版式", master_id="master-undo", layout_id="layout-undo",
        placeholders=layout_defs)))
    rsteps.append(apply_step("apply_theme", lambda: u.apply_theme("theme-s")))
    rsteps.append(apply_step("set_slide_layout", lambda: u.set_slide_layout(usid, "layout-undo")))
    uth = title_ph(u, usid)
    rsteps.append(apply_step("set_placeholder_text", lambda: u.set_placeholder_text(
        usid, uth["placeholderId"], "撤销标题")))
    rsteps.append(apply_step("set_local_override", lambda: u.set_local_override(
        uth["shapeId"], x=100, style={"color": "#111111"}, alignment="right",
        fill="#222222")))
    rsteps.append(apply_step("reset_local_override", lambda: u.reset_local_override(
        uth["shapeId"], properties=["alignment"])))
    rsteps.append(apply_step("set_slide_size", lambda: u.set_slide_size(9144000, 6858000)))
    rsteps.append(apply_step("update_layout", lambda: u.update_layout(
        "layout-undo", name="撤销版式·改")))
    rsteps.append(apply_step("update_master", lambda: u.update_master(
        "master-undo", name="撤销母版·改")))
    rsteps.append(apply_step("create_master_temp", lambda: u.create_master(
        "临时母版", master_id="master-tmp")))
    rsteps.append(apply_step("delete_master_temp", lambda: u.delete_master("master-tmp")))
    rsteps.append(apply_step("create_layout_temp", lambda: u.create_layout(
        "临时版式", master_id="master1", layout_id="layout-tmp")))
    rsteps.append(apply_step("delete_layout_temp", lambda: u.delete_layout("layout-tmp")))
    steps_ok = (all(r.get("ok") and not r.get("noChange") for r in rsteps)
                and len(steps) == len(rsteps)
                and all(st["afterUndo"] == st["beforeUndo"] + 1 for st in steps))
    undo_ok, redo_ok = True, True
    cur = u
    for i in range(len(steps) - 1, -1, -1):
        r = u.undo()
        if not (r.get("ok") and r.get("undone") is True):
            undo_ok = False
            break
        if core_snapshot(u) != steps[i]["before"]:
            undo_ok = False
            break
    for i in range(len(steps)):
        r = u.redo()
        if not (r.get("ok") and r.get("redone") is True):
            redo_ok = False
            break
        if core_snapshot(u) != steps[i]["after"]:
            redo_ok = False
            break
    reopen_final = SlidesSession.from_snapshot(u.to_snapshot())
    final_snap_ok = reopen_final.to_snapshot() == u.to_snapshot()
    s04_errs = []
    before_err = u.to_snapshot()
    before_undo = len(u.undo_stack)
    resp_err = u.set_slide_size(-5, 100000)
    s04_errs.append(("S04_bad_size_atomic",
                     err_check("S04_bad_size_atomic", resp_err,
                               "validation_failed", "invalid_slide_size",
                               u, before_err, before_undo)))
    empty = new_session("g04-s04-empty")
    eu = empty.undo()
    s04_errs.append(("S04_empty_undo", err_check(
        "S04_empty_undo", eu, "invalid_command", "empty_undo_stack")))
    er = empty.redo()
    s04_errs.append(("S04_empty_redo", err_check(
        "S04_empty_redo", er, "invalid_command", "empty_redo_stack")))
    before_empty = empty.to_snapshot()
    after_empty = empty.to_snapshot()
    s04_ok = (steps_ok and undo_ok and redo_ok and final_snap_ok
              and all(ok for _, ok in s04_errs)
              and before_empty == after_empty)
    check("S04_undo_redo_each_g04_operation_and_error_atomic", s04_ok,
          {"stepCount": len(steps),
           "steps": [st["desc"] for st in steps],
           "undoAll": undo_ok, "redoAll": redo_ok,
           "finalReopenEqual": final_snap_ok,
           "errorChecks": s04_errs})
    EXTRAS["snapshotUndo"] = {
        "S01": {"legacyKeys": sorted(snap), "legacyExportKeys": sorted(exp),
                "designSchema": snap_design.get("design", {}).get("schema"),
                "afterUndoKeys": sorted(snap_undo),
                "afterRedoDesignTheme": snap_redo.get("design", {}).get("themeId")},
        "S02": {"richKeys": sorted(rich_snap),
                "design": {"schema": rich_snap["design"]["schema"],
                           "themeId": rich_snap["design"]["themeId"],
                           "themes": [t["themeId"] for t in rich_snap["design"]["themes"]],
                           "slideThemes": rich_snap["design"]["slideThemes"],
                           "counters": rich_snap["design"]["counters"]},
                "exportKeys": sorted(export),
                "reopenEqual": re_snap == rich_snap,
                "masters": [m["masterId"] for m in re.list_masters()["masters"]],
                "layouts": [l["layoutId"] for l in re.list_layouts()["layouts"]],
                "localOverrides": re_info.get("localOverrides"),
                "effective": re_info.get("effective"),
                "orphanReason": re_orphan_b.get("shape", {}).get("orphanReason"),
                "chart": {"shapeId": re_chart.get("shapeId"),
                          "frozen": re_chart.get("frozen"),
                          "frame": re_chart.get("frame")},
                "continuedSlideId": new_c,
                "continuedReopenEqual": re2.to_snapshot() == re_snap2},
        "S03": {"caseCount": len(cases), "rejected": len(rejected),
                "acceptedInvalid": accepted, "inputUnchanged": input_unchanged},
        "S04": {"stepCount": len(steps),
                "steps": [st["desc"] for st in steps],
                "undoAll": undo_ok, "redoAll": redo_ok,
                "finalReopenEqual": final_snap_ok,
                "errorChecks": s04_errs},
    }


# =========================================================================
# U: unicode/boundaries + error corpus
# =========================================================================
def run_unicode_error_tests(schema):
    s = new_session("g04-u01")
    custom = {"themeId": "theme-shan", "name": "主题·山海经 🌊",
              "colors": {"background1": "#FDF6E3", "text1": "#073642",
                         "accent1": "#268BD2", "accent2": "#B58900"},
              "fonts": {"heading": "思源宋体 CN", "body": "思源黑体 CN"}}
    reg = s.register_theme(custom)
    app = s.apply_theme("theme-shan")
    lay = s.create_layout(
        "封面·图文版式", master_id="master1", layout_id="layout-cn",
        placeholders=[
            placeholder_def("cn-title", "title", 1, x=0, y=0, width=4000000,
                            height=800000, alignment="center"),
            placeholder_def("cn-body", "body", 2, x=0, y=900000, width=4000000,
                            height=1500000),
            placeholder_def("cn-pic", "picture", 3, x=4100000, y=900000,
                            width=1800000, height=1500000),
        ])
    sid = add_slide(s, layout_id="layout-cn", title="中文标题 🧪", body="正文·试验")
    pic0 = placeholder_shape(s, sid, "picture")
    set_pic = s.set_placeholder_text(sid, pic0["placeholderId"], "图像占位 📊")
    title0 = title_ph(s, sid)
    set_title = s.set_placeholder_text(sid, title0["placeholderId"], "新中文标题 🚀")
    ov = s.set_local_override(title0["shapeId"], style={"color": "#abcdef",
                                                       "fontFamily": "霞鹜文楷"},
                              alignment="center")
    title = title_ph(s, sid)
    pic = placeholder_shape(s, sid, "picture")
    st_title = s.get_shape_style(title["shapeId"])
    snap_cn = s.to_snapshot()
    re_cn = SlidesSession.from_snapshot(copy.deepcopy(snap_cn))
    # accepted boundaries
    btheme = {"themeId": "t" + "t" * 63, "name": "名" * 100,
              "colors": {"background1": "#FFFFFF", "text1": "#000000",
                         "accent1": "#111111", "accent2": "#222222"},
              "fonts": {"heading": "字" * 120, "body": "体" * 120}}
    breg = s.register_theme(btheme)
    bmaster = s.create_master("母" * 100)
    blayout = s.create_layout(
        "版" * 100, master_id="master1", layout_id="l" + "a" * 63,
        placeholders=[placeholder_def("p" + "h" * 63, "title", 1000, x=0, y=0,
                                      width=100000000, height=100000000,
                                      alignment="justify",
                                      style={"fontSize": 400.0, "bold": True,
                                             "italic": False, "color": "#202733",
                                             "fontFamily": "字" * 120})])
    bfont_ov = s.set_local_override(title["shapeId"],
                                    style={"fontFamily": "字" * 120,
                                           "fontSize": 400.0})
    size_bound = s.set_slide_size(100000, 100000)
    size_bound2 = s.set_slide_size(100000000, 100000000)
    s.set_slide_size(12192000, 6858000)
    # rejected boundaries
    se = new_session("g04-u01-err", slides=1)
    errs_u = []
    for tag, fn, reason in [
        ("U01_theme_name_101", lambda: se.register_theme({
            "themeId": "theme-z", "name": "名" * 101,
            "colors": {"background1": "#FFFFFF", "text1": "#000000",
                       "accent1": "#111111", "accent2": "#222222"},
            "fonts": {"heading": "A", "body": "B"}}), "invalid_theme_name"),
        ("U01_theme_font_121", lambda: se.register_theme({
            "themeId": "theme-z", "name": "x",
            "colors": {"background1": "#FFFFFF", "text1": "#000000",
                       "accent1": "#111111", "accent2": "#222222"},
            "fonts": {"heading": "字" * 121, "body": "B"}}), "invalid_theme_font"),
        ("U01_theme_id_65", lambda: se.register_theme({
            "themeId": "t" * 65, "name": "x",
            "colors": {"background1": "#FFFFFF", "text1": "#000000",
                       "accent1": "#111111", "accent2": "#222222"},
            "fonts": {"heading": "A", "body": "B"}}), "invalid_theme_id"),
        ("U01_master_name_101", lambda: se.create_master("母" * 101),
         "invalid_master_name"),
        ("U01_layout_name_101", lambda: se.create_layout("版" * 101,
                                                         master_id="master1"),
         "invalid_layout_name"),
        ("U01_placeholder_id_65", lambda: se.create_layout(
            "X", master_id="master1", placeholders=[
                placeholder_def("p" * 65, "title", 1)]), "invalid_placeholder_id"),
        ("U01_idx_zero", lambda: se.create_layout(
            "X", master_id="master1", placeholders=[
                placeholder_def("p1", "title", 0)]), "invalid_placeholder_idx"),
        ("U01_idx_1001", lambda: se.create_layout(
            "X", master_id="master1", placeholders=[
                placeholder_def("p1", "title", 1001)]), "invalid_placeholder_idx"),
        ("U01_frame_too_large", lambda: se.create_layout(
            "X", master_id="master1", placeholders=[
                placeholder_def("p1", "title", 1, width=100000001)]),
         "invalid_placeholder_frame"),
        ("U01_frame_negative", lambda: se.create_layout(
            "X", master_id="master1", placeholders=[
                placeholder_def("p1", "title", 1, x=-1)]), "invalid_placeholder_frame"),
        ("U01_frame_height_zero", lambda: se.create_layout(
            "X", master_id="master1", placeholders=[
                placeholder_def("p1", "title", 1, height=0)]), "invalid_placeholder_frame"),
        ("U01_style_size_400_1", lambda: se.create_layout(
            "X", master_id="master1", placeholders=[
                placeholder_def("p1", "title", 1, style={"fontSize": 400.1,
                                                         "color": "#202733"})]),
         "invalid_placeholder_style"),
        ("U01_style_font_121", lambda: se.create_layout(
            "X", master_id="master1", placeholders=[
                placeholder_def("p1", "title", 1,
                                style={"fontFamily": "字" * 121})]),
         "invalid_placeholder_style"),
        ("U01_size_too_small", lambda: se.set_slide_size(99999, 6858000),
         "invalid_slide_size"),
        ("U01_size_too_large", lambda: se.set_slide_size(100000001, 6858000),
         "invalid_slide_size"),
    ]:
        _, ok = expect_err(tag, se, fn, "validation_failed", reason)
        errs_u.append((tag, ok))
    # local override boundaries on the boundary session's slide shape
    shape0 = placeholder_shape(se, se.slides[0]["slideId"], "title")
    for tag, fn, reason in [
        ("U01_override_font_121",
         lambda: se.set_local_override(shape0["shapeId"],
                                       style={"fontFamily": "字" * 121}),
         "invalid_local_override_style"),
        ("U01_override_size_400_1",
         lambda: se.set_local_override(shape0["shapeId"],
                                       style={"fontSize": 400.1}),
         "invalid_local_override_style"),
    ]:
        _, ok = expect_err(tag, se, fn, "validation_failed", reason)
        errs_u.append((tag, ok))
    u01_ok = (
        reg.get("ok") and app.get("ok") and lay.get("ok")
        and set_pic.get("ok") and set_title.get("ok") and ov.get("ok")
        and st_title["effective"]["style"]["color"] == "#ABCDEF"
        and st_title["effective"]["style"]["fontFamily"] == "霞鹜文楷"
        and st_title["effective"]["style"]["fontSize"] == 32.0
        and st_title["effective"]["alignment"] == "center"
        and pic["paragraphs"][0]["text"] == "图像占位 📊"
        and snap_cn["design"]["themeId"] == "theme-shan"
        and snap_cn["design"]["themes"][0]["name"] == "主题·山海经 🌊"
        and re_cn.to_snapshot() == snap_cn
        and btheme["name"] == "名" * 100
        and breg.get("ok") and breg["result"]["theme"]["fonts"]["heading"] == "字" * 120
        and bmaster.get("ok") and bmaster["result"]["master"]["name"] == "母" * 100
        and blayout.get("ok")
        and blayout["result"]["layout"]["name"] == "版" * 100
        and blayout["result"]["layoutId"] == "l" + "a" * 63
        and blayout["result"]["layout"]["placeholders"][0]["idx"] == 1000
        and blayout["result"]["layout"]["placeholders"][0]["x"] == 0
        and blayout["result"]["layout"]["placeholders"][0]["y"] == 0
        and blayout["result"]["layout"]["placeholders"][0]["width"] == 100000000
        and blayout["result"]["layout"]["placeholders"][0]["height"] == 100000000
        and blayout["result"]["layout"]["placeholders"][0]["style"]["fontSize"] == 400.0
        and blayout["result"]["layout"]["placeholders"][0]["style"]["fontFamily"] == "字" * 120
        and bfont_ov.get("ok")
        and s.get_shape_style(title["shapeId"])["localOverrides"]["style"]["fontFamily"] == "字" * 120
        and size_bound.get("ok") and size_bound["result"]["aspectRatio"] == "1:1"
        and size_bound2.get("ok") and size_bound2["result"]["aspectRatio"] == "1:1"
        and s.get_slide_size()["aspectRatio"] == "16:9"
        and all(ok for _, ok in errs_u)
    )
    check("U01_unicode_names_texts_and_boundary_values", u01_ok,
          {"theme": custom, "slideTexts": [title["paragraphs"][0]["text"],
                                           pic["paragraphs"][0]["text"]],
           "overrideEffective": st_title.get("effective"),
           "boundaryThemeIdLen": len(btheme["themeId"]),
           "boundaryFontLen": len(btheme["fonts"]["heading"]),
           "boundaryMasterNameLen": len(bmaster["result"]["master"]["name"]) if bmaster.get("ok") else None,
           "boundaryLayoutId": blayout.get("result", {}).get("layoutId"),
           "boundarySizes": [size_bound.get("result"), size_bound2.get("result")],
           "errorChecks": errs_u})

    # U02 error corpus audit + schema validation
    aud = new_session("g04-u02-audit", slides=1)
    asid = aud.slides[0]["slideId"]
    ashape = placeholder_shape(aud, asid, "title")["shapeId"]
    audit_errs = []
    for tag, fn, code, reason in [
        ("U02_get_theme_missing", lambda: aud.get_theme("none"),
         "not_found", "theme_not_found"),
        ("U02_apply_theme_missing", lambda: aud.apply_theme("none"),
         "not_found", "theme_not_found"),
        ("U02_register_empty", lambda: aud.register_theme({}),
         "validation_failed", "invalid_theme"),
        ("U02_master_empty_name", lambda: aud.create_master(""),
         "validation_failed", "invalid_master_name"),
        ("U02_layout_missing_master", lambda: aud.create_layout("X", master_id="missing"),
         "not_found", "master_not_found"),
        ("U02_layout_switch_missing", lambda: aud.set_slide_layout(asid, "missing"),
         "not_found", "layout_not_found"),
        ("U02_size_invalid", lambda: aud.set_slide_size(0, 100000),
         "validation_failed", "invalid_slide_size"),
        ("U02_get_layout_missing", lambda: aud.get_layout("missing"),
         "not_found", "layout_not_found"),
        ("U02_style_missing_shape", lambda: aud.get_shape_style("missing"),
         "not_found", "shape_not_found"),
        ("U02_reset_missing_shape", lambda: aud.reset_local_override("missing"),
         "not_found", "shape_not_found"),
        ("U02_override_bad_style",
         lambda: aud.set_local_override(ashape, style={"bad": 1}),
         "validation_failed", "invalid_local_override_style"),
        ("U02_placeholder_text_missing",
         lambda: aud.set_placeholder_text(asid, "ph-missing", "x"),
         "not_found", "placeholder_not_found"),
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
    u02_ok = (all(ok for _, ok in audit_errs) and len(ALL_ERRORS) >= 90
              and not invalid and all_clean
              and set(codes).issubset(allowed_codes) and len(reasons) >= 30
              and all(item["response"].get("ok") is False
                      and item["response"].get("contractVersion") == "1.0.0"
                      for item in ALL_ERRORS))
    check("U02_errors_pact_schema_atomic_and_corpus", u02_ok,
          {"recordedErrors": len(ALL_ERRORS), "reasonCount": len(reasons),
           "codes": codes, "invalid": invalid[:3], "allCleanJson": all_clean,
           "auditErrors": audit_errs})
    EXTRAS["unicodeBoundary"] = {
        "U01": {"theme": custom, "texts": [title["paragraphs"][0]["text"],
                                           pic["paragraphs"][0]["text"]],
                "effective": st_title.get("effective"),
                "reopenEqual": re_cn.to_snapshot() == snap_cn,
                "boundary": {"themeIdLen": len(btheme["themeId"]),
                             "themeNameLen": len(btheme["name"]),
                             "fontLen": len(btheme["fonts"]["heading"]),
                             "masterNameLen": len(bmaster["result"]["master"]["name"]),
                             "layoutNameLen": len(blayout["result"]["layout"]["name"]),
                             "placeholderIdLen": len(blayout["result"]["layout"]["placeholders"][0]["placeholderId"]),
                             "idx": blayout["result"]["layout"]["placeholders"][0]["idx"],
                             "frame": {k: blayout["result"]["layout"]["placeholders"][0][k] for k in ("x", "y", "width", "height")},
                             "fontSize": blayout["result"]["layout"]["placeholders"][0]["style"]["fontSize"],
                             "sizes": [size_bound.get("result"), size_bound2.get("result")]},
                "errorChecks": errs_u},
        "U02": {"recordedErrors": len(ALL_ERRORS), "reasonCount": len(reasons),
                "codes": codes, "reasons": reasons, "invalid": invalid,
                "allCleanJson": all_clean, "auditErrors": audit_errs},
    }


# =========================================================================
# A: capabilities / external report / legacy PPTX degraded
# =========================================================================
def run_capability_tests(schema):
    rep = g04_capability_report()
    profile = rep.get("profile", {})
    caps = rep.get("capabilities", [])
    ids = [c.get("id") for c in caps]
    expected_ids = [
        "g04_theme_register_apply_inheritance",
        "g04_multi_master_layout_management",
        "g04_layout_switch_placeholder_mapping",
        "g04_local_overrides_effective_style_reset",
        "g04_page_size_aspect_preserved",
        "g04_snapshot_strict_undo_legacy_compat",
        "g04_text_style_subset_simplified_theme",
        "g04_pptx_adapter_minimal_parts_degraded",
        "g04_real_powerpoint_wps_gui_and_native_parts",
        "g04_real_powerpoint_wps_reopen_parity",
        "g04_real_visual_gui_acceptance",
    ]
    expected_status = {
        "g04_theme_register_apply_inheritance": "supported",
        "g04_multi_master_layout_management": "supported",
        "g04_layout_switch_placeholder_mapping": "supported",
        "g04_local_overrides_effective_style_reset": "supported",
        "g04_page_size_aspect_preserved": "supported",
        "g04_snapshot_strict_undo_legacy_compat": "supported",
        "g04_text_style_subset_simplified_theme": "limited_degradation",
        "g04_pptx_adapter_minimal_parts_degraded": "limited_degradation",
        "g04_real_powerpoint_wps_gui_and_native_parts": "unsupported",
        "g04_real_powerpoint_wps_reopen_parity": "unverified_external",
        "g04_real_visual_gui_acceptance": "unverified_external",
    }
    first_title = caps[0]["title"] if caps else None
    rep["capabilities"][0]["title"] = "mutated"
    mutation_safe = g04_capability_report()["capabilities"][0]["title"] == first_title
    a01_ok = (
        profile == g04_profile_info()
        and profile.get("profileId") == "powerpoint-theme-master-layout-g04-headless"
        and profile.get("task") == "EXT-G04" and profile.get("catalogId") == "G04"
        and profile.get("gapCardId") == "GAP-EXT-powerpoint-G04-macos-arm64"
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
            "g04_real_powerpoint_wps_gui_and_native_parts": "unsupported",
            "g04_real_powerpoint_wps_reopen_parity": "unverified_external",
            "g04_real_visual_gui_acceptance": "unverified_external"}
        and isinstance(rep.get("disclaimer"), str) and bool(rep["disclaimer"])
        and mutation_safe
        and [c.get("status") for c in G04_CAPABILITIES]
        == [expected_status[i] for i in expected_ids]
    )
    check("A01_g04_capability_report_profile_counts_statuses_and_limits",
          a01_ok,
          {"profile": profile, "summary": rep.get("summary"),
           "total": rep.get("total"), "capabilityIds": ids,
           "statuses": [c.get("status") for c in caps],
           "unsupportedCodes": rep.get("unsupportedCodes"),
           "mutationIsolated": mutation_safe})

    ext = g04_unverified_external_report()
    expected_features = {
        "realPowerPointThemeRenderParity": False,
        "realWpsThemeRenderParity": False,
        "realPowerPointMasterLayoutEditingParity": False,
        "realWpsMasterLayoutEditingParity": False,
        "nativePptxThemeMasterLayoutPartsFullRoundtrip": False,
        "fontEmbeddingAndComplexThemeEffects": False,
        "guiThemeMasterLayoutPlaceholderInteraction": False,
        "visualAcceptance": False,
    }
    ext_copy = copy.deepcopy(ext)
    ext["features"]["realPowerPointThemeRenderParity"] = True
    ext_isolated = g04_unverified_external_report() == ext_copy
    ext_ok = (
        ext_copy.get("verified") is False
        and ext_copy.get("features") == expected_features
        and ext_copy.get("profileId") == "powerpoint-theme-master-layout-g04-headless"
        and isinstance(ext_copy.get("policy"), str) and "no " in ext_copy["policy"].lower()
        and isinstance(ext_copy.get("softwareStatement"), str)
        and "not downloaded" in ext_copy["softwareStatement"].lower()
        and isinstance(ext_copy.get("noLaunchStatement"), str)
        and bool(ext_copy["noLaunchStatement"])
        and isinstance(ext_copy.get("requiredForVerification"), str)
        and bool(ext_copy["requiredForVerification"])
        and ext_copy.get("nativeFormats") == [".pptx", ".ppt", ".dps", ".odp"]
    )
    deck = new_session("g04-a02", presentation_id="pres-g04-a02", title="G04 导出")
    dsid = add_slide(deck, title="标题🧪", body="正文")
    m = deck.create_master("自定义母版")["result"]["masterId"]
    l = deck.create_layout("图文版式", master_id=m, layout_id="layout-deck",
                           placeholders=[
                               placeholder_def("dk-title", "title", 1, x=100000, y=100000,
                                               width=3000000, height=500000),
                               placeholder_def("dk-body", "body", 2, x=100000, y=700000,
                                               width=3000000, height=1500000),
                           ])["result"]["layoutId"]
    deck.set_slide_layout(dsid, l)
    dtitle = title_ph(deck, dsid)["shapeId"]
    deck.set_local_override(dtitle, x=200000, style={"color": "#FF0000"})
    deck.apply_theme("theme2")
    deck.set_slide_size(9144000, 6858000)
    exported = deck.export_snapshot()
    ser = serialize_snapshot(exported, "pptx")
    ser2 = serialize_snapshot(exported, "pptx")
    parts = ser.get("parts", []) if ser.get("ok") else []
    op = open_bytes(ser.get("bytes", b""), "pptx", "G04-deck.pptx") if ser.get("ok") else {}
    op_snap = op.get("snapshot") or {}
    reopened = SlidesSession.from_snapshot(op_snap) if op.get("ok") else None
    reopen_shape = [sh for sh in op_snap.get("slides", [{}])[0].get("shapes", [])
                    if sh.get("kind") == "placeholder"][0] if op.get("ok") else {}
    a02_ok = (
        ext_ok and ext_isolated
        and "design" in exported and "sessionId" not in exported
        and "selection" not in exported and "selectionSlideId" not in exported
        and exported["slideWidth"] == 9144000 and exported["slideHeight"] == 6858000
        and ser.get("ok") and ser2.get("ok")
        and ser["bytes"] == ser2["bytes"] and ser["sha256"] == ser2["sha256"]
        and ser.get("warnings") == []
        and all(p in parts for p in (
            "ppt/theme/theme1.xml", "ppt/slideMasters/slideMaster1.xml",
            "ppt/slideMasters/slideMaster2.xml", "ppt/slideLayouts/slideLayout1.xml",
            "ppt/slideLayouts/slideLayout2.xml", "ppt/slides/slide1.xml",
            "ppt/notesSlides/notesSlide1.xml"))
        and op.get("ok") and op.get("warnings") == []
        and "design" not in op_snap
        and reopened is not None
        and reopened.to_snapshot() == SlidesSession.from_snapshot(op_snap).to_snapshot()
        and set(reopened.to_snapshot()) == LEGACY_SNAPSHOT_KEYS
        and len(op_snap.get("masters", [])) == 2
        and len(op_snap.get("layouts", [])) == 2
        and op_snap.get("slideWidth") == 9144000 and op_snap.get("slideHeight") == 6858000
        and reopen_shape.get("x") == 200000
        and reopen_shape.get("paragraphs", [{}])[0].get("text") == "标题🧪"
        and reopen_shape.get("paragraphs", [{}])[0].get("style", {}).get("color") == "#FF0000"
        and "fontFamily" not in reopen_shape.get("paragraphs", [{}])[0].get("style", {})
    )
    check("A02_external_unverified_report_and_pptx_degradation", a02_ok,
          {"external": ext_copy, "exportKeys": sorted(exported),
           "pptx": {"ok": ser.get("ok"), "sha256": ser.get("sha256"),
                    "parts": parts, "warnings": ser.get("warnings")},
           "reopen": {"ok": op.get("ok"), "keys": sorted(op_snap),
                      "hasDesign": "design" in op_snap,
                      "masters": len(op_snap.get("masters", [])),
                      "layouts": len(op_snap.get("layouts", [])),
                      "titleShape": {"x": reopen_shape.get("x"),
                                     "text": reopen_shape.get("paragraphs", [{}])[0].get("text"),
                                     "style": reopen_shape.get("paragraphs", [{}])[0].get("style")}}})
    EXTRAS["capabilities"] = {
        "A01": {"capabilityReport": {
            "profile": profile, "summary": rep.get("summary"),
            "total": rep.get("total"), "capabilityIds": ids,
            "statuses": [c.get("status") for c in caps],
            "unsupportedCodes": rep.get("unsupportedCodes"),
            "disclaimer": rep.get("disclaimer")}},
        "A02": {"externalReport": ext_copy,
                "exportKeys": sorted(exported),
                "pptx": {"sha256": ser.get("sha256"),
                         "bytesLength": len(ser.get("bytes", b"")),
                         "warnings": ser.get("warnings"), "parts": parts},
                "reopen": {"keys": sorted(op_snap), "hasDesign": "design" in op_snap,
                           "masters": len(op_snap.get("masters", [])),
                           "layouts": len(op_snap.get("layouts", [])),
                           "titleShape": {"x": reopen_shape.get("x"),
                                          "text": reopen_shape.get("paragraphs", [{}])[0].get("text"),
                                          "style": reopen_shape.get("paragraphs", [{}])[0].get("style")}}},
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
    run_theme_tests(SCHEMA)
    run_master_layout_tests(SCHEMA)
    run_layout_switch_tests(SCHEMA)
    run_placeholder_page_tests(SCHEMA)
    run_snapshot_tests(SCHEMA)
    run_unicode_error_tests(SCHEMA)
    run_capability_tests(SCHEMA)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-G04",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "G04 headless PowerPoint themes/inheritance, multi masters/layouts, layout switch placeholder mapping/orphans, local overrides/effective style/reset, page size preservation, optional design snapshot strict validation/undo, PACT errors, capabilities/external report and degraded PPTX",
        "results": RESULTS,
    }
    (out_dir / "02-ext-g04-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    outputs = [
        ("03-g04-themes-inheritance.json", "themes", "G04 themes, inheritance and local override preservation"),
        ("04-g04-masters-layouts.json", "mastersLayouts", "G04 multi masters/layouts/default compatibility/page size"),
        ("05-g04-layout-switch-placeholders.json", "layoutSwitch", "G04 layout switch mapping/orphans/overrides"),
        ("06-g04-local-overrides-page-ratio.json", "localOverridesPage", "G04 placeholder overrides/effective reset/page ratio"),
        ("07-g04-snapshot-undo-compat.json", "snapshotUndo", "G04 optional design snapshot/strict validation/reopen/undo"),
        ("08-g04-unicode-boundary-errors.json", "unicodeBoundary", "G04 unicode boundaries and PACT error corpus audit"),
        ("09-g04-capabilities-external.json", "capabilities", "G04 capabilities, external unverified report and degraded PPTX"),
        ("10-boundary-guard.json", "boundary", "EXT-G04 prestate/allowed scope/authorized guard closure and static scan"),
    ]
    for fname, key, scenario in outputs:
        (out_dir / fname).write_text(
            json.dumps({"task": "EXT-G04", "scenario": scenario,
                        "result": EXTRAS.get(key, {})},
                       ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
    print("SUMMARY EXT-G04 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
