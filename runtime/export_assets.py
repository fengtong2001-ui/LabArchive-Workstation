"""Validate rendered PNG/PDF assets and publish them without overwrites.

PNG requires actual raster data. Offline SVG-to-PDF conversion requires explicit opt-in by the legacy helper.
"""
from __future__ import annotations

import base64
import math
import io
import os
import errno
import stat
import re
import struct
import zlib
from pathlib import Path
import xml.etree.ElementTree as ET


def _sanitize_stem(raw_name):
    cleaned = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', '-', str(raw_name or "prism-figure")).strip(" .-")
    cleaned = re.sub(r"\.{2,}", "_", cleaned)
    return cleaned.encode("utf-8")[:160].decode("utf-8", "ignore").rstrip(" .") or "prism-figure"


def _publish(directory, stem, suffix, data):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for n in range(1, 10001):
            name = stem + ("" if n == 1 else "-%d" % n) + suffix
            try:
                fp = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=fd)
            except FileExistsError:
                try:
                    existing = os.stat(name, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if stat.S_ISLNK(existing.st_mode):
                    raise OSError(errno.ELOOP, "拒绝导出到符号链接")
                continue
            identity = None
            try:
                with os.fdopen(fp, "wb") as stream:
                    identity = os.fstat(fp)
                    stream.write(data)
                    stream.flush()
                    try:
                        os.fsync(fp)
                    except OSError as exc:
                        if exc.errno not in (errno.EINVAL, errno.ENOTSUP):
                            raise
            except BaseException:
                try:
                    current = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if identity is not None and os.path.samestat(identity, current):
                        os.unlink(name, dir_fd=fd)
                except FileNotFoundError:
                    pass
                raise
            return directory / name
        raise FileExistsError(errno.EEXIST, "同名导出文件过多")
    finally:
        os.close(fd)


def _validate_png(data):
    try:
        from PIL import Image, ImageChops
        with Image.open(io.BytesIO(data), formats=["PNG"]) as image:
            image.verify()
        with Image.open(io.BytesIO(data)) as image:
            rgba = image.convert("RGBA")
            paper = Image.new("RGB", image.size, "white")
            rendered = paper.copy()
            rendered.paste(rgba, mask=rgba.getchannel("A"))
            if not ImageChops.difference(rendered, paper).getbbox():
                raise ValueError("PNG 为空白")
    except ImportError:
        from runtime.image_channels import _decode_png
        width, _, _, channels, bpc, rows = _decode_png(data)
        alpha = channels in (2, 4)
        stride = channels * bpc
        colors = stride - (bpc if alpha else 0)
        for row in rows:
            for pos in range(0, width * stride, stride):
                if alpha and not any(row[pos+colors:pos+stride]):
                    continue
                if row[pos:pos+colors] != b"\xff" * colors:
                    return
        raise ValueError("PNG 为空白")
    except (OSError, SyntaxError) as exc:
        raise ValueError("无法校验 PNG") from exc


def _png_chunk(ctype: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)


def inject_png_dpi(png_bytes: bytes, dpi: int) -> bytes:
    """Ensure PNG contains a pHYs chunk reflecting the requested DPI."""
    if not png_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("invalid PNG magic header")
    ppm = max(1, int(round(float(dpi) / 0.0254)))
    phys_data = struct.pack(">IIB", ppm, ppm, 1)
    phys_chunk = _png_chunk(b"pHYs", phys_data)
    out = bytearray(png_bytes[:8])
    pos = 8
    inserted = False
    while pos + 8 <= len(png_bytes):
        length = struct.unpack(">I", png_bytes[pos:pos + 4])[0]
        ctype = png_bytes[pos + 4:pos + 8]
        end = pos + 12 + length
        if end > len(png_bytes):
            break
        if ctype == b"pHYs":
            if not inserted:
                out.extend(phys_chunk)
                inserted = True
        else:
            out.extend(png_bytes[pos:end])
            if ctype == b"IHDR" and not inserted:
                out.extend(phys_chunk)
                inserted = True
        pos = end
    return bytes(out)


def png_dimensions(png_bytes: bytes):
    if len(png_bytes) < 24 or not png_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("invalid PNG")
    return struct.unpack(">II", png_bytes[16:24])


def _svg_viewbox(svg_text: str):
    m = re.search(r'viewBox\s*=\s*"([^"]+)"', svg_text or "")
    if m:
        parts = [float(x) for x in re.split(r"[\s,]+", m.group(1).strip()) if x]
        if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
            return parts[0], parts[1], parts[2], parts[3]
    wm = re.search(r'\bwidth\s*=\s*"([0-9.]+)', svg_text or "")
    hm = re.search(r'\bheight\s*=\s*"([0-9.]+)', svg_text or "")
    w = float(wm.group(1)) if wm else 600.0
    h = float(hm.group(1)) if hm else 420.0
    return 0.0, 0.0, max(1.0, w), max(1.0, h)


def compute_target_px(svg_text: str, width_mm: float = 85.0, dpi: int = 300):
    _vx, _vy, vw, vh = _svg_viewbox(svg_text)
    dpi_val = 600 if int(dpi) >= 450 else 300
    wm = max(20.0, min(420.0, float(width_mm or 85.0)))
    w_px = max(64, int(round(wm / 25.4 * dpi_val)))
    h_px = max(64, int(round(w_px * (vh / max(1.0, vw)))))
    return w_px, h_px, dpi_val


def _parse_hex_rgb(color: str):
    if not color or color in ("none", "transparent"):
        return None
    c = color.strip().lower()
    if c in ("white", "#fff"):
        return (1.0, 1.0, 1.0)
    if c in ("black", "#000", "currentcolor"):
        return (0.09, 0.13, 0.2)
    m = re.match(r"^#([0-9a-f]{6})$", c)
    if m:
        hx = m.group(1)
        return (int(hx[0:2], 16) / 255.0, int(hx[2:4], 16) / 255.0, int(hx[4:6], 16) / 255.0)
    m3 = re.match(r"^#([0-9a-f]{3})$", c)
    if m3:
        hx = m3.group(1)
        return (int(hx[0] * 2, 16) / 255.0, int(hx[1] * 2, 16) / 255.0, int(hx[2] * 2, 16) / 255.0)
    return (0.2, 0.25, 0.33)


def svg_to_vector_pdf(svg_text: str, width_mm: float = 85.0) -> bytes:
    """Minimal pure-stdlib vector PDF renderer for SVG primitives (fallback for headless)."""
    vx, vy, vw, vh = _svg_viewbox(svg_text)
    wm = max(20.0, min(420.0, float(width_mm or 85.0)))
    pt_w = wm * 72.0 / 25.4
    pt_h = pt_w * (vh / max(1.0, vw))
    sx = pt_w / max(1.0, vw)
    sy = pt_h / max(1.0, vh)

    def tx(x):
        return (float(x) - vx) * sx

    def ty(y):
        return pt_h - (float(y) - vy) * sy

    ops = ["1 1 1 rg 0 0 %.3f %.3f re f" % (pt_w, pt_h)]
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError:
        root = None

    if root is not None:
        for el in root.iter():
            tag = el.tag.split("}")[-1]
            fill = _parse_hex_rgb(el.attrib.get("fill", ""))
            stroke = _parse_hex_rgb(el.attrib.get("stroke", ""))
            sw = float(el.attrib.get("stroke-width", "1") or 1) * sx
            if tag == "rect":
                try:
                    x = tx(el.attrib.get("x", 0))
                    w = float(el.attrib.get("width", 0)) * sx
                    h = float(el.attrib.get("height", 0)) * sy
                    y = ty(el.attrib.get("y", 0)) - h
                    if fill:
                        ops.append("%.3f %.3f %.3f rg %.3f %.3f %.3f %.3f re f" % (fill[0], fill[1], fill[2], x, y, w, h))
                    if stroke and sw > 0:
                        ops.append("%.3f w %.3f %.3f %.3f RG %.3f %.3f %.3f %.3f re S" % (sw, stroke[0], stroke[1], stroke[2], x, y, w, h))
                except ValueError:
                    pass
            elif tag == "line":
                try:
                    x1, y1 = tx(el.attrib.get("x1", 0)), ty(el.attrib.get("y1", 0))
                    x2, y2 = tx(el.attrib.get("x2", 0)), ty(el.attrib.get("y2", 0))
                    if stroke and sw > 0:
                        ops.append("%.3f w %.3f %.3f %.3f RG %.3f %.3f m %.3f %.3f l S" % (sw, stroke[0], stroke[1], stroke[2], x1, y1, x2, y2))
                except ValueError:
                    pass
            elif tag == "circle":
                try:
                    cx, cy = tx(el.attrib.get("cx", 0)), ty(el.attrib.get("cy", 0))
                    r = float(el.attrib.get("r", 2)) * sx
                    k = r * 0.55228475
                    path = ("%.3f %.3f m %.3f %.3f %.3f %.3f %.3f %.3f c "
                            "%.3f %.3f %.3f %.3f %.3f %.3f c "
                            "%.3f %.3f %.3f %.3f %.3f %.3f c "
                            "%.3f %.3f %.3f %.3f %.3f %.3f c" % (
                                cx + r, cy, cx + r, cy + k, cx + k, cy + r, cx, cy + r,
                                cx - k, cy + r, cx - r, cy + k, cx - r, cy,
                                cx - r, cy - k, cx - k, cy - r, cx, cy - r,
                                cx + k, cy - r, cx + r, cy - k, cx + r, cy))
                    if fill:
                        ops.append("%.3f %.3f %.3f rg %s f" % (fill[0], fill[1], fill[2], path))
                    if stroke and sw > 0:
                        ops.append("%.3f w %.3f %.3f %.3f RG %s S" % (sw, stroke[0], stroke[1], stroke[2], path))
                except ValueError:
                    pass

    stream = ("\n".join(ops) + "\n").encode("ascii", errors="ignore")
    objs = [
        b"1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n",
        b"2 0 obj<</Type/Pages/Count 1/Kids[3 0 R]>>endobj\n",
        ("3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 %.3f %.3f]/Contents 4 0 R>>endobj\n" % (pt_w, pt_h)).encode("ascii"),
        ("4 0 obj<</Length %d>>stream\n" % len(stream)).encode("ascii") + stream + b"endstream\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(("xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)).encode("ascii"))
    for off in offsets[1:]:
        out.extend(("%010d 00000 n \n" % off).encode("ascii"))
    out.extend(("trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref_pos)).encode("ascii"))
    return bytes(out)


def save_export_asset(exports_dir: Path, fmt: str, name: str, dpi: int = 300,
                      width_mm: float = 85.0, svg_text: str = "", data_base64: str = "",
                      *, allow_offline_pdf: bool = False):
    fmt_clean = str(fmt or "png").lower()
    if fmt_clean not in ("png", "pdf"):
        raise ValueError("不支持的导出格式：" + fmt_clean)
    dpi_val = 600 if int(dpi or 300) >= 450 else 300
    w_px, h_px, dpi_val = compute_target_px(svg_text, width_mm, dpi_val)
    base = _sanitize_stem(name)
    if fmt_clean == "png":
        stem = "%s-%ddpi" % (base, dpi_val)
        if data_base64:
            raw = data_base64.split(",", 1)[1] if data_base64.startswith("data:") and "," in data_base64 else data_base64
            decoded = base64.b64decode(raw, validate=True)
            _validate_png(decoded)
            png_bytes = inject_png_dpi(decoded, dpi_val)
            w_px, h_px = png_dimensions(png_bytes)
        else:
            raise ValueError("缺少 PNG 图像")
        out_path = _publish(exports_dir, stem, ".png", png_bytes)
        return {
            "savedPath": "exports/" + out_path.name,
            "fileName": out_path.name,
            "format": "png",
            "dpi": dpi_val,
            "widthPx": int(w_px),
            "heightPx": int(h_px),
            "bytes": len(png_bytes),
        }
    else:
        if data_base64:
            raw = data_base64.split(",", 1)[1] if data_base64.startswith("data:") and "," in data_base64 else data_base64
            try:
                pdf_bytes = base64.b64decode(raw, validate=True)
            except ValueError as exc:
                raise ValueError("pdf_export_failed · PDF 数据编码无效") from exc
        elif allow_offline_pdf:
            pdf_bytes = svg_to_vector_pdf(svg_text, width_mm)
        else:
            raise ValueError("pdf_export_failed · 缺少原生 PDF 数据")
        match = re.search(rb"startxref\s+(\d+)\s+%%EOF\s*\Z", pdf_bytes)
        if not (pdf_bytes.startswith(b"%PDF-") and match and
                re.match(rb"(xref\s|\d+\s+\d+\s+obj\b)", pdf_bytes[int(match[1]):]) and
                b"/Root" in pdf_bytes and b"endobj" in pdf_bytes and b"endstream" in pdf_bytes):
            raise ValueError("pdf_export_failed · PDF 文件不完整")
        out_path = _publish(exports_dir, base, ".pdf", pdf_bytes)
        return {
            "savedPath": "exports/" + out_path.name,
            "fileName": out_path.name,
            "format": "pdf",
            "dpi": dpi_val,
            "widthMm": float(width_mm or 85.0),
            "bytes": len(pdf_bytes),
        }
