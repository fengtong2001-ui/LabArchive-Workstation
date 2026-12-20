#!/usr/bin/env python3
"""Frozen v1.0.0 old-consumer compatibility fixture (test double for an existing client).

This file intentionally knows only v1.0.0 required fields. It ignores unknown optional
fields, rejects requests/responses with a different major version, and maps unknown
required capabilities to Unsupported. New additive minor-version fixtures must keep
passing through this consumer without edits.
"""
from __future__ import annotations


class LegacyConsumerError(Exception):
    def __init__(self, code, message=""):
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code


class LegacyConsumerV1:
    MAJOR = 1

    def _check_major(self, payload):
        if not isinstance(payload, dict) or "contractVersion" not in payload:
            raise LegacyConsumerError("invalid_request", "missing contractVersion")
        version = payload["contractVersion"]
        try:
            major = int(str(version).split(".", 1)[0])
        except ValueError:
            raise LegacyConsumerError("invalid_request", f"bad contractVersion {version!r}")
        if major != self.MAJOR:
            raise LegacyConsumerError("unsupported_version", f"major {major} not supported")
        return payload

    def consume_open_result(self, payload):
        self._check_major(payload)
        if payload.get("ok") is not True:
            raise LegacyConsumerError("invalid_request", "not an open success result")
        return {
            "sessionId": payload["sessionId"],
            "format": payload["format"],
            "readOnly": payload["readOnly"],
            "readOnlyReason": payload["readOnlyReason"],
            "currentRevision": payload["currentRevision"],
            "capabilities": [
                (c["capabilityId"], c["version"], bool(c.get("required", False)))
                for c in payload["capabilities"]
            ],
        }

    def consume_apply_result(self, payload):
        self._check_major(payload)
        if payload.get("ok") is not True:
            raise LegacyConsumerError("invalid_request", "not an apply success result")
        first_inverse = payload["inverse"][0]
        events = payload.get("events") or []
        return {
            "nextRev": payload["nextRev"],
            "transactionId": payload["transactionId"],
            "range": payload["changedRange"]["range"],
            "inverseOp": first_inverse["op"],
            "inverseValue": first_inverse.get("value"),
            "idempotentReplay": bool(payload.get("idempotentReplay", False)),
            "eventCount": len(events),
            "firstEventNextRev": events[0].get("nextRev") if events else None,
        }

    def consume_undo_result(self, payload):
        self._check_major(payload)
        return {
            "nextRev": payload["nextRev"],
            "transactionId": payload["transactionId"],
            "undoneTransactionId": payload["undoneTransactionId"],
            "range": payload["restoredRange"]["range"],
            "inverseValue": payload["inverse"][0].get("value"),
        }

    def consume_event(self, event):
        self._check_major(event)
        return {
            "eventId": event["eventId"],
            "seq": event["seq"],
            "type": event["type"],
            "nextRev": event.get("nextRev"),
            "range": (event.get("changedRange") or {}).get("range"),
        }

    def consume_error(self, payload):
        self._check_major(payload)
        if payload.get("ok") is not False:
            raise LegacyConsumerError("invalid_request", "not an error response")
        error = payload["error"]
        return {
            "code": error["code"],
            "category": "Unsupported" if error["code"] == "unsupported_capability" else error["code"],
            "recoverable": error["recoverable"],
            "actions": list(error["actions"]),
            "traceId": error["traceId"],
            "currentRev": (error.get("details") or {}).get("currentRev"),
        }
