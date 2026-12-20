"""GAP-01 full-catalog gap registry tool (pure stdlib, read-only on repo evidence)."""
from .assessments import ASSESSMENTS
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .report import (CATALOG_REL, DISCLAIMER, EXTERNAL_SOFTWARE, GLOBAL_UNVERIFIED_GAPS,
                     PASS_STATUS, PLATFORMS, PROFILES, STATUSES, STATUS_VOCABULARY,
                     TASK_ID, WEIGHTS, build_gap_report, generate_files, write_outputs)

__all__ = [
    "ASSESSMENTS", "CATALOG_REL", "CONTRACT_VERSION", "DISCLAIMER",
    "EXTERNAL_SOFTWARE", "GLOBAL_UNVERIFIED_GAPS", "PASS_STATUS", "PLATFORMS",
    "PROFILES", "STATUSES", "STATUS_VOCABULARY", "TASK_ID", "WEIGHTS",
    "build_gap_report", "canonical_json", "error_response", "generate_files",
    "ok", "sha256_hex", "write_outputs",
]
