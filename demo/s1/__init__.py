"""DEMO-01 S1 headless composition: grid + stats/graph + document + links + store + fileio + shell."""
from .bindings import (INPUT_REFS, SOURCE_ID, SOURCE_LOCATOR, field_binding,
                       graph_binding, result_summary, source_payload)
from .services import ResilientStatsEngine, recovery_hint
from .workflow import S1Workflow, find_doc_refs, resolve_locator

__all__ = [
    "INPUT_REFS", "SOURCE_ID", "SOURCE_LOCATOR", "S1Workflow", "ResilientStatsEngine",
    "field_binding", "find_doc_refs", "graph_binding", "recovery_hint",
    "resolve_locator", "result_summary", "source_payload",
]
