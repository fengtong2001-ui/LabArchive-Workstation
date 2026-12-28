"""Offline only. No UI, production application replacement or external requests."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from runtime import app_updater as u
from runtime.mac_bridge import MacRuntime, RuntimeErrorResponse


SERVER = """
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        name = self.path.split("/")[-1]
        if name not in ("latest", "macOS.zip", "SHA256SUMS.txt") or not Path(name).is_file():
            self.send_error(500)
            return
        data = Path(name).read_bytes()
        if data == b"redirect":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/blocked")
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

server = HTTPServer(("127.0.0.1", 0), Handler)
print(server.server_port)
server.serve_forever()
"""


def mock_archive(version="0.8.7", bad=None):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        prefix = "实验.app/Contents/"
        z.writestr(prefix + "Info.plist", f"""<plist version="1.0"><dict>
            <key>CFBundleIdentifier</key><string>{u.APP_ID}</string>
            <key>CFBundleExecutable</key><string>{u.EXE}</string>
            <key>CFBundleShortVersionString</key><string>{version}</string>
            <key>CFBundleVersion</key><string>57</string></dict></plist>""")
        binary = zipfile.ZipInfo(prefix + "MacOS/" + u.EXE)
        binary.external_attr = 0o100755 << 16
        z.writestr(binary, b"new")
        if bad:
            entry = zipfile.ZipInfo(bad)
            if bad == "link":
                entry.external_attr = 0o120777 << 16
            z.writestr(entry, b"../../evil")
    return data.getvalue()


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.target = self.root / "apps" / "old ' $().app"
        self.target.mkdir(parents=True)
        (self.target / "old").write_text("old")
        # Keep the HTTP fixture in its own process, as in cloud_sync_checks.
        www = self.root / "www"
        www.mkdir()
        self.server = subprocess.Popen([sys.executable, "-I", "-u", "-c", SERVER],
                                       cwd=www, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.server.stdout.close)
        self.addCleanup(self.server.wait, timeout=5)
        self.addCleanup(self.server.terminate)
        self.base = "http://127.0.0.1:%d" % int(self.server.stdout.readline())
        self.archive = www / "macOS.zip"
        self.sums = www / "SHA256SUMS.txt"
        self.latest = www / "latest"
        env = patch.dict(os.environ, LABARCHIVE_UPDATER_TEST_BASE_URL=self.base,
                         LABARCHIVE_UPDATER_PREFS_PATH=str(self.root / "prefs.json"))
        env.start()
        self.addCleanup(env.stop)
        self.runtime = MacRuntime()
        self.release = dict(tag_name="v0.8.7", assets=[
            dict(name=name, browser_download_url=self.base + "/" + name)
            for name in ("macOS.zip", "SHA256SUMS.txt", "windows.zip")])
        self.latest.write_text(json.dumps(self.release))
        self.package(mock_archive())

    def package(self, data):
        self.archive.write_bytes(data)
        self.sums.write_text(hashlib.sha256(data).hexdigest() + "  ./dir/macOS.zip\n")

    def call(self, name, **kwargs):
        return self.runtime.dispatch("updater." + name, kwargs)

    def rejects(self, code, name, **kwargs):
        with self.assertRaises(RuntimeErrorResponse) as cm:
            self.call(name, **kwargs)
        self.assertEqual(cm.exception.payload["code"], code, cm.exception.payload)
        return cm.exception.payload["details"]

    def test_versions(self):
        self.assertEqual(u.semver("v0.6"), (0, 6, 0))
        self.assertEqual(u.semver("v1.0.0"), (1, 0, 0))
        for tag in ("0.6.3-rc1", "v1", "01.2", "v0.6.4/.."):
            with self.assertRaises(u.UpdateError):
                u.semver(tag)
        for tag, newer in [("v0.6", False), ("0.8.5", False), ("v0.8.6", False), ("v0.8.7", True), ("v0.9", True), ("v1.0.0", True)]:
            result = self.call("check", release=dict(self.release, tag_name=tag))
            self.assertEqual(result["updateAvailable"], newer)
        for key in ("draft", "prerelease"):
            self.assertTrue(self.call("check", release={key: True})["ignored"])
        self.call("prefs", skippedVersion="0.8.7", autoCheckOnLaunch=False)
        self.assertTrue(self.call("check")["skipped"])
        self.assertFalse(u.Updater().preferences()["autoCheckOnLaunch"])
        self.assertEqual(self.call("status")["prefs"]["lastKnownVersion"], "0.8.7")

    def test_install(self):
        for index in range(3):
            self.assertEqual(self.call("check")["zipName"], "macOS.zip")
            staged = self.call("verify_and_stage", download=True, allowUnsignedForTest=True)
            args = dict(mockTargetAppPath=str(self.target))
            self.assertFalse(self.call("apply", dryRun=True, **args)["launched"])
            self.target.parent.chmod(0o555)
            try:
                info = self.rejects("app_dir_not_writable", "apply", **args)
                self.assertEqual(info["stagedAppPath"], staged["stagedAppPath"])
            finally:
                self.target.parent.chmod(0o755)
            (self.target / "old").write_text(str(index))
            result = self.call("apply", **args)
            self.assertEqual((Path(result["backupPath"]) / "old").read_text(), str(index))
            self.assertFalse((self.target / "old").exists())
            self.assertEqual((self.target / "Contents/MacOS" / u.EXE).read_bytes(), b"new")
            self.assertFalse(Path(staged["stagedAppPath"]).exists())
        self.assertEqual(sorted((p / "old").read_text() for p in (self.root / "Backups").iterdir()), ["1", "2"])

    def test_security(self):
        self.call("check")
        self.archive.write_bytes(self.archive.read_bytes() + b"!")
        self.rejects("checksum_mismatch", "verify_and_stage", download=True)
        self.assertFalse(self.runtime._updater.paths()[0].exists())
        self.sums.write_bytes(b"")
        self.rejects("checksum_missing", "verify_and_stage", download=True)
        for name in ("../evil.txt", "/absolute", "link", "jdk-21/test"):
            self.package(mock_archive(bad=name))
            self.rejects("unsafe_zip", "verify_and_stage", download=True)
        self.package(mock_archive("0.6.1"))
        self.rejects("invalid_app", "verify_and_stage", download=True)
        self.package(mock_archive())
        self.rejects("signature_invalid", "verify_and_stage", download=True)
        self.release["assets"][0]["browser_download_url"] = "https://github.com.example.org/bad"
        self.rejects("url_denied", "check", release=self.release)
        self.release["assets"].pop(1)
        self.rejects("checksum_missing", "check", release=self.release)
        for url in ("http://github.com", "https://github.com@evil.invalid", "https://github.com.evil", "https://github.com:444"):
            with self.assertRaises(u.UpdateError):
                u.checked_url(url)

    def test_offline(self):
        self.latest.unlink()
        self.rejects("offline", "check")
        self.latest.write_bytes(b"redirect")
        self.rejects("url_denied", "check")
        self.server.terminate()
        self.server.wait(timeout=5)
        self.rejects("offline", "check")

    def test_rollback(self):
        self.call("check")
        self.call("verify_and_stage", download=True, allowUnsignedForTest=True)
        # Force the launch failure branch without invoking open or any GUI.
        script = u.INSTALL.replace('if [ "$mock" = 0 ] && ! /usr/bin/open -n "$target"; then',
                                   'if ! /usr/bin/false; then').replace('/usr/bin/open -n "$target"', ':')
        self.assertNotIn("/usr/bin/open", script)
        with patch.object(u, "INSTALL", script):
            self.rejects("update_failed", "apply", mockTargetAppPath=str(self.target))
        self.assertEqual((self.target / "old").read_text(), "old")
        self.assertFalse((self.target / "Contents").exists())

    def test_native_transfer(self):
        # Compile exactly the production Foundation delegate without AppKit or a web view.
        source = Path("hosts/mac/HostApp.swift").read_text()
        delegate = source[source.index("private final class UpdateTransfer:"):source.index("final class WorkstationWindow:")]
        harness = self.root / "main.swift"
        harness.write_text("import Foundation\n" + delegate + r"""
