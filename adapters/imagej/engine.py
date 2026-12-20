"""Python adapter for the persistent ImageJ1 headless helper process (ij-helper).

Uses only explicit ImageJ Java API calls performed by ImageJHelper; never starts a GUI.
The helper is a persistent child process speaking newline-delimited JSON over stdio;
pixels never travel as base64 in JSON (files/temp preview binaries are used instead).
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_JAVA = REPO_ROOT / "构建" / "imagej" / "jre-21" / "Contents" / "Home" / "bin" / "java"
DEFAULT_JAR = REPO_ROOT / "构建" / "imagej" / "ij-1.54p.jar"
DEFAULT_HELPER_CLASSES = REPO_ROOT / "构建" / "imagej" / "helper"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _find_file(*paths):
    for p in paths:
        if p and Path(p).is_file():
            return Path(p)
    return None


class ImageJEngine:
    """Persistent headless ImageJ1 sidecar client (explicit Java API only)."""

    def __init__(self, java_path=None, jar_path=None, helper_classes=None,
                 workdir=None, heap_mb=256):
        self.java_path = _find_file(
            java_path,
            os.environ.get("LABARCHIVE_IMAGEJ_JAVA"),
            DEFAULT_JAVA,
        )
        self.jar_path = _find_file(
            jar_path,
            os.environ.get("LABARCHIVE_IMAGEJ_JAR"),
            DEFAULT_JAR,
        )
        self.helper_classes = _find_file(
            helper_classes,
            os.environ.get("LABARCHIVE_IMAGEJ_HELPER_CLASSES"),
            DEFAULT_HELPER_CLASSES / "ImageJHelper.class",
        )
        if self.helper_classes is not None:
            self.helper_classes = self.helper_classes.parent
        self._explicit_workdir = Path(workdir) if workdir else None
        self.heap_mb = int(heap_mb)
        self.workdir = None
        self._owns_workdir = False
        self._proc = None
        self._stderr_fh = None
        self._stderr_path = None
        self._req_id = 0
        self._trace_seq = 0
        self._file_seq = 0
        self._preview_seq = 0
        self.helper_info = None
        self.startup_ms = None
        self.call_count = 0
        self.call_times_ms = []
        self.temp_files = []

    # ---------------- process lifecycle ----------------
    def _trace(self):
        self._trace_seq += 1
        return "imagej-%04d" % self._trace_seq

    def _unavailable(self):
        missing = []
        if self.java_path is None:
            missing.append("构建/imagej/jre-21/Contents/Home/bin/java")
        if self.jar_path is None:
            missing.append("构建/imagej/ij-1.54p.jar")
        if self.helper_classes is None:
            missing.append("构建/imagej/helper/ImageJHelper.class")
        return error_response(
            "internal_error", "ImageJ headless helper is unavailable", reason="imagej_helper_unavailable",
            details={"missing": missing, "note": "expected isolated files under 构建/imagej/"},
            recoverable=False, actions=("none",), trace_id=self._trace())

    def _ensure_process(self):
        if self._proc is not None and self._proc.poll() is None:
            return None
        if self.java_path is None or self.jar_path is None or self.helper_classes is None:
            return self._unavailable()
        if self.workdir is None:
            if self._explicit_workdir is not None:
                self.workdir = self._explicit_workdir
                self.workdir.mkdir(parents=True, exist_ok=True)
                self._owns_workdir = False
            else:
                self.workdir = Path(tempfile.mkdtemp(prefix="labarchive-imagej-"))
                self._owns_workdir = True
        for sub in ("home", "prefs", "tmp", "previews", "inputs"):
            (self.workdir / sub).mkdir(parents=True, exist_ok=True)
        self._stderr_path = self.workdir / "helper-stderr.log"
        self._stderr_fh = open(self._stderr_path, "w", encoding="utf-8")
        classpath = "%s:%s" % (self.helper_classes, self.jar_path)
        cmd = [
            str(self.java_path),
            "-Djava.awt.headless=true",
            "-Dapple.awt.UIElement=true",
            "-Duser.home=%s" % (self.workdir / "home"),
            "-Djava.util.prefs.userRoot=%s" % (self.workdir / "prefs"),
            "-Djava.io.tmpdir=%s" % (self.workdir / "tmp"),
            "-Xmx%dm" % self.heap_mb,
            "-cp", classpath,
            "ImageJHelper",
        ]
        try:
            self._proc = subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._stderr_fh,
                text=True, encoding="utf-8", bufsize=1, cwd=str(REPO_ROOT))
        except OSError as exc:
            self._stderr_fh.close()
            self._stderr_fh = None
            self._proc = None
            return error_response(
                "internal_error", "failed to launch ImageJ helper: %s" % exc,
                reason="imagej_helper_launch_failed", recoverable=True,
                actions=("retry",), trace_id=self._trace())
        return None

    def _stderr_tail(self, limit=1500):
        if self._stderr_path is None or not self._stderr_path.is_file():
            return ""
        try:
            return self._stderr_path.read_text(encoding="utf-8", errors="replace")[-limit:]
        except OSError:
            return ""

    def _rpc(self, method, params=None):
        err = self._ensure_process()
        if err is not None:
            return err
        self._req_id += 1
        req = {"id": self._req_id, "method": method, "params": params or {}}
        line = json.dumps(req, ensure_ascii=False, separators=(",", ":")) + "\n"
        t0 = time.perf_counter()
        try:
            self._proc.stdin.write(line)
            self._proc.stdin.flush()
            raw = self._proc.stdout.readline()
        except (OSError, ValueError) as exc:
            return error_response(
                "internal_error", "ImageJ helper communication failed: %s" % exc,
                reason="imagej_helper_io_error", details={"stderrTail": self._stderr_tail()},
                recoverable=True, actions=("retry",), trace_id=self._trace())
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 4)
        self.call_count += 1
        self.call_times_ms.append(elapsed_ms)
        if not raw:
            return error_response(
                "internal_error", "ImageJ helper exited without a response",
                reason="imagej_helper_crashed",
                details={"returncode": self._proc.poll() if self._proc else None,
                         "stderrTail": self._stderr_tail()},
                recoverable=True, actions=("retry",), trace_id=self._trace())
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError as exc:
            return error_response(
                "internal_error", "ImageJ helper returned invalid JSON: %s" % exc,
                reason="imagej_helper_protocol_error",
                details={"stderrTail": self._stderr_tail()}, recoverable=True,
                actions=("retry",), trace_id=self._trace())
        if doc.get("ok") is True:
            return {"ok": True, "result": doc.get("result")}
        e = doc.get("error") or {}
        details = dict(e.get("details") or {})
        details.setdefault("helper", "ImageJHelper")
        return error_response(
            e.get("code") or "internal_error", e.get("message") or "ImageJ helper error",
            reason=e.get("reason") or e.get("code") or "helper_error", details=details,
            recoverable=bool(e.get("recoverable")), actions=e.get("actions") or ("none",),
            trace_id=self._trace())

    def start(self):
        err = self._ensure_process()
        if err is not None:
            return err
        if self.helper_info is None:
            t0 = time.perf_counter()
            resp = self._rpc("ping", {})
            if not resp.get("ok"):
                return resp
            self.startup_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            self.helper_info = resp["result"]
        return ok(helper=copy.deepcopy(self.helper_info), startupMs=self.startup_ms,
                  pid=self._proc.pid if self._proc else None,
                  javaPath=str(self.java_path), jarPath=str(self.jar_path),
                  helperClasses=str(self.helper_classes))

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def close(self):
        if self._proc is not None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()
            except OSError:
                pass
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait(timeout=2)
            for stream in (self._proc.stdout,):
                try:
                    if stream:
                        stream.close()
                except OSError:
                    pass
            self._proc = None
        if self._stderr_fh is not None:
            try:
                self._stderr_fh.close()
            except OSError:
                pass
            self._stderr_fh = None
        if self._owns_workdir and self.workdir is not None:
            shutil.rmtree(str(self.workdir), ignore_errors=True)
        self.workdir = None
        self.temp_files = []

    # ---------------- image operations ----------------
    def open_image_file(self, path, image_id, display_name=None):
        resp = self._rpc("open_image", {"imageId": image_id, "path": str(path)})
        if not resp.get("ok"):
            return resp
        result = copy.deepcopy(resp["result"])
        return ok(image=result, displayName=display_name or result.get("title"),
                  rawPixelHash=result.get("rawPixelHash"),
                  helper=copy.deepcopy(self.helper_info),
                  traceId=self._trace())

    def open_image_bytes(self, data, image_id, display_name=None):
        if not isinstance(data, (bytes, bytearray)):
            return error_response("invalid_request", "image bytes are required",
                                  reason="invalid_image_bytes", trace_id=self._trace())
        raw = bytes(data)
        if raw.startswith(PNG_SIGNATURE):
            ext = "png"
        elif raw[:4] in (b"II*\x00", b"MM\x00*"):
            ext = "tiff"
        else:
            return error_response("unsupported_format", "only PNG or TIFF bytes are accepted",
                                  reason="unsupported_image_format",
                                  details={"supported": ["png", "tiff"]},
                                  trace_id=self._trace())
        err = self._ensure_process()
        if err is not None:
            return err
        self._file_seq += 1
        target = self.workdir / "inputs" / ("input-%04d.%s" % (self._file_seq, ext))
        target.write_bytes(raw)
        self.temp_files.append(str(target))
        return self.open_image_file(target, image_id, display_name=display_name)

    def close_image(self, image_id):
        resp = self._rpc("close_image", {"imageId": image_id})
        if not resp.get("ok"):
            return resp
        return ok(closed=resp["result"].get("closed"), imageId=image_id,
                  traceId=self._trace())

    def image_info(self, image_id):
        resp = self._rpc("image_info", {"imageId": image_id})
        if not resp.get("ok"):
            return resp
        return ok(image=copy.deepcopy(resp["result"]), traceId=self._trace())

    def pixel_hash(self, image_id):
        resp = self._rpc("pixel_hash", {"imageId": image_id})
        if not resp.get("ok"):
            return resp
        return ok(**copy.deepcopy(resp["result"]), traceId=self._trace())

    def set_pixel(self, image_id, x, y, value):
        resp = self._rpc("set_pixel", {"imageId": image_id, "x": x, "y": y, "value": value})
        if not resp.get("ok"):
            return resp
        return ok(**copy.deepcopy(resp["result"]), traceId=self._trace())

    def set_calibration(self, image_id, pixel_width, pixel_height, unit="um"):
        resp = self._rpc("set_calibration", {
            "imageId": image_id, "pixelWidth": pixel_width,
            "pixelHeight": pixel_height, "unit": unit,
        })
        if not resp.get("ok"):
            return resp
        return ok(calibration=copy.deepcopy(resp["result"].get("calibration")),
                  rawPixelHash=resp["result"].get("rawPixelHash"),
                  imageId=image_id, traceId=self._trace())

    def measure_roi(self, image_id, roi, context=None):
        context = context or {}
        resp = self._rpc("measure_roi", {"imageId": image_id, "roi": copy.deepcopy(roi)})
        if not resp.get("ok"):
            return resp
        r = resp["result"]
        values = copy.deepcopy(r.get("values") or {})
        units = {"areaPx": "px", "areaUm2": (r.get("calibration") or {}).get("unitLabel", "um") + "^2",
                 "mean": "intensity", "stdDev": "intensity", "min": "intensity",
                 "max": "intensity", "intDen": "intensity", "rawIntDen": "intensity",
                 "integratedDensity": "intensity", "sum": "intensity"}
        outputs = []
        for key, value in values.items():
            outputs.append({"outputId": key,
                            "kind": "number" if isinstance(value, (int, float)) else "json",
                            "value": copy.deepcopy(value), "unit": units.get(key)})
        image_version = context.get("imageVersion") or "r1"
        session_id = context.get("sessionId") or "image-session"
        run_id = context.get("runId") or ("imagej-run-%04d" % self.call_count)
        params_src = {"roi": roi, "calibration": r.get("calibration")}
        input_src = {"imageId": image_id, "imageVersion": image_version,
                     "rawPixelHash": r.get("rawPixelHash"), "roi": roi,
                     "calibration": r.get("calibration"),
                     "frame": context.get("frame", 0), "channel": context.get("channel", 0)}
        fields = dict(
            sessionId=session_id, runId=run_id, status="succeeded",
            method="imagej.measure_roi",
            engine={"name": "labarchive.adapters.imagej", "version": "1.0.0",
                    "imagejVersion": r.get("imagejVersion")},
            paramsDigest="sha256:" + sha256_hex(canonical_json(params_src)),
            inputDigest="sha256:" + sha256_hex(canonical_json(input_src)),
            inputVersions={image_id: image_version},
            currentVersions={image_id: image_version},
            outputs=outputs, diagnostics=[], applied=True, historyOnly=False,
            values=values,
            resultsTable=copy.deepcopy(r.get("resultsTable")),
            resultsTableColumns=copy.deepcopy(r.get("resultsTableColumns")),
            resultsTableRowString=r.get("resultsTableRowString"),
            imagejRoi=r.get("roi"),
            calibration=copy.deepcopy(r.get("calibration")),
            rawPixelHash=r.get("rawPixelHash"),
            imagejVersion=r.get("imagejVersion"),
            pixelCount=r.get("pixelCount"), width=r.get("width"),
            height=r.get("height"), bitDepth=r.get("bitDepth"),
            imageId=image_id, imageVersion=image_version,
            profile=context.get("profile"), frame=context.get("frame", 0),
            channel=context.get("channel", 0),
            coordinateSystem=copy.deepcopy(context.get("coordinateSystem")),
        )
        if context.get("requestId"):
            fields["requestId"] = context["requestId"]
        return ok(**fields, traceId=self._trace())

    def render_display(self, image_id, window_low, window_high, brightness, contrast,
                       output_bit_depth, rotation):
        err = self._ensure_process()
        if err is not None:
            return err
        self._preview_seq += 1
        preview_path = self.workdir / "previews" / ("display-%04d.bin" % self._preview_seq)
        resp = self._rpc("render_display", {
            "imageId": image_id, "windowLow": window_low, "windowHigh": window_high,
            "brightness": brightness, "contrast": contrast,
            "outputBitDepth": output_bit_depth, "rotation": rotation,
            "previewPath": str(preview_path),
        })
        if not resp.get("ok"):
            return resp
        r = copy.deepcopy(resp["result"])
        if preview_path.is_file():
            actual = hashlib.sha256(preview_path.read_bytes()).hexdigest()
            if actual != r.get("previewSha256"):
                return error_response("validation_failed", "display preview file hash mismatch",
                                      reason="display_preview_hash_mismatch",
                                      recoverable=True, actions=("retry",),
                                      trace_id=self._trace())
        return ok(display=r, rawPixelHash=r.get("rawPixelHash"),
                  displayHash=r.get("displayHash"), previewPath=str(preview_path),
                  previewSha256=r.get("previewSha256"),
                  width=r.get("width"), height=r.get("height"),
                  outputBitDepth=r.get("outputBitDepth"), rotation=r.get("rotation"),
                  changedRawPixels=False, traceId=self._trace())

    def threshold(self, image_id, low, high):
        resp = self._rpc("threshold", {"imageId": image_id, "low": low, "high": high})
        if not resp.get("ok"):
            return resp
        return ok(threshold=copy.deepcopy(resp["result"]), traceId=self._trace())

    def particle_analysis(self, image_id, low, high, min_size=0.0, max_size=None):
        params = {"imageId": image_id, "low": low, "high": high, "minSize": min_size}
        if max_size is not None:
            params["maxSize"] = max_size
        resp = self._rpc("particle_analysis", params)
        if not resp.get("ok"):
            return resp
        return ok(particles=copy.deepcopy(resp["result"]), traceId=self._trace())

    def save_image(self, image_id, path, fmt="tiff"):
        resp = self._rpc("save_image", {"imageId": image_id, "path": str(path), "format": fmt})
        if not resp.get("ok"):
            return resp
        return ok(saved=copy.deepcopy(resp["result"]), traceId=self._trace())

    # ---------------- metrics ----------------
    def rss_kb(self):
        if self._proc is None:
            return None
        try:
            out = subprocess.check_output(["ps", "-o", "rss=", "-p", str(self._proc.pid)],
                                          text=True, timeout=5).strip()
            return int(out) if out else None
        except Exception:
            return None

    def stats(self):
        times = list(self.call_times_ms)
        hot = times[1:] if len(times) > 1 else []
        return {
            "pid": self._proc.pid if self._proc else None,
            "alive": bool(self._proc and self._proc.poll() is None),
            "startupMs": self.startup_ms,
            "callCount": self.call_count,
            "callTimesMs": times,
            "meanHotMs": (sum(hot) / len(hot)) if hot else None,
            "maxMs": max(times) if times else None,
            "rssKb": self.rss_kb(),
            "helper": copy.deepcopy(self.helper_info),
            "javaPath": str(self.java_path) if self.java_path else None,
            "jarPath": str(self.jar_path) if self.jar_path else None,
            "helperClasses": str(self.helper_classes) if self.helper_classes else None,
        }


__all__ = ["DEFAULT_HELPER_CLASSES", "DEFAULT_JAR", "DEFAULT_JAVA", "ImageJEngine"]
