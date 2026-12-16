#!/usr/bin/env python3
"""Reviewer-owned independent acceptance runner for ADR-01. Usage: adr01r_suite.py <step>"""
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from adr01r_lib import (HERE, ROOT, BUILD, APPS, TEMP_BASE, SANDBOX_PROFILE,
                        san, write, sha256_file, fresh_root, snapshot, read_events,
                        read_events_strict, read_journal, run_app, proc_exit,
                        wait_for_type, dumps, state_by_window, results_text, add,
                        residue_snapshot, session_lock_state)

DRIVE_FULL = HERE / "drive-full.json"


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def scenario():
    results = []
    lock_before = session_lock_state()
    for route in ("A", "B"):
        root = fresh_root("scenario-" + route)
        before = snapshot(root)
        log = TEMP_BASE / ("scenario-%s.jsonl" % route)
        proc, started = run_app(route, root, "s1",
                                [root / "甲" / "记录.md", root / "乙" / "记录.md"],
                                log, drive=DRIVE_FULL, quit_after_ms=30000)
        code, so, se = proc_exit(proc, timeout=40)
        after = snapshot(root)
        events = read_events(log)
        r = []
        add(r, route + ".exit0", code == 0, "exit=%d stderr=%s" % (code, se.strip()[:300]))
        focus = [e for e in events if e.get("type") == "window.focus_request"]
        add(r, route + ".focus_ok", len(focus) >= 3 and all(e["payload"].get("ok") for e in focus),
            "focus_requests=%s" % json.dumps([e.get("payload") for e in focus], ensure_ascii=False))
        keyev = [(e.get("window"), e.get("payload", {}).get("appActive"))
                 for e in events if e.get("type") == "window.key"]
        add(r, route + ".window_key", any(w == "w1" for w, _ in keyev) and any(w == "w2" for w, _ in keyev),
            "window.key=%s" % keyev)
        routed = [e for e in events if e.get("type") == "command.routed"]
        reject = [e for e in events if e.get("type") == "command.rejected"]
        add(r, route + ".route_only_keywindow",
            len(routed) >= 3 and all(e.get("window") == e.get("payload", {}).get("keyWindow") for e in routed)
            and any(e.get("window") == "w2" and e["payload"].get("name") == "save" for e in routed)
            and sum(1 for e in routed if e.get("window") == "w1") >= 2 and not reject,
            "routed=%s rejected=%s" % (
                [(e.get("window"), e.get("payload")) for e in routed],
                [e.get("payload") for e in reject]))
        sel = [e.get("payload", {}).get("kind") for e in events if e.get("type") == "selection.changed"]
        add(r, route + ".selection", "cell" in sel and "note" in sel, "kinds=%s" % sel)
        marked_idx = [i for i, e in enumerate(events) if e.get("type") == "ime.marked"]
        commit_idx = [i for i, e in enumerate(events) if e.get("type") == "ime.committed"]
        between = events[marked_idx[0]:commit_idx[0]] if marked_idx and commit_idx else []
        silent = bool(marked_idx) and bool(commit_idx) and not any(
            e.get("type") in ("edit.applied", "commit.done", "command.routed") for e in between)
        add(r, route + ".ime_composition_silent", silent,
            "marked=%d committed=%d between=%s" % (len(marked_idx), len(commit_idx),
                                                   [e.get("type") for e in between]))
        committed = [e.get("payload", {}).get("text", "") for e in events
                     if e.get("type") == "ime.committed"]
        add(r, route + ".ime_committed_text", any("中" in t for t in committed),
            "committed=%s" % committed)
        ime_notes = [e.get("payload") for e in events if e.get("type") == "host.note"
                     and e.get("payload", {}).get("kind") == "ime-path"]
        add(r, route + ".ime_native_path",
            bool(ime_notes) and all(p.get("path") == "native-input-client" for p in ime_notes),
            "ime_path=%s" % ime_notes)
        ds = dumps(events)
        first = ds[0] if ds else []
        final = ds[-1] if len(ds) > 1 else []
        w1f, w2f = state_by_window(first, "w1"), state_by_window(first, "w2")
        w1z, w2z = state_by_window(final, "w1"), state_by_window(final, "w2")
        add(r, route + ".draft_isolation",
            bool(w1f) and bool(w2f) and w1f.get("committed") is False and w2f.get("committed") is True
            and w1f["cells"][0][0] == "101.5" and w2f["cells"][0][1] == "202.5",
            "first_dump w1_committed=%s w2_committed=%s w1_c00=%s w2_c01=%s" % (
                w1f.get("committed") if w1f else None, w2f.get("committed") if w2f else None,
                w1f["cells"][0][0] if w1f else None, w2f["cells"][0][1] if w2f else None))
        add(r, route + ".final_state",
            bool(w1z) and bool(w2z) and w1z.get("committed") is True and w2z.get("committed") is True
            and w1z.get("note") == "评审合成本地文档甲。x" and w2z.get("note") == "评审同名不同路径文档乙。"
            and w1z["cells"][0][0] == "101.5" and w2z["cells"][0][1] == "202.5",
            "w1_note=%r w2_note=%r w1_committed=%s w2_committed=%s" % (
                w1z.get("note") if w1z else None, w2z.get("note") if w2z else None,
                w1z.get("committed") if w1z else None, w2z.get("committed") if w2z else None))
        add(r, route + ".files",
            before["甲"][0] != after["甲"][0] and before["乙"][0] != after["乙"][0]
            and before["丙"][0] == after["丙"][0],
            "changed甲=%s changed乙=%s 丙_unchanged=%s" % (
                before["甲"][0] != after["甲"][0], before["乙"][0] != after["乙"][0],
                before["丙"][0] == after["丙"][0]))
        # opening events recorded (no fail here; inspected separately)
        titles = [(e.get("window"), e.get("payload", {}).get("title"))
                  for e in events if e.get("type") == "window.opened"]
        lines = ["route=%s exit=%d session_before=%s" % (route, code, json.dumps(lock_before)),
                 "root=<TMP>/scenario-%s" % route, "", "## 文件散列"]
        for tag in ("甲", "乙", "丙"):
            b, a = before[tag], after[tag]
            lines.append("%s before=%s(%d) after=%s(%d) changed=%s" % (
                tag, b[0], b[1], a[0], a[1], b[0] != a[0]))
        lines += ["", "## 窗口标题记录", json.dumps(titles, ensure_ascii=False), "",
                  "## 事件（%d 条）" % len(events)]
        for e in events:
            lines.append("%s\t%s\t%s\t%s\t%s" % (
                e.get("seq"), e.get("t_mono_ms"), e.get("type"), e.get("window"),
                json.dumps(e.get("payload"), ensure_ascii=False, sort_keys=True)))
        lines += ["", "## 断言", results_text(r), "", "## stderr", se.strip() or "(空)"]
        write("10-scenario-route-%s.txt" % route, "\n".join(lines) + "\n")
        results += r
    write("10-scenario-assertions.txt", results_text(results) + "\n")
    print(results_text(results))
    return all(ok for ok, _, _ in results)


