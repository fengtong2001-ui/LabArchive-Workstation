"""Manual WebDAV sync. The endpoint is a dedicated, existing project collection."""
import base64
import ctypes as C
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.parse import quote, unquote, urlsplit
import xml.etree.ElementTree as ET

from runtime.cloud_sync import CloudError, digest, ignored, status, walk

STATE = Path.home()/"Library/Application Support/LabArchive/CloudSync"
SERVICE = b"LabArchive.WebDAV.v1"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def keychain(account, password=None, delete=False):
    """Security.framework generic password API, no shell, argv or environment secrets."""
    sec = C.CDLL("/System/Library/Frameworks/Security.framework/Security")
    name = account.encode()
    args = (None, len(SERVICE), SERVICE, len(name), name)
    size, data, item = C.c_uint32(), C.c_void_p(), C.c_void_p()
    code = sec.SecKeychainFindGenericPassword(*args, C.byref(size), C.byref(data), C.byref(item))
    try:
        if code == -25300 and delete:
            return
        if password is not None:
            raw = password.encode()
            if code == -25300:
                code = sec.SecKeychainAddGenericPassword(*args, len(raw), raw, None)
            elif not code:
                code = sec.SecKeychainItemModifyAttributesAndData(item, None, len(raw), raw)
        elif not code:
            if delete:
                code = sec.SecKeychainItemDelete(item)
            else:
                return C.string_at(data, size.value).decode()
        if code:
            raise CloudError("无法访问钥匙串，请重新配置")
    finally:
        if data.value:
            sec.SecKeychainItemFreeContent(None, data)
        if item.value:
            C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation").CFRelease(item)


def endpoint(url):
    try:
        u = urlsplit(url)
        if (not u.hostname or u.username is not None or u.query or u.fragment or
                any(c in url for c in "?#\\") or any(ord(c) <= 32 for c in url)
                or u.port == 0 or any(x in (".", "..") for x in unquote(u.path).split("/"))):
            raise ValueError
        if u.scheme == "http" and u.hostname != "localhost":
            ip = ipaddress.ip_address(u.hostname)
            if not (ip.is_loopback or any(ip in ipaddress.ip_network(n) for n in
                    ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))):
                raise ValueError
        elif u.scheme not in ("http", "https"):
            raise ValueError
        return u
    except (ValueError, TypeError, AttributeError):
        raise CloudError("请使用 HTTPS 或本机、局域网 IP 的 HTTP 地址，禁止内嵌凭据") from None


class Client:
    def __init__(self, url, user, password):
        self.url = endpoint(url)
        self.base = unquote(self.url.path).rstrip("/") + "/"
        if not user or ":" in user or not password:
            raise CloudError("请输入账号和密码")
        self.auth = "Basic " + base64.b64encode((user+":"+password).encode()).decode()

    def request(self, method, rel="", body=None, headers=None):
        u = self.url
        conn = (http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection)(
            "127.0.0.1" if u.hostname == "localhost" and u.scheme == "http" else u.hostname,
            u.port, timeout=20)
        try:
            conn.request(method, quote(self.base + rel), body, {"Authorization": self.auth, **(headers or {})})
            response = conn.getresponse()
            if response.status in (401, 403):
                raise CloudError("WebDAV 认证或权限失败 (%d)" % response.status)
            if response.status == 412:
                raise CloudError("远端已改变，请重新预览")
            if response.status not in {"PROPFIND": (207,), "GET": (200,), "PUT": (200,201,204),
                                       "MKCOL": (201,)}[method]:
                raise CloudError("WebDAV 请求失败 (%d)" % response.status)
            return response.read(), response.getheader("ETag")
        finally:
            conn.close()

    def listing(self, folder=""):
        data, _ = self.request("PROPFIND", folder, headers={"Depth": "1"})
        if b"<!DOCTYPE" in data.upper():
            raise CloudError("无效 WebDAV XML")
        doc = ET.fromstring(data)
        if doc.tag != "{DAV:}multistatus":
            raise CloudError("无效 WebDAV 响应")
        prefix = self.base + folder
        for row in doc.findall("{DAV:}response"):
            href = unquote(urlsplit(row.findtext("{DAV:}href") or "").path).rstrip("/")
            if href == prefix.rstrip("/"):
                continue
            name = href[len(prefix):]
            if (not href.startswith(prefix) or not name or name in (".", "..") or
                    any(x in name for x in ("/", "\\", "\0"))):
                raise CloudError("远端路径越界")
            if not ignored(name):
                yield folder + name, row.find(".//{DAV:}collection") is not None

    def scan(self):
        folders, pending, files = set(), [""], {}
        while pending:
            for rel, directory in self.listing(pending.pop()):
                if directory:
                    folders.add(rel)
                    pending.append(rel+"/")
                else:
                    data, tag = self.request("GET", rel)
                    files[rel] = (sha(data), tag)
        return files, folders


