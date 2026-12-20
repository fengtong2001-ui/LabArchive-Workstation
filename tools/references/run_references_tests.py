#!/usr/bin/env python3
"""MOD-J references library & citation port tests (J01-J03, S4 path, boundaries).

Stdlib only; headless; run from repository root via tests/references/run_tests.py or:
  python3 tools/references/run_references_tests.py --workdir <fresh> --out-dir <fresh>
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from editors.document import DocumentSession  # noqa: E402
from editors.references import (CAPABILITIES, CITATION_PORT_SCHEMA, CONTRACT_VERSION,  # noqa: E402
                                CitationPort, PROFILES, REFERENCE_SCHEMA, ReferenceSession,
                                SHARED_INTERFACES, STYLE_IDS, STYLE_SPECS,
                                capability_diff, decode_latex, parse_bibtex, parse_ris,
                                profile_ids, profile_info, render, unverified_external_report)
from editors.references.styles import disambiguate_author_year, normalize_page_locator  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {"j01": {}, "j02": {}, "j03": {}}
PROFILE_ORDER = ("endnote", "zotero")

RIS_FIXTURE = """TY  - JOUR
AU  - Smith, John
AU  - 张三
AU  - World Health Organization,
TI  - 中文标题与 English Title
JO  - Journal of Synthetic Tests
PY  - 2020
VL  - 12
IS  - 3
SP  - 45
EP  - 60
DO  - 10.1000/ris.2020.001
PMID  - 12345678
KW  - synthetic
KW  - 中文
AB  - First line of abstract
  continued line
ER  - 
TY  - BOOK
AU  - 中国疾病预防控制中心,
TI  - 合成公共卫生指南
PY  - 2021/05/01
PB  - 实验档案出版社
CY  - 北京
SN  - 978-7-0000-0001-1
UR  - https://example.invalid/guide
ER  - 
TY  - JOUR
AU  - Smith, John
AU  - 张三
AU  - World Health Organization,
TI  - 中文标题与 English Title
JO  - Journal of Synthetic Tests
PY  - 2020
VL  - 12
IS  - 3
SP  - 45
EP  - 60
DO  - 10.1000/RIS.2020.001
ER  - 
TY  - JOUR
TI  - Broken record without year or authors
ER  - 
"""

BIBTEX_FIXTURE = """@string{JST = "Journal of Synthetic Tests"}

