"""Slide format adapter (MOD-G): minimal PPTX subset via stdlib only.

Reads/writes PPTX bytes through a neutral slides.presentation.v1 snapshot; never
touches original files directly; unknown opaque parts are preserved for round-trip;
unsupported active features (macros, external links, embedded objects, media,
animations/transitions, native charts/tables) are rejected explicitly with
unsupported_capability.  Real PowerPoint/LibreOffice/ONLYOFFICE reopen is not
verified here (ZIP part/XML structure checks only).
"""
from . import pptx_subset
from .pptx_subset import AdapterError, png_info
from .envelope import CONTRACT_VERSION, error_response, ok, sha256_hex_bytes

SUPPORTED_FORMATS = ("pptx",)


def capabilities():
    return {
        "contractVersion": CONTRACT_VERSION,
        "formats": {
            "pptx": {
                "level": "minimal-ooxml-subset",
                "supported": [
                    "presentation slide order and stable slide IDs",
                    "textboxes, basic autoshapes and text paragraphs",
                    "groups with stable group IDs and child shapes",
                    "placeholders on slides with master/layout structure",
                    "speaker notes per slide",
                    "embedded PNG images/chart snapshots with dynamic/frozen metadata",
                    "minimal master/layout/theme parts",
                ],
                "preserved": ["unknown opaque non-active parts retained in preservedParts "
                              "on read and written back when provided to serialize_snapshot"],
                "degraded": ["no WYSIWYG layout/font rendering or pagination",
                             "notes are plain text paragraphs",
                             "master/layout structure is minimal (no theme editing)",
                             "no playback/slideshow/speaker view",
                             "no animations/transitions, media, SmartArt or native charts"],
                "rejectedWith": {
                    "unsupported_capability": [
                        "macros/vbaProject",
                        "external_links (external relationship or linked image)",
                        "embedded_objects/OLE",
                        "media/video/audio",
                        "animations/transitions",
                        "native_charts/native_tables/SmartArt",
                    ],
                    "unsupported_format": ["ppt/pptm/pdf/key/odp and other formats"],
                },
            },
        },
        "externalOfficeReopen": "unverified (PowerPoint/LibreOffice/ONLYOFFICE not launched; "
                                "structure/zip checks only)",
        "noEngineSdk": True,
        "originalWriteEnabled": False,
    }


def _norm(fmt):
    if not isinstance(fmt, str) or not fmt.strip():
        return None
    return fmt.strip().lower().lstrip(".")


def open_bytes(data, fmt="pptx", display_name=""):
    fmt = _norm(fmt)
    if fmt not in SUPPORTED_FORMATS:
        return error_response("unsupported_format",
                              "format %r is not supported by the slide adapter" % (fmt,),
                              reason="unsupported_format",
                              details={"format": fmt, "supported": list(SUPPORTED_FORMATS)},
                              recoverable=False, actions=["none"])
    try:
        res = pptx_subset.read_pptx(data, display_name=display_name)
    except AdapterError as exc:
        return error_response(exc.code, exc.message, reason=exc.code, details=exc.details,
                              recoverable=(exc.code == "validation_failed"),
                              actions=["reselect"] if exc.code == "unsupported_capability" else ["none"])
    except Exception as exc:
        return error_response("validation_failed", "pptx read failed: %s" % exc,
                              reason="validation_failed", recoverable=True, actions=["reload"])
    return ok(format="pptx", snapshot=res["snapshot"],
              preservedParts=res.get("preservedParts", {}),
              warnings=res.get("warnings", []),
              sourceParts=res.get("sourceParts", []),
              capabilities=capabilities())


def serialize_snapshot(snapshot, fmt="pptx", preserved_parts=None):
    fmt = _norm(fmt)
    if fmt not in SUPPORTED_FORMATS:
        return error_response("unsupported_format",
                              "format %r is not supported by the slide adapter" % (fmt,),
                              reason="unsupported_format",
                              details={"format": fmt, "supported": list(SUPPORTED_FORMATS)},
                              recoverable=False, actions=["none"])
    try:
        data, parts, warnings = pptx_subset.serialize_pptx(snapshot,
                                                           preserved_parts=preserved_parts)
    except AdapterError as exc:
        return error_response(exc.code, exc.message, reason=exc.code, details=exc.details,
                              recoverable=(exc.code == "validation_failed"),
                              actions=["reselect"] if exc.code == "unsupported_capability" else ["none"])
    except Exception as exc:
        return error_response("validation_failed", "pptx write failed: %s" % exc,
                              reason="validation_failed", recoverable=True, actions=["reload"])
    return ok(format="pptx", bytes=data, byteLength=len(data),
              sha256=sha256_hex_bytes(data), parts=parts, warnings=warnings,
              capabilities=capabilities())


__all__ = ["AdapterError", "CONTRACT_VERSION", "SUPPORTED_FORMATS", "capabilities",
           "error_response", "ok", "open_bytes", "png_info", "serialize_snapshot"]
