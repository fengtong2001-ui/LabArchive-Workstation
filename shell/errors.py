"""Contract-compatible result/error envelopes for shell-layer commands.

contracts/ 1.0.0 is frozen; shell errors reuse existing PACT error codes and put
shell-specific routing reasons in error.reason / error.scope.reason + details.reason.
"""
from __future__ import annotations

CONTRACT_VERSION = "1.0.0"


def ok_response(**fields):
    resp = {"ok": True, "contractVersion": CONTRACT_VERSION}
    resp.update(fields)
    return resp


def error_response(code, message, reason=None, details=None, recoverable=False,
                   actions=("none",), trace_id="shell"):
    reason = reason or code
    details = dict(details or {})
    details.setdefault("reason", reason)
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
            "details": details,
        },
    }
