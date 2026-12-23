"""Serialized ImageJ1 RPC. Only opaque content keys survive between requests."""
import atexit
from collections import OrderedDict
import base64
import hashlib
import json
import subprocess
import threading
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
IJ = ROOT.parent / "ImageJ" if ROOT.name == "AppRuntime" else ROOT / "构建/imagej"
_resident = OrderedDict()
_lock = threading.RLock()
_process = None


def close():
    global _process
    with _lock:
        _resident.clear()
        if _process is not None:
            try:
                _process.communicate(timeout=1)
            except subprocess.TimeoutExpired:
                _process.kill()
                _process.communicate()
            _process = None


atexit.register(close)


def call(op, **params):
    global _process
    with _lock:
        for attempt in range(2):
            if _process is None or _process.poll() is not None:
                close()
                cp = ":".join(str(IJ / name) for name in ("helper-v2", "helper", "ij-1.54p.jar"))
                _process = subprocess.Popen([IJ / "jre-21/Contents/Home/bin/java",
                    "-Djava.awt.headless=true", "-cp", cp, "ImageJHelperV2"],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            try:
                _process.stdin.write(json.dumps(dict(params, op=op), allow_nan=False).encode()+b"\n")
                _process.stdin.flush()
                result = json.loads(_process.stdout.readline())
            except (OSError, json.JSONDecodeError):
                close()
                if attempt:
                    raise
                continue
            if isinstance(result, dict) and "error" in result:
                raise ValueError("ImageJ1 " + op + " " + result["error"])
            key = params.get("key")
            if key and result != "miss":
                _resident[key] = True
                _resident.move_to_end(key)
                if len(_resident) > 12:
                    _resident.popitem(last=False)
            return result


def file_call(op, path, channel="gray", **params):
    path = Path(path).resolve()
    if channel not in ("gray", "r", "g", "b"):
        raise ValueError("invalid channel")
    key = hashlib.sha256(path.read_bytes()).hexdigest() + channel
    return call(op, path=str(path), key=key, channel=channel, **params)


def plane(op, w, h, pixels, depth=8, **params):
    raw = (pixels if isinstance(pixels, bytes) else
           np.asarray(pixels, dtype="<u2" if depth == 16 else "u1").tobytes())
    if len(raw) != w*h*(depth//8):
        raise ValueError("invalid plane length")
    params.update(w=w, h=h, key=f"{w}/{h}/"+hashlib.sha256(raw).hexdigest())
    with _lock:
        if params["key"] in _resident:
            result = call(op, **params)
            if result != "miss":
                return result
        return call(op, data=base64.b64encode(raw).decode(), **params)


def native(result):
    w, h, depth, data = result
    raw = base64.b64decode(data)
    px = np.frombuffer(raw, dtype="<u2") if depth == 16 else raw
    preview = (px >> 8).astype("u1").tobytes() if depth == 16 else raw
    return dict(width=w, height=h, bitDepth=depth, maxVal=(1 << depth)-1,
                pixelsNative=px, pixels8=preview)


def display(w, h, pixels, roi=None, max_width=1200):
    args = dict(roi=roi) if roi else {}
    data, width, height = plane("display", w, h, pixels, mw=max_width, **args)
    return "data:image/png;base64,"+data, width, height
