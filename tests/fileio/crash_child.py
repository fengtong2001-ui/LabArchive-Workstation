#!/usr/bin/env python3
"""IO-01 crash child: run a real file transaction then os._exit(17) at a T04 stage."""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hosts.fileio import FileTransactionManager  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--stage", required=True, choices=["prepare", "replace", "log_confirm"])
    ap.add_argument("--mode", default="single", choices=["single", "multi"])
    ap.add_argument("--target", required=True)
    ap.add_argument("--target2", default="")
    ap.add_argument("--content", default="NEW-CONTENT")
    ap.add_argument("--content2", default="NEW-CONTENT-2")
    ap.add_argument("--key", required=True)
    args = ap.parse_args()
    manager = FileTransactionManager(args.root)
    crash_cb = lambda stage: os._exit(17)  # noqa: E731
    if args.mode == "single":
        res = manager.write_file(args.target, args.content.encode("utf-8"),
                                 idempotency_key=args.key, crash_at=args.stage,
                                 crash_cb=crash_cb)
    else:
        items = [{"path": args.target, "data": args.content.encode("utf-8")},
                 {"path": args.target2, "data": args.content2.encode("utf-8")}]
        res = manager.commit_batch(items, idempotency_key=args.key,
                                   crash_at=args.stage, crash_cb=crash_cb)
    print("NO_CRASH", res.get("ok"), res.get("error", {}).get("code"))
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
