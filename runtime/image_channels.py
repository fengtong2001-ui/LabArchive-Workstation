"""Offline, original-preserving conversion of color images to 8-bit ImageJ input.

PNG decoding/encoding uses only the Python standard library. Other color formats
are decoded by the macOS system ``sips`` tool into a temporary PNG first.
"""
from __future__ import annotations

import hashlib
import os
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path


class ImageConversionError(ValueError):
    def __init__(self, reason, message, details=None):
        super().__init__(message)
        self.reason = reason
        self.details = details or {}


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else (b if pb <= pc else c)


try:
    import io
    import numpy as np
    from PIL import Image
except ImportError:
    Image = None


def _fast_gray(raw):
    if Image is None:
        return None
    try:
        with Image.open(io.BytesIO(raw)) as im:
            if im.mode not in ("L", "I;16", "I;16B") or im.width * im.height > 100_000_000:
                return None
            bpc = 1 if im.mode == "L" else 2
            buf = np.asarray(im, dtype="u1" if bpc == 1 else ">u2").tobytes()
            stride = im.width * bpc
            return im.width, im.height, bpc*8, 1, bpc, [buf[i:i+stride] for i in range(0,len(buf),stride)]
    except (OSError, ValueError):
        return None


def _decode_png(data):
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ImageConversionError("invalid_png", "Input is not a PNG image")
    offset = 8
    chunks = []
    ihdr = None
    while offset + 12 <= len(data):
        size = struct.unpack_from(">I", data, offset)[0]
        name = data[offset + 4:offset + 8]
        start, end = offset + 8, offset + 8 + size
        if end + 4 > len(data):
            raise ImageConversionError("invalid_png", "Truncated PNG chunk")
        payload = data[start:end]
        if name == b"IHDR":
            if size != 13:
                raise ImageConversionError("invalid_png", "Invalid PNG header")
            ihdr = struct.unpack(">IIBBBBB", payload)
        elif name == b"IDAT":
            chunks.append(payload)
        elif name == b"IEND":
            break
        offset = end + 4
    if not ihdr:
        raise ImageConversionError("invalid_png", "PNG has no IHDR")
    width, height, depth, color_type, compression, filtering, interlace = ihdr
    if width < 1 or height < 1 or width * height > 100_000_000:
        raise ImageConversionError("image_dimensions", "Image dimensions are invalid or too large",
                                  {"width": width, "height": height})
    if depth not in (8, 16) or color_type not in (0, 2, 4, 6) or interlace != 0:
        raise ImageConversionError("unsupported_png", "PNG must be non-interlaced 8/16-bit grayscale/RGB/RGBA",
                                  {"bitDepth": depth, "colorType": color_type,
                                   "interlace": interlace})
    if color_type == 0:
        gray = _fast_gray(data)
        if gray:
            return gray
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
    bpc = depth // 8
    bpp = channels * bpc
    stride = width * bpp
    try:
        raw = zlib.decompress(b"".join(chunks))
    except zlib.error as exc:
        raise ImageConversionError("invalid_png", "PNG IDAT decompression failed", {"error": str(exc)})
    if len(raw) != height * (stride + 1):
        raise ImageConversionError("invalid_png", "PNG scanline size does not match its header")
    rows = []
    cursor = 0
    prior = bytearray(stride)
    for _ in range(height):
        method = raw[cursor]
        scan = bytearray(raw[cursor + 1:cursor + 1 + stride])
        cursor += stride + 1
        if method > 4:
            raise ImageConversionError("unsupported_png_filter", "Unsupported PNG filter")
        for i in range(stride):
            left = scan[i - bpp] if i >= bpp else 0
            up = prior[i]
            upper_left = prior[i - bpp] if i >= bpp else 0
            if method == 1:
                scan[i] = (scan[i] + left) & 255
            elif method == 2:
                scan[i] = (scan[i] + up) & 255
            elif method == 3:
                scan[i] = (scan[i] + ((left + up) // 2)) & 255
            elif method == 4:
                scan[i] = (scan[i] + _paeth(left, up, upper_left)) & 255
        rows.append(scan)
        prior = scan
    return width, height, depth, channels, bpc, rows


def _png_gray(width, height, pixels):
    raw = b"".join(b"\0" + pixels[y * width:(y + 1) * width] for y in range(height))
    def chunk(name, payload):
        return (struct.pack(">I", len(payload)) + name + payload +
                struct.pack(">I", zlib.crc32(name + payload) & 0xffffffff))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _png_gray_depth(width, height, pixels, depth):
    if depth == 8:
        return _png_gray(width, height, pixels)
    if depth != 16 or len(pixels) != width * height * 2:
        raise ImageConversionError("unsupported_png", "Threshold crop supports 8/16-bit grayscale pixels")
    raw = b"".join(b"\0" + pixels[y * width * 2:(y + 1) * width * 2] for y in range(height))
    def chunk(name, payload):
        return (struct.pack(">I", len(payload)) + name + payload +
                struct.pack(">I", zlib.crc32(name + payload) & 0xffffffff))
    ihdr = struct.pack(">IIBBBBB", width, height, 16, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def _point_in_polygon(x, y, points):
    inside = False
    j = len(points) - 1
    for i, (xi, yi) in enumerate(points):
        xj, yj = points[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def threshold_crop_png(path, roi, low, high):
    """Return an ImageJ-ready PNG crop with pixels outside a ROI masked out.

    The caller runs ImageJ1 ``threshold`` on this temporary in-memory crop. This
    keeps threshold-positive percentages scoped to the measured rectangle,
    ellipse, or polygon while leaving the source and its selected channel alone.
    """
    source = Path(path)
    temp_dir = None
    try:
        raw = source.read_bytes()
        gray = _fast_gray(raw)
        if gray is None and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            if not os.path.exists("/usr/bin/sips"):
                raise ImageConversionError("sips_unavailable", "ROI threshold needs /usr/bin/sips for this format")
            temp_dir = tempfile.mkdtemp(prefix="labarchive-threshold-crop-")
            decoded_path = os.path.join(temp_dir, "decoded.png")
            proc = subprocess.run(["/usr/bin/sips", "-s", "format", "png", str(source), "--out", decoded_path],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
            if proc.returncode != 0:
                raise ImageConversionError("image_decode_failed", "sips could not decode the ROI source",
                                           {"stderr": proc.stderr[-1000:]})
            raw = Path(decoded_path).read_bytes()
        decoded = gray or _decode_png(raw)
        width, height, depth, channels, bpc, rows = decoded
        if channels not in (1, 2):
            raise ImageConversionError("threshold_requires_gray", "ROI threshold input must be a selected grayscale channel")
        kind = roi.get("kind", "rectangle")
        x0, y0, crop_w, crop_h = [int(v) for v in roi.get("rect", [roi.get("x", 0), roi.get("y", 0),
                                                                       roi.get("width", width), roi.get("height", height)])]
        x0, y0 = max(0, x0), max(0, y0)
        x1, y1 = min(width, x0 + crop_w), min(height, y0 + crop_h)
        crop_w, crop_h = x1 - x0, y1 - y0
        if crop_w < 1 or crop_h < 1:
            raise ImageConversionError("invalid_roi", "ROI crop is empty")
        points = roi.get("points") or list(zip(roi.get("xpoints", []), roi.get("ypoints", [])))
        if kind == "polygon" and len(points) < 3:
            raise ImageConversionError("invalid_roi", "Polygon threshold requires at least 3 points")
        max_value = 255 if depth == 8 else 65535
        low_value, high_value = float(low), float(high)
        if low_value <= 0 and high_value >= max_value:
            outside_value = None
        elif low_value <= 0:
            outside_value = max_value
        else:
            outside_value = 0
        if Image is not None and kind == "rectangle" and channels == 1:
            arr = np.frombuffer(b"".join(rows), dtype="u1" if depth == 8 else ">u2").reshape(height,width)
            out = io.BytesIO()
            Image.fromarray(arr[y0:y1,x0:x1].astype(np.uint8 if depth == 8 else np.uint16)).save(out, format="PNG", compress_level=1)
            return out.getvalue()
        values = bytearray()
        for cy in range(crop_h):
            row = rows[y0 + cy]
            for cx in range(crop_w):
                gx, gy = x0 + cx, y0 + cy
                base = gx * channels * bpc
                value = row[base] if bpc == 1 else (row[base] << 8) | row[base + 1]
                inside = True
                if kind in ("ellipse", "oval"):
                    rx, ry = crop_w / 2.0, crop_h / 2.0
                    inside = ((cx + 0.5 - rx) / rx) ** 2 + ((cy + 0.5 - ry) / ry) ** 2 <= 1.0
                elif kind == "polygon":
                    inside = _point_in_polygon(gx + 0.5, gy + 0.5, points)
                if not inside and outside_value is not None:
                    value = outside_value
                if bpc == 1:
                    values.append(int(value))
                else:
                    values.extend(struct.pack(">H", int(value)))
        return _png_gray_depth(crop_w, crop_h, bytes(values), depth)
    finally:
        if temp_dir:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)


def _channel_pixels(decoded, channel):
    width, height, depth, channels, bpc, rows = decoded
    if channel not in ("gray", "r", "g", "b"):
        raise ImageConversionError("invalid_channel", "Channel must be gray, r, g or b")
    out = bytearray(width * height)
    if channels == 1 and depth == 8 and channel == "gray":
        return width, height, b"".join(rows)
    if channels in (1, 2):
        if channel != "gray":
            raise ImageConversionError("channel_unavailable", "RGB channels are unavailable in grayscale images",
                                      {"channel": channel})
        out = bytearray(width * height)
        for y, row in enumerate(rows):
            for x in range(width):
                base = x * channels * bpc
                value = row[base] if bpc == 1 else (row[base] << 8) | row[base + 1]
                if bpc == 2:
                    value = value / 257.0
                out[y * width + x] = min(255, max(0, int(value + 0.5)))
        return width, height, bytes(out)
    channel_index = {"r": 0, "g": 1, "b": 2}
    for y, row in enumerate(rows):
        for x in range(width):
            base = x * channels * bpc
            vals = []
            for c in range(3):
                value = row[base + c * bpc] if bpc == 1 else (row[base + c * bpc] << 8) | row[base + c * bpc + 1]
                vals.append(value / 257.0 if depth == 16 else value)
            if channel == "gray":
                value = 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]
                out[y * width + x] = min(255, max(0, int(value + 0.5)))
            else:
                out[y * width + x] = min(255, max(0, int(vals[channel_index[channel]] + 0.5)))
    return width, height, bytes(out)


def prepare_image(path, channel="gray"):
    """Return temp PNG path and provenance; the source path is only read.

    ``gray`` uses a Rec.709 luma conversion. R/G/B retain the selected 8-bit
    channel values; 16-bit inputs are reduced to 8-bit and report that loss.
    """
    source = Path(path)
    original = source.read_bytes()
    source_sha = hashlib.sha256(original).hexdigest()
    if channel not in ("gray", "r", "g", "b"):
        raise ImageConversionError("invalid_channel", "Channel must be gray, r, g or b")
    decoded = None
    if channel == "gray" and source.suffix.lower() in (".tif", ".tiff"):
        gray = _fast_gray(original)
        if gray:
            return str(source), {"originalSha256": source_sha, "channel": channel,
                                 "convertedWidth": gray[0], "convertedHeight": gray[1],
                                 "convertedBitDepth": gray[2], "conversion": "none",
                                 "precisionLimit": "original grayscale pixels passed to ImageJ1 unchanged",
                                 "temporaryDirectory": None, "alreadyGrayscale": True}
    converter = "python-png"
    if original.startswith(b"\x89PNG\r\n\x1a\n"):
        try:
            decoded = _decode_png(original)
        except ImageConversionError as exc:
            if exc.reason not in ("unsupported_png",):
                raise
        if decoded and decoded[3] in (1, 2) and channel == "gray":
            return str(source), {"originalSha256": source_sha, "channel": channel,
                                 "convertedWidth": decoded[0], "convertedHeight": decoded[1],
                                 "convertedBitDepth": decoded[2], "conversion": "none",
                                 "precisionLimit": "original grayscale pixels passed to ImageJ1 unchanged",
                                 "temporaryDirectory": None, "alreadyGrayscale": True}
    if decoded is None:
        if not os.path.exists("/usr/bin/sips"):
            raise ImageConversionError("sips_unavailable", "Color conversion needs macOS /usr/bin/sips")
        temp_dir = tempfile.mkdtemp(prefix="labarchive-image-channel-")
        converted = os.path.join(temp_dir, "decoded.png")
        try:
            proc = subprocess.run(["/usr/bin/sips", "-s", "format", "png", str(source), "--out", converted],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ImageConversionError("image_decode_failed", "sips could not decode this image",
                                      {"error": str(exc)})
        if proc.returncode != 0:
            raise ImageConversionError("image_decode_failed", "sips could not decode this image",
                                      {"stderr": proc.stderr[-1000:]})
        try:
            decoded = _decode_png(Path(converted).read_bytes())
        except Exception:
            try:
                os.unlink(converted)
                os.rmdir(temp_dir)
            except OSError:
                pass
            raise
        converter = "macOS-sips"
        if decoded[3] in (1, 2) and channel == "gray":
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)
            return str(source), {"originalSha256": source_sha, "channel": channel,
                                 "convertedWidth": decoded[0], "convertedHeight": decoded[1],
                                 "convertedBitDepth": decoded[2], "conversion": "none",
                                 "precisionLimit": "original grayscale pixels passed to ImageJ1 unchanged",
                                 "temporaryDirectory": None, "alreadyGrayscale": True}
        decoded_temp_dir = temp_dir
    try:
        width, height, pixels = _channel_pixels(decoded, channel)
    finally:
        if 'decoded_temp_dir' in locals():
            import shutil
            shutil.rmtree(decoded_temp_dir, ignore_errors=True)
    temp_dir = tempfile.mkdtemp(prefix="labarchive-imagej-channel-")
    output = os.path.join(temp_dir, "imagej-gray-8bit.png")
    Path(output).write_bytes(_png_gray(width, height, pixels))
    if channel == "gray":
        precision = "Rec.709 luma from decoded RGB samples rounded to 8-bit"
    elif source.suffix.lower() in (".jpg", ".jpeg"):
        precision = "JPEG lossy decode followed by sips 8-bit channel conversion"
    elif decoded[2] == 16:
        precision = "16-bit source samples quantized to 8-bit channel values"
    elif converter == "python-png":
        precision = "PNG RGB/RGBA 8-bit selected channel extracted exactly"
    else:
        precision = "sips color decode followed by 8-bit selected channel extraction"
    return output, {"originalSha256": source_sha, "channel": channel, "pixels8": pixels, "fromOpen": True,
                    "convertedWidth": width, "convertedHeight": height,
                    "convertedBitDepth": 8, "conversion": converter,
                    "precisionLimit": precision, "temporaryDirectory": temp_dir}


def prepare_image_8bit(path, channel="gray"):
    """Create a selected-channel 8-bit PNG for a rotated derived ImageJ image.

    The original is read only. Extraction/rounding happens before spatial
    interpolation so the rotation operates on exactly the quantification
    channel that the profile engine will analyze.
    """
    source = Path(path)
    if channel not in ("gray", "r", "g", "b"):
        raise ImageConversionError("invalid_channel", "Channel must be gray, r, g or b")
    source_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    decoded_temp = None
    output_dir = None
    try:
        raw = source.read_bytes()
        gray = _fast_gray(raw) if channel == "gray" else None
        if gray:
            decoded = gray
            converter = "Pillow"
        elif raw.startswith(b"\x89PNG\r\n\x1a\n"):
            decoded = _decode_png(raw)
            converter = "python-png"
        else:
            if not os.path.exists("/usr/bin/sips"):
                raise ImageConversionError("sips_unavailable", "Image conversion needs macOS /usr/bin/sips")
            decoded_temp = tempfile.mkdtemp(prefix="labarchive-rotate-decode-")
            decoded_path = os.path.join(decoded_temp, "decoded.png")
            proc = subprocess.run(["/usr/bin/sips", "-s", "format", "png", str(source), "--out", decoded_path],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=90)
            if proc.returncode != 0:
                raise ImageConversionError("image_decode_failed", "sips could not decode this image",
                                           {"stderr": proc.stderr[-1000:]})
            decoded = _decode_png(Path(decoded_path).read_bytes())
            converter = "macOS-sips+python-channel"
        width, height, pixels = _channel_pixels(decoded, channel)
        output_dir = tempfile.mkdtemp(prefix="labarchive-imagej-rotatable-")
        output = os.path.join(output_dir, "selected-channel-8bit.png")
        Path(output).write_bytes(_png_gray(width, height, pixels))
        if channel == "gray" and decoded[2] == 16:
            precision = "16-bit grayscale converted to 8-bit values by round(sample/257) before rotation"
        elif channel == "gray" and decoded[3] in (3, 4):
            precision = "Rec.709 grayscale converted to 8-bit before rotation"
        elif decoded[2] == 16:
            precision = "selected 16-bit channel converted to 8-bit by round(sample/257) before rotation"
        else:
            precision = "selected 8-bit channel extracted before rotation"
        return output, {"originalSha256": source_sha, "channel": channel, "pixels8": pixels,
                        "convertedWidth": width, "convertedHeight": height,
                        "convertedBitDepth": 8, "conversion": converter,
                        "precisionLimit": precision, "temporaryDirectory": output_dir}
    except Exception:
        if output_dir:
            import shutil
            shutil.rmtree(output_dir, ignore_errors=True)
        raise
    finally:
        if decoded_temp:
            import shutil
            shutil.rmtree(decoded_temp, ignore_errors=True)


def dispose_prepared(prepared):
    if prepared and prepared.get("temporaryDirectory"):
        import shutil
        shutil.rmtree(prepared["temporaryDirectory"], ignore_errors=True)


__all__ = ["ImageConversionError", "prepare_image", "prepare_image_8bit", "dispose_prepared", "threshold_crop_png"]
