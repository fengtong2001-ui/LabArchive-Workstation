"""workers/stats — stdlib two-sample t-test computation package (MOD-C)."""
from .engine import StatsEngine
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .ttest import (ENGINE, METHOD, PRECISION, StatsError, betainc, compute,
                    p_two_sided, t_critical)

__all__ = [
    "CONTRACT_VERSION", "ENGINE", "METHOD", "PRECISION", "StatsEngine", "StatsError",
    "betainc", "canonical_json", "compute", "error_response", "ok", "p_two_sided",
    "sha256_hex", "t_critical",
]
