"""PowerPoint-style slides editor package (MOD-G, headless internal subset)."""
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .imaging import b64, extract_graph_summary, png_info, render_graph_png, unb64
from .session import (PRESENTATION_SCHEMA, SlidesSession, SlidesStoreError,
                      DEFAULT_SLIDE_WIDTH, DEFAULT_SLIDE_HEIGHT)

__all__ = [
    "CONTRACT_VERSION", "DEFAULT_SLIDE_HEIGHT", "DEFAULT_SLIDE_WIDTH",
    "PRESENTATION_SCHEMA", "SlidesSession", "SlidesStoreError", "b64",
    "canonical_json", "error_response", "extract_graph_summary", "ok",
    "png_info", "render_graph_png", "sha256_hex", "unb64",
]
