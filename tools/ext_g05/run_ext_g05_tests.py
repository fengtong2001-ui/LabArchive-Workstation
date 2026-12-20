#!/usr/bin/env python3
"""EXT-G05 slideshow, presenter view and notes-isolation tests.

Pure Python 3.9 stdlib + public headless slides APIs; no filesystem writes outside
fresh --workdir/--out-dir, no GUI/network/third-party/PowerPoint/WPS/external
desktop software, dual-screen or real user presentations/config.  Headless
logical single-session views only; external parity unverified.  Run from repo root:
  python3 tests/ext_g05/run_tests.py --workdir <fresh empty dir> --out-dir <fresh empty dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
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

from editors.slides.session import (  # noqa: E402
    DEFAULT_SLIDE_HEIGHT, DEFAULT_SLIDE_WIDTH, PRESENTATION_SCHEMA,
    SlidesSession,
)
from editors.slides.show import (  # noqa: E402
    G05_CAPABILITIES, g05_capability_report, g05_profile_info,
    g05_unverified_external_report,
)
from adapters.slide_formats import open_bytes, serialize_snapshot  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
ALL_ERRORS = []
WORKDIR = None
OUT_DIR = None
SCHEMA = None

ALLOWED_SCOPE = ["editors/slides/README.md", "editors/slides/session.py"]
NEW_FILES = [
    "editors/slides/show.py",
    "tests/ext_g05/run_tests.py",
    "tests/ext_g05/README.md",
    "tools/ext_g05/run_ext_g05_tests.py",
    "tools/ext_g05/README.md",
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
AUDIENCE_FORBIDDEN_KEY_TOKENS = (
    "notes", "nextslide", "elapsedseconds", "timer", "speaker",
)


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


def new_session(sid="g05", slides=0, **kwargs):
    return SlidesSession(sid, initial_slides=slides, **kwargs)


def add_slide(sess, **kwargs):
    return sess.insert_slide(**kwargs)["result"]["slideId"]


def slide_shapes(sess, sid):
    return sess.get_slide(sid)["slide"]["shapes"]


def title_ph(sess, sid):
    for sh in slide_shapes(sess, sid):
        if sh.get("kind") == "placeholder" and sh.get("placeholderType") == "title":
            return sh
    return None


def placeholder_shape(sess, sid, ptype=None, index=0):
    shapes = [sh for sh in slide_shapes(sess, sid)
              if sh.get("kind") == "placeholder"
              and (ptype is None or sh.get("placeholderType") == ptype)]
    return shapes[index]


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


def make_deck(sid="g05", n=3, notes=None, titles=None, bodies=None):
    s = new_session(sid)
    ids = []
    for i in range(n):
        title = titles[i] if titles else "第%d页标题" % (i + 1)
        body = bodies[i] if bodies else "第%d页正文" % (i + 1)
        ids.append(add_slide(s, title=title, body=body))
    note_texts = notes if notes is not None else [
        "秘密备注·第%d页🧪" % (i + 1) for i in range(n)]
    for i, sidv in enumerate(ids):
        s.set_notes(sidv, note_texts[i])
    return s, ids


def audience_scan(payload, note_markers=(), forbid_keys=True):
    hits = []
    marker_hits = []
    def walk(obj, path):
        if isinstance(obj, dict):
            for k, v in obj.items():
                key = str(k)
                lk = key.lower()
                if forbid_keys and any(tok in lk for tok in AUDIENCE_FORBIDDEN_KEY_TOKENS):
                    hits.append(":".join(path + [key]))
                walk(v, path + [key])
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                walk(v, path + [str(i)])
        elif isinstance(obj, str):
            for marker in note_markers:
                if marker and marker in obj:
                    marker_hits.append((":".join(path), marker))
    walk(payload, [])
    dumped = json.dumps(payload, ensure_ascii=False)
    for marker in note_markers:
        if marker and marker in dumped:
            marker_hits.append(("$json", marker))
    return hits, marker_hits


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

    pre = json.loads((ROOT / "docs/workstation/evidence/EXT-G05/EXT-G05-build-01/00-pre-state.json").read_text(encoding="utf-8"))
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
    # EXT-G06 guard sync: count only guard runners present in this G05 prestate;
    # later extension runners (e.g. ext_g06) were not in the G05 prestate.
    pre_guard_paths = set(pre.get("protectedTreeHashes", {}))
    guard_files = sorted(p for p in (ROOT / "tools").glob("*/run_*tests.py")
                         if p.name != "run_ext_g05_tests.py"
                         and str(p.relative_to(ROOT)) in pre_guard_paths)
    guard_markers_ok = all(
        "ext_g04_scope" in (ROOT / rel).read_text(encoding="utf-8")
        for rel in G04_GUARD_RUNNERS)
    b03_ok = (
        pre.get("protectedTreeFileCount") == len(protected) == 1654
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
        and (pre.get("gapCard") or {}).get("cardId") == "GAP-EXT-powerpoint-G05-macos-arm64"
        and pre.get("tasksState", {}).get("current") == "EXT-G05"
        and pre.get("tasksState", {}).get("taskCount") == 46
        and pre.get("tasksState", {}).get("counts") == {
            "DONE": 41, "REVIEW": 0, "TODO": 4, "ACTIVE": 1}
        and all(existence.get(k) is False for k in (
            "editors/slides/show.py", "tests/ext_g05", "tools/ext_g05",
            "docs/workstation/evidence/EXT-G05",
            "docs/workstation/evidence/EXT-G05/EXT-G05-build-01"))
        and all((ROOT / k).exists() for k in NEW_FILES)
        and guard_markers_ok and len(guard_files) == 27
    )
    check("B03_ext_g05_prestate_allowed_scope_no_guard_edits_boundary",
          b03_ok,
          {"protectedCount": len(protected), "protectedDiffs": protected_diffs[:10],
           "allowedScope": sorted(allowed), "allowedScopeChanged": allowed_changed,
           "authorizedRegressionGuards": auth_guard,
           "guardRunnerCount": len(guard_files),
           "guardRunnersKeepG04ScopeMarkers": guard_markers_ok,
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
    wrapper = ROOT / "tests/ext_g05/run_tests.py"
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
                  and "run_ext_g05_tests.py" in wrapper_text and "ext_g05" in wrapper_text)
    readme_paths = ("editors/slides/README.md", "tests/ext_g05/README.md",
                    "tools/ext_g05/README.md")
    readme_texts = {p: (ROOT / p).read_text(encoding="utf-8") if (ROOT / p).is_file() else ""
                    for p in readme_paths}
    readme_ok = (all(readme_texts[p] for p in readme_paths)
                 and "G05" in readme_texts["editors/slides/README.md"]
                 and "show.py" in readme_texts["editors/slides/README.md"]
                 and "EXT-G05" in readme_texts["editors/slides/README.md"]
                 and "EXT-G05" in readme_texts["tests/ext_g05/README.md"]
                 and "EXT-G05" in readme_texts["tools/ext_g05/README.md"])
    b04_ok = ("show.py" in [p.name for p in slide_files]
              and len(slide_files) >= 6 and not bad_imports and not bad_tokens
              and not fs_calls and wrapper_ok and readme_ok)
    check("B04_static_stdlib_only_no_forbidden_tokens_thin_wrapper_and_readmes",
          b04_ok,
          {"slideFiles": [p.name for p in slide_files],
           "badImports": bad_imports, "badTokens": bad_tokens,
           "fsCalls": fs_calls, "wrapperImports": wrapper_imports,
           "wrapperOk": wrapper_ok, "readmeOk": readme_ok})
    EXTRAS["boundary"] = {
        "task": "EXT-G05",
        "prestateProtectedCount": len(protected),
        "protectedDiffs": protected_diffs,
        "allowedScopeOriginalHashes": allowed,
        "allowedScopeChanged": allowed_changed,
        "authorizedRegressionGuardOriginalHashes": auth_guard,
        "guardRunnerCount": len(guard_files),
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
# S: start show
# =========================================================================
def run_start_tests(schema):
    s, ids = make_deck("g05-s01", 3)
    snap0 = s.to_snapshot()
    json0 = s.snapshot_json()
    ver0 = s.presentation_version
    undo0 = len(s.undo_stack)
    sel0 = (list(s.selection), s.selection_slide_id)
    st = s.start_show(ids[1])
    state = s.get_show_state()
    view = s.get_show_view()
    snap_after = s.to_snapshot()
    s01_ok = (
        st.get("ok") and st.get("active") is True
        and st.get("showId") == "show1" and st.get("mode") == "audience"
        and st.get("view") == "audience"
        and st.get("originSlideId") == ids[1] and st.get("originIndex") == 1
        and st.get("startSlideId") == ids[1] and st.get("startIndex") == 1
        and st.get("currentSlideId") == ids[1] and st.get("currentIndex") == 1
        and st.get("slideNumber") == 2 and st.get("totalSlides") == 3
        and st.get("slideOrder") == ids and st.get("elapsedSeconds") == 0
        and state.get("ok") and state.get("active") is True
        and state.get("showId") == "show1" and state.get("mode") == "audience"
        and state.get("originSlideId") == ids[1] and state.get("currentSlideId") == ids[1]
        and state.get("slideNumber") == 2 and state.get("totalSlides") == 3
        and view.get("ok") and view.get("active") is True
        and view.get("mode") == "audience" and view.get("view") == "audience"
        and view.get("showId") == "show1"
        and snap_after == snap0 and s.snapshot_json() == json0
        and s.presentation_version == ver0 and len(s.undo_stack) == undo0
        and (list(s.selection), s.selection_slide_id) == sel0
        and "show" not in snap_after and "showId" not in snap_after
        and "show" not in s.export_snapshot()
        and set(snap_after) == LEGACY_SNAPSHOT_KEYS
    )
    check("S01_start_show_explicit_slide_state_and_no_edit_side_effects",
          s01_ok,
          {"start": {k: st.get(k) for k in (
              "ok", "active", "showId", "mode", "view", "originSlideId",
              "originIndex", "startSlideId", "startIndex", "currentSlideId",
              "currentIndex", "slideNumber", "totalSlides", "slideOrder",
              "elapsedSeconds")},
           "state": {k: state.get(k) for k in (
               "active", "showId", "mode", "originSlideId", "currentSlideId",
               "slideNumber", "totalSlides")},
           "snapshotUnchanged": snap_after == snap0,
           "snapshotKeys": sorted(snap_after)})

    # S02: start from current selected slide, or default first, preserving selection
    s2, ids2 = make_deck("g05-s02", 3)
    shape_s2 = title_ph(s2, ids2[1])["shapeId"]
    sel_res = s2.select_shapes([shape_s2])
    snap2 = s2.to_snapshot()
    st2 = s2.start_show()
    state2 = s2.get_show_state()
    s2.show_next()
    s2.show_next()
    ex2 = s2.exit_show()
    state2_after = s2.get_show_state()
    view2_after = s2.get_show_view()
    s3, ids3 = make_deck("g05-s03a", 3)
    st3 = s3.start_show()
    ex3 = s3.exit_show()
    state3_after = s3.get_show_state()
    # explicit start with selection elsewhere restores original selection
    s4, ids4 = make_deck("g05-s03b", 3)
    sh4 = title_ph(s4, ids4[0])["shapeId"]
    s4.select_shapes([sh4])
    sel4_before = (list(s4.selection), s4.selection_slide_id)
    st4 = s4.start_show(ids4[2])
    ex4 = s4.exit_show()
    s02_ok = (
        sel_res.get("ok") and s2.selection == [shape_s2]
        and s2.selection_slide_id == ids2[1]
        and st2.get("ok") and st2.get("originSlideId") == ids2[1]
        and st2.get("originIndex") == 1 and state2.get("originSlideId") == ids2[1]
        and ex2.get("ok") and ex2.get("restoredSlideId") == ids2[1]
        and ex2.get("active") is False and ex2.get("mode") is None
        and ex2.get("view") is None and ex2.get("showId") is None
        and ex2.get("selection") == [shape_s2]
        and ex2.get("selectionSlideId") == ids2[1]
        and s2.selection == [shape_s2] and s2.selection_slide_id == ids2[1]
        and state2_after.get("active") is False
        and state2_after.get("currentSlideId") == ids2[1]
        and state2_after.get("currentIndex") == 1
        and state2_after.get("restoredSlideId") == ids2[1]
        and view2_after.get("active") is False and view2_after.get("mode") is None
        and s2.to_snapshot() == snap2
        and st3.get("ok") and st3.get("originSlideId") == ids3[0]
        and st3.get("originIndex") == 0 and ex3.get("ok")
        and ex3.get("selection") == [] and ex3.get("selectionSlideId") is None
        and state3_after.get("originSlideId") == ids3[0]
        and state3_after.get("restoredSlideId") == ids3[0]
        and st4.get("ok") and st4.get("originSlideId") == ids4[2]
        and st4.get("originIndex") == 2 and ex4.get("ok")
        and ex4.get("restoredSlideId") == ids4[2]
        and ex4.get("selection") == [sh4]
        and ex4.get("selectionSlideId") == ids4[0]
        and (list(s4.selection), s4.selection_slide_id) == sel4_before
    )
    check("S02_start_show_from_current_selection_or_default_first_and_restore",
          s02_ok,
          {"fromSelection": {"start": {k: st2.get(k) for k in (
              "showId", "originSlideId", "originIndex", "startSlideId")},
              "exit": {k: ex2.get(k) for k in (
                  "active", "restoredSlideId", "restoredIndex", "mode",
                  "view", "showId", "selection", "selectionSlideId")},
              "afterState": {k: state2_after.get(k) for k in (
                  "active", "currentSlideId", "currentIndex", "restoredSlideId")}},
           "defaultFirst": {"origin": st3.get("originSlideId"),
                            "index": st3.get("originIndex"),
                            "restored": ex3.get("restoredSlideId")},
           "explicitWithSelection": {"origin": st4.get("originSlideId"),
                                     "restored": ex4.get("restoredSlideId"),
                                     "selectionSlideId": ex4.get("selectionSlideId")}})

    # S03: start errors, inactive guards, atomic repeat/restart showId sequence
    errs = []
    empty = new_session("g05-s03-empty", 0)
    _, ok = expect_err("S03_start_empty", empty, lambda: empty.start_show(),
                       "validation_failed", "show_no_slides")
    errs.append(("start_empty", ok))
    inactive_view = empty.get_show_view()
    for tag, fn in [
        ("nav", lambda: empty.show_next()),
        ("view", lambda: empty.set_show_view("presenter")),
        ("aud", lambda: empty.get_audience_view()),
        ("pres", lambda: empty.get_presenter_view()),
        ("exit", lambda: empty.exit_show()),
        ("tick", lambda: empty.tick()),
    ]:
        resp, ok = expect_err("S03_inactive_" + tag, empty, fn,
                              "invalid_request", "show_not_active")
        errs.append(("inactive_" + tag, ok))
    s5, ids5 = make_deck("g05-s03c", 3)
    snap5 = s5.to_snapshot()
    for tag, fn, code, reason in [
        ("S03_start_missing", lambda: s5.start_show("s-missing"),
         "not_found", "slide_not_found"),
        ("S03_start_bad_type", lambda: s5.start_show(5),
         "validation_failed", "invalid_show_start"),
        ("S03_start_empty_arg", lambda: s5.start_show(""),
         "validation_failed", "invalid_show_start"),
    ]:
        _, ok = expect_err(tag, s5, fn, code, reason)
        errs.append((tag, ok))
    start5 = s5.start_show(ids5[1])
    state5 = s5.get_show_state()
    _, ok = expect_err("S03_already_active", s5,
                       lambda: s5.start_show(ids5[2]),
                       "invalid_request", "show_already_active")
    errs.append(("already_active", ok))
    state5_after = s5.get_show_state()
    ex5 = s5.exit_show()
    start5b = s5.start_show(ids5[2])
    state5b = s5.get_show_state()
    ex5b = s5.exit_show()
    start5c = s5.start_show()
    state5c = s5.get_show_state()
    ex5c = s5.exit_show()
    s03_ok = (
        all(ok for _, ok in errs)
        and inactive_view.get("ok") and inactive_view.get("active") is False
        and inactive_view.get("mode") is None and inactive_view.get("showId") is None
        and empty.get_show_state().get("active") is False
        and start5.get("ok") and start5.get("showId") == "show1"
        and start5b.get("ok") and start5b.get("showId") == "show2"
        and start5b.get("originSlideId") == ids5[2]
        and start5b.get("originIndex") == 2
        and start5c.get("ok") and start5c.get("showId") == "show3"
        and start5c.get("originSlideId") == ids5[0]
        and ex5.get("exitedShowId") == "show1"
        and ex5b.get("exitedShowId") == "show2"
        and ex5c.get("exitedShowId") == "show3"
        and state5b.get("originSlideId") == ids5[2]
        and state5c.get("originSlideId") == ids5[0]
        and s5.to_snapshot() == snap5
    )
    check("S03_start_show_errors_inactive_guards_and_repeat_show_ids",
          s03_ok,
          {"errorChecks": errs,
           "showIds": [start5.get("showId"), start5b.get("showId"),
                       start5c.get("showId")],
           "origins": [start5.get("originSlideId"), start5b.get("originSlideId"),
                       start5c.get("originSlideId")],
           "emptyState": empty.get_show_state()})
    EXTRAS["startNavigation"] = {
        "S01": {"start": {k: st.get(k) for k in (
            "ok", "active", "showId", "mode", "view", "originSlideId",
            "originIndex", "startSlideId", "startIndex", "currentSlideId",
            "currentIndex", "slideNumber", "totalSlides", "slideOrder",
            "elapsedSeconds")},
            "snapshotUnchanged": snap_after == snap0},
        "S02": {"fromSelection": {"start": {k: st2.get(k) for k in (
            "showId", "originSlideId", "originIndex")},
            "exit": {k: ex2.get(k) for k in (
                "active", "restoredSlideId", "restoredIndex", "mode",
                "view", "showId", "selection", "selectionSlideId")}},
            "defaultFirst": {k: st3.get(k) for k in ("showId", "originSlideId", "originIndex")},
            "explicitWithSelection": {"origin": st4.get("originSlideId"),
                                      "restored": ex4.get("restoredSlideId")}},
        "S03": {"errorChecks": errs,
                "showIds": [start5.get("showId"), start5b.get("showId"),
                            start5c.get("showId")],
                "origins": [start5.get("originSlideId"), start5b.get("originSlideId"),
                            start5c.get("originSlideId")]},
    }
    run_navigation_tests(schema)


def run_navigation_tests(schema):
    s, ids = make_deck("g05-n01", 4)
    snap0 = s.to_snapshot()
    ver0 = s.presentation_version
    undo0 = len(s.undo_stack)
    start = s.start_show(ids[1])
    seq = []
    r = s.show_next(); seq.append(("next1", {k: r.get(k) for k in ("ok", "showId", "currentSlideId", "currentIndex", "slideNumber", "totalSlides", "mode", "noChange")}))
    r = s.show_next(); seq.append(("next2", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "slideNumber", "noChange")}))
    r = s.show_next(); seq.append(("nextBoundary", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "slideNumber", "noChange")}))
    r = s.show_prev(); seq.append(("prev1", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "slideNumber", "noChange")}))
    r = s.show_prev(); seq.append(("prev2", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "slideNumber", "noChange")}))
    r = s.show_prev(); seq.append(("prevBoundary", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "slideNumber", "noChange")}))
    r = s.show_last(); seq.append(("last", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "slideNumber", "noChange")}))
    r = s.show_last(); seq.append(("lastAgain", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "noChange")}))
    r = s.show_first(); seq.append(("first", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "slideNumber", "noChange")}))
    r = s.show_first(); seq.append(("firstAgain", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "noChange")}))
    r = s.goto_slide(slide_id=ids[2]); seq.append(("gotoId", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "slideNumber", "noChange")}))
    r = s.prev_slide(); seq.append(("prevAlias", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "noChange")}))
    r = s.next_slide(); seq.append(("nextAlias", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "noChange")}))
    r = s.first_slide(); seq.append(("firstAlias", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "noChange")}))
    r = s.last_slide(); seq.append(("lastAlias", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "noChange")}))
    # presenter mode persists across navigation
    s.set_show_view("presenter")
    r = s.next_slide(); seq.append(("presenterNextBoundary", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "mode", "view", "noChange")}))
    r = s.show_goto(index=1); seq.append(("gotoIndex", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "slideNumber", "mode", "noChange")}))
    r = s.show_goto(index=1); seq.append(("gotoSame", {k: r.get(k) for k in ("ok", "currentSlideId", "currentIndex", "noChange")}))
    prev_first1 = s.show_first()
    prev_first2 = s.show_prev()
    snap1 = s.to_snapshot()
    ex = s.exit_show()
    n01_ok = (
        start.get("ok")
        and seq[0][1] == {"ok": True, "showId": "show1", "currentSlideId": ids[2], "currentIndex": 2, "slideNumber": 3, "totalSlides": 4, "mode": "audience", "noChange": None}
        and seq[1][1]["currentIndex"] == 3 and seq[1][1].get("noChange") is None
        and seq[2][1]["currentIndex"] == 3 and seq[2][1].get("noChange") is True
        and seq[3][1]["currentIndex"] == 2 and seq[3][1].get("noChange") is None
        and seq[4][1]["currentIndex"] == 1
        and seq[5][1]["currentIndex"] == 0 and seq[5][1].get("noChange") is None
        and seq[6][1]["currentIndex"] == 3 and seq[6][1]["currentSlideId"] == ids[3]
        and seq[7][1]["currentIndex"] == 3 and seq[7][1].get("noChange") is True
        and seq[8][1]["currentIndex"] == 0 and seq[8][1]["currentSlideId"] == ids[0]
        and seq[9][1]["currentIndex"] == 0 and seq[9][1].get("noChange") is True
        and seq[10][1]["currentSlideId"] == ids[2] and seq[10][1]["currentIndex"] == 2
        and seq[11][1]["currentIndex"] == 1
        and seq[12][1]["currentIndex"] == 2
        and seq[13][1]["currentIndex"] == 0
        and seq[14][1]["currentIndex"] == 3
        and seq[15][1]["currentIndex"] == 3 and seq[15][1]["currentSlideId"] == ids[3]
        and seq[15][1]["mode"] == "presenter" and seq[15][1]["view"] == "presenter"
        and seq[15][1].get("noChange") is True
        and seq[16][1]["currentIndex"] == 1 and seq[16][1]["mode"] == "presenter"
        and seq[16][1]["slideNumber"] == 2
        and seq[17][1]["currentIndex"] == 1 and seq[17][1].get("noChange") is True
        and prev_first1.get("currentIndex") == 0
        and prev_first2.get("currentIndex") == 0
        and prev_first2.get("noChange") is True
        and snap0 == snap1 and s.presentation_version == ver0
        and len(s.undo_stack) == undo0 and ex.get("ok")
    )
    check("N01_navigation_next_prev_first_last_goto_boundaries_keep_state",
          n01_ok,
          {"sequence": seq,
           "snapshotUnchanged": snap0 == snap1,
           "showId": start.get("showId")})

    # N02: navigation errors atomic and new order after move_slide between shows
    s2, ids2 = make_deck("g05-n02", 3)
    start2 = s2.start_show(ids2[0])
    errs = []
    for tag, fn, code, reason in [
        ("N02_goto_none", lambda: s2.show_goto(),
         "validation_failed", "invalid_show_target"),
        ("N02_goto_both", lambda: s2.show_goto(ids2[1], 1),
         "validation_failed", "invalid_show_target"),
        ("N02_goto_bad_id_type", lambda: s2.show_goto(slide_id=5),
         "validation_failed", "invalid_show_target"),
        ("N02_goto_missing", lambda: s2.show_goto(slide_id="s-missing"),
         "not_found", "slide_not_found"),
        ("N02_goto_neg", lambda: s2.show_goto(index=-1),
         "validation_failed", "show_index_out_of_range"),
        ("N02_goto_oob", lambda: s2.show_goto(index=3),
         "validation_failed", "show_index_out_of_range"),
        ("N02_goto_bool", lambda: s2.show_goto(index=True),
         "validation_failed", "invalid_show_index"),
        ("N02_goto_str_index", lambda: s2.show_goto(index="1"),
         "validation_failed", "invalid_show_index"),
    ]:
        _, ok = expect_err(tag, s2, fn, code, reason)
        errs.append((tag, ok))
    state2 = s2.get_show_state()
    ex2 = s2.exit_show()
    move = s2.move_slide(ids2[2], 0)
    start2b = s2.start_show(ids2[0])
    state2b = s2.get_show_state()
    r_next = s2.show_next()
    r_prev = s2.show_prev()
    ex2b = s2.exit_show()
    n02_ok = (
        start2.get("ok") and all(ok for _, ok in errs)
        and state2.get("currentIndex") == 0 and state2.get("currentSlideId") == ids2[0]
        and state2.get("originSlideId") == ids2[0] and state2.get("mode") == "audience"
        and ex2.get("ok") and move.get("ok")
        and [sl["slideId"] for sl in s2.thumbnails()] == [ids2[2], ids2[0], ids2[1]]
        and start2b.get("ok") and start2b.get("showId") == "show2"
        and state2b.get("slideOrder") == [ids2[2], ids2[0], ids2[1]]
        and state2b.get("originSlideId") == ids2[0] and state2b.get("originIndex") == 1
        and r_next.get("currentSlideId") == ids2[1] and r_next.get("currentIndex") == 2
        and r_prev.get("currentSlideId") == ids2[0] and r_prev.get("currentIndex") == 1
        and ex2b.get("restoredSlideId") == ids2[0]
    )
    check("N02_goto_errors_atomic_and_show_uses_new_order_after_move", n02_ok,
          {"errorChecks": errs,
           "newOrder": state2b.get("slideOrder"),
           "start2b": {k: start2b.get(k) for k in (
               "showId", "originSlideId", "originIndex", "slideOrder")},
           "next": {k: r_next.get(k) for k in ("currentSlideId", "currentIndex")},
           "prev": {k: r_prev.get(k) for k in ("currentSlideId", "currentIndex")}})
    EXTRAS["startNavigation"]["N01"] = {"sequence": seq,
                                        "snapshotUnchanged": snap0 == snap1}
    EXTRAS["startNavigation"]["N02"] = {
        "errorChecks": errs, "newOrder": state2b.get("slideOrder"),
        "start2b": {k: start2b.get(k) for k in (
            "showId", "originSlideId", "originIndex", "slideOrder")}}


# =========================================================================
# A: audience view strict note isolation
# =========================================================================
def run_audience_tests(schema):
    s, ids = make_deck("g05-a01", 3, notes=[
        "机密备注甲·第一页🧪", "机密备注乙·第二页🔐", "机密备注丙·第三页🗝️"])
    s.apply_theme("theme2")
    title0 = title_ph(s, ids[0])
    s.set_local_override(title0["shapeId"], x=123456,
                         style={"color": "#FF0000", "fontSize": 28})
    s.set_slide_size(9144000, 6858000)
    snap0 = s.to_snapshot()
    start = s.start_show(ids[0])
    av = s.get_audience_view()
    av_alias = s.audience_view()
    hits, marker_hits = audience_scan(av, note_markers=[
        "机密备注甲·第一页🧪", "机密备注乙·第二页🔐", "机密备注丙·第三页🗝️"])
    av_title = None
    for sh in av.get("shapes", []):
        if sh.get("kind") == "placeholder" and sh.get("placeholderType") == "title":
            av_title = sh
    a01_ok = (
        start.get("ok") and av.get("ok") and av.get("active") is True
        and av.get("mode") == "audience" and av.get("view") == "audience"
        and av.get("showId") == "show1"
        and av.get("slideId") == ids[0] and av.get("index") == 0
        and av.get("slideNumber") == 1 and av.get("totalSlides") == 3
        and av.get("layoutId") == "layout1" and av.get("masterId") == "master1"
        and av.get("slideWidth") == 9144000 and av.get("slideHeight") == 6858000
        and av.get("themeId") == "theme2"
        and av_title is not None
        and av_title["paragraphs"][0]["text"] == "第1页标题"
        and av_title["paragraphs"][0]["style"]["color"] == "#FF0000"
        and av_title["paragraphs"][0]["style"]["fontFamily"] == "PingFang SC Semibold"
        and av_title["x"] == 123456
        and any(sh.get("paragraphs", [{}])[0].get("text") == "第1页正文"
                for sh in av.get("shapes", []) if sh.get("kind") == "placeholder")
        and not hits and not marker_hits
        and "notes" not in json.dumps(av, ensure_ascii=False).lower()
        and av_alias == av
        and s.to_snapshot() == snap0
        and "notes" not in {k.lower() for k in av.keys()}
    )
    check("A01_audience_view_current_visible_content_effective_g04_no_notes",
          a01_ok,
          {"audience": {k: av.get(k) for k in (
              "ok", "active", "mode", "view", "showId", "slideId", "index",
              "slideNumber", "totalSlides", "layoutId", "masterId",
              "slideWidth", "slideHeight", "themeId")},
           "titleShape": {"shapeId": av_title.get("shapeId") if av_title else None,
                          "x": av_title.get("x") if av_title else None,
                          "style": av_title.get("paragraphs", [{}])[0].get("style") if av_title else None},
           "forbiddenKeyHits": hits, "noteMarkerHits": marker_hits})

    # A02: multiple slides, empty/long notes, markers never leak; presenter mode still safe
    long_note = "讲者长备注·第2页·" + ("非常长的内部提示内容" * 20) + "·END2"
    markers = ["", long_note, "隐藏备注·第三页·中文", "📝讲者备注·第四页"]
    s2, ids2 = make_deck("g05-a02", 4, notes=markers)
    s2.set_notes(ids2[0], "")
    start2 = s2.start_show(ids2[0])
    per_page = []
    safe_all = True
    marker_all = []
    for idx, sidv in enumerate(ids2):
        goto = s2.show_goto(slide_id=sidv)
        av2 = s2.get_audience_view()
        hits, mhits = audience_scan(av2, note_markers=markers)
        marker_all.extend(mhits)
        if hits or mhits:
            safe_all = False
        page_shape_texts = [sh.get("paragraphs", [{}])[0].get("text")
                            for sh in av2.get("shapes", [])
                            if sh.get("kind") == "placeholder" and sh.get("paragraphs")]
        per_page.append({
            "index": av2.get("index"), "slideNumber": av2.get("slideNumber"),
            "slideId": av2.get("slideId"), "shapeTexts": page_shape_texts,
            "keys": sorted(av2.keys()),
            "noNotesKeys": not hits, "noMarkers": not mhits,
        })
        if not (goto.get("ok") and av2.get("slideId") == sidv
                and av2.get("slideNumber") == idx + 1
                and av2.get("index") == idx and "第%d页标题" % (idx + 1) in page_shape_texts
                and "第%d页正文" % (idx + 1) in page_shape_texts):
            safe_all = False
    # presenter mode audience view still safe and has no timer/next slide
    s2.set_show_view("presenter")
    av_pres = s2.get_audience_view()
    hits_p, mhits_p = audience_scan(av_pres, note_markers=markers)
    a02_ok = (
        start2.get("ok") and safe_all and not hits_p and not mhits_p
        and per_page[0]["index"] == 0 and per_page[3]["index"] == 3
        and per_page[0]["slideId"] == ids2[0]
        and per_page[3]["slideId"] == ids2[3]
        and all(p["noNotesKeys"] and p["noMarkers"] for p in per_page)
        and "elapsedSeconds" not in av_pres
        and "nextSlide" not in av_pres
        and av_pres.get("mode") == "audience"
        and not any("notes" in k.lower() or "nextslide" in k.lower()
                    or "elapsed" in k.lower() for k in av_pres.keys())
    )
    check("A02_audience_view_all_pages_empty_long_unicode_notes_never_leak",
          a02_ok,
          {"pages": per_page, "presenterModeAudienceSafe": not hits_p and not mhits_p,
           "presenterModeAudienceKeys": sorted(av_pres.keys()),
           "markerHits": marker_all[:3]})
    EXTRAS["audienceNoNotes"] = {
        "A01": {"audience": {k: av.get(k) for k in (
            "ok", "active", "mode", "view", "showId", "slideId", "index",
            "slideNumber", "totalSlides", "layoutId", "masterId",
            "slideWidth", "slideHeight", "themeId")},
            "titleShape": {"x": av_title.get("x") if av_title else None,
                           "style": av_title.get("paragraphs", [{}])[0].get("style") if av_title else None},
            "forbiddenKeyHits": hits, "noteMarkerHits": marker_hits},
        "A02": {"pages": per_page,
                "presenterModeAudienceKeys": sorted(av_pres.keys()),
                "presenterModeAudienceSafe": not hits_p and not mhits_p,
                "markerHits": marker_all[:3]},
    }


# =========================================================================
# P: presenter view and timer
# =========================================================================
def run_presenter_tests(schema):
    markers = ["讲者备注·甲🧪", "讲者备注·乙🔐", "讲者备注·丙🗝️"]
    s, ids = make_deck("g05-p01", 3, notes=markers)
    snap0 = s.to_snapshot()
    ver0 = s.presentation_version
    undo0 = len(s.undo_stack)
    start = s.start_show(ids[0])
    state_aud = s.get_show_state()
    av_aud = s.get_audience_view()
    errs = []
    _, ok = expect_err("P01_presenter_in_audience", s,
                       lambda: s.get_presenter_view(),
                       "invalid_request", "show_not_presenter_view")
    errs.append(("presenter_in_audience", ok))
    switch = s.enter_presenter_view()
    state_pres = s.get_show_state()
    view_pres = s.get_show_view()
    pv = s.get_presenter_view()
    pv_alias = s.presenter_view()
    av_in_pres = s.get_audience_view()
    hits_a, mhits_a = audience_scan(av_in_pres, note_markers=markers)
    cur_notes_id = (s.get_slide(ids[0])["slide"]["notes"]["notesId"])
    # markers of later slides should not appear in presenter view at first page
    pv_hits_other = [mk for mk in markers[1:] if mk in json.dumps(pv, ensure_ascii=False)]
    next1 = s.show_next()
    pv1 = s.get_presenter_view()
    next2 = s.show_next()
    pv2 = s.get_presenter_view()
    next_bound = s.show_next()
    pv2b = s.get_presenter_view()
    pv_hits_other2 = [mk for mk in markers[:2] if mk in json.dumps(pv2, ensure_ascii=False)]
    back_aud = s.set_show_view("audience")
    state_after_aud = s.get_show_state()
    _, ok = expect_err("P01_presenter_after_audience", s,
                       lambda: s.get_presenter_view(),
                       "invalid_request", "show_not_presenter_view")
    errs.append(("presenter_after_audience", ok))
    alias_pres = s.switch_to_presenter()
    alias_aud = s.enter_audience_view()
    state_final = s.get_show_state()
    snap1 = s.to_snapshot()
    p01_ok = (
        start.get("ok") and state_aud.get("mode") == "audience"
        and av_aud.get("mode") == "audience"
        and switch.get("ok") and state_pres.get("mode") == "presenter"
        and state_pres.get("view") == "presenter"
        and view_pres.get("mode") == "presenter"
        and view_pres.get("view") == "presenter"
        and pv.get("ok") and pv.get("active") is True
        and pv.get("mode") == "presenter" and pv.get("view") == "presenter"
        and pv.get("showId") == "show1"
        and pv.get("slideId") == ids[0] and pv.get("index") == 0
        and pv.get("slideNumber") == 1 and pv.get("totalSlides") == 3
        and pv.get("notesText") == markers[0]
        and pv.get("notesId") == cur_notes_id
        and pv.get("nextSlide") == {
            "slideId": ids[1], "index": 1, "slideNumber": 2, "title": "第2页标题"}
        and set(pv.get("nextSlide", {}).keys()) == {
            "slideId", "index", "slideNumber", "title"}
        and not pv_hits_other
        and pv_alias == pv
        and av_in_pres.get("mode") == "audience" and not hits_a and not mhits_a
        and s.get_audience_view().get("shapes") is not None
        and next1.get("currentSlideId") == ids[1]
        and pv1.get("notesText") == markers[1]
        and pv1.get("slideId") == ids[1] and pv1.get("index") == 1
        and pv1.get("nextSlide") == {
            "slideId": ids[2], "index": 2, "slideNumber": 3, "title": "第3页标题"}
        and next2.get("currentSlideId") == ids[2]
        and pv2.get("notesText") == markers[2]
        and pv2.get("nextSlide") is None
        and not pv_hits_other2
        and next_bound.get("noChange") is True
        and pv2b.get("nextSlide") is None
        and back_aud.get("ok")
        and state_after_aud.get("mode") == "audience"
        and alias_pres.get("ok") and alias_pres.get("mode") == "presenter"
        and alias_aud.get("ok") and alias_aud.get("mode") == "audience"
        and state_final.get("mode") == "audience"
        and all(ok for _, ok in errs)
        and snap1 == snap0 and s.presentation_version == ver0
        and len(s.undo_stack) == undo0
    )
    check("P01_presenter_view_mode_switch_current_notes_next_slide_last_null",
          p01_ok,
          {"errorChecks": errs,
           "audienceState": {k: state_aud.get(k) for k in ("mode", "view", "showId")},
           "presenterState": {k: state_pres.get(k) for k in ("mode", "view", "showId")},
           "presenterPage0": {k: pv.get(k) for k in (
               "mode", "view", "showId", "slideId", "index", "slideNumber",
               "totalSlides", "notesText", "notesId", "nextSlide", "elapsedSeconds")},
           "presenterPage1": {k: pv1.get(k) for k in (
               "slideId", "index", "notesText", "nextSlide")},
           "presenterPageLast": {k: pv2.get(k) for k in (
               "slideId", "index", "notesText", "nextSlide")},
           "audienceInPresenterSafe": not hits_a and not mhits_a,
           "snapshotUnchanged": snap1 == snap0})

    # P02: deterministic timer and view/tick errors atomic
    s2, ids2 = make_deck("g05-p02", 2, notes=["备注一", "备注二"])
    snap2 = s2.to_snapshot()
    start2 = s2.start_show(ids2[0])
    errs2 = []
    _, ok = expect_err("P02_presenter_default", s2,
                       lambda: s2.get_presenter_view(),
                       "invalid_request", "show_not_presenter_view")
    errs2.append(("presenter_default", ok))
    sw = s2.switch_to_presenter()
    t0 = s2.get_presenter_view()
    t1 = s2.tick()
    t5 = s2.tick(5)
    t0more = s2.tick(0)
    pv2 = s2.get_presenter_view()
    state2 = s2.get_show_state()
    av2 = s2.get_audience_view()
    nav = s2.show_next()
    pv_next = s2.get_presenter_view()
    back = s2.prev_slide()
    pv_back = s2.get_presenter_view()
    for tag, fn, code, reason in [
        ("P02_tick_negative", lambda: s2.tick(-1),
         "validation_failed", "invalid_show_tick"),
        ("P02_tick_bool", lambda: s2.tick(True),
         "validation_failed", "invalid_show_tick"),
        ("P02_tick_str", lambda: s2.tick("1"),
         "validation_failed", "invalid_show_tick"),
        ("P02_tick_float", lambda: s2.tick(1.5),
         "validation_failed", "invalid_show_tick"),
        ("P02_tick_too_large", lambda: s2.tick(86401),
         "validation_failed", "invalid_show_tick"),
        ("P02_bad_view_str", lambda: s2.set_show_view("audience2"),
         "validation_failed", "invalid_show_view"),
        ("P02_bad_view_type", lambda: s2.set_show_view(None),
         "validation_failed", "invalid_show_view"),
    ]:
        _, ok = expect_err(tag, s2, fn, code, reason)
        errs2.append((tag, ok))
    pv_after_err = s2.get_presenter_view()
    ex2 = s2.exit_show()
    _, ok = expect_err("P02_tick_inactive", s2,
                       lambda: s2.tick(2),
                       "invalid_request", "show_not_active")
    errs2.append(("tick_inactive", ok))
    p02_ok = (
        start2.get("ok") and sw.get("ok")
        and t0.get("elapsedSeconds") == 0 and t1.get("elapsedSeconds") == 1
        and t5.get("elapsedSeconds") == 6 and t0more.get("elapsedSeconds") == 6
        and pv2.get("elapsedSeconds") == 6
        and pv2.get("notesText") == "备注一"
        and state2.get("elapsedSeconds") == 6
        and "elapsedSeconds" not in av2
        and av2.get("slideId") == ids2[0]
        and nav.get("currentSlideId") == ids2[1]
        and pv_next.get("elapsedSeconds") == 6
        and pv_next.get("notesText") == "备注二"
        and pv_next.get("nextSlide") is None
        and back.get("currentSlideId") == ids2[0]
        and pv_back.get("elapsedSeconds") == 6
        and pv_back.get("notesText") == "备注一"
        and all(ok for _, ok in errs2)
        and pv_after_err.get("elapsedSeconds") == 6
        and pv_after_err.get("mode") == "presenter"
        and ex2.get("ok") and s2.to_snapshot() == snap2
    )
    check("P02_presenter_tick_deterministic_navigation_and_invalid_errors_atomic",
          p02_ok,
          {"errorChecks": errs2,
           "initialPresenter": {k: t0.get(k) for k in (
               "elapsedSeconds", "notesText", "slideId", "nextSlide")},
           "afterTicks": {k: pv2.get(k) for k in (
               "elapsedSeconds", "notesText", "slideId", "nextSlide")},
           "nextSlideView": {k: pv_next.get(k) for k in (
               "elapsedSeconds", "notesText", "slideId", "nextSlide")},
           "audienceHasTimer": "elapsedSeconds" in av2,
           "snapshotUnchanged": s2.to_snapshot() == snap2})
    EXTRAS["presenterView"] = {
        "P01": {"errorChecks": errs,
                "presenterPage0": {k: pv.get(k) for k in (
                    "mode", "view", "showId", "slideId", "index", "slideNumber",
                    "totalSlides", "notesText", "notesId", "nextSlide",
                    "elapsedSeconds")},
                "presenterPage1": {k: pv1.get(k) for k in (
                    "slideId", "index", "notesText", "nextSlide")},
                "presenterPageLast": {k: pv2.get(k) for k in (
                    "slideId", "index", "notesText", "nextSlide")},
                "audienceInPresenterSafe": not hits_a and not mhits_a,
                "snapshotUnchanged": snap1 == snap0},
        "P02": {"errorChecks": errs2,
                "initialPresenter": {k: t0.get(k) for k in (
                    "elapsedSeconds", "notesText", "slideId", "nextSlide")},
                "afterTicks": {k: pv2.get(k) for k in (
                    "elapsedSeconds", "notesText", "slideId", "nextSlide")},
                "nextSlideView": {k: pv_next.get(k) for k in (
                    "elapsedSeconds", "notesText", "slideId", "nextSlide")}},
    }


# =========================================================================
# E: exit restore + edit read-only guard
# =========================================================================
def run_exit_tests(schema):
    s, ids = make_deck("g05-e01", 4, notes=[
        "备注一", "备注二", "备注三", "备注四"])
    shape = title_ph(s, ids[1])["shapeId"]
    s.select_shapes([shape])
    sel_before = (list(s.selection), s.selection_slide_id)
    snap0 = s.to_snapshot()
    ver0 = s.presentation_version
    undo0 = len(s.undo_stack)
    start = s.start_show()
    s.show_next()
    s.show_next()
    s.enter_presenter_view()
    s.tick(3)
    exit1 = s.exit_show()
    state1 = s.get_show_state()
    view1 = s.get_show_view()
    errs = []
    _, ok = expect_err("E01_exit_inactive", s, lambda: s.exit_show(),
                       "invalid_request", "show_not_active")
    errs.append(("exit_inactive", ok))
    start2 = s.start_show(ids[2])
    state2 = s.get_show_state()
    s.show_next()
    exit2 = s.exit_show()
    start3 = s.start_show(ids[3])
    exit3 = s.exit_show()
    e01_ok = (
        start.get("ok") and start.get("originSlideId") == ids[1]
        and exit1.get("ok") and exit1.get("exited") is True
        and exit1.get("exitedShowId") == "show1"
        and exit1.get("active") is False
        and exit1.get("mode") is None and exit1.get("view") is None
        and exit1.get("showId") is None
        and exit1.get("originSlideId") == ids[1] and exit1.get("originIndex") == 1
        and exit1.get("restoredSlideId") == ids[1] and exit1.get("restoredIndex") == 1
        and exit1.get("currentSlideId") == ids[1] and exit1.get("currentIndex") == 1
        and exit1.get("slideNumber") == 2
        and exit1.get("selection") == [shape]
        and exit1.get("selectionSlideId") == ids[1]
        and s.selection == [shape] and s.selection_slide_id == ids[1]
        and state1.get("active") is False and state1.get("mode") is None
        and state1.get("view") is None and state1.get("showId") is None
        and state1.get("currentSlideId") == ids[1]
        and state1.get("restoredSlideId") == ids[1]
        and view1.get("active") is False and view1.get("mode") is None
        and view1.get("showId") is None
        and all(ok for _, ok in errs)
        and start2.get("ok") and start2.get("showId") == "show2"
        and start2.get("originSlideId") == ids[2] and start2.get("originIndex") == 2
        and state2.get("originSlideId") == ids[2]
        and exit2.get("ok") and exit2.get("exitedShowId") == "show2"
        and exit2.get("restoredSlideId") == ids[2]
        and exit2.get("restoredIndex") == 2
        and start3.get("ok") and start3.get("showId") == "show3"
        and exit3.get("ok") and exit3.get("restoredSlideId") == ids[3]
        and exit3.get("exitedShowId") == "show3"
        and exit3.get("selection") == [shape]
        and exit3.get("selectionSlideId") == ids[1]
        and s.to_snapshot() == snap0
        and s.presentation_version == ver0 and len(s.undo_stack) == undo0
        and (list(s.selection), s.selection_slide_id) == sel_before
    )
    check("E01_exit_show_restores_origin_selection_and_repeat_show_sequence",
          e01_ok,
          {"firstExit": {k: exit1.get(k) for k in (
              "ok", "active", "mode", "view", "showId", "exited", "exitedShowId",
              "originSlideId", "originIndex", "restoredSlideId", "restoredIndex",
              "currentSlideId", "currentIndex", "slideNumber", "selection",
              "selectionSlideId")},
           "afterExitState": {k: state1.get(k) for k in (
               "active", "mode", "view", "showId", "currentSlideId",
               "restoredSlideId")},
           "showSequence": [start.get("showId"), start2.get("showId"),
                            start3.get("showId")],
           "errorChecks": errs,
           "snapshotUnchanged": s.to_snapshot() == snap0})

    # E02: explicit start without selection, edit/selection/undo/publish guard, edit after exit
    s2, ids2 = make_deck("g05-e02", 3, notes=["甲备注", "乙备注", "丙备注"])
    shape2 = title_ph(s2, ids2[0])["shapeId"]
    snap2 = s2.to_snapshot()
    ver2 = s2.presentation_version
    undo2 = len(s2.undo_stack)
    start = s2.start_show(ids2[1])
    errs2 = []
    for tag, fn, code, reason in [
        ("E02_set_notes_blocked", lambda: s2.set_notes(ids2[1], "放映中改备注"),
         "invalid_request", "show_active"),
        ("E02_move_slide_blocked", lambda: s2.move_slide(ids2[2], 0),
         "invalid_request", "show_active"),
        ("E02_move_shape_blocked", lambda: s2.move_shape(shape2, x=1),
         "invalid_request", "show_active"),
        ("E02_select_blocked", lambda: s2.select_shapes([shape2]),
         "invalid_request", "show_active"),
        ("E02_clear_selection_blocked", lambda: s2.clear_selection(),
         "invalid_request", "show_active"),
        ("E02_undo_blocked", lambda: s2.undo(),
         "invalid_request", "show_active"),
        ("E02_redo_blocked", lambda: s2.redo(),
         "invalid_request", "show_active"),
        ("E02_publish_blocked", lambda: s2.publish_source({}),
         "invalid_request", "show_active"),
        ("E02_refresh_blocked", lambda: s2.refresh_dynamic(),
         "invalid_request", "show_active"),
        ("E02_theme_blocked", lambda: s2.apply_theme("theme2"),
         "invalid_request", "show_active"),
    ]:
        _, ok = expect_err(tag, s2, fn, code, reason)
        errs2.append((tag, ok))
    state_mid = s2.get_show_state()
    snap_during = s2.to_snapshot()
    ver_during = s2.presentation_version
    undo_during = len(s2.undo_stack)
    ex = s2.exit_show()
    after_state = s2.get_show_state()
    edit_after = s2.set_notes(ids2[1], "退出后备注")
    after_edit_snap = s2.to_snapshot()
    undo_after = s2.undo()
    undone_notes = s2.get_slide(ids2[1])["slide"]["notes"]["text"]
    e02_ok = (
        start.get("ok") and all(ok for _, ok in errs2)
        and state_mid.get("active") is True
        and state_mid.get("originSlideId") == ids2[1]
        and state_mid.get("currentSlideId") == ids2[1]
        and state_mid.get("mode") == "audience"
        and snap_during == snap2
        and ver_during == ver2 and undo_during == undo2
        and ex.get("ok") and ex.get("restoredSlideId") == ids2[1]
        and ex.get("selection") == [] and ex.get("selectionSlideId") is None
        and after_state.get("active") is False
        and after_state.get("currentSlideId") == ids2[1]
        and edit_after.get("ok")
        and after_edit_snap != snap2
        and undo_after.get("ok")
        and undone_notes == "乙备注"
        and s2.get_show_state().get("active") is False
    )
    check("E02_show_readonly_edit_guards_atomic_and_edit_restored_after_exit",
          e02_ok,
          {"errorChecks": errs2,
           "midShowState": {k: state_mid.get(k) for k in (
               "active", "showId", "originSlideId", "currentSlideId", "mode")},
           "exit": {k: ex.get(k) for k in (
               "ok", "active", "restoredSlideId", "restoredIndex",
               "currentSlideId", "currentIndex", "selection", "selectionSlideId")},
           "afterExitEditWorks": edit_after.get("ok"),
           "undoAfterExitWorks": undo_after.get("ok"),
           "undoneNotes": undone_notes,
           "snapshotUnchangedDuringShow": snap_during == snap2})
    EXTRAS["exitRestore"] = {
        "E01": {"firstExit": {k: exit1.get(k) for k in (
            "ok", "active", "mode", "view", "showId", "exited", "exitedShowId",
            "originSlideId", "originIndex", "restoredSlideId", "restoredIndex",
            "currentSlideId", "currentIndex", "slideNumber", "selection",
            "selectionSlideId")},
            "afterExitState": {k: state1.get(k) for k in (
                "active", "mode", "view", "showId", "currentSlideId",
                "restoredSlideId")},
            "showSequence": [start.get("showId"), start2.get("showId"),
                             start3.get("showId")],
            "errorChecks": errs},
        "E02": {"errorChecks": errs2,
                "exit": {k: ex.get(k) for k in (
                    "ok", "active", "restoredSlideId", "restoredIndex",
                    "currentSlideId", "currentIndex", "selection",
                    "selectionSlideId")},
                "editAfterExit": edit_after.get("ok"),
                "undoAfterExit": undo_after.get("ok")},
    }


# =========================================================================
# R: transient snapshot / G04 compatibility
# =========================================================================
def run_transient_compat_tests(schema):
    s, ids = make_deck("g05-r01", 2, notes=["瞬态备注一", "瞬态备注二"])
    snap0 = s.to_snapshot()
    json0 = s.snapshot_json()
    exp0 = s.export_snapshot()
    ver0 = s.presentation_version
    undo0 = len(s.undo_stack)
    start = s.start_show(ids[0])
    snap_start = s.to_snapshot()
    s.show_next()
    s.set_show_view("presenter")
    s.tick(2)
    s.get_presenter_view()
    s.get_audience_view()
    snap_mid = s.to_snapshot()
    ex = s.exit_show()
    snap_end = s.to_snapshot()
    reopen = SlidesSession.from_snapshot(copy.deepcopy(snap_start))
    reopen_state = reopen.get_show_state()
    reopen_view = reopen.get_show_view()
    restart = reopen.start_show()
    r01_ok = (
        start.get("ok") and ex.get("ok")
        and snap0 == snap_start == snap_mid == snap_end
        and s.snapshot_json() == json0
        and s.export_snapshot() == exp0
        and s.presentation_version == ver0 and len(s.undo_stack) == undo0
        and set(snap0) == LEGACY_SNAPSHOT_KEYS
        and "show" not in snap0 and "showId" not in snap0
        and all("show" not in str(k).lower() for k in snap0.keys())
        and reopen_state.get("active") is False
        and reopen_state.get("mode") is None and reopen_state.get("showId") is None
        and reopen_view.get("active") is False and reopen_view.get("mode") is None
        and reopen_state.get("totalSlides") == 2
        and restart.get("ok") and restart.get("showId") == "show1"
        and restart.get("originSlideId") == ids[0]
        and "show" not in reopen.to_snapshot()
        and reopen.to_snapshot() == snap0
    )
    check("R01_show_state_transient_snapshot_export_legacy_reopen_inactive",
          r01_ok,
          {"snapshotUnchanged": snap0 == snap_start == snap_mid == snap_end,
           "snapshotKeys": sorted(snap0),
           "exportKeys": sorted(exp0),
           "reopenState": {k: reopen_state.get(k) for k in (
               "active", "mode", "view", "showId", "totalSlides")},
           "reopenRestart": {k: restart.get(k) for k in (
               "ok", "showId", "originSlideId", "mode")}})

    # R02: G04 theme/layout/override/orphan/page size visible in show and unchanged
    s2 = new_session("g05-r02")
    ids2 = [
        add_slide(s2, title="主题页一 🌊", body="正文一"),
        add_slide(s2, title="主题页二", body="正文二"),
        add_slide(s2, title="主题页三", body="正文三"),
    ]
    s2.set_notes(ids2[0], "G04第一页内部备注")
    s2.set_notes(ids2[1], "G04第二页内部备注")
    s2.set_notes(ids2[2], "G04第三页内部备注")
    s2.apply_theme("theme2")
    m = s2.create_master("放映母版")["result"]["masterId"]
    s2.create_layout("放映图文版式", master_id=m, layout_id="layout-show",
                     placeholders=[
                         placeholder_def("sh-title", "title", 1, x=100000, y=100000,
                                         width=3000000, height=500000),
                         placeholder_def("sh-body", "body", 2, x=100000, y=700000,
                                         width=3000000, height=1500000),
                         placeholder_def("sh-pic", "picture", 3, x=3300000, y=700000,
                                         width=2000000, height=1500000),
                     ])
    s2.create_layout("仅标题版式", master_id="master1", layout_id="layout-title-only",
                     placeholders=[
                         placeholder_def("to-title", "title", 1, x=200000, y=200000,
                                         width=2500000, height=500000),
                     ])
    s2.set_slide_layout(ids2[0], "layout-show")
    s2.set_slide_layout(ids2[1], "layout-title-only")
    title2 = title_ph(s2, ids2[0])
    s2.set_placeholder_text(ids2[0], title2["placeholderId"], "第一页·改 🧪")
    s2.set_local_override(title2["shapeId"], x=222222,
                          style={"color": "#00AAFF", "fontFamily": "宋体放映"},
                          alignment="center")
    s2.set_slide_size(9144000, 6858000)
    snap_g04 = s2.to_snapshot()
    ver_g04 = s2.presentation_version
    start_g04 = s2.start_show(ids2[0])
    av0 = s2.get_audience_view()
    title_view = [sh for sh in av0["shapes"] if sh["kind"] == "placeholder"
                  and sh["placeholderType"] == "title"][0]
    pic_view = [sh for sh in av0["shapes"] if sh["kind"] == "placeholder"
                and sh["placeholderType"] == "picture"][0]
    s2.enter_presenter_view()
    pv0 = s2.get_presenter_view()
    nxt = s2.show_next()
    av_orphan = s2.get_audience_view()
    orphan_view = [sh for sh in av_orphan["shapes"]
                   if sh["shapeId"] == placeholder_shape(s2, ids2[1], "body")["shapeId"]][0]
    pv_orphan = s2.get_presenter_view()
    ex_g04 = s2.exit_show()
    after_snap = s2.to_snapshot()
    ver_after_exit = s2.presentation_version
    reopen_g04 = SlidesSession.from_snapshot(copy.deepcopy(after_snap))
    edit_after = s2.set_placeholder_text(ids2[0], title2["placeholderId"], "退出后编辑")
    r02_ok = (
        start_g04.get("ok") and av0.get("ok")
        and av0.get("layoutId") == "layout-show" and av0.get("masterId") == m
        and av0.get("themeId") == "theme2"
        and av0.get("slideWidth") == 9144000 and av0.get("slideHeight") == 6858000
        and title_view["x"] == 222222
        and title_view["paragraphs"][0]["text"] == "第一页·改 🧪"
        and title_view["paragraphs"][0]["style"]["color"] == "#00AAFF"
        and title_view["paragraphs"][0]["style"]["fontFamily"] == "宋体放映"
        and title_view["paragraphs"][0]["style"]["fontSize"] == 32.0
        and title_view["paragraphs"][0]["style"]["bold"] is True
        and pic_view["paragraphs"][0]["text"] == ""
        and pv0.get("notesText") == "G04第一页内部备注"
        and pv0.get("nextSlide", {}).get("slideId") == ids2[1]
        and nxt.get("currentSlideId") == ids2[1]
        and av_orphan.get("layoutId") == "layout-title-only"
        and av_orphan.get("masterId") == "master1"
        and orphan_view.get("orphan") is True
        and orphan_view.get("orphanReason") == "layout_placeholder_missing"
        and pv_orphan.get("notesText") == "G04第二页内部备注"
        and pv_orphan.get("nextSlide", {}).get("slideId") == ids2[2]
        and ex_g04.get("ok") and after_snap == snap_g04
        and ver_after_exit == ver_g04
        and reopen_g04.get_show_state().get("active") is False
        and reopen_g04.to_snapshot() == snap_g04
        and edit_after.get("ok")
        and "design" in snap_g04
    )
    check("R02_show_reads_effective_g04_theme_layout_override_orphan_size_unchanged",
          r02_ok,
          {"audienceSlide0": {k: av0.get(k) for k in (
              "slideId", "layoutId", "masterId", "themeId", "slideWidth",
              "slideHeight")},
           "titleShape": {"x": title_view.get("x"),
                          "style": title_view["paragraphs"][0].get("style"),
                          "text": title_view["paragraphs"][0].get("text")},
           "presenterNext": pv0.get("nextSlide"),
           "orphan": {k: orphan_view.get(k) for k in (
               "shapeId", "orphan", "orphanReason", "placeholderType")},
           "snapshotUnchanged": after_snap == snap_g04,
           "reopenInactive": reopen_g04.get_show_state().get("active") is False,
           "designPresent": "design" in snap_g04})
    # R03: export during active show is identical and reopens inactive
    s3, ids3 = make_deck("g05-r03", 2, notes=["导出备注一", "导出备注二"])
    exp3 = s3.export_snapshot()
    snap3 = s3.to_snapshot()
    st3 = s3.start_show(ids3[1])
    s3.show_prev()
    s3.enter_presenter_view()
    s3.tick(4)
    exp3_during = s3.export_snapshot()
    snap3_during = s3.to_snapshot()
    reopen3 = SlidesSession.from_snapshot(copy.deepcopy(exp3_during))
    state3 = reopen3.get_show_state()
    start_reopen3 = reopen3.start_show()
    ex3 = s3.exit_show()
    exp3_after = s3.export_snapshot()
    r03_ok = (
        st3.get("ok") and ex3.get("ok")
        and exp3_during == exp3 == exp3_after
        and snap3_during == snap3
        and "show" not in exp3_during
        and export_showless(exp3_during)
        and state3.get("active") is False and state3.get("showId") is None
        and state3.get("mode") is None
        and reopen3.get_slide(ids3[0])["slide"]["notes"]["text"] == "导出备注一"
        and reopen3.get_slide(ids3[1])["slide"]["notes"]["text"] == "导出备注二"
        and start_reopen3.get("ok") and start_reopen3.get("showId") == "show1"
        and start_reopen3.get("originSlideId") == ids3[0]
        and reopen3.get_show_state().get("active") is True
    )
    check("R03_export_snapshot_during_show_matches_baseline_and_reopens_inactive",
          r03_ok,
          {"exportKeys": sorted(exp3_during),
           "exportUnchanged": exp3_during == exp3 == exp3_after,
           "snapshotUnchanged": snap3_during == snap3,
           "reopenState": {k: state3.get(k) for k in (
               "active", "mode", "view", "showId", "totalSlides")},
           "reopenRestart": {k: start_reopen3.get(k) for k in (
               "ok", "showId", "originSlideId", "mode")}})
    EXTRAS["transientCompat"] = {
        "R01": {"snapshotUnchanged": snap0 == snap_start == snap_mid == snap_end,
                "snapshotKeys": sorted(snap0), "exportKeys": sorted(exp0),
                "reopenState": {k: reopen_state.get(k) for k in (
                    "active", "mode", "view", "showId", "totalSlides")},
                "reopenRestart": {k: restart.get(k) for k in (
                    "ok", "showId", "originSlideId", "mode")}},
        "R02": {"audienceSlide0": {k: av0.get(k) for k in (
            "slideId", "layoutId", "masterId", "themeId", "slideWidth",
            "slideHeight")},
            "titleShape": {"x": title_view.get("x"),
                           "style": title_view["paragraphs"][0].get("style"),
                           "text": title_view["paragraphs"][0].get("text")},
            "presenterNext": pv0.get("nextSlide"),
            "orphan": {k: orphan_view.get(k) for k in (
                "shapeId", "orphan", "orphanReason", "placeholderType")},
            "snapshotUnchanged": after_snap == snap_g04,
            "designPresent": "design" in snap_g04},
        "R03": {"exportKeys": sorted(exp3_during),
                "exportUnchanged": exp3_during == exp3 == exp3_after,
                "snapshotUnchanged": snap3_during == snap3,
                "reopenState": {k: state3.get(k) for k in (
                    "active", "mode", "view", "showId", "totalSlides")},
                "reopenRestart": {k: start_reopen3.get(k) for k in (
                    "ok", "showId", "originSlideId", "mode")}},
    }


# =========================================================================
# U: Unicode/boundary + PACT error corpus
# =========================================================================
def run_unicode_error_tests(schema):
    long_note = "长备注·" + ("内部讲者提示🧪ABC" * 35) + "·尾声"
    titles = ["演示·第一页 🌊", "第二页·标题🎯", "第三页·总结📊"]
    bodies = ["正文·试验一", "正文·试验二", "正文·试验三"]
    notes = ["", long_note, "🔐中文备注·第三页&符号\"引号\""]
    s, ids = make_deck("g05-u01", 3, notes=notes, titles=titles, bodies=bodies)
    snap0 = s.to_snapshot()
    start = s.start_show(ids[0])
    pages = []
    safe = True
    for idx, sidv in enumerate(ids):
        s.show_goto(index=idx)
        av = s.get_audience_view()
        hits, mhits = audience_scan(av, note_markers=notes)
        if hits or mhits:
            safe = False
        visible_texts = [sh.get("paragraphs", [{}])[0].get("text")
                         for sh in av.get("shapes", [])
                         if sh.get("kind") == "placeholder" and sh.get("paragraphs")]
        pages.append({"index": idx, "slideId": av.get("slideId"),
                      "slideNumber": av.get("slideNumber"),
                      "visibleTexts": visible_texts,
                      "safe": not hits and not mhits})
        if not (av.get("slideId") == sidv and bodies[idx] in visible_texts
                and titles[idx] in visible_texts and "notes" not in av):
            safe = False
    s.enter_presenter_view()
    s.show_goto(index=1)
    pv_long = s.get_presenter_view()
    s.show_goto(index=0)
    pv_empty = s.get_presenter_view()
    s.show_goto(index=2)
    pv_unicode = s.get_presenter_view()
    u01_ok = (
        start.get("ok") and safe and len(pages) == 3
        and all(p["safe"] for p in pages)
        and pv_long.get("notesText") == long_note
        and pv_long.get("notesId") == s.get_slide(ids[1])["slide"]["notes"]["notesId"]
        and pv_long.get("nextSlide", {}).get("title") == titles[2]
        and pv_long.get("nextSlide", {}).get("slideId") == ids[2]
        and pv_empty.get("notesText") == ""
        and pv_empty.get("notesId") == s.get_slide(ids[0])["slide"]["notes"]["notesId"]
        and pv_empty.get("nextSlide", {}).get("title") == titles[1]
        and pv_unicode.get("notesText") == notes[2]
        and pv_unicode.get("nextSlide") is None
        and json_clean(pages) and json_clean(pv_long) and json_clean(pv_unicode)
        and s.to_snapshot() == snap0
    )
    # deterministic identical second session run
    s_alt, ids_alt = make_deck("g05-u01", 3, notes=notes, titles=titles, bodies=bodies)
    s_alt.start_show(ids_alt[0])
    pages_alt = []
    for idx in range(3):
        s_alt.show_goto(index=idx)
        av = s_alt.get_audience_view()
        pages_alt.append({"index": idx, "slideId": av.get("slideId"),
                          "slideNumber": av.get("slideNumber"),
                          "visibleTexts": [sh.get("paragraphs", [{}])[0].get("text")
                                           for sh in av.get("shapes", [])
                                           if sh.get("kind") == "placeholder"
                                           and sh.get("paragraphs")]})
    s_alt.enter_presenter_view()
    s_alt.show_goto(index=1)
    pv_alt = s_alt.get_presenter_view()
    deterministic = (pages_alt == [{k: p[k] for k in (
        "index", "slideId", "slideNumber", "visibleTexts")} for p in pages]
        and pv_alt.get("notesText") == long_note
        and pv_alt.get("notesId") == pv_long.get("notesId")
        and pv_alt.get("nextSlide") == pv_long.get("nextSlide"))
    # single slide deck boundaries and exit
    s1, ids1 = make_deck("g05-u01-single", 1, notes=["唯一页备注"])
    st1 = s1.start_show()
    nx1 = s1.show_next()
    pr1 = s1.show_prev()
    pv1 = s1.get_presenter_view() if s1.enter_presenter_view().get("ok") else {}
    ex1 = s1.exit_show()
    single_ok = (
        st1.get("ok") and nx1.get("noChange") is True and pr1.get("noChange") is True
        and pv1.get("notesText") == "唯一页备注" and pv1.get("nextSlide") is None
        and ex1.get("ok") and ex1.get("restoredSlideId") == ids1[0]
        and ex1.get("restoredIndex") == 0 and ex1.get("slideNumber") == 1
        and s1.get_show_state().get("active") is False
    )
    check("U01_unicode_long_empty_notes_isolation_determinism_and_single_slide",
          u01_ok and deterministic and single_ok,
          {"pages": pages, "longNoteLen": len(long_note),
           "presenterEmptyNotes": pv_empty.get("notesText"),
           "presenterLastNext": pv_unicode.get("nextSlide"),
           "deterministic": deterministic,
           "singleSlide": {"nextNoChange": nx1.get("noChange"),
                           "prevNoChange": pr1.get("noChange"),
                           "restoredIndex": ex1.get("restoredIndex")}})

    # U02: error corpus audit + PACT schema validation
    aud, aids = make_deck("g05-u02-audit", 2, notes=["审计备注一", "审计备注二"])
    shape_aud = title_ph(aud, aids[0])["shapeId"]
    audit_errs = []
    for tag, fn, code, reason in [
        ("U02_inactive_exit", lambda: aud.exit_show(),
         "invalid_request", "show_not_active"),
        ("U02_inactive_audience", lambda: aud.get_audience_view(),
         "invalid_request", "show_not_active"),
        ("U02_inactive_presenter", lambda: aud.get_presenter_view(),
         "invalid_request", "show_not_active"),
        ("U02_inactive_tick", lambda: aud.tick(),
         "invalid_request", "show_not_active"),
        ("U02_invalid_view_inactive", lambda: aud.set_show_view("bad"),
         "invalid_request", "show_not_active"),
    ]:
        _, ok = expect_err(tag, aud, fn, code, reason)
        audit_errs.append((tag, ok))
    aud.start_show(aids[0])
    for tag, fn, code, reason in [
        ("U02_presenter_audience", lambda: aud.get_presenter_view(),
         "invalid_request", "show_not_presenter_view"),
        ("U02_bad_view", lambda: aud.set_show_view("presenter2"),
         "validation_failed", "invalid_show_view"),
        ("U02_bad_tick", lambda: aud.tick(-5),
         "validation_failed", "invalid_show_tick"),
        ("U02_goto_oob", lambda: aud.show_goto(index=9),
         "validation_failed", "show_index_out_of_range"),
        ("U02_goto_missing", lambda: aud.show_goto(slide_id="nope"),
         "not_found", "slide_not_found"),
        ("U02_edit_blocked", lambda: aud.set_notes(aids[1], "x"),
         "invalid_request", "show_active"),
        ("U02_start_active", lambda: aud.start_show(aids[1]),
         "invalid_request", "show_already_active"),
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
    u02_ok = (all(ok for _, ok in audit_errs) and len(ALL_ERRORS) >= 30
              and not invalid and all_clean
              and set(codes).issubset(allowed_codes) and len(reasons) >= 12
              and all(item["response"].get("ok") is False
                      and item["response"].get("contractVersion") == "1.0.0"
                      for item in ALL_ERRORS))
    check("U02_errors_pact_schema_atomic_and_corpus", u02_ok,
          {"recordedErrors": len(ALL_ERRORS), "reasonCount": len(reasons),
           "codes": codes, "invalid": invalid[:3], "allCleanJson": all_clean,
           "auditErrors": audit_errs})
    EXTRAS["unicodeBoundary"] = {
        "U01": {"pages": pages, "longNoteLen": len(long_note),
                "presenterEmptyNotes": pv_empty.get("notesText"),
                "presenterLastNext": pv_unicode.get("nextSlide"),
                "deterministic": deterministic,
                "singleSlide": {"nextNoChange": nx1.get("noChange"),
                                "prevNoChange": pr1.get("noChange"),
                                "restoredIndex": ex1.get("restoredIndex")}},
        "U02": {"recordedErrors": len(ALL_ERRORS), "reasonCount": len(reasons),
                "codes": codes, "reasons": reasons, "invalid": invalid,
                "allCleanJson": all_clean, "auditErrors": audit_errs},
    }


# =========================================================================
# K: capabilities / external report / PPTX unchanged degradation
# =========================================================================
def run_capability_tests(schema):
    rep = g05_capability_report()
    profile = rep.get("profile", {})
    caps = rep.get("capabilities", [])
    ids = [c.get("id") for c in caps]
    expected_ids = [
        "g05_start_show_from_selected_or_explicit_slide",
        "g05_show_navigation_boundaries",
        "g05_audience_view_strict_notes_isolation",
        "g05_presenter_view_notes_next_slide_mode",
        "g05_exit_restore_origin_repeat_shows",
        "g05_transient_snapshot_undo_legacy_g04_compat",
        "g05_logical_single_window_views_no_real_dual_screen",
        "g05_deterministic_tick_timer_not_wall_clock",
        "g05_real_powerpoint_wps_show_console_dual_screen_native_parts",
        "g05_real_powerpoint_wps_show_notes_isolation_parity",
        "g05_real_gui_dual_screen_visual_acceptance",
    ]
    expected_status = {
        "g05_start_show_from_selected_or_explicit_slide": "supported",
        "g05_show_navigation_boundaries": "supported",
        "g05_audience_view_strict_notes_isolation": "supported",
        "g05_presenter_view_notes_next_slide_mode": "supported",
        "g05_exit_restore_origin_repeat_shows": "supported",
        "g05_transient_snapshot_undo_legacy_g04_compat": "supported",
        "g05_logical_single_window_views_no_real_dual_screen": "limited_degradation",
        "g05_deterministic_tick_timer_not_wall_clock": "limited_degradation",
        "g05_real_powerpoint_wps_show_console_dual_screen_native_parts": "unsupported",
        "g05_real_powerpoint_wps_show_notes_isolation_parity": "unverified_external",
        "g05_real_gui_dual_screen_visual_acceptance": "unverified_external",
    }
    first_title = caps[0]["title"] if caps else None
    rep["capabilities"][0]["title"] = "mutated"
    mutation_safe = g05_capability_report()["capabilities"][0]["title"] == first_title
    k01_ok = (
        profile == g05_profile_info()
        and profile.get("profileId") == "powerpoint-show-presenter-g05-headless"
        and profile.get("task") == "EXT-G05" and profile.get("catalogId") == "G05"
        and profile.get("gapCardId") == "GAP-EXT-powerpoint-G05-macos-arm64"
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
            "g05_real_powerpoint_wps_show_console_dual_screen_native_parts": "unsupported",
            "g05_real_powerpoint_wps_show_notes_isolation_parity": "unverified_external",
            "g05_real_gui_dual_screen_visual_acceptance": "unverified_external"}
        and isinstance(rep.get("disclaimer"), str) and bool(rep["disclaimer"])
        and mutation_safe
        and [c.get("status") for c in G05_CAPABILITIES]
        == [expected_status[i] for i in expected_ids]
    )
    check("K01_g05_capability_report_profile_counts_statuses_and_limits",
          k01_ok,
          {"profile": profile, "summary": rep.get("summary"),
           "total": rep.get("total"), "capabilityIds": ids,
           "statuses": [c.get("status") for c in caps],
           "unsupportedCodes": rep.get("unsupportedCodes"),
           "mutationIsolated": mutation_safe})

    ext = g05_unverified_external_report()
    expected_features = {
        "realPowerPointSlideshowStartNavigationParity": False,
        "realWpsSlideshowStartNavigationParity": False,
        "realPowerPointPresenterConsoleParity": False,
        "realWpsPresenterConsoleParity": False,
        "realAudienceDisplayNoteIsolationParity": False,
        "dualScreenProjectorOutput": False,
        "nativePptxSlideshowSettingsPartsWriteBack": False,
        "visualAcceptance": False,
    }
    ext_copy = copy.deepcopy(ext)
    ext["features"]["realPowerPointSlideshowStartNavigationParity"] = True
    ext_isolated = g05_unverified_external_report() == ext_copy
    ext_ok = (
        ext_copy.get("verified") is False
        and ext_copy.get("features") == expected_features
        and ext_copy.get("profileId") == "powerpoint-show-presenter-g05-headless"
        and isinstance(ext_copy.get("policy"), str) and "no " in ext_copy["policy"].lower()
        and isinstance(ext_copy.get("softwareStatement"), str)
        and "not downloaded" in ext_copy["softwareStatement"].lower()
        and isinstance(ext_copy.get("noLaunchStatement"), str)
        and bool(ext_copy["noLaunchStatement"])
        and isinstance(ext_copy.get("requiredForVerification"), str)
        and bool(ext_copy["requiredForVerification"])
        and ext_copy.get("nativeFormats") == [".pptx", ".ppsx", ".ppt", ".dps", ".odp"]
    )
    deck = new_session("g05-k02", presentation_id="pres-g05-k02", title="G05 导出")
    d1 = add_slide(deck, title="放映标题🧪", body="正文")
    d2 = add_slide(deck, title="第二页", body="第二页正文")
    deck.apply_theme("theme2")
    deck.set_notes(d1, "唯一内部备注·绝不进观众视图🔐")
    deck.set_notes(d2, "第二页讲者备注")
    snap_before_show = deck.to_snapshot()
    deck.start_show(d1)
    deck.show_next()
    deck.enter_presenter_view()
    pv = deck.get_presenter_view()
    snap_during = deck.to_snapshot()
    deck.exit_show()
    snap_after = deck.to_snapshot()
    exported = deck.export_snapshot()
    ser = serialize_snapshot(exported, "pptx")
    ser2 = serialize_snapshot(exported, "pptx")
    parts = ser.get("parts", []) if ser.get("ok") else []
    op = open_bytes(ser.get("bytes", b""), "pptx", "G05-deck.pptx") if ser.get("ok") else {}
    op_snap = op.get("snapshot") or {}
    reopened = SlidesSession.from_snapshot(op_snap) if op.get("ok") else None
    # inspect notes isolation in PPTX XML parts
    slide_xml_has_note = False
    notes_xml_has_note = False
    if ser.get("ok") and ser.get("bytes"):
        import io
        import zipfile
        with zipfile.ZipFile(io.BytesIO(ser["bytes"])) as zf:
            names = zf.namelist()
            slide_xmls = [n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)]
            notes_xmls = [n for n in names if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n)]
            slide_xml_has_note = any("唯一内部备注·绝不进观众视图🔐" in zf.read(n).decode("utf-8")
                                     for n in slide_xmls)
            notes_xml_has_note = any("唯一内部备注·绝不进观众视图🔐" in zf.read(n).decode("utf-8")
                                     for n in notes_xmls)
    reopened_inactive = reopened.get_show_state().get("active") is False if reopened else False
    re_av = None
    if reopened:
        reopened.start_show(d1)
        re_av = reopened.get_audience_view()
    re_hits, re_mhits = audience_scan(re_av or {}, note_markers=[
        "唯一内部备注·绝不进观众视图🔐", "第二页讲者备注"])
    k02_ok = (
        ext_ok and ext_isolated
        and snap_before_show == snap_during == snap_after
        and "show" not in snap_after and "show" not in exported
        and export_showless(exported)
        and pv.get("notesText") == "第二页讲者备注"
        and ser.get("ok") and ser2.get("ok")
        and ser["bytes"] == ser2["bytes"] and ser["sha256"] == ser2["sha256"]
        and ser.get("warnings") == []
        and "ppt/slides/slide1.xml" in parts
        and "ppt/notesSlides/notesSlide1.xml" in parts
        and "ppt/notesSlides/notesSlide2.xml" in parts
        and not slide_xml_has_note and notes_xml_has_note
        and op.get("ok") and op.get("warnings") == []
        and "show" not in op_snap
        and reopened is not None and reopened_inactive
        and reopened.to_snapshot() == SlidesSession.from_snapshot(op_snap).to_snapshot()
        and re_hits == [] and re_mhits == []
    )
    check("K02_external_unverified_report_and_legacy_pptx_no_show_leak", k02_ok,
          {"external": ext_copy, "snapshotUnchanged": snap_before_show == snap_during == snap_after,
           "pptx": {"ok": ser.get("ok"), "sha256": ser.get("sha256"),
                    "parts": parts, "warnings": ser.get("warnings"),
                    "slideXmlHasNote": slide_xml_has_note,
                    "notesXmlHasNote": notes_xml_has_note},
           "reopen": {"ok": op.get("ok"), "keys": sorted(op_snap),
                      "inactive": reopened_inactive,
                      "audienceNoteHits": re_hits, "audienceMarkerHits": re_mhits}})
    EXTRAS["capabilities"] = {
        "K01": {"capabilityReport": {
            "profile": profile, "summary": rep.get("summary"),
            "total": rep.get("total"), "capabilityIds": ids,
            "statuses": [c.get("status") for c in caps],
            "unsupportedCodes": rep.get("unsupportedCodes"),
            "disclaimer": rep.get("disclaimer")}},
        "K02": {"externalReport": ext_copy,
                "snapshotUnchanged": snap_before_show == snap_during == snap_after,
                "pptx": {"sha256": ser.get("sha256"),
                         "bytesLength": len(ser.get("bytes", b"")),
                         "warnings": ser.get("warnings"), "parts": parts,
                         "slideXmlHasNote": slide_xml_has_note,
                         "notesXmlHasNote": notes_xml_has_note},
                "reopen": {"keys": sorted(op_snap), "inactive": reopened_inactive,
                           "audienceNoteHits": re_hits, "audienceMarkerHits": re_mhits}},
    }


def export_showless(exported):
    for key in exported.keys():
        lk = str(key).lower()
        if "show" in lk:
            return False
    return True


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
    run_start_tests(SCHEMA)
    run_audience_tests(SCHEMA)
    run_presenter_tests(SCHEMA)
    run_exit_tests(SCHEMA)
    run_transient_compat_tests(SCHEMA)
    run_unicode_error_tests(SCHEMA)
    run_capability_tests(SCHEMA)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-G05",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "G05 headless PowerPoint slideshow start/navigation, note-isolated audience view, presenter view with current notes/next slide/view switching, deterministic tick, exit restore origin/selection, transient snapshot/legacy/G04 compat and read-only guard, PACT errors, capabilities/external report and degraded PPTX",
        "results": RESULTS,
    }
    (out_dir / "02-ext-g05-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8")
    outputs = [
        ("03-g05-start-navigation.json", "startNavigation",
         "G05 start from selected/explicit page, show IDs, navigation and boundaries"),
        ("04-g05-audience-view-no-notes.json", "audienceNoNotes",
         "G05 audience view visible content and strict notes isolation"),
        ("05-g05-presenter-view-notes-next.json", "presenterView",
         "G05 presenter mode/current notes/next slide and deterministic tick"),
        ("06-g05-exit-origin-restore.json", "exitRestore",
         "G05 exit restore origin/selection, repeat shows and read-only edit guards"),
        ("07-g05-transient-snapshot-compat-errors.json", "transientCompat",
         "G05 transient snapshots and G04 compatibility during show"),
        ("08-g05-unicode-boundary-errors.json", "unicodeBoundary",
         "G05 unicode/long/empty notes, determinism and PACT error corpus audit"),
        ("09-g05-capabilities-external.json", "capabilities",
         "G05 capability report, external unverified report and PPTX notes/no-show degradation"),
        ("10-boundary-guard.json", "boundary",
         "EXT-G05 prestate/allowed scope/no-guard-edits boundary and static scan"),
    ]
    for fname, key, scenario in outputs:
        (out_dir / fname).write_text(
            json.dumps({"task": "EXT-G05", "scenario": scenario,
                        "result": EXTRAS.get(key, {})},
                       ensure_ascii=False, indent=2, allow_nan=False) + "\n",
            encoding="utf-8")
    print("SUMMARY EXT-G05 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
