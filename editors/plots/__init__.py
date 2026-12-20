"""Origin-style scientific plots editor package (MOD-E, headless internal subset)."""
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .model import (AXIS_KINDS, AXIS_POSITIONS, DEFAULT_CURVE_STYLE,
                    DEFAULT_FIT_CURVE_STYLE, LINE_STYLES, ROLES, ROLE_MEANINGS,
                    SYMBOLS, ModelError)
from .profiles import (CAPABILITIES, PROFILE_ID, ROLES_DECLARED, capability_diff,
                       profile_info, unverified_external_report)
from .session import FIT_INPUT_SCHEMA, FIT_METHOD, SESSION_SCHEMA, PlotSession

__all__ = [
    "AXIS_KINDS", "AXIS_POSITIONS", "CAPABILITIES", "CONTRACT_VERSION",
    "DEFAULT_CURVE_STYLE", "DEFAULT_FIT_CURVE_STYLE", "FIT_INPUT_SCHEMA",
    "FIT_METHOD", "LINE_STYLES", "ModelError", "PROFILE_ID", "PlotSession",
    "ROLES", "ROLES_DECLARED", "ROLE_MEANINGS", "SESSION_SCHEMA", "SYMBOLS",
    "canonical_json", "capability_diff", "error_response", "ok", "profile_info",
    "sha256_hex", "unverified_external_report",
]
