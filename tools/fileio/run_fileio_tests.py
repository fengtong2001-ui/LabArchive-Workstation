#!/usr/bin/env python3
"""IO-01 tests: single-file atomic write, conflicts, guarded paths, multi-target
compensation, durable intent journal, T04 prepare/replace/log_confirm crash recovery,
backup/restore, and boundary checks (stdlib only, test copies in fresh workdir only)."""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from hosts.fileio import (CONTRACT_VERSION, GLOBAL_ORIGINAL_WRITE_ENABLED,  # noqa: E402
                          FileTransactionManager, PortError, SimulatedCrash,
                          TransactionCancelled, canonical_json)
from schema_validator import validate as validate_schema  # noqa: E402

RESULTS = []
EXTRAS = {}
CHILD = ROOT / "tests" / "fileio" / "crash_child.py"


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if len(text) > 1300:
        text = text[:1300] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:360]) if detail else ""))
    return bool(ok)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts/schemas/pact-v1.schema.json").read_text(encoding="utf-8"))


def vdef(schema, name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + name}, schema)


def make_root(workdir: Path, name: str):
    root = workdir / name
    root.mkdir(parents=True, exist_ok=False)
    return root


def make_file(root: Path, rel: str, data: bytes, mode=0o640):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    os.chmod(p, mode)
    return p


def snapshot_file(path: Path):
    st = os.stat(path)
    return {"sha": sha(path), "mode": st.st_mode & 0o777, "inode": st.st_ino,
            "bytes": path.read_bytes()}


def read_journal(root: Path):
    path = Path(root) / ".labarchive_txn" / "journal.jsonl"
    if not path.is_file():
        return []
    entries = []
    prev = "0" * 64
    for line in path.read_text(encoding="utf-8").splitlines():
        doc = json.loads(line)
        base = {"seq": doc["seq"], "type": doc["type"], "data": doc["data"]}
        expect = hashlib.sha256((prev + "|" + canonical_json(base)).encode("utf-8")).hexdigest()
        entries.append({"seq": doc["seq"], "type": doc["type"], "data": doc["data"],
                        "chainOk": doc["prevHash"] == prev and doc["checksum"] == expect})
        prev = doc["checksum"]
    return entries


def run_child(args_list):
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run([sys.executable, str(CHILD)] + args_list, cwd=str(ROOT),
                          env=env, capture_output=True, text=True, timeout=60)


def backup_files(root: Path):
    out = []
    for r, ds, fs in os.walk(root):
        if os.path.basename(r) == ".labarchive_backups":
            out.extend(os.path.join(r, f) for f in sorted(fs))
    return sorted(out)


def temp_files(root: Path):
    out = []
    for r, ds, fs in os.walk(root):
        if ".labarchive_txn" in r:
            continue
        for f in fs:
            if ".labarchive-tmp." in f or ".labarchive-restore-" in f:
                out.append(f)
    return sorted(out)


