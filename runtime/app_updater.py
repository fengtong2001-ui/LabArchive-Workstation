"""macOS stable releases. RPC callers never choose an installation or deletion path."""
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.error
import urllib.request
from urllib.parse import quote, urlsplit
import zipfile

REPO = "fengtong2001-ui/LabArchive-Workstation"
HOSTS = {"api.github.com", "github.com", "objects.githubusercontent.com",
         "release-assets.githubusercontent.com"}
APP_ID = "org.labarchive.workstation"
EXE = "ExperimentArchiveWorkstation"
DEFAULTS = dict(autoCheckOnLaunch=True, skippedVersion="", lastCheckedAt=None, lastKnownVersion="")
LIMIT = 1024 ** 3


class UpdateError(Exception):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code, self.details = code, details


def semver(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v?(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){1,2}", tag):
        raise UpdateError("invalid_version", "版本号不合法")
    return tuple(map(int, tag.lstrip("v").split("."))) + ((0,) if tag.count(".") == 1 else ())


def checked_url(url, base=""):
    parsed = urlsplit(url)
    if not parsed.username and not parsed.password and "\\" not in url and "@" not in parsed.netloc:
        if base:
            if (parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1")
                    and parsed.netloc == urlsplit(base).netloc):
                return url
        elif parsed.scheme == "https" and parsed.netloc in HOSTS:
            return url
    raise UpdateError("url_denied", "更新地址不在允许列表中")


class Redirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, base):
        self.base = base

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            return super().redirect_request(req, fp, code, msg, headers, checked_url(newurl, self.base))
        except Exception:
            fp.close()
            raise


def scan_zip(path):
    seen = set()
    with zipfile.ZipFile(path) as archive:
        if len(archive.infolist()) > 100000 or sum(i.file_size for i in archive.infolist()) > 4 * LIMIT:
            raise UpdateError("unsafe_zip", "更新包过大")
        for i in archive.infolist():
            name = i.orig_filename.rstrip("/")
            key = unicodedata.normalize("NFC", name).casefold()
            if (any(p in ("", ".", "..") for p in name.split("/")) or key in seen
                    or any(c in name for c in "\\:\0") or "jdk-21" in key
                    or stat.S_IFMT(i.external_attr >> 16) not in (0, stat.S_IFDIR, stat.S_IFREG)
                    or i.orig_filename.startswith("/")):
                raise UpdateError("unsafe_zip", "更新包含不安全路径或链接")
            # Also verify the local header name before handing off to a different ZIP reader.
            with archive.open(i):
                pass
            seen.add(key)


def validate_app(app, version, unsigned=False):
    try:
        info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
        binary = app / "Contents/MacOS" / EXE
        if (app.is_symlink() or app.suffix != ".app" or info["CFBundleIdentifier"] != APP_ID
                or info["CFBundleExecutable"] != EXE or not binary.is_file()
                or not os.access(binary, os.X_OK)
                or semver(info["CFBundleShortVersionString"]) != semver(version)
                or not str(info["CFBundleVersion"]).isdigit()):
            raise ValueError
    except (OSError, KeyError, ValueError, plistlib.InvalidFileException):
        raise UpdateError("invalid_app", "应用结构、标识或版本不匹配") from None
    if not unsigned and subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)],
                                       capture_output=True, timeout=120).returncode:
        raise UpdateError("signature_invalid", "应用签名验证失败")


# Both directories are siblings on the target volume. RENAME_SWAP leaves no gap
# at the launch path, including when a volume refuses the operation.
SWAP = """
import ctypes, os, sys
lib = ctypes.CDLL(None, use_errno=True)
if lib.renamex_np(os.fsencode(sys.argv[1]), os.fsencode(sys.argv[2]), 2):
    raise OSError(ctypes.get_errno(), "rename swap failed")
"""
INSTALL = r"""set -eu
pid=$1 target=$2 candidate=$3 work=$4 stage=$5 python=$6 swap=$7 mock=$8
i=0
while [ "$pid" -gt 0 ] && kill -0 "$pid" 2>/dev/null; do
    [ "$i" -lt 15 ] || exit 75
    /bin/sleep 1
    i=$((i+1))
done
if [ "$mock" = 0 ]; then
    /usr/bin/xattr -dr com.apple.quarantine "$candidate"
    /usr/bin/codesign --verify --deep --strict "$candidate"
fi
exchange() { "$python" -I -c "$swap" "$target" "$candidate"; }
exchange
if [ "$mock" = 0 ] && ! /usr/bin/open -n "$target"; then
    exchange
    /usr/bin/open -n "$target" || true
    exit 76
fi
/bin/rm -rf -- "$work" "$stage"
"""


