"""DEMO-02 headless integration layer: S2 WB workflow + S4 citations + office config switch."""
from .artifacts import build_wb_png, sha256_bytes, synthetic_wb_specs, write_wb_fixtures
from .citations import BIBTEX_TEXT, PROFILE_IDS, RIS_TEXT, S4CitationWorkflow
from .office import OfficeSwitchWorkspace
from .workflow import (GROUP_COLUMNS, HEADERS, SHEET_NAME, SOURCE_ID, S2Workflow)

__all__ = [
    "BIBTEX_TEXT", "GROUP_COLUMNS", "HEADERS", "OfficeSwitchWorkspace",
    "PROFILE_IDS", "RIS_TEXT", "S2Workflow", "S4CitationWorkflow", "SHEET_NAME",
    "SOURCE_ID", "build_wb_png", "sha256_bytes", "synthetic_wb_specs",
    "write_wb_fixtures",
]
