#!/usr/bin/env python3
"""QA-01 unified M1 verification entry (Python stdlib only, no network/GUI).

Runs the M1 suites in fresh --workdir/--out-dir directories from tests/m1/m1-suite.json,
reports per-step PASS/FAIL/ENV_UNAVAILABLE separately, and localizes failures to step,
assertion id, exit code / summary mismatch and traceback file:line.

Exit codes: 0 all steps PASS; 1 any test failure (FAIL); 2 environment unavailable
(no test failures). Environment issues and test failures are kept in separate lists.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = Path(__file__).resolve().parent / "m1-suite.json"
FAIL_LINE_RE = re.compile(r"^FAIL\s+(\S+)(?:\s*\|\s*(.*))?$")
TRACEBACK_RE = re.compile(r'File "([^"]+)", line (\d+)')


def read_config(path: Path):
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return None, f"cannot read config {path}: {exc}"
    if not isinstance(cfg, dict) or not isinstance(cfg.get("steps"), list):
        return None, "config missing steps list"
    if cfg.get("suiteVersion") != 1:
        return None, "unsupported suiteVersion"
    for i, step in enumerate(cfg["steps"]):
        if not isinstance(step, dict) or not step.get("id") or not step.get("script"):
            return None, f"step #{i} missing id/script"
    return cfg, None


def rel_or_text(path_text: str, root: Path) -> str:
    try:
        p = Path(path_text)
        if p.is_absolute():
            return str(p.resolve().relative_to(root.resolve()))
    except Exception:
        pass
    return path_text


def evaluate_step(step, root, work, out, python_exec):
    step_id = step["id"]
    category = step.get("category", "suite")
    description = step.get("description", "")
    script_rel = step.get("script", "")
    args_tpl = list(step.get("args", []))
    expected = step.get("expected", {})
    timeout = step.get("timeoutSec", 120)
    log_dir = out / "_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / (step_id + ".log")
    record = {
        "id": step_id,
        "category": category,
        "description": description,
        "script": script_rel,
        "argsTemplate": args_tpl,
        "expected": expected,
        "status": "PASS",
        "exitCode": None,
        "expectedExitCode": expected.get("exitCode", 0),
        "passCount": None,
        "failCount": None,
        "durationMs": None,
        "failedAssertions": [],
        "failureReasons": [],
        "failureLocation": None,
        "logPath": "_logs/" + step_id + ".log",
        "summaryLine": None,
        "stdoutTail": [],
        "stderrTail": [],
    }
    env_issues = []
    script_path = root / script_rel if script_rel else None
    if not script_rel or script_path is None or not script_path.is_file():
        env_issues.append({"kind": "environment", "code": "missing_step_script",
                           "stepId": step_id, "detail": f"script not found: {script_rel}"})
    for rp in step.get("requiredPaths", []) or []:
        if not (root / rp).exists():
            env_issues.append({"kind": "environment", "code": "missing_prerequisite",
                               "stepId": step_id, "detail": f"required path not found: {rp}"})
    if env_issues:
        record["status"] = "ENV_UNAVAILABLE"
        record["environmentIssues"] = env_issues
        try:
            log_path.write_text(
                "ENV_UNAVAILABLE step=" + step_id + "\n" +
                "\n".join(x["code"] + ": " + x["detail"] for x in env_issues) + "\n",
                encoding="utf-8")
        except OSError:
            pass
        return record, env_issues

    args = [a.replace("{work}", str(work)).replace("{out}", str(out)).replace("{repo}", str(root))
            for a in args_tpl]
    cmd = [python_exec, str(script_path)] + args
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    t0 = time.time()
    timed_out = False
    try:
        proc = subprocess.run(cmd, cwd=str(root), env=env, capture_output=True, text=True,
                              timeout=timeout)
        rc = proc.returncode
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        rc = None
        stdout = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
    except OSError as exc:
        record["status"] = "ENV_UNAVAILABLE"
        issue = {"kind": "environment", "code": "step_spawn_failed", "stepId": step_id,
                 "detail": str(exc)}
        record["environmentIssues"] = [issue]
        record["durationMs"] = round((time.time() - t0) * 1000.0, 1)
        try:
            log_path.write_text("ENV_UNAVAILABLE spawn failed: " + str(exc) + "\n", encoding="utf-8")
        except OSError:
            pass
        return record, [issue]
    duration_ms = round((time.time() - t0) * 1000.0, 1)
    display_cmd = ["{python}", script_rel] + args_tpl
    log_text = (
        "$ " + " ".join(display_cmd) + "\n"
        + "cwd=" + str(root) + "\n"
        + "exit=" + str(rc) + " duration_ms=" + str(duration_ms)
        + (" timed_out=true" if timed_out else "") + "\n"
        + "--- stdout ---\n" + stdout
        + ("\n" if stdout and not stdout.endswith("\n") else "")
        + "--- stderr ---\n" + stderr
        + ("\n" if stderr and not stderr.endswith("\n") else "")
    )
    try:
        log_path.write_text(log_text, encoding="utf-8")
    except OSError as exc:
        env_issues.append({"kind": "environment", "code": "log_write_failed",
                           "stepId": step_id, "detail": str(exc)})
    record["exitCode"] = rc
    record["durationMs"] = duration_ms
    reasons = []
    failed_assertions = []
    for line in stdout.splitlines():
        m = FAIL_LINE_RE.match(line.strip())
        if m:
            failed_assertions.append({"assertionId": m.group(1), "detail": (m.group(2) or "").strip()})
    record["failedAssertions"] = failed_assertions
    if timed_out:
        reasons.append({"code": "timeout", "detail": f"exceeded {timeout}s"})
    elif rc != expected.get("exitCode", 0):
        reasons.append({"code": "exit_code_mismatch",
                        "expected": expected.get("exitCode", 0), "got": rc})
    for sub in expected.get("stdoutContains", []) or []:
        if sub not in stdout:
            reasons.append({"code": "stdout_missing", "detail": sub})
    pass_count = None
    fail_count = None
    pattern = expected.get("passPattern")
    summary_line = None
    if pattern:
        matches = list(re.finditer(pattern, stdout))
        if not matches:
            reasons.append({"code": "summary_missing", "detail": "pattern not found: " + pattern})
        else:
            m = matches[-1]
            summary_line = m.group(0).strip()
            groups = m.groups()
            if len(groups) >= 2 and groups[0] is not None and groups[1] is not None:
                try:
                    pass_count = int(groups[0])
                    fail_count = int(groups[1])
                except ValueError:
                    reasons.append({"code": "summary_unparseable", "detail": summary_line})
            if pass_count is not None and "expectedPass" in expected and pass_count != expected["expectedPass"]:
                reasons.append({"code": "summary_mismatch", "field": "pass",
                                "expected": expected["expectedPass"], "got": pass_count})
            if fail_count is not None and "expectedFail" in expected and fail_count != expected["expectedFail"]:
                reasons.append({"code": "summary_mismatch", "field": "fail",
                                "expected": expected["expectedFail"], "got": fail_count})
    if not summary_line:
        non_empty = [x for x in stdout.splitlines() if x.strip()]
        if non_empty:
            summary_line = non_empty[-1].strip()
    if failed_assertions:
        reasons.append({"code": "failed_assertions", "count": len(failed_assertions)})
    record["passCount"] = pass_count
    record["failCount"] = fail_count
    record["summaryLine"] = summary_line
    record["failureReasons"] = reasons
    # failure location: traceback frame (last frame) or failed assertion/script
    loc = None
    combo = stderr + "\n" + stdout
    frames = TRACEBACK_RE.findall(combo)
    if frames:
        fpath, lineno = frames[-1]
        loc = {"kind": "traceback", "file": rel_or_text(fpath, root), "line": int(lineno)}
    elif failed_assertions:
        loc = {"kind": "failed_assertion", "file": script_rel, "line": None,
               "assertionId": failed_assertions[0]["assertionId"]}
    elif reasons:
        loc = {"kind": "step_reason", "file": script_rel, "line": None,
               "reasonCode": reasons[0]["code"]}
    record["failureLocation"] = loc
    if reasons or failed_assertions:
        record["status"] = "FAIL"
        record["stdoutTail"] = stdout.splitlines()[-15:]
        record["stderrTail"] = stderr.splitlines()[-15:]
    else:
        record["status"] = "PASS"
    return record, env_issues


def write_outputs(report, out_dir: Path):
    summary_text = render_summary(report)
    try:
        (out_dir / "m1-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (out_dir / "m1-summary.txt").write_text(summary_text, encoding="utf-8")
    except OSError:
        pass
    sys.stdout.write(summary_text + "\n")
    return summary_text


def render_summary(report):
    lines = []
    lines.append("M1 verification (QA-01)")
    lines.append("root: " + report.get("root", ""))
    lines.append("workdir: " + report.get("workdir", "") + "  outDir: " + report.get("outDir", ""))
    lines.append("python: " + report.get("python", "") + "  platform: " + report.get("platform", ""))
    pre = report.get("preflight", {})
    if pre:
        lines.append("preflight: " + ("ok" if pre.get("ok") else "ENV_UNAVAILABLE"))
        for c in pre.get("checks", []):
            if not c.get("ok"):
                lines.append("  [ENV] " + c.get("name", "?") + ": " + str(c.get("detail", "")))
    if report.get("steps"):
        lines.append("steps:")
        for s in report["steps"]:
            status = s["status"]
            counts = ""
            if s.get("passCount") is not None or s.get("failCount") is not None:
                counts = " pass=%s fail=%s" % (s.get("passCount"), s.get("failCount"))
            exit_txt = "exit=%s" % s.get("exitCode")
            dur = "%.0fms" % (s.get("durationMs") or 0)
            lines.append("  [%s] %s (%s) %s%s %s log=%s" % (
                status, s["id"], s.get("category"), exit_txt, counts, dur, s.get("logPath")))
            if status == "FAIL":
                loc = s.get("failureLocation")
                if loc:
                    loc_txt = loc.get("file", "")
                    if loc.get("line") is not None:
                        loc_txt += ":" + str(loc.get("line"))
                    if loc.get("assertionId"):
                        loc_txt += " [assertion " + str(loc.get("assertionId")) + "]"
                    if loc.get("reasonCode"):
                        loc_txt += " [" + str(loc.get("reasonCode")) + "]"
                    lines.append("    failureLocation: " + loc_txt)
                for r in s.get("failureReasons", []):
                    if r.get("code") == "summary_mismatch":
                        lines.append("    reason: summary_mismatch(%s expected=%s got=%s)" % (
                            r.get("field"), r.get("expected"), r.get("got")))
                    elif r.get("code") == "exit_code_mismatch":
                        lines.append("    reason: exit_code_mismatch(expected=%s got=%s)" % (
                            r.get("expected"), r.get("got")))
                    else:
                        lines.append("    reason: " + r.get("code", "") + " " + str(r.get("detail", "")).strip())
                for fa in s.get("failedAssertions", [])[:10]:
                    lines.append("    failedAssertion: %s | %s" % (fa["assertionId"], fa["detail"][:200]))
            elif status == "ENV_UNAVAILABLE":
                for issue in s.get("environmentIssues", []):
                    lines.append("    envIssue: %s | %s" % (issue.get("code"), issue.get("detail")))
    env_issues = report.get("environmentIssues", [])
    lines.append("ENVIRONMENT ISSUES (reported separately from test failures): " +
                 ("none" if not env_issues else str(len(env_issues))))
    for issue in env_issues:
        lines.append("  [ENV] %s %s: %s" % (issue.get("stepId") or "-", issue.get("code"), issue.get("detail")))
    test_failures = report.get("testFailures", [])
    lines.append("TEST FAILURES: " + ("none" if not test_failures else str(len(test_failures))))
    for tf in test_failures:
        lines.append("  [FAIL] %s reasons=%s" % (tf.get("stepId"), ",".join(r.get("code", "") for r in tf.get("reasons", []))))
    counts = report.get("counts", {})
    a = report.get("assertions", {})
    lines.append("RESULT: M1 %s (%d/%d steps PASS, failures=%d, envUnavailable=%d; assertions passed=%s failed=%s) exit=%d" % (
        report.get("overallStatus"), counts.get("pass", 0), counts.get("total", 0),
        counts.get("fail", 0), counts.get("envUnavailable", 0),
        a.get("passed"), a.get("failed"), report.get("exitCode", 0)))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="QA-01 unified M1 verification runner")
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    config_path = Path(args.config).resolve()
    work = Path(args.workdir).resolve()
    out = Path(args.out_dir).resolve()
    started = time.time()
    report = {
        "task": "QA-01",
        "suite": "M1 verification",
        "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "root": str(root),
        "workdir": str(work),
        "outDir": str(out),
        "platform": platform.platform(),
        "pythonVersion": platform.python_version(),
        "preflight": {"ok": False, "checks": []},
        "steps": [],
        "environmentIssues": [],
        "testFailures": [],
        "counts": {"total": 0, "pass": 0, "fail": 0, "envUnavailable": 0},
        "assertions": {"passed": 0, "failed": 0},
        "overallStatus": "ENV_UNAVAILABLE",
        "exitCode": 2,
    }

    def preflight_fail(name, detail):
        report["preflight"]["checks"].append({"name": name, "ok": False, "detail": detail})
        issue = {"kind": "environment", "code": name, "stepId": None, "detail": detail}
        report["environmentIssues"].append(issue)
        report["overallStatus"] = "ENV_UNAVAILABLE"
        report["exitCode"] = 2
        report["finishedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        report["durationMs"] = round((time.time() - started) * 1000.0, 1)
        if out.is_dir() and not any(out.iterdir()) and work.is_dir():
            write_outputs(report, out)
        else:
            sys.stdout.write(render_summary(report) + "\n")
        return 2

    checks = report["preflight"]["checks"]
    if not root.is_dir():
        return preflight_fail("root_missing", f"root not found: {root}")
    checks.append({"name": "root_exists", "ok": True, "detail": str(root)})
    cfg, err = read_config(config_path)
    if err:
        return preflight_fail("config_invalid", err)
    checks.append({"name": "config_valid", "ok": True, "detail": "steps=%d" % len(cfg["steps"])})
    # workdir/out-dir must be absent or empty
    for label, path in (("workdir", work), ("out_dir", out)):
        if path.exists() and (not path.is_dir() or any(path.iterdir())):
            return preflight_fail(label + "_not_empty",
                                  f"{label} must be a fresh/empty directory: {path}")
    python_name = cfg.get("python", "python3")
    python_exec = shutil.which(python_name) if not os.path.isabs(python_name) else (
        python_name if os.path.isfile(python_name) and os.access(python_name, os.X_OK) else None)
    if not python_exec:
        return preflight_fail("python_missing", f"executable not found: {python_name}")
    checks.append({"name": "python_executable", "ok": True, "detail": python_exec})
    report["python"] = python_exec + " (Python " + platform.python_version() + ")"
    try:
        work.mkdir(parents=True, exist_ok=True)
        out.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return preflight_fail("dirs_not_writable", str(exc))
    try:
        free_bytes = shutil.disk_usage(str(work)).free
        need = int(cfg.get("minFreeMb", 50)) * 1024 * 1024
        if free_bytes < need:
            return preflight_fail("disk_space_low",
                                  f"free={free_bytes} bytes < required {need} bytes")
        checks.append({"name": "disk_space", "ok": True, "detail": "free_mb=%.1f" % (free_bytes / 1048576.0)})
    except OSError as exc:
        return preflight_fail("disk_check_failed", str(exc))
    for rp in cfg.get("preflightRequiredPaths", []) or []:
        if not (root / rp).exists():
            return preflight_fail("missing_prerequisite", f"required path not found: {rp}")
    if cfg.get("preflightRequiredPaths"):
        checks.append({"name": "required_paths", "ok": True,
                       "detail": "count=%d" % len(cfg["preflightRequiredPaths"])})
    report["preflight"]["ok"] = True

    steps = []
    all_env_issues = []
    test_failures = []
    for step in cfg["steps"]:
        rec, env_issues = evaluate_step(step, root, work, out, python_exec)
        steps.append(rec)
        all_env_issues.extend(env_issues)
        if rec["status"] == "FAIL":
            test_failures.append({
                "stepId": rec["id"],
                "category": rec["category"],
                "reasons": rec["failureReasons"],
                "failedAssertions": rec["failedAssertions"],
                "location": rec["failureLocation"],
                "logPath": rec["logPath"],
            })
    report["steps"] = steps
    report["environmentIssues"] = all_env_issues
    report["testFailures"] = test_failures
    counts = {
        "total": len(steps),
        "pass": sum(1 for s in steps if s["status"] == "PASS"),
        "fail": sum(1 for s in steps if s["status"] == "FAIL"),
        "envUnavailable": sum(1 for s in steps if s["status"] == "ENV_UNAVAILABLE"),
    }
    report["counts"] = counts
    passed_assertions = sum(s["passCount"] for s in steps if isinstance(s.get("passCount"), int))
    failed_assertions = sum(s["failCount"] for s in steps if isinstance(s.get("failCount"), int))
    report["assertions"] = {"passed": passed_assertions, "failed": failed_assertions}
    if counts["fail"] > 0:
        report["overallStatus"] = "FAIL"
        report["exitCode"] = 1
    elif counts["envUnavailable"] > 0:
        report["overallStatus"] = "ENV_UNAVAILABLE"
        report["exitCode"] = 2
    else:
        report["overallStatus"] = "PASS"
        report["exitCode"] = 0
    report["finishedAt"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    report["durationMs"] = round((time.time() - started) * 1000.0, 1)
    write_outputs(report, out)
    return report["exitCode"]


if __name__ == "__main__":
    raise SystemExit(main())
