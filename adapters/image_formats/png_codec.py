"""Minimal deterministic PNG codec for grayscale 8-bit/16-bit images (stdlib only).

Reads non-interlaced grayscale PNGs (color type 0, bit depth 8 or 16, filters 0-4)
and writes deterministic grayscale PNGs (filter 0, fixed zlib level, no timestamp
chunks).  It never touches disk and deliberately rejects RGB/RGBA/palette/indexed/
interlaced/other bit-depth images explicitly rather than silently converting them.
"""
from __future__ import annotations

import hashlib
import struct
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_PIXELS = 16_000_000


class AdapterError(Exception):
    def __init__(self, code, message, reason=None, details=None,
                 recoverable=False, actions=("none",)):
        super().__init__(message)
        self.code = code
        self.message = message
        self.reason = reason or code
        self.details = dict(details or {})
        self.recoverable = bool(recoverable)
        self.actions = list(actions)


def raw_pixel_hash(width, height, bit_depth, pixels):
    h = hashlib.sha256()
    h.update(b"labarchive.image.raw.v1\n")
    h.update(("%dx%dx%d\n" % (width, height, bit_depth)).encode("ascii"))
    if bit_depth == 8:
        for row in pixels:
            h.update(bytes(row))
    else:
        for row in pixels:
            h.update(b"".join(struct.pack(">H", v) for v in row))
    return h.hexdigest()


def _chunk(tag, data):
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def _paeth(left, up, upleft):
    pa = abs(up - upleft)
    pb = abs(left - upleft)
    pc = abs(left + up - 2 * upleft)
    if pa <= pb and pa <= pc:
        return left
    if pb <= pc:
        return up
    return upleft


