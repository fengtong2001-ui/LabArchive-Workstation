#!/usr/bin/env python3
"""Offline integration and package verification for V0.8.6-P2 (v0.8.6).

All document fixtures and mutations are confined to TemporaryDirectory roots.
The test launches the packaged Python bridge directly, never launches the .app GUI.
"""
from __future__ import annotations

import hashlib
import base64
import json
import os
import re
import shutil
import subprocess
import struct
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
APP = ROOT / "构建" / "mac-app" / "实验档案工作站.app"
BRIDGE = APP / "Contents" / "Resources" / "AppRuntime" / "runtime" / "mac_bridge.py"
EVIDENCE = ROOT / "docs" / "workstation" / "evidence" / "V086-P2"
LEGACY_EVIDENCE = ROOT / "docs" / "workstation" / "evidence" / "MAC-APP-02"
PROTECTED_BASELINE = LEGACY_EVIDENCE / "00-protected-baseline.json"
PY_ASSERTION_COUNT = 0

sys.dont_write_bytecode = True
from runtime.gel_profile import analyze_pixels, safe_relative_ratio


class Failure(AssertionError):
    pass


_RUNTIME_PNG_DECODER = None


def decode_png_with_runtime(data):
    """Exercise runtime.image_channels._decode_png without importing a protected layer."""
    global _RUNTIME_PNG_DECODER
    if _RUNTIME_PNG_DECODER is None:
        source = ROOT / "runtime" / "image_channels.py"
        namespace = {"__name__": "mac_app_02_runtime_image_channels_test", "__file__": str(source)}
        exec(compile(source.read_text(encoding="utf-8"), str(source), "exec"), namespace, namespace)
        _RUNTIME_PNG_DECODER = namespace["_decode_png"]
    return _RUNTIME_PNG_DECODER(data)


def require(condition, message):
    global PY_ASSERTION_COUNT
    PY_ASSERTION_COUNT += 1
    if not condition:
        raise Failure(message)


