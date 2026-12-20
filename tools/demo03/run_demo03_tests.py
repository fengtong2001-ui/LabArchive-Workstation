#!/usr/bin/env python3
"""DEMO-03 test suite (M4 S3 events->statistics->layout + S4 citations/layout).

Pure Python 3.9 standard library; synthetic fixtures are written only inside
the fresh --workdir.  No GUI/Office/external desktop application launch, no
network, no downloads or third-party dependencies.  Run from repository root:
  python3 tests/demo03/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import math
import platform
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from adapters.flow_formats import parse_fcs, resolve_workspace_samples  # noqa: E402
from adapters.vector_render import render_document, render_svg  # noqa: E402
from demo.s3 import (CAPABILITIES, FIELD_SPECS, LinkedLayoutBoard,  # noqa: E402
                     PROFILE_ID, PROFILE_IDS, S3Workflow, build_s3_fcs,
                     build_s3_manifest, capability_diff,
                     module_capability_summaries, run_s4_citations,
                     unverified_external_reports, write_s3_fixture)
from editors.vector import CONTRACT_VERSION  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402
from workers.statistics import StatisticsEngine  # noqa: E402

RESULTS = []
EXTRAS = {"s3": {}, "s4": {}, "s4_layout": {}}
WORKDIR = None
TOL_A = 1e-9
TOL_R = 1e-8


class RecalcProbe:
    def __init__(self):
        self.calls = []

    def notify(self, event):
        self.calls.append(copy.deepcopy(event))


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>")
    if len(text) > 1800:
        text = text[:1800] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:360]) if detail else ""))
    return bool(ok)


def close(a, b, tol=TOL_A):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol + TOL_R * abs(float(b))


def sha_bytes(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json")
                      .read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def prestate():
    return json.loads((ROOT / "docs/workstation/evidence/DEMO-03/DEMO-03-build-01/00-pre-state.json")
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


def extract_group(svg, object_id):
    lines = svg.splitlines()
    start = None
    for i, line in enumerate(lines):
        if ('data-object-id="%s"' % object_id) in line and line.lstrip().startswith("<g "):
            start = i
            break
    if start is None:
        return None
    indent = lines[start][:len(lines[start]) - len(lines[start].lstrip())]
    for j in range(start + 1, len(lines)):
        if lines[j] == indent + "</g>":
            return "\n".join(lines[start:j + 1])
    return None


def outer_lines(group):
    return [ln for ln in (group or "").splitlines()
            if 'data-role="frame-outer"' in ln or 'data-role="panel-label"' in ln]


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version_and_frozen_contracts_56",
          CONTRACT_VERSION == "1.0.0", {"contractVersion": CONTRACT_VERSION})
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
    check("B02_frozen_contracts_unchanged_56_files",
          len(expected) == 56 and not diffs,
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
        "tools/events/run_events_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/image/run_image_tests.py",
        "tools/plots/run_plots_tests.py",
        "tools/prism/run_prism_tests.py",
        "tools/references/run_references_tests.py",
        "tools/slides/run_slides_tests.py",
        "tools/statistics/run_statistics_tests.py",
        "tools/vector/run_vector_tests.py",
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
                 if not (ROOT / rel).exists()
                 or sha_bytes((ROOT / rel).read_bytes()) != h]
    check("B03_prestate_protected_old_files_and_reference_fixtures_unchanged",
          pre.get("protectedTreeFileCount") == len(pre.get("protectedTreeHashes", {}))
          and pre.get("protectedTreeFileCount", 0) > 1300 and not changed
          and ext_a04_required.issubset(set(ext_a04_changed))
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope)
          and len(pre.get("referenceHashes", {})) == 7 and not ref_diffs
          and pre.get("contractsFrozenCheck", {}).get("diff") == [],
          {"protectedFiles": pre.get("protectedTreeFileCount"),
           "changedCount": len(changed), "changedSample": changed[:10],
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed),
           "referenceCompared": len(pre.get("referenceHashes", {})),
           "referenceDiffs": ref_diffs,
           "contractsDiff": pre.get("contractsFrozenCheck", {}).get("diff")})

    stdlib = {"__future__", "copy", "hashlib", "json", "struct", "pathlib"}
    first_party = ("adapters.", "editors.", "workers.", "demo.", "core.",
                   "shell.", "contracts.")
    forbidden = ["numpy", "pandas", "scipy", "matplotlib", "PIL", "cairo",
                 "tkinter", "PyQt", "PySide", "subprocess", "socket", "urllib",
                 "requests", "sqlite3", "selenium", "playwright", "os.system",
                 "Popen", "open("]
    files = sorted((ROOT / "demo/s3").glob("*.py"))
    bad_imports = []
    bad_tokens = []
    for fp in files:
        for mod in ast_imports(fp):
            if mod.startswith(".") or mod in stdlib or mod.startswith(first_party):
                continue
            bad_imports.append((fp.name, mod))
        text = fp.read_text(encoding="utf-8")
        for tok in forbidden:
            if tok in text:
                bad_tokens.append((fp.name, tok))
    check("B04_demo_s3_integration_imports_only_stdlib_and_existing_layers_no_gui_network",
          len(files) >= 6 and not bad_imports and not bad_tokens
          and (ROOT / "demo/s3/README.md").is_file(),
          {"files": [f.name for f in files], "badImports": bad_imports,
           "badTokens": bad_tokens})

    wrapper = ROOT / "tests/demo03/run_tests.py"
    wrapper_imports = ast_imports(wrapper)
    wrapper_bad = [m for m in wrapper_imports
                   if m not in ("__future__", "os", "subprocess", "sys", "pathlib")]
    check("B05_thin_wrapper_stdlib_only_and_readmes_exist",
          not wrapper_bad and (ROOT / "tests/demo03/README.md").is_file()
          and (ROOT / "demo/s3/README.md").is_file()
          and (ROOT / "tools/demo03/run_demo03_tests.py").is_file(),
          {"wrapperImports": wrapper_imports, "wrapperBad": wrapper_bad})

    # representative PACT ErrorResponse envelopes
    w = S3Workflow(WORKDIR / "b06-errors")
    bad_bounds = w.update_upstream_parent(10, 1, -10, 10)
    bad_oob = w.update_upstream_parent(9, 10, -10, 10)
    stale_upd = w.update_upstream_parent(5, 10, -10, 10)
    stale_summary = w.current_summary()
    stale_render = w.render_layout()
    stale_sync = w.sync_layout_from_statistics()
    missing_field = w.locate_field("field-404")
    missing_var = w.stats.run_descriptive("var-404")
    bad_prop = w.stats.update_variable("var-0003", {"name": "bad"})
    unsupported_stats = StatisticsEngine().run({
        "contractVersion": "1.0.0", "method": "crosstab", "variableId": "var-0003"})
    bad_render = render_svg(w.board.vector.to_snapshot(), format="pdf")
    envs = [
        ("bad-bounds", bad_bounds, "validation_failed", "invalid_gate_bounds"),
        ("bad-oob", bad_oob, "validation_failed", "gate_out_of_bounds"),
        ("stale-summary", stale_summary, "invalid_command", "statistics_stale"),
        ("stale-render", stale_render, "invalid_command", "statistics_stale"),
        ("stale-sync", stale_sync, "invalid_command", "statistics_stale"),
        ("missing-field", missing_field, "not_found", "field_not_found"),
        ("missing-var", missing_var, "not_found", "variable_not_found"),
        ("bad-prop", bad_prop, "validation_failed", "invalid_variable_property"),
        ("unsupported-stats", unsupported_stats, "unsupported_operation", "unsupported_method"),
        ("bad-render", bad_render, "unsupported_capability", "unsupported_export_format"),
    ]
    got = {n: (res.get("error", {}).get("code"),
               res.get("error", {}).get("reason")) for n, res, _c, _r in envs}
    schema_valid = all(vdef(schema, "ErrorResponse", res) == []
                       for _n, res, _c, _r in envs)
    check("B06_representative_error_envelopes_pact_schema_valid",
          stale_upd.get("ok") and schema_valid and all(got[n] == (c, r)
                                                       for n, _res, c, r in envs),
          {"schemaValid": schema_valid, "results": got})

    fx = WORKDIR / "fixture-check"
    info = write_s3_fixture(fx)
    raw_before = (fx / info["fcsRelPath"]).read_bytes()
    raw_after = (fx / info["fcsRelPath"]).read_bytes()
    manifest = json.loads((fx / info["manifestRelPath"]).read_text(encoding="utf-8"))
    parsed = parse_fcs(raw_before)
    resolved = resolve_workspace_samples(
        json.dumps(manifest), {info["locator"]: raw_before})
    third = [m for m in ("numpy", "pandas", "scipy", "PIL", "cairo", "tkinter",
                         "PyQt5", "PySide6")
             if m in sys.modules]
    check("B07_synthetic_fixture_in_workdir_parses_and_no_third_party_modules",
          info["fcsSha256"] == sha_bytes(raw_before) == sha_bytes(raw_after)
          and manifest == build_s3_manifest(build_s3_fcs())
          and manifest.get("schema") == "flowjo.workspace.v1"
          and parsed.get("ok") and parsed.get("readOnly") is True
          and parsed.get("eventCount") == 8 and parsed.get("parameterCount") == 4
          and parsed.get("channels") == ["x", "y", "score", "group"]
          and parsed.get("events")[0] == [0.0, 0.0, 1.0, 1.0]
          and parsed.get("events")[5] == [5.0, 2.0, 99.0, 1.0]
          and resolved.get("ok") and resolved.get("resolvedCount") == 1
          and resolved.get("missingCount") == 0 and not third,
          {"fixture": info["fcsRelPath"], "fcsSha256": info["fcsSha256"],
           "fcsBytes": info["fcsBytes"], "fcsOK": parsed.get("ok"),
           "readOnly": parsed.get("readOnly"),
           "channels": parsed.get("channels"),
           "resolvedCount": resolved.get("resolvedCount"), "thirdParty": third})


# =========================================================================
# S3 checks
# =========================================================================
def run_s3(schema):
    root = WORKDIR / "s3-01"
    probe = RecalcProbe()
    w = S3Workflow(root, recalc_port=probe)
    # Event table and gates
    wr = w.events.workspace_report()
    xv = w.events.channel_values("sample-0001", "x")
    sv = w.events.channel_values("sample-0001", "score")
    gv = w.events.channel_values("sample-0001", "group")
    parent_m = w.events.gate_members(w.parent_gate_id)
    child_m = w.events.gate_members(w.child_gate_id)
    tree = w.events.gate_tree("sample-0001")
    child_stats = w.events.get_gate_statistics(w.child_gate_id)["statistics"]
    vars_view = w.stats.variable_view()
    vars_by_name = {v["name"]: v for v in vars_view["variables"]}
    fields = w.standardized_fields()
    loc_field = w.locate_field("field-0003")
    loc_field_bad = w.locate_field("field-404")
    summary = w.current_summary()
    out1 = w.stats.get_output("out-0001")["output"]
    loc_out1 = w.stats.locate_output("out-0001")
    layout = w.layout_status()
    render1 = w.render_layout()
    render2 = w.render_layout()
    info1 = w.board.layout_info()
    check("S3_01_events_gates_subset_statistics_fields_units_outputs_traceability",
          wr.get("ok") and wr.get("totalEvents") == 8 and wr.get("resolvedCount") == 1
          and wr.get("missingCount") == 0 and xv.get("values") == [
              0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
          and sv.get("values") == [1.0, 2.0, 3.0, 4.0, 5.0, 99.0, 6.0, 7.0]
          and gv.get("values") == [1.0, 1.0, 1.0, 2.0, 2.0, 1.0, 2.0, 2.0]
          and xv.get("eventIds") == ["event-%06d" % i for i in range(1, 9)]
          and w.parent_gate_id == "gate-0001" and w.child_gate_id == "gate-0002"
          and parent_m.get("memberIds") == ["event-%06d" % i for i in range(2, 9)]
          and parent_m.get("count") == 7
          and child_m.get("memberIds") == ["event-%06d" % i for i in range(4, 9)]
          and child_m.get("count") == 5 and child_stats.get("parentCount") == 7
          and child_stats.get("totalCount") == 8
          and close(child_stats.get("percentOfParent"), 5.0 / 7.0)
          and close(child_stats.get("percentOfTotal"), 5.0 / 8.0)
          and tree.get("ok") and len(tree.get("trees", [])) == 1
          and tree["trees"][0]["gateId"] == "gate-0001"
          and len(tree["trees"][0].get("children", [])) == 1
          and tree["trees"][0]["children"][0]["gateId"] == "gate-0002"
          and sorted(vars_by_name) == ["group", "score", "x", "y"]
          and [vars_by_name[n]["variableId"] for n in ("x", "y", "score", "group")]
          == ["var-0001", "var-0002", "var-0003", "var-0004"]
          and vars_by_name["score"]["dataType"] == "numeric"
          and vars_by_name["score"]["measure"] == "scale"
          and vars_by_name["score"]["decimals"] == 1
          and vars_by_name["score"]["label"] == "信号强度"
          and vars_by_name["score"]["userMissing"] == [
              {"kind": "discrete", "values": [99]}]
          and vars_by_name["group"]["measure"] == "nominal"
          and vars_by_name["group"]["decimals"] == 0
          and vars_by_name["group"]["label"] == "处理组"
          and vars_by_name["group"]["valueLabels"] == [
              {"value": 1, "label": "对照"}, {"value": 2, "label": "处理"}]
          and fields.get("ok") and fields.get("count") == 4 == len(FIELD_SPECS)
          and fields.get("digest") == w.field_registry_digest()
          and fields.get("digest") == "sha256:c51686d0fa4942848a8f5cd1391a62abd0be85d9e5de979ff6f77b49771a2e56"
          and [f["unit"] for f in fields["fields"]] == ["a.u.", "a.u.", "a.u.", "code"]
          and [f["variableId"] for f in fields["fields"]]
          == ["var-0001", "var-0002", "var-0003", "var-0004"]
          and loc_field.get("ok") and loc_field.get("variableId") == "var-0003"
          and loc_field.get("unit") == "a.u." and loc_field.get("sourceChannel") == "score"
          and loc_field.get("userMissing") == [{"kind": "discrete", "values": [99]}]
          and vdef(schema, "ErrorResponse", loc_field_bad) == []
          and loc_field_bad.get("error", {}).get("reason") == "field_not_found"
          and summary.get("ok") and summary.get("status") == "current"
          and summary.get("stale") is False
          and summary["subset"]["childEventIds"] == [
              "event-000004", "event-000005", "event-000006",
              "event-000007", "event-000008"]
          and summary["subset"]["parentEventIds"] == [
              "event-000002", "event-000003", "event-000004", "event-000005",
              "event-000006", "event-000007", "event-000008"]
          and summary["subset"]["childCount"] == 5
          and summary["subset"]["parentCount"] == 7
          and close(summary["subset"]["childPercentOfParent"], 5.0 / 7.0)
          and close(summary["subset"]["childPercentOfTotal"], 5.0 / 8.0)
          and summary["subset"]["statsFilterId"] == "filter-0001"
          and summary["subset"]["statsInputRowIds"] == [
              "row-0004", "row-0005", "row-0006", "row-0007", "row-0008"]
          and summary["subset"]["eventRowMapping"][0] == {
              "eventId": "event-000004", "rowId": "row-0004"}
          and summary["subset"]["mappingMatches"] is True
          and summary["descriptiveScore"]["outputId"] == "out-0001"
          and summary["descriptiveScore"]["variableId"] == "var-0003"
          and summary["descriptiveScore"]["validN"] == 4
          and summary["descriptiveScore"]["missingN"] == 1
          and summary["descriptiveScore"]["userMissingN"] == 1
          and summary["descriptiveScore"]["systemMissingN"] == 0
          and summary["descriptiveScore"]["totalN"] == 5
          and close(summary["descriptiveScore"]["mean"], 5.5)
          and close(summary["descriptiveScore"]["sum"], 22.0)
          and close(summary["descriptiveScore"]["median"], 5.5)
          and close(summary["descriptiveScore"]["variance"], 5.0 / 3.0)
          and close(summary["descriptiveScore"]["stdDev"], math.sqrt(5.0 / 3.0))
          and close(summary["descriptiveScore"]["min"], 4.0)
          and close(summary["descriptiveScore"]["max"], 7.0)
          and summary["descriptiveScore"]["engine"] == {
              "name": "workers.statistics", "version": "1.0.0"}
          and summary["descriptiveScore"]["runId"].startswith("stats-run-")
          and summary["descriptiveScore"]["inputDigest"].startswith("sha256:")
          and summary["descriptiveScore"]["missingRules"] == [
              {"kind": "discrete", "values": [99]}]
          and summary["descriptiveScore"]["labelDisplay"] is False
          and [(c["value"], c["label"], c["count"])
               for c in summary["frequencyGroup"]["validCategories"]]
          == [(1.0, "对照", 1), (2.0, "处理", 4)]
          and summary["frequencyGroup"]["missingN"] == 0
          and summary["frequencyGroup"]["systemMissingN"] == 0
          and [(c["value"], c["count"])
               for c in summary["frequencyScore"]["validCategories"]]
          == [(4.0, 1), (5.0, 1), (6.0, 1), (7.0, 1)]
          and [(c["value"], c["count"], c["missingKind"])
               for c in summary["frequencyScore"]["missingCategories"]]
          == [(99.0, 1, "user")]
          and summary["frequencyScore"]["systemMissingCount"] == 0
          and summary["standardizedFields"]["digest"] == w.field_registry_digest()
          and out1.get("node", {}).get("mean") == 5.5
          and loc_out1.get("ok") and loc_out1.get("outputId") == "out-0001"
          and loc_out1.get("variableId") == "var-0003"
          and loc_out1.get("parameters", {}).get("inputRowIds")
          == ["row-0004", "row-0005", "row-0006", "row-0007", "row-0008"]
          and layout.get("ok") and layout.get("stale") is False
          and layout["frameBindings"]["A"]["sourceId"] == "s3-score-summary"
          and layout["frameBindings"]["A"]["sourceVersion"] == 1
          and layout["frameBindings"]["A"]["bindingVersion"] == 1
          and layout["frameBindings"]["A"]["panelLabel"] == "A"
          and layout["frameBindings"]["A"]["geometry"] == {
              "x": 40.0, "y": 70.0, "width": 320.0, "height": 240.0}
          and layout["frameBindings"]["B"]["sourceId"] == "s3-group-frequency"
          and layout["frameBindings"]["B"]["panelLabel"] == "B"
          and layout["frameBindings"]["B"]["geometry"] == {
              "x": 420.0, "y": 70.0, "width": 320.0, "height": 240.0}
          and info1["frameA"]["content"]["values"] == [4.0, 1.0, 5.5]
          and info1["frameB"]["content"]["values"] == [1.0, 4.0]
          and render1.get("ok") and render2.get("ok")
          and render1.get("svg") == render2.get("svg")
          and render1.get("svgSha256") == render2.get("svgSha256")
          and probe.calls == [] and w.board.vector.frame_data_update_count == 0,
          {"events": {"totalEvents": wr.get("totalEvents"),
                      "parentMembers": parent_m.get("memberIds"),
                      "childMembers": child_m.get("memberIds"),
                      "childStats": child_stats},
           "fields": {"digest": fields.get("digest"),
                      "fields": fields.get("fields")},
           "summary": summary,
           "locateOut1": {k: loc_out1.get(k) for k in
                          ("outputId", "variableId", "variableName", "validN",
                           "missingN", "mean", "inputDigest", "runId")},
           "layout": {"frameBindings": layout.get("frameBindings"),
                      "frameA": info1["frameA"], "frameB": info1["frameB"],
                      "paintOrder": info1["paintOrder"],
                      "svgBytes": render1.get("svgBytes"),
                      "svgSha256": render1.get("svgSha256")},
           "probeCalls": probe.calls})
    EXTRAS["s3"]["initial"] = {
        "events": {"totalEvents": wr.get("totalEvents"),
                   "parentGateId": w.parent_gate_id,
                   "childGateId": w.child_gate_id,
                   "parentMemberIds": parent_m.get("memberIds"),
                   "childMemberIds": child_m.get("memberIds"),
                   "childStatistics": child_stats,
                   "eventIds": xv.get("eventIds"),
                   "channels": {"x": xv.get("values"), "score": sv.get("values"),
                                "group": gv.get("values")}},
        "fields": fields,
        "summary": summary,
        "layout": {"frameBindings": layout.get("frameBindings"),
                   "paintOrder": info1["paintOrder"],
                   "svgBytes": render1.get("svgBytes"),
                   "svgSha256": render1.get("svgSha256")},
        "signal": {"statsVariables": vars_view["variables"],
                   "locateFieldScore": loc_field},
    }

    # S3_02 stale + refresh
    root2 = WORKDIR / "s3-02"
    probe2 = RecalcProbe()
    w2 = S3Workflow(root2, recalc_port=probe2)
    vars_before = copy.deepcopy(w2.stats.variable_view()["variables"])
    raw_digest_before = w2.stats.raw_values_digest()
    field_digest_before = w2.field_registry_digest()
    events_before = w2.events.to_snapshot()
    stats_before = w2.stats.to_snapshot()
    info_before = copy.deepcopy(w2.board.layout_info())
    svg_before = w2.render_layout()["svg"]
    group_a_before = extract_group(svg_before, "frame-0001")
    group_b_before = extract_group(svg_before, "frame-0002")
    old_ids = dict(w2.current_output_ids)
    upd = w2.update_upstream_parent(5, 10, -10, 10)
    stale_events_members = w2.events.gate_members(w2.child_gate_id)
    stale_summary = w2.current_summary()
    stale_render = w2.render_layout()
    stale_sync = w2.sync_layout_from_statistics()
    stale_view = w2.stale_view()
    stale_layout = w2.layout_status()
    stale_fields_digest = w2.field_registry_digest()
    vars_stale = copy.deepcopy(w2.stats.variable_view()["variables"])
    raw_stale_digest = w2.stats.raw_values_digest()
    stale_frame_a_values = copy.deepcopy(w2.board.layout_info()["frameA"]["content"]["values"])
    stale_frame_b_values = copy.deepcopy(w2.board.layout_info()["frameB"]["content"]["values"])
    stale_events_summary = w2.events.summary()
    was_stale = w2.stale
    stale_context_snapshot = copy.deepcopy(w2.stale_context)
    stale_probe_calls = list(probe2.calls)
    refresh = w2.refresh()
    summary2 = w2.current_summary()
    layout2 = w2.layout_status()
    render_after = w2.render_layout()
    svg_after = render_after.get("svg", "")
    group_a_after = extract_group(svg_after, "frame-0001")
    group_b_after = extract_group(svg_after, "frame-0002")
    info_after = w2.board.layout_info()
    vars_after = copy.deepcopy(w2.stats.variable_view()["variables"])
    no_op_refresh = w2.refresh()
    check("S3_02_parent_update_marks_stale_refresh_updates_outputs_metadata_layout",
          upd.get("ok") and upd.get("stale") is True and upd.get("current") is False
          and upd.get("eventsStatisticsStale") is True
          and upd.get("recalcNotifications") == 0
          and upd.get("childGateStaleError", {}).get("ok") is False
          and upd["childGateStaleError"]["error"]["code"] == "invalid_command"
          and upd["childGateStaleError"]["error"]["reason"] == "statistics_stale"
          and stale_events_members.get("ok") is False
          and stale_events_members["error"]["reason"] == "statistics_stale"
          and stale_events_summary.get("statisticsStale") is True
          and was_stale is True and stale_context_snapshot is not None
          and vdef(schema, "ErrorResponse", stale_summary) == []
          and stale_summary.get("error", {}).get("code") == "invalid_command"
          and stale_summary.get("error", {}).get("reason") == "statistics_stale"
          and vdef(schema, "ErrorResponse", stale_render) == []
          and stale_render.get("error", {}).get("reason") == "statistics_stale"
          and vdef(schema, "ErrorResponse", stale_sync) == []
          and stale_sync.get("error", {}).get("reason") == "statistics_stale"
          and stale_view.get("ok") and stale_view.get("stale") is True
          and stale_view.get("current") is False
          and stale_view.get("status") == "stale"
          and stale_view.get("valuesAreCurrent") is False
          and stale_view.get("lastKnownOutputIds") == old_ids
          and all(e["status"] == "stale" for e in stale_view.get("outputHistory", []))
          and stale_view["layout"]["current"] is False
          and stale_view["layout"]["stale"] is True
          and all(not b["current"] and b["stale"]
                  for b in stale_view["layout"]["frameBindings"].values())
          and stale_layout.get("stale") is True
          and stale_layout.get("current") is False
          and stale_fields_digest == field_digest_before
          and vars_stale == vars_before and raw_stale_digest == raw_digest_before
          and stale_probe_calls == []
          and stale_frame_a_values == [4.0, 1.0, 5.5]
          and stale_frame_b_values == [1.0, 4.0]
          and refresh.get("ok") and refresh.get("refreshed") is True
          and refresh.get("current") is True and refresh.get("stale") is False
          and refresh.get("refreshCount") == 1
          and refresh.get("previousOutputIds") == old_ids
          and refresh.get("currentOutputIds") == {
              "descriptiveScore": "out-0004", "frequencyGroup": "out-0005",
              "frequencyScore": "out-0006"}
          and [(e["outputId"], e["status"])
               for e in refresh.get("outputHistory", [])] == [
              ("out-0001", "superseded"), ("out-0002", "superseded"),
              ("out-0003", "superseded"), ("out-0004", "current"),
              ("out-0005", "current"), ("out-0006", "current")]
          and w2.stale is False and w2.stale_context is None
          and w2.events.summary()["statisticsStale"] is False
          and summary2.get("ok") and summary2.get("status") == "current"
          and summary2.get("stale") is False
          and summary2["subset"]["childEventIds"] == [
              "event-000006", "event-000007", "event-000008"]
          and summary2["subset"]["childCount"] == 3
          and summary2["subset"]["parentEventIds"] == [
              "event-000006", "event-000007", "event-000008"]
          and summary2["subset"]["parentCount"] == 3
          and close(summary2["subset"]["childPercentOfParent"], 1.0)
          and close(summary2["subset"]["childPercentOfTotal"], 3.0 / 8.0)
          and summary2["subset"]["statsFilterId"] == "filter-0002"
          and summary2["subset"]["statsInputRowIds"] == [
              "row-0006", "row-0007", "row-0008"]
          and summary2["subset"]["mappingMatches"] is True
          and summary2["descriptiveScore"]["outputId"] == "out-0004"
          and summary2["descriptiveScore"]["validN"] == 2
          and summary2["descriptiveScore"]["missingN"] == 1
          and summary2["descriptiveScore"]["userMissingN"] == 1
          and summary2["descriptiveScore"]["systemMissingN"] == 0
          and summary2["descriptiveScore"]["totalN"] == 3
          and close(summary2["descriptiveScore"]["mean"], 6.5)
          and close(summary2["descriptiveScore"]["sum"], 13.0)
          and close(summary2["descriptiveScore"]["median"], 6.5)
          and close(summary2["descriptiveScore"]["variance"], 0.5)
          and close(summary2["descriptiveScore"]["stdDev"], math.sqrt(0.5))
          and close(summary2["descriptiveScore"]["min"], 6.0)
          and close(summary2["descriptiveScore"]["max"], 7.0)
          and summary2["descriptiveScore"]["missingRules"] == [
              {"kind": "discrete", "values": [99]}]
          and [(c["value"], c["label"], c["count"])
               for c in summary2["frequencyGroup"]["validCategories"]]
          == [(1.0, "对照", 1), (2.0, "处理", 2)]
          and summary2["frequencyGroup"]["validN"] == 3
          and summary2["frequencyGroup"]["missingN"] == 0
          and [(c["value"], c["count"])
               for c in summary2["frequencyScore"]["validCategories"]]
          == [(6.0, 1), (7.0, 1)]
          and [(c["value"], c["count"], c["missingKind"])
               for c in summary2["frequencyScore"]["missingCategories"]]
          == [(99.0, 1, "user")]
          and summary2["frequencyScore"]["validN"] == 2
          and summary2["frequencyScore"]["missingN"] == 1
          and vars_after == vars_before
          and w2.field_registry_digest() == field_digest_before
          and w2.stats.raw_values_digest() == raw_digest_before
          and w2.locate_field("field-0004").get("unit") == "code"
          and layout2.get("ok") and layout2.get("stale") is False
          and layout2.get("layoutVersion") == 2
          and layout2["frameBindings"]["A"]["sourceVersion"] == 2
          and layout2["frameBindings"]["A"]["bindingVersion"] == 2
          and layout2["frameBindings"]["A"]["sourceId"] == "s3-score-summary"
          and layout2["frameBindings"]["B"]["sourceVersion"] == 2
          and layout2["frameBindings"]["B"]["bindingVersion"] == 2
          and layout2["frameBindings"]["B"]["sourceId"] == "s3-group-frequency"
          and layout2["frameBindings"]["A"]["panelLabel"] == "A"
          and layout2["frameBindings"]["B"]["panelLabel"] == "B"
          and info_after["frameA"]["content"]["values"] == [2.0, 1.0, 6.5]
          and info_after["frameB"]["content"]["values"] == [1.0, 2.0]
          and all(info_after["frameA"][k] == info_before["frameA"][k]
                  for k in ("x", "y", "width", "height", "style", "panelLabel",
                            "layerId", "artboardId", "linkId", "name"))
          and all(info_after["frameB"][k] == info_before["frameB"][k]
                  for k in ("x", "y", "width", "height", "style", "panelLabel",
                            "layerId", "artboardId", "linkId", "name"))
          and info_after["paintOrder"] == info_before["paintOrder"]
          and info_after["artboardOrder"] == info_before["artboardOrder"]
          and info_after["artboard1"]["layerOrder"]
          == info_before["artboard1"]["layerOrder"]
          and render_after.get("ok") and render_after.get("svgBytes", 0) > 0
          and render_after.get("svgSha256") != render_before_sha(svg_before)
          and outer_lines(group_a_before) == outer_lines(group_a_after)
          and outer_lines(group_b_before) == outer_lines(group_b_after)
          and len(outer_lines(group_a_after)) == 2
          and len(outer_lines(group_b_after)) == 2
          and group_a_before != group_a_after and group_b_before != group_b_after
          and len(probe2.calls) == 2
          and [c["frameId"] for c in probe2.calls] == ["frame-0001", "frame-0002"]
          and [c["sourceId"] for c in probe2.calls]
          == ["s3-score-summary", "s3-group-frequency"]
          and [c["sourceVersion"] for c in probe2.calls] == [2, 2]
          and info_after["frameDataUpdateCount"] == 2
          and refresh["layout"]["frameDataUpdateCount"] == 2
          and refresh.get("recalcNotifications") == 2
          and no_op_refresh.get("ok") and no_op_refresh.get("refreshed") is False
          and no_op_refresh.get("current") is True
          and no_op_refresh.get("recalcNotifications") == 0
          and len(probe2.calls) == 2,
          {"staleUpdate": {"childGateStaleError":
                           upd.get("childGateStaleError"),
                           "staleView": stale_view},
           "refresh": {"previousOutputIds": refresh.get("previousOutputIds"),
                       "currentOutputIds": refresh.get("currentOutputIds"),
                       "outputHistory": refresh.get("outputHistory"),
                       "summary": summary2,
                       "layout": layout2},
           "metadataPreserved": {"variablesEqual": vars_after == vars_before,
                                 "fieldDigest": w2.field_registry_digest(),
                                 "rawDigestEqual": w2.stats.raw_values_digest() == raw_digest_before},
           "layout": {"frameBindings": layout2.get("frameBindings"),
                      "frameA": info_after["frameA"],
                      "frameB": info_after["frameB"],
                      "paintOrder": info_after["paintOrder"],
                      "outerA": outer_lines(group_a_after),
                      "outerB": outer_lines(group_b_after),
                      "frameAChanged": group_a_before != group_a_after,
                      "frameBChanged": group_b_before != group_b_after,
                      "svgShaBefore": render_before_sha(svg_before),
                      "svgShaAfter": render_after.get("svgSha256")},
           "probeCalls": probe2.calls,
           "noOpRefresh": {k: no_op_refresh.get(k) for k in
                           ("refreshed", "current", "refreshCount",
                            "recalcNotifications")}})
    EXTRAS["s3"]["stale_refresh"] = {
        "staleUpdate": {"childGateStaleError": upd.get("childGateStaleError"),
                        "eventsStaleSummary": stale_events_summary,
                        "staleView": stale_view},
        "refresh": {"previousOutputIds": refresh.get("previousOutputIds"),
                    "currentOutputIds": refresh.get("currentOutputIds"),
                    "outputHistory": refresh.get("outputHistory"),
                    "summary": summary2,
                    "layout": layout2},
        "metadataPreserved": {"variablesEqual": vars_after == vars_before,
                              "fieldDigest": w2.field_registry_digest(),
                              "rawDigestEqual": w2.stats.raw_values_digest() == raw_digest_before},
        "layout": {"frameBindings": layout2.get("frameBindings"),
                   "frameA": {k: info_after["frameA"][k] for k in
                              ("objectId", "x", "y", "width", "height", "style",
                               "panelLabel", "linkId", "binding", "content")},
                   "frameB": {k: info_after["frameB"][k] for k in
                              ("objectId", "x", "y", "width", "height", "style",
                               "panelLabel", "linkId", "binding", "content")},
                   "paintOrder": info_after["paintOrder"],
                   "outerA": outer_lines(group_a_after),
                   "outerB": outer_lines(group_b_after),
                   "frameAChanged": group_a_before != group_a_after,
                   "frameBChanged": group_b_before != group_b_after,
                   "svgShaBefore": sha_bytes(svg_before.encode("utf-8")),
                   "svgShaAfter": render_after.get("svgSha256")},
        "probeCalls": probe2.calls,
        "noOpRefresh": {k: no_op_refresh.get(k) for k in
                        ("refreshed", "current", "refreshCount",
                         "recalcNotifications")},
    }

    # S3_03 layout ops no recalc, second document, snapshot reopen/continue
    root3 = WORKDIR / "s3-03"
    probe3 = RecalcProbe()
    w3 = S3Workflow(root3, recalc_port=probe3)
    probe_sec = RecalcProbe()
    sec = w3.make_layout_document(offset_y=300, session_id="s3-secondary",
                                  recalc_port=probe_sec)
    sec_snap_before = copy.deepcopy(sec.snapshot())
    stats_snap_before = w3.stats.to_snapshot()
    events_snap_before = w3.events.to_snapshot()
    summary_before = w3.current_summary()
    svg_sha_initial = w3.render_layout()["svgSha256"]
    old_paint = w3.board.layout_info()["paintOrder"]
    move_board = w3.board.vector.move_artboard("artboard-0002", dx=60, dy=20)
    reorder_layer = w3.board.vector.reorder_layer("artboard-0001", "layer-0002", 0)
    old_svg_sha = w3.render_layout()["svgSha256"]
    layout_after_ops = w3.layout_status()
    summary_after_ops = w3.current_summary()
    sec_after_ops = sec.snapshot()
    ops_ok = (move_board.get("ok") and reorder_layer.get("ok")
              and w3.stats.to_snapshot() == stats_snap_before
              and w3.events.to_snapshot() == events_snap_before
              and summary_after_ops == summary_before
              and sec.snapshot() == sec_snap_before
              and probe3.calls == [] and probe_sec.calls == []
              and w3.board.vector.frame_data_update_count == 0
              and sec.binding_a()["geometry"]["y"] == 370.0
              and sec.binding_b()["geometry"]["y"] == 370.0)
    snap = w3.to_snapshot()
    probe_reopen = RecalcProbe()
    reopened = S3Workflow.from_snapshot(copy.deepcopy(snap),
                                        recalc_port=probe_reopen)
    reopen_snap_eq = reopened.to_snapshot() == snap
    reopen_summary = reopened.current_summary()
    reopen_svg = reopened.render_layout()
    reopen_layout = reopened.layout_status()
    reopen_upd = reopened.update_upstream_parent(5, 10, -10, 10)
    reopen_refresh = reopened.refresh()
    reopen_summary2 = reopened.current_summary()
    reopen_svg2 = reopened.render_layout()
    original_unchanged = (w3.to_snapshot() == snap
                          and w3.current_output_ids == {
                              "descriptiveScore": "out-0001",
                              "frequencyGroup": "out-0002",
                              "frequencyScore": "out-0003"}
                          and w3.stale is False and probe3.calls == [])
    check("S3_03_layout_ops_zero_recalc_second_document_independent_and_snapshot_reopen",
          ops_ok
          and layout_after_ops.get("stale") is False
          and layout_after_ops["paintOrder"] != old_paint
          and layout_after_ops["paintOrder"][0] == "frame-0002"
          and layout_after_ops["frameBindings"]["A"]["geometry"] == {
              "x": 40.0, "y": 70.0, "width": 320.0, "height": 240.0}
          and layout_after_ops["frameBindings"]["B"]["geometry"] == {
              "x": 420.0, "y": 70.0, "width": 320.0, "height": 240.0}
          and sec.binding_a()["geometry"] == {
              "x": 40.0, "y": 370.0, "width": 320.0, "height": 240.0}
          and sec.binding_b()["geometry"] == {
              "x": 420.0, "y": 370.0, "width": 320.0, "height": 240.0}
          and sec.binding_a()["sourceId"] == "s3-score-summary"
          and sec.binding_b()["sourceId"] == "s3-group-frequency"
          and reopen_snap_eq and reopen_summary == summary_before
          and reopen_layout == layout_after_ops
          and reopen_svg.get("ok") and reopen_svg.get("svgSha256") == old_svg_sha
          and reopen_upd.get("ok") and reopen_refresh.get("ok")
          and reopen_refresh.get("currentOutputIds") == {
              "descriptiveScore": "out-0004", "frequencyGroup": "out-0005",
              "frequencyScore": "out-0006"}
          and reopen_summary2.get("descriptiveScore", {}).get("mean") == 6.5
          and reopen_summary2.get("descriptiveScore", {}).get("validN") == 2
          and reopen_svg2.get("ok")
          and reopen_svg2.get("svgSha256") != old_svg_sha
          and len(probe_reopen.calls) == 2
          and reopened.layout_status()["frameBindings"]["A"]["sourceVersion"] == 2
          and reopened.layout_status()["frameBindings"]["B"]["sourceVersion"] == 2
          and reopened.layout_status()["frameBindings"]["A"]["bindingVersion"] == 2
          and reopened.layout_status()["frameBindings"]["B"]["bindingVersion"] == 2
          and reopened.field_registry_digest() == w3.field_registry_digest()
          and original_unchanged,
          {"layoutOps": {"moveArtboard": move_board.get("ok"),
                         "reorderLayer": reorder_layer.get("ok"),
                         "paintOrderBefore": old_paint,
                         "paintOrderAfter": layout_after_ops.get("paintOrder"),
                         "statsSnapshotUnchanged": True,
                         "eventsSnapshotUnchanged": True,
                         "summaryUnchanged": summary_after_ops == summary_before,
                         "probeCalls": len(probe3.calls),
                         "frameDataUpdateCount": w3.board.vector.frame_data_update_count},
           "secondDocument": {"geometryA": sec.binding_a()["geometry"],
                              "geometryB": sec.binding_b()["geometry"],
                              "probeCalls": len(probe_sec.calls),
                              "snapshotUnchanged": sec_after_ops == sec_snap_before},
           "snapshotReopen": {"equal": reopen_snap_eq,
                              "summaryEqual": reopen_summary == summary_before,
                              "layoutEqual": reopen_layout == layout_after_ops,
                              "svgShaEqual": reopen_svg.get("svgSha256") == old_svg_sha,
                              "svgShaInitial": svg_sha_initial,
                              "svgShaAfterLayout": old_svg_sha,
                              "svgShaAfterRefresh": reopen_svg2.get("svgSha256"),
                              "continuedOutputs": reopen_refresh.get("currentOutputIds"),
                              "continuedMean": reopen_summary2.get("descriptiveScore", {}).get("mean"),
                              "reopenProbeCalls": len(probe_reopen.calls),
                              "originalUnchanged": original_unchanged}})
    EXTRAS["s3"]["layout_isolation"] = {
        "layoutOps": {"paintOrderBefore": old_paint,
                      "paintOrderAfter": layout_after_ops.get("paintOrder"),
                      "probeCalls": len(probe3.calls),
                      "frameDataUpdateCount": w3.board.vector.frame_data_update_count,
                      "summaryUnchanged": summary_after_ops == summary_before,
                      "statsSnapshotUnchanged": True,
                      "eventsSnapshotUnchanged": True},
        "secondDocument": {"geometryA": sec.binding_a()["geometry"],
                           "geometryB": sec.binding_b()["geometry"],
                           "sourceIdA": sec.binding_a()["sourceId"],
                           "sourceIdB": sec.binding_b()["sourceId"],
                           "probeCalls": len(probe_sec.calls),
                           "snapshotUnchanged": sec_after_ops == sec_snap_before},
        "snapshotReopen": {"equal": reopen_snap_eq,
                           "summaryEqual": reopen_summary == summary_before,
                           "layoutEqual": reopen_layout == layout_after_ops,
                           "svgShaInitial": svg_sha_initial,
                           "svgShaAfterLayout": old_svg_sha,
                           "svgShaEqual": reopen_svg.get("svgSha256") == old_svg_sha,
                           "svgShaAfterRefresh": reopen_svg2.get("svgSha256"),
                           "continuedOutputs": reopen_refresh.get("currentOutputIds"),
                           "continuedMean": reopen_summary2.get("descriptiveScore", {}).get("mean"),
                           "reopenProbeCalls": len(probe_reopen.calls),
                           "originalUnchanged": original_unchanged},
    }

    # S3_04 error paths and stale guard
    root4 = WORKDIR / "s3-04"
    probe4 = RecalcProbe()
    w4 = S3Workflow(root4, recalc_port=probe4)
    snap0 = w4.to_snapshot()
    bad_bounds = w4.update_upstream_parent(10, 1, -10, 10)
    bad_oob = w4.update_upstream_parent(9, 10, -10, 10)
    bad_state_ok = (w4.to_snapshot() == snap0 and w4.stale is False
                    and probe4.calls == [])
    valid_upd = w4.update_upstream_parent(5, 10, -10, 10)
    stale_summary = w4.current_summary()
    stale_render = w4.render_layout()
    stale_sync = w4.sync_layout_from_statistics()
    stale_view = w4.stale_view()
    stale_probe_calls = list(probe4.calls)
    refresh = w4.refresh()
    snap_current = w4.to_snapshot()
    cur_summary = w4.current_summary()
    errors_after = [
        ("missing-var", w4.stats.run_descriptive("var-404"),
         "not_found", "variable_not_found"),
        ("bad-prop", w4.stats.update_variable("var-0003", {"name": "bad"}),
         "validation_failed", "invalid_variable_property"),
        ("unsupported-stats", StatisticsEngine().run({
            "contractVersion": "1.0.0", "method": "crosstab", "variableId": "var-0003"}),
         "unsupported_operation", "unsupported_method"),
        ("unsupported-render", render_svg(w4.board.vector.to_snapshot(), format="pdf"),
         "unsupported_capability", "unsupported_export_format"),
        ("missing-field", w4.locate_field("field-404"), "not_found", "field_not_found"),
        ("missing-source", w4.board.update_frame_a(3, None, source_id="s3-score-summary"),
         "not_found", "source_data_missing"),
        ("source-mismatch", w4.board.update_frame_a(
            3, {"kind": "bars", "categories": ["a"], "values": [1.0]},
            source_id="wrong-source"), "validation_failed", "source_id_mismatch"),
        ("unknown-frame", w4.board.vector.update_frame_data(
            "frame-404", 2, {"kind": "bars", "categories": ["a"], "values": [1.0]}),
         "not_found", "frame_not_found"),
    ]
    err_reasons = {n: (res.get("error", {}).get("code"),
                       res.get("error", {}).get("reason"))
                   for n, res, _c, _r in errors_after}
    err_schema = all(vdef(schema, "ErrorResponse", res) == []
                     for _n, res, _c, _r in errors_after)
    guard_schema = all(vdef(schema, "ErrorResponse", res) == []
                       for res in (bad_bounds, bad_oob, stale_summary,
                                   stale_render, stale_sync))
    after_errors_unchanged = (w4.to_snapshot() == snap_current
                              and w4.stale is False
                              and len(probe4.calls) == 2
                              and w4.current_summary() == cur_summary
                              and w4.layout_status()["frameBindings"]["A"]["sourceVersion"] == 2
                              and w4.layout_status()["frameBindings"]["B"]["sourceVersion"] == 2)
    check("S3_04_error_paths_stale_guards_unsupported_missing_preserve_state",
          vdef(schema, "ErrorResponse", bad_bounds) == []
          and bad_bounds.get("error", {}).get("code") == "validation_failed"
          and bad_bounds.get("error", {}).get("reason") == "invalid_gate_bounds"
          and vdef(schema, "ErrorResponse", bad_oob) == []
          and bad_oob.get("error", {}).get("code") == "validation_failed"
          and bad_oob.get("error", {}).get("reason") == "gate_out_of_bounds"
          and bad_state_ok and guard_schema
          and valid_upd.get("ok") and valid_upd.get("stale") is True
          and vdef(schema, "ErrorResponse", stale_summary) == []
          and stale_summary.get("error", {}).get("reason") == "statistics_stale"
          and stale_render.get("error", {}).get("reason") == "statistics_stale"
          and stale_sync.get("error", {}).get("reason") == "statistics_stale"
          and stale_view.get("current") is False and stale_view.get("stale") is True
          and stale_probe_calls == []
          and refresh.get("ok") and err_schema
          and all(err_reasons[n] == (c, r) for n, _res, c, r in errors_after)
          and after_errors_unchanged
          and len(probe4.calls) == 2,
          {"invalidGate": {"badBounds": bad_bounds.get("error", {}),
                           "outOfBounds": bad_oob.get("error", {}),
                           "stateUnchanged": bad_state_ok},
           "staleGuards": {"summary": stale_summary.get("error", {}).get("reason"),
                           "render": stale_render.get("error", {}).get("reason"),
                           "sync": stale_sync.get("error", {}).get("reason"),
                           "staleViewCurrent": stale_view.get("current"),
                           "probeCallsDuringStale": len(stale_probe_calls)},
           "errorReasons": err_reasons, "errorSchemaValid": err_schema,
           "afterErrorsUnchanged": after_errors_unchanged,
           "probeCalls": len(probe4.calls)})
    EXTRAS["s3"]["errors"] = {
        "invalidGate": {"badBounds": {"code": bad_bounds.get("error", {}).get("code"),
                                      "reason": bad_bounds.get("error", {}).get("reason")},
                        "outOfBounds": {"code": bad_oob.get("error", {}).get("code"),
                                        "reason": bad_oob.get("error", {}).get("reason")},
                        "stateUnchanged": bad_state_ok},
        "staleGuards": {"summary": stale_summary.get("error", {}).get("reason"),
                        "render": stale_render.get("error", {}).get("reason"),
                        "sync": stale_sync.get("error", {}).get("reason"),
                        "staleView": stale_view},
        "errorReasons": err_reasons,
        "errorSchemaValid": err_schema,
        "afterErrorsUnchanged": after_errors_unchanged,
        "probeCalls": len(probe4.calls),
    }


def render_before_sha(svg):
    return sha_bytes(svg.encode("utf-8"))


# =========================================================================
# S4 checks
# =========================================================================
def run_s4(schema):
    e = run_s4_citations("endnote", WORKDIR / "s4-endnote")
    z = run_s4_citations("zotero", WORKDIR / "s4-zotero")
    # common merge/citation assertions for endnote
    em = e["mergeUndoRedo"]
    es = e["styleSwitch"]
    er = e["snapshotReopen"]
    check("S4_01_endnote_citations_import_merge_undo_redo_style_trace_snapshot",
          e.get("ok") and e.get("profile") == "endnote"
          and e.get("defaultStyle") == "numeric"
          and e.get("otherStyle") == "author-year"
          and e["imports"]["ris"]["counts"] == {
              "records": 2, "imported": 2, "duplicates": 0, "invalid": 0}
          and e["imports"]["bibtex"]["counts"] == {
              "records": 2, "imported": 2, "duplicates": 1, "invalid": 0}
          and e["imports"]["findDuplicates"]["count"] == 1
          and e["imports"]["findDuplicates"]["groups"][0]["entryIds"]
          == ["ref-0001", "ref-0003"]
          and e["citationsBeforeMerge"]["order"] == [
              "cit-0001", "cit-0002", "cit-0003", "cit-0004"]
          and e["citationsBeforeMerge"]["displays"] == {
              "cit-0001": "[1, p. 20]", "cit-0002": "[2, pp. 10-12]",
              "cit-0003": "[3, p. 5]", "cit-0004": "[4, p. 3]"}
          and e["citationsBeforeMerge"]["locateC3"]["resolvedEntryId"] == "ref-0003"
          and e["citationsBeforeMerge"]["locateC3"]["redirected"] is False
          and em["mergeResult"]["primaryId"] == "ref-0001"
          and em["mergeResult"]["duplicateId"] == "ref-0003"
          and em["mergeResult"]["alias"] == "ref-0003"
          and em["mergeResult"]["filledFields"] == [
              "identifiers.ISBN", "identifiers.PMID"]
          and em["mergeResult"]["movedAttachmentIds"] == ["att-0002"]
          and sorted(em["merged"]["activeEntries"]) == [
              "ref-0001", "ref-0002", "ref-0004"]
          and em["merged"]["aliases"] == {"ref-0003": "ref-0001"}
          and em["merged"]["displays"] == {
              "cit-0001": "[1, p. 20]", "cit-0002": "[1, pp. 10-12]",
              "cit-0003": "[2, p. 5]", "cit-0004": "[3, p. 3]"}
          and em["merged"]["locateC3"]["redirected"] is True
          and em["merged"]["locateC3"]["resolvedEntryId"] == "ref-0001"
          and em["merged"]["locateC3"]["entryId"] == "ref-0003"
          and em["merged"]["locateC3"]["aliasChain"] == ["ref-0003"]
          and [(a["attachmentId"], a["entryId"], a["kind"],
                a["mergedFromEntryId"]) for a in em["merged"]["locateC3"]["attachments"]]
          == [("att-0001", "ref-0001", "metadata", None),
              ("att-0002", "ref-0001", "sandbox-ref", "ref-0003")]
          and sorted(em["undo"]["activeEntries"]) == [
              "ref-0001", "ref-0002", "ref-0003", "ref-0004"]
          and em["undo"]["aliases"] == {}
          and em["undo"]["displays"] == e["citationsBeforeMerge"]["displays"]
          and em["undo"]["locateC3"]["redirected"] is False
          and em["undo"]["locateC3"]["resolvedEntryId"] == "ref-0003"
          and sorted(em["redo"]["activeEntries"]) == [
              "ref-0001", "ref-0002", "ref-0004"]
          and em["redo"]["aliases"] == {"ref-0003": "ref-0001"}
          and em["redo"]["displays"] == em["merged"]["displays"]
          and em["redo"]["locateC3"]["redirected"] is True
          and em["redo"]["locateC3"]["resolvedEntryId"] == "ref-0001"
          and es["librarySnapshotEqualAfterSwitch"] is True
          and es["librarySnapshotEqualAfterSwitchBack"] is True
          and es["styleBefore"] == "numeric" and es["styleAfter"] == "author-year"
          and es["styleBack"] == "numeric"
          and es["displaysBefore"] == em["redo"]["displays"]
          and es["displaysAfter"] == {
              "cit-0001": "(Smith & 张三, 2020b, p. 20)",
              "cit-0002": "(Smith & 张三, 2020b, pp. 10-12)",
              "cit-0003": "(李娜 & 王小明, 2021, p. 5)",
              "cit-0004": "(Smith & Doe, 2020a, p. 3)"}
          and es["displaysAfterBack"] == es["displaysBefore"]
          and len(es["bibliographyBefore"]) == 3
          and len(es["bibliographyAfter"]) == 3
          and es["bibliographyAfterBack"] == es["bibliographyBefore"]
          and es["proseCommentsHeaderUnchanged"] is True
          and es["blockCountBefore"] == es["blockCountAfter"] == es["blockCountBack"] == 8
          and len(es["citationBlockIdsBefore"]) == 4
          and len(es["citationBlockIdsAfter"]) == 4
          and len(es["citationBlockIdsBack"]) == 4
          and er["libSnapshotEqual"] is True and er["docSnapshotEqual"] is True
          and er["docProseCommentsHeaderEqual"] is True
          and er["style"] == "numeric"
          and er["citations"] == ["cit-0001", "cit-0002", "cit-0003", "cit-0004"]
          and er["displays"] == es["displaysBefore"]
          and er["bibliography"] == es["bibliographyBefore"]
          and er["allCitationBlocksPresent"] is True
          and er["locateC3"]["redirected"] is True
          and er["locateC3"]["resolvedEntryId"] == "ref-0001"
          and er["locateC3"]["entryId"] == "ref-0003"
          and [(a["attachmentId"], a["entryId"], a["kind"])
               for a in er["locateC3"]["attachments"]]
          == [("att-0001", "ref-0001", "metadata"),
              ("att-0002", "ref-0001", "sandbox-ref")]
          and er["locateEntryRef3"]["redirected"] is True
          and er["locateEntryRef3"]["bibliographyItem"]["entryId"] == "ref-0001"
          and er["locateEntryRef1"]["bibliographyItem"]["entryId"] == "ref-0001"
          and er["locateEntryRef2"]["bibliographyItem"]["entryId"] == "ref-0002"
          and er["styleSwitchAfterReopenOk"] is True
          and er["librarySnapshotEqualAfterReopenSwitch"] is True
          and er["reopenStyleSwitchedBackOk"] is True
          and er["reopenDisplaysBack"] == er["displays"]
          and er["reopenBibliographyBack"] == er["bibliography"]
          and er["originalLibrarySnapshotUnchangedByReopenSwitch"] is True
          and er["originalDocumentSnapshotUnchangedByReopenSwitch"] is True
          and e["attachmentFileUnchanged"] is True
          and len(e["attachmentFileSha256"]) == 64,
          {"endnote": {"imports": {"ris": e["imports"]["ris"]["counts"],
                                   "bibtex": e["imports"]["bibtex"]["counts"],
                                   "duplicates": e["imports"]["findDuplicates"]},
                       "citationsBefore": e["citationsBeforeMerge"],
                       "mergeResult": em["mergeResult"],
                       "merged": {"activeEntries": em["merged"]["activeEntries"],
                                  "aliases": em["merged"]["aliases"],
                                  "displays": em["merged"]["displays"],
                                  "locateC3": em["merged"]["locateC3"]},
                       "undo": {"activeEntries": em["undo"]["activeEntries"],
                                "aliases": em["undo"]["aliases"],
                                "displays": em["undo"]["displays"],
                                "locateC3": em["undo"]["locateC3"]},
                       "redo": {"activeEntries": em["redo"]["activeEntries"],
                                "aliases": em["redo"]["aliases"],
                                "displays": em["redo"]["displays"],
                                "locateC3": em["redo"]["locateC3"]},
                       "styleSwitch": {"flags": {"librarySnapshotEqualAfterSwitch": es["librarySnapshotEqualAfterSwitch"],
                                                 "librarySnapshotEqualAfterSwitchBack": es["librarySnapshotEqualAfterSwitchBack"],
                                                 "proseCommentsHeaderUnchanged": es["proseCommentsHeaderUnchanged"],
                                                 "blockCounts": [es["blockCountBefore"], es["blockCountAfter"], es["blockCountBack"]]},
                                       "displaysBefore": es["displaysBefore"],
                                       "displaysAfter": es["displaysAfter"],
                                       "displaysAfterBack": es["displaysAfterBack"],
                                       "bibliographyAfter": es["bibliographyAfter"]},
                       "snapshotReopen": {k: er[k] for k in
                                          ("libSnapshotEqual", "docSnapshotEqual",
                                           "docProseCommentsHeaderEqual", "style",
                                           "citations", "displays", "bibliography",
                                           "allCitationBlocksPresent",
                                           "styleSwitchAfterReopenOk",
                                           "librarySnapshotEqualAfterReopenSwitch",
                                           "reopenStyleSwitchedBackOk",
                                           "originalLibrarySnapshotUnchangedByReopenSwitch",
                                           "originalDocumentSnapshotUnchangedByReopenSwitch")},
                       "snapshotReopenLocateC3": er["locateC3"],
                       "snapshotReopenEntryRefs": {
                           "ref3": er["locateEntryRef3"],
                           "ref1": er["locateEntryRef1"],
                           "ref2": er["locateEntryRef2"]},
                       "attachmentFileSha256": e["attachmentFileSha256"],
                       "attachmentFileUnchanged": e["attachmentFileUnchanged"]}})
    EXTRAS["s4"]["endnote"] = e

    zm = z["mergeUndoRedo"]
    zs = z["styleSwitch"]
    zr = z["snapshotReopen"]
    check("S4_02_zotero_citations_core_chain_profile_isolation_and_author_year_default",
          z.get("ok") and z.get("profile") == "zotero"
          and z.get("defaultStyle") == "author-year"
          and z.get("otherStyle") == "numeric"
          and z["imports"]["ris"]["counts"] == {
              "records": 2, "imported": 2, "duplicates": 0, "invalid": 0}
          and z["imports"]["bibtex"]["counts"] == {
              "records": 2, "imported": 2, "duplicates": 1, "invalid": 0}
          and z["imports"]["findDuplicates"]["count"] == 1
          and z["imports"]["findDuplicates"]["groups"][0]["entryIds"]
          == ["ref-0001", "ref-0003"]
          and z["citationsBeforeMerge"]["order"] == [
              "cit-0001", "cit-0002", "cit-0003", "cit-0004"]
          and z["citationsBeforeMerge"]["displays"]["cit-0001"]
          == "(Smith & 张三, 2020c, p. 20)"
          and z["citationsBeforeMerge"]["displays"]["cit-0002"]
          == "(Smith & 张三, 2020b, pp. 10-12)"
          and z["citationsBeforeMerge"]["locateC3"]["resolvedEntryId"] == "ref-0003"
          and z["citationsBeforeMerge"]["locateC3"]["redirected"] is False
          and zm["mergeResult"]["primaryId"] == "ref-0001"
          and zm["mergeResult"]["duplicateId"] == "ref-0003"
          and zm["mergeResult"]["movedAttachmentIds"] == ["att-0002"]
          and sorted(zm["merged"]["activeEntries"]) == [
              "ref-0001", "ref-0002", "ref-0004"]
          and zm["merged"]["aliases"] == {"ref-0003": "ref-0001"}
          and zm["merged"]["displays"]["cit-0001"]
          == "(Smith & 张三, 2020b, p. 20)"
          and zm["merged"]["displays"]["cit-0002"]
          == "(Smith & 张三, 2020b, pp. 10-12)"
          and zm["merged"]["displays"]["cit-0003"]
          == "(李娜 & 王小明, 2021, p. 5)"
          and zm["merged"]["displays"]["cit-0004"] == "(Smith & Doe, 2020a, p. 3)"
          and zm["merged"]["locateC3"]["redirected"] is True
          and zm["merged"]["locateC3"]["resolvedEntryId"] == "ref-0001"
          and [(a["attachmentId"], a["entryId"], a["mergedFromEntryId"])
               for a in zm["merged"]["locateC3"]["attachments"]]
          == [("att-0001", "ref-0001", None),
              ("att-0002", "ref-0001", "ref-0003")]
          and sorted(zm["undo"]["activeEntries"]) == [
              "ref-0001", "ref-0002", "ref-0003", "ref-0004"]
          and zm["undo"]["aliases"] == {}
          and zm["undo"]["displays"] == z["citationsBeforeMerge"]["displays"]
          and zm["undo"]["locateC3"]["redirected"] is False
          and zm["redo"]["aliases"] == {"ref-0003": "ref-0001"}
          and zm["redo"]["displays"] == zm["merged"]["displays"]
          and zs["librarySnapshotEqualAfterSwitch"] is True
          and zs["librarySnapshotEqualAfterSwitchBack"] is True
          and zs["styleBefore"] == "author-year" and zs["styleAfter"] == "numeric"
          and zs["styleBack"] == "author-year"
          and zs["displaysAfter"] == {
              "cit-0001": "[1, p. 20]", "cit-0002": "[1, pp. 10-12]",
              "cit-0003": "[2, p. 5]", "cit-0004": "[3, p. 3]"}
          and zs["displaysAfterBack"] == zs["displaysBefore"]
          and zs["proseCommentsHeaderUnchanged"] is True
          and zs["blockCountBefore"] == zs["blockCountAfter"] == zs["blockCountBack"] == 8
          and zr["libSnapshotEqual"] is True and zr["docSnapshotEqual"] is True
          and zr["style"] == "author-year"
          and zr["displays"] == zs["displaysBefore"]
          and zr["bibliography"] == zs["bibliographyBefore"]
          and zr["allCitationBlocksPresent"] is True
          and zr["locateC3"]["resolvedEntryId"] == "ref-0001"
          and zr["locateC3"]["redirected"] is True
          and zr["styleSwitchAfterReopenOk"] is True
          and zr["librarySnapshotEqualAfterReopenSwitch"] is True
          and zr["reopenStyleSwitchedBackOk"] is True
          and zr["originalLibrarySnapshotUnchangedByReopenSwitch"] is True
          and zr["originalDocumentSnapshotUnchangedByReopenSwitch"] is True
          and z["attachmentFileUnchanged"] is True
          and z["attachmentFileSha256"] != e["attachmentFileSha256"]
          and z["attachmentFileSha256"] == z["snapshotReopen"]["locateC3"]["attachments"][1]["sha256"],
          {"zotero": {"defaultStyle": z["defaultStyle"],
                      "otherStyle": z["otherStyle"],
                      "citationsBefore": z["citationsBeforeMerge"],
                      "mergeResult": zm["mergeResult"],
                      "merged": {"activeEntries": zm["merged"]["activeEntries"],
                                 "aliases": zm["merged"]["aliases"],
                                 "displays": zm["merged"]["displays"],
                                 "locateC3": zm["merged"]["locateC3"]},
                      "undo": {"activeEntries": zm["undo"]["activeEntries"],
                               "aliases": zm["undo"]["aliases"],
                               "displays": zm["undo"]["displays"],
                               "locateC3": zm["undo"]["locateC3"]},
                      "redo": {"aliases": zm["redo"]["aliases"],
                               "displays": zm["redo"]["displays"],
                               "locateC3": zm["redo"]["locateC3"]},
                      "styleSwitch": {"flags": {"librarySnapshotEqualAfterSwitch": zs["librarySnapshotEqualAfterSwitch"],
                                                "librarySnapshotEqualAfterSwitchBack": zs["librarySnapshotEqualAfterSwitchBack"],
                                                "proseCommentsHeaderUnchanged": zs["proseCommentsHeaderUnchanged"],
                                                "blockCounts": [zs["blockCountBefore"], zs["blockCountAfter"], zs["blockCountBack"]]},
                                      "displaysBefore": zs["displaysBefore"],
                                      "displaysAfter": zs["displaysAfter"],
                                      "displaysAfterBack": zs["displaysAfterBack"],
                                      "bibliographyAfter": zs["bibliographyAfter"]},
                      "snapshotReopen": {k: zr[k] for k in
                                         ("libSnapshotEqual", "docSnapshotEqual",
                                          "docProseCommentsHeaderEqual", "style",
                                          "citations", "displays", "bibliography",
                                          "allCitationBlocksPresent",
                                          "styleSwitchAfterReopenOk",
                                          "librarySnapshotEqualAfterReopenSwitch",
                                          "reopenStyleSwitchedBackOk",
                                          "originalLibrarySnapshotUnchangedByReopenSwitch",
                                          "originalDocumentSnapshotUnchangedByReopenSwitch")},
                      "snapshotReopenLocateC3": zr["locateC3"],
                      "attachmentFileSha256": z["attachmentFileSha256"],
                      "attachmentFileUnchanged": z["attachmentFileUnchanged"],
                      "attachmentHashDistinctFromEndnote": z["attachmentFileSha256"] != e["attachmentFileSha256"]}})
    EXTRAS["s4"]["zotero"] = z

    # S4_03 same-figure layout update
    probe = RecalcProbe()
    board = LinkedLayoutBoard(session_id="s4-layout", recalc_port=probe)
    snap_before = board.snapshot()
    info_before = board.layout_info()
    bind_a0 = copy.deepcopy(board.binding_a())
    bind_b0 = copy.deepcopy(board.binding_b())
    render0 = board.render_artboard()
    svg0 = render0["svg"]
    group_a0 = extract_group(svg0, "frame-0001")
    group_b0 = extract_group(svg0, "frame-0002")
    outer_a0 = outer_lines(group_a0)
    outer_b0 = outer_lines(group_b0)
    doc0 = board.render_document()
    probe_sec = RecalcProbe()
    secondary = board.make_second_document(offset_y=300, session_id="s4-secondary",
                                           recalc_port=probe_sec)
    sec_snap = copy.deepcopy(secondary.snapshot())
    sec_pos_a = copy.deepcopy(secondary.binding_a()["geometry"])
    sec_pos_b = copy.deepcopy(secondary.binding_b()["geometry"])
    new_data_a = {"kind": "bars", "categories": ["validN", "missingN", "mean"],
                  "values": [2.0, 1.0, 6.5]}
    upd_a = board.update_frame_a(2, new_data_a, source_id="figure-A")
    bind_a1 = copy.deepcopy(board.binding_a())
    bind_b1 = copy.deepcopy(board.binding_b())
    obj_a1 = copy.deepcopy(board.vector.get_object("frame-0001")["object"])
    obj_b1 = copy.deepcopy(board.vector.get_object("frame-0002")["object"])
    info_after = board.layout_info()
    render1 = board.render_artboard()
    render1b = board.render_artboard()
    svg1 = render1["svg"]
    group_a1 = extract_group(svg1, "frame-0001")
    group_b1 = extract_group(svg1, "frame-0002")
    outer_a1 = outer_lines(group_a1)
    outer_b1 = outer_lines(group_b1)
    doc1 = board.render_document()
    probe_after_update = copy.deepcopy(probe.calls)
    # layout ops on primary only
    move_board = board.vector.move_artboard("artboard-0002", dx=50, dy=10)
    reorder_layer = board.vector.reorder_layer("artboard-0001", "layer-0002", 0)
    probe_after_layout = copy.deepcopy(probe.calls)
    info_layout = board.layout_info()
    sec_after_layout = secondary.snapshot()
    render_after_layout = board.render_artboard()
    # frozen/locked/mismatch/missing errors
    freeze_b = board.vector.set_frame_frozen("frame-0002", True)
    snap_frozen = board.snapshot()
    frozen_upd = board.update_frame_b(2, {"kind": "points", "points": [[0, 0], [1, 1]]},
                                      source_id="figure-B")
    snap_after_frozen = board.snapshot()
    unfreeze_b = board.vector.set_frame_frozen("frame-0002", False)
    snap_before_errors = board.snapshot()
    error_cases = [
        ("source-mismatch", board.update_frame_a(
            3, {"kind": "bars", "categories": ["a"], "values": [1.0]},
            source_id="wrong-source"), "validation_failed", "source_id_mismatch"),
        ("missing-source", board.update_frame_a(3, None, source_id="figure-A"),
         "not_found", "source_data_missing"),
        ("unknown-frame", board.vector.update_frame_data(
            "frame-404", 2, {"kind": "bars", "categories": ["a"], "values": [1.0]}),
         "not_found", "frame_not_found"),
    ]
    snap_after_cases = board.snapshot()
    lock_a = board.vector.set_object_locked("frame-0001", True)
    snap_locked = board.snapshot()
    locked_upd = board.update_frame_a(3, {"kind": "bars", "categories": ["a"],
                                           "values": [1.0]}, source_id="figure-A")
    snap_after_locked = board.snapshot()
    unlock_a = board.vector.set_object_locked("frame-0001", False)
    error_reasons = {n: (res.get("error", {}).get("code"),
                         res.get("error", {}).get("reason"))
                     for n, res, _c, _r in error_cases}
    error_reasons["frozen"] = (frozen_upd.get("error", {}).get("code"),
                               frozen_upd.get("error", {}).get("reason"))
    error_reasons["locked"] = (locked_upd.get("error", {}).get("code"),
                               locked_upd.get("error", {}).get("reason"))
    error_envs = [res for _n, res, _c, _r in error_cases] + [frozen_upd, locked_upd]
    error_schema = all(vdef(schema, "ErrorResponse", res) == [] for res in error_envs)
    # reopen and continue
    snap_final = board.snapshot()
    probe3 = RecalcProbe()
    reopened = LinkedLayoutBoard.from_snapshot(copy.deepcopy(snap_final),
                                               session_id="s4-layout",
                                               recalc_port=probe3)
    reopen_eq = reopened.snapshot() == snap_final
    reopen_render = reopened.render_artboard()
    reopen_upd = reopened.update_frame_a(
        3, {"kind": "bars", "categories": ["validN", "missingN", "mean"],
            "values": [3.0, 1.0, 6.5]}, source_id="figure-A")
    reopen_bind_a = reopened.binding_a()
    reopen_obj_a = reopened.vector.get_object("frame-0001")["object"]
    check("S4_03_same_figure_update_preserves_layout_panel_other_frame_and_isolated_document",
          render0.get("ok") and bind_a0.get("sourceId") == "figure-A"
          and bind_b0.get("sourceId") == "figure-B"
          and bind_a0.get("panelLabel") == "A" and bind_b0.get("panelLabel") == "B"
          and bind_a0.get("geometry") == {"x": 40.0, "y": 70.0,
                                          "width": 320.0, "height": 240.0}
          and bind_b0.get("geometry") == {"x": 420.0, "y": 70.0,
                                          "width": 320.0, "height": 240.0}
          and info_before["paintOrder"] == ["shape-0001", "frame-0001", "frame-0002", "shape-0002"]
          and render0.get("exportedObjectIds") == ["shape-0001", "frame-0001", "frame-0002"]
          and [a["artboardId"] for a in doc0.get("artboards", [])]
          == ["artboard-0001", "artboard-0002"]
          and upd_a.get("ok") and upd_a.get("onlyFrameContentChanged") is True
          and bind_a1["sourceId"] == "figure-A"
          and bind_a1["sourceVersion"] == 2 and bind_a1["bindingVersion"] == 2
          and bind_a1["contentDigest"] != bind_a0["contentDigest"]
          and bind_a1["contentDigest"].startswith("sha256:")
          and obj_a1["content"] == new_data_a
          and all(obj_a1[k] == info_before["frameA"][k]
                  for k in ("x", "y", "width", "height", "style", "panelLabel",
                            "layerId", "artboardId", "linkId", "name"))
          and obj_b1 == info_before["frameB"]
          and bind_b1["sourceVersion"] == 1 and bind_b1["bindingVersion"] == 1
          and info_after["paintOrder"] == info_before["paintOrder"]
          and info_after["artboardOrder"] == info_before["artboardOrder"]
          and info_after["artboard1"] == info_before["artboard1"]
          and info_after["frameDataUpdateCount"] == 1
          and render1.get("ok") and render1b.get("ok")
          and render1.get("svg") == render1b.get("svg")
          and render1.get("svgSha256") == render1b.get("svgSha256")
          and render1.get("svgSha256") != render0.get("svgSha256")
          and render1.get("exportedObjectIds") == render0.get("exportedObjectIds")
          and render1.get("panelLabels") == render0.get("panelLabels")
          == [{"objectId": "frame-0001", "panelLabel": "A"},
              {"objectId": "frame-0002", "panelLabel": "B"}]
          and group_a0 != group_a1 and group_b0 == group_b1
          and outer_a0 == outer_a1 and outer_b0 == outer_b1
          and len(outer_a1) == 2 and len(outer_b1) == 2
          and 'data-source-version="2"' in group_a1
          and 'data-binding-version="2"' in group_a1
          and 'data-source-version="1"' in group_b1
          and 'data-binding-version="1"' in group_b1
          and len(doc1.get("artboards", [])) == 2
          and probe_after_update == [{
              "kind": "frame_data_updated", "frameId": "frame-0001",
              "linkId": "link-0001", "sourceId": "figure-A", "sourceVersion": 2}]
          and secondary.snapshot() == sec_snap
          and sec_pos_a == {"x": 40.0, "y": 370.0, "width": 320.0, "height": 240.0}
          and sec_pos_b == {"x": 420.0, "y": 370.0, "width": 320.0, "height": 240.0}
          and secondary.binding_a()["sourceId"] == "figure-A"
          and secondary.binding_b()["sourceId"] == "figure-B"
          and probe_sec.calls == []
          and move_board.get("ok") and reorder_layer.get("ok")
          and probe_after_layout == probe_after_update
          and info_layout["paintOrder"][0] == "frame-0002"
          and info_layout["frameA"]["x"] == 40.0 and info_layout["frameA"]["y"] == 70.0
          and info_layout["frameB"]["x"] == 420.0 and info_layout["frameB"]["y"] == 70.0
          and info_layout["artboard1"]["layerOrder"] == ["layer-0002", "layer-0001"]
          and info_layout["frameDataUpdateCount"] == 1
          and sec_after_layout == sec_snap
          and freeze_b.get("ok") and freeze_b.get("frozen") is True
          and vdef(schema, "ErrorResponse", frozen_upd) == []
          and frozen_upd["error"]["code"] == "invalid_command"
          and frozen_upd["error"]["reason"] == "frame_frozen"
          and snap_after_frozen == snap_frozen
          and unfreeze_b.get("ok") and unfreeze_b.get("frozen") is False
          and board.binding_b()["frozen"] is False
          and error_schema
          and all(error_reasons[n] == (c, r) for n, _res, c, r in error_cases)
          and error_reasons["frozen"] == ("invalid_command", "frame_frozen")
          and error_reasons["locked"] == ("invalid_command", "object_locked")
          and snap_after_cases == snap_before_errors
          and snap_after_locked == snap_locked
          and lock_a.get("ok") and unlock_a.get("ok")
          and board.vector.get_object("frame-0001")["object"]["locked"] is False
          and board.binding_a() == bind_a1 and board.binding_b() == bind_b1
          and secondary.snapshot() == sec_snap
          and len(probe.calls) == 1
          and reopen_eq and reopen_render.get("ok")
          and render_after_layout.get("ok")
          and reopen_render.get("svgSha256") == render_after_layout.get("svgSha256")
          and reopen_upd.get("ok") and reopen_bind_a["sourceVersion"] == 3
          and reopen_bind_a["bindingVersion"] == 3
          and reopen_obj_a["content"]["values"] == [3.0, 1.0, 6.5]
          and reopen_bind_a["geometry"] == bind_a1["geometry"]
          and reopen_bind_a["panelLabel"] == "A"
          and len(probe3.calls) == 1,
          {"updateFrameA": {"before": bind_a0, "after": bind_a1,
                            "content": obj_a1["content"]},
           "frameB": {"bindingBefore": bind_b0, "bindingAfter": bind_b1,
                      "unchanged": obj_b1 == info_before["frameB"]},
           "layout": {"paintOrderBefore": info_before["paintOrder"],
                      "paintOrderAfterUpdate": info_after["paintOrder"],
                      "paintOrderAfterLayerReorder": info_layout["paintOrder"],
                      "artboard1": info_layout["artboard1"],
                      "frameA": {k: info_layout["frameA"][k] for k in
                                 ("x", "y", "width", "height", "style", "panelLabel")},
                      "frameB": {k: info_layout["frameB"][k] for k in
                                 ("x", "y", "width", "height", "style", "panelLabel")},
                      "frameDataUpdateCount": info_layout["frameDataUpdateCount"]},
           "render": {"svgShaBefore": render0.get("svgSha256"),
                      "svgShaAfter": render1.get("svgSha256"),
                      "svgShaAfterLayoutReorder": render_after_layout.get("svgSha256"),
                      "svgBytes": render1.get("svgBytes"),
                      "frameBGroupUnchanged": group_b0 == group_b1,
                      "frameAGroupChanged": group_a0 != group_a1,
                      "outerA": outer_a1, "outerB": outer_b1,
                      "exportedObjectIds": render1.get("exportedObjectIds"),
                      "panelLabels": render1.get("panelLabels"),
                      "documentArtboards": [a["artboardId"] for a in doc1.get("artboards", [])]},
           "secondDocument": {"geometryA": sec_pos_a, "geometryB": sec_pos_b,
                              "snapshotUnchanged": sec_after_layout == sec_snap,
                              "probeCalls": len(probe_sec.calls)},
           "probeCalls": probe.calls,
           "errorReasons": error_reasons, "errorSchemaValid": error_schema,
           "errorsStateUnchanged": True,
           "reopen": {"snapshotEqual": reopen_eq,
                      "renderShaEqual": reopen_render.get("svgSha256") == render_after_layout.get("svgSha256"),
                      "continuedBinding": reopen_bind_a,
                      "continuedContent": reopen_obj_a["content"],
                      "probeCalls": len(probe3.calls)}})
    EXTRAS["s4_layout"] = {
        "initial": {"frameA": bind_a0, "frameB": bind_b0,
                    "paintOrder": info_before["paintOrder"],
                    "svgSha": render0.get("svgSha256"),
                    "svgBytes": render0.get("svgBytes"),
                    "exportedObjectIds": render0.get("exportedObjectIds")},
        "updateFrameA": {"before": bind_a0, "after": bind_a1,
                         "content": obj_a1["content"],
                         "outerBefore": outer_a0, "outerAfter": outer_a1},
        "frameB": {"binding": bind_b1, "outer": outer_b1,
                   "objectUnchanged": obj_b1 == info_before["frameB"],
                   "svgGroupUnchanged": group_b0 == group_b1},
        "layout": {"artboardOrder": info_layout["artboardOrder"],
                   "artboard1": info_layout["artboard1"],
                   "paintOrderBefore": info_before["paintOrder"],
                   "paintOrderAfterLayerReorder": info_layout["paintOrder"],
                   "frameA": {k: info_layout["frameA"][k] for k in
                              ("x", "y", "width", "height", "style", "panelLabel")},
                   "frameB": {k: info_layout["frameB"][k] for k in
                              ("x", "y", "width", "height", "style", "panelLabel")},
                   "frameDataUpdateCount": info_layout["frameDataUpdateCount"]},
        "render": {"svgShaBefore": render0.get("svgSha256"),
                   "svgShaAfter": render1.get("svgSha256"),
                   "svgShaAfterLayoutReorder": render_after_layout.get("svgSha256"),
                   "svgBytes": render1.get("svgBytes"),
                   "frameAGroupChanged": group_a0 != group_a1,
                   "frameBGroupUnchanged": group_b0 == group_b1,
                   "outerA": outer_a1, "outerB": outer_b1,
                   "exportedObjectIds": render1.get("exportedObjectIds"),
                   "panelLabels": render1.get("panelLabels"),
                   "documentArtboards": [a["artboardId"] for a in doc1.get("artboards", [])]},
        "errors": {"reasons": error_reasons, "schemaValid": error_schema,
                   "frozenSnapshotUnchanged": snap_after_frozen == snap_frozen,
                   "lockedSnapshotUnchanged": snap_after_locked == snap_locked},
        "probeCalls": probe.calls,
        "secondDocument": {"geometryA": sec_pos_a, "geometryB": sec_pos_b,
                           "snapshotUnchanged": sec_after_layout == sec_snap,
                           "probeCalls": len(probe_sec.calls)},
        "reopen": {"snapshotEqual": reopen_eq,
                   "renderShaEqual": reopen_render.get("svgSha256") == render_after_layout.get("svgSha256"),
                   "continuedBinding": reopen_bind_a,
                   "continuedContent": reopen_obj_a["content"],
                   "probeCalls": len(probe3.calls)},
    }


# =========================================================================
# C: capabilities / external unverified
# =========================================================================
def run_capabilities(schema):
    diff = capability_diff()
    probe = copy.deepcopy(diff)
    probe["capabilities"][0]["status"] = "MUTATED"
    probe["summary"]["supported"] = 99
    got = capability_diff()
    supported = [c["id"] for c in diff["capabilities"] if c["status"] == "supported"]
    limited = [c["id"] for c in diff["capabilities"]
               if c["status"] == "limited_degradation"]
    unsupported = [c["id"] for c in diff["capabilities"] if c["status"] == "unsupported"]
    external = [c["id"] for c in diff["capabilities"]
                if c["status"] == "unverified_external"]
    mods = module_capability_summaries()
    check("C01_integration_capability_matrix_counts_deep_copy_and_module_summaries",
          diff["profile"]["profileId"] == PROFILE_ID
          and diff["profile"]["referenceKind"] == "internal-integration-profile"
          and "not installed/downloaded/launched" in diff["profile"]["desktopSoftware"]
          and diff["summary"] == {"supported": 5, "limited_degradation": 1,
                                  "unsupported": 1, "unverified_external": 1}
          and diff["total"] == 8 == len(CAPABILITIES)
          and supported == [
              "S3_events_subset_to_statistics_pipeline",
              "S3_stale_upstream_change_and_explicit_refresh",
              "S3_layout_isolation_and_snapshot",
              "S4_citation_chain_both_profiles",
              "S4_same_figure_layout_update"]
          and limited == ["limited_synthetic_formats_and_basic_stats"]
          and unsupported == ["unsupported_advanced_modules_and_native_exchange"]
          and external == ["external_desktop_apps_unverified"]
          and all(item.get("note") and "publicApi" in item for item in diff["capabilities"])
          and diff["unsupportedCodes"] == {
              "unsupported_advanced_modules_and_native_exchange": "unsupported_capability",
              "external_desktop_apps_unverified": "unverified_external"}
          and got["summary"] == diff["summary"]
          and got["capabilities"][0]["status"] == "supported"
          and set(mods) == {"events", "statistics", "vector"}
          and all(mods[k]["summary"] == {
              "supported": 3, "limited_degradation": 1, "unsupported": 5,
              "unverified_external": 1} for k in mods),
          {"profile": diff["profile"], "summary": diff["summary"],
           "supported": supported, "limited": limited,
           "unsupported": unsupported, "external": external,
           "moduleSummaries": {k: mods[k]["summary"] for k in mods},
           "deepCopyIsolated": got["summary"] == diff["summary"]})

    reports = unverified_external_reports()
    integ = reports.get("demo03_integration", {})
    check("C02_external_unverified_reports_no_launch_and_native_formats_not_verified",
          set(reports) == {"demo03_integration", "events", "statistics", "vector"}
          and all(r.get("verified") is False for r in reports.values())
          and integ.get("verified") is False
          and "no FlowJo/SPSS/Illustrator/EndNote/Zotero/Office/ImageJ/SPSS/Origin or GUI launch"
          in integ.get("policy", "")
          and "no download/install" in integ.get("policy", "")
          and "no user data/library/project/font/config read or write"
          in integ.get("policy", "")
          and "not installed/downloaded/launched" in integ.get("softwareStatement", "")
          and all(fmt in integ.get("nativeFormats", [])
                  for fmt in (".wsp", ".sav", ".zsav", ".spv", ".ai", ".ait",
                              ".pdf", ".docx", ".pptx", ".xlsx"))
          and all(v is False for v in integ.get("features", {}).values())
          and "did not launch" in integ.get("noLaunchStatement", "")
          and all("not installed/downloaded/launched" in reports[k].get("softwareStatement", "")
                  for k in ("events", "statistics", "vector"))
          and integ.get("requiredForVerification", "").find("Owner-approved") >= 0,
          {"reports": copy.deepcopy(reports)})
    EXTRAS["capabilities"] = {
        "integrationCapabilityDiff": diff,
        "moduleCapabilitySummaries": {
            k: {"profile": mods[k]["profile"], "summary": mods[k]["summary"],
                "capabilities": mods[k]["capabilities"]}
            for k in mods},
        "externalReports": reports,
    }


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
    run_s3(schema)
    run_s4(schema)
    run_capabilities(schema)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "DEMO-03", "contractVersion": "1.0.0",
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "M4 professional analysis+layout integration: S3 synthetic events->gates->statistics->stale/refresh->linked layout, S4 citations (endnote/zotero) + same-figure layout update preserving layout; stdlib only, no GUI/Office/external desktop app launch",
        "results": RESULTS,
    }
    (out_dir / "02-demo03-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scenario_map = {
        "03-s3-events-statistics.json": {
            "task": "DEMO-03",
            "scenario": "S3 synthetic event table, parent/child gates, variable dictionary with value labels/user missing/units, frequency/descriptive outputs and linked layout frames",
            "result": EXTRAS.get("s3", {}).get("initial", {}),
        },
        "04-s3-stale-refresh-isolation.json": {
            "task": "DEMO-03",
            "scenario": "S3 upstream parent gate change -> stale/current=false guards -> explicit refresh outputs/layout; layout ops zero recalc/second doc/snapshot reopen; error paths",
            "result": {"staleRefresh": EXTRAS.get("s3", {}).get("stale_refresh", {}),
                       "layoutIsolation": EXTRAS.get("s3", {}).get("layout_isolation", {}),
                       "errors": EXTRAS.get("s3", {}).get("errors", {})},
        },
        "05-s4-citations.json": {
            "task": "DEMO-03",
            "scenario": "S4 citation chain for endnote and zotero: import/duplicates/merge undo redo/locator/style switch/trace/reopen",
            "result": EXTRAS.get("s4", {}),
        },
        "06-s4-layout-same-figure.json": {
            "task": "DEMO-03",
            "scenario": "S4 same-figure layout update: only target frame content/binding changes; panel/outer geometry/other frame/layout/second doc unchanged; frozen/locked/errors; render/reopen",
            "result": EXTRAS.get("s4_layout", {}),
        },
        "07-capabilities-external.json": {
            "task": "DEMO-03",
            "scenario": "integration capability matrix, module capability summaries and external-unverified reports (no external desktop launch)",
            "result": EXTRAS.get("capabilities", {}),
        },
    }
    for name, obj in scenario_map.items():
        (out_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print("SUMMARY DEMO-03 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
