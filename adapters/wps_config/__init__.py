"""WPS three-component configuration & difference adapter (MOD-B, stdlib only)."""
from .adapter import WpsConfigAdapter
from .catalog import (CAPABILITIES, COMMANDS, COMPONENTS, FONT_FALLBACKS,
                      SHELL_DEFAULT_SHORTCUTS, SCHEMA_VERSION, TOOLBAR_PROFILES,
                      UNVERIFIED_EXTERNAL, VALIDATION, commands_for,
                      component_of, shortcut_map, validate_catalog)
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex

__all__ = [
    "CAPABILITIES", "COMMANDS", "COMPONENTS", "CONTRACT_VERSION",
    "FONT_FALLBACKS", "SCHEMA_VERSION", "SHELL_DEFAULT_SHORTCUTS",
    "TOOLBAR_PROFILES", "UNVERIFIED_EXTERNAL", "VALIDATION",
    "WpsConfigAdapter", "canonical_json", "commands_for", "component_of",
    "error_response", "ok", "sha256_hex", "shortcut_map", "validate_catalog",
]
