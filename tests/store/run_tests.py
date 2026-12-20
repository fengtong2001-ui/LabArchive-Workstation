#!/usr/bin/env python3
"""STORE-01 tests: transaction log, memory store, concurrency/stale rejection, idempotency,
T04 draft restart and prepare/replace/log_confirm crash recovery (stdlib only, sandbox only).

Run from repository root:
  python3 tests/store/run_tests.py --workdir <fresh dir> --out-dir <fresh dir>
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests" / "contracts"))

from core.project import CONTRACT_VERSION, ProjectStore, SimulatedCrash, TransactionLog  # noqa: E402
from core.project.log import GENESIS as LOG_GENESIS  # noqa: E402
from schema_validator import validate as validate_schema  # noqa: E402

FIXED_CLOCK = "2026-12-16T10:00:00+08:00"
CLOCK = lambda: FIXED_CLOCK  # noqa: E731
RESULTS = []


def check(cid, ok, detail=""):
    text = detail if isinstance(detail, str) else json.dumps(detail, ensure_ascii=False)
    if len(text) > 800:
        text = text[:800] + "..."
    RESULTS.append({"id": cid, "ok": bool(ok), "detail": text})
    print(("PASS " if ok else "FAIL ") + cid + ((" | " + text[:320]) if detail else ""))
    return bool(ok)


def sha_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_schema():
    return json.loads((ROOT / "contracts" / "schemas" / "pact-v1.schema.json").read_text(encoding="utf-8"))


def validate_def(schema, def_name, payload):
    return validate_schema(payload, {"$ref": "#/$defs/" + def_name}, schema)


def run_child(args):
    cmd = [sys.executable, str(HERE / "crash_child.py")] + args
    return subprocess.run(cmd, cwd=str(ROOT), text=True, capture_output=True, timeout=60)


def make_original(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return sha_file(path)


def dir_snapshot(path: Path):
    out = {}
    for p in sorted(path.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(path))] = sha_file(p)
    return out


# =========================================================================
# S: boundary / contracts / original write closed
# =========================================================================
def run_boundary(workdir: Path, schema):
    check("S01_contract_version", CONTRACT_VERSION == "1.0.0", CONTRACT_VERSION)

    # imports of core/project must be stdlib only (no shell/hosts/contracts/GUI/network/engines)
    allowed = {"__future__", "json", "hashlib", "os", "tempfile", "threading", "datetime",
               "pathlib", "copy", "typing", "math"}
    forbidden_extra = {"shell", "hosts", "tkinter", "PyQt5", "PyQt6", "PySide6", "AppKit",
                       "WebKit", "objc", "subprocess", "socket", "urllib", "http", "requests",
                       "openpyxl", "docx", "pptx", "univer"}
    bad = []
    for fp in sorted((ROOT / "core" / "project").glob("*.py")):
        tree = ast.parse(fp.read_text(encoding="utf-8"), filename=str(fp))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split(".")[0]
                    if top in forbidden_extra or top not in allowed:
                        bad.append((fp.name, a.name))
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0:
                    top = (node.module or "").split(".")[0]
                    if top in forbidden_extra or top not in allowed:
                        bad.append((fp.name, node.module))
    check("S02_core_project_stdlib_only_no_gui_shell", not bad, bad)

    # original file sentinel untouched and original write gate closed
    base = workdir / "boundary"
    original_dir = base / "original"
    original = original_dir / "记录.md"
    original_text = "# 原件\n真实记录不可写。\n"
    h_before = make_original(original, original_text)
    before_entries = sorted(os.listdir(original_dir))
    sandbox = base / "sandbox"
    store = ProjectStore(sandbox, clock=CLOCK)
    reg = store.register_asset(locator="original/记录.md", content=original_text,
                               fingerprint=h_before, asset_id="asset:doc:main",
                               title="记录.md")
    check("S03_register_asset_contract_valid",
          reg.get("ok") is True
          and not validate_def(schema, "Asset", reg["asset"])
          and not validate_def(schema, "Revision", reg["revision"]),
          {"assetId": reg.get("assetId"), "revision": reg.get("revisionId")})
    gate = store.attempt_original_write("asset:doc:main", "非法覆盖")
    gate_errors = validate_def(schema, "ErrorResponse", gate)
    check("S04_original_write_closed",
          gate.get("ok") is False and gate["error"]["code"] == "read_only"
          and gate["error"]["reason"] == "original_write_disabled"
          and not gate_errors and sha_file(original) == h_before
          and sorted(os.listdir(original_dir)) == before_entries,
          {"code": gate["error"]["code"], "reason": gate["error"]["reason"],
           "schemaErrors": gate_errors})
    # no files created outside sandbox (under base only original/ and sandbox/)
    top = sorted(os.listdir(base))
    check("S05_sandbox_containment",
          top == ["original", "sandbox"] and original.is_file()
          and sha_file(original) == h_before
          and store.recovery_report()["originalWriteEnabled"] is False,
          {"baseEntries": top})

    # log chain integrity and entry types after some operations
    s = store.open_session("asset:doc:main")
    store.apply_edit(s["sessionId"], "r1", "cmd-boundary-1", {"op": "appendText", "text": "草稿"})
    c = store.commit_session(s["sessionId"], "r1", "idem-boundary-1")
    log_path = sandbox / "tx" / "log.jsonl"
    lines = log_path.read_text(encoding="utf-8").splitlines()
    docs = [json.loads(line) for line in lines]
    chain_ok = True
    prev = LOG_GENESIS
    for i, doc in enumerate(docs, start=1):
        base_doc = {k: doc[k] for k in ("seq", "txId", "type", "record", "prevHash")}
        expect_cs = TransactionLog._checksum(prev, base_doc)
        if doc["seq"] != i or doc["prevHash"] != prev or doc["checksum"] != expect_cs:
            chain_ok = False
        prev = doc["checksum"]
    types = [d["type"] for d in docs]
    check("S06_log_chain_and_entry_types",
          chain_ok and types == ["project.init", "asset.register", "session.open",
                                 "draft.edit", "revision.commit"]
          and c.get("ok") is True,
          {"entries": len(docs), "types": types})
    # PACT Revision / error schema validity for conflict path
    conflict = store.apply_edit(s["sessionId"], "r1", "cmd-stale-check", {"op": "appendText", "text": "x"})
    conflict_schema = validate_def(schema, "ErrorResponse", conflict)
    check("S07_error_envelope_contract_valid",
          conflict.get("ok") is False and conflict["error"]["code"] == "version_conflict"
          and conflict["error"]["recoverable"] is True
          and conflict["error"]["actions"] == ["compare", "reload", "saveAs"]
          and not conflict_schema,
          {"code": conflict["error"]["code"], "schemaErrors": conflict_schema})
    store.close()
    return {"logEntries": len(docs), "originalUntouched": sha_file(original) == h_before}


# =========================================================================
# T04 draft restart (10 iterations)
# =========================================================================
def run_t04_draft_restart(workdir: Path, schema):
    details = []
    all_ok = True
    for i in range(10):
        label = f"iter{i:02d}"
        base_dir = workdir / "t04-draft" / label
        original = base_dir / "original" / "记录.md"
        h_orig = make_original(original, f"原件哨兵-{label}\n")
        sandbox = base_dir / "sandbox"
        base_content = f"基线-{label}\n"
        setup = ProjectStore(sandbox, clock=CLOCK)
        reg = setup.register_asset(locator="original/记录.md", content=base_content,
                                   fingerprint=h_orig, asset_id="asset:doc:main",
                                   title="记录.md")
        sess = setup.open_session("asset:doc:main")
        if not reg.get("ok") or not sess.get("ok"):
            all_ok = False
        setup.close()
        child = run_child(["--mode", "draft_restart", "--sandbox", str(sandbox),
                           "--session", sess["sessionId"], "--base", "r1"])
        expected = base_content + "已确认草稿甲\n已确认草稿乙"
        store = ProjectStore(sandbox, clock=CLOCK)
        info = store.session_info(sess["sessionId"])
        report = store.recovery_report()
        ok = (child.returncode == 17 and info.get("ok") is True
              and info.get("draftText") == expected and info.get("draftRev") == 2
              and info.get("tentative") is False and info.get("baseRev") == "r1"
              and report.get("tornTail") is None
              and report.get("originalWriteEnabled") is False
              and sha_file(original) == h_orig)
        commit = store.commit_session(sess["sessionId"], "r1", f"idem-draft-{label}")
        ok = ok and commit.get("ok") is True and commit.get("committedRevision") == "r2" \
            and commit.get("contentHash") == sha_text(expected) \
            and not validate_def(schema, "Revision", commit["revision"])
        rev1 = store.get_revision("asset:doc:main", "r1")
        rev2 = store.get_revision("asset:doc:main", "r2")
        ok = ok and rev1.get("content") == base_content and rev2.get("content") == expected \
            and rev2["revision"]["parent"] == "r1"
        entries_after_commit = len(store.log.entries)
        store.close()
        # reopen: revisions + idempotent replay + dispose persistence
        store2 = ProjectStore(sandbox, clock=CLOCK)
        r2_again = store2.get_revision("asset:doc:main", "r2")
        replay = store2.commit_session(sess["sessionId"], "r1", f"idem-draft-{label}")
        ok = ok and r2_again.get("content") == expected \
            and replay.get("ok") is True and replay.get("idempotentReplay") is True \
            and replay.get("transactionId") == commit.get("transactionId") \
            and len(store2.log.entries) == entries_after_commit \
            and sha_file(original) == h_orig
        disp = store2.dispose_session(sess["sessionId"], "close")
        store2.close()
        store3 = ProjectStore(sandbox, clock=CLOCK)
        info3 = store3.session_info(sess["sessionId"])
        after_disp = store3.apply_edit(sess["sessionId"], "r2", "cmd-after-dispose",
                                       {"op": "appendText", "text": "x"})
        ok = ok and disp.get("ok") is True and info3.get("disposed") is True \
            and after_disp.get("ok") is False and after_disp["error"]["code"] == "session_disposed"
        store3.close()
        if not ok:
            all_ok = False
        details.append({"iter": label, "ok": bool(ok), "childRc": child.returncode,
                        "draftRev": info.get("draftRev"), "tentative": info.get("tentative"),
                        "recoveredLen": len(info.get("draftText") or ""),
                        "committed": commit.get("committedRevision"),
                        "replay": replay.get("idempotentReplay"),
                        "logEntries": entries_after_commit})
    check("T04_draft_restart_10x", all_ok and len(details) == 10,
          {"passed": sum(1 for d in details if d["ok"]), "total": len(details),
           "failures": [d for d in details if not d["ok"]][:3]})
    check("T04_draft_confirmed_only_recovered",
          all(d["draftRev"] == 2 and d["tentative"] is False for d in details),
          {"draftRevs": sorted(set(d["draftRev"] for d in details))})
    check("T04_draft_reopen_idempotency_and_dispose",
          all(d["replay"] is True for d in details), {"iterations": len(details)})
    return {"iterations": details, "allOk": all_ok}


# =========================================================================
# C: concurrent stale rejection, draft isolation, idempotency
# =========================================================================
def run_concurrency(workdir: Path, schema):
    base = workdir / "concurrency"
    original = base / "original" / "记录.md"
    h_orig = make_original(original, "# 原件\n不可写\n")
    sandbox = base / "sandbox"
    clock = CLOCK
    store = ProjectStore(sandbox, clock=clock)
    store.register_asset(locator="original/记录.md", content="初始\n", fingerprint=h_orig,
                         asset_id="asset:doc:main", title="记录.md")

    # 1) isolated drafts + draft command idempotency
    s1 = store.open_session("asset:doc:main")["sessionId"]
    s2 = store.open_session("asset:doc:main")["sessionId"]
    e1 = store.apply_edit(s1, "r1", "cmd-A", {"op": "appendText", "text": "A"})
    e2 = store.apply_edit(s2, "r1", "cmd-B", {"op": "appendText", "text": "B"})
    info1 = store.session_info(s1)
    info2 = store.session_info(s2)
    check("C01_drafts_isolated_per_session",
          e1.get("ok") and e2.get("ok")
          and info1["draftText"] == "初始\nA" and info2["draftText"] == "初始\nB"
          and store.get_revision("asset:doc:main", "r1")["content"] == "初始\n",
          {"draft1": info1["draftText"], "draft2": info2["draftText"]})
    before_log = len(store.log.entries)
    e1_again = store.apply_edit(s1, "r1", "cmd-A", {"op": "appendText", "text": "A"})
    check("C02_draft_command_idempotency",
          e1_again.get("ok") is True and e1_again.get("idempotentReplay") is True
          and e1_again.get("draftRev") == e1.get("draftRev")
          and e1_again.get("text") == "初始\nA"
          and len(store.log.entries) == before_log,
          {"draftRev": e1_again.get("draftRev"), "logEntries": len(store.log.entries)})
    e1_conflict = store.apply_edit(s1, "r1", "cmd-A", {"op": "appendText", "text": "DIFF"})
    check("C02_draft_command_idempotency_conflict",
          e1_conflict.get("ok") is False
          and e1_conflict["error"]["code"] == "idempotency_conflict"
          and not validate_def(schema, "ErrorResponse", e1_conflict)
          and store.session_info(s1)["draftText"] == "初始\nA"
          and len(store.log.entries) == before_log,
          e1_conflict.get("error", {}).get("code"))

    # 2) stale commit/apply rejected without mutation
    c1 = store.commit_session(s1, "r1", "idem-A-1")
    log_after_c1 = len(store.log.entries)
    revs_after_c1 = list(store.revision_order["asset:doc:main"])
    stale_commit = store.commit_session(s2, "r1", "idem-B-1")
    stale_errors = validate_def(schema, "ErrorResponse", stale_commit)
    stale_apply = store.apply_edit(s2, "r1", "cmd-B-stale", {"op": "appendText", "text": "X"})
    check("C03_stale_commit_rejected",
          c1.get("ok") is True and c1.get("committedRevision") == "r2"
          and stale_commit.get("ok") is False
          and stale_commit["error"]["code"] == "version_conflict"
          and stale_commit["error"]["recoverable"] is True
          and stale_commit["error"]["actions"] == ["compare", "reload", "saveAs"]
          and stale_commit["error"]["details"]["expectedBaseRev"] == "r1"
          and stale_commit["error"]["details"]["currentRev"] == "r2"
          and stale_commit["error"]["details"]["sessionBaseRev"] == "r1"
          and not stale_errors
          and store.revision_order["asset:doc:main"] == revs_after_c1 == ["r1", "r2"]
          and len(store.log.entries) == log_after_c1
          and store.session_info(s2)["draftText"] == "初始\nB"
          and sha_file(original) == h_orig,
          {"code": stale_commit.get("error", {}).get("code"),
           "details": stale_commit.get("error", {}).get("details")})
    check("C04_stale_apply_rejected_no_log",
          stale_apply.get("ok") is False and stale_apply["error"]["code"] == "version_conflict"
          and len(store.log.entries) == log_after_c1
          and store.session_info(s2)["draftText"] == "初始\nB",
          stale_apply.get("error", {}).get("code"))
    # new session on r2 can edit/commit -> r3
    s3 = store.open_session("asset:doc:main")["sessionId"]
    e3 = store.apply_edit(s3, "r2", "cmd-C", {"op": "appendText", "text": "C"})
    c3 = store.commit_session(s3, "r2", "idem-C-1")
    check("C05_reload_new_session_continues",
          e3.get("ok") and c3.get("ok") and c3.get("committedRevision") == "r3"
          and store.get_revision("asset:doc:main", "r3")["content"] == "初始\nAC",
          {"revision": c3.get("committedRevision"),
           "content": store.get_revision("asset:doc:main", "r3").get("content")})

    # 3) commit idempotency replay + conflict after restart
    replay_before_restart = store.commit_session(s3, "r2", "idem-C-1")
    log_after_c3 = len(store.log.entries)
    store.close()
    store = ProjectStore(sandbox, clock=clock)
    replay_after_restart = store.commit_session(s3, "r2", "idem-C-1")
    check("C06_commit_idempotency_replay_after_restart",
          replay_before_restart.get("ok") and replay_before_restart.get("idempotentReplay") is True
          and replay_after_restart.get("ok") and replay_after_restart.get("idempotentReplay") is True
          and replay_after_restart.get("transactionId") == c3.get("transactionId")
          and replay_after_restart.get("committedRevision") == "r3"
          and len(store.log.entries) == log_after_c3,
          {"transactionId": replay_after_restart.get("transactionId"),
           "logEntries": len(store.log.entries)})
    # same key with changed draft -> conflict
    store.apply_edit(s3, "r3", "cmd-C2", {"op": "appendText", "text": "D"})
    idem_conflict = store.commit_session(s3, "r3", "idem-C-1")
    check("C07_idempotency_key_changed_payload_rejected",
          idem_conflict.get("ok") is False
          and idem_conflict["error"]["code"] == "idempotency_conflict"
          and len(store.log.entries) == log_after_c3 + 1  # only the draft.edit above added a log entry
          and store.get_revision("asset:doc:main")["content"] == "初始\nAC",
          idem_conflict.get("error", {}).get("code"))

    # 4) concurrent commits from 8 sessions on the same base r3
    sessions = [store.open_session("asset:doc:main")["sessionId"] for _ in range(8)]
    for idx, sid in enumerate(sessions):
        r = store.apply_edit(sid, "r3", f"race-draft-{idx}",
                             {"op": "appendText", "text": f"线程{idx}"})
        assert r.get("ok"), r
    log_before_race = len(store.log.entries)
    revs_before_race = list(store.revision_order["asset:doc:main"])
    barrier = threading.Barrier(8)
    race_results = [None] * 8

    def race_worker(i):
        barrier.wait()
        race_results[i] = store.commit_session(sessions[i], "r3", f"race-key-{i}")

    threads = [threading.Thread(target=race_worker, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    winners = [(i, r) for i, r in enumerate(race_results) if r.get("ok") is True]
    conflicts = [r for r in race_results if r.get("ok") is False
                 and r["error"]["code"] == "version_conflict"]
    winner_content = store.get_revision("asset:doc:main")["content"]
    check("C08_concurrent_same_base_single_winner",
          len(winners) == 1 and len(conflicts) == 7
          and all(r["error"]["actions"] == ["compare", "reload", "saveAs"] for r in conflicts)
          and store.current_rev["asset:doc:main"] == "r4"
          and store.revision_order["asset:doc:main"] == revs_before_race + ["r4"]
          and len(store.log.entries) == log_before_race + 1
          and winner_content == "初始\nAC线程" + str(winners[0][0]),
          {"winners": len(winners), "conflicts": len(conflicts),
           "winnerIndex": winners[0][0] if winners else None,
           "revision": store.current_rev["asset:doc:main"]})

    # 5) concurrent commits with the same idempotency key (one real commit, 7 replays)
    s_same = store.open_session("asset:doc:main")["sessionId"]
    store.apply_edit(s_same, "r4", "same-draft", {"op": "appendText", "text": "+同键"})
    log_before_same = len(store.log.entries)
    barrier2 = threading.Barrier(8)
    same_results = [None] * 8

    def same_worker(i):
        barrier2.wait()
        same_results[i] = store.commit_session(s_same, "r4", "shared-idem-key")

    threads2 = [threading.Thread(target=same_worker, args=(i,)) for i in range(8)]
    for t in threads2:
        t.start()
    for t in threads2:
        t.join()
    fresh = [r for r in same_results if r.get("ok") and r.get("idempotentReplay") is False]
    replays = [r for r in same_results if r.get("ok") and r.get("idempotentReplay") is True]
    tx_ids = {r.get("transactionId") for r in same_results}
    check("C09_concurrent_same_idempotency_key_one_commit",
          len(fresh) == 1 and len(replays) == 7 and len(tx_ids) == 1
          and all(r.get("committedRevision") == "r5" for r in same_results)
          and len(store.log.entries) == log_before_same + 1
          and store.get_revision("asset:doc:main")["content"].endswith("+同键"),
          {"fresh": len(fresh), "replays": len(replays), "revisions": len(store.revision_order["asset:doc:main"])})

    # 6) original write still closed after commits
    gate = store.attempt_original_write("asset:doc:main", "覆盖")
    check("C10_original_write_closed_after_commits",
          gate.get("ok") is False and gate["error"]["code"] == "read_only"
          and gate["error"]["reason"] == "original_write_disabled"
          and sha_file(original) == h_orig,
          gate.get("error", {}).get("reason"))
    store.close()
    return {
        "draftIsolation": {"s1": "初始\\nA", "s2": "初始\\nB"},
        "staleConflict": stale_commit.get("error"),
        "race": {"winners": len(winners), "conflicts": len(conflicts),
                 "revision": "r4", "winnerIndex": winners[0][0] if winners else None,
                 "winnerContent": winner_content},
        "sameKey": {"fresh": len(fresh), "replays": len(replays), "revision": "r5"},
        "finalRevision": store.recovery_report()["currentRevisions"].get("asset:doc:main"),
    }


# =========================================================================
# T04 crash stages: prepare / replace / log_confirm x 10 each
# =========================================================================
def run_t04_crash_stages(workdir: Path, schema):
    stage_details = {}
    all_stage_ok = True
    for stage in ["prepare", "replace", "log_confirm"]:
        details = []
        stage_ok = True
        for i in range(10):
            label = f"iter{i:02d}"
            base_dir = workdir / "t04-crash" / stage / label
            original = base_dir / "original" / "记录.md"
            h_orig = make_original(original, f"原件哨兵-{stage}-{label}\n")
            sandbox = base_dir / "sandbox"
            base_content = f"基线-{stage}-{label}\n"
            key = f"idem-{stage}-{label}"
            setup = ProjectStore(sandbox, clock=CLOCK)
            setup.register_asset(locator="original/记录.md", content=base_content,
                                 fingerprint=h_orig, asset_id="asset:doc:main",
                                 title="记录.md")
            sess = setup.open_session("asset:doc:main")
            edit = setup.apply_edit(sess["sessionId"], "r1", "cmd-confirmed",
                                    {"op": "appendText", "text": "已确认草稿"})
            expected = base_content + "已确认草稿"
            expected_hash = sha_text(expected)
            entries_before = len(setup.log.entries)
            setup.close()
            child = run_child(["--mode", "commit_crash", "--sandbox", str(sandbox),
                               "--session", sess["sessionId"], "--base", "r1",
                               "--key", key, "--stage", stage])
            store = ProjectStore(sandbox, clock=CLOCK)
            rep = store.recovery_report()
            info = store.session_info(sess["sessionId"])
            ok = (child.returncode == 17 and edit.get("ok") is True
                  and info.get("ok") is True and info.get("draftText") == expected
                  and sha_file(original) == h_orig
                  and rep.get("originalWriteEnabled") is False)
            outcome = {}
            if stage in ("prepare", "replace"):
                ok = ok and store.current_rev["asset:doc:main"] == "r1" \
                    and store.revision_order["asset:doc:main"] == ["r1"] \
                    and len(store.log.entries) == entries_before \
                    and store.get_revision("asset:doc:main", "r2").get("ok") is False \
                    and info.get("baseRev") == "r1" and info.get("draftRev") == 1
                blob_name = expected_hash + ".utf8"
                if stage == "prepare":
                    ok = ok and blob_name not in rep["orphanBlobs"]
                else:
                    blob_path = sandbox / "blobs" / blob_name
                    ok = ok and blob_name in rep["orphanBlobs"] and blob_path.is_file() \
                        and blob_path.read_text(encoding="utf-8") == expected
                retry = store.commit_session(sess["sessionId"], "r1", key)
                replay = store.commit_session(sess["sessionId"], "r1", key)
                ok = ok and retry.get("ok") is True and retry.get("committedRevision") == "r2" \
                    and retry.get("idempotentReplay") is False \
                    and replay.get("ok") is True and replay.get("idempotentReplay") is True \
                    and replay.get("transactionId") == retry.get("transactionId") \
                    and store.get_revision("asset:doc:main", "r2")["content"] == expected \
                    and len(store.log.entries) == entries_before + 1
                outcome = {"recoveredRevision": "r1", "afterRetry": "r2",
                           "orphanBeforeRetry": blob_name in rep["orphanBlobs"]}
            else:  # log_confirm
                last_entry = store.log.entries[-1]
                committed_tx = last_entry["record"]["receipt"]["transactionId"]
                ok = ok and store.current_rev["asset:doc:main"] == "r2" \
                    and store.revision_order["asset:doc:main"] == ["r1", "r2"] \
                    and len(store.log.entries) == entries_before + 1 \
                    and info.get("baseRev") == "r2" and info.get("draftRev") == 0 \
                    and store.get_revision("asset:doc:main", "r2")["content"] == expected \
                    and store.get_revision("asset:doc:main", "r2")["revision"]["hash"] == expected_hash \
                    and store.get_revision("asset:doc:main", "r1")["content"] == base_content \
                    and not validate_def(schema, "Revision", store.get_revision("asset:doc:main", "r2")["revision"]) \
                    and rep["orphanBlobs"] == []
                replay = store.commit_session(sess["sessionId"], "r1", key)
                ok = ok and replay.get("ok") is True and replay.get("idempotentReplay") is True \
                    and replay.get("committedRevision") == "r2" \
                    and replay.get("transactionId") == committed_tx \
                    and len(store.log.entries) == entries_before + 1
                outcome = {"recoveredRevision": "r2", "oldRevisionReadable": True,
                           "transactionId": committed_tx}
            if not ok:
                stage_ok = False
            details.append({"iter": label, "ok": bool(ok), "childRc": child.returncode,
                            "outcome": outcome})
        stage_details[stage] = {"passed": sum(1 for d in details if d["ok"]), "total": 10,
                                "ok": stage_ok,
                                "failures": [d for d in details if not d["ok"]][:3],
                                "sample": details[0] if details else None}
        check(f"T04_crash_{stage}_10x", stage_ok and len(details) == 10,
              {"passed": stage_details[stage]["passed"], "total": 10,
               "failures": stage_details[stage]["failures"]})
        if not stage_ok:
            all_stage_ok = False
    check("T04_crash_stages_all_30", all_stage_ok and sum(v["passed"] for v in stage_details.values()) == 30,
          {k: v["passed"] for k, v in stage_details.items()})
    return stage_details


# =========================================================================
# Torn / corrupt log tail recovery
# =========================================================================
def run_torn_recovery(workdir: Path, schema):
    results = []
    # 1) truncated partial JSON line tail
    base = workdir / "torn" / "partial"
    orig = base / "original" / "记录.md"
    h_orig = make_original(orig, "原件\n")
    sandbox = base / "sandbox"
    st = ProjectStore(sandbox, clock=CLOCK)
    st.register_asset(locator="original/记录.md", content="基线\n", fingerprint=h_orig,
                      asset_id="asset:doc:main")
    s = st.open_session("asset:doc:main")["sessionId"]
    st.apply_edit(s, "r1", "cmd-1", {"op": "appendText", "text": "内容1"})
    c = st.commit_session(s, "r1", "idem-torn-1")
    entries_before_torn = len(st.log.entries)
    st.close()
    log_path = sandbox / "tx" / "log.jsonl"
    partial = '{"seq":999,"txId":"tx999","type":"revision.commit","record":{"x":'.encode("utf-8")
    with open(log_path, "ab") as fh:
        fh.write(partial)
    st2 = ProjectStore(sandbox, clock=CLOCK)
    rep = st2.recovery_report()
    torn = rep.get("tornTail")
    qfile = sandbox / "tx" / torn["quarantineFile"] if torn else None
    ok_partial = (c.get("ok") is True and torn is not None and torn["bytes"] == len(partial)
                  and torn["validEntries"] == entries_before_torn
                  and qfile is not None and qfile.is_file() and qfile.read_bytes() == partial
                  and rep["lastSeq"] == entries_before_torn
                  and st2.get_revision("asset:doc:main")["content"] == "基线\n内容1"
                  and st2.session_info(s)["baseRev"] == "r2"
                  and sha_file(orig) == h_orig)
    # log file should be valid prefix only; new commit works and seq continues
    s2 = st2.open_session("asset:doc:main")["sessionId"]
    st2.apply_edit(s2, "r2", "cmd-2", {"op": "appendText", "text": "内容2"})
    c2 = st2.commit_session(s2, "r2", "idem-torn-2")
    seqs = [e["seq"] for e in st2.log.entries]
    ok_partial = ok_partial and c2.get("ok") is True and c2.get("committedRevision") == "r3" \
        and seqs == list(range(1, len(seqs) + 1)) \
        and st2.get_revision("asset:doc:main", "r3")["content"] == "基线\n内容1内容2"
    st2.close()
    results.append({"case": "partial_tail", "ok": bool(ok_partial), "torn": torn})
    check("T04_torn_partial_tail_quarantined_and_recovers", ok_partial,
          {"tornBytes": torn["bytes"] if torn else None, "validEntries": entries_before_torn})

    # 2) complete line with broken checksum tail
    base2 = workdir / "torn" / "checksum"
    orig2 = base2 / "original" / "记录.md"
    h2 = make_original(orig2, "原件2\n")
    sandbox2 = base2 / "sandbox"
    st3 = ProjectStore(sandbox2, clock=CLOCK)
    st3.register_asset(locator="original/记录.md", content="基线2\n", fingerprint=h2,
                       asset_id="asset:doc:main")
    s3 = st3.open_session("asset:doc:main")["sessionId"]
    st3.apply_edit(s3, "r1", "cmd-x", {"op": "appendText", "text": "X"})
    st3.commit_session(s3, "r1", "idem-corrupt-1")
    entries_before = len(st3.log.entries)
    st3.close()
    log_path2 = sandbox2 / "tx" / "log.jsonl"
    last_line = log_path2.read_text(encoding="utf-8").splitlines()[-1]
    tampered = json.loads(last_line)
    tampered["seq"] = entries_before + 1
    tampered["prevHash"] = json.loads(last_line)["checksum"]
    tampered["record"] = {"tampered": True}
    # deliberately keep old checksum -> chain/checksum invalid
    tampered_bytes = (json.dumps(tampered, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    with open(log_path2, "ab") as fh:
        fh.write(tampered_bytes)
    st4 = ProjectStore(sandbox2, clock=CLOCK)
    rep4 = st4.recovery_report()
    torn4 = rep4.get("tornTail")
    qfile4 = sandbox2 / "tx" / torn4["quarantineFile"] if torn4 else None
    ok_checksum = (torn4 is not None and torn4["bytes"] == len(tampered_bytes)
                   and torn4["validEntries"] == entries_before
                   and qfile4 is not None and qfile4.read_bytes() == tampered_bytes
                   and st4.get_revision("asset:doc:main")["content"] == "基线2\nX"
                   and st4.session_info(s3)["baseRev"] == "r2"
                   and len(st4.log.entries) == entries_before)
    s4 = st4.open_session("asset:doc:main")["sessionId"]
    st4.apply_edit(s4, "r2", "cmd-y", {"op": "appendText", "text": "Y"})
    c4 = st4.commit_session(s4, "r2", "idem-corrupt-2")
    ok_checksum = ok_checksum and c4.get("ok") is True and c4.get("committedRevision") == "r3"
    st4.close()
    results.append({"case": "bad_checksum_tail", "ok": bool(ok_checksum), "torn": torn4})
    check("T04_torn_bad_checksum_tail_quarantined_and_recovers", ok_checksum,
          {"tornBytes": torn4["bytes"] if torn4 else None, "validEntries": entries_before})
    return results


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

    boundary = run_boundary(workdir, schema)
    t04_draft = run_t04_draft_restart(workdir, schema)
    concurrency = run_concurrency(workdir, schema)
    crash_stages = run_t04_crash_stages(workdir, schema)
    torn = run_torn_recovery(workdir, schema)

    passed = sum(1 for r in RESULTS if r["ok"])
    failed = len(RESULTS) - passed
    summary = {
        "task": "STORE-01", "contractVersion": CONTRACT_VERSION,
        "platform": platform.platform(), "python": platform.python_version(),
        "ranAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "pass": passed, "fail": failed, "results": RESULTS,
    }
    (out_dir / "02-store-tests.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "03-t04-draft-restart.json").write_text(
        json.dumps({"task": "STORE-01", "scenario": "T04 draft restart (confirmed drafts survive, tentative lost, 10 iterations)",
                    "result": t04_draft}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "04-t04-crash-stages.json").write_text(
        json.dumps({"task": "STORE-01", "scenario": "T04 process termination at prepare/replace/log_confirm, 10 iterations each",
                    "stages": crash_stages}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "05-concurrency-idempotency.json").write_text(
        json.dumps({"task": "STORE-01", "scenario": "concurrent stale rejection and idempotency",
                    "boundary": boundary, "concurrency": concurrency}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "06-recovery-torn-log.json").write_text(
        json.dumps({"task": "STORE-01", "scenario": "torn/corrupt log tail quarantine and recovery",
                    "cases": torn}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("SUMMARY STORE-01 pass=%d fail=%d contractVersion=%s" % (passed, failed, CONTRACT_VERSION))
    raise SystemExit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
