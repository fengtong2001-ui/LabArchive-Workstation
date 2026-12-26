"""Local provider discovery. Never scan a provider outside the open project."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

class CloudError(ValueError):
    """Safe to display without echoing request or server content."""


CONFLICT = re.compile(r"conflicted copy|conflict(?:ed)?[ _-]|冲突|矛盾的副本|\.remote-", re.I)
IGNORE = {".DS_Store", ".git", ".Trash", "__pycache__", ".sync", ".dropbox",
          ".labarchive-sync", ".labarchive_sync", "node_modules", "Thumbs.db", ".env",
          ".svn", ".hg", ".ssh", ".aws", ".cache", ".Spotlight-V100", ".Trashes"}


def providers(home=None):
    home = home or Path.home()
    candidates = [("iCloud Drive", home/"Library/Mobile Documents/com~apple~CloudDocs"),
                  ("Dropbox", home/"Dropbox"), ("OneDrive", home/"OneDrive"),
                  ("Google Drive", home/"Google Drive"), ("坚果云", home/"Nutstore Files")]
    storage = home/"Library/CloudStorage"
    if storage.is_dir():
        candidates.extend((p.name, p) for p in sorted(storage.iterdir()))
    found = {}
    for name, path in candidates:
        if path.is_dir():
            found.setdefault(str(path.resolve()), name)
    return [{"name": name, "path": path} for path, name in found.items()]


def ignored(name):
    return (name in IGNORE or name.startswith(("._", "~$", ".sync-tmp-"))
            or name.endswith((".tmp", ".lock", ".swp", ".part", ".icloud"))
            or name.startswith(".env.") or ".remote-" in name)


_IGNORED_REL_PREFIXES = (".labarchive_workstation/project-store/tx",)


def walk(root):
    root_path = Path(root)
    def fail(error):
        raise error
    for parent, dirs, files in os.walk(root_path, onerror=fail):
        base = Path(parent)
        rel_base = base.relative_to(root_path).as_posix()
        kept_dirs = []
        for d in dirs:
            if ignored(d) or (base / d).is_symlink():
                continue
            rel_d = d if rel_base == "." else f"{rel_base}/{d}"
            if any(rel_d == pref or rel_d.startswith(pref + "/") for pref in _IGNORED_REL_PREFIXES):
                continue
            kept_dirs.append(d)
        dirs[:] = kept_dirs
        for name in files:
            path = base / name
            if not path.is_symlink() and path.is_file():
                yield path


def status(root):
    drives = providers()
    provider = next((d["name"] for d in drives if Path(d["path"]) in (root, *root.parents)), None)
    conflicts, placeholders = [], []
    for p in walk(root):
        rel = p.relative_to(root).as_posix()
        if p.name.endswith(".icloud") or getattr(p.stat(), "st_flags", 0) & 0x40000000:
            placeholders.append(rel)
        if CONFLICT.search(p.name):
            conflicts.append(rel)
    return dict(provider=provider, providers=drives, conflicts=conflicts, placeholders=placeholders)


def hydrate(root, relative):
    if relative not in status(root)["placeholders"]:
        raise CloudError("请选择项目内的 iCloud 占位文件")
    path = root/relative
    if path.name.startswith(".") and path.name.endswith(".icloud"):
        path = path.with_name(path.name[1:-7])
    if path.is_symlink() or root not in path.resolve().parents:
        raise CloudError("路径无效")
    subprocess.run(["/usr/bin/brctl", "download", str(path)], check=True,
                   timeout=15, capture_output=True)
    return {"requested": True}


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024*1024), b""):
            h.update(chunk)
    return h.hexdigest()


def migrate(root, destination):
    parent = Path(destination).resolve()
    target = parent/root.name
    if str(parent) not in {d["path"] for d in providers()} or root in (parent, *parent.parents):
        raise CloudError("请选择项目外的已检测云盘")
    if status(root)["placeholders"]:
        raise CloudError("请先下载占位文件")
    if os.path.lexists(target):
        raise CloudError("同名项目已存在，请勿覆盖")
    def snapshot(folder):
        result = {}
        for path in folder.rglob("*"):
            if path.is_symlink():
                raise CloudError("含符号链接，已停止迁移")
            result[str(path.relative_to(folder))] = None if path.is_dir() else digest(path)
        return result
    before = snapshot(root)
    with tempfile.TemporaryDirectory(dir=parent, prefix=".sync-tmp-") as tmp:
        copy = Path(tmp)/root.name
        shutil.copytree(root, copy, symlinks=True)
        if snapshot(copy) != before or snapshot(root) != before or os.path.lexists(target):
            raise CloudError("项目已变化或 SHA-256 校验失败")
        copy.rename(target)
    return {"path": str(target), "verified": True, "files": sum(v is not None for v in before.values())}


METHODS = ("cloud.detect", "cloud.status", "cloud.hydrate", "cloud.migrate",
           "cloud.webdav.test", "cloud.webdav.configure", "cloud.webdav.preview", "cloud.webdav.sync")


def dispatch(root, method, params):
    from runtime import webdav_sync as dav
    if method == "cloud.detect":
        return {"providers": providers()}
    if not root:
        raise CloudError("请先打开项目")
    root = Path(root).resolve()
    if method == "cloud.status":
        return dict(status(root), webdav=dav.public_config(root))
    if method == "cloud.hydrate":
        return hydrate(root, params.get("path"))
    if method == "cloud.migrate":
        return migrate(root, params["destination"])
    if method == "cloud.webdav.test":
        return dav.test(params)
    if method == "cloud.webdav.configure":
        return dav.configure(root, params)
    return dav.sync(root, params.get("mode", "both"), method.endswith(".preview"), params.get("token"))