@article{smith2020bib,
  author = {Smith, John and 张三 and {World Health Organization}},
  title = {{A} Study of Caf\\'e and {\\"O}sterreich and {\\c{c}}ava},
  journal = JST,
  year = {2020},
  volume = {12},
  number = {3},
  pages = {45--60},
  doi = {10.1000/bib.2020.002},
  issn = {1234-5678},
  keywords = {synthetic, 中文}
}

@inproceedings{lee2021,
  author = {Lee, Ann and 王小明},
  title = {Braces {and} Escapes: \\& 100\\% \\_ test},
  booktitle = {Proceedings of Synthetic Conf},
  year = {2021},
  pages = {1--10},
  isbn = {978-1-0000-0002-2},
  url = {https://example.invalid/lee}
}

@book{official2022,
  author = {{World Health Organization}},
  title = {Institutional Author Book},
  year = {2022},
  publisher = {WHO Press},
  address = {Geneva},
  isbn = {978-92-4-000000-0}
}

@article{badmissingtitle, author = {Doe, Jane}, year = {2020}}
@article{badyear, author = {Doe, John}, title = {Bad Year}, year = {20XX}}
"""

DUP_RIS = """TY  - JOUR
AU  - Chen, Wei
AU  - 李娜
TI  - Duplicate Study of Synthetic Data
JO  - Journal of Synthetic Tests
PY  - 2019
VL  - 5
IS  - 2
SP  - 10
EP  - 20
DO  - 10.1000/dup.2019.001
SN  - 1234-5678
ER  - 
"""

DUP_BIB = """@article{chen2019dup,
  author = {Chen, Wei and 李娜},
  title = {Duplicate Study of Synthetic Data},
  journal = {Journal of Synthetic Tests},
  year = {2019},
  volume = {5},
  number = {2},
  pages = {10--20},
  doi = {10.1000/dup.2019.001},
  pmid = {87654321},
  abstract = {Duplicate record with extra abstract},
  isbn = {978-0-0000-0000-1}
}
"""


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if len(text) > 1200:
        text = text[:1200] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:340]) if detail else ""))
    return bool(ok)


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def entry_summary(entry):
    return {"entryId": entry["entryId"], "entryType": entry["entryType"],
            "title": entry["title"], "year": entry["year"],
            "authors": [a.get("family") for a in entry.get("authors") or []],
            "literal": [bool(a.get("literal")) for a in entry.get("authors") or []],
            "identifiers": entry.get("identifiers"),
            "containerTitle": entry.get("containerTitle"),
            "volume": entry.get("volume"), "issue": entry.get("issue"),
            "pages": entry.get("pages"), "keywords": entry.get("keywords"),
            "source": entry.get("source")}


def build_document():
    doc = DocumentSession("doc-s4", document_id="doc-s4", title="S4 Citation Report")
    p_intro = doc.insert_paragraph("Introduction paragraph about synthetic literature.",
                                   "Normal")["result"]["blockId"]
    p_methods = doc.insert_paragraph("Methods paragraph with a comment.", "Normal")["result"]["blockId"]
    p_results = doc.insert_paragraph("Results paragraph.", "Normal")["result"]["blockId"]
    doc.add_comment(p_methods, "Reviewer note: keep unchanged", "审阅者", "R")
    doc.set_header("S4 Citation Report Header")
    return doc, {"p_intro": p_intro, "p_methods": p_methods, "p_results": p_results}


def import_main_library(profile):
    lib = ReferenceSession("lib-j02-" + profile, profile=profile, library_id="lib-s4")
    ris = lib.import_ris(RIS_FIXTURE, source_name="synthetic-ris.txt")
    bib = lib.import_bibtex(BIBTEX_FIXTURE, source_name="synthetic-bib.bib")
    return lib, ris, bib


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_config_versions",
          CONTRACT_VERSION == "1.0.0" and REFERENCE_SCHEMA == "references.library.v1"
          and CITATION_PORT_SCHEMA == "references.citation_port.v1",
          {"contractVersion": CONTRACT_VERSION, "referenceSchema": REFERENCE_SCHEMA,
           "citationPortSchema": CITATION_PORT_SCHEMA})
    ev = ROOT / "docs/workstation/evidence/PACT-01/PACT-01-build-01/01-contract-overview.txt"
    expected = {}
    for line in ev.read_text(encoding="utf-8").splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and len(parts[0]) == 64:
            expected[parts[2].strip()] = parts[0]
    diffs = []
    for base in ["contracts", "tests/contracts"]:
        for p in sorted((ROOT / base).rglob("*")):
            if p.is_file() and "__pycache__" not in p.parts:
                rel = str(p.relative_to(ROOT))
                if expected.get(rel) != sha_file(p):
                    diffs.append(rel)
    check("B02_frozen_contracts_unchanged", len(expected) == 56 and not diffs,
          {"compared": len(expected), "diffs": diffs})
    pre = json.loads((ROOT / "docs/workstation/evidence/MOD-J/MOD-J-build-01/00-pre-state.json").read_text(encoding="utf-8"))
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
        "tools/document/run_document_tests.py",
        "tools/fileio/run_fileio_tests.py",
        "tools/image/run_image_tests.py",
        "tools/prism/run_prism_tests.py",
        "tools/slides/run_slides_tests.py",
        "tools/wps/run_wps_tests.py",
    }
    fix_guard_changed = []
    for fg_rel in sorted(fix_guard_scope):
        gp = ROOT / fg_rel
        pre_hash = pre.get("protectedTreeHashes", {}).get(fg_rel)
        if not gp.exists() or sha_file(gp) != pre_hash:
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
        if not ep.exists() or sha_file(ep) != pre_hash:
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
        differs = (not p.exists()) or sha_file(p) != h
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
    check("B03_protected_existing_files_unchanged",
          len(pre.get("protectedTreeHashes", {})) >= 1100 and not changed
          and ext_a04_required.issubset(set(ext_a04_changed))
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope),
          {"compared": len(pre.get("protectedTreeHashes", {})), "diffs": changed[:10],
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed)})
    ref_changed = [p for p, h in pre.get("referenceHashes", {}).items()
                   if not (ROOT / p).exists() or sha_file(ROOT / p) != h]
    check("B04_reference_fixtures_unchanged",
          len(pre.get("referenceHashes", {})) == 6 and not ref_changed,
          {"compared": len(pre.get("referenceHashes", {})), "diffs": ref_changed})

    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "openpyxl", "python-pptx",
                        "python-docx", "tkinter", "PyQt", "PySide", "kivy", "scipy", "numpy",
                        "subprocess", "Popen", "os.system", "sqlite3", "/Applications",
                        "Library/Containers", "read_text", "write_text"]
    bad_imports = []
    bad_tokens = []
    fs_hits = []
    for fp in sorted((ROOT / "editors/references").rglob("*.py")):
        text = fp.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top not in ("__future__", "copy", "hashlib", "json", "re", "typing"):
                        bad_imports.append((str(fp.relative_to(ROOT)), a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                if top not in ("__future__", "copy", "hashlib", "json", "re", "typing"):
                    bad_imports.append((str(fp.relative_to(ROOT)), node.module))
        for tok in forbidden_tokens:
            if tok in text:
                bad_tokens.append((str(fp.relative_to(ROOT)), tok))
        if re.search(r"(?<![A-Za-z0-9_])wx(?![A-Za-z0-9_])", text):
            bad_tokens.append((str(fp.relative_to(ROOT)), "wx"))
        if re.search(r"\bopen\s*\(|\bPath\s*\(|\bsqlite3\b", text):
            fs_hits.append(str(fp.relative_to(ROOT)))
        if re.search(r"\bdocument\._|\blibrary\._|\bdoc\._", text):
            fs_hits.append(str(fp.relative_to(ROOT)) + ":private-document-or-library-access")
    check("B05_references_editor_stdlib_only_no_fs_gui_peer_imports_no_private_access",
          not bad_imports and not bad_tokens and not fs_hits,
          {"badImports": bad_imports, "forbiddenTokens": bad_tokens, "fsOrPrivateHits": fs_hits})

    proc = subprocess.run(
        "ps -axo comm= | grep -Ei 'EndNote\\.app/Contents/MacOS/|Zotero\\.app/Contents/MacOS/|ImageJHelper|/soffice$|powerpnt|Microsoft PowerPoint|OnlyOffice|/Contents/MacOS/wpsoffice$' || true",
        shell=True, text=True, capture_output=True)
    check("B06_no_gui_reference_or_office_processes_started",
          proc.stdout.strip() == "", {"processes": proc.stdout.strip()})
    idx = subprocess.run("git diff --cached --name-only", shell=True, text=True,
                         capture_output=True, cwd=str(ROOT))
    check("B07_git_index_empty_no_staged_changes", idx.stdout.strip() == "",
          {"staged": idx.stdout.strip()})

    lib = ReferenceSession("err-ref", profile="endnote")
    doc, ids = build_document()
    port = CitationPort(lib, doc)
    # produce explicit ErrorResponses through public paths
    errors = [
        lib.get_entry("missing"),
        lib.merge_entries("missing", "also-missing"),
        lib.add_attachment("missing", kind="metadata", label="x"),
        lib.add_tag("missing", "x"),
        lib.delete_collection("col-missing"),
        port.insert_citation("missing"),
        port.locate_citation("missing"),
        port.set_citation_style("unknown-style"),
    ]
    # invalid import returns ok with explicit invalid report (not an error envelope)
    bad_import = lib.import_ris("TY  - JOUR\nTI  - no authors no year\nER  - \n",
                                source_name="invalid.txt")
    schema_ok = all(isinstance(e, dict) and e.get("ok") is False
                    and not vdef(schema, "ErrorResponse", e) for e in errors)
    check("B08_error_responses_schema_valid_for_public_error_paths",
          schema_ok and len(errors) == 8 and bad_import.get("ok") is True
          and bad_import["counts"] == {"records": 1, "imported": 0,
                                       "duplicates": 0, "invalid": 1}
          and {e["reason"] for e in bad_import["invalid"][0]["errors"]}
          == {"invalid_year", "missing_authors"},
          {"checked": len(errors), "schemaValid": schema_ok,
           "codes": [e.get("error", {}).get("code") for e in errors],
           "invalidImportCounts": bad_import.get("counts")})

    # B09: profiles share the single ReferenceSession implementation and citation port
    # exposes only public document methods; no duplicate storage implementation files.
    ref_files = sorted(p.name for p in (ROOT / "editors/references").glob("*.py"))
    no_sqlite_files = not any("sqlite" in p.read_text(encoding="utf-8").lower()
                              and ("connect(" in p.read_text(encoding="utf-8")
                                   or "sqlite3" in p.read_text(encoding="utf-8"))
                              for p in (ROOT / "editors/references").glob("*.py"))
    cd = capability_diff()
    check("B09_single_shared_implementation_and_public_port_only_composition",
          sorted(profile_ids()) == ["endnote", "zotero"]
          and cd["sharedInterfaces"]["sharedSessionImplementation"] == "editors/references/session.py ReferenceSession"
          and cd["sharedInterfaces"]["sharedPortImplementation"] == "editors/references/citation_port.py CitationPort"
          and no_sqlite_files
          and "session.py" in ref_files and "citation_port.py" in ref_files
          and "profiles.py" in ref_files and "styles.py" in ref_files
          and "ris.py" in ref_files and "bibtex.py" in ref_files,
          {"files": ref_files, "sharedInterfaces": cd["sharedInterfaces"],
           "noSqliteUsage": no_sqlite_files})


# =========================================================================
# C: profiles / capability differences / style unit checks / external unverified
# =========================================================================
def run_config(schema):
    cd = capability_diff()
    summary = cd["summary"]
    check("C01_two_profiles_share_interfaces_and_capability_diff_declared",
          sorted(PROFILES) == ["endnote", "zotero"]
          and PROFILES["endnote"]["defaultCitationStyle"] == "numeric"
          and PROFILES["zotero"]["defaultCitationStyle"] == "author-year"
          and all(p["supportedCitationStyles"] == ["numeric", "author-year"]
                  for p in PROFILES.values())
          and all(p["attachmentModes"] == ["metadata", "sandbox-ref"]
                  for p in PROFILES.values())
          and SHARED_INTERFACES["entryIdScheme"].startswith("ref-NNNN")
          and SHARED_INTERFACES["styles"] == ["numeric", "author-year"]
          and SHARED_INTERFACES["sharedSessionImplementation"] == "editors/references/session.py ReferenceSession"
          and summary["capabilities"] == 11 and summary["profiles"] == 2
          and summary["byStatus"] == {"supported": 7, "limited_degradation": 1,
                                      "unsupported": 2, "unverified_external": 1}
          and all(c.get("bothProfiles") is True for c in CAPABILITIES)
          and next(c for c in CAPABILITIES if c["id"] == "references.citation_port_document_gap")["status"] == "limited_degradation"
          and next(c for c in CAPABILITIES if c["id"] == "references.external_desktop_unverified")["status"] == "unverified_external"
          and next(c for c in CAPABILITIES if c["id"] == "references.native_library_migration")["status"] == "unsupported",
          {"profiles": {k: {"label": v["label"], "default": v["defaultCitationStyle"],
                            "native": v["nativeLibraryFormats"]} for k, v in PROFILES.items()},
           "summary": summary, "shared": SHARED_INTERFACES})

    page_cases = {
        "none": normalize_page_locator(None),
        "empty": normalize_page_locator(""),
        "single": normalize_page_locator("5"),
        "prefixed": normalize_page_locator("p. 5"),
        "range": normalize_page_locator("5-7"),
        "range_double": normalize_page_locator("5--7"),
        "range_en": normalize_page_locator("5–7"),
        "list": normalize_page_locator("12, 14"),
        "text": normalize_page_locator("Section 2"),
    }
    e1 = {"entryId": "ref-1", "family": "Smith", "year": "2020", "title": "Alpha",
          "authors": [{"family": "Smith", "given": "A", "literal": False}]}
    e2 = dict(e1, entryId="ref-2", title="Beta")
    e3 = {"entryId": "ref-3", "year": "2020", "title": "Gamma",
          "authors": [{"family": "Lee", "given": "B", "literal": False}]}
    e4 = {"entryId": "ref-4", "year": "2021", "title": "Delta",
          "authors": [{"family": "Smith", "given": "A", "literal": False}]}
    suffixes = disambiguate_author_year([e1, e2, e3, e4])
    check("C02_style_specs_page_rules_and_same_year_disambiguation_units",
          STYLE_IDS == ("numeric", "author-year")
          and set(STYLE_SPECS) == {"numeric", "author-year"}
          and page_cases == {"none": None, "empty": None, "single": "p. 5",
                             "prefixed": "p. 5", "range": "pp. 5-7",
                             "range_double": "pp. 5-7", "range_en": "pp. 5-7",
                             "list": "pp. 12, 14", "text": "p. Section 2"}
          and suffixes == {"ref-1": "a", "ref-2": "b", "ref-3": "", "ref-4": ""}
          and decode_latex("Caf\\'e {\\\"O}sterreich {\\c{c}}ava") == "Café Österreich çava",
          {"pageCases": page_cases, "suffixes": suffixes,
           "styleSpecs": {k: STYLE_SPECS[k]["label"] for k in STYLE_SPECS},
           "decode": decode_latex("Caf\\'e {\\\"O}sterreich {\\c{c}}ava")})

    ext = unverified_external_report()
    info = profile_info("zotero")
    check("C03_external_desktop_and_native_libraries_explicitly_unverified",
          ext["verified"] is False
          and "no EndNote/Zotero/Office/WPS/GUI launch" in ext["policy"]
          and "no user library/attachment/config read or write" in ext["policy"]
          and set(ext["profiles"]) == {"endnote", "zotero"}
          and all(ext["profiles"][p]["verified"] is False for p in ext["profiles"])
          and all(ext["profiles"][p]["reason"] ==
                  "headless_boundary_forbids_launching_gui_reference_software_or_reading_user_libraries"
                  for p in ext["profiles"])
          and ".enl" in ext["profiles"]["endnote"]["nativeLibraries"]
          and "zotero.sqlite" in ext["profiles"]["zotero"]["nativeLibraries"]
          and "not installed/downloaded/launched" in info["desktopSoftware"]
          and "not installed/downloaded/launched" in ext["softwareStatement"]
          and next(c for c in CAPABILITIES if c["id"] == "references.pdf_annotations")["status"] == "unsupported",
          {"report": ext, "zoteroProfile": info})


# =========================================================================
# J01: batch import (both profiles independently)
# =========================================================================
def run_j01(schema):
    for profile in PROFILE_ORDER:
        lib = ReferenceSession("lib-j01-" + profile, profile=profile, library_id="lib-j01")
        ris = lib.import_ris(RIS_FIXTURE, source_name="synthetic-ris.txt")
        entries = {e["entryId"]: e for e in lib.list_entries()}
        ris_ids = ris.get("importedEntryIds", [])
        e1 = entries.get(ris_ids[0]) if len(ris_ids) == 2 else None
        e2 = entries.get(ris_ids[1]) if len(ris_ids) == 2 else None
        authors1 = e1["authors"] if e1 else []
        check("J01_01_%s_ris_import_preserves_authors_order_fields_and_identifiers" % profile,
              ris.get("ok") and ris.get("profile") == profile
              and ris.get("format") == "ris"
              and ris.get("counts") == {"records": 4, "imported": 2,
                                        "duplicates": 1, "invalid": 1}
              and ris_ids == ["ref-0001", "ref-0002"]
              and e1 is not None and e2 is not None
              and e1["title"] == "中文标题与 English Title"
              and e1["year"] == "2020" and e1["entryType"] == "article-journal"
              and [a["family"] for a in authors1] == ["Smith", "张三", "World Health Organization"]
              and [bool(a["literal"]) for a in authors1] == [False, True, True]
              and authors1[0]["given"] == "John"
              and e1["containerTitle"] == "Journal of Synthetic Tests"
              and e1["volume"] == "12" and e1["issue"] == "3" and e1["pages"] == "45-60"
              and e1["identifiers"].get("DOI") == "10.1000/ris.2020.001"
              and e1["identifiers"].get("PMID") == "12345678"
              and e1["keywords"] == ["synthetic", "中文"]
              and e1["abstract"] == "First line of abstract continued line"
              and e2["title"] == "合成公共卫生指南" and e2["year"] == "2021"
              and e2["entryType"] == "book"
              and [a["family"] for a in e2["authors"]] == ["中国疾病预防控制中心"]
              and e2["authors"][0]["literal"] is True
              and e2["publisher"] == "实验档案出版社" and e2["place"] == "北京"
              and e2["identifiers"].get("ISBN") == "978-7-0000-0001-1"
              and e2["identifiers"].get("URL") == "https://example.invalid/guide",
              {"risReport": {k: ris.get(k) for k in ("counts", "importedEntryIds",
                                                     "duplicates", "invalid")},
               "entries": [entry_summary(e) for e in entries.values()]})

        dup = ris.get("duplicates") or []
        inv = ris.get("invalid") or []
        batch = lib.import_batches.get(ris.get("batchId")) or {}
        ris2 = lib.import_ris(RIS_FIXTURE, source_name="synthetic-ris-again.txt")
        check("J01_02_%s_ris_duplicates_invalid_explicit_and_reimport_dedup" % profile,
              len(dup) == 1 and dup[0]["reason"] == "duplicate_match"
              and dup[0]["matchedEntryIds"] == ["ref-0001"]
              and dup[0]["recordIndex"] == 3 and dup[0]["action"] == "skipped"
              and any(k.startswith("doi:") for k in dup[0]["matchKeys"])
              and any(k.startswith("title-year-author:") for k in dup[0]["matchKeys"])
              and "10.1000/RIS.2020.001" in dup[0]["identifiers"].get("DOI", "")
              and len(inv) == 1 and inv[0]["recordIndex"] == 4
              and sorted(x["reason"] for x in inv[0]["errors"]) == ["invalid_year", "missing_authors"]
              and batch.get("importedCount") == 2 and batch.get("duplicateCount") == 1
              and batch.get("invalidCount") == 1 and len(batch.get("importedEntryIds", [])) == 2
              and ris2.get("ok") and ris2.get("counts") == {"records": 4, "imported": 0,
                                                            "duplicates": 3, "invalid": 1}
              and ris2.get("duplicates") and all(d["action"] == "skipped" for d in ris2["duplicates"])
              and len(lib.list_entries()) == 2 and len(lib.import_batches) == 2,
              {"duplicates": dup, "invalid": inv, "reimportCounts": ris2.get("counts")})

        bib = lib.import_bibtex(BIBTEX_FIXTURE, source_name="synthetic-bib.bib")
        all_entries = {e["entryId"]: e for e in lib.list_entries()}
        bib_ids = bib.get("importedEntryIds", [])
        b1 = all_entries.get(bib_ids[0]) if len(bib_ids) == 3 else None
        b2 = all_entries.get(bib_ids[1]) if len(bib_ids) == 3 else None
        b3 = all_entries.get(bib_ids[2]) if len(bib_ids) == 3 else None
        check("J01_03_%s_bibtex_import_braces_accents_institutional_cjk_and_identifiers" % profile,
              bib.get("ok") and bib.get("profile") == profile and bib.get("format") == "bibtex"
              and bib.get("counts") == {"records": 5, "imported": 3,
                                        "duplicates": 0, "invalid": 2}
              and bib_ids == ["ref-0003", "ref-0004", "ref-0005"]
              and b1 is not None and b2 is not None and b3 is not None
              and b1["title"] == "A Study of Café and Österreich and çava"
              and b1["year"] == "2020" and b1["entryType"] == "article-journal"
              and [a["family"] for a in b1["authors"]] == ["Smith", "张三", "World Health Organization"]
              and [bool(a["literal"]) for a in b1["authors"]] == [False, True, True]
              and b1["containerTitle"] == "Journal of Synthetic Tests"
              and b1["volume"] == "12" and b1["issue"] == "3" and b1["pages"] == "45-60"
              and b1["identifiers"].get("DOI") == "10.1000/bib.2020.002"
              and b1["identifiers"].get("ISSN") == "1234-5678"
              and b1["keywords"] == ["synthetic", "中文"]
              and b2["title"] == "Braces and Escapes: & 100% _ test"
              and b2["entryType"] == "conference-paper"
              and [a["family"] for a in b2["authors"]] == ["Lee", "王小明"]
              and [bool(a["literal"]) for a in b2["authors"]] == [False, True]
              and b2["containerTitle"] == "Proceedings of Synthetic Conf"
              and b2["pages"] == "1-10"
              and b2["identifiers"].get("ISBN") == "978-1-0000-0002-2"
              and b2["identifiers"].get("URL") == "https://example.invalid/lee"
              and b3["title"] == "Institutional Author Book" and b3["entryType"] == "book"
              and [a["family"] for a in b3["authors"]] == ["World Health Organization"]
              and b3["authors"][0]["literal"] is True and b3["year"] == "2022"
              and b3["publisher"] == "WHO Press" and b3["place"] == "Geneva"
              and b3["identifiers"].get("ISBN") == "978-92-4-000000-0",
              {"bibReport": {k: bib.get(k) for k in ("counts", "importedEntryIds",
                                                     "duplicates", "invalid")},
               "entries": [entry_summary(x) for x in (b1, b2, b3) if x]})

        invalid_bib = bib.get("invalid") or []
        e3 = all_entries.get("ref-0003") or {}
        e4 = all_entries.get("ref-0004") or {}
        e5 = all_entries.get("ref-0005") or {}
        check("J01_04_%s_bibtex_invalid_report_and_source_provenance_traceable" % profile,
              len(invalid_bib) == 2
              and {x["recordKey"] for x in invalid_bib} == {"badmissingtitle", "badyear"}
              and any(x["recordKey"] == "badmissingtitle"
                      and any(err["reason"] == "missing_title" for err in x["errors"])
                      for x in invalid_bib)
              and any(x["recordKey"] == "badyear"
                      and any(err["reason"] == "invalid_year" for err in x["errors"])
                      for x in invalid_bib)
              and len(lib.import_batches) == 3
              and e3.get("source", {}).get("batchId") == bib.get("batchId")
              and e3["source"].get("format") == "bibtex"
              and e3["source"].get("sourceName") == "synthetic-bib.bib"
              and e3["source"].get("recordIndex") == 1
              and e3["source"].get("recordKey") == "smith2020bib"
              and len(e3["source"].get("recordSha256", "")) == 64
              and e4["source"].get("recordIndex") == 2 and e4["source"].get("recordKey") == "lee2021"
              and e5["source"].get("recordIndex") == 3 and e5["source"].get("recordKey") == "official2022"
              and e1["source"].get("batchId") == ris.get("batchId")
              and e1["source"].get("sourceName") == "synthetic-ris.txt"
              and e1["source"].get("format") == "ris"
              and e1["source"].get("recordIndex") == 1
              and len(e1["source"].get("recordSha256", "")) == 64,
              {"invalidBib": invalid_bib,
               "batches": {k: {"recordCount": v["recordCount"],
                               "imported": v["importedCount"],
                               "duplicates": v["duplicateCount"],
                               "invalid": v["invalidCount"]}
                           for k, v in lib.import_batches.items()},
               "sources": {"ref-0001": e1.get("source"), "ref-0003": e3.get("source"),
                           "ref-0004": e4.get("source"), "ref-0005": e5.get("source")}})

        EXTRAS["j01"][profile] = {
            "profile": profile,
            "ris": {"batchId": ris.get("batchId"), "counts": ris.get("counts"),
                    "importedEntryIds": ris_ids, "duplicates": dup, "invalid": inv,
                    "reimportCounts": ris2.get("counts")},
            "bibtex": {"batchId": bib.get("batchId"), "counts": bib.get("counts"),
                       "importedEntryIds": bib_ids, "invalid": invalid_bib},
            "entries": [entry_summary(e) for e in lib.list_entries()],
            "batches": lib.import_batches,
        }


# =========================================================================
# J02: in-text citations, bidirectional locate, reorder, style switch, isolation
# =========================================================================
def run_j02(schema, workdir: Path):
    for profile in PROFILE_ORDER:
        lib, ris, bib = import_main_library(profile)
        doc, blocks = build_document()
        p_intro, p_methods, p_results = blocks["p_intro"], blocks["p_methods"], blocks["p_results"]
        # synthetic sandbox attachment file (test layer only; editor never reads/copies it)
        sandbox_dir = workdir / ("attachments-" + profile)
        sandbox_dir.mkdir(parents=True, exist_ok=True)
        att_file = sandbox_dir / "ris-paper.pdf"
        att_file.write_bytes(b"synthetic attachment bytes for " + profile.encode())
        att_file_sha = sha_file(att_file)
        att_res1 = lib.add_attachment("ref-0001", kind="metadata", label="RIS paper metadata",
                                      filename="ris-paper.pdf", mediaType="application/pdf",
                                      sizeBytes=1234, sha256="a" * 64)
        sandbox_ref_j02 = "sandbox/attachments/ris-paper.pdf"
        att_res2 = lib.add_attachment("ref-0001", kind="sandbox-ref", label="RIS paper sandbox",
                                      filename="ris-paper.pdf", sandboxRef=sandbox_ref_j02,
                                      mediaType="application/pdf", sizeBytes=att_file.stat().st_size,
                                      sha256=att_file_sha)
        col_primary = lib.create_collection("Primary Group")
        col_temp = lib.create_collection("Temp Group")
        add_c1 = lib.add_to_collection(col_primary["collectionId"], "ref-0001")
        add_c2 = lib.add_to_collection(col_primary["collectionId"], "ref-0003")
        add_temp = lib.add_to_collection(col_temp["collectionId"], "ref-0001")
        tag_add = lib.add_tag("ref-0001", "clinical")
        del_temp = lib.delete_collection(col_temp["collectionId"])
        search_cafe = lib.search_entries("Café")
        search_col = lib.search_entries("", collection_id=col_primary["collectionId"])
        tag_entries = lib.entries_with_tag("clinical")
        port = CitationPort(lib, doc)
        default_style = port.style
        set_numeric = port.set_citation_style("numeric")
        check("J02_01_%s_collections_tags_attachments_metadata_sandbox_refs_and_default_style" % profile,
              default_style == profile_info(profile)["defaultCitationStyle"]
              and (default_style == "numeric" if profile == "endnote" else default_style == "author-year")
              and att_res1.get("ok") and att_res2.get("ok")
              and att_res1["attachment"]["attachmentId"] == "att-0001"
              and att_res2["attachment"]["attachmentId"] == "att-0002"
              and att_res2["attachment"]["kind"] == "sandbox-ref"
              and att_res2["attachment"]["sandboxRef"] == sandbox_ref_j02
              and att_res2["attachment"]["sha256"] == att_file_sha
              and col_primary.get("ok") and add_c1.get("ok") and add_c2.get("ok")
              and tag_add.get("ok") and del_temp.get("ok")
              and len(lib.attachments_for("ref-0001")) == 2
              and lib.attachments_for("ref-0001")[0]["kind"] == "metadata"
              and lib.attachments_for("ref-0001")[0]["filename"] == "ris-paper.pdf"
              and lib.attachments_for("ref-0001")[0]["sha256"] == "a" * 64
              and lib.attachments_for("ref-0001")[1]["sha256"] == att_file_sha
              and [e["entryId"] for e in lib.entries_in_collection(col_primary["collectionId"])]
              == ["ref-0001", "ref-0003"]
              and [e["entryId"] for e in search_cafe] == ["ref-0003"]
              and [e["entryId"] for e in search_col] == ["ref-0001", "ref-0003"]
              and [e["entryId"] for e in tag_entries] == ["ref-0001"]
              and lib.resolve_entry_id("ref-0001") == "ref-0001"
              and len(lib.list_entries()) == 5
              and sha_file(att_file) == att_file_sha
              and set_numeric.get("ok") and port.style == "numeric",
              {"profile": profile, "defaultStyle": default_style, "portStyle": port.style,
               "attachments": lib.attachments_for("ref-0001"),
               "collectionEntries": [e["entryId"] for e in search_col],
               "searchCafe": [e["entryId"] for e in search_cafe],
               "attachmentFileSha": att_file_sha})

        # numeric citations in document order: ref-0001, ref-0002, ref-0003, ref-0004
        undo_before = len(doc.undo_stack)
        c1 = port.insert_citation("ref-0001", page="5", after_block_id=p_intro)
        c2 = port.insert_citation("ref-0002", page="12", after_block_id=p_methods)
        c3 = port.insert_citation("ref-0003", page="5-7", after_block_id=p_results)
        c3_block = c3.get("anchor", {}).get("blockId")
        c4 = port.insert_citation("ref-0004", page="9", after_block_id=c3_block)
        cid = {"c1": c1.get("anchor", {}).get("citationId"),
               "c2": c2.get("anchor", {}).get("citationId"),
               "c3": c3.get("anchor", {}).get("citationId"),
               "c4": c4.get("anchor", {}).get("citationId")}
        cites = {c["citationId"]: c for c in port.citations()}
        bib_entries = port.bibliography_entries()
        para_order = doc.paragraph_order()
        texts_by_id = {p["id"]: p["text"] for p in para_order}
        check("J02_02_%s_numeric_citations_pages_numbers_anchors_and_document_display" % profile,
              all(x.get("ok") for x in (c1, c2, c3, c4))
              and len(cites) == 4
              and cites[cid["c1"]]["entryId"] == "ref-0001" and cites[cid["c1"]]["page"] == "5"
              and cites[cid["c1"]]["pageLabel"] == "p. 5"
              and cites[cid["c1"]]["position"] == 1 and cites[cid["c1"]]["number"] == 1
              and cites[cid["c1"]]["displayText"] == "[1, p. 5]"
              and cites[cid["c2"]]["entryId"] == "ref-0002" and cites[cid["c2"]]["page"] == "12"
              and cites[cid["c2"]]["pageLabel"] == "p. 12"
              and cites[cid["c2"]]["position"] == 2 and cites[cid["c2"]]["number"] == 2
              and cites[cid["c2"]]["displayText"] == "[2, p. 12]"
              and cites[cid["c3"]]["entryId"] == "ref-0003" and cites[cid["c3"]]["page"] == "5-7"
              and cites[cid["c3"]]["pageLabel"] == "pp. 5-7"
              and cites[cid["c3"]]["position"] == 3 and cites[cid["c3"]]["number"] == 3
              and cites[cid["c3"]]["displayText"] == "[3, pp. 5-7]"
              and cites[cid["c4"]]["entryId"] == "ref-0004" and cites[cid["c4"]]["page"] == "9"
              and cites[cid["c4"]]["pageLabel"] == "p. 9"
              and cites[cid["c4"]]["position"] == 4 and cites[cid["c4"]]["number"] == 4
              and cites[cid["c4"]]["displayText"] == "[4, p. 9]"
              and all(cites[k]["blockId"] in texts_by_id for k in cites)
              and texts_by_id[p_intro] == "Introduction paragraph about synthetic literature."
              and texts_by_id[p_methods] == "Methods paragraph with a comment."
              and texts_by_id[p_results] == "Results paragraph."
              and texts_by_id[cites[cid["c1"]]["blockId"]] == "[1, p. 5]"
              and texts_by_id[cites[cid["c2"]]["blockId"]] == "[2, p. 12]"
              and texts_by_id[cites[cid["c3"]]["blockId"]] == "[3, pp. 5-7]"
              and texts_by_id[cites[cid["c4"]]["blockId"]] == "[4, p. 9]"
              and [b["entryId"] for b in bib_entries] == ["ref-0001", "ref-0002",
                                                          "ref-0003", "ref-0004"]
              and [b["number"] for b in bib_entries] == [1, 2, 3, 4]
              and all(b["text"].startswith("[%d] " % b["number"]) for b in bib_entries)
              and "10.1000/ris.2020.001" in bib_entries[0]["text"]
              and "https://example.invalid/guide" in bib_entries[1]["text"]
              and "10.1000/bib.2020.002" in bib_entries[2]["text"]
              and "https://example.invalid/lee" in bib_entries[3]["text"]
              and len(doc.undo_stack) == undo_before + 4,
              {"citationIds": cid, "citations": [cites[k] for k in cites],
               "bibliography": [{"entryId": b["entryId"], "number": b["number"],
                                 "text": b["text"]} for b in bib_entries],
               "documentTexts": [(p["id"], p["text"]) for p in para_order],
               "undoStackBeforeAfter": [undo_before, len(doc.undo_stack)]})

        # bidirectional locate: citation -> entry -> attachments; entry -> citations
        loc_c1 = port.locate_citation(cid["c1"])
        loc_e1 = port.locate_entry("ref-0001")
        loc_e2 = port.locate_entry("ref-0002")
        check("J02_03_%s_bidirectional_locate_citation_entry_attachments_and_bibliography" % profile,
              loc_c1.get("ok") and loc_c1["citationId"] == cid["c1"]
              and loc_c1["entryId"] == "ref-0001" and loc_c1["resolvedEntryId"] == "ref-0001"
              and loc_c1["redirected"] is False and loc_c1["blockId"] == cites[cid["c1"]]["blockId"]
              and loc_c1["page"] == "5" and loc_c1["pageLabel"] == "p. 5"
              and loc_c1["position"] == 1 and loc_c1["number"] == 1
              and loc_c1["displayText"] == "[1, p. 5]"
              and loc_c1["entry"]["title"] == "中文标题与 English Title"
              and [a["family"] for a in loc_c1["entry"]["authors"]]
              == ["Smith", "张三", "World Health Organization"]
              and len(loc_c1["attachments"]) == 2
              and loc_c1["attachments"][0]["attachmentId"] == "att-0001"
              and loc_c1["attachments"][1]["attachmentId"] == "att-0002"
              and loc_c1["bibliographyItem"]["entryId"] == "ref-0001"
              and loc_c1["bibliographyItem"]["number"] == 1
              and loc_c1["bibliographyItem"]["text"] == bib_entries[0]["text"]
              and loc_e1.get("ok") and loc_e1["entry"]["entryId"] == "ref-0001"
              and [c["citationId"] for c in loc_e1["citations"]] == [cid["c1"]]
              and loc_e1["citations"][0]["blockId"] == loc_c1["blockId"]
              and loc_e1["citations"][0]["textInDocument"] == "[1, p. 5]"
              and len(loc_e1["attachments"]) == 2
              and loc_e1["tags"] == ["clinical"]
              and col_primary["collectionId"] in loc_e1["collectionIds"]
              and loc_e2.get("ok")
              and [c["citationId"] for c in loc_e2["citations"]] == [cid["c2"]]
              and loc_e2["entry"]["title"] == "合成公共卫生指南"
              and len(loc_e2["attachments"]) == 0,
              {"locateCitation": {k: loc_c1.get(k) for k in
                                  ("citationId", "blockId", "entryId", "page", "pageLabel",
                                   "position", "number", "displayText", "attachments")},
               "locateEntry": {k: loc_e1.get(k) for k in
                               ("requestedId", "resolvedId", "citations", "attachments",
                                "collectionIds", "tags")}})

        # reorder c4 to right after p_intro: numeric numbers/display texts renumber
        moved = port.move_citation(cid["c4"], p_intro)
        cites2 = {c["citationId"]: c for c in port.citations()}
        bib2 = port.bibliography_entries()
        para_order2 = doc.paragraph_order()
        texts2 = {p["id"]: p["text"] for p in para_order2}
        check("J02_04_%s_move_citation_renumbers_citations_and_bibliography" % profile,
              moved.get("ok") and moved.get("movedCitation", {}).get("citationId") == cid["c4"]
              and [c["citationId"] for c in port.citations()]
              == [cid["c4"], cid["c1"], cid["c2"], cid["c3"]]
              and [cites2[k]["position"] for k in (cid["c4"], cid["c1"], cid["c2"], cid["c3"])]
              == [1, 2, 3, 4]
              and [cites2[k]["number"] for k in (cid["c4"], cid["c1"], cid["c2"], cid["c3"])]
              == [1, 2, 3, 4]
              and cites2[cid["c4"]]["displayText"] == "[1, p. 9]"
              and cites2[cid["c1"]]["displayText"] == "[2, p. 5]"
              and cites2[cid["c2"]]["displayText"] == "[3, p. 12]"
              and cites2[cid["c3"]]["displayText"] == "[4, pp. 5-7]"
              and [b["entryId"] for b in bib2] == ["ref-0004", "ref-0001", "ref-0002", "ref-0003"]
              and [b["number"] for b in bib2] == [1, 2, 3, 4]
              and texts2[p_intro] == "Introduction paragraph about synthetic literature."
              and texts2[cites2[cid["c4"]]["blockId"]] == "[1, p. 9]"
              and texts2[cites2[cid["c1"]]["blockId"]] == "[2, p. 5]"
              and texts2[cites2[cid["c2"]]["blockId"]] == "[3, p. 12]"
              and texts2[cites2[cid["c3"]]["blockId"]] == "[4, pp. 5-7]"
              and para_order2[0]["id"] == p_intro
              and para_order2[1]["text"] == "[1, p. 9]"
              and para_order2[2]["text"] == "[2, p. 5]"
              and para_order2[3]["id"] == p_methods,
              {"order": [c["citationId"] for c in port.citations()],
               "citations": [cites2[k] for k in (cid["c4"], cid["c1"], cid["c2"], cid["c3"])],
               "bibliography": [{"entryId": b["entryId"], "number": b["number"]}
                                for b in bib2],
               "documentTexts": [(p["id"], p["text"]) for p in para_order2]})

        # capture before style switch for isolation checks
        lib_before_style = lib.snapshot_json()
        entries_before = copy.deepcopy({eid: e for eid, e in lib.entries.items()})
        attachments_before = copy.deepcopy(lib.attachments)
        collections_before = copy.deepcopy(lib.collections)
        comments_before = copy.deepcopy(doc.comments)
        header_before = copy.deepcopy(doc.header)
        prose_before = {p: doc.paragraph_text(p) for p in (p_intro, p_methods, p_results)}
        block_ids_before = {p["id"] for p in para_order2}
        doc_block_count_before = len(para_order2)
        bib_texts_before = port.bibliography_texts()
        style_res = port.set_citation_style("author-year")
        cites3 = {c["citationId"]: c for c in port.citations()}
        bib3 = port.bibliography_entries()
        doc_order3 = doc.paragraph_order()
        doc_texts3 = {p["id"]: p["text"] for p in doc_order3}
        check("J02_05_%s_style_switch_author_year_disambiguation_sort_and_pages" % profile,
              style_res.get("ok") and style_res.get("previousStyle") == "numeric"
              and style_res.get("style") == "author-year" and port.style == "author-year"
              and cites3[cid["c4"]]["displayText"] == "(Lee & 王小明, 2021, p. 9)"
              and cites3[cid["c1"]]["displayText"] == "(Smith et al., 2020b, p. 5)"
              and cites3[cid["c2"]]["displayText"] == "(中国疾病预防控制中心, 2021, p. 12)"
              and cites3[cid["c3"]]["displayText"] == "(Smith et al., 2020a, pp. 5-7)"
              and cites3[cid["c1"]]["suffix"] == "b" and cites3[cid["c3"]]["suffix"] == "a"
              and cites3[cid["c2"]]["suffix"] == "" and cites3[cid["c4"]]["suffix"] == ""
              and [b["entryId"] for b in bib3] == ["ref-0004", "ref-0003", "ref-0001", "ref-0002"]
              and [b["yearLabel"] for b in bib3] == ["2021", "2020a", "2020b", "2021"]
              and [b["suffix"] for b in bib3] == ["", "a", "b", ""]
              and all(b["number"] is None for b in bib3)
              and [b["position"] for b in bib3] == [1, 2, 3, 4]
              and "(2020a)" in bib3[1]["text"] and "(2020b)" in bib3[2]["text"]
              and "Smith, J., 张三, & World Health Organization" in bib3[1]["text"]
              and "Lee, A., & 王小明" in bib3[0]["text"]
              and "中国疾病预防控制中心" in bib3[3]["text"]
              and set(style_res.get("changedCitationIds") or [])
              == {cid["c1"], cid["c2"], cid["c3"], cid["c4"]}
              and [doc_texts3[cites3[k]["blockId"]] for k in
                   (cid["c4"], cid["c1"], cid["c2"], cid["c3"])]
              == ["(Lee & 王小明, 2021, p. 9)", "(Smith et al., 2020b, p. 5)",
                  "(中国疾病预防控制中心, 2021, p. 12)", "(Smith et al., 2020a, pp. 5-7)"]
              and port.bibliography_texts() != bib_texts_before
              and len(doc_order3) == doc_block_count_before,
              {"styleResult": {k: style_res.get(k) for k in
                               ("ok", "previousStyle", "style", "changedCitationIds")},
               "citations": [cites3[k] for k in (cid["c4"], cid["c1"], cid["c2"], cid["c3"])],
               "bibliography": [{"entryId": b["entryId"], "yearLabel": b["yearLabel"],
                                 "suffix": b["suffix"], "text": b["text"]} for b in bib3]})

        lib_after_style = lib.snapshot_json()
        check("J02_06_%s_style_switch_isolated_metadata_attachments_comments_unchanged" % profile,
              lib_after_style == lib_before_style
              and {eid: e for eid, e in lib.entries.items()} == entries_before
              and lib.attachments == attachments_before
              and lib.collections == collections_before
              and doc.comments == comments_before
              and doc.header == header_before
              and dict(doc.header) == dict(header_before)
              and all(doc.paragraph_text(p) == prose_before[p] for p in (p_intro, p_methods, p_results))
              and sha_file(att_file) == att_file_sha
              and lib.library_version == ReferenceSession.from_snapshot(
                  json.loads(lib_before_style)).library_version
              and len(lib.attachments_for("ref-0001")) == 2
              and all(b["text"] != "" for b in bib3),
              {"librarySnapshotUnchanged": lib_after_style == lib_before_style,
               "entriesUnchanged": {eid: e for eid, e in lib.entries.items()} == entries_before,
               "attachmentsUnchanged": lib.attachments == attachments_before,
               "commentsUnchanged": doc.comments == comments_before,
               "headerUnchanged": doc.header == header_before,
               "attachmentFileUnchanged": sha_file(att_file) == att_file_sha})

        prose_ids3 = {p["id"] for p in doc_order3
                      if p["id"] in (p_intro, p_methods, p_results)}
        citation_blocks3 = {c["blockId"] for c in cites3.values()}
        check("J02_07_%s_reflow_changes_only_citation_blocks_prose_and_comments_intact" % profile,
              prose_ids3 == {p_intro, p_methods, p_results}
              and len(doc_order3) == 7
              and set(doc_order3[i]["id"] for i in (0, 3, 5)) == {p_intro, p_methods, p_results}
              and len(block_ids_before - {p["id"] for p in doc_order3}) >= 4
              and citation_blocks3.issubset({p["id"] for p in doc_order3})
              and all(doc.paragraph_text(bid) == cites3[cid[k]]["displayText"]
                      for k, bid in (("c4", cites3[cid["c4"]]["blockId"]),
                                     ("c1", cites3[cid["c1"]]["blockId"]),
                                     ("c2", cites3[cid["c2"]]["blockId"]),
                                     ("c3", cites3[cid["c3"]]["blockId"])))
              and doc.comments[0]["targetBlockId"] == p_methods
              and doc.comments[0]["text"] == "Reviewer note: keep unchanged"
              and doc.comments[0]["author"] == "审阅者",
              {"documentBlocks": [(p["id"], p["text"]) for p in doc_order3],
               "comments": doc.comments})

        # snapshot reopen: library + MOD-F document snapshot + citation port snapshot
        lib_snap = lib.to_snapshot()
        doc_snap = doc.to_snapshot()
        port_snap = port.snapshot()
        lib_re = ReferenceSession.from_snapshot(lib_snap, session_id="lib-j02-reopen-" + profile)
        doc_re = DocumentSession.from_snapshot(doc_snap, session_id="doc-s4-reopen-" + profile)
        port_re = CitationPort.from_snapshot(lib_re, doc_re, port_snap,
                                             session_id="port-j02-reopen-" + profile)
        re_l_c1 = port_re.locate_citation(cid["c1"])
        re_l_e1 = port_re.locate_entry("ref-0001")
        re_order = doc_re.paragraph_order()
        reopen_style_before = port_re.style
        reopen_bib_before = port_re.bibliography_texts()
        reopen_displays_before = [c["displayText"] for c in port_re.citations()]
        reopen_doc_texts_before = [p["text"] for p in re_order]
        style_back = port_re.set_citation_style("numeric")
        re_cites = {c["citationId"]: c for c in port_re.citations()}
        re_bib = port_re.bibliography_entries()
        check("J02_08_%s_snapshot_reopen_s4_path_traceable_and_style_switchable" % profile,
              reopen_style_before == "author-year"
              and reopen_bib_before == port.bibliography_texts()
              and reopen_displays_before == [c["displayText"] for c in port.citations()]
              and reopen_doc_texts_before == [p["text"] for p in doc_order3]
              and re_l_c1.get("ok") and re_l_c1["entryId"] == "ref-0001"
              and re_l_c1["displayText"] == "(Smith et al., 2020b, p. 5)"
              and len(re_l_c1["attachments"]) == 2
              and re_l_c1["bibliographyItem"]["entryId"] == "ref-0001"
              and re_l_e1.get("ok") and [c["citationId"] for c in re_l_e1["citations"]] == [cid["c1"]]
              and len(re_l_e1["attachments"]) == 2
              and style_back.get("ok") and style_back["style"] == "numeric"
              and re_cites[cid["c4"]]["displayText"] == "[1, p. 9]"
              and re_cites[cid["c1"]]["displayText"] == "[2, p. 5]"
              and re_cites[cid["c2"]]["displayText"] == "[3, p. 12]"
              and re_cites[cid["c3"]]["displayText"] == "[4, pp. 5-7]"
              and [b["entryId"] for b in re_bib] == ["ref-0004", "ref-0001", "ref-0002", "ref-0003"]
              and doc_re.paragraph_order()[0]["id"] == p_intro
              and doc_re.paragraph_order()[3]["id"] == p_methods,
              {"reopenStyle": reopen_style_before, "reopenTexts": reopen_doc_texts_before,
               "locateAfterReopen": {k: re_l_c1.get(k) for k in
                                     ("citationId", "entryId", "resolvedEntryId",
                                      "displayText", "pageLabel", "position", "number")},
               "styleBack": {k: style_back.get(k) for k in ("ok", "style", "previousStyle")},
               "numericAgain": [re_cites[k]["displayText"]
                                for k in (cid["c4"], cid["c1"], cid["c2"], cid["c3"])]})

        EXTRAS["j02"][profile] = {
            "profile": profile, "defaultStyle": default_style, "citationIds": cid,
            "documentBlocks": blocks,
            "attachments": lib.attachments_for("ref-0001"),
            "collections": {"primary": col_primary["collectionId"],
                            "entries": [e["entryId"] for e in search_col]},
            "numeric": {"citations": [cites[k] for k in cites],
                        "bibliography": [{"entryId": b["entryId"], "number": b["number"],
                                          "text": b["text"]} for b in bib_entries]},
            "movedNumeric": {"citations": [cites2[k] for k in (cid["c4"], cid["c1"],
                                                               cid["c2"], cid["c3"])],
                             "bibliography": [{"entryId": b["entryId"], "number": b["number"]}
                                              for b in bib2]},
            "authorYear": {"styleResult": {k: style_res.get(k) for k in
                                           ("ok", "previousStyle", "style",
                                            "changedCitationIds")},
                           "citations": [cites3[k] for k in (cid["c4"], cid["c1"],
                                                              cid["c2"], cid["c3"])],
                           "bibliography": [{"entryId": b["entryId"],
                                             "yearLabel": b["yearLabel"],
                                             "suffix": b["suffix"], "text": b["text"]}
                                            for b in bib3]},
            "isolation": {"librarySnapshotUnchanged": lib_after_style == lib_before_style,
                          "attachmentsUnchanged": lib.attachments == attachments_before,
                          "commentsUnchanged": doc.comments == comments_before,
                          "attachmentFileUnchanged": sha_file(att_file) == att_file_sha},
            "documentAfterStyle": [(p["id"], p["text"]) for p in doc_order3],
            "reopen": {"style": port_re.style,
                       "citations": [{"citationId": c["citationId"],
                                      "displayText": c["displayText"]}
                                     for c in port_re.citations()],
                       "docTexts": [p["text"] for p in re_order]},
        }


# =========================================================================
# J03: duplicate merge / alias redirect / undo (both profiles independently)
# =========================================================================
def run_j03(schema, workdir: Path):
    for profile in PROFILE_ORDER:
        lib = ReferenceSession("lib-j03-" + profile, profile=profile, library_id="lib-dup")
        r1 = lib.import_ris(DUP_RIS, source_name="duplicate-ris.txt")
        r2 = lib.import_bibtex(DUP_BIB, source_name="duplicate-bib.bib", on_duplicate="import")
        dup_report = r2.get("duplicates") or []
        find_before = lib.find_duplicates()
        # attachments: 1 on primary, 2 on duplicate (sandbox-ref + metadata)
        sandbox_dir = workdir / ("dup-attachments-" + profile)
        sandbox_dir.mkdir(parents=True, exist_ok=True)
        dup_file = sandbox_dir / "dup-b.pdf"
        dup_file.write_bytes(b"synthetic duplicate attachment " + profile.encode())
        dup_file_sha = sha_file(dup_file)
        att1 = lib.add_attachment("ref-0001", kind="metadata", label="primary.pdf",
                                  filename="primary.pdf", mediaType="application/pdf",
                                  sizeBytes=321, sha256="1" * 64)
        sandbox_ref_j03 = "sandbox/duplicates/dup-b.pdf"
        att2 = lib.add_attachment("ref-0002", kind="sandbox-ref", label="duplicate sandbox",
                                  filename="dup-b.pdf", sandboxRef=sandbox_ref_j03,
                                  mediaType="application/pdf", sizeBytes=dup_file.stat().st_size,
                                  sha256=dup_file_sha)
        att3 = lib.add_attachment("ref-0002", kind="metadata", label="duplicate-extra.png",
                                  filename="duplicate-extra.png", mediaType="image/png",
                                  sizeBytes=654, sha256="3" * 64)
        col_dup = lib.create_collection("Duplicates")
        col_second = lib.create_collection("Secondary")
        lib.add_to_collection(col_dup["collectionId"], "ref-0001")
        lib.add_to_collection(col_dup["collectionId"], "ref-0002")
        lib.add_to_collection(col_second["collectionId"], "ref-0002")
        lib.add_tag("ref-0001", "tag-primary")
        lib.add_tag("ref-0002", "tag-duplicate")
        attachments_before = copy.deepcopy(lib.attachments)
        att_ids_before = set(lib.attachments)

        doc, blocks = build_document()
        p_intro, p_methods = blocks["p_intro"], blocks["p_methods"]
        port = CitationPort(lib, doc)
        default_style = port.style
        cA = port.insert_citation("ref-0001", page="10", after_block_id=p_intro)
        cB = port.insert_citation("ref-0002", page="15", after_block_id=p_methods)
        cid_a = cA["anchor"]["citationId"]
        cid_b = cB["anchor"]["citationId"]
        if default_style == "numeric":
            before_displays = {cid_a: "[1, p. 10]", cid_b: "[2, p. 15]"}
            after_displays = {cid_a: "[1, p. 10]", cid_b: "[1, p. 15]"}
        else:
            before_displays = {cid_a: "(Chen & 李娜, 2019a, p. 10)",
                               cid_b: "(Chen & 李娜, 2019b, p. 15)"}
            after_displays = {cid_a: "(Chen & 李娜, 2019, p. 10)",
                              cid_b: "(Chen & 李娜, 2019, p. 15)"}
        before_cites = {c["citationId"]: c for c in port.citations()}
        merge = lib.merge_entries("ref-0001", "ref-0002")
        entries_after = {e["entryId"]: e for e in lib.list_entries()}
        primary = entries_after.get("ref-0001")
        mr = merge.get("result") or merge
        check("J03_01_%s_duplicate_fixture_merge_fills_missing_fields_and_merges_metadata" % profile,
              r1.get("ok") and r2.get("ok") and r2.get("counts") == {"records": 1, "imported": 1,
                                                                    "duplicates": 1, "invalid": 0}
              and len(dup_report) == 1 and dup_report[0]["action"] == "imported"
              and dup_report[0]["matchedEntryIds"] == ["ref-0001"]
              and find_before.get("ok") and find_before["count"] == 1
              and find_before["groups"][0]["entryIds"] == ["ref-0001", "ref-0002"]
              and any(k.startswith("doi:") for k in find_before["groups"][0]["matchKeys"])
              and any(k.startswith("title-year-author:")
                      for k in find_before["groups"][0]["matchKeys"])
              and merge.get("ok") and mr.get("primaryId") == "ref-0001"
              and mr.get("duplicateId") == "ref-0002"
              and mr.get("alias") == "ref-0002"
              and set(mr.get("filledFields") or []) == {"abstract", "identifiers.PMID",
                                                        "identifiers.ISBN"}
              and set(mr.get("movedAttachmentIds") or []) == {"att-0002", "att-0003"}
              and set(mr.get("collectionsChanged") or []) == {col_dup["collectionId"],
                                                              col_second["collectionId"]}
              and set(primary.get("identifiers", {}).keys()) == {"DOI", "ISSN", "PMID", "ISBN"}
              and primary["identifiers"]["DOI"] == "10.1000/dup.2019.001"
              and primary["identifiers"]["PMID"] == "87654321"
              and primary["identifiers"]["ISBN"] == "978-0-0000-0000-1"
              and primary["abstract"] == "Duplicate record with extra abstract"
              and primary["authors"][0]["family"] == "Chen"
              and [a["family"] for a in primary["authors"]] == ["Chen", "李娜"]
              and primary["title"] == "Duplicate Study of Synthetic Data"
              and primary["year"] == "2019"
              and primary["tags"] == ["tag-primary", "tag-duplicate"]
              and list(entries_after) == ["ref-0001"]
              and lib.resolve_entry_id("ref-0002") == "ref-0001"
              and lib.alias_chain("ref-0002") == ["ref-0002"]
              and lib.find_duplicates()["count"] == 0
              and len(lib.merge_log) == 1 and lib.merge_log[0]["mergeId"] == mr.get("mergeId"),
              {"profile": profile, "defaultStyle": default_style,
               "duplicateImportReport": dup_report,
               "findDuplicatesBefore": find_before.get("groups"),
               "mergeResult": mr, "primaryEntry": entry_summary(primary) if primary else None,
               "mergeLog": lib.merge_log})

        # attachments, collections, tags after merge
        att_after = lib.attachments_for("ref-0001")
        check("J03_02_%s_merge_preserves_all_attachments_tags_and_collections" % profile,
              len(att_after) == 3
              and [a["attachmentId"] for a in att_after] == ["att-0001", "att-0002", "att-0003"]
              and all(a["entryId"] == "ref-0001" for a in att_after)
              and att_after[0]["label"] == "primary.pdf" and att_after[0]["kind"] == "metadata"
              and "mergedFromEntryId" not in att_after[0]
              and att_after[1]["kind"] == "sandbox-ref"
              and att_after[1]["sandboxRef"] == sandbox_ref_j03
              and att_after[1]["sha256"] == dup_file_sha
              and att_after[1]["mergedFromEntryId"] == "ref-0002"
              and att_after[2]["filename"] == "duplicate-extra.png"
              and att_after[2]["sha256"] == "3" * 64
              and att_after[2]["mergedFromEntryId"] == "ref-0002"
              and set(lib.attachments) == att_ids_before
              and all(lib.attachments[aid]["attachmentId"] == aid for aid in att_ids_before)
              and lib.attachments_for("ref-0002") == att_after
              and lib.attachments_for("ref-0002", follow_alias=False) == []
              and [e["entryId"] for e in lib.entries_in_collection(col_dup["collectionId"])]
              == ["ref-0001"]
              and [e["entryId"] for e in lib.entries_in_collection(col_second["collectionId"])]
              == ["ref-0001"]
              and sha_file(dup_file) == dup_file_sha
              and len(lib.entries_in_collection(col_dup["collectionId"])) == 1
              and entries_after["ref-0001"]["tags"] == ["tag-primary", "tag-duplicate"],
              {"attachmentsAfterMerge": att_after,
               "collections": {col_dup["collectionId"]: lib.collections[col_dup["collectionId"]],
                               col_second["collectionId"]: lib.collections[col_second["collectionId"]]},
               "allAttachmentIdsPreserved": set(lib.attachments) == att_ids_before})

        refresh_merge = port.refresh_citations()
        after_cites = {c["citationId"]: c for c in port.citations()}
        after_bib = port.bibliography_entries()
        doc_after_merge = doc.paragraph_order()
        doc_texts_after = {p["id"]: p["text"] for p in doc_after_merge}
        loc_b = port.locate_citation(cid_b)
        loc_a = port.locate_citation(cid_a)
        loc_entry_alias = port.locate_entry("ref-0002")
        loc_entry_primary = port.locate_entry("ref-0001")
        check("J03_03_%s_old_citations_redirect_to_primary_with_all_attachments" % profile,
              refresh_merge.get("ok")
              and after_cites[cid_a]["resolvedEntryId"] == "ref-0001"
              and after_cites[cid_b]["entryId"] == "ref-0002"
              and after_cites[cid_b]["resolvedEntryId"] == "ref-0001"
              and after_cites[cid_a]["displayText"] == after_displays[cid_a]
              and after_cites[cid_b]["displayText"] == after_displays[cid_b]
              and len(after_bib) == 1
              and (default_style != "numeric" or after_bib[0]["entryId"] == "ref-0001")
              and (default_style != "numeric" or after_bib[0]["number"] == 1)
              and (default_style == "numeric" or after_bib[0]["yearLabel"] == "2019")
              and doc_texts_after[after_cites[cid_a]["blockId"]] == after_displays[cid_a]
              and doc_texts_after[after_cites[cid_b]["blockId"]] == after_displays[cid_b]
              and loc_b.get("ok") and loc_b["entryId"] == "ref-0002"
              and loc_b["resolvedEntryId"] == "ref-0001" and loc_b["redirected"] is True
              and loc_b["aliasChain"] == ["ref-0002"]
              and loc_b["displayText"] == after_displays[cid_b]
              and loc_b["pageLabel"] == "p. 15"
              and loc_b["entry"]["entryId"] == "ref-0001"
              and len(loc_b["attachments"]) == 3
              and loc_b["bibliographyItem"]["entryId"] == "ref-0001"
              and loc_a.get("ok") and loc_a["redirected"] is False
              and loc_a["resolvedEntryId"] == "ref-0001" and len(loc_a["attachments"]) == 3
              and loc_entry_alias.get("ok") and loc_entry_alias["requestedId"] == "ref-0002"
              and loc_entry_alias["resolvedId"] == "ref-0001"
              and loc_entry_alias["redirected"] is True
              and [c["citationId"] for c in loc_entry_alias["citations"]] == [cid_a, cid_b]
              and len(loc_entry_alias["attachments"]) == 3
              and [c["citationId"] for c in loc_entry_primary["citations"]] == [cid_a, cid_b]
              and len(loc_entry_primary["attachments"]) == 3,
              {"profile": profile, "style": default_style,
               "beforeDisplays": {cid_a: before_cites[cid_a]["displayText"],
                                  cid_b: before_cites[cid_b]["displayText"]},
               "afterDisplays": {cid_a: after_cites[cid_a]["displayText"],
                                 cid_b: after_cites[cid_b]["displayText"]},
               "bibliographyAfterMerge": after_bib,
               "locateAliasCitation": {k: loc_b.get(k) for k in
                                       ("entryId", "resolvedEntryId", "redirected",
                                        "aliasChain", "displayText", "pageLabel")},
               "attachmentsCount": len(loc_b["attachments"])})

        # undo restores entries / aliases / attachments / collections / tags / citations
        undo_res = lib.undo()
        lib_after_undo_snap = lib.snapshot_json()
        refresh_undo = port.refresh_citations()
        undo_cites = {c["citationId"]: c for c in port.citations()}
        undo_bib = port.bibliography_entries()
        doc_after_undo = doc.paragraph_order()
        doc_texts_undo = {p["id"]: p["text"] for p in doc_after_undo}
        loc_b_undo = port.locate_citation(cid_b)
        loc_e_alias_undo = port.locate_entry("ref-0002")
        loc_e_primary_undo = port.locate_entry("ref-0001")
        entries_undo = {e["entryId"]: e for e in lib.list_entries()}
        check("J03_04_%s_merge_undo_restores_entries_alias_attachments_collections_and_citations" % profile,
              undo_res.get("ok") and undo_res.get("undone") is True
              and set(entries_undo) == {"ref-0001", "ref-0002"}
              and lib.aliases == {}
              and lib.resolve_entry_id("ref-0002") == "ref-0002"
              and lib.alias_chain("ref-0002") == []
              and entries_undo["ref-0001"]["authors"][0]["family"] == "Chen"
              and "PMID" not in entries_undo["ref-0001"].get("identifiers", {})
              and "ISBN" not in entries_undo["ref-0001"].get("identifiers", {})
              and entries_undo["ref-0001"].get("abstract") == ""
              and entries_undo["ref-0002"]["identifiers"].get("PMID") == "87654321"
              and entries_undo["ref-0002"]["identifiers"].get("ISBN") == "978-0-0000-0000-1"
              and entries_undo["ref-0002"]["abstract"] == "Duplicate record with extra abstract"
              and entries_undo["ref-0002"]["tags"] == ["tag-duplicate"]
              and entries_undo["ref-0001"]["tags"] == ["tag-primary"]
              and lib.merge_log == []
              and [a["attachmentId"] for a in lib.attachments_for("ref-0001")] == ["att-0001"]
              and lib.attachments_for("ref-0001")[0]["entryId"] == "ref-0001"
              and [a["attachmentId"] for a in lib.attachments_for("ref-0002")] == ["att-0002", "att-0003"]
              and all(a["entryId"] == "ref-0002" for a in lib.attachments_for("ref-0002"))
              and all("mergedFromEntryId" not in a for a in lib.attachments_for("ref-0002"))
              and set(lib.attachments) == att_ids_before
              and all(lib.attachments[aid]["label"] == attachments_before[aid]["label"]
                      and lib.attachments[aid]["sha256"] == attachments_before[aid]["sha256"]
                      and lib.attachments[aid]["kind"] == attachments_before[aid]["kind"]
                      and lib.attachments[aid]["metadata"] == attachments_before[aid]["metadata"]
                      for aid in att_ids_before)
              and [e["entryId"] for e in lib.entries_in_collection(col_dup["collectionId"])]
              == ["ref-0001", "ref-0002"]
              and [e["entryId"] for e in lib.entries_in_collection(col_second["collectionId"])]
              == ["ref-0002"]
              and refresh_undo.get("ok")
              and undo_cites[cid_a]["resolvedEntryId"] == "ref-0001"
              and undo_cites[cid_b]["entryId"] == "ref-0002"
              and undo_cites[cid_b]["resolvedEntryId"] == "ref-0002"
              and undo_cites[cid_a]["displayText"] == before_displays[cid_a]
              and undo_cites[cid_b]["displayText"] == before_displays[cid_b]
              and doc_texts_undo[undo_cites[cid_a]["blockId"]] == before_displays[cid_a]
              and doc_texts_undo[undo_cites[cid_b]["blockId"]] == before_displays[cid_b]
              and len(undo_bib) == 2
              and loc_b_undo.get("ok") and loc_b_undo["resolvedEntryId"] == "ref-0002"
              and loc_b_undo["redirected"] is False
              and loc_b_undo["aliasChain"] == []
              and len(loc_b_undo["attachments"]) == 2
              and loc_b_undo["attachments"][0]["attachmentId"] == "att-0002"
              and loc_b_undo["attachments"][1]["attachmentId"] == "att-0003"
              and loc_e_alias_undo.get("ok") and loc_e_alias_undo["resolvedId"] == "ref-0002"
              and loc_e_alias_undo["redirected"] is False
              and [c["citationId"] for c in loc_e_alias_undo["citations"]] == [cid_b]
              and [c["citationId"] for c in loc_e_primary_undo["citations"]] == [cid_a]
              and len(loc_e_primary_undo["attachments"]) == 1,
              {"profile": profile, "undo": {k: undo_res.get(k) for k in
                                            ("ok", "undone", "description", "libraryVersion")},
               "entries": [entry_summary(e) for e in entries_undo.values()],
               "attachmentsFor": {"ref-0001": lib.attachments_for("ref-0001"),
                                  "ref-0002": lib.attachments_for("ref-0002")},
               "displays": {cid_a: undo_cites[cid_a]["displayText"],
                            cid_b: undo_cites[cid_b]["displayText"]},
               "bibliography": undo_bib,
               "snapshotAfterUndo": len(lib_after_undo_snap)})

        # redo re-applies merge and redirects again
        redo_res = lib.redo()
        refresh_redo = port.refresh_citations()
        redo_cites = {c["citationId"]: c for c in port.citations()}
        redo_bib = port.bibliography_entries()
        loc_b_redo = port.locate_citation(cid_b)
        loc_entry_redo = port.locate_entry("ref-0002")
        check("J03_05_%s_redo_reapplies_merge_and_reverse_alias_state_consistent" % profile,
              redo_res.get("ok") and redo_res.get("redone") is True
              and [e["entryId"] for e in lib.list_entries()] == ["ref-0001"]
              and lib.resolve_entry_id("ref-0002") == "ref-0001"
              and lib.aliases == {"ref-0002": "ref-0001"}
              and len(lib.attachments_for("ref-0001")) == 3
              and len(lib.entries_in_collection(col_dup["collectionId"])) == 1
              and lib.entries_in_collection(col_dup["collectionId"])[0]["entryId"] == "ref-0001"
              and refresh_redo.get("ok")
              and redo_cites[cid_b]["resolvedEntryId"] == "ref-0001"
              and redo_cites[cid_b]["displayText"] == after_displays[cid_b]
              and redo_cites[cid_a]["displayText"] == after_displays[cid_a]
              and len(redo_bib) == 1
              and redo_bib[0]["entryId"] == "ref-0001"
              and loc_b_redo.get("ok") and loc_b_redo["resolvedEntryId"] == "ref-0001"
              and loc_b_redo["redirected"] is True and len(loc_b_redo["attachments"]) == 3
              and loc_entry_redo.get("ok") and loc_entry_redo["resolvedId"] == "ref-0001"
              and [c["citationId"] for c in loc_entry_redo["citations"]] == [cid_a, cid_b]
              and len(loc_entry_redo["attachments"]) == 3
              and sha_file(dup_file) == dup_file_sha,
              {"profile": profile, "redo": {k: redo_res.get(k) for k in
                                            ("ok", "redone", "libraryVersion")},
               "aliases": lib.aliases,
               "displays": {cid_a: redo_cites[cid_a]["displayText"],
                            cid_b: redo_cites[cid_b]["displayText"]},
               "bibliography": redo_bib,
               "attachmentsCount": len(loc_b_redo["attachments"])})

        EXTRAS["j03"][profile] = {
            "profile": profile, "defaultStyle": default_style,
            "duplicateImportReport": dup_report,
            "findDuplicatesBefore": find_before.get("groups"),
            "merge": mr, "mergeLogAfterMerge": lib.merge_log,
            "attachmentsBefore": attachments_before,
            "attachmentsAfterMerge": lib.attachments,
            "attachmentsAfterUndo": attachments_before,
            "collectionsAfterMerge": {
                col_dup["collectionId"]: [e["entryId"] for e in
                                          lib.entries_in_collection(col_dup["collectionId"])]},
            "citationsBeforeMerge": {cid_a: before_cites[cid_a]["displayText"],
                                     cid_b: before_cites[cid_b]["displayText"]},
            "citationsAfterMerge": {cid_a: after_cites[cid_a]["displayText"],
                                    cid_b: after_cites[cid_b]["displayText"]},
            "citationsAfterUndo": {cid_a: undo_cites[cid_a]["displayText"],
                                   cid_b: undo_cites[cid_b]["displayText"]},
            "citationsAfterRedo": {cid_a: redo_cites[cid_a]["displayText"],
                                   cid_b: redo_cites[cid_b]["displayText"]},
            "documentTextsAfterMerge": [(p["id"], p["text"]) for p in doc_after_merge],
            "documentTextsAfterUndo": [(p["id"], p["text"]) for p in doc_after_undo],
            "undo": {k: undo_res.get(k) for k in ("ok", "undone", "libraryVersion")},
            "redo": {k: redo_res.get(k) for k in ("ok", "redone", "libraryVersion")},
        }


def main():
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
    schema = load_schema()
    run_boundary(schema)
    run_config(schema)
    run_j01(schema)
    run_j02(schema, workdir)
    run_j03(schema, workdir)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "MOD-J", "contractVersion": "1.0.0",
        "referenceSchema": REFERENCE_SCHEMA, "citationPortSchema": CITATION_PORT_SCHEMA,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "EndNote/Zotero-style shared references library & citation port: J01 RIS/BibTeX batch import "
                 "(two profiles independently), J02 citations/anchors/bidirectional locate/reorder/styles/isolation, "
                 "J03 duplicate detection/merge/undo/alias redirect/attachments, S4 traceability + reopen, "
                 "external desktop/native libraries explicitly unverified, static boundaries",
        "results": RESULTS,
    }
    (out_dir / "02-references-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "03-j01-batch-import.json").write_text(
        json.dumps({"task": "MOD-J", "scenario": "J01 RIS/BibTeX batch import both profiles",
                    "result": EXTRAS["j01"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "04-j02-citations-styles.json").write_text(
        json.dumps({"task": "MOD-J", "scenario": "J02 citations/anchors/bidirectional/reorder/styles/isolation/reopen both profiles",
                    "result": EXTRAS["j02"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "05-j03-duplicate-merge.json").write_text(
        json.dumps({"task": "MOD-J", "scenario": "J03 duplicate fixture merge/undo/redo/alias redirect/attachments both profiles",
                    "result": EXTRAS["j03"]}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "06-profiles-capability-diff.json").write_text(
        json.dumps({"task": "MOD-J", "scenario": "reference profiles, shared interfaces, capability differences, styles",
                    "result": capability_diff()}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "07-external-unverified.json").write_text(
        json.dumps({"task": "MOD-J", "scenario": "real EndNote/Zotero desktop, native libraries, Word plugin fields, cloud/PDF annotations unverified",
                    "result": unverified_external_report()}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY MOD-J pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