def boundary():
    r = []
    core_a = (ROOT / "experiments/ADR-01/route-a-wkwebview/AdrCore.swift").read_text()
    core_b = (ROOT / "experiments/ADR-01/route-b-tauri/src/adr_core.rs").read_text()
    banned_a = ["import AppKit", "import WebKit", "NSWindow", "WKWebView", "NSEvent", "NSTextInputClient", "NSApplication"]
    banned_b = ["tauri::", "wry::", "objc2", "NSWindow", "NSApplication", "NSEvent", "WebviewWindow", "WebviewWindowBuilder"]
    def code_only(src, comment_prefixes):
        out = []
        in_block = False
        for line in src.splitlines():
            s = line.strip()
            if in_block:
                if "*/" in s:
                    in_block = False
                continue
            if s.startswith("/*"):
                if "*/" not in s:
                    in_block = True
                continue
            if any(s.startswith(p) for p in comment_prefixes):
                continue
            # strip trailing // comment (approximate; no URLs in core)
            if "//" in line:
                line = line.split("//", 1)[0]
            out.append(line)
        return "\n".join(out)
    ca = code_only(core_a, ["//"])
    cb = code_only(core_b, ["//"])
    add(r, "A.core_no_host_api", not any(b in ca for b in banned_a),
        "hits=%s" % [b for b in banned_a if b in ca])
    add(r, "B.core_no_host_api", not any(b in cb for b in banned_b),
        "hits=%s" % [b for b in banned_b if b in cb])
    # shared web: no host-specific API/network in page; bridge.js only detects the two allowed bridges
    for n in ["index.html", "app.js", "app.css", "bridge.js"]:
        src = (ROOT / "experiments/ADR-01/shared-web" / n).read_text()
        clean = src.replace("\r", "")
        if n == "bridge.js":
            import re as _re
            clean = _re.sub(r"/\*.*?\*/", "", clean, flags=_re.S)
            clean = _re.sub(r"(?m)^\s*//.*$", "", clean)
            hits = [k for k in ["fetch(", "XMLHttpRequest", "http://", "https://", "NSWindow",
                                "AppKit", "WKWebView"] if k in clean]
            allowed = ("window.__TAURI__" in clean and "window.webkit.messageHandlers.adr" in clean)
            add(r, "shared_web_bridge_only_allowed_hosts", allowed and not hits,
                "allowed=%s hits=%s" % (allowed, hits))
        else:
            hits = [k for k in ["require(", "import ", "WKWebView", "NSWindow", "AppKit",
                                "__TAURI__", "window.webkit", "fetch(", "XMLHttpRequest",
                                "http://", "https://"] if k in clean]
            add(r, "shared_web_no_direct_host_" + n, not hits, "hits=%s" % hits)
    # packaged A web identical
    for n in ["app.css", "app.js", "bridge.js", "index.html"]:
        a = BUILD / "Adr01RouteA.app/Contents/Resources/web" / n
        s = ROOT / "experiments/ADR-01/shared-web" / n
        add(r, "A.packaged_web_equal_" + n, sha256_file(a) == sha256_file(s), "")
    # Tauri config
    conf = load_json(ROOT / "experiments/ADR-01/route-b-tauri/tauri.conf.json")
    cap = load_json(ROOT / "experiments/ADR-01/route-b-tauri/capabilities/default.json")
    add(r, "B.csp_restrictive", "default-src 'self'" in conf["app"]["security"]["csp"]
        and "connect-src 'self'" in conf["app"]["security"]["csp"], conf["app"]["security"]["csp"])
    add(r, "B.capabilities_minimal", cap.get("permissions") == ["core:default"],
        str(cap.get("permissions")))
    lock = (ROOT / "experiments/ADR-01/route-b-tauri/Cargo.lock").read_text()
    add(r, "B.tauri_2_12_6_locked", 'name = "tauri"\nversion = "2.12.6"' in lock, "")
    add(r, "B.identifier", conf.get("identifier") == "local.adr01.routeB", str(conf.get("identifier")))
    lines = ["# 边界与同源静态核对"]
    lines += results_text(r).splitlines()
    write("11-boundary.txt", "\n".join(lines) + "\n")
    print(results_text(r))
    return all(ok for ok, _, _ in r)


def fixture_into(path):
    subprocess.run([sys.executable, str(HERE / "adr01r_fixtures.py"), str(path)],
                   check=True, capture_output=True, text=True)


