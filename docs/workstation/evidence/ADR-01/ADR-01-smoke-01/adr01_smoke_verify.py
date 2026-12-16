#!/usr/bin/env python3
"""ADR-01-smoke-01 精简功能 smoke：只跑主人批准的 5 分钟窗口矩阵。

内容：每路线冷启动 N=3、完整 scenario 1 次、offline 沙箱 1 次、跨路线归一化事件对照。
不跑：N=30、5 次关窗重开、双实例四窗、SIGKILL 崩溃恢复、内存 N=30、权重复算（后续稳定性 backlog）。
只使用本脚本生成的合成夹具与专属临时目录，仅启动/关闭自己创建的测试进程。
用法: python3 docs/workstation/evidence/ADR-01/ADR-01-smoke-01/adr01_smoke_verify.py [临时根]
"""
import hashlib
import json
import math
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
BUILD = ROOT / "构建/工作站-M0/ADR-01/ADR-01-smoke-01"
APPS = {
    "A": BUILD / "Adr01RouteA.app/Contents/MacOS/Adr01RouteA",
    "B": BUILD / "Adr01RouteB.app/Contents/MacOS/Adr01RouteB",
}
SANDBOX_PROFILE = "(version 1)(allow default)(deny network*)"
HOME = str(Path.home())
TMPDIR = os.environ.get("TMPDIR", "/tmp")
TMP_BASE = None
NOTES = {"甲": "验收合成文档甲。", "乙": "验收合成文档乙。", "丙": "未打开旧文档。"}


def san(text):
    text = str(text)
    text = text.replace(str(ROOT), "<REPO>")
    text = text.replace(HOME, "<HOME>")
    if TMP_BASE is not None:
        text = text.replace(str(TMP_BASE), "<TMP>")
    text = text.replace(str(TMPDIR), "<TMPDIR>")
    text = re.sub(r"/var/folders/[^/\s\"')]+/[^/\s\"')]+/T", "<TMPDIR>", text)
    text = re.sub(r"/tmp/adr01-smoke-[A-Za-z0-9_-]+", "<TMP>", text)
    return text


def render_doc(tag):
    titles = {"甲": "验收合成甲", "乙": "验收合成乙", "丙": "未打开旧数据丙"}
    base = {"甲": 100.5, "乙": 200.5, "丙": 300.5}[tag]
    lines = ["ADR01-DOC 1", "title=" + titles[tag], "rows=4", "cols=3"]
    for r in range(4):
        for c in range(3):
            v = base + r * 10 + c + (1.0 if (r, c) == (0, 0) else 0.0)
            if (r, c) == (0, 0):
                v = {"甲": 101.0, "乙": 201.0, "丙": 301.0}[tag]
            lines.append("cell=%d,%d=%.1f" % (r, c, v))
    lines.append("note=" + NOTES[tag])
    return ("\n".join(lines) + "\n").encode("utf-8")


def make_fixtures(root):
    root.mkdir(parents=True, exist_ok=True)
    for tag in ("甲", "乙", "丙"):
        d = root / tag
        d.mkdir(parents=True, exist_ok=True)
        (d / "记录.md").write_bytes(render_doc(tag))


def snapshot(root):
    out = {}
    for tag in ("甲", "乙", "丙"):
        p = root / tag / "记录.md"
        out[tag] = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_size)
    return out


def keyof(p):
    return hashlib.sha256(str(p).encode("utf-8")).hexdigest()[:16]


def read_events(path):
    events = []
    if not Path(path).exists():
        return events
    for line in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return events


def run_app(route, root, instance, opens, log, drive=None, quit_after_ms=30000,
            sandbox=False):
    cmd = [str(APPS[route]), "--root", str(root), "--instance", instance,
           "--event-log", str(log)]
    for o in opens:
        cmd += ["--open", str(o)]
    if drive is not None:
        cmd += ["--drive", str(drive)]
    if quit_after_ms:
        cmd += ["--quit-after-ms", str(quit_after_ms)]
    if sandbox:
        cmd = ["sandbox-exec", "-p", SANDBOX_PROFILE] + cmd
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=os.environ.copy())
    return proc, time.monotonic()


