"""References library & citation port package (MOD-J, headless internal subset)."""
from .bibtex import decode_latex, parse_bibtex
from .citation_port import CITATION_PORT_SCHEMA, CitationPort
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .profiles import (CAPABILITIES, PROFILES, SHARED_INTERFACES, capability_diff,
                       profile_ids, profile_info, unverified_external_report)
from .ris import parse_ris
from .session import REFERENCE_SCHEMA, ReferenceSession, duplicate_keys
from .styles import (STYLE_IDS, STYLE_SPECS, disambiguate_author_year,
                     normalize_page_locator, render, render_bibliography_text,
                     render_citation_text)

__all__ = [
    "CAPABILITIES", "CITATION_PORT_SCHEMA", "CONTRACT_VERSION", "CitationPort",
    "PROFILES", "REFERENCE_SCHEMA", "ReferenceSession", "SHARED_INTERFACES",
    "STYLE_IDS", "STYLE_SPECS", "canonical_json", "capability_diff",
    "decode_latex", "disambiguate_author_year", "duplicate_keys", "error_response",
    "normalize_page_locator", "ok", "parse_bibtex", "parse_ris", "profile_ids",
    "profile_info", "render", "render_bibliography_text", "render_citation_text",
    "sha256_hex", "unverified_external_report",
]
