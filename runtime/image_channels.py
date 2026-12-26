"""ImageJ channel extraction and lossless interchange."""
import hashlib
import io
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path
from PIL import Image
import numpy as np
from runtime.imagej_v2 import client as ij


class ImageConversionError(ValueError):
    def __init__(self, reason, message, details=None):
        super().__init__(message)
        self.reason = reason
        self.details = details or {}


def _decode_png(data):
    # Compatibility decoder used only by export_assets.
    with Image.open(io.BytesIO(data)) as im:
        if im.mode == "P":
            im = im.convert("RGBA")
        depth = 16 if im.mode.startswith("I") else 8
        raw = np.asarray(im, dtype=">u2").tobytes() if depth == 16 else im.tobytes()
        stride = im.width * len(im.getbands()) * depth // 8
        return im.width, im.height, depth, len(im.getbands()), depth//8, [raw[i:i+stride] for i in range(0,len(raw),stride)]


def _png_gray(width, height, pixels):
    arr = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width)
    padded = np.empty((height, width + 1), dtype=np.uint8)
    padded[:, 0] = 0
    padded[:, 1:] = arr
    raw = padded.tobytes()
    level = 1 if (width * height) >= 1_000_000 else 6
    def chunk(name, payload):
        return (struct.pack(">I", len(payload)) + name + payload +
                struct.pack(">I", zlib.crc32(name + payload) & 0xffffffff))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(raw, level)) + chunk(b"IEND", b""))


def _png_gray_depth(width, height, pixels, depth):
    if depth == 8:
        return _png_gray(width, height, pixels)
    if depth != 16 or len(pixels) != width * height * 2:
        raise ImageConversionError("unsupported_png", "Threshold crop supports 8/16-bit grayscale pixels")
    arr = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width * 2)
    padded = np.empty((height, width * 2 + 1), dtype=np.uint8)
    padded[:, 0] = 0
    padded[:, 1:] = arr
    raw = padded.tobytes()
    level = 1 if (width * height) >= 1_000_000 else 6
    def chunk(name, payload):
        return (struct.pack(">I", len(payload)) + name + payload +
                struct.pack(">I", zlib.crc32(name + payload) & 0xffffffff))
    ihdr = struct.pack(">IIBBBBB", width, height, 16, 0, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(raw, level)) + chunk(b"IEND", b""))


def _transcode_exotic_to_temp_png(src_path):
    """Non-destructive container conversion for exotic TIFF/HEIC/WebP variants.

    Never modifies the original file; returns (temp_dir, png_path) or (None, None).
    """
    src = Path(src_path)
    if not src.is_file():
        return None, None
    tmp_dir = tempfile.mkdtemp(prefix="labarchive-sips-")
    out_png = Path(tmp_dir) / "converted.png"
    try:
        sips = "/usr/bin/sips"
        if Path(sips).is_file():
            proc = subprocess.run(
                [sips, "-s", "format", "png", str(src), "--out", str(out_png)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30,
            )
            if proc.returncode == 0 and out_png.is_file() and out_png.stat().st_size > 0:
                return tmp_dir, out_png
    except Exception:
        pass
    try:
        with Image.open(src) as im:
            im.save(out_png, format="PNG", compress_level=1)
        if out_png.is_file() and out_png.stat().st_size > 0:
            return tmp_dir, out_png
    except Exception:
        pass
    shutil.rmtree(tmp_dir, ignore_errors=True)
    return None, None


def decode_gray_native(path, channel="gray", **kwargs):
    if channel not in ("gray", "r", "g", "b"):
        raise ImageConversionError("invalid_channel", "Channel must be gray, r, g or b")
    try:
        return ij.native(ij.file_call("native", path, channel, **kwargs))
    except (ValueError, RuntimeError, OSError) as exc:
        detail = str(exc).strip() or exc.__class__.__name__
        # Only attempt non-destructive container fallback when decoding failed (not invalid params)
        tmp_dir, tmp_png = _transcode_exotic_to_temp_png(path)
        if tmp_png is not None:
            try:
                return ij.native(ij.file_call("native", tmp_png, channel, **kwargs))
            except (ValueError, RuntimeError, OSError) as fallback_exc:
                detail = f"{detail}; fallback: {fallback_exc}"
            finally:
                shutil.rmtree(tmp_dir, ignore_errors=True)
        raise ImageConversionError(
            "image_decode_failed",
            f"ImageJ1 无法读取通道（{detail}）",
            details={"detail": detail, "path": str(path), "channel": channel},
        ) from exc


def write_native_gray_png(path, width, height, pixels_native, bit_depth):
    raw = np.asarray(pixels_native, dtype=">u2").tobytes() if bit_depth == 16 else bytes(pixels_native)
    Path(path).write_bytes(_png_gray_depth(width, height, raw, bit_depth))


def prepare_image(path, channel="gray"):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    plane = decode_gray_native(path, channel)
    w, h, depth = plane["width"], plane["height"], plane["bitDepth"]
    directory = tempfile.mkdtemp(prefix="labarchive-channel-")
    output = Path(directory) / "channel.png"
    is_float32 = bool(plane.get("float32Converted"))
    fmin, fmax = plane.get("floatMin"), plane.get("floatMax")
    conv_label = (
        "ImageJ1 FloatProcessor -> 16-bit (min/max scaled)"
        if is_float32 else "ImageJ1 Opener / ChannelSplitter"
    )
    if is_float32 and fmin is not None and fmax is not None:
        prec_label = f"32-bit float scaled [{float(fmin):.6g}, {float(fmax):.6g}] -> 16-bit"
    elif Path(path).suffix.lower() in (".jpg", ".jpeg"):
        prec_label = "JPEG lossy 8-bit"
    else:
        prec_label = f"{depth}-bit ImageJ1"
    meta = dict(originalSha256=digest, channel=channel, fromOpen=True,
                convertedWidth=w, convertedHeight=h, convertedBitDepth=depth,
                conversion=conv_label, precisionLimit=prec_label,
                temporaryDirectory=directory, **plane)
    try:
        write_native_gray_png(output,w,h,plane["pixelsNative"],depth)
        return str(output), meta
    except Exception:
        dispose_prepared(meta)
        raise


def dispose_prepared(prepared):
    if prepared and prepared.get("temporaryDirectory"):
        shutil.rmtree(prepared["temporaryDirectory"], ignore_errors=True)
