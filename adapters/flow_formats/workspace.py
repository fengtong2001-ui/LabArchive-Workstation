"""Read-only synthetic workspace manifest and sample-reference resolver (no I/O).

Workspace manifests use the internal `flowjo.workspace.v1` JSON schema (synthetic
subset; NOT native FlowJo WSP).  Sample references are identity-checked by locator
and optional SHA-256, never by basename.  Missing sample files/references are
listed explicitly; original bytes are only read in memory and hashed.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re

from .envelope import canonical_json, error_response, ok, sha256_hex
from .fcs import parse_fcs

WORKSPACE_SCHEMA = "flowjo.workspace.v1"
RESOLVED_SCHEMA = "flow.workspace.resolved.v1"
HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")


def _err(code, message, reason=None, details=None, recoverable=False,
         actions=("none",)):
    return error_response(code, message, reason=reason, details=details,
                          recoverable=recoverable, actions=actions,
                          trace_id="flow-workspace")


def _clean_str(value):
    return isinstance(value, str) and bool(value.strip())


def parse_workspace_manifest(source):
    """Validate internal workspace manifest JSON/dict and return normalized copy."""
    raw_copy = copy.deepcopy(source)
    if isinstance(source, (bytes, bytearray)):
        try:
            source = bytes(source).decode("utf-8")
        except UnicodeDecodeError as exc:
            return _err("unsupported_format", "workspace manifest is not UTF-8: %s" % exc,
                        reason="invalid_workspace_encoding")
    if isinstance(source, str):
        try:
            data = json.loads(source)
        except Exception as exc:
            return _err("unsupported_format", "workspace manifest is not valid JSON: %s" % exc,
                        reason="invalid_workspace_json")
    elif isinstance(source, dict):
        data = source
    else:
        return _err("invalid_request", "workspace manifest must be JSON text, bytes or dict",
                    reason="invalid_workspace_manifest")
    if not isinstance(data, dict) or data.get("schema") != WORKSPACE_SCHEMA:
        return _err("unsupported_format",
                    "unsupported workspace manifest schema (expected %s)" % WORKSPACE_SCHEMA,
                    reason="unsupported_workspace_schema",
                    details={"schema": data.get("schema") if isinstance(data, dict) else None})
    workspace_id = data.get("workspaceId")
    if not _clean_str(workspace_id):
        return _err("validation_failed", "workspaceId is required", reason="invalid_workspace_id")
    workspace_id = workspace_id.strip()
    name = data.get("name", "")
    if not isinstance(name, str):
        return _err("validation_failed", "workspace name must be a string",
                    reason="invalid_workspace_name")
    raw_samples = data.get("samples")
    if not isinstance(raw_samples, list):
        return _err("validation_failed", "samples must be a list",
                    reason="invalid_workspace_samples")
    samples = []
    seen_ids = set()
    seen_locators = set()
    for index, item in enumerate(raw_samples):
        if not isinstance(item, dict):
            return _err("validation_failed", "sample entry %d must be an object" % index,
                        reason="invalid_sample_entry", details={"index": index})
        sample_id = item.get("sampleId")
        sample_name = item.get("name")
        locator = item.get("locator")
        if not _clean_str(sample_id):
            return _err("validation_failed", "sample entry %d missing sampleId" % index,
                        reason="invalid_sample_id", details={"index": index})
        sample_id = sample_id.strip()
        if sample_id in seen_ids:
            return _err("validation_failed", "duplicate sampleId %r" % sample_id,
                        reason="duplicate_sample_id", details={"sampleId": sample_id})
        seen_ids.add(sample_id)
        if not _clean_str(sample_name):
            return _err("validation_failed", "sample %r missing name" % sample_id,
                        reason="invalid_sample_name", details={"sampleId": sample_id})
        sample_name = sample_name.strip()
        if not _clean_str(locator):
            return _err("validation_failed", "sample %r missing locator" % sample_id,
                        reason="missing_locator", details={"sampleId": sample_id})
        locator = locator.strip()
        if locator in seen_locators:
            return _err("validation_failed", "duplicate sample locator %r" % locator,
                        reason="duplicate_sample_locator",
                        details={"sampleId": sample_id, "locator": locator})
        seen_locators.add(locator)
        fingerprint = item.get("sha256")
        if fingerprint is not None:
            if not isinstance(fingerprint, str) or not HEX64.match(fingerprint):
                return _err("validation_failed",
                            "sample %r sha256 must be 64 hex characters" % sample_id,
                            reason="invalid_sample_fingerprint",
                            details={"sampleId": sample_id})
            fingerprint = fingerprint.lower()
        samples.append({"sampleId": sample_id, "name": sample_name,
                        "locator": locator, "sha256": fingerprint})
    raw_refs = data.get("references", [])
    if raw_refs is None:
        raw_refs = []
    if not isinstance(raw_refs, list):
        return _err("validation_failed", "references must be a list",
                    reason="invalid_workspace_references")
    references = []
    seen_refs = set()
    for index, ref in enumerate(raw_refs):
        if not isinstance(ref, dict):
            return _err("validation_failed", "reference %d must be an object" % index,
                        reason="invalid_reference_entry", details={"index": index})
        ref_id = ref.get("refId")
        if not _clean_str(ref_id):
            return _err("validation_failed", "reference %d missing refId" % index,
                        reason="invalid_reference_id", details={"index": index})
        ref_id = ref_id.strip()
        if ref_id in seen_refs:
            return _err("validation_failed", "duplicate refId %r" % ref_id,
                        reason="duplicate_reference_id", details={"refId": ref_id})
        seen_refs.add(ref_id)
        sample_id = ref.get("sampleId")
        locator = ref.get("locator")
        if sample_id is None and locator is None:
            return _err("validation_failed",
                        "reference %r requires sampleId or locator" % ref_id,
                        reason="invalid_reference_entry", details={"refId": ref_id})
        if sample_id is not None and not _clean_str(sample_id):
            return _err("validation_failed", "reference sampleId must be non-empty string",
                        reason="invalid_reference_entry", details={"refId": ref_id})
        if locator is not None and not _clean_str(locator):
            return _err("validation_failed", "reference locator must be non-empty string",
                        reason="invalid_reference_entry", details={"refId": ref_id})
        references.append({
            "refId": ref_id,
            "sampleId": sample_id.strip() if isinstance(sample_id, str) else None,
            "locator": locator.strip() if isinstance(locator, str) else None,
            "purpose": ref.get("purpose", "") if isinstance(ref.get("purpose"), str) else "",
        })
    normalized = {"schema": WORKSPACE_SCHEMA, "workspaceId": workspace_id,
                  "name": name, "samples": samples, "references": references}
    return ok(format="flow-workspace-manifest", schema=WORKSPACE_SCHEMA,
              readOnly=True, manifest=copy.deepcopy(normalized),
              workspaceId=workspace_id, name=name,
              samples=copy.deepcopy(samples), references=copy.deepcopy(references),
              sourceSha256=sha256_hex(canonical_json(normalized)),
              notes="internal synthetic flowjo.workspace.v1 manifest subset; not native WSP")


def resolve_workspace_samples(manifest_source, blobs):
    """Resolve declared samples against in-memory blobs; return parsed samples/missing."""
    parsed = parse_workspace_manifest(manifest_source)
    if not parsed.get("ok"):
        return parsed
    workspace = parsed["manifest"]
    if not isinstance(blobs, dict):
        return _err("invalid_request", "blobs must be a mapping of locator to bytes",
                    reason="invalid_blobs")
    for locator, blob in blobs.items():
        if not isinstance(locator, str) or not isinstance(blob, (bytes, bytearray)):
            return _err("invalid_request",
                        "blobs must map string locators to bytes/bytearray",
                        reason="invalid_blobs", details={"locator": str(locator)})
    declared_by_id = {s["sampleId"]: s for s in workspace["samples"]}
    resolved_by_id = {}
    missing_by_id = {}
    resolved_samples = []
    missing = []
    for sample in workspace["samples"]:
        locator = sample["locator"]
        expected = sample.get("sha256")
        if locator not in blobs:
            entry = {"kind": "sample", "sampleId": sample["sampleId"],
                     "name": sample["name"], "locator": locator,
                     "reason": "sample_not_found", "expectedSha256": expected}
            missing.append(entry)
            missing_by_id[sample["sampleId"]] = entry
            continue
        blob = bytes(blobs[locator])
        actual_sha = hashlib.sha256(blob).hexdigest()
        if expected is not None and actual_sha != expected:
            return _err("fingerprint_mismatch",
                        "sample %r content fingerprint does not match manifest"
                        % sample["sampleId"], reason="sample_fingerprint_mismatch",
                        details={"sampleId": sample["sampleId"], "locator": locator,
                                 "expectedSha256": expected, "actualSha256": actual_sha},
                        recoverable=True, actions=("reselect", "reload"))
        fcs = parse_fcs(blob)
        if not fcs.get("ok"):
            out = copy.deepcopy(fcs)
            out["error"]["details"]["sampleId"] = sample["sampleId"]
            out["error"]["details"]["locator"] = locator
            return out
        sample_fcs = {
            "schema": fcs.get("schema"), "version": fcs.get("version"),
            "format": "fcs", "readOnly": True, "sourceSha256": actual_sha,
            "byteLength": len(blob), "parameterCount": fcs.get("parameterCount"),
            "eventCount": fcs.get("eventCount"), "dataType": fcs.get("dataType"),
            "mode": fcs.get("mode"), "byteOrder": fcs.get("byteOrder"),
            "endian": fcs.get("endian"), "channels": copy.deepcopy(fcs.get("channels")),
            "parameters": copy.deepcopy(fcs.get("parameters")),
            "events": copy.deepcopy(fcs.get("events")),
            "keywords": copy.deepcopy(fcs.get("keywords")),
            "compensation": copy.deepcopy(fcs.get("compensation")),
            "analysisSegment": copy.deepcopy(fcs.get("analysisSegment")),
            "notes": copy.deepcopy(fcs.get("notes")),
        }
        resolved = {"sampleId": sample["sampleId"], "name": sample["name"],
                    "locator": locator, "sha256": actual_sha,
                    "expectedSha256": expected, "bytesLength": len(blob),
                    "fcs": sample_fcs}
        resolved_samples.append(resolved)
        resolved_by_id[sample["sampleId"]] = resolved
    for ref in workspace["references"]:
        ref_id = ref["refId"]
        sample_id = ref.get("sampleId")
        locator = ref.get("locator")
        if sample_id is not None:
            if sample_id in resolved_by_id:
                continue
            if sample_id in missing_by_id:
                entry = {"kind": "reference", "refId": ref_id, "sampleId": sample_id,
                         "locator": locator or missing_by_id[sample_id]["locator"],
                         "reason": "referenced_sample_missing"}
            else:
                entry = {"kind": "reference", "refId": ref_id, "sampleId": sample_id,
                         "locator": locator, "reason": "missing_reference"}
            missing.append(entry)
        else:
            declared_locs = {s["locator"] for s in declared_by_id.values()}
            if locator in blobs and locator in declared_locs:
                continue
            reason = ("missing_reference" if locator not in blobs
                      else "reference_not_linked_to_declared_sample")
            missing.append({"kind": "reference", "refId": ref_id, "sampleId": None,
                            "locator": locator, "reason": reason})
    unreferenced = sorted(k for k in blobs if k not in {s["locator"] for s in workspace["samples"]})
    return ok(format="flow-workspace", schema=RESOLVED_SCHEMA, readOnly=True,
              sourceWorkspaceSchema=WORKSPACE_SCHEMA,
              workspaceId=workspace["workspaceId"], name=workspace["name"],
              workspace=copy.deepcopy(workspace),
              sourceManifestSha256=parsed["sourceSha256"],
              samples=resolved_samples, sampleCount=len(resolved_samples),
              resolvedCount=len(resolved_samples), missing=missing,
              missingCount=len(missing), unreferencedBlobs=unreferenced,
              originalHashes={s["locator"]: s["sha256"] for s in resolved_samples},
              notes="read-only synthetic workspace resolution; missing references listed explicitly")


__all__ = ["WORKSPACE_SCHEMA", "RESOLVED_SCHEMA", "parse_workspace_manifest",
           "resolve_workspace_samples"]