# =========================================================================
# B: boundary / static checks
# =========================================================================
def run_boundary(schema):
    check("B01_contract_version", CONTRACT_VERSION == "1.0.0", CONTRACT_VERSION)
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
                if expected.get(rel) != sha(p):
                    diffs.append(rel)
    check("B02_frozen_contracts_unchanged", len(expected) == 56 and not diffs,
          {"compared": len(expected), "diffs": diffs})
    pre = json.loads((ROOT / "docs/workstation/evidence/IO-01/IO-01-build-01/00-pre-state.json").read_text(encoding="utf-8"))
    # FIX-DOCVER-01 and EXT-A04 authorized scopes plus FIX-GUARD-01 fix_guard_scope
    # computed from this prestate intersection; all other prestate files stay identical.
    fix_docver_scope = {
        "editors/document/session.py", "tools/document/run_document_tests.py",
        "tests/document/README.md",
    }
    ext_a04_scope = {
        "editors/grid/README.md", "editors/grid/editor.py", "editors/grid/workbook.py",
    }
    fix_guard_scope = {
        "tools/document/run_document_tests.py",
        "tools/prism/run_prism_tests.py",
    }

    ext_c04_scope = {
        "editors/prism/README.md",
        "editors/prism/__init__.py",
        "editors/prism/session.py",
    }

    # EXT-F04 authorized existing document scope = this prestate intersection;
    # README.md is uncovered by FIX-DOCVER-01 and must actually change.
    ext_f04_scope = {
        "editors/document/README.md",
    }
    ext_f04_changed = []
    changed = []
    docver_changed = []
    ext_a04_changed = []
    fix_guard_changed = []
    ext_c04_changed = []
    for ec_rel in sorted(ext_c04_scope):
        ep = ROOT / ec_rel
        pre_hash = pre.get("protectedTreeHashes", {}).get(ec_rel)
        if not ep.exists() or sha(ep) != pre_hash:
            ext_c04_changed.append(ec_rel)
    for rel, h in pre.get("protectedTreeHashes", {}).items():
        p = ROOT / rel
        differs = (not p.exists()) or sha(p) != h
        in_doc = rel in fix_docver_scope
        in_ext = rel in ext_a04_scope
        in_guard = rel in fix_guard_scope
        in_c04 = rel in ext_c04_scope
        in_f04 = rel in ext_f04_scope
        if in_doc and differs:
            docver_changed.append(rel)
        if in_ext and differs:
            ext_a04_changed.append(rel)
        if in_guard and differs:
            fix_guard_changed.append(rel)
        if in_f04 and differs:
            ext_f04_changed.append(rel)
        if not (in_doc or in_ext or in_guard or in_c04 or in_f04) and differs:
            changed.append(rel)
    check("B03_protected_existing_files_unchanged",
          len(pre.get("protectedTreeHashes", {})) >= 690 and not changed
          and sorted(docver_changed) == sorted(fix_docver_scope)
          and sorted(ext_a04_changed) == sorted(ext_a04_scope)
          and sorted(fix_guard_changed) == sorted(fix_guard_scope)
          and sorted(ext_c04_changed) == sorted(ext_c04_scope)
          and sorted(ext_f04_changed) == sorted(ext_f04_scope),
          {"compared": len(pre.get("protectedTreeHashes", {})), "diffs": changed[:10],
           "authorizedFixDocverScope": sorted(fix_docver_scope),
           "authorizedFixDocverChanged": sorted(docver_changed),
           "authorizedExtA04Scope": sorted(ext_a04_scope),
           "authorizedExtA04Changed": sorted(ext_a04_changed),
           "authorizedFixGuardScope": sorted(fix_guard_scope),
           "authorizedFixGuardChanged": sorted(fix_guard_changed),
           "authorizedExtC04Scope": sorted(ext_c04_scope),
           "authorizedExtC04Changed": sorted(ext_c04_changed),
           "authorizedExtF04Scope": sorted(ext_f04_scope),
           "authorizedExtF04Changed": sorted(ext_f04_changed)})
    allowed_std = {"__future__", "copy", "hashlib", "json", "os"}
    forbidden_first = {"core", "shell", "editors", "adapters", "workers", "hosts"}
    forbidden_tokens = ["osascript", "NSApplication", "NSWindow", "WKWebView", "QApplication",
                        "webbrowser", "socket", "urllib", "requests", "subprocess", "sqlite3",
                        "tkinter", "PyQt", "PySide", "/Users/", "~/Documents", "~/Desktop"]
    bad, hits = [], []
    for fp in sorted((ROOT / "hosts" / "fileio").rglob("*.py")):
        text = fp.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top not in allowed_std:
                        bad.append((str(fp.relative_to(ROOT)), a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    continue
                top = (node.module or "").split(".")[0]
                if top not in allowed_std:
                    bad.append((str(fp.relative_to(ROOT)), node.module))
        for tok in forbidden_tokens:
            if tok in text:
                hits.append((str(fp.relative_to(ROOT)), tok))
    check("B04_fileio_stdlib_only_no_core_ui_network_user_paths",
          not bad and not hits, {"badImports": bad, "forbiddenHits": hits})
    check("B05_global_original_write_gate_off",
          GLOBAL_ORIGINAL_WRITE_ENABLED is False
          and "GLOBAL_ORIGINAL_WRITE_ENABLED = False" in
          (ROOT / "hosts/fileio/__init__.py").read_text(encoding="utf-8"),
          {"gate": GLOBAL_ORIGINAL_WRITE_ENABLED})
    errors = {e["code"] for e in json.loads((ROOT / "contracts/errors.json").read_text(encoding="utf-8"))["errors"]}
    used = {"invalid_request", "permission_denied", "fingerprint_mismatch", "version_conflict",
            "idempotency_conflict", "run_cancelled", "commit_conflict", "internal_error",
            "validation_failed", "not_found"}
    check("B06_error_codes_exist_in_frozen_contract", used.issubset(errors), sorted(used - errors))
    check("B07_pact_schema_available", "ErrorResponse" in schema["$defs"], "ErrorResponse")
    return {"contractsCompared": len(expected), "protectedCompared": len(pre.get("protectedTreeHashes", {}))}


# =========================================================================
# S: single-file port
# =========================================================================
def run_single(schema, workdir: Path):
    # S01 read snapshot no side effects
    root = make_root(workdir, "s01")
    p = make_file(root, "exp/记录.csv", b"A1|10\n")
    before = snapshot_file(p)
    m = FileTransactionManager(root)
    s1 = m.read_snapshot("exp/记录.csv")
    s2 = m.read_snapshot("exp/记录.csv")
    rf = m.read_file("exp/记录.csv")
    check("S01_read_snapshot_no_side_effects_and_idempotent",
          s1.get("ok") and s2.get("ok") and rf.get("ok")
          and s1["snapshot"]["sha256"] == before["sha"]
          and s1["snapshot"]["inode"] == before["inode"]
          and s1["snapshot"]["modeOctal"] == "0640"
          and s1["snapshot"] == s2["snapshot"]
          and rf["bytes"] == b"A1|10\n"
          and not (root / ".labarchive_txn").exists()
          and not (root / "exp" / ".labarchive_backups").exists()
          and list((root / "exp").iterdir()) == [p],
          {"snapshot": {k: s1["snapshot"][k] for k in ("sha256", "size", "modeOctal", "inode")}})

    # S02 single write success, backup, mode, inode, journal
    m = FileTransactionManager(root)
    snap = s1["snapshot"]
    old = snapshot_file(p)
    receipt = m.write_file("exp/记录.csv", b"A1|20\n",
                           expected_fingerprint=snap["fingerprint"],
                           idempotency_key="single-k1")
    after = snapshot_file(p)
    item = (receipt.get("items") or [{}])[0]
    backup_abs = root / item.get("backupPath", "")
    journal = read_journal(root)
    check("S02_single_write_atomic_backup_mode_inode_receipt_journal",
          receipt.get("ok") and receipt.get("idempotentReplay") is False
          and after["bytes"] == b"A1|20\n" and after["mode"] == old["mode"] == 0o640
          and after["inode"] != old["inode"]
          and backup_abs.is_file() and backup_abs.read_bytes() == b"A1|10\n"
          and (os.stat(backup_abs).st_mode & 0o777) == 0o640
          and (os.stat(backup_abs.parent).st_mode & 0o777) == 0o700
          and item["oldFingerprint"] == "sha256:" + old["sha"]
          and item["newFingerprint"] == "sha256:" + after["sha"]
          and item["inodeBefore"] == old["inode"] and item["inodeAfter"] == after["inode"]
          and [e["type"] for e in journal] == ["intent", "item", "confirm"]
          and all(e["chainOk"] for e in journal)
          and temp_files(root) == [],
          {"receipt": {"txId": receipt.get("txId"), "items": receipt.get("items")},
           "journalTypes": [e["type"] for e in journal]})
    EXTRAS["singleWrite"] = {
        "txId": receipt.get("txId"), "item": receipt.get("items"),
        "backupModeOctal": format(os.stat(backup_abs).st_mode & 0o777, "04o"),
        "backupDirModeOctal": format(os.stat(backup_abs.parent).st_mode & 0o777, "04o"),
        "journalTypes": [e["type"] for e in journal],
        "inodeChanged": after["inode"] != old["inode"],
        "backupBytes": backup_abs.read_bytes().decode("utf-8"),
    }

    # S03 idempotent replay same request and conflict same key different payload
    j_before = read_journal(root)
    backups_before = backup_files(root)
    replay = m.write_file("exp/记录.csv", b"A1|20\n",
                          expected_fingerprint=snap["fingerprint"], idempotency_key="single-k1")
    conflict = m.write_file("exp/记录.csv", b"A1|99\n",
                            expected_fingerprint=snap["fingerprint"], idempotency_key="single-k1")
    check("S03_single_idempotent_replay_and_key_conflict",
          replay.get("ok") and replay.get("idempotentReplay") is True
          and replay.get("txId") == receipt.get("txId")
          and replay.get("items") == receipt.get("items")
          and conflict.get("ok") is False and conflict["error"]["code"] == "idempotency_conflict"
          and conflict["error"]["recoverable"] is False
          and not vdef(schema, "ErrorResponse", conflict)
          and len(read_journal(root)) == len(j_before)
          and backup_files(root) == backups_before
          and sha(p) == after["sha"],
          {"replay": replay.get("idempotentReplay"), "conflict": conflict.get("error", {}).get("code")})

    # S04 external modification stale fingerprint conflict
    ext = p.write_bytes(b"EXTERNAL-BYTES\n")
    ext_snap = snapshot_file(p)
    conflict = m.write_file("exp/记录.csv", b"NEW-SHOULD-NOT-WRITE\n",
                            expected_fingerprint=snap["fingerprint"], idempotency_key="single-k-conf")
    after_conf = snapshot_file(p)
    check("S04_external_change_stale_fingerprint_conflict_no_overwrite",
          conflict.get("ok") is False and conflict["error"]["code"] == "fingerprint_mismatch"
          and conflict["error"]["recoverable"] is True
          and conflict["error"]["actions"] == ["compare", "reload", "saveAs"]
          and after_conf["sha"] == ext_snap["sha"] == sha(p)
          and after_conf["inode"] == ext_snap["inode"]
          and after_conf["bytes"] == b"EXTERNAL-BYTES\n"
          and len(backup_files(root)) == len(backups_before)
          and not vdef(schema, "ErrorResponse", conflict),
          {"error": conflict.get("error", {}), "targetSha": after_conf["sha"][:12]})
    EXTRAS["conflictFingerprint"] = {"code": conflict["error"]["code"],
                                     "actions": conflict["error"]["actions"],
                                     "message": conflict["error"]["message"],
                                     "targetPreserved": after_conf["bytes"].decode("utf-8")}

    # S05 stat/version conflict with same bytes but new inode (atomic external replace)
    root5 = make_root(workdir, "s05")
    p5 = make_file(root5, "exp/data.csv", b"SAME\n")
    m5 = FileTransactionManager(root5)
    snap5 = m5.read_snapshot("exp/data.csv")["snapshot"]
    tmp5 = p5.parent / ".external.tmp"
    tmp5.write_bytes(b"SAME\n")
    os.chmod(tmp5, 0o640)
    os.replace(tmp5, p5)
    snap5b = snapshot_file(p5)
    vc = m5.write_file("exp/data.csv", b"OTHER\n", expected_stat=snap5, idempotency_key="stat-conf")
    check("S05_stale_stat_version_conflict_same_bytes_new_inode",
          vc.get("ok") is False and vc["error"]["code"] == "version_conflict"
          and vc["error"]["recoverable"] is True
          and vc["error"]["actions"] == ["compare", "reload", "saveAs"]
          and "inode" in vc["error"]["details"]["differences"]
          and sha(p5) == snap5b["sha"] and p5.read_bytes() == b"SAME\n"
          and backup_files(root5) == [] and not (root5 / ".labarchive_txn").exists(),
          {"error": vc.get("error", {}).get("details", {}).get("differences")})

    # S06 staged external modification during commit (after backup hook)
    root6 = make_root(workdir, "s06")
    p6 = make_file(root6, "exp/staged.csv", b"OLD\n")
    m6 = FileTransactionManager(root6)
    snap6 = m6.read_snapshot("exp/staged.csv")["snapshot"]

    def hook_after_backup(index, rel):
        p6.write_bytes(b"STAGED-EXTERNAL\n")
    staged = m6.write_file("exp/staged.csv", b"NEW\n",
                           expected_fingerprint=snap6["fingerprint"],
                           idempotency_key="staged-conf", hooks={"after_backup": hook_after_backup})
    staged_snap = snapshot_file(p6)
    check("S06_staged_external_modification_during_commit_aborts_no_backup_left",
          staged.get("ok") is False and staged["error"]["code"] == "fingerprint_mismatch"
          and staged["error"]["recoverable"] is True
          and staged["error"]["actions"] == ["compare", "reload", "saveAs"]
          and staged_snap["bytes"] == b"STAGED-EXTERNAL\n"
          and staged_snap["sha"] == sha(p6)
          and backup_files(root6) == [] and temp_files(root6) == []
          and not (p6.parent / ".labarchive_backups").exists(),
          {"error": staged.get("error", {}).get("code"), "bytes": staged_snap["bytes"].decode()})
    EXTRAS["conflictStaged"] = {"code": staged["error"]["code"],
                                "reason": staged["error"]["reason"],
                                "actions": staged["error"]["actions"],
                                "targetPreserved": staged_snap["bytes"].decode("utf-8")}

    # S07 cancel hook no side effects
    root7 = make_root(workdir, "s07")
    p7 = make_file(root7, "exp/cancel.csv", b"OLD\n")
    before7 = snapshot_file(p7)
    m7 = FileTransactionManager(root7)
    snap7 = m7.read_snapshot("exp/cancel.csv")["snapshot"]

    def cancel_hook():
        raise TransactionCancelled("user_cancelled")
    cancelled = m7.write_file("exp/cancel.csv", b"NEW\n",
                              expected_fingerprint=snap7["fingerprint"],
                              idempotency_key="cancel-1", hooks={"cancel_before": cancel_hook})
    cancelled2 = m7.write_file("exp/cancel.csv", b"NEW\n",
                               expected_fingerprint=snap7["fingerprint"],
                               idempotency_key="cancel-2", hooks={"cancel_before": lambda: True})
    after7 = snapshot_file(p7)
    check("S07_cancel_returns_run_cancelled_no_backup_or_state_dir",
          cancelled.get("ok") is False and cancelled["error"]["code"] == "run_cancelled"
          and cancelled["error"]["recoverable"] is True and cancelled["error"]["actions"] == ["retry"]
          and cancelled2.get("ok") is False and cancelled2["error"]["code"] == "run_cancelled"
          and after7["sha"] == before7["sha"] and after7["inode"] == before7["inode"]
          and after7["bytes"] == b"OLD\n"
          and not (root7 / ".labarchive_txn").exists()
          and not (root7 / "exp" / ".labarchive_backups").exists(),
          {"error": cancelled.get("error", {}).get("code")})

    # S08 read-only file 0444
    root8 = make_root(workdir, "s08")
    p8 = make_file(root8, "exp/ro.csv", b"RO\n", mode=0o444)
    before8 = snapshot_file(p8)
    m8 = FileTransactionManager(root8)
    ro = m8.write_file("exp/ro.csv", b"NEW\n", idempotency_key="ro-file")
    check("S08_readonly_file_rejected_no_side_effects",
          ro.get("ok") is False and ro["error"]["code"] == "permission_denied"
          and ro["error"]["reason"] == "target_not_writable"
          and ro["error"]["recoverable"] is False
          and snapshot_file(p8)["sha"] == before8["sha"]
          and snapshot_file(p8)["inode"] == before8["inode"]
          and not (root8 / ".labarchive_txn").exists()
          and not (p8.parent / ".labarchive_backups").exists()
          and not vdef(schema, "ErrorResponse", ro),
          {"error": ro.get("error", {}).get("reason")})

    # S09 read-only parent dir 0500
    root9 = make_root(workdir, "s09")
    p9 = make_file(root9, "roDir/data.csv", b"RO-DIR\n")
    before9 = snapshot_file(p9)
    os.chmod(p9.parent, 0o500)
    try:
        m9 = FileTransactionManager(root9)
        rod = m9.write_file("roDir/data.csv", b"NEW\n", idempotency_key="ro-dir")
        ok9 = (rod.get("ok") is False and rod["error"]["code"] == "permission_denied"
               and rod["error"]["reason"] == "directory_not_writable"
               and snapshot_file(p9)["sha"] == before9["sha"]
               and snapshot_file(p9)["inode"] == before9["inode"]
               and backup_files(root9) == [] and not (root9 / ".labarchive_txn").exists())
    finally:
        os.chmod(p9.parent, 0o700)
    check("S09_readonly_directory_rejected_no_side_effects", ok9,
          {"error": rod.get("error", {}).get("reason")})

    # S10 multi-hardlink rejected
    root10 = make_root(workdir, "s10")
    p10 = make_file(root10, "exp/hard.csv", b"HARD\n")
    link10 = p10.parent / "hard.link.csv"
    os.link(p10, link10)
    before10 = snapshot_file(p10)
    m10 = FileTransactionManager(root10)
    hard = m10.write_file("exp/hard.csv", b"NEW\n", idempotency_key="hardlink")
    check("S10_multi_hardlink_rejected_both_links_unchanged",
          hard.get("ok") is False and hard["error"]["code"] == "permission_denied"
          and hard["error"]["reason"] == "hardlink_not_allowed"
          and hard["error"]["details"]["nlink"] == 2
          and snapshot_file(p10)["sha"] == before10["sha"]
          and snapshot_file(p10)["inode"] == before10["inode"]
          and snapshot_file(link10)["sha"] == before10["sha"]
          and backup_files(root10) == [] and not (root10 / ".labarchive_txn").exists(),
          {"error": hard.get("error", {}).get("reason")})

    # S11 symlink target and parent symlink rejected, outside unchanged
    root11 = make_root(workdir, "s11")
    outside_dir = root11.parent / "s11_outside"
    outside_dir.mkdir()
    outside_file = outside_dir / "target.csv"
    outside_file.write_bytes(b"OUTSIDE\n")
    (root11 / "exp").mkdir()
    sym_file = root11 / "exp" / "link.csv"
    os.symlink(str(outside_file), str(sym_file))
    sym_dir = root11 / "linkdir"
    os.symlink(str(outside_dir), str(sym_dir))
    m11 = FileTransactionManager(root11)
    e_sym = m11.write_file("exp/link.csv", b"NEW\n", idempotency_key="sym-target")
    e_symdir = m11.write_file("linkdir/target.csv", b"NEW\n", idempotency_key="sym-parent")
    check("S11_symlink_target_and_parent_rejected_outside_unchanged",
          e_sym.get("ok") is False and e_sym["error"]["code"] == "permission_denied"
          and e_sym["error"]["reason"] == "symlink_not_allowed"
          and e_symdir.get("ok") is False and e_symdir["error"]["code"] == "permission_denied"
          and e_symdir["error"]["reason"] == "symlink_not_allowed"
          and os.path.islink(sym_file) and os.path.islink(sym_dir)
          and sha(outside_file) == hashlib.sha256(b"OUTSIDE\n").hexdigest()
          and outside_file.read_bytes() == b"OUTSIDE\n"
          and sorted(x.name for x in outside_dir.iterdir()) == ["target.csv"]
          and backup_files(root11) == [] and not (root11 / ".labarchive_txn").exists(),
          {"symTarget": e_sym.get("error", {}).get("reason"),
           "symParent": e_symdir.get("error", {}).get("reason")})

    # S12 path escape rejected
    root12 = make_root(workdir, "s12")
    p12 = make_file(root12, "exp/a.csv", b"IN\n")
    outside12 = root12.parent / "s12_outside.txt"
    outside12.write_bytes(b"OUTSIDE\n")
    m12 = FileTransactionManager(root12)
    esc1 = m12.write_file("../s12_outside.txt", b"NEW\n", idempotency_key="escape-1")
    esc2 = m12.write_file(str(outside12), b"NEW\n", idempotency_key="escape-2")
    abs_in = m12.write_file(str(p12), b"NEW\n", idempotency_key="abs-in")
    check("S12_path_escape_and_absolute_paths_rejected",
          esc1.get("ok") is False and esc1["error"]["code"] == "permission_denied"
          and esc1["error"]["reason"] == "out_of_root"
          and esc2.get("ok") is False and esc2["error"]["code"] == "permission_denied"
          and abs_in.get("ok") is False and abs_in["error"]["code"] == "permission_denied"
          and outside12.read_bytes() == b"OUTSIDE\n"
          and p12.read_bytes() == b"IN\n"
          and backup_files(root12) == [] and not (root12 / ".labarchive_txn").exists(),
          {"relEscape": esc1.get("error", {}).get("reason"),
           "absOutside": esc2.get("error", {}).get("reason")})

    # S13 backup directory symlink / too-wide permissions rejected
    root13 = make_root(workdir, "s13")
    p13 = make_file(root13, "exp/b.csv", b"DATA\n")
    outside13 = root13.parent / "s13_outside_dir"
    outside13.mkdir()
    bdir13 = p13.parent / ".labarchive_backups"
    os.symlink(str(outside13), str(bdir13))
    m13 = FileTransactionManager(root13)
    e13_sym = m13.write_file("exp/b.csv", b"NEW\n", idempotency_key="bdir-sym")
    os.unlink(bdir13)
    os.mkdir(bdir13, 0o755)
    os.chmod(bdir13, 0o755)
    e13_priv = FileTransactionManager(root13).write_file("exp/b.csv", b"NEW\n",
                                                         idempotency_key="bdir-priv")
    check("S13_backup_dir_symlink_and_too_wide_rejected",
          e13_sym.get("ok") is False and e13_sym["error"]["code"] == "permission_denied"
          and e13_sym["error"]["reason"] == "backup_dir_symlink"
          and e13_priv.get("ok") is False and e13_priv["error"]["code"] == "permission_denied"
          and e13_priv["error"]["reason"] == "backup_dir_not_private"
          and list(outside13.iterdir()) == [] and list(bdir13.iterdir()) == []
          and p13.read_bytes() == b"DATA\n"
          and not (root13 / ".labarchive_txn").exists(),
          {"sym": e13_sym.get("error", {}).get("reason"),
           "private": e13_priv.get("error", {}).get("reason")})

    # S14 backup restore success and stop when target externally modified
    root14 = make_root(workdir, "s14")
    p14 = make_file(root14, "exp/r.csv", b"V1\n")
    m14 = FileTransactionManager(root14)
    snap14 = m14.read_snapshot("exp/r.csv")["snapshot"]
    w14 = m14.write_file("exp/r.csv", b"V2\n", expected_fingerprint=snap14["fingerprint"],
                         idempotency_key="r14-w")
    backup14 = root14 / w14["items"][0]["backupPath"]
    backup14_bytes = backup14.read_bytes()
    restored = m14.restore_from_backup("exp/r.csv", w14["items"][0]["backupPath"],
                                       w14["items"][0]["newFingerprint"],
                                       idempotency_key="r14-restore")
    restored_snap = snapshot_file(p14)
    stale_restore = m14.restore_from_backup("exp/r.csv", w14["items"][0]["backupPath"],
                                            w14["items"][0]["newFingerprint"],
                                            idempotency_key="r14-restore2")
    p14.write_bytes(b"EXTERNAL14\n")
    ext_snap14 = snapshot_file(p14)
    ext_restore = m14.restore_from_backup("exp/r.csv", w14["items"][0]["backupPath"],
                                          restored_snap["sha"], idempotency_key="r14-restore3")
    check("S14_restore_backup_success_stops_on_external_modification",
          restored.get("ok") and restored_snap["bytes"] == b"V1\n"
          and restored.get("restoredFromBackup") == w14["items"][0]["backupPath"]
          and restored.get("restoredFingerprint") == "sha256:" + snap14["sha256"]
          and backup14.read_bytes() == backup14_bytes
          and stale_restore.get("ok") is False and stale_restore["error"]["code"] == "fingerprint_mismatch"
          and stale_restore["error"]["actions"] == ["compare", "reload", "saveAs"]
          and ext_restore.get("ok") is False and ext_restore["error"]["code"] == "fingerprint_mismatch"
          and snapshot_file(p14)["bytes"] == b"EXTERNAL14\n"
          and snapshot_file(p14)["sha"] == ext_snap14["sha"]
          and backup14.read_bytes() == backup14_bytes,
          {"restored": restored.get("restoredFingerprint", "")[:18],
           "staleError": stale_restore.get("error", {}).get("code"),
           "externalError": ext_restore.get("error", {}).get("code")})
    EXTRAS["restore"] = {"restoredBytes": restored_snap["bytes"].decode("utf-8"),
                         "backupUnchanged": backup14.read_bytes() == backup14_bytes,
                         "stopOnExternal": ext_restore.get("error", {}).get("code")}

    # S15 coordinator hook seam called on replace
    root15 = make_root(workdir, "s15")
    p15 = make_file(root15, "exp/coord.csv", b"OLD\n")
    m15 = FileTransactionManager(root15)
    calls = []
    def coord(full, rel, op):
        calls.append(rel)
        op()
    c15 = m15.write_file("exp/coord.csv", b"NEW\n", idempotency_key="coord",
                         coordinator=coord)
    check("S15_coordination_hook_seam_wraps_atomic_replace",
          c15.get("ok") and calls == ["exp/coord.csv"]
          and p15.read_bytes() == b"NEW\n",
          {"coordinatorCalls": calls})


# =========================================================================
# M: multi-target compensation and idempotency
# =========================================================================
def run_multi(schema, workdir: Path):
    root = make_root(workdir, "m01")
    a = make_file(root, "coll/a.csv", b"A-OLD\n")
    b = make_file(root, "coll/b.csv", b"B-OLD\n")
    other = make_file(root, "coll/other.csv", b"OTHER-UNCHANGED\n")
    m = FileTransactionManager(root)
    sa = m.read_snapshot("coll/a.csv")["snapshot"]
    sb = m.read_snapshot("coll/b.csv")["snapshot"]
    items = [{"path": "coll/a.csv", "data": b"A-NEW\n", "expected_fingerprint": sa["fingerprint"]},
             {"path": "coll/b.csv", "data": b"B-NEW\n", "expected_fingerprint": sb["fingerprint"]}]
    batch = m.commit_batch(items, idempotency_key="batch-k1")
    items_out = batch.get("items") or []
    journal = read_journal(root)
    check("M01_multi_target_success_receipts_backups_journal_unrelated_untouched",
          batch.get("ok") and batch.get("idempotentReplay") is False
          and len(items_out) == 2 and a.read_bytes() == b"A-NEW\n" and b.read_bytes() == b"B-NEW\n"
          and other.read_bytes() == b"OTHER-UNCHANGED\n" and sha(other) == hashlib.sha256(b"OTHER-UNCHANGED\n").hexdigest()
          and (root / items_out[0]["backupPath"]).read_bytes() == b"A-OLD\n"
          and (root / items_out[1]["backupPath"]).read_bytes() == b"B-OLD\n"
          and [e["type"] for e in journal] == ["intent", "item", "item", "confirm"]
          and all(e["chainOk"] for e in journal)
          and temp_files(root) == [],
          {"txId": batch.get("txId"), "items": [(i["path"], i["oldFingerprint"][:15], i["newFingerprint"][:15]) for i in items_out],
           "journal": [e["type"] for e in journal]})
    EXTRAS["multiSuccess"] = {"txId": batch.get("txId"), "items": items_out,
                              "journal": [e["type"] for e in journal]}
    # M02 replay across new manager + conflict on different payload
    j_before = read_journal(root)
    backups_before = backup_files(root)
    m2 = FileTransactionManager(root)
    replay = m2.commit_batch(items, idempotency_key="batch-k1")
    conflict = m2.commit_batch([{"path": "coll/a.csv", "data": b"DIFF\n"},
                                {"path": "coll/b.csv", "data": b"B-NEW\n"}],
                               idempotency_key="batch-k1")
    check("M02_batch_replay_across_restart_and_key_conflict",
          replay.get("ok") and replay.get("idempotentReplay") is True
          and replay.get("txId") == batch.get("txId")
          and replay.get("items") == batch.get("items")
          and conflict.get("ok") is False and conflict["error"]["code"] == "idempotency_conflict"
          and len(read_journal(root)) == len(j_before)
          and backup_files(root) == backups_before
          and a.read_bytes() == b"A-NEW\n",
          {"replay": replay.get("idempotentReplay"), "conflict": conflict.get("error", {}).get("code")})
    # M03 batch prepare conflict atomic: no target touched, no state/backup
    root3 = make_root(workdir, "m03")
    x = make_file(root3, "coll/x.csv", b"X-OLD\n")
    y = make_file(root3, "coll/y.csv", b"Y-OLD\n")
    m3 = FileTransactionManager(root3)
    sy = m3.read_snapshot("coll/y.csv")["snapshot"]
    y.write_bytes(b"Y-EXTERNAL\n")
    x_before = snapshot_file(x)
    y_before = snapshot_file(y)
    m3conf = m3.commit_batch([{"path": "coll/x.csv", "data": b"X-NEW\n"},
                              {"path": "coll/y.csv", "data": b"Y-NEW\n",
                               "expected_fingerprint": sy["fingerprint"]}],
                             idempotency_key="batch-conf")
    check("M03_batch_prepare_conflict_prevents_any_target_change",
          m3conf.get("ok") is False and m3conf["error"]["code"] == "fingerprint_mismatch"
          and m3conf["error"]["recoverable"] is True
          and snapshot_file(x)["sha"] == x_before["sha"] and snapshot_file(x)["inode"] == x_before["inode"]
          and snapshot_file(y)["sha"] == y_before["sha"] and y.read_bytes() == b"Y-EXTERNAL\n"
          and not (root3 / ".labarchive_txn").exists() and backup_files(root3) == [],
          {"error": m3conf.get("error", {}).get("code"), "details": m3conf.get("error", {}).get("details")})

    # M04 mid-batch failure compensation
    root4 = make_root(workdir, "m04")
    p1 = make_file(root4, "coll/one.csv", b"ONE-OLD\n")
    p2 = make_file(root4, "coll/two.csv", b"TWO-OLD\n")
    before1 = snapshot_file(p1)
    before2 = snapshot_file(p2)
    m4 = FileTransactionManager(root4)

    def fail_second(index, rel):
        if index == 1:
            raise OSError("injected disk failure at item 1")
    failed = m4.commit_batch([{"path": "coll/one.csv", "data": b"ONE-NEW\n"},
                              {"path": "coll/two.csv", "data": b"TWO-NEW\n"}],
                             idempotency_key="batch-fail",
                             hooks={"before_replace": fail_second})
    after1 = snapshot_file(p1)
    after2 = snapshot_file(p2)
    j4 = read_journal(root4)
    check("M04_mid_batch_failure_compensates_replaced_item_and_reports_status",
          failed.get("ok") is False and failed["error"]["code"] == "internal_error"
          and failed["error"]["recoverable"] is True and failed["error"]["actions"] == ["retry"]
          and failed["error"]["reason"] == "io_failure"
          and p1.read_bytes() == b"ONE-OLD\n" and p1.stat().st_mode & 0o777 == before1["mode"]
          and p2.read_bytes() == b"TWO-OLD\n" and after2["inode"] == before2["inode"]
          and failed["error"]["details"]["reason"] == "io_failure"
          and any(x.get("status") == "rolled_back" for x in failed["error"]["details"].get("items", []))
          and any(x.get("status") == "untouched" for x in failed["error"]["details"].get("items", []))
          and [e["type"] for e in j4] == ["intent", "item", "rollback"]
          and temp_files(root4) == [],
          {"error": failed.get("error", {}).get("code"),
           "items": failed.get("error", {}).get("details", {}).get("items"),
           "journal": [e["type"] for e in j4]})
    EXTRAS["multiFailure"] = {"error": failed.get("error", {}).get("code"),
                              "reason": failed.get("error", {}).get("reason"),
                              "items": failed.get("error", {}).get("details", {}).get("items"),
                              "journal": [e["type"] for e in j4],
                              "targetsRestored": [p1.read_bytes().decode(), p2.read_bytes().decode()]}

    # M05 partial multi-target crash at replace (child exits after first replace), recover + retry
    root5 = make_root(workdir, "m05")
    m1 = make_file(root5, "coll/a.csv", b"A-OLD\n")
    m2 = make_file(root5, "coll/b.csv", b"B-OLD\n")
    init_a = snapshot_file(m1); init_b = snapshot_file(m2)
    child = run_child(["--root", str(root5), "--stage", "replace", "--mode", "multi",
                       "--target", "coll/a.csv", "--target2", "coll/b.csv",
                       "--key", "multi-crash"])
    after_child_a = snapshot_file(m1); after_child_b = snapshot_file(m2)
    rec = FileTransactionManager(root5).recover_pending()
    after_rec_a = snapshot_file(m1); after_rec_b = snapshot_file(m2)
    m5b = FileTransactionManager(root5)
    retry = m5b.commit_batch([{"path": "coll/a.csv", "data": b"NEW-CONTENT\n"},
                              {"path": "coll/b.csv", "data": b"NEW-CONTENT-2\n"}],
                             idempotency_key="multi-crash")
    j5 = read_journal(root5)
    check("M05_partial_multi_crash_rolls_back_first_and_leaves_second_old",
          child.returncode == 17 and after_child_a["bytes"] == b"NEW-CONTENT"
          and after_child_b["bytes"] == b"B-OLD\n"
          and rec.get("ok") and rec.get("conflicts") == [] and len(rec.get("recovered", [])) == 1
          and rec["recovered"][0]["status"] == "rolled_back"
          and after_rec_a["bytes"] == b"A-OLD\n" and after_rec_b["bytes"] == b"B-OLD\n"
          and after_rec_b["inode"] == init_b["inode"]
          and retry.get("ok") and m1.read_bytes() == b"NEW-CONTENT\n"
          and m2.read_bytes() == b"NEW-CONTENT-2\n"
          and temp_files(root5) == []
          and any(e["type"] == "rollback" for e in j5)
          and j5[-1]["type"] == "confirm",
          {"childRc": child.returncode,
           "afterChild": [after_child_a["bytes"].decode(), after_child_b["bytes"].decode()],
           "recovered": rec.get("recovered"),
           "journalTypes": [e["type"] for e in j5]})
    EXTRAS["multiCrashReplace"] = {
        "childRc": child.returncode,
        "afterChild": [after_child_a["bytes"].decode("utf-8"), after_child_b["bytes"].decode("utf-8")],
        "recovered": rec.get("recovered"),
        "retryOk": retry.get("ok"),
        "journalTypes": [e["type"] for e in j5],
    }


# =========================================================================
# T04: three crash stages, each 10 iterations + unsafe recovery
# =========================================================================
def run_t04(schema, workdir: Path):
    stages = {"prepare": "T04_01_prepare_crash_10x", "replace": "T04_02_replace_crash_10x",
              "log_confirm": "T04_03_log_confirm_crash_10x"}
    all_details = {}
    for stage, cid in stages.items():
        details = []
        all_ok = True
        for i in range(10):
            root = make_root(workdir, f"t04-{stage}-{i:02d}")
            p = make_file(root, "exp/data.csv", b"T04-OLD\n")
            old_snap = snapshot_file(p)
            key = f"t04-{stage}-{i}"
            child = run_child(["--root", str(root), "--stage", stage, "--mode", "single",
                               "--target", "exp/data.csv", "--content", "T04-NEW",
                               "--key", key])
            target_after_child = snapshot_file(p)
            m = FileTransactionManager(root)
            rec = m.recover_pending()
            target_after_rec = snapshot_file(p)
            pre_retry_state = {
                "stateDirExists": (root / ".labarchive_txn").exists(),
                "backups": backup_files(root),
                "temps": temp_files(root),
            }
            retry = m.write_file("exp/data.csv", b"T04-RETRY\n", idempotency_key=key) \
                if stage != "log_confirm" else m.write_file("exp/data.csv", b"T04-NEW",
                                                             idempotency_key=key)
            backups = pre_retry_state["backups"]
            journal = read_journal(root)
            if stage == "prepare":
                ok = (child.returncode == 17
                      and target_after_child["bytes"] == b"T04-OLD\n"
                      and target_after_child["inode"] == old_snap["inode"]
                      and not pre_retry_state["stateDirExists"]
                      and pre_retry_state["backups"] == []
                      and pre_retry_state["temps"] == []
                      and rec.get("ok") and rec.get("recovered") == []
                      and rec.get("pending") == 0
                      and retry.get("ok") and p.read_bytes() == b"T04-RETRY\n")
            elif stage == "replace":
                ok = (child.returncode == 17
                      and target_after_child["bytes"] == b"T04-NEW"
                      and rec.get("ok") and rec.get("conflicts") == []
                      and len(rec.get("recovered", [])) == 1
                      and rec["recovered"][0]["status"] == "rolled_back"
                      and target_after_rec["bytes"] == b"T04-OLD\n"
                      and temp_files(root) == []
                      and len(backups) >= 1
                      and any(Path(b).read_bytes() == b"T04-OLD\n" for b in backups)
                      and retry.get("ok") and p.read_bytes() == b"T04-RETRY\n"
                      and any(e["type"] == "rollback" for e in journal)
                      and journal[-1]["type"] == "confirm")
            else:
                ok = (child.returncode == 17
                      and target_after_child["bytes"] == b"T04-NEW"
                      and rec.get("ok") and rec.get("recovered") == []
                      and rec.get("conflicts") == [] and rec.get("pending") == 0
                      and target_after_rec["bytes"] == b"T04-NEW"
                      and retry.get("ok") and retry.get("idempotentReplay") is True
                      and p.read_bytes() == b"T04-NEW"
                      and len(backups) == 1
                      and Path(backups[0]).read_bytes() == b"T04-OLD\n"
                      and [e["type"] for e in journal if e["type"] == "confirm"].__len__() == 1)
            if not ok:
                all_ok = False
            details.append({"iter": i, "ok": ok, "childRc": child.returncode,
                            "afterChildBytes": target_after_child["bytes"].decode("utf-8", "replace"),
                            "afterRecoverBytes": target_after_rec["bytes"].decode("utf-8", "replace"),
                            "recovered": rec.get("recovered"),
                            "retryOk": retry.get("ok"),
                            "retryReplay": retry.get("idempotentReplay")})
        all_details[stage] = details
        check(cid, all_ok and len(details) == 10,
              {"iterations": 10, "passed": sum(1 for d in details if d["ok"]),
               "failure": next((d for d in details if not d["ok"]), None)})
    EXTRAS["t04"] = all_details

    # T04 unsafe recovery: external modification after crash must stop rollback
    rootu = make_root(workdir, "t04-unsafe")
    pu = make_file(rootu, "exp/data.csv", b"UNSAFE-OLD\n")
    child = run_child(["--root", str(rootu), "--stage", "replace", "--mode", "single",
                       "--target", "exp/data.csv", "--content", "UNSAFE-NEW",
                       "--key", "t04-unsafe"])
    target_after_child = snapshot_file(pu)
    pu.write_bytes(b"EXTERNAL-AFTER-CRASH\n")
    ext_snap = snapshot_file(pu)
    mu = FileTransactionManager(rootu)
    rec = mu.recover_pending()
    after = snapshot_file(pu)
    backups = backup_files(rootu)
    journal = read_journal(rootu)
    check("T04_04_unsafe_recovery_stops_on_external_change_keeps_backup",
          child.returncode == 17 and target_after_child["bytes"] == b"UNSAFE-NEW"
          and rec.get("ok") and len(rec.get("conflicts", [])) >= 1
          and rec["conflicts"][0]["reason"] == "external_modified_after_crash"
          and rec["conflicts"][0]["path"] == "exp/data.csv"
          and after["bytes"] == b"EXTERNAL-AFTER-CRASH\n" and after["sha"] == ext_snap["sha"]
          and after["inode"] == ext_snap["inode"]
          and any(Path(b).read_bytes() == b"UNSAFE-OLD\n" for b in backups)
          and any(e["type"] == "conflict" for e in journal)
          and all(e["chainOk"] for e in journal),
          {"conflicts": rec.get("conflicts"), "targetPreserved": after["bytes"].decode("utf-8"),
           "journalTypes": [e["type"] for e in journal]})
    EXTRAS["t04Unsafe"] = {"conflict": rec.get("conflicts"), "targetPreserved": after["bytes"].decode("utf-8"),
                           "backupPreserved": [str(Path(b).relative_to(rootu)) for b in backups],
                           "journalTypes": [e["type"] for e in journal]}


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
    boundary = run_boundary(schema)
    run_single(schema, workdir)
    run_multi(schema, workdir)
    run_t04(schema, workdir)
    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "IO-01", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed,
        "scope": "single atomic write/backup/conflict/guards, multi-target receipt+compensation, T04 prepare/replace/log_confirm crash recovery, unsafe recovery",
        "results": RESULTS,
    }
    (out_dir / "02-fileio-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "03-single-write-restore.json").write_text(
        json.dumps({"task": "IO-01", "scenario": "single write atomic/backup/mode/inode + restore",
                    "result": {"singleWrite": EXTRAS.get("singleWrite"),
                               "restore": EXTRAS.get("restore")}},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "04-conflicts-and-guards.json").write_text(
        json.dumps({"task": "IO-01", "scenario": "fingerprint/stat/staged conflicts, cancel, guards",
                    "result": {"conflictFingerprint": EXTRAS.get("conflictFingerprint"),
                               "conflictStaged": EXTRAS.get("conflictStaged"),
                               "boundary": boundary}},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "05-multitarget-compensation.json").write_text(
        json.dumps({"task": "IO-01", "scenario": "multi-target success/replay/failure compensation/partial crash",
                    "result": {"multiSuccess": EXTRAS.get("multiSuccess"),
                               "multiFailure": EXTRAS.get("multiFailure"),
                               "multiCrashReplace": EXTRAS.get("multiCrashReplace")}},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "06-t04-crash-stages.json").write_text(
        json.dumps({"task": "IO-01", "scenario": "T04 prepare/replace/log_confirm crash stages x10 + unsafe recovery",
                    "result": {"t04": EXTRAS.get("t04"), "t04Unsafe": EXTRAS.get("t04Unsafe")}},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "07-journal-and-receipts.json").write_text(
        json.dumps({"task": "IO-01", "scenario": "journal record types and receipts",
                    "result": {"singleWrite": EXTRAS.get("singleWrite"),
                               "multiSuccess": EXTRAS.get("multiSuccess"),
                               "multiFailure": EXTRAS.get("multiFailure")}},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY IO-01 pass=%d fail=%d contractVersion=1.0.0" % (passed, failed))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
