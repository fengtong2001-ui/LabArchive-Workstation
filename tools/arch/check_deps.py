#!/usr/bin/env python3
"""ARCH-01 dependency-direction and import-cycle checker (Python stdlib only).

Scans the new workbench roots (contracts/, core/, shell/, hosts/, editors/, adapters/,
workers/, tests/) using arch-rules.json whitelists, detects import cycles and legacy
imports, and lists mac/, win/, qa/, experiments/ as explicit legacy exceptions.

Usage:
  python3 tools/arch/check_deps.py [--root <dir>] [--config <arch-rules.json>] [--json-out <file>]
Exit codes: 0 pass, 1 violations found, 2 config/usage error.
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
from pathlib import Path

DEFAULT_CONFIG = Path(__file__).resolve().parent / "arch-rules.json"
PY_EXTS = {".py"}
JS_TS_EXTS = {".ts", ".tsx", ".js", ".mjs", ".cjs"}
JS_IMPORT_RE = re.compile(
    r"(?m)^\s*(?:import\s+(?:type\s+)?(?:[^;'\"]*?\s+from\s+)?|export\s+[^;'\"]*?\s+from\s+|import\s*\(\s*)['\"]([^'\"]+)['\"]"
)
SKIP_DIRS = {"__pycache__", ".git", ".pytest_cache"}


class ConfigError(Exception):
    pass


def load_config(path: Path):
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ConfigError(f"cannot read config {path}: {exc}")
    required = ["scannedRoots", "legacyExceptionPaths", "stdlibWhitelist", "forbiddenExternal",
                "allowedExternal", "layers", "legacyExceptions", "violations"]
    for key in required:
        if key not in cfg:
            raise ConfigError(f"config missing key: {key}")
    for layer, rules in cfg["layers"].items():
        if "allowedFirstParty" not in rules:
            raise ConfigError(f"layer {layer} missing allowedFirstParty")
    if cfg.get("schemaVersion") != 1:
        raise ConfigError("unsupported schemaVersion")
    return cfg


def layer_and_domain(rel_parts, roots_set):
    first = rel_parts[0]
    if first not in roots_set:
        return None, None
    if first in {"core", "hosts", "editors", "adapters", "workers", "tests"}:
        if len(rel_parts) >= 3:
            domain = ".".join(rel_parts[:2])
        else:
            domain = first
        return first, domain
    return first, first


def normalize_root_path(p: str) -> str:
    return p.strip().rstrip("/")


def collect_files(root: Path, roots, roots_set, legacy_tops):
    files = []
    counts = {}
    for r in roots:
        base = root / r
        if not base.is_dir():
            counts[r] = 0
            continue
        changed = False
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
            for fn in sorted(filenames):
                fp = Path(dirpath) / fn
                rel = fp.relative_to(root)
                if rel.parts[0] in legacy_tops:
                    continue
                files.append(rel)
                changed = True
        counts[r] = len([f for f in files if f.parts[0] == r])
        _ = changed
    files = sorted(set(files), key=lambda p: p.as_posix())
    return files, counts


def build_tests_helper_index(root: Path, files):
    index = {}
    for rel in files:
        if rel.parts[0] == "tests" and len(rel.parts) >= 2 and rel.suffix == ".py":
            index.setdefault(rel.stem, []).append(rel.as_posix())
            if rel.name == "__init__.py" and len(rel.parts) >= 3:
                index.setdefault(rel.parts[-2], []).append(rel.as_posix())
    return {k: sorted(v) for k, v in index.items()}


def resolve_module_to_rel(root: Path, module: str, helper_index, roots_set):
    parts = [p for p in module.split(".") if p]
    if not parts:
        return None
    cand_file = root.joinpath(*parts[:-1], parts[-1] + ".py")
    if cand_file.is_file():
        return cand_file.relative_to(root).as_posix()
    cand_pkg = root.joinpath(*parts, "__init__.py")
    if cand_pkg.is_file():
        return cand_pkg.relative_to(root).as_posix()
    top = parts[0]
    if top not in roots_set:
        key = parts[-1] if len(parts) == 1 else parts[0]
        hits = helper_index.get(key, [])
        wanted_suffix = "/".join(parts) + ".py"
        for h in hits:
            if h.endswith(wanted_suffix) or h == wanted_suffix:
                return h
        if len(parts) == 1 and len(hits) == 1:
            return hits[0]
    return None


def resolve_js_relative(root: Path, src_rel: Path, spec: str):
    base = (root / src_rel).parent / spec
    candidates = [base]
    for ext in (".ts", ".tsx", ".js", ".mjs", ".cjs"):
        candidates.append(Path(str(base) + ext))
    for idx in ("index.ts", "index.tsx", "index.js", "index.mjs"):
        candidates.append(base / idx)
    root_res = root.resolve()
    for c in candidates:
        try:
            rc = c.resolve()
        except OSError:
            continue
        if root_res not in rc.parents and rc != root_res:
            continue
        if rc.is_file():
            return rc.relative_to(root_res).as_posix()
    return None


def php_line_for(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def extract_python_imports(rel: Path, text: str):
    tree = ast.parse(text, filename=rel.as_posix())
    records = []
    pkg_parts = list(rel.parent.parts)
    if rel.name != "__init__.py":
        pkg = pkg_parts
    else:
        pkg = pkg_parts
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                records.append((node.lineno, alias.name, "import"))
        elif isinstance(node, ast.ImportFrom):
            pieces = []
            if node.level and node.level > 0:
                drop = node.level - 1
                base = pkg[: len(pkg) - drop] if drop else list(pkg)
                if node.module:
                    pieces.append(".".join(base + node.module.split(".")))
                else:
                    for alias in node.names:
                        if alias.name != "*":
                            pieces.append(".".join(base + [alias.name]))
            elif node.module:
                pieces.append(node.module)
            for mod in pieces:
                records.append((node.lineno, mod, "from"))
    records.sort(key=lambda r: (r[0], r[1]))
    return records


def extract_js_ts_imports(rel: Path, text: str):
    out = []
    for m in JS_IMPORT_RE.finditer(text):
        out.append((php_line_for(text, m.start()), m.group(1), "esm"))
    return out


def find_cycles(nodes, adj):
    """Tarjan SCC + concrete cycle path per cyclic SCC."""
    index_counter = [0]
    stack = []
    on_stack = set()
    indices = {}
    low = {}
    sccs = []

    def strongconnect(v):
        indices[v] = low[v] = index_counter[0]
        index_counter[0] += 1
        stack.append(v)
        on_stack.add(v)
        for w in sorted(adj.get(v, [])):
            if w not in nodes:
                continue
            if w not in indices:
                strongconnect(w)
                low[v] = min(low[v], low[w])
            elif w in on_stack:
                low[v] = min(low[v], indices[w])
        if low[v] == indices[v]:
            comp = []
            while True:
                w = stack.pop()
                on_stack.discard(w)
                comp.append(w)
                if w == v:
                    break
            sccs.append(comp)

    for v in sorted(nodes):
        if v not in indices:
            strongconnect(v)
    cycles = []
    for comp in sccs:
        comp_set = set(comp)
        has_self = any(n == comp[0] and n in adj.get(comp[0], []) for n in comp)
        if len(comp) == 1 and not (comp[0] in adj.get(comp[0], [])):
            continue
        start = min(comp)
        # find concrete path start -> ... -> start inside comp
        path = [start]
        visited = {start}

        def dfs(cur):
            for nxt in sorted(adj.get(cur, [])):
                if nxt not in comp_set:
                    continue
                if nxt == start:
                    return path + [start]
                if nxt not in visited:
                    visited.add(nxt)
                    path.append(nxt)
                    got = dfs(nxt)
                    if got:
                        return got
                    path.pop()
            return None

        got = dfs(start)
        if got is None:
            got = [start, start]
        cycles.append(got)
    return cycles


def run_check(root: Path, cfg: dict):
    roots = list(cfg["scannedRoots"])
    roots_set = set(roots)
    legacy_paths = [normalize_root_path(p) for p in cfg["legacyExceptionPaths"]]
    legacy_tops = set(legacy_paths)
    stdlib_all = set(cfg["stdlibWhitelist"])
    forbidden_ext = set(cfg["forbiddenExternal"])
    allowed_ext = set(cfg.get("allowedExternal", []))
    layers = cfg["layers"]

    files, present_counts = collect_files(root, roots, roots_set, legacy_tops)
    files_set = {f.as_posix() for f in files}
    helper_index = build_tests_helper_index(root, files)

    violations = []
    edges = {}
    stats = {
        "filesScanned": len(files),
        "pythonFiles": sum(1 for f in files if f.suffix in PY_EXTS),
        "jsTsFiles": sum(1 for f in files if f.suffix in JS_TS_EXTS),
        "importsChecked": 0,
    }
    layer_file_counts = {r: 0 for r in roots}
    for f in files:
        layer_file_counts[f.parts[0]] = layer_file_counts.get(f.parts[0], 0) + 1

    def add_violation(code, src_rel, line, message, import_=None, **extra):
        entry = {
            "code": code,
            "file": src_rel,
            "line": int(line),
            "message": message,
        }
        if import_ is not None:
            entry["import"] = import_
        entry.update(extra)
        violations.append(entry)

    def check_target(src_rel, src_layer, src_domain, module_str, target_rel, line, raw,
                     js_relative=False):
        stats["importsChecked"] += 1
        if target_rel is not None:
            tparts = Path(target_rel).parts
            target_layer, target_domain = layer_and_domain(tparts, roots_set)
            edge_ok = target_layer is not None
            if edge_ok:
                edges.setdefault(src_rel, set()).add(target_rel)
            if target_layer is None:
                return
            if src_layer == "editors" and target_layer == "editors" and target_domain != src_domain:
                add_violation("EDITOR_CROSS_IMPORT", src_rel, line,
                              f"editor {src_domain} imports peer editor {target_domain} via {raw}",
                              import_=raw, target=target_rel, targetLayer=target_layer,
                              targetDomain=target_domain)
                return
            if (src_layer == "core" and target_layer == "core"
                    and target_domain != src_domain and layers.get("core", {}).get("forbidOtherCoreDomains", True)):
                add_violation("CORE_DOMAIN_IMPORT", src_rel, line,
                              f"core domain {src_domain} imports other core domain {target_domain} via {raw}",
                              import_=raw, target=target_rel, targetLayer=target_layer,
                              targetDomain=target_domain)
                return
            allowed = layers.get(src_layer, {}).get("allowedFirstParty", [])
            allowed_prefixes = []
            for token in allowed:
                if token == "$self":
                    allowed_prefixes.append(src_domain)
                else:
                    allowed_prefixes.append(token)
            ok = any(target_domain == p or target_domain.startswith(p + ".")
                     for p in allowed_prefixes)
            if not ok:
                add_violation("LAYER_NOT_WHITELISTED", src_rel, line,
                              f"{src_layer} ({src_domain}) may not import {target_domain} via {raw}",
                              import_=raw, target=target_rel, targetLayer=target_layer,
                              targetDomain=target_domain)
            return
        if js_relative:
            add_violation("UNRESOLVED_IMPORT", src_rel, line,
                          f"relative JS/TS import {raw!r} does not resolve", import_=raw)
            return
        parts = [p for p in module_str.split(".") if p]
        if not parts:
            return
        top = parts[0]
        if top in legacy_tops:
            add_violation("LEGACY_IMPORT", src_rel, line,
                          f"new workbench code imports legacy module {module_str!r}",
                          import_=raw or module_str)
            return
        if top in roots_set:
            add_violation("UNRESOLVED_IMPORT", src_rel, line,
                          f"first-party import {module_str!r} does not resolve to a file",
                          import_=raw or module_str)
            return
        if top in stdlib_all:
            allowed_std = layers.get(src_layer, {}).get("allowedStdlib", cfg["stdlibWhitelist"])
            if top not in set(allowed_std):
                add_violation("STDLIB_NOT_WHITELISTED", src_rel, line,
                              f"stdlib import {top!r} is not whitelisted for layer {src_layer}",
                              import_=module_str)
            return
        if top in forbidden_ext:
            add_violation("EXTERNAL_FORBIDDEN", src_rel, line,
                          f"forbidden external module {top!r} imported by {src_layer}",
                          import_=module_str)
            return
        if top in allowed_ext:
            return
        add_violation("EXTERNAL_NOT_WHITELISTED", src_rel, line,
                      f"external module {top!r} is not whitelisted (layer {src_layer})",
                      import_=module_str)

    for rel in files:
        rel_str = rel.as_posix()
        layer, domain = layer_and_domain(rel.parts, roots_set)
        if layer is None:
            continue
        abs_path = root / rel
        if rel.suffix in PY_EXTS:
            try:
                text = abs_path.read_text(encoding="utf-8")
                imports = extract_python_imports(rel, text)
            except SyntaxError as exc:
                add_violation("PARSE_ERROR", rel_str, getattr(exc, "lineno", 1) or 1,
                              f"SyntaxError: {exc.msg}", import_="")
                continue
            except Exception as exc:
                add_violation("PARSE_ERROR", rel_str, 1, str(exc), import_="")
                continue
            for line, module_str, _kind in imports:
                target_rel = resolve_module_to_rel(root, module_str, helper_index, roots_set)
                check_target(rel_str, layer, domain, module_str, target_rel, line,
                             module_str, js_relative=False)
        elif rel.suffix in JS_TS_EXTS:
            try:
                text = abs_path.read_text(encoding="utf-8")
            except Exception as exc:
                add_violation("PARSE_ERROR", rel_str, 1, str(exc), import_="")
                continue
            for line, spec, _kind in extract_js_ts_imports(rel, text):
                if spec.startswith("./") or spec.startswith("../"):
                    target_rel = resolve_js_relative(root, rel, spec)
                    check_target(rel_str, layer, domain, spec, target_rel, line, spec,
                                 js_relative=True)
                else:
                    parts = spec.split("/")
                    top = "/".join(parts[:2]) if spec.startswith("@") and len(parts) >= 2 else parts[0]
                    check_target(rel_str, layer, domain, spec, None, line, spec,
                                 js_relative=False)

    # cycle detection over resolved file graph
    cycle_adj = {}
    graph_nodes = set()
    for f in files_set:
        cycle_adj.setdefault(f, set())
        graph_nodes.add(f)
    for src, dsts in edges.items():
        for d in dsts:
            if d in files_set:
                cycle_adj.setdefault(src, set()).add(d)
    cycles = find_cycles(graph_nodes, cycle_adj)
    for cyc in cycles:
        violations.append({
            "code": "IMPORT_CYCLE",
            "file": cyc[0],
            "line": 0,
            "message": "import cycle: " + " -> ".join(cyc),
            "cycle": cyc,
            "import": "",
        })

    code_rank = {c: i for i, c in enumerate(cfg.get("violations", {}).keys())}
    violations.sort(key=lambda v: (v["code"], v["file"], v["line"], v.get("message", "")))

    # legacy exceptions (listed, not checked by new layer rules)
    legacy_report = []
    legacy_config = {normalize_root_path(e["path"]): e for e in cfg["legacyExceptions"]}
    for lp in legacy_paths:
        d = root / lp
        exists = d.is_dir()
        file_count = 0
        py_count = 0
        if exists:
            for dirpath, dirnames, filenames in os.walk(d):
                dirnames[:] = [x for x in dirnames if x not in SKIP_DIRS]
                for fn in filenames:
                    file_count += 1
                    if fn.endswith(".py"):
                        py_count += 1
        meta = legacy_config.get(lp, {})
        legacy_report.append({
            "path": lp + "/",
            "configuredPath": meta.get("path", lp + "/"),
            "layer": meta.get("layer", "legacy"),
            "exists": exists,
            "fileCount": file_count,
            "pythonFiles": py_count,
            "reason": meta.get("reason", ""),
            "owner": meta.get("owner", ""),
            "removal": meta.get("removal", ""),
            "plannedTask": meta.get("plannedTask", ""),
            "checkedByNewRules": False,
        })
    # any legacyExceptions in config not in legacyExceptionPaths
    for meta in cfg["legacyExceptions"]:
        norm = normalize_root_path(meta["path"])
        if norm not in legacy_paths:
            legacy_report.append({
                "path": norm + "/", "configuredPath": meta["path"], "layer": meta.get("layer", "legacy"),
                "exists": (root / norm).is_dir(), "fileCount": 0, "pythonFiles": 0,
                "reason": meta.get("reason", ""), "owner": meta.get("owner", ""),
                "removal": meta.get("removal", ""), "plannedTask": meta.get("plannedTask", ""),
                "checkedByNewRules": False,
            })

    present_roots = [r for r in roots if (root / r).is_dir()]
    absent_roots = [r for r in roots if not (root / r).is_dir()]
    violations_sorted = violations
    by_code = {}
    for v in violations_sorted:
        by_code[v["code"]] = by_code.get(v["code"], 0) + 1
    report = {
        "tool": "tools/arch/check_deps.py",
        "task": "ARCH-01",
        "rulesVersion": cfg.get("schemaVersion"),
        "root": str(root),
        "scannedRoots": roots,
        "presentRoots": present_roots,
        "absentRoots": absent_roots,
        "summary": {
            "ok": len(violations_sorted) == 0,
            "violations": len(violations_sorted),
            "violationsByCode": dict(sorted(by_code.items())),
            "filesScanned": stats["filesScanned"],
            "pythonFiles": stats["pythonFiles"],
            "jsTsFiles": stats["jsTsFiles"],
            "importsChecked": stats["importsChecked"],
            "resolvedEdges": sum(len(v) for v in cycle_adj.values()),
            "layerFileCounts": layer_file_counts,
            "cycleCount": len(cycles),
        },
        "violations": violations_sorted,
        "cycles": cycles,
        "legacyExceptions": legacy_report,
        "rules": {
            "layers": layers,
            "violations": cfg.get("violations", {}),
            "legacyExceptionPaths": legacy_paths,
        },
    }
    return report


def render_text(report: dict) -> str:
    lines = [
        "ARCH-01 dependency direction check",
        "root: " + report["root"],
        "scanned roots: " + ", ".join(report["scannedRoots"]),
        "present roots: " + (", ".join(report["presentRoots"]) or "(none)"),
        "absent roots: " + (", ".join(report["absentRoots"]) or "(none)"),
        "files scanned: %d (python=%d, js/ts=%d), imports checked: %d, resolved edges: %d" % (
            report["summary"]["filesScanned"], report["summary"]["pythonFiles"],
            report["summary"]["jsTsFiles"], report["summary"]["importsChecked"],
            report["summary"]["resolvedEdges"]),
        "layer file counts: " + ", ".join(
            "%s=%d" % (k, v) for k, v in sorted(report["summary"]["layerFileCounts"].items())),
        "violations: %d %s" % (report["summary"]["violations"],
                               json.dumps(report["summary"]["violationsByCode"], ensure_ascii=False)),
    ]
    for v in report["violations"]:
        loc = "%s:%d" % (v["file"], v["line"]) if v.get("line") else v["file"]
        extra = ""
        if v.get("target"):
            extra = " -> " + v["target"]
        lines.append("  [%s] %s%s | %s" % (v["code"], loc, extra, v.get("message", "")))
    if report["cycles"]:
        lines.append("cycles:")
        for c in report["cycles"]:
            lines.append("  " + " -> ".join(c))
    lines.append("legacy exceptions (listed; not checked by new layer rules):")
    for le in report["legacyExceptions"]:
        lines.append(
            "  - %s exists=%s files=%d py=%d owner=%s planned=%s | %s" % (
                le["path"], str(le["exists"]).lower(), le["fileCount"], le["pythonFiles"],
                le["owner"], le["plannedTask"], le["reason"]))
    lines.append("RESULT: " + ("ARCH CHECK PASS" if report["summary"]["ok"]
                               else "ARCH CHECK FAIL (%d violations)" % report["summary"]["violations"]))
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="ARCH-01 dependency direction checker")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]),
                    help="workspace root to scan (default: repository root)")
    ap.add_argument("--config", default=str(DEFAULT_CONFIG), help="arch rules JSON path")
    ap.add_argument("--json-out", help="write structured report JSON to this path")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        print("ARCH CONFIG ERROR: root not a directory: %s" % root, file=sys.stderr)
        return 2
    try:
        cfg = load_config(Path(args.config))
    except ConfigError as exc:
        print("ARCH CONFIG ERROR: %s" % exc, file=sys.stderr)
        return 2
    report = run_check(root, cfg)
    text = render_text(report)
    sys.stdout.write(text)
    if args.json_out:
        out = Path(args.json_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0 if report["summary"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
