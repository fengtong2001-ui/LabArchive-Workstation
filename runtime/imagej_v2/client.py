"""Serialized ImageJ1 RPC. Only opaque content keys survive between requests."""
import atexit
from collections import OrderedDict, deque
import base64
import hashlib
import json
import os
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
IJ = ROOT.parent / "ImageJ" if ROOT.name == "AppRuntime" else ROOT / "构建/imagej"
DEFAULT_MAX_HEAP_MB = 1024
MIN_MAX_HEAP_MB = 256
MAX_MAX_HEAP_MB = 2048
MAX_RESIDENT_ENTRIES = 4
JVM_ARGS = [f"-Xmx{DEFAULT_MAX_HEAP_MB}m", "-Djava.awt.headless=true", "-Dapple.awt.UIElement=true"]
DEFAULT_IDLE_TIMEOUT_SECONDS = 300.0
STDERR_RING_MAXLEN = 120

_resident = OrderedDict()
_lock = threading.RLock()
_process = None
_stderr_ring = deque(maxlen=STDERR_RING_MAXLEN)
_stderr_lock = threading.Lock()
_stderr_thread = None
_idle_timer = None
_idle_timeout_override = None
_last_used = 0.0
_active_calls = 0


def get_max_heap_mb():
    raw = os.environ.get("LABARCHIVE_IMAGEJ_V2_MAX_HEAP_MB")
    if raw is not None and str(raw).strip() != "":
        try:
            val = int(float(str(raw).strip()))
            return max(MIN_MAX_HEAP_MB, min(MAX_MAX_HEAP_MB, val))
        except ValueError:
            pass
    return DEFAULT_MAX_HEAP_MB


def get_idle_timeout():
    if _idle_timeout_override is not None:
        return float(_idle_timeout_override)
    raw = os.environ.get("LABARCHIVE_IMAGEJ_V2_IDLE_SECONDS")
    if raw is not None and str(raw).strip() != "":
        try:
            return float(raw)
        except ValueError:
            pass
    return DEFAULT_IDLE_TIMEOUT_SECONDS


def set_idle_timeout(seconds):
    global _idle_timeout_override
    with _lock:
        _idle_timeout_override = None if seconds is None else float(seconds)
        _schedule_idle_timer_locked()


def get_stderr_tail(limit=40):
    with _stderr_lock:
        items = list(_stderr_ring)
    if limit is None or limit <= 0:
        return items
    return items[-int(limit):]


def _drain_stderr(stream):
    try:
        for raw_line in iter(stream.readline, b""):
            text = raw_line.decode("utf-8", errors="replace").rstrip("\r\n")
            if text:
                with _stderr_lock:
                    _stderr_ring.append(text)
    except Exception:
        pass
    finally:
        try:
            stream.close()
        except Exception:
            pass


def _cancel_idle_timer_locked():
    global _idle_timer
    if _idle_timer is not None:
        try:
            _idle_timer.cancel()
        except Exception:
            pass
        _idle_timer = None


def _on_idle_timeout():
    with _lock:
        if _process is None or _active_calls > 0:
            return
        timeout = get_idle_timeout()
        if timeout <= 0:
            return
        elapsed = time.monotonic() - _last_used
        remaining = timeout - elapsed
        if remaining > 0.02:
            _schedule_idle_timer_locked(delay=remaining)
            return
        close()


def _schedule_idle_timer_locked(delay=None):
    global _idle_timer
    _cancel_idle_timer_locked()
    if _process is None:
        return
    timeout = get_idle_timeout() if delay is None else float(delay)
    if timeout <= 0:
        return
    timer = threading.Timer(timeout, _on_idle_timeout)
    timer.daemon = True
    timer.name = "imagej-v2-idle-hibernator"
    _idle_timer = timer
    timer.start()


def _build_jvm_command():
    cp = ":".join(str(IJ / name) for name in ("helper-v2", "helper", "ij-1.54p.jar"))
    jvm_args = [f"-Xmx{get_max_heap_mb()}m", "-Djava.awt.headless=true", "-Dapple.awt.UIElement=true"]
    return [str(IJ / "jre-21/Contents/Home/bin/java"), *jvm_args, "-cp", cp, "ImageJHelperV2"]


