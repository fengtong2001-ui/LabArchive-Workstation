#!/usr/bin/env python3
"""EXT-C06 Prism multi-panel figure layout, error bars, significance markers and SVG export tests.

Pure Python 3.9 stdlib + public editors.prism APIs; no filesystem writes outside fresh
--workdir/--out-dir, no GUI/network/third-party/external desktop software/real user data.
Run from repository root:
  python3 tests/ext_c06/run_tests.py --workdir <fresh empty dir> --out-dir <fresh empty dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import math
import platform
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from editors.prism import (  # noqa: E402
    CONTRACT_VERSION, FIGURE_SCHEMA, FigureError, PrismSession,
    build_figure, c06_capability_report, c06_profile_info,
    c06_unverified_external_report, export_figure_svg, nice_axis,
)
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
ALL_ERRORS = []
WORKDIR = None
OUT_DIR = None
SCHEMA = None
PRESTATE = None
SVG_NS = "http://www.w3.org/2000/svg"
ALLOWED_SVG_TAGS = {"svg", "title", "desc", "rect", "line", "circle", "text", "g"}
GUARD_FILES = [
    "tools/demo01/run_demo01_tests.py", "tools/demo02/run_demo02_tests.py",
    "tools/demo03/run_demo03_tests.py", "tools/document/run_document_tests.py",
    "tools/events/run_events_tests.py", "tools/ext_a04/run_ext_a04_tests.py",
    "tools/fileio/run_fileio_tests.py", "tools/gap/run_gap_tests.py",
    "tools/image/run_image_tests.py", "tools/migrate/run_migrate_tests.py",
    "tools/plots/run_plots_tests.py", "tools/references/run_references_tests.py",
    "tools/slides/run_slides_tests.py", "tools/statistics/run_statistics_tests.py",
    "tools/vector/run_vector_tests.py", "tools/wps/run_wps_tests.py",
]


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


def json_safe(obj):
    return json.loads(json.dumps(obj, ensure_ascii=False))


def record_error(tag, resp):
    if isinstance(resp, dict) and resp.get("ok") is False:
        ALL_ERRORS.append({"tag": tag, "response": copy.deepcopy(resp)})
    return resp


def expect_error(tag, resp, code, reason):
    record_error(tag, resp)
    err = (resp or {}).get("error", {}) if isinstance(resp, dict) else {}
    return (isinstance(resp, dict) and resp.get("ok") is False
            and resp.get("contractVersion") == "1.0.0"
            and err.get("code") == code and err.get("reason") == reason)


class SpyStatsEngine:
    def __init__(self):
        self.calls = []

    def analyze(self, request):
        self.calls.append(copy.deepcopy(request))
        return {"ok": False}


def explicit_session(sid="c06-explicit"):
    return PrismSession(sid, stats_engine=SpyStatsEngine())


def column_session(sid="c06-column"):
    s = PrismSession(sid, stats_engine=SpyStatsEngine())
    res = s.paste_columns("1\t4\n2\t5\n3\t6", ("B", "C"), start_row=2)
    assert res.get("ok"), res
    return s


def grouped_session(sid="c06-grouped"):
    s = PrismSession(sid, stats_engine=SpyStatsEngine())
    res = s.create_table(
        "grouped", name="C06 Grouped", table_id="table-c06-g",
        groups=[
            {"name": "Control", "subcolumns": [{"name": "r1"}, {"name": "r2"}]},
            {"name": "Treated", "subcolumns": [{"name": "r1"}, {"name": "r2"}]},
        ])
    assert res.get("ok"), res
    lay = res["layout"]
    g1, g2 = [g["groupId"] for g in lay["groups"]]
    s1 = lay["groupToSubcolumns"][g1]
    s2 = lay["groupToSubcolumns"][g2]
    vals = {
        (g1, s1[0], 1): 1.0, (g1, s1[1], 1): 2.0,
        (g1, s1[0], 2): 3.0, (g1, s1[1], 2): 4.0,
        (g2, s2[0], 1): 10.0, (g2, s2[1], 1): 12.0,
        (g2, s2[0], 2): 14.0, (g2, s2[1], 2): 16.0,
    }
    for (gid, sid, row), val in vals.items():
        assert s.set_subcolumn_value(gid, sid, row, val).get("ok")
    return s, lay, g1, g2, s1, s2


def xy_session(sid="c06-xy"):
    s = PrismSession(sid, stats_engine=SpyStatsEngine())
    res = s.create_table("xy", name="C06 XY", table_id="table-c06-x",
                         x_column={"name": "Time"},
                         y_columns=[{"name": "Y1"}, {"name": "Y2"}])
    assert res.get("ok"), res
    lay = res["layout"]
    xid = lay["xColumn"]["columnId"]
    y1, y2 = [y["seriesId"] for y in lay["ySeries"]]
    for row, x, a, b in ((1, 1.0, 10.0, 11.0), (2, 2.0, 20.0, 21.0),
                         (3, 3.0, 30.0, 31.0)):
        assert s.set_x_value(row, x).get("ok")
        assert s.set_y_value(y1, row, a).get("ok")
        assert s.set_y_value(y2, row, b).get("ok")
    return s, lay, xid, y1, y2


def synthetic_two_panel_spec():
    return [
        {"title": "Panel A <&>", "xLabel": "Group", "yLabel": "Response",
         "source": "explicit",
         "points": [{"label": "Control", "y": 1.0}, {"label": "Treated", "y": 2.5},
                    {"label": "High", "y": 4.0}],
         "errorBars": {"kind": "symmetric", "yerr": [0.2, 0.3, 0.5]},
         "significance": [{"left": 1, "right": 2, "label": "*"},
                          {"left": "Control", "right": 3, "label": "p=0.012"}]},
        {"title": "Panel B", "xLabel": "X", "yLabel": "Y",
         "source": "explicit",
         "points": [{"label": "P1", "y": 3.0}, {"label": "P2", "y": 4.2}],
         "errorBars": {"kind": "asymmetric", "yerrLow": [0.5, 0.2],
                       "yerrHigh": [0.7, 0.4]}},
    ]


def local_tag(tag):
    return tag.split("}", 1)[-1] if "}" in tag else tag


def parse_svg(svg):
    return ET.fromstring(svg)


def expected_px(panel, value):
    axis = panel["axis"]
    plot = panel["plotRect"]
    return plot["y"] + (axis["yMax"] - value) / (axis["yMax"] - axis["yMin"]) * plot["height"]


def expected_x_px(panel, index):
    plot = panel["plotRect"]
    n = len(panel["points"])
    return plot["x"] + (index - 0.5) / float(n) * plot["width"]


def close(a, b, tol=1e-7):
    return abs(a - b) <= tol + 1e-8 * abs(b)


def run_boundary(schema):
    global PRESTATE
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
    check("B01_contract_version", CONTRACT_VERSION == "1.0.0", CONTRACT_VERSION)
    check("B02_frozen_contracts_56_unchanged", len(expected) == 56 and not diffs,
          {"compared": len(expected), "diffs": diffs})

    pre = json.loads((ROOT / "docs/workstation/evidence/EXT-C06/EXT-C06-build-01/00-pre-state.json")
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
    # EXT-A06 authorized scope: grid 3 changed by EXT-A06 plus tools/ext_c04 guard runner
    # transparently synced for A06 (present in EXT-C06 prestate); require all actually changed.
    ext_a06_scope = {
        "editors/grid/README.md", "editors/grid/editor.py", "editors/grid/workbook.py",
        "tools/ext_c04/run_ext_c04_tests.py",
    }
    # EXT-F04 authorized existing document/guard scope = this prestate intersection,
    # excluding tools/ext_c04 already covered by ext_a06_scope above.
    ext_f04_scope = {
        "editors/document/README.md",
        "editors/document/session.py",
        "tools/demo01/run_demo01_tests.py",
        "tools/demo02/run_demo02_tests.py",
        "tools/demo03/run_demo03_tests.py",
        "tools/events/run_events_tests.py",
        "tools/ext_a04/run_ext_a04_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/gap/run_gap_tests.py",
        "tools/image/run_image_tests.py",
        "tools/migrate/run_migrate_tests.py",
        "tools/plots/run_plots_tests.py",
        "tools/references/run_references_tests.py",
        "tools/slides/run_slides_tests.py",
        "tools/statistics/run_statistics_tests.py",
        "tools/vector/run_vector_tests.py",
        "tools/wps/run_wps_tests.py",
    }
    ext_f04_changed = []
    protected_diffs = []
    ext_a06_changed = []
    for rel, h in pre.get("protectedTreeHashes", {}).items():
        fp = ROOT / rel
        differs = not fp.exists() or sha_file(fp) != h
        if rel in ext_a06_scope:
            if differs:
                ext_a06_changed.append(rel)
            continue
        if rel in ext_f04_scope:
            if differs:
                ext_f04_changed.append(rel)
            continue
        if differs:
            protected_diffs.append(rel)
    allowed = pre.get("allowedScopeOriginalHashes", {})
    allowed_changed = sorted(rel for rel, h in allowed.items()
                             if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h)
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    catalog_now = sha_file(ROOT / "docs/workstation/catalog.tsv")
    catalog_rows = len((ROOT / "docs/workstation/catalog.tsv").read_text(encoding="utf-8").splitlines()) - 1
    guard_in_protected = all(rel in pre.get("protectedTreeHashes", {}) for rel in GUARD_FILES)
    b03_ok = (pre.get("protectedTreeFileCount") == len(pre.get("protectedTreeHashes", {})) == 1490
              and not protected_diffs
              and sorted(ext_a06_changed) == sorted(ext_a06_scope)
              and sorted(ext_f04_changed) == sorted(ext_f04_scope)
              and set(allowed) == {"editors/prism/__init__.py", "editors/prism/README.md",
                                   "editors/prism/session.py"}
              and allowed_changed == sorted(allowed)
              and guard_in_protected
              and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
              and pre.get("contractsFrozenCheck", {}).get("compared") == 56
              and pre.get("contractsFrozenCheck", {}).get("diff") == []
              and pre.get("catalogInfo", {}).get("rows") == 104
              and pre.get("catalogInfo", {}).get("sha256") == catalog_now
              and catalog_rows == 104
              and (pre.get("gapCard") or {}).get("cardId") == "GAP-EXT-prism-C06-macos-arm64"
              and (ROOT / "editors/prism/figure.py").is_file()
              and not pre.get("authorizedRegressionGuardOriginalHashes"))
    check("B03_ext_c06_prestate_allowed_scope_no_guard_edits_boundary", b03_ok,
          {"protectedCount": len(pre.get("protectedTreeHashes", {})),
           "protectedDiffs": protected_diffs[:10], "allowedScope": sorted(allowed),
           "allowedScopeChanged": allowed_changed, "guardInProtected": guard_in_protected,
           "authorizedExtA06Scope": sorted(ext_a06_scope),
           "authorizedExtA06Changed": sorted(ext_a06_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed),
           "referenceDiffs": ref_diffs, "contractsDiff": pre.get("contractsFrozenCheck", {}).get("diff"),
           "catalogSha": catalog_now, "guardRunnersEdited": sorted(pre.get("authorizedRegressionGuardOriginalHashes", {}))})

    allowed_std = {"__future__", "copy", "hashlib", "json", "math", "re"}
    forbidden_first = {"workers", "core", "shell", "hosts", "adapters"}
    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "openpyxl", "scipy",
                        "numpy", "tkinter", "PyQt", "PySide"]
    bad_imports, bad_tokens, fs_imports = [], [], []
    prism_files = sorted((ROOT / "editors/prism").glob("*.py"))
    for fp in prism_files:
        text = fp.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top in forbidden_first or top not in allowed_std:
                        bad_imports.append((fp.name, a.name))
                    if top in {"os", "pathlib", "tempfile", "shutil"}:
                        fs_imports.append((fp.name, a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                if top in forbidden_first or top not in allowed_std:
                    bad_imports.append((fp.name, node.module))
                if top in {"os", "pathlib", "tempfile", "shutil"}:
                    fs_imports.append((fp.name, node.module))
        for tok in forbidden_tokens:
            if tok in text:
                bad_tokens.append((fp.name, tok))
    wrapper = ROOT / "tests/ext_c06/run_tests.py"
    wrapper_imports = []
    wrapper_text = wrapper.read_text(encoding="utf-8") if wrapper.is_file() else ""
    if wrapper.is_file():
        tree = ast.parse(wrapper_text, filename=str(wrapper))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                wrapper_imports.extend(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                wrapper_imports.append((node.module or "").split(".")[0])
    wrapper_ok = (wrapper.is_file()
                  and set(wrapper_imports).issubset({"__future__", "os", "subprocess", "sys", "pathlib"})
                  and "run_ext_c06_tests.py" in wrapper_text and "ext_c06" in wrapper_text)
    b04_ok = (len(prism_files) >= 7 and "figure.py" in [p.name for p in prism_files]
              and not bad_imports and not bad_tokens and not fs_imports
              and wrapper_ok
              and (ROOT / "editors/prism/README.md").is_file()
              and (ROOT / "tools/ext_c06/README.md").is_file()
              and (ROOT / "tests/ext_c06/README.md").is_file())
    check("B04_static_stdlib_only_no_forbidden_tokens_thin_wrapper", b04_ok,
          {"prismFiles": [p.name for p in prism_files], "badImports": bad_imports,
           "badTokens": bad_tokens, "fsImports": fs_imports,
           "wrapperImports": wrapper_imports, "wrapperOk": wrapper_ok})
    EXTRAS["boundary"] = {
        "task": "EXT-C06", "prestateProtectedCount": len(pre.get("protectedTreeHashes", {})),
        "protectedDiffs": protected_diffs,
        "allowedScopeOriginalHashes": allowed, "allowedScopeChanged": allowed_changed,
        "guardRunnersInProtected": guard_in_protected, "guardRunnersEdited": 0,
        "referenceCompared": len(pre.get("referenceHashes", {})), "referenceDiffs": ref_diffs,
        "contractsCompared": len(expected), "contractsDiffs": diffs,
        "authorizedExtF04Scope": sorted(ext_f04_scope),
        "authorizedExtF04Changed": sorted(ext_f04_changed),
        "catalogInfo": pre.get("catalogInfo"), "catalogShaNow": catalog_now,
        "gapCardId": (pre.get("gapCard") or {}).get("cardId"),
        "staticScan": {"prismFiles": [p.name for p in prism_files],
                       "badImports": bad_imports, "badTokens": bad_tokens,
                       "fsImports": fs_imports, "wrapperImports": wrapper_imports,
                       "wrapperOk": wrapper_ok},
    }


def run_layout_tests(schema):
    # L01: 2x1 grid from explicit pure data
    s = explicit_session("c06-l01")
    spec = synthetic_two_panel_spec()
    res = s.create_figure(spec, width=960, height=520, title="Layout Figure")
    fig = res.get("figure", {}) if isinstance(res, dict) else {}
    expected_cell_w = (960.0 - 32.0 - 12.0) / 2.0
    panels = fig.get("panels", [])
    l01_ok = (res.get("ok") and res.get("figureId") == "figure-0001"
              and res.get("figureRevision") == "f1"
              and fig.get("schema") == FIGURE_SCHEMA
              and fig.get("layoutMode") == "grid"
              and fig.get("grid", {}).get("rows") == 1
              and fig.get("grid", {}).get("cols") == 2
              and len(panels) == 2
              and [p.get("panelId") for p in panels] == ["panel-0001", "panel-0002"]
              and [p.get("order") for p in panels] == [1, 2]
              and [p.get("title") for p in panels] == ["Panel A <&>", "Panel B"]
              and panels[0]["rect"]["x"] == 16.0
              and panels[1]["rect"]["x"] == 16.0 + expected_cell_w + 12.0
              and panels[0]["rect"]["y"] == 16.0 + 28.0
              and panels[0]["rect"]["width"] == expected_cell_w
              and panels[0]["rect"]["height"] == 520.0 - 32.0 - 28.0
              and panels[0]["plotRect"]["x"] == panels[0]["rect"]["x"] + 48.0
              and panels[0]["plotRect"]["y"] == panels[0]["rect"]["y"] + 26.0
              and panels[0]["plotRect"]["width"] == panels[0]["rect"]["width"] - 66.0
              and panels[0]["plotRect"]["height"] == panels[0]["rect"]["height"] - 68.0
              and [pt["pointId"] for pt in panels[0]["points"]]
              == ["point-0001", "point-0002", "point-0003"]
              and [pt["label"] for pt in panels[0]["points"]]
              == ["Control", "Treated", "High"]
              and fig.get("sourceBindings", {}).get("hasExplicitPanels") is True
              and fig.get("sourceBindings", {}).get("hasSessionPanels") is False
              and panels[0]["source"]["kind"] == "explicit"
              and panels[0]["source"].get("dataDigest", "").startswith("sha256:")
              and len(s.stats_engine.calls) == 0)
    det1 = s.snapshot_json()
    det2 = s.snapshot_json()
    l01_ok = l01_ok and det1 == det2
    check("L01_create_figure_grid_layout_ids_rects_plotrects_binding", l01_ok,
          {"figureId": res.get("figureId"), "layoutMode": fig.get("layoutMode"),
           "grid": fig.get("grid"),
           "panels": [{"panelId": p["panelId"], "rect": p["rect"],
                       "plotRect": p["plotRect"], "title": p["title"]}
                      for p in panels]})

    # L02 explicit rect layout + invalid layouts/errors atomic
    s2 = explicit_session("c06-l02")
    snap0 = s2.to_snapshot()
    undo0 = (len(s2.undo_stack), len(s2.redo_stack))
    rect_spec = [
        {"panelId": "left", "title": "Left", "source": "explicit",
         "rect": {"x": 10.0, "y": 10.0, "width": 400.0, "height": 400.0},
         "points": [{"label": "A", "y": 1.0}, {"label": "B", "y": 2.0}]},
        {"panelId": "right", "title": "Right", "source": "explicit",
         "rect": {"x": 420.0, "y": 10.0, "width": 420.0, "height": 400.0},
         "points": [{"label": "C", "y": 3.0}, {"label": "D", "y": 4.0}]},
    ]
    rect_res = s2.create_figure(rect_spec, width=860, height=420, title="Explicit")
    rfig = rect_res.get("figure", {})
    errs = {}
    errs["count1"] = record_error("L02_panel_count_1", s2.create_figure(rect_spec[:1], width=860, height=420))
    errs["count13"] = record_error("L02_panel_count_13", s2.create_figure(
        [dict(rect_spec[0], panelId="p%d" % i) for i in range(13)], width=860, height=420))
    errs["dupId"] = record_error("L02_duplicate_panel_id", s2.create_figure(
        [dict(rect_spec[0]), dict(rect_spec[1], panelId="left")], width=860, height=420))
    errs["mixed"] = record_error("L02_mixed_rects", s2.create_figure(
        [dict(rect_spec[0]), {"panelId": "gridp", "source": "explicit",
                              "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}]}],
        width=860, height=420))
    errs["oob"] = record_error("L02_out_of_bounds", s2.create_figure(
        [dict(rect_spec[0]), {"panelId": "oob", "source": "explicit",
                              "rect": {"x": 700, "y": 10, "width": 200, "height": 400},
                              "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}]}],
        width=860, height=420))
    errs["overlap"] = record_error("L02_overlap", s2.create_figure(
        [dict(rect_spec[0]), {"panelId": "ov", "source": "explicit",
                              "rect": {"x": 100, "y": 10, "width": 400, "height": 400},
                              "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}]}],
        width=860, height=420))
    errs["small"] = record_error("L02_panel_too_small", s2.create_figure(
        [dict(rect_spec[0]), {"panelId": "small", "source": "explicit",
                              "rect": {"x": 500, "y": 10, "width": 100, "height": 100},
                              "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}]}],
        width=860, height=420))
    errs["figSmall"] = record_error("L02_figure_too_small", s2.create_figure(
        rect_spec, width=200, height=100))
    errs["gridDim"] = record_error("L02_grid_dims", s2.create_figure(
        spec, width=960, height=520, rows=1, cols=1))
    errs["title"] = record_error("L02_bad_title", s2.create_figure(
        spec, width=960, height=520, title="   "))
    unchanged_after_errors = (s2.figure == rect_res.get("figure")
                              and s2.document_version == "r1"
                              and (len(s2.undo_stack), len(s2.redo_stack)) == (1, 0)
                              and len(s2.stats_engine.calls) == 0)
    l02_ok = (rect_res.get("ok") and rfig.get("layoutMode") == "explicit"
              and rfig.get("grid") is None
              and [p["panelId"] for p in rfig.get("panels", [])] == ["left", "right"]
              and rfig["panels"][1]["rect"] == {"x": 420.0, "y": 10.0, "width": 420.0, "height": 400.0}
              and rfig["panels"][0]["plotRect"] == {"x": 58.0, "y": 36.0, "width": 334.0, "height": 332.0}
              and expect_error("count1", errs["count1"], "validation_failed", "invalid_panel_count")
              and expect_error("count13", errs["count13"], "validation_failed", "invalid_panel_count")
              and expect_error("dupId", errs["dupId"], "validation_failed", "duplicate_panel_id")
              and expect_error("mixed", errs["mixed"], "validation_failed", "mixed_panel_rects")
              and expect_error("oob", errs["oob"], "validation_failed", "panel_out_of_bounds")
              and expect_error("overlap", errs["overlap"], "validation_failed", "panel_overlap")
              and expect_error("small", errs["small"], "validation_failed", "panel_too_small")
              and expect_error("figSmall", errs["figSmall"], "validation_failed", "invalid_figure_size")
              and expect_error("gridDim", errs["gridDim"], "validation_failed", "invalid_grid_dimensions")
              and expect_error("title", errs["title"], "validation_failed", "invalid_figure_title")
              and unchanged_after_errors
              and snap0["table"] == s2.to_snapshot()["table"])
    check("L02_explicit_rect_layout_and_invalid_layouts_atomic", l02_ok,
          {"layoutMode": rfig.get("layoutMode"), "rects": [p["rect"] for p in rfig.get("panels", [])],
           "errors": {k: (v.get("error", {}).get("code"), v.get("error", {}).get("reason"))
                      for k, v in errs.items()}, "unchanged": unchanged_after_errors})

    # L03 session source data binding for Column / Grouped / XY
    cs = column_session("c06-l03-col")
    col_res = cs.create_figure([
        {"title": "Cols", "source": "session", "columns": ["B", "C"]},
        {"title": "Cols2", "source": "session", "columns": ["C"]},
    ], width=900, height=480, title="Column Fig")
    cfig = col_res.get("figure", {})
    cpts = cfig.get("panels", [{}])[0].get("points", [])
    col_ok = (col_res.get("ok")
              and [pt["value"] for pt in cpts] == [2.0, 5.0]
              and [pt["sourceId"] for pt in cpts] == ["B", "C"]
              and [pt["sampleCount"] for pt in cpts] == [3, 3]
              and cpts[0]["samples"] == [1.0, 2.0, 3.0]
              and cpts[1]["samples"] == [4.0, 5.0, 6.0]
              and cfig["panels"][0]["source"]["kind"] == "session"
              and cfig["panels"][0]["source"]["tableKind"] == "column"
              and cfig["panels"][0]["source"]["documentVersion"] == cs.document_version
              and cfig["panels"][0]["source"]["inputDigest"] == cs._input_digest()
              and cfig["sourceBindings"]["inputDigest"] == cs._input_digest()
              and cfig["panels"][1]["points"][0]["value"] == 5.0
              and len(cs.stats_engine.calls) == 0)
    gs, glay, g1, g2, s1, s2 = grouped_session("c06-l03-grp")
    grp_res = gs.create_figure([
        {"title": "Groups all", "source": "session"},
        {"title": "Group subset", "source": "session", "groups": [g2]},
    ], width=960, height=520, title="Grouped Fig")
    gfig = grp_res.get("figure", {})
    gp0 = gfig.get("panels", [{}])[0].get("points", [])
    gp1 = gfig.get("panels", [{}])[1].get("points", [])
    grp_ok = (grp_res.get("ok")
              and [pt["value"] for pt in gp0] == [2.5, 13.0]
              and [pt["sourceId"] for pt in gp0] == [g1, g2]
              and [pt["sampleCount"] for pt in gp0] == [4, 4]
              and gp0[0]["samples"] == [1.0, 3.0, 2.0, 4.0]
              and gp0[1]["samples"] == [10.0, 14.0, 12.0, 16.0]
              and len(gp1) == 1 and gp1[0]["value"] == 13.0 and gp1[0]["sourceId"] == g2
              and gfig["panels"][0]["source"]["tableKind"] == "grouped"
              and gfig["panels"][0]["source"]["inputDigest"] == gs._input_digest()
              and gfig["panels"][0]["source"]["documentVersion"] == gs.document_version
              and len(gs.stats_engine.calls) == 0)
    xs, xlay, xid, y1, y2 = xy_session("c06-l03-xy")
    xy_res = xs.create_figure([
        {"title": "Series Y1", "source": "session", "ySeries": [y1]},
        {"title": "Series Y2", "source": "session", "ySeries": [y2]},
    ], width=960, height=520, title="XY Fig")
    xfig = xy_res.get("figure", {})
    xp0 = xfig.get("panels", [{}])[0].get("points", [])
    xy_ok = (xy_res.get("ok")
             and [pt["value"] for pt in xp0] == [20.0]
             and xp0[0]["sampleCount"] == 3
             and xp0[0]["samples"] == [10.0, 20.0, 30.0]
             and xp0[0]["sourceId"] == y1
             and xfig["panels"][0]["source"]["tableKind"] == "xy"
             and xfig["panels"][0]["source"]["inputDigest"] == xs._input_digest()
             and xfig["panels"][1]["points"][0]["value"] == 21.0
             and len(xs.stats_engine.calls) == 0)
    check("L03_session_sources_column_grouped_xy_binding_and_means", col_ok and grp_ok and xy_ok,
          {"column": {"values": [p["value"] for p in cpts],
                      "digestMatch": cfig.get("sourceBindings", {}).get("inputDigest") == cs._input_digest()},
           "grouped": {"values": [p["value"] for p in gp0],
                       "samples": [p["samples"] for p in gp0]},
           "xy": {"values": [p["value"] for p in xp0], "samples": xp0[0]["samples"]}})
    EXTRAS["layout"] = {
        "gridFigure": {k: fig.get(k) for k in ("figureId", "figureRevision", "title", "width",
                                               "height", "layoutMode", "grid", "sourceBindings")},
        "gridPanels": [{"panelId": p["panelId"], "title": p["title"],
                        "rect": p["rect"], "plotRect": p["plotRect"],
                        "source": p["source"],
                        "points": [{"pointId": pt["pointId"], "label": pt["label"],
                                    "value": pt["value"], "xPx": pt["xPx"], "yPx": pt["yPx"]}
                                   for pt in p["points"]]} for p in panels],
        "explicitLayout": {"layoutMode": rfig.get("layoutMode"),
                           "panels": [{"panelId": p["panelId"], "rect": p["rect"],
                                       "plotRect": p["plotRect"]} for p in rfig.get("panels", [])]},
        "errors": {k: {"code": v.get("error", {}).get("code"),
                       "reason": v.get("error", {}).get("reason")}
                   for k, v in errs.items() if isinstance(v, dict)},
        "columnSource": {"points": cpts, "source": cfig.get("panels", [{}])[0].get("source"),
                         "sourceBindings": cfig.get("sourceBindings")},
        "groupedSource": {"values": [p["value"] for p in gp0],
                          "samples": [p["samples"] for p in gp0],
                          "source": gfig.get("panels", [{}])[0].get("source")},
        "xySource": {"values": [p["value"] for p in xp0], "samples": xp0[0]["samples"],
                     "source": xfig.get("panels", [{}])[0].get("source")},
    }


def run_errorbar_tests(schema):
    # E01 symmetric explicit
    s = explicit_session("c06-e01")
    res = s.create_figure([
        {"title": "Sym", "source": "explicit",
         "points": [{"label": "A", "y": 1.0}, {"label": "B", "y": 2.5},
                    {"label": "C", "y": 4.0}],
         "errorBars": {"kind": "symmetric", "yerr": [0.2, 0.3, 0.5]}},
        {"title": "Sym2", "source": "explicit",
         "points": [{"label": "D", "y": 2.0}, {"label": "E", "y": 3.0}],
         "errorBars": {"kind": "symmetric", "yerr": [0.1, 0.4]}},
    ], width=960, height=520, title="Symmetric Errors")
    fig = res.get("figure", {})
    p = fig.get("panels", [{}])[0]
    eb = p.get("errorBars", {})
    axis = p.get("axis", {})
    plot = p.get("plotRect", {})
    e01_checks = [res.get("ok"), eb.get("kind") == "symmetric",
                  "yerrLow = yerrHigh = yerr" in (eb.get("formula") or ""),
                  eb.get("definition", {}).get("denominator") is None,
                  [v["yerrLow"] for v in eb.get("values", [])] == [0.2, 0.3, 0.5],
                  [v["yerrHigh"] for v in eb.get("values", [])] == [0.2, 0.3, 0.5]]
    for i, pt in enumerate(p.get("points", [])):
        err = [0.2, 0.3, 0.5][i]
        e01_checks += [
            pt["errorLow"] == err and pt["errorHigh"] == err,
            close(pt["errorBar"]["topValue"], pt["value"] + err),
            close(pt["errorBar"]["bottomValue"], pt["value"] - err),
            close(pt["errorBar"]["topPx"], expected_px(p, pt["value"] + err)),
            close(pt["errorBar"]["bottomPx"], expected_px(p, pt["value"] - err)),
            close(pt["xPx"], expected_x_px(p, pt["index"])),
            close(pt["errorBar"]["capLeftPx"], pt["xPx"] - 5.0),
            close(pt["errorBar"]["capRightPx"], pt["xPx"] + 5.0),
            pt["errorBar"]["topPx"] <= pt["errorBar"]["bottomPx"],
        ]
    e01_ok = all(e01_checks)
    check("E01_symmetric_errorbars_definition_values_pixel_mapping", e01_ok,
          {"kind": eb.get("kind"), "formula": eb.get("formula"),
           "values": eb.get("values"), "axis": axis,
           "points": [{"value": pt["value"], "xPx": pt["xPx"], "yPx": pt["yPx"],
                       "errorBar": pt["errorBar"]} for pt in p.get("points", [])]})

    # E02 asymmetric explicit
    s2 = explicit_session("c06-e02")
    res2 = s2.create_figure([
        {"title": "Asym", "source": "explicit",
         "points": [{"label": "A", "y": 1.0}, {"label": "B", "y": 3.0},
                    {"label": "C", "y": 5.0}],
         "errorBars": {"kind": "asymmetric", "yerrLow": [0.2, 0.4, 0.6],
                       "yerrHigh": [0.5, 0.3, 0.1]}},
        {"title": "Asym2", "source": "explicit",
         "points": [{"label": "D", "y": 2.0}, {"label": "E", "y": 4.0}],
         "errorBars": {"kind": "asymmetric", "yerrLow": [0.1, 0.2],
                       "yerrHigh": [0.3, 0.6]}},
    ], width=900, height=480, title="Asymmetric Errors")
    fig2 = res2.get("figure", {})
    p2 = fig2.get("panels", [{}])[0]
    eb2 = p2.get("errorBars", {})
    e02_ok = (res2.get("ok") and eb2.get("kind") == "asymmetric"
              and "yerrLow" in (eb2.get("formula") or "") and "yerrHigh" in (eb2.get("formula") or "")
              and [v["yerrLow"] for v in eb2.get("values", [])] == [0.2, 0.4, 0.6]
              and [v["yerrHigh"] for v in eb2.get("values", [])] == [0.5, 0.3, 0.1]
              and all(
                  pt["errorLow"] == lo and pt["errorHigh"] == hi
                  and close(pt["errorBar"]["topValue"], pt["value"] + hi)
                  and close(pt["errorBar"]["bottomValue"], pt["value"] - lo)
                  and close(pt["errorBar"]["topPx"], expected_px(p2, pt["value"] + hi))
                  and close(pt["errorBar"]["bottomPx"], expected_px(p2, pt["value"] - lo))
                  for pt, lo, hi in zip(p2.get("points", []), [0.2, 0.4, 0.6], [0.5, 0.3, 0.1])))
    check("E02_asymmetric_errorbars_definition_values_pixel_mapping", e02_ok,
          {"kind": eb2.get("kind"), "formula": eb2.get("formula"),
           "values": eb2.get("values"),
           "points": [{"value": pt["value"], "errorLow": pt["errorLow"],
                       "errorHigh": pt["errorHigh"], "topPx": pt["errorBar"]["topPx"],
                       "bottomPx": pt["errorBar"]["bottomPx"]} for pt in p2.get("points", [])]})

    # E03 grouped SD/SEM from C04 replicate subcolumns
    gs, glay, g1, g2, s1, s2 = grouped_session("c06-e03")
    gres = gs.create_figure([
        {"title": "SD", "source": "session", "groups": [g1, g2],
         "errorBars": {"kind": "sd"}},
        {"title": "SEM", "source": "session", "groups": [g1, g2],
         "errorBars": {"kind": "sem"}},
    ], width=960, height=520, title="Grouped SD SEM")
    gfig = gres.get("figure", {})
    sd_panel = (gfig.get("panels") or [{}])[0]
    sem_panel = (gfig.get("panels") or [{}, {}])[1] if len(gfig.get("panels", [])) > 1 else {}
    samples1 = [1.0, 2.0, 3.0, 4.0]
    samples2 = [10.0, 12.0, 14.0, 16.0]
    mean1, mean2 = 2.5, 13.0
    var1 = sum((x - mean1) ** 2 for x in samples1) / 3.0
    var2 = sum((x - mean2) ** 2 for x in samples2) / 3.0
    sd1, sd2 = math.sqrt(var1), math.sqrt(var2)
    sem1, sem2 = sd1 / math.sqrt(4.0), sd2 / math.sqrt(4.0)
    e03_ok = (gres.get("ok")
              and sd_panel["errorBars"]["kind"] == "sd"
              and sem_panel["errorBars"]["kind"] == "sem"
              and "n - 1" in sd_panel["errorBars"]["formula"]
              and "sqrt(n)" in sem_panel["errorBars"]["formula"]
              and sd_panel["errorBars"]["definition"].get("denominator") == "n-1"
              and sd_panel["errorBars"]["definition"].get("nByPoint") == [4, 4]
              and "n-1 for sample_sd" in sem_panel["errorBars"]["definition"].get("denominator", "")
              and "sqrt(n)" in sem_panel["errorBars"]["definition"].get("denominator", "")
              and close(sd_panel["points"][0]["value"], mean1)
              and close(sd_panel["points"][1]["value"], mean2)
              and close(sd_panel["points"][0]["errorLow"], sd1)
              and close(sd_panel["points"][0]["errorHigh"], sd1)
              and close(sd_panel["points"][1]["errorLow"], sd2)
              and close(sem_panel["points"][0]["errorLow"], sem1)
              and close(sem_panel["points"][1]["errorLow"], sem2)
              and close(sd_panel["points"][0]["errorBar"]["topPx"],
                        expected_px(sd_panel, mean1 + sd1))
              and close(sd_panel["points"][0]["errorBar"]["bottomPx"],
                        expected_px(sd_panel, mean1 - sd1))
              and close(sem_panel["points"][0]["errorBar"]["topPx"],
                        expected_px(sem_panel, mean1 + sem1))
              and len(gs.stats_engine.calls) == 0)
    check("E03_grouped_replicate_sd_sem_formula_values_pixels", e03_ok,
          {"sd": {"formula": sd_panel.get("errorBars", {}).get("formula"),
                  "definition": sd_panel.get("errorBars", {}).get("definition"),
                  "points": [{"value": pt["value"], "errorLow": pt["errorLow"],
                              "topPx": pt["errorBar"]["topPx"],
                              "bottomPx": pt["errorBar"]["bottomPx"]}
                             for pt in sd_panel.get("points", [])]},
           "sem": {"formula": sem_panel.get("errorBars", {}).get("formula"),
                   "definition": sem_panel.get("errorBars", {}).get("definition"),
                   "points": [{"value": pt["value"], "errorLow": pt["errorLow"],
                               "topPx": pt["errorBar"]["topPx"],
                               "bottomPx": pt["errorBar"]["bottomPx"]}
                              for pt in sem_panel.get("points", [])]}})

    # E04 error validation atomic
    s4 = explicit_session("c06-e04")
    base_spec = [
        {"title": "P1", "source": "explicit",
         "points": [{"label": "A", "y": 1.0}, {"label": "B", "y": 2.0}],
         "errorBars": {"kind": "symmetric", "yerr": [0.1, 0.2]}},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3.0}, {"label": "D", "y": 4.0}]},
    ]
    valid_res = s4.create_figure(base_spec, width=800, height=460, title="Err Base")
    snap4 = s4.to_snapshot()
    fig4 = copy.deepcopy(s4.figure)
    undo4 = (len(s4.undo_stack), len(s4.redo_stack))
    eerrs = {}
    eerrs["negative"] = record_error("E04_negative", s4.create_figure(
        [{"title": "N", "source": "explicit",
          "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
          "errorBars": {"kind": "symmetric", "yerr": [-0.1, 0.2]}}, base_spec[1]],
        width=800, height=460))
    eerrs["nan"] = record_error("E04_nan", s4.create_figure(
        [{"title": "N", "source": "explicit",
          "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
          "errorBars": {"kind": "symmetric", "yerr": [float("nan"), 0.2]}}, base_spec[1]],
        width=800, height=460))
    eerrs["inf"] = record_error("E04_inf", s4.create_figure(
        [{"title": "N", "source": "explicit",
          "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
          "errorBars": {"kind": "asymmetric", "yerrLow": [0.1, 0.2],
                        "yerrHigh": [float("inf"), 0.2]}}, base_spec[1]],
        width=800, height=460))
    eerrs["count"] = record_error("E04_count", s4.create_figure(
        [{"title": "N", "source": "explicit",
          "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
          "errorBars": {"kind": "symmetric", "yerr": [0.1]}}, base_spec[1]],
        width=800, height=460))
    eerrs["kind"] = record_error("E04_kind", s4.create_figure(
        [{"title": "N", "source": "explicit",
          "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
          "errorBars": {"kind": "stdev?"}}, base_spec[1]],
        width=800, height=460))
    cs = column_session("c06-e04-col")
    eerrs["semCol"] = record_error("E04_sem_column", cs.create_figure(
        [{"title": "C1", "source": "session", "columns": ["B"],
          "errorBars": {"kind": "sem"}},
         {"title": "C2", "source": "session", "columns": ["C"]}],
        width=800, height=460))
    eerrs["explicitSd"] = record_error("E04_sd_explicit", s4.create_figure(
        [{"title": "E", "source": "explicit",
          "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
          "errorBars": {"kind": "sd"}}, base_spec[1]],
        width=800, height=460))
    # grouped with only one usable observation per group
    gs1 = PrismSession("c06-e04-g", stats_engine=SpyStatsEngine())
    gr1 = gs1.create_table("grouped", groups=[
        {"name": "G1", "subcolumns": [{"name": "r1"}]},
        {"name": "G2", "subcolumns": [{"name": "r1"}]}])["layout"]
    gg1, gg2 = [g["groupId"] for g in gr1["groups"]]
    gs1.set_subcolumn_value(gg1, gr1["groupToSubcolumns"][gg1][0], 1, 1.0)
    gs1.set_subcolumn_value(gg2, gr1["groupToSubcolumns"][gg2][0], 1, 2.0)
    eerrs["insufficient"] = record_error("E04_insufficient", gs1.create_figure(
        [{"title": "G1", "source": "session", "errorBars": {"kind": "sd"}},
         {"title": "G2", "source": "session"}], width=800, height=460))
    bad_update = record_error("E04_update_bad", s4.set_panel_error_bars(
        "panel-0001", {"kind": "symmetric", "yerr": [-1, 0.2]}))
    unchanged4 = (s4.to_snapshot() == snap4 and s4.figure == fig4
                  and (len(s4.undo_stack), len(s4.redo_stack)) == undo4
                  and len(s4.stats_engine.calls) == 0)
    e04_ok = (valid_res.get("ok")
              and expect_error("negative", eerrs["negative"], "validation_failed", "invalid_error_value")
              and expect_error("nan", eerrs["nan"], "validation_failed", "non_finite_value")
              and expect_error("inf", eerrs["inf"], "validation_failed", "non_finite_value")
              and expect_error("count", eerrs["count"], "validation_failed", "error_count_mismatch")
              and expect_error("kind", eerrs["kind"], "validation_failed", "unknown_error_kind")
              and expect_error("semCol", eerrs["semCol"], "validation_failed", "error_requires_grouped_replicates")
              and expect_error("explicitSd", eerrs["explicitSd"], "validation_failed", "error_requires_grouped_replicates")
              and expect_error("insufficient", eerrs["insufficient"], "validation_failed", "insufficient_replicate_values")
              and expect_error("updateBad", bad_update, "validation_failed", "invalid_error_value")
              and unchanged4)
    check("E04_error_validation_negative_nonfinite_count_kind_and_grouped_requirement_atomic", e04_ok,
          {"errors": {k: (v.get("error", {}).get("code"), v.get("error", {}).get("reason"))
                      for k, v in eerrs.items() if isinstance(v, dict)},
           "updateError": bad_update.get("error", {}).get("reason"),
           "unchanged": unchanged4})

    # E05 point-level errors and mixed/ambiguous rejection
    s5 = explicit_session("c06-e05")
    res5 = s5.create_figure([
        {"title": "PointSym", "source": "explicit",
         "points": [{"label": "A", "y": 1.0, "yerr": 0.1},
                    {"label": "B", "y": 2.0, "yerr": 0.2}]},
        {"title": "PointAsym", "source": "explicit",
         "points": [{"label": "C", "y": 3.0, "yerrLow": 0.1, "yerrHigh": 0.3},
                    {"label": "D", "y": 4.0, "yerrLow": 0.2, "yerrHigh": 0.4}]},
    ], width=860, height=460, title="Point Errors")
    pf = res5.get("figure", {})
    p5 = pf.get("panels", [{}, {}])
    mix = record_error("E05_mixed", s5.create_figure([
        {"title": "Mix", "source": "explicit",
         "points": [{"label": "A", "y": 1, "yerr": 0.1},
                    {"label": "B", "y": 2, "yerrLow": 0.1, "yerrHigh": 0.2}]},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    partial = record_error("E05_partial", s5.create_figure([
        {"title": "Part", "source": "explicit",
         "points": [{"label": "A", "y": 1, "yerr": 0.1}, {"label": "B", "y": 2}]},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    ambig = record_error("E05_ambiguous", s5.create_figure([
        {"title": "Amb", "source": "explicit",
         "points": [{"label": "A", "y": 1, "yerr": 0.1}, {"label": "B", "y": 2, "yerr": 0.2}],
         "errorBars": {"kind": "symmetric", "yerr": [0.1, 0.2]}},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    both = record_error("E05_both_point_kinds", s5.create_figure([
        {"title": "Both", "source": "explicit",
         "points": [{"label": "A", "y": 1, "yerr": 0.1, "yerrLow": 0.1, "yerrHigh": 0.2},
                    {"label": "B", "y": 2, "yerr": 0.2}]},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    e05_ok = (res5.get("ok")
              and p5[0]["errorBars"]["kind"] == "symmetric"
              and [pt["errorLow"] for pt in p5[0]["points"]] == [0.1, 0.2]
              and [pt["errorHigh"] for pt in p5[0]["points"]] == [0.1, 0.2]
              and p5[1]["errorBars"]["kind"] == "asymmetric"
              and [pt["errorLow"] for pt in p5[1]["points"]] == [0.1, 0.2]
              and [pt["errorHigh"] for pt in p5[1]["points"]] == [0.3, 0.4]
              and expect_error("mix", mix, "validation_failed", "error_definition_mismatch")
              and expect_error("partial", partial, "validation_failed", "error_definition_mismatch")
              and expect_error("ambig", ambig, "validation_failed", "ambiguous_error_definition")
              and expect_error("both", both, "validation_failed", "invalid_error_spec")
              and s5.figure == res5.get("figure") and s5.document_version == "r1")
    check("E05_point_level_errors_and_mixed_or_ambiguous_definitions_rejected", e05_ok,
          {"pointKinds": [p["errorBars"]["kind"] for p in p5],
           "errors": {"mix": mix.get("error", {}).get("reason"),
                      "partial": partial.get("error", {}).get("reason"),
                      "ambiguous": ambig.get("error", {}).get("reason"),
                      "both": both.get("error", {}).get("reason")}})
    EXTRAS["errorbars"] = {
        "symmetric": {"panel": {k: p.get(k) for k in ("panelId", "axis", "plotRect",
                                                       "errorBars", "points")}},
        "asymmetric": {"panel": {k: p2.get(k) for k in ("panelId", "axis", "plotRect",
                                                         "errorBars", "points")}},
        "groupedSdSem": {"sd": {k: sd_panel.get(k) for k in ("panelId", "axis", "plotRect",
                                                              "errorBars", "points")},
                         "sem": {k: sem_panel.get(k) for k in ("panelId", "axis", "plotRect",
                                                                "errorBars", "points")}},
        "errors": {k: {"code": v.get("error", {}).get("code"),
                       "reason": v.get("error", {}).get("reason")}
                   for k, v in eerrs.items() if isinstance(v, dict)},
        "updateError": {"code": bad_update.get("error", {}).get("code"),
                        "reason": bad_update.get("error", {}).get("reason")},
        "pointLevel": {"kinds": [p["errorBars"]["kind"] for p in p5],
                       "values": [p["errorBars"]["values"] for p in p5]},
    }


def run_significance_tests(schema):
    s = explicit_session("c06-s01")
    res = s.create_figure([
        {"title": "Sig", "source": "explicit",
         "points": [{"label": "Control", "y": 1.0}, {"label": "Treated", "y": 2.5},
                    {"label": "High", "y": 4.0}],
         "errorBars": {"kind": "symmetric", "yerr": [0.2, 0.3, 0.5]},
         "significance": [
             {"left": 1, "right": 2, "label": "*"},
             {"left": "Control", "right": "Treated", "label": "**"},
             {"left": "point-0001", "right": 3, "label": "p=0.012"},
         ]},
        {"title": "Sig2", "source": "explicit",
         "points": [{"label": "A", "y": 1.0}, {"label": "B", "y": 2.0}],
         "significance": [{"left": "A", "right": "B", "label": "ns"}]},
    ], width=960, height=520, title="Significance")
    fig = res.get("figure", {})
    p = fig.get("panels", [{}])[0]
    markers = p.get("significanceMarkers", [])
    pts = p.get("points", [])
    s01_ok = (res.get("ok") and len(markers) == 3
              and [m["markerId"] for m in markers] == ["sig-0001", "sig-0002", "sig-0003"]
              and [m["leftIndex"] for m in markers] == [1, 1, 1]
              and [m["rightIndex"] for m in markers] == [2, 2, 3]
              and [m["span"] for m in markers] == [1, 1, 2]
              and [m["label"] for m in markers] == ["*", "**", "p=0.012"]
              and all(m["leftPointId"] == pts[m["leftIndex"] - 1]["pointId"]
                      and m["rightPointId"] == pts[m["rightIndex"] - 1]["pointId"]
                      and close(m["leftXPx"], pts[m["leftIndex"] - 1]["xPx"])
                      and close(m["rightXPx"], pts[m["rightIndex"] - 1]["xPx"])
                      and close(m["labelXPx"], (m["leftXPx"] + m["rightXPx"]) / 2.0)
                      and close(m["tickBottomYPx"], m["bracketYPx"] + 5.0)
                      and m["bracketYPx"] < min(pt["errorBar"]["topPx"] for pt in pts)
                      for m in markers)
              and markers[1]["bracketYPx"] < markers[0]["bracketYPx"])
    # grouped sourceId significance
    gs, glay, g1, g2, s1, s2 = grouped_session("c06-s01-g")
    gres = gs.create_figure([
        {"title": "Grouped Sig", "source": "session", "groups": [g1, g2],
         "errorBars": {"kind": "sd"},
         "significance": [{"left": g1, "right": g2, "label": "†"}]},
        {"title": "Grouped Sig2", "source": "session", "groups": [g1, g2]},
    ], width=960, height=520, title="Grouped Sig")
    gp = (gres.get("figure") or {}).get("panels", [{}])[0]
    gm = gp.get("significanceMarkers", [])
    g_ok = (gres.get("ok") and len(gm) == 1 and gm[0]["label"] == "†"
            and gm[0]["leftPointId"] == gp["points"][0]["pointId"]
            and gm[0]["rightPointId"] == gp["points"][1]["pointId"]
            and close(gm[0]["leftXPx"], gp["points"][0]["xPx"])
            and close(gm[0]["rightXPx"], gp["points"][1]["xPx"])
            and gm[0]["bracketYPx"] < min(pt["errorBar"]["topPx"] for pt in gp["points"]))
    check("S01_significance_brackets_resolve_ids_labels_x_and_pixels", s01_ok and g_ok,
          {"markers": markers, "panelAxis": p.get("axis"),
           "groupedMarkers": gm, "groupedPoints": [{"xPx": pt["xPx"], "topPx": pt["errorBar"]["topPx"]}
                                                   for pt in gp.get("points", [])]})

    # S02 significance validation errors and atomic update
    s2 = explicit_session("c06-s02")
    base_spec = [
        {"title": "P1", "source": "explicit",
         "points": [{"label": "A", "y": 1.0}, {"label": "A", "y": 2.0},
                    {"label": "B", "y": 3.0}],
         "significance": [{"left": 1, "right": 2, "label": "ok"}]},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 1.0}, {"label": "D", "y": 2.0}]},
    ]
    good = s2.create_figure(base_spec, width=860, height=460, title="Sig Errors")
    if good.get("ok"):
        pass
    snap0 = s2.to_snapshot()
    fig0 = copy.deepcopy(s2.figure)
    undo0 = (len(s2.undo_stack), len(s2.redo_stack))
    serrs = {}
    serrs["unknown"] = record_error("S02_unknown", s2.create_figure([
        {"title": "P1", "source": "explicit",
         "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
         "significance": [{"left": "nope", "right": "B", "label": "*"}]},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    serrs["ambiguous"] = record_error("S02_ambiguous", s2.create_figure([
        {"title": "P1", "source": "explicit",
         "points": [{"label": "A", "y": 1}, {"label": "A", "y": 2}],
         "significance": [{"left": "A", "right": 2, "label": "*"}]},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    serrs["range"] = record_error("S02_range", s2.create_figure([
        {"title": "P1", "source": "explicit",
         "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
         "significance": [{"left": 1, "right": 9, "label": "*"}]},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    serrs["span"] = record_error("S02_span", s2.create_figure([
        {"title": "P1", "source": "explicit",
         "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
         "significance": [{"left": 2, "right": 1, "label": "*"}]},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    serrs["empty"] = record_error("S02_empty", s2.create_figure([
        {"title": "P1", "source": "explicit",
         "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
         "significance": [{"left": 1, "right": 2, "label": "   "}]},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    serrs["tooLong"] = record_error("S02_too_long", s2.create_figure([
        {"title": "P1", "source": "explicit",
         "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
         "significance": [{"left": 1, "right": 2, "label": "x" * 33}]},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    serrs["notList"] = record_error("S02_not_list", s2.create_figure([
        {"title": "P1", "source": "explicit",
         "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
         "significance": {"left": 1, "right": 2, "label": "*"}},
        {"title": "P2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    serrs["missing"] = record_error("S02_missing", s2.create_figure([
        {"title": "P1", "source": "explicit",
         "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
         "significance": [{"left": 1, "right": 2}]},
        {"title": "P3", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460))
    bad_update = record_error("S02_update_bad", s2.set_panel_significance(
        "panel-0001", [{"left": 1, "right": 99, "label": "*"}]))
    unchanged2 = (s2.to_snapshot() == snap0 and s2.figure == fig0
                  and (len(s2.undo_stack), len(s2.redo_stack)) == undo0)
    s02_ok = (good.get("ok")
              and expect_error("unknown", serrs["unknown"], "validation_failed", "unknown_significance_reference")
              and expect_error("ambiguous", serrs["ambiguous"], "validation_failed", "ambiguous_significance_reference")
              and expect_error("range", serrs["range"], "validation_failed", "significance_reference_out_of_range")
              and expect_error("span", serrs["span"], "validation_failed", "invalid_significance_span")
              and expect_error("empty", serrs["empty"], "validation_failed", "empty_significance_label")
              and expect_error("tooLong", serrs["tooLong"], "validation_failed", "significance_label_too_long")
              and expect_error("notList", serrs["notList"], "validation_failed", "invalid_significance_spec")
              and expect_error("missing", serrs["missing"], "validation_failed", "invalid_significance_spec")
              and expect_error("updateBad", bad_update, "validation_failed", "significance_reference_out_of_range")
              and unchanged2)
    check("S02_significance_validation_unknown_ambiguous_span_label_errors_atomic", s02_ok,
          {"errors": {k: (v.get("error", {}).get("code"), v.get("error", {}).get("reason"))
                      for k, v in serrs.items() if isinstance(v, dict)},
           "updateError": bad_update.get("error", {}).get("reason"),
           "unchanged": unchanged2})
    EXTRAS["significance"] = {
        "resolvedMarkers": markers,
        "groupedResolved": gm,
        "errors": {k: {"code": v.get("error", {}).get("code"),
                       "reason": v.get("error", {}).get("reason")}
                   for k, v in serrs.items() if isinstance(v, dict)},
        "updateError": {"code": bad_update.get("error", {}).get("code"),
                        "reason": bad_update.get("error", {}).get("reason")},
    }


def _svg_attr_num(el, attr):
    return float(el.attrib[attr])


def run_svg_tests(schema):
    s = explicit_session("c06-v01")
    spec = synthetic_two_panel_spec()
    res = s.create_figure(spec, width=960, height=520, title="Vector Figure")
    fig = res.get("figure", {})
    snap0 = s.to_snapshot()
    ex = s.export_figure_svg()
    svg = ex.get("svg", "") if isinstance(ex, dict) else ""
    # V01 valid/pure vector/metadata
    root = None
    parse_ok = False
    metadata = {}
    try:
        root = parse_svg(svg)
        parse_ok = True
        desc = next((el for el in root if local_tag(el.tag) == "desc"), None)
        title = next((el for el in root if local_tag(el.tag) == "title"), None)
        metadata = json.loads(desc.text) if desc is not None and desc.text else {}
    except Exception:
        pass
    tags = []
    if root is not None:
        tags = [local_tag(el.tag) for el in root.iter()]
    bad_tags = sorted(set(tags) - ALLOWED_SVG_TAGS)
    forbidden_hits = []
    lowered = svg.lower()
    for tok in ("<image", "<script", "<foreignobject", "base64", "data:image",
                "javascript:", "href=", "xlink:", "<use", "file://"):
        if tok in lowered:
            forbidden_hits.append(tok)
    urls = re.findall(r"https?://[^\s\"'<>]+", svg)
    bad_urls = [u for u in urls if u != SVG_NS]
    desc_ok = (parse_ok and metadata.get("figureId") == fig.get("figureId")
               and metadata.get("figureRevision") == fig.get("figureRevision")
               and metadata.get("title") == fig.get("title")
               and metadata.get("sourceBindings") == fig.get("sourceBindings")
               and metadata.get("errorDefinitions") == fig.get("errorDefinitions")
               and len(metadata.get("panels", [])) == len(fig.get("panels", [])))
    root_attrs_ok = (parse_ok
                     and root.attrib.get("width") == "960" and root.attrib.get("height") == "520"
                     and root.attrib.get("viewBox") == "0 0 960 520"
                     and root.attrib.get("data-figure-id") == fig.get("figureId")
                     and root.attrib.get("data-figure-revision") == fig.get("figureRevision")
                     and root.attrib.get("data-document-version") == fig.get("sourceBindings", {}).get("documentVersion")
                     and root.attrib.get("data-input-digest") == fig.get("sourceBindings", {}).get("inputDigest")
                     and root.attrib.get("data-panel-count") == "2"
                     and root.attrib.get("data-error-definition") == "symmetric,asymmetric")
    title_ok = False
    if parse_ok:
        t_el = next((el for el in root if local_tag(el.tag) == "title"), None)
        title_ok = (t_el is not None
                    and (t_el.text or "") == fig.get("title"))
    v01_ok = (ex.get("ok") and parse_ok and svg.startswith("<?xml")
              and root is not None and local_tag(root.tag) == "svg"
              and root.tag == "{%s}svg" % SVG_NS
              and ('xmlns="%s"' % SVG_NS) in svg
              and not bad_tags and not forbidden_hits and not bad_urls
              and root_attrs_ok and title_ok and desc_ok and len(tags) > 30
              and s.to_snapshot() == snap0
              and 'errorFormula' in json.dumps(metadata)
              and 'inputDigest' in json.dumps(metadata)
              and any("yerrLow" in (p.get("errorBars", {}).get("formula") or "")
                      for p in fig.get("panels", [])))
    check("V01_svg_valid_pure_vector_metadata_and_no_raster_or_scripts", v01_ok,
          {"parseOk": parse_ok, "tags": sorted(set(tags)), "badTags": bad_tags,
           "forbiddenHits": forbidden_hits, "urls": urls, "rootAttrs": dict(root.attrib) if root is not None else None,
           "titleOk": title_ok, "descOk": desc_ok, "tagCount": len(tags)})

    # V02 geometry consistency with figure record
    geo_ok = False
    geo_detail = {}
    if root is not None:
        groups = {el.attrib.get("data-panel-id"): el for el in root.iter()
                  if local_tag(el.tag) == "g" and el.attrib.get("data-panel-id")}
        all_ok = True
        panel_details = []
        for panel in fig.get("panels", []):
            g = groups.get(panel["panelId"])
            if g is None:
                all_ok = False
                continue
            circles = [el for el in g if local_tag(el.tag) == "circle"]
            lines = [el for el in g if local_tag(el.tag) == "line"]
            texts = [el for el in g if local_tag(el.tag) == "text"]
            if len(circles) != len(panel["points"]):
                all_ok = False
            for pt, c in zip(panel["points"], circles):
                if not (close(float(c.attrib["cx"]), pt["xPx"], 1e-5)
                        and close(float(c.attrib["cy"]), pt["yPx"], 1e-5)
                        and close(float(c.attrib["r"]), 4.0, 1e-5)):
                    all_ok = False
                # math consistency of point coordinate and error endpoints
                if not (close(pt["xPx"], expected_x_px(panel, pt["index"]), 1e-7)
                        and close(pt["yPx"], expected_px(panel, pt["value"]), 1e-7)
                        and close(pt["errorBar"]["topPx"], expected_px(panel, pt["value"] + pt["errorHigh"]), 1e-7)
                        and close(pt["errorBar"]["bottomPx"], expected_px(panel, pt["value"] - pt["errorLow"]), 1e-7)):
                    all_ok = False
                # error line/caps present in group lines
                eb = pt["errorBar"]
                def has_line(x1, y1, x2, y2):
                    for ln in lines:
                        if (close(float(ln.attrib["x1"]), x1, 1e-4)
                                and close(float(ln.attrib["y1"]), y1, 1e-4)
                                and close(float(ln.attrib["x2"]), x2, 1e-4)
                                and close(float(ln.attrib["y2"]), y2, 1e-4)):
                            return True
                    return False
                if panel["errorBars"]["kind"] != "none":
                    if not (has_line(pt["xPx"], eb["topPx"], pt["xPx"], eb["bottomPx"])
                            and has_line(eb["capLeftPx"], eb["topPx"], eb["capRightPx"], eb["topPx"])
                            and has_line(eb["capLeftPx"], eb["bottomPx"], eb["capRightPx"], eb["bottomPx"])):
                        all_ok = False
            for marker in panel.get("significanceMarkers", []):
                lx, rx, by, ty = (marker["leftXPx"], marker["rightXPx"],
                                  marker["bracketYPx"], marker["tickBottomYPx"])
                for (x1, y1, x2, y2) in ((lx, by, rx, by), (lx, by, lx, ty), (rx, by, rx, ty)):
                    found = any(close(float(ln.attrib["x1"]), x1, 1e-4)
                                and close(float(ln.attrib["y1"]), y1, 1e-4)
                                and close(float(ln.attrib["x2"]), x2, 1e-4)
                                and close(float(ln.attrib["y2"]), y2, 1e-4)
                                for ln in lines)
                    if not found:
                        all_ok = False
                    if not close(lx, panel["points"][marker["leftIndex"] - 1]["xPx"], 1e-6):
                        all_ok = False
                    if not close(rx, panel["points"][marker["rightIndex"] - 1]["xPx"], 1e-6):
                        all_ok = False
                if not any((t.text or "") == marker["label"]
                           and close(float(t.attrib["x"]), marker["labelXPx"], 1e-4)
                           and close(float(t.attrib["y"]), marker["labelYPx"], 1e-4)
                           for t in texts):
                    all_ok = False
            # x tick labels and y ticks present
            if len(panel["axis"]["xTicks"]) != len(panel["points"]):
                all_ok = False
            panel_details.append({"panelId": panel["panelId"],
                                  "circles": len(circles), "lines": len(lines),
                                  "texts": len(texts),
                                  "pointPx": [{"xPx": pt["xPx"], "yPx": pt["yPx"]}
                                              for pt in panel["points"]]})
        geo_ok = all_ok
        geo_detail = {"panels": panel_details}
    check("V02_svg_geometry_matches_records_axis_errors_brackets_and_labels", geo_ok,
          {"details": geo_detail, "axisSample": [p["axis"] for p in fig.get("panels", [])]})

    # V03 scaling, determinism, invalid width
    ex2 = s.export_figure_svg()
    ex_big = s.export_figure_svg(width=1920)
    ex_15 = s.export_figure_svg(width=1440)
    scale = 1920.0 / 960.0
    scale_15 = 1440.0 / 960.0
    v03_detail = {}
    v03_ok = False
    if ex_big.get("ok") and ex_15.get("ok"):
        try:
            r0 = parse_svg(svg)
            r1 = parse_svg(ex_big["svg"])
            r2 = parse_svg(ex_15["svg"])
            tags0 = [local_tag(e.tag) for e in r0.iter()]
            tags1 = [local_tag(e.tag) for e in r1.iter()]
            tags2 = [local_tag(e.tag) for e in r2.iter()]
            scale_attrs = ("x", "y", "width", "height", "cx", "cy", "r", "x1", "y1",
                           "x2", "y2", "stroke-width", "font-size")
            mismatches = []
            e0 = list(r0.iter())
            e1 = list(r1.iter())
            for i, (a, b) in enumerate(zip(e0, e1)):
                if local_tag(a.tag) != local_tag(b.tag):
                    mismatches.append((i, "tag"))
                    continue
                if local_tag(a.tag) in ("svg", "desc"):
                    continue
                for attr in scale_attrs:
                    if attr in a.attrib:
                        av = float(a.attrib[attr])
                        bv = float(b.attrib[attr])
                        if not close(bv, av * scale, 2e-4):
                            mismatches.append((i, local_tag(a.tag), attr, av, bv))
            # scaling down 1.5 also
            mismatches15 = []
            for i, (a, b) in enumerate(zip(e0, list(r2.iter()))):
                if local_tag(a.tag) in ("svg", "desc"):
                    continue
                if local_tag(a.tag) != local_tag(b.tag):
                    mismatches15.append((i, "tag"))
                    continue
                for attr in scale_attrs:
                    if attr in a.attrib:
                        av = float(a.attrib[attr])
                        bv = float(b.attrib[attr])
                        if not close(bv, av * scale_15, 2e-4):
                            mismatches15.append((i, local_tag(a.tag), attr, av, bv))
            root_big_ok = (r1.attrib.get("width") == "1920"
                           and r1.attrib.get("height") == "1040"
                           and r1.attrib.get("viewBox") == "0 0 1920 1040"
                           and close(ex_big["scale"], 2.0)
                           and r2.attrib.get("width") == "1440"
                           and r2.attrib.get("height") == "780"
                           and r2.attrib.get("viewBox") == "0 0 1440 780"
                           and close(ex_15["scale"], 1.5))
            det_ok = (svg == ex2.get("svg") and ex.get("svgSha256") == ex2.get("svgSha256")
                      and ex.get("svgSha256") == hashlib.sha256(svg.encode("utf-8")).hexdigest())
            pure_big = all(t in ALLOWED_SVG_TAGS for t in set(tags1))
            v03_ok = (tags0 == tags1 == tags2 and not mismatches and not mismatches15
                      and root_big_ok and det_ok and pure_big
                      and ex_big["svg"].count("<circle") == svg.count("<circle")
                      and "<image" not in ex_big["svg"].lower())
            v03_detail = {"tagsEqual": tags0 == tags1 == tags2,
                          "mismatches": mismatches[:5], "mismatches15": mismatches15[:5],
                          "rootBig": {k: r1.attrib.get(k) for k in ("width", "height", "viewBox")},
                          "root15": {k: r2.attrib.get(k) for k in ("width", "height", "viewBox")},
                          "deterministic": det_ok, "pureBig": pure_big}
        except Exception as exc:
            v03_detail = {"exception": repr(exc)}
    bad_width_errors = {}
    for tag_w, val_w, reason in (
            ("zero", 0, "invalid_export_width"),
            ("negative", -10, "invalid_export_width"),
            ("string", "1920", "invalid_export_width"),
            ("nan", float("nan"), "invalid_export_width"),
            ("inf", float("inf"), "invalid_export_width")):
        bad_width_errors[tag_w] = record_error("V03_width_" + tag_w,
                                               s.export_figure_svg(width=val_w))
        v03_ok = v03_ok and expect_error(tag_w, bad_width_errors[tag_w],
                                         "validation_failed", reason)
    no_fig = explicit_session("c06-no-fig")
    nf_export = record_error("V03_no_figure_export", no_fig.export_figure_svg())
    nf_public = record_error("V03_no_figure_public", no_fig.figure_public())
    v03_ok = (v03_ok and s.to_snapshot() == snap0
              and expect_error("noFigExport", nf_export, "not_found", "no_figure")
              and expect_error("noFigPublic", nf_public, "not_found", "no_figure"))
    check("V03_svg_width_scaling_determinism_invalid_width_and_readonly", v03_ok,
          {"scaling": v03_detail, "widthErrors": {k: v.get("error", {}).get("reason")
                                                  for k, v in bad_width_errors.items()},
           "noFigureExport": nf_export.get("error", {}).get("reason"),
           "baseSha": ex.get("svgSha256"), "bigSha": ex_big.get("svgSha256")})
    EXTRAS["svg"] = {
        "vector": {"parseOk": parse_ok, "tags": sorted(set(tags)), "badTags": bad_tags,
                   "forbiddenHits": forbidden_hits, "urls": urls,
                   "rootAttrs": dict(root.attrib) if root is not None else None,
                   "title": fig.get("title"), "descKeys": sorted(metadata.keys())},
        "geometry": geo_detail,
        "scaling": {"detail": v03_detail, "baseSha": ex.get("svgSha256"),
                    "bigSha": ex_big.get("svgSha256"), "scale15": ex_15.get("scale")},
        "svg": svg,
        "widthErrors": {k: {"code": v.get("error", {}).get("code"),
                            "reason": v.get("error", {}).get("reason")}
                        for k, v in bad_width_errors.items()},
    }


def run_snapshot_undo_tests(schema):
    # R01 snapshot optional figure key and reopen exact
    s = explicit_session("c06-r01")
    s_before = s.to_snapshot()
    old_keys = sorted(s_before.keys())
    spec = synthetic_two_panel_spec()
    res = s.create_figure(spec, width=960, height=520, title="Snap Figure")
    figure = copy.deepcopy(s.figure)
    snap_with = json.loads(s.snapshot_json())
    snap_again = json.loads(s.snapshot_json())
    old_part_same = all(snap_with.get(k) == s_before.get(k) for k in old_keys)
    s2 = PrismSession.from_snapshot(snap_with, stats_engine=SpyStatsEngine())
    same_export = s.export_figure_svg().get("svgSha256") == s2.export_figure_svg().get("svgSha256")
    r01_ok = (res.get("ok") and old_keys == sorted([
                  "schema", "sessionId", "table", "analysisColumns", "parameters",
                  "analysisStarted", "graph", "documentVersion", "versionCounter",
                  "runCounter", "result", "resultError", "frozen"])
              and "figure" not in s_before and "figure" in snap_with
              and len(snap_with.keys()) == 14
              and snap_with == snap_again and old_part_same
              and s2.figure == figure and same_export
              and s2.document_version == s.document_version
              and s.stats_engine.calls == [] and s2.stats_engine.calls == [])
    check("R01_snapshot_optional_figure_reopen_exact_and_old_key_shape", r01_ok,
          {"beforeKeys": old_keys, "withFigureKeys": len(snap_with),
           "oldPartSame": old_part_same, "figurePreserved": s2.figure == figure,
           "exportSame": same_export})

    # R02 undo/redo figure create/title/errorbars/significance and errors atomic
    s3 = explicit_session("c06-r02")
    base_table_snap = copy.deepcopy(s3.to_snapshot())
    c = s3.create_figure(spec, width=900, height=480, title="F1")
    f1 = copy.deepcopy(s3.figure)
    rev1 = f1["figureRevision"]
    t = s3.set_figure_title("F2")
    f2 = copy.deepcopy(s3.figure)
    rev2 = f2["figureRevision"]
    eb = s3.set_panel_error_bars("panel-0001", {"kind": "symmetric", "yerr": [0.1, 0.2, 0.3]})
    f3 = copy.deepcopy(s3.figure)
    rev3 = f3["figureRevision"]
    sg = s3.set_panel_significance("panel-0001", [{"left": 1, "right": 3, "label": "***"}])
    f4 = copy.deepcopy(s3.figure)
    rev4 = f4["figureRevision"]
    stack_states = [copy.deepcopy(s3.figure)]
    undo1 = s3.undo()
    st1 = copy.deepcopy(s3.figure)
    undo2 = s3.undo()
    st2 = copy.deepcopy(s3.figure)
    undo3 = s3.undo()
    st3 = copy.deepcopy(s3.figure)
    redo1 = s3.redo()
    rt1 = copy.deepcopy(s3.figure)
    redo2 = s3.redo()
    rt2 = copy.deepcopy(s3.figure)
    redo3 = s3.redo()
    rt3 = copy.deepcopy(s3.figure)
    undo_a = s3.undo()
    st_a = copy.deepcopy(s3.figure)
    undo_b = s3.undo()
    st_b = copy.deepcopy(s3.figure)
    undo_c = s3.undo()
    st_c = copy.deepcopy(s3.figure)
    undo_d = s3.undo()
    s3_removed = copy.deepcopy(s3.figure)
    redo_create = s3.redo()
    s3_restored = copy.deepcopy(s3.figure)
    # errors atomic
    err_title = record_error("R02_bad_title", s3.set_figure_title(" "))
    err_panel = record_error("R02_unknown_panel", s3.set_panel_significance("panel-9999", []))
    snap_before_errors = s3.to_snapshot()
    stack_before_errors = (len(s3.undo_stack), len(s3.redo_stack))
    err_create = record_error("R02_bad_create", s3.create_figure(
        [{"title": "X", "source": "explicit", "points": [{"label": "A", "y": 1}]}],
        width=900, height=480))
    errors_atomic = (s3.to_snapshot() == snap_before_errors
                     and (len(s3.undo_stack), len(s3.redo_stack)) == stack_before_errors)
    data_unchanged = (s3.to_snapshot()["table"] == base_table_snap["table"]
                      and s3.document_version == base_table_snap["documentVersion"]
                      and s3.result == base_table_snap["result"]
                      and s3.analysis_started == base_table_snap["analysisStarted"])
    r02_ok = (c.get("ok") and t.get("ok") and eb.get("ok") and sg.get("ok")
              and rev1 == "f1" and rev2 == "f2" and rev3 == "f3" and rev4 == "f4"
              and f1 != f2 and f2 != f3 and f3 != f4
              and undo1.get("ok") and st1 == f3
              and undo2.get("ok") and st2 == f2
              and undo3.get("ok") and st3 == f1
              and redo1.get("ok") and rt1 == f2
              and redo2.get("ok") and rt2 == f3
              and redo3.get("ok") and rt3 == f4
              and undo_a.get("ok") and st_a == f3
              and undo_b.get("ok") and st_b == f2
              and undo_c.get("ok") and st_c == f1
              and undo_d.get("ok") and s3_removed is None
              and redo_create.get("ok") and s3_restored == f1
              and expect_error("bad_title", err_title, "validation_failed", "invalid_figure_title")
              and expect_error("unknown_panel", err_panel, "validation_failed", "unknown_panel")
              and expect_error("bad_create", err_create, "validation_failed", "invalid_panel_count")
              and errors_atomic and data_unchanged
              and len(s3.stats_engine.calls) == 0)
    check("R02_figure_create_update_undo_redo_and_error_atomicity", r02_ok,
          {"revisions": [rev1, rev2, rev3, rev4],
           "undoStates": [st3.get("title"), st2.get("title"), st1.get("title")],
           "redoRevs": [rt1.get("figureRevision"), rt2.get("figureRevision"), rt3.get("figureRevision")],
           "undoCreate": [s3_removed is None, s3_restored.get("figureRevision")],
           "errors": {"title": err_title.get("error", {}).get("reason"),
                      "panel": err_panel.get("error", {}).get("reason"),
                      "create": err_create.get("error", {}).get("reason")},
           "errorsAtomic": errors_atomic, "dataUnchanged": data_unchanged})
    EXTRAS["snapshotUndo"] = {
        "r01": {"oldKeys": old_keys, "withFigureKeys": len(snap_with),
                "oldPartSame": old_part_same, "figureReopenEqual": s2.figure == figure,
                "exportSame": same_export},
        "r02": {"revisions": [rev1, rev2, rev3, rev4],
                "undoRestored": [st3 == f1, st2 == f2, st1 == f3],
                "redoRestored": [rt1 == f2, rt2 == f3, rt3 == f4],
                "createUndoRemoved": s3_removed is None,
                "errorsAtomic": errors_atomic, "dataUnchanged": data_unchanged,
                "errorReasons": [err_title.get("error", {}).get("reason"),
                                 err_panel.get("error", {}).get("reason"),
                                 err_create.get("error", {}).get("reason")]},
    }


def run_unicode_boundary_tests(schema):
    # U01 Unicode/XML escaping
    s = explicit_session("c06-u01")
    title = '图表 <A> & "B"'
    ptitle = '面板 <一> & 二'
    spec = [
        {"title": ptitle, "xLabel": "分组", "yLabel": "值", "source": "explicit",
         "points": [{"label": "对照<组>&1", "y": 1.0},
                    {"label": "实验\"组\"", "y": 2.5}],
         "errorBars": {"kind": "symmetric", "yerr": [0.2, 0.3]},
         "significance": [{"left": "对照<组>&1", "right": "实验\"组\"",
                           "label": "显著 *"}]},
        {"title": "第二面板", "source": "explicit",
         "points": [{"label": "甲", "y": 2.0}, {"label": "乙", "y": 3.0}]},
    ]
    res = s.create_figure(spec, width=920, height=480, title=title)
    fig = res.get("figure", {})
    ex = s.export_figure_svg()
    svg = ex.get("svg", "")
    root_ok = False
    texts = []
    try:
        root = parse_svg(svg)
        root_ok = True
        texts = [(local_tag(el.tag), el.text or "", dict(el.attrib)) for el in root.iter()]
    except Exception:
        pass
    u01_ok = (res.get("ok") and root_ok
              and fig.get("title") == title
              and fig["panels"][0]["title"] == ptitle
              and [p["label"] for p in fig["panels"][0]["points"]] == ["对照<组>&1", "实验\"组\""]
              and fig["panels"][0]["significanceMarkers"][0]["label"] == "显著 *"
              and any(t == title and tag == "title" for tag, t, a in texts)
              and any(t == ptitle and tag == "text" for tag, t, a in texts)
              and any(t == "对照<组>&1" and tag == "text" for tag, t, a in texts)
              and any(t == "实验\"组\"" and tag == "text" for tag, t, a in texts)
              and any(t == "显著 *" and tag == "text" for tag, t, a in texts)
              and "&lt;A&gt;" in svg and "&amp;" in svg and "&quot;" in svg
              and "显著 *" in svg)
    s2 = PrismSession.from_snapshot(json.loads(s.snapshot_json()), stats_engine=SpyStatsEngine())
    u01_ok = u01_ok and s2.export_figure_svg().get("svgSha256") == ex.get("svgSha256")
    check("U01_unicode_chinese_and_xml_escaping_snapshot_reopen", u01_ok,
          {"title": title, "panelTitle": ptitle,
           "points": [p["label"] for p in fig.get("panels", [{}])[0].get("points", [])],
           "markerLabel": fig.get("panels", [{}])[0].get("significanceMarkers", [{}])[0].get("label")
           if fig.get("panels", [{}])[0].get("significanceMarkers") else None,
           "xmlParseOk": root_ok, "exportSame": s2.export_figure_svg().get("svgSha256") == ex.get("svgSha256")})

    # U02 boundaries: 12 panel grid, invalid 13, long labels, yRange, values
    s2 = explicit_session("c06-u02")
    twelve = []
    for i in range(12):
        twelve.append({"title": "P%d" % (i + 1), "source": "explicit",
                       "points": [{"label": "A", "y": float(i + 1)},
                                  {"label": "B", "y": float(i + 2)}]})
    res12 = s2.create_figure(twelve, width=960, height=520, title="Twelve", rows=3, cols=4)
    fig12 = res12.get("figure", {})
    errs = {}
    errs["count13"] = record_error("U02_13panels", s2.create_figure(
        twelve + [{"title": "P13", "source": "explicit",
                   "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}]}],
        width=960, height=520))
    errs["longTitle"] = record_error("U02_long_title", s2.create_figure(
        [{"title": "T" * 121, "source": "explicit",
          "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}]}, twelve[1]],
        width=960, height=520))
    errs["longAxis"] = record_error("U02_long_axis", s2.create_figure(
        [{"title": "T", "xLabel": "L" * 81, "source": "explicit",
          "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}]}, twelve[1]],
        width=960, height=520))
    errs["nanY"] = record_error("U02_nan_y", s2.create_figure(
        [{"title": "T", "source": "explicit",
          "points": [{"label": "A", "y": float("nan")}, {"label": "B", "y": 2}]}, twelve[1]],
        width=960, height=520))
    errs["infY"] = record_error("U02_inf_y", s2.create_figure(
        [{"title": "T", "source": "explicit",
          "points": [{"label": "A", "y": float("inf")}, {"label": "B", "y": 2}]}, twelve[1]],
        width=960, height=520))
    errs["boolY"] = record_error("U02_bool_y", s2.create_figure(
        [{"title": "T", "source": "explicit",
          "points": [{"label": "A", "y": True}, {"label": "B", "y": 2}]}, twelve[1]],
        width=960, height=520))
    errs["strY"] = record_error("U02_str_y", s2.create_figure(
        [{"title": "T", "source": "explicit",
          "points": [{"label": "A", "y": "4"}, {"label": "B", "y": 2}]}, twelve[1]],
        width=960, height=520))
    errs["emptyPoints"] = record_error("U02_empty_points", s2.create_figure(
        [{"title": "T", "source": "explicit", "points": []}, twelve[1]],
        width=960, height=520))
    errs["dupPointId"] = record_error("U02_dup_point_id", s2.create_figure(
        [{"title": "T", "source": "explicit",
          "points": [{"pointId": "p", "label": "A", "y": 1},
                     {"pointId": "p", "label": "B", "y": 2}]}, twelve[1]],
        width=960, height=520))
    errs["badYRange"] = record_error("U02_bad_y_range", s2.create_figure(
        [{"title": "T", "source": "explicit", "yRange": [5, 1],
          "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}]}, twelve[1]],
        width=960, height=520))
    errs["narrowYRange"] = record_error("U02_narrow_y_range", s2.create_figure(
        [{"title": "T", "source": "explicit", "yRange": [1.5, 3],
          "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}]}, twelve[1]],
        width=960, height=520))
    # explicit yRange accepted; significance label exactly 32 accepted
    ok_range = s2.create_figure([
        {"title": "R", "source": "explicit", "yRange": [0, 10],
         "points": [{"label": "A", "y": 1}, {"label": "B", "y": 2}],
         "significance": [{"left": 1, "right": 2, "label": "x" * 32}]},
        {"title": "R2", "source": "explicit",
         "points": [{"label": "C", "y": 3}, {"label": "D", "y": 4}]},
    ], width=860, height=460, title="Range")
    rr = ok_range.get("figure", {})
    u02_ok = (res12.get("ok") and fig12.get("grid", {}).get("rows") == 3
              and fig12.get("grid", {}).get("cols") == 4
              and [p["panelId"] for p in fig12.get("panels", [])]
              == ["panel-%04d" % i for i in range(1, 13)]
              and all(p["plotRect"]["width"] >= 40 and p["plotRect"]["height"] >= 30
                      for p in fig12.get("panels", []))
              and expect_error("count13", errs["count13"], "validation_failed", "invalid_panel_count")
              and expect_error("longTitle", errs["longTitle"], "validation_failed", "invalid_panel_title")
              and expect_error("longAxis", errs["longAxis"], "validation_failed", "invalid_axis_label")
              and expect_error("nanY", errs["nanY"], "validation_failed", "non_finite_value")
              and expect_error("infY", errs["infY"], "validation_failed", "non_finite_value")
              and expect_error("boolY", errs["boolY"], "validation_failed", "non_numeric_value")
              and expect_error("strY", errs["strY"], "validation_failed", "non_numeric_value")
              and expect_error("emptyPoints", errs["emptyPoints"], "validation_failed", "empty_panel_data")
              and expect_error("dupPointId", errs["dupPointId"], "validation_failed", "duplicate_point_id")
              and expect_error("badYRange", errs["badYRange"], "validation_failed", "invalid_y_range")
              and expect_error("narrowYRange", errs["narrowYRange"], "validation_failed", "y_range_does_not_cover_data")
              and ok_range.get("ok")
              and rr["panels"][0]["axis"]["mode"] == "explicit"
              and rr["panels"][0]["axis"]["yMin"] == 0.0
              and rr["panels"][0]["axis"]["yMax"] == 10.0
              and len(rr["panels"][0]["axis"]["yTicks"]) == 5
              and rr["panels"][0]["significanceMarkers"][0]["label"] == "x" * 32
              and s2.figure == rr)
    check("U02_boundaries_12_panels_long_labels_y_range_nonfinite_values", u02_ok,
          {"twelvePanelCount": len(fig12.get("panels", [])),
           "grid": fig12.get("grid"),
           "errors": {k: (v.get("error", {}).get("code"), v.get("error", {}).get("reason"))
                      for k, v in errs.items()},
           "explicitRangeAxis": rr.get("panels", [{}])[0].get("axis")})
    EXTRAS["unicodeBoundary"] = {
        "unicode": {"title": title, "panelTitle": ptitle,
                    "points": [p["label"] for p in fig.get("panels", [{}])[0].get("points", [])],
                    "markerLabel": fig.get("panels", [{}])[0].get("significanceMarkers", [{}])[0].get("label")
                    if fig.get("panels", [{}])[0].get("significanceMarkers") else None,
                    "xmlParseOk": root_ok},
        "boundaries": {"twelvePanelIds": [p["panelId"] for p in fig12.get("panels", [])],
                       "grid": fig12.get("grid"),
                       "rangeAxis": rr.get("panels", [{}])[0].get("axis"),
                       "errors": {k: {"code": v.get("error", {}).get("code"),
                                      "reason": v.get("error", {}).get("reason")}
                                  for k, v in errs.items()}},
        "boundaryStatic": EXTRAS.pop("boundary", {}),
    }


def run_capabilities(schema):
    profile = c06_profile_info()
    cap = c06_capability_report()
    cap2 = c06_capability_report()
    ext = c06_unverified_external_report()
    statuses = {c["id"]: c["status"] for c in cap.get("capabilities", [])}
    a01_ok = (profile.get("profileId") == "prism-c06-headless"
              and profile.get("task") == "EXT-C06"
              and profile.get("catalogId") == "C06"
              and profile.get("gapCardId") == "GAP-EXT-prism-C06-macos-arm64"
              and cap.get("total") == 8
              and cap.get("summary") == {"supported": 5, "limited_degradation": 0,
                                         "unsupported": 1, "unverified_external": 2}
              and statuses.get("C06_multipanel_figure_layout") == "supported"
              and statuses.get("C06_error_bars_explicit") == "supported"
              and statuses.get("C06_error_bars_grouped_sd_sem") == "supported"
              and statuses.get("C06_significance_markers") == "supported"
              and statuses.get("C06_deterministic_vector_svg_export") == "supported"
              and statuses.get("prism_figure_desktop_layout_export_parity") == "unverified_external"
              and statuses.get("prism_font_metrics_text_rendering_subjective_clarity") == "unverified_external"
              and statuses.get("prism_pdf_eps_pzfx_gui_drag_interactive_export") == "unsupported"
              and cap == cap2
              and ext.get("verified") is False
              and ext.get("profileId") == "prism-c06-headless"
              and all(v is False for v in ext.get("features", {}).values())
              and "not launch" in ext.get("noLaunchStatement", "").lower()
              and "internal headless" in cap.get("disclaimer", "").lower()
              and "unverified" in cap.get("disclaimer", "").lower())
    check("A01_c06_capabilities_profile_and_external_unverified_report", a01_ok,
          {"profile": profile, "summary": cap.get("summary"), "statuses": statuses,
           "externalVerified": ext.get("verified"), "externalFeatures": ext.get("features")})
    EXTRAS["capabilities"] = {"profile": profile, "capabilityReport": cap,
                              "unverifiedExternalReport": ext}


def run_error_schema_check(schema):
    invalid = []
    for item in ALL_ERRORS:
        errs = vdef(schema, "ErrorResponse", item["response"])
        if errs:
            invalid.append({"tag": item["tag"], "errors": errs[:3]})
    reasons = sorted(set((item["response"].get("error") or {}).get("reason")
                         for item in ALL_ERRORS))
    ok = len(ALL_ERRORS) >= 30 and not invalid
    check("B05_all_recorded_errors_pact_1_0_0_error_response_schema_valid", ok,
          {"errorCount": len(ALL_ERRORS), "invalid": invalid[:5], "reasons": reasons})
    EXTRAS["snapshotUndo"]["errorSchema"] = {"count": len(ALL_ERRORS),
                                             "invalid": invalid, "reasons": reasons}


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
    run_layout_tests(SCHEMA)
    run_errorbar_tests(SCHEMA)
    run_significance_tests(SCHEMA)
    run_svg_tests(SCHEMA)
    run_snapshot_undo_tests(SCHEMA)
    run_unicode_boundary_tests(SCHEMA)
    run_capabilities(SCHEMA)
    run_error_schema_check(SCHEMA)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "EXT-C06",
        "contractVersion": "1.0.0",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "C06 headless multi-panel figure layout, explicit/grouped SD/SEM error bars, significance markers, deterministic pure-vector SVG export/scaling, snapshots/undo/errors, capabilities/external report",
        "results": RESULTS,
    }
    (out_dir / "02-ext-c06-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    outputs = [
        ("03-c06-multipanel-layout.json", "layout", "C06 multi-panel grid/explicit layout and session sources"),
        ("04-c06-errorbars-definition-coords.json", "errorbars", "C06 error bar definitions and mapped coordinates"),
        ("05-c06-significance-markers.json", "significance", "C06 significance marker resolution and bracket geometry"),
        ("06-c06-svg-vector-scale-determinism.json", "svg", "C06 pure vector SVG validation, geometry consistency, scaling and determinism"),
        ("07-c06-snapshot-undo-errors.json", "snapshotUndo", "C06 snapshot optional figure key, reopen, undo/redo and error schema"),
        ("08-c06-unicode-boundary-static.json", "unicodeBoundary", "C06 Unicode/XML escaping and boundaries/static checks"),
        ("09-c06-capabilities-external.json", "capabilities", "C06 capability profile and unverified external report"),
    ]
    for fname, key, scenario in outputs:
        (out_dir / fname).write_text(
            json.dumps({"task": "EXT-C06", "scenario": scenario, "result": EXTRAS.get(key, {})},
                       ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY EXT-C06 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
