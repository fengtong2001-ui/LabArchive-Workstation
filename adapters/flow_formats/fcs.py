"""Read-only FCS 2.0/3.0 list-mode subset parser (pure stdlib, no filesystem I/O).

Supported subset (explicit, documented in README/ADR-09):
- 58-byte FCS2.0/FCS3.0 HEADER with ASCII decimal offsets; no ANALYSIS segment.
- TEXT segment with delimiter escaping; all keywords preserved; required $TOT, $PAR,
  $DATATYPE, $MODE=L, $BYTEORD, $PnN; optional $PnB/$PnS/$PnR.
- DATA segment only: $DATATYPE=F (IEEE-754 float32) or I (unsigned 16/32-bit integer),
  ascending (little-endian) or descending (big-endian) $BYTEORD.
- Unsupported features (other versions/datatypes/modes, compensation/$SPILLOVER,
  multiple datasets $NEXTDATA, analysis segments) fail explicitly with PACT
  unsupported_capability/unsupported_format envelopes; no silent truncation.
"""
from __future__ import annotations

import hashlib
import math
import struct

from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok

FCS_SCHEMA = "flow.fcs.readonly.v1"
SUPPORTED_VERSIONS = ("FCS2.0", "FCS3.0")
REQUIRED_KEYWORDS = ("$TOT", "$PAR", "$DATATYPE", "$MODE", "$BYTEORD")
UNSUPPORTED_COMPENSATION_KEYS = ("$SPILLOVER", "$COMP", "$COMPENSATION")


def _err(code, message, reason=None, details=None, recoverable=False,
         actions=("none",)):
    return error_response(code, message, reason=reason, details=details,
                          recoverable=recoverable, actions=actions,
                          trace_id="flow-fcs")


