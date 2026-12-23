"""Ephemeral loopback-only DAV fixture with synthetic credentials and stdin control."""
import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
import threading
from urllib.parse import quote, unquote

secret = "synthetic-test-only"
auth = "Basic " + base64.b64encode(("demo:"+secret).encode()).decode()
files, dirs, calls = {}, {"/project/"}, []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data=b"", tag=None):
        self.send_response(code)
        if tag:
            self.send_header("ETag", tag)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_method(self):
        calls.append(self.command)
        if self.headers.get("Authorization") != auth:
            return self.reply(401)
        path = unquote(self.path)
        tag = '"'+hashlib.sha256(files[path]).hexdigest()+'"' if path in files else None
        if self.command == "PROPFIND":
            assert self.headers["Depth"] == "1"
            if path not in dirs:
                return self.reply(404)
            rows = []
            for name in sorted(dirs | files.keys()):
                if name.startswith(path) and "/" not in name[len(path):].rstrip("/"):
                    kind = "<D:collection/>" if name in dirs else ""
                    rows.append(f"<D:response><D:href>{quote(name)}</D:href><D:propstat><D:prop>"
                                f"<D:resourcetype>{kind}</D:resourcetype></D:prop>"
                                "<D:status>HTTP/1.1 200 OK</D:status></D:propstat></D:response>")
            return self.reply(207, ('<D:multistatus xmlns:D="DAV:">'+''.join(rows)+'</D:multistatus>').encode())
        if self.command == "MKCOL":
            dirs.add(path)
            return self.reply(201)
        if self.command == "GET":
            return self.reply(200, files[path], tag) if tag else self.reply(404)
        if tag and self.headers.get("If-Match") != tag:
            return self.reply(412)
        if not tag and self.headers.get("If-None-Match") != "*":
            return self.reply(412)
        files[path] = self.rfile.read(int(self.headers["Content-Length"]))
        return self.reply(204 if tag else 201)

    do_PROPFIND = do_MKCOL = do_GET = do_PUT = handle_method


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(server.server_port, flush=True)
        for line in sys.stdin:
            print(json.dumps({"files": {k:v.decode() for k,v in files.items()}, "calls": calls}), flush=True)
        server.shutdown()
