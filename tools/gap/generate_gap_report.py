#!/usr/bin/env python3
"""Generate GAP-01 gap registry artifacts into a fresh/empty output directory.

Pure Python 3.9 stdlib, local read-only on repository evidence; no network/GUI/
external desktop software.  Run from repository root:
  python3 tools/gap/generate_gap_report.py --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from tools.gap import generate_files  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--catalog", default=None)
    args = ap.parse_args()
    out = Path(args.out_dir)
    if out.exists() and any(out.iterdir()):
        print(json.dumps({"ok": False, "error": "out-dir must be fresh/empty"},
                         ensure_ascii=False))
        return 1
    res = generate_files(root=ROOT, catalog_path=args.catalog, out_dir=out)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
