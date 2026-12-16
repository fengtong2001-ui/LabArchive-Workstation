#!/usr/bin/env python3
"""Reviewer-owned helpers for ADR-01 independent acceptance. Never imports builder test code."""
import hashlib
import json
import os
import plistlib
import re
import signal
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
BUILD = ROOT / "构建/工作站-M0/ADR-01/ADR-01-review-01"
APPS = {
    "A": BUILD / "Adr01RouteA.app/Contents/MacOS/Adr01RouteA",
    "B": BUILD / "Adr01RouteB.app/Contents/MacOS/Adr01RouteB",
}
TEMP_BASE = Path("/tmp/adr01-review-01")
SANDBOX_PROFILE = "(version 1)(allow default)(deny network*)"
HOME = str(Path.home())
TMPDIR = os.environ.get("TMPDIR", "/tmp")


def san(text):
    text = str(text)
    text = text.replace(str(ROOT), "<REPO>")
    text = text.replace(HOME, "<HOME>")
    text = text.replace(str(TEMP_BASE), "<TMP>")
    text = text.replace(TMPDIR, "<TMPDIR>")
    text = re.sub(r"/Users/[^/\s\"')]+", "<USERDIR>", text)
    text = re.sub(r"/var/folders/[^/\s\"')]+/[^/\s\"')]+/T", "<TMPDIR>", text)
    return text


def write(name, text):
    p = HERE / name
    p.write_text(san(text), encoding="utf-8")
    return p


def sha256_file(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def fresh_root(name):
    root = TEMP_BASE / name
    if root.exists():
        raise RuntimeError("refuse to reuse existing temp root: " + name)
    root.mkdir(parents=True)
    subprocess.run([sys_exec(), str(HERE / "adr01r_fixtures.py"), str(root)],
                   check=True, capture_output=True, text=True)
    return root


def sys_exec():
    import sys
    return sys.executable


def snapshot(root):
    out = {}
    for tag in ("甲", "乙", "丙"):
        p = Path(root) / tag / "记录.md"
        out[tag] = [sha256_file(p), p.stat().st_size] if p.exists() else None
    return out


def read_events(path):
    events = []
    p = Path(path)
    if not p.exists():
        return events
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return events


def read_events_strict(path):
    events = []
    raw = Path(path).read_text(encoding="utf-8")
    for i, line in enumerate(raw.splitlines()):
        if not line.strip():
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise ValueError("bad event line %d: %s" % (i + 1, e))
    return events


def read_journal(path):
    recs = []
    p = Path(path)
    if not p.exists():
        return recs, False
    text = p.read_text(encoding="utf-8", errors="replace")
    torn = False
    lines = text.split("\n")
    if lines and lines[-1] != "":
        torn = True
        lines = lines[:-1]
    for line in lines:
        if not line.strip():
            continue
        try:
            recs.append(json.loads(line))
        except json.JSONDecodeError:
            torn = True
    return recs, torn


def run_app(route, root, instance, opens, event_log, drive=None, quit_after_ms=30000,
            sandbox=False, env=None):
    cmd = [str(APPS[route]), "--root", str(root), "--instance", instance,
           "--event-log", str(event_log)]
    for o in opens:
        cmd += ["--open", str(o)]
    if drive:
        cmd += ["--drive", str(drive)]
    if quit_after_ms:
        cmd += ["--quit-after-ms", str(quit_after_ms)]
    if sandbox:
        cmd = ["sandbox-exec", "-p", SANDBOX_PROFILE] + cmd
    started = time.monotonic()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=env or os.environ.copy())
    return proc, started


def proc_exit(proc, timeout=40):
    try:
        out, err = proc.communicate(timeout=timeout)
        return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
        return -9, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def wait_for_type(log, event_type, timeout=15.0, start_index=0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ev = read_events(log)
        for e in ev[start_index:]:
            if e.get("type") == event_type:
                return time.monotonic(), e, len(ev)
        time.sleep(0.003)
    return None, None, len(read_events(log))


def dumps(events):
    out = []
    for e in events:
        if e.get("type") == "host.note" and isinstance(e.get("payload"), dict) \
                and e["payload"].get("kind") == "dump":
            out.append(e["payload"].get("state") or [])
    return out


def state_by_window(states, label):
    for s in states:
        if isinstance(s, dict) and s.get("window") == label:
            return s
    return None


def results_text(results):
    return "\n".join("%s\t%s\t%s" % ("PASS" if ok else "FAIL", name, detail)
                     for ok, name, detail in results)


def add(results, name, ok, detail=""):
    results.append((bool(ok), name, san(detail)))
    return bool(ok)


def residue_snapshot():
    home = Path(HOME)
    dirs = {}
    for rel in ["Library/WebKit/local.adr01.routeA", "Library/WebKit/local.adr01.routeB",
                "Library/Caches/local.adr01.routeA", "Library/Caches/local.adr01.routeB",
                "Library/Saved Application State/local.adr01.routeA.savedState",
                "Library/Saved Application State/local.adr01.routeB.savedState"]:
        dirs[rel] = (home / rel).exists()
    tmp = Path(TMPDIR)
    entries = []
    for n in sorted(os.listdir(tmp)):
        if "adr01" in n.lower():
            p = tmp / n
            try:
                m = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(p.stat().st_mtime))
            except OSError:
                m = "?"
            entries.append({"name": n, "latest_mtime": m})
    procs = []
    r = subprocess.run(["pgrep", "-fl", "Adr01Route"], capture_output=True, text=True)
    if r.returncode == 0:
        procs = [l for l in r.stdout.splitlines() if "Adr01Route" in l]
    return {"dirs": dirs, "tmp_adr01": entries, "procs": [san(x) for x in procs]}


def session_lock_state():
    root = plistlib.loads(subprocess.run(["ioreg", "-n", "Root", "-d1", "-a"],
                                         capture_output=True).stdout)
    d = {"IOConsoleLocked": root.get("IOConsoleLocked")}
    users = root.get("IOConsoleUsers", [])
    if users:
        u = users[0]
        d["CGSSessionScreenIsLocked"] = u.get("CGSSessionScreenIsLocked")
        d["kCGSSessionOnConsoleKey"] = u.get("kCGSSessionOnConsoleKey")
        d["kCGSSessionSecureInputPID"] = u.get("kCGSSessionSecureInputPID")
        if u.get("CGSSessionScreenLockedTime"):
            d["locked_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z",
                                           time.localtime(u["CGSSessionScreenLockedTime"]))
    d["managername"] = subprocess.run(["launchctl", "managername"],
                                      capture_output=True, text=True).stdout.strip()
    return d