def _sha(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def _parse_offset(raw, name):
    text = raw.decode("ascii", "replace").strip()
    if not text:
        return 0
    if not text.isdigit():
        raise ValueError("%s offset is not an unsigned decimal integer" % name)
    return int(text)


def _parse_text(raw):
    if len(raw) < 2:
        raise ValueError("TEXT segment is too short")
    delim = raw[0:1]
    if delim in (b"\r", b"\n", b"\t") or not (32 <= raw[0] <= 126):
        raise ValueError("invalid TEXT delimiter byte")
    body = raw[1:]
    tokens = []
    current = bytearray()
    i = 0
    while i < len(body):
        b = body[i:i + 1]
        if b == delim:
            if i + 1 < len(body) and body[i + 1:i + 2] == delim:
                current.extend(delim)
                i += 2
                continue
            try:
                tokens.append(bytes(current).decode("utf-8"))
            except UnicodeDecodeError as exc:
                raise ValueError("TEXT token is not valid UTF-8: %s" % exc)
            current = bytearray()
            i += 1
            if i == len(body):
                break
            continue
        current.extend(b)
        i += 1
    if current:
        raise ValueError("TEXT segment is not terminated by delimiter")
    if len(tokens) < 2 or len(tokens) % 2 != 0:
        raise ValueError("TEXT segment must contain key/value pairs")
    keywords = {}
    lookup = {}
    for idx in range(0, len(tokens), 2):
        key = tokens[idx]
        value = tokens[idx + 1]
        if not key:
            raise ValueError("empty TEXT keyword")
        upper = key.upper()
        if upper in lookup:
            raise ValueError("duplicate TEXT keyword %s" % key)
        lookup[upper] = value
        keywords[key] = value
    return keywords, lookup


def _parse_int(value, name, minimum=None):
    text = str(value).strip()
    if not text.isdigit():
        raise ValueError("%s must be an unsigned decimal integer" % name)
    number = int(text)
    if minimum is not None and number < minimum:
        raise ValueError("%s must be >= %d" % (name, minimum))
    return number


def _parse_byte_order(raw):
    text = str(raw).replace(" ", "")
    if not text:
        raise ValueError("$BYTEORD is empty")
    parts = text.split(",")
    if not parts or any(not p.isdigit() for p in parts):
        raise ValueError("$BYTEORD must be comma-separated byte numbers")
    nums = [int(p) for p in parts]
    if len(nums) < 1:
        raise ValueError("$BYTEORD is empty")
    if nums == list(range(1, len(nums) + 1)):
        return "little", nums
    if nums == list(range(len(nums), 0, -1)):
        return "big", nums
    raise ValueError("$BYTEORD must be ascending or descending byte order")


def parse_fcs(data):
    """Parse read-only FCS subset bytes and return neutral event data or PACT error."""
    if not isinstance(data, (bytes, bytearray)):
        return _err("invalid_request", "FCS input must be bytes", reason="invalid_input")
    raw = bytes(data)
    if len(raw) < 58:
        return _err("unsupported_format", "FCS file is shorter than the 58-byte HEADER",
                    reason="truncated_header")
    try:
        version_raw = raw[0:10].decode("ascii", "replace")
        version = version_raw.strip()
        if version not in SUPPORTED_VERSIONS:
            return _err("unsupported_format",
                        "unsupported FCS version %r (supported: %s)"
                        % (version, ", ".join(SUPPORTED_VERSIONS)),
                        reason="unsupported_fcs_version", details={"version": version})
        text_start = _parse_offset(raw[10:18], "TEXT start")
        text_end = _parse_offset(raw[18:26], "TEXT end")
        data_start = _parse_offset(raw[26:34], "DATA start")
        data_end = _parse_offset(raw[34:42], "DATA end")
        analysis_start = _parse_offset(raw[42:50], "ANALYSIS start")
        analysis_end = _parse_offset(raw[50:58], "ANALYSIS end")
    except ValueError as exc:
        return _err("unsupported_format", "malformed FCS HEADER: %s" % exc,
                    reason="malformed_header")
    size = len(raw)
    if text_start <= 0 or text_end < text_start or text_end >= size:
        return _err("unsupported_format", "FCS TEXT offsets are invalid or out of range",
                    reason="invalid_text_offsets",
                    details={"textStart": text_start, "textEnd": text_end,
                             "byteLength": size})
    if analysis_start != 0 or analysis_end != 0:
        return _err("unsupported_capability",
                    "FCS ANALYSIS segment is outside the supported read-only subset",
                    reason="analysis_segment_not_supported",
                    details={"analysisStart": analysis_start,
                             "analysisEnd": analysis_end})
    if data_start <= 0 or data_end < data_start or data_end >= size:
        return _err("unsupported_format", "FCS DATA offsets are invalid or out of range",
                    reason="invalid_data_offsets",
                    details={"dataStart": data_start, "dataEnd": data_end,
                             "byteLength": size})
    try:
        keywords, lookup = _parse_text(raw[text_start:text_end + 1])
    except ValueError as exc:
        return _err("unsupported_format", "malformed FCS TEXT segment: %s" % exc,
                    reason="malformed_text_segment")
    missing = [k for k in REQUIRED_KEYWORDS if k not in lookup]
    if missing:
        return _err("unsupported_format", "FCS TEXT is missing required keywords: %s" % missing,
                    reason="missing_required_keyword", details={"missing": missing})
    for key in UNSUPPORTED_COMPENSATION_KEYS:
        if key in lookup:
            return _err("unsupported_capability",
                        "FCS compensation (%s) is outside the supported read-only subset"
                        % key, reason="compensation_not_supported",
                        details={"keyword": key})
    next_data = lookup.get("$NEXTDATA", "").strip()
    if next_data not in ("", "0"):
        return _err("unsupported_capability",
                    "FCS multiple datasets ($NEXTDATA) are not supported",
                    reason="multiple_datasets_not_supported",
                    details={"nextData": next_data})
    try:
        event_count = _parse_int(lookup["$TOT"], "$TOT", minimum=0)
        parameter_count = _parse_int(lookup["$PAR"], "$PAR", minimum=1)
        mode = lookup["$MODE"].strip().upper()
        data_type = lookup["$DATATYPE"].strip().upper()
        endian, byte_order_numbers = _parse_byte_order(lookup["$BYTEORD"])
    except ValueError as exc:
        return _err("unsupported_format", "invalid FCS TEXT keyword value: %s" % exc,
                    reason="malformed_keyword_value")
    if mode != "L":
        return _err("unsupported_capability",
                    "FCS mode %r is not supported (only list mode L)" % mode,
                    reason="unsupported_mode", details={"mode": mode})
    if data_type not in ("F", "I"):
        return _err("unsupported_capability",
                    "FCS data type %r is not supported (only F float32 / I integer)"
                    % data_type, reason="unsupported_datatype",
                    details={"dataType": data_type})
    if "$BEGINDATA" in lookup:
        try:
            declared_start = _parse_int(lookup["$BEGINDATA"], "$BEGINDATA", minimum=0)
        except ValueError as exc:
            return _err("unsupported_format", str(exc), reason="malformed_keyword_value")
        if declared_start != data_start:
            return _err("unsupported_format", "$BEGINDATA does not match HEADER data start",
                        reason="data_offsets_mismatch",
                        details={"declared": declared_start, "header": data_start})
    if "$ENDDATA" in lookup:
        try:
            declared_end = _parse_int(lookup["$ENDDATA"], "$ENDDATA", minimum=0)
        except ValueError as exc:
            return _err("unsupported_format", str(exc), reason="malformed_keyword_value")
        if declared_end != data_end:
            return _err("unsupported_format", "$ENDDATA does not match HEADER data end",
                        reason="data_offsets_mismatch",
                        details={"declared": declared_end, "header": data_end})
    parameters = []
    seen_names = set()
    for n in range(1, parameter_count + 1):
        name_key = "$P%dN" % n
        name = lookup.get(name_key, "").strip()
        if not name:
            return _err("unsupported_format", "missing parameter name %s" % name_key,
                        reason="missing_parameter_name", details={"parameter": n})
        if name in seen_names:
            return _err("validation_failed", "duplicate parameter name %r" % name,
                        reason="duplicate_parameter_name",
                        details={"parameter": n, "name": name})
        seen_names.add(name)
        bits_raw = lookup.get("$P%dB" % n)
        if data_type == "F":
            if bits_raw is not None and bits_raw.strip() not in ("32",):
                return _err("unsupported_capability",
                            "FLOAT32 subset requires 32-bit parameters",
                            reason="unsupported_parameter_bits",
                            details={"parameter": n, "bits": bits_raw})
            bits = 32
            width = 4
            if len(byte_order_numbers) < 4:
                return _err("unsupported_capability",
                            "$BYTEORD has too few bytes for FLOAT32",
                            reason="unsupported_byte_order",
                            details={"byteOrder": lookup["$BYTEORD"]})
        else:
            if bits_raw is None:
                return _err("unsupported_format",
                            "INTEGER FCS requires $P%dB bit width" % n,
                            reason="missing_parameter_bits", details={"parameter": n})
            try:
                bits = _parse_int(bits_raw, "$P%dB" % n, minimum=1)
            except ValueError as exc:
                return _err("unsupported_format", str(exc),
                            reason="malformed_keyword_value")
            if bits not in (16, 32):
                return _err("unsupported_capability",
                            "unsupported INTEGER bit width %r (supported 16/32)" % bits,
                            reason="unsupported_parameter_bits",
                            details={"parameter": n, "bits": bits})
            width = bits // 8
            if len(byte_order_numbers) < width:
                return _err("unsupported_capability",
                            "$BYTEORD has too few bytes for INTEGER/%d" % bits,
                            reason="unsupported_byte_order",
                            details={"byteOrder": lookup["$BYTEORD"]})
        range_raw = lookup.get("$P%dR" % n, "").strip()
        value_range = None
        if range_raw:
            try:
                value_range = float(range_raw)
                if not math.isfinite(value_range):
                    value_range = None
            except ValueError:
                value_range = None
        parameters.append({
            "index": n - 1, "parameterNumber": n, "name": name,
            "label": lookup.get("$P%dS" % n, "").strip(),
            "bits": bits, "bytes": width, "range": value_range,
        })
    stride = sum(p["bytes"] for p in parameters)
    expected_data_bytes = event_count * stride
    actual_data_bytes = data_end - data_start + 1
    if actual_data_bytes != expected_data_bytes:
        return _err("unsupported_format",
                    "FCS DATA segment byte length does not match $TOT*$PAR",
                    reason="data_length_mismatch",
                    details={"actualBytes": actual_data_bytes,
                             "expectedBytes": expected_data_bytes,
                             "eventCount": event_count, "parameterCount": parameter_count})
    events = []
    pos = data_start
    try:
        for _event_index in range(event_count):
            row = []
            for param in parameters:
                width = param["bytes"]
                chunk = raw[pos:pos + width]
                pos += width
                if data_type == "F":
                    value = struct.unpack(("<" if endian == "little" else ">") + "f",
                                          chunk)[0]
                    if not math.isfinite(float(value)):
                        return _err("validation_failed",
                                    "FCS DATA contains non-finite FLOAT32 value",
                                    reason="non_finite_event_value",
                                    details={"eventIndex": _event_index,
                                             "channel": param["name"]})
                else:
                    value = int.from_bytes(chunk, byteorder=endian, signed=False)
                row.append(value)
            events.append(row)
    except (struct.error, OverflowError) as exc:
        return _err("unsupported_format", "FCS DATA decoding failed: %s" % exc,
                    reason="malformed_data_segment")
    channels = [p["name"] for p in parameters]
    return ok(
        format="fcs", schema=FCS_SCHEMA, readOnly=True,
        version=version, sourceSha256=_sha(raw), byteLength=len(raw),
        parameterCount=parameter_count, eventCount=event_count,
        dataType=data_type, mode=mode, byteOrder=lookup["$BYTEORD"],
        endian=endian, channels=channels, parameters=parameters,
        events=events, keywords=keywords,
        headerOffsets={"textStart": text_start, "textEnd": text_end,
                       "dataStart": data_start, "dataEnd": data_end,
                       "analysisStart": analysis_start, "analysisEnd": analysis_end},
        compensation={"present": False, "applied": False, "supported": False},
        analysisSegment={"present": False, "supported": False},
        notes=["read-only FCS 2.0/3.0 list-mode subset; FLOAT32 or unsigned INTEGER "
               "16/32; ANALYSIS/compensation/next-data rejected explicitly"],
    )


__all__ = ["parse_fcs", "FCS_SCHEMA", "SUPPORTED_VERSIONS"]
