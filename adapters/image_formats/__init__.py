"""Image format adapter (MOD-D): minimal grayscale PNG codec via stdlib only.

open_bytes(data, "png") -> neutral image.document.v1 snapshot
serialize_snapshot(snapshot, "png") -> deterministic PNG bytes
No disk access, no third-party/Office/ImageJ SDK imports; originalWriteEnabled=false.
External ImageJ/Fiji opening is not verified (internal profiles only).
"""
from __future__ import annotations

from . import png_codec
from .envelope import CONTRACT_VERSION, error_response, ok, sha256_hex_bytes
from .png_codec import AdapterError, raw_pixel_hash

SUPPORTED_FORMATS = ("png",)
DOCUMENT_SCHEMA = "image.document.v1"


def capabilities():
    return {
        "contractVersion": CONTRACT_VERSION,
        "formats": {
            "png": {
                "level": "minimal-grayscale-png",
                "supported": ["8-bit grayscale (color type 0)", "16-bit grayscale (color type 0)",
                              "non-interlaced", "PNG filters 0-4 on read"],
                "rejectedWith": {
                    "unsupported_format": ["non-png formats"],
                    "unsupported_capability": ["rgb/rgba/palette/grayscale-alpha",
                                               "bit depths 1/2/4", "interlaced Adam7"],
                },
            },
        },
        "externalImageJOpen": "unverified (internal profiles only; ImageJ/Fiji not launched)",
        "noEngineSdk": True,
        "originalWriteEnabled": False,
    }


def _norm(fmt):
    if not isinstance(fmt, str) or not fmt.strip():
        return None
    return fmt.strip().lower().lstrip(".")


def open_bytes(data, fmt="png", display_name=""):
    fmt = _norm(fmt)
    if fmt not in SUPPORTED_FORMATS:
        return error_response("unsupported_format",
                              "format %r is not supported by the image adapter" % (fmt,),
                              reason="unsupported_format",
                              details={"format": fmt, "supported": list(SUPPORTED_FORMATS)})
    try:
        decoded = png_codec.read_png(data)
    except AdapterError as exc:
        return error_response(exc.code, exc.message, reason=exc.reason, details=exc.details,
                              recoverable=exc.recoverable, actions=exc.actions)
    except Exception as exc:
        return error_response("validation_failed", "image read failed: %s" % exc,
                              reason="validation_failed", recoverable=True, actions=("reload",))
    width, height = decoded["width"], decoded["height"]
    bit_depth = decoded["bitDepth"]
    pixels = decoded["pixels"]
    snapshot = {
        "schema": DOCUMENT_SCHEMA,
        "displayName": display_name or "Untitled.png",
        "width": width,
        "height": height,
        "bitDepth": bit_depth,
        "pixels": pixels,
        "pixelHash": raw_pixel_hash(width, height, bit_depth, pixels),
    }
    raw = bytes(data) if isinstance(data, (bytes, bytearray)) else b""
    return ok(format=fmt, snapshot=snapshot, sha256=sha256_hex_bytes(raw),
              byteLength=len(raw), capabilities=capabilities())


def serialize_snapshot(snapshot, fmt="png"):
    fmt = _norm(fmt)
    if fmt not in SUPPORTED_FORMATS:
        return error_response("unsupported_format",
                              "format %r is not supported by the image adapter" % (fmt,),
                              reason="unsupported_format",
                              details={"format": fmt, "supported": list(SUPPORTED_FORMATS)})
    if not isinstance(snapshot, dict) or snapshot.get("schema") != DOCUMENT_SCHEMA:
        return error_response("validation_failed", "image snapshot schema is not image.document.v1",
                              reason="invalid_image_snapshot", recoverable=True,
                              actions=("reload",))
    width = snapshot.get("width")
    height = snapshot.get("height")
    bit_depth = snapshot.get("bitDepth")
    pixels = snapshot.get("pixels")
    try:
        data = png_codec.write_png(width, height, bit_depth, pixels)
    except AdapterError as exc:
        return error_response(exc.code, exc.message, reason=exc.reason, details=exc.details,
                              recoverable=exc.recoverable, actions=exc.actions)
    except Exception as exc:
        return error_response("validation_failed", "image write failed: %s" % exc,
                              reason="validation_failed", recoverable=True, actions=("reload",))
    if snapshot.get("pixelHash") and snapshot["pixelHash"] != raw_pixel_hash(
            width, height, bit_depth, pixels):
        return error_response("validation_failed", "snapshot pixelHash does not match pixels",
                              reason="image_pixel_hash_mismatch", recoverable=True,
                              actions=("reload",))
    return ok(format=fmt, bytes=data, byteLength=len(data),
              sha256=sha256_hex_bytes(data), capabilities=capabilities())


__all__ = ["AdapterError", "CONTRACT_VERSION", "DOCUMENT_SCHEMA", "SUPPORTED_FORMATS",
           "capabilities", "error_response", "ok", "open_bytes", "png_codec",
           "raw_pixel_hash", "serialize_snapshot"]
