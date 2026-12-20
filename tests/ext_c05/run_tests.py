#!/usr/bin/env python3
"""EXT-C05 test entry point (stdlib only, no first-party imports)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SUITE = ROOT / "tools" / "ext_c05" / "run_ext_c05_tests.py"


def main():
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.call([sys.executable, str(SUITE)] + sys.argv[1:],
                           cwd=str(ROOT), env=env)


if __name__ == "__main__":
    raise SystemExit(main())
