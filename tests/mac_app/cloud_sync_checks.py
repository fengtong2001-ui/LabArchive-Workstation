"""Real localhost HTTP transport, synthetic projects, in-memory Keychain substitute."""
import subprocess
import sys
import json
from pathlib import Path
import tempfile
from unittest.mock import patch

from runtime import cloud_sync as cloud, webdav_sync as dav
from runtime.mac_bridge import MacRuntime, RuntimeErrorResponse

secret = "synthetic-test-only"
vault = {}


def fake(account, password=None, delete=False):
    if delete:
        vault.pop(account)
    elif password:
        vault[account] = password
    else:
        return vault[account]


def rejected(fn, fragment=""):
    try:
        fn()
    except (ValueError, RuntimeErrorResponse) as e:
        assert fragment in str(e) and secret not in str(e)
        return
    raise AssertionError("unsafe request accepted")


def checks(tmp, server):
    url = "http://localhost:%d/project/" % int(server.stdout.readline())
    def snapshot():
        server.stdin.write("snapshot\n")
        server.stdin.flush()
        return json.loads(server.stdout.readline())
    params = dict(url=url, username="demo", password=secret)
    a, b, drive = tmp/"a", tmp/"b", tmp/"Dropbox"
    for p in (a,b,drive):
        p.mkdir()
    runtime = MacRuntime()
    swift = (Path(__file__).resolve().parents[2]/"hosts/mac/HostApp.swift").read_text()
    allowed = swift.split("let allowed: Set<String> = [")[1].split("]")[0]
    assert len(cloud.METHODS)==8 and all('"'+method+'"' in allowed for method in cloud.METHODS)
    def rpc(root, method, **args):
        runtime.project_root = root
        result = runtime.dispatch("cloud."+method, args)
        assert secret not in json.dumps(result)
        return result
    def exchange(root, mode="both"):
        plan = rpc(root, "webdav.preview", mode=mode)
        return rpc(root, "webdav.sync", token=plan["token"], mode=mode)["changes"]

    assert rpc(a,"detect")["providers"][0]["path"] == str(drive)
    assert rpc(a,"webdav.test",**params)["connected"]
    rejected(lambda: rpc(a,"webdav.test",**dict(params,password="bad")), "401")
    for invalid in ("http://example.org", "http://8.8.8.8", "ftp://localhost",
                    "https://demo:bad@example.org", "http://127.0.0.1/../", "https://example.org/?x"):
        rejected(lambda: dav.endpoint(invalid))
    for valid in ("https://example.org", "http://192.168.0.1", "http://[::1]"):
        dav.endpoint(valid)
    for root in (a,b):
        rpc(root,"webdav.configure",**params)
        assert secret not in dav.state_file(root).read_text()
    assert len(vault)==2
    rel = "数据/样本 A.txt"
    (a/rel).parent.mkdir()
    (a/rel).write_text("one")
    for name in (".DS_Store","~$office","temp.tmp","trace.lock"):
        (a/name).write_text("ignored")
    (a/"link").symlink_to(tmp)
    exchange(a,"push")
    assert snapshot()["files"] == {"/project/"+rel:"one"}
    (a/"link").unlink()
    exchange(b,"pull")
    assert (b/rel).read_text()=="one"
    (b/rel).write_text("two")
    exchange(b)
    exchange(a)
    assert (a/rel).read_text()=="two"
    (b/rel).write_text("pending")
    assert exchange(b, "pull")[0]["action"]=="skip"
    assert snapshot()["files"]["/project/"+rel]=="two" and (b/rel).read_text()=="pending"
    (a/rel).write_text("local")
    preview = rpc(a,"webdav.preview")
    (b/rel).write_text("remote")
    exchange(b)
    rejected(lambda: rpc(a,"webdav.sync",token=preview["token"]), "重新预览")
    result = exchange(a)
    assert result[0]["action"]=="conflict" and (a/result[0]["saved"]).read_text()=="remote"
    assert (a/rel).read_text()=="local" and snapshot()["files"]["/project/"+rel]=="remote"
    assert len(rpc(a,"status")["conflicts"])==1
    (a/".pending.icloud").touch()
    assert rpc(a,"status")["placeholders"]==[".pending.icloud"]
    rejected(lambda: rpc(a,"migrate",destination=str(drive)))
    with patch.object(cloud.subprocess,"run") as run:
        rpc(a,"hydrate",path=".pending.icloud")
        assert run.call_args.args[0][-1]==str(a/"pending")
    (a/".pending.icloud").unlink()
    original_digest = cloud.digest
    with patch.object(cloud, "digest", side_effect=lambda p: "bad" if drive in p.parents else original_digest(p)):
        rejected(lambda: rpc(a,"migrate",destination=str(drive)), "SHA-256")
        assert not (drive/"a").exists()
    assert rpc(a,"migrate",destination=str(drive))["verified"]
    assert (drive/"a"/rel).read_bytes()==(a/rel).read_bytes()
    rejected(lambda: rpc(a,"migrate",destination=str(drive)))
    outside = tmp/"outside"
    outside.mkdir()
    (a/"unsafe").symlink_to(outside)
    rejected(lambda: dav.install(a, "unsafe/escape", b"x", None, False))
    assert not (outside/"escape").exists()
    (a/"unsafe").unlink()
    rpc(a,"webdav.configure",forget=True)
    assert len(vault)==1 and not dav.state_file(a).exists()
    assert all(secret.encode() not in p.read_bytes() for p in tmp.rglob("*") if p.is_file())
    calls = snapshot()["calls"]
    print(json.dumps(dict(result="PASS",transport="localhost",devices=2,routes=len(cloud.METHODS),
                          requests={k:calls.count(k) for k in sorted(set(calls))},
                          keychain="mock",hydrate="mock",conflict="local + remote verified",
                          stalePreview="rejected",migration="SHA-256",unauthorized=401),indent=2))


if __name__ == "__main__":
    fixture = Path(__file__).resolve().parents[2]/"tools/cloud/localhost_dav.py"
    with tempfile.TemporaryDirectory() as folder, subprocess.Popen(
            [sys.executable,str(fixture)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as server:
        tmp = Path(folder).resolve()
        with patch.object(dav,"STATE",tmp/"config"), patch.object(dav,"keychain",fake), patch.object(Path,"home",return_value=tmp):
            checks(tmp,server)
