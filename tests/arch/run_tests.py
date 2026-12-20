#!/usr/bin/env python3
"""ARCH-01 boundary negative tests for tools/arch/check_deps.py (stdlib only).

Runs the dependency checker on the real repository (must pass), copies the new workbench
directories into a fresh temp workspace, injects deliberate violations (including the
required editor mutual-import counterexample), verifies non-zero exit + specific
violations, removes each counterexample, and verifies the workspace passes again.

Run from repository root:
  python3 tests/arch/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CHECKER = ROOT / "tools" / "arch" / "check_deps.py"
CONFIG = ROOT / "tools" / "arch" / "arch-rules.json"
WORKBENCH_DIRS = ["contracts", "core", "shell", "hosts", "tests"]

RESULTS = []


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if len(text) > 900:
        text = text[:900] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:320]) if detail else ""))
    return bool(ok)


def run_checker(root: Path, json_out: Path):
    cmd = [sys.executable, str(CHECKER), "--root", str(root), "--config", str(CONFIG),
           "--json-out", str(json_out)]
    proc = subprocess.run(cmd, cwd=str(ROOT), text=True, capture_output=True, timeout=120)
    report = None
    if json_out.is_file():
        report = json.loads(json_out.read_text(encoding="utf-8"))
    return proc.returncode, proc.stdout, proc.stderr, report


def copy_workspace(dest: Path):
    for name in WORKBENCH_DIRS:
        src = ROOT / name
        if src.is_dir():
            shutil.copytree(src, dest / name,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    dest.mkdir(parents=True, exist_ok=True)


def write_file(ws: Path, rel: str, content: str):
    p = ws / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def cleanup_created(ws: Path, files, dirs):
    for rel in files:
        p = ws / rel
        if p.exists() and p.is_file():
            p.unlink()
    for rel in sorted(dirs, key=lambda x: len(Path(x).parts), reverse=True):
        p = ws / rel
        if p.exists() and p.is_dir():
            try:
                p.rmdir()
            except OSError:
                pass


def run_negative_case(case_id, ws, work, setup_fn, expect_codes, expect_file_substrings,
                      expect_min_counts=None, files_created=None, dirs_created=None, label=None):
    """Inject a temp counterexample, expect checker failure, clean up, expect pass."""
    case_dir = work / "negative" / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    files_created = files_created or []
    dirs_created = dirs_created or []
    setup_fn(ws)
    before_rc, before_out, before_err, before_report = run_checker(ws, case_dir / "before.json")
    by_code = before_report["summary"]["violationsByCode"] if before_report else {}
    violations = before_report["violations"] if before_report else []
    codes_ok = all(code in by_code for code in expect_codes)
    counts_ok = True
    for code, minimum in (expect_min_counts or {}).items():
        if by_code.get(code, 0) < minimum:
            counts_ok = False
    files_ok = True
    for sub in expect_file_substrings:
        if not any(sub in (v.get("file", "") + " " + " ".join(v.get("cycle", []) or []))
                   for v in violations):
            files_ok = False
    fail_output_ok = ("ARCH CHECK FAIL" in before_out) and (before_rc == 1)
    cleanup_created(ws, files_created, dirs_created)
    after_rc, after_out, after_err, after_report = run_checker(ws, case_dir / "after.json")
    restored_ok = (after_rc == 0 and after_report is not None
                   and after_report["summary"]["violations"] == 0
                   and "ARCH CHECK PASS" in after_out)
    # special check: created paths really gone
    leftovers = [f for f in files_created if (ws / f).exists()]
    ok = (bool(before_report) and codes_ok and counts_ok and files_ok and fail_output_ok
          and restored_ok and not leftovers)
    summary = {
        "case": case_id,
        "label": label or case_id,
        "ok": bool(ok),
        "beforeRc": before_rc,
        "beforeOks": {
            "codes": codes_ok, "minCounts": counts_ok, "files": files_ok,
            "failOutput": fail_output_ok,
        },
        "violationsByCode": by_code,
        "violations": [
            {"code": v["code"], "file": v["file"], "line": v["line"],
             "target": v.get("target"), "cycle": v.get("cycle"), "message": v.get("message")}
            for v in violations[:12]
        ],
        "afterCleanup": {"rc": after_rc, "violations": after_report["summary"]["violations"] if after_report else None,
                         "leftovers": leftovers, "outputLine": after_out.strip().splitlines()[-1] if after_out.strip() else ""},
    }
    check("N_" + case_id, ok, {
        "beforeRc": before_rc, "byCode": by_code,
        "afterCleanupRc": after_rc, "leftovers": leftovers,
    })
    return summary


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

    # 1) real repository pass + legacy exceptions listed
    real_json = out_dir / "02-check-pass.json"
    rc_real, out_real, err_real, real_report = run_checker(ROOT, real_json)
    (out_dir / "02-check-pass.txt").write_text(out_real + (("\nSTDERR:\n" + err_real) if err_real else ""),
                                               encoding="utf-8")
    check("R01_real_repo_pass",
          rc_real == 0 and real_report is not None and real_report["summary"]["ok"] is True
          and real_report["summary"]["violations"] == 0
          and "ARCH CHECK PASS" in out_real,
          {"rc": rc_real, "files": real_report["summary"]["filesScanned"] if real_report else None,
           "imports": real_report["summary"]["importsChecked"] if real_report else None,
           "violations": real_report["summary"]["violations"] if real_report else None})
    legacy = real_report["legacyExceptions"] if real_report else []
    legacy_paths = [x["path"] for x in legacy]
    legacy_ok = (legacy_paths == ["mac/", "win/", "qa/", "experiments/"]
                 and all(x["exists"] and x["fileCount"] > 0 and x["reason"] and x["owner"]
                         and x["plannedTask"] for x in legacy)
                 and all(x["checkedByNewRules"] is False for x in legacy))
    check("R02_legacy_exceptions_listed", legacy_ok,
          [{"path": x["path"], "exists": x["exists"], "files": x["fileCount"],
            "planned": x["plannedTask"]} for x in legacy])
    layer_counts = real_report["summary"]["layerFileCounts"] if real_report else {}
    check("R03_new_layers_scanned",
          layer_counts.get("core", 0) > 0 and layer_counts.get("shell", 0) > 0
          and layer_counts.get("hosts", 0) > 0 and layer_counts.get("tests", 0) > 0
          and layer_counts.get("contracts", 0) > 0
          and real_report["summary"]["importsChecked"] > 100,
          {"layerFileCounts": layer_counts, "absentRoots": real_report["absentRoots"] if real_report else None})

    # 2) temp workspace copy baseline pass
    ws = workdir / "workspace"
    copy_workspace(ws)
    base_rc, base_out, base_err, base_report = run_checker(ws, out_dir / "baseline-workspace.json")
    check("W01_temp_workspace_baseline_pass",
          base_rc == 0 and base_report is not None and base_report["summary"]["violations"] == 0
          and "ARCH CHECK PASS" in base_out,
          {"rc": base_rc, "violations": base_report["summary"]["violations"] if base_report else None})

    neg = []
    # REQUIRED counterexample: editor mutual imports (absolute/relative) -> fail, remove -> pass
    def setup_editor_mutual(ws2):
        write_file(ws2, "editors/editor_a/__init__.py", '"""temp editor A counterexample"""\n')
        write_file(ws2, "editors/editor_b/__init__.py", '"""temp editor B counterexample"""\n')
        write_file(ws2, "editors/editor_a/panel.py",
                   'from editors.editor_b.panel import EditorBPanel\n\n'
                   'class EditorAPanel:\n    peer = EditorBPanel\n')
        write_file(ws2, "editors/editor_b/panel.py",
                   'from editors.editor_a.panel import EditorAPanel\n\n'
                   'class EditorBPanel:\n    peer = EditorAPanel\n')

    neg.append(run_negative_case(
        "editor_mutual_import", ws, workdir, setup_editor_mutual,
        expect_codes=["EDITOR_CROSS_IMPORT", "IMPORT_CYCLE"],
        expect_min_counts={"EDITOR_CROSS_IMPORT": 2, "IMPORT_CYCLE": 1},
        expect_file_substrings=["editors/editor_a/panel.py", "editors/editor_b/panel.py"],
        files_created=["editors/editor_a/__init__.py", "editors/editor_b/__init__.py",
                       "editors/editor_a/panel.py", "editors/editor_b/panel.py"],
        dirs_created=["editors/editor_a", "editors/editor_b", "editors"],
        label="REQUIRED: editors/editor_a <-> editors/editor_b mutual import fails then cleanup passes"))

    # single-direction editor import still fails without cycle
    def setup_editor_single(ws2):
        write_file(ws2, "editors/editor_a/__init__.py", '"""temp editor A"""\n')
        write_file(ws2, "editors/editor_b/__init__.py", '"""temp editor B"""\n')
        write_file(ws2, "editors/editor_a/uses_b.py",
                   'from editors.editor_b import helper\n')

    neg.append(run_negative_case(
        "editor_single_import", ws, workdir, setup_editor_single,
        expect_codes=["EDITOR_CROSS_IMPORT"],
        expect_min_counts={"EDITOR_CROSS_IMPORT": 1},
        expect_file_substrings=["editors/editor_a/uses_b.py"],
        files_created=["editors/editor_a/__init__.py", "editors/editor_b/__init__.py",
                       "editors/editor_a/uses_b.py"],
        dirs_created=["editors/editor_a", "editors/editor_b", "editors"],
        label="one-way editor cross import fails EDITOR_CROSS_IMPORT"))

    # TypeScript editor mutual relative import
    def setup_editor_ts_mutual(ws2):
        write_file(ws2, "editors/editor_ts_a/panel.ts",
                   'import { EditorBPanel } from "../editor_ts_b/panel";\n'
                   'export class EditorAPanel { peer = EditorBPanel; }\n')
        write_file(ws2, "editors/editor_ts_b/panel.ts",
                   'import { EditorAPanel } from "../editor_ts_a/panel";\n'
                   'export class EditorBPanel { peer = EditorAPanel; }\n')

    neg.append(run_negative_case(
        "editor_ts_mutual_import", ws, workdir, setup_editor_ts_mutual,
        expect_codes=["EDITOR_CROSS_IMPORT", "IMPORT_CYCLE"],
        expect_min_counts={"EDITOR_CROSS_IMPORT": 2, "IMPORT_CYCLE": 1},
        expect_file_substrings=["editors/editor_ts_a/panel.ts", "editors/editor_ts_b/panel.ts"],
        files_created=["editors/editor_ts_a/panel.ts", "editors/editor_ts_b/panel.ts"],
        dirs_created=["editors/editor_ts_a", "editors/editor_ts_b", "editors"],
        label="TypeScript editors mutual relative import fails then cleanup passes"))

    def setup_core_reverse(ws2):
        write_file(ws2, "core/project/temp_bad.py",
                   'from shell.workbench import WorkbenchShell\n')

    neg.append(run_negative_case(
        "core_imports_shell", ws, workdir, setup_core_reverse,
        expect_codes=["LAYER_NOT_WHITELISTED"], expect_file_substrings=["core/project/temp_bad.py"],
        files_created=["core/project/temp_bad.py"],
        label="core -> shell reverse dependency rejected"))

    def setup_core_cross(ws2):
        write_file(ws2, "core/links/temp_bad.py",
                   'from core.project.store import ProjectStore\n')

    neg.append(run_negative_case(
        "core_cross_domain", ws, workdir, setup_core_cross,
        expect_codes=["CORE_DOMAIN_IMPORT"], expect_file_substrings=["core/links/temp_bad.py"],
        files_created=["core/links/temp_bad.py"],
        label="core.links -> core.project cross-domain import rejected"))

    def setup_shell_host(ws2):
        write_file(ws2, "shell/temp_bad.py",
                   'from hosts.headless.host import HeadlessHost\n')

    neg.append(run_negative_case(
        "shell_imports_host", ws, workdir, setup_shell_host,
        expect_codes=["LAYER_NOT_WHITELISTED"], expect_file_substrings=["shell/temp_bad.py"],
        files_created=["shell/temp_bad.py"],
        label="shell -> hosts reverse dependency rejected"))

    def setup_host_core(ws2):
        write_file(ws2, "hosts/headless/temp_bad.py",
                   'from core.project import ProjectStore\n')

    neg.append(run_negative_case(
        "host_imports_core", ws, workdir, setup_host_core,
        expect_codes=["LAYER_NOT_WHITELISTED"], expect_file_substrings=["hosts/headless/temp_bad.py"],
        files_created=["hosts/headless/temp_bad.py"],
        label="hosts -> core dependency rejected"))

    def setup_forbidden_ext(ws2):
        write_file(ws2, "shell/temp_bad.py", 'import openpyxl\n')

    neg.append(run_negative_case(
        "forbidden_external", ws, workdir, setup_forbidden_ext,
        expect_codes=["EXTERNAL_FORBIDDEN"], expect_file_substrings=["shell/temp_bad.py"],
        files_created=["shell/temp_bad.py"],
        label="forbidden GUI/Office engine external import rejected"))

    def setup_shell_std(ws2):
        write_file(ws2, "shell/temp_bad.py", 'import os\n')

    neg.append(run_negative_case(
        "shell_stdlib_not_whitelisted", ws, workdir, setup_shell_std,
        expect_codes=["STDLIB_NOT_WHITELISTED"], expect_file_substrings=["shell/temp_bad.py"],
        files_created=["shell/temp_bad.py"],
        label="shell importing filesystem stdlib os rejected by layer whitelist"))

    def setup_shell_cycle(ws2):
        write_file(ws2, "shell/temp_a.py", 'import shell.temp_b\n')
        write_file(ws2, "shell/temp_b.py", 'import shell.temp_a\n')

    neg.append(run_negative_case(
        "shell_import_cycle", ws, workdir, setup_shell_cycle,
        expect_codes=["IMPORT_CYCLE"], expect_min_counts={"IMPORT_CYCLE": 1},
        expect_file_substrings=["shell/temp_a.py", "shell/temp_b.py"],
        files_created=["shell/temp_a.py", "shell/temp_b.py"],
        label="import cycle within shell layer reports concrete cycle path"))

    def setup_legacy_import(ws2):
        write_file(ws2, "core/links/temp_bad.py", 'import mac\n')

    neg.append(run_negative_case(
        "legacy_import", ws, workdir, setup_legacy_import,
        expect_codes=["LEGACY_IMPORT"], expect_file_substrings=["core/links/temp_bad.py"],
        files_created=["core/links/temp_bad.py"],
        label="new workbench importing legacy mac rejected"))

    def setup_external_unknown(ws2):
        write_file(ws2, "tests/temp_bad.py", 'import mystery_lib\n')

    neg.append(run_negative_case(
        "external_not_whitelisted", ws, workdir, setup_external_unknown,
        expect_codes=["EXTERNAL_NOT_WHITELISTED"], expect_file_substrings=["tests/temp_bad.py"],
        files_created=["tests/temp_bad.py"],
        label="unknown external import rejected by whitelist"))

    def setup_contracts_bad(ws2):
        write_file(ws2, "contracts/temp_bad.py",
                   'from shell.workbench import WorkbenchShell\n')

    neg.append(run_negative_case(
        "contracts_import_shell", ws, workdir, setup_contracts_bad,
        expect_codes=["LAYER_NOT_WHITELISTED"], expect_file_substrings=["contracts/temp_bad.py"],
        files_created=["contracts/temp_bad.py"],
        label="contracts importing shell rejected"))

    # 3) final temp workspace pass after all counterexamples removed; real repo still passes
    final_rc, final_out, final_err, final_report = run_checker(ws, out_dir / "final-workspace.json")
    check("W02_temp_workspace_restored_after_all_cleanup",
          final_rc == 0 and final_report is not None and final_report["summary"]["violations"] == 0
          and not (ws / "editors").exists(),
          {"rc": final_rc, "violations": final_report["summary"]["violations"] if final_report else None,
           "editorsExists": (ws / "editors").exists()})
    real_rc2, real_out2, real_err2, real_report2 = run_checker(ROOT, out_dir / "final-real.json")
    check("R04_real_repo_unchanged_pass_after_negative_tests",
          real_rc2 == 0 and real_report2["summary"]["violations"] == 0
          and real_report2["summary"]["filesScanned"] == real_report["summary"]["filesScanned"],
          {"rc": real_rc2, "files": real_report2["summary"]["filesScanned"]})
    check("R05_config_covers_all_layers_including_absent_editors",
          all(x in CONFIG.read_text(encoding="utf-8")
              for x in ["editors", "IMPORT_CYCLE", "EDITOR_CROSS_IMPORT"]),
          "config includes editors layer and violation codes")

    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    out = {
        "task": "ARCH-01",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed, "results": RESULTS,
        "realRepo": {
            "rc": rc_real,
            "summary": real_report["summary"] if real_report else None,
            "legacyExceptions": legacy,
            "absentRoots": real_report["absentRoots"] if real_report else None,
        },
        "negativeCases": neg,
        "requiredCounterexample": neg[0],
    }
    (out_dir / "04-negative-tests.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    # remove temp helper json used for early write; keep only recorded files? (leave tmp harmless)
    print("SUMMARY ARCH-01 pass=%d fail=%d" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
