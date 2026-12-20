"""editors/vector — headless Illustrator-style scientific vector layout (MOD-K)."""
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .profiles import (ALIGN_MODES, CAPABILITIES, DISTRIBUTE_AXES,
                       DOCUMENT_SCHEMA, FRAME_DATA_KINDS, MARQUEE_BOUNDARY_RULE,
                       PROFILE, PROFILE_ID, SHAPE_TYPES, SVG_SCHEMA,
                       capability_diff, profile_info, unverified_external_report)
from .session import VectorSession

__all__ = [
    "ALIGN_MODES", "CAPABILITIES", "CONTRACT_VERSION", "DISTRIBUTE_AXES",
    "DOCUMENT_SCHEMA", "FRAME_DATA_KINDS", "MARQUEE_BOUNDARY_RULE", "PROFILE",
    "PROFILE_ID", "SHAPE_TYPES", "SVG_SCHEMA", "VectorSession",
    "canonical_json", "capability_diff", "error_response", "ok", "profile_info",
    "sha256_hex", "unverified_external_report",
]
