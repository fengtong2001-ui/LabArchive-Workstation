#!/usr/bin/env python3
"""DEMO-01 T04 crash child: run the S1 two-artifact confirm transaction and os._exit(17).

Invoked by tools/demo01/run_demo01_tests.py in a fresh synthetic workspace copy.
"""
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
    ap.add_argument("--key", required=True)
    ap.add_argument("--grid-new", required=True)
    ap.add_argument("--doc-new", required=True)
    args = ap.parse_args()
    manager = FileTransactionManager(args.root)
    items = []
    for rel, payload in (("originals/G1.xlsx", args.grid_new),
                         ("originals/report.docx", args.doc_new)):
        snap = manager.read_snapshot(rel)
        if not snap.get("ok"):
            print("snapshot_failed", rel, snap.get("error", {}).get("code"))
            return 2
        items.append({
            "path": rel,
            "data": Path(payload).read_bytes(),
            "expected_fingerprint": snap["snapshot"]["fingerprint"],
        })
    res = manager.commit_batch(items, idempotency_key=args.key,
                               crash_at=args.stage,
                               crash_cb=lambda stage: os._exit(17))
    print("NO_CRASH", res.get("ok"), res.get("error", {}).get("code"))
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