def proc_exit(proc, timeout=40):
    try:
        out, err = proc.communicate(timeout=timeout)
        return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return -9, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def norm(events, root):
    out = []
    for e in events:
        t = e.get("type")
        if t == "host.metrics":
            continue
        p = dict(e.get("payload") or {})
        if t == "host.note" and p.get("kind") != "dump":
            continue
        if t == "app.ready":
            p.pop("t_ready_ms", None)
        s = json.dumps(p, ensure_ascii=False, sort_keys=True).replace(str(root), "<ROOT>")
        out.append({"type": t, "window": e.get("window"), "docKey": e.get("docKey"),
                    "rev": e.get("rev"), "payload": json.loads(s)})
    return out


def ready_check(ready, route, tag, expected_key="w2"):
    ok = bool(ready) and len(ready) == 1
    p = ready[0]["payload"] if ok else {}
    ok = ok and p.get("windows") == 2 and p.get("pagesReady") == 2 \
        and p.get("keyWindow") == expected_key and p.get("appActive") is True
    return ok, "%s.%s app.ready=%s" % (route, tag, json.dumps(p, ensure_ascii=False, sort_keys=True))


def dumps(events):
    out = []
    for e in events:
        if e.get("type") == "host.note" and e.get("payload", {}).get("kind") == "dump":
            out.append(e.get("payload", {}).get("state") or [])
    return out


def state_by_window(state_list, label):
    for s in state_list or []:
        if s.get("window") == label:
            return s
    return None


