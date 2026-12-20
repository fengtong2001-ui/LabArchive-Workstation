#!/usr/bin/env python3
"""MOD-D headless image tests: real ImageJ1 1.54p helper, two internal profiles,
D01-D03, Q02, REF-01 S2 cross-check, PNG/TIFF adapter, boundary checks.

Stdlib only; no GUI/ImageJ/Fiji process windows; writes only under --workdir + helper temp dir.
Run via tests/image/run_tests.py or directly with --workdir/--out-dir.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import os
import platform
import re
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from adapters.image_formats import (capabilities as format_capabilities,  # noqa: E402
                                    open_bytes as image_open_bytes, raw_pixel_hash,
                                    serialize_snapshot as image_serialize)
from adapters.imagej import ImageJEngine  # noqa: E402
from editors.image import (ImageSession, ImageSessionError, PROFILES,  # noqa: E402
                           error_response, list_profiles, profile_by_id)
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
WORKDIR = None
ENGINE = None
HELPER_JAVA = ROOT / "构建/imagej/jre-21/Contents/Home/bin/java"
HELPER_JAR = ROOT / "构建/imagej/ij-1.54p.jar"
HELPER_CLASSES = ROOT / "构建/imagej/helper"
HELPER_SOURCE = ROOT / "adapters/imagej/helper/ImageJHelper.java"
REF_S2 = ROOT / "docs/workstation/evidence/REF-01/REF-01-build-01/fixtures/S2"
TOL_A = 1e-10
TOL_R = 1e-8


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>")
        text = text.replace(str(ROOT), "<REPO>")
    if len(text) > 1400:
        text = text[:1400] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:360]) if detail else ""))
    return bool(ok)


def close(a, b):
    return abs(float(a) - float(b)) <= TOL_A + TOL_R * abs(float(b))


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def make_png_file(rel, width, height, bit_depth, pixels, display_name=None):
    path = Path(WORKDIR) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    snap = {"schema": "image.document.v1", "width": width, "height": height,
            "bitDepth": bit_depth, "pixels": pixels,
            "displayName": display_name or path.name,
            "pixelHash": raw_pixel_hash(width, height, bit_depth, pixels)}
    ser = image_serialize(snap, "png")
    if not ser.get("ok"):
        raise RuntimeError("synthetic PNG export failed: " + str(ser))
    path.write_bytes(ser["bytes"])
    return path, snap


def open_session(engine, source, image_id, display_name=None, profile="imagej-classic",
                 session_id=None, as_bytes=False):
    sid = session_id or ("sess-" + image_id)
    if as_bytes:
        data = Path(source).read_bytes() if isinstance(source, (str, Path)) else source
        return ImageSession.open_image_bytes(engine, data, session_id=sid, image_id=image_id,
                                             display_name=display_name, profile=profile)
    return ImageSession.open_image_file(engine, source, session_id=sid, image_id=image_id,
                                        display_name=display_name, profile=profile)


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version_and_schema_defs",
          "ErrorResponse" in schema["$defs"] and "RunResult" in schema["$defs"],
          {"contractVersion": "1.0.0", "defs": len(schema["$defs"])})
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
    pre = json.loads((ROOT / "docs/workstation/evidence/MOD-D/MOD-D-build-01/00-pre-state.json")
                     .read_text(encoding="utf-8"))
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
        differs = not p.exists() or sha_file(p) != h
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
          len(pre.get("protectedTreeHashes", {})) >= 1050 and not changed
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
    ref_diffs = [rel for rel, h in pre.get("ref01S2ReferenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_file(ROOT / rel) != h]
    check("B04_ref01_s2_reference_fixtures_unchanged",
          len(pre.get("ref01S2ReferenceHashes", {})) == 6 and not ref_diffs,
          {"compared": len(pre.get("ref01S2ReferenceHashes", {})), "diffs": ref_diffs})

    # editors/image static boundaries
    allowed_std = {"__future__", "copy", "hashlib", "json", "math", "typing"}
    forbidden_first = {"adapters", "workers", "core", "shell", "hosts", "editors",
                       "contracts", "demo", "tests", "tools"}
    forbidden_tokens = ["tkinter", "PyQt", "PySide", "AppKit", "NSApplication", "NSWindow",
                        "WKWebView", "osascript", "webbrowser", "socket", "urllib", "requests",
                        "subprocess", "ImageJHelper", "java ", "javax.swing", "QApplication"]
    bad_ed, hits_ed = [], []
    for fp in sorted((ROOT / "editors/image").rglob("*.py")):
        text = fp.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top not in allowed_std:
                        bad_ed.append((str(fp.relative_to(ROOT)), a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                if top in forbidden_first or top not in allowed_std:
                    bad_ed.append((str(fp.relative_to(ROOT)), node.module))
        for tok in forbidden_tokens:
            if tok in text:
                hits_ed.append((str(fp.relative_to(ROOT)), tok))
    fs_ed = []
    for fp in sorted((ROOT / "editors/image").rglob("*.py")):
        text = fp.read_text(encoding="utf-8")
        for mod in ("os", "pathlib", "tempfile", "shutil", "subprocess"):
            if re.search(r"(?m)^\s*(?:import|from)\s+" + mod + r"\b", text):
                fs_ed.append((str(fp.relative_to(ROOT)), mod))
    check("B05_editors_image_pure_stdlib_no_fs_java_gui_network",
          not bad_ed and not hits_ed and not fs_ed,
          {"badImports": bad_ed, "forbiddenTokenHits": hits_ed, "fsImports": fs_ed})

    # adapters/image_formats static boundaries
    allowed_fmt_std = {"__future__", "hashlib", "json", "struct", "zlib"}
    bad_fmt, hits_fmt = [], []
    for fp in sorted((ROOT / "adapters/image_formats").rglob("*.py")):
        text = fp.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    if a.name.split(".")[0] not in allowed_fmt_std:
                        bad_fmt.append((str(fp.relative_to(ROOT)), a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                if (node.module or "").split(".")[0] not in allowed_fmt_std:
                    bad_fmt.append((str(fp.relative_to(ROOT)), node.module))
    check("B06_adapters_image_formats_pure_stdlib_no_gui_network",
          not bad_fmt and not (ROOT / "workers/image").exists()
          and "unverified" in format_capabilities()["externalImageJOpen"]
          and format_capabilities()["originalWriteEnabled"] is False
          and not (ROOT / "workers/image").exists(),
          {"badImports": bad_fmt, "workersImageDraftRemoved": not (ROOT / "workers/image").exists(),
           "externalImageJOpen": format_capabilities()["externalImageJOpen"]})

    # ImageJ helper assets and forbidden API absence
    java_source = HELPER_SOURCE.read_text(encoding="utf-8")
    forbidden_api_tokens = ["IJ.run(", "runMacro", "RoiManager", "WindowManager",
                            "GenericDialog", "ij.plugin.frame", "javax.swing",
                            "java.awt.Robot", "java.awt.Window", "showDialog("]
    api_hits = [tok for tok in forbidden_api_tokens if tok in java_source]
    assets_ok = (HELPER_JAVA.is_file() and HELPER_JAR.is_file()
                 and (HELPER_CLASSES / "ImageJHelper.class").is_file()
                 and HELPER_SOURCE.is_file())
    check("B07_imagej_helper_assets_present_and_no_forbidden_gui_macro_apis",
          assets_ok and not api_hits,
          {"assets": {"java": HELPER_JAVA.is_file(), "jar": HELPER_JAR.is_file(),
                      "helperClass": (HELPER_CLASSES / "ImageJHelper.class").is_file(),
                      "helperSource": HELPER_SOURCE.is_file()},
           "forbiddenApiHits": api_hits,
           "jarBytes": HELPER_JAR.stat().st_size if HELPER_JAR.is_file() else None,
           "jarSha256": sha_file(HELPER_JAR) if HELPER_JAR.is_file() else None})
    errors = {e["code"] for e in json.loads((ROOT / "contracts/errors.json").read_text(encoding="utf-8"))["errors"]}
    used = {"invalid_request", "validation_failed", "unsupported_capability",
            "unsupported_operation", "unsupported_format", "not_found", "internal_error",
            "unsupported_version"}
    check("B08_error_codes_exist_in_frozen_contract", used.issubset(errors),
          sorted(used - errors))


# =========================================================================
# P: helper/engine protocol and extra ops
# =========================================================================
def run_engine(schema):
    started = ENGINE.start()
    h = started.get("helper", {}) if started.get("ok") else {}
    check("P01_helper_ping_headless_imagej_version_and_flags",
          started.get("ok") and h.get("imagejVersion") == "1.54p"
          and str(h.get("imagejVersionFull", "")).startswith("1.54p")
          and str(h.get("javaVersion", "")).startswith("21.")
          and h.get("headless") is True and h.get("javaAwtHeadless") == "true"
          and h.get("appleUiElement") == "true"
          and h.get("helper") == "ij-helper/1.0.0",
          {"startupMs": started.get("startupMs"), "helper": h})
    missing = ENGINE.open_image_file(str(Path(WORKDIR) / "does-not-exist.png"), "missing-img")
    check("P02_helper_missing_file_returns_pact_not_found_no_gui",
          missing.get("ok") is False and missing["error"]["code"] == "not_found"
          and not vdef(schema, "ErrorResponse", missing)
          and ENGINE.stats().get("alive") is True,
          {"errorCode": missing.get("error", {}).get("code"),
           "reason": missing.get("error", {}).get("reason"),
           "schemaErrors": vdef(schema, "ErrorResponse", missing)})
    # PNG/TIFF save-read and threshold/particle helper ops
    band = REF_S2 / "images" / "band-01.png"
    s = open_session(ENGINE, band, "p03-band", display_name="band-01.png",
                     profile="imagej-classic", session_id="sess-p03")
    tiff_path = Path(WORKDIR) / "p03-band.tiff"
    saved = ENGINE.save_image("p03-band", tiff_path, "tiff")
    tiff_session = None
    if saved.get("ok"):
        tiff_session = open_session(ENGINE, tiff_path, "p03-band-tiff",
                                    display_name="p03-band.tiff", profile="imagej-classic",
                                    session_id="sess-p03-tiff")
    th = s.threshold(100, 255)
    pa = s.particle_analysis(100, 255)
    oval = s.select_roi("oval-full", kind="ellipse", x=0, y=0, width=8, height=4)
    m_oval = s.measure("oval-full") if oval.get("ok") else {}
    poly = s.select_roi("poly-full", kind="polygon",
                        xpoints=[0, 7, 7, 0], ypoints=[0, 0, 3, 3])
    m_poly = s.measure("poly-full") if poly.get("ok") else {}
    check("P03_tiff_roundtrip_and_threshold_particle_ellipse_polygon_ops",
          saved.get("ok") and tiff_session is not None
          and tiff_session.raw_pixel_hash() == s.raw_pixel_hash()
          and tiff_session.bit_depth == 8
          and th.get("ok")
          and th["threshold"]["insideCount"] == 8 and th["threshold"]["outsideCount"] == 24
          and close(th["threshold"]["insideMean"], 200.0)
          and close(th["threshold"]["outsideMean"], 10.0)
          and pa.get("ok") and pa["particles"]["particleCount"] == 1
          and close(pa["particles"]["totalAreaPx"], 8.0)
          and oval.get("ok") and m_oval.get("ok") and m_oval["row"]["areaPx"] > 0
          and poly.get("ok") and m_poly.get("ok") and m_poly["row"]["areaPx"] > 0
          and s.raw_pixel_hash() == tiff_session.raw_pixel_hash(),
          {"tiffSaved": saved.get("ok"), "tiffHashSame": tiff_session is not None
           and tiff_session.raw_pixel_hash() == s.raw_pixel_hash(),
           "threshold": th.get("threshold"), "particles": {
               "count": (pa.get("particles") or {}).get("particleCount"),
               "totalAreaPx": (pa.get("particles") or {}).get("totalAreaPx")},
           "ellipseAreaPx": (m_oval.get("row") or {}).get("areaPx"),
           "polygonAreaPx": (m_poly.get("row") or {}).get("areaPx")})


def run_tiff16(schema):
    pixels = [[0, 2], [4, 6]]
    path, snap = make_png_file("p04-16bit.png", 2, 2, 16, pixels, "p04-16bit.png")
    s = open_session(ENGINE, path, "p04-src", display_name="p04-16bit.png",
                     profile="imagej-classic", session_id="sess-p04-src")
    s.set_calibration(2.0, 3.0, "um")
    s.select_roi("full", x=0, y=0, width=2, height=2)
    m1 = s.measure("full")
    tiff_path = Path(WORKDIR) / "p04-16bit.tiff"
    saved = ENGINE.save_image("p04-src", tiff_path, "tiff")
    ts = open_session(ENGINE, tiff_path, "p04-tiff", display_name="p04-16bit.tiff",
                      profile="imagej-classic", session_id="sess-p04-tiff")
    ts.set_calibration(2.0, 3.0, "um")
    ts.select_roi("full", x=0, y=0, width=2, height=2)
    m2 = ts.measure("full")
    r1 = m1.get("row") or {}
    r2 = m2.get("row") or {}
    check("P04_tiff_16bit_roundtrip_raw_hash_measurement_identical",
          saved.get("ok") and ts.bit_depth == 16
          and ts.raw_pixel_hash() == s.raw_pixel_hash() == snap["pixelHash"]
          and close(r1.get("mean"), 3.0) and close(r2.get("mean"), 3.0)
          and close(r1.get("areaUm2"), 24.0) and close(r2.get("areaUm2"), 24.0)
          and r1.get("rawIntDen") == r2.get("rawIntDen") == 12.0
          and tiff_path.is_file(),
          {"tiffSaved": saved.get("ok"), "tiffBytes": tiff_path.stat().st_size if tiff_path.is_file() else None,
           "bitDepth": ts.bit_depth, "rawHashSame": ts.raw_pixel_hash() == s.raw_pixel_hash(),
           "srcMean": r1.get("mean"), "tiffMean": r2.get("mean"),
           "srcAreaUm2": r1.get("areaUm2"), "tiffAreaUm2": r2.get("areaUm2")})


# =========================================================================
# D01: 16-bit grayscale display vs raw pixels (both profiles)
# =========================================================================
def run_d01(schema):
    pixels = [[0, 16384], [32768, 65535]]
    path, snap = make_png_file("d01-16bit.png", 2, 2, 16, pixels, "d01-16bit.png")
    for profile in ("imagej-classic", "fiji"):
        cid = "D01_%s" % ("classic" if profile == "imagej-classic" else "fiji")
        s = open_session(ENGINE, path, "d01-" + profile, display_name="d01-16bit.png",
                         profile=profile, session_id="sess-d01-" + profile)
        h0 = s.raw_pixel_hash()
        oh0 = s.original_raw_pixel_hash()
        disp0 = s.render_display()
        disp0_hash = disp0.get("displayHash")
        disp0_path = Path(disp0.get("previewPath", ""))
        preview0_ok = (disp0.get("ok") and disp0_path.is_file()
                       and sha_file(disp0_path) == disp0.get("previewSha256"))
        width0 = disp0.get("width")
        height0 = disp0.get("height")
        outbit = s.profile["displayBitDepth"]
        preview_size_ok = (disp0.get("outputBitDepth") == outbit
                           and disp0_path.stat().st_size == 4 * (1 if outbit == 8 else 2))
        b = s.adjust_brightness(0.25)
        c = s.adjust_contrast(1.5)
        w = s.set_display_window(0, 32768)
        disp1 = s.render_display()
        raw_same = s.raw_pixel_hash() == h0 == oh0 == snap["pixelHash"]
        version_same = s.image_version == "r1"
        history_kinds = [x.get("kind") for x in s.history]
        reset = s.reset_display()
        disp2 = s.render_display()
        disp_restored = disp2.get("displayHash") == disp0_hash == disp0.get("displayHash")
        state = s.display_state()
        state_restored = (state["windowLow"] == 0 and state["windowHigh"] == 65535
                          and state["brightness"] == 0.0 and state["contrast"] == 1.0
                          and state["rotation"] == 0)
        ok1 = (
            h0 == snap["pixelHash"] and oh0 == h0
            and disp0.get("ok") and preview0_ok and preview_size_ok
            and disp0.get("rawPixelHash") == h0 and disp0.get("changedRawPixels") is False
            and b.get("ok") and c.get("ok") and w.get("ok")
            and b.get("rawPixelHash") == h0 and b.get("changedRawPixels") is False
            and disp1.get("ok") and disp1.get("displayHash") != disp0_hash
            and disp1.get("previewSha256") != disp0.get("previewSha256")
            and disp1.get("rawPixelHash") == h0 and disp1.get("changedRawPixels") is False
            and raw_same and version_same
            and history_kinds.count("display.adjust_brightness") == 1
            and history_kinds.count("display.adjust_contrast") == 1
            and history_kinds.count("display.window") == 1
            and reset.get("ok") and disp2.get("ok") and disp_restored
            and disp2.get("rawPixelHash") == h0 and state_restored
            and len(s.display_steps) >= 4
        )
        check(cid + "_01_16bit_display_brightness_contrast_window_raw_hash_preserved_restore",
              ok1,
              {"profile": profile, "displayBitDepth": outbit, "rawHash": h0[:16],
               "displayHashInitial": disp0_hash, "displayHashChanged": disp1.get("displayHash"),
               "displayHashRestored": disp2.get("displayHash"),
               "previewBytes": disp0_path.stat().st_size if disp0_path.is_file() else None,
               "previewMatchesFile": preview0_ok, "rawHashUnchanged": raw_same,
               "stateRestored": state_restored, "historyKinds": history_kinds})
        # raw pixel edit separation
        before_ver = s.image_version
        before_disp = s.display_state()
        sp = s.set_pixel(0, 0, 1234)
        disp_after = s.render_display()
        ok2 = (
            sp.get("ok") and sp.get("changedRawPixels") is True
            and s.raw_pixel_hash() != h0 and s.original_raw_pixel_hash() == h0
            and s.image_version == "r2" and before_ver == "r1"
            and disp_after.get("ok") and disp_after.get("rawPixelHash") == s.raw_pixel_hash()
            and {k: before_disp[k] for k in ("windowLow", "windowHigh", "brightness",
                                             "contrast", "rotation")}
            == {k: s.display_state()[k] for k in ("windowLow", "windowHigh", "brightness",
                                                  "contrast", "rotation")}
            and s.reset_display().get("ok")
            and s.raw_pixel_hash() != h0
        )
        check(cid + "_02_raw_pixel_edit_separate_from_display_state",
              ok2,
              {"profile": profile, "rawHashBefore": h0[:16],
               "rawHashAfter": s.raw_pixel_hash()[:16],
               "originalHashKept": s.original_raw_pixel_hash() == h0,
               "imageVersion": s.image_version,
               "displayUnchanged": True})
        EXTRAS.setdefault("d01", {})[profile] = {
            "imageBitDepth": s.bit_depth, "imageWidth": s.width, "imageHeight": s.height,
            "displayBitDepth": outbit, "initialRawHash": h0,
            "displayHashInitial": disp0_hash,
            "displayHashChanged": disp1.get("displayHash"),
            "displayHashRestored": disp2.get("displayHash"),
            "previewFileBytes": disp0_path.stat().st_size if disp0_path.is_file() else None,
            "rawEditVersion": s.image_version,
            "rawEditHash": s.raw_pixel_hash(),
            "historyKinds": history_kinds,
        }


# =========================================================================
# D02: 2x2 synthetic ROI measurements & result table retrieval (both profiles)
# =========================================================================
def run_d02(schema):
    pixels = [[0, 2], [4, 6]]
    path, snap = make_png_file("d02-2x2-8bit.png", 2, 2, 8, pixels, "d02-2x2.png")
    for profile in ("imagej-classic", "fiji"):
        cid = "D02_%s" % ("classic" if profile == "imagej-classic" else "fiji")
        s = open_session(ENGINE, path, "d02-" + profile, display_name="d02-2x2.png",
                         profile=profile, session_id="sess-d02-" + profile)
        cal = s.set_calibration(2.0, 3.0, "um")
        s.select_roi("full", x=0, y=0, width=2, height=2)
        m1 = s.measure("full", label="full-image")
        s.select_roi("top-row", x=0, y=0, width=2, height=1)
        m2 = s.measure("top-row", label="top-row")
        r1 = m1.get("row") or {}
        r2 = m2.get("row") or {}
        table = s.result_table()
        ok1 = (
            s.bit_depth == 8 and s.raw_pixel_hash() == snap["pixelHash"]
            and cal.get("ok")
            and m1.get("ok") and m2.get("ok")
            and r1.get("areaPx") == 4 and close(r1.get("areaUm2"), 24.0)
            and close(r1.get("mean"), 3.0)
            and close(r1.get("stdDev"), math.sqrt(20.0 / 3.0))
            and r1.get("min") == 0 and r1.get("max") == 6
            and close(r1.get("intDen"), 72.0) and close(r1.get("rawIntDen"), 12.0)
            and r2.get("areaPx") == 2 and close(r2.get("areaUm2"), 12.0)
            and close(r2.get("mean"), 1.0) and close(r2.get("stdDev"), math.sqrt(2.0))
            and r2.get("min") == 0 and r2.get("max") == 2
            and close(r2.get("intDen"), 12.0) and close(r2.get("rawIntDen"), 2.0)
            and r1.get("imageId") == "d02-" + profile
            and r1.get("imageFile") == "d02-2x2.png"
            and r1.get("imageVersion") == "r1" and r1.get("profile") == profile
            and r1.get("roiId") == "full" and r1.get("rect") == [0, 0, 2, 2]
            and r2.get("roiId") == "top-row" and r2.get("rect") == [0, 0, 2, 1]
            and r1.get("coordinateSystem", {}).get("origin") == "top-left"
            and r1.get("coordinateSystem", {}).get("xAxis") == "right"
            and r1.get("coordinateSystem", {}).get("yAxis") == "down"
            and r1.get("frame") == 0 and r1.get("channel") == 0
            and r1.get("calibration", {}).get("pixelWidth") == 2.0
            and r1.get("calibration", {}).get("pixelHeight") == 3.0
            and r1.get("calibration", {}).get("pixelArea") == 6.0
            and r1.get("unitLabel") == "µm"
            and r1.get("resultsTable", {}).get("Area") == 24.0
            and r1.get("resultsTable", {}).get("Mean") == 3.0
            and r1.get("resultsTable", {}).get("IntDen") == 72.0
            and r1.get("resultsTable", {}).get("RawIntDen") == 12.0
            and table.get("schema") == "image.results.v1"
            and table.get("rowCount") == 2
            and all(c in table.get("columns", []) for c in
                    ("imageVersion", "roi", "x", "y", "width", "height", "areaPx",
                     "areaUm2", "mean", "calibration", "frame", "channel"))
            and not vdef(schema, "RunResult", m1.get("result") or {})
            and not vdef(schema, "RunResult", m2.get("result") or {})
        )
        check(cid + "_01_full_and_sub_roi_hand_checked_metrics_and_row_metadata",
              ok1,
              {"profile": profile, "full": {k: r1.get(k) for k in
                                             ("areaPx", "areaUm2", "mean", "stdDev", "min",
                                              "max", "intDen", "rawIntDen")},
               "topRow": {k: r2.get(k) for k in
                          ("areaPx", "areaUm2", "mean", "stdDev", "min", "max",
                           "intDen", "rawIntDen")},
               "imagejResultsTable": r1.get("resultsTable"),
               "metadata": {"imageVersion": r1.get("imageVersion"),
                            "roi": r1.get("rect"), "calibration": r1.get("calibration")},
               "tableColumns": table.get("columns")})
        # locate_result + ellipse + invalid ROI errors
        loc1 = s.locate_result(r1.get("rowId"))
        loc2 = s.locate_result(r2.get("rowId"))
        oval = s.select_roi("oval", kind="ellipse", x=0, y=0, width=2, height=2)
        m_oval = s.measure("oval")
        bad_roi = s.select_roi("bad", x=1, y=1, width=2, height=2)
        bad_loc = s.locate_result("row-9999")
        ok2 = (
            loc1.get("ok") and loc1.get("imageId") == "d02-" + profile
            and loc1.get("imageFile") == "d02-2x2.png"
            and loc1.get("imageVersion") == "r1" and loc1.get("roiId") == "full"
            and loc1.get("roi", {}).get("rect") == [0, 0, 2, 2]
            and loc1.get("available") is True and loc1.get("stale") is False
            and loc2.get("ok") and loc2.get("roi", {}).get("rect") == [0, 0, 2, 1]
            and loc2.get("roiId") == "top-row"
            and oval.get("ok") and m_oval.get("ok")
            and m_oval["row"]["areaPx"] == 4 and close(m_oval["row"]["mean"], 3.0)
            and bad_roi.get("ok") is False and bad_roi["error"]["code"] == "validation_failed"
            and bad_roi["error"]["reason"] == "roi_out_of_bounds"
            and not vdef(schema, "ErrorResponse", bad_roi)
            and bad_loc.get("ok") is False and bad_loc["error"]["code"] == "not_found"
            and not vdef(schema, "ErrorResponse", bad_loc)
        )
        check(cid + "_02_locate_result_original_image_roi_ellipse_and_invalid_roi",
              ok2,
              {"profile": profile,
               "locateFull": {"imageId": loc1.get("imageId"), "imageVersion": loc1.get("imageVersion"),
                              "roi": loc1.get("roi", {}).get("rect"),
                              "available": loc1.get("available"), "stale": loc1.get("stale")},
               "locateSub": {"roi": loc2.get("roi", {}).get("rect"), "roiId": loc2.get("roiId")},
               "ellipse": {"areaPx": (m_oval.get("row") or {}).get("areaPx"),
                           "mean": (m_oval.get("row") or {}).get("mean")},
               "badRoiError": [bad_roi.get("error", {}).get("code"),
                               bad_roi.get("error", {}).get("reason")],
               "badLocateError": bad_loc.get("error", {}).get("code")})
        EXTRAS.setdefault("d02", {})[profile] = {
            "full": {k: r1.get(k) for k in ("rowId", "imageId", "imageFile", "imageVersion",
                                            "roiId", "rect", "areaPx", "areaUm2", "mean",
                                            "stdDev", "min", "max", "intDen", "rawIntDen",
                                            "resultsTable")},
            "topRow": {k: r2.get(k) for k in ("rowId", "roiId", "rect", "areaPx",
                                              "areaUm2", "mean", "stdDev", "rawIntDen")},
            "locate": {"full": {"imageId": loc1.get("imageId"),
                                "imageVersion": loc1.get("imageVersion"),
                                "roi": loc1.get("roi", {}).get("rect"),
                                "available": loc1.get("available")},
                       "topRow": {"roi": loc2.get("roi", {}).get("rect"),
                                  "roiId": loc2.get("roiId")}},
            "columnList": table.get("columns"),
        }


# =========================================================================
# D03: calibration/rotation/display changes & two profiles (both profiles)
# =========================================================================
def run_d03(schema):
    pixels = [[1, 2, 3], [4, 5, 6]]
    path, snap = make_png_file("d03-3x2-8bit.png", 3, 2, 8, pixels, "d03-3x2.png")
    for profile in ("imagej-classic", "fiji"):
        cid = "D03_%s" % ("classic" if profile == "imagej-classic" else "fiji")
        s = open_session(ENGINE, path, "d03-" + profile, display_name="d03-3x2.png",
                         profile=profile, session_id="sess-d03-" + profile)
        s.set_calibration(2.0, 3.0, "um")
        s.select_roi("full", x=0, y=0, width=3, height=2)
        m0 = s.measure("full")
        r0 = m0.get("row") or {}
        # display rotation 90 swaps rendered shape but not measurement
        rot = s.rotate_display(90)
        d0 = s.render_display()
        shape_swapped = (d0.get("width") == 2 and d0.get("height") == 3)
        s.set_display_window(0, 3)
        s.adjust_brightness(0.25)
        s.adjust_contrast(1.25)
        d1 = s.render_display()
        m1 = s.measure("full")
        r1 = m1.get("row") or {}
        measured_unchanged = (
            r1.get("areaPx") == r0.get("areaPx") == 6
            and close(r1.get("areaUm2"), 36.0) and close(r1.get("areaUm2"), r0.get("areaUm2"))
            and close(r1.get("mean"), 3.5) and close(r1.get("mean"), r0.get("mean"))
            and close(r1.get("stdDev"), r0.get("stdDev"))
            and r1.get("min") == 1 and r1.get("max") == 6
            and close(r1.get("intDen"), 126.0) and close(r1.get("rawIntDen"), 21.0)
            and s.raw_pixel_hash() == snap["pixelHash"]
            and d1.get("displayHash") != d0.get("displayHash")
            and d1.get("rawPixelHash") == snap["pixelHash"]
        )
        # change calibration -> physical area scales, mean/raw unchanged; old row keeps old calibration
        cal2 = s.set_calibration(4.0, 5.0, "um")
        m2 = s.measure("full")
        r2 = m2.get("row") or {}
        loc_old = s.locate_result(r0.get("rowId"))
        old_row = loc_old.get("row") or {}
        # prepare sub ROI and reset calibration
        s.select_roi("left-col", x=0, y=0, width=1, height=2)
        m3 = s.measure("left-col")
        reset_cal = s.reset_calibration()
        ok1 = (
            rot.get("ok") and shape_swapped and measured_unchanged
            and r0.get("areaPx") == 6 and close(r0.get("areaUm2"), 36.0)
            and close(r0.get("mean"), 3.5)
            and cal2.get("ok") and m2.get("ok")
            and r2.get("areaPx") == 6 and close(r2.get("areaUm2"), 120.0)
            and close(r2.get("mean"), 3.5) and close(r2.get("rawIntDen"), 21.0)
            and old_row.get("calibration", {}).get("pixelWidth") == 2.0
            and old_row.get("calibration", {}).get("pixelHeight") == 3.0
            and close(old_row.get("areaUm2"), 36.0)
            and loc_old.get("imageVersion") == "r1"
            and m3.get("ok") and m3["row"]["areaPx"] == 2
            and close(m3["row"]["mean"], 2.5)
            and close(m3["row"]["areaUm2"], 40.0)
            and reset_cal.get("ok")
            and s.calibration["pixelWidth"] == 1.0 and s.calibration["pixelHeight"] == 1.0
            and s.calibration["unit"] == "um"
            and s.raw_pixel_hash() == snap["pixelHash"]
        )
        check(cid + "_01_calibration_rotation_display_independent_physical_area_scaling",
              ok1,
              {"profile": profile, "initial": {"areaPx": r0.get("areaPx"),
                                               "areaUm2": r0.get("areaUm2"),
                                               "mean": r0.get("mean")},
               "afterRotateAndDisplay": {"areaPx": r1.get("areaPx"),
                                         "areaUm2": r1.get("areaUm2"),
                                         "mean": r1.get("mean")},
               "renderShapeAfterRotate": [d0.get("width"), d0.get("height")],
               "displayChanged": d1.get("displayHash") != d0.get("displayHash"),
               "rescaledAreaUm2": r2.get("areaUm2"),
               "oldRowCalibration": old_row.get("calibration"),
               "subRoi": {"areaPx": m3.get("row", {}).get("areaPx"),
                          "areaUm2": m3.get("row", {}).get("areaUm2"),
                          "mean": m3.get("row", {}).get("mean")},
               "resetCalibration": s.calibration})
        # profile-specific capability difference + frame/channel metadata
        prof = s.profile_capabilities()
        if profile == "imagej-classic":
            fc = s.set_stack_position(1, 0)
            fc_default = s.set_stack_position(0, 0)
            ok2 = (
                prof["displayBitDepth"] == 8 and prof["displayMaxValue"] == 255
                and prof["supportsFrameChannel"] is False
                and prof["referenceKind"] == "internal-profile"
                and "非实机" in prof["referenceStatus"]
                and fc.get("ok") is False and fc["error"]["code"] == "unsupported_capability"
                and fc["error"]["reason"] == "frame_channel_not_supported"
                and not vdef(schema, "ErrorResponse", fc)
                and fc_default.get("ok")
                and r0.get("frame") == 0 and r0.get("channel") == 0
            )
            check(cid + "_02_profile_capability_classic_8bit_no_frame_channel", ok2,
                  {"profile": prof["profileId"], "displayBitDepth": prof["displayBitDepth"],
                   "supportsFrameChannel": prof["supportsFrameChannel"],
                   "referenceKind": prof["referenceKind"],
                   "frameChannelError": [fc.get("error", {}).get("code"),
                                         fc.get("error", {}).get("reason")]})
        else:
            fc = s.set_stack_position(2, 1)
            s.select_roi("full2", x=0, y=0, width=3, height=2)
            m_fc = s.measure("full2")
            loc_fc = s.locate_result((m_fc.get("row") or {}).get("rowId"))
            ok2 = (
                prof["displayBitDepth"] == 16 and prof["displayMaxValue"] == 65535
                and prof["supportsFrameChannel"] is True
                and prof["referenceKind"] == "internal-profile"
                and "非实机" in prof["referenceStatus"]
                and fc.get("ok") and fc.get("frame") == 2 and fc.get("channel") == 1
                and m_fc.get("ok")
                and m_fc["row"]["frame"] == 2 and m_fc["row"]["channel"] == 1
                and close(m_fc["row"]["mean"], 3.5)
                and loc_fc.get("ok") and loc_fc.get("frame") == 2
                and loc_fc.get("channel") == 1
                and all(p["referenceKind"] == "internal-profile"
                        for p in list_profiles())
            )
            check(cid + "_02_profile_capability_fiji_16bit_frame_channel_recorded", ok2,
                  {"profile": prof["profileId"], "displayBitDepth": prof["displayBitDepth"],
                   "supportsFrameChannel": prof["supportsFrameChannel"],
                   "referenceKind": prof["referenceKind"],
                   "frameChannel": {"ok": fc.get("ok"), "frame": fc.get("frame"),
                                    "channel": fc.get("channel")},
                   "rowFrameChannel": [(m_fc.get("row") or {}).get("frame"),
                                       (m_fc.get("row") or {}).get("channel")]})
        EXTRAS.setdefault("d03", {})[profile] = {
            "initial": {"areaPx": r0.get("areaPx"), "areaUm2": r0.get("areaUm2"),
                        "mean": r0.get("mean"), "stdDev": r0.get("stdDev"),
                        "intDen": r0.get("intDen"), "rawIntDen": r0.get("rawIntDen")},
            "afterRotateAndDisplay": {"areaPx": r1.get("areaPx"), "areaUm2": r1.get("areaUm2"),
                                       "mean": r1.get("mean")},
            "renderShapeAfterRotate": [d0.get("width"), d0.get("height")],
            "rescaledAreaUm2": r2.get("areaUm2"),
            "oldRowCalibration": old_row.get("calibration"),
            "subRoi": {"areaPx": m3.get("row", {}).get("areaPx"),
                       "areaUm2": m3.get("row", {}).get("areaUm2"),
                       "mean": m3.get("row", {}).get("mean")},
            "profileCapabilities": {
                "profileId": prof["profileId"], "displayBitDepth": prof["displayBitDepth"],
                "supportsFrameChannel": prof["supportsFrameChannel"],
                "referenceKind": prof["referenceKind"],
                "referenceStatus": prof["referenceStatus"],
            },
        }


# =========================================================================
# Q02: 4 pixels 0,2,4,6 @ 2x3 um -> mean 3, area 24 um2; brightness no change
# =========================================================================
def run_q02(schema):
    pixels = [[0, 2], [4, 6]]
    path, snap = make_png_file("q02-16bit.png", 2, 2, 16, pixels, "q02-16bit.png")
    results = {}
    for profile in ("imagej-classic", "fiji"):
        cid = "Q02_%s" % ("classic" if profile == "imagej-classic" else "fiji")
        s = open_session(ENGINE, path, "q02-" + profile, display_name="q02-16bit.png",
                         profile=profile, session_id="sess-q02-" + profile)
        cal = s.set_calibration(2.0, 3.0, "um")
        s.select_roi("full", x=0, y=0, width=2, height=2)
        m1 = s.measure("full", label="Q02 baseline")
        d0 = s.render_display()
        s.adjust_brightness(0.5)
        s.adjust_contrast(1.5)
        s.set_display_window(0, 4)
        d1 = s.render_display()
        m2 = s.measure("full", label="Q02 after brightness")
        r1 = m1.get("row") or {}
        r2 = m2.get("row") or {}
        loc = s.locate_result(r1.get("rowId"))
        ok = (
            s.bit_depth == 16 and s.raw_pixel_hash() == snap["pixelHash"]
            and cal.get("ok")
            and m1.get("ok") and m2.get("ok")
            and close(r1.get("mean"), 3.0) and close(r1.get("areaUm2"), 24.0)
            and r1.get("areaPx") == 4
            and r1.get("min") == 0 and r1.get("max") == 6
            and close(r1.get("rawIntDen"), 12.0) and close(r1.get("intDen"), 72.0)
            and r1.get("imageVersion") == "r1"
            and r1.get("roiId") == "full" and r1.get("rect") == [0, 0, 2, 2]
            and r1.get("coordinateSystem", {}).get("origin") == "top-left"
            and r1.get("calibration", {}).get("pixelWidth") == 2.0
            and r1.get("calibration", {}).get("pixelHeight") == 3.0
            and r1.get("calibration", {}).get("pixelArea") == 6.0
            and close(r2.get("mean"), 3.0) and close(r2.get("areaUm2"), 24.0)
            and r2.get("mean") == r1.get("mean")
            and r2.get("areaUm2") == r1.get("areaUm2")
            and r2.get("rawIntDen") == r1.get("rawIntDen")
            and d0.get("ok") and d1.get("ok")
            and d0.get("displayHash") != d1.get("displayHash")
            and d0.get("rawPixelHash") == d1.get("rawPixelHash") == snap["pixelHash"]
            and s.raw_pixel_hash() == snap["pixelHash"]
            and s.image_version == "r1"
            and loc.get("ok") and loc.get("imageVersion") == "r1"
            and loc.get("roi", {}).get("rect") == [0, 0, 2, 2]
            and loc.get("available") is True
            and not vdef(schema, "RunResult", m1.get("result") or {})
        )
        check(cid + "_01_q02_four_pixels_2x3um_mean3_area24_brightness_unchanged",
              ok,
              {"profile": profile, "mean": r1.get("mean"), "areaPx": r1.get("areaPx"),
               "areaUm2": r1.get("areaUm2"), "min": r1.get("min"), "max": r1.get("max"),
               "intDen": r1.get("intDen"), "rawIntDen": r1.get("rawIntDen"),
               "afterBrightness": {"mean": r2.get("mean"), "areaUm2": r2.get("areaUm2")},
               "displayChanged": d0.get("displayHash") != d1.get("displayHash"),
               "rawHashUnchanged": d0.get("rawPixelHash") == d1.get("rawPixelHash"),
               "locate": {"imageVersion": loc.get("imageVersion"),
                          "roi": loc.get("roi", {}).get("rect")},
               "imagejResultsTable": r1.get("resultsTable")})
        results[profile] = {"mean": r1.get("mean"), "areaPx": r1.get("areaPx"),
                            "areaUm2": r1.get("areaUm2"), "rawIntDen": r1.get("rawIntDen"),
                            "intDen": r1.get("intDen"),
                            "imagejResultsTable": r1.get("resultsTable"),
                            "displayPreviewBytes": Path(d0.get("previewPath", "")).stat().st_size
                            if d0.get("previewPath") and Path(d0.get("previewPath")).is_file() else None}
    # compare both profiles numeric equality + display preview bit depth difference
    r_classic = results.get("imagej-classic", {})
    r_fiji = results.get("fiji", {})
    check("Q02_03_both_profiles_same_q02_values_and_display_bitdepth_diff",
          r_classic.get("mean") == r_fiji.get("mean")
          and r_classic.get("areaUm2") == r_fiji.get("areaUm2")
          and r_classic.get("areaPx") == r_fiji.get("areaPx") == 4
          and r_classic.get("rawIntDen") == r_fiji.get("rawIntDen") == 12.0
          and r_classic.get("displayPreviewBytes") == 4
          and r_fiji.get("displayPreviewBytes") == 8
          and set(PROFILES.keys()) == {"imagej-classic", "fiji"},
          {"classic": r_classic, "fiji": r_fiji})
    EXTRAS["q02"] = results


# =========================================================================
# A: format adapter, REF-01 S2 cross-check
# =========================================================================
def run_adapter(schema):
    # 8-bit / 16-bit adapter roundtrip + explicit rejections
    snap8 = {"schema": "image.document.v1", "width": 2, "height": 2, "bitDepth": 8,
             "pixels": [[0, 2], [4, 6]], "displayName": "a8.png",
             "pixelHash": raw_pixel_hash(2, 2, 8, [[0, 2], [4, 6]])}
    snap16 = {"schema": "image.document.v1", "width": 2, "height": 2, "bitDepth": 16,
              "pixels": [[0, 2], [4, 6]], "displayName": "a16.png",
              "pixelHash": raw_pixel_hash(2, 2, 16, [[0, 2], [4, 6]])}
    s8 = image_serialize(snap8, "png")
    s16 = image_serialize(snap16, "png")
    o8 = image_open_bytes(s8.get("bytes", b""), "png", "a8.png") if s8.get("ok") else {}
    o16 = image_open_bytes(s16.get("bytes", b""), "png", "a16.png") if s16.get("ok") else {}
    fmt_bad = image_open_bytes(b"fake", "jpg", "x.jpg")
    corrupt = image_open_bytes(b"not a png", "png", "bad.png")
    # minimal unsupported-color PNG: 2x2 RGB (color type 2)
    def chunk(tag, payload):
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(
            ">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
    rgb_png = (b"\x89PNG\r\n\x1a\n"
               + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(b"\x00" + b"\x00" * 12))
               + chunk(b"IEND", b""))
    rgb_res = image_open_bytes(rgb_png, "png", "rgb.png")
    check("A01_adapter_png_roundtrip_8bit_16bit_and_explicit_rejections",
          s8.get("ok") and s16.get("ok") and o8.get("ok") and o16.get("ok")
          and o8["snapshot"]["pixels"] == snap8["pixels"]
          and o8["snapshot"]["bitDepth"] == 8
          and o8["snapshot"]["pixelHash"] == snap8["pixelHash"]
          and o16["snapshot"]["pixels"] == snap16["pixels"]
          and o16["snapshot"]["bitDepth"] == 16
          and o16["snapshot"]["pixelHash"] == snap16["pixelHash"]
          and fmt_bad.get("ok") is False and fmt_bad["error"]["code"] == "unsupported_format"
          and not vdef(schema, "ErrorResponse", fmt_bad)
          and corrupt.get("ok") is False and corrupt["error"]["code"] == "invalid_request"
          and not vdef(schema, "ErrorResponse", corrupt)
          and rgb_res.get("ok") is False and rgb_res["error"]["code"] == "unsupported_capability"
          and not vdef(schema, "ErrorResponse", rgb_res)
          and format_capabilities()["originalWriteEnabled"] is False
          and "unverified" in format_capabilities()["externalImageJOpen"],
          {"eight": {"sha": s8.get("sha256"), "hash": o8.get("snapshot", {}).get("pixelHash")},
           "sixteen": {"sha": s16.get("sha256"),
                       "hash": o16.get("snapshot", {}).get("pixelHash")},
           "rejections": {"format": fmt_bad.get("error", {}).get("code"),
                          "corrupt": corrupt.get("error", {}).get("code"),
                          "rgb": rgb_res.get("error", {}).get("code")},
           "capabilities": format_capabilities()})

    # REF-01 S2 fixtures read-only cross-check with real ImageJ helper
    b1 = open_session(ENGINE, REF_S2 / "images" / "band-01.png", "ref-band1",
                      display_name="band-01.png", profile="imagej-classic",
                      session_id="sess-ref-band1")
    b2 = open_session(ENGINE, REF_S2 / "images" / "band-02.png", "ref-band2",
                      display_name="band-02.png", profile="imagej-classic",
                      session_id="sess-ref-band2")
    bd = open_session(ENGINE, REF_S2 / "distractor" / "band-01.png", "ref-decoy",
                      display_name="band-01.png", profile="imagej-classic",
                      session_id="sess-ref-decoy")
    for sess in (b1, b2, bd):
        sess.set_calibration(2.0, 3.0, "um")
    b1.select_roi("full", x=0, y=0, width=8, height=4)
    b1.select_roi("band", x=2, y=1, width=4, height=2)
    b2.select_roi("full", x=0, y=0, width=8, height=4)
    b2.select_roi("band", x=1, y=1, width=3, height=2)
    bd.select_roi("band", x=2, y=1, width=4, height=2)
    bd.select_roi("full", x=0, y=0, width=8, height=4)
    mb1_full = b1.measure("full")["row"]
    mb1 = b1.measure("band")["row"]
    mb2_full = b2.measure("full")["row"]
    mb2 = b2.measure("band")["row"]
    mbd = bd.measure("band")["row"]
    mbd_full = bd.measure("full")["row"]
    ok_ref = (
        b1.bit_depth == 8 and b1.width == 8 and b1.height == 4
        and close(mb1_full["mean"], 57.5) and close(mb1_full["areaUm2"], 192.0)
        and mb1_full["areaPx"] == 32
        and close(mb1["mean"], 200.0) and close(mb1["areaUm2"], 48.0)
        and mb1["areaPx"] == 8
        and close(mb2_full["mean"], 38.75) and close(mb2_full["areaUm2"], 192.0)
        and close(mb2["mean"], 120.0) and close(mb2["areaUm2"], 36.0)
        and mb2["areaPx"] == 6
        and close(mbd["mean"], 50.0) and close(mbd["areaUm2"], 48.0)
        and mbd["areaPx"] == 8 and close(mbd_full["mean"], 25.0)
        and b1.raw_pixel_hash() != bd.raw_pixel_hash()
        and b1.display_name == bd.display_name == "band-01.png"
        and mb1.get("resultsTable", {}).get("Mean") == 200.0
        and mb1.get("resultsTable", {}).get("IntDen") == 9600.0
        and mb1.get("resultsTable", {}).get("RawIntDen") == 1600.0
    )
    check("A02_ref01_s2_band_fixtures_imagej_outputs_match_independent_baseline",
          ok_ref,
          {"band01Full": {"mean": mb1_full["mean"], "areaUm2": mb1_full["areaUm2"],
                          "areaPx": mb1_full["areaPx"]},
           "band01Roi": {"mean": mb1["mean"], "areaUm2": mb1["areaUm2"],
                         "areaPx": mb1["areaPx"],
                         "resultsTable": mb1["resultsTable"]},
           "band02Full": {"mean": mb2_full["mean"], "areaUm2": mb2_full["areaUm2"]},
           "band02Roi": {"mean": mb2["mean"], "areaUm2": mb2["areaUm2"]},
           "decoy": {"sameName": bd.display_name, "roiMean": mbd["mean"],
                     "fullMean": mbd_full["mean"],
                     "hashDiffers": b1.raw_pixel_hash() != bd.raw_pixel_hash()}})
    EXTRAS["adapter"] = {
        "png8": {"sha256": s8.get("sha256"), "pixelHash": o8.get("snapshot", {}).get("pixelHash")},
        "png16": {"sha256": s16.get("sha256"), "pixelHash": o16.get("snapshot", {}).get("pixelHash")},
        "rejections": {"format": fmt_bad.get("error", {}).get("code"),
                       "corrupt": corrupt.get("error", {}).get("code"),
                       "rgb": rgb_res.get("error", {}).get("code")},
        "ref01S2": {"band01Full": {"mean": mb1_full["mean"], "areaUm2": mb1_full["areaUm2"]},
                    "band01Roi": {"mean": mb1["mean"], "areaUm2": mb1["areaUm2"]},
                    "band02Full": {"mean": mb2_full["mean"]},
                    "band02Roi": {"mean": mb2["mean"], "areaUm2": mb2["areaUm2"]},
                    "decoySameRoi": {"mean": mbd["mean"], "imageName": bd.display_name},
                    "hashDiffers": b1.raw_pixel_hash() != bd.raw_pixel_hash()},
    }


def main():
    global WORKDIR, ENGINE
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
    ENGINE = ImageJEngine()
    try:
        run_engine(schema)
        run_tiff16(schema)
        run_d01(schema)
        run_d02(schema)
        run_d03(schema)
        run_q02(schema)
        run_adapter(schema)
        stats = ENGINE.stats()
    finally:
        ENGINE.close()
    # residual java helper process check after close
    try:
        pg = subprocess.run(["pgrep", "-f", "ImageJHelper"], capture_output=True, text=True)
        residual = pg.stdout.strip().splitlines() if pg.stdout.strip() else []
    except Exception:
        residual = ["pgrep_unavailable"]
    check("Z01_engine_close_leaves_no_java_helper_process_and_temp_cleanup",
          not residual and ENGINE.stats().get("alive") is False,
          {"residualProcesses": residual, "alive": ENGINE.stats().get("alive")})
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MOD-D", "contractVersion": "1.0.0",
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "ImageJ1 1.54p headless helper: D01-D03 both internal profiles, Q02, REF-01 S2 cross-check, PNG/TIFF adapter, no GUI",
        "engineStats": stats,
        "results": RESULTS,
    }
    (out_dir / "02-image-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scenario_map = {
        "03-d01-display-vs-pixels.json": {
            "task": "MOD-D", "scenario": "D01 16-bit grayscale display brightness/contrast/window separate from raw pixels, restore, both profiles",
            "result": EXTRAS.get("d01")},
        "04-d02-roi-measurements.json": {
            "task": "MOD-D", "scenario": "D02 2x2 synthetic full/sub ROI measurement, result table, locate_result; both profiles",
            "result": EXTRAS.get("d02")},
        "05-d03-calibration-profiles.json": {
            "task": "MOD-D", "scenario": "D03 calibration/rotation/display independence, scaling, profile capability differences; both profiles",
            "result": EXTRAS.get("d03")},
        "06-q02-baseline.json": {
            "task": "MOD-D", "scenario": "Q02 four pixels 0,2,4,6 at 2x3 um -> mean 3 area 24 um2, brightness unchanged; both profiles",
            "result": EXTRAS.get("q02")},
        "07-adapter-ref01-check.json": {
            "task": "MOD-D", "scenario": "PNG 8/16 adapter + REF-01 S2 band fixtures ImageJ output cross-check",
            "result": EXTRAS.get("adapter")},
    }
    for name, obj in scenario_map.items():
        (out_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print("SUMMARY MOD-D pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
