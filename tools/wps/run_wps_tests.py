#!/usr/bin/env python3
"""MOD-B WPS operation config & difference adapter tests (B01-B03, config, boundaries).

Stdlib only; headless; run from repository root via tests/wps/run_tests.py or:
  python3 tools/wps/run_wps_tests.py --workdir <fresh> --out-dir <fresh>
"""
from __future__ import annotations

import argparse
import ast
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

from adapters.wps_config import (CAPABILITIES, COMMANDS, COMPONENTS, CONTRACT_VERSION,  # noqa: E402
                                 FONT_FALLBACKS, SCHEMA_VERSION, TOOLBAR_PROFILES,
                                 VALIDATION, WpsConfigAdapter)
from editors.document import DocumentSession  # noqa: E402
from editors.grid import GridSession  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402
from shell import WorkbenchShell  # noqa: E402
from tools.wps.wps_harness import (SheetPaneEditor, SlidesPaneEditor,  # noqa: E402
                                   WordPaneEditor, WpsWorkspaceHarness)

RESULTS = []
EXTRAS = {}


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if len(text) > 1200:
        text = text[:1200] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:340]) if detail else ""))
    return bool(ok)


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def session_fingerprint(h, comp):
    if comp == "word":
        return sha_text(json.dumps({"texts": h.word.paragraph_texts(),
                                    "version": h.word.document_version,
                                    "cursor": h.panes["word"].cursor_state()},
                                   ensure_ascii=False, sort_keys=True))
    if comp == "sheet":
        grid_snap = json.dumps(h.sheet.snapshot(), ensure_ascii=False, sort_keys=True)
        return sha_text(grid_snap + "|" +
                        json.dumps(h.sheet.selection_info(), ensure_ascii=False, sort_keys=True))
    if comp == "slides":
        return sha_text(h.slides.snapshot_json())
    raise ValueError(comp)


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version", CONTRACT_VERSION == "1.0.0" and SCHEMA_VERSION == "wps.config.v1",
          {"contractVersion": CONTRACT_VERSION, "configSchema": SCHEMA_VERSION})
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
    pre = json.loads((ROOT / "docs/workstation/evidence/MOD-B/MOD-B-build-01/00-pre-state.json").read_text(encoding="utf-8"))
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
        "tools/document/run_document_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/image/run_image_tests.py",
        "tools/prism/run_prism_tests.py",
        "tools/slides/run_slides_tests.py",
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
          len(pre.get("referenceHashes", {})) == 6 and not ref_changed,
          {"compared": len(pre.get("referenceHashes", {})), "diffs": ref_changed})

    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "openpyxl", "python-pptx",
                        "python-docx", "tkinter", "PyQt", "PySide", "wx", "kivy", "scipy", "numpy",
                        "subprocess", "Popen", "os.system", "/Applications", "Library/Containers",
                        "kingsoft", "wpsconfig", "read_text", "write_text"]
    bad_imports = []
    bad_tokens = []
    fs_hits = []
    for fp in sorted((ROOT / "adapters/wps_config").rglob("*.py")):
        text = fp.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top not in ("__future__", "copy", "hashlib", "json", "re", "typing"):
                        bad_imports.append((str(fp.relative_to(ROOT)), a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                if top not in ("__future__", "copy", "hashlib", "json", "re", "typing"):
                    bad_imports.append((str(fp.relative_to(ROOT)), node.module))
        for tok in forbidden_tokens:
            if tok in text:
                bad_tokens.append((str(fp.relative_to(ROOT)), tok))
        if re.search(r"\bopen\s*\(|\bPath\s*\(", text):
            fs_hits.append(str(fp.relative_to(ROOT)))
    check("B05_wps_config_adapter_stdlib_only_no_fs_no_editor_shell_storage_import",
          not bad_imports and not bad_tokens and not fs_hits,
          {"badImports": bad_imports, "forbiddenTokens": bad_tokens, "fsHits": fs_hits})

    proc = subprocess.run(
        "ps -axo comm= | grep -Ei 'ImageJHelper|/soffice$|powerpnt|Microsoft PowerPoint|OnlyOffice|/Contents/MacOS/wpsoffice$|/Contents/MacOS/wps$' || true",
        shell=True, text=True, capture_output=True)
    check("B06_no_gui_office_or_wps_main_processes_started",
          proc.stdout.strip() == "", {"processes": proc.stdout.strip()})

    idx = subprocess.run("git diff --cached --name-only", shell=True, text=True,
                         capture_output=True, cwd=str(ROOT))
    check("B07_git_index_empty_no_staged_changes", idx.stdout.strip() == "",
          {"staged": idx.stdout.strip()})

    a = WpsConfigAdapter()
    errs = [a.execute("no.such.command"), a.activate_component("unknown"),
            a.switch_toolbar("sheet", "missing"), a.execute("sheet.format.cell"),
            a.execute("word.external.reopen"), a.font_substitution(""),
            a.execute("word.paragraph.indent", block_id="p1")]
    ok_errors = []
    for e in errs:
        ok_errors.append(e.get("ok") is False and not vdef(schema, "ErrorResponse", e))
    check("B08_error_responses_are_schema_valid_pact_error_responses",
          all(ok_errors) and len(errs) == 7,
          {"checked": len(errs), "allValid": all(ok_errors),
           "codes": [e.get("error", {}).get("code") for e in errs]})

    # adapter class owns only configuration state; no document content/draft storage
    adapter_src = (ROOT / "adapters/wps_config/adapter.py").read_text(encoding="utf-8")
    tree = ast.parse(adapter_src)
    assigned = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "WpsConfigAdapter":
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assign):
                    for tgt in sub.targets:
                        if isinstance(tgt, ast.Attribute) and isinstance(tgt.value, ast.Name) \
                                and tgt.value.id == "self":
                            assigned.add(tgt.attr)
    allowed_state = {"sessions", "shell", "active_component", "active_toolbar",
                     "shortcut_overrides", "events", "event_seq", "trace_seq"}
    private_session_hits = re.findall(r"\b(?:session|shell|pane|doc|sheet|slides)\._", adapter_src)
    check("B09_adapter_owns_only_config_state_and_uses_public_session_methods",
          assigned.issubset(allowed_state)
          and not any(x in assigned for x in ("documents", "drafts", "files", "storage"))
          and not private_session_hits,
          {"assignedState": sorted(assigned), "privateAccessHits": private_session_hits})


# =========================================================================
# C: config / capability difference / toolbar / shortcuts
# =========================================================================
def run_config(schema):
    check("C01_catalog_components_profiles_commands_valid",
          VALIDATION.get("ok") is True and VALIDATION.get("errors") == []
          and sorted(COMPONENTS) == ["sheet", "slides", "word"]
          and len(COMMANDS) == 65 and len(CAPABILITIES) == 33
          and sum(len(v) for v in TOOLBAR_PROFILES.values()) == 18
          and all(p in TOOLBAR_PROFILES[c] and TOOLBAR_PROFILES[c][p].get("groups")
                  for c in COMPONENTS for p in COMPONENTS[c]["profiles"])
          and all(desc.get("capability") in CAPABILITIES for desc in COMMANDS.values()),
          {"validation": VALIDATION,
           "components": {c: {"profiles": COMPONENTS[c]["profiles"],
                              "label": COMPONENTS[c]["label"],
                              "tabLabel": COMPONENTS[c]["tabLabel"]}
                          for c in COMPONENTS}})

    a = WpsConfigAdapter()
    diff = a.capability_diff()
    summary = diff["summary"]
    entries = {e["id"]: e for e in diff["entries"]}
    positive_routes = {"mod-f", "mod-a", "mod-g", "shell", "wps-adapter"}
    check("C02_capability_diff_declares_routes_statuses_and_gaps",
          summary["capabilities"] == 33 and summary["commands"] == 65
          and summary["byStatus"].get("supported") == 13
          and summary["byStatus"].get("limited_degradation") == 4
          and summary["byStatus"].get("unsupported") == 10
          and summary["byStatus"].get("wps_specific") == 3
          and summary["byStatus"].get("unverified_external") == 3
          and positive_routes.issubset(set(summary["byRoute"].keys()))
          and entries["sheet.quick_sum"]["route"] == "wps-adapter"
          and entries["sheet.quick_sum"]["status"] == "limited_degradation"
          and "GridSession.selection_info/get_cell/edit_cell" in entries["sheet.quick_sum"]["publicApi"]
          and entries["word.paragraph_indent"]["status"] == "limited_degradation"
          and entries["word.font_substitution"]["status"] == "limited_degradation"
          and entries["word.chinese_input"]["route"] == "mod-f"
          and entries["word.style"]["route"] == "mod-f"
          and entries["slides.page_management"]["route"] == "mod-g"
          and entries["sheet.selection"]["route"] == "mod-a"
          and entries["word.external_wps_reopen"]["status"] == "unverified_external"
          and entries["word.tracked_changes"]["status"] == "unsupported"
          and entries["sheet.cell_formatting"]["status"] == "unsupported"
          and entries["slides.slideshow"]["status"] == "unsupported"
          and entries["slides.master_theme"]["status"] == "unsupported"
          and entries["word.toolbar_profiles"]["status"] == "wps_specific",
          {"summary": summary,
           "sample": {k: {kk: entries[k][kk] for kk in ("component", "route", "status", "publicApi")}
                      for k in ("sheet.quick_sum", "word.paragraph_indent", "word.font_substitution",
                                "word.chinese_input", "slides.page_management",
                                "sheet.selection", "word.external_wps_reopen")}})

    # shortcuts & conflict detection
    b = WpsConfigAdapter()
    r_save = b.resolve_shortcut("word", "Mod+S")
    r_sheet = b.resolve_shortcut("sheet", "Alt+=")
    r_slide = b.resolve_shortcut("slides", "Mod+M")
    conflicts = b.shortcut_conflicts()
    conflict_word = [c for c in conflicts if c["combo"] == "Mod+B"]
    b_shell = WorkbenchShell()
    keymap_before = [(x.command, x.combo) for x in b_shell.keymap.bindings()]
    b.attach_shell(b_shell)
    customize = b.customize_shortcut("sheet", "sheet.quickSum", "Alt+Shift+=")
    sheet_alt = b.resolve_shortcut("sheet", "Alt+=")
    b.customize_shortcut("word", "word.toolbar.switch", "Ctrl+Alt+W")
    # toolbar switch does not reset shortcut overrides or shell keymap
    word_shortcuts_before = b.shortcuts("word")
    sheet_shortcuts_before = b.shortcuts("sheet")
    slides_shortcuts_before = b.shortcuts("slides")
    b.switch_toolbar("sheet", "data")
    b.switch_toolbar("word", "layout")
    check("C03_shortcut_mapping_conflict_detection_and_toolbar_isolation",
          r_save.get("ok") and r_save.get("commandId") == "common.save"
          and r_sheet.get("ok") and r_sheet.get("commandId") == "sheet.quickSum"
          and r_slide.get("ok") and r_slide.get("commandId") == "slides.insert"
          and len(conflict_word) == 1
          and conflict_word[0]["wpsCommand"] == "word.style.bold"
          and conflict_word[0]["shellCommand"] == "panel.toggle"
          and len(conflicts) == 1
          and customize.get("ok") and customize.get("keymapApplied") is False
          and b.resolve_shortcut("sheet", "Alt+Shift+=").get("commandId") == "sheet.quickSum"
          and sheet_alt.get("ok") is False and sheet_alt["error"]["reason"] == "shortcut_not_bound"
          and b.shortcuts("word") == word_shortcuts_before
          and b.shortcuts("sheet") == sheet_shortcuts_before
          and b.shortcuts("slides") == slides_shortcuts_before
          and [(x.command, x.combo) for x in b_shell.keymap.bindings()] == keymap_before
          and not vdef(schema, "ErrorResponse", sheet_alt),
          {"conflicts": conflicts, "customize": customize,
           "resolved": {"word.Mod+S": r_save.get("commandId"),
                        "sheet.Alt+=": r_sheet.get("commandId"),
                        "slides.Mod+M": r_slide.get("commandId")},
           "wordShortcuts": sorted(b.shortcuts("word").keys()),
           "sheetShortcuts": sorted(b.shortcuts("sheet").keys()),
           "slidesShortcuts": sorted(b.shortcuts("slides").keys())})

    c = WpsConfigAdapter()
    before_sessions = dict(c.sessions)
    r1 = c.switch_toolbar("word", "layout")
    r2 = c.switch_toolbar("sheet", "data")
    r3 = c.switch_toolbar("slides", "insert")
    bad_profile = c.switch_toolbar("slides", "missing")
    c.activate_component("sheet")
    info = c.active_component_info()
    check("C04_toolbar_profiles_switch_only_wps_config_state",
          r1.get("ok") and r2.get("ok") and r3.get("ok")
          and r1.get("stateOnly") is True and r1.get("sessionStateTouched") is False
          and r1.get("profile") == "layout" and r1.get("previousProfile") == "home"
          and c.active_toolbar == {"word": "layout", "sheet": "data", "slides": "insert"}
          and c.toolbar_state("word")["profileLabel"] == "布局"
          and c.toolbar_state("sheet")["profileLabel"] == "数据"
          and c.toolbar_state("slides")["profileLabel"] == "插入"
          and [g["label"] for g in c.toolbar_state("word")["groups"]] == ["页面", "段落与字体"]
          and bad_profile.get("ok") is False and bad_profile["error"]["code"] == "not_found"
          and info.get("component") == "sheet" and info["toolbar"]["profile"] == "data"
          and c.sessions == before_sessions
          and not vdef(schema, "ErrorResponse", bad_profile),
          {"activeToolbar": c.active_toolbar,
           "wordGroups": [g["label"] for g in c.toolbar_state("word")["groups"]],
           "sheetGroups": [g["label"] for g in c.toolbar_state("sheet")["groups"]],
           "slidesGroups": [g["label"] for g in c.toolbar_state("slides")["groups"]],
           "badProfile": bad_profile.get("error", {}).get("details")})

    d = WpsConfigAdapter()
    unsupported_cases = [
        ("word.track.changes", "word", "tracked_changes_unsupported"),
        ("word.macro.run", "word", "macros_unsupported"),
        ("word.private.open", "word", "wps_private_format_unsupported"),
        ("sheet.format.cell", "sheet", "cell_formatting_unsupported"),
        ("sheet.macro.run", "sheet", "macros_unsupported"),
        ("sheet.private.open", "sheet", "wps_private_format_unsupported"),
        ("slides.present", "slides", "slideshow_unsupported"),
        ("slides.transition.add", "slides", "animations_unsupported"),
        ("slides.master.edit", "slides", "master_theme_editing_unsupported"),
        ("slides.private.open", "slides", "wps_private_format_unsupported"),
    ]
    reject_report = {}
    all_ok = True
    for cmd, comp, reason in unsupported_cases:
        res = d.execute(cmd, component=comp)
        reject_report[cmd] = {"code": res.get("error", {}).get("code"),
                              "reason": res.get("error", {}).get("reason"),
                              "schemaValid": not vdef(schema, "ErrorResponse", res)}
        if not (res.get("ok") is False and res["error"]["code"] == "unsupported_capability"
                and res["error"]["reason"] == reason and not vdef(schema, "ErrorResponse", res)):
            all_ok = False
    check("C05_unsupported_wps_hyped_features_explicitly_rejected_schema_valid",
          all_ok, reject_report)

    e = WpsConfigAdapter()
    font_cases = {
        "songti_preferred": e.execute("word.font.substitution", requested="宋体",
                                      availableFonts=["Songti SC", "PingFang SC"]),
        "pingfang_only": e.execute("word.font.substitution", requested="宋体",
                                   availableFonts=["PingFang SC"]),
        "requested_available": e.execute("word.font.substitution", requested="宋体",
                                         availableFonts=["宋体"]),
        "no_fonts_available": e.execute("word.font.substitution", requested="宋体",
                                        availableFonts=[]),
        "unknown_font": e.execute("word.font.substitution", requested="UnknownFont",
                                  availableFonts=["PingFang SC"]),
        "arial_unavailable": e.execute("word.font.substitution", requested="Arial",
                                       availableFonts=["Helvetica"]),
        "no_check": e.font_substitution("黑体", None),
    }
    fc = font_cases
    check("C06_font_substitution_table_inspection_limited_headless_preview",
          fc["songti_preferred"].get("ok")
          and fc["songti_preferred"]["resolved"] == "Songti SC"
          and fc["songti_preferred"]["substituted"] is True
          and fc["songti_preferred"]["declaredKnown"] is True
          and fc["songti_preferred"]["availabilityCheck"] == "caller_supplied_font_set"
          and fc["songti_preferred"]["fallbackChain"] == ["Songti SC", "PingFang SC", "sans-serif"]
          and fc["pingfang_only"]["resolved"] == "PingFang SC"
          and fc["requested_available"]["resolved"] == "宋体"
          and fc["requested_available"]["substituted"] is False
          and fc["no_fonts_available"]["resolved"] == "sans-serif"
          and fc["no_fonts_available"]["substituted"] is True
          and fc["unknown_font"]["resolved"] == "PingFang SC"
          and fc["unknown_font"]["declaredKnown"] is False
          and fc["arial_unavailable"]["resolved"] == "Helvetica"
          and fc["no_check"]["availabilityCheck"] == "unverified_headless_no_os_font_inspection",
          {k: {kk: v.get(kk) for kk in ("requested", "resolved", "substituted", "fallbackChain",
                                        "availabilityCheck", "declaredKnown")}
           for k, v in fc.items()})


# =========================================================================
# B01: multi-component tabs (word/sheet/slides), focus/cursor, save/undo isolation
# =========================================================================
def run_b01(schema, workdir: Path):
    h = WpsWorkspaceHarness(workdir)
    init = h.state_summary()
    texts0 = h.word.paragraph_texts()
    slide_ids0 = [s["slideId"] for s in h.slides.thumbnails()]
    wver_initial = h.word.document_version
    slver_initial = h.slides.presentation_version
    check("B01_01_three_components_open_as_tabs_with_initial_cursors_state",
          init["order"] == ["pane-word", "pane-sheet", "pane-slides"]
          and init["focus"]["focusedPaneId"] == "pane-word"
          and init["focus"]["focusVisible"] is True
          and init["activeComponent"] == "word"
          and set(h.adapter.sessions) == {"word", "sheet", "slides"}
          and h.panes["word"].cursor_state() == {"blockId": h.word_paragraph_id, "offset": 3}
          and h.sheet.selection_info()["range"] == "A1"
          and h.slides.selection_state()["count"] == 0
          and [COMPONENTS[c]["tabLabel"] for c in ("word", "sheet", "slides")] == ["文字", "表格", "演示"]
          and h.adapter.toolbar_state()["component"] == "word"
          and h.adapter.toolbar_state("sheet")["profile"] == "home"
          and h.adapter.toolbar_state("slides")["profile"] == "home"
          and set(init["drafts"][c]["draftRev"] for c in ("word", "sheet", "slides")) == {0},
          {"state": init, "wordCursor": h.panes["word"].cursor_state(),
           "sheetSelection": h.sheet.selection_info(), "slidesInitial": slide_ids0})

    # set per-component cursors/selection through WPS routes
    wcur = h.adapter.execute("word.cursor.set", block_id=h.word_paragraph_id, offset=4)
    ssel = h.adapter.execute("sheet.select.range", range="B2:B4")
    slide0 = h.slides.thumbnails()[0]
    shape0 = slide0["shapeIds"][0]
    ssel2 = h.adapter.execute("slides.select", shape_ids=[shape0], mode="replace")
    # switch tabs via shell/WPS next/prev, preserving cursors
    nxt1 = h.adapter.execute("common.tab.next")
    focus1 = h.shell.focus_state()
    active1 = h.adapter.active_component
    wcur1 = h.panes["word"].cursor_state()
    ssel1 = h.sheet.selection_info()
    ssel1b = h.slides.selection_state()
    nxt2 = h.adapter.execute("common.tab.next")
    active2 = h.adapter.active_component
    prev1 = h.adapter.execute("common.tab.prev")
    active3 = h.adapter.active_component
    direct = h.shell.focus_pane("pane-word", visible=True, reason="test.direct")
    synced = h.adapter.sync_active_component()
    check("B01_02_tab_switch_preserves_each_cursor_selection_and_focus_visibility",
          wcur.get("ok") and ssel.get("ok") and ssel2.get("ok")
          and nxt1.get("ok") and focus1["focusedPaneId"] == "pane-sheet"
          and active1 == "sheet" and wcur1 == {"blockId": h.word_paragraph_id, "offset": 4}
          and ssel1["range"] == "B2:B4" and ssel1b["selection"] == [shape0]
          and nxt2.get("ok") and active2 == "slides"
          and prev1.get("ok") and active3 == "sheet"
          and direct.get("ok") and synced == "word"
          and h.panes["word"].cursor_state() == {"blockId": h.word_paragraph_id, "offset": 4}
          and h.sheet.selection_info()["range"] == "B2:B4"
          and h.slides.selection_state()["selection"] == [shape0]
          and h.word.document_version == wver_initial
          and h.slides.presentation_version == slver_initial,
          {"wordCursor": wcur1, "sheetSelection": ssel1, "slidesSelection": ssel1b,
           "focusSequence": [focus1["focusedPaneId"], "pane-slides", "pane-sheet", "pane-word"],
           "activeComponent": synced})

    # drag slides tab to leftmost and check split rects + session state preservation
    before_drag = {c: session_fingerprint(h, c) for c in ("word", "sheet", "slides")}
    drag = h.drag_tab("slides", 0)
    order_drag = h.shell.pane_order()
    grid_rects = h.layout_rects("grid", 2)
    horiz_rects = h.layout_rects("horizontal")
    after_drag = {c: session_fingerprint(h, c) for c in ("word", "sheet", "slides")}
    drag2 = h.drag_tab("slides", 2)
    order_restored = h.shell.pane_order()
    check("B01_03_drag_to_split_panes_preserves_sessions_cursors_and_layout_rects",
          drag.get("ok") and drag.get("order") == ["pane-slides", "pane-word", "pane-sheet"]
          and order_drag == ["pane-slides", "pane-word", "pane-sheet"]
          and grid_rects == {
              "pane-slides": {"x": 0, "y": 0, "width": 720, "height": 450},
              "pane-word": {"x": 720, "y": 0, "width": 720, "height": 450},
              "pane-sheet": {"x": 0, "y": 450, "width": 720, "height": 450}}
          and horiz_rects["pane-slides"]["width"] == 480
          and horiz_rects["pane-word"]["x"] == 480
          and horiz_rects["pane-sheet"]["x"] == 960
          and all(r["width"] > 0 and r["height"] > 0 and r["x"] >= 0 and r["y"] >= 0
                  for r in grid_rects.values())
          and before_drag == after_drag
          and drag2.get("ok") and order_restored == ["pane-word", "pane-sheet", "pane-slides"]
          and h.panes["word"].cursor_state() == {"blockId": h.word_paragraph_id, "offset": 4}
          and h.sheet.selection_info()["range"] == "B2:B4"
          and h.slides.selection_state()["selection"] == [shape0]
          and all(h.panes[c].subscriber_count() == 1 for c in ("word", "sheet", "slides")),
          {"orderAfterDrag": order_drag, "gridRects": grid_rects,
           "horizontalRects": horiz_rects, "orderRestored": order_restored,
           "sessionFingerprintsStable": before_drag == after_drag})

    # edits in each component then undo only focused session
    h.activate("word")
    word_before = h.word.paragraph_text(h.word_paragraph_id)
    sheet_fp_before = session_fingerprint(h, "sheet")
    slides_fp_before = session_fingerprint(h, "slides")
    edit_w = h.adapter.execute("word.insert.text", text="甲")
    word_after = h.word.paragraph_text(h.word_paragraph_id)
    word_fp_after_word_edit = session_fingerprint(h, "word")
    w_version = h.word.document_version
    h.activate("sheet")
    edit_s = h.adapter.execute("sheet.cell.edit", cell="B2", text="10")
    sheet_fp_after_edit = session_fingerprint(h, "sheet")
    w_fp_after_sheet_edit = session_fingerprint(h, "word")
    slides_fp_after_sheet_edit = session_fingerprint(h, "slides")
    s_version = h.sheet.revision
    h.activate("slides")
    edit_sl = h.adapter.execute("slides.insert", title="新增幻灯片", body="正文")
    slides_fp_after_edit = session_fingerprint(h, "slides")
    w_fp_after_slides_edit = session_fingerprint(h, "word")
    sheet_fp_after_slides_edit = session_fingerprint(h, "sheet")
    slide_count_after_edit = len(h.slides.thumbnails())
    sl_version = h.slides.presentation_version
    check("B01_04_edits_in_each_component_and_undo_only_affects_focused_file",
          edit_w.get("ok") and word_after != word_before and "甲" in word_after
          and edit_s.get("ok") and h.sheet.cell_value("B2") == 10
          and sheet_fp_before != sheet_fp_after_edit
          and w_fp_after_sheet_edit == word_fp_after_word_edit
          and slides_fp_after_sheet_edit == slides_fp_before
          and edit_sl.get("ok") and slide_count_after_edit == 2 and sl_version != "r1"
          and slides_fp_after_edit != slides_fp_before
          and w_fp_after_slides_edit == word_fp_after_word_edit
          and sheet_fp_after_slides_edit == sheet_fp_after_edit,
          {"word": [word_before, word_after, w_version],
           "sheetB2": h.sheet.cell_value("B2"), "sheetRevision": s_version,
           "slidesCount": slide_count_after_edit, "slidesVersion": sl_version})

    # undo word: only word reverts; sheet B2=10 & 2 slides remain
    h.activate("word")
    sheet_before_w_undo = session_fingerprint(h, "sheet")
    slides_before_w_undo = session_fingerprint(h, "slides")
    u_w = h.adapter.execute("common.undo")
    check("B01_05_undo_scoped_to_focused_word_sheet_slides_untouched",
          u_w.get("ok") and h.word.paragraph_text(h.word_paragraph_id) == word_before
          and h.word.document_version != w_version
          and h.sheet.cell_value("B2") == 10
          and session_fingerprint(h, "sheet") == sheet_before_w_undo
          and session_fingerprint(h, "slides") == slides_before_w_undo
          and len(h.slides.thumbnails()) == 2,
          {"wordText": h.word.paragraph_text(h.word_paragraph_id),
           "wordVersion": h.word.document_version,
           "sheetB2": h.sheet.cell_value("B2"), "slidesCount": len(h.slides.thumbnails())})

    # undo sheet -> B2 back 1; slides still 2; redo -> 10
    h.activate("sheet")
    word_before_s_undo = session_fingerprint(h, "word")
    slides_before_s_undo = session_fingerprint(h, "slides")
    u_s = h.adapter.execute("common.undo")
    b2_undone = h.sheet.cell_value("B2")
    sheet_selection_after_undo = h.sheet.selection_info()["range"]
    still_slides = len(h.slides.thumbnails())
    slides_after_sheet_undo = session_fingerprint(h, "slides")
    word_after_sheet_undo = session_fingerprint(h, "word")
    r_s = h.adapter.execute("common.redo")
    b2_redone = h.sheet.cell_value("B2")
    # undo slides -> back to 1 slide; sheet/word unaffected
    h.activate("slides")
    word_before_sl_undo = session_fingerprint(h, "word")
    sheet_before_sl_undo = session_fingerprint(h, "sheet")
    u_sl = h.adapter.execute("common.undo")
    slide_count_undone = len(h.slides.thumbnails())
    check("B01_06_undo_redo_scoped_per_component_without_cross_file_mutation",
          u_s.get("ok") and b2_undone == 1 and still_slides == 2
          and word_after_sheet_undo == word_before_s_undo
          and slides_after_sheet_undo == slides_before_s_undo
          and sheet_selection_after_undo == "B2:B4"
          and r_s.get("ok") and b2_redone == 10
          and u_sl.get("ok") and slide_count_undone == 1
          and session_fingerprint(h, "word") == word_before_sl_undo
          and session_fingerprint(h, "sheet") == sheet_before_sl_undo
          and h.sheet.cell_value("B2") == 10,
          {"sheetUndoB2": b2_undone, "sheetRedoB2": b2_redone,
           "slidesStill": still_slides, "slidesUndoCount": slide_count_undone,
           "sheetSelectionDuringUndo": sheet_selection_after_undo})

    # save only focused file (ProjectStore draft per asset)
    drafts_before_save = h.session_drafts()
    h.activate("word")
    save_w = h.adapter.execute("common.save")
    drafts_after_w = h.session_drafts()
    h.activate("sheet")
    save_s = h.shell.handle_key("s", ("Mod",))
    drafts_after_s = h.session_drafts()
    h.activate("slides")
    save_sl = h.adapter.execute("common.save")
    drafts_after_sl = h.session_drafts()
    check("B01_07_save_only_focused_file_writes_own_store_draft_others_unchanged",
          save_w.get("ok") and save_w.get("wpsComponent") == "word"
          and drafts_before_save["word"]["draftRev"] == 0
          and drafts_after_w["word"]["draftRev"] == 1
          and drafts_after_w["sheet"]["draftRev"] == 0 and drafts_after_w["slides"]["draftRev"] == 0
          and save_s.get("ok") and save_s.get("command") == "file.save"
          and drafts_after_s["sheet"]["draftRev"] == 1
          and drafts_after_s["word"]["draftRev"] == 1
          and drafts_after_s["slides"]["draftRev"] == 0
          and save_sl.get("ok") and drafts_after_sl["slides"]["draftRev"] == 1
          and drafts_after_sl["word"]["draftRev"] == 1
          and drafts_after_sl["sheet"]["draftRev"] == 1
          and save_w.get("sessionId") == "session-word"
          and save_s.get("sessionId") == "session-sheet"
          and save_sl.get("sessionId") == "session-slides"
          and h.store.ORIGINAL_WRITE_ENABLED is False
          and len({drafts_after_sl[c]["draftHash"] for c in ("word", "sheet", "slides")}) == 3,
          {"draftsBefore": drafts_before_save, "afterWordSave": drafts_after_w,
           "afterSheetSave": drafts_after_s, "afterSlidesSave": drafts_after_sl,
           "saveResponses": [
               {"component": save_w.get("wpsComponent"), "session": save_w.get("sessionId"),
                "draftRev": save_w.get("draftRev")},
               {"component": save_s.get("wpsComponent"), "session": save_s.get("sessionId"),
                "draftRev": save_s.get("draftRev")},
               {"component": save_sl.get("wpsComponent"), "session": save_sl.get("sessionId"),
                "draftRev": save_sl.get("draftRev")}]})

    # toolbar switch isolation: sessions, shell keymap, shortcut preferences preserved
    state_before_toolbar = h.state_summary()
    fps_before_toolbar = {c: session_fingerprint(h, c) for c in ("word", "sheet", "slides")}
    shortcuts_before = h.adapter.shortcuts()
    keymap_before = [(x.command, x.combo) for x in h.shell.keymap.bindings()]
    switch1 = h.adapter.execute("sheet.toolbar.switch", profile="data")
    switch2 = h.adapter.execute("word.toolbar.switch", profile="layout")
    switch3 = h.adapter.execute("slides.toolbar.switch", profile="insert")
    shortcuts_after = h.adapter.shortcuts()
    keymap_after = [(x.command, x.combo) for x in h.shell.keymap.bindings()]
    fps_after = {c: session_fingerprint(h, c) for c in ("word", "sheet", "slides")}
    state_after_toolbar = h.state_summary()
    # customize sheet shortcut then switch toolbar again; preference persists
    h.adapter.customize_shortcut("sheet", "sheet.quickSum", "Alt+Shift+=")
    sheet_sc_before = h.adapter.shortcuts("sheet")
    h.adapter.execute("sheet.toolbar.switch", profile="view")
    sheet_sc_after = h.adapter.shortcuts("sheet")
    check("B01_08_toolbar_switch_does_not_reset_shortcuts_or_touch_sessions_keymap",
          switch1.get("ok") and switch2.get("ok") and switch3.get("ok")
          and h.adapter.active_toolbar == {"word": "layout", "sheet": "view", "slides": "insert"}
          and shortcuts_after == shortcuts_before
          and keymap_after == keymap_before
          and fps_after == fps_before_toolbar
          and state_after_toolbar["order"] == state_before_toolbar["order"]
          and state_after_toolbar["focus"] == state_before_toolbar["focus"]
          and state_after_toolbar["drafts"] == state_before_toolbar["drafts"]
          and sheet_sc_after == sheet_sc_before
          and sheet_sc_after.get("Alt+Shift+=") == "sheet.quickSum"
          and sheet_sc_after.get("Mod+S") == "common.save"
          and h.adapter.resolve_shortcut("word", "Mod+B").get("commandId") == "word.style.bold",
          {"activeToolbar": h.adapter.active_toolbar,
           "shortcutsPreserved": shortcuts_after == shortcuts_before,
           "keymapPreserved": keymap_after == keymap_before,
           "sessionFingerprintsPreserved": fps_after == fps_before_toolbar,
           "sheetShortcutOverride": sheet_sc_after.get("Alt+Shift+=")})

    # close/reopen tab keeps session state; pane kind caveat documented
    h.activate("slides")
    slides_before_close = (len(h.slides.thumbnails()), h.slides.presentation_version,
                           h.slides.selection_state())
    close = h.shell.dispatch_command("pane.close")
    order_closed = h.shell.pane_order()
    still_registered = h.panes["slides"].session_id in h.shell.sessions
    reopen = h.shell.dispatch_command("pane.reopen")
    order_reopened = h.shell.pane_order()
    new_pane = h.shell.focused_pane()
    check("B01_09_close_reopen_tab_keeps_session_data_and_restores_pane",
          close.get("ok") and order_closed == ["pane-word", "pane-sheet"]
          and still_registered and reopen.get("ok")
          and order_reopened == ["pane-word", "pane-sheet", reopen.get("paneId")]
          and new_pane is not None and new_pane.session_id == "session-slides"
          and (len(h.slides.thumbnails()), h.slides.presentation_version,
               h.slides.selection_state()) == slides_before_close,
          {"closedOrder": order_closed, "reopenedOrder": order_reopened,
           "reopenedPane": {"paneId": reopen.get("paneId"), "sessionId": "session-slides",
                            "paneKind": getattr(new_pane, "kind", None)},
           "slidesState": slides_before_close})

    EXTRAS["b01"] = {
        "initial": init,
        "cursorSelection": {"wordCursor": {"blockId": h.word_paragraph_id, "offset": 4},
                            "sheetSelection": "B2:B4", "slidesShape": shape0},
        "dragToSplit": {"orderAfterDrag": order_drag, "gridRects": grid_rects,
                        "horizontalRects": horiz_rects, "orderRestored": order_restored},
        "editsUndo": {"wordBefore": word_before, "wordAfter": word_after,
                      "wordUndone": h.word.paragraph_text(h.word_paragraph_id),
                      "sheetB2AfterRedo": h.sheet.cell_value("B2"),
                      "slidesCountAfterUndo": slide_count_undone},
        "draftsAfterSaves": drafts_after_sl,
        "toolbarIsolation": {"activeToolbar": h.adapter.active_toolbar,
                             "shortcuts": h.adapter.shortcuts(),
                             "keymapPreserved": keymap_after == keymap_before},
        "closeReopen": {"orderClosed": order_closed, "orderReopened": order_reopened,
                        "paneId": reopen.get("paneId"),
                        "slidesState": slides_state_serializable(slides_before_close)},
    }
    return h


def slides_state_serializable(state):
    slides, ver, sel = state
    return {"slides": slides, "version": ver, "selection": sel}


# =========================================================================
# B02: spreadsheet habits via MOD-A public operations
# =========================================================================
def run_b02(schema):
    grid = GridSession("wb-b02", asset_id="asset:wps:b02", display_name="工作簿.xlsx",
                       session_id="wps-b02-grid")
    grid.set_cell_value("A1", "项目", "text")
    grid.set_cell_value("B1", "数值", "text")
    for row, (label, val) in enumerate([("甲", 10), ("乙", 20), ("丙", 30)], start=2):
        grid.set_cell_value("A%d" % row, label, "text")
        grid.set_cell_value("B%d" % row, val, "number")
    adapter = WpsConfigAdapter(sessions={"sheet": grid})
    sel0 = grid.selection_info()
    snap0 = json.dumps(grid.snapshot(), ensure_ascii=False, sort_keys=True)
    # switch toolbar: only WPS config state changes, grid untouched
    tb_home = adapter.toolbar_state("sheet")
    before_grid_state = {"selection": sel0, "snapshot": snap0, "revision": grid.revision,
                         "summary": grid.summary()}
    sw1 = adapter.execute("sheet.toolbar.switch", profile="data")
    mid_state = {"selection": grid.selection_info(), "snapshot": json.dumps(grid.snapshot(), ensure_ascii=False, sort_keys=True),
                 "revision": grid.revision, "summary": grid.summary()}
    sw2 = adapter.execute("sheet.toolbar.switch", profile="formulas")
    sw3 = adapter.execute("sheet.toolbar.switch", profile="home")
    after_state = {"selection": grid.selection_info(), "snapshot": json.dumps(grid.snapshot(), ensure_ascii=False, sort_keys=True),
                   "revision": grid.revision, "summary": grid.summary()}
    check("B02_01_toolbar_profiles_switch_without_touching_grid_state_or_preferences",
          tb_home["profile"] == "home"
          and [g["label"] for g in tb_home["groups"]] == ["编辑", "剪贴板", "单元格", "工具"]
          and sw1.get("ok") and sw1.get("profile") == "data"
          and sw2.get("ok") and sw2.get("profile") == "formulas"
          and sw3.get("ok") and sw3.get("profile") == "home"
          and before_grid_state == mid_state == after_state
          and adapter.active_toolbar["sheet"] == "home"
          and adapter.shortcut_conflicts("sheet") == [],
          {"profiles": [sw1.get("profile"), sw2.get("profile"), sw3.get("profile")],
           "gridUnchanged": before_grid_state == after_state,
           "homeGroups": [g["label"] for g in tb_home["groups"]],
           "activeToolbar": adapter.active_toolbar})

    # range selection via WPS command -> GridSession.select_range
    sel_res = adapter.execute("sheet.select.range", range="B2:B4")
    sel_info = grid.selection_info()
    check("B02_02_select_range_and_extend_route_to_mod_a_public_selection",
          sel_res.get("ok") and sel_res.get("selection") == sel_info
          and sel_info == {"sheet": "Sheet1", "anchor": "B2", "focus": "B4",
                           "range": "B2:B4",
                           "bounds": {"startRow": 2, "startColumn": 2,
                                      "endRow": 4, "endColumn": 2}}
          and grid.revision == before_grid_state["revision"]
          and json.dumps(grid.snapshot(), ensure_ascii=False, sort_keys=True) == snap0,
          {"selection": sel_info, "revisionUnchanged": grid.revision == before_grid_state["revision"]})
    ext = adapter.execute("sheet.select.extend", cell="B5")
    after_ext = grid.selection_info()
    back = adapter.execute("sheet.select.range", range="B2:B4")
    check("B02_03_shift_extend_selection_updates_focus_range_without_edit",
          ext.get("ok") and after_ext["range"] == "B2:B5"
          and after_ext["anchor"] == "B2" and after_ext["focus"] == "B5"
          and back.get("ok") and grid.selection_info()["range"] == "B2:B4"
          and grid.revision == before_grid_state["revision"],
          {"rangeExtended": after_ext["range"], "rangeRestored": grid.selection_info()["range"]})

    # quick sum read-only: sum 60, average 20, count 3; selection/no edit untouched
    rev_before_qs = grid.revision
    snap_before_qs = json.dumps(grid.snapshot(), ensure_ascii=False, sort_keys=True)
    qs = adapter.execute("sheet.quickSum")
    check("B02_04_quick_sum_readonly_summarizes_selection_without_edit_or_selection_change",
          qs.get("ok") and qs.get("range") == "B2:B4" and qs.get("sum") == 60
          and qs.get("count") == 3 and qs.get("average") == 20.0
          and qs.get("min") == 10 and qs.get("max") == 30
          and qs.get("skippedNonNumeric") == 0
          and [c["cell"] for c in qs.get("numericCells", [])] == ["B2", "B3", "B4"]
          and qs.get("inserted") is None
          and grid.selection_info()["range"] == "B2:B4"
          and grid.revision == rev_before_qs
          and json.dumps(grid.snapshot(), ensure_ascii=False, sort_keys=True) == snap_before_qs
          and grid.cell_value("B5") is None
          and qs.get("status") == "limited_degradation",
          {"quickSum": {k: qs.get(k) for k in ("range", "sum", "count", "average", "min", "max",
                                               "skippedNonNumeric", "numericCells", "inserted")},
           "selectedRange": grid.selection_info()["range"], "revisionUnchanged": grid.revision == rev_before_qs})

    # quick sum insert formula =SUM(B2:B4) at B5 via public edit_cell; selection stays B2:B4
    qs_ins = adapter.execute("sheet.quickSum", insert=True)
    b5 = grid.get_cell("B5")
    rev_after_qs = grid.revision
    check("B02_05_quick_sum_inserts_sum_formula_via_mod_a_edit_cell_selection_preserved",
          qs_ins.get("ok") and qs_ins.get("inserted", {}).get("cell") == "B5"
          and qs_ins["inserted"]["formula"] == "=SUM(B2:B4)"
          and qs_ins["inserted"]["value"] == 60
          and qs_ins["inserted"]["valueType"] == "number"
          and qs_ins["inserted"]["revision"] == "g%d" % grid.revision
          and b5.get("ok") and b5.get("value") == 60 and b5.get("valueType") == "number"
          and b5.get("formula") == "=SUM(B2:B4)"
          and b5["record"]["cachedValue"] == 60
          and grid.selection_info()["range"] == "B2:B4"
          and grid.revision == rev_before_qs + 1 and rev_after_qs == rev_before_qs + 1
          and grid.cell_value("B2") == 10 and grid.cell_value("B3") == 20 and grid.cell_value("B4") == 30,
          {"inserted": qs_ins.get("inserted"), "B5": b5,
           "selectionAfter": grid.selection_info()["range"]})

    # undo/redo quick sum via GridSession public methods
    u = grid.undo()
    b5_after_undo = grid.get_cell("B5").get("value")
    r = grid.redo()
    b5_after_redo = grid.get_cell("B5").get("value")
    check("B02_06_quick_sum_insert_is_mod_a_undoable_redoable",
          u.get("ok") and b5_after_undo is None
          and r.get("ok") and b5_after_redo == 60
          and grid.selection_info()["range"] == "B2:B4"
          and grid.cell_value("B5") == 60,
          {"B5AfterUndo": b5_after_undo, "B5AfterRedo": b5_after_redo,
           "selection": grid.selection_info()["range"]})

    # copy/paste rectangle via WPS commands -> GridSession public clipboard
    sel_copy = adapter.execute("sheet.select.range", range="B2:B4")
    cp = adapter.execute("sheet.copy")
    sel_dest = adapter.execute("sheet.select.cell", cell="C2")
    ps = adapter.execute("sheet.paste")
    pasted = {c: grid.cell_value(c) for c in ("C2", "C3", "C4")}
    source = {c: grid.cell_value(c) for c in ("B2", "B3", "B4")}
    check("B02_07_copy_paste_rectangle_routes_to_mod_a_and_preserves_types",
          sel_copy.get("ok") and cp.get("ok") and cp.get("copiedRange") == "Sheet1!B2:B4"
          and cp.get("rows") == 3 and cp.get("columns") == 1
          and sel_dest.get("ok") and sel_dest.get("selection")["range"] == "C2"
          and ps.get("ok") and ps.get("pastedRange") == "Sheet1!C2:C4"
          and pasted == {"C2": 10, "C3": 20, "C4": 30}
          and source == {"B2": 10, "B3": 20, "B4": 30}
          and grid.cell_value("B5") == 60
          and grid.cell_type("C2") == "number" and grid.cell_type("C3") == "number",
          {"copy": cp.get("copiedRange"), "paste": ps.get("pastedRange"),
           "pasted": pasted, "source": source,
           "selectionAfterPaste": grid.selection_info()["range"]})

    # fill formula translation through WPS command
    edit_d2 = adapter.execute("sheet.cell.edit", cell="D2", text="=SUM(B2:B3)")
    fill = adapter.execute("sheet.fill", source_range="D2", target_range="D2:D3")
    d2 = grid.get_cell("D2")
    d3 = grid.get_cell("D3")
    check("B02_08_fill_formula_translation_routes_to_mod_a_and_recomputes",
          edit_d2.get("ok") and fill.get("ok") and fill.get("filledRange") == "Sheet1!D2:D3"
          and d2.get("formula") == "=SUM(B2:B3)" and d2.get("value") == 30
          and d3.get("formula") == "=SUM(B3:B4)" and d3.get("value") == 50
          and grid.cell_value("B2") == 10 and grid.cell_value("B4") == 30,
          {"D2": {"formula": d2.get("formula"), "value": d2.get("value")},
           "D3": {"formula": d3.get("formula"), "value": d3.get("value")}})

    # non-numeric selection error and toolbar switching after edits still isolated
    non_numeric = adapter.execute("sheet.select.range", range="A1:A4")
    qs_err = adapter.execute("sheet.quickSum", insert=True)
    rev_before_switch = grid.revision
    snap_before_switch = json.dumps(grid.snapshot(), ensure_ascii=False, sort_keys=True)
    sel_before_switch = grid.selection_info()
    sw_after = adapter.execute("sheet.toolbar.switch", profile="wps")
    check("B02_09_non_numeric_quick_sum_rejected_and_toolbar_switch_only_config",
          non_numeric.get("ok") and qs_err.get("ok") is False
          and qs_err["error"]["code"] == "validation_failed"
          and qs_err["error"]["reason"] == "no_numeric_cells"
          and not vdef(schema, "ErrorResponse", qs_err)
          and sw_after.get("ok") and sw_after.get("profile") == "wps"
          and grid.selection_info() == sel_before_switch
          and grid.revision == rev_before_switch
          and json.dumps(grid.snapshot(), ensure_ascii=False, sort_keys=True) == snap_before_switch,
          {"error": qs_err.get("error", {}).get("details"),
           "selection": grid.selection_info()["range"],
           "toolbarNow": adapter.active_toolbar["sheet"]})

    EXTRAS["b02"] = {
        "toolbar": {"homeGroups": [g["label"] for g in tb_home["groups"]],
                    "activeAfter": adapter.active_toolbar,
                    "gridStatePreserved": before_grid_state == after_state},
        "quickSumReadonly": {k: qs.get(k) for k in ("range", "sum", "count", "average",
                                                    "min", "max", "numericCells",
                                                    "skippedNonNumeric", "inserted")},
        "quickSumInsert": {"inserted": qs_ins.get("inserted"), "B5": b5.get("record"),
                           "selectionAfter": grid.selection_info()["range"]},
        "copyPaste": {"copied": cp.get("copiedRange"), "pastedRange": ps.get("pastedRange"),
                      "pastedValues": pasted, "sourceValues": source},
        "fill": {"D2": {"formula": d2.get("formula"), "value": d2.get("value")},
                 "D3": {"formula": d3.get("formula"), "value": d3.get("value")}},
        "nonNumericError": qs_err.get("error", {}),
        "finalSelection": grid.selection_info(),
    }
    return grid


# =========================================================================
# B03: word editing, IME guard, indent, style/pagination, font substitution
# =========================================================================
def run_b03(schema):
    doc = DocumentSession("wps-b03-doc", document_id="doc-b03", title="WPS 文字编辑")
    p_cn = doc.insert_paragraph("", "Normal")["result"]["blockId"]
    p_indent = doc.insert_paragraph("A" * 46, "Normal")["result"]["blockId"]
    p_long = doc.insert_paragraph("实" * 480, "Normal")["result"]["blockId"]
    p_style = doc.insert_paragraph("样式段落", "Normal")["result"]["blockId"]
    shell = WorkbenchShell()
    pane = WordPaneEditor(doc, "session-word-b03", "文档.docx", initial_cursor=(p_cn, 0))
    shell.register_session(pane.session_id, pane)
    opened = shell.open_pane(pane.session_id, pane_id="pane-word-b03", title="文档.docx",
                             kind="word", focus=True)
    adapter = WpsConfigAdapter(sessions={"word": doc}, shell=shell)
    adapter.activate_component("word")
    layout0 = doc.layout()
    spans0 = layout0["blockSpans"]
    check("B03_01_document_built_via_mod_f_public_api_with_multi_page_preview",
          opened.get("ok") and doc.paragraph_text(p_cn) == ""
          and doc.paragraph_text(p_indent) == "A" * 46
          and layout0["pageCount"] == 2
          and spans0[p_indent]["lines"] == 1
          and any(item["blockId"] == p_long for page in layout0["pages"]
                  for item in page["items"])
          and sum(1 for page in layout0["pages"] for item in page["items"]
                  if item["blockId"] == p_long) == 2
          and doc.cursor == {"blockId": p_cn, "offset": 0}
          and doc.document_version == "r5",
          {"pageCount": layout0["pageCount"], "blockSpans": spans0,
           "paragraphCount": len(doc.paragraph_texts()), "version": doc.document_version})

    # IME composition: updates do not mutate; all commands suppressed while composing
    snap_before_ime = doc.snapshot_json()
    ver_before_ime = doc.document_version
    undo_before_ime = len(doc.undo_stack)
    save_before_ime = pane.save_count
    start = shell.ime_start()
    up1 = shell.ime_update("zhong")
    up2 = shell.ime_update("wen")
    while_composing = []
    while_composing.append(shell.dispatch_command("file.save"))
    while_composing.append(shell.handle_key("s", ("Mod",)))
    while_composing.append(shell.handle_key("z", ("Mod",)))
    while_composing.append(adapter.execute("word.paragraph.indent", block_id=p_indent))
    while_composing.append(adapter.execute("word.style.apply", block_id=p_style, style="Heading1"))
    while_composing.append(adapter.execute("word.page.break", after_block_id=p_cn))
    while_composing.append(shell.type_text("x"))
    check("B03_02_ime_composition_suppresses_save_undo_style_indent_commands_no_mutation",
          start.get("ok") and up1.get("ok") and up2.get("ok")
          and len(while_composing) == 7
          and all(r.get("suppressed") is True and r.get("reason") == "ime_composing"
                  for r in while_composing)
          and doc.snapshot_json() == snap_before_ime
          and doc.document_version == ver_before_ime
          and len(doc.undo_stack) == undo_before_ime
          and doc.paragraph_text(p_indent) == "A" * 46
          and doc.paragraph_text(p_style) == "样式段落"
          and pane.save_count == save_before_ime
          and shell.ime["buffer"] == "zhongwen"
          and shell.ime["active"] is True,
          {"suppressedReasons": [r.get("reason") for r in while_composing],
           "buffer": shell.ime["buffer"],
           "documentUnchanged": doc.snapshot_json() == snap_before_ime,
           "undoDepth": len(doc.undo_stack)})

    # commit inserts Chinese once with one undo step
    ver_before_commit = doc.version_counter
    undo_before_commit = len(doc.undo_stack)
    commit = shell.ime_commit("中文输入")
    cn_text = doc.paragraph_text(p_cn)
    cn_cursor = dict(doc.cursor)
    undo_after_commit = len(doc.undo_stack)
    ver_after_commit = doc.document_version
    counter_after_commit = doc.version_counter
    u = shell.dispatch_command("edit.undo")
    cn_after_undo = doc.paragraph_text(p_cn)
    r = shell.dispatch_command("edit.redo")
    cn_after_redo = doc.paragraph_text(p_cn)
    check("B03_03_ime_commit_inserts_chinese_once_one_undo_step_and_redo",
          commit.get("ok") and commit.get("committedText") == "中文输入"
          and commit.get("insertedLength") == 4 and cn_text == "中文输入"
          and cn_cursor == {"blockId": p_cn, "offset": 4}
          and undo_after_commit == undo_before_commit + 1
          and counter_after_commit == ver_before_commit + 1
          and ver_after_commit == "r%d" % counter_after_commit
          and u.get("ok") and cn_after_undo == ""
          and r.get("ok") and cn_after_redo == "中文输入"
          and doc.paragraph_text(p_cn) == "中文输入",
          {"committed": commit.get("committedText"), "paragraph": cn_text,
           "cursor": cn_cursor, "versions": [ver_before_commit, ver_after_commit],
           "undoDepth": undo_after_commit, "afterUndo": cn_after_undo,
           "afterRedo": cn_after_redo})

    # cancel composition discards buffer without edit
    before_cancel_snap = doc.snapshot_json()
    before_cancel_ver = doc.document_version
    before_cancel_undo = len(doc.undo_stack)
    cs = shell.ime_start()
    cu = shell.ime_update("abc")
    cc = shell.ime_cancel()
    check("B03_04_ime_cancel_discards_composition_without_document_edit",
          cs.get("ok") and cu.get("ok") and cc.get("ok")
          and cc.get("composing") is False
          and doc.snapshot_json() == before_cancel_snap
          and doc.document_version == before_cancel_ver
          and len(doc.undo_stack) == before_cancel_undo
          and doc.paragraph_text(p_cn) == "中文输入",
          {"composing": shell.ime["active"], "version": doc.document_version,
           "paragraph": doc.paragraph_text(p_cn)})

    # paragraph indent limited shim via MOD-F public insert_text + layout effect
    before_indent_layout = doc.layout()
    before_indent_text = doc.paragraph_text(p_indent)
    ind = adapter.execute("word.paragraph.indent", block_id=p_indent, chars=2)
    after_indent_text = doc.paragraph_text(p_indent)
    after_indent_layout = doc.layout()
    version_after_indent = doc.document_version
    u_ind = doc.undo()
    undo_indent_text = doc.paragraph_text(p_indent)
    undo_indent_layout = doc.layout()
    r_ind = doc.redo()
    check("B03_05_paragraph_indent_limited_shim_uses_mod_f_public_text_and_changes_pagination",
          ind.get("ok") and ind.get("status") == "limited_degradation"
          and ind.get("insertedText") == "\u3000\u3000"
          and "DocumentSession.insert_text" in ind.get("usesPublicApi", "")
          and after_indent_text == "\u3000\u3000" + before_indent_text
          and after_indent_text.startswith("\u3000\u3000")
          and before_indent_layout["blockSpans"][p_indent]["lines"] == 1
          and after_indent_layout["blockSpans"][p_indent]["lines"] == 2
          and ind.get("documentVersion") == version_after_indent
          and u_ind.get("ok") and undo_indent_text == before_indent_text
          and undo_indent_layout["blockSpans"][p_indent]["lines"] == 1
          and r_ind.get("ok") and doc.paragraph_text(p_indent) == "\u3000\u3000" + before_indent_text,
          {"insertedText": ind.get("insertedText"), "linesBefore": 1, "linesAfter": 2,
           "note": ind.get("note"), "usesPublicApi": ind.get("usesPublicApi"),
           "undoRestoredText": undo_indent_text == before_indent_text,
           "documentVersion": ind.get("documentVersion")})

    # styles via mod-f and pagination preview via mod-f
    apply_style = adapter.execute("word.style.apply", block_id=p_style, style="Heading1")
    resolve_h1 = adapter.execute("word.style.resolve", style="Heading1")
    define_custom = adapter.execute("word.style.define", name="WpsBody", based_on="Normal",
                                    font_size=12.5, italic=True)
    resolve_custom = adapter.execute("word.style.resolve", style="WpsBody")
    apply_custom = adapter.execute("word.style.apply", block_id=p_style, style="WpsBody")
    preview = adapter.execute("word.preview.pagination")
    direct_layout = doc.layout()
    check("B03_06_style_define_apply_resolve_and_pagination_preview_route_to_mod_f",
          apply_style.get("ok") and resolve_h1.get("ok")
          and resolve_h1["resolved"]["chain"] == ["Normal", "Heading1"]
          and resolve_h1["resolved"]["fontSize"] == 16
          and resolve_h1["resolved"]["bold"] is True
          and resolve_h1["resolved"]["keepWithNext"] is True
          and define_custom.get("ok") and resolve_custom.get("ok")
          and resolve_custom["resolved"]["fontSize"] == 12.5
          and resolve_custom["resolved"]["italic"] is True
          and apply_custom.get("ok")
          and doc.paragraph_text(p_style) == "样式段落"
          and preview.get("ok") and preview.get("pageCount") == direct_layout["pageCount"]
          and preview.get("pages") == direct_layout["pages"]
          and preview.get("blockSpans") == direct_layout["blockSpans"]
          and preview.get("pageCount") >= 2
          and preview.get("layoutEngine") == "MOD-F deterministic line estimate"
          and doc.resolve_style("WpsBody")["fontSize"] == 12.5,
          {"heading1": resolve_h1["resolved"],
           "customStyle": resolve_custom["resolved"],
           "pageCount": preview.get("pageCount"),
           "pageSummary": [{"page": p["page"], "items": len(p["items"])}
                           for p in preview.get("pages", [])]})

    # page break command and preview change/undo
    pages_before_break = doc.layout()["pageCount"]
    brk = adapter.execute("word.page.break", after_block_id=p_cn)
    pages_after_break = doc.layout()["pageCount"]
    preview_break = adapter.execute("word.preview.pagination")
    u_brk = doc.undo()
    pages_after_undo_break = doc.layout()["pageCount"]
    check("B03_07_page_break_changes_mod_f_pagination_preview_and_undo_restores",
          brk.get("ok") and pages_after_break > pages_before_break
          and preview_break.get("pageCount") == pages_after_break
          and u_brk.get("ok") and pages_after_undo_break == pages_before_break,
          {"pageCounts": [pages_before_break, pages_after_break, pages_after_undo_break],
           "breakResult": {k: brk.get(k) for k in ("ok", "documentVersion", "description")}})

    # font substitution checks do not mutate document
    before_font = (doc.snapshot_json(), doc.document_version, len(doc.undo_stack))
    f1 = adapter.execute("word.font.substitution", requested="宋体",
                         availableFonts=["Songti SC", "PingFang SC"])
    f2 = adapter.execute("word.font.substitution", requested="宋体",
                         availableFonts=["PingFang SC"])
    f3 = adapter.execute("word.font.substitution", requested="宋体", availableFonts=["宋体"])
    f4 = adapter.execute("word.font.substitution", requested="宋体", availableFonts=[])
    f5 = adapter.execute("word.font.substitution", requested="UnknownFont",
                         availableFonts=["PingFang SC"])
    f6 = adapter.font_substitution("黑体", None)
    after_font = (doc.snapshot_json(), doc.document_version, len(doc.undo_stack))
    check("B03_08_font_substitution_inspectable_limited_preview_without_document_mutation",
          f1.get("ok") and f1.get("resolved") == "Songti SC" and f1.get("substituted") is True
          and f1.get("fallbackChain") == ["Songti SC", "PingFang SC", "sans-serif"]
          and f1.get("availabilityCheck") == "caller_supplied_font_set"
          and f2.get("resolved") == "PingFang SC" and f2.get("substituted") is True
          and f3.get("resolved") == "宋体" and f3.get("substituted") is False
          and f4.get("resolved") == "sans-serif" and f4.get("substituted") is True
          and f5.get("resolved") == "PingFang SC" and f5.get("declaredKnown") is False
          and f6.get("ok") and f6.get("availabilityCheck") == "unverified_headless_no_os_font_inspection"
          and f1.get("mechanism") == "wps-config-font-fallback"
          and before_font == after_font
          and "fontFamily" not in doc.resolve_style("Normal"),
          {"cases": {k: {kk: v.get(kk) for kk in ("requested", "resolved", "substituted",
                                                  "availabilityCheck", "declaredKnown")}
                      for k, v in (("songti_full", f1), ("pingfang_only", f2),
                                   ("requested_available", f3), ("empty_available", f4),
                                   ("unknown", f5), ("no_check", f6))},
           "documentUnchanged": before_font == after_font,
           "modFStyleHasNoFontFamily": "fontFamily" not in doc.resolve_style("Normal")})

    # toolbar switching on word preserves document/cursor/undo/keymap/preferences
    state_before = (doc.snapshot_json(), doc.document_version, len(doc.undo_stack),
                    dict(doc.cursor), [(x.command, x.combo) for x in shell.keymap.bindings()],
                    adapter.shortcuts())
    sw1 = adapter.execute("word.toolbar.switch", profile="layout")
    sw2 = adapter.execute("word.toolbar.switch", profile="wps")
    sw3 = adapter.execute("word.toolbar.switch", profile="home")
    state_after = (doc.snapshot_json(), doc.document_version, len(doc.undo_stack),
                   dict(doc.cursor), [(x.command, x.combo) for x in shell.keymap.bindings()],
                   adapter.shortcuts())
    check("B03_09_word_toolbar_switch_preserves_document_cursor_undo_shortcuts_and_keymap",
          sw1.get("ok") and sw2.get("ok") and sw3.get("ok")
          and state_before == state_after
          and adapter.active_toolbar["word"] == "home"
          and adapter.resolve_shortcut("word", "Mod+B").get("commandId") == "word.style.bold"
          and len(adapter.shortcut_conflicts("word")) == 1,
          {"profiles": [sw1.get("profile"), sw2.get("profile"), sw3.get("profile")],
           "statePreserved": state_before == state_after,
           "activeToolbar": adapter.active_toolbar,
           "wordConflict": adapter.shortcut_conflicts("word")})

    EXTRAS["b03"] = {
        "ime": {"duringCompositionSuppressed": [r.get("reason") for r in while_composing],
                "bufferBeforeCommit": "zhongwen", "committed": commit.get("committedText"),
                "paragraphAfterCommit": cn_text, "cursorAfterCommit": cn_cursor,
                "afterUndo": cn_after_undo, "afterRedo": cn_after_redo,
                "cancelDiscarded": True},
        "indent": {"beforeText": before_indent_text, "insertedText": ind.get("insertedText"),
                   "afterText": after_indent_text, "beforeLines": 1, "afterLines": 2,
                   "usesPublicApi": ind.get("usesPublicApi"), "note": ind.get("note"),
                   "undoText": undo_indent_text,
                   "redoText": doc.paragraph_text(p_indent)},
        "styles": {"heading1": resolve_h1.get("resolved"),
                   "custom": resolve_custom.get("resolved"),
                   "appliedParagraphStyle": doc.resolve_style("WpsBody")},
        "pagination": {"pageCountBeforeBreak": pages_before_break,
                       "pageCountAfterBreak": pages_after_break,
                       "pageCountAfterUndo": pages_after_undo_break,
                       "pageSummary": [{"page": p["page"], "items": len(p["items"])}
                                       for p in preview.get("pages", [])],
                       "layoutEngine": preview.get("layoutEngine")},
        "fontSubstitution": {"cases": EXTRAS.get("font_cases") or {
            k: {kk: v.get(kk) for kk in ("requested", "resolved", "substituted",
                                         "fallbackChain", "availabilityCheck", "declaredKnown")}
            for k, v in (("songti_full", f1), ("pingfang_only", f2),
                         ("requested_available", f3), ("empty_available", f4),
                         ("unknown", f5), ("no_check", f6))}},
        "toolbarIsolation": {"statePreserved": state_before == state_after,
                             "activeToolbar": adapter.active_toolbar},
        "modFGap": {"paragraphIndent": "MOD-F has no native indent; WPS shim prepends two U+3000 via public insert_text (limited degradation)",
                    "fontFamily": "MOD-F style model has no font-family field; font substitution is WPS config preview-level inspection only",
                    "existingModulesUntouched": True},
    }
    return doc


# =========================================================================
# E: external WPS reopen unverified + boundary report
# =========================================================================
def run_external(schema):
    a = WpsConfigAdapter()
    rep = a.unverified_external_report()
    cmds = {}
    ok_all = True
    for comp in ("word", "sheet", "slides"):
        res = a.execute("%s.external.reopen" % comp, component=comp)
        cmds[comp] = {"ok": res.get("ok"),
                      "code": res.get("error", {}).get("code"),
                      "reason": res.get("error", {}).get("reason"),
                      "feature": res.get("error", {}).get("details", {}).get("feature"),
                      "verified": res.get("error", {}).get("details", {}).get("externalReport", {}).get("verified"),
                      "schemaValid": not vdef(schema, "ErrorResponse", res)}
        if not (res.get("ok") is False and res["error"]["code"] == "unsupported_capability"
                and res["error"]["reason"] == "external_wps_unverified"
                and res["error"]["details"].get("feature") == "external_wps_reopen"
                and res["error"]["details"].get("externalReport", {}).get("verified") is False
                and not vdef(schema, "ErrorResponse", res)):
            ok_all = False
    check("E01_external_wps_reopen_unverified_for_all_three_components_no_fake_acceptance",
          ok_all and rep["verified"] is False
          and set(rep["components"]) == {"word", "sheet", "slides"}
          and all(rep["components"][c]["verified"] is False for c in rep["components"])
          and "not launch or inspect" in rep["softwareStatement"]
          and "no WPS/GUI launch" in rep["policy"]
          and all(cmds[c]["verified"] is False for c in cmds),
          {"report": rep, "commands": cmds})

    adapter_src = (ROOT / "adapters/wps_config/adapter.py").read_text(encoding="utf-8")
    catalog_src = (ROOT / "adapters/wps_config/catalog.py").read_text(encoding="utf-8")
    forbidden = ["subprocess", "os.system", "osascript", "/Applications", "Library/Containers",
                 "kingsoft", "read_text", "write_text", "open("]
    hits = [t for t in forbidden if t in adapter_src or t in catalog_src]
    check("E02_wps_config_code_never_launches_gui_or_reads_wps_user_config_data",
          not hits
          and "headless" in adapter_src
          and "no WPS/GUI launch" in adapter_src
          and "WPS Office" in catalog_src,
          {"forbiddenHits": hits,
           "policy": rep["policy"]})

    EXTRAS["external"] = {
        "report": rep,
        "commandErrors": cmds,
        "noGuiOrConfigAccessHits": hits,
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
    run_config(schema)
    run_b01(schema, workdir)
    run_b02(schema)
    run_b03(schema)
    run_external(schema)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MOD-B", "contractVersion": "1.0.0",
        "configSchema": SCHEMA_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "WPS three-component config/capability difference adapter; B01 multi-component tabs/focus/save/undo isolation; "
                 "B02 sheet habits via MOD-A public operations; B03 word Chinese IME/indent/style/pagination/font substitution; "
                 "external WPS reopen explicitly unverified; static boundary checks",
        "results": RESULTS,
    }
    (out_dir / "02-wps-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "03-b01-multi-component-tabs.json").write_text(
        json.dumps({"task": "MOD-B", "scenario": "B01 word/sheet/slides tabs, cursor/focus preservation, drag split, save/undo isolation",
                    "result": EXTRAS["b01"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "04-b02-sheet-habits.json").write_text(
        json.dumps({"task": "MOD-B", "scenario": "B02 range select/copy/paste/quickSum/toolbar switch via MOD-A public operations",
                    "result": EXTRAS["b02"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "05-b03-word-editing-ime.json").write_text(
        json.dumps({"task": "MOD-B", "scenario": "B03 Chinese IME guard, paragraph indent shim, style/pagination preview, font substitution",
                    "result": EXTRAS["b03"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "06-config-capability-diff.json").write_text(
        json.dumps({"task": "MOD-B", "scenario": "WPS config/catalog/capability differences/toolbar/shortcuts/font table",
                    "result": {"validation": VALIDATION, "components": COMPONENTS,
                               "capabilities": CAPABILITIES, "commands": COMMANDS,
                               "toolbarProfiles": TOOLBAR_PROFILES,
                               "fontFallbacks": FONT_FALLBACKS,
                               "capabilityDiff": WpsConfigAdapter().capability_diff()}},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "07-external-wps-reopen-unverified.json").write_text(
        json.dumps({"task": "MOD-B", "scenario": "WPS Office 12.1.25205 real reopen unverified headless (no launch/config access)",
                    "result": EXTRAS["external"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY MOD-B pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
