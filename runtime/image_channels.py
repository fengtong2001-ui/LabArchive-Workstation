"""ImageJ channel extraction and lossless interchange."""
import hashlib
import io
import struct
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


def decode_gray_native(path, channel="gray", **kwargs):
    if channel not in ("gray", "r", "g", "b"):
        raise ImageConversionError("invalid_channel", "Channel must be gray, r, g or b")
    try:
        return ij.native(ij.file_call("native", path, channel, **kwargs))
    except ValueError as exc:
        raise ImageConversionError("image_decode_failed", "ImageJ1 无法读取通道") from exc


def write_native_gray_png(path, width, height, pixels_native, bit_depth):
    raw = np.asarray(pixels_native, dtype=">u2").tobytes() if bit_depth == 16 else bytes(pixels_native)
    Path(path).write_bytes(_png_gray_depth(width, height, raw, bit_depth))


def prepare_image(path, channel="gray"):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    plane = decode_gray_native(path, channel)
    w, h, depth = plane["width"], plane["height"], plane["bitDepth"]
    directory = tempfile.mkdtemp(prefix="labarchive-channel-")
    output = Path(directory) / "channel.png"
    meta = dict(originalSha256=digest, channel=channel, fromOpen=True,
                convertedWidth=w, convertedHeight=h, convertedBitDepth=depth,
                conversion="ImageJ1 Opener / ChannelSplitter", precisionLimit=("JPEG lossy 8-bit" if Path(path).suffix.lower() in (".jpg",".jpeg") else f"{depth}-bit ImageJ1"),
                temporaryDirectory=directory, **plane)
    try:
        write_native_gray_png(output,w,h,plane["pixelsNative"],depth)
        return str(output), meta
    except Exception:
        dispose_prepared(meta)
        raise


def dispose_prepared(prepared):
    if prepared and prepared.get("temporaryDirectory"):
        import shutil
        shutil.rmtree(prepared["temporaryDirectory"], ignore_errors=True)