def state_file(root):
    return STATE/(sha(str(root).encode())+".json")


def read(root):
    path = state_file(root)
    return json.loads(path.read_text()) if path.exists() else {}


def save(root, cfg):
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=STATE, mode="w", delete=False) as f:
        json.dump(cfg, f)
    os.replace(f.name, state_file(root))


def public_config(root):
    cfg = read(root)
    return {k: cfg[k] for k in ("url", "username", "lastSync") if k in cfg}


def test(p):
    list(Client(p["url"], p["username"], p["password"]).listing())
    return {"connected": True}


def configure(root, p):
    cfg = read(root)
    if p.get("forget") is True:
        if cfg:
            keychain(cfg["account"], delete=True)
            state_file(root).unlink()
        return {}
    test(p)
    account = sha(json.dumps([str(root), p["url"], p["username"]]).encode())
    keychain(account, p["password"])
    if cfg.get("account") != account:
        old = cfg.get("account")
        cfg = dict(url=p["url"], username=p["username"], account=account, manifest={})
        save(root, cfg)
        if old:
            keychain(old, delete=True)
    return public_config(root)


def install(root, rel, data, expected, conflict):
    path = root/rel
    if path.resolve() != path or root not in path.parents or path.is_symlink():
        raise CloudError("路径越界")
    path.parent.mkdir(parents=True, exist_ok=True)
    if conflict:
        path = path.with_name(path.stem+".remote-"+str(time.time_ns())+path.suffix)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".sync-tmp-", delete=False) as f:
        temp = Path(f.name)
        f.write(data)
    try:
        if conflict or expected is None:
            os.link(temp, path)
        elif digest(path) == expected:
            os.replace(temp, path)
        else:
            raise CloudError("本地已变化，请重新预览")
    finally:
        temp.unlink(missing_ok=True)
    return path.relative_to(root).as_posix()


def sync(root, mode="both", preview=True, token=None):
    if STATE.resolve() == root or root in STATE.resolve().parents:
        raise CloudError("无法同步包含本机凭据配置的上级目录")
    if mode not in ("both", "push", "pull"):
        raise CloudError("同步方向无效")
    cfg = read(root)
    if not cfg:
        raise CloudError("请先配置 WebDAV")
    if status(root)["placeholders"]:
        raise CloudError("请先下载占位文件")
    client = Client(cfg["url"], cfg["username"], keychain(cfg["account"]))
    remote, folders = client.scan()
    local = {p.relative_to(root).as_posix(): digest(p) for p in walk(root) if not ignored(p.name)}
    base = cfg["manifest"]
    plan = []
    for rel in sorted(local.keys() | remote.keys()):
        left, right = local.get(rel), remote.get(rel, (None,))[0]
        if left == right:
            continue
        if right is None or (right == base.get(rel) and left is not None):
            action = "push" if mode != "pull" else "skip"
        elif left is None or left == base.get(rel):
            action = "pull" if mode != "push" else "skip"
        else:
            action = "conflict"
        plan.append(dict(path=rel, action=action))
    stamp = sha(json.dumps([cfg["account"], mode, local, remote, plan], sort_keys=True).encode())
    if preview:
        return {"changes": plan, "token": stamp}
    if stamp != token:
        raise CloudError("内容已变化，请重新预览")
    for rel in local.keys() & remote.keys():
        if local[rel] == remote[rel][0]:
            base[rel] = local[rel]
    for change in plan:
        rel, action = change["path"], change["action"]
        if action == "skip":
            continue
        if action == "push":
            path = root/rel
            if path.resolve() != path:
                raise CloudError("路径越界")
            data = path.read_bytes()
            if sha(data) != local[rel]:
                raise CloudError("本地已变化，请重新预览")
            for parent in reversed(Path(rel).parents):
                name = parent.as_posix()
                if name != "." and name not in folders:
                    client.request("MKCOL", name+"/")
                    folders.add(name)
            headers = {"If-None-Match": "*"}
            if rel in remote:
                tag = remote[rel][1]
                if not tag or tag.startswith("W/"):
                    raise CloudError("服务器缺少强 ETag，已停止覆盖")
                headers = {"If-Match": tag}
            client.request("PUT", rel, data, headers)
            if sha(client.request("GET", rel)[0]) != local[rel]:
                raise CloudError("上传校验失败")
            base[rel] = local[rel]
        else:
            data = client.request("GET", rel)[0]
            if sha(data) != remote[rel][0]:
                raise CloudError("远端已变化，请重新预览")
            change["saved"] = install(root, rel, data, local.get(rel), action == "conflict")
            if action == "pull":
                base[rel] = sha(data)
    cfg["lastSync"] = int(time.time())
    save(root, cfg)
    return {"changes": plan, "lastSync": cfg["lastSync"]}
