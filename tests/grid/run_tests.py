#!/usr/bin/env python3
"""MOD-A grid test entry point (stdlib only).

The suite implementation lives in tools/grid/run_grid_tests.py; this thin wrapper
keeps tests/ free of extra first-party imports so the reviewed ARCH-01 copied-workspace
fixture (contracts/core/shell/hosts/tests) stays green without modifying ARCH-01 tests.
Run from repository root:
  python3 tests/grid/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SUITE = ROOT / "tools" / "grid" / "run_grid_tests.py"


def main():
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.call([sys.executable, str(SUITE)] + sys.argv[1:],
                           cwd=str(ROOT), env=env)


if __name__ == "__main__":
    raise SystemExit(main())
