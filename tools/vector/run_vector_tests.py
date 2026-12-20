#!/usr/bin/env python3
"""MOD-K test suite (Illustrator-style vector layout + read-only SVG renderer).

Pure Python 3.9 standard library; synthetic scene fixture is written only inside
the fresh --workdir.  No GUI/Illustrator launch, no network, no downloads or
third-party dependencies.  Run from repository root:
  python3 tests/vector/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import math
import platform
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from adapters.vector_render import (DOCUMENT_SCHEMA as ADAPTER_DOC_SCHEMA,  # noqa: E402
                                    RENDERER_NAME, RENDERER_VERSION, SVG_SCHEMA,
                                    capabilities as renderer_capabilities,
                                    render_document, render_svg)
from editors.vector import (CAPABILITIES, CONTRACT_VERSION, DOCUMENT_SCHEMA,  # noqa: E402
                            PROFILE_ID, VectorSession, capability_diff,
                            unverified_external_report)
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
WORKDIR = None
TOL_A = 1e-9
TOL_R = 1e-8

K03_FIXTURE = {
    "sceneId": "k03-two-independent-linked-frames",
    "task": "MOD-K",
    "artboard": {"width": 800, "height": 600},
    "title": {"shapeType": "rect", "x": 40, "y": 16, "width": 720, "height": 28,
              "style": {"fill": "#EEF2F7", "stroke": "#8899AA", "strokeWidth": 1}},
    "frames": [
        {
            "panelLabel": "A", "sourceId": "chart-A", "sourceVersion": 1,
            "frame": {"x": 40, "y": 60, "width": 320, "height": 240,
                      "style": {"fill": "#FFFFFF", "stroke": "#222222",
                                "strokeWidth": 1}},
            "data": {"kind": "bars", "categories": ["ctrl", "treat"],
                     "values": [1.0, 3.0]},
        },
        {
            "panelLabel": "B", "sourceId": "chart-B", "sourceVersion": 1,
            "frame": {"x": 420, "y": 60, "width": 320, "height": 240,
                      "style": {"fill": "#FFFFFF", "stroke": "#111111",
                                "strokeWidth": 1.5}},
            "data": {"kind": "points", "points": [[0, 0], [1, 1], [2, 1],
                                                  [3, 2], [4, 0]]},
        },
    ],
}


class RecalcProbe:
    def __init__(self):
        self.calls = []

    def notify(self, event):
        self.calls.append(copy.deepcopy(event))


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>")
    if len(text) > 1400:
        text = text[:1400] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:320]) if detail else ""))
    return bool(ok)


def close(a, b, tol=TOL_A):
    return abs(float(a) - float(b)) <= tol + TOL_R * abs(float(b))


def sha_bytes(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json")
                      .read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def prestate():
    return json.loads((ROOT / "docs/workstation/evidence/MOD-K/MOD-K-build-01/00-pre-state.json")
                      .read_text(encoding="utf-8"))


def ast_imports(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=str(path))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            out.append(("." * node.level) + (node.module or ""))
    return out


def norm_snapshot(snap):
    x = copy.deepcopy(snap)
    x.pop("sessionId", None)
    return x


def fixture_path():
    return Path(WORKDIR) / "scenes" / "k03-layout.json"


def load_fixture():
    return json.loads(fixture_path().read_text(encoding="utf-8"))


def build_k03_scene(probe=None, session_id="vector-k03"):
    fixture = load_fixture()
    session = VectorSession(session_id=session_id, recalc_port=probe)
    title = fixture["title"]
    s_title = session.add_shape(
        "artboard-0001", "layer-0001", shape_type=title["shapeType"],
        x=title["x"], y=title["y"], width=title["width"], height=title["height"],
        name="Title band", style=title["style"])
    assert s_title.get("ok"), s_title
    a = fixture["frames"][0]
    f_a = session.add_data_frame(
        "artboard-0001", "layer-0001", a["sourceId"], a["sourceVersion"],
        a["data"], panel_label=a["panelLabel"], x=a["frame"]["x"],
        y=a["frame"]["y"], width=a["frame"]["width"],
        height=a["frame"]["height"], name="Panel A frame", style=a["frame"]["style"])
    assert f_a.get("ok"), f_a
    l2 = session.add_layer("artboard-0001", "Panels Right")
    assert l2.get("ok"), l2
    b = fixture["frames"][1]
    f_b = session.add_data_frame(
        "artboard-0001", l2["layer"]["layerId"], b["sourceId"], b["sourceVersion"],
        b["data"], panel_label=b["panelLabel"], x=b["frame"]["x"],
        y=b["frame"]["y"], width=b["frame"]["width"],
        height=b["frame"]["height"], name="Panel B frame", style=b["frame"]["style"])
    assert f_b.get("ok"), f_b
    return session, f_a, f_b, l2


def extract_group(svg, object_id):
    lines = svg.splitlines()
    start = None
    for i, line in enumerate(lines):
        if ('data-object-id="%s"' % object_id) in line and line.lstrip().startswith("<g "):
            start = i
            break
    if start is None:
        return None
    indent = lines[start][:len(lines[start]) - len(lines[start].lstrip())]
    for j in range(start + 1, len(lines)):
        if lines[j] == indent + "</g>":
            return "\n".join(lines[start:j + 1])
    return None


def build_align_scene(probe=None, session_id="vector-align"):
    session = VectorSession(session_id=session_id, recalc_port=probe)
    specs = [
        ("rect", 10, 10, 20, 40, False),
        ("rect", 80, 60, 30, 20, False),
        ("ellipse", 200, 130, 10, 10, False),
        ("rect", 150, 90, 15, 15, True),
    ]
    ids = []
    for st, x, y, w, h, locked in specs:
        res = session.add_shape("artboard-0001", "layer-0001", shape_type=st,
                                x=x, y=y, width=w, height=h, locked=locked)
        assert res.get("ok"), res
        ids.append(res["object"]["objectId"])
    sel = session.marquee_select("artboard-0001",
                                 {"x": 0, "y": 0, "width": 400, "height": 300})
    assert sel.get("ok"), sel
    return session, ids


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version_and_frozen_contracts_56",
          CONTRACT_VERSION == "1.0.0",
          {"contractVersion": CONTRACT_VERSION})
    ev = ROOT / "docs/workstation/evidence/PACT-01/PACT-01-build-01/01-contract-overview.txt"
    expected = {}
    for line in ev.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and len(parts[0]) == 64:
            expected[parts[2].strip()] = parts[0]
    diffs = []
    for base in ("contracts", "tests/contracts"):
        for p in sorted((ROOT / base).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                rel = str(p.relative_to(ROOT))
                if expected.get(rel) != sha_bytes(p.read_bytes()):
                    diffs.append(rel)
    check("B02_frozen_contracts_unchanged_56_files",
          len(expected) == 56 and not diffs,
          {"compared": len(expected), "diffs": diffs})

    pre = prestate()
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
        "tools/demo02/run_demo02_tests.py",
        "tools/document/run_document_tests.py",
        "tools/events/run_events_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/image/run_image_tests.py",
        "tools/plots/run_plots_tests.py",
        "tools/prism/run_prism_tests.py",
        "tools/references/run_references_tests.py",
        "tools/slides/run_slides_tests.py",
        "tools/statistics/run_statistics_tests.py",
        "tools/wps/run_wps_tests.py",
    }
    fix_guard_changed = []
    for fg_rel in sorted(fix_guard_scope):
        gp = ROOT / fg_rel
        pre_hash = pre.get("protectedTreeHashes", {}).get(fg_rel)
        if not gp.exists() or sha_bytes(gp.read_bytes()) != pre_hash:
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
        if not ep.exists() or sha_bytes(ep.read_bytes()) != pre_hash:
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
        differs = not p.exists() or sha_bytes(p.read_bytes()) != h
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
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists()
                 or sha_bytes((ROOT / rel).read_bytes()) != h]
    check("B03_prestate_protected_old_files_and_reference_fixtures_unchanged",
          pre.get("protectedTreeFileCount") == len(pre.get("protectedTreeHashes", {}))
          and pre.get("protectedTreeFileCount", 0) > 1300 and not changed
          and ext_a04_required.issubset(set(ext_a04_changed))
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope)
          and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
          and pre.get("contractsFrozenCheck", {}).get("diff") == [],
          {"protectedFiles": pre.get("protectedTreeFileCount"),
           "changedCount": len(changed), "changedSample": changed[:10],
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed),
           "referenceCompared": len(pre.get("referenceHashes", {})),
           "referenceDiffs": ref_diffs,
           "contractsDiff": pre.get("contractsFrozenCheck", {}).get("diff")})

    forbidden = [
        "numpy", "pandas", "scipy", "matplotlib", "PIL", "Pillow", "cairo",
        "tkinter", "PyQt", "PySide", "subprocess", "socket", "sqlite3", "urllib",
        "requests", "open(", "read_bytes(", "write_bytes(", "Path(", "os.system",
        "Popen", "Illustrator.app", "/Applications/Adobe", "ExtendScript",
    ]
    allowed = {"__future__", "copy", "hashlib", "json", "math"}
    editor_files = sorted((ROOT / "editors/vector").glob("*.py"))
    bad_editor = []
    tokens_editor = []
    for fp in editor_files:
        for mod in ast_imports(fp):
            if mod.startswith(".") or mod in allowed:
                continue
            bad_editor.append((fp.name, mod))
        text = fp.read_text(encoding="utf-8")
        for tok in forbidden:
            if tok in text:
                tokens_editor.append((fp.name, tok))
    check("B04_editor_vector_imports_stdlib_and_same_package_only_no_io_gui",
          len(editor_files) >= 4 and not bad_editor and not tokens_editor,
          {"editorFiles": [f.name for f in editor_files],
           "badImports": bad_editor, "badTokens": tokens_editor})

    adapter_files = sorted((ROOT / "adapters/vector_render").glob("*.py"))
    bad_adapter = []
    tokens_adapter = []
    for fp in adapter_files:
        for mod in ast_imports(fp):
            if mod.startswith(".") or mod in allowed:
                continue
            bad_adapter.append((fp.name, mod))
        text = fp.read_text(encoding="utf-8")
        for tok in forbidden:
            if tok in text:
                tokens_adapter.append((fp.name, tok))
    check("B05_vector_render_adapter_imports_stdlib_and_self_only_no_io_gui",
          len(adapter_files) >= 3 and not bad_adapter and not tokens_adapter,
          {"adapterFiles": [f.name for f in adapter_files],
           "badImports": bad_adapter, "badTokens": tokens_adapter})

    wrapper = ROOT / "tests/vector/run_tests.py"
    wrapper_imports = ast_imports(wrapper)
    wrapper_bad = [m for m in wrapper_imports
                   if m not in ("__future__", "os", "subprocess", "sys", "pathlib")]
    check("B06_thin_wrapper_stdlib_only_and_readmes_exist",
          not wrapper_bad and (ROOT / "tests/vector/README.md").is_file()
          and (ROOT / "editors/vector/README.md").is_file()
          and (ROOT / "adapters/vector_render/README.md").is_file(),
          {"wrapperImports": wrapper_imports, "wrapperBad": wrapper_bad})

    s = VectorSession(session_id="vector-errors")
    s.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                x=10, y=10, width=20, height=20)
    s.marquee_select("artboard-0001", {"x": 0, "y": 0, "width": 50, "height": 50})
    envs = [
        s.get_artboard("artboard-404"),
        s.marquee_select("artboard-0001", {"x": 0, "y": 0, "width": 0, "height": 5}),
        s.move_selection("bad", 1),
        s.set_object_geometry("shape-0001", width=-5),
        s.add_shape("artboard-0001", "layer-0001", shape_type="path"),
        s.update_frame_data("frame-404", 2, {"kind": "bars",
                                             "categories": ["a"], "values": [1]}),
    ]
    valid = [vdef(schema, "ErrorResponse", e) == [] for e in envs]
    check("B07_error_envelopes_pact_schema_valid",
          all(valid) and all(e.get("ok") is False for e in envs)
          and envs[0]["error"]["reason"] == "artboard_not_found"
          and envs[1]["error"]["reason"] == "invalid_dimensions"
          and envs[2]["error"]["reason"] == "invalid_number"
          and envs[3]["error"]["reason"] == "invalid_dimensions"
          and envs[4]["error"]["code"] == "unsupported_capability"
          and envs[4]["error"]["reason"] == "unsupported_shape_type"
          and envs[5]["error"]["reason"] == "frame_not_found",
          {"valid": valid,
           "codes": [e["error"]["code"] for e in envs],
           "reasons": [e["error"]["reason"] for e in envs]})

    fp = fixture_path()
    fp.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(K03_FIXTURE, ensure_ascii=False, indent=2) + "\n"
    fp.write_text(raw, encoding="utf-8")
    h_before = sha_bytes(fp.read_bytes())
    loaded = load_fixture()
    third = [m for m in ("numpy", "pandas", "PIL", "Pillow", "cairo", "tkinter",
                         "PyQt5", "PyQt6", "PySide6", "fitz")
             if m in sys.modules]
    check("B08_synthetic_scene_fixture_in_workdir_and_no_canvas_or_third_party_modules",
          loaded == K03_FIXTURE and sha_bytes(fp.read_bytes()) == h_before
          and sha_text(raw) == h_before and not third
          and sorted(p.name for p in fp.parent.iterdir()) == ["k03-layout.json"],
          {"fixture": "scenes/k03-layout.json", "sha256": h_before,
           "bytes": len(raw.encode("utf-8")), "thirdPartyModules": third})


# =========================================================================
# R: renderer adapter checks
# =========================================================================
def build_r01_session():
    s = VectorSession(session_id="vector-r01")
    s.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                x=10, y=20, width=30, height=40,
                style={"fill": "#112233", "stroke": "#445566", "strokeWidth": 2})
    s.add_layer("artboard-0001", "Overlay")
    s.add_shape("artboard-0001", "layer-0002", shape_type="ellipse",
                x=100, y=50, width=60, height=80, locked=True)
    s.add_data_frame("artboard-0001", "layer-0001", "chart-A", 1,
                     {"kind": "bars", "categories": ["对照", "给药"],
                      "values": [1, 3]},
                     panel_label="A", x=200, y=60, width=320, height=240)
    s.add_data_frame("artboard-0001", "layer-0001", "chart-B", 1,
                     {"kind": "points", "points": [[0, 0], [1, 1], [2, 1],
                                                   [3, 2], [4, 0]]},
                     panel_label="B<&", x=40, y=320, width=300, height=220)
    s.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                x=0, y=0, width=5, height=5, visible=False, name="Hidden")
    s.add_layer("artboard-0001", "Hidden Layer")
    s.add_shape("artboard-0001", "layer-0003", shape_type="rect",
                x=1, y=1, width=2, height=2)
    s.set_layer_visible("artboard-0001", "layer-0003", False)
    s.add_artboard("Artboard 2", 400, 300, x=900, y=20)
    s.add_shape("artboard-0002", "layer-0004", shape_type="rect",
                x=5, y=6, width=70, height=80)
    return s


def run_renderer(schema):
    s = build_r01_session()
    snap = s.to_snapshot()
    r1 = render_svg(snap)
    r2 = render_svg(copy.deepcopy(snap))
    svg = r1.get("svg", "")
    check("R01_svg_render_deterministic_order_locked_invisible_panel_labels_and_content",
          r1.get("ok") and r1.get("schema") == SVG_SCHEMA
          and r1.get("renderer") == {"name": RENDERER_NAME, "version": RENDERER_VERSION}
          and r1.get("artboardId") == "artboard-0001"
          and close(r1.get("width"), 800) and close(r1.get("height"), 600)
          and r1.get("format") == "svg"
          and r1.get("svg") == r2.get("svg")
          and r1.get("svgBytes") == r2.get("svgBytes") == len(svg.encode("utf-8"))
          and r1.get("svgSha256") == r2.get("svgSha256") == sha_text(svg)
          and svg.startswith('<?xml version="1.0" encoding="UTF-8"?>\n')
          and '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600" '
              'viewBox="0 0 800 600" data-artboard-id="artboard-0001" '
              'data-renderer="adapters.vector_render/1.0.0">' in svg
          and 'data-role="artboard-background"' in svg
          and r1.get("layerOrder") == ["layer-0001", "layer-0002", "layer-0003"]
          and [o["objectId"] for o in r1.get("exportedObjects", [])]
          == ["shape-0001", "frame-0001", "frame-0002", "shape-0002"]
          and [o["zIndex"] for o in r1.get("exportedObjects", [])] == [0, 1, 2, 3]
          and [o["layerId"] for o in r1.get("exportedObjects", [])]
          == ["layer-0001", "layer-0001", "layer-0001", "layer-0002"]
          and r1.get("skippedHiddenObjectIds") == ["shape-0003", "shape-0004"]
          and r1.get("skippedHiddenLayerIds") == ["layer-0003"]
          and r1.get("lockedObjectIds") == ["shape-0002"]
          and 'data-layer-id="layer-0001" data-layer-index="0" '
              'data-layer-locked="false" data-layer-visible="true"' in svg
          and 'data-layer-id="layer-0002" data-layer-index="1"' in svg
          and 'layer-0003' not in svg
          and 'data-object-id="shape-0004"' not in svg
          and '<rect x="10" y="20" width="30" height="40" fill="#112233" '
              'stroke="#445566" stroke-width="2"/>' in svg
          and '<ellipse cx="130" cy="90" rx="30" ry="40" fill="#1F77B4" '
              'stroke="#000000" stroke-width="1"/>' in svg
          and 'data-object-id="shape-0002" data-object-kind="shape" '
              'data-shape-type="ellipse" data-layer-id="layer-0002" '
              'data-z-index="3" data-locked="true"' in svg
          and '<rect data-role="frame-outer" x="200" y="60" width="320" '
              'height="240" fill="#FFFFFF" stroke="#222222" stroke-width="1"/>' in svg
          and '<text data-role="panel-label" x="212" y="82" '
              'font-family="sans-serif" font-size="18" fill="#222222">A</text>' in svg
          and '>B&lt;&amp;</text>' in svg
          and 'data-link-id="link-0001"' in svg
          and 'data-link-id="link-0002"' in svg
          and 'data-source-id="chart-A"' in svg
          and 'data-source-id="chart-B"' in svg
          and 'data-content-kind="bars"' in svg
          and svg.count('data-bar-index=') == 2
          and 'data-content-kind="points"' in svg
          and svg.count('data-point-index=') == 5
          and 'font-family="sans-serif"' in svg
          and r1.get("panelLabels") == [
              {"objectId": "frame-0001", "panelLabel": "A"},
              {"objectId": "frame-0002", "panelLabel": "B<&"}]
          and r1.get("lockedIncluded") is True and r1.get("hiddenSkipped") is True
          and r1.get("noExternalResources") is True,
          {"renderer": r1.get("renderer"), "svgBytes": r1.get("svgBytes"),
           "svgSha256": r1.get("svgSha256"),
           "layerOrder": r1.get("layerOrder"),
           "exportedObjectIds": r1.get("exportedObjectIds"),
           "skippedHiddenObjectIds": r1.get("skippedHiddenObjectIds"),
           "skippedHiddenLayerIds": r1.get("skippedHiddenLayerIds"),
           "lockedObjectIds": r1.get("lockedObjectIds"),
           "panelLabels": r1.get("panelLabels"),
           "barCount": svg.count("data-bar-index="),
           "pointCount": svg.count("data-point-index=")})
    doc = render_document(snap)
    r2_board = render_svg(snap, artboard_id="artboard-0002")
    check("R01b_render_document_and_second_artboard_deterministic",
          doc.get("ok") and doc.get("schema") == SVG_SCHEMA
          and doc.get("artboardCount") == 2
          and [a["artboardId"] for a in doc.get("artboards", [])]
          == ["artboard-0001", "artboard-0002"]
          and doc["artboards"][0]["svg"] == r1["svg"]
          and r2_board.get("ok") and r2_board.get("artboardId") == "artboard-0002"
          and r2_board.get("exportedObjectIds") == ["shape-0005"]
          and 'width="400" height="300" viewBox="0 0 400 300"' in r2_board["svg"]
          and 'data-artboard-id="artboard-0002"' in r2_board["svg"],
          {"documentArtboards": [a["artboardId"] for a in doc.get("artboards", [])],
           "artboard2Objects": r2_board.get("exportedObjectIds"),
           "artboard2Sha": r2_board.get("svgSha256")})

    bad_format = [render_svg(snap, format=f) for f in ("pdf", "png", "ai")]
    bad_options = [
        render_svg(snap, options={"externalFont": "Arial"}),
        render_svg(snap, options={"rasterize": True}),
        render_svg(snap, options={"mask": True}),
        render_svg(snap, options={"unknown": 1}),
        render_svg(snap, options="bad"),
    ]
    bad_snapshot_schema = render_svg({"schema": "wrong.v1"})
    bad_snapshot_fields = render_svg({"schema": DOCUMENT_SCHEMA,
                                      "contractVersion": CONTRACT_VERSION})
    bad_artboard = render_svg(snap, artboard_id="artboard-404")
    bad_kind = copy.deepcopy(snap)
    bad_kind["objects"]["shape-0001"]["kind"] = "path"
    bad_shape = copy.deepcopy(snap)
    bad_shape["objects"]["shape-0001"]["shapeType"] = "path"
    bad_content = copy.deepcopy(snap)
    bad_content["objects"]["frame-0001"]["content"] = {"kind": "pie", "values": [1]}
    bads = [
        ("pdf", bad_format[0], "unsupported_capability", "unsupported_export_format"),
        ("png", bad_format[1], "unsupported_capability", "unsupported_export_format"),
        ("ai", bad_format[2], "unsupported_capability", "unsupported_export_format"),
        ("font-option", bad_options[0], "unsupported_capability", "unsupported_render_option"),
        ("raster-option", bad_options[1], "unsupported_capability", "unsupported_render_option"),
        ("mask-option", bad_options[2], "unsupported_capability", "unsupported_render_option"),
        ("unknown-option", bad_options[3], "unsupported_capability", "unsupported_render_option"),
        ("options-type", bad_options[4], "invalid_request", "invalid_options"),
        ("schema", bad_snapshot_schema, "unsupported_format", "unsupported_snapshot_schema"),
        ("fields", bad_snapshot_fields, "validation_failed", "invalid_snapshot"),
        ("artboard", bad_artboard, "not_found", "artboard_not_found"),
        ("object-kind", render_svg(bad_kind), "unsupported_capability", "unsupported_object_kind"),
        ("shape-type", render_svg(bad_shape), "unsupported_capability", "unsupported_shape_type"),
        ("content-kind", render_svg(bad_content), "unsupported_capability", "unsupported_frame_data_kind"),
    ]
    got = {n: (res.get("ok"), res.get("error", {}).get("code"),
               res.get("error", {}).get("reason")) for n, res, _c, _r in bads}
    schema_valid = all(vdef(schema, "ErrorResponse", res) == [] for _n, res, _c, _r in bads)
    caps = renderer_capabilities()
    check("R02_adapter_unsupported_matrix_errors_and_capabilities",
          all(got[n] == (False, c, r) for n, _res, c, r in bads)
          and schema_valid
          and caps.get("contractVersion") == CONTRACT_VERSION
          and caps.get("renderer", {}).get("name") == RENDERER_NAME
          and caps.get("supportedFormats") == ["svg"]
          and caps.get("noExternalResources") is True
          and caps.get("noBitmapRasterization") is True
          and caps.get("noExternalFonts") is True
          and caps.get("originalWriteEnabled") is False
          and caps.get("formats", {}).get("svg", {}).get("level") == "deterministic-svg-text-subset"
          and "pdf_export" in caps["formats"]["svg"]["rejectedWith"]["unsupported_capability"]
          and "ai_native_format (.ai/.ait)" in caps["formats"]["svg"]["rejectedWith"]["unsupported_capability"]
          and [x["status"] for x in caps.get("featureMatrix", [])]
          == ["supported", "supported", "supported", "unsupported_capability",
              "unsupported_capability", "unsupported_capability",
              "unsupported_capability", "unsupported_capability",
              "unverified_external"],
          {"results": got, "schemaValid": schema_valid,
           "supportedFormats": caps.get("supportedFormats"),
           "featureMatrix": caps.get("featureMatrix")})


# =========================================================================
# K01: selection and transform
# =========================================================================
def run_k01(schema):
    s = VectorSession(session_id="vector-k01-sel")
    for st, x, y, w, h, vis in [
        ("rect", 10, 10, 20, 20, True),
        ("rect", 50, 10, 20, 20, True),
        ("ellipse", 30, 30, 20, 20, True),
        ("rect", 100, 100, 10, 10, True),
        ("rect", 10, 10, 20, 20, False),
    ]:
        r = s.add_shape("artboard-0001", "layer-0001", shape_type=st,
                        x=x, y=y, width=w, height=h, visible=vis)
        assert r.get("ok"), r
    s.set_object_locked("shape-0002", True)
    version_before_sel = s.document_version
    boundary = s.marquee_select("artboard-0001",
                                {"x": 30, "y": 30, "width": 20, "height": 20})
    strict = s.marquee_select("artboard-0001",
                              {"x": 30.0001, "y": 30.0001, "width": 1, "height": 1})
    add = s.select_object("shape-0004", "add")
    rem = s.select_object("shape-0001", "remove")
    sel = s.get_selection()
    snap_before_bad = s.to_snapshot()
    bads = [
        ("bad-mode", s.marquee_select("artboard-0001",
                                      {"x": 0, "y": 0, "width": 10, "height": 10},
                                      mode="toggle"),
         "validation_failed", "invalid_selection_mode"),
        ("bad-rect", s.marquee_select("artboard-0001", [1, 2, 3]),
         "validation_failed", "invalid_marquee"),
        ("neg-width", s.marquee_select("artboard-0001",
                                       {"x": 0, "y": 0, "width": -1, "height": 10}),
         "validation_failed", "invalid_dimensions"),
        ("bool-width", s.marquee_select("artboard-0001",
                                        {"x": 0, "y": 0, "width": True, "height": 10}),
         "validation_failed", "invalid_number"),
        ("nan-height", s.marquee_select("artboard-0001",
                                        {"x": 0, "y": 0, "width": 10,
                                         "height": float("nan")}),
         "validation_failed", "invalid_number"),
        ("unknown-artboard", s.marquee_select("artboard-404",
                                              {"x": 0, "y": 0, "width": 10,
                                               "height": 10}),
         "not_found", "artboard_not_found"),
        ("select-missing", s.select_object("shape-404"),
         "not_found", "object_not_found"),
    ]
    bad_reasons = {n: (res.get("error", {}).get("code"),
                       res.get("error", {}).get("reason"))
                   for n, res, _c, _r in bads}
    check("K01_01_marquee_closed_boundary_exact_hits_modes_and_errors",
          boundary.get("ok") and boundary.get("boundaryRule") == "closed_intersect"
          and boundary.get("hitObjectIds") == ["shape-0001", "shape-0002", "shape-0003"]
          and boundary.get("selectedObjectIds") == ["shape-0001", "shape-0002", "shape-0003"]
          and strict.get("ok") and strict.get("hitObjectIds") == ["shape-0003"]
          and strict.get("selectedObjectIds") == ["shape-0003"]
          and add.get("ok") and add.get("selectedObjectIds")
          == ["shape-0003", "shape-0004"]
          and rem.get("ok") and rem.get("selectedObjectIds") == ["shape-0003", "shape-0004"]
          and sel.get("count") == 2
          and sel.get("selectedObjectIds") == ["shape-0003", "shape-0004"]
          and s.document_version == version_before_sel
          and all(vdef(schema, "ErrorResponse", res) == [] for _n, res, _c, _r in bads)
          and all(bad_reasons[n] == (c, r) for n, res, c, r in bads)
          and s.to_snapshot() == snap_before_bad
          and s.clear_selection().get("selectedCount") == 0,
          {"boundaryHits": boundary.get("hitObjectIds"),
           "strictTouchGapHits": strict.get("hitObjectIds"),
           "selection": sel.get("selectedObjectIds"),
           "badReasons": bad_reasons, "selectionNoVersionBump": True})

    t = VectorSession(session_id="vector-k01-transform")
    t.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                x=10, y=20, width=100, height=50)
    t.add_shape("artboard-0001", "layer-0001", shape_type="ellipse",
                x=200, y=100, width=40, height=80)
    t.marquee_select("artboard-0001", {"x": 0, "y": 0, "width": 150, "height": 90})
    mv = t.move_selection(15, -5)
    g1 = t.get_object("shape-0001").get("object", {})
    rs1 = t.resize_selection(width=200, lock_aspect=True, anchor="topLeft")
    g2 = t.get_object("shape-0001").get("object", {})
    rs2 = t.resize_selection(height=50, lock_aspect=True, anchor="topLeft")
    g3 = t.get_object("shape-0001").get("object", {})
    snap_before_bad = t.to_snapshot()
    bads = [
        ("aspect-conflict", t.resize_selection(width=80, height=80, lock_aspect=True),
         "validation_failed", "aspect_ratio_mismatch"),
        ("neg-width", t.resize_selection(width=-10), "validation_failed", "invalid_dimensions"),
        ("zero-height", t.resize_selection(height=0), "validation_failed", "invalid_dimensions"),
        ("bool-height", t.resize_selection(height=True), "validation_failed", "invalid_number"),
        ("bad-lock", t.resize_selection(width=80, lock_aspect="yes"),
         "validation_failed", "invalid_boolean"),
        ("bad-anchor", t.resize_selection(width=80, anchor="bottom"),
         "validation_failed", "invalid_anchor"),
        ("no-dims", t.resize_selection(lock_aspect=True),
         "validation_failed", "no_dimensions"),
        ("geom-nan", t.set_object_geometry("shape-0001", x=float("nan")),
         "validation_failed", "invalid_number"),
        ("geom-neg", t.set_object_geometry("shape-0001", x=1, width=-1),
         "validation_failed", "invalid_dimensions"),
        ("geom-conflict", t.set_object_geometry("shape-0001", width=70, height=70,
                                                lock_aspect=True),
         "validation_failed", "aspect_ratio_mismatch"),
        ("geom-empty", t.set_object_geometry("shape-0001"),
         "validation_failed", "no_geometry_change"),
        ("move-nan", t.move_selection(float("inf"), 0),
         "validation_failed", "invalid_number"),
    ]
    bad_reasons = {n: (res.get("error", {}).get("code"),
                       res.get("error", {}).get("reason"))
                   for n, res, _c, _r in bads}
    snap_after_bad = t.to_snapshot()
    rs3 = t.resize_selection(width=80, height=80, lock_aspect=False, anchor="topLeft")
    g4 = t.get_object("shape-0001").get("object", {})
    sg = t.set_object_geometry("shape-0001", x=5.5, y=6.5, width=120, height=60)
    g5 = t.get_object("shape-0001").get("object", {})
    sg2 = t.set_object_geometry("shape-0001", height=30, lock_aspect=True)
    g6 = t.get_object("shape-0001").get("object", {})
    t.clear_selection()
    t.select_object("shape-0002")
    rs4 = t.resize_selection(width=80, lock_aspect=True, anchor="center")
    g7 = t.get_object("shape-0002").get("object", {})
    check("K01_02_move_constrained_resize_free_resize_exact_geometry_and_invalid_no_change",
          mv.get("ok") and close(g1["x"], 25) and close(g1["y"], 15)
          and close(g1["width"], 100) and close(g1["height"], 50)
          and rs1.get("ok") and close(g2["x"], 25) and close(g2["y"], 15)
          and close(g2["width"], 200) and close(g2["height"], 100)
          and close(rs1.get("selectionBoxAfter", {}).get("aspect"), 2.0)
          and close(rs1.get("selectionBoxAfter", {}).get("aspect"), 200.0 / 100.0)
          and rs2.get("ok") and close(g3["width"], 100) and close(g3["height"], 50)
          and close(g3["x"], 25) and close(g3["y"], 15)
          and all(vdef(schema, "ErrorResponse", res) == [] for _n, res, _c, _r in bads)
          and all(bad_reasons[n] == (c, r) for n, res, c, r in bads)
          and snap_after_bad == snap_before_bad
          and rs3.get("ok") and close(g4["width"], 80) and close(g4["height"], 80)
          and close(g4["aspect"] if "aspect" in g4 else 80.0 / 80.0, 1.0)
          and sg.get("ok") and close(g5["x"], 5.5) and close(g5["y"], 6.5)
          and close(g5["width"], 120) and close(g5["height"], 60)
          and sg2.get("ok") and close(g6["width"], 60) and close(g6["height"], 30)
          and close(g6["x"], 5.5) and close(g6["y"], 6.5)
          and rs4.get("ok") and close(g7["x"], 180) and close(g7["y"], 60)
          and close(g7["width"], 80) and close(g7["height"], 160)
          and close(rs4.get("selectionBoxAfter", {}).get("aspect"), 0.5),
          {"moved": [g1["x"], g1["y"], g1["width"], g1["height"]],
           "resize200": [g2["x"], g2["y"], g2["width"], g2["height"]],
           "resizeH50": [g3["x"], g3["y"], g3["width"], g3["height"]],
           "free80x80": [g4["x"], g4["y"], g4["width"], g4["height"]],
           "exactGeometry": [g5["x"], g5["y"], g5["width"], g5["height"]],
           "aspectHeight30": [g6["x"], g6["y"], g6["width"], g6["height"]],
           "centerAnchor": [g7["x"], g7["y"], g7["width"], g7["height"]],
           "badReasons": bad_reasons})

    u = VectorSession(session_id="vector-k01-undo")
    u.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                x=10, y=10, width=100, height=50)
    u.select_object("shape-0001")
    base = u.get_object("shape-0001")["object"]
    m1 = u.move_selection(10, 20)
    r1 = u.resize_selection(width=200, lock_aspect=True, anchor="topLeft")
    s1 = u.set_object_geometry("shape-0001", x=0, y=0, width=300, height=150)
    after_s1 = u.get_object("shape-0001")["object"]
    u1 = u.undo()
    g_after_u1 = u.get_object("shape-0001")["object"]
    u2 = u.undo()
    g_after_u2 = u.get_object("shape-0001")["object"]
    snap_at_u2 = u.to_snapshot()
    u3 = u.undo()
    g_after_u3 = u.get_object("shape-0001")["object"]
    u4 = u.undo()
    after_u4_objects = sorted(u.objects.keys())
    u5 = u.undo()
    r_redo1 = u.redo()
    g_redo1 = u.get_object("shape-0001")["object"]
    r_redo2 = u.redo()
    g_redo2 = u.get_object("shape-0001")["object"]
    r_redo3 = u.redo()
    g_redo3 = u.get_object("shape-0001")["object"]
    r_redo4 = u.redo()
    g_redo4 = u.get_object("shape-0001")["object"]
    r_redo5 = u.redo()
    reopened = VectorSession.from_snapshot(copy.deepcopy(snap_at_u2),
                                           session_id="vector-k01-reopen")
    norm_eq = norm_snapshot(reopened.to_snapshot()) == norm_snapshot(snap_at_u2)
    reopen_obj = reopened.get_object("shape-0001")["object"]
    reopen_undo = reopened.undo()
    reopen_obj_after_undo = reopened.get_object("shape-0001")["object"]
    check("K01_03_multistep_transform_undo_redo_and_snapshot_reopen",
          m1.get("ok") and r1.get("ok") and s1.get("ok")
          and close(base["x"], 10) and close(base["y"], 10)
          and close(after_s1["x"], 0) and close(after_s1["y"], 0)
          and close(after_s1["width"], 300) and close(after_s1["height"], 150)
          and u1.get("ok") and close(g_after_u1["x"], 20)
          and close(g_after_u1["y"], 30) and close(g_after_u1["width"], 200)
          and close(g_after_u1["height"], 100)
          and u2.get("ok") and close(g_after_u2["x"], 20)
          and close(g_after_u2["y"], 30) and close(g_after_u2["width"], 100)
          and close(g_after_u2["height"], 50)
          and u3.get("ok") and close(g_after_u3["x"], 10)
          and close(g_after_u3["y"], 10) and close(g_after_u3["width"], 100)
          and close(g_after_u3["height"], 50)
          and u4.get("ok") and after_u4_objects == []
          and vdef(schema, "ErrorResponse", u5) == []
          and u5.get("error", {}).get("reason") == "empty_undo_stack"
          and r_redo1.get("ok") and close(g_redo1["x"], 10)
          and close(g_redo1["y"], 10) and close(g_redo1["width"], 100)
          and close(g_redo1["height"], 50)
          and r_redo2.get("ok") and close(g_redo2["x"], 20)
          and close(g_redo2["y"], 30) and close(g_redo2["width"], 100)
          and close(g_redo2["height"], 50)
          and r_redo3.get("ok") and close(g_redo3["width"], 200)
          and close(g_redo3["height"], 100)
          and r_redo4.get("ok") and close(g_redo4["x"], 0)
          and close(g_redo4["y"], 0) and close(g_redo4["width"], 300)
          and close(g_redo4["height"], 150)
          and vdef(schema, "ErrorResponse", r_redo5) == []
          and r_redo5.get("error", {}).get("reason") == "empty_redo_stack"
          and norm_eq and reopen_obj == g_after_u2
          and reopen_undo.get("ok")
          and close(reopen_obj_after_undo["x"], 10)
          and close(reopen_obj_after_undo["y"], 10)
          and close(reopen_obj_after_undo["width"], 100)
          and close(reopen_obj_after_undo["height"], 50),
          {"afterStep3": [after_s1["x"], after_s1["y"], after_s1["width"],
                          after_s1["height"]],
           "undo1": [g_after_u1["x"], g_after_u1["y"], g_after_u1["width"],
                     g_after_u1["height"]],
           "undo2": [g_after_u2["x"], g_after_u2["y"], g_after_u2["width"],
                     g_after_u2["height"]],
           "undo3": [g_after_u3["x"], g_after_u3["y"], g_after_u3["width"],
                     g_after_u3["height"]],
           "undo4Objects": after_u4_objects,
           "redo1": [g_redo1["x"], g_redo1["y"], g_redo1["width"],
                     g_redo1["height"]],
           "redo4": [g_redo4["x"], g_redo4["y"], g_redo4["width"],
                     g_redo4["height"]],
           "snapshotReopenEqual": norm_eq,
           "reopenUndoGeometry": [reopen_obj_after_undo["x"],
                                  reopen_obj_after_undo["y"],
                                  reopen_obj_after_undo["width"],
                                  reopen_obj_after_undo["height"]]})
    EXTRAS["k01"] = {
        "marquee": {"boundaryRule": "closed_intersect",
                    "hitObjectIds": ["shape-0001", "shape-0002", "shape-0003"],
                    "strictGapHitObjectIds": ["shape-0003"]},
        "transform": {"afterMove": g1, "afterResizeAspectWidth": g2,
                      "afterResizeAspectHeight": g3, "afterFreeResize": g4,
                      "exactGeometry": g5, "aspectHeight30": g6,
                      "centerAnchor": g7, "badReasons": bad_reasons},
        "undoRedo": {"afterStep3": after_s1, "undo1": g_after_u1,
                     "undo2": g_after_u2, "undo3": g_after_u3,
                     "redo4": g_redo4, "snapshotReopenEqual": norm_eq},
    }



# =========================================================================
# K02: artboards / layers / locking / align / distribute
# =========================================================================
def run_k02(schema):
    s = VectorSession(session_id="vector-k02-hierarchy")
    l2 = s.add_layer("artboard-0001", "Top")
    a2 = s.add_artboard("Artboard 2", 600, 400, x=900, y=50)
    l4 = s.add_layer("artboard-0002", "Overlay")
    s.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                x=10, y=10, width=20, height=20)
    s.add_shape("artboard-0001", "layer-0002", shape_type="rect",
                x=30, y=30, width=20, height=20)
    s.add_shape("artboard-0002", "layer-0003", shape_type="ellipse",
                x=5, y=5, width=20, height=20)
    s.add_shape("artboard-0002", "layer-0004", shape_type="rect",
                x=50, y=50, width=20, height=20)
    s.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                x=70, y=70, width=20, height=20)
    code_before = s.list_objects("artboard-0001")
    rl = s.reorder_layer("artboard-0001", "layer-0002", 0)
    after_reorder = s.list_objects("artboard-0001")
    render_reordered = render_svg(s.to_snapshot(), artboard_id="artboard-0001")
    ro = s.reorder_object("artboard-0001", "layer-0001", "shape-0005", 0)
    order_after_ro = [o["objectId"] for o in s.list_objects("artboard-0001")["objects"]]
    mv = s.move_object("shape-0003", "artboard-0001", "layer-0001", index=0)
    list_after_mv = s.list_objects("artboard-0001")["objects"]
    list_a2 = s.list_objects("artboard-0002")["objects"]
    snap_before_bad = s.to_snapshot()
    bads = [
        ("unknown-artboard", s.add_shape("artboard-404", "layer-0001"),
         "not_found", "artboard_not_found"),
        ("unknown-layer", s.add_shape("artboard-0001", "layer-404"),
         "not_found", "layer_not_found"),
        ("layer-mismatch", s.add_shape("artboard-0001", "layer-0003"),
         "validation_failed", "layer_artboard_mismatch"),
        ("bad-layer-index", s.reorder_layer("artboard-0001", "layer-0001", 99),
         "validation_failed", "invalid_index"),
        ("bad-layer-index-type", s.reorder_layer("artboard-0001", "layer-0001", True),
         "validation_failed", "invalid_index"),
        ("bad-object-index", s.reorder_object("artboard-0001", "layer-0001",
                                              "shape-0001", 99),
         "validation_failed", "invalid_index"),
        ("bad-object-mismatch", s.reorder_object("artboard-0001", "layer-0002",
                                                 "shape-0001", 0),
         "validation_failed", "object_layer_mismatch"),
        ("conflict-move", s.move_artboard("artboard-0002", x=1, dx=2),
         "validation_failed", "conflicting_movement"),
        ("bad-artboard-index", s.reorder_artboard("artboard-0001", 9),
         "validation_failed", "invalid_index"),
        ("bad-stroke", s.add_shape("artboard-0001", "layer-0001",
                                    style={"stroke": "not-a-color"}),
         "validation_failed", "invalid_style"),
    ]
    bad_reasons = {n: (res.get("error", {}).get("code"),
                       res.get("error", {}).get("reason"))
                   for n, res, _c, _r in bads}
    snap_after_bad = s.to_snapshot()
    # Move artboard 2 page position; objects keep local coords
    svg_before_move_board = render_svg(s.to_snapshot(), artboard_id="artboard-0002")["svg"]
    obj3_before = s.get_object("shape-0003")["object"]
    amb = s.move_artboard("artboard-0002", dx=100, dy=-25)
    obj3_after = s.get_object("shape-0003")["object"]
    a2_after = s.get_artboard("artboard-0002")["artboard"]
    svg_after_move_board = render_svg(s.to_snapshot(), artboard_id="artboard-0002")["svg"]
    rab = s.reorder_artboard("artboard-0002", 0)
    doc = render_document(s.to_snapshot())
    # Undo five commits: reorder_artboard, move_artboard, move_object,
    # reorder_object, reorder_layer; redo restores all five in order.
    u_rab = s.undo()
    u_amb = s.undo()
    u_mv = s.undo()
    u_ro = s.undo()
    u_rl = s.undo()
    layer_order_after_undo = s.get_artboard("artboard-0001")["artboard"]["layerOrder"]
    shape3_after_undo = s.get_object("shape-0003")["object"]
    artboard_order_after_undo = list(s.artboard_order)
    board2_after_undo = s.get_artboard("artboard-0002")["artboard"]
    redo_rl = s.redo()
    redo_ro = s.redo()
    redo_mv = s.redo()
    redo_amb = s.redo()
    redo_rab = s.redo()
    layer_order_after_redo = s.get_artboard("artboard-0001")["artboard"]["layerOrder"]
    shape3_after_redo = s.get_object("shape-0003")["object"]
    board2_after_redo = s.get_artboard("artboard-0002")["artboard"]
    check("K02_01_multi_artboard_layers_zorder_cross_artboard_and_export_order",
          l2.get("ok") and a2.get("ok") and l4.get("ok")
          and [o["objectId"] for o in code_before["objects"]]
          == ["shape-0001", "shape-0005", "shape-0002"]
          and rl.get("ok") and rl.get("layerOrder") == ["layer-0002", "layer-0001"]
          and [o["objectId"] for o in after_reorder["objects"]]
          == ["shape-0002", "shape-0001", "shape-0005"]
          and render_reordered.get("ok")
          and render_reordered.get("exportedObjectIds")
          == ["shape-0002", "shape-0001", "shape-0005"]
          and render_reordered["svg"].index('data-layer-id="layer-0002"')
          < render_reordered["svg"].index('data-layer-id="layer-0001"')
          and ro.get("ok") and order_after_ro
          == ["shape-0002", "shape-0005", "shape-0001"]
          and mv.get("ok") and mv.get("fromArtboardId") == "artboard-0002"
          and mv.get("toArtboardId") == "artboard-0001"
          and mv.get("toLayerId") == "layer-0001" and mv.get("toIndex") == 0
          and [o["objectId"] for o in list_after_mv]
          == ["shape-0002", "shape-0003", "shape-0005", "shape-0001"]
          and [o["objectId"] for o in list_a2] == ["shape-0004"]
          and all(vdef(schema, "ErrorResponse", res) == [] for _n, res, _c, _r in bads)
          and all(bad_reasons[n] == (c, r) for n, res, c, r in bads)
          and snap_after_bad == snap_before_bad
          and amb.get("ok") and close(a2_after["x"], 1000)
          and close(a2_after["y"], 25)
          and close(obj3_after["x"], obj3_before["x"])
          and close(obj3_after["y"], obj3_before["y"])
          and svg_before_move_board == svg_after_move_board
          and rab.get("ok") and rab.get("artboardOrder")
          == ["artboard-0002", "artboard-0001"]
          and [a["artboardId"] for a in doc.get("artboards", [])]
          == ["artboard-0002", "artboard-0001"]
          and u_rab.get("ok") and u_amb.get("ok") and u_mv.get("ok")
          and u_ro.get("ok") and u_rl.get("ok")
          and layer_order_after_undo == ["layer-0001", "layer-0002"]
          and shape3_after_undo["artboardId"] == "artboard-0002"
          and shape3_after_undo["layerId"] == "layer-0003"
          and artboard_order_after_undo == ["artboard-0001", "artboard-0002"]
          and board2_after_undo["x"] == 900.0 and board2_after_undo["y"] == 50.0
          and redo_rl.get("ok") and redo_ro.get("ok") and redo_mv.get("ok")
          and redo_amb.get("ok") and redo_rab.get("ok")
          and layer_order_after_redo == ["layer-0002", "layer-0001"]
          and shape3_after_redo["artboardId"] == "artboard-0001"
          and shape3_after_redo["layerId"] == "layer-0001"
          and board2_after_redo["x"] == 1000.0 and board2_after_redo["y"] == 25.0
          and list(s.artboard_order) == ["artboard-0002", "artboard-0001"],
          {"layerOrderOriginal": code_before.get("objectCount"),
           "paintOrderBefore": [o["objectId"] for o in code_before["objects"]],
           "paintOrderAfterLayerReorder": [o["objectId"] for o in after_reorder["objects"]],
           "svgExportedAfterReorder": render_reordered.get("exportedObjectIds"),
           "afterObjectReorder": order_after_ro,
           "afterCrossArtboardMove": [(o["objectId"], o["artboardId"], o["layerId"])
                                      for o in list_after_mv],
           "artboard2AfterCrossMove": list_a2,
           "badReasons": bad_reasons,
           "artboard2PageAfterMove": [a2_after["x"], a2_after["y"]],
           "artboard2ObjectLocalUnchanged": True,
           "svgUnchangedOnArtboardMove": svg_before_move_board == svg_after_move_board,
           "artboardOrderAfterReorder": rab.get("artboardOrder"),
           "layerOrderAfterUndo": layer_order_after_undo,
           "layerOrderAfterRedo": layer_order_after_redo,
           "shape3AfterUndo": [shape3_after_undo["artboardId"],
                               shape3_after_undo["layerId"]],
           "shape3AfterRedo": [shape3_after_redo["artboardId"],
                               shape3_after_redo["layerId"]],
           "artboardOrderAfterUndo": artboard_order_after_undo,
           "artboard2PositionAfterRedo": [board2_after_redo["x"],
                                          board2_after_redo["y"]]})
    EXTRAS["k02"] = {
        "paintOrderBefore": [o["objectId"] for o in code_before["objects"]],
        "paintOrderAfterLayerReorder": [o["objectId"] for o in after_reorder["objects"]],
        "svgExportedAfterReorder": render_reordered.get("exportedObjectIds"),
        "crossArtboardMoveToList": [(o["objectId"], o["artboardId"], o["layerId"])
                                    for o in list_after_mv],
        "invalidErrors": bad_reasons,
    }

    # K02_02 locking protection
    lock = VectorSession(session_id="vector-k02-lock")
    lock.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                   x=10, y=10, width=20, height=20)
    lock.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                   x=50, y=10, width=20, height=20, locked=True)
    lock.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                   x=90, y=10, width=20, height=20)
    lock.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                   x=10, y=100, width=60, height=40, locked=True)
    lock.add_layer("artboard-0001", "Locked Layer")
    lock.add_shape("artboard-0001", "layer-0002", shape_type="rect",
                   x=200, y=200, width=10, height=10)
    lock.set_layer_locked("artboard-0001", "layer-0002", True)
    lock.marquee_select("artboard-0001", {"x": 0, "y": 0, "width": 400, "height": 300})
    locked_ids = ["shape-0002", "shape-0004", "shape-0005"]
    locked_before = {i: copy.deepcopy(lock.get_object(i)["object"]) for i in locked_ids}
    move = lock.move_selection(5, 7)
    g1 = lock.get_object("shape-0001")["object"]
    g3 = lock.get_object("shape-0003")["object"]
    locked_after_move = {i: lock.get_object(i)["object"] for i in locked_ids}
    resize = lock.resize_selection(width=120, height=60, lock_aspect=False,
                                   anchor="topLeft")
    locked_after_resize = {i: lock.get_object(i)["object"] for i in locked_ids}
    lock.clear_selection()
    lock.marquee_select("artboard-0001", {"x": 0, "y": 0, "width": 400, "height": 300})
    align = lock.align_selection("left")
    g1_align = lock.get_object("shape-0001")["object"]
    g3_align = lock.get_object("shape-0003")["object"]
    locked_after_align = {i: lock.get_object(i)["object"] for i in locked_ids}
    delete = lock.delete_selection()
    remaining = sorted(lock.objects.keys())
    locked_after_delete = {i: lock.get_object(i)["object"] for i in locked_ids}
    snap_before_direct = lock.to_snapshot()
    direct_bads = [
        ("geom-locked", lock.set_object_geometry("shape-0002", x=99),
         "invalid_command", "object_locked"),
        ("delete-locked", lock.delete_object("shape-0002"),
         "invalid_command", "object_locked"),
        ("move-locked", lock.move_object("shape-0002", "artboard-0001", "layer-0001"),
         "invalid_command", "object_locked"),
        ("reorder-locked", lock.reorder_object("artboard-0001", "layer-0001",
                                               "shape-0002", 0),
         "invalid_command", "object_locked"),
        ("layer-locked-move", lock.move_object("shape-0005", "artboard-0001",
                                               "layer-0001"),
         "invalid_command", "layer_locked"),
        ("layer-locked-geom", lock.set_object_geometry("shape-0005", x=1),
         "invalid_command", "layer_locked"),
    ]
    direct_reasons = {n: (res.get("error", {}).get("code"),
                          res.get("error", {}).get("reason"))
                      for n, res, _c, _r in direct_bads}
    snap_after_direct_errors = lock.to_snapshot()
    lock.clear_selection()
    lock.select_object("shape-0002")
    only_locked_move = lock.move_selection(100, 100)
    only_locked_delete = lock.delete_selection()
    unlocked2 = lock.set_object_locked("shape-0002", False)
    lock.select_object("shape-0002")
    moved_unlocked = lock.move_selection(10, 0)
    g2_moved = lock.get_object("shape-0002")["object"]
    layer_unlocked = lock.set_layer_locked("artboard-0001", "layer-0002", False)
    lock.clear_selection()
    lock.select_object("shape-0005")
    moved_layer_obj = lock.move_selection(0, 5)
    g5_moved = lock.get_object("shape-0005")["object"]
    undo1 = lock.undo()
    undo2 = lock.undo()
    redo_unlock = lock.redo()
    check("K02_02_locked_objects_and_layers_stay_unchanged_in_selection_ops_and_errors",
          move.get("ok") and close(g1["x"], 15) and close(g1["y"], 17)
          and close(g3["x"], 95) and close(g3["y"], 17)
          and move.get("movedObjectIds") == ["shape-0001", "shape-0003"]
          and move.get("skippedLockedIds") == locked_ids
          and locked_after_move == locked_before
          and resize.get("ok")
          and resize.get("skippedLockedIds") == locked_ids
          and locked_after_resize == locked_before
          and align.get("ok") and align.get("skippedLockedIds") == locked_ids
          and close(g1_align["x"], 15) and close(g3_align["x"], 15)
          and locked_after_align == locked_before
          and delete.get("ok") and delete.get("deletedCount") == 2
          and delete.get("deletedObjectIds") == ["shape-0001", "shape-0003"]
          and delete.get("skippedLockedIds") == locked_ids
          and remaining == sorted(locked_ids)
          and locked_after_delete == locked_before
          and all(vdef(schema, "ErrorResponse", res) == [] for _n, res, _c, _r in direct_bads)
          and all(direct_reasons[n] == (c, r) for n, res, c, r in direct_bads)
          and snap_after_direct_errors == snap_before_direct
          and only_locked_move.get("ok") and only_locked_move.get("movedCount") == 0
          and only_locked_move.get("skippedLockedIds") == ["shape-0002"]
          and only_locked_delete.get("ok") and only_locked_delete.get("deletedCount") == 0
          and unlocked2.get("ok") and moved_unlocked.get("ok")
          and moved_unlocked.get("movedObjectIds") == ["shape-0002"]
          and close(g2_moved["x"], 60)
          and layer_unlocked.get("ok") and moved_layer_obj.get("ok")
          and moved_layer_obj.get("movedObjectIds") == ["shape-0005"]
          and close(g5_moved["y"], 205)
          and undo1.get("ok") and undo2.get("ok") and redo_unlock.get("ok")
          and lock.get_object("shape-0002")["object"]["locked"] is False,
          {"movedIds": move.get("movedObjectIds"),
           "skippedLockedIds": move.get("skippedLockedIds"),
           "resizeSkippedLocked": resize.get("skippedLockedIds"),
           "alignSkippedLocked": align.get("skippedLockedIds"),
           "deletedIds": delete.get("deletedObjectIds"),
           "remainingAfterDelete": remaining,
           "directErrorReasons": direct_reasons,
           "onlyLockedMove": {"count": only_locked_move.get("movedCount"),
                              "skipped": only_locked_move.get("skippedLockedIds")},
           "afterUnlockMoved": [g2_moved["x"], g2_moved["y"]],
           "afterLayerUnlockMoved": [g5_moved["x"], g5_moved["y"]]})

    # K02_03 align/distribute exact & zero recalc
    align_results = {}
    all_ok = True
    for mode in ("left", "right", "top", "bottom", "centerX", "centerY"):
        probe = RecalcProbe()
        a, ids = build_align_scene(probe)
        before = {i: copy.deepcopy(a.get_object(i)["object"]) for i in ids}
        res = a.align_selection(mode)
        after = {i: copy.deepcopy(a.get_object(i)["object"]) for i in ids}
        unlocked_ids = ids[:3]
        min_x = min(before[i]["x"] for i in unlocked_ids)
        max_x = max(before[i]["x"] + before[i]["width"] for i in unlocked_ids)
        min_y = min(before[i]["y"] for i in unlocked_ids)
        max_y = max(before[i]["y"] + before[i]["height"] for i in unlocked_ids)
        cx = (min_x + max_x) / 2.0
        cy = (min_y + max_y) / 2.0
        ok_mode = res.get("ok") and res.get("skippedLockedIds") == [ids[3]]
        for i in unlocked_ids:
            o = after[i]
            if mode == "left":
                ok_mode = ok_mode and close(o["x"], min_x) and close(o["y"], before[i]["y"])
            elif mode == "right":
                ok_mode = ok_mode and close(o["x"] + o["width"], max_x)
            elif mode == "top":
                ok_mode = ok_mode and close(o["y"], min_y) and close(o["x"], before[i]["x"])
            elif mode == "bottom":
                ok_mode = ok_mode and close(o["y"] + o["height"], max_y)
            elif mode == "centerX":
                ok_mode = ok_mode and close(o["x"] + o["width"] / 2.0, cx)
            else:
                ok_mode = ok_mode and close(o["y"] + o["height"] / 2.0, cy)
        ok_mode = ok_mode and after[ids[3]] == before[ids[3]] and probe.calls == []
        align_results[mode] = {"ok": ok_mode, "probeCalls": len(probe.calls)}
        all_ok = all_ok and ok_mode
    # horizontal distribute
    probe_h = RecalcProbe()
    dh, ids_h = build_align_scene(probe_h, session_id="vector-dist-h")
    before_h = {i: copy.deepcopy(dh.get_object(i)["object"]) for i in ids_h}
    res_dh = dh.distribute_selection("horizontal")
    after_h = {i: copy.deepcopy(dh.get_object(i)["object"]) for i in ids_h}
    centers_before = [before_h[i]["x"] + before_h[i]["width"] / 2.0 for i in ids_h[:3]]
    order_h = sorted(ids_h[:3], key=lambda i: before_h[i]["x"] + before_h[i]["width"] / 2.0)
    centers_after = [after_h[i]["x"] + after_h[i]["width"] / 2.0 for i in order_h]
    gaps_h = [centers_after[i + 1] - centers_after[i] for i in range(2)]
    # vertical distribute
    probe_v = RecalcProbe()
    dv, ids_v = build_align_scene(probe_v, session_id="vector-dist-v")
    before_v = {i: copy.deepcopy(dv.get_object(i)["object"]) for i in ids_v}
    res_dv = dv.distribute_selection("vertical")
    after_v = {i: copy.deepcopy(dv.get_object(i)["object"]) for i in ids_v}
    order_v = sorted(ids_v[:3], key=lambda i: before_v[i]["y"] + before_v[i]["height"] / 2.0)
    centers_after_v = [after_v[i]["y"] + after_v[i]["height"] / 2.0 for i in order_v]
    gaps_v = [centers_after_v[i + 1] - centers_after_v[i] for i in range(2)]
    # invalid selections and layout ops zero recalc
    probe_z = RecalcProbe()
    z = VectorSession(session_id="vector-zero-recalc", recalc_port=probe_z)
    z.add_layer("artboard-0001", "Second")
    z.add_artboard("Board 2", 400, 300)
    z.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                x=10, y=10, width=20, height=20)
    z.select_object("shape-0001")
    ins_align = z.align_selection("left")
    ins_dist = z.distribute_selection("horizontal")
    snap_z_before = z.to_snapshot()
    move_board = z.move_artboard("artboard-0001", dx=100, dy=50)
    reorder_l = z.reorder_layer("artboard-0001", "layer-0002", 0)
    reorder_a = z.reorder_artboard("artboard-0002", 0)
    z.move_selection(3, 4)
    z.resize_selection(width=40, lock_aspect=True)
    z.set_object_geometry("shape-0001", x=12)
    probe_zero_ok = probe_z.calls == [] and z.frame_data_update_count == 0
    check("K02_03_align_distribute_exact_positions_insufficient_errors_and_zero_recalc",
          all_ok and res_dh.get("ok") and res_dh.get("skippedLockedIds") == [ids_h[3]]
          and after_h[ids_h[3]] == before_h[ids_h[3]]
          and len(gaps_h) == 2 and close(gaps_h[0], gaps_h[1])
          and close(res_dh.get("spacing"), gaps_h[0]) and probe_h.calls == []
          and res_dv.get("ok") and res_dv.get("skippedLockedIds") == [ids_v[3]]
          and after_v[ids_v[3]] == before_v[ids_v[3]]
          and len(gaps_v) == 2 and close(gaps_v[0], gaps_v[1])
          and close(res_dv.get("spacing"), gaps_v[0]) and probe_v.calls == []
          and vdef(schema, "ErrorResponse", ins_align) == []
          and ins_align.get("error", {}).get("reason") == "insufficient_selection"
          and vdef(schema, "ErrorResponse", ins_dist) == []
          and ins_dist.get("error", {}).get("reason") == "insufficient_selection"
          and move_board.get("layoutRecalcNotifications") == 0
          and reorder_l.get("layoutRecalcNotifications") == 0
          and reorder_a.get("layoutRecalcNotifications") == 0
          and probe_zero_ok
          and z.summary().get("layoutRecalcNotifications") == 0
          and z.summary().get("frameDataUpdateCount") == 0,
          {"alignModes": align_results,
           "horizontalDistribution": {"ok": res_dh.get("ok"),
                                      "order": order_h,
                                      "centersAfter": centers_after,
                                      "gaps": gaps_h,
                                      "spacing": res_dh.get("spacing"),
                                      "lockedUnchanged": after_h[ids_h[3]] == before_h[ids_h[3]],
                                      "probeCalls": len(probe_h.calls)},
           "verticalDistribution": {"ok": res_dv.get("ok"),
                                    "order": order_v,
                                    "centersAfter": centers_after_v,
                                    "gaps": gaps_v,
                                    "spacing": res_dv.get("spacing"),
                                    "lockedUnchanged": after_v[ids_v[3]] == before_v[ids_v[3]],
                                    "probeCalls": len(probe_v.calls)},
           "invalidInsufficient": [ins_align.get("error", {}).get("reason"),
                                   ins_dist.get("error", {}).get("reason")],
           "layoutOpsProbeCalls": len(probe_z.calls),
           "frameDataUpdateCount": z.frame_data_update_count})


# =========================================================================
# K03: two independent linked frames + data layout
# =========================================================================
def run_k03(schema):
    probe = RecalcProbe()
    s, f_a, f_b, layer2 = build_k03_scene(probe=probe, session_id="vector-k03-a")
    frame_a_id = f_a["objectId"]
    frame_b_id = f_b["objectId"]
    link_a = f_a["linkId"]
    link_b = f_b["linkId"]
    before_snap = s.to_snapshot()
    title_before = copy.deepcopy(s.get_object("shape-0001")["object"])
    frame_a_before = copy.deepcopy(s.get_object(frame_a_id)["object"])
    frame_b_before = copy.deepcopy(s.get_object(frame_b_id)["object"])
    layer_order_before = s.get_artboard("artboard-0001")["artboard"]["layerOrder"]
    board_before = s.get_artboard("artboard-0001")["artboard"]
    render_before = render_svg(before_snap, artboard_id="artboard-0001")
    svg_before = render_before["svg"]
    group_a_before = extract_group(svg_before, frame_a_id)
    group_b_before = extract_group(svg_before, frame_b_id)
    new_data_a = {"kind": "bars", "categories": ["ctrl", "treat", "rescue"],
                  "values": [2.0, 1.0, 4.0]}
    upd = s.update_frame_data(frame_a_id, 2, new_data_a)
    after_snap = s.to_snapshot()
    frame_a_after = s.get_object(frame_a_id)["object"]
    frame_b_after = s.get_object(frame_b_id)["object"]
    render_after = render_svg(after_snap, artboard_id="artboard-0001")
    svg_after = render_after["svg"]
    group_a_after = extract_group(svg_after, frame_a_id)
    group_b_after = extract_group(svg_after, frame_b_id)
    outer_a_before = [ln for ln in (group_a_before or "").splitlines()
                      if 'data-role="frame-outer"' in ln or 'data-role="panel-label"' in ln]
    outer_a_after = [ln for ln in (group_a_after or "").splitlines()
                     if 'data-role="frame-outer"' in ln or 'data-role="panel-label"' in ln]
    check("K03_01_update_one_frame_changes_only_its_content_other_frame_panel_outer_layout_unchanged",
          upd.get("ok") and upd.get("onlyFrameContentChanged") is True
          and frame_a_id == "frame-0001" and frame_b_id == "frame-0002"
          and link_a == "link-0001" and link_b == "link-0002"
          and upd.get("previousSourceVersion") == 1
          and upd.get("sourceVersion") == 2
          and upd.get("previousBindingVersion") == 1
          and upd.get("bindingVersion") == 2
          and upd.get("sourceId") == "chart-A"
          and upd.get("previousContentDigest") != upd.get("contentDigest")
          and upd.get("contentDigest", "").startswith("sha256:")
          and frame_a_after["content"] == new_data_a
          and frame_a_after["binding"]["sourceVersion"] == 2
          and frame_a_after["binding"]["bindingVersion"] == 2
          and frame_a_after["binding"]["contentDigest"] == upd.get("contentDigest")
          and frame_a_after["binding"]["frozen"] is False
          and all(frame_a_after[k] == frame_a_before[k]
                  for k in ("x", "y", "width", "height", "style", "panelLabel",
                            "layerId", "artboardId", "linkId", "shapeType", "name"))
          and frame_b_after == frame_b_before
          and s.get_artboard("artboard-0001")["artboard"]["layerOrder"] == layer_order_before
          and s.get_artboard("artboard-0001")["artboard"] == board_before
          and s.get_object("shape-0001")["object"] == title_before
          and probe.calls == [{"kind": "frame_data_updated", "frameId": frame_a_id,
                               "linkId": link_a, "sourceId": "chart-A",
                               "sourceVersion": 2}]
          and s.frame_data_update_count == 1
          and render_before.get("ok") and render_after.get("ok")
          and render_before.get("exportedObjectIds")
          == render_after.get("exportedObjectIds")
          == ["shape-0001", "frame-0001", "frame-0002"]
          and render_before.get("layerOrder") == render_after.get("layerOrder")
          == ["layer-0001", "layer-0002"]
          and render_before.get("panelLabels") == render_after.get("panelLabels")
          == [{"objectId": "frame-0001", "panelLabel": "A"},
              {"objectId": "frame-0002", "panelLabel": "B"}]
          and group_a_before is not None and group_a_after is not None
          and group_b_before is not None and group_b_after is not None
          and group_a_before != group_a_after
          and group_b_before == group_b_after
          and outer_a_before == outer_a_after and len(outer_a_after) == 2
          and 'data-source-version="2"' in group_a_after
          and 'data-binding-version="2"' in group_a_after
          and group_a_after.count('data-bar-index=') == 3
          and group_a_before.count('data-bar-index=') == 2
          and '>A</text>' in group_a_after and '>B</text>' in group_b_after
          and 'data-source-version="1"' in group_b_after
          and 'data-binding-version="1"' in group_b_after
          and 'width="320"' in group_a_after and 'height="240"' in group_a_after,
          {"update": {k: upd.get(k) for k in
                      ("frameId", "linkId", "sourceId", "sourceVersion",
                       "bindingVersion", "previousSourceVersion",
                       "previousBindingVersion", "previousContentDigest",
                       "contentDigest", "onlyFrameContentChanged")},
           "frameAOuterBefore": outer_a_before,
           "frameAOuterAfter": outer_a_after,
           "frameBGroupUnchanged": group_b_before == group_b_after,
           "frameAGroupChanged": group_a_before != group_a_after,
           "exportedObjectIds": render_after.get("exportedObjectIds"),
           "panelLabels": render_after.get("panelLabels"),
           "probeCalls": probe.calls,
           "frameDataUpdateCount": s.frame_data_update_count})

    # K03_02 provenance/frozen/error retention
    probe2 = RecalcProbe()
    s2, fa2, fb2, _l2 = build_k03_scene(probe=probe2, session_id="vector-k03-b")
    fa_id, fb_id = fa2["objectId"], fb2["objectId"]
    s2.add_shape("artboard-0001", "layer-0001", shape_type="rect",
                 x=5, y=5, width=6, height=6)
    prov_a = s2.frame_provenance(fa_id)
    prov_b = s2.get_frame_binding(fb_id)
    fa_before_b_update = copy.deepcopy(s2.get_object(fa_id)["object"])
    new_b = {"kind": "points", "points": [[0, 1], [1, 3], [2, 2]]}
    update_b = s2.update_frame_data(fb_id, 3, new_b)
    prov_b_after = s2.frame_provenance(fb_id)
    fa_after_b_update = copy.deepcopy(s2.get_object(fa_id)["object"])
    frame_b_after_update = copy.deepcopy(s2.get_object(fb_id)["object"])
    probe_after_one = len(probe2.calls)
    snap_before_errors = s2.to_snapshot()
    good_bars = {"kind": "bars", "categories": ["a"], "values": [1.0]}
    err_cases = [
        ("source-mismatch", s2.update_frame_data(fa_id, 4, good_bars,
                                                 source_id="wrong-source"),
         "validation_failed", "source_id_mismatch"),
        ("bad-source-version-type", s2.update_frame_data(fa_id, "v4", good_bars),
         "validation_failed", "invalid_source_version"),
        ("zero-source-version", s2.update_frame_data(fa_id, 0, good_bars),
         "validation_failed", "invalid_source_version"),
        ("missing-data", s2.update_frame_data(fa_id, 4, None),
         "not_found", "source_data_missing"),
        ("unsupported-kind", s2.update_frame_data(fa_id, 4, {"kind": "pie", "values": [1]}),
         "unsupported_capability", "unsupported_frame_data_kind"),
        ("bad-bars", s2.update_frame_data(fa_id, 4, {"kind": "bars",
                                                     "categories": ["a", "b"],
                                                     "values": [1]}),
         "validation_failed", "invalid_frame_data"),
        ("negative-bars", s2.update_frame_data(fa_id, 4, {"kind": "bars",
                                                          "categories": ["a"],
                                                          "values": [-1]}),
         "validation_failed", "invalid_frame_data"),
        ("not-frame", s2.update_frame_data("shape-0001", 2, good_bars),
         "type_mismatch", "not_a_data_frame"),
        ("unknown-frame", s2.update_frame_data("frame-9999", 2, good_bars),
         "not_found", "frame_not_found"),
    ]
    err_reasons = {n: (res.get("error", {}).get("code"),
                       res.get("error", {}).get("reason"))
                   for n, res, _c, _r in err_cases}
    err_schema = all(vdef(schema, "ErrorResponse", res) == [] for _n, res, _c, _r in err_cases)
    snap_after_errors = s2.to_snapshot()
    probe_after_errors = len(probe2.calls)
    freeze = s2.set_frame_frozen(fb_id, True)
    snap_frozen = s2.to_snapshot()
    frozen_update = s2.update_frame_data(fb_id, 5, good_bars)
    snap_after_frozen_err = s2.to_snapshot()
    unfreeze = s2.set_frame_frozen(fb_id, False)
    update_after_unfreeze = s2.update_frame_data(
        fb_id, 4, {"kind": "points", "points": [[0, 2], [2, 4]]})
    lock_a = s2.set_object_locked(fa_id, True)
    snap_locked = s2.to_snapshot()
    locked_update = s2.update_frame_data(fa_id, 5, good_bars)
    snap_after_locked_err = s2.to_snapshot()
    unlock_a = s2.set_object_locked(fa_id, False)
    check("K03_02_independent_refresh_provenance_frozen_and_error_retention",
          prov_a.get("ok") and prov_a.get("linkId") == "link-0001"
          and prov_a.get("sourceId") == "chart-A"
          and prov_a.get("sourceVersion") == 1 and prov_a.get("bindingVersion") == 1
          and prov_a.get("panelLabel") == "A"
          and prov_a.get("geometry") == {"x": 40.0, "y": 60.0, "width": 320.0,
                                         "height": 240.0}
          and prov_a.get("frozen") is False
          and prov_a.get("contentDigest", "").startswith("sha256:")
          and prov_b.get("ok") and prov_b.get("linkId") == "link-0002"
          and update_b.get("ok") and update_b.get("bindingVersion") == 2
          and update_b.get("sourceVersion") == 3
          and prov_b_after.get("sourceVersion") == 3
          and prov_b_after.get("bindingVersion") == 2
          and prov_b_after.get("contentDigest") == update_b.get("contentDigest")
          and prov_b_after.get("panelLabel") == "B"
          and fa_after_b_update == fa_before_b_update
          and fa_after_b_update["binding"] == prov_a["binding"]
          and frame_b_after_update["binding"]["sourceVersion"] == 3
          and probe_after_one == 1 and probe2.calls[0]["frameId"] == fb_id
          and probe2.calls[0]["sourceId"] == "chart-B"
          and probe2.calls[0]["sourceVersion"] == 3
          and all(vdef(schema, "ErrorResponse", res) == [] for _n, res, _c, _r in err_cases)
          and all(err_reasons[n] == (c, r) for n, res, c, r in err_cases)
          and snap_after_errors == snap_before_errors
          and probe_after_errors == probe_after_one
          and freeze.get("ok") and freeze.get("frozen") is True
          and vdef(schema, "ErrorResponse", frozen_update) == []
          and frozen_update.get("error", {}).get("code") == "invalid_command"
          and frozen_update.get("error", {}).get("reason") == "frame_frozen"
          and snap_after_frozen_err == snap_frozen
          and unfreeze.get("ok") and unfreeze.get("frozen") is False
          and update_after_unfreeze.get("ok")
          and update_after_unfreeze.get("sourceVersion") == 4
          and update_after_unfreeze.get("bindingVersion") == 3
          and lock_a.get("ok") and vdef(schema, "ErrorResponse", locked_update) == []
          and locked_update.get("error", {}).get("reason") == "object_locked"
          and snap_after_locked_err == snap_locked
          and unlock_a.get("ok") and len(probe2.calls) == 2,
          {"provA": {k: prov_a.get(k) for k in
                     ("frameId", "linkId", "sourceId", "sourceVersion",
                      "bindingVersion", "panelLabel", "geometry", "frozen",
                      "contentDigest")},
           "provBAfter": {k: prov_b_after.get(k) for k in
                          ("frameId", "linkId", "sourceId", "sourceVersion",
                           "bindingVersion", "panelLabel", "contentDigest")},
           "errorCases": err_reasons, "errorSchemaValid": err_schema,
           "errorsSnapshotUnchanged": snap_after_errors == snap_before_errors,
           "frozenReason": frozen_update.get("error", {}).get("reason"),
           "frozenSnapshotUnchanged": snap_after_frozen_err == snap_frozen,
           "afterUnfreeze": {"sourceVersion": update_after_unfreeze.get("sourceVersion"),
                             "bindingVersion": update_after_unfreeze.get("bindingVersion")},
           "lockedReason": locked_update.get("error", {}).get("reason"),
           "probeCalls": [c["frameId"] for c in probe2.calls]})

    # K03_03 shared source across documents, layout independence, reopen
    shared_data = {"kind": "bars", "categories": ["a", "b"], "values": [1.0, 2.0]}
    probe1 = RecalcProbe()
    probe2 = RecalcProbe()
    d1 = VectorSession(session_id="vector-doc-1", recalc_port=probe1)
    d2 = VectorSession(session_id="vector-doc-2", recalc_port=probe2)
    r1 = d1.add_data_frame("artboard-0001", "layer-0001", "chart-shared", 1,
                           shared_data, panel_label="A", x=30, y=40,
                           width=300, height=200)
    r2 = d2.add_data_frame("artboard-0001", "layer-0001", "chart-shared", 1,
                           shared_data, panel_label="A", x=30, y=40,
                           width=300, height=200)
    shared_data["values"][0] = 999.0
    f1_after_add = d1.get_object("frame-0001")["object"]
    f2_after_add = d2.get_object("frame-0001")["object"]
    d2_snap_before = d2.to_snapshot()
    d2_svg_before = render_svg(d2_snap_before)["svg"]
    d1_svg_before_layout = render_svg(d1.to_snapshot())["svg"]
    # Layout-only operations on d1
    d1.add_layer("artboard-0001", "Extra")
    move_b = d1.move_artboard("artboard-0001", dx=120, dy=80)
    reorder_l = d1.reorder_layer("artboard-0001", "layer-0002", 0)
    layout_probe_calls = len(probe1.calls)
    d1_frame_after_layout = copy.deepcopy(d1.get_object("frame-0001")["object"])
    d1_svg_after_layout = render_svg(d1.to_snapshot())["svg"]
    layout_frame_group_before = extract_group(d1_svg_before_layout, "frame-0001")
    layout_frame_group_after = extract_group(d1_svg_after_layout, "frame-0001")
    layout_unchanged = (d1_frame_after_layout == f1_after_add
                        and layout_frame_group_before is not None
                        and layout_frame_group_before == layout_frame_group_after
                        and d2.to_snapshot() == d2_snap_before
                        and render_svg(d2.to_snapshot())["svg"] == d2_svg_before
                        and probe1.calls == [] and probe2.calls == []
                        and d1.frame_data_update_count == 0)
    upd1 = d1.update_frame_data("frame-0001", 2,
                                {"kind": "bars", "categories": ["a", "b", "c"],
                                 "values": [3.0, 2.0, 1.0]})
    d1_after_upd_snap = d1.to_snapshot()
    d1_after_upd_svg = render_svg(d1_after_upd_snap)["svg"]
    d2_snap_after = d2.to_snapshot()
    board1 = d1.get_artboard("artboard-0001")["artboard"]
    probe1_calls_after = copy.deepcopy(probe1.calls)
    probe2_calls_after = copy.deepcopy(probe2.calls)
    group1_before = extract_group(d1_svg_before_layout, "frame-0001")
    group1_after = extract_group(d1_after_upd_svg, "frame-0001")
    d1_frame_binding_after = d1.frame_provenance("frame-0001")
    # reopen
    reopened = VectorSession.from_snapshot(copy.deepcopy(d1_after_upd_snap),
                                           session_id="vector-doc-1-reopen",
                                           recalc_port=RecalcProbe())
    norm_eq = norm_snapshot(reopened.to_snapshot()) == norm_snapshot(d1_after_upd_snap)
    reopen_svg = render_svg(reopened.to_snapshot())
    reopen_board = reopened.get_artboard("artboard-0001")["artboard"]
    reopen_move = reopened.move_artboard("artboard-0001", dx=5, dy=5)
    reopen_reorder = reopened.reorder_layer("artboard-0001", "layer-0002", 0)
    reopen_probe_calls_after_layout = len(reopened.recalc_port.calls)
    reopen_refresh = reopened.update_frame_data(
        "frame-0001", 3, {"kind": "bars", "categories": ["x"], "values": [5.0]})
    reopen_probe_calls_after_refresh = len(reopened.recalc_port.calls)
    check("K03_03_same_source_two_documents_independent_layout_snapshot_reopen_zero_layout_recalc",
          r1.get("ok") and r2.get("ok") and r1.get("objectId") == "frame-0001"
          and r2.get("objectId") == "frame-0001"
          and f1_after_add["content"] == {"kind": "bars", "categories": ["a", "b"],
                                          "values": [1.0, 2.0]}
          and f2_after_add["content"] == {"kind": "bars", "categories": ["a", "b"],
                                          "values": [1.0, 2.0]}
          and f1_after_add["content"]["values"][0] != 999.0
          and layout_unchanged and move_b.get("layoutRecalcNotifications") == 0
          and reorder_l.get("layoutRecalcNotifications") == 0
          and layout_probe_calls == 0
          and upd1.get("ok") and upd1.get("onlyFrameContentChanged") is True
          and d1_frame_binding_after.get("sourceVersion") == 2
          and d1_frame_binding_after.get("bindingVersion") == 2
          and board1["x"] == 120.0 and board1["y"] == 80.0
          and d1.get_artboard("artboard-0001")["artboard"]["layerOrder"]
          == ["layer-0002", "layer-0001"]
          and d1.get_object("frame-0001")["object"]["x"] == 30.0
          and d1.get_object("frame-0001")["object"]["y"] == 40.0
          and d2_snap_after == d2_snap_before
          and len(probe1_calls_after) == 1
          and probe1_calls_after[0]["frameId"] == "frame-0001"
          and probe1_calls_after[0]["sourceId"] == "chart-shared"
          and probe1_calls_after[0]["sourceVersion"] == 2
          and probe2_calls_after == []
          and group1_before != group1_after
          and 'data-role="frame-outer" x="30" y="40" width="300" height="200"' in group1_after
          and norm_eq and reopen_svg.get("ok")
          and reopen_svg.get("svgSha256") == render_svg(d1_after_upd_snap).get("svgSha256")
          and reopen_board["x"] == 120.0 and reopen_board["y"] == 80.0
          and reopen_board["layerOrder"] == ["layer-0002", "layer-0001"]
          and reopen_move.get("ok") and reopen_reorder.get("ok")
          and reopen_probe_calls_after_layout == 0
          and reopen_refresh.get("ok")
          and reopen_probe_calls_after_refresh == 1
          and reopen_probe_calls_after_refresh == 1,
          {"sharedSourceDeepCopy": f1_after_add["content"],
           "layoutOpsProbeCalls": layout_probe_calls,
           "layoutOpsDoNotChangeFrameOrOtherDoc": layout_unchanged,
           "update1": {"sourceVersion": d1_frame_binding_after.get("sourceVersion"),
                       "bindingVersion": d1_frame_binding_after.get("bindingVersion"),
                       "contentDigest": d1_frame_binding_after.get("contentDigest")},
           "doc1ArtboardAfterLayout": [board1["x"], board1["y"]],
           "doc1FrameLocalAfterLayoutAndUpdate": [30.0, 40.0],
           "otherDocSnapshotUnchanged": d2_snap_after == d2_snap_before,
           "probeCalls": {"doc1": len(probe1_calls_after),
                          "doc2": len(probe2_calls_after)},
           "frameGroupChanged": group1_before != group1_after,
           "snapshotReopenEqual": norm_eq,
           "reopenProbeCallsAfterLayoutAndRefresh": [
               reopen_probe_calls_after_layout, reopen_probe_calls_after_refresh]})
    EXTRAS["k03"] = {
        "fixtureSceneId": load_fixture().get("sceneId"),
        "frameA": {"frameId": frame_a_id, "linkId": link_a,
                   "panelLabel": "A", "sourceId": "chart-A",
                   "bindingBefore": frame_a_before["binding"],
                   "bindingAfter": frame_a_after["binding"],
                   "outerBefore": outer_a_before, "outerAfter": outer_a_after,
                   "geometryBefore": {k: frame_a_before[k] for k in
                                      ("x", "y", "width", "height")},
                   "geometryAfter": {k: frame_a_after[k] for k in
                                     ("x", "y", "width", "height")},
                   "styleBefore": frame_a_before["style"],
                   "styleAfter": frame_a_after["style"]},
        "frameB": {"frameId": frame_b_id, "linkId": link_b,
                   "panelLabel": "B", "sourceId": "chart-B",
                   "binding": frame_b_after["binding"],
                   "groupUnchangedAfterAUpdate": group_b_before == group_b_after,
                   "outer": [ln for ln in (group_b_before or "").splitlines()
                             if 'data-role="frame-outer"' in ln
                             or 'data-role="panel-label"' in ln]},
        "layout": {"exportedObjectIds": render_after.get("exportedObjectIds"),
                   "layerOrder": render_after.get("layerOrder"),
                   "panelLabels": render_after.get("panelLabels"),
                   "probeCallsAfterAUpdate": probe.calls,
                   "frameDataUpdateCount": s.frame_data_update_count},
        "provenanceErrors": err_reasons,
        "frozenAndLocked": {"frozenReason": frozen_update.get("error", {}).get("reason"),
                            "lockedReason": locked_update.get("error", {}).get("reason")},
        "sharedSourceDocs": {"layoutOpsProbeCalls": layout_probe_calls,
                             "snapshotReopenEqual": norm_eq,
                             "doc1ProbeCalls": len(probe1_calls_after),
                             "doc2ProbeCalls": len(probe2_calls_after),
                             "otherDocUnchanged": d2_snap_after == d2_snap_before,
                             "reopenProbeCallsAfterLayout": reopen_probe_calls_after_layout,
                             "reopenProbeCallsAfterRefresh": reopen_probe_calls_after_refresh},
    }


# =========================================================================
# C: capabilities / external unverified
# =========================================================================
def run_capabilities(schema):
    diff = capability_diff()
    probe = copy.deepcopy(diff)
    probe["capabilities"][0]["status"] = "MUTATED"
    probe["summary"]["supported"] = 99
    got = capability_diff()
    supported_ids = [c["id"] for c in diff["capabilities"] if c["status"] == "supported"]
    limited_ids = [c["id"] for c in diff["capabilities"]
                   if c["status"] == "limited_degradation"]
    unsupported_ids = [c["id"] for c in diff["capabilities"]
                       if c["status"] == "unsupported"]
    unverified_ids = [c["id"] for c in diff["capabilities"]
                      if c["status"] == "unverified_external"]
    check("C01_capability_diff_counts_profiles_and_deep_copy_isolation",
          diff["profile"]["profileId"] == PROFILE_ID
          and diff["profile"]["referenceKind"] == "internal-reference-profile"
          and "not installed/downloaded/launched" in diff["profile"]["desktopSoftware"]
          and diff["profile"]["documentSchema"] == DOCUMENT_SCHEMA
          and diff["profile"]["svgSchema"] == SVG_SCHEMA
          and diff["profile"]["marqueeBoundaryRule"].startswith("closed_intersect")
          and diff["summary"] == {"supported": 3, "limited_degradation": 1,
                                  "unsupported": 5, "unverified_external": 1}
          and diff["total"] == 10 == len(CAPABILITIES)
          and supported_ids == ["K01_selection_and_transform",
                                "K02_artboards_layers_zorder_lock_align",
                                "K03_linked_data_frames_layout"]
          and limited_ids == ["svg_render_subset"]
          and unsupported_ids == ["K04_paths_anchors_bezier_boolean",
                                  "K05_typography_fonts_subscript",
                                  "K06_pdf_raster_full_scientific_svg_export",
                                  "K07_color_management_masks_clipping",
                                  "K08_adobe_illustrator_ai_native_roundtrip"]
          and unverified_ids == ["illustrator_desktop_native_ai_external"]
          and all(item.get("note") and "publicApi" in item for item in diff["capabilities"])
          and diff["unsupportedCodes"].get("K04_paths_anchors_bezier_boolean")
          == "unsupported_capability"
          and diff["unsupportedCodes"].get("illustrator_desktop_native_ai_external")
          == "unverified_external"
          and got["summary"] == {"supported": 3, "limited_degradation": 1,
                                 "unsupported": 5, "unverified_external": 1}
          and got["capabilities"][0]["status"] == "supported",
          {"profile": diff["profile"], "summary": diff["summary"],
           "supported": supported_ids, "limited": limited_ids,
           "unsupported": unsupported_ids, "unverified": unverified_ids,
           "deepCopyIsolated": got["summary"] == diff["summary"]})
    ext = unverified_external_report()
    caps = renderer_capabilities()
    check("C02_external_unverified_illustrator_no_launch_and_adapter_matrix",
          ext.get("verified") is False and ext.get("profileId") == PROFILE_ID
          and "no Adobe Illustrator/Illustrator desktop or GUI launch"
          in ext.get("policy", "")
          and "no download/install" in ext.get("policy", "")
          and "no user Illustrator project/font/config read or write"
          in ext.get("policy", "")
          and "not installed/downloaded/launched" in ext.get("softwareStatement", "")
          and ext.get("nativeFormats") == [".ai", ".ait", ".pdf"]
          and all(v is False for v in ext.get("features", {}).values())
          and set(ext.get("features", {}).keys()) == {
              "desktopReopen", "nativeAiRoundTrip", "editableNativeLayers",
              "pdfExport", "rasterExport", "fontSubstitution",
              "cmykColorManagement", "maskClipping"}
          and "Illustrator" in ext.get("requiredForVerification", "")
          and "did not launch" in ext.get("noLaunchStatement", "")
          and caps.get("renderer", {}).get("version") == RENDERER_VERSION
          and caps.get("supportedFormats") == ["svg"]
          and caps.get("formats", {}).get("svg", {}).get("rejectedWith", {})
              .get("unsupported_capability")
          and any(x.get("id") == "K04_paths_anchors_bezier_boolean"
                  and x.get("status") == "unsupported_capability"
                  for x in caps.get("featureMatrix", []))
          and any(x.get("id") == "illustrator_desktop_native_ai_external"
                  and x.get("status") == "unverified_external"
                  for x in caps.get("featureMatrix", [])),
          {"report": copy.deepcopy(ext),
           "adapterSupportedFormats": caps.get("supportedFormats"),
           "adapterFeatureMatrix": caps.get("featureMatrix")})
    EXTRAS["capabilities"] = {"capabilityDiff": diff,
                              "externalReport": copy.deepcopy(ext),
                              "rendererCapabilities": renderer_capabilities()}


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
    run_renderer(schema)
    run_k01(schema)
    run_k02(schema)
    run_k03(schema)
    run_capabilities(schema)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MOD-K", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "headless Illustrator-style vector layout: K01 marquee selection/transform, K02 artboards/layers/z-order/locking/align/distribute, K03 two independent linked data frames with update-one keeping layout; read-only deterministic SVG render adapter; no GUI/Illustrator/native .ai",
        "results": RESULTS,
    }
    (out_dir / "02-vector-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scenario_map = {
        "03-k01-selection-transform.json": {
            "task": "MOD-K",
            "scenario": "K01 closed-intersect marquee selection, move/resize aspect lock/free/exact geometry, invalid numbers/constraints and multistep undo/redo/snapshot reopen",
            "result": EXTRAS.get("k01", {}),
        },
        "04-k02-artboards-layers-locking.json": {
            "task": "MOD-K",
            "scenario": "K02 multi-artboard/layers z-order export order, cross-artboard move, locked objects unchanged, align/distribute exact positions, zero recalc notifications",
            "result": EXTRAS.get("k02", {}),
        },
        "05-k03-data-layout-frames.json": {
            "task": "MOD-K",
            "scenario": "K03 two independent linked frames A/B: update A only changes frame A content; panel labels/outer geometry/layout/other frame unchanged; provenance/frozen/errors; shared source in two documents independent; zero layout recalc",
            "result": EXTRAS.get("k03", {}),
        },
        "06-capabilities.json": {
            "task": "MOD-K",
            "scenario": "illustrator-style capability diff and SVG renderer subset/unsupported matrix",
            "result": EXTRAS.get("capabilities", {}),
        },
        "07-external-unverified.json": {
            "task": "MOD-K",
            "scenario": "Adobe Illustrator desktop/native .ai external unverified report",
            "result": EXTRAS.get("capabilities", {}).get("externalReport", {}),
        },
    }
    for name, obj in scenario_map.items():
        (out_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print("SUMMARY MOD-K pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
