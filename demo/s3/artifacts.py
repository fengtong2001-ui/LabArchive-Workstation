"""Synthetic S3 event-table fixture writer (DEMO-03 integration layer, stdlib only).

Builds deterministic FCS3.0 FLOAT32 bytes in memory and writes them plus an
internal flowjo.workspace.v1 manifest only inside the caller's fresh workdir.
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

S3_EVENTS = [
    [0.0, 0.0, 1.0, 1.0],
    [1.0, 1.0, 2.0, 1.0],
    [2.0, 1.0, 3.0, 1.0],
    [3.0, 2.0, 4.0, 2.0],
    [4.0, 0.0, 5.0, 2.0],
    [5.0, 2.0, 99.0, 1.0],
    [6.0, 1.0, 6.0, 2.0],
    [7.0, 3.0, 7.0, 2.0],
]
S3_CHANNELS = ["x", "y", "score", "group"]
S3_LABELS = {"x": "X channel", "y": "Y channel", "score": "signal intensity",
             "group": "group code"}
S3_RANGES = {"x": 1024.0, "y": 1024.0, "score": 1024.0, "group": 2.0}
S3_WORKSPACE_ID = "ws-demo03-s3"
S3_SAMPLE_ID = "sample-0001"
S3_LOCATOR = "samples/s3-events.fcs"


def sha256_bytes(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def build_s3_fcs(events=None, channels=None):
    events = S3_EVENTS if events is None else events
    channels = S3_CHANNELS if channels is None else channels
    version = "FCS3.0"
    data_type = "F"
    mode = "L"
    byteord = "1,2,3,4"
    event_count = len(events)
    param_count = len(channels)
    data = bytearray()
    for row in events:
        for value in row:
            data.extend(struct.pack("<f", float(value)))
    kws = [("$TOT", str(event_count)), ("$PAR", str(param_count)),
           ("$DATATYPE", data_type), ("$MODE", mode), ("$BYTEORD", byteord),
           ("CYT", "DEMO-03 synthetic S3 event table")]
    for i, channel in enumerate(channels, 1):
        kws.append(("$P%dN" % i, channel))
        kws.append(("$P%dS" % i, S3_LABELS.get(channel, channel)))
        kws.append(("$P%dR" % i, "%g" % S3_RANGES.get(channel, 1024.0)))
    delim = "/"

    def esc(value):
        return str(value).replace(delim, delim + delim)

    tokens = []
    for key, value in kws:
        tokens.extend([esc(key), esc(value)])
    text_bytes = (delim + delim.join(tokens) + delim).encode("utf-8")
    text_start = 256
    text_end = text_start + len(text_bytes) - 1
    data_start = text_end + 1
    data_end = data_start + len(data) - 1
    header = version.ljust(10)[:10].encode("ascii")
    for n in (text_start, text_end, data_start, data_end, 0, 0):
        header += ("%-8d" % n).encode("ascii")
    assert len(header) == 58
    out = header + b" " * (text_start - len(header)) + text_bytes + bytes(data)
    return bytes(out)


def build_s3_manifest(fcs_bytes=None, events=None, channels=None):
    raw = build_s3_fcs(events, channels) if fcs_bytes is None else bytes(fcs_bytes)
    return {
        "schema": "flowjo.workspace.v1",
        "workspaceId": S3_WORKSPACE_ID,
        "name": "DEMO-03 synthetic S3 workspace (internal schema)",
        "samples": [{
            "sampleId": S3_SAMPLE_ID,
            "name": "s3-events.fcs",
            "locator": S3_LOCATOR,
            "sha256": sha256_bytes(raw),
        }],
        "references": [],
    }


def write_s3_fixture(root):
    base = Path(root)
    base.mkdir(parents=True, exist_ok=True)
    dest = base / "synthetic"
    dest.mkdir(parents=True, exist_ok=True)
    fcs_path = dest / "s3-events.fcs"
    manifest_path = dest / "s3-workspace.json"
    raw = build_s3_fcs()
    manifest = build_s3_manifest(raw)
    fcs_path.write_bytes(raw)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    return {
        "fcsRelPath": "synthetic/s3-events.fcs",
        "manifestRelPath": "synthetic/s3-workspace.json",
        "fcsSha256": sha256_bytes(raw),
        "fcsBytes": len(raw),
        "manifest": manifest,
        "locator": S3_LOCATOR,
        "sampleId": S3_SAMPLE_ID,
    }