def offline():
    results = []
    lines = ["# 实际离线沙箱与退出（验收员独立）",
             "沙箱配置=" + SANDBOX_PROFILE]
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    srv.settimeout(0.2)
    port = srv.getsockname()[1]
    stop = threading.Event()

    def accept_loop():
        while not stop.is_set():
            try:
                c, _ = srv.accept()
                c.close()
            except socket.timeout:
                pass
            except OSError:
                break

    th = threading.Thread(target=accept_loop, daemon=True)
    th.start()
    probe = str(HERE / "adr01r_netprobe.py")

    def do_probe(sandbox):
        cmd = [sys.executable, probe, str(port)]
        if sandbox:
            cmd = ["sandbox-exec", "-p", SANDBOX_PROFILE] + cmd
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        return r.returncode, r.stdout.strip(), r.stderr.strip()

    oc, oo, oe = do_probe(False)
    ic, io_, ie = do_probe(True)
    stop.set()
    srv.close()
    th.join(timeout=1)
    lines += ["对照探针（沙箱外） exit=%d out=%s" % (oc, oo),
              "对照探针（沙箱内） exit=%d out=%s err=%s" % (ic, io_, san(ie))]
    add(results, "control.outside_connect_ok", oc == 0 and "CONNECT_OK" in oo, oo)
    add(results, "control.inside_blocked", ic == 0 and "CONNECT_FAIL" in io_, io_)
    lock = session_lock_state()
    for route in ("A", "B"):
        root = fresh_root("offline-" + route)
        before = snapshot(root)
        log = TEMP_BASE / ("offline-%s.jsonl" % route)
        proc, started = run_app(route, root, "o1",
                                [root / "甲" / "记录.md", root / "乙" / "记录.md"], log,
                                drive=HERE / "drive-offline.json", quit_after_ms=30000,
                                sandbox=True)
        code, so, se = proc_exit(proc, timeout=40)
        after = snapshot(root)
        ev = read_events(log)
        stray = [str(p.relative_to(root)) for p in root.rglob("*")
                 if p.is_file() and not str(p.relative_to(root)).startswith(".adr01/")
                 and (".adr01-tmp" in p.name or p.name.startswith("."))]
        ready = [e for e in ev if e.get("type") == "app.ready"]
        edits = [e for e in ev if e.get("type") == "edit.applied"]
        r = []
        add(r, route + ".offline_exit0", code == 0, "exit=%d stderr=%s" % (code, se.strip()[:200]))
        add(r, route + ".offline_ready",
            len(ready) == 1 and ready[0]["payload"].get("pagesReady") == 2,
            json.dumps(ready[0].get("payload") if ready else None, ensure_ascii=False))
        edit_ops = [e.get("payload", {}).get("op") for e in edits]
        add(r, route + ".offline_edit_applied",
            len(edits) == 2 and edit_ops == ["setCell", "setNote"],
            "edits=%d ops=%s" % (len(edits), edit_ops))
        add(r, route + ".offline_no_temp_in_root", not stray, "stray=%s" % stray)
        add(r, route + ".offline_old_doc_untouched",
            before["丙"][0] == after["丙"][0], "丙_unchanged=%s" % (before["丙"][0] == after["丙"][0]))
        lines += ["", "## 路线 %s" % route,
                  "session=" + json.dumps(lock, ensure_ascii=False),
                  "exit=%d" % code, "stderr=" + (se.strip() or "(空)"),
                  "app.ready=%s" % json.dumps(ready[0].get("payload") if ready else None, ensure_ascii=False),
                  "edits=%d" % len(edits),
                  "文件 before=%s" % json.dumps(before, ensure_ascii=False),
                  "文件 after=%s" % json.dumps(after, ensure_ascii=False),
                  "stray=%s" % stray,
                  "说明：锁屏导致 keyWindow 为空，save 命令被 no_focus_window 拒绝，离线提交未通过；仅记录离线启动/页内编辑/退出与网络阻断。",
                  "事件："]
        for e in ev:
            lines.append("%s\t%s\t%s\t%s\t%s" % (
                e.get("seq"), e.get("t_mono_ms"), e.get("type"), e.get("window"),
                json.dumps(e.get("payload"), ensure_ascii=False, sort_keys=True)))
        lines.append("断言：")
        lines += results_text(r).splitlines()
        write("13-offline-route-%s.txt" % route, "\n".join(lines) + "\n")
        lines = ["# 实际离线沙箱与退出（验收员独立）", "沙箱配置=" + SANDBOX_PROFILE]
        results += r
    write("13-offline-assertions.txt", results_text(results) + "\n")
    print(results_text(results))
    return all(ok for ok, _, _ in results)


