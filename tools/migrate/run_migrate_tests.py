#!/usr/bin/env python3
"""MIG-01 test suite (legacy library read-only inventory, five-step migration,
same-name/offline/repeat/failure retry, export/restore and rollback drill).

Pure Python 3.9 standard library + synthetic fixtures written only inside the
fresh --workdir.  No legacy/desktop/GUI application launch, no real user
library access, no network, no downloads or third-party dependencies.
Run from repository root:
  python3 tests/migrate/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import platform
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from core.project import ProjectStore  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402
from tools.migrate import (CAPABILITIES, CONTRACT_VERSION, LEGACY_SCHEMA,  # noqa: E402
                           MIGRATION_PROFILE, MigrationEngine, PROFILE_ID,
                           SOURCE_VERSION, capability_diff, export_snapshot,
                           inspect_source, package_copy, preview_digest,
                           preview_migration, restore_from_export,
                           rollback_drill, unverified_external_report,
                           verify_target, write_legacy_fixture)

RESULTS = []
EXTRAS = {
    "preview": {},
    "migration": {},
    "same_name_offline": {},
    "repeat_retry": {},
    "capabilities": {},
}
WORKDIR = None
TOL_A = 1e-9
TOL_R = 1e-8


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if WORKDIR:
        text = text.replace(str(WORKDIR), "<WORKDIR>")
    if len(text) > 2000:
        text = text[:2000] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:360]) if detail else ""))
    return bool(ok)


def sha_bytes(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json")
                      .read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def prestate():
    return json.loads((ROOT / "docs/workstation/evidence/MIG-01/MIG-01-build-01/00-pre-state.json")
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


def tree_snapshot(root):
    root = Path(root)
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            raw = p.read_bytes()
            out[p.relative_to(root).as_posix()] = {
                "size": len(raw), "sha256": sha_bytes(raw)}
    return out


def norm_preview(preview):
    return copy.deepcopy(preview)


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
        "tools/demo03/run_demo03_tests.py",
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

    stdlib = {"__future__", "copy", "hashlib", "json", "os", "shutil",
              "tempfile", "pathlib"}
    allowed_first = ("core.", "hosts.", "contracts.")
    forbidden = ["numpy", "pandas", "scipy", "matplotlib", "PIL", "cairo",
                 "tkinter", "PyQt", "PySide", "subprocess", "socket", "urllib",
                 "sqlite3", "selenium", "playwright", "os.system",
                 "Popen", "/" + "Users/"]
    files = sorted(p for p in (ROOT / "tools/migrate").glob("*.py")
                   if p.name != "run_migrate_tests.py")
    bad_imports = []
    bad_tokens = []
    for fp in files:
        for mod in ast_imports(fp):
            if mod.startswith(".") or mod in stdlib or mod.startswith(allowed_first):
                continue
            bad_imports.append((fp.name, mod))
        text = fp.read_text(encoding="utf-8")
        for tok in forbidden:
            if tok in text:
                bad_tokens.append((fp.name, tok))
        if re.search(r"(?<![\w.])open\s*\(", text):
            bad_tokens.append((fp.name, "open("))
    check("B04_migrate_tool_imports_stdlib_and_existing_layers_no_gui_network_or_user_paths",
          len(files) >= 5 and not bad_imports and not bad_tokens
          and (ROOT / "tools/migrate/README.md").is_file(),
          {"files": [f.name for f in files], "badImports": bad_imports,
           "badTokens": bad_tokens})

    wrapper = ROOT / "tests/migrate/run_tests.py"
    wrapper_imports = ast_imports(wrapper)
    wrapper_bad = [m for m in wrapper_imports
                   if m not in ("__future__", "os", "subprocess", "sys", "pathlib")]
    check("B05_thin_wrapper_stdlib_only_and_readmes_exist",
          not wrapper_bad and (ROOT / "tests/migrate/README.md").is_file()
          and (ROOT / "tools/migrate/README.md").is_file(),
          {"wrapperImports": wrapper_imports, "wrapperBad": wrapper_bad})

    # representative PACT ErrorResponse envelopes
    src = WORKDIR / "b06-src"
    info = write_legacy_fixture(src)
    bad_missing = inspect_source(WORKDIR / "no-such-source-dir")
    arbitrary = WORKDIR / "b06-arbitrary"
    arbitrary.mkdir(parents=True, exist_ok=True)
    (arbitrary / "random.txt").write_text("not a legacy library\n", encoding="utf-8")
    bad_arbitrary = inspect_source(arbitrary)
    nonempty = WORKDIR / "b06-nonempty"
    nonempty.mkdir(parents=True, exist_ok=True)
    (nonempty / "keep.txt").write_text("keep\n", encoding="utf-8")
    bad_nonempty = MigrationEngine(src, nonempty).execute()
    bad_overlap = MigrationEngine(src, src).execute()
    bad_pkg = package_copy(src, WORKDIR / "b06-no-target",
                           ["roots/micro/组织全景.png"])
    envs = [bad_missing, bad_arbitrary, bad_nonempty, bad_overlap, bad_pkg]
    got = [(res.get("error", {}).get("code"),
            res.get("error", {}).get("reason")) for res in envs]
    valid = [vdef(schema, "ErrorResponse", res) == [] for res in envs]
    check("B06_representative_error_envelopes_pact_schema_valid",
          all(res.get("ok") is False for res in envs) and all(valid)
          and got[0] == ("invalid_request", "invalid_source_root")
          and got[1] == ("unsupported_format", "unsupported_legacy_schema")
          and got[2] == ("version_conflict", "target_not_empty")
          and got[3] == ("invalid_request", "overlapping_roots")
          and got[4] == ("not_found", "migration_report_missing")
          and (nonempty / "keep.txt").read_text(encoding="utf-8") == "keep\n"
          and tree_snapshot(src) == {
              p.relative_to(src).as_posix(): {"size": len(p.read_bytes()),
                                              "sha256": sha_bytes(p.read_bytes())}
              for p in sorted(src.rglob("*")) if p.is_file()},
          {"results": got, "schemaValid": valid})

    fixture = WORKDIR / "fixture-check"
    info = write_legacy_fixture(fixture)
    actual = tree_snapshot(fixture)
    third = [m for m in ("numpy", "pandas", "scipy", "PIL", "cairo", "tkinter",
                         "PyQt5", "PySide6") if m in sys.modules]
    marker = json.loads((fixture / "legacy-version.json").read_text(encoding="utf-8"))
    insp = inspect_source(fixture)
    after = tree_snapshot(fixture)
    check("B07_synthetic_fixture_in_workdir_hashes_and_no_third_party_modules",
          sorted(actual) == sorted(info["relativePaths"]) and len(actual) == 12
          and marker.get("schema") == LEGACY_SCHEMA
          and marker.get("sourceVersion") == SOURCE_VERSION
          and insp.get("ok") and insp.get("sourceFileCount") == 12
          and insp.get("payloadFileCount") == 9
          and after == actual and not third,
          {"fixtureFiles": len(actual), "payloadFiles": 9,
           "sourceVersion": SOURCE_VERSION, "sourceDigest": insp.get("sourceDigest"),
           "sameAfterInspect": after == actual, "thirdParty": third})


# =========================================================================
# I01: read-only inventory + preview categories
# =========================================================================
def run_inspection(schema):
    src = WORKDIR / "legacy-src"
    write_legacy_fixture(src)
    before = tree_snapshot(src)
    inspect = inspect_source(src)
    preview = preview_migration(src)
    after = tree_snapshot(src)
    total_bytes = sum(x["size"] for x in before.values())
    expected_digest = "sha256:" + sha_bytes(json.dumps(
        [{"relativePath": k, "size": before[k]["size"], "sha256": before[k]["sha256"]}
         for k in sorted(before)], ensure_ascii=False, sort_keys=True,
        separators=(",", ":")).encode("utf-8"))
    check("I01_01_inventory_readonly_counts_hashes_source_unchanged",
          inspect.get("ok") and preview.get("ok")
          and inspect.get("readOnly") is True
          and inspect.get("legacySchema") == LEGACY_SCHEMA
          and inspect.get("sourceVersion") == SOURCE_VERSION
          and inspect.get("sourceDigest") == expected_digest
          and inspect.get("sourceFileCount") == 12
          and inspect.get("payloadFileCount") == 9
          and inspect.get("itemCount") == 11
          and inspect.get("classification") == {
              "migratable": 7, "needs_confirmation": 1, "offline": 2,
              "unsupported": 1}
          and inspect.get("payloadFileCategoryCounts") == {
              "migratable": 7, "needs_confirmation": 1, "unsupported": 1,
              "offline": 0}
          and len(inspect.get("sourceFiles", [])) == 12
          and sum(x["size"] for x in inspect["sourceFiles"]) == total_bytes
          and after == before
          and not (WORKDIR / "legacy-src-target").exists()
          and preview.get("sourceDigest") == inspect.get("sourceDigest")
          and preview.get("sourceFiles") == inspect.get("sourceFiles")
          and preview.get("diff") == inspect.get("diff"),
          {"sourceVersion": inspect.get("sourceVersion"),
           "sourceDigest": inspect.get("sourceDigest"),
           "sourceFiles": inspect.get("sourceFileCount"),
           "payloadFiles": inspect.get("payloadFileCount"),
           "itemCount": inspect.get("itemCount"),
           "classification": inspect.get("classification"),
           "payloadFileCategoryCounts": inspect.get("payloadFileCategoryCounts"),
           "totalBytes": total_bytes,
           "sourceUnchanged": after == before})

    mig = {i["relativePath"]: i for i in preview["migratable"]}
    needs = preview["needsConfirmation"]
    unsupported = preview["unsupported"]
    offline = {i["relativePath"]: i for i in preview["offline"]}
    groups = preview["sameNameGroups"]
    nb = preview["notebooks"][0]
    drafts = {d["relativePath"]: d for d in preview["drafts"]}
    additions = preview["layoutInfoAdditions"]
    objects = {o["objectId"]: o for o in preview["objects"]}
    diff_by_rel = {d["legacyRelativePath"]: d for d in preview["diff"]
                   if d["legacyRelativePath"] is not None}
    expected_migratable_rels = {
        "roots/micro/组织全景.png", "roots/micro/sub/组织全景.png",
        "roots/micro/未映射位置图.png", "roots/micro/观察记录.txt",
        "roots/micro/实验方案.docx",
        "roots/micro/实验记录本 2026-12-13/记录本.json",
        "roots/micro/实验记录本 2026-12-13/照片/11111111-1111-1111-1111-111111111111.jpg",
    }
    expected_assets = {
        rel: "mig-asset-" + hashlib.sha256(("legacy-asset:" + rel).encode("utf-8")).hexdigest()[:16]
        for rel in expected_migratable_rels
    }
    check("I01_02_preview_categories_same_name_offline_layout_notebook_drafts_diff",
          set(mig) == expected_migratable_rels
          and all(mig[rel]["assetKey"] == expected_assets[rel]
                  and mig[rel]["category"] == "migratable"
                  and mig[rel]["migrated"] is True
                  and mig[rel]["targetLocator"] == "legacy/" + rel
                  and mig[rel]["preserveRelativePath"] is True
                  for rel in expected_migratable_rels)
          and len(needs) == 1
          and needs[0]["relativePath"] == "roots/micro/未分类.dat"
          and needs[0]["reason"] == "unclassified_legacy_kind"
          and needs[0]["category"] == "needs_confirmation"
          and needs[0]["assetKey"] is None
          and len(unsupported) == 1
          and unsupported[0]["relativePath"] == "roots/micro/旧仪器导出.xyz"
          and unsupported[0]["reason"] == "unsupported_legacy_format"
          and unsupported[0]["category"] == "unsupported"
          and set(offline) == {
              "roots/micro/实验记录本 2026-12-13/照片/22222222-2222-2222-2222-222222222222.jpg",
              "roots/offline-drive/离线文档.txt"}
          and offline["roots/offline-drive/离线文档.txt"]["reason"] == "offline_root_unavailable"
          and offline["roots/offline-drive/离线文档.txt"]["sourceAvailable"] is False
          and offline["roots/micro/实验记录本 2026-12-13/照片/22222222-2222-2222-2222-222222222222.jpg"]["reason"] == "missing_legacy_photo"
          and len(groups) == 1
          and groups[0]["name"] == "组织全景.png" and groups[0]["count"] == 2
          and groups[0]["distinctIdentities"] == 2
          and sorted(groups[0]["relativePaths"]) == [
              "roots/micro/sub/组织全景.png", "roots/micro/组织全景.png"]
          and len(set(groups[0]["assetKeys"])) == 2
          and all(k in expected_assets.values() for k in groups[0]["assetKeys"])
          and nb["notebookId"] == "journal-0001"
          and nb["name"] == "实验记录本 2026-12-13"
          and nb["paper"] == "lined"
          and nb["pages"] == 4 and nb["pageNumbers"] == [1, 2, 3, 4]
          and nb["pageEntryCounts"] == [2, 2, 1, 1]
          and len(nb["photoRefs"]) == 2
          and sum(1 for r in nb["photoRefs"] if r["present"]) == 1
          and sum(1 for r in nb["photoRefs"] if not r["present"]) == 1
          and nb["photoRefs"][0]["present"] is True
          and nb["photoRefs"][0]["assetKeyTarget"] == expected_assets[
              "roots/micro/实验记录本 2026-12-13/照片/11111111-1111-1111-1111-111111111111.jpg"]
          and nb["photoRefs"][1]["present"] is False
          and nb["photoRefs"][1]["reason"] == "missing_legacy_photo"
          and len(preview["drafts"]) == 2
          and set(drafts) == {"roots/micro/观察记录.txt", "roots/micro/sub/组织全景.png"}
          and drafts["roots/micro/观察记录.txt"]["assetKey"] == expected_assets["roots/micro/观察记录.txt"]
          and drafts["roots/micro/观察记录.txt"]["page"] == 0
          and drafts["roots/micro/观察记录.txt"]["revision"] == "rev-1"
          and drafts["roots/micro/观察记录.txt"]["changes"] == {
              "text": "未提交草稿：补充第 2 页观察笔记"}
          and drafts["roots/micro/sub/组织全景.png"]["assetKey"] == expected_assets["roots/micro/sub/组织全景.png"]
          and drafts["roots/micro/sub/组织全景.png"]["assetKey"] != expected_assets["roots/micro/组织全景.png"]
          and drafts["roots/micro/sub/组织全景.png"]["changes"] == {
              "caption": "待确认图注（同名图第二份）"}
          and all(d["mapped"] is True and d["requiresReview"] is True
                  and d["status"] == "mapped_requires_review" for d in preview["drafts"])
          and len(additions) == 1
          and additions[0]["objectId"] == "obj-0005"
          and additions[0]["originalLoc"] == "custom-corner"
          and additions[0]["position"] == [0.12, 0.18]
          and objects["obj-0005"]["layoutAdditionId"] == "layout-add-0001"
          and objects["obj-0005"]["targetLocation"]["kind"] == "legacy_layout_addition"
          and objects["obj-0008"]["category"] == "offline"
          and objects["obj-0008"]["reason"] == "offline_root_unavailable"
          and objects["obj-0004"]["assetKey"] == expected_assets[
              "roots/micro/实验记录本 2026-12-13/记录本.json"]
          and len(preview["objects"]) == 9
          and preview["sourceRootStructure"] == ["roots"]
          and len(preview["diff"]) == 12
          and diff_by_rel["roots/micro/组织全景.png"]["action"] == "register-reference"
          and diff_by_rel["roots/micro/未分类.dat"]["action"] == "hold-for-confirmation"
          and diff_by_rel["roots/micro/旧仪器导出.xyz"]["action"] == "record-unsupported"
          and diff_by_rel["roots/offline-drive/离线文档.txt"]["action"] == "record-offline"
          and any(d["category"] == "layout_addition" and d["action"] == "append-legacy-layout-addition"
                  for d in preview["diff"]),
          {"sourceDigest": preview["sourceDigest"],
           "classification": preview["classification"],
           "migratableRelativePaths": sorted(mig),
           "needsConfirmation": needs,
           "unsupported": unsupported,
           "offline": preview["offline"],
           "sameNameGroups": groups,
           "notebook": {k: nb[k] for k in
                        ("notebookId", "name", "paper", "pages", "pageNumbers",
                         "pageEntryCounts", "photoRefs")},
           "drafts": preview["drafts"],
           "layoutInfoAdditions": additions,
           "objects": preview["objects"],
           "diffSummary": [{"relativePath": d.get("legacyRelativePath"),
                            "category": d["category"], "action": d["action"],
                            "reason": d.get("reason"),
                            "assetKey": d.get("assetKey")} for d in preview["diff"]]})
    EXTRAS["preview"] = {
        "inventory": {k: inspect[k] for k in
                      ("profileId", "legacySchema", "sourceVersion", "sourceDigest",
                       "sourceFileCount", "payloadFileCount", "itemCount",
                       "classification", "payloadFileCategoryCounts", "readOnly",
                       "notes")},
        "sourceFiles": inspect["sourceFiles"],
        "pct": preview,
        "previewDigest": preview_digest(preview),
    }


# =========================================================================
# M: migration execution, package copy, repeat, retry, export/restore, rollback
# =========================================================================
def run_migration(schema):
    src = WORKDIR / "legacy-src"
    target = WORKDIR / "target-a"
    engine = MigrationEngine(src, target)
    initial_preview = preview_migration(src)
    src_before = tree_snapshot(src)
    result = engine.execute()
    report = result.get("report", {})
    after = tree_snapshot(src)
    verify = verify_target(src, target)
    payload_bytes = sum(x["size"] for x in initial_preview["files"])
    registered_bytes = sum(x["size"] for x in initial_preview["migratable"])
    all_bytes = sum(x["size"] for x in initial_preview["sourceFiles"])
    report_assets = report.get("project", {}).get("assets", [])
    asset_ids = sorted(a["assetId"] for a in report_assets)
    expected_asset_ids = sorted(x["assetKey"] for x in initial_preview["migratable"])
    check("M01_five_step_reference_migration_assets_default_reference_and_verify",
          result.get("ok") and result.get("operation") == "migrate"
          and result.get("newlyRegistered") == 7 and result.get("skippedExisting") == 0
          and result.get("assetCount") == 7
          and result.get("defaultCopyMode") == "reference"
          and result.get("workspaceCreated") is False
          and report.get("schema") == "migration.report.v1"
          and report.get("sourceDigest") == initial_preview["sourceDigest"]
          and report.get("sourceVersion") == SOURCE_VERSION
          and report.get("originalWriteEnabled") is False
          and report.get("defaultCopyMode") == "reference"
          and report.get("legacySchema") == LEGACY_SCHEMA
          and report.get("project", {}).get("assetCount") == 7
          and report.get("project", {}).get("expectedAssetCount") == 7
          and report.get("project", {}).get("logEntryCount") == 8
          and asset_ids == expected_asset_ids
          and len(set(asset_ids)) == 7
          and all(len(aid) == len("mig-asset-") + 16 for aid in asset_ids)
          and report.get("verification", {}).get("sourceFiles") == 12
          and report["verification"].get("payloadFiles") == 9
          and report["verification"].get("itemCount") == 11
          and report["verification"].get("classification") == {
              "migratable": 7, "needs_confirmation": 1, "offline": 2,
              "unsupported": 1}
          and report["verification"].get("registeredAssetCount") == 7
          and report["verification"].get("expectedRegisteredAssetCount") == 7
          and report["verification"].get("sourceBytesTotal") == all_bytes
          and report["verification"].get("payloadBytesTotal") == payload_bytes
          and report["verification"].get("registeredPayloadBytes") == registered_bytes
          and report["verification"].get("sourceDigestAfter") == initial_preview["sourceDigest"]
          and report["verification"].get("sourceHashVerified") is True
          and report["verification"].get("notebookCount") == 1
          and report["verification"].get("notebookPages") == [4]
          and report["verification"].get("notebookPageEntryCounts") == [[2, 2, 1, 1]]
          and report["verification"].get("photosReferenced") == 2
          and report["verification"].get("photosPresent") == 1
          and report["verification"].get("photosMissing") == 1
          and report["verification"].get("draftsTotal") == 2
          and report["verification"].get("draftsMapped") == 2
          and report["verification"].get("layoutAdditions") == 1
          and report["verification"].get("sameNameGroupCount") == 1
          and report["verification"].get("sameNameFilesDistinct") is True
          and report["verification"].get("copiedPayloadCount") == 0
          and len(report["mapping"]["migratable"]) == 7
          and all(x["assetId"] == x["assetKey"] and x["assetId"] in expected_asset_ids
                  and x["storageMode"] == "reference"
                  and x["targetLocator"] == "legacy/" + x["relativePath"]
                  for x in report["mapping"]["migratable"])
          and len(report["mapping"]["needsConfirmation"]) == 1
          and len(report["mapping"]["offline"]) == 2
          and len(report["mapping"]["unsupported"]) == 1
          and len(report["mapping"]["files"]) == 9
          and len(report["mapping"]["objects"]) == 9
          and report["mapping"]["notebooks"][0]["pages"] == 4
          and len(report["mapping"]["drafts"]) == 2
          and report["mapping"]["layoutInfoAdditions"][0]["objectId"] == "obj-0005"
          and report["mapping"]["sourceFiles"] == initial_preview["sourceFiles"]
          and report["mapping"]["sameNameGroups"] == initial_preview["sameNameGroups"]
          and report.get("rollback") == {
              "mode": "reselect_original_workspace", "sourcePreserved": True,
              "requiresNewToolState": False, "sourceVersion": SOURCE_VERSION,
              "sourceDigest": initial_preview["sourceDigest"]}
          and report.get("workspace") == {
              "created": False, "defaultCopyMode": "reference",
              "explicitCopyManifest": "package-manifest.json"}
          and (target / "project").is_dir()
          and (target / "migration-report.json").is_file()
          and not (target / "workspace").exists()
          and not (target / "package-manifest.json").exists()
          and verify.get("ok") and verify.get("verified") is True
          and verify.get("restartVerified") is True
          and verify.get("assetCount") == 7
          and verify.get("assetIds") == expected_asset_ids
          and verify.get("logEntryCount") == 8
          and verify.get("sourceDigest") == initial_preview["sourceDigest"]
          and verify.get("sourceUnchanged") is True
          and verify.get("copiedPayloadCount") == 0
          and verify.get("notebooksPages") == [4]
          and verify.get("draftsMapped") == 2
          and verify.get("layoutAdditions") == 1
          and verify.get("originalWriteEnabled") is False
          and after == src_before,
          {"target": {"projectExists": (target / "project").is_dir(),
                      "reportExists": (target / "migration-report.json").is_file(),
                      "workspaceExists": (target / "workspace").exists()},
           "report": {k: report.get(k) for k in
                      ("schema", "sourceVersion", "sourceDigest", "legacySchema",
                       "defaultCopyMode", "originalWriteEnabled", "verification",
                       "idempotency", "rollback", "workspace")},
           "project": {"assetCount": report.get("project", {}).get("assetCount"),
                       "assetIds": asset_ids, "logEntryCount": report.get("project", {}).get("logEntryCount")},
           "verify": {k: verify.get(k) for k in
                      ("ok", "verified", "restartVerified", "assetCount", "assetIds",
                       "logEntryCount", "sourceDigest", "sourceUnchanged",
                       "copiedPayloadCount", "notebooksPages", "draftsMapped",
                       "layoutAdditions", "originalWriteEnabled")},
           "sourceUnchanged": after == src_before})
    EXTRAS["migration"]["report"] = report
    EXTRAS["migration"]["verify"] = verify

    # M02 explicit package copy
    report_before = (target / "migration-report.json").read_bytes()
    p1 = package_copy(src, target, ["roots/micro/组织全景.png",
                                    "roots/micro/sub/组织全景.png"])
    ws1 = tree_snapshot(target / "workspace") if (target / "workspace").exists() else {}
    manifest1 = json.loads((target / "package-manifest.json").read_text(encoding="utf-8"))
    p2 = package_copy(src, target, ["roots/micro/组织全景.png",
                                    "roots/micro/sub/组织全景.png"])
    ws2 = tree_snapshot(target / "workspace")
    manifest2 = json.loads((target / "package-manifest.json").read_text(encoding="utf-8"))
    p3 = package_copy(src, target, [
        "roots/micro/实验记录本 2026-12-13/记录本.json",
        "roots/micro/实验记录本 2026-12-13/照片/11111111-1111-1111-1111-111111111111.jpg"])
    ws3 = tree_snapshot(target / "workspace")
    manifest3 = json.loads((target / "package-manifest.json").read_text(encoding="utf-8"))
    src_tree = tree_snapshot(src)
    error_cases = [
        ("unsupported", package_copy(src, target, ["roots/micro/旧仪器导出.xyz"]),
         "unsupported_capability", "unsupported_file_kind"),
        ("needs-confirmation", package_copy(src, target, ["roots/micro/未分类.dat"]),
         "validation_failed", "needs_confirmation_required"),
        ("offline", package_copy(src, target, ["roots/offline-drive/离线文档.txt"]),
         "not_found", "source_offline_unavailable"),
        ("unknown", package_copy(src, target, ["roots/micro/不存在.txt"]),
         "not_found", "legacy_path_not_found"),
    ]
    error_schema = all(vdef(schema, "ErrorResponse", res) == []
                       for _n, res, _c, _r in error_cases)
    error_got = {n: (res.get("error", {}).get("code"),
                     res.get("error", {}).get("reason"))
                 for n, res, _c, _r in error_cases}
    check("M02_default_reference_and_explicit_package_copy_selection_idempotent",
          p1.get("ok") and p1.get("copiedCount") == 2
          and p1.get("selectedCount") == 2 and p1.get("explicitCopy") is True
          and p1.get("defaultCopyMode") == "reference"
          and set(ws1) == {"roots/micro/组织全景.png", "roots/micro/sub/组织全景.png"}
          and ws1["roots/micro/组织全景.png"]["sha256"] == src_tree["roots/micro/组织全景.png"]["sha256"]
          and ws1["roots/micro/sub/组织全景.png"]["sha256"] == src_tree["roots/micro/sub/组织全景.png"]["sha256"]
          and manifest1.get("schema") == "migration.package.v1"
          and manifest1.get("sourceDigest") == initial_preview["sourceDigest"]
          and [e["relativePath"] for e in manifest1["selected"]] == [
              "roots/micro/sub/组织全景.png", "roots/micro/组织全景.png"]
          and manifest1["counts"] == {"selected": 2, "copiedThisRun": 2,
                                      "skippedExisting": 0, "workspaceFiles": 2}
          and p2.get("ok") and p2.get("copiedCount") == 0
          and p2.get("skippedExistingPaths") == [
              "roots/micro/sub/组织全景.png", "roots/micro/组织全景.png"]
          and ws2 == ws1 and manifest2["selected"] == manifest1["selected"]
          and manifest2["counts"] == {"selected": 2, "copiedThisRun": 0,
                                      "skippedExisting": 2, "workspaceFiles": 2}
          and p3.get("ok") and p3.get("copiedCount") == 2 and p3.get("selectedCount") == 4
          and set(ws3) == {
              "roots/micro/组织全景.png", "roots/micro/sub/组织全景.png",
              "roots/micro/实验记录本 2026-12-13/记录本.json",
              "roots/micro/实验记录本 2026-12-13/照片/11111111-1111-1111-1111-111111111111.jpg"}
          and all(ws3[k]["sha256"] == src_tree[k]["sha256"] for k in ws3)
          and manifest3["counts"] == {"selected": 4, "copiedThisRun": 2,
                                      "skippedExisting": 0, "workspaceFiles": 4}
          and (target / "migration-report.json").read_bytes() == report_before
          and error_schema and all(error_got[n] == (c, r)
                                   for n, res, c, r in error_cases)
          and (target / "workspace").exists()
          and tree_snapshot(target / "workspace") == ws3
          and tree_snapshot(src) == src_tree
          and verify_target(src, target).get("copiedPayloadCount") == 4,
          {"package1": {k: p1.get(k) for k in
                        ("ok", "copiedCount", "selectedCount", "explicitCopy",
                         "defaultCopyMode", "copiedPaths", "manifestDigest")},
           "package2": {k: p2.get(k) for k in
                        ("ok", "copiedCount", "skippedExistingPaths", "selectedCount")},
           "package3": {k: p3.get(k) for k in
                        ("ok", "copiedCount", "selectedCount", "copiedPaths",
                         "manifestDigest")},
           "workspaceFiles": sorted(ws3),
           "manifestFinal": manifest3,
           "errorReasons": error_got, "errorSchemaValid": error_schema,
           "reportUnchanged": True, "sourceUnchanged": tree_snapshot(src) == src_tree})
    EXTRAS["same_name_offline"]["sameName"] = initial_preview["sameNameGroups"]
    EXTRAS["same_name_offline"]["offline"] = initial_preview["offline"]
    EXTRAS["same_name_offline"]["needsConfirmation"] = initial_preview["needsConfirmation"]
    EXTRAS["same_name_offline"]["unsupported"] = initial_preview["unsupported"]
    EXTRAS["same_name_offline"]["package"] = {
        "first": p1, "repeat": p2, "extension": p3, "manifest": manifest3,
        "workspaceFiles": sorted(ws3), "errorErrors": error_got,
        "reportUnchangedDuringPackage": True}

    # M03 repeat import idempotent
    verify_before = verify_target(src, target)
    report_before2 = json.loads((target / "migration-report.json").read_text(encoding="utf-8"))
    repeat = MigrationEngine(src, target).execute()
    repeat_report = repeat.get("report", {})
    verify_after = verify_target(src, target)
    check("M03_repeat_import_idempotent_no_duplicate_assets_or_log_entries",
          repeat.get("ok") and repeat.get("newlyRegistered") == 0
          and repeat.get("skippedExisting") == 7 and repeat.get("assetCount") == 7
          and repeat.get("workspaceCreated") is False
          and repeat_report.get("idempotency") == {
              "sourceDigest": initial_preview["sourceDigest"],
              "newlyRegistered": 0, "skippedExisting": 7,
              "assetCount": 7, "repeatSafe": True}
          and repeat_report.get("project") == report_before2.get("project")
          and repeat_report.get("mapping") == report_before2.get("mapping")
          and repeat_report.get("verification") == report_before2.get("verification")
          and verify_after.get("ok") and verify_after.get("assetCount") == 7
          and verify_after.get("logEntryCount") == verify_before.get("logEntryCount") == 8
          and verify_after.get("assetIds") == verify_before.get("assetIds")
          and verify_after.get("copiedPayloadCount") == 4
          and verify_after.get("reportDigest") != verify_before.get("reportDigest")
          and sorted(p.name for p in target.iterdir()) == [
              "migration-report.json", "package-manifest.json", "project", "workspace"]
          and tree_snapshot(src) == src_tree,
          {"repeat": {"newlyRegistered": repeat.get("newlyRegistered"),
                      "skippedExisting": repeat.get("skippedExisting"),
                      "assetCount": repeat.get("assetCount"),
                      "idempotency": repeat_report.get("idempotency")},
           "logEntryCountBeforeAfter": [verify_before.get("logEntryCount"),
                                        verify_after.get("logEntryCount")],
           "assetIdsEqual": verify_after.get("assetIds") == verify_before.get("assetIds"),
           "mappingEqual": repeat_report.get("mapping") == report_before2.get("mapping"),
           "copiedPayloadCountAfterRepeat": verify_after.get("copiedPayloadCount"),
           "workspaceStillPresent": (target / "workspace").is_dir(),
           "sourceUnchanged": tree_snapshot(src) == src_tree})
    EXTRAS["repeat_retry"]["repeat"] = {
        "newlyRegistered": repeat.get("newlyRegistered"),
        "skippedExisting": repeat.get("skippedExisting"),
        "assetCount": repeat.get("assetCount"),
        "logEntryCount": repeat_report.get("project", {}).get("logEntryCount"),
        "mappingEqualInitial": repeat_report.get("mapping") == report_before2.get("mapping"),
        "verificationEqualInitial": repeat_report.get("verification") == report_before2.get("verification"),
        "idempotency": repeat_report.get("idempotency"),
    }

    # M04 failure injection and retry
    fail_src = src
    fail1 = WORKDIR / "target-fail-partial"
    r_fail1 = MigrationEngine(fail_src, fail1).execute(fail_at="after_asset_partial")
    partial_store = ProjectStore(fail1 / "project", project_id="proj:mig:001")
    partial_assets = len(partial_store.assets)
    partial_logs = len(partial_store.log.entries)
    report_exists_before_retry = (fail1 / "migration-report.json").exists()
    workspace_exists_before_retry = (fail1 / "workspace").exists()
    retry1 = MigrationEngine(fail_src, fail1).execute()
    verify_fail1 = verify_target(fail_src, fail1)
    fail2 = WORKDIR / "target-fail-before-report"
    r_fail2 = MigrationEngine(fail_src, fail2).execute(fail_at="before_report")
    fail2_report_before_retry2 = (fail2 / "migration-report.json").exists()
    retry2 = MigrationEngine(fail_src, fail2).execute()
    verify_fail2 = verify_target(fail_src, fail2)
    fail3 = WORKDIR / "target-fail-package"
    MigrationEngine(fail_src, fail3).execute()
    r_pkg_fail = package_copy(fail_src, fail3, [
        "roots/micro/组织全景.png", "roots/micro/sub/组织全景.png"], fail_at="mid_copy")
    leftovers_after_pkg_fail = sorted(p.name for p in fail3.iterdir())
    workspace_exists_after_pkg_fail = (fail3 / "workspace").exists()
    staging_entries_after_pkg_fail = sorted(p.name for p in fail3.iterdir()
                                            if p.name.startswith(".mig-stage-"))
    retry_pkg = package_copy(fail_src, fail3, [
        "roots/micro/组织全景.png", "roots/micro/sub/组织全景.png"])
    fail4_export = WORKDIR / "export-fail-injected"
    r_exp_fail = export_snapshot(fail_src, fail1, fail4_export,
                                 copy_paths=["roots/micro/组织全景.png",
                                             "roots/micro/sub/组织全景.png"],
                                 fail_at="mid_copy")
    check("M04_failure_injection_partial_registration_before_report_package_clean_retry",
          r_fail1.get("ok") is False
          and r_fail1.get("error", {}).get("code") == "internal_error"
          and r_fail1.get("error", {}).get("reason") == "injected_failure"
          and r_fail1["error"].get("recoverable") is True
          and r_fail1["error"].get("actions") == ["retry"]
          and r_fail1["error"].get("details", {}).get("stage") == "asset_registration"
          and r_fail1["error"]["details"].get("newlyRegistered") == 3
          and r_fail1["error"]["details"].get("reportWritten") is False
          and vdef(schema, "ErrorResponse", r_fail1) == []
          and partial_assets == 3 and partial_logs == 4
          and report_exists_before_retry is False
          and workspace_exists_before_retry is False
          and retry1.get("ok") and retry1.get("newlyRegistered") == 4
          and retry1.get("skippedExisting") == 3 and retry1.get("assetCount") == 7
          and retry1.get("report", {}).get("mapping") == report.get("mapping")
          and retry1.get("report", {}).get("project") == report.get("project")
          and retry1.get("report", {}).get("verification") == report.get("verification")
          and retry1.get("report", {}).get("idempotency") == {
              "sourceDigest": initial_preview["sourceDigest"],
              "newlyRegistered": 4, "skippedExisting": 3,
              "assetCount": 7, "repeatSafe": True}
          and verify_fail1.get("ok") and verify_fail1.get("assetCount") == 7
          and verify_fail1.get("logEntryCount") == 8
          and r_fail2.get("ok") is False
          and r_fail2.get("error", {}).get("reason") == "injected_failure"
          and r_fail2["error"]["details"].get("stage") == "before_report"
          and r_fail2["error"]["details"].get("reportWritten") is False
          and vdef(schema, "ErrorResponse", r_fail2) == []
          and fail2_report_before_retry2 is False
          and len(ProjectStore(fail2 / "project", project_id="proj:mig:001").assets) == 7
          and retry2.get("ok") and retry2.get("newlyRegistered") == 0
          and retry2.get("skippedExisting") == 7
          and retry2.get("report", {}).get("mapping") == report.get("mapping")
          and verify_fail2.get("ok") and verify_fail2.get("logEntryCount") == 8
          and r_pkg_fail.get("ok") is False
          and r_pkg_fail.get("error", {}).get("reason") == "injected_failure"
          and r_pkg_fail["error"]["details"].get("stage") == "package_copy"
          and r_pkg_fail["error"]["details"].get("stagedCount") == 1
          and vdef(schema, "ErrorResponse", r_pkg_fail) == []
          and leftovers_after_pkg_fail == ["migration-report.json", "project"]
          and workspace_exists_after_pkg_fail is False
          and staging_entries_after_pkg_fail == []
          and retry_pkg.get("ok") and retry_pkg.get("copiedCount") == 2
          and set(tree_snapshot(fail3 / "workspace")) == {
              "roots/micro/组织全景.png", "roots/micro/sub/组织全景.png"}
          and r_exp_fail.get("ok") is False
          and r_exp_fail.get("error", {}).get("reason") == "injected_failure"
          and r_exp_fail["error"]["details"].get("stage") == "export_copy"
          and vdef(schema, "ErrorResponse", r_exp_fail) == []
          and not fail4_export.exists()
          and tree_snapshot(src) == src_tree,
          {"partialFailure": r_fail1,
           "partialBeforeRetry": {"assets": partial_assets, "logEntries": partial_logs,
                                  "reportExists": report_exists_before_retry,
                                  "workspaceExists": workspace_exists_before_retry},
           "retryPartial": {"ok": retry1.get("ok"), "newlyRegistered": retry1.get("newlyRegistered"),
                            "skippedExisting": retry1.get("skippedExisting"),
                            "mappingEqualInitial": retry1.get("report", {}).get("mapping") == report.get("mapping"),
                            "projectEqualInitial": retry1.get("report", {}).get("project") == report.get("project"),
                            "verifyAssetCount": verify_fail1.get("assetCount"),
                            "verifyLogEntryCount": verify_fail1.get("logEntryCount")},
           "beforeReportFailure": r_fail2,
           "beforeReportExistsAfterFailureBeforeRetry": fail2_report_before_retry2,
           "retryBeforeReport": {"ok": retry2.get("ok"), "newlyRegistered": retry2.get("newlyRegistered"),
                                 "skippedExisting": retry2.get("skippedExisting"),
                                 "verifyLogEntryCount": verify_fail2.get("logEntryCount")},
           "packageFailure": r_pkg_fail, "leftoversAfterPackageFailure": leftovers_after_pkg_fail,
           "workspaceExistsAfterPackageFailure": workspace_exists_after_pkg_fail,
           "stagingEntriesAfterPackageFailure": staging_entries_after_pkg_fail,
           "packageRetry": {"ok": retry_pkg.get("ok"), "copiedCount": retry_pkg.get("copiedCount"),
                            "workspaceFiles": sorted(tree_snapshot(fail3 / "workspace"))},
           "exportFailure": r_exp_fail, "exportFailDirExists": fail4_export.exists(),
           "sourceUnchanged": tree_snapshot(src) == src_tree})
    EXTRAS["repeat_retry"]["failure"] = {
        "partial": {"error": r_fail1.get("error"),
                    "partialAssets": partial_assets, "partialLogEntries": partial_logs,
                    "reportExistsBeforeRetry": False, "workspaceExistsBeforeRetry": False},
        "partialRetry": {"ok": retry1.get("ok"), "newlyRegistered": retry1.get("newlyRegistered"),
                         "skippedExisting": retry1.get("skippedExisting"),
                         "idempotency": retry1.get("report", {}).get("idempotency"),
                         "mappingEqualInitial": retry1.get("report", {}).get("mapping") == report.get("mapping"),
                         "projectEqualInitial": retry1.get("report", {}).get("project") == report.get("project"),
                         "verify": {k: verify_fail1.get(k) for k in
                                    ("ok", "assetCount", "logEntryCount")}},
        "beforeReport": {"error": r_fail2.get("error"),
                         "reportExistsBeforeRetry": False},
        "beforeReportRetry": {"ok": retry2.get("ok"), "newlyRegistered": retry2.get("newlyRegistered"),
                              "skippedExisting": retry2.get("skippedExisting"),
                              "idempotency": retry2.get("report", {}).get("idempotency"),
                              "mappingEqualInitial": retry2.get("report", {}).get("mapping") == report.get("mapping"),
                              "verify": {k: verify_fail2.get(k) for k in
                                         ("ok", "assetCount", "logEntryCount")}},
        "packageFailure": {"error": r_pkg_fail.get("error"),
                           "targetEntriesAfterFailure": leftovers_after_pkg_fail,
                           "workspaceExistsAfterFailure": False,
                           "retryCopiedCount": retry_pkg.get("copiedCount"),
                           "retryWorkspaceFiles": sorted(tree_snapshot(fail3 / "workspace"))},
        "exportFailure": {"error": r_exp_fail.get("error"),
                          "exportDirExistsAfterFailure": fail4_export.exists()},
        "sourceUnchanged": tree_snapshot(src) == src_tree,
    }

    # M05 restart/export/restore drill
    verify_pre = verify_target(src, target)
    export_a = WORKDIR / "export-a"
    exp_a = export_snapshot(src, target, export_a)
    export_a_tree = tree_snapshot(export_a)
    export_a_obj = json.loads((export_a / "export.json").read_text(encoding="utf-8"))
    export_b = WORKDIR / "export-b"
    copy_selection = [
        "roots/micro/实验记录本 2026-12-13/记录本.json",
        "roots/micro/实验记录本 2026-12-13/照片/11111111-1111-1111-1111-111111111111.jpg"]
    exp_b = export_snapshot(src, target, export_b, copy_paths=copy_selection)
    export_b_tree_before = tree_snapshot(export_b)
    restore_a = WORKDIR / "restore-a"
    res_a = restore_from_export(export_b, restore_a)
    export_b_tree_after = tree_snapshot(export_b)
    restore_a_project = ProjectStore(restore_a / "project", project_id="proj:mig:001")
    restore_a_report = json.loads((restore_a / "restored-report.json").read_text(encoding="utf-8"))
    restore_a_ws = tree_snapshot(restore_a / "workspace")
    restore_b = WORKDIR / "restore-b"
    res_b = restore_from_export(export_a, restore_b)
    verify_post = verify_target(src, target)
    target_tree_post = tree_snapshot(export_a)
    check("M05_restart_export_restore_drill_default_reference_and_explicit_copy",
          verify_pre.get("ok") and verify_pre.get("restartVerified") is True
          and verify_pre.get("assetCount") == 7 and verify_pre.get("logEntryCount") == 8
          and exp_a.get("ok") and exp_a.get("operation") == "export"
          and exp_a.get("copiedPayloadCount") == 0
          and exp_a.get("explicitCopySelection") is False
          and exp_a.get("assetCount") == 7
          and exp_a.get("assetIds") == expected_asset_ids
          and sorted(export_a_tree) == ["export.json"]
          and export_a_obj.get("schema") == "migration.export.v1"
          and export_a_obj.get("sourceDigest") == initial_preview["sourceDigest"]
          and export_a_obj.get("reportDigest") == verify_pre.get("reportDigest")
          and export_a_obj.get("defaultCopyMode") == "reference"
          and export_a_obj.get("copiedPayloads") == []
          and exp_b.get("ok") and exp_b.get("copiedPayloadCount") == 2
          and exp_b.get("explicitCopySelection") is True
          and exp_b.get("copiedPayloadPaths") == sorted(copy_selection)
          and sorted(export_b_tree_before) == sorted([
              "export.json",
              "payloads/roots/micro/实验记录本 2026-12-13/记录本.json",
              "payloads/roots/micro/实验记录本 2026-12-13/照片/11111111-1111-1111-1111-111111111111.jpg"])
          and all(export_b_tree_before["payloads/" + rel]["sha256"] == src_tree[rel]["sha256"]
                  for rel in copy_selection)
          and res_a.get("ok") and res_a.get("operation") == "restore"
          and res_a.get("restoredAssetCount") == 7
          and res_a.get("restoredAssetIds") == expected_asset_ids
          and res_a.get("restoredPayloadCount") == 2
          and res_a.get("restoredPayloadPaths") == sorted(copy_selection)
          and res_a.get("assetContentHashesEqual") is True
          and res_a.get("exportUnchanged") is True
          and len(restore_a_project.assets) == 7
          and sorted(restore_a_project.assets) == expected_asset_ids
          and restore_a_report.get("schema") == "migration.restore.v1"
          and restore_a_report.get("sourceDigest") == initial_preview["sourceDigest"]
          and restore_a_report.get("assetCount") == 7
          and set(restore_a_ws) == set(copy_selection)
          and all(restore_a_ws[rel]["sha256"] == src_tree[rel]["sha256"]
                  for rel in copy_selection)
          and res_b.get("ok") and res_b.get("restoredAssetCount") == 7
          and res_b.get("restoredPayloadCount") == 0
          and not (restore_b / "workspace").exists()
          and len(ProjectStore(restore_b / "project", project_id="proj:mig:001").assets) == 7
          and export_b_tree_after == export_b_tree_before
          and verify_post == verify_pre
          and tree_snapshot(src) == src_tree,
          {"verifyBefore": {k: verify_pre.get(k) for k in
                            ("ok", "restartVerified", "assetCount", "assetIds",
                             "logEntryCount", "reportDigest", "copiedPayloadCount")},
           "exportDefault": {"ok": exp_a.get("ok"), "exportDigest": exp_a.get("exportDigest"),
                             "assetCount": exp_a.get("assetCount"),
                             "copiedPayloadCount": exp_a.get("copiedPayloadCount"),
                             "files": sorted(export_a_tree),
                             "reportDigest": export_a_obj.get("reportDigest"),
                             "sourceDigest": export_a_obj.get("sourceDigest")},
           "exportExplicit": {"ok": exp_b.get("ok"), "exportDigest": exp_b.get("exportDigest"),
                              "copiedPayloadPaths": exp_b.get("copiedPayloadPaths"),
                              "files": sorted(export_b_tree_before)},
           "restoreExplicit": {"ok": res_a.get("ok"), "restoredDigest": res_a.get("restoredDigest"),
                               "restoredAssetCount": res_a.get("restoredAssetCount"),
                               "restoredPayloadPaths": res_a.get("restoredPayloadPaths"),
                               "restoredAssets": sorted(restore_a_project.assets),
                               "workspaceFiles": sorted(restore_a_ws)},
           "restoreReferenceOnly": {"ok": res_b.get("ok"),
                                    "restoredPayloadCount": res_b.get("restoredPayloadCount"),
                                    "workspaceExists": (restore_b / "workspace").exists()},
           "exportUnchanged": export_b_tree_after == export_b_tree_before,
           "targetUnchangedAfterRestore": verify_post == verify_pre,
           "sourceUnchanged": tree_snapshot(src) == src_tree})
    EXTRAS["repeat_retry"]["export_restore"] = {
        "verify": verify_pre,
        "exportDefault": exp_a, "exportExplicit": exp_b,
        "exportAReportDigest": export_a_obj.get("reportDigest"),
        "restoreExplicit": res_a, "restoreReferenceOnly": res_b,
        "restoredReport": restore_a_report,
        "exportExplicitFiles": sorted(export_b_tree_before),
        "exportUnchanged": export_b_tree_after == export_b_tree_before,
    }

    # M06 rollback drill / re-select original workspace
    paused = WORKDIR / "target-a.paused"
    target.rename(paused)
    rollback = rollback_drill(src, str(target))
    rename_back_ok = not target.exists() and paused.is_dir()
    paused.rename(target)
    final_preview = preview_migration(src)
    rollback_row = {
        "mode": rollback.get("mode"), "requiresNewToolState": rollback.get("requiresNewToolState"),
        "sourceUnchanged": rollback.get("sourceUnchanged"),
        "sourceVersion": rollback.get("sourceVersion"),
        "sourceDigest": rollback.get("sourceDigest"),
        "sourceFileCount": rollback.get("sourceFileCount"),
        "payloadFileCount": rollback.get("payloadFileCount"),
        "classification": rollback.get("classification"),
        "previewDigest": rollback.get("previewDigest"),
        "targetRequired": rollback.get("targetRequired"),
    }
    check("M06_rollback_reselect_original_workspace_independent_and_source_unchanged",
          rollback.get("ok") and rollback.get("operation") == "rollback_drill"
          and rollback.get("mode") == "reselect_original_workspace"
          and rollback.get("requiresNewToolState") is False
          and rollback.get("targetRequired") is False
          and rollback.get("sourceUnchanged") is True
          and rollback.get("sourceVersion") == SOURCE_VERSION
          and rollback.get("sourceDigest") == initial_preview["sourceDigest"]
          and rollback.get("sourceFileCount") == 12
          and rollback.get("payloadFileCount") == 9
          and rollback.get("classification") == initial_preview["classification"]
          and rollback.get("previewDigest") == preview_digest(initial_preview)
          and rollback.get("previewDigest") == preview_digest(final_preview)
          and rename_back_ok
          and target.is_dir() and (target / "migration-report.json").is_file()
          and final_preview["sourceDigest"] == initial_preview["sourceDigest"]
          and final_preview["classification"] == initial_preview["classification"]
          and final_preview["files"] == initial_preview["files"]
          and final_preview["offline"] == initial_preview["offline"]
          and final_preview["notebooks"] == initial_preview["notebooks"]
          and final_preview["drafts"] == initial_preview["drafts"]
          and tree_snapshot(src) == src_tree,
          {"rollback": rollback_row,
           "targetPausedDuringRollback": True,
           "targetRestored": target.is_dir(),
           "initialPreviewDigest": preview_digest(initial_preview),
           "finalPreviewDigest": preview_digest(final_preview),
           "sourceUnchanged": tree_snapshot(src) == src_tree})
    EXTRAS["repeat_retry"]["rollback"] = {
        "rollback": rollback_row,
        "initialPreviewDigest": preview_digest(initial_preview),
        "finalPreviewDigest": preview_digest(final_preview),
        "targetPausedDuringRollback": True,
        "targetRestored": target.is_dir(),
        "sourceUnchanged": tree_snapshot(src) == src_tree,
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
    limited = [c["id"] for c in diff["capabilities"] if c["status"] == "limited_degradation"]
    unsupported = [c["id"] for c in diff["capabilities"] if c["status"] == "unsupported"]
    external = [c["id"] for c in diff["capabilities"] if c["status"] == "unverified_external"]
    check("C01_capability_diff_counts_profile_and_deep_copy_isolation",
          diff["profile"]["profileId"] == PROFILE_ID
          and diff["profile"]["legacySchema"] == LEGACY_SCHEMA
          and diff["profile"]["referenceKind"] == "internal-migration-profile"
          and "not installed/downloaded/launched" in diff["profile"]["desktopSoftware"]
          and diff["summary"] == {"supported": 3, "limited_degradation": 1,
                                  "unsupported": 2, "unverified_external": 1}
          and diff["total"] == 7 == len(CAPABILITIES)
          and supported == ["readonly_inventory_and_source_hashes",
                            "preview_diff_categories_layout_additions",
                            "five_step_migration_reference_default_idempotent_retry"]
          and limited == ["internal_legacy_schema_subset"]
          and unsupported == ["real_legacy_app_database_and_all_formats",
                              "native_app_entry_switch_and_windows_gui"]
          and external == ["external_legacy_desktop_and_real_user_data_unverified"]
          and all(item.get("note") and "publicApi" in item for item in diff["capabilities"])
          and diff["unsupportedCodes"] == {
              "real_legacy_app_database_and_all_formats": "unsupported_capability",
              "native_app_entry_switch_and_windows_gui": "unsupported_capability",
              "external_legacy_desktop_and_real_user_data_unverified": "unverified_external"}
          and got["summary"] == diff["summary"]
          and got["capabilities"][0]["status"] == "supported",
          {"profile": diff["profile"], "summary": diff["summary"],
           "supported": supported, "limited": limited,
           "unsupported": unsupported, "external": external,
           "deepCopyIsolated": got["summary"] == diff["summary"]})
    report = unverified_external_report()
    check("C02_external_unverified_report_no_launch_real_user_library_untouched",
          report.get("verified") is False and report.get("profileId") == PROFILE_ID
          and report.get("legacySchema") == LEGACY_SCHEMA
          and "no legacy LabArchive macOS/Windows app or GUI launch" in report.get("policy", "")
          and "no download/install" in report.get("policy", "")
          and "no real user legacy library" in report.get("policy", "")
          and "only explicit synthetic source copies" in report.get("policy", "")
          and "not installed/downloaded/launched" in report.get("softwareStatement", "")
          and "no real user data accessed" in report.get("softwareStatement", "")
          and "folders.json" in report.get("nativeFormats", [])
          and all(v is False for v in report.get("features", {}).values())
          and "Owner-approved" in report.get("requiredForVerification", "")
          and "did not launch" in report.get("noLaunchStatement", "")
          and all(k in report.get("features", {}) for k in
                  ("realLegacyLibraryMigration", "nativeAppEntrySwitch",
                   "windowsHostMigration", "bookmarkAndSecurityScopedAccess",
                   "resourceForkAndXattrPreservation")),
          {"report": copy.deepcopy(report)})
    EXTRAS["capabilities"] = {"capabilityDiff": diff,
                              "externalReport": report}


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
    run_inspection(schema)
    run_migration(schema)
    run_capabilities(schema)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MIG-01", "contractVersion": "1.0.0",
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "legacy library read-only inventory/preview, five-step synthetic migration to new project with reference-default/explicit-copy, same-name identity/offline refs, repeat idempotency/failure retry, export/restore/rollback drill; no GUI/real user library/network/third-party",
        "results": RESULTS,
    }
    (out_dir / "02-migrate-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    scenario_map = {
        "03-inspect-preview.json": {
            "task": "MIG-01",
            "scenario": "read-only legacy source inventory and preview/diff categories including same-name independent identities, offline refs, unsupported/needs_confirmation, notebook pages/photos, drafts, layoutInfoAdditions",
            "result": EXTRAS.get("preview", {}),
        },
        "04-five-step-migration.json": {
            "task": "MIG-01",
            "scenario": "five-step migration target project with reference-default assets, deterministic IDs, counts/hashes/notebook/draft verification, restart verify",
            "result": EXTRAS.get("migration", {}),
        },
        "05-same-name-offline-package.json": {
            "task": "MIG-01",
            "scenario": "same-name independent identities, offline references, explicit package copy selection/idempotency/errors; default reference retained",
            "result": EXTRAS.get("same_name_offline", {}),
        },
        "06-repeat-failure-retry-rollback.json": {
            "task": "MIG-01",
            "scenario": "repeat import idempotency, injected partial asset/before-report/package/export failures with clean retry, restart/export/restore drill, rollback by re-selecting source",
            "result": EXTRAS.get("repeat_retry", {}),
        },
        "07-capabilities-external.json": {
            "task": "MIG-01",
            "scenario": "migration tool capability diff and external-unverified report",
            "result": EXTRAS.get("capabilities", {}),
        },
    }
    for name, obj in scenario_map.items():
        (out_dir / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    print("SUMMARY MIG-01 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