def close():
    global _process, _stderr_thread
    with _lock:
        _cancel_idle_timer_locked()
        _resident.clear()
        proc = _process
        _process = None
        if proc is not None:
            try:
                if proc.stdin and not proc.stdin.closed:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
            for pipe in (proc.stdout, proc.stderr):
                try:
                    if pipe and not pipe.closed:
                        pipe.close()
                except Exception:
                    pass
        _stderr_thread = None


atexit.register(close)


def call(op, **params):
    global _process, _stderr_thread, _last_used, _active_calls
    with _lock:
        _active_calls += 1
        _cancel_idle_timer_locked()
        try:
            for attempt in range(2):
                if _process is None or _process.poll() is not None:
                    close()
                    _process = subprocess.Popen(
                        _build_jvm_command(),
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                    )
                    if _process.stderr is not None:
                        t = threading.Thread(
                            target=_drain_stderr,
                            args=(_process.stderr,),
                            daemon=True,
                            name="imagej-v2-stderr-drain",
                        )
                        _stderr_thread = t
                        t.start()
                try:
                    _process.stdin.write(json.dumps(dict(params, op=op), allow_nan=False).encode() + b"\n")
                    _process.stdin.flush()
                    line = _process.stdout.readline()
                    if not line:
                        raise OSError("ImageJHelperV2 closed stdout unexpectedly")
                    result = json.loads(line)
                except (OSError, json.JSONDecodeError) as exc:
                    tail = get_stderr_tail(10)
                    close()
                    if attempt:
                        if tail:
                            raise RuntimeError(f"ImageJHelperV2 RPC failed ({op}): {exc}; stderr={' | '.join(tail)}") from exc
                        raise
                    continue
                if isinstance(result, dict) and "error" in result:
                    err_name = str(result.get("error") or "Error")
                    err_msg = str(result.get("message") or "").strip()
                    if err_name == "OutOfMemoryError" and attempt == 0:
                        close()
                        continue
                    detail = f"ImageJ1 {op} {err_name}"
                    if err_msg and err_msg != "null":
                        detail = f"{detail}: {err_msg}"
                    raise ValueError(detail)
                key = params.get("key")
                if key and result != "miss":
                    _resident[key] = True
                    _resident.move_to_end(key)
                    while len(_resident) > MAX_RESIDENT_ENTRIES:
                        _resident.popitem(last=False)
                return result
        finally:
            _active_calls = max(0, _active_calls - 1)
            _last_used = time.monotonic()
            if _active_calls == 0 and _process is not None and _process.poll() is None:
                _schedule_idle_timer_locked()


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
    if len(result) >= 5 and result[4]:
        w, h, depth, _data, raw_path = result[0], result[1], result[2], result[3], result[4]
        p = Path(raw_path)
        try:
            raw = p.read_bytes()
        finally:
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass
    else:
        w, h, depth, data = result[:4]
        raw = base64.b64decode(data)
    px = np.frombuffer(raw, dtype="<u2") if depth == 16 else raw
    preview = (px >> 8).astype("u1").tobytes() if depth == 16 else raw
    out = dict(width=w, height=h, bitDepth=depth, maxVal=(1 << depth)-1,
               pixelsNative=px, pixels8=preview)
    if len(result) >= 6 and isinstance(result[5], dict):
        meta = result[5]
        if meta.get("float32Converted"):
            out["float32Converted"] = True
            out["floatMin"] = meta.get("floatMin")
            out["floatMax"] = meta.get("floatMax")
    return out


def display(w, h, pixels, roi=None, max_width=1200):
    args = dict(roi=roi) if roi else {}
    data, width, height = plane("display", w, h, pixels, mw=max_width, **args)
    return "data:image/png;base64,"+data, width, height


def particles_v2(path, channel="gray", **params):
    return file_call("particles_v2", path, channel=channel, **params)


def threshold_mask(path, channel="gray", **params):
    return file_call("threshold_mask", path, channel=channel, **params)


def display_rgb(path, angle=0.0, pad=0.0, max_width=1200):
    path = Path(path).resolve()
    return call("display_rgb", path=str(path), angle=float(angle), pad=float(pad), mw=int(max_width))


def hsb_area(path, **params):
    path = Path(path).resolve()
    return call("hsb_area", path=str(path), **params)
