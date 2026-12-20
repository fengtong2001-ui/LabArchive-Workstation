"""Document format adapter (MOD-F): minimal DOCX subset via stdlib only.

Reads/writes DOCX bytes through a neutral doc.document.v1 snapshot; never touches
original files directly; unknown parts are preserved opaque for round-trip; active
unsupported features (macros, tracked revisions, complex fields, footnotes) are
rejected explicitly with unsupported_capability.  External Word/WPS reopen is not
verified here (ZIP part/structure checks only).
"""
from . import docx_subset
from .docx_subset import AdapterError, DEFAULT_STYLES, png_info
from .envelope import CONTRACT_VERSION, error_response, ok, sha256_hex_bytes

SUPPORTED_FORMATS = ("docx",)


def capabilities():
    return {
        "contractVersion": CONTRACT_VERSION,
        "formats": {
            "docx": {
                "level": "minimal-ooxml-subset",
                "supported": ["paragraphs with pStyle basedOn hierarchy", "East Asian text",
                              "page-break paragraphs", "bookmarks", "comments",
                              "header text", "tables (rows/cells/header)",
                              "inline PNG images with relationships/media"],
                "preserved": ["unknown opaque parts retained in preservedParts on read and "
                              "written back when provided to serialize_snapshot"],
                "rejectedWith": {
                    "unsupported_capability": ["macros/vbaProject", "tracked revisions",
                                               "complex fields/fldChar/instrText",
                                               "footnotes/endnotes", "nested tables",
                                               "altChunk"],
                    "unsupported_format": ["doc/docm/pdf/rtf/odt and other formats"],
                },
            },
        },
        "externalWordReopen": "unverified (not installed/approved; structure/zip checks only)",
        "noEngineSdk": True,
        "originalWriteEnabled": False,
    }


def _norm(fmt):
    if not isinstance(fmt, str) or not fmt.strip():
        return None
    return fmt.strip().lower().lstrip(".")


def open_bytes(data, fmt="docx", display_name=""):
    fmt = _norm(fmt)
    if fmt not in SUPPORTED_FORMATS:
        return error_response("unsupported_format",
                              f"format {fmt!r} is not supported by the document adapter",
                              reason="unsupported_format",
                              details={"format": fmt, "supported": list(SUPPORTED_FORMATS)},
                              recoverable=False, actions=["none"])
    try:
        res = docx_subset.read_docx(data, display_name=display_name)
    except AdapterError as exc:
        return error_response(exc.code, exc.message, reason=exc.code, details=exc.details,
                              recoverable=(exc.code == "validation_failed"),
                              actions=["reselect"] if exc.code == "unsupported_capability" else ["none"])
    except Exception as exc:
        return error_response("validation_failed", f"docx read failed: {exc}",
                              reason="validation_failed", recoverable=True, actions=["reload"])
    return ok(format="docx", snapshot=res["snapshot"],
              preservedParts=res.get("preservedParts", {}),
              warnings=res.get("warnings", []),
              sourceParts=res.get("sourceParts", []),
              capabilities=capabilities())


def serialize_snapshot(snapshot, fmt="docx", preserved_parts=None):
    fmt = _norm(fmt)
    if fmt not in SUPPORTED_FORMATS:
        return error_response("unsupported_format",
                              f"format {fmt!r} is not supported by the document adapter",
                              reason="unsupported_format",
                              details={"format": fmt, "supported": list(SUPPORTED_FORMATS)},
                              recoverable=False, actions=["none"])
    try:
        data, parts, warnings = docx_subset.serialize_docx(snapshot, preserved_parts=preserved_parts)
    except AdapterError as exc:
        return error_response(exc.code, exc.message, reason=exc.code, details=exc.details,
                              recoverable=(exc.code == "validation_failed"),
                              actions=["reselect"] if exc.code == "unsupported_capability" else ["none"])
    except Exception as exc:
        return error_response("validation_failed", f"docx write failed: {exc}",
                              reason="validation_failed", recoverable=True, actions=["reload"])
    return ok(format="docx", bytes=data, byteLength=len(data),
              sha256=sha256_hex_bytes(data), parts=parts, warnings=warnings,
              capabilities=capabilities())


__all__ = ["AdapterError", "CONTRACT_VERSION", "DEFAULT_STYLES", "SUPPORTED_FORMATS",
           "capabilities", "error_response", "ok", "open_bytes", "png_info",
           "serialize_snapshot"]
