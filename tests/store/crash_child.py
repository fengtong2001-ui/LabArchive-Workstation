#!/usr/bin/env python3
"""Child process helper for STORE-01 T04 crash/restart tests.

Runs in a separate Python process against a sandbox directory and exits abruptly with
os._exit(17) at the requested point, simulating process termination.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from core.project import ProjectStore  # noqa: E402

FIXED_CLOCK = "2026-12-16T10:00:00+08:00"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", required=True, choices=["draft_restart", "commit_crash"])
    ap.add_argument("--sandbox", required=True)
    ap.add_argument("--session", default="sess-1")
    ap.add_argument("--base", default="r1")
    ap.add_argument("--key", default="idem-child")
    ap.add_argument("--stage", default="prepare")
    args = ap.parse_args()
    clock = lambda: FIXED_CLOCK  # noqa: E731
    store = ProjectStore(args.sandbox, clock=clock)
    if args.mode == "draft_restart":
        r1 = store.apply_edit(args.session, args.base, "cmd-confirmed-1",
                              {"op": "appendText", "text": "已确认草稿甲"})
        if not r1.get("ok"):
            print("draft edit 1 failed", r1, file=sys.stderr)
            os._exit(21)
        r2 = store.apply_edit(args.session, args.base, "cmd-confirmed-2",
                              {"op": "appendText", "text": "\n已确认草稿乙"})
        if not r2.get("ok"):
            print("draft edit 2 failed", r2, file=sys.stderr)
            os._exit(22)
        t = store.stage_tentative_edit(args.session, {"op": "appendText", "text": "未确认草稿"})
        if not t.get("ok"):
            print("tentative edit failed", t, file=sys.stderr)
            os._exit(23)
        # Hard process termination: only fsynced confirmed draft edits may survive.
        os._exit(17)
    if args.mode == "commit_crash":
        res = store.commit_session(
            args.session, args.base, args.key,
            crash_at=args.stage,
            crash_cb=lambda stage: os._exit(17),
        )
        # Should not return when crash_at stage is reached.
        print("commit returned unexpectedly", res, file=sys.stderr)
        os._exit(24)


if __name__ == "__main__":
    main()