def main():
    global TMP_BASE
    base = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/adr01-smoke-01")
    base.mkdir(parents=True, exist_ok=True)
    TMP_BASE = Path(tempfile.mkdtemp(prefix="adr01-smoke-", dir=str(base)))
    results = []
    lines = ["# ADR-01-smoke-01 精简功能 smoke",
             "构建目录=构建/工作站-M0/ADR-01/ADR-01-smoke-01",
             "临时根=<TMP>（专属、可重建合成夹具；仅本脚本创建）", ""]

    def add(name, ok, detail):
        results.append((bool(ok), name, san(detail)))
        return "%s\t%s\t%s" % ("PASS" if ok else "FAIL", name, san(detail))

    # 1. 冷启动 N=3/路线
    lines.append("## 1. 冷启动可操作 N=3（每路线 3 次，无驱动）")
    startup_raw = {}
    startup_results = []
    for route in ("A", "B"):
        root = TMP_BASE / ("min-" + route)
        make_fixtures(root)
        d = {"n": 3, "exit_codes": [], "self_t_ready_ms": [], "external_ms": [],
             "ready_payloads": [], "pre_ready_keys": []}
        for i in range(3):
            log = TMP_BASE / ("min-%s-%d.jsonl" % (route, i))
            proc, started = run_app(route, root, "mn%d" % i,
                                    [root / "甲/记录.md", root / "乙/记录.md"], log,
                                    drive=None, quit_after_ms=1500)
            deadline = time.monotonic() + 10
            ready = None
            external_ms = None
            while time.monotonic() < deadline:
                ev = read_events(log)
                rs = [e for e in ev if e.get("type") == "app.ready"]
                if rs:
                    ready = rs[0]
                    external_ms = (time.monotonic() - started) * 1000.0
                    break
                if proc.poll() is not None:
                    break
                time.sleep(0.002)
            code, _, se = proc_exit(proc, timeout=15)
            ev = read_events(log)
            keys_before = [e for e in ev if e.get("type") == "window.key"
                           and e.get("seq", 0) < (ready or {}).get("seq", 10 ** 9)]
            ok, detail = ready_check([ready] if ready else [], route, "min%02d" % i)
            ok = ok and code == 0 and len(keys_before) == 1 \
                and keys_before[0].get("window") == "w2" \
                and keys_before[0].get("payload", {}).get("appActive") is True \
                and keys_before[0].get("docKey") == keyof(root / "乙/记录.md")
            startup_results.append(add(route + ".minimal_startup_%d" % i, ok,
                detail + " exit=%d pre_ready_key=%s stderr=%s" % (
                    code, [(e.get("window"), e.get("docKey"), e.get("payload")) for e in keys_before],
                    se.strip()[:100])))
            d["exit_codes"].append(code)
            if ready and ready.get("payload", {}).get("t_ready_ms") is not None:
                d["self_t_ready_ms"].append(ready["payload"]["t_ready_ms"])
            d["external_ms"].append(round(external_ms, 2) if external_ms is not None else None)
            d["ready_payloads"].append(ready.get("payload") if ready else None)
            d["pre_ready_keys"].append(
                [(e.get("window"), e.get("docKey"), e.get("payload")) for e in keys_before])
        operable = sum(1 for p in d["ready_payloads"]
                       if p and p.get("pagesReady") == 2 and p.get("keyWindow") == "w2"
                       and p.get("appActive") is True)
        valid = sum(1 for x in d["external_ms"] if x is not None)
        summary_ok = d["n"] == 3 and valid == 3 and operable == 3 \
            and all(c == 0 for c in d["exit_codes"])
        startup_results.append(add(route + ".startup_operable_n3", summary_ok,
            "n=3 valid=%d exit0=%d operable=%d/3 external_ms=%s" % (
                valid, sum(1 for c in d["exit_codes"] if c == 0), operable,
                d["external_ms"])))
        startup_raw[route] = d
    (HERE / "11-startup-raw.json").write_text(
        san(json.dumps(startup_raw, ensure_ascii=False, indent=2, sort_keys=True)) + "\n",
        encoding="utf-8")
    (HERE / "10-startup-assertions.txt").write_text("\n".join(startup_results) + "\n",
                                                     encoding="utf-8")
    lines += startup_results + [""]

    # 2. 完整场景 + 跨路线归一化事件对照
    lines.append("## 2. 完整场景（每路线 1 次）与跨路线归一化事件对照")
    full_drive = {
        "defaultDelayMs": 150,
        "steps": [
            {"step": "focus", "window": "w1"},
            {"step": "select", "window": "w1", "kind": "cell", "r": 1, "c": 1},
            {"step": "cell", "window": "w1", "r": 0, "c": 0, "value": "121.5"},
            {"step": "focusNote", "window": "w1"},
            {"step": "key", "window": "w1", "text": "q"},
            {"step": "select", "window": "w1", "kind": "note", "start": 0, "end": 4},
            {"step": "ime", "window": "w1", "marked": "zhong", "commit": "中"},
            {"step": "focus", "window": "w2"},
            {"step": "cell", "window": "w2", "r": 0, "c": 1, "value": "232.5"},
            {"step": "command", "window": "w2", "name": "save", "via": "menu"},
            {"step": "dump"},
            {"step": "focus", "window": "w1"},
            {"step": "command", "window": "w1", "name": "undo", "via": "menu"},
            {"step": "command", "window": "w1", "name": "save", "via": "key"},
            {"step": "dump"},
            {"step": "quit"},
        ],
    }
    full_drive_path = TMP_BASE / "drive-full.json"
    full_drive_path.write_text(json.dumps(full_drive, ensure_ascii=False, indent=2))
    root = TMP_BASE / "scenario-shared"
    raw = {}
    scenario_results = []
    for route in ("A", "B"):
        if root.exists():
            shutil.rmtree(root)
        make_fixtures(root)
        before = snapshot(root)
        log = TMP_BASE / ("scenario-%s.jsonl" % route)
        proc, _ = run_app(route, root, "rw1",
                          [root / "甲/记录.md", root / "乙/记录.md"], log,
                          drive=full_drive_path, quit_after_ms=30000)
        code, _, se = proc_exit(proc, timeout=40)
        after = snapshot(root)
        ev = read_events(log)
        ready = [e for e in ev if e.get("type") == "app.ready"]
        ok, detail = ready_check(ready, route, "scenario")
        scenario_results.append(add(route + ".scenario_ready_operable", ok and code == 0,
                                    detail + " exit=%d" % code))
        ready_seq = ready[0].get("seq") if ready else -1
        pre_keys = [e for e in ev if e.get("type") == "window.key"
                    and e.get("seq", 0) < ready_seq]
        scenario_results.append(add(route + ".scenario_pre_ready_window_key",
            len(pre_keys) == 1 and pre_keys[0].get("window") == "w2"
            and pre_keys[0].get("docKey") == keyof(root / "乙/记录.md")
            and pre_keys[0].get("payload") == {"appActive": True},
            "pre_ready_window.key=%s" % json.dumps(
                [(e.get("seq"), e.get("window"), e.get("docKey"), e.get("payload"))
                 for e in pre_keys], ensure_ascii=False)))
        routed = [(e.get("window"), e.get("payload", {}).get("name"),
                   e.get("payload", {}).get("keyWindow")) for e in ev
                  if e.get("type") == "command.routed"]
        scenario_results.append(add(route + ".scenario_routes_and_files",
            routed == [("w2", "save", "w2"), ("w1", "undo", "w1"), ("w1", "save", "w1")]
            and before["甲"][0] != after["甲"][0] and before["乙"][0] != after["乙"][0]
            and before["丙"][0] == after["丙"][0],
            "routed=%s 甲_changed=%s 乙_changed=%s 丙_unchanged=%s" % (
                routed, before["甲"][0] != after["甲"][0], before["乙"][0] != after["乙"][0],
                before["丙"][0] == after["丙"][0])))
        focus = [e for e in ev if e.get("type") == "window.focus_request"]
        scenario_results.append(add(route + ".focus",
            len(focus) == 3 and all(e.get("payload", {}).get("ok") is True
                                    and e.get("payload", {}).get("appActive") is True for e in focus),
            "focus_requests=%s" % json.dumps([e.get("payload") for e in focus], ensure_ascii=False)))
        keyev = [(e.get("window"), e.get("payload", {}).get("appActive")) for e in ev
                 if e.get("type") == "window.key"]
        scenario_results.append(add(route + ".window.key",
            keyev == [("w2", True), ("w1", True), ("w2", True), ("w1", True)],
            "window.key=%s" % keyev))
        scenario_results.append(add(route + ".no_reject",
            not any(e.get("type") == "command.rejected" for e in ev),
            "rejected=%s" % [e.get("payload") for e in ev if e.get("type") == "command.rejected"]))
        sel = [e.get("payload", {}).get("kind") for e in ev if e.get("type") == "selection.changed"]
        scenario_results.append(add(route + ".selection",
            "cell" in sel and "note" in sel, "selection kinds=%s" % sorted(set(sel))))
        marked_idx = [i for i, e in enumerate(ev) if e.get("type") == "ime.marked"]
        commit_idx = [i for i, e in enumerate(ev) if e.get("type") == "ime.committed"]
        between = ev[marked_idx[0]:commit_idx[0]] if marked_idx and commit_idx else []
        scenario_results.append(add(route + ".ime.composition_silent",
            bool(marked_idx) and bool(commit_idx)
            and not any(e.get("type") in ("edit.applied", "commit.done", "command.routed")
                        for e in between),
            "marked=%d committed=%d between_types=%s" % (
                len(marked_idx), len(commit_idx), [e.get("type") for e in between])))
        scenario_results.append(add(route + ".ime.committed_text",
            any("中" in (e.get("payload", {}).get("text") or "") for e in ev
                if e.get("type") == "ime.committed"), ""))
        ds = dumps(ev)
        first = ds[0] if ds else []
        final = ds[-1] if len(ds) > 1 else []
        w1_first, w2_first = state_by_window(first, "w1"), state_by_window(first, "w2")
        w1_final, w2_final = state_by_window(final, "w1"), state_by_window(final, "w2")
        scenario_results.append(add(route + ".draft_isolation",
            bool(w1_first) and bool(w2_first)
            and w1_first.get("committed") is False and w2_first.get("committed") is True
            and w1_first["cells"][0][0] == "121.5" and w2_first["cells"][0][1] == "232.5",
            "first_dump w1_committed=%s w2_committed=%s" % (
                w1_first.get("committed") if w1_first else None,
                w2_first.get("committed") if w2_first else None)))
        scenario_results.append(add(route + ".final_state",
            bool(w1_final) and bool(w2_final)
            and w1_final.get("committed") is True and w2_final.get("committed") is True
            and w1_final["cells"][0][0] == "121.5" and w2_final["cells"][0][1] == "232.5"
            and w1_final.get("note") == NOTES["甲"] + "q"
            and w2_final.get("note") == NOTES["乙"],
            "w1_note=%r w2_note=%r" % (
                w1_final.get("note") if w1_final else None,
                w2_final.get("note") if w2_final else None)))
        scenario_results.append(add(route + ".files",
            before["甲"][0] != after["甲"][0] and before["乙"][0] != after["乙"][0]
            and before["丙"][0] == after["丙"][0],
            "changed甲=%s changed乙=%s 丙_unchanged=%s" % (
                before["甲"][0] != after["甲"][0], before["乙"][0] != after["乙"][0],
                before["丙"][0] == after["丙"][0])))
        plines = ["route=%s exit=%d" % (route, code), "root=<TMP>/scenario-shared", "",
                  "## 文件散列（运行前 -> 运行后）"]
        for tag in ("甲", "乙", "丙"):
            b, a = before[tag], after[tag]
            plines.append("%s before=%s(%d) after=%s(%d) changed=%s"
                          % (tag, b[0], b[1], a[0], a[1], b[0] != a[0]))
        plines += ["", "## 事件（%d 条）" % len(ev)]
        for e in ev:
            plines.append("%s\t%s\t%s\t%s\t%s" % (
                e.get("seq"), e.get("t_mono_ms"), e.get("type"), e.get("window"),
                json.dumps(e.get("payload"), ensure_ascii=False, sort_keys=True)))
        plines += ["", "## 断言"] + [
            x for x in scenario_results if ("\t" + route + ".") in x
        ] + ["", "## stderr", se.strip() or "(空)"]
        (HERE / ("1%d-scenario-route-%s.txt" % (3 if route == "A" else 4, route))).write_text(
            san("\n".join(plines) + "\n"), encoding="utf-8")
        raw[route] = {"exit": code, "events": ev, "root": root}
    norm_a, norm_b = norm(raw["A"]["events"], root), norm(raw["B"]["events"], root)
    same = json.dumps(norm_a, ensure_ascii=False, sort_keys=True) == \
        json.dumps(norm_b, ensure_ascii=False, sort_keys=True)
    scenario_results.append(add("cross_route.normalized_events_equal",
        same and len(norm_a) == 34 and len(norm_b) == 34,
        "events A=%d B=%d equal=%s type_seq_A=%s type_seq_B=%s" % (
            len(norm_a), len(norm_b), same,
            [e["type"] for e in norm_a], [e["type"] for e in norm_b])))
    scenario_results.append(add("cross_route.app_ready_equal",
        norm_a[6]["type"] == "window.key" and norm_b[6]["type"] == "window.key"
        and norm_a[7]["type"] == "app.ready" and norm_b[7]["type"] == "app.ready"
        and norm_a[7] == norm_b[7],
        "A[7]=%s B[7]=%s" % (json.dumps(norm_a[7], ensure_ascii=False, sort_keys=True),
                             json.dumps(norm_b[7], ensure_ascii=False, sort_keys=True))))
    (HERE / "12-scenario-assertions.txt").write_text("\n".join(scenario_results) + "\n",
                                                     encoding="utf-8")
    (HERE / "15-cross-route-compare.txt").write_text(san(
        "归一化事件数 A=%d B=%d\n归一化事件序列完全相同: %s\n" % (
            len(norm_a), len(norm_b), same)), encoding="utf-8")
    lines += scenario_results + [""]

    # 3. 离线沙箱
    lines.append("## 3. 离线沙箱（每路线 1 次）")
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

    threading.Thread(target=accept_loop, daemon=True).start()
    probe = ("import socket,sys\n"
             "try:\n"
             " s=socket.create_connection(('127.0.0.1',int(sys.argv[1])),2); s.close(); print('CONNECT_OK')\n"
             "except Exception as e:\n"
             " print('CONNECT_FAIL', type(e).__name__, e)\n")
    outside = subprocess.run([sys.executable, "-c", probe, str(port)],
                             capture_output=True, text=True, timeout=10)
    inside = subprocess.run(["sandbox-exec", "-p", SANDBOX_PROFILE, sys.executable, "-c",
                             probe, str(port)], capture_output=True, text=True, timeout=10)
    stop.set()
    srv.close()
    offline_results = []
    offline_results.append(add("control.outside_connect_ok",
        outside.returncode == 0 and "CONNECT_OK" in outside.stdout, outside.stdout.strip()))
    offline_results.append(add("control.inside_blocked",
        inside.returncode == 0 and "CONNECT_FAIL" in inside.stdout, inside.stdout.strip()))
    off_drive = {
        "defaultDelayMs": 120,
        "steps": [
            {"step": "focus", "window": "w1"},
            {"step": "cell", "window": "w1", "r": 0, "c": 0, "value": "191.5"},
            {"step": "command", "window": "w1", "name": "save", "via": "menu"},
            {"step": "focus", "window": "w2"},
            {"step": "cell", "window": "w2", "r": 0, "c": 1, "value": "292.5"},
            {"step": "command", "window": "w2", "name": "save", "via": "key"},
            {"step": "dump"},
            {"step": "quit"},
        ],
    }
    off_drive_path = TMP_BASE / "drive-offline.json"
    off_drive_path.write_text(json.dumps(off_drive, ensure_ascii=False, indent=2))
    for route in ("A", "B"):
        root = TMP_BASE / ("offline-" + route)
        make_fixtures(root)
        before = snapshot(root)
        log = TMP_BASE / ("offline-%s.jsonl" % route)
        proc, _ = run_app(route, root, "ro1",
                          [root / "甲/记录.md", root / "乙/记录.md"], log,
                          drive=off_drive_path, quit_after_ms=30000, sandbox=True)
        code, _, se = proc_exit(proc, timeout=40)
        after = snapshot(root)
        ev = read_events(log)
        ready = [e for e in ev if e.get("type") == "app.ready"]
        ok, detail = ready_check(ready, route, "offline")
        offline_results.append(add(route + ".offline_ready_operable", ok and code == 0,
                                   detail + " exit=%d stderr=%s" % (code, se.strip()[:100])))
        edits = [(e.get("window"), e.get("payload", {}).get("op")) for e in ev
                 if e.get("type") == "edit.applied"]
        routed = [(e.get("window"), e.get("payload", {}).get("name"),
                   e.get("payload", {}).get("via")) for e in ev
                  if e.get("type") == "command.routed"]
        commits = [e.get("window") for e in ev if e.get("type") == "commit.done"]
        rejects = [e for e in ev if e.get("type") == "command.rejected"]
        offline_results.append(add(route + ".offline_edit_save",
            edits == [("w1", "setCell"), ("w2", "setCell")]
            and routed == [("w1", "save", "menu"), ("w2", "save", "key")]
            and commits == ["w1", "w2"] and not rejects,
            "edits=%s routed=%s commits=%s rejects=%d" % (
                edits, routed, commits, len(rejects))))
        stray = [str(p.relative_to(root)) for p in root.rglob("*")
                 if p.is_file() and not str(p.relative_to(root)).startswith(".adr01/")
                 and (".adr01-tmp" in p.name or p.name.startswith("."))]
        offline_results.append(add(route + ".offline_files_and_no_tmp",
            before["甲"][0] != after["甲"][0] and before["乙"][0] != after["乙"][0]
            and before["丙"][0] == after["丙"][0] and not stray,
            "甲_changed=%s 乙_changed=%s 丙_unchanged=%s stray=%s" % (
                before["甲"][0] != after["甲"][0], before["乙"][0] != after["乙"][0],
                before["丙"][0] == after["丙"][0], stray)))
        plines = ["route=%s exit=%d" % (route, code), "root=<TMP>/offline-%s" % route, "",
                  "## 事件（%d 条）" % len(ev)]
        for e in ev:
            plines.append("%s\t%s\t%s\t%s\t%s" % (
                e.get("seq"), e.get("t_mono_ms"), e.get("type"), e.get("window"),
                json.dumps(e.get("payload"), ensure_ascii=False, sort_keys=True)))
        plines += ["", "## stderr", se.strip() or "(空)"]
        (HERE / ("1%d-offline-route-%s.txt" % (7 if route == "A" else 8, route))).write_text(
            san("\n".join(plines) + "\n"), encoding="utf-8")
    (HERE / "16-offline-assertions.txt").write_text("\n".join(offline_results) + "\n",
                                                    encoding="utf-8")
    lines += offline_results + [""]

    # 4. 汇总
    npass = sum(1 for ok, _, _ in results if ok)
    nfail = sum(1 for ok, _, _ in results if not ok)
    lines += ["## 断言汇总", "%d PASS / %d FAIL" % (npass, nfail),
              "", "未纳入本轮 gate（后续稳定性 backlog）：N=30、5 次关窗重开、双实例四窗、SIGKILL 崩溃恢复、内存 N=30、权重复算。"]
    (HERE / "19-smoke-summary.txt").write_text(san("\n".join(lines) + "\n"), encoding="utf-8")
    (HERE / "20-smoke-results.json").write_text(
        san(json.dumps({"pass": npass, "fail": nfail,
                        "results": [{"ok": ok, "name": n, "detail": d} for ok, n, d in results]},
                       ensure_ascii=False, indent=2, sort_keys=True)) + "\n",
        encoding="utf-8")
    for ok, n, d in results:
        print("%s\t%s\t%s" % ("PASS" if ok else "FAIL", n, d))
    print("TOTAL PASS=%d FAIL=%d" % (npass, nfail))
    return 0 if nfail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
