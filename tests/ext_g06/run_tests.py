#!/usr/bin/env python3
"""EXT-G06 slides image crop/table structure tests entry point (stdlib only).

Suite implementation lives in tools/ext_g06/run_ext_g06_tests.py; this thin wrapper
keeps tests/ free of first-party imports so reviewed ARCH-01 copied-workspace
fixtures remain green without modifying existing tests. Run from repository root:
  python3 tests/ext_g06/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SUITE = ROOT / "tools" / "ext_g06" / "run_ext_g06_tests.py"


def main():
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.call([sys.executable, str(SUITE)] + sys.argv[1:],
                           cwd=str(ROOT), env=env)


if __name__ == "__main__":
    raise SystemExit(main())
