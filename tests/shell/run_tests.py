#!/usr/bin/env python3
"""SHELL-01 headless tests: T01 50-round focus/save/undo, T06 keyboard+IME subset, section 33 layout.

Stdlib only; no GUI, no network, no third-party packages. Operates on copies of the two
same-name fixture files in a fresh --workdir. Run from repository root:
  python3 tests/shell/run_tests.py --workdir <fresh dir> [--out-dir <fresh dir>]
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import platform
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from shell import (  # noqa: E402
    CONTRACT_VERSION, Keymap, KeymapError, WorkbenchShell, default_keymap, normalize_combo,
)
from hosts.headless import HeadlessHost, MockDocumentEditor  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text[:700]})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:280]) if detail else ""))
    return bool(ok)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_schema():
    path = ROOT / "contracts" / "schemas" / "pact-v1.schema.json"
    return json.loads(path.read_text(encoding="utf-8"))


def validate_error_response(payload, schema):
    return validate_schema(payload, {"$ref": "#/$defs/ErrorResponse"}, schema)


def copy_pair(base: Path, src_dir: Path):
    """Copy the two same-name fixtures into fresh dirs under base; return paths."""
    base.mkdir(parents=True, exist_ok=True)
    a = base / "dirA" / "记录.md"
    b = base / "dirB" / "记录.md"
    a.parent.mkdir(parents=True, exist_ok=True)
    b.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_dir / "dirA" / "记录.md", a)
    shutil.copy2(src_dir / "dirB" / "记录.md", b)
    return a, b


def setup_four_panes(work_base: Path, src_dir: Path):
    pa, pb = copy_pair(work_base, src_dir)
    shell = WorkbenchShell()
    ed_a = MockDocumentEditor("sess-A", "asset:A", pa)
    ed_b = MockDocumentEditor("sess-B", "asset:B", pb)
    shell.register_session("sess-A", ed_a)
    shell.register_session("sess-B", ed_b)
    panes = []
    layout = [("pA1", "sess-A"), ("pB1", "sess-B"), ("pA2", "sess-A"), ("pB2", "sess-B")]
    for pid, sid in layout:
        res = shell.open_pane(sid, pane_id=pid, title=pid)
        assert res["ok"], res
        panes.append(pid)
    host = HeadlessHost(shell)
    return shell, host, ed_a, ed_b, pa, pb, panes


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary_tests(fixtures_dir: Path, schema):
    check("B01_contract_version_frozen", CONTRACT_VERSION == "1.0.0",
          CONTRACT_VERSION)

    # fixture identity: same filename in different dirs, distinct synthetic content
    fa = fixtures_dir / "dirA" / "记录.md"
    fb = fixtures_dir / "dirB" / "记录.md"
    ha_pre, hb_pre = sha256_file(fa), sha256_file(fb)
    check("B02_fixtures_same_name_distinct",
          fa.name == fb.name == "记录.md" and ha_pre != hb_pre
          and fa.parent != fb.parent
          and "甲" in fa.read_text(encoding="utf-8") and "乙" in fb.read_text(encoding="utf-8"),
          {"name": fa.name, "shaA": ha_pre[:12], "shaB": hb_pre[:12]})
    RESULTS.append({"_fixture_hashes_pre": [ha_pre, hb_pre]})

    # shell/ imports: pure shell modules only (no OS/UI/engine/network/filesystem)
    allowed_shell = {"__future__", "typing", "dataclasses", "math"}
    forbidden_any = {
        "os", "pathlib", "subprocess", "tkinter", "PyQt5", "PyQt6", "PySide6", "AppKit",
        "WebKit", "objc", "openpyxl", "docx", "pptx", "univer", "socket", "urllib", "http",
        "requests", "ctypes", "shutil", "tempfile",
    }
    bad_imports = []
    for fp in sorted((ROOT / "shell").glob("*.py")):
        tree = ast.parse(fp.read_text(encoding="utf-8"), filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in forbidden_any or top not in allowed_shell:
                        bad_imports.append((fp.name, alias.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0:
                    top = (node.module or "").split(".")[0]
                    if top in forbidden_any or top not in allowed_shell:
                        bad_imports.append((fp.name, node.module))
    check("B03_shell_no_os_ui_engine_imports", not bad_imports, bad_imports)

    # hosts/headless imports: no GUI/network/engine modules
    allowed_host_top = {"__future__", "typing", "pathlib", "hashlib", "os", "tempfile", "shell"}
    forbidden_host = forbidden_any - {"os", "pathlib", "tempfile"}
    bad_host_imports = []
    for fp in sorted((ROOT / "hosts" / "headless").glob("*.py")):
        tree = ast.parse(fp.read_text(encoding="utf-8"), filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top in forbidden_host or top not in allowed_host_top:
                        bad_host_imports.append((fp.name, alias.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0:
                    top = (node.module or "").split(".")[0]
                    if top in forbidden_host or top not in allowed_host_top:
                        bad_host_imports.append((fp.name, node.module))
    check("B04_hosts_headless_no_gui_network_engine", not bad_host_imports, bad_host_imports)

    # static scan for GUI launch tokens across shell/ and hosts/headless/
    tokens = ["tkinter", "PyQt", "PySide", "AppKit", "NSApplication", "NSWindow", "WKWebView",
              "osascript", "subprocess", "webbrowser", "QApplication"]
    hits = []
    for base in [ROOT / "shell", ROOT / "hosts" / "headless"]:
        for fp in sorted(base.glob("*.py")):
            text = fp.read_text(encoding="utf-8")
            for tok in tokens:
                if tok in text:
                    hits.append((str(fp.relative_to(ROOT)), tok))
    check("B05_no_gui_launch_tokens", not hits, hits)

    # shell error envelope is valid against frozen PACT-01 ErrorResponse schema
    shell = WorkbenchShell()
    err = shell.dispatch_command("file.save")
    errs = validate_error_response(err, schema)
    check("B06_error_envelope_pact_compatible",
          not errs and err.get("ok") is False
          and err["error"]["code"] == "invalid_command"
          and err["error"]["reason"] == "no_focus"
          and err["error"]["details"]["reason"] == "no_focus",
          {"code": err["error"]["code"], "reason": err["error"]["reason"], "schemaErrors": errs})

    # keymap default has no conflicts and rejects duplicates
    km = default_keymap()
    conflicts = km.validate()
    duplicate_rejected = False
    try:
        km.register("file.save", "s", ("Mod",))
    except KeymapError as exc:
        duplicate_rejected = exc.existing == "file.save"
    check("B07_keymap_no_conflicts_and_reject_duplicate",
          conflicts == [] and len(km.bindings()) == 16 and duplicate_rejected,
          {"bindings": len(km.bindings()), "conflicts": conflicts,
           "duplicateRejected": duplicate_rejected})
    # normalization deterministic
    check("B08_keymap_normalization",
          normalize_combo("S", ["Mod"]) == "Mod+s"
          and normalize_combo("Esc", []) == "escape"
          and normalize_combo("Z", ["Shift", "Mod"]) == "Mod+Shift+z")
    return ha_pre, hb_pre


# =========================================================================
# T01: two same-name files, four panes, 50 rounds of focus/input/save/undo
# =========================================================================
def run_t01(work_dir: Path, fixtures_dir: Path):
    shell, host, ed_a, ed_b, pa, pb, panes = setup_four_panes(work_dir / "t01", fixtures_dir)
    base = {"sess-A": ed_a.content(), "sess-B": ed_b.content()}
    expected = dict(base)
    expected = {"sess-A": base["sess-A"], "sess-B": base["sess-B"]}
    saved_expected = {"sess-A": base["sess-A"], "sess-B": base["sess-B"]}
    paths = {"sess-A": pa, "sess-B": pb}
    disk = {"sess-A": sha256_file(pa), "sess-B": sha256_file(pb)}
    pane_sess = {p: ("sess-A" if "A" in p else "sess-B") for p in panes}
    sessions = {"sess-A": ed_a, "sess-B": ed_b}
    slots = {p: i + 1 for i, p in enumerate(panes)}

    rounds = []
    sheets = []
    lost_chars = cross_writes = wrong_undos = 0
    edits = saves = undos = redos = 0
    round_ok_all = True

    for r in range(50):
        slot = r % 4
        pane = panes[slot]
        sess = pane_sess[pane]
        other = "sess-B" if sess == "sess-A" else "sess-A"
        # rotate focus using keyboard slot shortcut only
        fres = host.press_key(str(slot + 1), ["Alt"])
        focus_ok = fres.get("ok") and shell.focus_state()["focusedPaneId"] == pane \
            and shell.focus_state()["focusVisible"] is True
        before = expected[sess]
        token = f"[{r:02d}{'A' if sess == 'sess-A' else 'B'}{'中' if r % 7 == 0 else ''}]"
        tres = host.type_text(token)
        expected[sess] += token
        edits += 1
        round_ok = bool(fres.get("ok") and tres.get("ok") and focus_ok)
        # zero lost chars / zero cross-write
        if sessions[sess].content() != expected[sess]:
            lost_chars += 1
            round_ok = False
        if sessions[other].content() != expected[other]:
            cross_writes += 1
            round_ok = False
        # both views of active session show the same authoritative content
        active_panes = [p for p, s in pane_sess.items() if s == sess]
        for vp in active_panes:
            if shell.view_info(vp)["content"] != expected[sess]:
                cross_writes += 1
                round_ok = False
        if shell.focus_state()["focusedPaneId"] != pane or not shell.focus_state()["focusVisible"]:
            round_ok = False
        if sha256_file(pa) != disk["sess-A"] or sha256_file(pb) != disk["sess-B"]:
            cross_writes += 1
            round_ok = False

        did_save = did_undo = did_redo = False
        if r % 5 == 0:
            sres = host.press_key("s", ["Mod"])
            did_save = True
            saves += 1
            ok_save = bool(sres.get("ok")) and sres.get("sessionId") == sess \
                and sha256_file(paths[sess]) == sha256_text(expected[sess]) \
                and sha256_file(paths[other]) == disk[other] \
                and sessions[other].content() == expected[other]
            if not ok_save:
                round_ok = False
            disk[sess] = sha256_file(paths[sess])
            saved_expected[sess] = expected[sess]
        if r % 3 == 2:
            ures = host.press_key("z", ["Mod"])
            did_undo = True
            undos += 1
            expected[sess] = before
            correct_undo = bool(ures.get("ok")) \
                and sessions[sess].content() == expected[sess] \
                and sessions[other].content() == expected[other] \
                and sha256_file(paths[sess]) == disk[sess] \
                and sha256_file(paths[other]) == disk[other]
            if not correct_undo:
                wrong_undos += 1
                round_ok = False
            if r % 6 == 5:
                rres = host.press_key("z", ["Mod", "Shift"])
                did_redo = True
                redos += 1
                expected[sess] += token
                ok_redo = bool(rres.get("ok")) \
                    and sessions[sess].content() == expected[sess] \
                    and sessions[other].content() == expected[other]
                if not ok_redo:
                    wrong_undos += 1
                    round_ok = False
        if not round_ok:
            round_ok_all = False
        rounds.append({
            "round": r + 1, "slot": slot + 1, "pane": pane, "session": sess,
            "token": token, "saved": did_save, "undone": did_undo, "redone": did_redo,
            "ok": round_ok, "lenA": len(expected["sess-A"]), "lenB": len(expected["sess-B"]),
            "focusVisible": shell.focus_state()["focusVisible"],
        })
        sheets.append({"round": r + 1, "draftA": expected["sess-A"], "draftB": expected["sess-B"],
                       "diskA": disk["sess-A"], "diskB": disk["sess-B"]})

    check("T01_rounds_50_ok", round_ok_all and len(rounds) == 50,
          {"rounds": len(rounds), "edits": edits, "saves": saves, "undos": undos, "redos": redos})
    check("T01_zero_cross_write", cross_writes == 0, cross_writes)
    check("T01_zero_lost_chars", lost_chars == 0, lost_chars)
    check("T01_zero_wrong_undo", wrong_undos == 0, wrong_undos)
    check("T01_counts",
          edits == 50 and saves == 10 and undos == 16 and redos == 8
          and ed_a.save_count == 5 and ed_b.save_count == 5,
          {"edits": edits, "saves": saves, "undos": undos, "redos": redos,
           "saveA": ed_a.save_count, "saveB": ed_b.save_count})
    check("T01_final_drafts_and_disk",
          ed_a.content() == expected["sess-A"] and ed_b.content() == expected["sess-B"]
          and sha256_file(pa) == sha256_text(saved_expected["sess-A"]) == disk["sess-A"]
          and sha256_file(pb) == sha256_text(saved_expected["sess-B"]) == disk["sess-B"]
          and len({ed_a.display_name, ed_b.display_name}) == 1
          and pa.parent != pb.parent,
          {"sameDisplayName": ed_a.display_name, "draftLenA": len(expected["sess-A"]),
           "draftLenB": len(expected["sess-B"])})

    # close one pane: remaining panes unaffected, session data persists, reopen reads current draft
    close_log = []
    before_close = {"A": ed_a.content(), "B": ed_b.content()}
    # focus pA2 (slot 3 in order [pA1,pB1,pA2,pB2]) and close it
    host.press_key("3", ["Alt"])
    cres = host.press_key("w", ["Mod"])
    close_log.append({"op": "close_pA2", "ok": cres.get("ok"), "order": shell.pane_order(),
                      "focus": shell.focus_state()})
    check("T01_close_pane_keeps_others",
          cres.get("ok") and cres.get("closedPaneId") == "pA2"
          and shell.pane_order() == ["pA1", "pB1", "pB2"]
          and ed_a.subscriber_count() == 1 and ed_b.subscriber_count() == 2
          and ed_a.content() == before_close["A"] and ed_b.content() == before_close["B"]
          and shell.focus_state()["focusedPaneId"] == "pB2"
          and shell.focus_state()["focusVisible"] is True,
          {"order": shell.pane_order(), "focus": shell.focus_state()["focusedPaneId"],
           "subA": ed_a.subscriber_count(), "subB": ed_b.subscriber_count()})

    # continue editing/saving in remaining A view while B untouched
    host.press_key("1", ["Alt"])  # pA1
    disk_b_before = sha256_file(pb)
    post = before_close["A"]
    host.type_text("关窗后甲续写")
    post += "关窗后甲续写"
    ok_after_close = ed_a.content() == post and ed_b.content() == before_close["B"]
    sres = host.press_key("s", ["Mod"])
    ok_after_close = ok_after_close and bool(sres.get("ok")) \
        and sha256_file(pa) == sha256_text(post) and sha256_file(pb) == disk_b_before
    host.press_key("z", ["Mod"])
    post_undo = before_close["A"]
    ok_after_close = ok_after_close and ed_a.content() == post_undo
    host.press_key("z", ["Mod", "Shift"])
    host.press_key("s", ["Mod"])
    check("T01_close_one_pane_edit_isolated", ok_after_close,
          {"order": shell.pane_order(), "shaBUnchanged": sha256_file(pb) == disk_b_before})

    # close the last view of session A -> session persists (subscribers 0), reopen via Mod+T
    host.press_key("1", ["Alt"])  # pA1 now slot1 (order [pA1,pB1,pB2])
    c2 = host.press_key("w", ["Mod"])
    persisted = ed_a.content()
    check("T01_close_last_view_keeps_session",
          c2.get("ok") and shell.pane_order() == ["pB1", "pB2"]
          and ed_a.subscriber_count() == 0 and ed_b.subscriber_count() == 2
          and "sess-A" in shell.sessions and ed_a.content() == persisted,
          {"order": shell.pane_order(), "subA": ed_a.subscriber_count()})
    reopen = host.press_key("t", ["Mod"])
    new_pid = reopen.get("paneId")
    check("T01_reopen_reads_current_session",
          reopen.get("ok") and reopen.get("reopenedSessionId") == "sess-A"
          and shell.pane_order() == ["pB1", "pB2", new_pid]
          and ed_a.subscriber_count() == 1
          and shell.view_info(new_pid)["content"] == persisted
          and shell.focus_state()["focusedPaneId"] == new_pid
          and shell.focus_state()["focusVisible"] is True,
          {"order": shell.pane_order(), "paneId": new_pid,
           "focus": shell.focus_state()["focusedPaneId"]})

    summary = {
        "rounds": rounds, "counters": {"edits": edits, "saves": saves, "undos": undos,
                                        "redos": redos},
        "violations": {"crossWrite": cross_writes, "lostChars": lost_chars,
                       "wrongUndo": wrong_undos},
        "final": {"draftA": ed_a.content(), "draftB": ed_b.content(),
                  "diskShaA": sha256_file(pa), "diskShaB": sha256_file(pb),
                  "savedExpectedA": saved_expected["sess-A"],
                  "savedExpectedB": saved_expected["sess-B"]},
        "closeReopenLog": close_log,
        "hostLogCount": len(host.log),
        "eventsTail": shell.events[-20:],
    }
    return summary


# =========================================================================
# T06: keyboard-only + Chinese IME subset, focus visible, no shortcut conflicts
# =========================================================================
def run_t06(work_dir: Path, fixtures_dir: Path):
    pa, pb = copy_pair(work_dir / "t06", fixtures_dir)
    shell = WorkbenchShell()
    ed_a = MockDocumentEditor("sess-A", "asset:A", pa)
    ed_b = MockDocumentEditor("sess-B", "asset:B", pb)
    shell.register_session("sess-A", ed_a)
    shell.register_session("sess-B", ed_b)
    shell.open_pane("sess-A", pane_id="pA", title="甲 记录.md")
    shell.open_pane("sess-B", pane_id="pB", title="乙 记录.md")
    host = HeadlessHost(shell)
    base_a, base_b = ed_a.content(), ed_b.content()
    focus_trace = []
    keyboard_ops = []

    def rec(res, label):
        st = shell.focus_state()
        focus_trace.append({"op": label, "focus": st})
        keyboard_ops.append({"op": label, "ok": res.get("ok"),
                             "suppressed": res.get("suppressed"),
                             "reason": res.get("reason"),
                             "focus": st})
        return res

    # 1) keyboard focus nav: slots + cycle; focus visible every time
    rec(host.press_key("2", ["Alt"]), "Alt+2 focus pB")
    rec(host.press_key("1", ["Alt"]), "Alt+1 focus pA")
    rec(host.press_key("tab", ["Ctrl"]), "Ctrl+Tab focus pB")
    rec(host.press_key("tab", ["Ctrl", "Shift"]), "Ctrl+Shift+Tab focus pA")
    ok_focus = all(x["focus"]["focusVisible"] is True for x in focus_trace) \
        and shell.focus_state()["focusedPaneId"] == "pA" \
        and focus_trace[0]["focus"]["focusedPaneId"] == "pB" \
        and focus_trace[2]["focus"]["focusedPaneId"] == "pB"
    check("T06_keyboard_focus_visible", ok_focus,
          [x["focus"]["focusedPaneId"] for x in focus_trace])

    # 2) Chinese IME composition: updates do not edit; shortcuts suppressed during composition
    hash_a0, hash_b0 = sha256_file(pa), sha256_file(pb)
    rec(host.ime_start(), "ime_start")
    rec(host.ime_update("zhong"), "ime_update zhong")
    mid = host.ime_update("wen")
    rec(mid, "ime_update wen")
    content_during = ed_a.content()
    suppressed_ops = []
    for label, key, mods in [("save", "s", ["Mod"]), ("nextPane", "tab", ["Ctrl"]),
                             ("closePane", "w", ["Mod"]), ("slot2", "2", ["Alt"]),
                             ("undo", "z", ["Mod"])]:
        r = host.press_key(key, mods)
        rec(r, "compose+" + label)
        suppressed_ops.append(r.get("suppressed") is True and r.get("reason") == "ime_composing")
    check("T06_ime_composition_suppresses_shortcuts",
          all(suppressed_ops) and mid.get("buffer") == "zhongwen"
          and ed_a.content() == base_a == content_during
          and shell.pane_order() == ["pA", "pB"]
          and shell.focus_state()["focusedPaneId"] == "pA"
          and sha256_file(pa) == hash_a0 and sha256_file(pb) == hash_b0
          and ed_a.subscriber_count() == 1 and shell.ime["active"] is True,
          {"suppressed": suppressed_ops, "buffer": mid.get("buffer"),
           "contentUnchanged": ed_a.content() == base_a})
    # commit Chinese text once
    commit = rec(host.ime_commit("中文"), "ime_commit 中文")
    check("T06_ime_commit_inserts_once",
          commit.get("ok") and commit.get("composing") is False
          and commit.get("committedText") == "中文"
          and ed_a.content() == base_a + "中文"
          and ed_b.content() == base_b
          and ed_a.revision == 1 and len(ed_a.undo_stack) == 1
          and shell.focus_state()["focusedPaneId"] == "pA"
          and shell.focus_state()["focusVisible"] is True
          and sha256_file(pa) == hash_a0,
          {"content": ed_a.content(), "revision": ed_a.revision})
    # cancel composition leaves no trace
    rec(host.ime_start(), "ime_start cancel")
    rec(host.ime_update("cuo"), "ime_update cuo")
    cancel = rec(host.ime_cancel(), "ime_cancel")
    check("T06_ime_cancel_no_edit",
          cancel.get("ok") and ed_a.content() == base_a + "中文"
          and shell.ime["active"] is False
          and shell.focus_state()["focusVisible"] is True)

    # 3) keyboard save only current session, undo/redo via shortcuts
    sres = rec(host.press_key("s", ["Mod"]), "Mod+S after IME commit")
    check("T06_keyboard_save_current_only",
          sres.get("ok") and sres.get("sessionId") == "sess-A"
          and pa.read_text(encoding="utf-8") == base_a + "中文"
          and sha256_file(pa) == sha256_text(base_a + "中文")
          and sha256_file(pb) == hash_b0 and ed_b.saved_revision == 0,
          {"fileA": "baseline+中文", "fileBUnchanged": sha256_file(pb) == hash_b0})
    ures = rec(host.press_key("z", ["Mod"]), "Mod+Z")
    check("T06_keyboard_undo_redo",
          ures.get("ok") and ed_a.content() == base_a
          and pa.read_text(encoding="utf-8") == base_a + "中文"  # draft vs disk separate
          and shell.focus_state()["focusedPaneId"] == "pA"
          and shell.focus_state()["focusVisible"] is True,
          {"draft": ed_a.content() == base_a, "diskStillSaved": True})
    rres = rec(host.press_key("z", ["Mod", "Shift"]), "Mod+Shift+Z")
    check("T06_keyboard_redo",
          rres.get("ok") and ed_a.content() == base_a + "中文"
          and shell.focus_state()["focusVisible"] is True)
    # undo on session B only affects B
    rec(host.press_key("2", ["Alt"]), "Alt+2 focus pB")
    rec(host.type_text("乙改"), "type 乙改")
    u_b = rec(host.press_key("z", ["Mod"]), "Mod+Z on B")
    check("T06_undo_targets_focused_session_only",
          u_b.get("ok") and ed_b.content() == base_b and ed_a.content() == base_a + "中文"
          and shell.focus_state()["focusedPaneId"] == "pB")
    s_b = rec(host.press_key("s", ["Mod"]), "Mod+S on B")
    check("T06_save_B_only",
          s_b.get("ok") and sha256_file(pb) == sha256_b(base_b)
          and pa.read_text(encoding="utf-8") == base_a + "中文")

    # 4) Esc exits innermost layer first, dialog focus returns to owner pane
    rec(host.press_key("1", ["Alt"]), "Alt+1 focus pA")
    hash_a1, hash_b1 = sha256_file(pa), sha256_file(pb)
    panel = rec(host.press_key("b", ["Mod"]), "Mod+B panel")
    dialog = rec(host.press_key("d", ["Mod", "Shift"]), "Mod+Shift+D dialog")
    states = []
    states.append(shell.focus_state())
    blocked = host.press_key("s", ["Mod"])
    rec(blocked, "Mod+S during dialog")
    esc1 = rec(host.press_key("escape", []), "Esc close dialog")
    states.append(shell.focus_state())
    esc2 = rec(host.press_key("escape", []), "Esc close panel")
    states.append(shell.focus_state())
    esc3 = rec(host.press_key("escape", []), "Esc nothing")
    states.append(shell.focus_state())
    check("T06_esc_layer_order_and_focus_return",
          panel.get("ok") and panel.get("panelOpen") is True
          and dialog.get("ok") and dialog.get("dialogOpen") is True
          and states[0]["focusTarget"] == "dialog" and states[0]["focusVisible"] is True
          and states[0]["layers"] == ["panel", "dialog"]
          and blocked.get("suppressed") is True and blocked.get("reason") == "dialog_modal"
          and sha256_file(pa) == hash_a1 and sha256_file(pb) == hash_b1
          and esc1.get("ok") and esc1.get("layer") == "dialog"
          and states[1]["focusTarget"] == "pane:pA" and states[1]["focusVisible"] is True
          and states[1]["layers"] == ["panel"]
          and esc2.get("ok") and esc2.get("layer") == "panel"
          and states[2]["focusVisible"] is True and states[2]["layers"] == []
          and esc3.get("ok") and esc3.get("layer") == "none",
          [s["layers"] for s in states])
    # Esc cancels title drag (keyboard cancel, layer order)
    shell.begin_title_drag("pB")
    esc_drag = rec(host.press_key("escape", []), "Esc cancel drag")
    check("T06_esc_cancels_drag",
          esc_drag.get("ok") and esc_drag.get("layer") == "drag"
          and shell.pane_order() == ["pA", "pB"]
          and shell.focus_state()["focusVisible"] is True)

    # 5) keyboard pane reorder + close/reopen with session persistence
    rec(host.press_key("1", ["Alt"]), "Alt+1 focus pA")
    mv_r = rec(host.press_key("right", ["Alt"]), "Alt+Right move pA right")
    order1 = shell.pane_order()
    mv_l = rec(host.press_key("left", ["Alt"]), "Alt+Left move pA left")
    order2 = shell.pane_order()
    check("T06_keyboard_reorder",
          mv_r.get("ok") and order1 == ["pB", "pA"]
          and mv_l.get("ok") and order2 == ["pA", "pB"]
          and shell.focus_state()["focusedPaneId"] == "pA"
          and shell.focus_state()["focusVisible"] is True,
          {"afterRight": order1, "afterLeft": order2})
    cres = rec(host.press_key("w", ["Mod"]), "Mod+W close pA")
    check("T06_keyboard_close_pane_keeps_session",
          cres.get("ok") and shell.pane_order() == ["pB"]
          and shell.focus_state()["focusedPaneId"] == "pB"
          and shell.focus_state()["focusVisible"] is True
          and ed_a.content() == base_a + "中文" and ed_a.subscriber_count() == 0
          and ed_b.subscriber_count() == 1)
    ores = rec(host.press_key("t", ["Mod"]), "Mod+T reopen pA session")
    new_pid = ores.get("paneId")
    check("T06_keyboard_reopen_pane",
          ores.get("ok") and ores.get("reopenedSessionId") == "sess-A"
          and shell.pane_order() == ["pB", new_pid]
          and shell.focus_state()["focusedPaneId"] == new_pid
          and shell.focus_state()["focusVisible"] is True
          and shell.view_info(new_pid)["content"] == base_a + "中文"
          and ed_a.subscriber_count() == 1)

    # 6) every shortcut unique / conflict rejection leaves existing mapping intact
    conflict_raised = False
    try:
        shell.keymap.register("edit.undo", "s", ("Mod",))
    except KeymapError as exc:
        conflict_raised = exc.existing == "file.save"
    dup_test = shell.keymap.resolve("s", ["Mod"])
    check("T06_shortcut_conflict_detection",
          conflict_raised and shell.keymap.validate() == []
          and dup_test is not None and dup_test.command == "file.save",
          {"existing": getattr(dup_test, "command", None)})
    # all default bindings resolve and are unique
    combos = [normalize_combo(b.key, b.modifiers) for b in shell.keymap.bindings()]
    check("T06_no_shortcut_conflicts_all_defaults",
          len(combos) == len(set(combos)) == 16
          and all(shell.keymap.resolve(b.key, b.modifiers).command == b.command
                  for b in shell.keymap.bindings()))

    # focus visible invariant across every T06 logged operation
    invisible = [x for x in host.log if not x["focus"]["focusVisible"]]
    check("T06_focus_visible_all_keyboard_ops",
          len(invisible) == 0 and len(host.log) >= 30,
          {"loggedOps": len(host.log), "invisibleCount": len(invisible)})

    summary = {
        "focusTrace": focus_trace,
        "hostLog": host.log,
        "opsCount": len(host.log),
        "events": shell.events,
        "final": {"contentA": ed_a.content(), "contentB": ed_b.content(),
                  "diskShaA": sha256_file(pa), "diskShaB": sha256_file(pb)},
    }
    return summary


def sha256_b(text: str) -> str:
    return sha256_text(text)


# =========================================================================
# L01: section 33 layout: close reflow (补位), add right, drag reorder, all closed recover
# =========================================================================
def run_layout(work_dir: Path, fixtures_dir: Path):
    base = work_dir / "layout"
    base.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name in ["strip", "image", "table", "prism"]:
        d = base / name
        d.mkdir(parents=True, exist_ok=True)
        dst = d / "记录.md"
        shutil.copy2(fixtures_dir / "dirA" / "记录.md", dst)
        paths[name] = dst
    shell = WorkbenchShell()
    editors = {}
    for name in ["strip", "image", "table", "prism"]:
        ed = MockDocumentEditor(f"sess-{name}", f"asset:{name}", paths[name])
        editors[name] = ed
        shell.register_session(f"sess-{name}", ed)
    host = HeadlessHost(shell)
    ops = []

    def snap(op):
        ops.append({
            "op": op,
            "order": shell.pane_order(),
            "focus": shell.focus_state(),
            "rects": shell.layout.rects(1440, 900, "horizontal"),
            "subscribers": {k: e.subscriber_count() for k, e in editors.items()},
        })

    # 3 initial panes: strip, image, table (focus strip)
    for name, sid in [("strip", "sess-strip"), ("image", "sess-image"), ("table", "sess-table")]:
        r = shell.open_pane(sid, pane_id=f"p-{name}", title=name)
        assert r["ok"], r
    snap("initial")
    r0 = shell.layout.rects(1440, 900, "horizontal")
    check("L01_initial_three_panes",
          shell.pane_order() == ["p-strip", "p-image", "p-table"]
          and r0["p-strip"] == {"x": 0, "y": 0, "width": 480, "height": 900}
          and r0["p-image"] == {"x": 480, "y": 0, "width": 480, "height": 900}
          and r0["p-table"] == {"x": 960, "y": 0, "width": 480, "height": 900},
          r0)

    # close strip (focused) -> remaining shift left, table data untouched
    table_before = editors["table"].content(), editors["table"].revision
    close1 = host.press_key("w", ["Mod"])
    snap("close strip")
    r1 = shell.layout.rects(1440, 900, "horizontal")
    check("L01_close_pane_shifts_left",
          close1.get("ok") and shell.pane_order() == ["p-image", "p-table"]
          and editors["strip"].subscriber_count() == 0
          and editors["image"].subscriber_count() == 1
          and editors["table"].subscriber_count() == 1
          and r1["p-image"] == {"x": 0, "y": 0, "width": 720, "height": 900}
          and r1["p-table"] == {"x": 720, "y": 0, "width": 720, "height": 900}
          and (editors["table"].content(), editors["table"].revision) == table_before
          and shell.focus_state()["focusedPaneId"] == "p-image"
          and shell.focus_state()["focusVisible"] is True,
          {"order": shell.pane_order(), "rects": r1})

    # open prism -> default rightmost
    add = shell.open_pane("sess-prism", pane_id="p-prism", title="prism")
    snap("open prism")
    r2 = shell.layout.rects(1440, 900, "horizontal")
    check("L01_new_pane_defaults_right",
          add.get("ok") and shell.pane_order() == ["p-image", "p-table", "p-prism"]
          and r2["p-prism"]["x"] == 960 and r2["p-prism"]["width"] == 480
          and editors["prism"].subscriber_count() == 1)

    # drag prism title to index 1 -> [image, prism, table]
    drag1 = host.drag_pane_title("p-prism", 1)
    snap("drag prism to 1")
    r3 = shell.layout.rects(1440, 900, "horizontal")
    check("L01_drag_reorder_moves_pane",
          drag1.get("ok") and shell.pane_order() == ["p-image", "p-prism", "p-table"]
          and r3["p-image"]["x"] == 0 and r3["p-prism"]["x"] == 480
          and r3["p-table"]["x"] == 960
          and editors["table"].content() == table_before[0],
          {"order": shell.pane_order(), "rects": r3})

    # Esc cancels an in-progress drag without changing order
    shell.begin_title_drag("p-table")
    esc = host.press_key("escape", [])
    snap("esc cancel drag")
    check("L01_esc_cancels_drag_no_reorder",
          esc.get("ok") and esc.get("layer") == "drag"
          and shell.pane_order() == ["p-image", "p-prism", "p-table"]
          and shell.focus_state()["focusVisible"] is True)

    # drag table title to index 1 -> [image, table, prism]
    drag2 = host.drag_pane_title("p-table", 1)
    snap("drag table to 1")
    check("L01_drag_reorder_second",
          drag2.get("ok") and shell.pane_order() == ["p-image", "p-table", "p-prism"],
          shell.pane_order())

    # close all panes -> sessions persist (subscribers 0), table content retained
    for pid in ["p-image", "p-table", "p-prism"]:
        shell.close_pane(pid)
    snap("close all")
    table_snap = editors["table"].snapshot()
    check("L01_close_all_panes_keeps_sessions",
          shell.pane_order() == []
          and all(e.subscriber_count() == 0 for e in editors.values())
          and set(shell.sessions.keys()) == {"sess-strip", "sess-image", "sess-table", "sess-prism"}
          and editors["table"].content() == table_before[0]
          and table_snap["revision"] == table_before[1]
          and shell.focus_state()["focusedPaneId"] is None
          and shell.focus_state()["focusVisible"] is False,
          {"sessions": sorted(shell.sessions.keys()),
           "focus": shell.focus_state()})

    # reopen table pane -> reads current session revision/content; save still only this file
    reopen = shell.open_pane("sess-table", pane_id="p-table2", title="table", focus=True)
    snap("reopen table")
    rr = shell.layout.rects(1440, 900, "horizontal")
    hash_other = sha256_file(paths["prism"])
    host.type_text("重新打开后追加")
    sres = host.press_key("s", ["Mod"])
    check("L01_reopen_table_reads_current_and_saves",
          reopen.get("ok") and shell.pane_order() == ["p-table2"]
          and editors["table"].subscriber_count() == 1
          and shell.view_info("p-table2")["content"] == table_before[0] + "重新打开后追加"
          and rr["p-table2"] == {"x": 0, "y": 0, "width": 1440, "height": 900}
          and sres.get("ok") and sres.get("sessionId") == "sess-table"
          and sha256_file(paths["table"]) == sha256_text(table_before[0] + "重新打开后追加")
          and sha256_file(paths["prism"]) == hash_other,
          {"order": shell.pane_order(), "contentLen": len(editors["table"].content())})

    # 2x2 grid mode non-negative rects and compaction on close
    shell.open_pane("sess-image", pane_id="p-image2", title="image")
    shell.open_pane("sess-prism", pane_id="p-prism2", title="prism")
    shell.open_pane("sess-strip", pane_id="p-strip2", title="strip")
    g_before = shell.layout.rects(1440, 900, "grid", columns=2)
    snap("grid 4 panes")
    grid_full = {
        "p-table2": {"x": 0, "y": 0, "width": 720, "height": 450},
        "p-image2": {"x": 720, "y": 0, "width": 720, "height": 450},
        "p-prism2": {"x": 0, "y": 450, "width": 720, "height": 450},
        "p-strip2": {"x": 720, "y": 450, "width": 720, "height": 450},
    }
    check("L01_grid_4_rects_nonnegative_no_overlap",
          g_before == grid_full, g_before)
    shell.close_pane("p-table2")
    g_after = shell.layout.rects(1440, 900, "grid", columns=2)
    snap("grid close first compacts")
    expected_after = {
        "p-image2": {"x": 0, "y": 0, "width": 720, "height": 450},
        "p-prism2": {"x": 720, "y": 0, "width": 720, "height": 450},
        "p-strip2": {"x": 0, "y": 450, "width": 720, "height": 450},
    }
    check("L01_grid_close_compacts_slots",
          shell.pane_order() == ["p-image2", "p-prism2", "p-strip2"]
          and g_after == expected_after
          and all(v["x"] >= 0 and v["y"] >= 0 and v["width"] > 0 and v["height"] > 0
                  for v in g_after.values()),
          g_after)

    return {"ops": ops}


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
    fixtures_dir = HERE / "fixtures"
    schema = read_schema()

    ha_pre, hb_pre = run_boundary_tests(fixtures_dir, schema)
    t01 = run_t01(workdir, fixtures_dir)
    t06 = run_t06(workdir, fixtures_dir)
    layout = run_layout(workdir, fixtures_dir)

    ha_post, hb_post = sha256_file(fixtures_dir / "dirA" / "记录.md"), \
        sha256_file(fixtures_dir / "dirB" / "记录.md")
    check("B09_repo_fixtures_untouched", (ha_pre, hb_pre) == (ha_post, hb_post))

    passed = sum(1 for r in RESULTS if "ok" in r and r["ok"])
    failed = sum(1 for r in RESULTS if "ok" in r and not r["ok"])
    summary = {
        "task": "SHELL-01", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "results": [r for r in RESULTS if "ok" in r],
    }
    (out_dir / "02-shell-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "03-t01-50rounds.json").write_text(
        json.dumps({"task": "SHELL-01", "scenario": "T01 50 rounds four panes two same-name files",
                    "summary": t01}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "04-t06-keyboard-ime.json").write_text(
        json.dumps({"task": "SHELL-01", "scenario": "T06 focus/undo/IME keyboard subset",
                    "summary": t06}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "05-layout-reorder-close.json").write_text(
        json.dumps({"task": "SHELL-01", "scenario": "section 33 close fill/reorder/reopen",
                    "summary": layout}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY SHELL-01 pass=%d fail=%d contractVersion=%s" % (passed, failed, CONTRACT_VERSION))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
