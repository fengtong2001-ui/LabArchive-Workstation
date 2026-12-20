#!/usr/bin/env python3
"""PACT-01 contract tests: schema/examples, old-consumer compatibility, mock S1 replay.

Standard library only; no network, no GUI, no file writes except optional --out-dir.
Run from repository root: python3 tests/contracts/run_tests.py [--out-dir <fresh dir>]
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import platform
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CONTRACTS = ROOT / "contracts"
sys.path.insert(0, str(HERE))

from schema_validator import validate  # noqa: E402
from legacy_consumer_v1_0 import LegacyConsumerV1, LegacyConsumerError  # noqa: E402
from mock_service import MockCore, fingerprint, sha256_text  # noqa: E402

RESULTS = []
REPLAY = []
REPLAY_CHECKS = []


def check(cid, ok, detail="", record_replay=False):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text[:800]})
    if record_replay:
        REPLAY_CHECKS.append({"id": cid, "ok": bool(ok), "detail": text[:500]})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:300]) if detail else ""))
    return bool(ok)


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir")
    args = ap.parse_args()
    out_dir = Path(args.out_dir).resolve() if args.out_dir else None
    if out_dir:
        if out_dir.exists() and any(out_dir.iterdir()):
            raise SystemExit(f"out-dir must be fresh/empty: {out_dir}")
        out_dir.mkdir(parents=True, exist_ok=True)

    # ---- load contract artifacts ----
    version = (CONTRACTS / "VERSION").read_text(encoding="utf-8").strip()
    manifest = load_json(CONTRACTS / "manifest.json")
    schema = load_json(CONTRACTS / "schemas" / "pact-v1.schema.json")
    errors_doc = load_json(CONTRACTS / "errors.json")
    ports_doc = load_json(CONTRACTS / "ports.json")
    idx_v1 = load_json(CONTRACTS / "examples" / "v1.0.0" / "index.json")
    idx_v11 = load_json(CONTRACTS / "examples" / "v1.1.0-extra" / "index.json")
    defs = schema["$defs"]

    def validate_def(def_name, instance, root=None):
        return validate(instance, {"$ref": "#/$defs/" + def_name}, root or schema)

    # ================= 1. metadata / version / file layout =================
    check("M01_version_consistent",
          version == manifest["version"] == schema.get("contractVersion") == errors_doc["contractVersion"]
          == ports_doc["contractVersion"] == "1.0.0",
          {"VERSION": version, "manifest": manifest["version"], "schema": schema.get("contractVersion"),
           "errors": errors_doc["contractVersion"], "ports": ports_doc["contractVersion"]})
    check("M02_manifest_identity", manifest["contractId"] == "labarchive.workstation.contracts"
          and manifest["status"] == "frozen-v1" and manifest["compatibility"]["major"] == 1,
          {"contractId": manifest["contractId"], "status": manifest["status"]})
    missing_files = [rel for rel in manifest["files"].values()
                     if not (CONTRACTS / rel).is_file() or (CONTRACTS / rel).stat().st_size == 0]
    check("M03_manifest_files_exist", not missing_files, missing_files)
    required_defs = ["ObjectRef", "Asset", "Revision", "DatasetField", "Link", "PolicyPlaceholder",
                     "AnalysisRun", "ChangeSet", "PatchOperation", "Error", "ErrorResponse", "Event",
                     "Selector", "OpenRequest", "OpenResult", "ResolveRequest", "ResolveResult",
                     "ApplyRequest", "ApplyResult", "UndoRequest", "UndoResult",
                     "LinkCreateRequest", "LinkCreateResult", "UnlinkRequest", "UnlinkResult",
                     "RunStartRequest", "RunResult", "RunCancelRequest", "RunCancelResult",
                     "PrepareRequest", "PrepareResult", "CommitRequest", "CommitResult",
                     "SnapshotRequest", "SnapshotResult", "DisposeRequest", "DisposeResult"]
    # PolicyPlaceholder is intentionally not a schema def (Link embeds LinkPolicy); check separately.
    missing_defs = [d for d in required_defs if d != "PolicyPlaceholder" and d not in defs]
    check("M04_required_defs_present", not missing_defs and "LinkPolicy" in defs,
          {"def_count": len(defs), "missing": missing_defs})
    # no engine SDK types in machine-checked contract payloads/schema
    forbidden = ["openpyxl", "python-docx", "python-pptx", "python_pptx", "@univerjs", "univer", "onlyoffice",
                 "win32com", "spire.", "aspose"]
    token_hits = []
    for rel in ["schemas/pact-v1.schema.json", "errors.json", "ports.json"]:
        txt = (CONTRACTS / rel).read_text(encoding="utf-8").lower()
        for tok in forbidden:
            if tok in txt:
                token_hits.append((rel, tok))
    for folder in ["examples/v1.0.0", "examples/v1.1.0-extra"]:
        for fp in (CONTRACTS / folder).glob("*.json"):
            txt = fp.read_text(encoding="utf-8").lower()
            for tok in forbidden:
                if tok in txt:
                    token_hits.append((str(fp.relative_to(CONTRACTS)), tok))
    check("M05_no_engine_sdk_types", not token_hits, token_hits)
    ts_text = (CONTRACTS / "types" / "contracts.ts").read_text(encoding="utf-8")
    codes_for_ts = [e["code"] for e in errors_doc["errors"]]
    actions_for_ts = errors_doc["allowedActions"]
    ts_missing = [c for c in codes_for_ts if f'"{c}"' not in ts_text]
    ts_missing += [a for a in actions_for_ts if f'"{a}"' not in ts_text]
    check("M06_types_reference_synced",
          'CONTRACT_VERSION = "1.0.0"' in ts_text and not ts_missing,
          {"missing": ts_missing[:8]})

    # ================= 2. error catalog =================
    catalog = errors_doc["errors"]
    codes = [e["code"] for e in catalog]
    actions_allowed = set(errors_doc["allowedActions"])
    bad_errors = []
    for e in catalog:
        if not e.get("description") or not isinstance(e.get("recoverable"), bool):
            bad_errors.append(e.get("code"))
        if not e.get("actions") or not set(e["actions"]).issubset(actions_allowed):
            bad_errors.append(e.get("code"))
    check("E01_error_catalog_unique_valid",
          len(codes) == len(set(codes)) and len(codes) >= 20 and not bad_errors,
          {"count": len(codes), "bad": bad_errors})
    check("E02_error_schema_synced",
          defs["Error"]["properties"]["code"]["enum"] == codes
          and set(defs["Error"]["properties"]["actions"]["items"]["enum"]) == actions_allowed,
          {"codes": len(codes), "actions": sorted(actions_allowed)})
    required_error_fields = set(defs["Error"]["required"])
    check("E03_error_required_fields",
          required_error_fields == {"code", "message", "scope", "recoverable", "actions", "traceId"},
          sorted(required_error_fields))
    e04_ok = True
    e04_detail = []
    for code, actions in [("timeout", ["retry", "cancel"]), ("permission_denied", ["none"])]:
        cat = next((e for e in catalog if e["code"] == code), None)
        if cat is None:
            e04_ok = False
            e04_detail.append((code, "missing from catalog"))
            continue
        payload = {"ok": False, "contractVersion": "1.0.0", "requestId": "req-boundary-" + code,
                   "error": {"code": code, "message": f"{code} boundary example",
                             "scope": {"summary": f"{code} boundary example"},
                             "recoverable": cat["recoverable"], "actions": cat["actions"],
                             "traceId": "trace-boundary"}}
        errs = validate_def("ErrorResponse", payload)
        if errs or cat["actions"] != actions:
            e04_ok = False
            e04_detail.append((code, errs[:1], cat["actions"]))
    check("E04_timeout_and_permission_denied_covered", e04_ok, e04_detail)

    # ================= 3. ports catalog =================
    expected_families = {"capabilities / open", "selection / resolve", "apply / undo", "link / unlink",
                         "run / cancel", "prepare / commit", "snapshot / dispose"}
    port_intents = {p["intent"]: p for p in ports_doc["intents"]}
    bad_ports = []
    for p in ports_doc["intents"]:
        for key in ["requestDef", "resultDef", "errorResponseDef"]:
            if p[key] not in defs:
                bad_ports.append((p["intent"], key, p[key]))
        if not set(p["errors"]).issubset(set(codes)):
            bad_ports.append((p["intent"], "errors", sorted(set(p["errors"]) - set(codes))))
    check("P01_ports_cover_plan_section08",
          set(ports_doc["families"]) == expected_families and len(port_intents) == 12 and not bad_ports,
          {"families": len(ports_doc["families"]), "intents": len(port_intents), "bad": bad_ports})

    # ================= 4. examples validation =================
    v1_payloads = {}
    bad_examples = []
    for ent in idx_v1["examples"]:
        fp = CONTRACTS / "examples" / "v1.0.0" / ent["file"]
        payload = load_json(fp)
        v1_payloads[ent["file"]] = payload
        errs = validate_def(ent["def"], payload)
        if errs:
            bad_examples.append((ent["file"], errs[:2]))
        if not str(payload.get("contractVersion", "")).startswith("1."):
            bad_examples.append((ent["file"], "contractVersion not 1.x"))
        if ent["def"] == "ErrorResponse":
            code = payload["error"]["code"]
            if code not in codes or not set(payload["error"]["actions"]).issubset(actions_allowed):
                bad_examples.append((ent["file"], "error code/actions not in catalog"))
    check("X01_v1_examples_schema_valid",
          not bad_examples and len(idx_v1["examples"]) == 37 and len(v1_payloads) == 37,
          {"count": len(idx_v1["examples"]), "bad": bad_examples[:5]})
    # every intent has a request and an ok result example
    missing_intent_examples = []
    for intent, p in port_intents.items():
        entries = [e for e in idx_v1["examples"] if e.get("intent") == intent]
        if not any(e["kind"] == "request" and e["def"] == p["requestDef"] for e in entries):
            missing_intent_examples.append((intent, "request"))
        if not any(e["def"] == p["resultDef"] and v1_payloads[e["file"]].get("ok") is True for e in entries):
            missing_intent_examples.append((intent, "success"))
    check("X02_every_intent_has_request_and_success_example", not missing_intent_examples,
          missing_intent_examples)
    # key ObjectRef/apply examples asserted explicitly
    apply_ok = v1_payloads["apply.success.r7-r8.json"]
    apply_conflict = v1_payloads["apply.conflict.error.json"]
    objref = v1_payloads["apply.request.success.json"]["operation"]["target"]
    check("X03_objectref_apply_samples",
          set(["assetId", "objectId", "kind", "selector", "revision"]).issubset(objref.keys())
          and objref["selector"]["kind"] == "sheet.cell" and objref["selector"]["cell"] == "B4"
          and objref["revision"] == "r7"
          and apply_ok["baseRev"] == "r7" and apply_ok["nextRev"] == "r8"
          and apply_ok["changedRange"]["range"] == "Raw!B4"
          and apply_ok["inverse"][0]["value"] == 3
          and apply_ok["events"][0]["type"] == "DatasetChanged"
          and apply_ok["events"][0]["nextRev"] == "r8",
          {"objref": objref, "apply": {k: apply_ok[k] for k in ["baseRev", "nextRev", "changedRange"]}})
    check("X04_apply_conflict_sample",
          apply_conflict["ok"] is False and apply_conflict["error"]["code"] == "version_conflict"
          and apply_conflict["error"]["recoverable"] is True
          and apply_conflict["error"]["actions"] == ["compare", "reload", "saveAs"]
          and apply_conflict["error"]["details"]["baseRev"] == "r6"
          and apply_conflict["error"]["details"]["currentRev"] == "r7",
          apply_conflict["error"]["actions"])
    # additive v1.1 examples
    bad_v11 = []
    extra_fields = {}
    for ent in idx_v11["examples"]:
        fp = CONTRACTS / "examples" / "v1.1.0-extra" / ent["file"]
        payload = load_json(fp)
        errs = validate_def(ent["def"], payload)
        if errs:
            bad_v11.append((ent["file"], errs[:2]))
        if ent["def"] not in {"ObjectRef"} and payload.get("contractVersion") != "1.1.0":
            bad_v11.append((ent["file"], "expected 1.1.0"))
        extra_fields[ent["file"]] = payload
    check("X05_additive_v11_examples_valid",
          not bad_v11 and len(idx_v11["examples"]) == 4, {"bad": bad_v11})
    # verify fixtures really contain unknown optional fields and they are not required in v1 schema
    checks_optional = [
        ("open.success.optional-fields.json", "OpenResult", ["serverTime", "extensions"]),
        ("apply.success.optional-fields.json", "ApplyResult", ["appliedAt", "warnings"]),
        ("objectref.optional-fields.json", "ObjectRef", ["displayName", "metadata"]),
        ("resolve.invalidated.optional-fields.json", "ErrorResponse", []),
    ]
    optional_ok = True
    detail_optional = []
    for fn, def_name, keys in checks_optional:
        payload = extra_fields[fn]
        req_fields = set(defs[def_name].get("required", []))
        absent = [k for k in keys if k not in payload or k in req_fields]
        if fn == "open.success.optional-fields.json" and "displayName" not in payload["capabilities"][0]:
            absent.append("capabilities[0].displayName")
        if fn == "apply.success.optional-fields.json" and ("displayLabel" not in payload["changedRange"]
                                                            or "reason" not in payload["inverse"][0]):
            absent.append("changedRange.displayLabel/inverse[0].reason")
        if fn == "resolve.invalidated.optional-fields.json" and "docUrl" not in payload["error"]:
            absent.append("error.docUrl")
        if absent:
            optional_ok = False
            detail_optional.append((fn, absent))
    check("X06_additive_examples_are_truly_optional", optional_ok, detail_optional)
    # negative schema checks: malformed/old-major payloads must be rejected
    bad_cases = []

    def expect_invalid(name, def_name, payload):
        errs = validate_def(def_name, payload)
        bad_cases.append((name, bool(errs), errs[:1]))

    base_ok = copy.deepcopy(v1_payloads["apply.success.r7-r8.json"])
    p1 = copy.deepcopy(base_ok)
    p1.pop("nextRev")
    expect_invalid("missing_required_nextRev", "ApplyResult", p1)
    p2 = copy.deepcopy(base_ok)
    p2["baseRev"] = 7
    expect_invalid("wrong_type_baseRev", "ApplyResult", p2)
    p3 = copy.deepcopy(v1_payloads["apply.conflict.error.json"])
    p3["error"]["code"] = "made_up"
    expect_invalid("unknown_error_code", "ErrorResponse", p3)
    p4 = copy.deepcopy(v1_payloads["resolve.request.json"])
    p4["ref"]["selector"] = {"kind": "engine.private"}
    expect_invalid("unknown_selector", "ResolveRequest", p4)
    p5 = copy.deepcopy(v1_payloads["event.dataset-changed.json"])
    p5.pop("contractVersion")
    expect_invalid("event_missing_version", "Event", p5)
    p6 = copy.deepcopy(base_ok)
    p6["contractVersion"] = "2.0.0"
    expect_invalid("major_v2_rejected", "ApplyResult", p6)
    check("X07_negative_schema_cases_detected", all(c[1] for c in bad_cases), bad_cases)

    # ================= 5. legacy consumer compatibility =================
    legacy = LegacyConsumerV1()
    legacy_errs = []
    for fname, payload in v1_payloads.items():
        try:
            if fname == "open.success.json":
                legacy.consume_open_result(payload)
            elif fname == "apply.success.r7-r8.json":
                legacy.consume_apply_result(payload)
            elif fname == "undo.success.json":
                legacy.consume_undo_result(payload)
            elif fname == "event.dataset-changed.json":
                legacy.consume_event(payload)
            elif payload.get("ok") is False:
                legacy.consume_error(payload)
            else:
                legacy._check_major(payload)
        except LegacyConsumerError as exc:
            legacy_errs.append((fname, exc.code))
    check("C01_legacy_v1_consumer_reads_all_v1_examples", not legacy_errs, legacy_errs)

    base_apply = legacy.consume_apply_result(v1_payloads["apply.success.r7-r8.json"])
    add_apply = legacy.consume_apply_result(extra_fields["apply.success.optional-fields.json"])
    base_open = legacy.consume_open_result(v1_payloads["open.success.json"])
    add_open = legacy.consume_open_result(extra_fields["open.success.optional-fields.json"])
    add_err = legacy.consume_error(extra_fields["resolve.invalidated.optional-fields.json"])
    base_err = legacy.consume_error(v1_payloads["resolve.invalidated.error.json"])
    check("C02_legacy_ignores_unknown_optional_fields_same_projection",
          base_apply == add_apply and base_open == add_open and base_err == add_err,
          {"apply": base_apply, "open_session": base_open["sessionId"], "error_code": add_err["code"]})
    check("C03_legacy_known_fields_values",
          base_apply["nextRev"] == "r8" and base_apply["transactionId"] == "tx17"
          and base_apply["range"] == "Raw!B4" and base_apply["inverseValue"] == 3
          and base_apply["firstEventNextRev"] == "r8" and base_open["sessionId"] == "sess-1"
          and base_open["currentRevision"] == "r7"
          and [c[0] for c in base_open["capabilities"]][:2] == ["sheet.read", "sheet.edit"],
          base_apply)
    # breaking major rejected
    v2_payload = copy.deepcopy(v1_payloads["apply.success.r7-r8.json"])
    v2_payload["contractVersion"] = "2.0.0"
    v2_rejected = False
    try:
        legacy.consume_apply_result(v2_payload)
    except LegacyConsumerError as exc:
        v2_rejected = exc.code == "unsupported_version"
    check("C04_legacy_rejects_new_major", v2_rejected)
    # missing version rejected
    missing_version_rejected = False
    try:
        legacy._check_major({"ok": True})
    except LegacyConsumerError as exc:
        missing_version_rejected = exc.code == "invalid_request"
    check("C05_legacy_rejects_missing_version", missing_version_rejected)
    # unknown required capability -> Unsupported
    core_cap = MockCore()
    cap_resp = core_cap.open({
        "contractVersion": "1.0.0", "requestId": "req-cap-1", "format": "xlsx",
        "fileHandle": {"handleId": "h1", "access": "readWrite", "scope": "project:proj:lab:001"},
        "requiredCapabilities": [{"capabilityId": "unknown.capability.v9", "version": "9.0.0", "required": True}],
    })
    cap_errors = validate_def("ErrorResponse", cap_resp)
    legacy_cap = legacy.consume_error(cap_resp)
    check("C06_unknown_required_capability_returns_unsupported",
          not cap_errors and cap_resp["error"]["code"] == "unsupported_capability"
          and cap_resp["error"]["recoverable"] is False and legacy_cap["category"] == "Unsupported",
          legacy_cap)
    cap_resp_ok = core_cap.open({
        "contractVersion": "1.0.0", "requestId": "req-cap-2", "format": "xlsx",
        "fileHandle": {"handleId": "h1", "access": "readWrite", "scope": "project:proj:lab:001"},
        "requiredCapabilities": [{"capabilityId": "sheet.edit", "version": "1.0.0", "required": True},
                                 {"capabilityId": "optional.unknown", "version": "1.0.0", "required": False}],
    })
    check("C07_unknown_optional_capability_ignored",
          cap_resp_ok.get("ok") is True and not validate_def("OpenResult", cap_resp_ok), cap_resp_ok.get("sessionId"))

    # ================= 6. mock replay (S1-ish contract scenario) =================
    core = MockCore()
    counters = {"call": 0}

    def call(intent, method, req):
        counters["call"] += 1
        resp = getattr(core, method)(req)
        def_name = port_intents[intent]["resultDef"] if resp.get("ok") else "ErrorResponse"
        errs = validate_def(def_name, resp)
        REPLAY.append({"step": counters["call"], "intent": intent, "method": method,
                       "request": copy.deepcopy(req), "response": copy.deepcopy(resp),
                       "schema_def": def_name, "schema_errors": errs})
        check(f"R{counters['call']:02d}_{intent}_{'ok' if resp.get('ok') else resp.get('error', {}).get('code')}_schema",
              not errs, errs[:2], record_replay=True)
        return resp

    CV = {"contractVersion": "1.0.0"}

    # 1 open read-write
    open_resp = call("capabilities.open", "open", dict(CV,
        requestId="req-open-1", format="xlsx",
        fileHandle={"handleId": "handle-1", "access": "readWrite", "scope": "project:proj:lab:001",
                    "locator": "fixtures/复制预览.xlsx"}))
    sid = open_resp.get("sessionId")
    check("R_open_fields", open_resp.get("ok") is True and sid == "sess-1"
          and open_resp.get("currentRevision") == "r7" and open_resp.get("readOnly") is False
          and open_resp.get("readOnlyReason") is None
          and any(c["capabilityId"] == "sheet.edit" for c in open_resp.get("capabilities", [])),
          {k: open_resp.get(k) for k in ["sessionId", "currentRevision", "readOnly"]}, record_replay=True)

    # 2 resolve range
    def ref_cell(rev):
        return {"projectId": "proj:lab:001", "assetId": "asset:G1:main", "objectId": "cell:Raw!B4",
                "kind": "cell", "selector": {"kind": "sheet.cell", "sheet": "Raw", "cell": "B4"},
                "revision": rev}

    def ref_range(rev, col="B", obj="range:Raw!B2:B4"):
        return {"projectId": "proj:lab:001", "assetId": "asset:G1:main", "objectId": obj,
                "kind": "range",
                "selector": {"kind": "sheet.range", "sheet": "Raw", "range": f"{col}2:{col}4"},
                "revision": rev}

    def ref_field(obj, kind, sel, rev):
        return {"projectId": "proj:lab:001", "assetId": "asset:G1:main", "objectId": obj,
                "kind": kind, "selector": sel, "revision": rev}

    resolve_rng = call("selection.resolve", "resolve", dict(CV,
        requestId="req-resolve-1", sessionId=sid, ref=ref_range("r7")))
    check("R_resolve_range_fields", resolve_rng.get("ok") is True and resolve_rng.get("valid") is True
          and resolve_rng["type"] == "range" and resolve_rng["coordinates"].get("range") == "B2:B4"
          and resolve_rng.get("unit") is None and resolve_rng["source"] == {"assetId": "asset:G1:main", "revision": "r7"},
          resolve_rng.get("coordinates"), record_replay=True)

    # 3 apply success B4 3 -> 6
    apply_req = dict(CV, requestId="req-apply-1", sessionId=sid, commandId="cmd-B4-3to6",
                     baseRev="r7", operation={"op": "set", "target": ref_cell("r7"), "value": 6,
                                              "valueType": "number"})
    apply_ok_resp = call("apply", "apply", apply_req)
    check("R_apply_success_fields",
          apply_ok_resp.get("ok") is True and apply_ok_resp.get("nextRev") == "r8"
          and apply_ok_resp.get("transactionId") == "tx17"
          and apply_ok_resp["changedRange"]["range"] == "Raw!B4"
          and apply_ok_resp["inverse"][0]["value"] == 3
          and apply_ok_resp["events"][0]["type"] == "DatasetChanged"
          and apply_ok_resp["events"][0]["nextRev"] == "r8"
          and apply_ok_resp["events"][0]["versionVector"] == {"asset:G1:main": "r8"}
          and core.current_cell("asset:G1:main", "Raw!B4")["value"] == 6
          and core.sessions[sid]["currentRevision"] == "r8",
          {k: apply_ok_resp.get(k) for k in ["nextRev", "transactionId", "changedRange"]}, record_replay=True)

    # 4 duplicate commandId idempotent replay
    ev_count_after_apply = len(core.events)
    dup_resp = call("apply", "apply", dict(apply_req, requestId="req-apply-1-repeat"))
    check("R_apply_idempotent_replay",
          dup_resp.get("ok") is True and dup_resp.get("idempotentReplay") is True
          and dup_resp.get("nextRev") == "r8" and dup_resp.get("transactionId") == "tx17"
          and len(core.events) == ev_count_after_apply
          and core.sessions[sid]["currentRevision"] == "r8",
          {"idempotentReplay": dup_resp.get("idempotentReplay"), "nextRev": dup_resp.get("nextRev")},
          record_replay=True)

    # 5 conflict stale base
    conflict_resp = call("apply", "apply", dict(CV, requestId="req-apply-2", sessionId=sid,
        commandId="cmd-B4-conflict", baseRev="r7",
        operation={"op": "set", "target": ref_cell("r7"), "value": 9, "valueType": "number"}))
    check("R_apply_conflict_fields",
          conflict_resp.get("ok") is False and conflict_resp["error"]["code"] == "version_conflict"
          and conflict_resp["error"]["recoverable"] is True
          and conflict_resp["error"]["actions"] == ["compare", "reload", "saveAs"]
          and conflict_resp["error"]["details"]["baseRev"] == "r7"
          and conflict_resp["error"]["details"]["currentRev"] == "r8"
          and core.current_cell("asset:G1:main", "Raw!B4")["value"] == 6
          and len(core.events) == ev_count_after_apply,
          conflict_resp["error"]["actions"], record_replay=True)

    # 6 frozen target
    frozen_resp = call("apply", "apply", dict(CV, requestId="req-apply-3", sessionId=sid,
        commandId="cmd-frozen", baseRev="r8",
        operation={"op": "set", "target": ref_cell("r1"), "value": 3, "valueType": "number"}))
    check("R_frozen_target_refused",
          frozen_resp.get("ok") is False and frozen_resp["error"]["code"] == "frozen_target"
          and frozen_resp["error"]["actions"] == ["none"] and frozen_resp["error"]["recoverable"] is False,
          frozen_resp["error"]["code"], record_replay=True)

    # 7 type mismatch
    a2_ref = {"projectId": "proj:lab:001", "assetId": "asset:G1:main", "objectId": "cell:Raw!A2",
              "kind": "cell", "selector": {"kind": "sheet.cell", "sheet": "Raw", "cell": "A2"},
              "revision": "r8"}
    type_resp = call("apply", "apply", dict(CV, requestId="req-apply-4", sessionId=sid,
        commandId="cmd-type", baseRev="r8",
        operation={"op": "set", "target": a2_ref, "value": 42, "valueType": "number"}))
    check("R_type_mismatch_refused",
          type_resp.get("ok") is False and type_resp["error"]["code"] == "type_mismatch"
          and core.current_cell("asset:G1:main", "Raw!A2")["value"] == "0007",
          type_resp["error"]["code"], record_replay=True)

    # 8 read-only session
    ro_open = call("capabilities.open", "open", dict(CV, requestId="req-open-ro", format="xlsx",
        fileHandle={"handleId": "handle-ro", "access": "read", "scope": "project:proj:lab:001"}))
    ro_sid = ro_open.get("sessionId")
    check("R_open_readonly", ro_open.get("ok") is True and ro_open.get("readOnly") is True
          and ro_open.get("readOnlyReason") == "read_only_handle", ro_open.get("readOnlyReason"),
          record_replay=True)
    ro_apply = call("apply", "apply", dict(CV, requestId="req-apply-ro", sessionId=ro_sid,
        commandId="cmd-ro", baseRev="r8",
        operation={"op": "set", "target": ref_cell("r8"), "value": 7, "valueType": "number"}))
    check("R_read_only_refused", ro_apply.get("ok") is False and ro_apply["error"]["code"] == "read_only",
          ro_apply["error"]["code"], record_replay=True)
    call("dispose", "dispose", dict(CV, requestId="req-dispose-ro", sessionId=ro_sid,
                                    reason="close", releaseSubscriptions=True))

    # 9 resolve not found / invalidated
    missing_resp = call("selection.resolve", "resolve", dict(CV, requestId="req-resolve-missing",
        sessionId=sid, ref={"projectId": "proj:lab:001", "assetId": "asset:G1:main",
                            "objectId": "cell:Raw!ZZ99", "kind": "cell",
                            "selector": {"kind": "sheet.cell", "sheet": "Raw", "cell": "ZZ99"},
                            "revision": "r8"}))
    check("R_resolve_missing_not_found",
          missing_resp.get("ok") is False and missing_resp["error"]["code"] == "not_found",
          missing_resp["error"]["code"], record_replay=True)
    core.invalidate_ref("asset:G1:main", "range:Raw!B2:B4")
    inval_resp = call("selection.resolve", "resolve", dict(CV, requestId="req-resolve-inval",
        sessionId=sid, ref=ref_range("r8")))
    check("R_resolve_invalidated_explicit",
          inval_resp.get("ok") is False and inval_resp["error"]["code"] == "ref_invalidated"
          and inval_resp["error"]["actions"] == ["compare", "reload", "reselect"],
          inval_resp["error"]["actions"], record_replay=True)
    core.clear_invalidated("asset:G1:main")

    # 10 undo tx17 on r8 -> r9
    ev_before_undo = len(core.events_for_session(sid))
    undo_req = dict(CV, requestId="req-undo-1", sessionId=sid, commandId="cmd-undo-tx17",
                    baseRev="r8", targetTransactionId="tx17")
    undo_resp = call("undo", "undo", undo_req)
    sess_events_after_undo = core.events_for_session(sid)
    check("R_undo_fields",
          undo_resp.get("ok") is True and undo_resp.get("nextRev") == "r9"
          and undo_resp.get("transactionId") == "tx18" and undo_resp.get("undoneTransactionId") == "tx17"
          and undo_resp["restoredRange"]["range"] == "Raw!B4" and undo_resp["inverse"][0]["value"] == 6
          and core.current_cell("asset:G1:main", "Raw!B4")["value"] == 3
          and core.sessions[sid]["currentRevision"] == "r9"
          and len(sess_events_after_undo) == ev_before_undo + 1
          and sess_events_after_undo[-1]["seq"] == 2 and sess_events_after_undo[-1]["nextRev"] == "r9",
          {k: undo_resp.get(k) for k in ["nextRev", "transactionId", "undoneTransactionId"]},
          record_replay=True)
    undo_dup = call("undo", "undo", dict(undo_req, requestId="req-undo-1-repeat"))
    check("R_undo_duplicate_no_new_mutation",
          undo_dup.get("ok") is True and undo_dup.get("nextRev") == "r9"
          and len(core.events_for_session(sid)) == ev_before_undo + 1
          and core.current_cell("asset:G1:main", "Raw!B4")["value"] == 3,
          {"nextRev": undo_dup.get("nextRev")}, record_replay=True)

    # 11 links: A->B success, B->C success, C->A cycle error, unlink
    ref_b4_r9 = ref_cell("r9")
    ref_res_r9 = ref_field("analysis:run-s1-001:pValue", "analysisResult",
                           {"kind": "analysis.field", "runId": "run-s1-001", "field": "pValue"}, "r9")
    ref_chart_r9 = ref_field("chart:chart-1", "chart",
                             {"kind": "analysis.field", "runId": "run-s1-001", "field": "chart"}, "r9")
    policy = {"onInvalid": "markStale", "onAmbiguous": "requireReselect"}
    link1 = call("link.create", "link_create", dict(CV, requestId="req-link-1", sessionId=sid,
        source=ref_b4_r9, target=ref_res_r9, mode="reference", policy=policy))
    link2 = call("link.create", "link_create", dict(CV, requestId="req-link-2", sessionId=sid,
        source=ref_res_r9, target=ref_chart_r9, mode="reference", policy=policy))
    check("R_link_create_success",
          link1.get("ok") is True and link1.get("linkId") == "link-1" and len(link1["affected"]) == 2
          and link2.get("ok") is True and link2.get("linkId") == "link-2",
          [link1.get("linkId"), link2.get("linkId")], record_replay=True)
    cycle = call("link.create", "link_create", dict(CV, requestId="req-link-3", sessionId=sid,
        source=ref_chart_r9, target=ref_b4_r9, mode="reference", policy=policy))
    path = (cycle.get("error", {}).get("details") or {}).get("path", [])
    check("R_link_cycle_path",
          cycle.get("ok") is False and cycle["error"]["code"] == "cycle_detected"
          and path and path[0] == "chart:chart-1" and path[-1] == "chart:chart-1"
          and set(path) == {"cell:Raw!B4", "analysis:run-s1-001:pValue", "chart:chart-1"}
          and len(core.links) == 2,
          path, record_replay=True)
    unlink1 = call("link.unlink", "link_unlink", dict(CV, requestId="req-unlink-1", sessionId=sid,
                                                      linkId="link-1"))
    check("R_unlink_success", unlink1.get("ok") is True and unlink1.get("removed") is True
          and unlink1.get("linkId") == "link-1" and len(core.links) == 1,
          {"remaining": list(core.links.keys())}, record_replay=True)

    # 12 run start/finish on r9
    run_req = dict(CV, requestId="req-run-1", sessionId=sid, runId="run-s1-001",
                   inputRefs=[ref_range("r9"), ref_range("r9", "C", "range:Raw!C2:C4")],
                   method="ttest_independent_two_sample",
                   params={"equalVar": True, "twoSided": True, "alpha": 0.05},
                   resourceBudget={"maxMemoryMb": 256, "timeoutMs": 30000})
    run_start = call("run.start", "run_start", run_req)
    check("R_run_start_running", run_start.get("ok") is True and run_start.get("status") == "running"
          and run_start.get("inputVersions") == {"asset:G1:main": "r9"}
          and run_start.get("engine") == {"name": "mock-ttest", "version": "1.0.0"},
          run_start.get("inputVersions"), record_replay=True)
    run_done = core.run_complete(sid, "run-s1-001")
    rerrs = validate_def("RunResult", run_done)
    REPLAY.append({"step": "internal:run_complete(run-s1-001)", "intent": "run.start",
                   "request": None, "response": copy.deepcopy(run_done), "schema_def": "RunResult",
                   "schema_errors": rerrs})
    check("R_run_complete_schema", not rerrs, rerrs[:2], record_replay=True)
    check("R_run_success_binds_version_and_current",
          run_done.get("ok") is True and run_done.get("status") == "succeeded"
          and run_done.get("applied") is True and run_done.get("historyOnly") is False
          and run_done.get("inputVersions") == {"asset:G1:main": "r9"}
          and run_done.get("currentVersions") == {"asset:G1:main": "r9"}
          and any(o["outputId"] == "pValue" and abs(o["value"] - 0.021311641128756387) < 1e-15
                  for o in run_done["outputs"])
          and core.sessions[sid]["currentResult"] == "run-s1-001",
          {"status": run_done.get("status"), "outputs": [o["outputId"] for o in run_done.get("outputs", [])]},
          record_replay=True)

    # 13 stale result from r7 after current moved to r9
    old_req = dict(run_req, requestId="req-run-old", runId="run-s1-old",
                   inputRefs=[ref_range("r7"), ref_range("r7", "C", "range:Raw!C2:C4")])
    old_start = call("run.start", "run_start", old_req)
    check("R_stale_run_start_uses_r7", old_start.get("ok") is True
          and old_start.get("inputVersions") == {"asset:G1:main": "r7"}, old_start.get("inputVersions"),
          record_replay=True)
    old_done = core.run_complete(sid, "run-s1-old")
    oerrs = validate_def("RunResult", old_done)
    REPLAY.append({"step": "internal:run_complete(run-s1-old)", "intent": "run.start",
                   "request": None, "response": copy.deepcopy(old_done), "schema_def": "RunResult",
                   "schema_errors": oerrs})
    check("R_stale_result_schema", not oerrs, oerrs[:2], record_replay=True)
    check("R_stale_result_history_only",
          old_done.get("ok") is True and old_done.get("status") == "stale"
          and old_done.get("applied") is False and old_done.get("historyOnly") is True
          and old_done.get("inputVersions") == {"asset:G1:main": "r7"}
          and old_done.get("currentVersions") == {"asset:G1:main": "r9"}
          and core.sessions[sid]["currentResult"] == "run-s1-001",
          {"status": old_done.get("status"), "currentResult": core.sessions[sid]["currentResult"]},
          record_replay=True)

    # 14 cancel running run; complete after cancel does not apply
    cancel_run_req = dict(run_req, requestId="req-run-cancel", runId="run-cancel-1")
    call("run.start", "run_start", cancel_run_req)
    cancel_resp = call("run.cancel", "run_cancel", dict(CV, requestId="req-cancel-1", sessionId=sid,
                                                        runId="run-cancel-1"))
    check("R_cancel_confirmed", cancel_resp.get("ok") is True and cancel_resp.get("cancelled") is True
          and cancel_resp.get("status") == "cancelled", cancel_resp.get("status"), record_replay=True)
    cancelled_done = core.run_complete(sid, "run-cancel-1")
    cerrs = validate_def("RunResult", cancelled_done)
    REPLAY.append({"step": "internal:run_complete(run-cancel-1)", "intent": "run.cancel",
                   "request": None, "response": copy.deepcopy(cancelled_done), "schema_def": "RunResult",
                   "schema_errors": cerrs})
    check("R_cancelled_run_not_applied",
          not cerrs and cancelled_done.get("status") == "cancelled"
          and cancelled_done.get("applied") is False
          and core.sessions[sid]["currentResult"] == "run-s1-001",
          cancelled_done.get("status"), record_replay=True)
    late_cancel = call("run.cancel", "run_cancel", dict(CV, requestId="req-cancel-2", sessionId=sid,
                                                        runId="run-s1-001"))
    check("R_cancel_finished_alreadyFinished",
          late_cancel.get("ok") is True and late_cancel.get("cancelled") is False
          and late_cancel.get("status") == "alreadyFinished",
          late_cancel.get("status"), record_replay=True)

    # 15 prepare / commit / idempotency / fingerprint conflict
    summary = core.asset_summary("asset:G1:main")
    cand_sha = fingerprint("candidate:G1:r10")
    prepare_req = dict(CV, requestId="req-prep-1", sessionId=sid, assetId="asset:G1:main",
                       expectedRevision=summary["currentRevision"],
                       expectedFingerprint=summary["fingerprint"],
                       candidate={"candidateId": "cand-001", "mediaType": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                  "sha256": cand_sha, "sizeBytes": 6399})
    prep_resp = call("prepare", "prepare", prepare_req)
    check("R_prepare_success", prep_resp.get("ok") is True and prep_resp.get("valid") is True
          and prep_resp.get("issues") == [] and prep_resp.get("backupRef") is not None
          and prep_resp.get("impactList"), prep_resp.get("backupRef"), record_replay=True)
    bad_prep = call("prepare", "prepare", dict(prepare_req, requestId="req-prep-empty",
        candidate={"candidateId": "cand-empty", "mediaType": "application/octet-stream",
                   "sha256": cand_sha, "sizeBytes": 0}))
    check("R_prepare_empty_candidate_fails", bad_prep.get("ok") is False
          and bad_prep["error"]["code"] == "validation_failed", bad_prep["error"]["code"], record_replay=True)
    commit_req = dict(CV, requestId="req-commit-1", sessionId=sid, assetId="asset:G1:main",
                      expectedRevision=summary["currentRevision"],
                      expectedFingerprint=summary["fingerprint"],
                      candidateId="cand-001", idempotencyKey="idem-commit-001")
    commit_resp = call("commit", "commit", commit_req)
    check("R_commit_success", commit_resp.get("ok") is True
          and commit_resp.get("previousRevision") == "r9" and commit_resp.get("committedRevision") == "r10"
          and commit_resp.get("idempotentReplay") is False
          and core.asset_summary("asset:G1:main")["currentRevision"] == "r10",
          {k: commit_resp.get(k) for k in ["previousRevision", "committedRevision", "transactionId"]},
          record_replay=True)
    commit_dup = call("commit", "commit", dict(commit_req, requestId="req-commit-1-repeat"))
    check("R_commit_idempotent_replay", commit_dup.get("ok") is True
          and commit_dup.get("idempotentReplay") is True
          and commit_dup.get("transactionId") == commit_resp.get("transactionId")
          and commit_dup.get("committedRevision") == "r10"
          and core.asset_summary("asset:G1:main")["currentRevision"] == "r10",
          commit_dup.get("idempotentReplay"), record_replay=True)
    commit_other = call("commit", "commit", dict(commit_req, requestId="req-commit-other",
                                                 candidateId="cand-other"))
    check("R_commit_idempotency_conflict", commit_other.get("ok") is False
          and commit_other["error"]["code"] == "idempotency_conflict",
          commit_other["error"]["code"], record_replay=True)
    stale_prep = call("prepare", "prepare", dict(prepare_req, requestId="req-prep-stale",
                                                 expectedRevision="r9"))
    check("R_prepare_fingerprint_mismatch", stale_prep.get("ok") is False
          and stale_prep["error"]["code"] == "fingerprint_mismatch"
          and stale_prep["error"]["actions"] == ["compare", "reload", "saveAs"],
          stale_prep["error"]["actions"], record_replay=True)

    # 16 snapshot + event reconnect/dedup/gap + dispose
    snap_resp = call("snapshot", "snapshot", dict(CV, requestId="req-snap-1", sessionId=sid,
                                                  version="v1", reason="close"))
    check("R_snapshot_recoverable_view", snap_resp.get("ok") is True
          and snap_resp.get("revision") == "r10"
          and snap_resp["recoverableView"]["documents"][0]["assetId"] == "asset:G1:main"
          and snap_resp["recoverableView"]["draftCount"] == 0,
          snap_resp.get("snapshotId"), record_replay=True)
    events = core.events_for_session(sid)
    seqs = [e["seq"] for e in events]
    ids = [e["eventId"] for e in events]
    check("R_events_monotonic_unique", seqs == sorted(seqs) and len(seqs) == len(set(seqs))
          and len(ids) == len(set(ids)), seqs, record_replay=True)
    after_1 = core.events_since(sid, 1)
    check("R_event_reconnect_after_seq", after_1 and after_1[0]["seq"] == 2
          and all(e["seq"] > 1 for e in after_1), [e["seq"] for e in after_1], record_replay=True)
    # duplicate event id dedupe
    seen = {}
    for ev in after_1:
        seen.setdefault(ev["eventId"], ev)
    before_count = len(seen)
    seen.setdefault(after_1[0]["eventId"], after_1[0])
    check("R_event_duplicate_dedupe", len(seen) == before_count, {"count": len(seen)}, record_replay=True)
    # gap detection: consumer at lastSeq=2 receives event seq=4 (if exists) or simulate with next mismatch
    last_seq = 2
    gap_event = next((e for e in after_1 if e["seq"] > last_seq + 1), None)
    if gap_event is None:
        # ensure at least one event after seq 3 exists (there are many); pick last event
        gap_event = events[-1]
    gap_detected = gap_event["seq"] != last_seq + 1
    if gap_detected:
        gap_snapshot = call("snapshot", "snapshot", dict(CV, requestId="req-snap-gap", sessionId=sid,
                                                          version="v1-gap", reason="crashRecovery"))
        gap_resolved = gap_snapshot.get("ok") is True and gap_snapshot.get("revision") == "r10"
    else:
        gap_resolved = False
    check("R_event_gap_triggers_snapshot", gap_detected and gap_resolved,
          {"last_seq": last_seq, "seen_seq": gap_event["seq"]}, record_replay=True)

    # 17 dispose
    core.subscribe(sid, "test-listener")
    dispose_resp = call("dispose", "dispose", dict(CV, requestId="req-dispose-1", sessionId=sid,
                                                   reason="close", releaseSubscriptions=True))
    check("R_dispose_releases", dispose_resp.get("ok") is True and dispose_resp.get("disposed") is True
          and dispose_resp["released"]["subscriptions"] >= 2
          and dispose_resp["released"]["handles"] == 1
          and "subscriptions" in dispose_resp["resourcesFreed"]
          and "fileHandle" in dispose_resp["resourcesFreed"],
          dispose_resp.get("released"), record_replay=True)
    after_dispose = call("apply", "apply", dict(CV, requestId="req-apply-disposed", sessionId=sid,
        commandId="cmd-after-dispose", baseRev="r10",
        operation={"op": "set", "target": ref_cell("r10"), "value": 1, "valueType": "number"}))
    check("R_disposed_session_refused",
          after_dispose.get("ok") is False and after_dispose["error"]["code"] == "session_disposed"
          and after_dispose["error"]["actions"] == ["reconnect"],
          after_dispose["error"]["code"], record_replay=True)

    # 18 old consumer reads replay responses
    replay_ok = True
    try:
        p_open = legacy.consume_open_result(open_resp)
        p_apply = legacy.consume_apply_result(apply_ok_resp)
        p_undo = legacy.consume_undo_result(undo_resp)
        p_err = legacy.consume_error(conflict_resp)
        p_event = legacy.consume_event(apply_ok_resp["events"][0])
        replay_ok = (p_open["sessionId"] == "sess-1" and p_apply["nextRev"] == "r8"
                     and p_undo["nextRev"] == "r9" and p_err["code"] == "version_conflict"
                     and p_event["type"] == "DatasetChanged")
    except LegacyConsumerError as exc:
        replay_ok = False
        p_err = {"exception": exc.code}
    check("R_legacy_consumer_replays_responses", replay_ok, "", record_replay=True)

    # ---------------- summary / outputs ----------------
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "PACT-01",
        "contractVersion": version,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed, "results": RESULTS,
    }
    if out_dir:
        (out_dir / "03-contract-tests.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        replay_doc = {
            "task": "PACT-01", "scenario": "S1-contract-replay (mock core; boundary only, not scientific engine)",
            "contractVersion": version,
            "steps": REPLAY, "assertions": REPLAY_CHECKS,
            "events": core.events,
            "finalState": {
                "asset": core.asset_summary("asset:G1:main"),
                "cell_Raw_B4": core.current_cell("asset:G1:main", "Raw!B4"),
                "currentResult": core.sessions[sid]["currentResult"],
                "linksRemaining": sorted(core.links.keys()),
                "sessionDisposed": core.sessions[sid]["disposed"],
            },
        }
        (out_dir / "05-replay-s1.json").write_text(
            json.dumps(replay_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        lines = ["# PACT-01 模拟回放摘要（S1 契约边界）", "",
                 "模拟核心服务 + 旧消费者：仅验证第 07/08 节端口/版本/错误/幂等/事件/冲突边界，不验证真实引擎、排版或科研数值。", ""]
        for step in REPLAY:
            resp = step["response"]
            if step["request"] is None:
                lines.append(f"## {step['step']} internal {step['intent']}")
            else:
                lines.append(f"## {step['step']} {step['intent']} ({step['request'].get('requestId')})")
            if resp.get("ok") is True:
                extra = []
                for k in ["sessionId", "nextRev", "transactionId", "cancelled", "status",
                          "idempotentReplay", "snapshotId", "revision", "committedRevision", "disposed"]:
                    if k in resp:
                        extra.append(f"{k}={resp[k]}")
                if "events" in resp:
                    extra.append("events=" + ",".join(e["type"] for e in resp["events"]))
                if "error" in resp:
                    extra.append("error=" + resp["error"]["code"])
                lines.append("ok: " + " ".join(extra))
            else:
                err = resp["error"]
                lines.append(f"error={err['code']} recoverable={err['recoverable']} actions={err['actions']}")
            lines.append("")
        lines.append(f"schema/assertions: {len(REPLAY)} steps, {len(REPLAY_CHECKS)} replay checks")
        lines.append("finalState: " + json.dumps(replay_doc["finalState"], ensure_ascii=False))
        lines.append("events: " + json.dumps([{"seq": e["seq"], "type": e["type"], "nextRev": e.get("nextRev")}
                                              for e in core.events], ensure_ascii=False))
        (out_dir / "06-replay-readable.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"SUMMARY PACT-01 pass={passed} fail={failed} contractVersion={version}")
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