def dual():
    results = []
    for route in ("A", "B"):
        root = fresh_root("dual-" + route)
        for sub in ("i1", "i2"):
            fixture_into(root / sub)
        locs1 = [root / "i1" / "甲" / "记录.md", root / "i1" / "乙" / "记录.md"]
        locs2 = [root / "i2" / "甲" / "记录.md", root / "i2" / "乙" / "记录.md"]
        import hashlib
        def keyof(p):
            return hashlib.sha256(str(p).encode()).hexdigest()[:16]
        keys1 = {keyof(p) for p in locs1}
        keys2 = {keyof(p) for p in locs2}
        before_files = {}
        for p in list(locs1) + list(locs2) + [root / "i1/丙/记录.md", root / "i2/丙/记录.md"]:
            before_files[str(p.relative_to(root))] = sha256_file(p)
        log1 = TEMP_BASE / ("dual-%s-i1.jsonl" % route)
        log2 = TEMP_BASE / ("dual-%s-i2.jsonl" % route)
        p1, _ = run_app(route, root, "i1", locs1, log1, drive=HERE / "drive-dual-1.json",
                        quit_after_ms=30000)
        p2, _ = run_app(route, root, "i2", locs2, log2, drive=HERE / "drive-dual-2.json",
                        quit_after_ms=30000)
        t0 = time.monotonic()
        samples = []
        while p1.poll() is None or p2.poll() is None:
            samples.append((round(time.monotonic() - t0, 2), p1.poll() is None, p2.poll() is None))
            time.sleep(0.05)
        c1, _, e1 = proc_exit(p1, timeout=40)
        c2, _, e2 = proc_exit(p2, timeout=40)
        ev1, ev2 = read_events(log1), read_events(log2)
        overlap = [s for s in samples if s[1] and s[2]]
        after_files = {}
        for p in list(locs1) + list(locs2) + [root / "i1/丙/记录.md", root / "i2/丙/记录.md"]:
            after_files[str(p.relative_to(root))] = sha256_file(p)
        r = []
        add(r, route + ".dual_both_running",
            len(overlap) >= 2,
            "samples=%d overlap=%d overlap_sec=%.2f" % (
                len(samples), len(overlap), (overlap[-1][0] - overlap[0][0]) if overlap else 0))
        add(r, route + ".dual_exit0", c1 == 0 and c2 == 0, "i1=%d i2=%d" % (c1, c2))
        d1 = {e.get("docKey") for e in ev1 if e.get("docKey")}
        d2 = {e.get("docKey") for e in ev2 if e.get("docKey")}
        add(r, route + ".dual_docKeys_own_disjoint",
            d1 == keys1 and d2 == keys2 and not (d1 & d2),
            "expected_i1=%s got_i1=%s expected_i2=%s got_i2=%s" % (
                sorted(keys1), sorted(d1), sorted(keys2), sorted(d2)))
        ds1, ds2 = dumps(ev1), dumps(ev2)
        states1 = ds1[-1] if ds1 else []
        states2 = ds2[-1] if ds2 else []
        by1 = {s["window"]: s for s in states1 if isinstance(s, dict)}
        by2 = {s["window"]: s for s in states2 if isinstance(s, dict)}
        add(r, route + ".dual_state_own",
            set(by1) == {"w1", "w2"} and set(by2) == {"w1", "w2"}
            and by1["w1"]["locator"] == str(locs1[0]) and by1["w2"]["locator"] == str(locs1[1])
            and by2["w1"]["locator"] == str(locs2[0]) and by2["w2"]["locator"] == str(locs2[1])
            and by1["w1"]["cells"][0][0] == "111.5" and by1["w2"]["cells"][0][0] == "222.5"
            and by1["w1"]["note"] == "实例一手记"
            and by2["w1"]["cells"][0][0] == "333.5" and by2["w2"]["cells"][0][0] == "444.5"
            and by2["w1"]["note"] == "实例二手记",
            "i1=%s i2=%s" % (
                [(w, by1.get(w, {}).get("locator"), by1.get(w, {}).get("cells", [[None]])[0][0],
                  by1.get(w, {}).get("note")) for w in ("w1", "w2")],
                [(w, by2.get(w, {}).get("locator"), by2.get(w, {}).get("cells", [[None]])[0][0],
                  by2.get(w, {}).get("note")) for w in ("w1", "w2")]))
        j1, tj1 = read_journal(root / ".adr01/sessions/i1/journal.jsonl")
        j2, tj2 = read_journal(root / ".adr01/sessions/i2/journal.jsonl")
        add(r, route + ".dual_journals_isolated",
            len(j1) == 3 and len(j2) == 3 and not tj1 and not tj2
            and {x["docKey"] for x in j1} <= keys1 and {x["docKey"] for x in j2} <= keys2
            and not ({x["docKey"] for x in j1} & {x["docKey"] for x in j2}),
            "j1_len=%d j1_keys=%s seq1=%s j2_len=%d j2_keys=%s seq2=%s" % (
                len(j1), sorted({x["docKey"] for x in j1}), [x["seq"] for x in j1],
                len(j2), sorted({x["docKey"] for x in j2}), [x["seq"] for x in j2]))
        add(r, route + ".dual_files_unchanged_no_commit",
            before_files == after_files, "all_unchanged=%s" % (before_files == after_files))
        focus = [e for e in ev1 + ev2 if e.get("type") == "window.focus_request"]
        commands = [e.get("payload") for e in ev1 + ev2 if e.get("type") in ("command.routed", "command.rejected")]
        lines = ["route=%s session=%s" % (route, json.dumps(session_lock_state(), ensure_ascii=False)),
                 "pid i1=%d pid i2=%d exit i1=%d i2=%d" % (p1.pid, p2.pid, c1, c2),
                 "samples=%d overlap=%d overlap_sec=%.2f" % (
                     len(samples), len(overlap), (overlap[-1][0] - overlap[0][0]) if overlap else 0),
                 "docKeys i1=%s i2=%s expected_i1=%s expected_i2=%s" % (
                     sorted(d1), sorted(d2), sorted(keys1), sorted(keys2)),
                 "focus/commands observed=%s %s" % (focus, commands),
                 "说明：本用例以两实例各开双窗（共四窗、四条不同路径同名 记录.md）验证进程/文档身份/草稿隔离；锁屏导致焦点与命令路由不可达，不据此判焦点通过。",
                 "", "## 文件散列"]
        for k in sorted(before_files):
            lines.append("%s %s changed=%s" % (k, before_files[k], before_files[k] != after_files[k]))
        lines += ["", "## 实例 i1 事件"]
        for e in ev1:
            lines.append("%s\tt=%s\t%s\t%s\t%s" % (
                e.get("seq"), e.get("t_mono_ms"), e.get("type"), e.get("window"),
                json.dumps(e.get("payload"), ensure_ascii=False, sort_keys=True)))
        lines += ["", "## 实例 i2 事件"]
        for e in ev2:
            lines.append("%s\tt=%s\t%s\t%s\t%s" % (
                e.get("seq"), e.get("t_mono_ms"), e.get("type"), e.get("window"),
                json.dumps(e.get("payload"), ensure_ascii=False, sort_keys=True)))
        lines += ["", "## 断言"] + results_text(r).splitlines()
        write("14-dual-route-%s.txt" % route, "\n".join(lines) + "\n")
        results += r
    write("14-dual-assertions.txt", results_text(results) + "\n")
    print(results_text(results))
    return all(ok for ok, _, _ in results)


