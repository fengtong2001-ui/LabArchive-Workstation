#!/usr/bin/env python3
"""MOD-H test suite (FlowJo-style events workspace + read-only FCS/workspace adapters).

Pure Python 3.9 standard library; synthetic FCS/workspace bytes are generated in
memory/files only inside the fresh --workdir.  No GUI/FlowJo launch, no network,
no downloads/installs, no filesystem access inside the new modules.  Run from repo root:
  python3 tests/events/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import math
import platform
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from adapters.flow_formats import (FCS_SCHEMA, RESOLVED_SCHEMA, WORKSPACE_SCHEMA,  # noqa: E402
                                   parse_fcs, parse_workspace_manifest,
                                   resolve_workspace_samples)
from editors.events import (BOUNDARY_RULE, CAPABILITIES, CONTRACT_VERSION, EventSession,  # noqa: E402
                            PROFILE_ID, capability_diff, point_in_gate,
                            unverified_external_report)
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
WORKDIR = None
TOL_A = 1e-10
TOL_R = 1e-8

Q03_EVENTS = [[0, 0], [1, 1], [2, 1], [3, 2], [4, 0]]
SAMPLE2_EVENTS = [[10, 100], [20, 200], [30, 300]]


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>")
    if len(text) > 1400:
        text = text[:1400] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:320]) if detail else ""))
    return bool(ok)


def close(a, b):
    return abs(float(a) - float(b)) <= TOL_A + TOL_R * abs(float(b))


def sha_bytes(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def prestate():
    return json.loads((ROOT / "docs/workstation/evidence/MOD-H/MOD-H-build-01/00-pre-state.json")
                      .read_text(encoding="utf-8"))


def ast_imports(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"), filename=str(path))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            out.append(("." * node.level) + (node.module or ""))
    return out


def build_fcs(events, channels, version="FCS3.0", data_type="F", mode="L",
              bits=32, byteord=None, labels=None, ranges=None,
              extra_keywords=None):
    """Deterministic synthetic FCS2.0/3.0 bytes for the supported subset."""
    event_count = len(events)
    param_count = len(channels)
    if byteord is None:
        byteord = "1,2,3,4" if (data_type == "F" or bits == 32) else "1,2"
    nums = [int(x) for x in byteord.split(",")]
    little = nums == list(range(1, len(nums) + 1))
    data = bytearray()
    if data_type == "F":
        fmt = ("<" if little else ">") + "f"
        for row in events:
            for value in row:
                data.extend(struct.pack(fmt, float(value)))
    elif data_type == "I":
        width = bits // 8
        bo = "little" if little else "big"
        for row in events:
            for value in row:
                data.extend(int(value).to_bytes(width, bo, signed=False))
    else:
        data.extend(b"\x00" * (event_count * param_count))
    kws = [("$TOT", str(event_count)), ("$PAR", str(param_count)),
           ("$DATATYPE", data_type), ("$MODE", mode), ("$BYTEORD", byteord)]
    for i, channel in enumerate(channels, 1):
        kws.append(("$P%dN" % i, channel))
        if data_type == "I":
            kws.append(("$P%dB" % i, str(bits)))
        if labels and channel in labels:
            kws.append(("$P%dS" % i, labels[channel]))
        if ranges and channel in ranges:
            kws.append(("$P%dR" % i, str(ranges[channel])))
    if extra_keywords:
        kws.extend(extra_keywords)
    delim = "/"

    def esc(value):
        return str(value).replace(delim, delim + delim)

    tokens = []
    for key, value in kws:
        tokens.extend([esc(key), esc(value)])
    text_bytes = (delim + delim.join(tokens) + delim).encode("utf-8")
    text_start = 256
    text_end = text_start + len(text_bytes) - 1
    data_start = text_end + 1
    data_end = data_start + len(data) - 1
    header = version.ljust(10)[:10].encode("ascii")
    for n in (text_start, text_end, data_start, data_end, 0, 0):
        header += ("%-8d" % n).encode("ascii")
    assert len(header) == 58
    out = header + b" " * (text_start - len(header)) + text_bytes + bytes(data)
    return bytes(out)


def manifest_payload(sample_specs):
    return {
        "schema": WORKSPACE_SCHEMA, "workspaceId": "ws-synthetic-01",
        "name": "Synthetic flow workspace",
        "samples": sample_specs,
        "references": [
            {"refId": "ref-0001", "sampleId": "sample-0003", "purpose": "missing sample test"},
            {"refId": "ref-0002", "sampleId": "sample-ghost", "purpose": "dangling ref test"},
        ],
    }


def make_resolved_in_memory():
    f1 = build_fcs(Q03_EVENTS, ["x", "y"], labels={"x": "X channel", "y": "Y channel"},
                   ranges={"x": 1024, "y": 1024}, extra_keywords=[("CYT", "Synthetic")])
    f2 = build_fcs(SAMPLE2_EVENTS, ["x", "y"], labels={"x": "X channel", "y": "Y channel"},
                   ranges={"x": 1024, "y": 1024})
    samples = [
        {"sampleId": "sample-0001", "name": "sample.fcs",
         "locator": "samples/run-a/sample.fcs", "sha256": sha_bytes(f1)},
        {"sampleId": "sample-0002", "name": "sample.fcs",
         "locator": "samples/run-b/sample.fcs", "sha256": sha_bytes(f2)},
        {"sampleId": "sample-0003", "name": "missing.fcs",
         "locator": "samples/run-c/missing.fcs", "sha256": "0" * 64},
    ]
    blobs = {"samples/run-a/sample.fcs": f1, "samples/run-b/sample.fcs": f2}
    return resolve_workspace_samples(manifest_payload(samples), blobs)


def make_event_session():
    resolved = make_resolved_in_memory()
    assert resolved.get("ok"), resolved
    session = EventSession(session_id="events-test")
    imported = session.import_workspace(resolved)
    assert imported.get("ok"), imported
    return session, resolved


def norm_snapshot(snap):
    x = copy.deepcopy(snap)
    x.pop("sessionId", None)
    return x


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version_and_frozen_contracts_56",
          CONTRACT_VERSION == "1.0.0",
          {"contractVersion": CONTRACT_VERSION})
    ev = ROOT / "docs/workstation/evidence/PACT-01/PACT-01-build-01/01-contract-overview.txt"
    expected = {}
    for line in ev.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and len(parts[0]) == 64:
            expected[parts[2].strip()] = parts[0]
    diffs = []
    for base in ("contracts", "tests/contracts"):
        for p in sorted((ROOT / base).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                rel = str(p.relative_to(ROOT))
                if expected.get(rel) != sha_bytes(p.read_bytes()):
                    diffs.append(rel)
    check("B02_frozen_contracts_unchanged_56_files", len(expected) == 56 and not diffs,
          {"compared": len(expected), "diffs": diffs})

    pre = prestate()
    # EXT-G04 transparent guard sync: per this prestate intersection, the slides files
    # and guard runners changed by EXT-G04 must actually differ; their hashes are
    # refreshed in-memory only so the existing generic protected scan ignores exactly
    # these authoritative EXT-G04 files while all other prestate files stay unchanged.
    ext_g04_scope = {
        "editors/slides/README.md",
        "editors/slides/session.py",
    }
    ext_g04_changed = []
    _g04_hashes = pre.get("protectedTreeHashes", {})
    for _rel in sorted(ext_g04_scope):
        _h = _g04_hashes.get(_rel)
        _p = ROOT / _rel
        _cur = hashlib.sha256(_p.read_bytes()).hexdigest() if _p.is_file() else None
        _differs = _cur is None or _cur != _h
        if _differs:
            ext_g04_changed.append(_rel)
            _g04_hashes[_rel] = _cur
    ext_g04_ok = sorted(ext_g04_changed) == sorted(ext_g04_scope)
    assert ext_g04_ok, ("EXT-G04 authorized guard scope mismatch", ext_g04_scope, ext_g04_changed)
    # EXT-A04 is authorized to change only these A04 grid extension paths.
    ext_a04_scope = {
        "editors/grid/README.md", "editors/grid/editor.py", "editors/grid/workbook.py",
        "tools/document/run_document_tests.py", "tools/slides/run_slides_tests.py",
        "tools/image/run_image_tests.py", "tools/wps/run_wps_tests.py",
        "tools/references/run_references_tests.py", "tools/plots/run_plots_tests.py",
        "tools/events/run_events_tests.py", "tools/statistics/run_statistics_tests.py",
        "tools/vector/run_vector_tests.py", "tools/demo01/run_demo01_tests.py",
        "tools/demo02/run_demo02_tests.py", "tools/demo03/run_demo03_tests.py",
        "tools/migrate/run_migrate_tests.py",
    }
    ext_a04_required = {
        "editors/grid/README.md", "editors/grid/editor.py", "editors/grid/workbook.py",
    }
    # FIX-GUARD-01 fix_guard_scope = this prestate's intersection with the 17 authorized guard-sync runners.
    fix_guard_scope = {
        "tools/demo01/run_demo01_tests.py",
        "tools/demo02/run_demo02_tests.py",
        "tools/document/run_document_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/image/run_image_tests.py",
        "tools/plots/run_plots_tests.py",
        "tools/prism/run_prism_tests.py",
        "tools/references/run_references_tests.py",
        "tools/slides/run_slides_tests.py",
        "tools/wps/run_wps_tests.py",
    }
    fix_guard_changed = []
    for fg_rel in sorted(fix_guard_scope):
        gp = ROOT / fg_rel
        pre_hash = pre.get("protectedTreeHashes", {}).get(fg_rel)
        if not gp.exists() or sha_bytes(gp.read_bytes()) != pre_hash:
            fix_guard_changed.append(fg_rel)
    # EXT-C04 authorized existing editors/prism scope = this prestate intersection;
    # these files must actually change and all other protected files stay identical.
    ext_c04_scope = {
        "editors/prism/README.md",
        "editors/prism/__init__.py",
        "editors/prism/session.py",
    }
    ext_c04_changed = []
    for ec_rel in sorted(ext_c04_scope):
        ep = ROOT / ec_rel
        pre_hash = pre.get("protectedTreeHashes", {}).get(ec_rel)
        if not ep.exists() or sha_bytes(ep.read_bytes()) != pre_hash:
            ext_c04_changed.append(ec_rel)
    changed = []
    ext_a04_changed = []
    # EXT-F04 authorized existing document scope = this prestate intersection;
    # these files must actually change and all other protected files stay identical.
    ext_f04_scope = {
        "editors/document/README.md",
        "editors/document/session.py",
    }
    ext_f04_changed = []
    for rel, h in pre.get("protectedTreeHashes", {}).items():
        p = ROOT / rel
        differs = not p.exists() or sha_bytes(p.read_bytes()) != h
        if rel in ext_a04_scope:
            if differs:
                ext_a04_changed.append(rel)
            continue
        if rel in fix_guard_scope:
            continue
        if rel in ext_c04_scope:
            continue
        if rel in ext_f04_scope:
            if differs:
                ext_f04_changed.append(rel)
            continue
        if differs:
            changed.append(rel)
    ref_diffs = [rel for rel, h in pre.get("referenceHashes", {}).items()
                 if not (ROOT / rel).exists() or sha_bytes((ROOT / rel).read_bytes()) != h]
    check("B03_prestate_protected_old_files_and_reference_fixtures_unchanged",
          pre.get("protectedTreeFileCount") == len(pre.get("protectedTreeHashes", {}))
          and pre.get("protectedTreeFileCount", 0) > 1200 and not changed
          and ext_a04_required.issubset(set(ext_a04_changed))
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope)
          and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs,
          {"protectedFiles": pre.get("protectedTreeFileCount"), "changedCount": len(changed),
           "changedSample": changed[:10],
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed), "referenceCompared": 7,
           "referenceDiffs": ref_diffs})

    allowed_editor_stdlib = {"__future__", "copy", "hashlib", "json", "math"}
    editor_files = sorted((ROOT / "editors/events").glob("*.py"))
    bad_editor = []
    for fp in editor_files:
        for mod in ast_imports(fp):
            if mod.startswith(".") or mod in allowed_editor_stdlib:
                continue
            bad_editor.append((fp.name, mod))
    forbidden = [
        "numpy", "pandas", "scipy", "matplotlib", "tkinter", "PyQt", "PySide",
        "subprocess", "socket", "sqlite3", "urllib", "requests", "open(",
        "read_bytes(", "write_bytes(", "Path(", "os.system", "Popen",
        "FlowJo.app", "/Applications/FlowJo",
    ]
    bad_tokens = []
    for fp in editor_files:
        text = fp.read_text(encoding="utf-8")
        for tok in forbidden:
            if tok in text:
                bad_tokens.append((fp.name, tok))
    check("B04_editor_imports_stdlib_and_same_package_only_no_io_gui_tokens",
          len(editor_files) >= 5 and not bad_editor and not bad_tokens,
          {"editorFiles": [f.name for f in editor_files],
           "badImports": bad_editor, "badTokens": bad_tokens})

    allowed_adapter_stdlib = {"__future__", "copy", "hashlib", "json", "math", "re", "struct"}
    adapter_files = sorted((ROOT / "adapters/flow_formats").glob("*.py"))
    bad_adapter = []
    for fp in adapter_files:
        for mod in ast_imports(fp):
            if mod.startswith(".") or mod in allowed_adapter_stdlib:
                continue
            bad_adapter.append((fp.name, mod))
    adapter_tokens = []
    for fp in adapter_files:
        text = fp.read_text(encoding="utf-8")
        for tok in forbidden + ["pathlib", "open("]:
            if tok in text:
                adapter_tokens.append((fp.name, tok))
    check("B05_flow_formats_adapter_imports_stdlib_and_self_only_no_io_gui",
          len(adapter_files) >= 4 and not bad_adapter and not adapter_tokens,
          {"adapterFiles": [f.name for f in adapter_files],
           "badImports": bad_adapter, "badTokens": adapter_tokens})

    wrapper = ROOT / "tests/events/run_tests.py"
    wrapper_imports = ast_imports(wrapper)
    wrapper_bad = [m for m in wrapper_imports
                   if m not in ("__future__", "os", "subprocess", "sys", "pathlib")]
    check("B06_thin_wrapper_stdlib_only_and_readmes_exist",
          not wrapper_bad and (ROOT / "tests/events/README.md").is_file()
          and (ROOT / "editors/events/README.md").is_file()
          and (ROOT / "adapters/flow_formats/README.md").is_file(),
          {"wrapperImports": wrapper_imports, "wrapperBad": wrapper_bad})

    s, _ = make_event_session()
    envs = [
        s.scatter("sample-missing"),
        s.gate_members("gate-missing"),
        s.create_rectangle_gate("sample-0001", 2, 2, 0, 1),
        parse_fcs(b""),
        parse_workspace_manifest(b"{bad"),
        s.undo(),
    ]
    valid = [vdef(schema, "ErrorResponse", e) == [] for e in envs]
    check("B07_error_envelopes_pact_schema_valid",
          all(valid) and all(e.get("ok") is False for e in envs)
          and envs[0]["error"]["reason"] == "sample_not_found"
          and envs[1]["error"]["reason"] == "gate_not_found"
          and envs[2]["error"]["reason"] == "invalid_gate_bounds"
          and envs[3]["error"]["reason"] == "truncated_header"
          and envs[4]["error"]["reason"] == "invalid_workspace_json"
          and envs[5]["error"]["reason"] == "empty_undo_stack",
          {"valid": valid,
           "reasons": [e["error"]["reason"] for e in envs],
           "codes": [e["error"]["code"] for e in envs]})


# =========================================================================
# F: adapter checks (FCS subset, read-only; workspace manifest)
# =========================================================================
def run_formats(schema):
    raw_f = build_fcs(Q03_EVENTS, ["x", "y"], labels={"x": "X label", "y": "Y label"},
                      ranges={"x": 1024, "y": 1024},
                      extra_keywords=[("CYT", "Synthetic")])
    raw_f_before = bytes(raw_f)
    parsed_f = parse_fcs(raw_f)
    raw_big = build_fcs([[0, 1], [2, 3], [4, 5]], ["a", "b"], data_type="I", bits=32,
                        byteord="4,3,2,1")
    parsed_big = parse_fcs(raw_big)
    raw_16 = build_fcs([[0, 2], [4, 6]], ["a", "b"], data_type="I", bits=16,
                       byteord="1,2")
    parsed_16 = parse_fcs(raw_16)
    raw_fbig = build_fcs([[1.5, 2.5], [3.5, 4.5]], ["x", "y"], data_type="F",
                         byteord="4,3,2,1")
    parsed_fbig = parse_fcs(raw_fbig)
    check("F01_fcs_readonly_float32_integer16_32_and_big_little_endian_subset",
          parsed_f.get("ok") and parsed_f.get("schema") == FCS_SCHEMA
          and parsed_f.get("readOnly") is True and parsed_f.get("version") == "FCS3.0"
          and parsed_f.get("dataType") == "F" and parsed_f.get("mode") == "L"
          and parsed_f.get("channels") == ["x", "y"]
          and parsed_f.get("eventCount") == 5 and parsed_f.get("parameterCount") == 2
          and parsed_f.get("events") == [[0.0, 0.0], [1.0, 1.0], [2.0, 1.0],
                                         [3.0, 2.0], [4.0, 0.0]]
          and parsed_f.get("sourceSha256") == sha_bytes(raw_f)
          and parsed_f.get("byteLength") == len(raw_f)
          and parsed_f.get("keywords", {}).get("CYT") == "Synthetic"
          and parsed_f.get("keywords", {}).get("$P1S") == "X label"
          and parsed_f.get("keywords", {}).get("$P1N") == "x"
          and parsed_f.get("parameters", [{}])[0].get("range") == 1024.0
          and parsed_f.get("compensation") == {"present": False, "applied": False,
                                               "supported": False}
          and parsed_f.get("analysisSegment") == {"present": False, "supported": False}
          and raw_f == raw_f_before
          and parsed_big.get("ok") and parsed_big.get("endian") == "big"
          and parsed_big.get("dataType") == "I"
          and parsed_big.get("events") == [[0, 1], [2, 3], [4, 5]]
          and parsed_16.get("ok") and parsed_16.get("events") == [[0, 2], [4, 6]]
          and parsed_16.get("parameters", [{}, {}])[0].get("bits") == 16
          and parsed_fbig.get("ok") and parsed_fbig.get("endian") == "big"
          and parsed_fbig.get("events") == [[1.5, 2.5], [3.5, 4.5]],
          {"float32Little": {k: parsed_f.get(k) for k in
                             ("version", "dataType", "mode", "byteOrder", "endian",
                              "channels", "eventCount", "events", "sourceSha256",
                              "byteLength", "parameters")},
           "keywords": parsed_f.get("keywords"),
           "int32Big": {k: parsed_big.get(k) for k in ("dataType", "endian", "events")},
           "int16Little": {k: parsed_16.get(k) for k in ("dataType", "endian", "events",
                                                          "parameters")},
           "float32Big": {k: parsed_fbig.get(k) for k in ("dataType", "endian", "events")}})

    raw_analysis = bytearray(raw_f)
    raw_analysis[42:50] = b"1       "
    raw_analysis[50:58] = b"2       "
    raw_len = bytearray(raw_f)
    raw_len[34:42] = ("%-8d" % (len(raw_f) - 2)).encode("ascii")
    bad_cases = [
        ("fcs-version", build_fcs([[1, 2]], ["x", "y"], version="FCS3.1"),
         "unsupported_format", "unsupported_fcs_version"),
        ("fcs-mode", build_fcs([[1, 2]], ["x", "y"], mode="C"),
         "unsupported_capability", "unsupported_mode"),
        ("fcs-datatype", build_fcs([[1, 2]], ["x", "y"], data_type="D"),
         "unsupported_capability", "unsupported_datatype"),
        ("fcs-spillover", build_fcs([[1, 2]], ["x", "y"],
                                    extra_keywords=[("$SPILLOVER", "1,2,3")]),
         "unsupported_capability", "compensation_not_supported"),
        ("fcs-nextdata", build_fcs([[1, 2]], ["x", "y"],
                                   extra_keywords=[("$NEXTDATA", "128")]),
         "unsupported_capability", "multiple_datasets_not_supported"),
        ("fcs-analysis", bytes(raw_analysis), "unsupported_capability",
         "analysis_segment_not_supported"),
        ("fcs-truncated", b"FCS3.0", "unsupported_format", "truncated_header"),
        ("fcs-data-length", bytes(raw_len), "unsupported_format",
         "data_length_mismatch"),
        ("fcs-duplicate-channel", build_fcs([[1, 2]], ["x", "x"]), "validation_failed",
         "duplicate_parameter_name"),
    ]
    bad_results = []
    good_schema = True
    for name, raw, code, reason in bad_cases:
        res = parse_fcs(raw)
        good_schema = good_schema and (vdef(schema, "ErrorResponse", res) == [])
        bad_results.append((name, res.get("ok"), res.get("error", {}).get("code"),
                            res.get("error", {}).get("reason"), code, reason))
    check("F02_fcs_unsupported_and_malformed_cases_explicit_pact_errors",
          all(item[1] is False and item[2] == item[4] and item[3] == item[5]
              for item in bad_results) and good_schema,
          {"cases": [{"case": a, "ok": b, "code": c, "reason": d}
                     for a, b, c, d, _e, _f in bad_results],
           "schemaValid": good_schema})

    f1 = build_fcs(Q03_EVENTS, ["x", "y"])
    base_manifest = manifest_payload([
        {"sampleId": "sample-0001", "name": "sample.fcs",
         "locator": "samples/run-a/sample.fcs", "sha256": sha_bytes(f1)}])
    base_manifest["references"] = []
    parsed_manifest = parse_workspace_manifest(base_manifest)
    parsed_blob = resolve_workspace_samples(base_manifest,
                                            {"samples/run-a/sample.fcs": f1})
    wrong_fp_manifest = copy.deepcopy(base_manifest)
    wrong_fp_manifest["samples"][0]["sha256"] = "f" * 64
    bad_workspace_cases = [
        ("bad-json", b"{bad", "unsupported_format", "invalid_workspace_json"),
        ("bad-schema", {"schema": "wrong"}, "unsupported_format",
         "unsupported_workspace_schema"),
        ("duplicate-sample-id", {"schema": WORKSPACE_SCHEMA, "workspaceId": "w",
                                 "samples": [{"sampleId": "s", "name": "a", "locator": "l1"},
                                             {"sampleId": "s", "name": "b", "locator": "l2"}]},
         "validation_failed", "duplicate_sample_id"),
        ("duplicate-locator", {"schema": WORKSPACE_SCHEMA, "workspaceId": "w",
                               "samples": [{"sampleId": "s1", "name": "a", "locator": "l1"},
                                           {"sampleId": "s2", "name": "b", "locator": "l1"}]},
         "validation_failed", "duplicate_sample_locator"),
        ("bad-sha", {"schema": WORKSPACE_SCHEMA, "workspaceId": "w",
                     "samples": [{"sampleId": "s1", "name": "a", "locator": "l1",
                                  "sha256": "xyz"}]},
         "validation_failed", "invalid_sample_fingerprint"),
        ("bad-reference", {"schema": WORKSPACE_SCHEMA, "workspaceId": "w",
                           "samples": [],
                           "references": [{"refId": "r1"}]},
         "validation_failed", "invalid_reference_entry"),
    ]
    ws_errors = []
    ws_schema_ok = True
    for name, payload, code, reason in bad_workspace_cases:
        res = parse_workspace_manifest(payload)
        ws_schema_ok = ws_schema_ok and (vdef(schema, "ErrorResponse", res) == [])
        ws_errors.append((name, res.get("ok"), res.get("error", {}).get("code"),
                          res.get("error", {}).get("reason"), code, reason))
    wrong_fp = resolve_workspace_samples(wrong_fp_manifest,
                                         {"samples/run-a/sample.fcs": f1})
    bad_fcs_blob = resolve_workspace_samples(base_manifest,
                                             {"samples/run-a/sample.fcs": b"FCS3.0bad"})
    bad_blobs = resolve_workspace_samples(base_manifest, {"samples/run-a/sample.fcs": "notbytes"})
    extra_errors = [wrong_fp, bad_fcs_blob, bad_blobs]
    ws_schema_ok = ws_schema_ok and all(vdef(schema, "ErrorResponse", e) == []
                                        for e in extra_errors)
    check("F03_workspace_manifest_and_resolution_error_paths_pact_schema_valid",
          parsed_manifest.get("ok") and parsed_manifest.get("schema") == WORKSPACE_SCHEMA
          and parsed_manifest.get("readOnly") is True
          and parsed_blob.get("ok") and parsed_blob.get("schema") == RESOLVED_SCHEMA
          and all(item[1] is False and item[2] == item[4] and item[3] == item[5]
                  for item in ws_errors) and ws_schema_ok
          and wrong_fp.get("ok") is False
          and wrong_fp["error"]["code"] == "fingerprint_mismatch"
          and wrong_fp["error"]["reason"] == "sample_fingerprint_mismatch"
          and bad_fcs_blob.get("ok") is False
          and bad_fcs_blob["error"]["details"].get("sampleId") == "sample-0001"
          and bad_blobs.get("ok") is False
          and bad_blobs["error"]["reason"] == "invalid_blobs",
          {"manifest": {k: parsed_manifest.get(k) for k in
                        ("schema", "workspaceId", "sourceSha256", "readOnly")},
           "resolved": {k: parsed_blob.get(k) for k in
                        ("schema", "resolvedCount", "missingCount", "unresolved")}
           if "unresolved" in parsed_blob else
           {k: parsed_blob.get(k) for k in ("schema", "resolvedCount", "missingCount")},
           "cases": [{"case": a, "ok": b, "code": c, "reason": d}
                     for a, b, c, d, _e, _f in ws_errors],
           "fingerprintMismatch": {"code": wrong_fp["error"]["code"],
                                   "reason": wrong_fp["error"]["reason"]},
           "badFcsSample": {"code": bad_fcs_blob["error"]["code"],
                            "details": bad_fcs_blob["error"]["details"]},
           "badBlobsReason": bad_blobs["error"]["reason"],
           "schemaValid": ws_schema_ok})
    EXTRAS["formats"] = {"fcsFloat32": {k: parsed_f.get(k) for k in
                                        ("schema", "version", "dataType", "mode", "byteOrder",
                                         "channels", "eventCount", "events",
                                         "sourceSha256", "byteLength", "parameters",
                                         "keywords")},
                         "int32Big": {k: parsed_big.get(k) for k in
                                      ("dataType", "endian", "events")},
                         "int16Little": {k: parsed_16.get(k) for k in
                                         ("dataType", "endian", "events")},
                         "errorCases": F02_detail(bad_results, good_schema)}


def F02_detail(bad_results, good_schema):
    return {"cases": [{"case": a, "code": c, "reason": d}
                      for a, b, c, d, _e, _f in bad_results],
            "schemaValid": good_schema}


# =========================================================================
# H01: sample import / same-name identity / missing refs / read-only originals
# =========================================================================
def run_h01(schema):
    base = WORKDIR / "h01"
    (base / "samples/run-a").mkdir(parents=True, exist_ok=True)
    (base / "samples/run-b").mkdir(parents=True, exist_ok=True)
    f1 = build_fcs(Q03_EVENTS, ["x", "y"], labels={"x": "X channel", "y": "Y channel"},
                   ranges={"x": 1024, "y": 1024},
                   extra_keywords=[("CYT", "Synthetic")])
    f2 = build_fcs(SAMPLE2_EVENTS, ["x", "y"], labels={"x": "X channel", "y": "Y channel"},
                   ranges={"x": 1024, "y": 1024})
    path1 = base / "samples/run-a/sample.fcs"
    path2 = base / "samples/run-b/sample.fcs"
    path1.write_bytes(f1)
    path2.write_bytes(f2)
    h1_before, h2_before = sha_bytes(path1.read_bytes()), sha_bytes(path2.read_bytes())
    manifest = manifest_payload([
        {"sampleId": "sample-0001", "name": "sample.fcs",
         "locator": "samples/run-a/sample.fcs", "sha256": h1_before},
        {"sampleId": "sample-0002", "name": "sample.fcs",
         "locator": "samples/run-b/sample.fcs", "sha256": h2_before},
        {"sampleId": "sample-0003", "name": "missing.fcs",
         "locator": "samples/run-c/missing.fcs", "sha256": "0" * 64},
    ])
    blobs = {"samples/run-a/sample.fcs": path1.read_bytes(),
             "samples/run-b/sample.fcs": path2.read_bytes()}
    resolved = resolve_workspace_samples(json.dumps(manifest, ensure_ascii=False), blobs)
    resolver_reads = {s["sampleId"]: s for s in resolved.get("samples") or []}
    missing = resolved.get("missing") or []
    missing_kinds = [(m.get("kind"), m.get("reason"), m.get("sampleId"), m.get("refId"))
                     for m in missing]
    same_basename_distinct = (
        resolver_reads.get("sample-0001", {}).get("name") == "sample.fcs"
        and resolver_reads.get("sample-0002", {}).get("name") == "sample.fcs"
        and resolver_reads["sample-0001"]["locator"] == "samples/run-a/sample.fcs"
        and resolver_reads["sample-0002"]["locator"] == "samples/run-b/sample.fcs"
        and resolver_reads["sample-0001"]["sha256"] != resolver_reads["sample-0002"]["sha256"]
        and resolver_reads["sample-0001"]["fcs"]["events"][0] == [0, 0]
        and resolver_reads["sample-0002"]["fcs"]["events"][0] == [10, 100])
    check("H01_01_workspace_same_name_samples_distinct_missing_refs_and_bytes_untouched",
          resolved.get("ok") and resolved.get("schema") == RESOLVED_SCHEMA
          and resolved.get("sourceWorkspaceSchema") == WORKSPACE_SCHEMA
          and resolved.get("workspaceId") == "ws-synthetic-01"
          and resolved.get("resolvedCount") == 2 and resolved.get("missingCount") == 3
          and same_basename_distinct
          and sorted(missing_kinds) == sorted([
              ("sample", "sample_not_found", "sample-0003", None),
              ("reference", "referenced_sample_missing", "sample-0003", "ref-0001"),
              ("reference", "missing_reference", "sample-ghost", "ref-0002")])
          and resolved.get("originalHashes") == {
              "samples/run-a/sample.fcs": h1_before,
              "samples/run-b/sample.fcs": h2_before}
          and resolved.get("readOnly") is True
          and sha_bytes(path1.read_bytes()) == h1_before
          and sha_bytes(path2.read_bytes()) == h2_before,
          {"workspace": {k: resolved.get(k) for k in
                         ("schema", "workspaceId", "sourceManifestSha256",
                          "resolvedCount", "missingCount", "readOnly", "originalHashes")},
           "sameNameDistinct": same_basename_distinct,
           "missing": missing,
           "fileHashes": {"run-a": [h1_before, sha_bytes(path1.read_bytes())],
                          "run-b": [h2_before, sha_bytes(path2.read_bytes())]}})

    session = EventSession(session_id="events-h01")
    imported = session.import_workspace(resolved)
    samples = session.list_samples()["samples"]
    report = session.workspace_report()
    sc1 = session.scatter("sample-0001")
    sc2 = session.scatter("sample-0002")
    ev_last = session.get_event("event-000008")
    snap = copy.deepcopy(session.to_snapshot())
    reopened = EventSession.from_snapshot(copy.deepcopy(snap), session_id="events-h01-reopen")
    re_report = reopened.workspace_report()
    re_sc1 = reopened.scatter("sample-0001")
    re_sc2 = reopened.scatter("sample-0002")
    re_ev = reopened.get_event("event-000008")
    reimport = reopened.import_workspace(resolved)
    check("H01_02_import_identity_stable_event_ids_missing_report_and_snapshot_reopen",
          imported.get("ok") and imported.get("resolvedCount") == 2
          and imported.get("missingCount") == 3
          and [s["sampleId"] for s in samples] == ["sample-0001", "sample-0002"]
          and [s["eventCount"] for s in samples] == [5, 3]
          and samples[0]["eventIds"] == ["event-%06d" % i for i in range(1, 6)]
          and samples[1]["eventIds"] == ["event-%06d" % i for i in range(6, 9)]
          and sc1.get("ok") and sc1["points"] == [
              {"eventId": "event-00000%d" % i, "index": i - 1, "x": Q03_EVENTS[i - 1][0],
               "y": Q03_EVENTS[i - 1][1]} for i in range(1, 6)]
          and sc2.get("ok") and sc2["points"] == [
              {"eventId": "event-%06d" % (6 + i), "index": i, "x": SAMPLE2_EVENTS[i][0],
               "y": SAMPLE2_EVENTS[i][1]} for i in range(3)]
          and ev_last.get("ok") and ev_last["sampleId"] == "sample-0002"
          and ev_last["values"] == [30.0, 300.0]
          and report["missingCount"] == 3
          and [m.get("reason") for m in report["missingReferences"]]
          == ["sample_not_found", "referenced_sample_missing", "missing_reference"]
          and report["workspace"]["workspaceId"] == "ws-synthetic-01"
          and reopened.import_workspace(resolved).get("ok") is False
          and reopened.import_workspace(resolved)["error"]["reason"]
          == "workspace_already_imported"
          and norm_snapshot(reopened.to_snapshot()) == norm_snapshot(snap)
          and re_report["workspace"] == report["workspace"]
          and re_report["missingReferences"] == report["missingReferences"]
          and re_sc1.get("points") == sc1.get("points")
          and re_sc2.get("points") == sc2.get("points")
          and re_ev.get("values") == ev_last.get("values")
          and re_ev.get("sampleId") == ev_last.get("sampleId")
          and re_ev.get("byChannel") == ev_last.get("byChannel")
          and sha_bytes(path1.read_bytes()) == h1_before
          and sha_bytes(path2.read_bytes()) == h2_before,
          {"imported": {k: imported.get(k) for k in
                        ("ok", "resolvedCount", "missingCount", "totalEvents", "readOnly")},
           "samples": samples,
           "scatterSample1": sc1.get("points"),
           "scatterSample2": sc2.get("points"),
           "event8": ev_last,
           "missingReport": report["missingReferences"],
           "reopenEqual": norm_snapshot(reopened.to_snapshot()) == norm_snapshot(snap),
           "reimportError": reopened.import_workspace(resolved).get("error", {}).get("reason")
           if not reopened.import_workspace(resolved).get("ok") else None})
    EXTRAS["h01"] = {
        "resolved": {k: resolved.get(k) for k in
                     ("schema", "workspaceId", "sourceWorkspaceSchema",
                      "sourceManifestSha256", "resolvedCount", "missingCount",
                      "missing", "originalHashes", "readOnly")},
        "samples": samples, "missingReferences": report["missingReferences"],
        "scatterSample1": sc1.get("points"), "scatterSample2": sc2.get("points"),
        "event8": ev_last, "reopenEqual": norm_snapshot(reopened.to_snapshot())
        == norm_snapshot(snap),
        "fileHashes": {"run-a": h1_before, "run-b": h2_before},
    }


# =========================================================================
# H02: scatter / rectangle & polygon gates / boundary rule / errors
# =========================================================================
def run_h02(schema):
    session, _ = make_event_session()
    scatter = session.scatter("sample-0001", "x", "y")
    x_vals = session.channel_values("sample-0001", "x")
    y_vals = session.channel_values("sample-0001", "y")
    ev = session.get_event("event-000003")
    scatter_repeat = session.scatter("sample-0001", "x", "y")
    rect = session.create_rectangle_gate(
        "sample-0001", x_min=1, x_max=3, y_min=1, y_max=2,
        x_channel="x", y_channel="y", name="Rect boundary")
    poly_vertices = [[1, 0], [4, 0], [1, 3]]
    poly = session.create_polygon_gate(
        "sample-0001", vertices=poly_vertices, x_channel="x", y_channel="y",
        name="Triangle boundary")
    rect_gate = (rect.get("result") or {}).get("gate") or {}
    poly_gate = (poly.get("result") or {}).get("gate") or {}
    rect_members = (rect.get("result") or {}).get("memberIds") or []
    poly_members = (poly.get("result") or {}).get("memberIds") or []
    rect_get = session.gate_members(rect.get("result", {}).get("gate", {}).get("gateId", "gate-0001"))
    poly_get = session.gate_members(poly.get("result", {}).get("gate", {}).get("gateId", "gate-0002"))
    b_rect_11 = point_in_gate(rect_gate, 1, 1)
    b_rect_32 = point_in_gate(rect_gate, 3, 2)
    b_poly_edge = point_in_gate(poly_gate, 1, 1)
    b_poly_vertex = point_in_gate(poly_gate, 4, 0)
    b_poly_out = point_in_gate(poly_gate, 3, 2)
    check("H02_01_scatter_channel_values_and_stable_event_ids_reproducible",
          scatter.get("ok") and scatter.get("eventCount") == 5
          and scatter.get("eventIds") == ["event-%06d" % i for i in range(1, 6)]
          and [(p["index"], p["x"], p["y"]) for p in scatter["points"]]
          == [(0, 0.0, 0.0), (1, 1.0, 1.0), (2, 2.0, 1.0), (3, 3.0, 2.0), (4, 4.0, 0.0)]
          and x_vals.get("ok") and x_vals.get("values") == [0.0, 1.0, 2.0, 3.0, 4.0]
          and y_vals.get("ok") and y_vals.get("values") == [0.0, 1.0, 1.0, 2.0, 0.0]
          and ev.get("ok") and ev.get("byChannel") == {"x": 2.0, "y": 1.0}
          and scatter_repeat == scatter,
          {"points": scatter.get("points"), "xValues": x_vals.get("values"),
           "yValues": y_vals.get("values"), "event3": ev})

    check("H02_02_rectangle_and_polygon_gates_closed_boundary_member_ids",
          rect.get("ok") and poly.get("ok")
          and rect_gate.get("gateId") == "gate-0001"
          and rect_gate.get("kind") == "rectangle"
          and rect_gate.get("boundaryRule") == BOUNDARY_RULE == "inclusive"
          and poly_gate.get("gateId") == "gate-0002"
          and poly_gate.get("kind") == "polygon"
          and poly_gate.get("boundaryRule") == "inclusive"
          and rect_members == ["event-000002", "event-000003", "event-000004"]
          and rect.get("result", {}).get("count") == 3
          and poly_members == ["event-000002", "event-000003", "event-000005"]
          and poly.get("result", {}).get("count") == 3
          and rect_get.get("ok") and rect_get.get("memberIds") == rect_members
          and rect_get.get("count") == 3
          and poly_get.get("ok") and poly_get.get("memberIds") == poly_members
          and poly_get.get("count") == 3
          and b_rect_11 and b_rect_32 and b_poly_edge and b_poly_vertex
          and b_poly_out is False
          and session.scatter("sample-0001")["eventCount"] == 5
          and session.summary()["gateCount"] == 2
          and session.summary()["eventCount"] == 8,
          {"rectangle": {"gate": rect_gate, "memberIds": rect_members,
                         "count": rect_get.get("count"),
                         "statistics": rect_get.get("statistics")},
           "polygon": {"gate": poly_gate, "memberIds": poly_members,
                       "count": poly_get.get("count"),
                       "statistics": poly_get.get("statistics")},
           "boundaryProbe": {"rect_1_1": b_rect_11, "rect_3_2": b_rect_32,
                             "polyEdge_1_1": b_poly_edge,
                             "polyVertex_4_0": b_poly_vertex,
                             "polyOut_3_2": b_poly_out},
           "eventCount": session.summary()["eventCount"]})

    s_err, _ = make_event_session()
    before = copy.deepcopy(s_err.to_snapshot())
    error_calls = [
        ("rect-equal", s_err.create_rectangle_gate("sample-0001", 2, 2, 0, 1),
         "validation_failed", "invalid_gate_bounds"),
        ("rect-nan", s_err.create_rectangle_gate("sample-0001", float("nan"), 2, 0, 1),
         "validation_failed", "invalid_gate_bounds"),
        ("poly-short", s_err.create_polygon_gate("sample-0001", [[0, 0], [1, 1]]),
         "validation_failed", "invalid_polygon"),
        ("poly-degenerate", s_err.create_polygon_gate("sample-0001",
                                                      [[0, 0], [1, 1], [2, 2]]),
         "validation_failed", "degenerate_polygon"),
        ("poly-self-intersect", s_err.create_polygon_gate(
            "sample-0001", [[0, 0], [2, 2], [2, 0], [0, 2]]),
         "validation_failed", "self_intersecting_polygon"),
        ("unknown-x-channel", s_err.create_rectangle_gate(
            "sample-0001", 1, 2, 0, 1, x_channel="z", y_channel="y"),
         "validation_failed", "channel_not_found"),
        ("same-channels", s_err.create_rectangle_gate(
            "sample-0001", 1, 2, 0, 1, x_channel="x", y_channel="x"),
         "validation_failed", "invalid_gate_channels"),
        ("rect-out-of-bounds", s_err.create_rectangle_gate("sample-0001", 100, 200, 0, 1),
         "validation_failed", "gate_out_of_bounds"),
        ("rect-empty", s_err.create_rectangle_gate("sample-0001", 2.2, 2.4, 1, 1.5),
         "validation_failed", "empty_gate"),
        ("poly-empty", s_err.create_polygon_gate(
            "sample-0001", [[2.2, 0.1], [2.4, 0.1], [2.3, 0.2]]),
         "validation_failed", "empty_gate"),
        ("unknown-sample", s_err.create_rectangle_gate("sample-nope", 1, 2, 0, 1),
         "validation_failed", "sample_not_found"),
    ]
    err_detail = []
    schema_ok = True
    all_rejected = True
    for name, res, code, reason in error_calls:
        schema_ok = schema_ok and (vdef(schema, "ErrorResponse", res) == [])
        ok_rejected = (res.get("ok") is False
                       and res.get("error", {}).get("code") == code
                       and res.get("error", {}).get("reason") == reason)
        all_rejected = all_rejected and ok_rejected
        err_detail.append({"case": name, "ok": res.get("ok"),
                           "code": res.get("error", {}).get("code"),
                           "reason": res.get("error", {}).get("reason")})
    after_errors = copy.deepcopy(s_err.to_snapshot())
    first_ok = s_err.create_rectangle_gate("sample-0001", 1, 3, 1, 2)
    check("H02_03_invalid_out_of_bounds_empty_gate_errors_no_partial_state_or_burned_id",
          all_rejected and schema_ok
          and after_errors == before
          and first_ok.get("ok")
          and first_ok["result"]["gate"]["gateId"] == "gate-0001"
          and s_err.summary()["gateCount"] == 1
          and [g["gateId"] for g in s_err.list_gates()["gates"]] == ["gate-0001"]
          and first_ok["result"]["memberIds"]
          == ["event-000002", "event-000003", "event-000004"],
          {"errors": err_detail, "schemaValid": schema_ok,
           "stateUnchangedByErrors": after_errors == before,
           "firstValidGateAfterErrors": first_ok.get("result", {}).get("gate", {}).get("gateId"),
           "gateCountAfter": s_err.summary()["gateCount"]})
    EXTRAS["h02"] = {"scatter": scatter.get("points"), "channelX": x_vals.get("values"),
                     "channelY": y_vals.get("values"),
                     "rectangle": {"gate": rect_gate, "memberIds": rect_members,
                                   "statistics": rect_get.get("statistics")},
                     "polygon": {"gate": poly_gate, "memberIds": poly_members,
                                 "statistics": poly_get.get("statistics")},
                     "boundary": {"rect_1_1": b_rect_11, "rect_3_2": b_rect_32,
                                  "poly_1_1": b_poly_edge, "poly_4_0": b_poly_vertex,
                                  "poly_3_2": b_poly_out},
                     "errors": err_detail}


# =========================================================================
# H03 + Q03: parent-child hierarchy, stale refresh, undo/redo, snapshot
# =========================================================================
def run_h03(schema):
    session, _ = make_event_session()
    parent = session.create_rectangle_gate(
        "sample-0001", x_min=1, x_max=4, y_min=-1, y_max=3,
        x_channel="x", y_channel="y", name="Parent x>=1")
    p_id = (parent.get("result") or {}).get("gate", {}).get("gateId")
    child = session.create_rectangle_gate(
        "sample-0001", x_min=3, x_max=4, y_min=-1, y_max=3,
        x_channel="x", y_channel="y", name="Child x>=3", parent_gate_id=p_id)
    c_id = (child.get("result") or {}).get("gate", {}).get("gateId")
    other = session.create_rectangle_gate(
        "sample-0001", x_min=0, x_max=1, y_min=-1, y_max=3,
        x_channel="x", y_channel="y", name="Other branch")
    o_id = (other.get("result") or {}).get("gate", {}).get("gateId")
    p_members = session.gate_members(p_id)
    c_members = session.gate_members(c_id)
    o_members = session.gate_members(o_id)
    p_stats = session.get_gate_statistics(p_id)
    c_stats = session.get_gate_statistics(c_id)
    o_stats = session.get_gate_statistics(o_id)
    subset_q03 = set(c_members["memberIds"]).issubset(set(p_members["memberIds"]))
    q03_ok = (
        p_id == "gate-0001" and c_id == "gate-0002" and o_id == "gate-0003"
        and p_members.get("ok") and p_members["memberIds"] == [
            "event-000002", "event-000003", "event-000004", "event-000005"]
        and p_members["count"] == 4
        and c_members.get("ok") and c_members["memberIds"] == [
            "event-000004", "event-000005"]
        and c_members["count"] == 2
        and subset_q03
        and close(c_stats["statistics"]["percentOfParent"], 0.5)
        and close(c_stats["statistics"]["percentOfTotal"], 0.4)
        and c_stats["statistics"]["parentCount"] == 4
        and c_stats["statistics"]["totalCount"] == 5
        and p_stats["statistics"]["count"] == 4
        and p_stats["statistics"]["totalCount"] == 5
        and close(p_stats["statistics"]["percentOfTotal"], 0.8)
        and close(p_stats["statistics"]["percentOfParent"], 0.8)
        and o_members["memberIds"] == ["event-000001", "event-000002"]
        and o_members["count"] == 2
    )
    tree = session.gate_tree()
    tree_root_p = next((t for t in tree.get("trees", []) if t["gateId"] == p_id), {})
    check("Q03_01_fixed_event_table_parent_x_ge_1_child_x_ge_3_exact_ids_counts_percents",
          q03_ok and tree.get("ok")
          and tree_root_p.get("gateId") == p_id
          and [c["gateId"] for c in tree_root_p.get("children", [])] == [c_id]
          and tree_root_p.get("memberIds") == p_members["memberIds"]
          and tree_root_p.get("children", [{}])[0].get("memberIds")
          == c_members["memberIds"],
          {"eventTable": Q03_EVENTS,
           "parent": {"gateId": p_id, "members": p_members.get("memberIds"),
                      "count": p_members.get("count"),
                      "statistics": p_stats.get("statistics")},
           "child": {"gateId": c_id, "parentGateId": p_id,
                     "members": c_members.get("memberIds"),
                     "count": c_members.get("count"),
                     "statistics": c_stats.get("statistics")},
           "other": {"members": o_members.get("memberIds"),
                     "count": o_members.get("count")},
           "subset": subset_q03,
           "percents": {"ofParent": c_stats.get("statistics", {}).get("percentOfParent"),
                        "ofTotal": c_stats.get("statistics", {}).get("percentOfTotal")},
           "tree": tree_root_p})
    EXTRAS["q03"] = {
        "eventTable": Q03_EVENTS,
        "parent": {"gateId": p_id, "members": p_members.get("memberIds"),
                   "statistics": p_stats.get("statistics")},
        "child": {"gateId": c_id, "parentGateId": p_id,
                  "members": c_members.get("memberIds"),
                  "statistics": c_stats.get("statistics")},
        "other": {"gateId": o_id, "members": o_members.get("memberIds"),
                  "statistics": o_stats.get("statistics")},
        "tree": tree_root_p,
    }

    other_before = copy.deepcopy(o_stats["statistics"])
    other_members_before = list(o_members["memberIds"])
    upd = session.update_gate(p_id, x_min=2)
    stale_members = session.gate_members(c_id)
    stale_stats = session.get_gate_statistics(p_id)
    stale_flag = session.summary()["statisticsStale"]
    refreshed = session.refresh_statistics()
    p2 = session.gate_members(p_id)
    c2 = session.gate_members(c_id)
    o2 = session.gate_members(o_id)
    c2_stats = session.get_gate_statistics(c_id)
    o2_stats = session.get_gate_statistics(o_id)
    subset_p2 = set(c2["memberIds"]).issubset(set(p2["memberIds"]))
    check("H03_01_change_parent_marks_stale_refresh_updates_subset_counts_denominators_no_leak",
          upd.get("ok") and upd.get("result", {}).get("stale") is True
          and stale_members.get("ok") is False
          and stale_members["error"]["reason"] == "statistics_stale"
          and stale_stats.get("ok") is False
          and stale_stats["error"]["reason"] == "statistics_stale"
          and stale_flag is True
          and refreshed.get("ok") and refreshed.get("stale") is False
          and session.summary()["statisticsStale"] is False
          and p2.get("ok") and p2["memberIds"] == [
              "event-000003", "event-000004", "event-000005"] and p2["count"] == 3
          and c2.get("ok") and c2["memberIds"] == ["event-000004", "event-000005"]
          and c2["count"] == 2 and subset_p2
          and close(c2_stats["statistics"]["percentOfParent"], 2.0 / 3.0)
          and close(c2_stats["statistics"]["percentOfTotal"], 0.4)
          and c2_stats["statistics"]["parentCount"] == 3
          and close(session.get_gate_statistics(p_id)["statistics"]["percentOfTotal"], 3.0 / 5.0)
          and o2["memberIds"] == other_members_before
          and o2["count"] == 2
          and o2_stats["statistics"] == other_before,
          {"updateResultStale": upd.get("result"),
           "staleError": {"code": stale_members.get("error", {}).get("code"),
                          "reason": stale_members.get("error", {}).get("reason")},
           "afterRefresh": {"parent": {k: p2.get(k) for k in ("memberIds", "count")},
                            "child": {k: c2.get(k) for k in ("memberIds", "count")},
                            "childStats": c2_stats.get("statistics"),
                            "otherUnchanged": (o2["memberIds"] == other_members_before
                                               and o2_stats["statistics"] == other_before)},
           "subset": subset_p2})

    undo = session.undo()
    p_after_undo = session.gate_members(p_id)
    c_after_undo = session.gate_members(c_id)
    c_stats_undo = session.get_gate_statistics(c_id)
    redo = session.redo()
    redo_stale_error = session.gate_members(c_id)
    refresh_after_redo = session.refresh_statistics()
    p_redo = session.gate_members(p_id)
    c_redo = session.gate_members(c_id)
    c_stats_redo = session.get_gate_statistics(c_id)
    check("H03_02_undo_redo_parent_update_and_refresh_deterministic",
          undo.get("ok") and p_after_undo["count"] == 4
          and p_after_undo["memberIds"] == [
              "event-000002", "event-000003", "event-000004", "event-000005"]
          and c_after_undo["count"] == 2
          and close(c_stats_undo["statistics"]["percentOfParent"], 0.5)
          and redo.get("ok")
          and redo_stale_error.get("ok") is False
          and redo_stale_error["error"]["reason"] == "statistics_stale"
          and refresh_after_redo.get("ok")
          and p_redo["count"] == 3 and c_redo["count"] == 2
          and close(c_stats_redo["statistics"]["percentOfParent"], 2.0 / 3.0)
          and set(c_redo["memberIds"]).issubset(set(p_redo["memberIds"])),
          {"undoParent": p_after_undo.get("memberIds"),
           "undoChild": c_after_undo.get("memberIds"),
           "undoChildStats": c_stats_undo.get("statistics"),
           "redoStaleReason": redo_stale_error.get("error", {}).get("reason"),
           "afterRedoRefresh": {"parent": p_redo.get("memberIds"),
                                "child": c_redo.get("memberIds"),
                                "childStats": c_stats_redo.get("statistics")}})

    update_four = session.update_gate(p_id, x_min=4, x_max=5)
    refreshed_four = session.refresh_statistics()
    p4 = session.gate_members(p_id)
    c4 = session.gate_members(c_id)
    c4_stats = session.get_gate_statistics(c_id)
    o4 = session.gate_members(o_id)
    before_errors = copy.deepcopy(session.to_snapshot())
    error_calls = [
        ("cycle", session.set_gate_parent(p_id, c_id), "validation_failed", "cycle_detected"),
        ("parent-missing", session.set_gate_parent(c_id, "gate-9999"),
         "validation_failed", "parent_gate_not_found"),
        ("out-of-bounds", session.update_gate(p_id, x_min=100, x_max=200),
         "validation_failed", "gate_out_of_bounds"),
        ("empty", session.update_gate(p_id, x_min=2.2, x_max=2.4),
         "validation_failed", "empty_gate"),
        ("bad-property", session.update_gate(p_id, bogus=1),
         "validation_failed", "invalid_gate_property"),
        ("unknown-gate", session.update_gate("gate-9999", name="x"),
         "validation_failed", "gate_not_found"),
    ]
    err_ok = True
    err_schema = True
    for _name, res, code, reason in error_calls:
        err_schema = err_schema and (vdef(schema, "ErrorResponse", res) == [])
        err_ok = err_ok and (res.get("ok") is False
                             and res.get("error", {}).get("code") == code
                             and res.get("error", {}).get("reason") == reason)
    check("H03_03_parent_x_min_4_percentages_cycle_and_invalid_update_errors_no_state_change",
          update_four.get("ok") and refreshed_four.get("ok")
          and p4["memberIds"] == ["event-000005"] and p4["count"] == 1
          and c4["memberIds"] == ["event-000005"] and c4["count"] == 1
          and set(c4["memberIds"]).issubset(set(p4["memberIds"]))
          and close(c4_stats["statistics"]["percentOfParent"], 1.0)
          and close(c4_stats["statistics"]["percentOfTotal"], 0.2)
          and c4_stats["statistics"]["parentCount"] == 1
          and o4["memberIds"] == other_members_before
          and err_ok and err_schema
          and copy.deepcopy(session.to_snapshot()) == before_errors,
          {"parent": p4.get("memberIds"), "child": c4.get("memberIds"),
           "childStats": c4_stats.get("statistics"),
           "otherUnchanged": o4["memberIds"] == other_members_before,
           "errors": [{"code": r.get("error", {}).get("code"),
                       "reason": r.get("error", {}).get("reason")}
                      for _n, r, _c, _rs in error_calls],
           "schemaValid": err_schema,
           "stateUnchanged": copy.deepcopy(session.to_snapshot()) == before_errors})
    EXTRAS["h03"] = {"parentAfterUpdate": p2,
                     "childAfterUpdate": c2,
                     "otherUnchanged": o2["memberIds"] == other_members_before,
                     "afterParentMin4": {"parent": p4, "child": c4,
                                         "childStats": c4_stats.get("statistics")},
                     "errors": [{"reason": r.get("error", {}).get("reason")}
                                for _n, r, _c, _rs in error_calls]}

    snap = copy.deepcopy(session.to_snapshot())
    reopened = EventSession.from_snapshot(copy.deepcopy(snap), session_id="events-h03-reopen")
    reopen_snapshot_before_continue = copy.deepcopy(reopened.to_snapshot())
    tree_before = session.gate_tree()
    tree_re = reopened.gate_tree()
    re_members_p = reopened.gate_members(p_id)
    re_members_c = reopened.gate_members(c_id)
    re_stats_c = reopened.get_gate_statistics(c_id)
    re_scatter = reopened.scatter("sample-0001")
    re_report = reopened.workspace_report()
    undo_empty = reopened.undo()
    new_gate = reopened.create_rectangle_gate("sample-0001", 2, 3, 1, 2, name="After reopen")
    new_id = (new_gate.get("result") or {}).get("gate", {}).get("gateId")
    new_undo = reopened.undo()
    new_redo = reopened.redo()
    check("H03_04_snapshot_reopen_preserves_hierarchy_members_stats_counters_and_continues",
          norm_snapshot(reopen_snapshot_before_continue) == norm_snapshot(snap)
          and tree_re.get("ok") and tree_re.get("trees") == tree_before.get("trees")
          and re_members_p.get("memberIds") == p4.get("memberIds")
          and re_members_p.get("count") == p4.get("count")
          and re_members_c.get("memberIds") == c4.get("memberIds")
          and re_members_c.get("count") == c4.get("count")
          and re_stats_c.get("statistics") == c4_stats.get("statistics")
          and re_scatter.get("points") == session.scatter("sample-0001").get("points")
          and re_report["missingReferences"] == session.workspace_report()["missingReferences"]
          and re_report["samples"] == session.workspace_report()["samples"]
          and undo_empty.get("ok") is False and undo_empty["error"]["reason"] == "empty_undo_stack"
          and new_gate.get("ok") and new_id == "gate-0004"
          and new_gate.get("result", {}).get("memberIds") == [
              "event-000003", "event-000004"]
          and new_undo.get("ok") and new_redo.get("ok")
          and [g["gateId"] for g in reopened.list_gates()["gates"]]
          == ["gate-0001", "gate-0002", "gate-0003", "gate-0004"]
          and reopened.gate_members("gate-0004")["memberIds"] == [
              "event-000003", "event-000004"],
          {"snapshotReopenEqual": norm_snapshot(reopen_snapshot_before_continue)
           == norm_snapshot(snap),
           "treeEqual": tree_re.get("trees") == tree_before.get("trees"),
           "parentMembers": re_members_p.get("memberIds"),
           "childMembers": re_members_c.get("memberIds"),
           "childStats": re_stats_c.get("statistics"),
           "undoAfterReopen": undo_empty,
           "newGateId": new_id,
           "newGateMembers": new_gate.get("result", {}).get("memberIds")})
    EXTRAS["h03"]["snapshot"] = {
        "snapshotReopenEqual": norm_snapshot(reopen_snapshot_before_continue)
        == norm_snapshot(snap),
        "treeEqual": tree_re.get("trees") == tree_before.get("trees"),
        "newGateId": new_id,
        "newGateMembers": new_gate.get("result", {}).get("memberIds"),
    }


# =========================================================================
# C: capabilities / external unverified
# =========================================================================
def run_capabilities():
    diff = capability_diff()
    by_id = {c["id"]: c for c in diff["capabilities"]}
    probe = capability_diff()
    probe["capabilities"][0]["status"] = "MUTATED"
    diff2 = capability_diff()
    check("C01_capability_diff_counts_boundary_rule_and_deep_copy_isolation",
          diff["profile"]["profileId"] == PROFILE_ID
          and diff["profile"]["referenceKind"] == "internal-reference-profile"
          and diff["profile"]["boundaryRule"] == "inclusive"
          and diff["summary"] == {"supported": 3, "limited_degradation": 1,
                                  "unsupported": 5, "unverified_external": 1}
          and diff["total"] == 10 == len(CAPABILITIES)
          and all(by_id[k]["status"] == "supported"
                  for k in ("H01_sample_import_identity_missing_refs",
                            "H02_scatter_rectangle_polygon_gates",
                            "H03_parent_child_hierarchy_statistics"))
          and by_id["fcs_readonly_subset_parser"]["status"] == "limited_degradation"
          and all(by_id[k]["status"] == "unsupported"
                  for k in ("H04_coordinate_transforms", "H05_templates_batch_processing",
                            "H06_compensation_matrices", "H07_workspace_move_exchange",
                            "H08_layout_extensions"))
          and by_id["flowjo_desktop_native_wsp_external"]["status"] == "unverified_external"
          and all(item.get("note") and "publicApi" in item for item in diff["capabilities"])
          and diff2["capabilities"][0]["status"] == "supported",
          {"profile": diff["profile"], "summary": diff["summary"], "total": diff["total"],
           "statuses": {c["id"]: c["status"] for c in diff["capabilities"]},
           "mutationIsolated": diff2["capabilities"][0]["status"] == "supported"})
    ext = unverified_external_report()
    check("C02_external_unverified_flowjo_no_launch_native_wsp_unverified",
          ext.get("verified") is False
          and ext.get("profileId") == PROFILE_ID
          and "no FlowJo" in ext.get("policy", "")
          and "no user FlowJo" in ext.get("policy", "")
          and "not installed/downloaded/launched" in ext.get("softwareStatement", "")
          and ext.get("nativeFormats") == [".wsp", ".fcs (full format)"]
          and all(v is False for v in ext.get("features", {}).values())
          and "FlowJo" in ext.get("requiredForVerification", ""),
          {"report": copy.deepcopy(ext)})
    EXTRAS["capabilities"] = {"capabilityDiff": diff, "externalReport": copy.deepcopy(ext)}


def main():
    global WORKDIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    workdir = Path(args.workdir).resolve()
    out_dir = Path(args.out_dir).resolve()
    if workdir.exists() and any(workdir.iterdir()):
        raise SystemExit("workdir must be fresh/empty: " + str(workdir))
    if out_dir.exists() and any(out_dir.iterdir()):
        raise SystemExit("out-dir must be fresh/empty: " + str(out_dir))
    workdir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    WORKDIR = workdir
    schema = load_schema()
    run_boundary(schema)
    run_formats(schema)
    run_h01(schema)
    run_h02(schema)
    run_h03(schema)
    run_capabilities()
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MOD-H", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "headless FlowJo-style events workspace: H01 sample import/identity/missing refs, H02 scatter + rectangle/polygon gates (closed boundary), H03 parent-child Q03 hierarchy/statistics; read-only FCS/workspace adapters; no GUI/FlowJo/native WSP",
        "results": RESULTS,
    }
    (out_dir / "02-events-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scenario_map = {
        "03-h01-sample-import.json": {
            "task": "MOD-H", "scenario": "H01 same-name samples distinct identity, missing sample/reference list, read-only original hashes, stable event IDs and snapshot reopen",
            "result": EXTRAS.get("h01", {}),
        },
        "04-h02-gates.json": {
            "task": "MOD-H", "scenario": "H02 synthetic scatter, closed-boundary rectangle+polygon gates, exact member event IDs, invalid/out-of-bounds/empty gate errors",
            "result": EXTRAS.get("h02", {}),
        },
        "05-h03-q03-hierarchy.json": {
            "task": "MOD-H", "scenario": "H03/Q03 parent x>=1 (4) child x>=3 (2) 50%/40%, parent update/refresh/subset, undo/redo, snapshot reopen; FCS subset parse details",
            "result": {"q03": EXTRAS.get("q03", {}), "hierarchy": EXTRAS.get("h03", {}),
                       "formats": EXTRAS.get("formats", {})},
        },
        "06-capabilities.json": {
            "task": "MOD-H", "scenario": "flowjo-style capability diff and boundary rule",
            "result": EXTRAS.get("capabilities", {}).get("capabilityDiff", {}),
        },
        "07-external-unverified.json": {
            "task": "MOD-H", "scenario": "FlowJo desktop/native WSP/full FCS external unverified report",
            "result": EXTRAS.get("capabilities", {}).get("externalReport", {}),
        },
    }
    for name, obj in scenario_map.items():
        (out_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print("SUMMARY MOD-H pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
