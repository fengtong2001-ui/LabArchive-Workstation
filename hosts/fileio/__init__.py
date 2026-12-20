"""IO-01 host file-transaction port (guarded root, atomic replace, durable intents)."""
from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_bytes, sha256_text
from .port import GuardedRoot, PortError
from .transaction import (FileTransactionManager, SimulatedCrash, TransactionCancelled)

CONTRACT_VERSION = "1.0.0"
# Global app-level original-document writing stays disabled until DEMO-01 wiring;
# FileTransactionManager only accepts explicit authorized roots (synthetic copies in tests).
GLOBAL_ORIGINAL_WRITE_ENABLED = False

__all__ = [
    "CONTRACT_VERSION", "FileTransactionManager", "GLOBAL_ORIGINAL_WRITE_ENABLED",
    "GuardedRoot", "PortError", "SimulatedCrash", "TransactionCancelled",
    "canonical_json", "error_response", "ok", "sha256_bytes", "sha256_text",
]