def sha(path):
    h = hashlib.sha256()
    with open(str(path), "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class RPCClient:
    def __init__(self, bridge_path, cwd, env, log_path):
        self.seq = 0
        self.proc = subprocess.Popen(
            ["/usr/bin/python3", str(bridge_path)], cwd=str(cwd), env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=open(str(log_path), "wb"), text=True, encoding="utf-8", bufsize=1)
        self.stderr_path = log_path
        self.cwd = Path(cwd)
        self.preview_counter = 0
        self.preview_verifications = []
        self.closed = False

    def raw(self, method, params=None):
        self.seq += 1
        request_id = self.seq
        request = {"id": request_id, "method": method, "params": params or {}}
        self.proc.stdin.write(json.dumps(request, ensure_ascii=False, separators=(",", ":")) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        require(bool(line), "bridge closed stdout before returning JSON Lines response for " + method)
        response = json.loads(line)
        require(response.get("id") == request_id, "RPC response id did not match request id")
        require("ok" in response and "result" in response and "error" in response,
                "RPC response missed structured fields")
        return response

    def call(self, method, params=None):
        response = self.raw(method, params)
        require(response.get("ok") is True, "%s failed: %s" % (method, response.get("error")))
        result = response["result"]
        if isinstance(result, dict) and result.get("previewDataURL"):
            self._verify_preview_png(result)
        return result

    def _verify_preview_png(self, result):
        data_url = result.get("previewDataURL") or ""
        require(data_url.startswith("data:image/png;base64,"),
                "previewDataURL must be declared as PNG base64")
        try:
            png = base64.b64decode(data_url.split(",", 1)[1], validate=True)
        except Exception as exc:
            raise Failure("previewDataURL base64 is invalid: %s" % exc)
        require(png[:8] == b"\x89PNG\r\n\x1a\n",
                "previewDataURL payload is not a PNG stream")
        try:
            width, height, bit_depth, channels, bytes_per_channel, rows = decode_png_with_runtime(png)
        except Exception as exc:
            raise Failure("runtime _decode_png rejected the preview payload: %s" % exc)
        require((width, height) == (result.get("previewWidth"), result.get("previewHeight")),
                "PNG decoder dimensions disagree with preview response")
        require(bit_depth == 8 and channels == 1 and bytes_per_channel == 1,
                "display PNG must decode to 8-bit grayscale pixels")
        summary = result.get("summary") or {}
        rotation = float(result.get("previewRotation", 0))
        if result.get("rotationAppliedToPixels"):
            expected = (summary.get("width"), summary.get("height"))
        else:
            expected = ((summary.get("height"), summary.get("width")) if int(rotation) % 360 in (90, 270)
                        else (summary.get("width"), summary.get("height")))
        require((width, height) == expected, "display preview dimensions do not follow source dimensions/rotation")
        self.preview_counter += 1
        preview_file = self.cwd / ("preview-verify-%03d.png" % self.preview_counter)
        try:
            preview_file.write_bytes(png)
            check = subprocess.run(["/usr/bin/sips", "-g", "pixelWidth", "-g", "pixelHeight", str(preview_file)],
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            require(check.returncode == 0, "sips could not decode returned preview PNG")
            match = re.search(r"pixelWidth:\s*(\d+).*?pixelHeight:\s*(\d+)", check.stdout, re.S)
            require(match is not None and (int(match.group(1)), int(match.group(2))) == (width, height),
                    "sips preview dimensions disagree with _decode_png")
        finally:
            try:
                preview_file.unlink()
            except OSError:
                pass
        self.preview_verifications.append({"width": width, "height": height, "rotationDeg": rotation,
                                           "sourceBitDepth": summary.get("bitDepth"),
                                           "previewOutputBitDepth": result.get("previewOutputBitDepth"),
                                           "previewPNGBitDepth": bit_depth, "sipsDecoded": True,
                                           "pngBytes": len(png)})

    def close(self):
        if self.closed:
            return
        try:
            if self.proc.poll() is None:
                response = self.raw("runtime.close")
                require(response.get("ok") is True, "runtime.close did not return ok")
                self.proc.stdin.close()
                self.proc.wait(timeout=20)
        finally:
            self.closed = True
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
            try:
                self.proc.stdout.close()
            except Exception:
                pass


def child_imagej_pids(parent_pid):
    output = subprocess.check_output(["/bin/ps", "-axo", "pid=,ppid=,command="], text=True, errors="replace")
    found = []
    for line in output.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3:
            continue
        try:
            pid, ppid = int(parts[0]), int(parts[1])
        except ValueError:
            continue
        if ppid == parent_pid and "ImageJHelper" in parts[2]:
            found.append(pid)
    return found


def process_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def create_env(resources, presets_path=None):
    env = dict(os.environ)
    env.pop("MAC_APP_03_REAL_IMAGE", None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if presets_path is not None:
        env["LABARCHIVE_USER_PRESETS_PATH"] = str(presets_path)
    else:
        env["LABARCHIVE_USER_PRESETS_PATH"] = str(Path(tempfile.gettempdir()) / "labarchive-mac07-isolated-presets.json")
    imagej = resources / "ImageJ"
    env["LABARCHIVE_IMAGEJ_JAVA"] = str(imagej / "jre-21/Contents/Home/bin/java")
    env["LABARCHIVE_IMAGEJ_JAR"] = str(imagej / "ij-1.54p.jar")
    env["LABARCHIVE_IMAGEJ_HELPER_CLASSES"] = str(imagej / "helper/ImageJHelper.class")
    return env


def update_zip_comment(path, comment):
    tmp = path.with_name(path.name + ".external-edit.tmp")
    with zipfile.ZipFile(path, "r") as source:
        entries = [(info, source.read(info.filename)) for info in source.infolist()]
        zip_comment = comment.encode("utf-8")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as target:
        target.comment = zip_comment
        for info, payload in entries:
            target.writestr(info, payload)
    os.replace(str(tmp), str(path))


def tiny_gray_tiff():
    width, height = 8, 4
    pixels = bytes(200 if 2 <= x < 6 and 1 <= y < 3 else 10
                   for y in range(height) for x in range(width))
    return gray_tiff(width, height, pixels)


def gray_tiff(width, height, pixels):
    strip_offset = 8 + 2 + 10 * 12 + 4
    entries = []
    def short(tag, value):
        entries.append(struct.pack("<HHI", tag, 3, 1) + struct.pack("<H", value) + b"\0\0")
    def long(tag, value):
        entries.append(struct.pack("<HHII", tag, 4, 1, value))
    short(256, width)
    short(257, height)
    short(258, 8)
    short(259, 1)
    short(262, 1)
    long(273, strip_offset)
    short(277, 1)
    long(278, height)
    long(279, len(pixels))
    short(284, 1)
    return struct.pack("<2sHI", b"II", 42, 8) + struct.pack("<H", len(entries)) + \
        b"".join(entries) + struct.pack("<I", 0) + pixels


def synthetic_png(width, height, pixels, channels=1):
    if channels not in (1, 3, 4) or len(pixels) != width * height * channels:
        raise ValueError("invalid PNG pixel buffer")
    raw = b"".join(b"\0" + pixels[y * width * channels:(y + 1) * width * channels]
                   for y in range(height))
    def chunk(name, payload):
        return (struct.pack(">I", len(payload)) + name + payload +
                struct.pack(">I", zlib.crc32(name + payload) & 0xffffffff))
    color_type = 0 if channels == 1 else (2 if channels == 3 else 6)
    header = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")


def synthetic_png16(width, height, values):
    if len(values) != width * height:
        raise ValueError("invalid 16-bit grayscale pixel count")
    rows = []
    for y in range(height):
        row = b"".join(struct.pack(">H", int(v)) for v in values[y * width:(y + 1) * width])
        rows.append(b"\0" + row)
    def chunk(name, payload):
        return (struct.pack(">I", len(payload)) + name + payload +
                struct.pack(">I", zlib.crc32(name + payload) & 0xffffffff))
    header = struct.pack(">IIBBBBB", width, height, 16, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"".join(rows), 6)) + chunk(b"IEND", b"")


def decoded_preview_pixels(response):
    raw = base64.b64decode(response["previewDataURL"].split(",", 1)[1], validate=True)
    width, height, bit_depth, channels, bpc, rows = decode_png_with_runtime(raw)
    require(bit_depth == 8 and channels == 1 and bpc == 1,
            "display PNG pixels are not 8-bit grayscale")
    return width, height, [value for row in rows for value in row]


def run_backend_scenarios(tmp_root):
    require(BRIDGE.is_file(), "packaged bridge is missing from the .app Resources")
    resources = APP / "Contents" / "Resources"
    presets_file = tmp_root / "user_presets.json"
    env = create_env(resources, presets_path=presets_file)
    env["TMPDIR"] = str(tmp_root)
    arbitrary_cwd = tmp_root / "unrelated-cwd"
    arbitrary_cwd.mkdir()
    stderr1 = tmp_root / "bridge-1.stderr.log"
    client = RPCClient(BRIDGE, arbitrary_cwd, env, stderr1)
    python_pid = client.proc.pid
    helper_pids = []
    record = {"bridge": str(BRIDGE), "workingDirectory": str(arbitrary_cwd), "pythonPid": python_pid}
    try:
        ping = client.call("ping")
        require(ping["pid"] == python_pid, "bridge ping pid did not match child process")
        project_a = client.call("project.create_demo", {"parent": str(tmp_root)})
        path_a = Path(project_a["projectPath"])
        require(path_a.is_dir() and project_a["fileCount"] >= 8, "demo project did not create real files")
        require(project_a["coreProjectStore"]["assetCount"] > 0 and
                project_a["coreProjectStore"]["originalWriteEnabled"] is False,
                "core/project store is not active with its original-write gate closed")
        required_files = [project_a["roles"][k] for k in
                          ("experiment", "control", "grayRecords", "document", "references", "image")]
        require(all((path_a / rel).is_file() for rel in required_files), "demo artifacts are not on disk")
        initial_hashes = {item["path"]: sha(path_a / item["path"]) for item in project_a["files"]}
        record["demo"] = {"path": str(path_a), "files": required_files,
                          "initialHashes": initial_hashes,
                          "coreProjectStore": project_a["coreProjectStore"]}
        escape = client.raw("grid.open", {"role": "experiment", "path": "../outside.xlsx"})
        require(escape["ok"] is False and escape["error"]["code"] == "permission_denied",
                "bridge accepted a path that escapes the selected project directory")

        initial_stats = client.call("stats.view")
        initial_p = initial_stats["result"]["values"]["pValue"]
        require(initial_stats["experiment"][0]["id"] == "0007", "leading-zero ID was not loaded as text")
        initial_frozen = client.call("document.view")["frozen"]["display"]

        tiff_rel = "images/wb-band-01.tif"
        (path_a / tiff_rel).write_bytes(tiny_gray_tiff())
        initial_hashes[tiff_rel] = sha(path_a / tiff_rel)
        tiff = client.call("image.open", {"path": tiff_rel})
        require(tiff["engine"] == "ImageJ1" and tiff["summary"]["width"] == 8 and
                tiff["summary"]["height"] == 4, "ImageJ1 did not open the real TIFF fixture")
        client.call("image.roi", {"x": 2, "y": 1, "width": 4, "height": 2})
        require(tiff["previewDataURL"].startswith("data:image/png;base64,"),
                "TIFF did not produce a real ImageJ preview")
        tiff_result = client.call("image.measure")["measurement"]
        require(tiff_result["mean"] == 200.0 and tiff_result["intDen"] == 1600.0,
                "ImageJ TIFF ROI measurement differs from synthetic pixel ground truth")
        client.call("image.open", {"path": project_a["roles"]["image"]})

        image = client.call("image.open", {"path": project_a["roles"]["image"]})
        require(image["engine"] == "ImageJ1" and image["summary"]["width"] == 8,
                "ImageJ1 did not open the real PNG image")
        client.call("image.roi", {"x": 2, "y": 1, "width": 4, "height": 2})
        wb_before_measure = client.call("grid.view", {"role": "wb"})
        wb_rows_before_measure = len(wb_before_measure["rows"])
        measured = client.call("image.measure")["measurement"]
        require(measured["mean"] == 200.0 and measured["intDen"] == 1600.0,
                "ImageJ ROI mean/integrated density differ from synthetic pixel ground truth")
        gray = client.call("grid.view", {"role": "wb"})
        require(gray["path"] == "gray_records.xlsx" and gray["rows"][-1]["cells"]["D"]["value"] == 200.0,
                "ImageJ result was not appended through the grid workbook session")
        require(sha(path_a / project_a["roles"]["grayRecords"]) == initial_hashes[project_a["roles"]["grayRecords"]],
                "ImageJ measurement unexpectedly changed the original workbook before step 3")
        helper_pids = child_imagej_pids(python_pid)
        require(bool(helper_pids), "ImageJ Java helper was not a child of this bridge process")
        record["imagej"] = {"pids": helper_pids, "roi": [2, 1, 4, 2],
                             "mean": measured["mean"], "intDen": measured["intDen"],
                             "previewBytes": len(image["previewDataURL"]),
                             "tiff": {"path": tiff_rel, "mean": tiff_result["mean"],
                                      "intDen": tiff_result["intDen"]}}

        exp = client.call("grid.open", {"role": "experiment"})
        exp_row = next(row for row in exp["rows"] if row["row"] == 2)
        require(exp_row["cells"]["A"]["value"] == "0007" and
                exp_row["cells"]["A"]["valueType"] == "text", "workbook lost text identifier semantics")
        client.call("grid.edit", {"role": "experiment", "cell": "B2", "value": "2", "valueType": "number"})
        p_exp_edit = client.call("stats.view")["result"]["values"]["pValue"]
        require(p_exp_edit != initial_p, "Prism statistics did not recompute after real workbook edit")
        dynamic_after_exp = client.call("document.view")
        require(dynamic_after_exp["dynamic"]["display"] != "P = %.11f" % initial_p,
                "dynamic document field did not follow data edit")
        require(dynamic_after_exp["frozen"]["display"] == initial_frozen,
                "frozen document field changed without explicit upgrade")
        client.call("history.undo", {"role": "experiment"})
        require(client.call("grid.view", {"role": "experiment"})["rows"][1]["cells"]["B"]["value"] == 1,
                "experiment session undo did not restore its cell")
        require(abs(client.call("stats.view")["result"]["values"]["pValue"] - initial_p) < 1e-14,
                "undo did not recompute the original experiment statistics")
        client.call("history.redo", {"role": "experiment"})

        client.call("grid.open", {"role": "control"})
        client.call("grid.edit", {"role": "control", "cell": "B2", "value": "8", "valueType": "number"})
        p_ctrl_edit = client.call("stats.view")["result"]["values"]["pValue"]
        client.call("history.undo", {"role": "control"})
        require(client.call("grid.view", {"role": "control"})["rows"][1]["cells"]["B"]["value"] == 4,
                "control session undo was not isolated")
        require(client.call("grid.view", {"role": "experiment"})["rows"][1]["cells"]["B"]["value"] == 2,
                "control undo changed the experiment session")
        client.call("history.redo", {"role": "control"})
        welch = client.call("stats.set_welch", {"welch": True})
        require(welch["result"]["parameters"]["equal_variance"] is False and
                abs(welch["result"]["values"]["df"] - round(welch["result"]["values"]["df"])) > 1e-6,
                "Welch correction did not produce its actual unequal-variance degrees of freedom")
        record["statistics"] = {"pInitial": initial_p, "pExperimentEdit": p_exp_edit,
                                 "pControlEdit": p_ctrl_edit,
                                 "pWelch": welch["result"]["values"]["pValue"],
                                 "welch": welch["result"]["values"],
                                 "sampleId": "0007"}

        measurement_undo_count = gray["undo"] - wb_before_measure["undo"]
        require(measurement_undo_count == 1, "expected one atomic row and header transaction")
        # The row and any missing schema headers share one transaction.
        for _ in range(measurement_undo_count):
            client.call("history.undo", {"role": "wb"})
        require(len(client.call("grid.view", {"role": "wb"})["rows"]) == wb_rows_before_measure,
                "WB measurement route undo did not remove its appended draft row")
        for _ in range(measurement_undo_count):
            client.call("history.redo", {"role": "wb"})
        refs = client.call("references.view")
        require(len(refs["duplicates"]) == 1, "reference duplicate detection did not find duplicate DOI")
        first_group = refs["duplicates"][0]["entryIds"]
        client.call("references.merge", {"primaryId": first_group[0], "duplicateId": first_group[1]})
        require(not client.call("references.view")["duplicates"], "reference merge did not remove duplicate group")
        client.call("history.undo", {"role": "refs"})
        require(len(client.call("references.view")["duplicates"]) == 1,
                "reference merge undo did not restore duplicate entries")
        client.call("history.redo", {"role": "refs"})

        doc = client.call("document.view")
        entry_id = client.call("references.view")["entries"][0]["entryId"]
        doc = client.call("document.insert_citation", {"entryId": entry_id, "page": "42"})
        require(doc["citations"] and doc["bibliography"], "citation insertion/bibliography did not update the document")
        doc = client.call("document.citation_style", {"style": "author-year"})
        require("Chen" in doc["citations"][0]["displayText"], "author-year style was not applied to live citation")
        body_len = len(doc["blocks"])
        client.call("document.insert_text", {"text": "可撤销正文变更"})
        client.call("history.undo", {"role": "paper"})
        require(len(client.call("document.view")["blocks"]) == body_len,
                "paper session undo did not restore paragraph list")
        client.call("history.redo", {"role": "paper"})
        upgraded = client.call("document.upgrade_frozen")
        require(upgraded["frozen"]["display"] != initial_frozen,
                "explicit frozen upgrade did not create a new snapshot from current analysis")
        record["document"] = {"dynamic": upgraded["dynamic"], "frozen": upgraded["frozen"],
                              "citations": upgraded["citations"], "bibliography": upgraded["bibliography"]}

        source_before = {rel: sha(path_a / rel) for rel in initial_hashes}
        stage1 = client.call("files.save_draft")
        require(stage1["originalsUnchanged"] and stage1["files"], "step 1 did not store actual workspace drafts")
        require(all(sha(path_a / rel) == digest for rel, digest in source_before.items()),
                "original bytes changed in step 1")
        stage2 = client.call("files.confirm")
        require(stage2["originalsUnchanged"] and stage2["versionId"], "step 2 did not create a project version")
        require(all(sha(path_a / rel) == digest for rel, digest in source_before.items()),
                "original bytes changed in step 2")
        record["archive"] = {"step1": stage1, "step2": stage2,
                              "originalHashesUnchangedThroughStep2": True}
    finally:
        client.close()
    require(client.proc.poll() is not None, "Python bridge process survived runtime.close")
    for pid in helper_pids:
        require(not process_alive(pid), "ImageJ Java helper survived bridge shutdown: %s" % pid)
    record["firstProcess"] = {"pythonExit": client.proc.returncode,
                              "imagejPidsAfterClose": [pid for pid in helper_pids if process_alive(pid)]}

    # Confirmed sessions and workbooks must survive a clean process restart.
    stderr2 = tmp_root / "bridge-2.stderr.log"
    client = RPCClient(BRIDGE, arbitrary_cwd, env, stderr2)
    try:
        reopened = client.call("project.open", {"path": str(path_a)})
        require(reopened["saveStage"] == "confirmed", "confirmed project state was not recovered after reopen")
        require(client.call("grid.view", {"role": "experiment"})["rows"][1]["cells"]["B"]["value"] == 2,
                "confirmed workbook draft was not rehydrated after process restart")
        require(client.call("stats.view")["result"]["values"]["pValue"] == record["statistics"]["pWelch"],
                "reopened statistics do not correspond to confirmed workbook data")
        require(all(sha(path_a / rel) == digest for rel, digest in source_before.items()),
                "confirmed reopen changed original bytes before step 3")
        committed = client.call("files.commit")
        require(committed["backupCreated"] and len(committed["committed"]) >= 4,
                "step 3 did not commit multiple real artifacts with backups")
        for item in committed["committed"]:
            require((path_a / ".labarchive_backups").is_dir(), "FileIO backup directory is missing")
            backups = list(path_a.rglob(Path(item["path"]).name + ".tx-*.bak"))
            require(backups, "automatic backup is missing for %s" % item["path"])
            require(sha(path_a / item["path"]) != source_before[item["path"]],
                    "committed file hash did not change: %s" % item["path"])
        record["archive"]["step3"] = committed
    finally:
        client.close()

    # Verify persisted edit state, then exercise external-change blocking and safe recovery.
    stderr3 = tmp_root / "bridge-3.stderr.log"
    client = RPCClient(BRIDGE, arbitrary_cwd, env, stderr3)
    try:
        reopened = client.call("project.open", {"path": str(path_a)})
        require(client.call("grid.view", {"role": "experiment"})["rows"][1]["cells"]["A"]["value"] == "0007",
                "reopened XLSX text identifier lost leading zero")
        doc_after_reopen = client.call("document.view")
        require(doc_after_reopen["dynamic"]["display"] and doc_after_reopen["frozen"]["display"],
                "dynamic/frozen document metadata did not survive confirmed commit and reopen")
        conflict_rel = reopened["roles"]["control"]
        report_rel = reopened["roles"]["document"]
        client.call("grid.edit", {"role": "control", "cell": "B3", "value": "7", "valueType": "number"})
        client.call("files.save_draft")
        client.call("files.confirm")
        report_sha_before = sha(path_a / report_rel)
        update_zip_comment(path_a / conflict_rel, "external-change-MAC-APP-02")
        external_sha = sha(path_a / conflict_rel)
        conflict = client.raw("files.commit")
        require(conflict["ok"] is False and conflict["error"]["code"] == "fingerprint_mismatch",
                "external SHA-256 change did not block original overwrite")
        require(sha(path_a / report_rel) == report_sha_before and sha(path_a / conflict_rel) == external_sha,
                "conflict detection allowed a partial multi-file overwrite")
        saved_copy = client.call("files.save_as", {"path": conflict_rel})
        require((path_a / saved_copy["path"]).is_file() and sha(path_a / saved_copy["path"]) == saved_copy["sha256"],
                "safe copy was not written as a separate real project file")
        reloaded = client.call("files.reload", {"path": conflict_rel})
        require(reloaded["reloaded"] and sha(path_a / conflict_rel) == external_sha,
                "reload did not preserve externally modified original bytes")
        require(client.call("grid.view", {"role": "control"})["rows"][2]["cells"]["B"]["value"] == 5,
                "reload did not discard the conflicting staged value")
        record["conflict"] = {"error": conflict["error"], "externalSha256": external_sha,
                              "reportSha256Unchanged": True, "safeCopy": saved_copy,
                              "reload": reloaded}

        # Switching projects must isolate sessions and retire the old helper.
        project_b = client.call("project.create_demo", {"parent": str(tmp_root)})
        require(project_b["projectPath"] != str(path_a), "new demo project reused an existing project path")
        b_grid = client.call("grid.view", {"role": "experiment"})
        require(b_grid["rows"][1]["cells"]["A"]["value"] == "0007" and
                b_grid["rows"][1]["cells"]["B"]["value"] == 1,
                "switching projects leaked the previous project's edited workbook")
        bib_rel = "references-extra.bib"
        (Path(project_b["projectPath"]) / bib_rel).write_text(
            "@article{bibone, title={Local BibTeX entry}, author={Doe, Jane}, year={2023}, doi={10.5555/mac.01}}\n"
            "@article{bibtwo, title={Local BibTeX duplicate}, author={Doe, Jane}, year={2023}, doi={10.5555/mac.01}}\n",
            encoding="utf-8")
        client.call("project.files")
        bib = client.call("references.open", {"path": bib_rel})
        require(len(bib["entries"]) == 2 and len(bib["duplicates"]) == 1,
                "BibTeX library was not read through the references backend")
        bib_sha = sha(Path(project_b["projectPath"]) / bib_rel)
        require(any(item["exists"] for item in bib["attachmentChecks"]),
                "project attachment existence check did not find the sample PDF")
        bib_group = bib["duplicates"][0]["entryIds"]
        client.call("references.merge", {"primaryId": bib_group[0], "duplicateId": bib_group[1]})
        ref_draft = client.call("files.save_draft")
        require(any(item.get("kind") == "reference-library" for item in ref_draft["files"]),
                "references-only draft did not persist a real project state record")
        ref_version = client.call("files.confirm")
        require(any(item.get("kind") == "reference-library" for item in ref_version["files"]) and
                sha(Path(project_b["projectPath"]) / bib_rel) == bib_sha,
                "references-only confirmation changed the BibTeX source file")
        reopened_b = client.call("project.open", {"path": project_b["projectPath"]})
        require(reopened_b["saveStage"] == "confirmed" and
                not client.call("references.view")["duplicates"],
                "references-only confirmed merge did not survive project reopen")
        refs_commit = client.call("files.commit")
        require(bib_rel not in [item["path"] for item in refs_commit["committed"]] and
                sha(Path(project_b["projectPath"]) / bib_rel) == bib_sha,
                "references-only commit did not retain source bytes and internal project version")
        client.call("image.open", {"path": project_b["roles"]["image"]})
        switch_pids = child_imagej_pids(client.proc.pid)
        require(bool(switch_pids), "switched project did not start ImageJ helper")
        client.call("project.open", {"path": str(path_a)})
        for pid in switch_pids:
            require(not process_alive(pid), "project switch left the old ImageJ helper alive")
        record["projectIsolation"] = {"firstProject": str(path_a), "secondProject": project_b["projectPath"],
                                       "newProjectExperimentValue": b_grid["rows"][1]["cells"]["B"]["value"],
                                       "bibtexEntries": len(bib["entries"]),
                                       "bibtexDuplicates": len(bib["duplicates"]),
                                       "referencesOnlyDraft": ref_draft,
                                       "referencesOnlyVersion": ref_version,
                                       "referencesOnlyCommit": refs_commit,
                                       "switchHelperPids": switch_pids,
                                       "helpersAliveAfterSwitch": [pid for pid in switch_pids if process_alive(pid)]}

        # Isolate the references-only lifecycle so it exercises the no-original-files branch.
        ref_only_root = tmp_root / "references-only-project"
        ref_only_root.mkdir()
        ref_only_rel = "library.ris"
        ref_only_path = ref_only_root / ref_only_rel
        ref_only_path.write_text(
            "TY  - JOUR\nTI  - Standalone library record\nAU  - Doe, Jane\nPY  - 2023\nDO  - 10.7777/only.01\nER  -\n\n"
            "TY  - JOUR\nTI  - Standalone library duplicate\nAU  - Doe, Jane\nPY  - 2023\nDO  - 10.7777/only.01\nER  -\n",
            encoding="utf-8")
        ref_only_sha = sha(ref_only_path)
        ref_only_project = client.call("project.open", {"path": str(ref_only_root)})
        ref_only_refs = client.call("references.view")
        ref_only_group = ref_only_refs["duplicates"][0]["entryIds"]
        client.call("references.merge", {"primaryId": ref_only_group[0], "duplicateId": ref_only_group[1]})
        ref_only_draft = client.call("files.save_draft")
        ref_only_version = client.call("files.confirm")
        ref_only_reopen = client.call("project.open", {"path": str(ref_only_root)})
        require(ref_only_reopen["saveStage"] == "confirmed" and
                not client.call("references.view")["duplicates"],
                "standalone references-only project did not recover its confirmed merge")
        ref_only_commit = client.call("files.commit")
        require(ref_only_commit["originalsUnchanged"] is True and
                ref_only_commit["backupCreated"] is False and not ref_only_commit["committed"] and
                sha(ref_only_path) == ref_only_sha,
                "references-only third step rewrote a RIS source with no file draft")
        record["referencesOnlyProject"] = {"path": str(ref_only_root),
                                            "sourceSha256": ref_only_sha,
                                            "draft": ref_only_draft,
                                            "version": ref_only_version,
                                            "commit": ref_only_commit}
        v26 = run_v26_scenarios(client, tmp_root)
        record["v26"] = v26
        record["v27"] = run_v27_scenarios(client, tmp_root)
        from prism_checks import check_prism
        record["prism"]=check_prism(client,tmp_root,require)
        record["mac07"]=run_mac07_scenarios(client,tmp_root,env,presets_file)
        record["mac08"]=run_mac08_scenarios(client,tmp_root)
        record["mac09"]=run_mac09_scenarios(client,tmp_root)
        record["mac09a"]=run_mac09a_scenarios(client,tmp_root)
        record["mac10"]=run_mac10_scenarios(client,tmp_root)
        record["mac11"]=run_mac11_scenarios(client,tmp_root)
        record["mac11a"]=run_mac11a_scenarios(client,tmp_root,env)
        record["mac11b"]=run_mac11b_scenarios()
        record["mac12"]=run_mac12_scenarios(client,tmp_root)
        record["mac12a"]=run_mac12a_scenarios(client,tmp_root)
        record["mac12b"]=run_mac12b_scenarios(client,tmp_root)
        record["mac12c"]=run_mac12c_scenarios(client,tmp_root)
        record["v021"]=run_v021_thumbnail_scenarios(client,tmp_root)
        record["v051"]=run_v051_ux_clarity_scenarios(client,tmp_root)
        record["release"] = release_checks(client, tmp_root)
        preview_dims = {(item["width"], item["height"]) for item in client.preview_verifications}
        require(any(item["sourceBitDepth"] == 16 and item["previewOutputBitDepth"] == 16
                    for item in client.preview_verifications),
                "no returned 16-bit ImageJ display preview was validated as PNG")
        require(any(item["rotationDeg"] == 90 and (item["width"], item["height"]) == (3, 2)
                    for item in client.preview_verifications),
                "no rotated image.set_display preview was validated as a dimension-swapped PNG")
        require((1919, 149) in preview_dims,
                "wide 1919x149 ImageJ preview did not pass PNG decoder and sips dimensions")
    finally:
        all_helpers = child_imagej_pids(client.proc.pid)
        client.close()
        for pid in all_helpers:
            require(not process_alive(pid), "ImageJ Java helper survived final bridge shutdown: %s" % pid)
    require(client.proc.returncode == 0, "final bridge shutdown did not exit cleanly")
    record["finalProcess"] = {"pythonExit": client.proc.returncode,
                              "helperPidsAfterClose": [pid for pid in all_helpers if process_alive(pid)]}
    record["previewValidation"] = {"count": client.preview_counter,
                                   "decoder": "runtime.image_channels._decode_png plus /usr/bin/sips",
                                   "responses": client.preview_verifications}
    return record


def run_v26_scenarios(client, tmp_root):
    """Real RPC scenarios for color extraction, four quantification modes and step links."""
    report = {"colorChannels": {}, "formats": {}, "modes": {}, "statistics": {}, "persistence": {}}
    color_parent = tmp_root / "v26-color-project"
    color_parent.mkdir()
    color_project = client.call("project.create_demo", {"parent": str(color_parent)})
    color_root = Path(color_project["projectPath"])
    rgb_rel = "images/rgb-precision.png"
    rgb_path = color_root / rgb_rel
    pixels = bytearray()
    for _y in range(2):
        for value in (10, 20, 30, 40):
            pixels.extend((value, value + 40, value + 90))
    rgb_path.write_bytes(synthetic_png(4, 2, bytes(pixels), 3))
    rgb_sha = sha(rgb_path)
    expected = {"r": 25.0, "g": 65.0, "b": 115.0}
    for channel, expected_mean in expected.items():
        opened = client.call("image.open", {"path": rgb_rel, "channel": channel})
        client.call("image.roi", {"x": 0, "y": 0, "width": 4, "height": 2})
        result = client.call("image.measure", {"mode": "wb", "group": "RGB", "sample": channel,
                                               "backgroundMean": 0, "channel": channel})
        actual = result["measurement"]["mean"]
        require(abs(actual - expected_mean) < 1e-9, "RGB %s channel did not preserve the selected 8-bit pixels" % channel)
        require(opened["originalSha256"] == rgb_sha and sha(rgb_path) == rgb_sha,
                "color channel extraction changed the source bytes or lost the source SHA-256")
        require(result["channel"] == channel and result["measurement"]["channelName"] == channel,
                "image channel metadata was not returned with the measurement")
        report["colorChannels"][channel] = {"mean": actual, "sourceSha256": rgb_sha,
                                            "rawPixelHash": result["measurement"]["rawPixelHash"],
                                            "sourceUnchanged": sha(rgb_path) == rgb_sha}

    # Rotate the same source with two channels, then replace its bytes in place.
    for channel, first in (("r", 10), ("b", 100)):
        rotated = client.call("image.open", {"path": rgb_rel, "channel": channel, "rotationDeg": 90})
        require(decoded_preview_pixels(rotated)[2][0] == first, "cached channel leaked across rotation")
    rgb_path.write_bytes(synthetic_png(4, 2, bytes([22, 33, 44] * 8), 3))
    require(not client.raw("image.profile")["ok"], "profile accepted stale source")
    replaced = client.call("image.set_display", {"rotationDeg": -90})
    require(decoded_preview_pixels(replaced)[2] == [44] * 8, "same-path source replacement reused old pixels")
    rgb_path.write_bytes(synthetic_png(4, 2, bytes(pixels), 3))
    client.call("image.open", {"path": rgb_rel, "channel": "b", "rotationDeg": 0})
    for fmt, suffix in (("tiff", ".tiff"), ("jpeg", ".jpg")):
        converted = color_root / ("images/rgb-format" + suffix)
        proc = subprocess.run(["/usr/bin/sips", "-s", "format", fmt, str(rgb_path), "--out", str(converted)],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        require(proc.returncode == 0 and converted.is_file(), "sips could not create synthetic color %s: %s" % (fmt, proc.stdout))
        before_sha = sha(converted)
        opened = client.call("image.open", {"path": converted.relative_to(color_root).as_posix(), "channel": "g"})
        client.call("image.roi", {"x": 0, "y": 0, "width": 4, "height": 2})
        measured = client.call("image.measure", {"mode": "wb", "group": "format", "sample": fmt,
                                                  "backgroundMean": 0, "channel": "g"})["measurement"]
        require(opened["originalSha256"] == before_sha and sha(converted) == before_sha,
                "%s channel conversion changed the original file bytes" % fmt)
        require(50 <= measured["mean"] <= 80, "%s green-channel extraction is outside the known synthetic range" % fmt)
        if fmt == "jpeg":
            require("JPEG" in opened["precisionLimit"], "JPEG decode/8-bit precision limitation was not disclosed")
        report["formats"][fmt] = {"mean": measured["mean"], "sourceSha256": before_sha,
                                  "sourceUnchanged": sha(converted) == before_sha,
                                  "precisionLimit": opened["precisionLimit"]}

    wb_rel = color_project["roles"]["image"]
    wb = client.call("image.open", {"path": wb_rel, "channel": "gray"})
    require(wb["originalSha256"] == sha(color_root / wb_rel), "grayscale source SHA-256 was not returned")
    client.call("image.roi", {"x": 2, "y": 1, "width": 4, "height": 2})
    bg_result = client.call("image.measure", {"mode": "wb", "group": "WB-ctrl", "sample": "lane-1",
                                              "backgroundMean": 10, "referenceValue": 800})
    wb_row = bg_result["measurement"]
    require(wb_row["mean"] == 200.0 and wb_row["intDen"] == 1600.0 and
            wb_row["netIntDen"] == 1520.0 and abs(wb_row["ratio"] - 1.9) < 1e-12,
            "WB background subtraction or reference normalization did not use the ImageJ1 ROI result")
    report["modes"]["wb"] = {"mean": wb_row["mean"], "intDen": wb_row["intDen"],
                              "netIntDen": wb_row["netIntDen"], "ratio": wb_row["ratio"]}

    scratch0 = "images/scratch-0h.png"
    scratch24 = "images/scratch-24h.png"
    points0 = [[33, 0], [62, 0], [62, 63], [33, 63]]
    points24 = [[42, 0], [53, 0], [53, 63], [42, 63]]
    client.call("image.open", {"path": scratch0, "channel": "gray"})
    wound0 = client.call("image.measure", {"mode": "wound", "group": "wound-ctrl", "sample": "sample-1",
                                            "timepoint": "0h", "woundMethod": "polygon", "polygonClosed": True, "points": points0})["measurement"]
    client.call("image.open", {"path": scratch24, "channel": "gray"})
    wound24 = client.call("image.measure", {"mode": "wound", "group": "wound-ctrl", "sample": "sample-1",
                                             "timepoint": "24h", "woundMethod": "polygon", "polygonClosed": True, "points": points24})["measurement"]
    require(wound0["roi"]["kind"] == "polygon" and wound0["areaPx"] > wound24["areaPx"] > 0,
            "wound polygon ROIs were not measured with the expected shrinking area")
    require(wound24["baselineAreaPx"] == wound0["areaPx"] and 0 < wound24["healingRatePct"] < 100,
            "wound healing rate did not use the same-group 0h baseline")
    threshold_wound = client.call("image.measure", {"mode": "wound", "group": "wound-ctrl", "sample": "sample-1",
                                                    "timepoint": "48h", "woundMethod": "threshold",
                                                    "thresholdLow": 220, "thresholdHigh": 255})["measurement"]
    require(threshold_wound["method"] == "ImageJ1.threshold" and threshold_wound["areaPx"] > 0 and
            threshold_wound["healingRatePct"] > 0,
            "wound threshold assistance did not invoke ImageJ1 threshold or calculate healing")
    wound_stats = client.call("stats.configure", {"source": "image", "mode": "wound",
                                                  "metric": "healingRatePct", "timepoint": "24h", "channel": "gray"})
    require(wound_stats["timepoint"] == "24h" and wound_stats["result"] is None,
            "wound statistics mixed the 0h/24h timepoints or reported an undersampled P value")
    report["modes"]["wound"] = {"area0hPx": wound0["areaPx"], "area24hPx": wound24["areaPx"],
                                 "healingRate24hPct": wound24["healingRatePct"],
                                 "thresholdAreaPx": threshold_wound["areaPx"],
                                 "statsError": wound_stats["error"]}

    client.call("image.open", {"path": "images/transwell-ctrl.png", "channel": "r"})
    counted = client.call("image.particles", {"low": 200, "high": 255, "minSize": 40, "maxSize": 110})
    require(counted["automaticCount"] == 6 and len(counted["particles"]["particles"]) == 6,
            "ImageJ1 ParticleAnalyzer did not count the six synthetic Transwell spots")
    added = client.call("measurement.point", {"action": "add", "x": 5, "y": 5})
    first = counted["particles"]["particles"][0]
    deleted = client.call("measurement.point", {"action": "delete", "x": first["X"], "y": first["Y"]})
    require(added["netCount"] == 7 and deleted["netCount"] == 6 and
            deleted["manualAddCount"] == 1 and deleted["manualDeleteCount"] == 1,
            "Transwell manual add/delete did not update the live count")
    transwell = client.call("image.measure", {"mode": "transwell", "group": "ctrl", "sample": "field-1",
                                              "low": 200, "high": 255, "minSize": 40, "maxSize": 110})
    require(transwell["count"] == 6 and transwell["measurement"]["primaryMetric"] == "cellCount",
            "corrected Transwell count was not saved in the measurement workbook")
    report["modes"]["transwell"] = {"automatic": counted["automaticCount"],
                                     "manualAdded": deleted["manualAddCount"],
                                     "manualDeleted": deleted["manualDeleteCount"],
                                     "netCount": transwell["count"]}

    client.call("image.open", {"path": rgb_rel, "channel": "r"})
    calibration = client.call("image.calibration", {"pixelWidth": 0.5, "pixelHeight": 0.5, "unit": "um"})
    if_result = client.call("image.measure", {"mode": "if_ihc", "group": "IF", "sample": "field-1",
                                              "x": 0, "y": 0, "width": 2, "height": 2,
                                              "thresholdLow": 20, "thresholdHigh": 40})["measurement"]
    require(calibration["ok"] and abs(if_result["positiveAreaPct"] - 50.0) < 1e-9 and
            abs(if_result["areaUm2"] - 1.0) < 1e-9 and if_result["channelName"] == "r",
            "IF/IHC channel threshold fraction or ImageJ1 physical calibration is wrong")
    report["modes"]["if_ihc"] = {"channel": if_result["channelName"],
                                  "positiveAreaPct": if_result["positiveAreaPct"],
                                  "areaUm2": if_result["areaUm2"], "calibration": calibration["calibration"]}
    shape_rel = "images/roi-shapes.png"
    shape_pixels = bytes([v for _ in range(8 * 8) for v in (0, 50, 100)])
    (color_root / shape_rel).write_bytes(synthetic_png(8, 8, shape_pixels, 3))
    client.call("image.open", {"path": shape_rel, "channel": "r"})
    client.call("image.calibration", {"pixelWidth": 0.5, "pixelHeight": 0.5, "unit": "um"})
    ellipse_if = client.call("image.measure", {"mode": "if_ihc", "group": "shape", "sample": "ellipse",
                                               "kind": "ellipse", "x": 1, "y": 1, "width": 6, "height": 6,
                                               "thresholdLow": 0, "thresholdHigh": 0})["measurement"]
    polygon = [[1, 1], [6, 2], [5, 6], [2, 5]]
    polygon_if = client.call("image.measure", {"mode": "if_ihc", "group": "shape", "sample": "polygon",
                                               "polygonClosed": True, "points": polygon, "thresholdLow": 0, "thresholdHigh": 0})["measurement"]
    polygon_all = client.call("image.measure", {"mode": "if_ihc", "group": "shape", "sample": "polygon-all",
                                                "polygonClosed": True, "points": polygon, "thresholdLow": 0, "thresholdHigh": 255})["measurement"]
    require(ellipse_if["roiType"] == "ellipse" and ellipse_if["positiveAreaPct"] == 100.0 and
            abs(ellipse_if["areaUm2"] - ellipse_if["areaPx"] * 0.25) < 1e-9 and
            polygon_if["roiType"] == "polygon" and polygon_if["positiveAreaPct"] == 100.0 and
            abs(polygon_if["areaUm2"] - polygon_if["areaPx"] * 0.25) < 1e-9 and
            polygon_all["positiveAreaPct"] == 100.0,
            "ellipse/polygon zero-inclusive thresholds counted crop padding or used a mismatched ROI denominator")
    switched = client.call("image.open", {"path": shape_rel, "channel": "g"})
    green_if = client.call("image.measure", {"mode": "if_ihc", "group": "shape", "sample": "green-ellipse",
                                              "kind": "ellipse", "x": 1, "y": 1, "width": 6, "height": 6,
                                              "thresholdLow": 0, "thresholdHigh": 0})["measurement"]
    require(switched["channel"] == "g" and green_if["channelName"] == "g" and
            green_if["mean"] == 50 and abs(green_if["areaUm2"] - green_if["areaPx"] * 0.25) < 1e-9 and
            green_if["positiveAreaPct"] == 0.0,
            "changing the selected channel or ROI lost the active channel/physical calibration")
    wound_table=client.call("prism.table.import_image",dict(mode="wound"))["table"]
    single=client.call("prism.table.import_image",dict(mode="wound",timepoint="24h"))["table"]
    series=client.call("prism.table.import_image",dict(mode="wound",tableKind="xy"))["table"]
    tw_table=client.call("prism.table.import_image",dict(mode="transwell"))["table"]
    mixed=client.raw("prism.table.import_image",dict(mode="if_ihc"))
    iff=client.call("prism.table.import_image",dict(mode="if_ihc",channel="g"))["table"]
    require(wound_table["kind"]=="grouped" and wound_table["rowCount"]>=2 and single["kind"]=="column" and single["validCount"]==1
            and series["kind"]=="xy" and len(series["layout"]["cells"]["x-0001"])>=2,"wound timepoint filters")
    require(tw_table["validCount"] and not mixed["ok"] and mixed["error"]["reason"]=="mixed_channels" and iff["validCount"]==1,
            "mixed-channel guard and transwell/IF import")
    report["prismImports"]={"woundRows":wound_table["rowCount"],"single24h":single["validCount"],"xy":True,
                            "transwell":tw_table["validCount"],"mixedChannelsRejected":True,"ifGreen":iff["validCount"]}
    partial_rel = "images/roi-zero-boundary.png"
    partial = bytearray()
    for y in range(8):
        for x in range(8):
            red = 10 if 3 <= x < 5 and 3 <= y < 5 else 0
            partial.extend((red, 50, 100))
    (color_root / partial_rel).write_bytes(synthetic_png(8, 8, bytes(partial), 3))
    client.call("image.open", {"path": partial_rel, "channel": "r"})
    zero_boundary = client.call("image.measure", {"mode": "if_ihc", "group": "shape", "sample": "zero-boundary",
                                                   "x": 2, "y": 2, "width": 4, "height": 4,
                                                   "thresholdLow": 0, "thresholdHigh": 0})["measurement"]
    require(zero_boundary["areaPx"] == 16 and zero_boundary["positiveAreaPct"] == 75.0,
            "threshold range containing zero included pixels outside the rectangular ROI")
    report["modes"]["ifRoiShapes"] = {"ellipseAreaPx": ellipse_if["areaPx"],
                                       "ellipsePositivePct": ellipse_if["positiveAreaPct"],
                                       "polygonAreaPx": polygon_if["areaPx"],
                                       "polygonPositivePct": polygon_if["positiveAreaPct"],
                                       "polygonFullRangePct": polygon_all["positiveAreaPct"],
                                       "channelAfterSwitch": green_if["channelName"],
                                       "calibratedAreaUm2": green_if["areaUm2"],
                                       "zeroRangeRectPct": zero_boundary["positiveAreaPct"]}
    require(sha(rgb_path) == rgb_sha, "IF/IHC measurements changed the source RGB image")
    report["colorSourceSha256"] = rgb_sha

    # Test actual 16-bit big-endian preview data and ImageJ's post-rotation pixel order.
    sixteen_rel = "images/display16.png"
    sixteen_values = [0, 65535, 16384, 32768, 49152, 8192]
    (color_root / sixteen_rel).write_bytes(synthetic_png16(2, 3, sixteen_values))
    sixteen_source_sha = sha(color_root / sixteen_rel)
    preview0 = client.call("image.open", {"path": sixteen_rel, "channel": "gray", "profile": "fiji"})
    w0, h0, pixels0 = decoded_preview_pixels(preview0)
    require((w0, h0) == (2, 3) and pixels0 == [0, 255, 64, 128, 192, 32] and
            preview0["previewOutputBitDepth"] == 16 and preview0["summary"]["bitDepth"] == 16,
            "16-bit ImageJ preview is not scaled from big-endian uint16 to the correct 8-bit PNG pixels")
    client.call("image.roi", {"x": 0, "y": 0, "width": 1, "height": 1})
    before_rotate_measure = client.call("image.measure")["measurement"]
    preview90 = client.call("image.set_display", {"rotation": 90})
    w90, h90, pixels90 = decoded_preview_pixels(preview90)
    require((w90, h90) == (3, 2) and preview90["summary"]["bitDepth"] == 16 and pixels90 == [192, 64, 0, 32, 128, 255] and
            preview90["previewRotation"] == 90 and
            preview90["previewRawPixelHash"] != preview0["previewRawPixelHash"],
            "90-degree derived preview dimensions/pixel order are wrong")
    stale_roi = client.raw("image.measure", {})
    require(stale_roi.get("ok") is False and
            ((stale_roi.get("error") or {}).get("details") or {}).get("reason") == "no_active_roi",
            "rotation carried a stale pre-rotation ROI into the newly derived image")
    client.call("image.roi", {"x": 0, "y": 0, "width": 1, "height": 1})
    after_rotate_measure = client.call("image.measure")["measurement"]
    require(after_rotate_measure["mean"] == 49152.0 and after_rotate_measure["areaPx"] == 1 and
            before_rotate_measure["mean"] == 0.0 and sha(color_root / sixteen_rel) == sixteen_source_sha,
            "ImageJ did not measure the selected native 16-bit rotated channel or the source bytes changed")
    report["displayPreview"] = {"sourceBitDepth": 16, "outputBitDepth": 8,
                                 "pngBitDepth": 8, "rotation0": {"width": w0, "height": h0, "pixels": pixels0},
                                 "rotation90": {"width": w90, "height": h90, "pixels": pixels90},
                                 "rotatedRawHashDiffers": True, "staleROIRejected": True,
                                 "sourceUnchanged": True}

    stats_parent = tmp_root / "v26-stats-project"
    stats_parent.mkdir()
    stats_project = client.call("project.create_demo", {"parent": str(stats_parent)})
    stats_root = Path(stats_project["projectPath"])
    test_groups = {"A": [10, 12], "B": [20, 22], "C": [40, 42]}
    samples = {}
    for group in ("A", "B"):
        samples[group] = []
        for index, level in enumerate(test_groups[group], 1):
            rel = "images/stat-%s-%d.png" % (group, index)
            (stats_root / rel).write_bytes(synthetic_png(2, 2, bytes([level] * 4), 1))
            client.call("image.open", {"path": rel, "channel": "gray"})
            measured = client.call("image.measure", {"mode": "wb", "group": group,
                                                       "sample": "%s%d" % (group, index),
                                                       "x": 0, "y": 0, "width": 2, "height": 2,
                                                       "backgroundMean": 0})["measurement"]
            samples[group].append(measured["primaryValue"])
    ttest = client.call("stats.configure", {"source": "image", "mode": "wb", "metric": "netIntDen",
                                             "timepoint": "", "channel": "gray"})
    require(ttest["result"] and ttest["result"]["method"] == "ttest_independent_two_sample" and
            ttest["result"]["values"]["pValue"] is not None,
            "two-group image data did not use the real StatsEngine/Prism t-test")
    t_p = ttest["result"]["values"]["pValue"]
    frozen_before_anova = client.call("document.view")["frozen"]["display"]
    for group in ("C",):
        samples[group] = []
        for index, level in enumerate(test_groups[group], 1):
            rel = "images/stat-%s-%d.png" % (group, index)
            (stats_root / rel).write_bytes(synthetic_png(2, 2, bytes([level] * 4), 1))
            client.call("image.open", {"path": rel, "channel": "gray"})
            measured = client.call("image.measure", {"mode": "wb", "group": group,
                                                       "sample": "%s%d" % (group, index),
                                                       "x": 0, "y": 0, "width": 2, "height": 2,
                                                       "backgroundMean": 0})["measurement"]
            samples[group].append(measured["primaryValue"])
    anova = client.call("stats.configure", {"source": "image", "mode": "wb", "metric": "netIntDen",
                                             "timepoint": "", "channel": "gray"})
    require(anova["result"] and anova["result"]["method"] == "one_way_anova_fixed_samples" and
            anova["result"]["values"]["fValue"] > 0 and anova["result"]["values"]["pValue"] is not None,
            "three-group image data did not run the real Prism one_way_anova")
    pairwise = anova["result"].get("multipleComparisons") or {}
    require(pairwise.get("correctionMethod") == "holm" and len(pairwise.get("comparisons", [])) == 3,
            "Prism ANOVA pairwise Holm comparisons are missing or incomplete")
    f_independent = 0.0
    flat = [v for group in test_groups.values() for v in [value * 4 for value in group]]
    grand = sum(flat) / len(flat)
    means = [sum(value * 4 for value in values) / len(values) for values in test_groups.values()]
    between = sum(2 * (mean - grand) ** 2 for mean in means)
    within = sum(sum((value * 4 - mean) ** 2 for value in values)
                 for mean, values in zip(means, test_groups.values()))
    f_independent = (between / 2) / (within / 3)
    require(abs(anova["result"]["values"]["fValue"] - f_independent) < 1e-9,
            "one-way ANOVA F differs from the independent fixed-sample calculation")
    paper_after_anova = client.call("document.view")
    require(abs(paper_after_anova["dynamic"]["value"] - anova["result"]["values"]["pValue"]) < 1e-14 and
            paper_after_anova["frozen"]["display"] == frozen_before_anova,
            "ANOVA P did not link dynamically to paper or changed the frozen snapshot")
    svg = anova["svg"]
    require(svg and "<svg" in svg and "<circle" in svg and "var(--viz-" in svg,
            "statistics response did not render a real mean/SD/scatter SVG")
    source_workbook = client.call("stats.configure", {"source": "workbook"})
    require(source_workbook["result"] and source_workbook["source"] == "workbook" and
            client.call("document.view")["dynamic"]["value"] == source_workbook["result"]["values"]["pValue"],
            "switching to experiment/control workbook did not recompute and relink the paper P value")
    before_edit = t_p
    measure_grid = client.call("grid.view", {"role": "wb"})
    first_id = next(row["cells"]["A"]["value"] for row in measure_grid["rows"]
                    if row["cells"].get("F", {}).get("value") == "wb")
    first_row_number = next(row["row"] for row in measure_grid["rows"] if row["cells"].get("A", {}).get("value") == first_id)
    client.call("stats.configure", {"source": "image", "mode": "wb", "metric": "netIntDen", "timepoint": "", "channel": "gray"})
    edited = client.call("grid.edit", {"role": "wb", "cell": "W%d" % first_row_number,
                                        "value": "41", "valueType": "number"})
    require(edited["stats"]["source"] == "image" and edited["stats"]["result"] is not None,
            "editing an image result did not immediately recompute image-source statistics")
    started = time.perf_counter()
    deleted = client.call("measurement.delete", {"rowId": first_id})
    elapsed_ms = (time.perf_counter() - started) * 1000
    require(elapsed_ms < 200, "six-row first delete exceeded regression budget")
    paper_deleted = client.call("document.view")
    require(paper_deleted["dynamic"].get("value") is None and
            paper_deleted["frozen"]["display"] == frozen_before_anova, "paper retained old P or changed frozen")
    report["deleteFirstMs"] = elapsed_ms
    require(deleted["deletedRowId"] == first_id and deleted["stats"]["result"] is None and
            deleted["stats"]["error"]["reason"] == "insufficient_samples",
            "deleting an image result row did not remove it or clear under-sampled statistics")
    for bad in (None, "", [], 12, "bad\n", "x"*257):
        require(client.raw("measurement.delete", {"rowId": bad})["error"]["reason"] == "invalid_measurement_id",
                "invalid deletion accepted")
    require(client.raw("measurement.delete", dict(rowId=first_id, projectId="wrong"))["error"]["reason"] ==
            "project_changed", "stale project accepted")
    repeat = client.call("measurement.delete", {"rowId": first_id})
    require(repeat["alreadyAbsent"] and repeat["grid"]["undo"] == deleted["grid"]["undo"] ==
            edited["grid"]["undo"] + 1 and repeat["grid"]["rows"] == deleted["grid"]["rows"], "duplicate history")
    undo = client.call("history.undo", {"role":"wb"})
    require(undo["grid"]["rows"] == edited["grid"]["rows"] and undo["stats"]["result"], "delete undo incomplete")
    require(client.call("measurement.delete", {"rowId": first_id})["deletedRowId"] == first_id, "redelete")
    reopened = client.call("project.open", {"path": str(stats_root)})
    require(client.call("measurement.delete", {"rowId": first_id})["alreadyAbsent"], "reopened retry")
    reopened_grid = client.call("grid.view", {"role": "wb"})
    require(reopened["saveStage"] in ("draft", "confirmed") and
            all(row["cells"].get("A", {}).get("value") != first_id for row in reopened_grid["rows"]),
            "measurement workbook edits/deletions did not survive project reopen")
    reopened_stats = client.call("stats.view")
    require(reopened_stats["source"] == "image" and reopened_stats["result"] is None and
            reopened_stats["error"]["reason"] == "insufficient_samples",
            "project reopen restored stale P instead of the current incomplete image data")
    require(client.call("document.view")["dynamic"].get("value") is None, "reopen exposed old P")
    report["statistics"] = {"twoGroupMethod": ttest["result"]["method"], "twoGroupP": t_p,
                            "anovaMethod": anova["result"]["method"], "anovaF": anova["result"]["values"]["fValue"],
                            "anovaP": anova["result"]["values"]["pValue"], "independentF": f_independent,
                            "holmPairCount": len(pairwise.get("comparisons", [])),
                            "svgBytes": len(svg.encode("utf-8")), "paperDynamicP": paper_after_anova["dynamic"]["value"],
                            "frozenDisplay": paper_after_anova["frozen"]["display"]}
    report["persistence"] = {"reopenedProjectPath": str(stats_root), "saveStage": reopened["saveStage"],
                              "remainingMeasurementRows": sum(1 for row in reopened_grid["rows"]
                                                              if row["cells"].get("F", {}).get("value") == "wb"),
                              "staleResultCleared": reopened_stats["result"] is None}

    wide_root = tmp_root / "v26-wide-image-only"
    wide_images = wide_root / "images"
    wide_images.mkdir(parents=True)
    wide_width, wide_height = 1919, 149
    wide_pixels = bytearray(wide_width * wide_height * 4)
    for y in range(wide_height):
        for x in range(wide_width):
            black = (220 <= x < 270 and 18 <= y < 132) or (840 <= x < 890 and 18 <= y < 132) or \
                    (1500 <= x < 1550 and 18 <= y < 132)
            value = 0 if black else 255
            offset = (y * wide_width + x) * 4
            wide_pixels[offset:offset + 4] = bytes((value, value, value, 255))
    wide_rel = "images/wide-wb.png"
    wide_file = wide_root / wide_rel
    wide_file.write_bytes(synthetic_png(wide_width, wide_height, bytes(wide_pixels), 4))
    wide_sha = sha(wide_file)
    opened_only = client.call("project.open", {"path": str(wide_root)})
    require(opened_only["roles"]["image"] == wide_rel and
            not any(Path(f["path"]).suffix.lower() in (".xlsx", ".docx") for f in opened_only["files"]),
            "image-only project was not recognized before workbook/document creation")
    wide_image = client.call("image.open", {"path": wide_rel, "channel": "gray"})
    require(wide_image["previewWidth"] == 1919 and wide_image["previewHeight"] == 149 and
            wide_image["summary"]["width"] == 1919 and wide_image["summary"]["height"] == 149,
            "1919x149 RGBA white/black WB image did not yield a correctly sized decoded PNG preview")
    wide_roi = client.call("image.roi", {"x": 1918, "y": 148, "width": 1, "height": 1})
    wide_measure = client.call("image.measure", {"mode": "wb", "group": "wide", "sample": "edge",
                                                  "x": 1918, "y": 148, "width": 1, "height": 1,
                                                  "backgroundMean": 0})["measurement"]
    wide_step2 = client.call("stats.view")
    wide_grid = client.call("grid.open", {"role": "wb"})
    require(wide_measure["areaPx"] == 1 and wide_measure["mean"] == 255.0 and
            wide_measure["originalSha256"] == wide_sha and sha(wide_file) == wide_sha,
            "wide-strip bottom-right ROI did not measure the selected source pixel without source writes")
    require(wide_step2["source"] == "image" and any(r["rowId"] == wide_measure["rowId"]
                                                      for r in wide_step2["imageRows"]) and
            any(row["cells"].get("A", {}).get("value") == wide_measure["rowId"] for row in wide_grid["rows"]),
            "wide image measurement did not appear directly in step 2")
    report["wideImageOnlyProject"] = {"sourceDimensions": [1919, 149],
                                      "decodedPreviewDimensions": [wide_image["previewWidth"], wide_image["previewHeight"]],
                                      "edgeROI": [1918, 148, 1, 1], "mean": wide_measure["mean"],
                                      "areaPx": wide_measure["areaPx"], "step2Visible": True,
                                      "sourceShaUnchanged": sha(wide_file) == wide_sha,
                                      "previewVerification": client.preview_verifications[-1]}

    import_root = tmp_root / "v26-import-project"
    (import_root / "images").mkdir(parents=True)
    existing = import_root / "images" / "shared.png"
    existing.write_bytes(synthetic_png(3, 2, bytes([9] * 6)))
    existing_hash = sha(existing)
    select_a = tmp_root / "panel-selection-a"
    select_b = tmp_root / "panel-selection-b"
    select_a.mkdir(); select_b.mkdir()
    picked_a = select_a / "shared.png"
    picked_b = select_b / "shared.png"
    picked_a.write_bytes(synthetic_png(3, 2, bytes([21] * 6)))
    picked_b.write_bytes(synthetic_png(3, 2, bytes([33] * 6)))
    picked_hashes = [sha(picked_a), sha(picked_b)]
    import_project = client.call("project.open", {"path": str(import_root)})
    require(import_project["roles"]["image"] == "images/shared.png" and
            not any(Path(item["path"]).suffix.lower() in (".xlsx", ".docx") for item in import_project["files"]),
            "image-only project roles were not recognized before image import")
    imported = client.call("project.import_images", {"paths": [str(picked_a), str(picked_b)]})
    imported_names = [item["path"] for item in imported.get("importedImages", [])]
    require(imported_names == ["images/shared-2.png", "images/shared-3.png"] and
            sha(existing) == existing_hash and [sha(picked_a), sha(picked_b)] == picked_hashes and
            imported["roles"]["image"] == imported_names[0],
            "native-selected imports did not collision-rename, preserve inputs, or select the first import")
    empty_import = client.raw("project.import_images", {"paths": []})
    require(empty_import["ok"] is False and empty_import["error"]["reason"] == "user_cancelled" and
            sha(existing) == existing_hash,
            "cancelled/empty import changed the image-only project")
    symlink_path = select_b / "linked.png"
    try:
        symlink_path.symlink_to(picked_b)
        symlink_import = client.raw("project.import_images", {"paths": [str(symlink_path)]})
        require(symlink_import["ok"] is False and symlink_import["error"]["code"] == "permission_denied",
                "image import accepted a symlink source")
    finally:
        try: symlink_path.unlink()
        except OSError: pass
    symlink_root = tmp_root / "v26-import-destination-symlink"
    symlink_root.mkdir()
    outside_images = tmp_root / "v26-outside-images"
    outside_images.mkdir()
    (symlink_root / "images").symlink_to(outside_images)
    client.call("project.open", {"path": str(symlink_root)})
    outside_before = sorted(p.name for p in outside_images.iterdir())
    destination_link = client.raw("project.import_images", {"paths": [str(picked_a)]})
    require(destination_link["ok"] is False and destination_link["error"]["code"] == "permission_denied" and
            sorted(p.name for p in outside_images.iterdir()) == outside_before,
            "image import followed a project images/ symlink outside the selected root")
    report["nativeImageImportCore"] = {"importedNames": imported_names,
                                       "existingFileUnchanged": sha(existing) == existing_hash,
                                       "sourceFilesUnchanged": [sha(picked_a), sha(picked_b)] == picked_hashes,
                                       "cancelledNoWrite": empty_import["ok"] is False,
                                       "sourceSymlinkRejected": symlink_import["ok"] is False,
                                       "destinationSymlinkRejected": destination_link["ok"] is False,
                                       "imageRoleAfterImport": imported["roles"]["image"]}

    return report


def synthetic_lane_png(width=1919, height=149, count=8, dark_bands=True, baseline=20,
                      amplitude_start=60, amplitude_step=4):
    centers = [int((i + 0.5) * width / count) for i in range(count)]
    density = []
    for x in range(width):
        value = baseline
        for i, center in enumerate(centers):
            amplitude = amplitude_start + i * amplitude_step
            value += max(0, amplitude - (amplitude / 4.0) * abs(x - center))
        density.append(max(0, min(255, int(round(value)))))
    pixels = bytes((255 - density[x]) if dark_bands else density[x]
                   for _y in range(height) for x in range(width))
    return synthetic_png(width, height, pixels), centers


def run_profile_algorithm_fixtures():
    # Exact seven-sample triangle (height=3): 1D mean-profile trapezoidal area is 10.0,
    # 2D Net IntDen (aligned with ImageJ1 IntDen) is 10.0 * 3 = 30.0.
    triangle_density = [10, 10, 10, 20, 10, 10, 10]
    triangle = bytes(255 - value for _ in range(3) for value in triangle_density)
    exact = analyze_pixels(7, 3, triangle, polarity="dark_bands", axis="x",
                           smoothing=1, sensitivity=1, min_prominence=0,
                           min_peak_distance=1, baseline="local")
    require(exact["peakCount"] == 1 and
            abs(exact["bands"][0]["meanProfileArea"] - 10.0) < 1e-9 and
            abs(exact["bands"][0]["crossSectionPx"] - 3) < 1e-9 and
            abs(exact["bands"][0]["netArea"] - 30.0) < 1e-9,
            "known triangle 1D/2D Net IntDen differs from ground truth")
    no_peaks = analyze_pixels(80, 12, bytes([235] * (80 * 12)), smoothing=3)
    require(no_peaks["peakCount"] == 0, "flat blank image produced a false peak")
    require(safe_relative_ratio(10, 0) is None and safe_relative_ratio(10, None) is None,
            "zero or absent reference AUC did not produce an undefined ratio")

    # The same shape in a taller-than-wide ROI must choose the row-mean axis.
    y_density = [10, 10, 15, 30, 15, 10, 10, 10, 10]
    y_pixels = bytes(255 - y_density[y] for y in range(len(y_density)) for _x in range(4))
    vertical = analyze_pixels(4, len(y_density), y_pixels, polarity="dark_bands",
                             axis="auto", smoothing=1, sensitivity=1,
                             min_prominence=0, min_peak_distance=1)
    require(vertical["axis"] == "y" and vertical["peakCount"] == 1,
            "tall ROI did not compute its density profile along rows")

    # Bright bands use forward intensity, while the dark-band case above uses
    # 255-gray. The resulting profile/AUC should agree for complementary data.
    bright_density = [10, 10, 15, 30, 15, 10, 10, 10, 10]
    bright_pixels = bytes(bright_density[y] for y in range(len(bright_density)) for _x in range(4))
    bright = analyze_pixels(4, len(bright_density), bright_pixels, polarity="bright_bands",
                            axis="y", smoothing=1, sensitivity=1,
                            min_prominence=0, min_peak_distance=1)
    require(bright["peakCount"] == 1 and abs(bright["bands"][0]["netArea"] - vertical["bands"][0]["netArea"]) < 1e-9,
            "bright-band forward intensity differs from complementary dark-band inversion")

    slope_density = []
    for x in range(101):
        base = 20 + x // 10
        peak = max(0, 30 - 10 * abs(x - 50))
        slope_density.append(min(255, base + peak))
    slope_pixels = bytes(255 - slope_density[x] for _ in range(5) for x in range(101))
    slope_local = analyze_pixels(101, 5, slope_pixels, smoothing=1, sensitivity=1,
                                 min_prominence=0, min_peak_distance=1, baseline="local")
    slope_global = analyze_pixels(101, 5, slope_pixels, smoothing=1, sensitivity=1,
                                  min_prominence=0, min_peak_distance=1, baseline="global_min")
    slope_none = analyze_pixels(101, 5, slope_pixels, smoothing=1, sensitivity=1,
                                min_prominence=0, min_peak_distance=1, baseline="none")
    require(slope_local["peakCount"] == 1 and slope_global["peakCount"] == 1 and
            slope_none["bands"][0]["netArea"] >= slope_global["bands"][0]["netArea"] >= slope_local["bands"][0]["netArea"],
            "local, global-minimum, and uncorrected baseline modes are inconsistent on a sloped background")
    return {"knownTriangleAUC": exact["bands"][0]["netArea"],
            "knownTriangleMeanProfileAUC": exact["bands"][0]["meanProfileArea"],
            "knownTriangleCrossSectionPx": exact["bands"][0]["crossSectionPx"],
            "blankPeakCount": no_peaks["peakCount"],
            "zeroReferenceSafe": True, "axisAutoDetected": vertical["axis"],
            "brightDarkComplementEqual": True,
            "slopedBackgroundAUC": {"local": slope_local["bands"][0]["netArea"],
                                     "globalMin": slope_global["bands"][0]["netArea"],
                                     "none": slope_none["bands"][0]["netArea"]}}


def run_v27_scenarios(client, tmp_root):
    report = {"algorithmFixtures": run_profile_algorithm_fixtures(), "rotations": [],
              "syntheticBatch": {}, "realImage": {"status": "pending"}}
    parent = tmp_root / "v27-lanes"
    parent.mkdir()
    project = client.call("project.create_demo", {"parent": str(parent)})
    project_root = Path(project["projectPath"])
    image_rel = "images/wb-eight-peaks.png"
    image_path = project_root / image_rel
    png, centers = synthetic_lane_png()
    image_path.write_bytes(png)
    source_sha = sha(image_path)
    opened = client.call("image.open", {"path": image_rel, "channel": "gray"})
    require(opened["originalSha256"] == source_sha and
            (opened["previewWidth"], opened["previewHeight"]) == (1919, 149),
            "synthetic 8-lane source did not open with its original dimensions/hash")
    decimal = client.call("image.set_display", {"rotationDeg": 1.2})
    require(decimal["previewRotation"] == 1.2, "fractional angle not acknowledged")
    rejected = client.raw("image.set_display", {"rotationDeg": 361})
    retained = client.call("image.profile")
    require(not rejected["ok"] and retained["rotationDeg"] == 1.2,
            "rejected rotation lost the last committed image")
    rotation_responses = {}
    for angle in (0.5, 1.0, -0.5, -1.5, 0.0):
        out = client.call("image.set_display", {"rotationDeg": angle,
                                                 "padColor": "FFFFFF"})
        norm = angle % 360.0
        require(out["previewRotation"] == angle and
                abs(float(out["rotationNormalizedDeg"]) - norm) < 1e-9 and
                out["rotationAppliedToPixels"] is True,
                "float rotation did not preserve signed angle and positive angle normalization")
        rotation_responses[angle] = out
        report["rotations"].append({"requestedDeg": angle, "normalizedDeg": norm,
                                    "dimensions": [out["previewWidth"], out["previewHeight"]],
                                    "previewPNGsha256": out["previewPNGsha256"],
                                    "rawPixelHash": out["previewRawPixelHash"],
                                    "pngVerified": True})
        if angle == -1.5:
            direct = client.call("image.set_display", {"rotationDeg": 1.0})
            direct = client.call("image.set_display", {"rotationDeg": -1.5})
            require(direct["previewRawPixelHash"] == out["previewRawPixelHash"] and
                    direct["previewWidth"] == out["previewWidth"] and
                    direct["previewHeight"] == out["previewHeight"],
                    "sequential rotation did not equal a direct total-angle rotation from the source")
    angle_half, angle_one = rotation_responses[0.5], rotation_responses[1.0]
    require(angle_half["previewPNGsha256"] != angle_one["previewPNGsha256"] and
            (angle_half["previewWidth"], angle_half["previewHeight"]) !=
            (angle_one["previewWidth"], angle_one["previewHeight"]),
            "0.5° and 1.0° outputs were rounded to the same rotation")
    negative_half = rotation_responses[-0.5]
    require(angle_half["previewPNGsha256"] != negative_half["previewPNGsha256"] and
            angle_half["previewRawPixelHash"] != negative_half["previewRawPixelHash"],
            "positive and negative 0.5-degree rotations unexpectedly produced identical pixels")
    require(sha(image_path) == source_sha and
            rotation_responses[0.0]["previewRawPixelHash"] == opened["previewRawPixelHash"],
            "rotation changed the original image or 0° reset failed to restore its pixels")

    client.call("image.set_display", {"rotationDeg": 0.0, "padColor": "FFFFFF"})
    profile = client.call("image.profile", {"polarity": "dark_bands", "axis": "auto",
                                             "smoothing": 3, "sensitivity": 0.65,
                                             "minProminence": 0, "minPeakDistance": 0,
                                             "baseline": "local", "referencePeak": 1})
    require(profile["axis"] == "x" and profile["peakCount"] == 8 and
            all(band["netArea"] > 0 for band in profile["bands"]),
            "generic lane profile did not recover eight synthetic peaks with positive local-baseline AUC")
    initial_boundaries = list(profile["boundaries"])
    removed_boundaries = initial_boundaries[:1] + initial_boundaries[2:]
    manually_merged = client.call("image.profile_recompute", {"profileId": profile["profileId"],
                                                                 "boundaries": removed_boundaries})
    require(manually_merged["peakCount"] == 7,
            "manual removal of a valley split did not recompute the profile segmentation")
    manually_restored = client.call("image.profile_recompute", {"profileId": profile["profileId"],
                                                                   "boundaries": initial_boundaries})
    require(manually_restored["peakCount"] == 8 and
            all(band["netArea"] > 0 for band in manually_restored["bands"]),
            "manual valley split addition did not restore eight positive-AUC bands")

    # Batch-save with 4+4 groups, reopen the same project, then exercise the
    # persisted explicit undo set. The workbook itself remains an unchanged source.
    client.call("image.set_display", {"rotationDeg": -1.5, "padColor": "FFFFFF"})
    profile = client.call("image.profile", {"polarity": "dark_bands", "axis": "auto",
                                             "smoothing": 3, "sensitivity": 0.65,
                                             "baseline": "local", "referencePeak": 1})
    require(profile["peakCount"] == 8 and all(b["netArea"] > 0 for b in profile["bands"]),
            "rotated synthetic image no longer supports 8 positive-area bands")
    original_workbook = project_root / project["roles"]["grayRecords"]
    workbook_sha = sha(original_workbook)
    doc_before = client.call("document.view")
    frozen_before = (doc_before.get("frozen") or {}).get("display")
    assigned = [{"number": b["number"], "included": True,
                 "group": "Ctrl" if b["number"] <= 4 else "Treat",
                 "label": "protein-%02d" % b["number"]} for b in profile["bands"]]
    written = client.call("image.measure_batch", {"profileId": profile["profileId"],
                                                   "bands": assigned, "sample": "sample-A",
                                                   "timepoint": "0h"})
    sync_params=dict(mode="wb",metric="peakAUC",tableKind="auto")
    wt=client.call("prism.table.import_image",sync_params)["table"]
    require(wt["kind"]=="column" and wt["validCount"]==8 and len(wt["refs"])==8,"batch sync or provenance")
    tw=wt["tableId"]
    a=client.call("prism.analysis.run",dict(tableId=tw,test="ttest_welch",autoCreateGraph=True))
    g=a["createdGraph"]
    wc=dict(columnId=wt["columns"][0][0],row=1)
    client.call("prism.table.exclude",dict(tableId=tw,action="exclude",cells=[wc]))
    sync=client.call("prism.table.import_image",sync_params)
    require(sync["table"]["tableId"]==tw and sync["table"]["excludedCount"]==1 and
            sync["table"]["columns"]==wt["columns"] and sync["updatedAnalyses"][0]["analysisId"]==a["analysis"]["analysisId"] and
            client.call("prism.graph.render",dict(graphId=g["graphId"]))["svgSha256"]!=g["svgSha256"],"resync lost references")
    client.call("prism.table.exclude",dict(tableId=tw,action="include",cells=[wc]))
    # Verify MAC-APP-06 WB mixed-metric sync defaults to peakAUC without deleting legacy tables.
    legacy_wb = client.call("prism.table.create", {"kind": "column", "name": "wb · netIntDen"})["table"]
    meta_mixed = client.call("prism.workspace")["imageSourceMeta"]
    # Add a single-box netIntDen ROI measurement alongside the 8 batch peakAUC rows.
    single_box = client.call("image.measure", {"mode": "wb", "group": "Ctrl", "sample": "box-old",
                                               "x": 0, "y": 0, "width": 2, "height": 2,
                                               "backgroundMean": 0})
    require(single_box["measurement"]["primaryMetric"] == "netIntDen", "single ROI metric check")
    ws_after_box = client.call("prism.workspace")
    require(ws_after_box["imageSourceMeta"]["recommendedMetricByMode"]["wb"] == "peakAUC" and
            ws_after_box["imageSourceMeta"]["metricsByMode"]["wb"][0] == "peakAUC",
            "WB recommendation must prefer peakAUC over netIntDen")
    dedup_sync = client.call("prism.table.import_image", {"mode": "wb"})
    require(dedup_sync["table"]["tableId"] == tw and dedup_sync["syncedRowCount"] == 8 and
            any(t["tableId"] == legacy_wb["tableId"] for t in dedup_sync["workspace"]["tables"]),
            "default WB sync must update peakAUC table and keep existing legacy table untouched")
    # Also test delete_table dependency protection, duplicate/insert_row/remove_row.
    blocked_del = client.raw("prism.table.structure", {"tableId": tw, "op": "delete_table", "payload": {}})
    require(not blocked_del["ok"] and "引用" in blocked_del["error"]["message"],
            "delete_table must block referenced tables with Chinese explanation")
    dup_t = client.call("prism.table.structure", {"tableId": legacy_wb["tableId"], "op": "duplicate_table", "payload": {}})["table"]
    client.call("prism.table.structure", {"tableId": dup_t["tableId"], "op": "insert_row", "payload": {"row": 1}})
    client.call("prism.table.structure", {"tableId": dup_t["tableId"], "op": "delete_table", "payload": {}})
    client.call("prism.table.structure", {"tableId": legacy_wb["tableId"], "op": "delete_table", "payload": {}})
    client.call("measurement.delete", {"rowId": single_box["measurement"]["rowId"]})
    void_meta = meta_mixed
    report["prismWB"]=dict(batch=8,stableIds=True,excludedAfterSync=1,mixedDefaultPeakAUC=True,legacyPreserved=True)
    stats_t = written["stats"]
    require([(g["name"],g["n"]) for g in stats_t["groups"]] == [("Ctrl",4), ("Treat",4)] and
            stats_t["svg"].count("<circle ") == 8, "t-test groups or scatter count changed")
    rows = written["grid"]["rows"]
    paper_after_batch = client.call("document.view")
    wb_data_rows = [row for row in rows if row.get("cells", {}).get("F", {}).get("value") == "wb"]
    require(written["count"] == 8 and len(wb_data_rows) == 8 and
            stats_t.get("source") == "image" and stats_t.get("metric") == "peakAUC" and
            stats_t.get("result") and stats_t["result"].get("values", {}).get("pValue") is not None,
            "batch peaks did not create eight rows and a step-2 two-group t-test")
    row_values = [row["cells"] for row in wb_data_rows]
    require(all(c.get("AC", {}).get("value") == -1.5 and
                c.get("AD", {}).get("value") == "dark_bands" and
                c.get("V", {}).get("value") == "peakAUC" and
                isinstance(c.get("AG", {}).get("value"), (int, float)) and
                isinstance(c.get("AE", {}).get("value"), (int, float)) and
                isinstance(c.get("AF", {}).get("value"), (int, float)) and
                c.get("X", {}).get("value") == source_sha for c in row_values),
            "batch records missed rotation, polarity, AUC, bounds, or source-hash provenance")
    require(sha(image_path) == source_sha and sha(original_workbook) == workbook_sha,
            "batch write changed the original image or source gray_records.xlsx")
    state_file = project_root / ".labarchive_workstation" / "state.json"
    state_after_batch = json.loads(state_file.read_text(encoding="utf-8"))
    require(state_after_batch.get("lastImageRotationDeg") == -1.5 and
            len(state_after_batch.get("lastImageBatchRows") or []) == 8,
            "rotation angle or undo row identities were not persisted in the sidecar")
    dynamic_updated = (paper_after_batch.get("dynamic") or {}).get("display") != \
        (doc_before.get("dynamic") or {}).get("display")
    frozen_batch = (paper_after_batch.get("frozen") or {}).get("display") == frozen_before
    require(dynamic_updated and frozen_batch,
            "step-3 dynamic paper field did not track peakAUC statistics or frozen value changed")
    reopened = client.call("project.open", {"path": str(project_root)})
    reopened_grid = client.call("grid.view", {"role": "wb"})
    reopened_rows = [row for row in reopened_grid["rows"]
                     if row.get("cells", {}).get("F", {}).get("value") == "wb"]
    require([r["cells"]["AO"]["value"] for r in reopened_rows] == [a["label"] for a in assigned],
            "reopened XLSX labels missing")
    undo = client.call("image.measure_batch_undo", {})
    undone_grid = client.call("grid.view", {"role": "wb"})
    remaining_rows = [row for row in undone_grid["rows"]
                      if row.get("cells", {}).get("F", {}).get("value") == "wb"]
    require(reopened.get("saveStage") == "draft" and len(reopened_rows) == 8 and
            undo["count"] == 8 and not remaining_rows and sha(original_workbook) == workbook_sha,
            "project reopen or explicit batch undo did not restore the draft row count safely")
    paper_after_undo = client.call("document.view")
    frozen_after_t = (paper_after_undo.get("frozen") or {}).get("display")
    require(frozen_after_t == frozen_before,
            "dynamic analysis refresh changed the frozen paper result")

    # Re-run the same eight peaks with three groups and confirm Prism ANOVA
    # uses the same stored peakAUC primary metric as the two-group t-test.
    client.call("image.open", {"path": image_rel, "channel": "gray", "rotationDeg": -1.5})
    profile_anova = client.call("image.profile", {"polarity": "dark_bands", "axis": "auto",
                                                  "smoothing": 3, "sensitivity": 0.65,
                                                  "baseline": "local"})
    anova_groups = ("Ctrl", "Treat", "Dose")
    assigned_anova = [{"number": b["number"], "included": True,
                       "group": anova_groups[min(2, (b["number"] - 1) // 3)],
                       "label": "anova-%02d" % b["number"]} for b in profile_anova["bands"]]
    group_names = ["对照组", "Low<&>", "High"]
    expected = [(group_names[i//3], "CD146-%s-%d" % (group_names[i//3], i%3+1)) for i in range(8)]
    for band, (group, label) in zip(assigned_anova, expected):
        band.update(group="  " + group + " ", label=" " + label + "  ")
    written_anova = client.call("image.measure_batch", {"profileId": profile_anova["profileId"],
                                                          "referencePeak": 3,
                                                          "bands": assigned_anova,
                                                          "sample": "sample-B", "timepoint": "0h"})
    anova = written_anova["stats"].get("result") or {}
    paper_after_anova = client.call("document.view")
    require(written_anova["count"] == 8 and anova.get("anova") and
            written_anova["stats"].get("metric") == "peakAUC" and
            (paper_after_anova.get("frozen") or {}).get("display") == frozen_before,
            "three-group batch did not produce ANOVA on peakAUC or changed the frozen paper copy")
    stats = written_anova["stats"]
    new_rows = [r for r in stats["imageRows"] if r["rowId"] in written_anova["rowIds"]]
    require([(r["group"],r["label"]) for r in new_rows] == expected and
            all(r["sample"] == "sample-B" for r in new_rows), "trimmed names/groups or sample lost")
    require([(g["name"],g["n"]) for g in stats["groups"]] == list(zip(group_names,[3,3,2])),
            "ANOVA did not group trimmed names")
    reference = profile_anova["bands"][2]["netArea"]
    require(all(abs(r["relativePeakRatio"] - r["peakAUC"]/reference) < 1e-9 for r in new_rows),
            "selected reference ratio not written")
    comparisons = anova["multipleComparisons"]
    require(comparisons["correctionMethod"] == "holm" and len(comparisons["comparisons"]) == 3 and
            all(0 <= c["adjustedPValue"] <= 1 for c in comparisons["comparisons"]), "Holm pairs missing")
    svg = stats["svg"]
    xml_check = subprocess.run(["/usr/bin/xmllint", "--nonet", "--noout", "-"],
                               text=True, input=svg, capture_output=True)
    require(xml_check.returncode == 0 and svg.count("<circle ") == 8 and
            "Low&lt;&amp;&gt;" in svg and "Low<&>" not in svg, "unsafe SVG group or missing scatter points")
    require(abs(paper_after_anova["dynamic"]["value"] - anova["values"]["pValue"]) < 1e-10 and
            not paper_after_anova["dynamic"].get("stale"), "paper did not publish current ANOVA")
    report["v271"] = {"rejectedRotationRetained": retained["rotationDeg"], "trimmedNames": len(new_rows),
                      "holmPairs":len(comparisons["comparisons"]), "referencePeak":3,
                      "groupSizes":[g["n"] for g in stats["groups"]], "scatterCount":svg.count("<circle "),
                      "dynamicP":paper_after_anova["dynamic"]["value"], "frozenStable":True}
    undo_anova = client.call("image.measure_batch_undo", {})
    require(not any(r["cells"].get("AO", {}).get("value") for r in undo_anova["grid"]["rows"]
                    if r["row"] > 1), "undo left an orphan label")
    require(undo_anova["count"] == 8 and sha(image_path) == source_sha and
            sha(original_workbook) == workbook_sha,
            "ANOVA batch undo failed or changed source files")
    report["syntheticBatch"] = {"peakCount": 8,
                                "positiveNetAreas": [round(float(b["netArea"]), 4) for b in profile["bands"]],
                                "manualSplitCounts": [manually_merged["peakCount"], manually_restored["peakCount"]],
                                "tTestMethod": stats_t["result"].get("method"),
                                "tTestP": stats_t["result"].get("values", {}).get("pValue"),
                                "anovaMethod": anova.get("method"),
                                "anovaP": anova.get("values", {}).get("pValue"),
                                "batchRows": written["count"], "reopenedRows": len(reopened_rows),
                                "undoRows": undo["count"], "anovaRowsUndone": undo_anova["count"],
                                "rotationInWorkbook": -1.5, "provenanceColumns": ["AC:AO", "X"],
                                "originalImageUnchanged": sha(image_path) == source_sha,
                                "originalWorkbookUnchanged": sha(original_workbook) == workbook_sha,
                                "sidecarRotationAndUndo": True,
                                "frozenPaperUnchanged": frozen_after_t == frozen_before ==
                                    (paper_after_anova.get("frozen") or {}).get("display"),
                                "dynamicPaperUpdated": dynamic_updated}

    image_only = tmp_root / "v271-image-only"
    image_only.mkdir()
    source = image_only / "bands.png"
    source.write_bytes(synthetic_lane_png(width=480, height=40, count=6)[0])
    digest = sha(source)
    client.call("project.open", {"path": str(image_only)})
    client.call("image.open", {"path": source.name})
    six = client.call("image.profile")
    require(six["peakCount"] == 6, "six-band image-only fixture missed peaks")
    subset = [{"number": n, "group": " A " if n <= 3 else " B ", "label": " band-%d " % n,
               "included": n not in (2, 4)} for n in range(1, 7)]
    batch = client.call("image.measure_batch", {"profileId": six["profileId"], "bands": subset})
    require(batch["document"] is None and batch["count"] == 4 and
            [(r["group"],r["label"]) for r in batch["stats"]["imageRows"]] ==
            [("A","band-1"),("A","band-3"),("B","band-5"),("B","band-6")],
            "image-only subset write lost the selection, order or names")
    undone = client.call("image.measure_batch_undo")
    require(undone["count"] == 4 and not undone["stats"]["imageRows"] and sha(source) == digest,
            "image-only undo or source integrity failed")
    report["v271"]["imageOnly"] = {"detected": six["peakCount"], "selected": batch["count"],
                                   "undone": undone["count"], "sourceStable": True}

    source_input = os.environ.get("MAC_APP_03_REAL_IMAGE", "")
    if not source_input:
        report["realImage"] = {"status": "NOT_TESTED"}
        return report
    private_parent = tmp_root / "v27-private-real-input"
    private_parent.mkdir()
    try:
        private_preview_start=len(client.preview_verifications)
        original_before = sha(Path(source_input))
        real_project = client.call("project.create_demo", {"parent": str(private_parent)})
        real_root = Path(real_project["projectPath"])
        real_rel = "images/private-real-source.png"
        real_copy = real_root / real_rel
        shutil.copyfile(source_input, real_copy)
        real_copy.chmod(0o400)
        real_project_before = sha(real_copy)
        real_response = client.call("image.open", {"path": real_rel, "channel": "gray"})
        real_profile = client.call("image.profile", {"polarity": "dark_bands", "axis": "auto",
                                                     "smoothing": 3, "sensitivity": 0.65,
                                                     "minProminence": 0, "minPeakDistance": 0,
                                                     "baseline": "local"})
        require(real_profile.get("referencePeak") is None and
                all(b.get("relativeRatio") is None for b in real_profile["bands"]),
                "WB real scan must default to no reference band")
        ij_reconcile = []
        img_h = int(real_profile["height"])
        for b in real_profile["bands"]:
            w_px = int(b["right"]) - int(b["left"])
            if w_px <= 0:
                continue
            roi_out = client.call("image.measure", {"mode": "wb", "group": "reconcile",
                                                    "sample": "b-%d" % b["number"],
                                                    "x": int(b["left"]), "y": 0,
                                                    "width": w_px, "height": img_h,
                                                    "backgroundMean": 0})
            m = roi_out["measurement"]
            ij_raw_density = (255.0 - float(m["mean"])) * float(m["areaPx"])
            bg_area = 0.5 * (float(b["baselineStart"]) + float(b["baselineEnd"])) * float(w_px) * float(img_h)
            ij_bg_sub = ij_raw_density - bg_area
            net_2d = float(b["netArea"])
            net_1d = float(b["meanProfileArea"])
            require(abs(net_2d - net_1d * float(b["crossSectionPx"])) < 1e-6,
                    "2D Net IntDen must equal 1D mean-profile AUC times cross-section px")
            require(net_2d > 100000 and 0.99 <= (ij_bg_sub / net_2d) <= 1.01,
                    "real ImageJ1 Net IntDen reconciliation outside 1% tolerance")
            ij_reconcile.append({
                "band": int(b["number"]),
                "widthPx": w_px,
                "heightPx": img_h,
                "auc1D": round(net_1d, 2),
                "netIntDen2D": round(net_2d, 2),
                "imagejBgSub": round(ij_bg_sub, 2),
                "ratioIJto2D": round(ij_bg_sub / net_2d, 4),
                "ratioIJto1D": round(ij_bg_sub / net_1d, 2),
            })
        real_rotation_summaries = []
        for angle in (0.5, -0.5):
            rotated = client.call("image.set_display", {"rotationDeg": angle, "padColor": "FFFFFF"})
            real_scan = client.call("image.profile", {"polarity": "dark_bands", "axis": "auto",
                                                      "smoothing": 3, "sensitivity": 0.65,
                                                      "baseline": "local"})
            real_rotation_summaries.append({"requestedDeg": angle,
                                            "normalizedDeg": rotated["rotationNormalizedDeg"],
                                            "pngVerified": True,
                                            "scanCount": real_scan["peakCount"],
                                            "allAucPositive": all(b["netArea"] > 0 for b in real_scan["bands"])})
        original_after = sha(Path(source_input))
        source_unchanged = original_before == original_after
        temp_copy_unchanged = original_before == real_project_before == sha(real_copy)
    except Exception:
        raise Failure("private WB scan failed, source details withheld") from None
    finally:
        try:
            client.call("project.open", {"path": str(project_root)})
        finally:
            shutil.rmtree(private_parent)
            del client.preview_verifications[private_preview_start:]
    temp_copy_cleaned = not private_parent.exists()
    report["realImage"] = {"status": "measured-read-only-copy",
                           "detectedPeakCount": real_profile["peakCount"],
                           "defaultReferencePeak": real_profile.get("referencePeak"),
                           "positiveNetAucCount": sum(1 for b in real_profile["bands"] if b["netArea"] > 0),
                           "allNetAreasPositive": bool(real_profile["bands"]) and
                               all(b["netArea"] > 0 for b in real_profile["bands"]),
                           "imagejNetIntDenReconciliationSummary": {
                               "status": "PASS",
                               "bandCount": len(ij_reconcile),
                               "allWithin1Pct": True,
                               "maxDeviationPct": round(max(abs(r["ratioIJto2D"] - 1.0) * 100.0 for r in ij_reconcile), 3),
                           },
                           "rotations": real_rotation_summaries,
                           "scanPeakCounts": [item["scanCount"] for item in real_rotation_summaries],
                           "sourceOriginalHashConsistent": source_unchanged,
                           "temporaryCopyHashConsistent": temp_copy_unchanged,
                           "originalPathRecorded": False, "pixelsOrDerivedImageRecorded": False,
                           "temporaryCopyCleaned": temp_copy_cleaned}
    require(real_profile["peakCount"] == 8 and len(ij_reconcile) == 8 and
            "imagejNetIntDenReconciliation" not in report["realImage"] and
            all(b["netArea"] > 0 for b in real_profile["bands"]) and source_unchanged and
            temp_copy_unchanged and temp_copy_cleaned and all(item["pngVerified"] and item["scanCount"] == 8 and
                                        item["allAucPositive"] for item in real_rotation_summaries),
            "real 8-band source or its +/-0.5-degree read-only derived scans failed")
    return report


def run_mac07_scenarios(client, tmp_root, env, presets_file):
    """MAC-APP-07 (v2.10.0) backend regression for presets, optional ref, palettes, and chart controls."""
    # 1. User WB custom groups: MRU ordering, overflow >5, builtin delete guard, persistence across restart.
    initial = client.call("presets.get")
    builtin_names = [g["name"] for g in initial["wbGroups"] if g.get("builtin")]
    require(set(builtin_names) == {"对照组", "实验组"}, "builtin WB groups missing")
    for idx in range(1, 7):
        out = client.call("presets.wb_group", {"action": "upsert", "name": "自定义组%d" % idx})
    names_after_add = [g["name"] for g in out["wbGroups"]]
    require(len(names_after_add) == 8 and names_after_add[0] == "自定义组6" and names_after_add[5] == "自定义组1",
            "WB MRU ordering mismatch after adding 6 custom groups")
    touched = client.call("presets.wb_group", {"action": "upsert", "name": "自定义组2"})
    require([g["name"] for g in touched["wbGroups"]][0] == "自定义组2",
            "touching older WB group did not promote it to front of MRU")
    blocked_builtin = client.raw("presets.wb_group", {"action": "delete", "name": "对照组"})
    require(not blocked_builtin["ok"], "builtin WB group must not be deletable")
    deleted = client.call("presets.wb_group", {"action": "delete", "name": "自定义组3"})
    require("自定义组3" not in [g["name"] for g in deleted["wbGroups"]],
            "custom WB group delete failed")
    # V0.2.0: rename custom & builtin WB groups (preserving color, persisting across restart without reviving old builtin name)
    orig_custom2_color = next(g["color"] for g in deleted["wbGroups"] if g["name"] == "自定义组2")
    renamed_custom = client.call("presets.wb_group", {"action": "rename", "oldName": "自定义组2", "newName": "高剂量组"})
    rc_entry = next((g for g in renamed_custom["wbGroups"] if g["name"] == "高剂量组"), None)
    require(rc_entry is not None and rc_entry["color"] == orig_custom2_color and
            "自定义组2" not in [g["name"] for g in renamed_custom["wbGroups"]],
            "custom WB group rename failed or lost color")
    bad_dup = client.raw("presets.wb_group", {"action": "rename", "oldName": "高剂量组", "newName": "对照组"})
    require(not bad_dup["ok"], "duplicate WB group rename must be rejected")
    orig_ctrl_color = next(g["color"] for g in renamed_custom["wbGroups"] if g["name"] == "对照组")
    renamed_builtin = client.call("presets.wb_group", {"action": "rename", "oldName": "对照组", "newName": "Vehicle"})
    rb_entry = next((g for g in renamed_builtin["wbGroups"] if g["name"] == "Vehicle"), None)
    require(rb_entry is not None and rb_entry["color"] == orig_ctrl_color and rb_entry.get("builtin") is True and
            "对照组" not in [g["name"] for g in renamed_builtin["wbGroups"]],
            "builtin WB group rename revived old name or lost color")
    # Rename back to keep downstream fixtures consistent, after verifying persistence below.
    reopen_ren = RPCClient(BRIDGE, tmp_root, env, tmp_root / "bridge-rename-reopen.stderr.log")
    try:
        persisted_ren = reopen_ren.call("presets.get")
        p_names = [g["name"] for g in persisted_ren["wbGroups"]]
        require("Vehicle" in p_names and "对照组" not in p_names and "高剂量组" in p_names,
                "renamed WB groups did not persist cleanly across restart")
    finally:
        reopen_ren.close()
    client.call("presets.wb_group", {"action": "rename", "oldName": "Vehicle", "newName": "对照组"})
    client.call("presets.wb_group", {"action": "rename", "oldName": "高剂量组", "newName": "自定义组2"})

    # 2. Custom color palette CRUD + SVG output + delete fallback to nature.
    saved_pal = client.call("presets.palette", {"action": "save", "label": "课题组蓝红",
                                                "colors": ["#123456", "#AB3344", "#008866"]})
    pid = saved_pal["paletteId"]
    ws_pal = client.call("prism.workspace")
    require(pid in ws_pal["capabilities"]["palettes"] and
            ws_pal["capabilities"]["palettes"][pid].get("custom") is True,
            "custom palette missing from prism.workspace capabilities")

    # Restart a fresh bridge pointing at the same isolated LABARCHIVE_USER_PRESETS_PATH to verify persistence.
    second = RPCClient(BRIDGE, tmp_root, env, tmp_root / "bridge-presets-reopen.stderr.log")
    try:
        reopened_presets = second.call("presets.get")
        require([g["name"] for g in reopened_presets["wbGroups"]][0] == "自定义组2" and
                any(p["id"] == pid and p["colors"] == ["#123456", "#AB3344", "#008866"]
                    for p in reopened_presets["customPalettes"]),
                "user presets did not persist across bridge restart")
    finally:
        second.close()

    # 3. Optional WB reference band (default None) + 2D Net IntDen batch write with referencePeak=None.
    parent = tmp_root / "mac07-wb"
    parent.mkdir()
    proj = client.call("project.create_demo", {"parent": str(parent)})
    img_rel = "images/mac07-wb.png"
    (Path(proj["projectPath"]) / img_rel).write_bytes(synthetic_lane_png()[0])
    client.call("image.open", {"path": img_rel, "channel": "gray"})
    prof = client.call("image.profile", {"polarity": "dark_bands", "axis": "auto",
                                         "smoothing": 3, "sensitivity": 0.65, "baseline": "local"})
    require(prof.get("referencePeak") is None and
            all(b.get("relativeRatio") is None for b in prof["bands"]),
            "image.profile must default to no reference band")
    assigned = [{"number": b["number"], "included": True,
                 "group": "对照组" if b["number"] <= 4 else "实验组",
                 "label": "target-%d" % b["number"]} for b in prof["bands"]]
    batch = client.call("image.measure_batch", {"profileId": prof["profileId"],
                                                "referencePeak": None, "bands": assigned})
    wb_rows = [r for r in batch["grid"]["rows"] if r["cells"].get("F", {}).get("value") == "wb"]
    require(len(wb_rows) == 8 and
            all(r["cells"].get("T", {}).get("value") == "intensity·px²" for r in wb_rows) and
            all(r["cells"].get("M", {}).get("value") in ("", None) for r in wb_rows),
            "batch write without reference band did not preserve null ratio or intensity·px² unit")
    synced = client.call("prism.table.import_image", {"mode": "wb", "metric": "peakAUC"})
    require(synced["table"]["validCount"] == 8, "Prism sync failed for no-reference WB batch")

    # 4. Graph control audit (opacity 0..1, pointShape=none/hollow_circle, stroke, errorBarDirection, showNs, legend, box_whisker, grouped grayscale, manual X axis).
    t_col = client.call("prism.table.create", {"kind": "column", "name": "Control Audit"})["table"]
    client.call("prism.table.paste", {"tableId": t_col["tableId"], "mode": "replace",
                                      "text": "10\t10.2\n11\t10.9\n9.8\t10.4"})
    a_ns = client.call("prism.analysis.run", {"tableId": t_col["tableId"], "test": "ttest_welch"})["analysis"]
    require(a_ns["headline"]["stars"] == "ns", "expected ns fixture for showNs toggle")
    g_col = client.call("prism.graph.render", {"tableId": t_col["tableId"], "analysisId": a_ns["analysisId"]})["graph"]
    gid = g_col["graphId"]

    r_custom = client.call("prism.graph.update_style", {"graphId": gid, "style": {
        "palette": pid, "controlWhiteBar": False, "barFillOpacity": 0.45, "barStrokeWidth": 2.4, "barWidthPct": 78,
        "pointShape": "circle", "pointSize": 5.5, "pointOpacity": 0.35,
        "errorBarDirection": "up", "errorBarWidth": 2.2, "errorBarCapWidth": 12,
        "titleFontSize": 22, "axisLabelFontSize": 16, "legendOn": True, "showNs": True,
        "xLabel": "组别", "yLabel": "表达量"
    }})
    svg_c = r_custom["svg"]
    require("#123456" in svg_c and "#AB3344" in svg_c, "custom palette colors missing from SVG")
    require('fill-opacity="0.45"' in svg_c and 'stroke-width="2.4"' in svg_c, "bar opacity/stroke missing")
    require('fill-opacity="0.35"' in svg_c and 'r="5.5"' in svg_c, "point opacity/size missing")
    require('data-role="chart-title"' in svg_c and 'data-role="x-axis-title"' in svg_c and
            'data-role="y-axis-title"' in svg_c, "missing data-role hooks for live editing")
    require('font-size="22"' in svg_c and 'font-size="16"' in svg_c, "title/axis font size missing")
    require(">ns<" in svg_c, "showNs=True must render ns bracket")
    col_names = [c[1] for c in client.call("prism.workspace")["tables"][-1]["columns"]]
    require(any(svg_c.count(cn) >= 2 for cn in col_names if cn),
            "column legend missing (expected group label on axis and in legend)")
    r_leg_off = client.call("prism.graph.update_style", {"graphId": gid, "style": {"legendOn": False}})
    require(r_leg_off["svgSha256"] != r_custom["svgSha256"], "legendOn=False must change SVG")
    client.call("prism.graph.update_style", {"graphId": gid, "style": {"legendOn": True}})
    exported = client.call("prism.graph.export_svg", {"graphId": gid, "widthMm": 85, "writeToProject": False})
    require("#123456" in exported["svg"] and "#AB3344" in exported["svg"],
            "exported SVG lost custom palette hex colors")
    require("data-direct-handle" not in exported["svg"],
            "exported SVG must contain zero direct-manipulation handles")
    require('data-role="x-axis"' in exported["svg"] and 'data-role="y-axis"' in exported["svg"] and
            'data-role="group-label"' in exported["svg"] and 'data-role="y-tick-max"' in exported["svg"] and
            'data-group-id="' in exported["svg"] and 'data-group-name="' in exported["svg"],
            "SVG missing V0.2.0 semantic direct-edit data attributes")
    # V0.2.0 plotWidth / plotHeight / sigOffsetY validation, persistence & SVG export (zero handles)
    bad_pw = client.raw("prism.graph.update_style", {"graphId": gid, "style": {"plotWidth": 100}})
    bad_ph = client.raw("prism.graph.update_style", {"graphId": gid, "style": {"plotHeight": 900}})
    bad_so = client.raw("prism.graph.update_style", {"graphId": gid, "style": {"sigOffsetY": 250}})
    require(not bad_pw["ok"] and not bad_ph["ok"] and not bad_so["ok"],
            "out-of-range plotWidth/plotHeight/sigOffsetY must be rejected")
    r_geo = client.call("prism.graph.update_style", {"graphId": gid, "style": {
        "legendPosition": "top", "plotWidth": 420, "plotHeight": 240, "sigOffsetY": -18
    }})
    require('viewBox="0 0 552' in r_geo["svg"] and "data-direct-handle" not in r_geo["svg"],
            "plotWidth/plotHeight did not update SVG viewBox cleanly")
    r_geo_exp = client.call("prism.graph.export_svg", {"graphId": gid, "widthMm": 85, "writeToProject": False})
    require('viewBox="0 0 552' in r_geo_exp["svg"] and "data-direct-handle" not in r_geo_exp["svg"],
            "exported SVG must preserve custom geometry with zero handles")
    client.call("prism.graph.update_style", {"graphId": gid, "style": {
        "legendPosition": "top_right", "plotWidth": None, "plotHeight": None, "sigOffsetY": 0.0
    }})
    # V0.2.0 build 26 (P1-5): 3-layer significance brackets at sigOffsetY=-120 keep strict separation (zero overlap).
    t_3g = client.call("prism.table.create", {"kind": "column", "name": "Three-Layer Sig Clamp"})["table"]
    client.call("prism.table.paste", {"tableId": t_3g["tableId"], "mode": "replace",
                                      "text": "10\t20\t35\n11\t21\t36\n10.5\t20.5\t35.5"})
    a_3g = client.call("prism.analysis.run", {"tableId": t_3g["tableId"], "test": "multiple_comparisons_tukey"})["analysis"]
    g_3g = client.call("prism.graph.render", {"tableId": t_3g["tableId"], "analysisId": a_3g["analysisId"]})["graph"]
    r_3g = client.call("prism.graph.update_style", {"graphId": g_3g["graphId"], "style": {
        "showNs": True, "sigOffsetY": -120.0,
        "significanceVisibility": {c["comparisonId"]: True for c in a_3g["comparisons"]},
    }})
    bracket_ys = sorted(float(y_top) for _, y_top in re.findall(r'd="M[-0-9.]+ ([-0-9.]+)V([-0-9.]+)H', r_3g["svg"]))
    require(len(bracket_ys) >= 3, "expected 3 significance bracket layers for clamp test, got " + str(bracket_ys))
    require(min(bracket_ys) >= 23.99, "top significance bracket escaped canvas top margin: " + str(bracket_ys))
    require(all((bracket_ys[k + 1] - bracket_ys[k]) >= 21.9 for k in range(len(bracket_ys) - 1)),
            "significance brackets overlapped at sigOffsetY=-120: " + str(bracket_ys))
    client.call("prism.graph.update_style", {"graphId": g_3g["graphId"], "action": "delete"})
    client.call("prism.analysis.run", {"analysisId": a_3g["analysisId"], "action": "delete"})
    client.call("prism.table.structure", {"tableId": t_3g["tableId"], "op": "delete_table", "payload": {}})

    r_ns_off = client.call("prism.graph.update_style", {"graphId": gid, "style": {"showNs": False}})
    require(">ns<" not in r_ns_off["svg"], "showNs=False must hide ns bracket")
    r_zero = client.call("prism.graph.update_style", {"graphId": gid, "style": {
        "barFillOpacity": 0.0, "pointShape": "none", "pointOpacity": 0.0, "errorBarDirection": "both"
    }})
    require('data-role="point"' not in r_zero["svg"] and 'fill-opacity="0.0"' in r_zero["svg"],
            "pointShape=none or barFillOpacity=0.0 did not update SVG")
    require(r_zero["svgSha256"] != r_custom["svgSha256"], "errorBarDirection up vs both must differ")

    r_hollow = client.call("prism.graph.update_style", {"graphId": gid, "style": {
        "pointShape": "hollow_circle", "pointOpacity": 0.9, "barFillOpacity": 0.75
    }})
    require('data-role="point"' in r_hollow["svg"] and 'fill="#ffffff"' in r_hollow["svg"],
            "hollow_circle point shape missing")

    r_box = client.call("prism.graph.update_style", {"graphId": gid, "style": {
        "chartType": "box_whisker", "barFillOpacity": 0.5, "pointShape": "circle", "pointOpacity": 0.6
    }})
    require('data-role="box"' in r_box["svg"] and 'fill-opacity="0.5"' in r_box["svg"] and
            'data-role="point"' in r_box["svg"], "box_whisker must honor fill opacity and scatter points")

    t_grp = client.call("prism.table.create", {"kind": "grouped", "name": "Grouped Grayscale"})["table"]
    client.call("prism.table.paste", {"tableId": t_grp["tableId"], "mode": "replace",
                                      "text": "1\t2\t5\t6\n2\t3\t6\t7"})
    g_grp = client.call("prism.graph.render", {"tableId": t_grp["tableId"]})["graph"]
    r_grp = client.call("prism.graph.update_style", {"graphId": g_grp["graphId"], "style": {
        "chartType": "grouped_bar_scatter", "palette": "grayscale", "pointShape": "by_group"
    }})
    require("<rect " in r_grp["svg"] and "<circle " in r_grp["svg"],
            "grouped grayscale palette must distinguish series by point shape")

    t_xy = client.call("prism.table.create", {"kind": "xy", "name": "XY Range"})["table"]
    client.call("prism.table.paste", {"tableId": t_xy["tableId"], "mode": "replace",
                                      "text": "1\t2\n2\t4\n3\t6"})
    g_xy = client.call("prism.graph.render", {"tableId": t_xy["tableId"]})["graph"]
    r_xy = client.call("prism.graph.update_style", {"graphId": g_xy["graphId"], "style": {
        "xAxis": {"mode": "manual", "min": 0, "max": 5}
    }})
    require(">5</text>" in r_xy["svg"] and ">0</text>" in r_xy["svg"], "manual X axis bounds missing")

    # Deleting custom palette falls back referencing graph to nature cleanly.
    client.call("presets.palette", {"action": "delete", "id": pid})
    r_fallback = client.call("prism.graph.render", {"graphId": gid})
    require("#123456" not in r_fallback["svg"], "deleted custom palette still rendered")

    # 5. V0.4.0-PRISM9-STUDIO comprehensive backend checks (7-layer decoupling, white control, patterns, break/log, violin, before_after, horizontal, academic sub/sup).
    t_v4 = client.call("prism.table.create", {
        "kind": "column", "name": "Prism9 Studio Audit",
        "groups": [{"name": "对照组"}, {"name": "低剂量组"}, {"name": "高剂量组"}],
    })["table"]
    client.call("prism.table.paste", {"tableId": t_v4["tableId"], "mode": "replace",
                                      "text": "10\t22\t120\n11\t25\t135\n9.5\t24\t128\n10.4\t21\t140"})
    g_v4 = client.call("prism.graph.render", {"tableId": t_v4["tableId"]})["graph"]
    gid4 = g_v4["graphId"]
    r_def = client.call("prism.graph.render", {"graphId": gid4})
    svg_def = r_def["svg"]
    require('fill="#FFFFFF"' in svg_def and 'stroke="#172033"' in svg_def and 'data-role="legend"' in svg_def,
            "default controlWhiteBar must render white fill, #172033 border and legend swatch")
    require("prism-direct-select-ring" not in svg_def and "data-direct-handle" not in svg_def,
            "SVG must never contain selection rings or handles")

    # Per-series override isolation: modifying gid4 group 0 fill must NOT alter border, scatter, or sibling graph g_v4b!
    g_v4b = client.call("prism.graph.render", {"tableId": t_v4["tableId"]})["graph"]
    g0_id = t_v4["columns"][0][2]
    g1_id = t_v4["columns"][1][2]
    g2_id = t_v4["columns"][2][2]
    r_ov = client.call("prism.graph.update_style", {"graphId": gid4, "style": {
        "seriesOverrides": {g0_id: {"fillColor": "#FFE4E6", "borderColor": "#111827", "pattern": "hatch_right", "pointShape": "square"}}
    }})
    require('fill="url(#pat-' in r_ov["svg"] and 'stroke="#111827"' in r_ov["svg"],
            "seriesOverrides hatch_right pattern or border missing")
    r_sib = client.call("prism.graph.render", {"graphId": g_v4b["graphId"]})
    require("#FFE4E6" not in r_sib["svg"] and "pat-" not in r_sib["svg"],
            "seriesOverrides leaked to sibling graph sharing the same palette")
    r_ov_clr = client.call("prism.graph.update_style", {"graphId": gid4, "style": {"seriesOverrides": {g0_id: None}}})
    require("pat-" not in r_ov_clr["svg"] and 'fill="#FFFFFF"' in r_ov_clr["svg"],
            "seriesOverrides null clear failed")

    # Multi-panel pattern IDs must never collide across panels!
    client.call("prism.graph.update_style", {"graphId": gid4, "style": {"barPattern": "hatch_right"}})
    client.call("prism.graph.update_style", {"graphId": g_v4b["graphId"], "style": {"barPattern": "hatch_right"}})
    fig_p = client.call("prism.figure.create", {"preset": "1x2", "slots": [
        {"row": 1, "col": 1, "graphId": gid4}, {"row": 1, "col": 2, "graphId": g_v4b["graphId"]}
    ]})["figure"]
    fig_svg = client.call("prism.figure.export_svg", {"figureId": fig_p["figureId"], "writeToProject": False})["svg"]
    pat_ids = re.findall(r'<pattern id="(pat-[0-9a-f]+)"', fig_svg)
    require(len(pat_ids) >= 2 and len(pat_ids) == len(set(pat_ids)),
            "pattern IDs collided in multi-panel figure SVG: " + str(pat_ids))
    client.call("prism.figure.update", {"figureId": fig_p["figureId"], "op": "delete_figure", "payload": {}})

    # groupOrder (non-destructive), hiddenGroups, groupDividers.
    orig_col_names = [c[3] for c in client.call("prism.workspace")["tables"][-1]["columns"]]
    r_ord = client.call("prism.graph.update_style", {"graphId": gid4, "style": {
        "groupOrder": [g2_id, g0_id, g1_id], "hiddenGroups": [], "groupDividers": [g1_id]
    }})
    require('data-role="group-divider"' in r_ord["svg"], "groupDividers dashed line missing")
    after_col_names = [c[3] for c in client.call("prism.workspace")["tables"][-1]["columns"]]
    require(orig_col_names == after_col_names, "groupOrder must never mutate underlying table columns")
    r_hid = client.call("prism.graph.update_style", {"graphId": gid4, "style": {"hiddenGroups": [g2_id]}})
    require(r_hid["svg"].count('data-role="bar"') == 2, "hiddenGroups did not hide group from plot")
    client.call("prism.graph.update_style", {"graphId": gid4, "style": {"hiddenGroups": [], "groupOrder": [], "groupDividers": [], "barPattern": "none"}})

    # Axes: frameStyle, tickDirection, minorTickCount, labelAngle=45/90, log10/log2, <=0 fallback, 2-segment break.
    r_ang0 = client.call("prism.graph.update_style", {"graphId": gid4, "style": {"xAxis": {"labelAngle": 0}}})
    r_ang45 = client.call("prism.graph.update_style", {"graphId": gid4, "style": {"xAxis": {"labelAngle": 45}, "frameStyle": "closed_box", "tickDirection": "both", "minorTickCount": 3, "showGrid": True, "gridStyle": "dashed"}})
    h0 = float(re.search(r'viewBox="0 0 [0-9.]+ ([0-9.]+)"', r_ang0["svg"]).group(1))
    h45 = float(re.search(r'viewBox="0 0 [0-9.]+ ([0-9.]+)"', r_ang45["svg"]).group(1))
    require("rotate(-45" in r_ang45["svg"] and h45 > h0, "45deg X-axis labels must expand canvas height")
    r_log = client.call("prism.graph.update_style", {"graphId": gid4, "style": {"yAxis": {"scale": "log10"}, "xAxis": {"labelAngle": 0}}})
    require(r_log["svg"].count('data-role="y-axis"') == 1 and "已自动回退" not in (r_log.get("warning") or ""),
            "positive bar chart on log10 must not falsely fall back due to zero baseline")
    r_brk = client.call("prism.graph.update_style", {"graphId": gid4, "style": {
        "yAxis": {"scale": "linear", "breakEnabled": True, "breakFrom": 32, "breakTo": 100, "breakGapPct": 10}
    }})
    require(r_brk["svg"].count("<line ") > 10 and "断轴区间" not in (r_brk.get("warning") or ""),
            "2-segment Y-axis break failed to render cleanly")
    # Academic ^{} / _{} rich text & XSS safety.
    r_acad = client.call("prism.graph.update_style", {"graphId": gid4, "style": {
        "title": "CO_{2} & R^{2} <script>alert(1)</script> μM",
        "fontFamily": "Times New Roman", "titleBold": True, "axisLabelBold": False,
        "yAxis": {"breakEnabled": False},
    }})
    require('baseline-shift="sub"' in r_acad["svg"] and 'baseline-shift="super"' in r_acad["svg"] and
            "<script>" not in r_acad["svg"] and "&lt;script&gt;" in r_acad["svg"],
            "academic sub/sup tspan rendering or XSS escaping failed")

    # 4 new chart types: bar_only, violin (SciPy KDE + numpy.percentile), before_after, horizontal bar.
    r_bonly = client.call("prism.graph.update_style", {"graphId": gid4, "style": {"chartType": "bar_only"}})
    require('data-role="bar"' in r_bonly["svg"] and 'data-role="point"' not in r_bonly["svg"],
            "bar_only must hide scatter points")
    t_vio0 = time.perf_counter()
    r_vio = client.call("prism.graph.update_style", {"graphId": gid4, "style": {"chartType": "violin", "pointShape": "circle"}})
    vio_ms = (time.perf_counter() - t_vio0) * 1000
    require('data-role="violin"' in r_vio["svg"] and "gaussian_kde" in r_vio["svg"],
            "violin plot must use scipy.stats.gaussian_kde and emit data-role=violin")
    r_ba = client.call("prism.graph.update_style", {"graphId": gid4, "style": {"chartType": "before_after"}})
    require('data-role="pair-line"' in r_ba["svg"], "before_after must render paired connecting lines")
    r_hz = client.call("prism.graph.update_style", {"graphId": gid4, "style": {"chartType": "bar_scatter", "barOrientation": "horizontal"}})
    require('data-role="bar"' in r_hz["svg"] and "rotate(-45" not in r_hz["svg"], "horizontal bar chart failed")

    # Graceful fallbacks: <=0 log10 fallback & violin n<3 fallback.
    t_neg = client.call("prism.table.create", {"kind": "column", "name": "Edge Fallbacks"})["table"]
    client.call("prism.table.paste", {"tableId": t_neg["tableId"], "mode": "replace", "text": "0\t2\n-1\t2"})
    g_neg = client.call("prism.graph.render", {"tableId": t_neg["tableId"]})["graph"]
    r_nlog = client.call("prism.graph.update_style", {"graphId": g_neg["graphId"], "style": {"yAxis": {"scale": "log10"}}})
    require("回退" in (r_nlog.get("warning") or ""), "log10 with <=0 data must emit Chinese fallback notice")
    r_nvio = client.call("prism.graph.update_style", {"graphId": g_neg["graphId"], "style": {"chartType": "violin", "yAxis": {"scale": "linear"}}})
    require("降级" in (r_nvio.get("warning") or "") and 'data-role="violin-fallback"' in r_nvio["svg"],
            "violin with n<3 must degrade gracefully with Chinese notice")

    # Reject invalid enums / hex / out-of-range style fields.
    require(not client.raw("prism.graph.update_style", {"graphId": gid4, "style": {"barBorderColor": "red"}})["ok"],
            "invalid hex color must be rejected")
    require(not client.raw("prism.graph.update_style", {"graphId": gid4, "style": {"barPattern": "rainbow"}})["ok"],
            "invalid barPattern must be rejected")
    require(not client.raw("prism.graph.update_style", {"graphId": gid4, "style": {"yAxis": {"breakEnabled": True, "breakFrom": 50, "breakTo": 20}}})["ok"],
            "inverted breakFrom>=breakTo must be rejected")

    # 6. V0.4.1-FIT-LEGEND-FONT checks: default top_right vertical legend & inline cross-app fonts on 100% of <text>/<tspan>.
    t_v41 = client.call("prism.table.create", {
        "kind": "column", "name": "Legend Font Audit",
        "groups": [{"name": "对照组"}, {"name": "低剂量 10 μM 处理组"}, {"name": "OE-WFS1 高剂量组"}],
    })["table"]
    client.call("prism.table.paste", {"tableId": t_v41["tableId"], "mode": "replace",
                                      "text": "10\t24\t80\n11\t26\t88\n9.5\t23\t85"})
    g_v41 = client.call("prism.graph.render", {"tableId": t_v41["tableId"]})["graph"]
    require(g_v41["style"]["legendPosition"] == "top_right",
            "new graph must default legendPosition to top_right, got " + str(g_v41["style"].get("legendPosition")))
    r_v41_def = client.call("prism.graph.render", {"graphId": g_v41["graphId"]})
    svg_v41 = r_v41_def["svg"]
    vb_w41 = float(re.search(r'viewBox="0 0 ([0-9.]+) ', svg_v41).group(1))
    x_ax_m = re.search(r'data-role="x-axis"[^>]*x2="([0-9.]+)"|x2="([0-9.]+)"[^>]*data-role="x-axis"', svg_v41)
    require(x_ax_m is not None, "missing x-axis x2 in top_right legend SVG")
    x1_val = float(x_ax_m.group(1) or x_ax_m.group(2))
    require('data-legend-pos="top_right"' in svg_v41 and vb_w41 > x1_val + 140,
            f"top_right legend must expand right canvas margin for long labels: vbW={vb_w41}, x1={x1_val}")
    for ff in ("Times New Roman", "Songti SC", "Times New Roman, Songti SC"):
        r_ff = client.call("prism.graph.update_style", {"graphId": g_v41["graphId"], "style": {"fontFamily": ff, "title": "CO_{2} 表达量"}})
        r_ff_exp = client.call("prism.graph.export_svg", {"graphId": g_v41["graphId"], "widthMm": 85, "writeToProject": False})
        for tag_svg in (r_ff["svg"], r_ff_exp["svg"]):
            require("-apple-system" not in tag_svg and "BlinkMacSystemFont" not in tag_svg and "system-ui" not in tag_svg and "var(--" not in tag_svg,
                    "browser-private font token leaked into exported SVG for " + ff)
            require(re.search(r'^<svg[^>]*font-family="' + re.escape(ff) + r'"', tag_svg) is not None,
                    f"root <svg> missing font-family={ff}")
            txt_tags = re.findall(r'<(?:text|tspan)\b[^>]*>', tag_svg)
            require(len(txt_tags) >= 6 and all(f'font-family="{ff}"' in tg for tg in txt_tags),
                    f"not all <text>/<tspan> carry explicit inline font-family={ff}")
    # Legacy font string mapping (Helvetica Neue -> Helvetica)
    r_leg_ff = client.call("prism.graph.update_style", {"graphId": g_v41["graphId"], "style": {"fontFamily": "Helvetica Neue"}})
    require(r_leg_ff["graph"]["style"]["fontFamily"] == "Helvetica" and 'font-family="Helvetica"' in r_leg_ff["svg"],
            "legacy fontFamily Helvetica Neue must map cleanly to Helvetica")
    # HostApp OffscreenPdfExporter must NOT inject -apple-system or BlinkMacSystemFont!
    host_swift = (ROOT / "hosts/mac/HostApp.swift").read_text(encoding="utf-8")
    pdf_block = host_swift.split("private final class OffscreenPdfExporter", 1)[1].split("@main", 1)[0]
    require("-apple-system" not in pdf_block and "BlinkMacSystemFont" not in pdf_block and "font-family:" not in pdf_block,
            "OffscreenPdfExporter must not inject browser-private font-family overriding SVG fonts")

    # 7. SCI Prism look backend checks: above_bar stars, 0.0 aligned decimals, compact_sci, pure #000000 chunky axes, 2:1 rect legend, hidden title.
    t_sci = client.call("prism.table.create", {
        "kind": "column", "name": "SCI BW Replica",
        "groups": [{"name": "Control"}, {"name": "Treatment"}],
    })["table"]
    client.call("prism.table.paste", {"tableId": t_sci["tableId"], "mode": "replace",
                                      "text": "0.42\t0.16\n0.52\t0.22\n0.62\t0.28"})
    a_sci = client.call("prism.analysis.run", {"tableId": t_sci["tableId"], "test": "ttest_independent"})["analysis"]
    require(a_sci["headline"]["stars"] == "*", "expected single-star fixture for SCI replica, got " + str(a_sci["headline"]))
    g_sci = client.call("prism.graph.render", {"tableId": t_sci["tableId"], "analysisId": a_sci["analysisId"]})["graph"]
    r_sci = client.call("prism.graph.update_style", {"graphId": g_sci["graphId"], "style": {
        "palette": "sci_bw", "chartType": "bar_only", "controlWhiteBar": True,
        "barFillOpacity": 1.0, "barBorderColor": "#000000", "barStrokeWidth": 1.2, "barWidthPct": 60,
        "axisLineColor": "#000000", "axisColor": "#000000", "titleColor": "#000000",
        "axisLineWidth": 2.5, "tickLength": 8, "tickDirection": "out", "tickBold": True,
        "axisLabelBold": True, "legendBold": False, "fontFamily": "Times New Roman",
        "titleVisible": False, "yLabel": "Relative cell growth", "xLabel": "",
        "tickFontSize": 14, "groupLabelFontSize": 14.5, "axisLabelFontSize": 17,
        "xAxis": {"labelAngle": 45},
        "yAxis": {"mode": "manual", "min": 0.0, "max": 0.8, "step": 0.2, "tickDecimals": "auto"},
        "legendPosition": "top_right", "legendSwatchShape": "rect",
        "errorBars": "sd", "errorBarColor": "#000000", "errorBarWidth": 1.8, "errorBarCapWidth": 16,
        "errorBarDirection": "up", "sigLayout": "above_bar", "bracketStyle": "stars",
        "aspectPreset": "compact_sci",
    }})
    s_sci = r_sci["svg"]
    for tok in (">0.0<", ">0.2<", ">0.4<", ">0.6<", ">0.8<"):
        require(tok in s_sci, "SCI aligned decimal tick missing: " + tok)
    require('data-sig-layout="above_bar"' in s_sci and 'data-role="sig-star"' in s_sci and ">*<" in s_sci,
            "above_bar direct significance star missing")
    sig_inner = re.search(r'<g[^>]*data-role="sig-brackets"[^>]*>(.*?)</g>', s_sci, re.S)
    require(sig_inner is not None and "<path " not in sig_inner.group(1),
            "above_bar mode must emit zero bracket <path> lines")
    require('data-role="chart-title"' not in s_sci, "titleVisible=False must omit chart title")
    require('stroke="#000000"' in s_sci and 'stroke-width="2.5"' in s_sci and 'stroke-linecap="round"' in s_sci,
            "SCI chunky pure-black rounded axes missing")
    require('fill="#FFFFFF"' in s_sci and 'fill="#000000"' in s_sci and ('fill-opacity="1.0"' in s_sci or 'fill-opacity="1"' in s_sci),
            "SCI white control bar & solid black bar missing")
    require('width="34" height="17"' in s_sci, "SCI 2:1 wide rectangle legend swatch missing")
    require(not client.raw("prism.graph.update_style", {"graphId": g_sci["graphId"], "style": {"sigLayout": "floating"}})["ok"],
            "invalid sigLayout must be rejected")
    require(not client.raw("prism.graph.update_style", {"graphId": g_sci["graphId"], "style": {"aspectPreset": "huge"}})["ok"],
            "invalid aspectPreset must be rejected")
    require(not client.raw("prism.graph.update_style", {"graphId": g_sci["graphId"], "style": {"yAxis": {"tickDecimals": 9}}})["ok"],
            "invalid tickDecimals must be rejected")

    return {
        "presetsFileIsolated": presets_file.is_file(),
        "wbMruOrderVerified": True,
        "builtinDeleteBlocked": True,
        "customPaletteHexExported": True,
        "customPaletteDeleteFallback": True,
        "wbNoRefBatchVerified": True,
        "prism9StudioAudited": True,
        "v041FitLegendFontAudited": True,
        "v042SciPrismLookAudited": True,
        "violinRenderMs": round(vio_ms, 2),
        "graphControlsAudited": [
            "controlWhiteBar(default)", "seriesOverrides(isolated+null-clear)", "barPattern(unique-multi-panel-ids)",
            "groupOrder(non-destructive)", "hiddenGroups", "groupDividers",
            "frameStyle", "tickDirection", "minorTickCount", "labelAngle(45)",
            "yAxis(log10+<=0-fallback+2seg-break)", "academic(sub/sup+xss-escape)",
            "bar_only", "violin(scipy-gaussian_kde+n<3-fallback)", "before_after", "horizontal",
            "barFillOpacity(0..1)", "barStrokeWidth", "barWidthPct",
            "pointShape(none|circle|hollow_circle|by_group)", "pointSize", "pointOpacity(0..1)",
            "errorBarDirection(up|both|down)", "errorBarWidth", "errorBarCapWidth",
            "titleFontSize", "axisLabelFontSize", "legendOn(column)", "showNs",
            "box_whisker(opacity+points)", "grouped(grayscale pointShapes)", "xAxis(manual)",
            "data-role live hooks"
        ],
    }


def run_mac08_scenarios(client, tmp_root):
    """MAC-APP-08 (v2.11.0): WB single-blot pairing, normalization, anti-error guards & paper sync."""
    from runtime.wb_pairing import infer_protein_from_filename, pair_normalize_wb, summarize_wb_blots
    # 1. Filename auto-detection.
    r_gap = infer_protein_from_filename("gapdh_blot1.png")
    r_act = infer_protein_from_filename("β-actin-20261220.tif")
    r_tgt = infer_protein_from_filename("p-AKT_m1.png")
    r_cd = infer_protein_from_filename("CD146_scan.png")
    require(r_gap["proteinRole"] == "internal" and r_gap["proteinName"] == "GAPDH", "gapdh filename detection")
    require(r_act["proteinRole"] == "internal" and r_act["proteinName"] == "β-Actin", "actin filename detection")
    require(r_tgt["proteinRole"] == "target" and r_tgt["proteinName"] == "p-AKT", "p-AKT filename detection")
    require(r_cd["proteinRole"] == "target" and r_cd["proteinName"] == "CD146", "CD146 filename detection")

    # 2. Pure algorithmic exactness checks: skipped lane, duplicate lane, internal<=0, phospho pair, per-blot vs global.
    def mk_row(rid, blot, lane, role, prot, grp, val, img="strip.png"):
        return {"row": lane, "rowId": rid, "mode": "wb", "included": True, "group": grp,
                "primaryMetric": "peakAUC", "primaryValue": float(val), "peakAUC": float(val),
                "imageFile": img, "roiId": "p#1", "laneIndex": lane, "proteinRole": role,
                "proteinName": prot, "blotId": blot, "channel": "gray"}
    algo_rows = [
        # Measure internal FIRST then target in blot 1 (with lane 1 missing on target + 2 Ctrl + 2 Treat).
        mk_row("g1-1", "膜组 1", 1, "internal", "GAPDH", "对照组", 100, "gap1.png"),
        mk_row("g1-2", "膜组 1", 2, "internal", "GAPDH", "对照组", 200, "gap1.png"),
        mk_row("g1-3", "膜组 1", 3, "internal", "GAPDH", "对照组", 200, "gap1.png"),
        mk_row("g1-4", "膜组 1", 4, "internal", "GAPDH", "实验组", 200, "gap1.png"),
        mk_row("g1-5", "膜组 1", 5, "internal", "GAPDH", "实验组", 400, "gap1.png"),
        # Target ratios: L2=100/200=0.5, L3=100/200=0.5 -> Ctrl mean=0.5; L4=200/200=1.0 -> FC=2.0; L5=400/400=1.0 -> FC=2.0
        mk_row("t1-2", "膜组 1", 2, "target", "CD146", "对照组", 100, "cd1.png"),
        mk_row("t1-3", "膜组 1", 3, "target", "CD146", "对照组", 100, "cd1.png"),
        mk_row("t1-4", "膜组 1", 4, "target", "CD146", "实验组", 200, "cd1.png"),
        mk_row("t1-5", "膜组 1", 5, "target", "CD146", "实验组", 400, "cd1.png"),
        # Blot 2 has 10x higher exposure on target: Ctrl mean=5.0, Treat=10.0 -> Per-Blot FC=2.0!
        mk_row("g2-1", "膜组 2", 1, "internal", "GAPDH", "对照组", 100, "gap2.png"),
        mk_row("g2-2", "膜组 2", 2, "internal", "GAPDH", "对照组", 100, "gap2.png"),
        mk_row("g2-3", "膜组 2", 3, "internal", "GAPDH", "实验组", 100, "gap2.png"),
        mk_row("g2-4", "膜组 2", 4, "internal", "GAPDH", "实验组", 100, "gap2.png"),
        mk_row("t2-1", "膜组 2", 1, "target", "CD146", "对照组", 500, "cd2.png"),
        mk_row("t2-2", "膜组 2", 2, "target", "CD146", "对照组", 500, "cd2.png"),
        mk_row("t2-3", "膜组 2", 3, "target", "CD146", "实验组", 1000, "cd2.png"),
        mk_row("t2-4", "膜组 2", 4, "target", "CD146", "实验组", 1000, "cd2.png"),
        # Phospho / Total pair on blot 1.
        mk_row("p1-2", "膜组 1", 2, "target", "p-AKT", "对照组", 50, "pakt.png"),
        mk_row("a1-2", "膜组 1", 2, "target", "Total-AKT", "对照组", 100, "takt.png"),
    ]
    pb = pair_normalize_wb(algo_rows, {"targetProtein": "CD146", "internalProtein": "GAPDH", "normalizationMode": "fold_change_per_blot", "controlGroup": "对照组"})
    require(pb["ok"] and pb["activeCount"] == 8 and any(s["reason"] == "missing_target" and s["laneIndex"] == 1 for s in pb["skippedLanes"]),
            "per-blot pairing or missing-lane detection failed")
    treat_fc = [p["normalizedValue"] for p in pb["pairs"] if p["group"] == "实验组"]
    ctrl_fc = [p["normalizedValue"] for p in pb["pairs"] if p["group"] == "对照组"]
    require(all(abs(v - 2.0) < 1e-9 for v in treat_fc) and all(abs(v - 1.0) < 1e-9 for v in ctrl_fc),
            "per-blot fold change must remove 10x exposure batch effect within 1e-9")
    gl = pair_normalize_wb(algo_rows, {"targetProtein": "CD146", "internalProtein": "GAPDH", "normalizationMode": "fold_change_global", "controlGroup": "对照组"})
    require(gl["ok"] and abs(gl["globalControlMean"] - 2.75) < 1e-9, "global control mean mismatch")
    # Missing control group error when excluding both Ctrl lanes in blot 1.
    no_ctrl = pair_normalize_wb(algo_rows, {"targetProtein": "CD146", "internalProtein": "GAPDH", "normalizationMode": "fold_change_per_blot",
                                            "controlGroup": "对照组", "excludedPairKeys": ["膜组 1::2", "膜组 1::3"]})
    require(not no_ctrl["ok"] and "对照组" in (no_ctrl["error"] or ""), "missing control group must fail loudly")
    # Duplicate lane guard + non-positive internal guard.
    dup_rows = algo_rows + [mk_row("t1-2b", "膜组 1", 2, "target", "CD146", "对照组", 999), mk_row("g1-6", "膜组 1", 6, "internal", "GAPDH", "实验组", 0), mk_row("t1-6", "膜组 1", 6, "target", "CD146", "实验组", 50)]
    dup_res = pair_normalize_wb(dup_rows, {"targetProtein": "CD146", "internalProtein": "GAPDH", "normalizationMode": "ratio"})
    reasons = {s["reason"] for s in dup_res["skippedLanes"]}
    require({"duplicate_lane", "non_positive_internal"} <= reasons, "duplicate/zero-internal guards missing")
    # Phospho/Total auto-suggestion.
    summ = summarize_wb_blots(algo_rows)
    require(any(p["targetProtein"] == "p-AKT" and p["internalProtein"] == "Total-AKT" for p in summ["wbSuggestedPairs"]),
            "phospho/total auto-pair suggestion missing")

    # 3. Full RPC E2E: AP..AS persistence, conflict replace/new_blot, multi-target sync, thumbnails, TSV, excluded lane recompute, paper P linkage.
    parent = tmp_root / "mac08-wb-pair"
    parent.mkdir()
    proj = client.call("project.create_demo", {"parent": str(parent)})
    proj_root = Path(proj["projectPath"])
    doc_before = client.call("document.view")
    frozen_before = doc_before["frozen"]["display"]
    img_gap = "images/gapdh_blot1.png"
    img_cd = "images/CD146_blot1.png"
    img_bax = "images/Bax_blot1.png"
    (proj_root / img_gap).write_bytes(synthetic_lane_png(amplitude_start=40, amplitude_step=5)[0])
    (proj_root / img_cd).write_bytes(synthetic_lane_png(amplitude_start=20, amplitude_step=12)[0])
    (proj_root / img_bax).write_bytes(synthetic_lane_png(amplitude_start=30, amplitude_step=8)[0])

    def write_strip(rel, blot, role, prot, lane_offset=0, policy="ask", replace=False):
        client.call("image.open", {"path": rel, "channel": "gray"})
        prof = client.call("image.profile", {"polarity": "dark_bands", "axis": "auto", "smoothing": 3, "sensitivity": 0.65, "baseline": "local"})
        bands = [{"number": b["number"], "laneIndex": b["number"] + lane_offset, "included": True,
                  "group": "对照组" if b["number"] <= 4 else "实验组",
                  "label": "%s-%d" % (prot, b["number"])} for b in prof["bands"]]
        return client.call("image.measure_batch", {"profileId": prof["profileId"], "bands": bands,
                                                   "blotId": blot, "proteinRole": role, "proteinName": prot,
                                                   "conflictPolicy": policy, "replaceExistingProtein": replace})

    # Measure internal FIRST, then two targets on the same blot.
    w_gap = write_strip(img_gap, "膜组 1", "internal", "GAPDH")
    require(w_gap["count"] == 8 and w_gap["grid"]["rows"][0]["cells"].get("AS", {}).get("value") == "膜组名称",
            "AP..AS header extension missing")
    w_cd = write_strip(img_cd, "膜组 1", "target", "CD146")
    w_bax = write_strip(img_bax, "膜组 1", "target", "Bax")
    require(w_cd["count"] == 8 and w_bax["count"] == 8, "one-blot multi-target writes failed")

    # Optimization 3: Re-measurement conflict protection.
    conflict = write_strip(img_cd, "膜组 1", "target", "CD146", policy="ask")
    require(conflict.get("conflict") is True and conflict.get("reason") == "wb_protein_conflict" and
            conflict.get("suggestedNewBlotId") == "膜组 2", "duplicate re-measure must return conflict prompt")
    replaced = write_strip(img_cd, "膜组 1", "target", "CD146", policy="replace", replace=True)
    require(replaced.get("replacedCount") == 8 and replaced.get("count") == 8, "replaceExistingProtein must replace old rows")
    wb_rows_after = [r for r in replaced["grid"]["rows"] if r["row"] > 1 and r["cells"].get("AR", {}).get("value") == "CD146" and r["cells"].get("AS", {}).get("value") == "膜组 1"]
    require(len(wb_rows_after) == 8, "ghost duplicate rows left after replace")
    saved_new = write_strip(img_cd, "膜组 1", "target", "CD146", policy="new_blot")
    require(saved_new["blotId"] == "膜组 2", "conflictPolicy=new_blot must auto-increment blotId")

    # Preview RPC with thumbnails + excluded lane recompute + TSV.
    prev_all = client.call("image.wb_pair_preview", {"targetProtein": "CD146", "internalProtein": "GAPDH",
                                                     "blotIds": ["膜组 1"], "normalizationMode": "fold_change_per_blot",
                                                     "controlGroup": "对照组", "includeThumbnails": True})
    require(prev_all["ok"] and prev_all["activeCount"] == 8 and
            str(prev_all.get("targetThumbnailURL") or "").startswith("data:image/png;base64,") and
            str(prev_all.get("internalThumbnailURL") or "").startswith("data:image/png;base64,") and
            prev_all["tsv"].startswith("膜组\t泳道\t分组\t目的蛋白\t") and len(prev_all["tsv"].splitlines()) == 9,
            "pair preview thumbnails or TSV invalid")
    prev_excl = client.call("image.wb_pair_preview", {"targetProtein": "CD146", "internalProtein": "GAPDH",
                                                      "blotIds": ["膜组 1"], "normalizationMode": "fold_change_per_blot",
                                                      "controlGroup": "对照组", "excludedPairKeys": ["膜组 1::1"]})
    require(prev_excl["ok"] and prev_excl["activeCount"] == 7 and prev_excl["excludedCount"] == 1 and
            abs(prev_excl["controlMeansByBlot"]["膜组 1"] - prev_all["controlMeansByBlot"]["膜组 1"]) > 1e-6,
            "excluding a control lane must recompute blot control baseline")

    # Sync two targets sharing GAPDH into separate ColumnTables (no overwrite of each other or peakAUC table).
    t_peak = client.call("prism.table.import_image", {"mode": "wb", "metric": "peakAUC"})["table"]
    t_cd = client.call("prism.table.import_image", {"mode": "wb", "wbPair": {
        "targetProtein": "CD146", "internalProtein": "GAPDH", "blotIds": ["膜组 1"],
        "normalizationMode": "fold_change_per_blot", "controlGroup": "对照组"}})["table"]
    t_bax = client.call("prism.table.import_image", {"mode": "wb", "wbPair": {
        "targetProtein": "Bax", "internalProtein": "GAPDH", "blotIds": ["膜组 1"],
        "normalizationMode": "fold_change_per_blot", "controlGroup": "对照组"}})["table"]
    require(len({t_peak["tableId"], t_cd["tableId"], t_bax["tableId"]}) == 3 and
            t_cd["name"].startswith("CD146 / GAPDH") and t_bax["name"].startswith("Bax / GAPDH"),
            "multi-target paired tables must be distinct and human-named")
    first_ref = next(iter(t_cd["refs"].values()))
    require({"blotId", "laneIndex", "targetRowId", "internalRowId", "rawRatio", "normalizedValue"} <= set(first_ref.keys()),
            "paired table cell missing double-source provenance")
    # Dynamic paper P linkage + frozen snapshot stability.
    a_cd = client.call("prism.analysis.run", {"tableId": t_cd["tableId"], "test": "ttest_welch"})["analysis"]
    bind = client.call("prism.analysis.select_for_paper", {"analysisId": a_cd["analysisId"]})
    doc_after = client.call("document.view")
    require(bind["documentDynamicUpdated"] and doc_after["frozen"]["display"] == frozen_before and
            abs(doc_after["dynamic"]["value"] - a_cd["values"]["pValue"]) < 1e-10,
            "paired WB analysis did not link cleanly to step-3 paper dynamic field")
    # Verify legacy gray_records.xlsx rows without AP..AS remain 100% readable.
    wb_meta = client.call("prism.workspace")["imageSourceMeta"]
    require(len(wb_meta["wbBlots"]) >= 2 and len(wb_meta["wbSuggestedPairs"]) >= 2,
            "prism.workspace imageSourceMeta missing wbBlots/wbSuggestedPairs")
    # Ensure no derived foldChange rows polluted gray_records.xlsx.
    all_metrics = {r["cells"].get("V", {}).get("value") for r in client.call("grid.view", {"role": "wb"})["rows"] if r["row"] > 1}
    require("foldChange" not in all_metrics and "normRatio" not in all_metrics,
            "derived ratio rows must never be persisted into gray_records.xlsx")
    return {"filenameDetect": 4, "perBlotBatchCorrected": True, "skippedAndDuplicateGuards": True,
            "phosphoPairSuggested": True, "conflictReplaceAndNewBlot": True,
            "thumbnailsAndTsv": True, "excludedLaneRecomputed": True,
            "multiTargetSeparateTables": True, "paperDynamicLinkedFrozenStable": True}


def run_mac09_scenarios(client, tmp_root):
    """MAC-APP-09 (v2.12.0): Multi-strip independent slots, sync_blot, and one-click send_to_prism."""
    parent = tmp_root / "mac09-notebook"
    parent.mkdir()
    proj = client.call("project.create_demo", {"parent": str(parent)})
    proj_root = Path(proj["projectPath"])
    img_gap = "images/gapdh_wb.png"
    img_cd = "images/CD146_wb.png"
    img_bax = "images/Bax_wb.png"
    img_pakt = "images/p-AKT_wb.png"
    img_takt = "images/Total-AKT_wb.png"
    (proj_root / img_gap).write_bytes(synthetic_lane_png(amplitude_start=40, amplitude_step=5)[0])
    (proj_root / img_cd).write_bytes(synthetic_lane_png(amplitude_start=20, amplitude_step=12)[0])
    (proj_root / img_bax).write_bytes(synthetic_lane_png(amplitude_start=28, amplitude_step=7)[0])
    (proj_root / img_pakt).write_bytes(synthetic_lane_png(amplitude_start=18, amplitude_step=10)[0])
    (proj_root / img_takt).write_bytes(synthetic_lane_png(amplitude_start=35, amplitude_step=4)[0])

    # 1. Open internal + two targets simultaneously in independent slots.
    s_gap = client.call("wb_slot.open", {"slotId": "b1-internal", "path": img_gap, "quantMethod": "profile_peak"})
    s_cd = client.call("wb_slot.open", {"slotId": "b1-cd146", "path": img_cd, "quantMethod": "profile_peak"})
    s_bax = client.call("wb_slot.open", {"slotId": "b1-bax", "path": img_bax, "quantMethod": "profile_peak"})
    require(s_gap["inferredProtein"]["proteinRole"] == "internal" and s_gap["inferredProtein"]["proteinName"] == "GAPDH",
            "wb_slot.open must infer GAPDH internal role")
    require(s_cd["inferredProtein"]["proteinName"] == "CD146" and s_cd["profile"]["peakCount"] == 8 and
            s_gap["profile"]["peakCount"] == 8 and s_bax["profile"]["peakCount"] == 8,
            "independent slots must open and detect 8 peaks each")

    # 2. Rotate internal +0.5° and target -0.5° independently without cross-contamination.
    r_gap = client.call("wb_slot.update", {"slotId": "b1-internal", "rotationDeg": 0.5})
    r_cd = client.call("wb_slot.update", {"slotId": "b1-cd146", "rotationDeg": -0.5})
    require(abs(r_gap["rotationDeg"] - 0.5) < 1e-9 and abs(r_cd["rotationDeg"] + 0.5) < 1e-9 and
            r_gap["previewDataURL"] != r_cd["previewDataURL"],
            "independent slot rotations must not overwrite each other")
    # Reset back to 0° for exact math check.
    r_gap = client.call("wb_slot.update", {"slotId": "b1-internal", "rotationDeg": 0.0})
    r_cd = client.call("wb_slot.update", {"slotId": "b1-cd146", "rotationDeg": 0.0})
    require(r_gap["originalSha256"] == s_gap["originalSha256"] and r_cd["originalSha256"] == s_cd["originalSha256"],
            "slot rotation must preserve read-only original SHA-256")

    # 3. Silent sync_blot replaces cleanly with zero ghost duplicate rows.
    def strip_payload(slot, role, pname, exclude_lane=None):
        bands = [{"number": b["number"], "laneIndex": b["number"], "included": b["number"] != exclude_lane,
                  "group": "对照组" if b["number"] <= 4 else "实验组",
                  "label": "%s-L%d" % (pname, b["number"])} for b in slot["profile"]["bands"]]
        return {"slotId": slot["slotId"], "proteinRole": role, "proteinName": pname, "bands": bands}

    sync1 = client.call("wb_slot.sync_blot", {"blotId": "第 1 块胶", "strips": [
        strip_payload(r_gap, "internal", "GAPDH"),
        strip_payload(r_cd, "target", "CD146"),
        strip_payload(s_bax, "target", "Bax"),
    ]})
    sync2 = client.call("wb_slot.sync_blot", {"blotId": "第 1 块胶", "strips": [
        strip_payload(r_gap, "internal", "GAPDH"),
        strip_payload(r_cd, "target", "CD146"),
    ]})
    cd_rows = [r for r in sync2["grid"]["rows"] if r["row"] > 1 and r["cells"].get("AR", {}).get("value") == "CD146" and r["cells"].get("AS", {}).get("value") == "第 1 块胶"]
    require(sync1["savedCount"] == 24 and len(cd_rows) == 8,
            "silent sync_blot must overwrite in-place with zero ghost rows")

    # 4. Also open phospho/total pair and verify one-click send_to_prism creates tables + analyses + graphs.
    s_pakt = client.call("wb_slot.open", {"slotId": "b1-pakt", "path": img_pakt, "quantMethod": "profile_peak"})
    s_takt = client.call("wb_slot.open", {"slotId": "b1-takt", "path": img_takt, "quantMethod": "profile_peak"})
    sent = client.call("wb_slot.send_to_prism", {
        "syncBlots": [{"blotId": "第 1 块胶", "strips": [
            strip_payload(r_gap, "internal", "GAPDH"),
            strip_payload(r_cd, "target", "CD146"),
            strip_payload(s_bax, "target", "Bax"),
            strip_payload(s_pakt, "target", "p-AKT"),
            strip_payload(s_takt, "target", "Total-AKT"),
        ]}],
        "blotIds": ["第 1 块胶"],
        "normalizationMode": "fold_change_per_blot",
        "controlGroup": "对照组",
        "excludedPairKeys": ["第 1 块胶::1"],
        "targets": [
            {"targetProtein": "CD146", "internalProtein": "GAPDH"},
            {"targetProtein": "Bax", "internalProtein": "GAPDH"},
            {"targetProtein": "p-AKT", "internalProtein": "Total-AKT"},
        ],
    })
    require(sent["ok"] and len(sent["created"]) == 3 and sent["firstTableId"] and sent["firstGraphId"] and sent["firstAnalysisId"],
            "send_to_prism must build 3 tables, analyses, and graphs and focus first graph")
    names = [c["tableName"] for c in sent["created"]]
    require(any(n.startswith("CD146 / GAPDH") for n in names) and
            any(n.startswith("Bax / GAPDH") for n in names) and
            any(n.startswith("p-AKT / Total-AKT") for n in names),
            "send_to_prism table names mismatch: " + str(names))
    return {"independentSlots": 5, "independentRotationVerified": True, "zeroGhostRowsOnResync": True,
            "sentTablesAndGraphs": len(sent["created"]), "phosphoTotalDenominator": True}


def _synth_full_field_wb_png(darkbox=False, n_lanes=6, weak_lane=None, flat_zone=False):
    """Synthetic 4:3 full-field WB image (brightfield white-bg or dark-box bright membrane)."""
    width, height = 960, 720
    mx0, mx1, my0, my1 = 220, 740, 295, 425
    centers = [mx0 + 60 + i * ((mx1 - mx0 - 120) / max(1, n_lanes - 1)) for i in range(n_lanes)]
    rows = []
    outer = 24 if darkbox else 254
    for y in range(height):
        row = bytearray(1 + width)
        row[0] = 0
        in_mem_y = my0 <= y <= my1
        in_band_y = (my0 + 24) <= y <= (my1 - 24)
        for x in range(width):
            if in_mem_y and mx0 <= x <= mx1:
                val = 236
                if in_band_y:
                    for idx, cx in enumerate(centers):
                        if flat_zone and idx in (0, 5):
                            continue
                        dx = abs(x - cx)
                        if dx < 18:
                            amp = 18 if (weak_lane is not None and idx == weak_lane) else (120 + (idx % 3) * 20)
                            val -= int(amp * (1.0 - dx / 18.0))
                row[1 + x] = max(0, min(255, val))
            else:
                row[1 + x] = outer
        rows.append(bytes(row))
    raw = b"".join(rows)
    def chunk(ctype, data):
        return (struct.pack(">I", len(data)) + ctype + data +
                struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def run_mac09a_scenarios(client, tmp_root):
    """MAC-APP-09A (v2.12.1): Full-field auto-crop, dark-box polarity, equal split, and ROI/split persistence."""
    proj = Path(client.call("project.create_demo", {"parent": str(tmp_root)})["projectPath"])
    client.call("presets.settings", {"wbAutoCrop": True})
    bf_rel = "images/synth_full_bf_wb.png"
    db_rel = "images/synth_full_db_wb.png"
    fz_rel = "images/synth_full_flat_wb.png"
    (proj / bf_rel).write_bytes(_synth_full_field_wb_png(darkbox=False, n_lanes=6))
    (proj / db_rel).write_bytes(_synth_full_field_wb_png(darkbox=True, n_lanes=6))
    (proj / fz_rel).write_bytes(_synth_full_field_wb_png(darkbox=True, n_lanes=6, flat_zone=True))

    # 1. Brightfield 4:3 auto-crop & 6 adjacent bands.
    bf = client.call("wb_slot.open", {"slotId": "p09a-bf", "path": bf_rel})
    require(bf["autoCropped"] and bf["boxKind"] == "brightfield_white_bg", "brightfield 4:3 did not auto-crop")
    require(bf["cropRoi"]["width"] < 660 and bf["cropRoi"]["height"] < 260, "brightfield cropRoi not tight enough")
    require(bf["previewWidth"] == bf["cropRoi"]["width"] and bf["previewHeight"] == bf["cropRoi"]["height"],
            "cropped preview dimensions must match cropRoi")
    require(bf["fullPreviewDataURL"].startswith("data:image/png;base64,"), "missing fullPreviewDataURL")
    require(bf["profile"]["polarity"] == "dark_bands" and bf["profile"]["peakCount"] == 6,
            "brightfield 6-band detection failed: " + str(bf["profile"]["peakCount"]))

    # 2. Dark camera box surrounding bright membrane -> must detect dark_bands (NOT bright_bands!) & 6 bands.
    db = client.call("wb_slot.open", {"slotId": "p09a-db", "path": db_rel})
    require(db["autoCropped"] and db["boxKind"] == "darkbox_bright_membrane", "dark-box membrane did not auto-crop")
    require(db["profile"]["polarity"] == "dark_bands" and db["profile"]["peakCount"] == 6,
            "dark-box polarity or 6-band detection failed: " + str((db["profile"]["polarity"], db["profile"]["peakCount"])))

    # 3. Equal split preserves ALL N lanes even when outer zones are completely flat!
    fz = client.call("wb_slot.open", {"slotId": "p09a-fz", "path": fz_rel})
    eq6 = client.call("wb_slot.update", {"slotId": "p09a-fz", "equalSplitCount": 6})
    require(eq6["profile"]["peakCount"] == 6 and len(eq6["profile"]["boundaries"]) == 7,
            "equalSplitCount=6 must preserve all 6 lanes even with flat outer segments")
    # Manual split add + move + delete.
    b_orig = list(eq6["profile"]["boundaries"])
    mid = (b_orig[2] + b_orig[3]) // 2
    b_added = sorted(b_orig + [mid])
    added = client.call("wb_slot.update", {"slotId": "p09a-fz", "boundaries": b_added})
    require(len(added["profile"]["boundaries"]) == 8 and added["profile"]["peakCount"] == 7, "manual split add failed")
    b_del = [v for v in b_added if v != mid]
    deleted = client.call("wb_slot.update", {"slotId": "p09a-fz", "boundaries": b_del})
    require(len(deleted["profile"]["boundaries"]) == 7 and deleted["profile"]["peakCount"] == 6, "manual split delete failed")
    reset_auto = client.call("wb_slot.update", {"slotId": "p09a-fz", "resetSplits": True})
    require(not reset_auto["profile"]["manualSplits"], "resetSplits must clear manualSplits")

    # 4. targetCount=6 recovers weak 6th band cleanly.
    wk_rel = "images/synth_full_wk_wb.png"
    (proj / wk_rel).write_bytes(_synth_full_field_wb_png(darkbox=False, n_lanes=6, weak_lane=5))
    wk = client.call("wb_slot.open", {"slotId": "p09a-wk", "path": wk_rel})
    wk6 = client.call("wb_slot.update", {"slotId": "p09a-wk", "targetCount": 6})
    require(wk6["profile"]["peakCount"] == 6, "targetCount=6 failed to recover 6 lanes")

    # 5. Manual cropRoi + reset full frame + autoCrop re-locate.
    man_roi = {"x": 200, "y": 280, "width": 560, "height": 160}
    mc = client.call("wb_slot.update", {"slotId": "p09a-bf", "cropRoi": man_roi})
    require(mc["cropRoi"] == man_roi and not mc["autoCropped"] and mc["previewWidth"] == 560, "manual cropRoi failed")
    full_c = client.call("wb_slot.update", {"slotId": "p09a-bf", "cropRoi": None})
    require(full_c["cropRoi"] is None and full_c["previewWidth"] == 960 and full_c["previewHeight"] == 720, "reset full frame failed")
    re_auto = client.call("wb_slot.update", {"slotId": "p09a-bf", "autoCrop": True})
    require(re_auto["autoCropped"] and re_auto["cropRoi"] is not None, "autoCrop re-locate failed")

    # 6. CSS stacking & split-line interaction rules check.
    app_css = (ROOT / "hosts/mac/web/app.css").read_text(encoding="utf-8")
    for token in (".guide-strip", "z-index: 30", "scroll-padding-top", "min-height: 420px",
                  ".wb-split-hit", ".wb-split-del-hit", ".wb-split-ghost", ".wb-nb-strip-overlay"):
        require(token in app_css, "missing MAC-APP-09A CSS token: " + token)
    return {
        "brightfieldCrop": bf["cropRoi"],
        "darkboxCrop": db["cropRoi"],
        "darkboxPolarity": db["profile"]["polarity"],
        "equalSplit6PreservedFlat": True,
        "manualSplitAddDelete": True,
        "targetCountWeakBandRecovered": True,
        "roiManualResetAutoRoundtrip": True,
    }


def run_mac10_scenarios(client, tmp_root):
    """MAC-APP-10 (v2.13.0): Verify all 9 P0 fixes (persistence, corrupt backup, Chinese errors, Swift/CSS audits)."""
    # 1. P0-5: WB notebook state persistence across fresh MacRuntime reopen.
    proj_dir = Path(client.call("project.create_demo", {"parent": str(tmp_root)})["projectPath"])
    bf_rel = "images/p10_bf_wb.png"
    (proj_dir / bf_rel).write_bytes(_synth_full_field_wb_png(darkbox=False, n_lanes=6))
    saved_nb = {
        "version": 1, "activeBlotId": "blot-1", "activeBrushGroup": "实验组",
        "normMode": "fold_change_per_blot", "controlGroup": "对照组",
        "mergeBlotIds": ["blot-1"], "activeTargetKey": "TargetX",
        "blots": [{
            "id": "blot-1", "name": "第 1 块胶",
            "lanes": [{"laneIndex": i, "group": "对照组" if i <= 3 else "实验组", "included": i != 2} for i in range(1, 7)],
            "strips": [{
                "slotId": "blot-1-target-1", "role": "target", "proteinName": "TargetX",
                "denominatorSlotId": "auto", "path": bf_rel, "imageFile": "p10_bf_wb.png",
                "channel": "gray", "rotationDeg": 0.5, "padColor": "FFFFFF",
                "laneOffset": 0, "polarity": "dark_bands", "baseline": "local",
                "smoothing": 3, "sensitivity": 0.65,
                "cropRoi": {"x": 207, "y": 289, "width": 547, "height": 143},
                "autoCropped": True, "boxKind": "brightfield_white_bg",
                "boundaries": [207, 298, 389, 480, 571, 662, 753],
                "manualSplits": True, "keepEmptySegments": True,
                "previewDataURL": "SHOULD_BE_STRIPPED",
            }],
        }],
    }
    res_save = client.call("wb_notebook.save", {"wbNotebook": saved_nb})
    require(res_save["ok"] and res_save["blotCount"] == 1, "wb_notebook.save failed")
    reopened = client.call("project.open", {"path": str(proj_dir)})
    nb_out = reopened.get("wbNotebook")
    require(isinstance(nb_out, dict) and len(nb_out["blots"]) == 1, "wbNotebook not restored on project.open")
    st_out = nb_out["blots"][0]["strips"][0]
    require("previewDataURL" not in st_out, "wb_notebook.save must strip large previewDataURL blobs")
    require(st_out["cropRoi"] == {"x": 207, "y": 289, "width": 547, "height": 143} and
            st_out["rotationDeg"] == 0.5 and st_out["boundaries"] == [207, 298, 389, 480, 571, 662, 753] and
            nb_out["blots"][0]["lanes"][1]["included"] is False,
            "wbNotebook fields did not roundtrip faithfully")
    state_json = json.loads((proj_dir / ".labarchive_workstation" / "state.json").read_text(encoding="utf-8"))
    require("wbNotebook" in state_json and "previewDataURL" not in json.dumps(state_json),
            "state.json must store sanitized wbNotebook only")

    # 2. P0-9: Corrupt state.json backup + friendly Chinese warning & _error_for Chinese mapping.
    corrupt_proj = Path(client.call("project.create_demo", {"parent": str(tmp_root)})["projectPath"])
    ws_dir = corrupt_proj / ".labarchive_workstation"
    ws_dir.mkdir(exist_ok=True)
    (ws_dir / "state.json").write_text("{corrupt-json", encoding="utf-8")
    corrupt_open = client.call("project.open", {"path": str(corrupt_proj)})
    baks = list(ws_dir.glob("state.json.corrupt.*.bak"))
    require(len(baks) == 1 and baks[0].read_text(encoding="utf-8") == "{corrupt-json",
            "corrupt state.json must be backed up as .bak")
    require(any("损坏" in w and baks[0].name in w for w in (corrupt_open.get("warnings") or [])),
            "project.open must return Chinese warning for corrupt state.json")

    sys.path.insert(0, str(ROOT))
    from runtime.mac_bridge import _error_for
    mapped = _error_for(KeyError("internal_secret_key"))
    require("内部错误" in mapped["message"] and "internal_secret_key" not in mapped["message"] and
            "internal_secret_key" in mapped["details"]["detail"],
            "_error_for must return friendly Chinese message and tuck technical detail away")

    # 3. P0-3, P0-4, P0-6, P0-7, P0-9 static audits on app.html, app.css, app.js, HostApp.swift.
    app_html = (ROOT / "hosts/mac/web/app.html").read_text(encoding="utf-8")
    require(re.search(r'<button[^>]*id="btn-qa"[^>]*\bhidden\b', app_html) is not None,
            "QA debug button must be hidden by default in production app.html")
    app_css = (ROOT / "hosts/mac/web/app.css").read_text(encoding="utf-8")
    for token in (".topbar .tb-right", "@media (max-width: 1300px)", "@media (max-width: 1140px)",
                  "@media (max-width: 1000px)", ".project-empty-recent"):
        require(token in app_css, "missing MAC-APP-10 CSS rule: " + token)
    app_js = (ROOT / "hosts/mac/web/app.js").read_text(encoding="utf-8")
    require("`.labarchive_workstation`" not in app_js, "accidental tagged template literal must be gone")
    require("function renderPaper(" not in app_js and "function renderArchive(" not in app_js,
            "retired renderPaper/renderArchive dead code should be removed in V0.6.1")
    prism_js = (ROOT / "hosts/mac/web/prism.js").read_text(encoding="utf-8")
    require("待外部对拍" not in prism_js and "兼容旧视图" not in prism_js,
            "retired 待外部对拍 and 兼容旧视图 strings must be gone from prism.js")
    require('stroke="#172033"' not in app_js, "nbPreviewSvg hardcoded dark error bar color must be replaced")

    swift_src = (ROOT / "hosts/mac/HostApp.swift").read_text(encoding="utf-8")
    for token in ("import UniformTypeIdentifiers", "allowedContentTypes = [.png, .tiff, .jpeg]",
                  "runningApplications(withBundleIdentifier:", "LABARCHIVE_ALLOW_MULTI_INSTANCE",
                  "setFrameAutosaveName", "WKUIDelegate", "registerForDraggedTypes([.fileURL])",
                  "performDragOperation", "windowShouldClose", "terminationHandler",
                  "restartIfNeeded", "timeoutSeconds", "window.__runtimeRecovered",
                  "window.__imagesDropped", "window.__menuAction", "wb_notebook.save",
                  'NSMenu(title: "编辑")', 'NSMenu(title: "显示")', 'NSMenu(title: "窗口")',
                  "undo:", "redo:", "NSText.cut(_:)", "NSText.copy(_:)", "NSText.paste(_:)", "NSText.selectAll(_:)", "pageZoom"):
        require(token in swift_src, "missing MAC-APP-10 HostApp.swift requirement: " + token)
    require("allowedFileTypes" not in swift_src, "deprecated allowedFileTypes must be removed")
    return {
        "wbNotebookPersisted": True, "previewBlobStripped": True,
        "corruptStateBackedUp": baks[0].name, "chineseInternalErrorMapped": True,
        "qaHiddenByDefault": True, "swiftHardeningAudited": True,
    }


def run_mac11_scenarios(client, tmp_root):
    """MAC-APP-11 (v2.14.0): 300/600 DPI PNG + vector PDF + clipboard copy + WB Marker + compact tabs + P= fix."""
    project = client.call("project.create_demo", {"parent": str(tmp_root)})
    proj_dir = Path(project["projectPath"])
    def raster(scale):
        return base64.b64encode(synthetic_png(1004*scale, 703*scale, bytes([15, 225])*(502*703*scale*scale))).decode()
    sample_svg = '<svg viewBox="0 0 600 420"><rect x="0" y="0" width="600" height="420" fill="#ffffff"/><rect x="120" y="100" width="80" height="220" fill="#2B4C7E"/><line x1="160" y1="70" x2="160" y2="100" stroke="#111827" stroke-width="2"/><circle cx="160" cy="140" r="4" fill="#B84231"/></svg>'
    p300 = client.call("export.save_asset", {"projectId": project["projectId"], "format": "png", "name": "../../escape/图A", "dpi": 300, "widthMm": 85, "svg": sample_svg, "dataBase64": raster(1)})
    p300_2 = client.call("export.save_asset", {"projectId": project["projectId"], "format": "png", "name": "../../escape/图A", "dpi": 300, "widthMm": 85, "svg": sample_svg, "dataBase64": raster(1)})
    p600 = client.call("export.save_asset", {"projectId": project["projectId"], "format": "png", "name": "图A", "dpi": 600, "widthMm": 85, "svg": sample_svg, "dataBase64": raster(2)})
    require(p300["savedPath"].startswith("exports/") and ".." not in p300["savedPath"], "export path traversal guard failed")
    require(p300["savedPath"] != p300_2["savedPath"] and p300_2["fileName"].endswith("-300dpi-2.png"), "PNG non-overwrite suffix failed")
    require(p600["widthPx"] == p300["widthPx"] * 2 and p600["heightPx"] == p300["heightPx"] * 2,
            "600 DPI dimensions must be exact 2x of 300 DPI")
    png300_bytes = (proj_dir / p300["savedPath"]).read_bytes()
    png600_bytes = (proj_dir / p600["savedPath"]).read_bytes()
    require(png300_bytes.startswith(b"\x89PNG\r\n\x1a\n") and b"pHYs" in png300_bytes, "300 DPI PNG missing header/pHYs")
    require(struct.pack(">II", 11811, 11811) in png300_bytes and struct.pack(">II", 23622, 23622) in png600_bytes,
            "PNG pHYs chunk must encode 300/600 DPI")

    from runtime.export_assets import svg_to_vector_pdf
    pdf_b64 = base64.b64encode(svg_to_vector_pdf(sample_svg, 175)).decode("ascii")
    pdf1 = client.call("export.save_asset", {"projectId": project["projectId"], "format": "pdf", "name": "图A", "dpi": 300, "widthMm": 175, "svg": sample_svg, "pdfBase64": pdf_b64})
    pdf2 = client.call("export.save_asset", {"projectId": project["projectId"], "format": "pdf", "name": "图A", "dpi": 300, "widthMm": 175, "svg": sample_svg, "dataBase64": pdf_b64})
    pdf_bytes = (proj_dir / pdf1["savedPath"]).read_bytes()
    require(pdf_bytes.startswith(b"%PDF-") and b"/MediaBox" in pdf_bytes and b"%%EOF" in pdf_bytes, "invalid PDF structure")
    require(pdf1["savedPath"] != pdf2["savedPath"] and pdf2["fileName"].endswith("-2.pdf"), "PDF non-overwrite suffix failed")

    # Verify newly created demo report.docx does not contain duplicate "P = P =".
    doc_view = client.call("document.view")
    all_text = " ".join(b.get("text", "") for b in (doc_view.get("blocks") or []))
    require("统计结果：" in all_text and "P = P =" not in all_text, "demo report.docx must not contain duplicate P = P =")

    # Persist markerBandNumbers in state.json via wb_notebook.save.
    nb_res = client.call("wb_notebook.save", {"wbNotebook": {
        "blots": [{"id": "blot-1", "name": "第 1 块胶", "lanes": [], "strips": [
            {"slotId": "blot-1-internal-1", "role": "internal", "proteinName": "GAPDH", "markerBandNumbers": [1, 8, 1]}
        ]}]
    }})
    require(nb_res["ok"], "wb_notebook.save markerBandNumbers failed")
    reopen = client.call("project.open", {"path": str(proj_dir)})
    require(reopen["wbNotebook"]["blots"][0]["strips"][0]["markerBandNumbers"] == [1, 8],
            "markerBandNumbers dedupe/sort persistence failed")

    # Swift host source audit for NSPasteboard, OffscreenPdfExporter, revealExport & allowlist.
    swift_src = ((ROOT / "hosts/mac/HostApp.swift").read_text(encoding="utf-8") + "\n" +
                 (ROOT / "hosts/mac/ClipboardWriter.swift").read_text(encoding="utf-8"))
    for token in ("host.copyToClipboard", "host.copyImageToClipboard", "NSPasteboard.general",
                  "forType: .pdf", "public.svg-image", "forType: .png", "forType: .tiff",
                  "host.exportPdfFromSvg", "OffscreenPdfExporter", "createPDF(configuration:",
                  "host.revealExport", "activateFileViewerSelecting", '"export.save_asset"'):
        require(token in swift_src, "missing MAC-APP-11/13 HostApp.swift requirement: " + token)
    return {
        "png300": [p300["widthPx"], p300["heightPx"]], "png600": [p600["widthPx"], p600["heightPx"]],
        "pdfHeaderValid": True, "nonOverwriteVerified": True, "markerPersisted": True,
        "demoReportNoDuplicateP": True,
    }


def run_mac11a_scenarios(client, tmp_root, env):
    """MAC-APP-11A (v2.14.1): wbAutoCrop default on & persist, ROI/split mapping audits, custom color popover."""
    iso_dir = tmp_root / "mac11a-presets"
    iso_dir.mkdir(exist_ok=True)
    iso_presets = iso_dir / "user_presets.json"
    iso_env = dict(env, LABARCHIVE_USER_PRESETS_PATH=str(iso_presets))
    proj_dir = Path(client.call("project.create_demo", {"parent": str(iso_dir)})["projectPath"])
    bf_rel = "images/p11a_bf_wb.png"
    (proj_dir / bf_rel).write_bytes(_synth_full_field_wb_png(darkbox=False, n_lanes=6))

    # 1. Fresh isolated user_presets.json defaults wbAutoCrop=True, then opt out; 4:3 opens uncropped.
    c1 = RPCClient(BRIDGE, iso_dir, iso_env, os.devnull)
    try:
        p0 = c1.call("presets.get", {})
        require(p0.get("wbAutoCrop") is True, "wbAutoCrop must default to True")
        c1.call("project.open", {"path": str(proj_dir)})
        fresh = c1.call("wb_slot.open", {"slotId":"first", "path":bf_rel, "initialEmpty":True})
        require(fresh["autoCropped"] and not fresh["profile"]["bands"], "default crop must start without boxes")
        c1.call("presets.settings", {"wbAutoCrop": False})
        c1.close()
        c1 = RPCClient(BRIDGE, iso_dir, iso_env, os.devnull)
        require(c1.call("presets.get")["wbAutoCrop"] is False, "opt-out did not persist")
        c1.call("project.open", {"path": str(proj_dir)})
        full_open = c1.call("wb_slot.open", {"slotId": "p11a-full", "path": bf_rel})
        require(full_open["cropRoi"] is None and not full_open["autoCropped"] and full_open["previewWidth"] == 960,
                "4:3 image must stay full uncropped when wbAutoCrop is False")
        # Manual autoCrop=True override still works even when switch is False.
        man_auto = c1.call("wb_slot.open", {"slotId": "p11a-man", "path": bf_rel, "autoCrop": True})
        require(man_auto["autoCropped"] and man_auto["cropRoi"] is not None and man_auto["previewWidth"] < 700,
                "explicit autoCrop=True must work even when wbAutoCrop is False")
        # Persist wbAutoCrop=True.
        p1 = c1.call("presets.settings", {"wbAutoCrop": True})
        require(p1.get("wbAutoCrop") is True, "presets.settings failed to enable wbAutoCrop")
    finally:
        c1.close()

    # 2. Fresh runtime reopen restores wbAutoCrop=True and auto-crops 4:3 image.
    c2 = RPCClient(BRIDGE, iso_dir, iso_env, os.devnull)
    try:
        p2 = c2.call("presets.get", {})
        require(p2.get("wbAutoCrop") is True, "wbAutoCrop=True did not persist across restart")
        c2.call("project.open", {"path": str(proj_dir)})
        auto_open = c2.call("wb_slot.open", {"slotId": "p11a-on", "path": bf_rel})
        require(auto_open["autoCropped"] and auto_open["cropRoi"] is not None,
                "wbAutoCrop=True must auto-crop new 4:3 image on open")
    finally:
        c2.close()

    # 3. Static audits for pixel-exact ROI/split mapping, anchored color popover, zero native <input type="color">, allowlist.
    prism_js = (ROOT / "hosts/mac/web/prism.js").read_text(encoding="utf-8")
    app_js = (ROOT / "hosts/mac/web/app.js").read_text(encoding="utf-8")
    app_css = (ROOT / "hosts/mac/web/app.css").read_text(encoding="utf-8")
    app_html = (ROOT / "hosts/mac/web/app.html").read_text(encoding="utf-8")
    swift_src = (ROOT / "hosts/mac/HostApp.swift").read_text(encoding="utf-8")
    for label, text in (("prism.js", prism_js), ("app.js", app_js), ("app.html", app_html)):
        require(not re.search(r'type\s*=\s*["\']color["\']', text, re.I),
                label + " must not contain native <input type='color'>")
    for token in ("getScreenCTM", "nbClientToSplitPos", "nbRoiNormFromRect", "nbSplitNeighborBounds", "nb-auto-crop-toggle"):
        require(token in app_js, "missing MAC-APP-11A app.js requirement: " + token)
    for token in (".wb-nb-roi-stage", ".wb-nb-drawer-strip", ".prism-color-popover", "flex-wrap: nowrap"):
        require(token in app_css, "missing MAC-APP-11A app.css requirement: " + token)
    require('"presets.settings"' in swift_src, "HostApp.swift missing presets.settings allowlist")
    return {
        "wbAutoCropDefaultTrue": True,
        "wbAutoCropPersistAcrossRestart": True,
        "manualAutoCropOverride": True,
        "zeroNativeColorInputs": True,
        "coordAndPopoverAudited": True,
    }


def run_mac11b_scenarios():
    """MAC-APP-11B (v2.14.2): Fixed-anchor title editor portal & Excel-grade Prism data table audits."""
    prism_js = (ROOT / "hosts/mac/web/prism.js").read_text(encoding="utf-8")
    app_css = (ROOT / "hosts/mac/web/app.css").read_text(encoding="utf-8")
    app_js = (ROOT / "hosts/mac/web/app.js").read_text(encoding="utf-8")
    for token in ("computeCanvasEditPos", "syncCanvasEditorPortal", "removeCanvasEditorPortal",
                  "p-canvas-edit-host", "selectionToTsv", "parseTabular", "computeFillEdits",
                  "computeSelectionStats", "paintSelectionClasses", "enterEditMode",
                  "data-pfill-handle", "data-pselect-all", "insertGrpBefore", "insertGrpAfter",
                  "history.undo", "history.redo"):
        require(token in prism_js, "missing MAC-APP-11B prism.js requirement: " + token)
    for token in (".prism-canvas-edit-host", ".prism-canvas-inline-edit", "is-in-range",
                  "sel-top", "sel-bottom", "sel-left", "sel-right", ".prism-fill-handle",
                  ".is-fill-preview", ".prism-sel-stats"):
        require(token in app_css, "missing MAC-APP-11B app.css requirement: " + token)
    require("event.defaultPrevented" in app_js, "app.js Cmd+Z must defer when Prism already handled it")
    return {"titlePortalAudited": True, "excelTableAudited": True, "cmdZDeferAudited": True}


def run_mac12_scenarios(client, tmp_root):
    """MAC-APP-12 (v2.15.0): uniform_box vs real ImageJ1 1.54p, tilt/ROI stability, 16-bit, saturation, persistence."""
    import math as _math
    from runtime.wb_box_quant import (
        decode_gray_native, detect_uniform_boxes, measure_box_with_ring,
        rotate_native_bilinear, write_native_gray_png,
    )
    from runtime.gel_profile import analyze_pixels as _gp_analyze
    from runtime.image_channels import _png_gray_depth

    proj_dir = Path(client.call("project.create_demo", {"parent": str(tmp_root)})["projectPath"])
    # 1. Exact ImageJ1 1.54p measure_roi reconciliation (< 1e-6) on BOTH dark_bands & bright_bands!
    def _write_png8(p, w, h, buf):
        p.write_bytes(_png_gray_depth(w, h, bytes(buf), 8))

    w, h = 160, 80
    dark_buf = bytearray([220] * (w * h))
    for y in range(h):
        for x in range(w):
            # Strong linear horizontal background gradient!
            bg = max(140, min(245, int(235 - x * 0.45)))
            dark_buf[y * w + x] = bg
    for y in range(30, 50):
        for x in range(50, 110):
            dark_buf[y * w + x] = max(0, dark_buf[y * w + x] - 115)
    p_dark = proj_dir / "images/p12_ij_dark.png"
    _write_png8(p_dark, w, h, dark_buf)
    # Measure identical box + upper/lower rings via real built-in ImageJ1!
    box = {"x": 50, "y": 30, "width": 60, "height": 20}
    bg_px = 8
    m_dark = measure_box_with_ring(w, h, dark_buf, box, polarity="dark_bands", bg_band_px=bg_px, max_val=255)
    client.call("image.open", {"path": "images/p12_ij_dark.png"})
    def _ij_rect(rx, ry, rw, rh):
        client.call("image.roi", {"x": rx, "y": ry, "width": rw, "height": rh})
        return client.call("image.measure")["measurement"]
    ij_box = _ij_rect(50, 30, 60, 20)
    ij_up = _ij_rect(50, 22, 60, 8)
    ij_lo = _ij_rect(50, 50, 60, 8)
    ij_area = float(ij_box["areaPx"])
    ij_int_den = float(ij_box["intDen"])
    ij_bg_raw = (float(ij_up["intDen"]) + float(ij_lo["intDen"])) / (
        float(ij_up["areaPx"]) + float(ij_lo["areaPx"])
    )
    ij_net_dark = abs(ij_int_den - ij_area * ij_bg_raw)
    diff_dark = abs(m_dark["netIntDen"] - ij_net_dark)
    require(diff_dark < 1e-6, f"dark_bands uniform_box vs ImageJ1 mismatch: {diff_dark}")

    # Bright bands (inverted) vs real ImageJ1!
    bright_buf = bytearray(255 - v for v in dark_buf)
    p_bright = proj_dir / "images/p12_ij_bright.png"
    _write_png8(p_bright, w, h, bright_buf)
    m_bright = measure_box_with_ring(w, h, bright_buf, box, polarity="bright_bands", bg_band_px=bg_px, max_val=255)
    client.call("image.open", {"path": "images/p12_ij_bright.png"})
    ij_b = _ij_rect(50, 30, 60, 20)
    ij_bu = _ij_rect(50, 22, 60, 8)
    ij_bl = _ij_rect(50, 50, 60, 8)
    ij_bg_b = (float(ij_bu["intDen"]) + float(ij_bl["intDen"])) / (
        float(ij_bu["areaPx"]) + float(ij_bl["areaPx"])
    )
    ij_net_bright = float(ij_b["intDen"]) - float(ij_b["areaPx"]) * ij_bg_b
    diff_bright = abs(m_bright["netIntDen"] - ij_net_bright)
    require(diff_bright < 1e-6, f"bright_bands uniform_box vs ImageJ1 mismatch: {diff_bright}")

    # 2. Tilted 3 deg + strong background gradient + dirty corner + 2x ROI height stability!
    tw, th = 460, 180
    tilt_buf = bytearray(tw * th)
    for y in range(th):
        for x in range(tw):
            bg = max(120, min(250, int(238 - x * 0.14 - (y - 90) * 0.08)))
            tilt_buf[y * tw + x] = bg
    # Dirty corner speck far outside bands.
    for y in range(10, 28):
        for x in range(tw - 40, tw - 10):
            tilt_buf[y * tw + x] = 25
    # 4 equal-intensity bands tilted ~3 deg downward right.
    for i in range(4):
        cx = 72 + i * 96
        cy = int(round(78 + (cx - 72) * _math.tan(_math.radians(3.0))))
        for y in range(cy - 6, cy + 7):
            for x in range(cx - 18, cx + 19):
                dx = abs(x - cx) / 22.0
                dy = abs(y - cy) / 9.0
                tilt_buf[y * tw + x] = max(20, tilt_buf[y * tw + x] - int(round(105 * max(0.0, 1 - dx * 0.6) * max(0.0, 1 - dy * 0.5))))
    roi_short = {"x": 20, "y": 52, "width": 400, "height": 68}
    roi_tall = {"x": 20, "y": 16, "width": 400, "height": 136}
    ub_short = detect_uniform_boxes(tw, th, tilt_buf, roi=roi_short, polarity="dark_bands")
    ub_tall = detect_uniform_boxes(tw, th, tilt_buf, roi=roi_tall, polarity="dark_bands")
    require(ub_short["peakCount"] == 4 and ub_tall["peakCount"] == 4, "tilted gel must detect 4 bands in both ROIs")
    s_vals = [b["netIntDen"] for b in ub_short["bands"]]
    t_vals = [b["netIntDen"] for b in ub_tall["bands"]]
    s_rel = [v / s_vals[0] for v in s_vals]
    t_rel = [v / t_vals[0] for v in t_vals]
    require(max(abs(a - b) for a, b in zip(s_rel, t_rel)) < 0.05,
            f"doubling outer ROI height must keep uniform_box ratios stable: {s_rel} vs {t_rel}")
    require(max(abs(r - 1.0) for r in s_rel) < 0.12, f"equal tilted bands must stay tight: {s_rel}")
    require(1.8 <= ub_short["estimatedTiltDeg"] <= 4.2 and -4.2 <= ub_short["suggestedRotationDeg"] <= -1.8,
            f"tilt estimation failed: {ub_short['estimatedTiltDeg']} / {ub_short['suggestedRotationDeg']}")

    # 3. Native 16-bit PNG dynamic range preserved (NOT crushed by /257!) + 16-bit bilinear rotation!
    p16 = proj_dir / "images/p12_16bit.png"
    px16 = [60000] * (200 * 80)
    for i, val in enumerate((10000, 10128)):
        cx = 60 + i * 80
        for y in range(28, 52):
            for x in range(cx - 14, cx + 15):
                px16[y * 200 + x] = val
    write_native_gray_png(p16, 200, 80, px16, 16)
    dec16 = decode_gray_native(p16, "gray")
    require(dec16["bitDepth"] == 16 and dec16["maxVal"] == 65535, "16-bit PNG must preserve depth=16")
    slot16 = client.call("wb_slot.open", {"slotId": "p12-16bit", "path": "images/p12_16bit.png", "quantMethod": "uniform_box"})
    require(slot16["bitDepth"] == 16 and slot16["maxVal"] == 65535, "wb_slot.open must preserve 16-bit")
    n0, n1 = slot16["profile"]["bands"][0]["netIntDen"], slot16["profile"]["bands"][1]["netIntDen"]
    require(abs(n0 - n1) > 1000.0, f"16-bit fine delta (10000 vs 10128) must NOT be crushed to 0: {n0} vs {n1}")
    peak16 = client.call("wb_slot.open", {"slotId":"peak16","path":"images/p12_16bit.png",
                        "quantMethod":"profile_peak","polarity":"dark_bands","autoCrop":False})["profile"]
    require(peak16["preprocessing"].startswith("16-bit") and peak16["bitDepth"]==16 and peak16["maxVal"]==65535 and
            abs(peak16["raw"][60]-peak16["raw"][140]-128*24/80)<1e-7, "16-bit peak lost low bits")
    rw16, rh16, rpx16 = rotate_native_bilinear(200, 80, dec16["pixelsNative"], 16, -3.5, "FFFFFF")
    require(len(rpx16) == rw16 * rh16 and max(rpx16) > 50000 and min(rpx16) < 15000, "16-bit bilinear rotation preserved")

    # 4. Saturation (> 5%) warning on dark & bright bands.
    sat_buf = bytearray([220] * (120 * 60))
    for y in range(20, 40):
        for x in range(40, 80):
            sat_buf[y * 120 + x] = 0 if (x < 50) else 80  # 25% saturated!
    ms = measure_box_with_ring(120, 60, sat_buf, {"x": 40, "y": 20, "width": 40, "height": 20},
                               polarity="dark_bands", bg_band_px=6, max_val=255)
    require(ms["saturatedPct"] > 0.2 and ms["saturatedWarning"] is True, "dark saturation warning failed")

    # 5. Persistence of MAC-APP-12 wbNotebook fields.
    sv = client.call("wb_notebook.save", {"wbNotebook": {"blots": [{"id": "blot-1", "name": "第 1 块胶", "lanes": [], "strips": [
        {"slotId": "blot-1-internal-1", "role": "internal", "proteinName": "GAPDH",
         "quantMethod": "uniform_box", "boxW": 46, "boxH": 28, "bgBandPx": 10, "bgMethod": "ring_median",
         "customBoxes": [{"cx": 50.5, "cy": 40.2}], "firstLaneMarker": True,
         "visualBrightness": 1.6, "visualContrast": 1.4}
    ]}]}})
    require(sv["ok"], "wb_notebook.save MAC-APP-12 fields failed")
    reopen = client.call("project.open", {"path": str(proj_dir)})
    rs = reopen["wbNotebook"]["blots"][0]["strips"][0]
    require(rs["quantMethod"] == "uniform_box" and rs["boxW"] == 46 and rs["boxH"] == 28 and
            rs["bgBandPx"] == 10 and rs["bgMethod"] == "ring_median" and rs["firstLaneMarker"] is True and
            abs(rs["visualBrightness"] - 1.6) < 1e-6 and abs(rs["visualContrast"] - 1.4) < 1e-6,
            "MAC-APP-12 wbNotebook persistence failed")

    return {
        "nativePeakDelta": round(peak16["raw"][60]-peak16["raw"][140], 6),
        "imagejDarkDiff": diff_dark,
        "imagejBrightDiff": diff_bright,
        "tiltedRelShort": [round(v, 3) for v in s_rel],
        "tiltedRelTall": [round(v, 3) for v in t_rel],
        "estimatedTiltDeg": ub_short["estimatedTiltDeg"],
        "bit16PreservedDelta": round(abs(n0 - n1), 1),
        "saturationPct": round(ms["saturatedPct"], 3),
        "persistenceVerified": True,
    }


def run_mac12a_scenarios(client, tmp_root):
    """MAC-APP-12A (v2.15.1): initialEmpty 0-box default, manual autoDetectBoxes, untouched wb_box_quant."""
    from runtime.image_channels import _png_gray_depth
    proj_dir = Path(client.call("project.create_demo", {"parent": str(tmp_root)})["projectPath"])
    w, h = 360, 100
    buf = bytearray([238] * (w * h))
    for i in range(4):
        cx = 56 + i * 82
        for y in range(38, 62):
            for x in range(cx - 14, cx + 15):
                buf[y * w + x] = 100
    p = proj_dir / "images/p12a_strip.png"
    p.write_bytes(_png_gray_depth(w, h, bytes(buf), 8))
    # 1. initialEmpty=True skips auto-detection cleanly -> 0 boxes, boxW=None, boxH=None.
    e0 = client.call("wb_slot.open", {"slotId": "p12a-empty", "path": "images/p12a_strip.png", "initialEmpty": True})
    require(e0["profile"]["bands"] == [] and e0["profile"]["boxes"] == [] and
            e0["profile"]["boxW"] is None and e0["profile"]["boxH"] is None,
            "initialEmpty=True must return 0 boxes and null boxW/boxH")
    # 2. Manual autoDetectBoxes=True finds 4 bands on explicit request.
    det = client.call("wb_slot.update", {"slotId": "p12a-empty", "autoDetectBoxes": True})
    require(len(det["profile"]["bands"]) == 4 and det["profile"]["boxW"] > 0 and det["profile"]["boxH"] > 0,
            "manual autoDetectBoxes=True must detect 4 bands")
    # 3. Default wb_slot.open without initialEmpty keeps backwards-compatible auto-detection.
    bc = client.call("wb_slot.open", {"slotId": "p12a-compat", "path": "images/p12a_strip.png"})
    require(len(bc["profile"]["bands"]) == 4, "omitting initialEmpty must remain backwards compatible")
    # 4. Clearing to customBoxes=[] stays 0 boxes even after rotation!
    clr = client.call("wb_slot.update", {"slotId": "p12a-empty", "customBoxes": [], "boxW": None, "boxH": None})
    require(clr["profile"]["bands"] == [] and clr["profile"]["boxes"] == [], "clear boxes failed")
    rot0 = client.call("wb_slot.update", {"slotId": "p12a-empty", "rotationDeg": 0.5})
    require(rot0["profile"]["bands"] == [], "rotating a 0-box strip must not auto-spawn boxes")
    # 5. Persistence of empty customBoxes: [] survives save -> reopen.
    sv = client.call("wb_notebook.save", {"wbNotebook": {"blots": [{"id": "blot-1", "name": "第 1 块胶", "lanes": [], "strips": [
        {"slotId": "blot-1-internal-1", "role": "internal", "proteinName": "GAPDH",
         "quantMethod": "uniform_box", "boxW": None, "boxH": None, "customBoxes": []}
    ]}]}})
    require(sv["ok"], "save 0-box strip failed")
    reopen = client.call("project.open", {"path": str(proj_dir)})
    rs = reopen["wbNotebook"]["blots"][0]["strips"][0]
    require(rs["customBoxes"] == [] and rs["boxW"] is None and rs["boxH"] is None, "reopen lost 0-box state")
    return {"initialEmptyVerified": True, "manualAutoDetectVerified": True, "rotateEmptyStaysEmpty": True}


def run_mac12b_scenarios(client, tmp_root):
    """MAC-APP-12B (v2.15.2): rotation speed gates (1344x1096 8-bit/16-bit) & box preservation on rotation."""
    import statistics
    import time
    from runtime.image_channels import _png_gray_depth
    proj_dir = Path(client.call("project.create_demo", {"parent": str(tmp_root)})["projectPath"])
    w, h = 1344, 1096
    row8 = bytes([236] * w)
    buf8 = bytearray(row8 * h)
    for i in range(4):
        cx = 260 + i * 270
        for y in range(520, 576):
            off = y * w + cx - 45
            buf8[off:off + 90] = bytes([95] * 90)
    (proj_dir / "images/p12b_8bit.png").write_bytes(_png_gray_depth(w, h, bytes(buf8), 8))

    buf16 = bytearray(w * h * 2)
    hi_bg = (60000).to_bytes(2, "big")
    buf16[:] = hi_bg * (w * h)
    hi_band = (18000).to_bytes(2, "big")
    for i in range(4):
        cx = 260 + i * 270
        for y in range(520, 576):
            off = (y * w + cx - 45) * 2
            buf16[off:off + 180] = hi_band * 90
    (proj_dir / "images/p12b_16bit.png").write_bytes(_png_gray_depth(w, h, bytes(buf16), 16))

    # 1. Warm 8-bit rotation speed gate: 5 runs median MUST be < 150 ms.
    client.call("wb_slot.open", {"slotId": "p12b-8", "path": "images/p12b_8bit.png", "initialEmpty": True})
    times8 = []
    for k in range(5):
        ang = 2.5 if k % 2 == 0 else -2.0
        t0 = time.perf_counter()
        out = client.call("wb_slot.update", {"slotId": "p12b-8", "rotationDeg": ang})
        times8.append((time.perf_counter() - t0) * 1000.0)
        require(out["profile"]["bands"] == [], "8-bit 0-box rotation spawned boxes")
    med8 = round(statistics.median(times8), 2)
    require(med8 < 150.0, f"8-bit 1344x1096 rotation median {med8} ms exceeded 150 ms gate: {times8}")

    # 2. Warm 16-bit rotation speed gate: 5 runs median MUST be < 250 ms.
    client.call("wb_slot.open", {"slotId": "p12b-16", "path": "images/p12b_16bit.png", "initialEmpty": True})
    times16 = []
    for k in range(5):
        ang = 2.5 if k % 2 == 0 else -2.0
        t0 = time.perf_counter()
        out = client.call("wb_slot.update", {"slotId": "p12b-16", "rotationDeg": ang})
        times16.append((time.perf_counter() - t0) * 1000.0)
        require(out["bitDepth"] == 16 and out["profile"]["bands"] == [], "16-bit depth/0-box lost on rotation")
    med16 = round(statistics.median(times16), 2)
    require(med16 < 250.0, f"16-bit 1344x1096 rotation median {med16} ms exceeded 250 ms gate: {times16}")

    # 3. Rotating a strip with manual boxes preserves exact box count and uniform size (NO auto-detect!).
    client.call("wb_slot.update", {"slotId": "p12b-8", "rotationDeg": 0.0,
                                   "boxW": 92, "boxH": 58,
                                   "customBoxes": [{"cx": 260, "cy": 548}, {"cx": 530, "cy": 548}]})
    rot_kept = client.call("wb_slot.update", {"slotId": "p12b-8", "rotationDeg": 3.0})
    require(len(rot_kept["profile"]["bands"]) == 2 and
            rot_kept["profile"]["boxW"] == 92 and rot_kept["profile"]["boxH"] == 58,
            "rotation must preserve 2 manual boxes and boxW/boxH without auto-detecting 4/8 bands")
    return {"rot8bitMedianMs": med8, "rot8bitRunsMs": [round(x, 2) for x in times8],
            "rot16bitMedianMs": med16, "rot16bitRunsMs": [round(x, 2) for x in times16],
            "boxesPreservedOnRotation": True}


def release_checks(client, root):
    import threading
    from runtime.export_assets import save_export_asset
    p = client.call("project.create_demo", {"parent": str(root)})
    folder = Path(p["projectPath"])
    white = base64.b64encode(synthetic_png(3, 2, b"\xff"*6)).decode()
    ink = base64.b64encode(synthetic_png(3, 2, b"\x22"*6)).decode()
    for fmt, payload, pid in (("png", white, p["projectId"]), ("png", "", p["projectId"]),
                              ("pdf", base64.b64encode(b"%PDF-1.4\n%%EOF").decode(), p["projectId"]),
                              ("png", ink, "other"), ("png", ink, None)):
        res = client.raw("export.save_asset", {"format": fmt, "projectId": pid, "dataBase64": payload})
        expected_reason = "project_changed" if pid != p["projectId"] else ("pdf_export_failed" if fmt == "pdf" else "export_failed")
        require(not res["ok"] and res["error"]["reason"] == expected_reason,
                "invalid export accepted or wrong reason")
    outputs = []
    def export_one():
        try:
            outputs.append(save_export_asset(root/"race", "png", "same", data_base64=ink))
        except Exception:
            outputs.append({"fileName": None})
    threads = [threading.Thread(target=export_one) for _ in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    require(all(r["fileName"] for r in outputs), "concurrent PNG export failed")
    require(len({r["fileName"] for r in outputs}) == 12, "collision during simultaneous export")
    path = "images/regression.png"
    (folder/path).write_bytes(synthetic_lane_png()[0])
    slot = client.call("wb_slot.open", {"slotId":"release", "path":path, "quantMethod":"profile_peak", "autoCrop":False})
    strip = {"slotId":"release", "proteinName":"release", "bands":[{"number":2}, {"number":3,"included":False}, {"number":4}]}
    def sync(*items):
        return client.call("wb_slot.sync_blot", {"blotId":"R", "strips":list(items)})
    manual = [0, 30, 60, 90]
    def peak_edit(**opts):
        return client.call("wb_slot.update", dict(slotId="release", **opts))["profile"]
    # Four equal bands inside an off-centre membrane force a translated auto crop.
    buf = bytearray(800 * 600)
    for y in range(80, 300):
        buf[y*800+120:y*800+650] = bytes([236])*530
        if 170 <= y < 210:
            for x in (193, 321, 449, 577):
                buf[y*800+x-30:y*800+x+30] = bytes([50])*60
    (folder/"images/align.png").write_bytes(synthetic_png(800, 600, buf))
    client.call("wb_slot.open", dict(slotId="align", path="images/align.png", autoCrop=True,
                                     padColor="000000", quantMethod="profile_peak"))
    ref = client.call("wb_slot.update", dict(slotId="align", equalSplitCount=4))
    for angle in (-3, -6, 0):
        moved = client.call("wb_slot.update", dict(slotId="align", rotationDeg=angle))
        roi, prof = moved["cropRoi"], moved["profile"]
        require(moved["autoCropped"] and (not angle or roi["x"] != ref["cropRoi"]["x"]), "expected translated crop")
        cuts = prof["boundaries"]
        require(prof["manualSplits"] and len(cuts)==5 and cuts==sorted(set(cuts)) and
                all(abs(c-roi["x"]-i*(roi["width"]-1)/4)<=2 for i,c in enumerate(cuts)), "rotation lost cuts")
        require(len(prof["bands"])==len(ref["profile"]["bands"])==4 and
                all(.90 < a["netArea"]/b["netArea"] < 1.10 for a,b in zip(prof["bands"],ref["profile"]["bands"])),
                "equal bands drifted on rotation")
    original = peak_edit(boundaries=manual, keepEmptySegments=True)
    for opts in (dict(baseline="none"), dict(sensitivity=.45), dict(polarity="bright_bands"),
                 dict(polarity="dark_bands"), dict(rotationDeg=.5), dict(rotationDeg=0)):
        revised = peak_edit(**opts)
        require(revised["manualSplits"] and len(revised["boundaries"]) == len(original["boundaries"]) and
                all(abs(a - round(b * revised["boundaries"][-1] / original["boundaries"][-1])) <=
                    (1 if "rotationDeg" in opts else 0) for a,b in zip(revised["boundaries"], original["boundaries"])),
                "manual boundaries lost after parameter change")
    require(not peak_edit(autoSplits=True)["manualSplits"], "autoSplits did not restore automatic detection")
    first = sync(strip)
    require(first["savedCount"] == 2, "marker or excluded lane retained")
    replacement = sync(dict(strip, bands=[{"number":3}]))
    require(replacement["grid"]["undo"] == first["grid"]["undo"] + 1 and
            client.call("history.undo", {"role":"wb"})["grid"]["rows"] == first["grid"]["rows"],
            "replacing multiple measurement rows was not atomic")
    state = folder/".labarchive_workstation/state.json"
    before = state.read_bytes()
    failed = client.raw("wb_slot.sync_blot", {"blotId":"R", "strips":[dict(strip,bands=[]), {"slotId":"invalid"}]})
    require(not failed["ok"] and state.read_bytes()==before and sync()["grid"]["rows"] == first["grid"]["rows"],
            "failed batch leaked partial rows")
    sent = client.call("wb_slot.send_to_prism", {"blotIds":["R"],"excludedPairKeys":["R::2","R::4"],
                       "targets":[{"targetProtein":"release"}]})
    require(not sent["created"], "excluded lanes imported without internal reference")
    cleared = sync(dict(strip,bands=[]))
    require(cleared["savedCount"]==0 and not any(r["cells"].get("AR",{}).get("value")=="release"
            for r in cleared["grid"]["rows"]), "empty list retained prior rows")
    roi = {"x": 100,"y":20,"width":200,"height":60}
    client.call("wb_slot.update", {"slotId":"release","cropRoi":roi,"quantMethod":"uniform_box","customBoxes":[]})
    rotated = client.call("wb_slot.update", {"slotId":"release","rotationDeg":90})
    require(rotated["cropRoi"] == {"x":69,"y":100,"width":60,"height":200}, "manual crop did not rotate")
    refreshed = client.call("wb_slot.update", {"slotId":"release","previewVersion":slot["previewVersion"]})
    require(not refreshed["previewUnchanged"] and refreshed["previewDataURL"]==rotated["previewDataURL"], "stale preview reused")
    client.call("project.open", {"path":str(folder)})
    reopened = client.call("grid.view", {"role":"wb"})
    require(not any(row["cells"].get("AR",{}).get("value")=="release" for row in reopened["rows"]),
            "reopen restored cleared rows")
    return dict(reopened=True, invalidExportsRejected=5, concurrentFiles=12, whitelist=True, rollback=True,
                excludedWithoutReference=True, emptyCleared=True, rotatedRoi=rotated["cropRoi"], stalePreviewRefreshed=True)


def run_mac12c_scenarios(client, tmp_root):
    """MAC-APP-12C (v2.15.3): full latency gate table on 1344x1096 + previewUnchanged + 0.0 formula diff."""
    import statistics
    import time
    from runtime.image_channels import _png_gray_depth
    from runtime.wb_box_quant import detect_uniform_boxes
    proj_dir = Path(client.call("project.create_demo", {"parent": str(tmp_root)})["projectPath"])
    w, h = 1344, 1096
    buf8 = bytearray(bytes([236] * w) * h)
    for i in range(4):
        cx = 260 + i * 270
        for y in range(520, 576):
            off = y * w + cx - 45
            buf8[off:off + 90] = bytes([95] * 90)
    (proj_dir / "images/p12c_8.png").write_bytes(_png_gray_depth(w, h, bytes(buf8), 8))

    def bench_median(fn, runs=5):
        vals = []
        last = None
        for _ in range(runs):
            t0 = time.perf_counter()
            last = fn()
            vals.append((time.perf_counter() - t0) * 1000.0)
        return round(statistics.median(vals), 2), [round(x, 2) for x in vals], last

    # 1. Open strip initialEmpty=True < 250 ms.
    open_med, open_runs, opened = bench_median(
        lambda: client.call("wb_slot.open", {"slotId": "p12c", "path": "images/p12c_8.png",
                                             "autoCrop": False, "polarity": "dark_bands", "initialEmpty": True})
    )
    require(open_med < 250.0, f"wb_slot.open median {open_med} ms exceeded 250 ms gate: {open_runs}")

    four = [{"cx": 260 + i * 270, "cy": 548} for i in range(4)]
    three = four[:3]
    moved = [{"cx": 268, "cy": 550}] + four[1:]

    # 2. Delete 1 box < 30 ms + previewUnchanged=True & zero previewDataURL blob!
    del_med, del_runs, del_out = bench_median(
        lambda: client.call("wb_slot.update", {"slotId": "p12c", "quantMethod": "uniform_box", "boxW": 92, "boxH": 58, "customBoxes": three})
    )
    require(del_out.get("previewUnchanged") is True and "previewDataURL" not in del_out,
            "delete box must return previewUnchanged=True without previewDataURL")
    require(del_med < 30.0, f"delete 1 box median {del_med} ms exceeded 30 ms gate: {del_runs}")

    # 3. Add/stamp 1 box < 30 ms + exact 0.0 diff vs wb_box_quant.detect_uniform_boxes!
    add_med, add_runs, add_out = bench_median(
        lambda: client.call("wb_slot.update", {"slotId": "p12c", "quantMethod": "uniform_box", "boxW": 92, "boxH": 58, "customBoxes": four})
    )
    require(add_out.get("previewUnchanged") is True and "previewDataURL" not in add_out,
            "add box must return previewUnchanged=True without previewDataURL")
    require(add_med < 30.0, f"add 1 box median {add_med} ms exceeded 30 ms gate: {add_runs}")
    ref = detect_uniform_boxes(w, h, bytes(buf8), bytes(buf8), polarity="dark_bands", box_w=92, box_h=58, custom_boxes=four)
    diffs = [abs(a["netIntDen"] - b["netIntDen"]) for a, b in zip(add_out["profile"]["bands"], ref["bands"])]
    require(len(diffs) == 4 and max(diffs) == 0.0, f"fast custom box path diverged from wb_box_quant: {diffs}")

    # 4. Move/resize box < 30 ms + previewUnchanged=True!
    mv_med, mv_runs, mv_out = bench_median(
        lambda: client.call("wb_slot.update", {"slotId": "p12c", "quantMethod": "uniform_box", "boxW": 96, "boxH": 60, "customBoxes": moved})
    )
    require(mv_out.get("previewUnchanged") is True and "previewDataURL" not in mv_out,
            "move/resize must return previewUnchanged=True without previewDataURL")
    require(mv_med < 30.0, f"move/resize median {mv_med} ms exceeded 30 ms gate: {mv_runs}")

    move, _, _ = bench_median(lambda: client.call("wb_slot.update", {"slotId":"p12c","customBoxes":four}))
    resize, _, _ = bench_median(lambda: client.call("wb_slot.update", {"slotId":"p12c","boxW":90,"boxH":56,"customBoxes":four}))
    require(max(move,resize)<30, "single move or resize above 30 ms")
    # 5. Clear all boxes < 30 ms + previewUnchanged=True!
    clr_med, clr_runs, clr_out = bench_median(
        lambda: client.call("wb_slot.update", {"slotId": "p12c", "quantMethod": "uniform_box", "customBoxes": [], "boxW": None, "boxH": None})
    )
    require(clr_out.get("previewUnchanged") is True and "previewDataURL" not in clr_out and clr_out["profile"]["bands"] == [],
            "clear all boxes must return previewUnchanged=True and 0 bands")
    require(clr_med < 30.0, f"clear all boxes median {clr_med} ms exceeded 30 ms gate: {clr_runs}")

    return {
        "openEmptyMedianMs": open_med, "deleteBoxMedianMs": del_med,
        "addBoxMedianMs": add_med, "moveResizeMedianMs": mv_med, "moveMs":move, "resizeMs":resize,
        "clearAllMedianMs": clr_med, "fastVsOrigMaxDiff": max(diffs),
        "runs": {"open": open_runs, "delete": del_runs, "add": add_runs, "moveResize": mv_runs, "clear": clr_runs},
    }


def run_v021_thumbnail_scenarios(client, tmp_root):
    """V0.2.1-PEAK-UX-THUMB: image.thumbnail security, format & latency gates (<15ms warm / <2ms cached)."""
    import statistics
    from runtime.image_channels import _png_gray_depth
    swift_src = (ROOT / "hosts/mac/HostApp.swift").read_text(encoding="utf-8")
    require('"image.thumbnail"' in swift_src, "HostApp.swift missing image.thumbnail allowlist")
    proj_dir = Path(client.call("project.create_demo", {"parent": str(tmp_root)})["projectPath"])
    w, h = 1344, 1096
    buf8 = bytearray(bytes([236] * w) * h)
    for i in range(4):
        cx = 260 + i * 270
        for y in range(520, 576):
            off = y * w + cx - 45
            buf8[off:off + 90] = bytes([80 + i * 10] * 90)
    (proj_dir / "images/thumb_test.png").write_bytes(_png_gray_depth(w, h, bytes(buf8), 8))
    (proj_dir / "notes.txt").write_text("not an image", encoding="utf-8")
    outside = tmp_root / "outside_secret.png"
    outside.write_bytes(_png_gray_depth(32, 32, bytes([128] * 1024), 8))
    sym = proj_dir / "images/link_outside.png"
    sym.symlink_to(outside)

    # Path safety rejections
    for bad in ("../outside_secret.png", "/etc/hosts", "images\\thumb_test.png", "images/link_outside.png",
                "images/missing_file.png", "notes.txt", ""):
        resp = client.raw("image.thumbnail", {"path": bad})
        require(not resp["ok"], f"image.thumbnail must reject unsafe/invalid path: {bad!r}")

    # Correctness & PNG magic
    out = client.call("image.thumbnail", {"path": "images/thumb_test.png", "maxW": 240, "maxH": 160})
    require(out["dataURL"].startswith("data:image/png;base64,"), "thumbnail must be PNG dataURL")
    raw_png = base64.b64decode(out["dataURL"].split(",", 1)[1])
    require(raw_png[:8] == b"\x89PNG\r\n\x1a\n", "thumbnail PNG magic mismatch")
    require(out["width"] <= 240 and out["height"] <= 160 and out["origWidth"] == w and out["origHeight"] == h,
            f"unexpected thumbnail dimensions: {out}")

    # Warm uncached latency (<15ms) using distinct maxW keys so each sample bypasses LRU cache.
    client.call("image.thumbnail", {"path": "images/thumb_test.png", "maxW": 241, "maxH": 160})  # warmup
    warm_samples = []
    for k in range(5):
        t0 = time.perf_counter()
        client.call("image.thumbnail", {"path": "images/thumb_test.png", "maxW": 230 + k, "maxH": 160})
        warm_samples.append((time.perf_counter() - t0) * 1000.0)
    warm_med = round(statistics.median(warm_samples), 3)
    require(warm_med < 15.0, f"image.thumbnail warm uncached median {warm_med} ms >= 15 ms gate: {warm_samples}")

    # Cache-hit latency (<2ms)
    hit_samples = []
    for _ in range(5):
        t0 = time.perf_counter()
        client.call("image.thumbnail", {"path": "images/thumb_test.png", "maxW": 240, "maxH": 160})
        hit_samples.append((time.perf_counter() - t0) * 1000.0)
    hit_med = round(statistics.median(hit_samples), 3)
    require(hit_med < 2.0, f"image.thumbnail cache-hit median {hit_med} ms >= 2 ms gate: {hit_samples}")

    # Clean symlink so nothing external lingers
    sym.unlink()
    return {"warmUncachedMedianMs": warm_med, "cacheHitMedianMs": hit_med,
            "thumbW": out["width"], "thumbH": out["height"], "pathSafety": "PASS"}


def run_v051_ux_clarity_scenarios(client, tmp_root):
    """Verify V0.5.1 backend guarantees: in-place WB->Prism send, Chinese analysis name, blank DOCX, sentState."""
    proj = Path(client.call("project.create_demo", {"parent": str(tmp_root)})["projectPath"])
    # 1. Verify blank DOCX creation does not overwrite existing drafts
    b1 = client.call("document.create_blank", {"title": "草稿一"})
    b2 = client.call("document.create_blank", {"title": "草稿二"})
    require(b1["path"] != b2["path"] and (proj / b1["path"]).is_file() and (proj / b2["path"]).is_file(),
            "document.create_blank must create distinct non-overwriting .docx files")
    require(len(b2["document"]["blocks"]) >= 1, "created blank .docx must be readable with blocks")
    # 2. Verify prism.analysis.run defaults to readable Chinese name + updatedAt
    tbl = client.call("prism.table.create", {"kind": "column", "name": "UXTestTbl"})["table"]
    c1, c2 = tbl["columns"][0][0], tbl["columns"][1][0]
    client.call("prism.table.edit", {"tableId": tbl["tableId"], "edits": [
        {"row": 1, "columnId": c1, "value": 1.0}, {"row": 2, "columnId": c1, "value": 1.1},
        {"row": 1, "columnId": c2, "value": 2.4}, {"row": 2, "columnId": c2, "value": 2.6},
    ]})
    a_res = client.call("prism.analysis.run", {"tableId": tbl["tableId"], "test": "ttest_welch"})["analysis"]
    require("Welch" in a_res["name"] and "UXTestTbl" in a_res["name"],
            f"default analysis name must be human-readable Chinese with table name, got: {a_res['name']}")
    require(bool(a_res.get("updatedAt")), "analysis must record updatedAt timestamp")
    # 3. Verify wb_slot.send_to_prism reuses table/analysis/graph on repeat send & clones only when saveAsNew=True
    (proj / "images/ux_t.png").write_bytes(synthetic_lane_png(amplitude_start=20, amplitude_step=12)[0])
    (proj / "images/ux_i.png").write_bytes(synthetic_lane_png(amplitude_start=40, amplitude_step=5)[0])
    si = client.call("wb_slot.open", {"slotId": "ux-i", "path": "images/ux_i.png", "quantMethod": "profile_peak"})
    st = client.call("wb_slot.open", {"slotId": "ux-t", "path": "images/ux_t.png", "quantMethod": "profile_peak"})
    def _mk_strip(slot, role, pname):
        bands = [{"number": b["number"], "laneIndex": b["number"], "included": True,
                  "group": "Ctrl" if b["number"] <= 4 else "Treat", "label": f"{pname}-L{b['number']}"}
                 for b in slot["profile"]["bands"]]
        return {"slotId": slot["slotId"], "role": role, "proteinName": pname, "bands": bands}
    sync_blots = [{"blotId": "B1", "strips": [_mk_strip(si, "internal", "GAPDH"), _mk_strip(st, "target", "PARP")]}]
    targets = [{"targetProtein": "PARP", "internalProtein": "GAPDH"}]
    s1 = client.call("wb_slot.send_to_prism", {"syncBlots": sync_blots, "blotIds": ["B1"], "normalizationMode": "fold_change_per_blot", "controlGroup": "Ctrl", "targets": targets})
    ws1 = s1["workspace"]
    t_cnt1, a_cnt1, g_cnt1 = len(ws1["tables"]), len(ws1["analyses"]), len(ws1["graphs"])
    # Repeat with edited value (change lane inclusion/group) and saveAsNew=False -> zero duplicates!
    sync_blots[0]["strips"][1]["bands"][-1]["included"] = False
    s2 = client.call("wb_slot.send_to_prism", {"syncBlots": sync_blots, "blotIds": ["B1"], "normalizationMode": "fold_change_per_blot", "controlGroup": "Ctrl", "targets": targets, "saveAsNew": False})
    ws2 = s2["workspace"]
    require(len(ws2["tables"]) == t_cnt1 and len(ws2["analyses"]) == a_cnt1 and len(ws2["graphs"]) == g_cnt1,
            f"repeat in-place WB send must not duplicate objects: {(t_cnt1, a_cnt1, g_cnt1)} -> {(len(ws2['tables']), len(ws2['analyses']), len(ws2['graphs']))}")
    require(s2["firstTableId"] == s1["firstTableId"] and s2["firstAnalysisId"] == s1["firstAnalysisId"] and s2["firstGraphId"] == s1["firstGraphId"],
            "repeat in-place WB send must reuse tableId/analysisId/graphId")
    require(s2.get("reusedCount") == 1, "repeat in-place WB send must report reusedCount=1")
    # Explicit saveAsNew=True -> creates a fresh table & graph
    s3 = client.call("wb_slot.send_to_prism", {"syncBlots": sync_blots, "blotIds": ["B1"], "normalizationMode": "fold_change_per_blot", "controlGroup": "Ctrl", "targets": targets, "saveAsNew": True})
    ws3 = s3["workspace"]
    require(len(ws3["tables"]) == t_cnt1 + 1 and len(ws3["graphs"]) == g_cnt1 + 1,
            "saveAsNew=True must create a distinct new table and graph")
    # 4. Verify wb_notebook.save preserves sentState
    client.call("wb_notebook.save", {"wbNotebook": {
        "version": 1, "activeBlotId": "blot-1", "activeBrushGroup": "Ctrl", "normMode": "fold_change_per_blot",
        "controlGroup": "Ctrl", "mergeBlotIds": ["blot-1"], "activeTargetKey": "",
        "sentState": {"digest": "abc123", "firstTableId": s1["firstTableId"], "firstGraphId": s1["firstGraphId"],
                      "firstAnalysisId": s1["firstAnalysisId"], "tableIds": [s1["firstTableId"]],
                      "analysisIds": [s1["firstAnalysisId"]], "graphIds": [s1["firstGraphId"]],
                      "targetsMap": {"PARP::GAPDH": {"tableId": s1["firstTableId"], "analysisId": s1["firstAnalysisId"], "graphId": s1["firstGraphId"]}},
                      "sentAt": "2026-12-23T05:00:00Z"},
        "blots": [],
    }})
    nb_res = client.call("project.summary")
    require(nb_res.get("wbNotebook", {}).get("sentState", {}).get("digest") == "abc123",
            "wb_notebook.save must preserve sentState")
    return {"inPlaceReused": True, "saveAsNewCloned": True, "chineseDefaultName": a_res["name"],
            "blankDocxPaths": [b1["path"], b2["path"]], "sentStatePersisted": True}


def check_selection_and_inputs(web):
    """Audit all shipped sheets in link order, including the immutable Prism sheet."""
    html = (web / "app.html").read_text()
    order = re.findall(r'<link rel="stylesheet" href="([^"]+)"', html)
    require(order == ["unified-theme.css", "app.css", "prism-workbench.css", "prism-ux-v2.9.css", "prism-studio-v4.css"], "unexpected stylesheet cascade")
    none = {"html", "body", "body *", ".shell", ".stage", "table", "tr", "th", "td", "canvas", "svg",
            "button", 'input[type="checkbox"]', ".prism-workbench .prism-result-table td"}
    editable = {"input:not([type])", 'input[type="text"]', 'input[type="number"]', 'input[type="search"]',
                "textarea", '[contenteditable="true"]', '[contenteditable="true"] *'}
    copy = {".doc-paper", ".doc-paper *", ".copy-text", ".copy-text *", ".prism-selectable",
            ".prism-headline-stat", ".prism-headline-text", ".prism-code-out"}
    lock = {"body.drag-lock", "body.drag-lock *"}
    allowed = editable | copy | {".prism-cell-input", ".prism-paste-area",
                                 ".prism-workbench .pux-inline-rename",
                                 ".prism-workbench .prism-cell-input",
                                 ".prism-workbench .pux-outlier-val",
                                 ".prism-workbench .prism-canvas-inline-edit",
                                 ".prism-workbench .prism-palette-edit-name"}
    rules = {}
    for sheet in order:
        css = re.sub(r"/\*.*?\*/", "", (web / sheet).read_text(), flags=re.S)
        for names, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            declarations = re.findall(r"(?<![\w-])(-webkit-user-select|user-select)\s*:\s*([^;}]+)",body)
            for prop, value in declarations:
                for selector in names.split(","):
                    selector = selector.strip()
                    value = " ".join(value.split())
                    # Prism's unqualified cell rule loses (0,1,1) to (0,2,1).
                    weaker = (sheet == "prism-workbench.css" and selector == ".prism-result-table td"
                              and value == "text")
                    require(value in ("none","none !important") or (value=="text" and (selector in allowed or weaker)),
                            "unexpected selection permission: "+sheet+" "+selector)
                    rules[selector,prop] = value
    for selectors, expected in ((none,"none"), (editable|copy,"text"), (lock,"none !important")):
        for selector in selectors:
            for prop in ("-webkit-user-select","user-select"):
                require(rules.get((selector,prop)) == expected, "selection policy mismatch: "+selector+" "+prop)
    sources = {name:(web/name).read_text() for name in ("app.html","app.js","prism.js","cck8.js")}
    require('class="prism-selectable"' in sources["prism.js"] and
            'class="metric-value copy-text"' in sources["app.js"], "copyable content missing")
    counts = {}
    for name,source in sources.items():
        require(not re.search(r"<\s*datalist\b|\slist\s*=|group-choices",source,re.I),
                name+" contains a suggestion list")
        tags = re.findall(r"<(?:input|textarea)\b[^>]*>", source, re.I)
        require(tags and not re.search(r"""createElement\(\s*["'](?:input|textarea)["']""",source), "audit dynamic field factories")
        for tag in tags:
            require(all(tag.count(attr)==1 for attr in ('autocomplete="off"','autocorrect="off"',
                    'autocapitalize="off"','spellcheck="false"')), name+" missing suggestion guards")
        counts[name]=len(tags)
    return {"loadedSheets":order,"defaultNone":sorted(none),"editable":sorted(editable),
            "explicitCopy":sorted(copy),"dragLock":sorted(lock),"inputTemplateCounts":counts,
            "datalistCount":0,"resultCellOverride":"0,2,1 none wins over 0,1,1 text"}


def check_frontend_and_arch():
    html_path = ROOT / "hosts/mac/web/app.html"
    js_path = ROOT / "hosts/mac/web/app.js"
    css_path = ROOT / "hosts/mac/web/app.css"
    unified_path = ROOT / "hosts/mac/web/unified-theme.css"
    tokens_path = ROOT / "hosts/mac/web/design-tokens.json"
    spec_root = ROOT / "docs/workstation/ui/v2.6-unified"
    html = html_path.read_text(encoding="utf-8")
    css = css_path.read_text(encoding="utf-8")
    unified = unified_path.read_text(encoding="utf-8")
    js = js_path.read_text(encoding="utf-8")
    policy = check_selection_and_inputs(APP / "Contents/Resources/Web")
    require(".rotation-stepper span { pointer-events: none" in css, "degree must ignore hit tests")
    tokens = json.loads(tokens_path.read_text(encoding="utf-8"))
    require('data-theme="light"' in html and '<link rel="stylesheet" href="unified-theme.css">' in html and
            'name="labarchive-design-tokens" content="design-tokens.json"' in html,
            "V2.6 theme or design-token resources are not connected from app.html")
    uncommented_css = re.sub(r"/\*.*?\*/", "", unified, flags=re.S).lstrip()
    require(re.match(r"\[hidden\]\s*\{\s*display\s*:\s*none\s*!important\s*;?\s*\}", uncommented_css),
            "V2.6 unified stylesheet must begin with its [hidden] rule")
    require("data-scene" not in uncommented_css and "data-scene" not in css,
            "a scene-based color selector remains in the V2.6 stylesheets")
    require("labarchive.theme" in js and "localStorage" in js and "document.documentElement.dataset.theme" in js,
            "global theme preference is not persisted/applied")
    require("theme-toggle" in html and 'data-theme-value="light"' in html and 'data-theme-value="dark"' in html,
            "global light/dark theme controls are missing")
    require(".work-grid.is-solo" in unified,
            "paper single-column CSS rule missing in read-only unified-theme.css")
    require("--canvas-bg" in unified and ".img-canvas-mat" in unified,
            "neutral ImageJ canvas exception is missing")
    require("background: transparent" in css,
            "inner image-frame must use the single V2.6 canvas backing surface")
    require('draggable="false"' in js and "event.preventDefault()" in js and
            "rect.width > 0" in js and "rect.height > 0" in js and
            "displayRectToSource" in js and all(action in js for action in ("zoom-in", "zoom-out", "zoom-fit")),
            "image drag prevention, zero-size guards, inverse zoom coordinates, or zoom controls are missing")
    require(not any(name in js + css for name in ("rotation-slider", "rotation-tools", "rotationTimer",
                                                    "profile-band-list", "profile-assign-halves")),
            "obsolete rotation or band controls remain")
    required_profile_ui = ("profile-svg", "profile-raw-curve", "profile-band-fill", "profile-split", "profile-group",
                           "data-wb-measure-mode", "rotation-stepper", "rotation-number",
                           "alignment-grid", "profile-write", "profile-undo", "image-layout")
    require(all(marker in js for marker in required_profile_ui) and
            ".image-layout" in css and "flex-direction: column" in css and
            "image.profile_recompute" in js and "image.measure_batch" in js,
            "V2.7 wide stacked WB profile, interactions, or precise rotation controls are missing")
    require("project.import_images" in (ROOT / "runtime/mac_bridge.py").read_text(encoding="utf-8") and
            "host.importImages" in (ROOT / "hosts/mac/HostApp.swift").read_text(encoding="utf-8"),
            "native-panel image import contract is missing")
    require(set(tokens.get("themes", {})) == {"light", "dark"} and tokens.get("meta", {}).get("version") == "2.6.0",
            "design tokens are not the V2.6 light/dark token contract")
    require(sha(unified_path) == sha(spec_root / "unified-theme.css") and
            sha(tokens_path) == sha(spec_root / "design-tokens.json"),
            "hosts/mac/web V2.6 resources differ from the read-only design inputs")
    require("compositionstart" in js and "compositionend" in js,
            "IME composition protection hooks are missing")
    require("host.importImages" in js and "导入图片" in js,
            "step 1 native image import entry point is missing")
    require('data-scene-go="wb"' in html and 'data-scene-go="data"' in html and
            'data-scene-go="paper"' not in html and 'data-scene-go="archive"' not in html and
            'cloud-drawer-bg' in html and 'cloud-panel' in html,
            "pure two-core studio topbar and cloud drawer must be wired")
    require("btn-qa" in html and "qa-pop" in html and "btn-qa-close" in html,
            "collapsible right-side QA rehearsal panel is missing")
    copied_v26 = {"unified-theme.css": sha(unified_path), "design-tokens.json": sha(tokens_path)}

    node = shutil.which("node")
    require(bool(node), "node executable is required for JS syntax verification")
    subprocess.run([node, "--check", str(js_path)], check=True,
                   cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    subprocess.run([node, "--check", str(ROOT / "tests/mac_app/node_ui_harness.js")], check=True,
                   cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    inline = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html,
                        flags=re.IGNORECASE | re.DOTALL)
    with tempfile.TemporaryDirectory(prefix="mac-app-node-check-") as tmp:
        for i, source in enumerate(inline):
            script = Path(tmp) / ("inline-%02d.js" % i)
            script.write_text(source, encoding="utf-8")
            subprocess.run([node, "--check", str(script)], check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    ui_replay = subprocess.run(
        [node, str(ROOT / "tests/mac_app/node_ui_harness.js"),
         str(LEGACY_EVIDENCE / "02-before-app.js"), str(APP / "Contents/Resources/Web/app.js")],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    require(ui_replay.returncode == 0, "Node bridge simulation failed: " + ui_replay.stderr)
    ui_replay_result = json.loads(ui_replay.stdout)
    require(len(ui_replay_result["events271"]["checks"]) >= 58, "missing event coverage")
    require(len(ui_replay_result["events281"]["checks"]) >= 54 and
            ui_replay_result["events281"]["simulatedCheckboxActivation"], "missing drag or selection replay")
    require(len(ui_replay_result["mac07"]["checks"]) >= 16 and ui_replay_result["mac07"]["presetsIsolated"],
            "missing MAC-APP-07 UI coverage or preset isolation")
    require(len(ui_replay_result["mac08"]["checks"]) >= 10, "missing MAC-APP-08 UI coverage")
    require(len(ui_replay_result["mac09"]["checks"]) >= 14, "missing MAC-APP-09 notebook UI coverage")
    require(len(ui_replay_result["mac09a"]["checks"]) >= 16, "missing MAC-APP-09A UI coverage")
    require(len(ui_replay_result["mac10"]["checks"]) >= 14, "missing MAC-APP-10 UI coverage")
    require(len(ui_replay_result["mac11"]["checks"]) >= 16, "missing MAC-APP-11 UI coverage")
    require(len(ui_replay_result["mac11a"]["checks"]) >= 16, "missing MAC-APP-11A UI coverage")
    require(len(ui_replay_result["mac11b"]["checks"]) >= 45, "missing MAC-APP-11B UI coverage")
    require(len(ui_replay_result["mac12"]["checks"]) >= 25, "missing MAC-APP-12 UI coverage")
    require(len(ui_replay_result["mac12a"]["checks"]) >= 20, "missing MAC-APP-12A UI coverage")
    require(len(ui_replay_result["mac12b"]["checks"]) >= 14, "missing MAC-APP-12B UI coverage")
    require(ui_replay_result.get("pass") is True and ui_replay_result.get("baselineConfirmed") is True
            and ui_replay_result.get("fixedConfirmed") is True,
            "Node did not reproduce the step 1->2 data path and replay the V2.7 profile/rotation UI")

    edge_script = ROOT / "tests/mac_app/edge_headless_verify.js"
    edge_run = subprocess.run([node, str(edge_script), str(APP)],
                              cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=120)
    require(edge_run.returncode == 0, "Headless Edge verification failed: " + edge_run.stderr)
    edge_result = json.loads(edge_run.stdout)
    require(edge_result.get("pass") is True and len(edge_result.get("checks", [])) >= 51 and
            all(edge_result.get("alignment", {}).get(key) is True for key in ("saved", "errorShown")),
            "Headless Edge verification incomplete")
    upd_edge_run = subprocess.run([node, str(ROOT / "tests/mac_app/edge_v063_updater_verify.js"), str(APP)],
                                  cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
    require(upd_edge_run.returncode == 0, "Updater Edge verification failed: " + upd_edge_run.stderr)
    upd_edge_result = json.loads(upd_edge_run.stdout)
    require(upd_edge_result.get("pass") is True and len(upd_edge_result.get("checks", [])) >= 10,
            "Updater Edge verification incomplete")
    edge_result["updaterEdge"] = upd_edge_result

    v080_edge_run = subprocess.run([node, str(ROOT / "tests/mac_app/edge_v080_hub_cck8_verify.js"), "--no-shots", str(APP)],
                                   cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=90)
    require(v080_edge_run.returncode == 0, "V0.8.0 Experiment Hub & CCK-8 Edge verification failed: " + v080_edge_run.stderr)
    v080_edge_result = json.loads(v080_edge_run.stdout)
    require(v080_edge_result.get("pass") is True and len(v080_edge_result.get("checks", [])) >= 10,
            "V0.8.0 Experiment Hub & CCK-8 Edge verification incomplete")
    edge_result["v080HubCck8Edge"] = v080_edge_result

    v083_edge_run = subprocess.run([node, str(ROOT / "tests/mac_app/edge_v083_wave1_verify.js"), "--no-shots", str(APP)],
                                   cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
    require(v083_edge_run.returncode == 0, "V0.8.3 Wave 1 Audit P0 Clearance Edge verification failed: " + v083_edge_run.stderr)
    v083_edge_result = json.loads(v083_edge_run.stdout)
    require(v083_edge_result.get("pass") is True and len(v083_edge_result.get("checks", [])) >= 8,
            "V0.8.3 Wave 1 Edge verification incomplete")
    edge_result["v083Wave1AuditEdge"] = v083_edge_result

    v084_edge_run = subprocess.run([node, str(ROOT / "tests/mac_app/edge_v084_wave2_verify.js"), "--no-shots", str(APP)],
                                   cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
    require(v084_edge_run.returncode == 0, "V0.8.4 Wave 2 Audit P1 Clearance Edge verification failed: " + v084_edge_run.stderr)
    v084_edge_result = json.loads(v084_edge_run.stdout)
    require(v084_edge_result.get("pass") is True and len(v084_edge_result.get("checks", [])) >= 12,
            "V0.8.4 Wave 2 Edge verification incomplete")
    edge_result["v084Wave2AuditEdge"] = v084_edge_result

    wb_edge = subprocess.run([node, str(ROOT / "tests/mac_app/edge_v085_wb_prism_verify.js"), str(APP)],
                             cwd=ROOT, capture_output=True, text=True, timeout=90)
    require(wb_edge.returncode == 0, "V085 WB Edge failure: " + wb_edge.stderr)
    edge_result["v085"] = json.loads(wb_edge.stdout)
    require(edge_result["v085"]["pass"] and len(edge_result["v085"]["checks"]) >= 21, "incomplete WB Edge run")
    charts = subprocess.run([node, str(ROOT / "tests/mac_app/edge_v085_charts_verify.js"), str(APP)],
                            cwd=ROOT, capture_output=True, text=True, timeout=150)
    require(charts.returncode == 0, "Chart Edge failure: " + charts.stderr)
    edge_result["charts"] = json.loads(charts.stdout)
    require(edge_result["charts"]["pass"] and edge_result["charts"]["types"] == 10 and
            edge_result["charts"]["panes"] >= 88, "incomplete chart inspector traversal")
    palette = subprocess.run([node, str(ROOT / "tests/mac_app/edge_v085_palette_verify.js"), str(APP)],
                             cwd=ROOT, capture_output=True, text=True, timeout=180)
    require(palette.returncode == 0, "Palette Edge failure: " + palette.stderr[-3000:])
    edge_result["palette"] = json.loads(palette.stdout)
    require(edge_result["palette"]["pass"] and edge_result["palette"]["types"] == 10 and
            len(edge_result["palette"]["checks"]) >= 86, "incomplete Edge palette coverage")
    wave = subprocess.run([node, str(ROOT/"tests/mac_app/edge_v085_wave1_verify.js"), str(APP)],
                          cwd=ROOT, capture_output=True, text=True, timeout=150)
    require(wave.returncode == 0, "Wave 1 Edge failure: "+wave.stderr[-3000:])
    edge_result["wave1"] = json.loads(wave.stdout)
    require(edge_result["wave1"]["pass"] and len(edge_result["wave1"]["checks"])>=40, "Wave 1 Edge coverage")
    wave = subprocess.run([node, str(ROOT/"tests/mac_app/edge_v085_wave2_verify.js"), str(APP)],
                          cwd=ROOT, capture_output=True, text=True, timeout=150)
    require(wave.returncode == 0, "Wave 2 Edge failure: "+wave.stderr[-3000:])
    edge_result["wave2"] = json.loads(wave.stdout)
    require(edge_result["wave2"]["pass"] and len(edge_result["wave2"]["checks"])>=50, "Wave 2 Edge coverage")
    p2 = subprocess.run([node, str(ROOT/"tests/mac_app/edge_v086_p2_verify.js"), str(APP)],
                        cwd=ROOT, capture_output=True, text=True, timeout=180)
    require(p2.returncode == 0, "P2 Edge failure: "+p2.stderr[-3000:])
    ui_p2 = edge_result["v086P2"] = json.loads(p2.stdout)
    require(ui_p2["pass"] and len(ui_p2["checks"]) >= 110, "P2 Edge coverage")
    for kind in ("table","long"):
        sample = ui_p2["metrics"][kind]
        require(all(s["cells"] < 1500 for s in [sample["info"], *sample["scroll"]]), "P2 DOM budget")
    cb_result = {"result":"SKIPPED","reason":"clipboard excluded"}
    if os.environ.get("LABARCHIVE_TEST_ISOLATED_PASTEBOARD") == "1":
        # Isolated macOS NSPasteboard.withUniqueName() verification (never touches NSPasteboard.general!).
        with tempfile.TemporaryDirectory(prefix="mac-app-clipboard-") as tmp_cb:
            cb_bin = Path(tmp_cb) / "clipboard-harness"
            compile_cb = subprocess.run(
                ["/usr/bin/swiftc", "-parse-as-library", "-framework", "AppKit", "-framework", "Foundation",
                 str(ROOT / "hosts/mac/ClipboardWriter.swift"),
                 str(ROOT / "tests/mac_app/clipboard_harness.swift"), "-o", str(cb_bin)],
                cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            require(compile_cb.returncode == 0, "Swift clipboard harness compile failed: " + compile_cb.stdout)
            cb_run = subprocess.run([str(cb_bin)], cwd=str(ROOT),
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=30)
            require(cb_run.returncode == 0, "Swift clipboard harness failed: " + cb_run.stderr)
            cb_result = json.loads(cb_run.stdout)
            require(cb_result.get("result") == "PASS" and cb_result.get("isolated") is True and
                    cb_result.get("vectorHasTiff") is False and cb_result.get("bitmapHasPdf") is False,
                    "Isolated NSPasteboard check failed")
    with tempfile.TemporaryDirectory(prefix="mac-app-swift-reader-") as tmp:
        reader_bin = Path(tmp) / "line-reader-harness"
        compile_reader = subprocess.run(
            ["/usr/bin/swiftc", "-parse-as-library", str(ROOT / "hosts/mac/JSONLineReader.swift"),
             str(ROOT / "tests/mac_app/line_reader_harness.swift"), "-o", str(reader_bin)],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        require(compile_reader.returncode == 0, "Swift pipe harness compile failed: " + compile_reader.stdout)
        reader_run = subprocess.run([str(reader_bin)], cwd=str(ROOT),
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                    timeout=90)
        require(reader_run.returncode == 0, "Swift pipe harness failed: " + reader_run.stderr)
        reader_result = json.loads(reader_run.stdout)
        require(reader_result.get("result") == "PASS", "Swift pipe harness did not report PASS")

    routes_source = (ROOT / "runtime/mac_bridge.py").read_text(encoding="utf-8")
    route_names = set(re.findall(r'^\s+"([a-z][a-z0-9_.]+)":\s*(?:lambda|self\.)',
                                 routes_source, flags=re.MULTILINE))
    route_names |= set(re.findall(r'"(updater\.[a-z0-9_]+)"', routes_source))
    frontend_names = set(re.findall(r"(?:call|request)\(['\"]([a-z][a-z0-9_.]+)['\"]", js))
    native_names = {"ping", "project.summary", "project.files", "grid.open", "grid.view", "grid.edit",
                    "stats.view", "stats.set_welch", "stats.configure", "image.open", "image.roi", "image.measure",
                    "image.profile", "image.profile_recompute", "image.measure_batch", "image.measure_batch_undo",
                    "image.threshold", "image.particles", "image.calibration", "measurement.point", "measurement.delete",
                    "document.view", "document.open", "document.insert_text", "document.insert_citation",
                    "document.citation_style", "document.upgrade_frozen", "references.view", "references.open",
                    "references.merge", "history.undo", "history.redo", "files.save_draft", "files.confirm",
                    "files.commit", "files.save_as", "files.reload"}
    required_frontend = set(re.findall(r"['\"]((?:project|grid|stats|image|document|references|history|files)\.[a-z_.]+)['\"]", js))
    require(required_frontend <= route_names, "frontend method has no Python route: %s" % sorted(required_frontend - route_names))
    require(frontend_names <= route_names | {"host.openProject", "host.newDemo"},
            "frontend direct RPC method is unregistered: %s" % sorted(frontend_names - route_names))
    swift = (ROOT / "hosts/mac/HostApp.swift").read_text(encoding="utf-8")
    swift_names = set(re.findall(r'"((?:project|grid|stats|image|document|references|history|files)\.[a-z_.]+)"', swift))
    allowed_match = re.search(r"let allowed: Set<String> = \[(.*?)\]", swift, re.S)
    spec=ROOT/"docs/workstation/ui/v2.8-prism"
    prismjs=js_path.with_name("prism.js")
    subprocess.run([node,"--check",str(prismjs)],check=True)
    subprocess.run([node,"--check",str(js_path.with_name("cck8.js"))],check=True)
    contract=json.loads((spec/"rpc-contract.json").read_text())
    routes={m["method"] for m in contract["methods"]}
    def prism_names(source):
        return set(re.findall(r"prism\.[a-z_]+(?:\.[a-z_]+)?",source))
    require("wb.notebook.compute" in route_names and "wb.notebook.compute" in allowed_match.group(1)
            and "wb.notebook.compute" in js, "missing WB scientific RPC")
    require(len(routes)==17 and routes | {"prism.selection_stats"}==prism_names(allowed_match.group(1))==prism_names(prismjs.read_text())==
            {r for r in route_names if r.startswith("prism.")},"Prism JSON/Swift/Python/JS route mismatch")
    require(sha(spec/"prism-workbench.css")==sha(prismjs.with_name("prism-workbench.css")) and
            sha(ROOT/"docs/workstation/ui/v2.9-prism-ux/prism-ux-v2.9.css")==sha(prismjs.with_name("prism-ux-v2.9.css")) and
            html.index("unified-theme.css")<html.index("app.css")<html.index("prism-workbench.css")<html.index("prism-ux-v2.9.css") and
            html.index("prism.js")<html.index("app.js"),"Prism resource order")
    require(len(ui_replay_result["prism"]["checks"])>=40 and ui_replay_result["prism"]["packagedBridge"],"Prism event coverage")
    require("host.importImages" in swift and "chooseImagesForImport" in swift and
            'panel.allowsMultipleSelection = true' in swift and
            'panel.allowedContentTypes = [.png, .tiff, .jpeg]' in swift and
            (allowed_match is not None and '"project.import_images"' not in allowed_match.group(1) and
             '"host.importImages"' not in allowed_match.group(1)),
            "native image import must use a multi-select NSOpenPanel and keep import RPC outside web allowlist")
    require('"project.import_images"' in routes_source,
            "project import endpoint is missing from the Python runtime")
    require(required_frontend <= swift_names | {"project.create_demo", "project.open"},
            "frontend RPC is not accepted by Swift host: %s" % sorted(required_frontend - swift_names))
    require(swift.count("NSOpenPanel()") >= 2 and "openProjectMenu" in swift and "newDemoMenu" in swift,
            "native project/new-demo NSOpenPanel handlers are missing")
    require("message.frameInfo.isMainFrame" in swift and "decidePolicyFor navigationAction" in swift,
            "WKWebView bridge/navigation source restrictions are missing")
    require("func windowWillClose" in swift and "runtime.close" in swift and
            "removeScriptMessageHandler(forName: \"labarchive\")" in swift,
            "native window lifecycle does not clean up its bridge")
    arch = subprocess.run(["/usr/bin/python3", "tools/arch/check_deps.py"], cwd=str(ROOT),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    require(arch.returncode == 0 and re.search(r"violations:\s*0\s*\{\}", arch.stdout.lower()) is not None
            and "result: arch check pass" in arch.stdout.lower(),
            "architecture dependency check failed: " + arch.stdout[-2000:])
    colors = dict(re.findall(r"--([\w-]+):\s*(#[\da-fA-F]{6});", css))
    def luminance(hex_color):
        rgb = [int(hex_color[i:i+2], 16) / 255 for i in (1, 3, 5)]
        linear = [v / 12.92 if v <= 0.04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb]
        return sum(a*b for a,b in zip(linear, (.2126, .7152, .0722)))
    contrast = []
    for fg, bg, minimum in (("control-ink", "hud", 4.5), ("control-ink", "control", 4.5),
                            ("control-ink", "control-hover", 4.5), ("selected-ink", "selected", 4.5),
                            ("control-edge", "control", 3), ("control-edge", "hud", 3)):
        lo, hi = sorted([luminance(colors[fg]), luminance(colors[bg])])
        ratio = (hi + .05) / (lo + .05)
        require(ratio >= minimum, "low contrast on " + fg + "/" + bg)
        contrast.append({"pair": [colors[fg],colors[bg]], "ratio":round(ratio,2), "threshold":minimum})
    return {"prismContractCount":len(routes), "selectionAndInputs":policy, "hudContrast":contrast, "nodeCheck": "PASS", "inlineScriptCount": len(inline),
            "nodeBridgeSimulation": ui_replay_result,
            "edgeHeadless": edge_result,
            "clipboardHarness": cb_result,
            "swiftLineReader": {"compileExit": compile_reader.returncode,
                                "harnessExit": reader_run.returncode,
                                "result": reader_result},
            "hiddenRule": "PASS", "imeHooks": "PASS", "frontendBridgeMethods": sorted(required_frontend),
            "nativePanelsStatic": "PASS", "hostLifecycleStatic": "PASS",
            "copiedV26Resources": copied_v26,
            "archExit": arch.returncode, "archSummary": arch.stdout.strip().splitlines()[-1] if arch.stdout.strip() else ""}


def check_baseline_unchanged():
    state = json.loads(PROTECTED_BASELINE.read_text(encoding="utf-8"))
    changed = []
    missing = []
    skipped_legacy = []
    checked = 0
    for root_name, files in state["protectedManifest"].items():
        if root_name == "mac" and not (ROOT / root_name).exists():
            skipped_legacy.append(root_name)
            continue
        for item in files or []:
            checked += 1
            path = ROOT / item["path"]
            if not path.is_file():
                missing.append(item["path"])
                continue
            actual = sha(path)
            if actual != item["sha256"]:
                changed.append({"path": item["path"], "expected": item["sha256"], "actual": actual})
    require(sum(map(len, state["protectedManifest"].values())) == state["protectedFileCount"] == 362,
            "incomplete protection manifest")
    require(checked >= 302, "unexpectedly low checked baseline count: %d" % checked)
    require(not changed and not missing,
            "protected baseline changed: %s %s" % (changed[:5], missing[:5]))
    return {"protectedFileCount": checked, "manifestFileCount": state["protectedFileCount"],
            "skippedLegacyRoots": skipped_legacy, "changed": changed,
            "missing": missing, "baselineSource": state["source"]}


def check_packaged_resources():
    resources = APP / "Contents" / "Resources"
    web = resources / "Web"
    runtime = resources / "AppRuntime" / "runtime"
    for name in ("unified-theme.css", "design-tokens.json"):
        packaged = web / name
        source = ROOT / "docs/workstation/ui/v2.6-unified" / name
        require(packaged.is_file() and sha(packaged) == sha(source),
                "final app package does not contain the official V2.6 resource: " + name)
    for name in ("app.html", "app.js", "app.css", "app-icon.png", "prism.js", "cck8.js", "prism-workbench.css", "prism-ux-v2.9.css", "prism-studio-v4.css"):
        require((web / name).is_file() and sha(web / name) == sha(ROOT / "hosts/mac/web" / name),
                "final app package web resource differs from source: " + name)
    icns = resources / "AppIcon.icns"
    require(icns.is_file() and icns.stat().st_size > 50_000 and icns.read_bytes()[:4] == b"icns",
            "packaged AppIcon.icns missing, too small, or invalid icns header")
    web_icon_bytes = (web / "app-icon.png").read_bytes()
    require(web_icon_bytes[:8] == b"\x89PNG\r\n\x1a\n" and web_icon_bytes[12:16] == b"IHDR",
            "packaged web app-icon.png has invalid PNG signature or IHDR")
    icon_w, icon_h = struct.unpack(">II", web_icon_bytes[16:24])
    require(icon_w == 128 and icon_h == 128,
            f"packaged web app-icon.png unexpected dimensions: {icon_w}x{icon_h}")
    # Verify PNG decodes cleanly through macOS sips (no corrupted IDAT/CRC)
    sips_out = subprocess.check_output(
        ["/usr/bin/sips", "-g", "pixelWidth", "-g", "pixelHeight", str(web / "app-icon.png")],
        text=True, stderr=subprocess.STDOUT)
    require("pixelWidth: 128" in sips_out and "pixelHeight: 128" in sips_out,
            "sips failed to verify packaged web app-icon.png: " + sips_out)
    require((resources / "ImageJ" / "helper-v2").is_dir(), "packaged app missing ImageJ helper-v2")
    require(not (resources / "ImageJ" / "jdk-21").exists(), "packaged app must NOT bundle jdk-21")
    require(sha(web / "prism-ux-v2.9.css") == sha(ROOT / "docs/workstation/ui/v2.9-prism-ux/prism-ux-v2.9.css"),
            "packaged prism-ux-v2.9.css differs from design source")
    for name in ("image_channels.py", "sample_images.py", "mac_bridge.py", "wb_box_quant.py", "export_assets.py", "gel_profile.py", "wb_pairing.py", "user_presets.py", "prism_workspace.py", "prism_stats_ext.py", "prism_methods.py", "authoritative_stats.py", "prism_svg.py", "cloud_sync.py", "webdav_sync.py", "app_updater.py", "cck8_multisource.py"):
        require((runtime / name).is_file() and sha(runtime / name) == sha(ROOT / "runtime" / name),
                "final app package runtime resource differs from source: " + name)
    require(sha(runtime.parent / "editors/grid/batch.py") == sha(ROOT / "editors/grid/batch.py"),
            "packaged batch editor differs from source")
    plist = json.loads(subprocess.check_output(
        ["/usr/bin/plutil", "-convert", "json", "-o", "-", str(APP / "Contents/Info.plist")]))
    require(plist["CFBundleShortVersionString"] == "0.8.6" and plist["CFBundleVersion"] == "62",
            "wrong version or build number in sealed app")
    require(plist.get("CFBundleIconFile") == "AppIcon",
            "CFBundleIconFile must be AppIcon in Info.plist")
    require(plist.get("CFBundleIconName") == "AppIcon",
            "CFBundleIconName must be AppIcon in Info.plist")
    plist_text = (APP / "Contents/Info.plist").read_text(encoding="utf-8")
    version_match = re.search(r"<key>CFBundleShortVersionString</key>\s*<string>([^<]+)</string>", plist_text)
    require(version_match is not None and version_match.group(1) == "0.8.6",
            "final app bundle version is not 0.8.6")
    provenance = json.loads((resources / "build-provenance.json").read_text(encoding="utf-8"))
    require(provenance.get("task") == "V0.8.6-P2" and provenance.get("ui") == "V0.8.6",
            "final app provenance is not V0.8.6-P2/V0.8.6")
    return {"webAssets": ["app.html", "app.js", "app.css", "app-icon.png", "prism.js", "cck8.js", "prism-workbench.css", "prism-ux-v2.9.css", "prism-studio-v4.css", "unified-theme.css", "design-tokens.json"],
            "appIconIcnsBytes": icns.stat().st_size, "appIconMagic": "icns",
            "bundleIconFile": plist.get("CFBundleIconFile"), "webIconSize": [icon_w, icon_h],
            "runtimeAssets": ["mac_bridge.py", "image_channels.py", "sample_images.py", "gel_profile.py", "wb_box_quant.py", "wb_pairing.py", "user_presets.py", "export_assets.py", "prism_workspace.py", "prism_stats_ext.py", "prism_methods.py", "authoritative_stats.py", "prism_svg.py", "cck8_multisource.py"],
            "helperV2Packaged": True, "jdk21Excluded": True,
            "buildNumber": plist["CFBundleVersion"], "bundleVersion": version_match.group(1), "provenance": provenance}


def rotation_check():
    """MAC-APP-04A protocol. No image bytes or fingerprints enter evidence."""
    import statistics

    def bench(app,real):
        with tempfile.TemporaryDirectory(prefix="mac05-angle-") as tmp:
            root=Path(tmp)
            res=app/"Contents/Resources"
            c=RPCClient(res/"AppRuntime/runtime/mac_bridge.py",root,dict(create_env(res,presets_path=root/"user_presets.json"),TMPDIR=tmp),os.devnull)
            def rpc(method,**params):
                response=c.raw(method,params)
                require(response["ok"],"rotation RPC failure: "+method)
                return response["result"]
            try:
                folder=Path(rpc("project.create_demo",parent=tmp)["projectPath"])
                picture=folder/"images/angle.png"
                if real:
                    source=Path(os.environ["MAC_APP_03_REAL_IMAGE"])
                    before=sha(source)
                    shutil.copyfile(source,picture)
                else:
                    picture.write_bytes(synthetic_lane_png()[0])
                picture.chmod(0o400)
                saved=sha(picture)
                rpc("image.open",path="images/angle.png",channel="gray")
                rpc("image.profile")
                rows,values,helpers=[],[],[]
                for angle in (.5,-.5,1,-1,.5,-.5):
                    start=time.perf_counter()
                    image=rpc("image.set_display",rotationDeg=angle,padColor="FFFFFF")
                    step=time.perf_counter()
                    profile=rpc("image.profile")
                    end=time.perf_counter()
                    rows.append([round(ms*1000,2) for ms in (step-start,end-step,end-start)])
                    values.append((profile["peakCount"],[b["netArea"] for b in profile["bands"]],decoded_preview_pixels(image)))
                    helpers.append(child_imagej_pids(c.proc.pid))
                require(saved==sha(picture) and (not real or saved==sha(source)==before),"rotation source changed")
                require(all(v[0]==8 for v in values) and all(h==helpers[0] and h for h in helpers),"rotation peaks or helper reuse")
                return dict(ms=rows,medianMs=[statistics.median(col) for col in zip(*rows[1:])],
                            sourceUnchanged=True,sameHelper=True,peaks=[v[0] for v in values]),values
            finally:
                c.close()
                require(c.proc.returncode==0,"rotation RPC process exit")
    results={}
    try:
        previous=os.environ.get("MAC_APP_05A_PREVIOUS_APP")
        for fixture in (("synthetic","real") if os.environ.get("MAC_APP_03_REAL_IMAGE") else ("synthetic",)):
            old={}
            if previous:
                old,reference=bench(Path(previous),fixture=="real")
            current,values=bench(APP,fixture=="real")
            if previous:
                require(reference==values,"peak count, AUC or in-memory preview comparison differs")
            results[fixture]=dict(build6=old,build7=current,identicalToBuild6=True if previous else None)
    except Exception:
        raise Failure("rotation comparison failed; private inputs withheld") from None
    return results


def redact(text):
    text = text.replace(str(ROOT), "<repo>").replace(str(Path.home()), "<home>")
    text = re.sub(r'/(?:private/)?(?:tmp|var|Users|Applications|Volumes|usr|opt|Library|System|bin)/[^\s"<>\\]+', '<local>', text)
    return text.replace(Path.home().name, "<user>")


def main():
    global PY_ASSERTION_COUNT
    PY_ASSERTION_COUNT = 0
    evidence = {"task": "V0.8.6-P2", "python": subprocess.check_output(
        ["/usr/bin/python3", "--version"], text=True).strip(), "checks": []}
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    build = subprocess.run([str(ROOT / "hosts/mac/build-app.sh"), str(APP)], cwd=str(ROOT),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    evidence["build"] = {"command": "hosts/mac/build-app.sh <default app path>",
                         "exit": build.returncode, "output": build.stdout[-4000:]}
    require(build.returncode == 0, "offline app build failed: " + build.stdout[-3000:])
    evidence["packagedResources"] = check_packaged_resources()
    export = subprocess.run(
        [sys.executable, str(ROOT / "tests/mac_app/export_fix_checks.py")],
        cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    require(export.returncode == 0, "export_fix_checks.py failed: " + export.stdout[-3000:])
    evidence["exportFix"] = {"exit": export.returncode, "output": export.stdout.strip()}
    prism_p0 = subprocess.run(
        [sys.executable, str(ROOT / "tests/mac_app/prism_p0_checks.py")],
        cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    require(prism_p0.returncode == 0, "prism_p0_checks.py failed: " + prism_p0.stdout[-3000:])
    evidence["prismP0"] = {"exit": prism_p0.returncode, "output": prism_p0.stdout.strip()[-2000:]}
    prism_v062 = subprocess.run(
        [sys.executable, str(ROOT / "tests/mac_app/prism_v062_checks.py")],
        cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    require(prism_v062.returncode == 0, "prism_v062_checks.py failed: " + prism_v062.stdout[-3000:])
    evidence["prismV062"] = {"exit": prism_v062.returncode, "output": prism_v062.stdout.strip()[-2000:]}
    updater_run = subprocess.run(
        [sys.executable, str(ROOT / "tests/mac_app/updater_checks.py")],
        cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    require(updater_run.returncode == 0, "updater_checks.py failed: " + updater_run.stdout[-3000:])
    evidence["updaterChecks"] = {"exit": updater_run.returncode, "output": updater_run.stdout.strip()[-2000:]}
    v080_py_run = subprocess.run(
        [sys.executable, str(ROOT / "tests/mac_app/v080_cck8_multisource_checks.py")],
        cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    require(v080_py_run.returncode == 0, "v080_cck8_multisource_checks.py failed: " + v080_py_run.stdout[-3000:])
    evidence["v080Cck8Multisource"] = {"exit": v080_py_run.returncode, "result": json.loads(v080_py_run.stdout)}
    v081_stress_run = subprocess.run(
        [sys.executable, str(ROOT / "tests/mac_app/v081_imagej_highres_stress_checks.py")],
        cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    require(v081_stress_run.returncode == 0, "v081_imagej_highres_stress_checks.py failed: " + v081_stress_run.stdout[-3000:])
    evidence["v081ImagejHighresStress"] = {"exit": v081_stress_run.returncode, "result": json.loads(v081_stress_run.stdout)}
    v082_reallab_run = subprocess.run(
        [sys.executable, str(ROOT / "tests/mac_app/v082_reallab_format_checks.py")],
        cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    require(v082_reallab_run.returncode == 0, "v082_reallab_format_checks.py failed: " + v082_reallab_run.stdout[-3000:])
    evidence["v082ReallabFormatParity"] = {"exit": v082_reallab_run.returncode, "result": json.loads(v082_reallab_run.stdout)}
    v083_audit_run = subprocess.run(
        [sys.executable, str(ROOT / "tests/mac_app/v083_audit_p0_clearance_checks.py")],
        cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    require(v083_audit_run.returncode == 0, "v083_audit_p0_clearance_checks.py failed: " + v083_audit_run.stdout[-3000:])
    evidence["v083AuditP0Clearance"] = {"exit": v083_audit_run.returncode, "result": json.loads(v083_audit_run.stdout)}
    charts = subprocess.run([sys.executable, str(ROOT / "tests/mac_app/v085_charts_checks.py")],
                            cwd=ROOT, capture_output=True, text=True, timeout=90)
    require(charts.returncode == 0, "Chart backend failure: " + charts.stderr)
    evidence["charts"] = json.loads(charts.stdout)
    require(evidence["charts"]["types"] == 10 and evidence["charts"]["checks"] >= 79, "chart backend coverage")
    palette = subprocess.run([sys.executable, str(ROOT / "tests/mac_app/v085_palette_checks.py")],
                             cwd=ROOT, capture_output=True, text=True, timeout=120)
    require(palette.returncode == 0, "Palette backend failure: " + palette.stderr[-3000:])
    evidence["palette"] = json.loads(palette.stdout)
    require(evidence["palette"]["types"] == 10 and evidence["palette"]["checks"] >= 528,
            "incomplete palette backend coverage")
    wb = subprocess.run([sys.executable, str(ROOT / "tests/mac_app/v085_wb_prism_checks.py")],
                        cwd=ROOT, capture_output=True, text=True, timeout=90)
    require(wb.returncode==0, "V085 WB checks failed: " + wb.stderr[-3000:])
    evidence["v085"] = json.loads(wb.stdout)
    require(evidence["v085"]["cases"]==36 and evidence["v085"]["hits"]==216, "WB detection coverage")
    wave = subprocess.run([sys.executable, str(ROOT/"tests/mac_app/v085_wave1_checks.py")],
                          cwd=ROOT, capture_output=True, text=True, timeout=150)
    require(wave.returncode == 0, "Wave 1 backend failure: "+wave.stderr[-3000:])
    evidence["wave1"] = json.loads(wave.stdout)
    require(evidence["wave1"]["passed"] and len(evidence["wave1"]["checks"])>=60, "Wave 1 Python coverage")
    wave = subprocess.run([sys.executable, str(ROOT/"tests/mac_app/v085_wave2_checks.py")],
                          cwd=ROOT, capture_output=True, text=True, timeout=150)
    require(wave.returncode == 0, "Wave 2 backend failure: "+wave.stderr[-3000:])
    evidence["wave2"] = json.loads(wave.stdout)
    require(evidence["wave2"]["passed"] and len(evidence["wave2"]["checks"])>=60, "Wave 2 Python coverage")
    p2 = subprocess.run([sys.executable, str(ROOT/"tests/mac_app/v086_p2_checks.py")],
                        cwd=ROOT, capture_output=True, text=True, timeout=150)
    require(p2.returncode == 0, "P2 backend failure: "+p2.stderr[-3000:])
    evidence["v086P2"] = json.loads(p2.stdout)
    require(evidence["v086P2"]["passed"] and len(evidence["v086P2"]["checks"])>=80, "P2 Python coverage")
    v084_audit_run = subprocess.run(
        [sys.executable, str(ROOT / "tests/mac_app/v084_audit_p1_clearance_checks.py")],
        cwd=ROOT, env=dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1"),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    require(v084_audit_run.returncode == 0, "v084_audit_p1_clearance_checks.py failed: " + v084_audit_run.stdout[-3000:])
    evidence["v084AuditP1Clearance"] = {"exit": v084_audit_run.returncode, "result": json.loads(v084_audit_run.stdout)}
    evidence["imageJV2"] = json.loads(subprocess.check_output(
        [sys.executable, str(ROOT/"tests/mac_app/imagej_v2_checks.py")],
        cwd=ROOT, env=dict(os.environ,PYTHONPATH=str(ROOT),PYTHONDONTWRITEBYTECODE="1"), text=True))
    verify = subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(APP)], cwd=str(ROOT),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    evidence["codesign"] = {"command": "codesign --verify --strict", "exit": verify.returncode,
                            "output": verify.stdout.strip()}
    require(verify.returncode == 0, "strict codesign verify failed: " + verify.stdout)

    frontend = check_frontend_and_arch()
    evidence["frontendAndArchitecture"] = frontend
    with tempfile.TemporaryDirectory(prefix="mac-app-e2e-") as temporary:
        backend = run_backend_scenarios(Path(temporary))
        require(not any(Path(temporary).glob("labarchive-image*-*")), "image temporary directories leaked")
    evidence["backendE2E"] = backend
    from perf_peak import measure
    with tempfile.TemporaryDirectory(prefix="perf-peak-") as tmp:
        root = Path(tmp)
        env = create_env(APP / "Contents/Resources", presets_path=root/"presets.json")
        client = RPCClient(BRIDGE, root, env, os.devnull)
        try:
            timings = measure(client, root, gray_tiff, synthetic_png, synthetic_png16)
        finally:
            client.close()
    evidence["warmMedianMsAndLimit"] = timings
    violations = {k:v for k,v in timings.items() if v[0] >= v[1]}
    require(not violations, "RPC timing limits exceeded: " + str(violations))
    require(len(backend["prism"]["numeric"])>=45 and len(backend["prism"]["xml"])>=38,
            "Prism numeric or SVG coverage regressed")
    evidence["rotationCheck"] = rotation_check()
    verify_after_rpc = subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(APP)], cwd=str(ROOT),
                                      stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    evidence["codesignAfterBridge"] = {"exit": verify_after_rpc.returncode,
                                       "output": verify_after_rpc.stdout.strip()}
    require(verify_after_rpc.returncode == 0,
            "bridge execution changed sealed app resources: " + verify_after_rpc.stdout)
    baseline = check_baseline_unchanged()
    evidence["baseline"] = baseline
    evidence["pythonAssertionCount"] = PY_ASSERTION_COUNT
    evidence["prismRoutes"]=frontend["prismContractCount"]
    evidence["addedRoutes"]=["prism.cleanup.preview","prism.cleanup.apply","operation.finish","prism.selection_stats","wb.notebook.compute","project.flush"]
    from runtime.authoritative_stats import VERSIONS
    evidence["scientificLibraries"]=VERSIONS
    evidence["limitations"]=["headless only, no visible WKWebView or hardware IME checks",
        "scientific Python runtime, no external Prism comparison",
        "no print review, publication layout and extreme numeric tails require independent review"]
    evidence["version"]="0.8.6"
    evidence["buildNumber"]=62
    require('"imagejNetIntDenReconciliation":' not in json.dumps(evidence),
            "private per-band WB reconciliation array leaked into public evidence JSON")
    if frontend["clipboardHarness"]["result"] != "PASS":
        evidence["limitations"].append("NSPasteboard excluded")
    if os.environ.get("MAC_APP_EXTERNAL_FIXTURE_KIND") == "synthetic":
        evidence["limitations"].append("external image slot exercised with synthetic data only, no real images")
        backend["v27"]["realImage"]["status"] = "synthetic-read-only-copy"
    elif not os.environ.get("MAC_APP_03_REAL_IMAGE"):
        evidence["limitations"].append("synthetic images only")
    status = "PASS" if (os.environ.get("MAC_APP_03_REAL_IMAGE") and
                        frontend["clipboardHarness"]["result"] == "PASS") else "PARTIAL"
    evidence["result"] = status
    result_json = EVIDENCE / "01-run-tests.json"
    result_txt = EVIDENCE / "01-run-tests.txt"
    result_json.write_text(redact(json.dumps(evidence, ensure_ascii=False, indent=2)) + "\n", encoding="utf-8")
    lines = ["V0.8.6-P2 offline integration tests: " + status,
             "Version 0.8.6 / build 62",
             "P2: %d Python, %d Edge" % (len(evidence["v086P2"]["checks"]), len(frontend["edgeHeadless"]["v086P2"]["checks"])),
             "Wave 1: %d Python, %d Edge" % (len(evidence["wave1"]["checks"]), len(frontend["edgeHeadless"]["wave1"]["checks"])),
             "Wave 2: %d Python, %d Edge" % (len(evidence["wave2"]["checks"]), len(frontend["edgeHeadless"]["wave2"]["checks"])),
             "Palette: %d Python, %d Edge" % (evidence["palette"]["checks"], len(frontend["edgeHeadless"]["palette"]["checks"])),
             "Inspector: %d Python, %d Edge" % (evidence["charts"]["checks"], len(frontend["edgeHeadless"]["charts"]["checks"])),
             "V085 WB + Prism: %d Python, %d Edge" % (evidence["v085"]["checkCount"], len(frontend["edgeHeadless"]["v085"]["checks"])),
             "v084_audit_p1_clearance_checks.py: PASS (%d checks, exit %d)" % (evidence["v084AuditP1Clearance"]["result"]["checkCount"], evidence["v084AuditP1Clearance"]["exit"]),
             "V0.8.4 Wave 2 Audit P1 Clearance Edge UI: %d checks PASS" % len(frontend["edgeHeadless"]["v084Wave2AuditEdge"]["checks"]),
             "v083_audit_p0_clearance_checks.py: PASS (%d checks, exit %d)" % (evidence["v083AuditP0Clearance"]["result"]["checkCount"], evidence["v083AuditP0Clearance"]["exit"]),
             "V0.8.3 Wave 1 Audit P0 Clearance Edge UI: %d checks PASS" % len(frontend["edgeHeadless"]["v083Wave1AuditEdge"]["checks"]),
             "v082_reallab_format_checks.py: PASS (%d checks, exit %d)" % (evidence["v082ReallabFormatParity"]["result"]["checkCount"], evidence["v082ReallabFormatParity"]["exit"]),
             "v081_imagej_highres_stress_checks.py: PASS (%d checks, exit %d)" % (evidence["v081ImagejHighresStress"]["result"]["checkCount"], evidence["v081ImagejHighresStress"]["exit"]),
             "v080_cck8_multisource_checks.py: PASS (%d checks, exit %d)" % (evidence["v080Cck8Multisource"]["result"]["checkCount"], evidence["v080Cck8Multisource"]["exit"]),
             "V0.8.0 Experiment Hub & CCK-8 Multi-Source Edge UI: %d checks PASS" % len(frontend["edgeHeadless"]["v080HubCck8Edge"]["checks"]),
             "updater_checks.py: PASS (exit %d)" % evidence["updaterChecks"]["exit"],
             "V0.6.3 updater Edge UI: %d checks PASS (topbar zero overflow, silent offline, zero XSS, progress 0%%->65%%, cancel, prefs, Cmd+K)" % len(frontend["edgeHeadless"]["updaterEdge"]["checks"]),
             "prism_v062_checks.py: PASS (exit %d)" % evidence["prismV062"]["exit"],
             "prism_p0_checks.py: PASS (exit %d)" % evidence["prismP0"]["exit"],
             "V0.6.0 backend compatibility: WB->Prism reuse, saveAsNew clone, Chinese analysis name, blank DOCX, sentState: PASS",
             "export_fix_checks.py: PASS (exit %d)" % evidence["exportFix"]["exit"],
             "Python: " + evidence["python"],
             "Build exit: %d" % evidence["build"]["exit"],
             "codesign --verify --strict exit: %d" % evidence["codesign"]["exit"],
             "Node / inline JS: PASS (%d inline blocks)" % frontend["inlineScriptCount"],
             "Prism packaged bridge: %d Node event checks, %d numeric checks, %d XML checks" % (
                 len(frontend["nodeBridgeSimulation"]["prism"]["checks"]),len(backend["prism"]["numeric"]),len(backend["prism"]["xml"])),
             "Node 2.8.1 selection/drag/input: %d event checks passed" %
             len(frontend["nodeBridgeSimulation"]["events281"]["checks"]),
             "Node stepper and naming: %d event checks passed" %
             len(frontend["nodeBridgeSimulation"]["events271"]["checks"]),
             "Node V2.7 UI: PASS (stacked full-width canvas, SVG profile, split/group/batch controls, fine rotation/grid)",
             "Swift JSON Lines pipe harness: PASS (short frame, sticky/cross-chunk LF, EOF, 32 MiB cap, reset)",
             "1 MiB response calls: legacy=%d, chunked=%d; elapsed %.2f ms -> %.2f ms" % (
                 frontend["swiftLineReader"]["result"]["performance"]["legacyReadCalls"],
                 frontend["swiftLineReader"]["result"]["performance"]["chunkedReadCalls"],
                 frontend["swiftLineReader"]["result"]["performance"]["legacyMs"],
                 frontend["swiftLineReader"]["result"]["performance"]["chunkedMs"]),
             "Python assertions: %d" % evidence["pythonAssertionCount"],
             "tools/arch/check_deps.py: exit %d (%s)" % (frontend["archExit"], frontend["archSummary"]),
             "ImageJ1 ROI mean=%s integratedDensity=%s" %
             (backend["imagej"]["mean"], backend["imagej"]["intDen"]),
             "ImageJ1 TIFF ROI mean=%s integratedDensity=%s" %
             (backend["imagej"]["tiff"]["mean"], backend["imagej"]["tiff"]["intDen"]),
             "V2.6 regression: RGB channels, TIFF/JPEG extraction, WB/Wound/Transwell/IF-IHC RPC scenarios: PASS",
             "PreviewDataURL: %d responses passed PNG magic, runtime _decode_png and sips dimension checks" %
             backend["previewValidation"]["count"],
             "16-bit preview high-byte conversion and 90-degree pixel order: %s" %
             (str(backend["v26"]["displayPreview"]["rotation90"]["pixels"])),
             "1919x149 RGBA image-only project edge ROI and step 2 row: PASS",
             "V2.7 floating rotation, positive angle normalization, direct-source rerotation and original hash: PASS",
             "V2.7 Gel Lane Profile: 8 synthetic peaks, known trapezoid AUC, axis/polarity/baselines, empty/zero-reference: PASS",
             "V2.7 batch workbook rows, persisted undo/reopen, t-test, ANOVA, dynamic/frozen paper: PASS",
             "External image check " + backend["v27"]["realImage"]["status"],
             "MAC-APP-07: %d Node UI checks, presets isolated, custom palette export/fallback, WB optional ref, 2D Net IntDen IJ reconcile=%s" %
             (len(frontend["nodeBridgeSimulation"]["mac07"]["checks"]),
              str(backend["v27"]["realImage"].get("imagejNetIntDenReconciliationSummary", {"status": "NOT_TESTED"}))),
             "MAC-APP-08: %d Node UI checks, AP..AS single-blot pairing, multi-target tables, conflict guard, thumbnails/TSV, paper dynamic link: PASS" %
             len(frontend["nodeBridgeSimulation"]["mac08"]["checks"]),
             "MAC-APP-09: %d Node notebook checks, independent multi-strip slots/rotation, live SVG preview, one-click send to Prism: PASS" %
             len(frontend["nodeBridgeSimulation"]["mac09"]["checks"]),
             "MAC-APP-09A: %d Node UI checks, 4:3 auto-crop/dark-box polarity, zero-drift bubble imgRect, 1x-6x ROI zoom, split add/drag/3-way delete/equal-split/reset: PASS" %
             len(frontend["nodeBridgeSimulation"]["mac09a"]["checks"]),
             "MAC-APP-10: %d Node UI checks, all 9 P0s (WB->archive fix, clean welcome zero-null, topbar overflow guard, single-instance/UTType, WB notebook persist/restore, Cmd+Z input guard & native menus, Finder drag-drop, footer next->Prism & empty legacy leak fix, crash recovery/corrupt bak/Chinese errors/dark SVG): PASS" %
             len(frontend["nodeBridgeSimulation"]["mac10"]["checks"]),
             "MAC-APP-11: %d Node UI checks, 300/600 DPI PNG (pHYs) + vector PDF + NSPasteboard copy + WB Marker skip/renumber/persist + compact 2-tab drawer + paper P=P= fix: PASS" %
             len(frontend["nodeBridgeSimulation"]["mac11"]["checks"]),
             "MAC-APP-11A: %d Node UI checks, wbAutoCrop default on/persist + tight ROI/split coord mapping + anchored color popover (zero native color input) + compact single-row toolbar: PASS" %
             len(frontend["nodeBridgeSimulation"]["mac11a"]["checks"]),
             "MAC-APP-11B: %d Node UI checks, fixed-anchor title portal + Excel-grade continuous range/dual-mode/keyboard/TSV clipboard/auto-expand/undo-redo/fill-handle/stats/context-menu: PASS" %
             len(frontend["nodeBridgeSimulation"]["mac11b"]["checks"]),
             "MAC-APP-12: %d Node UI checks, uniform_box vs ImageJ1 diff=(%s,%s) + tilt/ROI stable + 16-bit + saturation + zero-scroll-jump + one-stop workbench: PASS" %
             (len(frontend["nodeBridgeSimulation"]["mac12"]["checks"]),
              backend["mac12"]["imagejDarkDiff"], backend["mac12"]["imagejBrightDiff"]),
             "MAC-APP-12A: %d Node UI checks, default 0-box + draw-to-size + stamp + 8-handle uniform resize + Shift move-all + 3-way delete + clear-all + copy ref + card zoom: PASS" %
             len(frontend["nodeBridgeSimulation"]["mac12a"]["checks"]),
             "MAC-APP-12B: %d Node UI checks, rot8=%.1fms (<150ms), rot16=%.1fms (<250ms), real Edge headless=%d checks (clear/4x layout-zoom/pan/0ms-rot/0 errors): PASS" % (
                 len(frontend["nodeBridgeSimulation"]["mac12b"]["checks"]),
                 backend["mac12b"]["rot8bitMedianMs"],
                 backend["mac12b"]["rot16bitMedianMs"],
                 len(frontend["edgeHeadless"]["checks"])),
             "MAC-APP-12C: open=%.1fms (<250ms), del=%.1fms (<30ms), add=%.1fms (<30ms), move/resize=%.1fms (<30ms), clear=%.1fms (<30ms), fast-diff=%.1f, right-drag+nested-menu+0ms-optimistic Edge PASS" % (
                 backend["mac12c"]["openEmptyMedianMs"],
                 backend["mac12c"]["deleteBoxMedianMs"],
                 backend["mac12c"]["addBoxMedianMs"],
                 backend["mac12c"]["moveResizeMedianMs"],
                 backend["mac12c"]["clearAllMedianMs"],
                 backend["mac12c"]["fastVsOrigMaxDiff"]),
             "MAC-APP-13: isolated NSPasteboard " + frontend["clipboardHarness"]["result"],
             "V0.2.1-PEAK-UX-THUMB: image.thumbnail warm=%.2fms (<15ms), cache=%.2fms (<2ms), pathSafety=PASS, single-img peak card + direct-draw + hover thumb preview + clean #nb-status: PASS" % (
                 backend["v021"]["warmUncachedMedianMs"],
                 backend["v021"]["cacheHitMedianMs"]),
             "SCI BW Prism 1:1 look, above-bar star, aligned decimals, compact aspect, 2:1 rect legend, headless Edge: PASS",
             "Native import core collision rename/cancel/source symlink/project symlink tests: PASS",
             "Image measurements: 2-group t-test + 3-group Prism ANOVA and Holm comparisons: PASS",
             "Image source SVG, paper dynamic/frozen link, row edit/delete/reopen persistence: PASS",
             "RIS/BibTeX import, DOI duplicate merge/undo, attachment lookup, reference-only workspace version: PASS",
             "Prism p initial=%s experiment edit=%s control edit=%s Welch df=%s" %
             (backend["statistics"]["pInitial"], backend["statistics"]["pExperimentEdit"],
              backend["statistics"]["pControlEdit"], backend["statistics"]["welch"]["df"]),
             "Three-step originals unchanged through steps 1 and 2; step 3 batch backup/replace: PASS",
             "External change block + safe copy + reload: PASS; partial batch write: 0",
             "Python process and ImageJ Java helper cleanup: PASS",
             "Protected baseline files checked: %d, changed=0, missing=0" % baseline["protectedFileCount"],
             "No visible .app launch or visible browser window was performed (Edge ran --headless=new)."]
    align = frontend["edgeHeadless"]["alignment"]
    lines.append("Edge geometry (CSS px), rotation and save status " + json.dumps(align, ensure_ascii=False))
    lines.append("RPC warm median ms / strict limit (one warmup, five samples)")
    lines.extend(f"{name} {ms} / {limit}" for name,(ms,limit) in timings.items())
    lines = [redact(line) for line in lines]
    result_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print("Evidence:", result_json.relative_to(ROOT))
    return 0 if status == "PASS" else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        failure = {"task": "V0.8.6-P2", "version": "0.8.6", "buildNumber": 62, "result": "FAIL", "error": redact(str(exc)),
                   "traceback": redact(__import__("traceback").format_exc())}
        (EVIDENCE / "01-run-tests.json").write_text(
            json.dumps(failure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (EVIDENCE / "01-run-tests.txt").write_text("V0.8.6-P2 offline integration tests: FAIL\n" +
                                                    redact(str(exc)) + "\n", encoding="utf-8")
        print(json.dumps(failure, ensure_ascii=False, indent=2), file=sys.stderr)
        raise SystemExit(1) from None
