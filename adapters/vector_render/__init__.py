"""Vector render adapter (MOD-K): deterministic read-only SVG subset.

Imports only stdlib (copy/hashlib/math/json) + sibling envelope; never touches
the filesystem, fonts, network or GUI and never writes back to a document.
Rendering consumes a plain vector.document.v1 snapshot dict and returns SVG text
or a PACT ErrorResponse for unsupported formats/options/features.
"""
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .svg import (DEFAULT_FRAME_STYLE, DEFAULT_STYLE, DOCUMENT_SCHEMA,
                  RENDERER_NAME, RENDERER_VERSION, SVG_SCHEMA, capabilities,
                  render_document, render_svg)

__all__ = [
    "CONTRACT_VERSION", "DEFAULT_FRAME_STYLE", "DEFAULT_STYLE",
    "DOCUMENT_SCHEMA", "RENDERER_NAME", "RENDERER_VERSION", "SVG_SCHEMA",
    "canonical_json", "capabilities", "error_response", "ok", "render_document",
    "render_svg", "sha256_hex",
]
