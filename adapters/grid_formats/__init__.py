"""Grid format adapter (MOD-A): minimal xlsx subset, csv and tsv via stdlib only.

All format reads take bytes and return a neutral grid.workbook.v1 snapshot; writes take
a snapshot and return bytes.  The adapter never writes original files and never imports
editor/core modules.  Unsupported formats/features return explicit PACT error codes.
"""
from . import delimited, xlsx_subset
from .envelope import CONTRACT_VERSION, error_response, ok, sha256_hex_bytes
from .xlsx_subset import AdapterError

SUPPORTED_FORMATS = ("xlsx", "csv", "tsv")


def capabilities():
    return {
        "contractVersion": CONTRACT_VERSION,
        "formats": {
            "xlsx": {"level": "minimal-ooxml-subset",
                     "supported": ["simple worksheets", "inline/shared strings", "numbers",
                                   "booleans", "ISO date cells", "formulas with cached values"],
                     "rejectedWith": ["unsupported_capability for macros/styles/drawings/"
                                      "shared or array formulas/unknown parts"]},
            "csv": {"level": "utf8-text", "delimiter": ",", "types": ["text", "empty"]},
            "tsv": {"level": "utf8-text", "delimiter": "\t", "types": ["text", "empty"]},
        },
        "unsupportedFormatCode": "unsupported_format",
        "noEngineSdk": True,
        "originalWriteEnabled": False,
    }


def _normalize_format(fmt):
    if not isinstance(fmt, str) or not fmt.strip():
        return None
    return fmt.strip().lower().lstrip(".")


def open_bytes(data, fmt, display_name=""):
    fmt = _normalize_format(fmt)
    if fmt not in SUPPORTED_FORMATS:
        return error_response("unsupported_format",
                              f"format {fmt!r} is not supported by the grid adapter",
                              reason="unsupported_format",
                              details={"format": fmt, "supported": list(SUPPORTED_FORMATS)},
                              recoverable=False, actions=["none"])
    try:
        if fmt == "xlsx":
            snap = xlsx_subset.read_snapshot(data, display_name=display_name)
        elif fmt == "csv":
            snap = delimited.read_delimited(data, ",", display_name=display_name)
        else:
            snap = delimited.read_delimited(data, "\t", display_name=display_name)
    except AdapterError as exc:
        return error_response(exc.code, exc.message, reason=exc.code, details=exc.details,
                              recoverable=(exc.code in ("unsupported_version",)),
                              actions=["reselect"] if exc.code == "unsupported_capability" else ["none"])
    except Exception as exc:
        return error_response("validation_failed", f"grid format read failed: {exc}",
                              reason="validation_failed", recoverable=True, actions=["reload"])
    return ok(format=fmt, snapshot=snap, capabilities=capabilities())


def serialize_snapshot(snapshot, fmt):
    fmt = _normalize_format(fmt)
    if fmt not in SUPPORTED_FORMATS:
        return error_response("unsupported_format",
                              f"format {fmt!r} is not supported by the grid adapter",
                              reason="unsupported_format",
                              details={"format": fmt, "supported": list(SUPPORTED_FORMATS)},
                              recoverable=False, actions=["none"])
    try:
        if fmt == "xlsx":
            data = xlsx_subset.serialize_snapshot(snapshot)
        elif fmt == "csv":
            data = delimited.serialize_delimited(snapshot, ",")
        else:
            data = delimited.serialize_delimited(snapshot, "\t")
    except AdapterError as exc:
        return error_response(exc.code, exc.message, reason=exc.code, details=exc.details,
                              recoverable=(exc.code == "validation_failed"),
                              actions=["reselect"] if exc.code == "unsupported_capability" else ["none"])
    except Exception as exc:
        return error_response("validation_failed", f"grid format write failed: {exc}",
                              reason="validation_failed", recoverable=True, actions=["reload"])
    return ok(format=fmt, bytes=data, byteLength=len(data), sha256=sha256_hex_bytes(data),
              capabilities=capabilities())


__all__ = ["AdapterError", "CONTRACT_VERSION", "SUPPORTED_FORMATS", "capabilities",
           "error_response", "ok", "open_bytes", "serialize_snapshot"]