def crash():
    results = []
    for route in ("A", "B"):
        root = fresh_root("crash-" + route)
        doc1 = root / "甲" / "记录.md"
        doc2 = root / "乙" / "记录.md"
        before = snapshot(root)
        log_v = TEMP_BASE / ("crash-%s-victim.jsonl" % route)
        log_s = TEMP_BASE / ("crash-%s-survivor.jsonl" % route)
        p1, _ = run_app(route, root, "ki", [doc1], log_v,
                        drive=HERE / "drive-crash-victim.json", quit_after_ms=30000)
        p2, _ = run_app(route, root, "ks", [doc2], log_s,
                        drive=HERE / "drive-crash-survivor.json", quit_after_ms=30000)
        r = []
        jpath = root / ".adr01/sessions/ki/journal.jsonl"
        deadline = time.monotonic() + 15
        recs = []
        while time.monotonic() < deadline:
            recs, _ = read_journal(jpath)
            if len(recs) >= 2:
                break
            if p1.poll() is not None:
                break
            time.sleep(0.02)
        add(r, route + ".victim_edit_before_kill", len(recs) >= 2, "journal_records=%d" % len(recs))
        killed_alive = p1.poll() is None
        p1.send_signal(signal.SIGKILL)
        c1, _, _ = proc_exit(p1, timeout=10)
        time.sleep(0.3)
        survivor_alive = p2.poll() is None
        add(r, route + ".victim_sigkilled", killed_alive and c1 == -9, "killed_alive=%s exit=%s" % (killed_alive, c1))
        add(r, route + ".survivor_alive_after_kill", survivor_alive,
            "survivor_poll_after_0.3s=%s" % survivor_alive)
        c2, _, e2 = proc_exit(p2, timeout=25)
        ev2 = read_events(log_s)
        d2 = dumps(ev2)
        st2 = d2[-1] if d2 else []
        s2 = state_by_window(st2, "w1")
        add(r, route + ".survivor_completed",
            c2 == 0 and s2 is not None and s2.get("cells", [[None]])[0][0] == "404.5"
            and s2.get("note") == "幸存实例继续"
            and not any(e.get("docKey") == hashlib.sha256(str(doc1).encode()).hexdigest()[:16]
                        for e in ev2 if e.get("docKey")),
            "exit=%d state=%s" % (c2, [s2.get("cells", [[None]])[0][0] if s2 else None,
                                     s2.get("note") if s2 else None]))
        # clean recovery
        log_r = TEMP_BASE / ("crash-%s-recover.jsonl" % route)
        pr, _ = run_app(route, root, "ki", [doc1], log_r,
                        drive=HERE / "drive-recover-dump.json", quit_after_ms=30000)
        cr, _, er = proc_exit(pr, timeout=30)
        evr = read_events(log_r)
        recov = [e.get("payload") for e in evr if e.get("type") == "draft.recovered"]
        dr = dumps(evr)
        sr = state_by_window(dr[-1] if dr else [], "w1")
        add(r, route + ".clean_recovery",
            cr == 0 and recov == [{"records": 2, "torn": False, "skipped": 0}]
            and sr is not None and sr.get("cells", [[None]])[0][0] == "303.5"
            and sr.get("note") == "崩溃前草稿" and sr.get("rev") == 2
            and sr.get("committed") is False,
            "exit=%d recovered=%s state=%s" % (cr, recov,
                (sr.get("cells", [[None]])[0][0], sr.get("note"), sr.get("rev")) if sr else None))
        # torn journal recovery
        rb = jpath.read_bytes()
        jpath.write_bytes(rb + b'{"seq":999,"docKey":"broken')
        log_t = TEMP_BASE / ("crash-%s-torn.jsonl" % route)
        pt, _ = run_app(route, root, "ki", [doc1], log_t,
                        drive=HERE / "drive-recover-dump.json", quit_after_ms=30000)
        ct, _, et = proc_exit(pt, timeout=30)
        evt = read_events(log_t)
        recov_t = [e.get("payload") for e in evt if e.get("type") == "draft.recovered"]
        dt = dumps(evt)
        st = state_by_window(dt[-1] if dt else [], "w1")
        add(r, route + ".torn_recovery",
            ct == 0 and recov_t == [{"records": 2, "torn": True, "skipped": 0}]
            and st is not None and st.get("cells", [[None]])[0][0] == "303.5"
            and st.get("note") == "崩溃前草稿",
            "exit=%d recovered=%s state=%s" % (ct, recov_t,
                (st.get("cells", [[None]])[0][0], st.get("note")) if st else None))
        after = snapshot(root)
        add(r, route + ".crash_files_untouched",
            before["甲"][0] == after["甲"][0] and before["乙"][0] == after["乙"][0]
            and before["丙"][0] == after["丙"][0],
            "甲_unchanged=%s 乙_unchanged=%s 丙_unchanged=%s" % (
                before["甲"][0] == after["甲"][0], before["乙"][0] == after["乙"][0],
                before["丙"][0] == after["丙"][0]))
        lines = ["route=%s session=%s" % (route, json.dumps(session_lock_state(), ensure_ascii=False)),
                 "victim pid=%d exit=%s journal_records_before_kill=%d" % (p1.pid, c1, len(recs)),
                 "survivor pid=%d exit=%d" % (p2.pid, c2),
                 "clean_recovered=%s exit=%d" % (recov, cr),
                 "torn_recovered=%s exit=%d" % (recov_t, ct),
                 "files before=%s after=%s" % (json.dumps(before), json.dumps(after)),
                 "说明：只对自建 victim PID 发 SIGKILL；撕裂尾行由验收员向自建临时 journal 追加截断字节构造。",
                 "", "## survivor 事件"]
        for e in ev2:
            lines.append("%s\t%s\t%s\t%s\t%s" % (e.get("seq"), e.get("t_mono_ms"), e.get("type"),
                                                 e.get("window"), json.dumps(e.get("payload"), ensure_ascii=False, sort_keys=True)))
        lines += ["", "## clean recovery 事件"]
        for e in evr:
            lines.append("%s\t%s\t%s\t%s\t%s" % (e.get("seq"), e.get("t_mono_ms"), e.get("type"),
                                                 e.get("window"), json.dumps(e.get("payload"), ensure_ascii=False, sort_keys=True)))
        lines += ["", "## torn recovery 事件"]
        for e in evt:
            lines.append("%s\t%s\t%s\t%s\t%s" % (e.get("seq"), e.get("t_mono_ms"), e.get("type"),
                                                 e.get("window"), json.dumps(e.get("payload"), ensure_ascii=False, sort_keys=True)))
        lines += ["", "## 断言"] + results_text(r).splitlines()
        write("15-crash-route-%s.txt" % route, "\n".join(lines) + "\n")
        results += r
    write("15-crash-assertions.txt", results_text(results) + "\n")
    print(results_text(results))
    return all(ok for ok, _, _ in results)


