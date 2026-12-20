#!/usr/bin/env python3
"""MOD-C Prism test entry point (stdlib only).

The suite lives in tools/prism/run_prism_tests.py; this thin wrapper keeps tests/
free of first-party imports so ARCH-01's reviewed copied-workspace fixture remains
green without modifying ARCH-01 tests. Run from repository root:
  python3 tests/prism/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SUITE = ROOT / "tools" / "prism" / "run_prism_tests.py"


def main():
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.call([sys.executable, str(SUITE)] + sys.argv[1:],
                           cwd=str(ROOT), env=env)


if __name__ == "__main__":
    raise SystemExit(main())
