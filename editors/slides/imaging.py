"""Deterministic tiny PNG rendering and graph summary for slides charts (stdlib only).

Scientific chart snapshots arrive as plain prism.graph.v1 dictionaries from the
caller (no cross-editor imports).  This module extracts the plain series/analysis
subset and renders a small 8-bit RGB PNG with zlib/struct so dynamic chart refresh
and frozen snapshots can be compared by content hash without GUI or third-party
imaging libraries.
"""
from __future__ import annotations

import base64
import hashlib
import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def encode_png(width, height, pixels):
    raw = bytearray()
    for row in pixels:
        raw.append(0)
        for (r, g, b) in row:
            raw.extend((r & 255, g & 255, b & 255))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (PNG_SIGNATURE + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(bytes(raw), 9))
            + _chunk(b"IEND", b""))


def png_info(data):
    if not isinstance(data, (bytes, bytearray)) or not bytes(data).startswith(PNG_SIGNATURE):
        raise ValueError("not a PNG")
    if len(data) < 33:
        raise ValueError("truncated PNG")
    width, height = struct.unpack(">II", bytes(data)[16:24])
    return {"width": width, "height": height,
            "sha256": hashlib.sha256(bytes(data)).hexdigest(), "bytes": len(data)}


def _hex_rgb(color):
    text = str(color or "#195BBD").lstrip("#")
    if len(text) != 6:
        return (25, 91, 189)
    try:
        return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return (25, 91, 189)


def extract_graph_summary(graph):
    """Plain subset of a prism.graph.v1 dictionary for slide chart bindings."""
    if not isinstance(graph, dict) or graph.get("schema") != "prism.graph.v1":
        raise ValueError("chart binding must carry a prism.graph.v1 object")
    series = []
    for item in graph.get("series") or []:
        if not isinstance(item, dict):
            raise ValueError("graph series must be objects")
        points = []
        plotted_vals = []
        for pt in item.get("points") or []:
            if not isinstance(pt, dict):
                continue
            value = pt.get("value")
            plotted = bool(pt.get("plotted")) and isinstance(value, (int, float)) and not isinstance(value, bool)
            points.append({"row": pt.get("row"), "value": value,
                           "state": pt.get("state"), "plotted": plotted})
            if plotted:
                plotted_vals.append(float(value))
        mean = (sum(plotted_vals) / len(plotted_vals)) if plotted_vals else None
        series.append({"seriesId": item.get("seriesId"), "name": item.get("name"),
                       "style": dict(item.get("style") or {}), "points": points,
                       "mean": mean})
    return {"schema": "prism.graph.v1",
            "resultVersion": graph.get("resultVersion"),
            "inputDigest": graph.get("inputDigest"),
            "dataVersion": graph.get("dataVersion"),
            "series": series,
            "analysisSummary": dict(graph.get("analysisSummary") or {})}


def render_graph_png(graph):
    """Render bar/point summary + version/digest fingerprint stripe (deterministic)."""
    summary = extract_graph_summary(graph)
    width, height = 120, 80
    white = (255, 255, 255)
    pixels = [[white for _ in range(width)] for _ in range(height)]
    for x in range(6, width - 4):
        pixels[height - 7][x] = (60, 60, 60)
    for y in range(6, height - 6):
        pixels[y][6] = (60, 60, 60)
    series = summary["series"]
    vals = []
    for s in series:
        for pt in s["points"]:
            if pt["plotted"] and isinstance(pt["value"], (int, float)):
                vals.append(float(pt["value"]))
    if vals:
        low, high = min(vals), max(vals)
        if high == low:
            high = low + 1.0
    else:
        low, high = 0.0, 1.0
    plot_w = width - 16
    plot_h = height - 18
    n = max(1, len(series))
    for si, s in enumerate(series):
        color = _hex_rgb(s["style"].get("color"))
        if s["mean"] is not None:
            frac = (float(s["mean"]) - low) / (high - low)
            bar_h = max(1, int(round(frac * (plot_h - 2))))
            x0 = 8 + int(si * plot_w / n) + 4
            x1 = 8 + int((si + 1) * plot_w / n) - 4
            for y in range(height - 8 - bar_h, height - 8):
                for x in range(max(7, x0), min(width - 5, max(x0 + 1, x1))):
                    pixels[y][x] = color
        for pi, pt in enumerate(s["points"]):
            if not pt["plotted"] or not isinstance(pt["value"], (int, float)):
                continue
            frac = (float(pt["value"]) - low) / (high - low)
            y = int(round(height - 8 - frac * (plot_h - 2)))
            x = min(width - 6, max(8, 10 + si * 18 + pi * 5))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if 0 <= y + dy < height and 0 <= x + dx < width:
                        pixels[y + dy][x + dx] = color
    token = (str(summary.get("resultVersion")) + "|" + str(summary.get("inputDigest"))
             + "|" + str([s.get("mean") for s in series])).encode("utf-8")
    digest = hashlib.sha256(token).digest()
    for i in range(14):
        bit = digest[i % len(digest)]
        for j in range(3):
            pixels[2 + j][width - 16 + (i % 14)] = (bit, (bit * 3) % 256, (bit * 7) % 256)
    return encode_png(width, height, pixels)


def b64(data):
    return base64.b64encode(bytes(data)).decode("ascii")


def unb64(text):
    return base64.b64decode(text.encode("ascii"))