def blocked_interactions():
    results = []
    for route in ("A", "B"):
        # identity mismatch attempt
        root = fresh_root("identity-" + route)
        before = snapshot(root)
        target = root / "甲" / "记录.md"
        target.write_bytes(target.read_bytes().replace("title=评审合成甲".encode(), "title=外部改动甲".encode(), 1))
        ext_hash = sha256_file(target)
        log = TEMP_BASE / ("identity-%s.jsonl" % route)
        proc, _ = run_app(route, root, "id1", [target], log,
                          drive=HERE / "drive-identity.json", quit_after_ms=30000)
        code, _, se = proc_exit(proc, timeout=40)
        ev = read_events(log)
        after = snapshot(root)
        reject = [e.get("payload") for e in ev if e.get("type") == "command.rejected"]
        routed = [e.get("payload") for e in ev if e.get("type") == "command.routed"]
        ds = dumps(ev)
        st = state_by_window(ds[-1] if ds else [], "w1")
        r = []
        add(r, route + ".identity_exit0", code == 0, "exit=%d" % code)
        add(r, route + ".identity_fingerprint_mismatch_rejected",
            any(p.get("reason") == "fingerprint_mismatch" for p in reject),
            "expected reason=fingerprint_mismatch; actual reject=%s routed=%s" % (reject, routed))
        add(r, route + ".identity_no_overwrite",
            sha256_file(target) == ext_hash and after["甲"][0] == ext_hash,
            "disk_sha=%s ext_sha=%s" % (sha256_file(target), ext_hash))
        add(r, route + ".identity_draft_kept",
            st is not None and st.get("cells", [[None]])[0][0] == "505.5" and st.get("committed") is False,
            "state_c00=%s committed=%s" % (
                st.get("cells", [[None]])[0][0] if st else None, st.get("committed") if st else None))
        add(r, route + ".identity_other_files_unchanged",
            before["乙"][0] == after["乙"][0] and before["丙"][0] == after["丙"][0], "")
        lines = ["route=%s session=%s" % (route, json.dumps(session_lock_state(), ensure_ascii=False)),
                 "外部改动后 external_sha=%s 运行后 disk_sha=%s" % (ext_hash, sha256_file(target)),
                 "期望：command.rejected reason=fingerprint_mismatch 且不写盘。",
                 "实测：reject=%s routed=%s" % (reject, routed),
                 "草稿状态=%s" % json.dumps(
                     {"c00": st.get("cells", [[None]])[0][0], "committed": st.get("committed"),
                      "rev": st.get("rev")} if st else None, ensure_ascii=False),
                 "说明：锁屏环境无 keyWindow，save 在焦点路由阶段即被 no_focus_window 拒绝，未进入身份校验；不能据此判定身份校验通过。",
                 "", "## 事件"]
        for e in ev:
            lines.append("%s\t%s\t%s\t%s\t%s" % (e.get("seq"), e.get("t_mono_ms"), e.get("type"),
                                                 e.get("window"), json.dumps(e.get("payload"), ensure_ascii=False, sort_keys=True)))
        lines += ["", "## 断言"] + results_text(r).splitlines()
        write("16-identity-blocked-route-%s.txt" % route, "\n".join(lines) + "\n")
        results += r
        # close/reopen attempt
        root2 = fresh_root("closeblock-" + route)
        before2 = snapshot(root2)
        log2 = TEMP_BASE / ("closeblock-%s.jsonl" % route)
        proc2, _ = run_app(route, root2, "cl1",
                           [root2 / "甲" / "记录.md", root2 / "乙" / "记录.md"], log2,
                           drive=HERE / "drive-close-attempt.json", quit_after_ms=30000)
        code2, _, se2 = proc_exit(proc2, timeout=40)
        ev2 = read_events(log2)
        after2 = snapshot(root2)
        closed = [e for e in ev2 if e.get("type") == "window.closed"]
        reject2 = [e.get("payload") for e in ev2 if e.get("type") == "command.rejected"]
        ds2 = dumps(ev2)
        states = ds2[-1] if ds2 else []
        r2 = []
        add(r2, route + ".close_exit0", code2 == 0, "exit=%d" % code2)
        add(r2, route + ".close_command_routed_window_closed",
            len(closed) == 1, "expected window.closed=1; actual closed=%d reject=%s" % (
                len(closed), reject2))
        add(r2, route + ".close_files_unchanged",
            before2["甲"][0] == after2["甲"][0] and before2["乙"][0] == after2["乙"][0]
            and before2["丙"][0] == after2["丙"][0], "")
        lines = ["route=%s session=%s" % (route, json.dumps(session_lock_state(), ensure_ascii=False)),
                 "期望：focus 后 command close 关闭当前窗，window.closed=1，再 reopen 恢复草稿（本环境不可达）。",
                 "实测：window.closed=%d reject=%s windows=%s" % (
                     len(closed), reject2, [s.get("window") for s in states]),
                 "退出=%d" % code2, "", "## 事件"]
        for e in ev2:
            lines.append("%s\t%s\t%s\t%s\t%s" % (e.get("seq"), e.get("t_mono_ms"), e.get("type"),
                                                 e.get("window"), json.dumps(e.get("payload"), ensure_ascii=False, sort_keys=True)))
        lines += ["", "## 断言"] + results_text(r2).splitlines()
        write("16-close-blocked-route-%s.txt" % route, "\n".join(lines) + "\n")
        results += r2
    write("16-blocked-interactions-assertions.txt", results_text(results) + "\n")
    print(results_text(results))
    return all(ok for ok, _, _ in results)


def startup():
    import math
    import statistics
    n = 30
    raw = {}
    lines = ["# 验收员独立冷启动测量 N=%d/路线" % n,
             "外部计时：spawn 到事件日志首次解析 app.ready（monotonic）",
             "可操作判定：app.ready 时 pagesReady==2 且 keyWindow 非空且 appActive==true",
             "P95 下标=ceil(0.95*N)-1=%d（N=30 为升序第 29 个）" % (math.ceil(0.95 * n) - 1), ""]
    results = []
    for route in ("A", "B"):
        root = fresh_root("start-" + route)
        ext, selfms, codes, payloads = [], [], [], []
        for i in range(n):
            log = TEMP_BASE / ("start-%s-%03d.jsonl" % (route, i))
            proc, started = run_app(route, root, "m%03d" % i,
                                    [root / "甲" / "记录.md", root / "乙" / "记录.md"], log,
                                    drive=None, quit_after_ms=1500)
            deadline = time.monotonic() + 15
            ready_at, ev = None, None
            while time.monotonic() < deadline:
                for e in read_events(log):
                    if e.get("type") == "app.ready":
                        ready_at, ev = time.monotonic(), e
                        break
                if ev or proc.poll() is not None:
                    break
                time.sleep(0.002)
            code, _, _ = proc_exit(proc, timeout=20)
            codes.append(code)
            ext.append(round((ready_at - started) * 1000.0, 2) if ready_at else None)
            payloads.append(ev.get("payload") if ev else None)
            selfms.append(ev.get("payload", {}).get("t_ready_ms") if ev else None)
        raw[route] = {"n": n, "external_ms": ext, "self_t_ready_ms": selfms,
                      "exit_codes": codes, "ready_payloads": payloads}
        valid = [x for x in ext if x is not None]
        operable = sum(1 for p in payloads if p and p.get("pagesReady") == 2
                       and p.get("keyWindow") and p.get("appActive") is True)
        p95 = None
        if valid:
            s = sorted(valid)
            p95 = s[max(0, math.ceil(0.95 * len(s)) - 1)]
        add(results, route + ".startup_valid_exit0", len(valid) == n and all(c == 0 for c in codes),
            "valid=%d/%d nonzero=%d" % (len(valid), n, sum(1 for c in codes if c != 0)))
        add(results, route + ".startup_operable", operable == n, "operable=%d/%d" % (operable, n))
        lines += ["## 路线 %s" % route,
                  "session=%s" % json.dumps(session_lock_state(), ensure_ascii=False),
                  "外部计时(ms)=%s" % json.dumps(ext),
                  "自报 t_ready_ms=%s" % json.dumps(selfms),
                  "退出码=%s" % json.dumps(codes),
                  "app.ready payload keyWindow/appActive/pagesReady=%s" % json.dumps(
                      [(p.get("keyWindow"), p.get("appActive"), p.get("pagesReady")) if p else None
                       for p in payloads]),
                  "有效=%d 可操作=%d/%d" % (len(valid), operable, n)]
        if valid:
            lines.append("min=%.2f median=%.2f P95=%.2f max=%.2f" % (
                min(valid), statistics.median(valid), p95, max(valid)))
        sr = sorted(x for x in selfms if x is not None)
        if sr:
            lines.append("自报 min=%d median=%.1f max=%d" % (sr[0], statistics.median(sr), sr[-1]))
        lines.append("说明：当前会话锁屏，keyWindow 为空且 appActive=false，可操作判定失败；计时仅作锁定环境观测，不作为通过依据。")
        lines.append("")
    write("17-startup-raw.json", json.dumps(raw, ensure_ascii=False, indent=1))
    write("17-measure-startup.txt", "\n".join(lines) + "\n")
    write("17-startup-assertions.txt", results_text(results) + "\n")
    print(results_text(results))
    return all(ok for ok, _, _ in results)


