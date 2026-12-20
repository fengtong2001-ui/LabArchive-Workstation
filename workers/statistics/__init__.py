"""workers/statistics — deterministic frequency/descriptive computation (MOD-I).

Stdlib only; imports only sibling modules.  Engine is injected into
editors.statistics.StatisticsSession through a plain port, never imported by
the editor layer.
"""
from .engine import (DATA_TYPES, DESCRIPTIVE_SCHEMA, FREQUENCY_SCHEMA, METHODS,
                     WORKER_NAME, WORKER_VERSION, StatisticsEngine, StatsError,
                     classify_values, compute_descriptive, compute_frequency,
                     is_user_missing, normalize_missing_rules,
                     normalize_value_labels)
from .envelope import (CONTRACT_VERSION, canonical_json, error_response, ok,
                       sha256_hex)

__all__ = [
    "CONTRACT_VERSION", "DATA_TYPES", "DESCRIPTIVE_SCHEMA", "FREQUENCY_SCHEMA",
    "METHODS", "WORKER_NAME", "WORKER_VERSION", "StatisticsEngine", "StatsError",
    "canonical_json", "classify_values", "compute_descriptive",
    "compute_frequency", "error_response", "is_user_missing",
    "normalize_missing_rules", "normalize_value_labels", "ok", "sha256_hex",
]
