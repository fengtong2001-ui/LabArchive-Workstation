#!/usr/bin/env python3
"""ADR-03 evidence measurement for MOD-D ImageJ1 headless sidecar (stdlib only).

Measures cold start (fresh JVM helper spawn+ping, 3 runs), hot calls (30 ROI measures),
RSS memory, on-disk sizes, checksums, license/source metadata, and actual ImageJ output
for Q02 and REF-01 S2 band-01 ROI.  Writes a JSON report; no repo files are modified.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from adapters.image_formats import raw_pixel_hash, serialize_snapshot  # noqa: E402
from adapters.imagej import ImageJEngine  # noqa: E402
from editors.image import ImageSession  # noqa: E402

BUILD = ROOT / "构建" / "imagej"
JRE = BUILD / "jre-21"
JAR = BUILD / "ij-1.54p.jar"
HELPER = BUILD / "helper"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def dir_bytes(path):
    total = 0
    count = 0
    for r, ds, fs in os.walk(path):
        for f in fs:
            fp = Path(r) / f
            if fp.is_file():
                total += fp.stat().st_size
                count += 1
    return {"bytes": total, "files": count, "mb": round(total / (1024.0 * 1024.0), 3)}


def pct(sorted_vals, p):
    if not sorted_vals:
        return None
    idx = min(len(sorted_vals) - 1, max(0, int(round((p / 100.0) * len(sorted_vals) + 0.499999)) - 1))
    return sorted_vals[idx]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix="modd-adr03-"))
    cold_runs = []
    try:
        for i in range(3):
            eng = ImageJEngine()
            t0 = time.perf_counter()
            res = eng.start()
            wall_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            info = res.get("helper") or {}
            cold_runs.append({
                "run": i + 1, "ok": bool(res.get("ok")),
                "wallMs": wall_ms, "engineStartupMs": res.get("startupMs"),
                "rssKbAfterPing": eng.rss_kb(),
                "imagejVersion": info.get("imagejVersion"),
                "javaVersion": info.get("javaVersion"),
                "headless": info.get("headless"),
                "javaAwtHeadless": info.get("javaAwtHeadless"),
                "appleUiElement": info.get("appleUiElement"),
            })
            eng.close()

        # synthetic Q02 16-bit 2x2 PNG via adapter
        q02_path = work / "q02-16bit.png"
        pixels = [[0, 2], [4, 6]]
        ser = serialize_snapshot({
            "schema": "image.document.v1", "width": 2, "height": 2, "bitDepth": 16,
            "pixels": pixels, "displayName": "q02-16bit.png",
            "pixelHash": raw_pixel_hash(2, 2, 16, pixels),
        }, "png")
        q02_path.write_bytes(ser["bytes"])
        band_path = ROOT / "docs/workstation/evidence/REF-01/REF-01-build-01/fixtures/S2/images/band-01.png"

        eng = ImageJEngine()
        st = eng.start()
        q02 = ImageSession.open_image_file(eng, q02_path, session_id="adr-q02",
                                          image_id="adr-q02", display_name="q02-16bit.png",
                                          profile="imagej-classic")
        q02.set_calibration(2.0, 3.0, "um")
        q02.select_roi("full", x=0, y=0, width=2, height=2)
        band = ImageSession.open_image_file(eng, band_path, session_id="adr-band",
                                           image_id="adr-band", display_name="band-01.png",
                                           profile="imagej-classic")
        band.set_calibration(2.0, 3.0, "um")
        band.select_roi("full", x=0, y=0, width=8, height=4)
        band.select_roi("band", x=2, y=1, width=4, height=2)
        # warmup one measure then 30 timed measures
        warm = q02.measure("full")
        rss_after_warmup = eng.rss_kb()
        rpc_times = []
        wall_times = []
        calls_before = eng.call_count
        for _ in range(30):
            t0 = time.perf_counter()
            r = q02.measure("full")
            wall_times.append(round((time.perf_counter() - t0) * 1000.0, 4))
            rpc_times.append(eng.call_times_ms[-1] if eng.call_times_ms else None)
        rss_after_hot = eng.rss_kb()
        q02_last = q02.measure("full")
        q02_disp0 = q02.render_display()
        q02.set_display_window(0, 4)
        q02.adjust_brightness(0.25)
        q02.adjust_contrast(1.5)
        q02_disp1 = q02.render_display()
        q02_after_bright = q02.measure("full")
        bf = band.measure("full")
        br = band.measure("band")
        band_stats = eng.stats()
        # memory profile attempt: jcmd not in JRE; ps RSS is authoritative here
        hot_times = sorted(x for x in rpc_times if x is not None)
        wall_sorted = sorted(wall_times)
        report = {
            "task": "ADR-03",
            "capturedAt": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "assets": {
                "jre": {"path": "构建/imagej/jre-21",
                        "version": "Temurin 21.0.13.1+2-LTS",
                        "source": "https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jre_aarch64_mac_hotspot_21.0.13.1_2.tar.gz",
                        "tarSha256": "848feb1906c7de79de4f8391636042193fbd46eff86e26299506c4656f62c260",
                        "archiveBytes": (BUILD / "OpenJDK21U-jre_aarch64_mac_hotspot_21.0.13.1_2.tar.gz").stat().st_size,
                        "extracted": dir_bytes(JRE)},
                "ijJar": {"path": "构建/imagej/ij-1.54p.jar",
                          "maven": "net.imagej:ij:1.54p",
                          "source": "https://repo1.maven.org/maven2/net/imagej/ij/1.54p/ij-1.54p.jar",
                          "sha1Official": "5a677e50910599433e65f4b5bb390e5cd1f794dd",
                          "sha1Computed": hashlib.sha1(JAR.read_bytes()).hexdigest(),
                          "sha256": sha256_file(JAR), "bytes": JAR.stat().st_size},
                "helper": {"classesPath": "构建/imagej/helper",
                           "sourcePath": "adapters/imagej/helper/ImageJHelper.java",
                           "sourceSha256": sha256_file(ROOT / "adapters/imagej/helper/ImageJHelper.java"),
                           "classes": dir_bytes(HELPER)},
                "licenses": {"ImageJ1": "public domain (net.imagej:ij:1.54p)",
                             "Temurin": "GPLv2 with Classpath Exception (binary JRE, unmodified)",
                             "Fiji": "not bundled/downloaded; external optional only"},
            },
            "helperPing": st.get("helper"),
            "coldStart": {
                "runs": cold_runs,
                "wallMs": [x["wallMs"] for x in cold_runs],
                "medianWallMs": round(statistics.median([x["wallMs"] for x in cold_runs]), 3),
                "engineStartupMs": [x["engineStartupMs"] for x in cold_runs],
            },
            "hotCalls": {
                "warmupOk": bool(warm.get("ok")),
                "count": 30,
                "rpcMsSorted": hot_times,
                "rpcMeanMs": round(statistics.mean(hot_times), 4) if hot_times else None,
                "rpcMedianMs": round(statistics.median(hot_times), 4) if hot_times else None,
                "rpcP95Ms": round(pct(hot_times, 95), 4) if hot_times else None,
                "rpcMaxMs": round(max(hot_times), 4) if hot_times else None,
                "wallMeanMs": round(statistics.mean(wall_sorted), 4),
                "wallMedianMs": round(statistics.median(wall_sorted), 4),
                "wallP95Ms": round(pct(wall_sorted, 95), 4),
                "wallMaxMs": round(max(wall_sorted), 4),
                "callCountBeforeTimed": calls_before,
                "callCountAfter": eng.call_count,
            },
            "memory": {
                "rssKbAfterPing": cold_runs[0]["rssKbAfterPing"],
                "rssKbAfterWarmup": rss_after_warmup,
                "rssKbAfterHotCalls": rss_after_hot,
                "heapOption": "-Xmx256m",
                "note": "RSS measured with ps -o rss= on the helper JVM process",
            },
            "actualImageJOutputs": {
                "q02Baseline": q02_last.get("row", {}).get("resultsTable"),
                "q02Values": q02_last.get("row", {}).get("values"),
                "q02AfterBrightnessMean": q02_after_bright.get("row", {}).get("mean"),
                "q02AfterBrightnessAreaUm2": q02_after_bright.get("row", {}).get("areaUm2"),
                "q02DisplayChanged": q02_disp0.get("displayHash") != q02_disp1.get("displayHash"),
                "q02RawHashAfterBrightness": q02_after_bright.get("row", {}).get("rawPixelHash"),
                "band01Full": bf.get("row", {}).get("resultsTable"),
                "band01Roi": br.get("row", {}).get("resultsTable"),
                "helperImageJVersion": band_stats.get("helper", {}).get("imagejVersion"),
            },
            "helperCallStats": {
                "callCount": band_stats.get("callCount"),
                "aliveBeforeClose": band_stats.get("alive"),
            },
        }
        eng.close()
        try:
            pg = subprocess.run(["pgrep", "-f", "ImageJHelper"], capture_output=True, text=True)
            residual = pg.stdout.strip().splitlines() if pg.stdout.strip() else []
        except Exception:
            residual = ["pgrep_unavailable"]
        report["residualHelperProcesses"] = residual
        Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                  encoding="utf-8")
        print("wrote", args.out)
        print("cold wall ms", report["coldStart"]["wallMs"],
              "hot rpc median ms", report["hotCalls"]["rpcMedianMs"],
              "hot rpc p95 ms", report["hotCalls"]["rpcP95Ms"],
              "rss kb", report["memory"], "residual", residual)
    finally:
        shutil.rmtree(str(work), ignore_errors=True)


if __name__ == "__main__":
    main()