def memory():
    import statistics
    n = 30
    raw = {}
    lines = ["# 验收员独立峰值内存测量 N=%d/路线" % n,
             "外部每 100ms ps -o rss= -p <自建 PID> 取最大；自报取退出时 host.metrics（宿主主进程，不含 WebKit XPC）。", ""]
    results = []
    for route in ("A", "B"):
        root = fresh_root("mem-" + route)
        runs = []
        for i in range(n):
            log = TEMP_BASE / ("mem-%s-%03d.jsonl" % (route, i))
            proc, _ = run_app(route, root, "p%03d" % i,
                              [root / "甲" / "记录.md", root / "乙" / "记录.md"], log,
                              drive=HERE / "drive-measure.json", quit_after_ms=30000)
            samples = []
            stop = threading.Event()

            def sampler(pid=proc.pid, out=samples, ev=stop):
                while not ev.is_set():
                    r = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)],
                                       capture_output=True, text=True)
                    v = r.stdout.strip()
                    if v.isdigit():
                        out.append(int(v))
                    time.sleep(0.1)

            th = threading.Thread(target=sampler, daemon=True)
            th.start()
            code, _, _ = proc_exit(proc, timeout=40)
            stop.set()
            th.join(timeout=2)
            ev = read_events(log)
            metrics = [e.get("payload") for e in ev if e.get("type") == "host.metrics"]
            m = metrics[0] if metrics else {}
            runs.append({"exit_code": code, "max_rss_kb": max(samples) if samples else None,
                         "samples_kb": samples, "metrics_count": len(metrics),
                         "phys_footprint": m.get("phys_footprint"),
                         "resident_size_peak": m.get("resident_size_peak")})
        raw[route] = {"n": n, "runs": runs}
        peaks = [r["max_rss_kb"] for r in runs if r["max_rss_kb"] is not None]
        res = [r["resident_size_peak"] / 1024.0 for r in runs if r["resident_size_peak"] is not None]
        phys = [r["phys_footprint"] / 1024.0 for r in runs if r["phys_footprint"] is not None]
        add(results, route + ".memory_complete",
            sum(1 for r in runs if r["exit_code"] == 0) == n
            and all(r["metrics_count"] == 1 and r["max_rss_kb"] for r in runs),
            "exit0=%d metrics1=%d" % (sum(1 for r in runs if r["exit_code"] == 0),
                                      sum(1 for r in runs if r["metrics_count"] == 1)))
        lines += ["## 路线 %s" % route,
                  "session=%s" % json.dumps(session_lock_state(), ensure_ascii=False),
                  "退出码=%s" % json.dumps([r["exit_code"] for r in runs]),
                  "外部 RSS 每次最大(KB)=%s" % json.dumps([r["max_rss_kb"] for r in runs]),
                  "自报 phys_footprint(KB)=%s" % json.dumps([round(x, 1) for x in phys]),
                  "外部 RSS min=%d median=%.0f max=%d KB" % (min(peaks), statistics.median(peaks), max(peaks)),
                  "phys_footprint min=%.1f median=%.1f max=%.1f KB" % (
                      min(phys), statistics.median(phys), max(phys))]
        if res:
            lines.append("resident_size_peak min=%.1f median=%.1f max=%.1f KB" % (
                min(res), statistics.median(res), max(res)))
        lines.append("")
    write("18-memory-raw.json", json.dumps(raw, ensure_ascii=False, indent=1))
    write("18-measure-memory.txt", "\n".join(lines) + "\n")
    write("18-memory-assertions.txt", results_text(results) + "\n")
    print(results_text(results))
    return all(ok for ok, _, _ in results)


