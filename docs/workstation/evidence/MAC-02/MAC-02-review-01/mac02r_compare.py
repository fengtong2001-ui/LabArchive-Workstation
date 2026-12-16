#!/usr/bin/env python3
"""MAC-02-review-01 独立比对工具（验收员自写，不复用施工脚本）。

用法:
    python3 mac02r_compare.py <待比对目录> <快照目录> [--worktree <工作副本根>]

逐项比对：路径全集、数量、SHA-256、权限位、字节数；并统计符号链接与非常规文件。
另把 mac/*.swift 与工作副本逐文件比对 SHA-256。
只读，不修改任何被比对对象。
"""
import hashlib
import os
import stat
import sys
from pathlib import Path


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    args = sys.argv[1:]
    worktree = None
    if "--worktree" in args:
        i = args.index("--worktree")
        worktree = Path(args[i + 1])
        del args[i:i + 2]
    if len(args) != 2:
        print("usage: mac02r_compare.py <tree> <snapshot-dir> [--worktree <root>]")
        return 2
    tree = Path(args[0])
    snap = Path(args[1])

    listed = {}
    with open(snap / "manifest-detail.tsv", encoding="utf-8") as fh:
        next(fh)
        for line in fh:
            path, digest, mode, size, _mtime = line.rstrip("\n").split("\t")
            listed[path] = (digest, int(mode, 8), int(size))

    got = {}
    links = 0
    irregular = 0
    for root, dirs, files in os.walk(tree):
        for name in files:
            p = Path(root) / name
            rel = str(p.relative_to(tree))
            st = p.lstat()
            if stat.S_ISLNK(st.st_mode):
                links += 1
                continue
            if not stat.S_ISREG(st.st_mode):
                irregular += 1
                continue
            got[rel] = (sha256_of(p), stat.S_IMODE(st.st_mode), st.st_size)

    missing = sorted(set(listed) - set(got))
    extra = sorted(set(got) - set(listed))
    mismatch = []
    for path, (digest, mode, size) in sorted(listed.items()):
        if path in got:
            d, m, s = got[path]
            if d != digest or m != mode or s != size:
                mismatch.append((path, digest[:12], d[:12], f"{mode:04o}", f"{m:04o}", size, s))

    print("listed:", len(listed), "found:", len(got))
    print("missing:", len(missing), missing)
    print("extra:", len(extra), extra)
    print("hash/mode/size mismatches:", len(mismatch))
    for row in mismatch:
        print("  MISMATCH", row)
    print("symlinks:", links, "irregular:", irregular)

    modes = {}
    for _p, (_d, m, _s) in got.items():
        modes[f"{m:04o}"] = modes.get(f"{m:04o}", 0) + 1
    print("mode distribution:", sorted(modes.items()))

    ok = not (missing or extra or mismatch or links or irregular)

    if worktree is not None:
        same = 0
        diff = []
        absent = []
        mac_files = sorted(p for p in listed if p.startswith("mac/") and p.endswith(".swift"))
        for rel in mac_files:
            a = tree / rel
            b = worktree / rel
            if not b.is_file():
                absent.append(rel)
                continue
            if sha256_of(a) == sha256_of(b):
                same += 1
            else:
                diff.append(rel)
        print("mac swift files listed:", len(mac_files), "identical to worktree:", same,
              "different:", len(diff), diff, "absent in worktree:", len(absent), absent)
        # 全部 129 个文件与工作副本比对
        all_same = 0
        all_diff = []
        all_absent = []
        for rel in sorted(listed):
            a = tree / rel
            b = worktree / rel
            if not b.is_file():
                all_absent.append(rel)
            elif sha256_of(a) == sha256_of(b):
                all_same += 1
            else:
                all_diff.append(rel)
        print("all listed files identical to worktree:", all_same,
              "different:", len(all_diff), all_diff, "absent:", len(all_absent), all_absent)

    print("COMPARE RESULT:", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
