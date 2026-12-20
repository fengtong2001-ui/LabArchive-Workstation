"""PACT-01 1.0.0 compatible envelopes for the slides format adapter (stdlib only)."""
from __future__ import annotations

import hashlib
import json

CONTRACT_VERSION = "1.0.0"


def canonical_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_hex(text) -> str:
    if isinstance(text, (bytes, bytearray)):
        return hashlib.sha256(bytes(text)).hexdigest()
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()


def sha256_hex_bytes(data) -> str:
    return hashlib.sha256(bytes(data)).hexdigest()


def ok(**fields):
    resp = {"ok": True, "contractVersion": CONTRACT_VERSION}
    resp.update(fields)
    return resp


def error_response(code, message, reason=None, details=None, recoverable=False,
                   actions=("none",), trace_id="slide-formats"):
    reason = reason or code
    info = dict(details or {})
    info.setdefault("reason", reason)
    return {
        "ok": False,
        "contractVersion": CONTRACT_VERSION,
        "error": {
            "code": code,
            "message": message,
            "scope": {"summary": message, "reason": reason},
            "recoverable": bool(recoverable),
            "actions": list(actions),
            "traceId": trace_id,
            "reason": reason,
            "details": info,
        },
    }
