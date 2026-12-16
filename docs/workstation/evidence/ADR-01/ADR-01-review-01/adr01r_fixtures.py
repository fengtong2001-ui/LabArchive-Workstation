#!/usr/bin/env python3
"""Independent reviewer fixture generator for ADR-01 (ADR01-DOC 1, synthetic only)."""
import hashlib
import sys
from pathlib import Path

ROWS = 4
COLS = 3
TITLES = {"甲": "评审合成甲", "乙": "评审合成乙", "丙": "评审合成丙"}
NOTES = {"甲": "评审合成本地文档甲。", "乙": "评审同名不同路径文档乙。", "丙": "评审未打开旧数据丙。"}
OFFSET = {"甲": 10.0, "乙": 40.0, "丙": 70.0}


def render(tag: str) -> bytes:
    lines = ["ADR01-DOC 1", "title=" + TITLES[tag], f"rows={ROWS}", f"cols={COLS}"]
    for r in range(ROWS):
        for c in range(COLS):
            v = (r + 1) * 5.0 + (c + 1) + OFFSET[tag]
            lines.append(f"cell={r},{c}={v:.1f}")
    lines.append("note=" + NOTES[tag])
    return ("\n".join(lines) + "\n").encode("utf-8")


def main():
    if len(sys.argv) != 2:
        print("usage: adr01r_fixtures.py <root>", file=sys.stderr)
        return 2
    root = Path(sys.argv[1]).resolve()
    for tag in ("甲", "乙", "丙"):
        d = root / tag
        d.mkdir(parents=True, exist_ok=True)
        data = render(tag)
        p = d / "记录.md"
        p.write_bytes(data)
        print("%s\t%d\t%s" % (tag, len(data), hashlib.sha256(data).hexdigest()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
