"""Neutral JSON bindings between S1 consumers (Prism result/graph -> Link -> Document).

Only plain dictionaries cross module boundaries; no editor private types are handed to
another editor.  Field text formatting is left to editors/document.
"""
from __future__ import annotations

import copy

SOURCE_ID = "analysis:s1"
INPUT_REFS = [{"locator": "Raw!B2:B4"}, {"locator": "Raw!C2:C4"}]
SOURCE_LOCATOR = "Raw!B2:B4"


def source_payload(prism) -> dict:
    """Build neutral source payload from a PrismSession's public JSON result/graph."""
    result = prism.result_public()
    if not result.get("ok"):
        raise ValueError("prism result is not available")
    graph = prism.graph_public()
    values = result.get("values") or {}
    return {
        "sourceId": SOURCE_ID,
        "resultVersion": result["resultVersion"],
        "inputDigest": result["inputDigest"],
        "value": values["pValue"],
        "method": result.get("method"),
        "parameters": copy.deepcopy(result.get("parameters")),
        "inputRefs": copy.deepcopy(INPUT_REFS),
        "sourceLocator": SOURCE_LOCATOR,
        "graph": copy.deepcopy(graph),
    }


def field_binding(payload: dict) -> dict:
    return {
        "sourceId": payload["sourceId"],
        "resultVersion": payload["resultVersion"],
        "inputDigest": payload["inputDigest"],
        "value": payload["value"],
        "method": payload["method"],
        "parameters": copy.deepcopy(payload["parameters"]),
        "inputRefs": copy.deepcopy(payload.get("inputRefs") or INPUT_REFS),
        "sourceLocator": payload.get("sourceLocator") or SOURCE_LOCATOR,
    }


def graph_binding(payload: dict) -> dict:
    return {
        "sourceId": payload["sourceId"],
        "resultVersion": payload["resultVersion"],
        "inputDigest": payload["inputDigest"],
        "graph": copy.deepcopy(payload["graph"]),
    }


def result_summary(prism) -> dict:
    """Plain JSON analysis summary stored in LINK-01 nodes and frozen snapshots."""
    result = prism.result_public()
    if not result.get("ok"):
        raise ValueError("prism result is not available")
    values = result.get("values") or {}
    return {
        "sourceId": SOURCE_ID,
        "resultVersion": result["resultVersion"],
        "inputDigest": result["inputDigest"],
        "method": result.get("method"),
        "parameters": copy.deepcopy(result.get("parameters")),
        "pValue": values.get("pValue"),
        "t": values.get("t"),
        "df": values.get("df"),
        "mean1": values.get("mean1"),
        "mean2": values.get("mean2"),
    }
