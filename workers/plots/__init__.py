"""workers/plots — deterministic linear fit computation package (MOD-E, stdlib only)."""
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .linear_fit import (ENGINE, INPUT_SCHEMA, METHOD, PRECISION, FitError,
                         LinearFitEngine, linear_least_squares, normalize_x_range)

__all__ = [
    "CONTRACT_VERSION", "ENGINE", "FitError", "INPUT_SCHEMA", "LinearFitEngine",
    "METHOD", "PRECISION", "canonical_json", "error_response", "linear_least_squares",
    "normalize_x_range", "ok", "sha256_hex",
]