def weights():
    import math
    import statistics
    src = ROOT / "docs/workstation/evidence/ADR-01/ADR-01-build-01-continue-03"
    start = json.loads((src / "12-startup-raw.json").read_text(encoding="utf-8"))
    mem = json.loads((src / "13-memory-raw.json").read_text(encoding="utf-8"))
    size = json.loads((src / "14-size-raw.json").read_text(encoding="utf-8"))
    weights_j = json.loads((src / "weights.json").read_text(encoding="utf-8"))
    scores_j = json.loads((src / "scores.json").read_text(encoding="utf-8"))
    lines = ["# 验收员独立复算施工原始 JSON 的测量值与权重",
             "源数据（只读）：docs/workstation/evidence/ADR-01/ADR-01-build-01-continue-03/{12-startup-raw.json,13-memory-raw.json,14-size-raw.json,weights.json,scores.json}"]
    for n in ["12-startup-raw.json", "13-memory-raw.json", "14-size-raw.json", "weights.json", "scores.json"]:
        lines.append("source_sha256 %s %s" % (sha256_file(src / n), n))
    results = []
    lines += ["", "## 1 冷启动"]
    stats = {}
    for r in ("A", "B"):
        ext = [x for x in start[r]["external_ms"] if x is not None]
        sr = [x for x in start[r]["self_t_ready_ms"] if x is not None]
        s = sorted(ext)
        idx = max(0, math.ceil(0.95 * len(s)) - 1)
        p95 = s[idx]
        op = sum(1 for p in start[r]["ready_payloads"]
                 if p and p.get("pagesReady") == 2 and p.get("keyWindow") and p.get("appActive") is True)
        stats[r] = {"n": start[r]["n"], "valid": len(ext), "exit0": sum(1 for c in start[r]["exit_codes"] if c == 0),
                    "operable": op, "min": min(ext), "median": statistics.median(ext), "p95": p95,
                    "p95_idx": idx, "max": max(ext), "self_median": statistics.median(sr)}
        lines.append("%s: n=%d valid=%d exit0=%d operable=%d/%d min=%.2f median=%.2f P95=%.2f(idx=%d) max=%.2f self_median=%.1f" % (
            r, stats[r]["n"], stats[r]["valid"], stats[r]["exit0"], op, start[r]["n"],
            stats[r]["min"], stats[r]["median"], p95, idx, stats[r]["max"], stats[r]["self_median"]))
    add(results, "startup_counts", stats["A"]["n"] == 30 and stats["B"]["n"] == 30
        and stats["A"]["operable"] == 30 and stats["B"]["operable"] == 30, "")
    add(results, "startup_p95_matches_report",
        abs(stats["A"]["p95"] - 393.29) < 1e-9 and abs(stats["B"]["p95"] - 338.73) < 1e-9,
        "A=%.2f B=%.2f" % (stats["A"]["p95"], stats["B"]["p95"]))
    lines.append("P95(A)-P95(B)=%.2f ms; (A-B)/A=%.2f%%" % (
        stats["A"]["p95"] - stats["B"]["p95"],
        100.0 * (stats["A"]["p95"] - stats["B"]["p95"]) / stats["A"]["p95"]))
    lines += ["", "## 2 峰值内存（仅宿主主进程）"]
    mstats = {}
    for r in ("A", "B"):
        runs = mem[r]["runs"]
        rss = [x["max_rss_kb"] for x in runs if x["max_rss_kb"] is not None]
        res = [x["resident_size_peak"] / 1024.0 for x in runs if x["resident_size_peak"] is not None]
        phys = [x["phys_footprint"] / 1024.0 for x in runs if x["phys_footprint"] is not None]
        mstats[r] = {"n": len(runs), "exit0": sum(1 for x in runs if x["exit_code"] == 0),
                     "rss_min": min(rss), "rss_median": statistics.median(rss), "rss_max": max(rss),
                     "res_median": statistics.median(res), "phys_median": statistics.median(phys),
                     "phys_max": max(phys)}
        lines.append("%s: n=%d exit0=%d RSS min=%d median=%.0f max=%d KB; resident_peak median=%.1f max=%.1f KB; phys median=%.1f max=%.1f KB" % (
            r, mstats[r]["n"], mstats[r]["exit0"], mstats[r]["rss_min"], mstats[r]["rss_median"],
            mstats[r]["rss_max"], mstats[r]["res_median"], max(res), mstats[r]["phys_median"], mstats[r]["phys_max"]))
    add(results, "memory_counts", mstats["A"]["n"] == 30 and mstats["B"]["n"] == 30
        and mstats["A"]["exit0"] == 30 and mstats["B"]["exit0"] == 30, "")
    add(results, "memory_values_match_report",
        mstats["A"]["rss_max"] == 111696 and mstats["B"]["rss_max"] == 118032
        and abs(mstats["A"]["phys_median"] - 30777.2) < 0.05
        and abs(mstats["B"]["phys_median"] - 34209.2) < 0.05,
        "A_rss_max=%d B_rss_max=%d A_phys_med=%.1f B_phys_med=%.1f" % (
            mstats["A"]["rss_max"], mstats["B"]["rss_max"],
            mstats["A"]["phys_median"], mstats["B"]["phys_median"]))
    lines.append("RSS max B-A=%d KB; B exceeds A by %.2f%% of B" % (
        mstats["B"]["rss_max"] - mstats["A"]["rss_max"],
        100.0 * (mstats["B"]["rss_max"] - mstats["A"]["rss_max"]) / mstats["B"]["rss_max"]))
    lines.append("phys_footprint max B-A=%.1f KB; B exceeds A by %.2f%% of B" % (
        mstats["B"]["phys_max"] - mstats["A"]["phys_max"],
        100.0 * (mstats["B"]["phys_max"] - mstats["A"]["phys_max"]) / mstats["B"]["phys_max"]))
    lines += ["", "## 3 体积与依赖"]
    for r in ("A", "B"):
        d = size[r]
        lines.append("%s: du_sk=%d exact_bytes=%d binary_bytes=%d deps=%d codesign_exit=%d" % (
            r, d["du_kb"], d["exact_bytes"], d["binary_bytes"], d["dep_count"], d["codesign_verify_exit"]))
    add(results, "size_values",
        size["A"]["du_kb"] == 328 and size["B"]["du_kb"] == 6964
        and size["A"]["exact_bytes"] == 317169 and size["B"]["exact_bytes"] == 7121428
        and size["A"]["dep_count"] == 21 and size["B"]["dep_count"] == 18
        and size["A"]["codesign_verify_exit"] == 0 and size["B"]["codesign_verify_exit"] == 0, "")
    lock = (ROOT / "experiments/ADR-01/route-b-tauri/Cargo.lock").read_text()
    pkgs = lock.count('\n[[package]]')
    lines.append("Cargo.lock [[package]] 数=%d; du B/A=%.2f; exact B/A=%.2f" % (
        pkgs, size["B"]["du_kb"] / size["A"]["du_kb"], size["B"]["exact_bytes"] / size["A"]["exact_bytes"]))
    add(results, "cargo_lock_packages_432", pkgs == 432, "packages=%d" % pkgs)
    lines += ["", "## 4 权重与总分（Σ分×权重/5；权重和=100）"]
    w = weights_j["items"]
    sc = scores_j
    lines.append("weights=%s sum=%d scale=%d" % (json.dumps(w, ensure_ascii=False), sum(w.values()), weights_j["scale"]))
    add(results, "weights_sum_100", sum(w.values()) == 100 and set(w) == {"保真度", "可联动", "交互", "性能", "维护成本"}, "")
    for r in ("A", "B"):
        total = sum(sc[r][k] * w[k] for k in w)
        norm = total / weights_j["scale"]
        lines.append("%s: %s raw_sum=%.0f normalized=%.2f" % (
            r, "; ".join("%s %d*%d=%d" % (k, sc[r][k], w[k], sc[r][k] * w[k]) for k in w), total, norm))
        expected = 425 if r == "A" else 375
        add(results, "weighted_" + r, total == expected and abs(norm - expected / 5.0) < 1e-9,
            "raw=%.0f norm=%.2f" % (total, norm))
        add(results, "scores_range_" + r, all(isinstance(sc[r][k], int) and 1 <= sc[r][k] <= 5 for k in w), "")
    lines.append("权重项取值与规划第 05 节 30/25/20/15/10 一致；加权结果 A=85.00 B=75.00")
    lines += ["", "## 5 施工报告关键数值对照断言"] + results_text(results).splitlines()
    write("19-weights-recompute.txt", "\n".join(lines) + "\n")
    write("19-weights-recompute.json", json.dumps(
        {"startup": stats, "memory": mstats, "weights": w, "scores": sc,
         "scores_checks": [{"name": n, "ok": ok, "detail": d} for ok, n, d in results]},
        ensure_ascii=False, indent=1) + "\n")
    print(results_text(results))
    return all(ok for ok, _, _ in results)


STEPS = {"scenario": scenario, "boundary": boundary, "offline": offline, "dual": dual,
         "crash": crash, "blocked": blocked_interactions, "startup": startup,
         "memory": memory, "weights": weights}

if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in STEPS:
        print("usage: adr01r_suite.py " + "|".join(STEPS))
        raise SystemExit(2)
    ok = STEPS[sys.argv[1]]()
    raise SystemExit(0 if ok else 1)
