"""adapters/flow_formats — read-only FCS/workspace subset adapter (MOD-H, stdlib only)."""
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .fcs import FCS_SCHEMA, SUPPORTED_VERSIONS, parse_fcs
from .workspace import (RESOLVED_SCHEMA, WORKSPACE_SCHEMA, parse_workspace_manifest,
                        resolve_workspace_samples)

__all__ = [
    "CONTRACT_VERSION", "FCS_SCHEMA", "RESOLVED_SCHEMA", "SUPPORTED_VERSIONS",
    "WORKSPACE_SCHEMA", "canonical_json", "error_response", "ok",
    "parse_fcs", "parse_workspace_manifest", "resolve_workspace_samples",
    "sha256_hex",
]
