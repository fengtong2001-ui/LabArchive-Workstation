"""Run with PYTHONPATH=. python3 tests/mac_app/export_fix_checks.py"""
import base64
from threading import Thread
from contextlib import redirect_stderr
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from run_tests import synthetic_png
from runtime.export_assets import _publish, _sanitize_stem, errno
from runtime.mac_bridge import MacRuntime, RuntimeErrorResponse
from runtime.prism_workspace import Workspace


class ExportChecks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.folder = self.root / "exports"
        self.app = MacRuntime()
        self.app.project_root = self.root
        self.app.project_id = "synthetic"
        self.app.workbench = Workspace(self.root)
        call = self.app.prism_call
        tid = call("prism.table.create", dict(kind="column", name="Test",
                   groups=[dict(name="A"), dict(name="B")]))["table"]["tableId"]
        call("prism.table.paste", dict(tableId=tid, mode="replace", text="1\t2\n2\t4\n3\t6"))
        graph = call("prism.graph.render", dict(tableId=tid))
        self.gid = graph["graph"]["graphId"]
        self.svg = graph["svg"]
        self.png = base64.b64encode(synthetic_png(32, 32, bytes(1024))).decode()

    def export(self, fmt, title="test"):
        if fmt == "svg":
            result = self.app.prism_call("prism.graph.export_svg", dict(graphId=self.gid))
            rel = result["relativePath"]
            self.assertEqual(result["savedPath"], result["path"])
            self.assertEqual(self.root / rel, Path(result["path"]))
        else:
            result = self.app.export_save_asset(dict(projectId="synthetic", format=fmt, name=title,
                                                svg=self.svg, dataBase64=self.png if fmt == "png" else ""))
            rel = result["savedPath"]
        self.assertTrue(rel.startswith("exports/"))
        self.assertNotIn("..", rel)
        path = self.root / rel
        self.assertEqual(path.resolve().parent, self.folder)
        self.assertTrue(path.read_bytes().startswith({"svg": b"<svg", "png": b"\x89PNG", "pdf": b"%PDF"}[fmt]))
        return path

    def test_names_and_no_links(self):
        with patch("os.link", side_effect=OSError(errno.EOPNOTSUPP, "unsupported")) as link:
            for title in ["A/B..C ... （示例） " + "汉" * 300, "图" + "😀" * 200]:
                updated = self.app.prism_call("prism.graph.update_style",
                                              dict(graphId=self.gid, style={"title": title}))
                self.svg = updated["svg"]
                stem = _sanitize_stem(title)
                self.assertLessEqual(len(stem.encode()), 160)
                self.assertNotIn("�", stem)
                for fmt in ("png", "pdf", "svg"):
                    first = self.export(fmt, title)
                    self.assertTrue(first.stem.startswith(stem))
                    first.write_bytes(b"preserve")
                    for n in (2, 3):
                        self.assertEqual(self.export(fmt, title).stem, first.stem + "-" + str(n))
                    self.assertEqual(first.read_bytes(), b"preserve")
            link.assert_not_called()

    def test_concurrency_and_symlinks(self):
        def publish(i):
            return _publish(self.folder, "test", ".svg", bytes([i]))
        paths = [None] * 24
        def worker(i):
            paths[i] = publish(i)
        threads = [Thread(target=worker, args=(i,)) for i in range(24)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(set(paths)), 24)
        self.assertEqual([p.read_bytes() for p in paths], [bytes([i]) for i in range(24)])
        (self.folder / "test.svg").unlink(missing_ok=True)
        (self.folder / "test.svg").symlink_to(self.root / "outside")
        with self.assertRaises(OSError):
            publish(1)
        self.assertFalse((self.root / "outside").exists())
        self.folder.rename(self.root / "original")
        self.folder.symlink_to(self.root / "original")
        for fmt in ("svg", "png", "pdf"):
            with self.assertRaises(RuntimeErrorResponse) as err:
                self.export(fmt)
            self.assertEqual(err.exception.payload["reason"], "symlink_not_allowed")

    def test_directory_errors(self):
        self.folder.write_bytes(b"preserve")
        for fmt in ("svg", "png", "pdf"):
            with self.assertRaisesRegex(RuntimeErrorResponse, "不是目录"):
                self.export(fmt)
        self.assertEqual(self.folder.read_bytes(), b"preserve")
        self.folder.unlink()
        self.folder.mkdir(mode=0o555)
        try:
            for fmt in ("svg", "png", "pdf"):
                with self.assertRaisesRegex(RuntimeErrorResponse, "权限|只读"):
                    self.export(fmt)
        finally:
            self.folder.chmod(0o700)

    def test_fsync_and_redaction(self):
        for code in (errno.EINVAL, errno.ENOTSUP):
            with patch("os.fsync", side_effect=OSError(code, "unsupported")):
                self.export("pdf")
        for code, word in [(errno.EACCES, "权限"), (errno.EPERM, "权限"), (errno.ENOSPC, "空间"),
                           (errno.EROFS, "只读"), (errno.ENAMETOOLONG, "过长")]:
            before = set(self.folder.iterdir())
            log = io.StringIO()
            with redirect_stderr(log), patch("os.fsync", side_effect=OSError(code, "SECRET", "/SECRET")):
                with self.assertRaisesRegex(RuntimeErrorResponse, word) as err:
                    self.export("png")
            payload = err.exception.payload
            self.assertIn(word, payload["details"]["detail"])
            self.assertIn(errno.errorcode[code], log.getvalue())
            self.assertNotIn("SECRET", str(payload) + log.getvalue())
            self.assertEqual(before, set(self.folder.iterdir()))

    def test_ui(self):
        subprocess.run(["node", "-e", r"""
const fs=require("fs"), assert=require("assert");
const app=fs.readFileSync("hosts/mac/web/app.js","utf8");
const prism=fs.readFileSync("hosts/mac/web/prism.js","utf8");
const helper=app.slice(app.indexOf("function errorText("),app.indexOf("async function call("));
let toastText;
const show=new Function("toast",helper+";return showError;")(s=>toastText=s);
const error={message:"失败",details:{detail:"只读"},reason:"export_write_failed"};
show(error);
assert.equal(toastText,"失败 · 只读 · export_write_failed");
show({...error,message:"失败 · 只读"});
assert.equal(toastText,"失败 · 只读 · export_write_failed");
assert(prism.includes("ui.error=errorText(error)"));
const init=prism.slice(prism.indexOf("const savedPath=result.savedPath"),prism.indexOf("here.modal=null;toast('已导出"));
const reveal=prism.slice(prism.indexOf("if(ui.lastExport?.savedPath)"),prism.indexOf("}else if(['exclude','restore'"));
const run=new Function("result","here","ui","call","return (async()=>{"+init+reveal+"})();");
(async()=>{
  const ui={}; let path;
  await run({savedPath:"/private/exports/test.svg",relativePath:"exports/test.svg"},ui,ui,
    (method,p)=>{assert.equal(method,"host.revealExport");path=p.path;});
  assert.equal(path,"exports/test.svg");
})().catch(e=>{console.error(e);process.exitCode=1;});
"""], check=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
