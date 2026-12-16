#!/usr/bin/env python3
"""MAC-01-review-01 独立比对工具（验收员自写，不复用施工或 BASE-01 的比对脚本）。

用法:
    python3 mac01r_compare.py <快照目录> <恢复目录> <工作副本仓库根>

逐项核对:
  1) 归档整体 SHA-256（自算）与 snapshot.sha256 记录是否一致
  2) 归档成员审计：路径穿越、绝对路径、链接、非常规文件、setuid/setgid、uid/gid
  3) 恢复目录 vs manifest-detail.tsv：路径全集、数量、SHA-256、权限位、大小
  4) 恢复目录 vs manifest-sha256.txt（shasum -c 等价，逐行自算）
  5) 恢复目录中 mac/*.swift vs 工作副本同名文件 SHA-256
  6) 恢复目录中未在清单内的多余文件、未解释差异
退出码 0 = 全部一致；1 = 有差异。
"""
import hashlib
import os
import stat
import sys
import tarfile
from pathlib import Path


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    snap = Path(sys.argv[1]).resolve()
    restore = Path(sys.argv[2]).resolve()
    repo = Path(sys.argv[3]).resolve()
    problems = []

    archive = snap / "source-snapshot.tar.gz"
    recorded = (snap / "snapshot.sha256").read_text(encoding="utf-8").split()[0]
    actual = sha256_file(archive)
    print("archive_sha256_recorded:", recorded)
    print("archive_sha256_actual  :", actual)
    if recorded != actual:
        problems.append("archive sha256 mismatch")

    # 2) 成员审计
    bad_members = []
    member_count = 0
    file_members = 0
    dir_members = 0
    uid_gid_nonzero = 0
    pax_extra = set()
    with tarfile.open(archive, "r:gz") as tar:
        for m in tar.getmembers():
            member_count += 1
            if m.isfile():
                file_members += 1
            elif m.isdir():
                dir_members += 1
            if m.name.startswith("/") or ".." in m.name.split("/") or "\x00" in m.name:
                bad_members.append(("unsafe-path", m.name))
            if m.issym() or m.islnk():
                bad_members.append(("link", m.name))
            if not (m.isfile() or m.isdir()):
                bad_members.append(("non-regular", m.name))
            if m.mode & (stat.S_ISUID | stat.S_ISGID):
                bad_members.append(("setuid-setgid", m.name))
            if m.uid != 0 or m.gid != 0:
                uid_gid_nonzero += 1
            if m.pax_headers:
                pax_extra.update(m.pax_headers.keys())
    print("members_total:", member_count, "files:", file_members, "dirs:", dir_members)
    print("bad_members:", len(bad_members), bad_members[:5])
    print("members_with_nonzero_uid_or_gid:", uid_gid_nonzero)
    print("pax_header_keys:", sorted(pax_extra))
    if bad_members:
        problems.append("archive member audit failed")

    # 3) manifest-detail.tsv
    rows = []
    with open(snap / "manifest-detail.tsv", encoding="utf-8") as fh:
        next(fh)
        for line in fh:
            path, digest, mode, size, _mtime = line.rstrip("\n").split("\t")
            rows.append((path, digest, int(mode, 8), int(size)))
    listed = {r[0] for r in rows}

    got = {}
    for root, dirs, files in os.walk(restore):
        for name in files:
            full = Path(root) / name
            rel = str(full.relative_to(restore))
            st = full.lstat()
            got[rel] = (sha256_file(full), stat.S_IMODE(st.st_mode), st.st_size)
    symlinks = []
    for root, dirs, files in os.walk(restore):
        for name in dirs + files:
            full = Path(root) / name
            if full.is_symlink():
                symlinks.append(str(full.relative_to(restore)))
    print("restored_files:", len(got), "listed_files:", len(listed))
    print("restored_symlinks:", len(symlinks), symlinks[:5])

    missing = sorted(listed - set(got))
    extra = sorted(set(got) - listed)
    mismatch = []
    for path, digest, mode, size in rows:
        if path in got:
            d, m, s = got[path]
            if d != digest or m != mode or s != size:
                mismatch.append((path, digest, d, f"{mode:04o}", f"{m:04o}", size, s))
    print("missing:", len(missing), missing[:5])
    print("extra:", len(extra), extra[:5])
    print("hash_mode_size_mismatch:", len(mismatch))
    for row in mismatch[:10]:
        print("  MISMATCH", row)
    if missing or extra or mismatch:
        problems.append("restored tree differs from manifest-detail.tsv")

    # 4) manifest-sha256.txt 逐行自算
    lines = [l.rstrip("\n") for l in open(snap / "manifest-sha256.txt", encoding="utf-8") if l.strip()]
    checked = 0
    bad = []
    for line in lines:
        digest, rel = line.split("  ", 1)
        full = restore / rel
        if not full.is_file():
            bad.append((rel, "missing"))
            continue
        if sha256_file(full) != digest:
            bad.append((rel, "sha256 differs"))
        checked += 1
    print("manifest_sha256_lines:", len(lines), "checked:", checked, "bad:", len(bad), bad[:5])
    if bad or len(lines) != len(rows):
        problems.append("manifest-sha256.txt check failed")

    # 5) mac/*.swift vs 工作副本
    mac_restore = sorted(p.name for p in (restore / "mac").glob("*.swift"))
    diffs = []
    same = 0
    for name in mac_restore:
        a = restore / "mac" / name
        b = repo / "mac" / name
        if not b.is_file():
            diffs.append((name, "workcopy missing"))
            continue
        if sha256_file(a) == sha256_file(b):
            same += 1
        else:
            diffs.append((name, "sha256 differs from workcopy"))
    print("mac_swift_in_restore:", len(mac_restore), "identical_to_workcopy:", same, "diffs:", diffs)
    if diffs:
        problems.append("restored mac sources differ from work copy")

    # 6) 权限位分布
    modes = {}
    for rel, (_d, m, _s) in got.items():
        modes[f"{m:04o}"] = modes.get(f"{m:04o}", 0) + 1
    print("mode_distribution:", dict(sorted(modes.items())))

    print("RESULT:", "ALL CONSISTENT" if not problems else "PROBLEMS: " + "; ".join(problems))
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