class Updater:
    def __init__(self):
        self.base = os.environ.get("LABARCHIVE_UPDATER_TEST_BASE_URL", "").rstrip("/")
        if self.base:
            checked_url(self.base, self.base)
            if urlsplit(self.base).query or urlsplit(self.base).fragment:
                raise UpdateError("url_denied", "回环测试地址不合法")
        support = Path.home() / "Library/Application Support/LabArchiveWorkstation"
        self.prefs = Path(os.environ.get("LABARCHIVE_UPDATER_PREFS_PATH", support / "updater_prefs.json"))
        self.cache = Path.home() / "Library/Caches/LabArchiveWorkstation/Updates"
        if self.base:
            if not self.prefs.parent.resolve().is_relative_to(Path("/tmp").resolve()):
                self._sandbox = tempfile.TemporaryDirectory(dir="/tmp")
                self.prefs = Path(self._sandbox.name) / "updater_prefs.json"
            self.cache = self.prefs.parent / "Updates"
        self.target = next((p for p in Path(__file__).resolve().parents if p.suffix == ".app"), None)
        info = plistlib.loads((self.target / "Contents/Info.plist").read_bytes()) if self.target else {}
        self.version = info.get("CFBundleShortVersionString", "0.6.3")
        self.build = info.get("CFBundleVersion", "42")
        self.last = self.stage = None
        self.state = "idle"

    def preferences(self, changes=None):
        values = DEFAULTS.copy()
        if self.prefs.exists():
            values.update(json.loads(self.prefs.read_text()))
        if changes:
            values.update(changes)
            self.prefs.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.prefs.parent, mode="w", delete=False) as temp:
                json.dump(values, temp)
            os.replace(temp.name, self.prefs)
        return values

    def fetch(self, url, output=None):
        handlers = [Redirect(self.base)]
        if self.base:
            handlers.append(urllib.request.ProxyHandler({}))
        request = urllib.request.Request(checked_url(url, self.base), headers={
            "User-Agent": "LabArchive-Workstation/" + self.version, "Accept": "application/vnd.github+json"})
        try:
            with urllib.request.build_opener(*handlers).open(request, timeout=12) as source:
                if output is None:
                    data = source.read(4 * 1024**2 + 1)
                    if len(data) > 4 * 1024**2:
                        raise ValueError
                    return json.loads(data)
                with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as dest:
                    try:
                        while True:
                            block = source.read(1024**2)
                            if not block:
                                break
                            dest.write(block)
                            if dest.tell() > LIMIT:
                                raise ValueError
                        os.replace(dest.name, output)
                    finally:
                        Path(dest.name).unlink(missing_ok=True)
        except urllib.error.HTTPError as exc:
            exc.close()
            raise UpdateError("offline", "更新服务器暂不可用，请稍后重试", offline=True) from exc
        except (OSError, ValueError) as exc:
            raise UpdateError("offline", "无法获取更新，请检查网络或稍后重试", offline=True) from exc

    def check(self, release=None):
        if self.state == "installing":
            raise UpdateError("busy", "正在安装更新")
        self.last = None
        if self.stage:
            shutil.rmtree(self.stage.parent, ignore_errors=True)
            self.stage = None
        self.state = "checking"
        if release is None:
            release = self.fetch((self.base or "https://api.github.com") + "/repos/" + REPO + "/releases/latest")
        result = dict(currentVersion=self.version, updateAvailable=False, skipped=False,
                      ignored=bool(release.get("draft") or release.get("prerelease")))
        changes = dict(lastCheckedAt=int(time.time()))
        if not result["ignored"]:
            tag = release["tag_name"]
            version = semver(tag)
            skipped = self.preferences()["skippedVersion"]
            newer = version > semver(self.version)
            skip = bool(skipped and semver(skipped) == version)
            changes["lastKnownVersion"] = tag.lstrip("v")
            result.update(tag=tag, latestVersion=changes["lastKnownVersion"], skipped=skip,
                          updateAvailable=newer and not skip, notes=str(release.get("body") or "")[:65536],
                          releaseUrl="https://github.com/" + REPO + "/releases/tag/" + tag)
            if newer and not skip:
                assets = release["assets"]
                zips = [a for a in assets if a["name"].lower().endswith(".zip")]
                zips = [a for a in zips if re.search("macos|darwin", a["name"], re.I)] or zips
                sums = [a for a in assets if a["name"] == "SHA256SUMS.txt"]
                if len(sums) != 1:
                    folder = self.cache / tag
                    if (len(zips) == 1 and re.fullmatch(r"[\w. +()-]{1,180}", zips[0]["name"])
                            and not self.cache.is_symlink() and not folder.is_symlink()):
                        (folder / zips[0]["name"]).unlink(missing_ok=True)
                    raise UpdateError("checksum_missing", "缺少唯一的 SHA256SUMS.txt 校验文件")
                if len(zips) != 1 or not re.fullmatch(r"[\w. +()-]{1,180}", zips[0]["name"]):
                    raise UpdateError("asset_missing", "无法确定唯一的 macOS 更新包")
                for asset, field in [(zips[0], "zipUrl"), (sums[0], "checksumUrl")]:
                    url = checked_url(asset["browser_download_url"], self.base)
                    if not self.base and url != f"https://github.com/{REPO}/releases/download/{tag}/" + quote(asset["name"]):
                        raise UpdateError("url_denied", "更新包不属于指定仓库或版本")
                    result[field] = url
                result.update(zipName=zips[0]["name"], size=zips[0].get("size", 0))
        self.preferences(changes)
        self.last, self.state = result, "available" if result["updateAvailable"] else "current"
        return result

    def paths(self):
        if not self.last or not self.last["updateAvailable"]:
            raise UpdateError("no_update", "请先检查可用更新")
        folder = self.cache / self.last["tag"]
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if folder.is_symlink() or self.cache.is_symlink():
            raise UpdateError("unsafe_path", "缓存路径不合法")
        return folder / self.last["zipName"], folder / "SHA256SUMS.txt"

    def verify_and_stage(self, params):
        if self.state == "installing":
            raise UpdateError("busy", "正在安装更新")
        package, sums = self.paths()
        for key, path in (("zipPath", package), ("checksumPath", sums)):
            if path.is_symlink() or (key in params and Path(params[key]) != path):
                raise UpdateError("unsafe_path", "更新文件必须来自当前版本缓存目录")
        if params.get("download"):
            self.state = "downloading"
            self.fetch(self.last["checksumUrl"], sums)
            self.fetch(self.last["zipUrl"], package)
        self.state = "verifying"
        if self.stage:
            shutil.rmtree(self.stage.parent, ignore_errors=True)
            self.stage = None
        hashes = []
        if sums.is_file() and sums.stat().st_size <= 1024**2:
            for line in sums.read_text(errors="replace").splitlines():
                m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(.+)", line)
                if m and Path(m[2]).name == package.name:
                    hashes.append(m[1].lower())
        if len(hashes) != 1:
            package.unlink(missing_ok=True)
            raise UpdateError("checksum_missing", "缺少更新包的唯一 SHA-256 校验值")
        digest = hashlib.sha256()
        with package.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024**2), b""):
                digest.update(chunk)
        if digest.hexdigest() != hashes[0]:
            package.unlink()
            raise UpdateError("checksum_mismatch", "更新包校验失败，损坏文件已删除")
        root = Path(tempfile.mkdtemp(dir=package.parent))
        try:
            scan_zip(package)
            subprocess.run(["/usr/bin/ditto", "-x", "-k", str(package), str(root)], check=True, timeout=180)
            apps = list(root.rglob("*.app"))
            if len(apps) != 1 or apps[0].parent != root or any(p.is_symlink() for p in root.rglob("*")):
                raise UpdateError("invalid_app", "更新包必须包含唯一且无链接的应用")
            self.unsigned = bool(self.base and params.get("allowUnsignedForTest") is True)
            validate_app(apps[0], self.last["tag"], self.unsigned)
            self.stage = apps[0]
            self.state = "staged"
            return dict(stagedAppPath=str(self.stage), version=self.last["latestVersion"], sha256=hashes[0])
        except Exception:
            shutil.rmtree(root, ignore_errors=True)
            raise

    def prepare_install(self, params):
        if not self.stage or self.state != "staged":
            raise UpdateError("not_staged", "请先校验更新包")
        target = self.target
        if self.base:
            target = Path(params.get("mockTargetAppPath", "")).absolute()
            sandbox = self.prefs.parent.resolve()
            if (not sandbox.is_relative_to(Path("/tmp").resolve()) or sandbox == Path("/tmp").resolve()
                    or not target.resolve().is_relative_to(sandbox) or target.is_symlink()):
                raise UpdateError("unsafe_path", "测试仅允许隔离的临时应用")
        elif "mockTargetAppPath" in params:
            raise UpdateError("unsafe_path", "正式应用不允许指定替换路径")
        if not target or not target.is_dir() or target.suffix != ".app":
            raise UpdateError("invalid_app", "无法定位当前应用")
        if (not target.parent.stat().st_mode & 0o222 or not os.access(target.parent, os.W_OK)
                or os.statvfs(target.parent).f_flag & os.ST_RDONLY):
            raise UpdateError("app_dir_not_writable", "应用目录只读，请移至可写目录或手动安装",
                              stagedAppPath=str(self.stage), zipPath=str(self.paths()[0]))
        return target

    def apply_update(self, params):
        target = self.prepare_install(params)
        if params.get("dryRun") is True:
            return dict(dryRun=True, launched=False, targetAppPath=str(target))
        backups = self.prefs.parent / "Backups"
        backups.mkdir(mode=0o700, exist_ok=True)
        if backups.is_symlink():
            raise UpdateError("unsafe_path", "备份目录不可用")
        try:
            work = Path(tempfile.mkdtemp(dir=target.parent, prefix=".labarchive-"))
        except OSError as exc:
            raise UpdateError("app_dir_not_writable", "无法写入应用目录", stagedAppPath=str(self.stage),
                              zipPath=str(self.paths()[0])) from exc
        candidate = work / target.name
        backup = backups / ("LabArchive-%020d.app" % time.time_ns())
        try:
            subprocess.run(["/usr/bin/ditto", str(self.stage), str(candidate)], check=True)
            validate_app(candidate, self.last["tag"], self.unsigned)
            with tempfile.TemporaryDirectory(dir=backups) as temp:
                old = Path(temp) / target.name
                subprocess.run(["/usr/bin/ditto", str(target), str(old)], check=True)
                old.rename(backup)
            older = sorted(p for p in backups.iterdir() if p != backup and p.is_dir()
                           and not p.is_symlink() and re.fullmatch(r"LabArchive-[0-9]{20}\.app", p.name))
            for item in older[:-1]:
                shutil.rmtree(item)
            script = work / "replace.sh"
            script.write_text(INSTALL)
            cmd = ["/bin/sh", str(script), "0" if self.base else str(os.getppid()), str(target),
                   str(candidate), str(work), str(self.stage.parent), sys.executable, SWAP,
                   "1" if self.base else "0"]
            if self.base:
                subprocess.run(cmd, check=True, timeout=60)
            else:
                subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True, cwd="/")
        except Exception:
            shutil.rmtree(work, ignore_errors=True)
            raise
        self.state, self.stage = ("installed" if self.base else "installing"), None
        return dict(launched=not self.base, backupPath=str(backup), targetAppPath=str(target))

    def dispatch(self, method, params):
        try:
            if method == "updater.status":
                state = self.state
                if state == "available" and all(p.is_file() for p in self.paths()):
                    state = "downloaded"
                return dict(currentVersion=self.version, build=self.build, prefs=self.preferences(),
                            lastCheck=self.last, state=state, stagedAppPath=str(self.stage) if self.stage else None)
            if method == "updater.prefs":
                if set(params) - {"autoCheckOnLaunch", "skippedVersion"} or type(params.get("autoCheckOnLaunch", True)) != bool:
                    raise UpdateError("invalid_preferences", "更新偏好无效")
                if params.get("skippedVersion", "") != "":
                    semver(params["skippedVersion"])
                return self.preferences(params)
            if method == "updater.check":
                return self.check(params.get("release"))
            if method == "updater.verify_and_stage":
                return self.verify_and_stage(params)
            if method == "updater.apply":
                return self.apply_update(params)
            raise UpdateError("unknown_method", "未知更新操作")
        except UpdateError:
            if self.state in ("checking", "verifying", "downloading"):
                self.state = "failed"
            raise
        except (OSError, KeyError, AttributeError, TypeError, ValueError, RuntimeError,
                zipfile.BadZipFile, subprocess.SubprocessError) as exc:
            self.state = "failed"
            raise UpdateError("update_failed", "更新失败，请检查发布信息、磁盘空间及文件权限") from exc
