#!/usr/bin/env python3
"""Self-tests for tests/m1/run_m1.py (QA-01): full clean M1 run, failure localization,
summary mismatch detection, and separation of environment issues from test failures.

Run from repository root:
  python3 tests/m1/self_test.py --workdir <fresh dir> --out-dir <fresh dir>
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
RUNNER = HERE / "run_m1.py"
DEFAULT_CONFIG = HERE / "m1-suite.json"
RESULTS = []


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if len(text) > 900:
        text = text[:900] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:320]) if detail else ""))
    return bool(ok)


def run_runner(args):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run([sys.executable, str(RUNNER)] + args, cwd=str(ROOT), env=env,
                          capture_output=True, text=True, timeout=600)
    return proc.returncode, proc.stdout, proc.stderr


def write_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def fixture_config(script, expected, step_id="synthetic-step", category="fixture"):
    return {
        "suiteVersion": 1, "task": "QA-01-SELF", "name": "fixture",
        "python": "python3", "minFreeMb": 1, "preflightRequiredPaths": [],
        "steps": [{
            "id": step_id, "category": category, "description": "synthetic fixture step",
            "script": script, "args": [], "requiredPaths": [],
            "timeoutSec": 30, "expected": expected,
        }],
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
    details = {}

    # ---- S01: full clean M1 run through the unified runner ----
    s01_work = workdir / "s01" / "work"
    s01_out = workdir / "s01" / "out"
    rc, out, err = run_runner(["--workdir", str(s01_work), "--out-dir", str(s01_out)])
    report_path = s01_out / "m1-report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else None
    expected_steps = ["arch-checker", "contracts", "shell", "store", "links", "arch"]
    expected_pass_counts = {"contracts": 97, "shell": 46, "store": 27, "links": 25, "arch": 20}
    logs_ok = True
    step_ids = []
    if report:
        step_ids = [s["id"] for s in report["steps"]]
        for s in report["steps"]:
            lp = s01_out / s["logPath"]
            logs_ok = logs_ok and lp.is_file() and lp.stat().st_size > 0
    summary_ok = (s01_out / "m1-summary.txt").is_file() and "RESULT: M1 PASS" in out
    passes_by_step = {s["id"]: s.get("passCount") for s in report["steps"]} if report else {}
    check("S01_full_m1_clean_run",
          rc == 0 and report is not None and report["overallStatus"] == "PASS"
          and report["exitCode"] == 0 and report["counts"] == {"total": 6, "pass": 6, "fail": 0, "envUnavailable": 0}
          and step_ids == expected_steps
          and all(s["status"] == "PASS" for s in report["steps"])
          and all(passes_by_step.get(k) == v for k, v in expected_pass_counts.items())
          and report["assertions"] == {"passed": 215, "failed": 0}
          and report["environmentIssues"] == [] and report["testFailures"] == []
          and logs_ok and summary_ok and err == "",
          {"rc": rc, "counts": report["counts"] if report else None,
           "assertions": report["assertions"] if report else None,
           "steps": passes_by_step, "logsOk": logs_ok})
    details["S01"] = {"rc": rc, "stdoutTail": out.splitlines()[-8:], "counts": report["counts"] if report else None,
                      "assertions": report["assertions"] if report else None, "steps": passes_by_step}

    # ---- S02: failing step localization ----
    cfg_fail = write_json(workdir / "configs" / "failing.json", fixture_config(
        "tests/m1/fixtures/failing_step.py",
        {"exitCode": 0, "stdoutContains": ["PASS FIXTURE_START"],
         "passPattern": "SUMMARY QA-FIX pass=(\\d+) fail=(\\d+)",
         "expectedPass": 2, "expectedFail": 0},
        step_id="synthetic-fail", category="fixture"))
    rc, out, err = run_runner(["--config", str(cfg_fail),
                               "--workdir", str(workdir / "s02" / "work"),
                               "--out-dir", str(workdir / "s02" / "out")])
    rep2_path = workdir / "s02" / "out" / "m1-report.json"
    rep2 = json.loads(rep2_path.read_text(encoding="utf-8")) if rep2_path.is_file() else None
    st2 = rep2["steps"][0] if rep2 and rep2["steps"] else None
    reason_codes2 = [r.get("code") for r in st2.get("failureReasons", [])] if st2 else []
    fa2 = st2.get("failedAssertions", []) if st2 else []
    loc2 = st2.get("failureLocation") if st2 else None
    tf2 = rep2.get("testFailures", []) if rep2 else []
    check("S02_failure_localization",
          rc == 1 and rep2 is not None and rep2["overallStatus"] == "FAIL"
          and rep2["exitCode"] == 1 and rep2["counts"] == {"total": 1, "pass": 0, "fail": 1, "envUnavailable": 0}
          and st2["status"] == "FAIL" and st2["exitCode"] == 1
          and any(x["assertionId"] == "SYNTH_ASSERT" and "expected 2 got 3" in x["detail"] for x in fa2)
          and "exit_code_mismatch" in reason_codes2 and "summary_missing" in reason_codes2
          and "failed_assertions" in reason_codes2
          and loc2 is not None and loc2.get("file") == "tests/m1/fixtures/failing_step.py"
          and loc2.get("line") == 7
          and len(tf2) == 1 and tf2[0]["stepId"] == "synthetic-fail"
          and rep2["environmentIssues"] == []
          and "[FAIL] synthetic-fail" in out
          and "failedAssertion: SYNTH_ASSERT" in out
          and "failing_step.py:7" in out
          and "TEST FAILURES: 1" in out and "ENVIRONMENT ISSUES" in out and "none" in out
          and (workdir / "s02" / "out" / "_logs" / "synthetic-fail.log").is_file(),
          {"rc": rc, "reasons": reason_codes2, "failedAssertions": fa2,
           "location": loc2, "testFailures": len(tf2)})
    details["S02"] = {"rc": rc, "reasons": reason_codes2, "failedAssertions": fa2,
                      "location": loc2, "stdoutTail": out.splitlines()[-12:]}

    # ---- S03: silent summary count mismatch detected ----
    cfg_mis = write_json(workdir / "configs" / "mismatch.json", fixture_config(
        "tests/m1/fixtures/summary_mismatch_step.py",
        {"exitCode": 0, "passPattern": "SUMMARY QA-FIX pass=(\\d+) fail=(\\d+)",
         "expectedPass": 5, "expectedFail": 0},
        step_id="summary-mismatch"))
    rc, out, err = run_runner(["--config", str(cfg_mis),
                               "--workdir", str(workdir / "s03" / "work"),
                               "--out-dir", str(workdir / "s03" / "out")])
    rep3_path = workdir / "s03" / "out" / "m1-report.json"
    rep3 = json.loads(rep3_path.read_text(encoding="utf-8")) if rep3_path.is_file() else None
    st3 = rep3["steps"][0] if rep3 and rep3["steps"] else None
    mismatch_reasons = [r for r in (st3.get("failureReasons", []) if st3 else [])
                        if r.get("code") == "summary_mismatch"]
    check("S03_summary_count_mismatch_localized",
          rc == 1 and rep3 is not None and rep3["overallStatus"] == "FAIL"
          and st3["status"] == "FAIL" and st3["passCount"] == 1 and st3["failCount"] == 0
          and mismatch_reasons and mismatch_reasons[0].get("field") == "pass"
          and mismatch_reasons[0].get("expected") == 5 and mismatch_reasons[0].get("got") == 1
          and rep3["environmentIssues"] == [] and len(rep3["testFailures"]) == 1
          and "summary_mismatch(pass expected=5 got=1)" in out,
          {"rc": rc, "reasons": mismatch_reasons, "passCount": st3.get("passCount") if st3 else None})
    details["S03"] = {"rc": rc, "mismatchReasons": mismatch_reasons, "stdoutTail": out.splitlines()[-6:]}

    # ---- S04: environment unavailable reported separately from failures ----
    cfg_env = write_json(workdir / "configs" / "env_missing_script.json", fixture_config(
        "tests/m1/fixtures/does-not-exist.py",
        {"exitCode": 0}, step_id="env-missing"))
    rc, out, err = run_runner(["--config", str(cfg_env),
                               "--workdir", str(workdir / "s04" / "work"),
                               "--out-dir", str(workdir / "s04" / "out")])
    rep4_path = workdir / "s04" / "out" / "m1-report.json"
    rep4 = json.loads(rep4_path.read_text(encoding="utf-8")) if rep4_path.is_file() else None
    st4 = rep4["steps"][0] if rep4 and rep4["steps"] else None
    env4 = rep4.get("environmentIssues", []) if rep4 else []
    check("S04_env_unavailable_separate_from_failure",
          rc == 2 and rep4 is not None and rep4["overallStatus"] == "ENV_UNAVAILABLE"
          and rep4["exitCode"] == 2
          and rep4["counts"] == {"total": 1, "pass": 0, "fail": 0, "envUnavailable": 1}
          and st4["status"] == "ENV_UNAVAILABLE"
          and any(x.get("code") == "missing_step_script" and x.get("stepId") == "env-missing" for x in env4)
          and rep4["testFailures"] == []
          and "[ENV_UNAVAILABLE] env-missing" in out
          and "TEST FAILURES: none" in out
          and "ENVIRONMENT ISSUES" in out and "1" in out
          and "RESULT: M1 ENV_UNAVAILABLE" in out,
          {"rc": rc, "counts": rep4["counts"] if rep4 else None,
           "envIssues": [x.get("code") for x in env4],
           "testFailures": len(rep4.get("testFailures", [])) if rep4 else None})
    details["S04"] = {"rc": rc, "envIssues": env4, "stdoutTail": out.splitlines()[-8:]}

    # ---- S05: preflight environment failure (non-empty workdir / out-dir) ----
    dirty_work = workdir / "s05" / "dirty_work"
    dirty_work.mkdir(parents=True, exist_ok=True)
    (dirty_work / "existing.txt").write_text("keep\n", encoding="utf-8")
    fresh_out = workdir / "s05" / "out"
    rc, out, err = run_runner(["--workdir", str(dirty_work), "--out-dir", str(fresh_out)])
    check("S05_preflight_nonempty_workdir_env_unavailable",
          rc == 2 and "preflight: ENV_UNAVAILABLE" in out
          and "workdir_not_empty" in out and "RESULT: M1 ENV_UNAVAILABLE" in out
          and "TEST FAILURES: none" in out
          and (dirty_work / "existing.txt").read_text(encoding="utf-8") == "keep\n"
          and not (dirty_work / "existing.txt").is_symlink(),
          {"rc": rc, "stdoutTail": out.splitlines()[-6:]})
    dirty_out = workdir / "s06" / "dirty_out"
    dirty_out.mkdir(parents=True, exist_ok=True)
    (dirty_out / "keep.txt").write_text("keep-out\n", encoding="utf-8")
    rc2, out2, err2 = run_runner(["--workdir", str(workdir / "s06" / "work"), "--out-dir", str(dirty_out)])
    check("S06_preflight_nonempty_outdir_env_unavailable",
          rc2 == 2 and "preflight: ENV_UNAVAILABLE" in out2
          and "out_dir_not_empty" in out2 and "RESULT: M1 ENV_UNAVAILABLE" in out2
          and "TEST FAILURES: none" in out2
          and sorted(p.name for p in dirty_out.iterdir()) == ["keep.txt"],
          {"rc": rc2, "stdoutTail": out2.splitlines()[-6:]})
    details["S05"] = {"rc": rc, "stdoutTail": out.splitlines()[-6:]}
    details["S06"] = {"rc": rc2, "stdoutTail": out2.splitlines()[-6:]}

    # ---- S07: default config shape (no fixture steps, all six M1 steps configured) ----
    cfg = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    step_ids_cfg = [s["id"] for s in cfg["steps"]]
    check("S07_default_config_has_six_m1_steps",
          step_ids_cfg == expected_steps
          and all("fixtures" not in s["script"] for s in cfg["steps"])
          and cfg.get("task") == "QA-01" and cfg.get("suiteVersion") == 1,
          {"steps": step_ids_cfg})

    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    out_payload = {
        "task": "QA-01", "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "pass": passed, "fail": failed,
        "results": RESULTS, "details": details,
    }
    (out_dir / "03-self-tests.json").write_text(
        json.dumps(out_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY QA-01-SELF pass=%d fail=%d" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