def read_png(data):
    if not isinstance(data, (bytes, bytearray)):
        raise AdapterError("invalid_request", "PNG input must be bytes",
                           reason="invalid_png_input")
    data = bytes(data)
    if not data.startswith(PNG_SIGNATURE):
        raise AdapterError("invalid_request", "missing PNG signature",
                           reason="invalid_png_signature")
    offset = len(PNG_SIGNATURE)
    chunks = []
    seen_iend = False
    while offset + 8 <= len(data):
        length = struct.unpack(">I", data[offset:offset + 4])[0]
        tag = data[offset + 4:offset + 8]
        offset += 8
        if length > len(data) - offset - 4:
            raise AdapterError("validation_failed", "truncated PNG chunk",
                               reason="truncated_png", recoverable=True,
                               actions=("reload",))
        payload = data[offset:offset + length]
        offset += length
        crc = struct.unpack(">I", data[offset:offset + 4])[0]
        offset += 4
        if (zlib.crc32(tag + payload) & 0xFFFFFFFF) != crc:
            raise AdapterError("validation_failed", "PNG chunk CRC mismatch",
                               reason="bad_png_crc", recoverable=True,
                               actions=("reload",))
        chunks.append((tag, payload))
        if tag == b"IEND":
            seen_iend = True
            break
    if not chunks or chunks[0][0] != b"IHDR":
        raise AdapterError("invalid_request", "PNG must start with IHDR",
                           reason="missing_ihdr")
    if not seen_iend:
        raise AdapterError("validation_failed", "PNG is missing IEND",
                           reason="truncated_png", recoverable=True,
                           actions=("reload",))
    ihdr = chunks[0][1]
    if len(ihdr) != 13:
        raise AdapterError("validation_failed", "invalid IHDR length",
                           reason="invalid_ihdr", recoverable=True,
                           actions=("reload",))
    width, height, bit_depth, color_type, compression, filter_method, interlace = \
        struct.unpack(">IIBBBBB", ihdr)
    if width <= 0 or height <= 0 or width * height > MAX_PIXELS:
        raise AdapterError("validation_failed", "invalid PNG dimensions",
                           reason="invalid_png_dimensions",
                           details={"width": width, "height": height,
                                    "maxPixels": MAX_PIXELS},
                           recoverable=True, actions=("reload",))
    if color_type != 0:
        raise AdapterError("unsupported_capability",
                           "only grayscale color type 0 is supported",
                           reason="unsupported_png_color_type",
                           details={"colorType": color_type},
                           actions=("reselect",))
    if bit_depth not in (8, 16):
        raise AdapterError("unsupported_capability",
                           "only grayscale 8-bit and 16-bit PNG are supported",
                           reason="unsupported_png_bit_depth",
                           details={"bitDepth": bit_depth},
                           actions=("reselect",))
    if compression != 0 or filter_method != 0:
        raise AdapterError("unsupported_capability", "unsupported PNG compression/filter method",
                           reason="unsupported_png_method",
                           details={"compression": compression, "filterMethod": filter_method},
                           actions=("reselect",))
    if interlace != 0:
        raise AdapterError("unsupported_capability", "interlaced PNG is not supported",
                           reason="interlaced_png_unsupported",
                           details={"interlace": interlace}, actions=("reselect",))
    idat = b"".join(payload for tag, payload in chunks if tag == b"IDAT")
    if not idat:
        raise AdapterError("validation_failed", "PNG has no IDAT data",
                           reason="missing_idat", recoverable=True,
                           actions=("reload",))
    try:
        raw = zlib.decompress(idat)
    except zlib.error as exc:
        raise AdapterError("validation_failed", "PNG image data cannot be decompressed",
                           reason="corrupt_png_data", details={"error": str(exc)},
                           recoverable=True, actions=("reload",))
    bpp = 1 if bit_depth == 8 else 2
    stride = width * bpp
    expected = height * (1 + stride)
    if len(raw) != expected:
        raise AdapterError("validation_failed", "PNG scanline length mismatch",
                           reason="invalid_png_scanline_length",
                           details={"expected": expected, "actual": len(raw)},
                           recoverable=True, actions=("reload",))
    rows = []
    prev = bytearray(stride)
    pos = 0
    for _y in range(height):
        ftype = raw[pos]
        pos += 1
        line = bytearray(raw[pos:pos + stride])
        pos += stride
        if ftype == 0:
            pass
        elif ftype == 1:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + left) & 0xFF
        elif ftype == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif ftype == 3:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                up = prev[i]
                line[i] = (line[i] + ((left + up) // 2)) & 0xFF
        elif ftype == 4:
            for i in range(stride):
                left = line[i - bpp] if i >= bpp else 0
                up = prev[i]
                upleft = prev[i - bpp] if i >= bpp else 0
                line[i] = (line[i] + _paeth(left, up, upleft)) & 0xFF
        else:
            raise AdapterError("validation_failed", "invalid PNG filter type",
                               reason="invalid_png_filter", details={"filter": ftype},
                               recoverable=True, actions=("reload",))
        prev = line
        if bit_depth == 8:
            rows.append([int(v) for v in line])
        else:
            rows.append([(line[2 * i] << 8) | line[2 * i + 1] for i in range(width)])
    return {"width": width, "height": height, "bitDepth": bit_depth, "pixels": rows}


def write_png(width, height, bit_depth, pixels):
    if isinstance(width, bool) or isinstance(height, bool) \
            or not isinstance(width, int) or not isinstance(height, int) \
            or width <= 0 or height <= 0 or width * height > MAX_PIXELS:
        raise AdapterError("validation_failed", "invalid image dimensions",
                           reason="invalid_png_dimensions",
                           details={"width": width, "height": height},
                           recoverable=True, actions=("reload",))
    if bit_depth not in (8, 16):
        raise AdapterError("unsupported_capability", "unsupported bit depth",
                           reason="unsupported_png_bit_depth",
                           details={"bitDepth": bit_depth}, actions=("reselect",))
    if not isinstance(pixels, list) or len(pixels) != height:
        raise AdapterError("validation_failed", "pixel row count mismatch",
                           reason="invalid_image_pixels",
                           details={"expectedRows": height}, recoverable=True,
                           actions=("reload",))
    max_value = (1 << bit_depth) - 1
    rows = []
    for row in pixels:
        if not isinstance(row, list) or len(row) != width:
            raise AdapterError("validation_failed", "pixel column count mismatch",
                               reason="invalid_image_pixels",
                               details={"expectedColumns": width},
                               recoverable=True, actions=("reload",))
        for val in row:
            if isinstance(val, bool) or not isinstance(val, int) or val < 0 or val > max_value:
                raise AdapterError("validation_failed", "pixel value out of range",
                                   reason="invalid_image_pixels",
                                   details={"bitDepth": bit_depth, "max": max_value},
                                   recoverable=True, actions=("reload",))
        rows.append(row)
    if bit_depth == 8:
        raw = b"".join(b"\x00" + bytes(row) for row in rows)
    else:
        raw = b"".join(b"\x00" + b"".join(struct.pack(">H", v) for v in row) for row in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, bit_depth, 0, 0, 0, 0)
    return (PNG_SIGNATURE + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(raw, 9))
            + _chunk(b"IEND", b""))
