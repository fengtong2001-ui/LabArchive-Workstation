#!/usr/bin/env python3
"""BASE-01-review-01 独立验收工具（自写，不调用施工脚本）。

子命令:
  audit-archive <archive.tar.gz>
      枚举归档成员，检查路径安全、链接、非常规文件、setuid/setgid、属主归零。
  cross-manifest <snapshot-dir> <baseline.json>
      manifest-sha256.txt 与 manifest-detail.tsv 交叉比对；并与立项日 baseline.json 比较。
  compare <dirA> <dirB> [--allow-extra PREFIX ...] [--expect-missing N]
      逐文件比对两个目录的路径全集、数量、SHA-256、权限位、大小；另报符号链接与目录结构差异。
"""
import hashlib
import json
import os
import stat
import sys
import tarfile
from pathlib import Path


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def walk_files(root: Path):
    out = {}
    dirs = []
    links = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        for d in dirnames:
            p = dp / d
            if p.is_symlink():
                links.append(str(p.relative_to(root)))
        for name in filenames:
            p = dp / name
            rel = str(p.relative_to(root)).replace(os.sep, "/")
            st = p.lstat()
            if stat.S_ISLNK(st.st_mode):
                links.append(rel)
                out[rel] = ("SYMLINK", None, None)
            else:
                out[rel] = (sha(p), stat.S_IMODE(st.st_mode), st.st_size)
        if dirpath != str(root):
            dirs.append(str(dp.relative_to(root)).replace(os.sep, "/"))
    return out, sorted(dirs), sorted(links)


def cmd_audit_archive(argv):
    arc = Path(argv[0]).resolve()
    bad = []
    names = []
    with tarfile.open(arc, "r:gz") as tar:
        members = tar.getmembers()
        for m in members:
            names.append(m.name)
            if m.name.startswith("/") or ".." in m.name.split("/") or "\x00" in m.name:
                bad.append(("unsafe-path", m.name))
            if m.issym() or m.islnk():
                bad.append(("link", m.name))
            if not (m.isfile() or m.isdir()):
                bad.append(("non-regular", m.name))
            if m.mode & (stat.S_ISUID | stat.S_ISGID):
                bad.append(("setuid-setgid", m.name))
            if m.uid != 0 or m.gid != 0:
                bad.append(("owner-not-zero", m.name))
            if (m.uname or "") != "" or (m.gname or "") != "":
                bad.append(("owner-name-present", m.name))
    files = [n for n in names if not n.endswith("/")]
    print("archive:", arc.name, arc.stat().st_size, "bytes")
    print("members total:", len(names), "file entries:", len(files))
    print("unique file paths:", len(set(files)))
    print("problems:", len(bad))
    for kind, n in bad[:50]:
        print("  PROBLEM", kind, n)
    return 1 if bad else 0


def cmd_cross_manifest(argv):
    snap = Path(argv[0]).resolve()
    base = Path(argv[1]).resolve()
    sha_rows = []
    for line in (snap / "manifest-sha256.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, path = line.split("  ", 1)
        sha_rows.append((path, digest))
    det_rows = []
    lines = (snap / "manifest-detail.tsv").read_text(encoding="utf-8").splitlines()
    for line in lines[1:]:
        path, digest, mode, size, _mtime = line.split("\t")
        det_rows.append((path, digest, int(mode, 8), int(size)))
    s1 = {p: d for p, d in sha_rows}
    s2 = {p: (d, m, sz) for p, d, m, sz in det_rows}
    print("manifest-sha256 rows:", len(sha_rows), "unique:", len(s1))
    print("manifest-detail rows:", len(det_rows), "unique:", len(s2))
    only_sha = sorted(set(s1) - set(s2))
    only_det = sorted(set(s2) - set(s1))
    diff_hash = sorted(p for p in set(s1) & set(s2) if s1[p] != s2[p][0])
    print("only in sha256 manifest:", len(only_sha), only_sha[:10])
    print("only in detail manifest:", len(only_det), only_det[:10])
    print("hash disagreements between manifests:", len(diff_hash), diff_hash[:10])
    ok = not (only_sha or only_det or diff_hash)

    baseline = json.loads(base.read_text(encoding="utf-8"))
    print("baseline.json entries:", len(baseline))
    in_base = sorted(p for p in s2 if p in baseline)
    not_in_base = sorted(p for p in s2 if p not in baseline)
    base_missing = sorted(p for p in baseline if p not in s2)
    hash_diff = sorted(p for p in in_base if s2[p][0] != baseline[p])
    print("manifest paths in baseline:", len(in_base))
    print("manifest paths NOT in baseline:", len(not_in_base))
    for p in not_in_base:
        print("  ROOT-LEVEL", p)
    print("baseline paths missing from manifest:", len(base_missing), base_missing[:10])
    print("hash differences vs baseline:", len(hash_diff), hash_diff[:10])
    if not in_base or base_missing or hash_diff:
        ok = False
    print("CROSS-MANIFEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


def cmd_compare(argv):
    a = Path(argv[0]).resolve()
    b = Path(argv[1]).resolve()
    allow = []
    if "--allow-extra" in argv:
        allow = argv[argv.index("--allow-extra") + 1:]
    fa, da, la = walk_files(a)
    fb, db, lb = walk_files(b)
    only_a = sorted(set(fa) - set(fb))
    only_b = sorted(set(fb) - set(fa))
    unexp_b = sorted(p for p in only_b if not any(p.startswith(x) for x in allow))
    allowed_b = sorted(p for p in only_b if any(p.startswith(x) for x in allow))
    mism = []
    for p in sorted(set(fa) & set(fb)):
        ha, ma, sa = fa[p]
        hb, mb, sb = fb[p]
        if ha != hb or ma != mb or sa != sb:
            mism.append((p, ha, hb, "%04o" % ma, "%04o" % mb, sa, sb))
    dirs_only_a = sorted(set(da) - set(db))
    dirs_only_b = sorted(set(db) - set(da))
    print("A:", a.name, "files", len(fa), "dirs", len(da), "symlinks", len(la))
    print("B:", b.name, "files", len(fb), "dirs", len(db), "symlinks", len(lb))
    print("only in A (missing from B):", len(only_a))
    for p in only_a[:50]:
        print("  ONLY-A", p)
    print("only in B (extra):", len(only_b), "unexplained:", len(unexp_b), "allowed:", len(allowed_b))
    for p in unexp_b[:50]:
        print("  EXTRA", p)
    for p in allowed_b[:50]:
        print("  ALLOWED", p)
    print("hash/mode/size mismatches:", len(mism))
    for row in mism[:50]:
        print("  MISMATCH", row)
    print("dirs only in A:", len(dirs_only_a), dirs_only_a[:20])
    print("dirs only in B:", len(dirs_only_b), dirs_only_b[:20])
    print("symlinks in A:", len(la), la[:20])
    print("symlinks in B:", len(lb), lb[:20])
    bad = bool(only_a or unexp_b or mism or la or lb or dirs_only_a)
    print("INDEP COMPARE", "OK" if not bad else "DIFFERENCES")
    return 1 if bad else 0


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    cmd = sys.argv[1]
    rest = sys.argv[2:]
    if cmd == "audit-archive":
        return cmd_audit_archive(rest)
    if cmd == "cross-manifest":
        return cmd_cross_manifest(rest)
    if cmd == "compare":
        return cmd_compare(rest)
    print("unknown subcommand", cmd)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