private let transfer = UpdateTransfer()
let release = try! JSONSerialization.jsonObject(with: Data(CommandLine.arguments[1].utf8)) as! [String: Any]
var progress = false
transfer.progress = { event in
    progress = (event["bytesReceived"] as? Int64 ?? 0) > 0 && event["percent"] != nil
}
transfer.start(nil) { check in
    precondition((check["result"] as? [String: Any])?["release"] != nil)
    transfer.start(release) { result in
        precondition(result["ok"] as? Bool == true && progress)
        transfer.start(release) { cancelled in
            precondition((cancelled["error"] as? [String: Any])?["code"] as? String == "cancelled")
            exit(0)
        }
        transfer.cancel()
    }
}
RunLoop.main.run()
""")
        binary = self.root / "transfer"
        subprocess.run(["/usr/bin/swiftc", "-warnings-as-errors", str(harness), "-o", str(binary)], check=True)
        release = self.call("check")
        subprocess.run([str(binary), json.dumps(release)], check=True, timeout=30, cwd=self.root)
        self.assertEqual(self.runtime._updater.paths()[0].read_bytes(), self.archive.read_bytes())
        self.call("verify_and_stage", allowUnsignedForTest=True)

    def test_release(self):
        app = Path("构建/mac-app/实验档案工作站.app")
        tag = "v" + subprocess.check_output(["/usr/bin/plutil", "-extract", "CFBundleShortVersionString",
                                              "raw", str(app / "Contents/Info.plist")], text=True).strip()
        subprocess.run(["tools/release/publish_github_release.sh", "--app", str(app), "--tag", tag,
                        "--out-dir", str(self.root), "--dry-run"], check=True)
        archive = next(self.root.glob("*.zip"))
        self.assertEqual((self.root / "SHA256SUMS.txt").read_text(),
                         hashlib.sha256(archive.read_bytes()).hexdigest() + "  " + archive.name + "\n")
        u.scan_zip(archive)
        dest = self.root / "unpacked"
        subprocess.run(["/usr/bin/ditto", "-x", "-k", str(archive), str(dest)], check=True)
        u.validate_app(dest / app.name, tag)


if __name__ == "__main__":
    unittest.main(verbosity=2)
