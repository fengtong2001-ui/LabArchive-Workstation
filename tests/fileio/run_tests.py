#!/usr/bin/env python3
"""IO-01 tests entry point (stdlib only).

Suite implementation lives in tools/fileio/run_fileio_tests.py; this thin wrapper
keeps tests/ free of extra first-party imports so ARCH-01 copied workspace stays green.
Run from repository root:
  python3 tests/fileio/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SUITE = ROOT / "tools" / "fileio" / "run_fileio_tests.py"


def main():
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.call([sys.executable, str(SUITE)] + sys.argv[1:],
                           cwd=str(ROOT), env=env)


if __name__ == "__main__":
    raise SystemExit(main())
