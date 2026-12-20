"""FlowJo-style event data workspace package (MOD-H, headless internal subset)."""
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .gates import (BOUNDARY_RULE, GateError, normalize_polygon, normalize_rectangle,
                    point_in_gate, point_in_polygon, point_in_rectangle)
from .profiles import (CAPABILITIES, PROFILE_ID, capability_diff, profile_info,
                       unverified_external_report)
from .session import EventSession, RESOLVED_SCHEMA, SESSION_SCHEMA

__all__ = [
    "BOUNDARY_RULE", "CAPABILITIES", "CONTRACT_VERSION", "EventSession",
    "GateError", "PROFILE_ID", "RESOLVED_SCHEMA", "SESSION_SCHEMA",
    "canonical_json", "capability_diff", "error_response", "normalize_polygon",
    "normalize_rectangle", "ok", "point_in_gate", "point_in_polygon",
    "point_in_rectangle", "profile_info", "sha256_hex", "unverified_external_report",
]
