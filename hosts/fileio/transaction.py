"""IO-01 single-file and multi-target file transactions with durable intents.

Pure stdlib, explicit authorized root only (never discovers user files).  Implements:
- durable checksummed journal (private state dir) with intent, per-item receipt,
  confirm/rollback/abort/conflict records
- single-file atomic write: validate/conflict checks -> durable intent -> private
  backup (old bytes, original mode) -> same-dir temp + fsync + readback verify ->
  optional coordinator hook -> atomic replace -> fsync dir -> item receipt -> confirm
- multi-target batch with per-item receipts, compensation on mid-batch failure, and
  crash recovery (prepare/replace/log_confirm) that safely rolls back unconfirmed
  intents or reports conflicts when external bytes changed (never blind overwrite)
- backup restore with expected-current fingerprint (stop on external modification)
"""
from __future__ import annotations

import copy
import hashlib
import json
import os

from .envelope import canonical_json, error_response, ok, sha256_bytes, sha256_text
from .port import GuardedRoot, PortError, fsync_dir, write_all


class TransactionCancelled(Exception):
    def __init__(self, reason="user_cancelled"):
        super().__init__(reason)
        self.reason = reason


class SimulatedCrash(RuntimeError):
    def __init__(self, stage):
        super().__init__(f"simulated crash at {stage}")
        self.stage = stage


class _Journal:
    def __init__(self, root, state_dir_name):
        self.root = root
        self.dir = os.path.join(root, state_dir_name)
        self.state_dir_name = state_dir_name
        self.path = os.path.join(self.dir, "journal.jsonl")
        self.entries = []
        self.prev = "0" * 64
        self.torn = None
        self._ensure_dir()
        if os.path.lexists(self.path):
            if os.path.islink(self.path) or not os.path.isfile(self.path):
                raise PortError("permission_denied", "journal file is unsafe",
                                reason="journal_unsafe", details={"path": self.state_dir_name})
            self._load()

    def _ensure_dir(self):
        if os.path.lexists(self.dir):
            if os.path.islink(self.dir):
                raise PortError("permission_denied", "transaction state dir is a symlink",
                                reason="state_dir_symlink", details={"path": self.state_dir_name})
            if not os.path.isdir(self.dir):
                raise PortError("permission_denied", "transaction state path is not a directory",
                                reason="state_dir_not_directory",
                                details={"path": self.state_dir_name})
            st = os.stat(self.dir, follow_symlinks=False)
            if (st.st_mode & 0o077) != 0 or st.st_uid != os.getuid():
                raise PortError("permission_denied", "transaction state dir is not private 0700",
                                reason="state_dir_not_private",
                                details={"modeOctal": format(st.st_mode & 0o777, "04o")})
        else:
            os.mkdir(self.dir, 0o700)
            os.chmod(self.dir, 0o700)
            fsync_dir(self.root)

    def _load(self):
        data = open(self.path, "rb").read()
        entries = []
        offset = 0
        valid_end = 0
        torn_offset = None
        prev = "0" * 64
        n = len(data)
        while offset < n:
            nl = data.find(b"\n", offset)
            if nl < 0:
                torn_offset = offset
                break
            line_start = offset
            raw = data[offset:nl]
            offset = nl + 1
            try:
                doc = json.loads(raw.decode("utf-8"))
            except Exception:
                torn_offset = line_start
                break
            if not isinstance(doc, dict) or not all(k in doc for k in ("seq", "type", "data", "prevHash", "checksum")):
                torn_offset = line_start
                break
            base = {"seq": doc["seq"], "type": doc["type"], "data": doc["data"]}
            expected = sha256_text(prev + "|" + canonical_json(base))
            if doc["seq"] != len(entries) + 1 or doc["prevHash"] != prev or doc["checksum"] != expected:
                torn_offset = line_start
                break
            entries.append(doc)
            prev = doc["checksum"]
            valid_end = offset
        self.entries = entries
        self.prev = prev
        if torn_offset is not None:
            torn = data[torn_offset:]
            qpath = self.path + ".torn." + str(torn_offset)
            try:
                with open(qpath, "wb") as fh:
                    fh.write(torn)
                    fh.flush()
                    os.fsync(fh.fileno())
                with open(self.path, "wb") as fh:
                    fh.write(data[:valid_end])
                    fh.flush()
                    os.fsync(fh.fileno())
                self.torn = {"offset": torn_offset, "bytes": len(torn),
                             "quarantineFile": os.path.basename(qpath),
                             "validEntries": len(entries)}
            except OSError:
                self.torn = {"offset": torn_offset, "bytes": len(torn), "quarantineFile": None,
                             "validEntries": len(entries)}

    def append(self, rec_type, data):
        seq = len(self.entries) + 1
        base = {"seq": seq, "type": rec_type, "data": data}
        checksum = sha256_text(self.prev + "|" + canonical_json(base))
        doc = {"seq": seq, "type": rec_type, "data": data,
               "prevHash": self.prev, "checksum": checksum}
        line = (json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                + "\n").encode("utf-8")
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            write_all(fd, line)
            os.fsync(fd)
        finally:
            os.close(fd)
        fsync_dir(self.dir)
        self.entries.append(doc)
        self.prev = checksum
        return doc


def _normalize_fp(value):
    if isinstance(value, dict):
        value = value.get("fingerprint") or value.get("sha256")
    if not isinstance(value, str) or not value:
        return None
    return value[7:] if value.startswith("sha256:") else value


STAT_KEYS = ("sha256", "size", "mode", "nlink", "inode", "device", "mtimeNs")


def _stat_diff(expected, current):
    diffs = {}
    if not isinstance(expected, dict):
        return diffs
    for key in STAT_KEYS:
        if key in expected and expected[key] != current.get(key):
            diffs[key] = {"expected": expected[key], "current": current.get(key)}
    return diffs


class FileTransactionManager:
    def __init__(self, root, state_dir_name=".labarchive_txn",
                 backup_dir_name=".labarchive_backups"):
        self.port = GuardedRoot(root, backup_dir_name=backup_dir_name)
        self.root = self.port.root
        self.state_dir_name = state_dir_name
        self.trace_seq = 0
        self.journal = None
        self.txs = {}
        self.confirmed = {}
        self._tx_seq = 0
        self._restore_seq = 0
        self._auto_key_seq = 0
        self._load_existing()

    # ---------------- helpers ----------------
    def _trace(self):
        self.trace_seq += 1
        return f"fileio-{self.trace_seq:04d}"

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    def _load_existing(self):
        sdir = os.path.join(self.root, self.state_dir_name)
        if not os.path.lexists(sdir):
            return
        self.journal = _Journal(self.root, self.state_dir_name)
        self._replay(self.journal.entries)

    def _replay(self, entries):
        self.txs = {}
        self.confirmed = {}
        max_tx = 0
        for e in entries:
            typ = e["type"]
            data = e["data"]
            txid = data.get("txId")
            if txid:
                try:
                    max_tx = max(max_tx, int(str(txid).split("-")[-1]))
                except ValueError:
                    pass
            if typ == "intent":
                self.txs[txid] = {"intent": copy.deepcopy(data), "items": [],
                                  "confirm": None, "terminal": None, "terminalInfo": None}
            elif typ == "item":
                tx = self.txs.setdefault(txid, {"intent": None, "items": [],
                                                "confirm": None, "terminal": None,
                                                "terminalInfo": None})
                tx["items"].append(copy.deepcopy(data))
            elif typ == "confirm":
                tx = self.txs.setdefault(txid, {"intent": None, "items": [],
                                                "confirm": None, "terminal": None,
                                                "terminalInfo": None})
                tx["confirm"] = copy.deepcopy(data)
                tx["terminal"] = "committed"
                tx["terminalInfo"] = copy.deepcopy(data)
                self.confirmed[data.get("idempotencyKey")] = {
                    "txId": txid, "payloadHash": data.get("payloadHash"),
                    "receipt": copy.deepcopy(data.get("receipt")),
                }
            elif typ in ("rollback", "abort", "conflict"):
                tx = self.txs.setdefault(txid, {"intent": None, "items": [],
                                                "confirm": None, "terminal": None,
                                                "terminalInfo": None})
                tx["terminal"] = typ
                tx["terminalInfo"] = copy.deepcopy(data)
        self._tx_seq = max_tx

    def _reload(self):
        if os.path.lexists(os.path.join(self.root, self.state_dir_name)):
            self.journal = _Journal(self.root, self.state_dir_name)
            self._replay(self.journal.entries)
        else:
            self.journal = None
            self.txs = {}
            self.confirmed = {}

    def _journal_write(self):
        if self.journal is None:
            self.journal = _Journal(self.root, self.state_dir_name)
        return self.journal

    def _maybe_crash(self, stage, crash_at, crash_cb):
        if crash_at != stage:
            return
        if crash_cb is not None:
            crash_cb(stage)
            return
        raise SimulatedCrash(stage)

    def _call_hook(self, hooks, name, *args):
        if not isinstance(hooks, dict):
            return None
        fn = hooks.get(name)
        if callable(fn):
            return fn(*args)
        return None

    def _snapshot_or_error(self, rel):
        try:
            return self.port.snapshot(rel), None
        except PortError as exc:
            return None, exc.response(self._trace())

    # ---------------- read-only API ----------------
    def read_snapshot(self, rel_path):
        try:
            return ok(snapshot=self.port.snapshot(rel_path))
        except PortError as exc:
            return exc.response(self._trace())

    def read_file(self, rel_path):
        try:
            snap, data = self.port.read_bytes(rel_path)
            return ok(snapshot=snap, bytes=data)
        except PortError as exc:
            return exc.response(self._trace())

    def list_transactions(self):
        out = []
        for txid, tx in self.txs.items():
            intent = tx.get("intent") or {}
            out.append({"txId": txid, "status": tx.get("terminal") or "pending",
                        "idempotencyKey": intent.get("idempotencyKey"),
                        "itemCount": len(intent.get("items") or []),
                        "confirmed": tx.get("confirm") is not None})
        return ok(transactions=out, journalTorn=self.journal.torn if self.journal else None)

    # ---------------- backup restore ----------------
    def restore_from_backup(self, rel_path, backup_path, expected_current_fingerprint,
                            idempotency_key=None, hooks=None, coordinator=None):
        try:
            rel, full = self.port.resolve(rel_path)
            bsnap, bdata = self.port.read_bytes(backup_path)
            current = self.port.snapshot(rel)
        except PortError as exc:
            return exc.response(self._trace())
        if not isinstance(expected_current_fingerprint, str) or not expected_current_fingerprint:
            return self._err("invalid_request",
                             "expected_current_fingerprint is required for safe restore",
                             reason="invalid_request")
        exp = _normalize_fp(expected_current_fingerprint)
        if _normalize_fp(current["fingerprint"]) != exp:
            return self._err("fingerprint_mismatch",
                             "current file differs from expected fingerprint; restore stopped",
                             reason="external_modified",
                             details={"path": rel, "expectedFingerprint": expected_current_fingerprint,
                                      "currentFingerprint": current["fingerprint"],
                                      "backupPath": bsnap["path"]},
                             recoverable=True, actions=("compare", "reload", "saveAs"))
        res = self.commit_batch([{"path": rel, "data": bdata,
                                  "expected_fingerprint": current["fingerprint"]}],
                                idempotency_key=idempotency_key, hooks=hooks,
                                coordinator=coordinator)
        if res.get("ok"):
            res["restoredFromBackup"] = bsnap["path"]
            res["restoredFingerprint"] = bsnap["fingerprint"]
        return res

    # ---------------- commit batch / single write ----------------
    def write_file(self, rel_path, data, expected_fingerprint=None, expected_stat=None,
                   idempotency_key=None, crash_at=None, crash_cb=None, hooks=None,
                   coordinator=None):
        item = {"path": rel_path, "data": data}
        if expected_fingerprint is not None:
            item["expected_fingerprint"] = expected_fingerprint
        if expected_stat is not None:
            item["expected_stat"] = expected_stat
        return self.commit_batch([item], idempotency_key=idempotency_key,
                                 crash_at=crash_at, crash_cb=crash_cb, hooks=hooks,
                                 coordinator=coordinator)

    def _payload_hash(self, normalized):
        summary = []
        for it in normalized:
            exp_stat = it.get("expected_stat")
            exp_stat_norm = None
            if isinstance(exp_stat, dict):
                exp_stat_norm = {k: exp_stat.get(k) for k in sorted(exp_stat.keys())}
            summary.append({"path": it["rel"],
                            "newFingerprint": it["newFingerprint"],
                            "expectedFingerprint": it.get("expected_fingerprint"),
                            "expectedStat": exp_stat_norm})
        return sha256_text(canonical_json(summary))

    def commit_batch(self, items, idempotency_key=None, crash_at=None, crash_cb=None,
                     hooks=None, coordinator=None):
        if not isinstance(items, list) or not items:
            return self._err("invalid_request", "items must be a non-empty list",
                             reason="invalid_request")
        if idempotency_key is None:
            self._auto_key_seq += 1
            idempotency_key = f"auto-{self._auto_key_seq}"
        elif not isinstance(idempotency_key, str) or not idempotency_key:
            return self._err("invalid_request", "idempotency_key must be non-empty string",
                             reason="invalid_request")
        # normalize request
        normalized = []
        seen_paths = set()
        for idx, raw in enumerate(items):
            if not isinstance(raw, dict):
                return self._err("invalid_request", "each item must be an object",
                                 reason="invalid_request")
            try:
                rel = self.port.normalize_rel(raw.get("path"))
            except PortError as exc:
                return exc.response(self._trace())
            if rel in seen_paths:
                return self._err("invalid_request", f"duplicate target path {rel!r}",
                                 reason="duplicate_path")
            seen_paths.add(rel)
            data = raw.get("data", raw.get("content"))
            if isinstance(data, str):
                data = data.encode("utf-8")
            if not isinstance(data, (bytes, bytearray)):
                return self._err("invalid_request", "item data/content must be bytes or string",
                                 reason="invalid_data")
            data = bytes(data)
            normalized.append({
                "index": idx, "raw_path": raw.get("path"), "rel": rel, "data": data,
                "newSha": sha256_bytes(data), "newFingerprint": "sha256:" + sha256_bytes(data),
                "expected_fingerprint": raw.get("expected_fingerprint"),
                "expected_stat": copy.deepcopy(raw.get("expected_stat")),
            })
        payload_hash = self._payload_hash(normalized)
        if idempotency_key in self.confirmed:
            rec = self.confirmed[idempotency_key]
            if rec.get("payloadHash") != payload_hash:
                return self._err("idempotency_conflict",
                                 "idempotencyKey reused with different file payload",
                                 reason="idempotency_conflict",
                                 details={"idempotencyKey": idempotency_key})
            replay = copy.deepcopy(rec["receipt"])
            replay["idempotentReplay"] = True
            return ok(**replay)

        # prepare validation (no disk side effects yet)
        plans = []
        try:
            for n in normalized:
                rel = n["rel"]
                snap, old_data = self.port.read_bytes(rel)
                if snap["sha256"] != sha256_bytes(old_data):
                    raise PortError("validation_failed", "target changed while reading",
                                    reason="read_race", details={"path": rel},
                                    recoverable=True, actions=("reload",))
                expected_fp = n.get("expected_fingerprint")
                if expected_fp is not None:
                    exp = _normalize_fp(expected_fp)
                    if exp is None or exp != snap["sha256"]:
                        raise PortError("fingerprint_mismatch",
                                        "file changed externally; refusing to overwrite",
                                        reason="stale_fingerprint",
                                        details={"path": rel, "expectedFingerprint": expected_fp,
                                                 "currentFingerprint": snap["fingerprint"]},
                                        recoverable=True,
                                        actions=("compare", "reload", "saveAs"))
                expected_stat = n.get("expected_stat")
                if expected_stat is not None:
                    diffs = _stat_diff(expected_stat, snap)
                    if diffs:
                        raise PortError("version_conflict",
                                        "file snapshot changed externally; refusing to overwrite",
                                        reason="stale_stat",
                                        details={"path": rel, "differences": diffs,
                                                 "currentFingerprint": snap["fingerprint"]},
                                        recoverable=True,
                                        actions=("compare", "reload", "saveAs"))
                rel2, full = self.port.resolve(rel)
                self.port.validate_writable_target(rel2, full, snap)
                plans.append({"index": n["index"], "path": rel, "full": full,
                              "oldData": old_data, "oldSnap": snap,
                              "newData": n["data"], "newSha": n["newSha"],
                              "newFingerprint": n["newFingerprint"]})
        except PortError as exc:
            return exc.response(self._trace())

        # crash stage prepare: nothing persisted or mutated yet
        try:
            self._maybe_crash("prepare", crash_at, crash_cb)
        except SimulatedCrash:
            raise
        # cancel before any disk change
        try:
            cancelled = self._call_hook(hooks, "cancel_before")
        except TransactionCancelled as exc:
            return self._err("run_cancelled", "file transaction cancelled by caller",
                             reason=exc.reason or "user_cancelled", recoverable=True,
                             actions=("retry",))
        if cancelled:
            return self._err("run_cancelled", "file transaction cancelled by caller",
                             reason="user_cancelled", recoverable=True, actions=("retry",))

        try:
            journal = self._journal_write()
        except PortError as exc:
            return exc.response(self._trace())
        self._tx_seq += 1
        txid = f"tx-{self._tx_seq}"
        for p in plans:
            base = os.path.basename(p["full"])
            p["mode"] = p["oldSnap"]["mode"]
            p["modeOctal"] = p["oldSnap"]["modeOctal"]
            p["backupName"] = f"{base}.{txid}.{p['index']}.bak"
            p["backupDirFull"] = self.port.backup_dir_for(os.path.dirname(p["full"]))
            p["backupFull"] = os.path.join(p["backupDirFull"], p["backupName"])
            p["backupRel"] = os.path.relpath(p["backupFull"], self.root).replace(os.sep, "/")
            p["tempName"] = f".{base}.labarchive-tmp.{txid}.{p['index']}"
            p["tempFull"] = os.path.join(os.path.dirname(p["full"]), p["tempName"])
            p["tempRel"] = os.path.relpath(p["tempFull"], self.root).replace(os.sep, "/")
        intent_items = []
        for p in plans:
            intent_items.append({
                "index": p["index"], "path": p["path"],
                "oldFingerprint": p["oldSnap"]["fingerprint"],
                "oldSha256": p["oldSnap"]["sha256"],
                "newFingerprint": p["newFingerprint"],
                "newSize": len(p["newData"]), "mode": p["mode"],
                "modeOctal": p["modeOctal"],
                "inodeBefore": p["oldSnap"]["inode"],
                "backupPath": p["backupRel"], "tempPath": p["tempRel"],
            })
        intent_data = {"txId": txid, "idempotencyKey": idempotency_key,
                       "payloadHash": payload_hash, "items": intent_items}
        journal.append("intent", intent_data)
        self.txs[txid] = {"intent": copy.deepcopy(intent_data), "items": [],
                          "confirm": None, "terminal": None, "terminalInfo": None}
        created_backup_files = []
        created_backup_dirs = []
        replaced = []
        temp_created = []

        def cleanup_backups_if_no_replace():
            for path in created_backup_files:
                self.port.unlink_if_safe(path)
            for d in reversed(created_backup_dirs):
                self.port.remove_empty_dir(d)

        def cleanup_temps():
            for t in temp_created:
                self.port.unlink_if_safe(t)

        def append_terminal(kind, data):
            journal.append(kind, data)
            tx = self.txs.setdefault(txid, {"intent": intent_data, "items": [],
                                            "confirm": None, "terminal": None,
                                            "terminalInfo": None})
            tx["terminal"] = kind
            tx["terminalInfo"] = copy.deepcopy(data)

        def restore_target(p, expected_current):
            """Restore one target from its backup if current matches written content."""
            cur = self.port.snapshot(p["path"])
            if cur["fingerprint"] == p["oldSnap"]["fingerprint"]:
                return {"path": p["path"], "status": "already_old",
                        "fingerprint": cur["fingerprint"]}
            if cur["fingerprint"] != p["newFingerprint"]:
                return {"path": p["path"], "status": "external_conflict",
                        "currentFingerprint": cur["fingerprint"],
                        "oldFingerprint": p["oldSnap"]["fingerprint"],
                        "newFingerprint": p["newFingerprint"],
                        "backupPath": p["backupRel"]}
            bsnap, bdata = self.port.read_bytes(p["backupRel"])
            if bsnap["fingerprint"] != p["oldSnap"]["fingerprint"]:
                raise PortError("validation_failed", "backup fingerprint mismatch",
                                reason="backup_corrupt", details={"path": p["path"]},
                                recoverable=True, actions=("retry",))
            self._atomic_replace_data(p["path"], p["full"], bdata, p["mode"])
            after = self.port.snapshot(p["path"])
            if after["fingerprint"] != p["oldSnap"]["fingerprint"]:
                raise PortError("validation_failed", "rollback readback mismatch",
                                reason="rollback_mismatch", details={"path": p["path"]})
            return {"path": p["path"], "status": "rolled_back",
                    "fingerprint": after["fingerprint"]}

        def compensate(reason, details=None, error=None):
            nonlocal replaced
            items_status = []
            conflicts = []
            for p in plans:
                if p["index"] not in replaced:
                    items_status.append({"path": p["path"], "status": "untouched"})
                    continue
                try:
                    r = restore_target(p, p["newFingerprint"])
                except Exception as exc:
                    r = {"path": p["path"], "status": "rollback_failed",
                         "error": str(exc),
                         "backupPath": p["backupRel"]}
                items_status.append(r)
                if r["status"] == "external_conflict":
                    conflicts.append(r)
            cleanup_temps()
            data = {"txId": txid, "reason": reason, "items": items_status,
                    "conflicts": conflicts}
            if details:
                data["details"] = details
            if error:
                data["error"] = error
            append_terminal("rollback", data)
            if conflicts:
                return self._err("commit_conflict",
                                 "rollback stopped: external modification detected",
                                 reason="external_modified_during_rollback",
                                 details=data, recoverable=True,
                                 actions=("compare", "reload", "saveAs"))
            if error is not None:
                return self._err("internal_error", "file transaction failed; compensated",
                                 reason=reason, details=data, recoverable=True,
                                 actions=("retry",))
            if isinstance(details, dict) and details.get("_port_error") is not None:
                pe = details["_port_error"]
                out = pe.response(self._trace())
                out["error"]["details"]["rollback"] = data
                return out
            return self._err("version_conflict",
                             "file transaction aborted; no changes left",
                             reason=reason, details=data, recoverable=True,
                             actions=("compare", "reload", "saveAs"))

        try:
            # backup phase
            for p in plans:
                parent = os.path.dirname(p["full"])
                bdir_existed = os.path.lexists(p["backupDirFull"])
                self.port.ensure_backup_dir(parent)
                if not bdir_existed:
                    created_backup_dirs.append(p["backupDirFull"])
                bpath = self.port.create_backup(parent, p["backupName"], p["oldData"], p["mode"])
                if bpath != p["backupFull"]:
                    raise PortError("validation_failed", "backup path mismatch",
                                    reason="backup_path_mismatch")
                created_backup_files.append(bpath)
                self._call_hook(hooks, "after_backup", p["index"], p["path"])
            # external modification recheck after backups/hook (before temp/replace)
            for p in plans:
                cur = self.port.snapshot(p["path"])
                if cur["fingerprint"] != p["oldSnap"]["fingerprint"]:
                    pe = PortError("fingerprint_mismatch",
                                   "file changed externally during write; aborting",
                                   reason="external_modified_during_write",
                                   details={"path": p["path"],
                                            "expectedFingerprint": p["oldSnap"]["fingerprint"],
                                            "currentFingerprint": cur["fingerprint"]},
                                   recoverable=True,
                                   actions=("compare", "reload", "saveAs"))
                    raise pe
                diffs = _stat_diff(p["oldSnap"], cur)
                if diffs:
                    pe = PortError("version_conflict",
                                   "file snapshot changed externally during write; aborting",
                                   reason="external_modified_during_write",
                                   details={"path": p["path"], "differences": diffs,
                                            "currentFingerprint": cur["fingerprint"]},
                                   recoverable=True,
                                   actions=("compare", "reload", "saveAs"))
                    raise pe
            # write temp candidates
            for p in plans:
                temp, tname = self.port.create_temp_candidate(
                    p["path"], p["full"], p["newData"], p["mode"], txid, p["index"])
                p["tempFullActual"] = temp
                temp_created.append(temp)
            # replace loop
            coord = coordinator
            for p in plans:
                cur = self.port.snapshot(p["path"])
                if cur["fingerprint"] != p["oldSnap"]["fingerprint"]:
                    pe = PortError("fingerprint_mismatch",
                                   "file changed externally before replace; aborting",
                                   reason="external_modified_during_write",
                                   details={"path": p["path"],
                                            "expectedFingerprint": p["oldSnap"]["fingerprint"],
                                            "currentFingerprint": cur["fingerprint"]},
                                   recoverable=True,
                                   actions=("compare", "reload", "saveAs"))
                    details = {"_port_error": pe, "item": p["path"]}
                    return compensate("external_conflict", details=details)
                self._call_hook(hooks, "before_replace", p["index"], p["path"])
                op = lambda tp=p["tempFullActual"], fp=p["full"], r=p["path"]: self.port.replace_temp(tp, fp, r)
                if callable(coord):
                    coord(p["full"], p["path"], op)
                else:
                    op()
                if p["tempFullActual"] in temp_created:
                    temp_created.remove(p["tempFullActual"])
                after = self.port.snapshot(p["path"])
                if after["fingerprint"] != p["newFingerprint"]:
                    raise PortError("validation_failed", "post-replace readback mismatch",
                                    reason="readback_mismatch", details={"path": p["path"]})
                replaced.append(p["index"])
                item_receipt = {
                    "index": p["index"], "path": p["path"],
                    "oldFingerprint": p["oldSnap"]["fingerprint"],
                    "newFingerprint": p["newFingerprint"],
                    "size": len(p["newData"]), "mode": p["mode"],
                    "modeOctal": p["modeOctal"],
                    "backupPath": p["backupRel"],
                    "inodeBefore": p["oldSnap"]["inode"], "inodeAfter": after["inode"],
                    "status": "replaced",
                }
                p["itemReceipt"] = item_receipt
                item_record = {"txId": txid}
                item_record.update(item_receipt)
                journal.append("item", item_record)
                self._maybe_crash("replace", crash_at, crash_cb)
            # all replaced; verify and confirm
            item_receipts = [p["itemReceipt"] for p in plans]
            receipt = {
                "sessionId": "fileio",
                "txId": txid,
                "idempotencyKey": idempotency_key,
                "payloadHash": payload_hash,
                "status": "committed",
                "items": copy.deepcopy(item_receipts),
                "backupDirs": sorted({os.path.relpath(p["backupDirFull"], self.root).replace(os.sep, "/")
                                      for p in plans}),
                "journalPath": os.path.relpath(journal.path, self.root).replace(os.sep, "/"),
            }
            confirm_data = {"txId": txid, "idempotencyKey": idempotency_key,
                            "payloadHash": payload_hash,
                            "receipt": copy.deepcopy(receipt)}
            journal.append("confirm", confirm_data)
            self.confirmed[idempotency_key] = {"txId": txid, "payloadHash": payload_hash,
                                               "receipt": copy.deepcopy(receipt)}
            tx = self.txs[txid]
            tx["confirm"] = copy.deepcopy(confirm_data)
            tx["terminal"] = "committed"
            self._maybe_crash("log_confirm", crash_at, crash_cb)
            return ok(**copy.deepcopy(receipt), idempotentReplay=False)
        except TransactionCancelled as exc:
            if not replaced:
                cleanup_temps()
                cleanup_backups_if_no_replace()
                data = {"txId": txid, "reason": exc.reason or "user_cancelled"}
                append_terminal("abort", data)
                return self._err("run_cancelled", "file transaction cancelled",
                                 reason=exc.reason or "user_cancelled", recoverable=True,
                                 actions=("retry",))
            return compensate("cancelled")
        except PortError as exc:
            if not replaced:
                cleanup_temps()
                cleanup_backups_if_no_replace()
                data = {"txId": txid, "reason": exc.reason,
                        "code": exc.code, "details": exc.details}
                append_terminal("abort", data)
                out = exc.response(self._trace())
                out["error"]["details"]["abortedBeforeReplace"] = True
                return out
            return compensate("port_error", details={"_port_error": exc})
        except (OSError, SimulatedCrash) as exc:
            if isinstance(exc, SimulatedCrash):
                raise
            if not replaced:
                cleanup_temps()
                cleanup_backups_if_no_replace()
                data = {"txId": txid, "reason": "io_failure", "error": str(exc)}
                append_terminal("abort", data)
                return self._err("internal_error", f"file transaction I/O failure: {exc}",
                                 reason="io_failure", details=data, recoverable=True,
                                 actions=("retry",))
            return compensate("io_failure", error=str(exc))

    def _atomic_replace_data(self, rel, full, data, mode):
        # create temp candidate with unique suffix in same dir then atomic replace
        self._restore_seq += 1
        temp, _tname = self.port.create_temp_candidate(rel, full, data, mode, "restore",
                                                       self._restore_seq)
        self.port.replace_temp(temp, full, rel)
        snap = self.port.snapshot(rel)
        return snap

    # ---------------- crash recovery ----------------
    def recover_pending(self):
        try:
            self._reload()
        except PortError as exc:
            return exc.response(self._trace())
        if self.journal is None:
            return ok(recovered=[], conflicts=[], pending=0)
        recovered = []
        conflicts_all = []
        pending_found = False
        for txid, tx in list(self.txs.items()):
            if tx.get("terminal") is not None:
                continue
            intent = tx.get("intent") or {}
            pending_found = True
            items_status = []
            tx_conflicts = []
            for item in intent.get("items") or []:
                rel = item["path"]
                old_fp = item["oldFingerprint"]
                new_fp = item["newFingerprint"]
                # cleanup leftover temp safely
                self._cleanup_temp_rel(item.get("tempPath"))
                try:
                    cur = self.port.snapshot(rel)
                except PortError as exc:
                    tx_conflicts.append({"path": rel, "reason": "target_unavailable",
                                         "detail": exc.reason, "backupPath": item.get("backupPath")})
                    items_status.append({"path": rel, "status": "unavailable"})
                    continue
                if cur["fingerprint"] == new_fp:
                    try:
                        bsnap, bdata = self.port.read_bytes(item["backupPath"])
                        if bsnap["fingerprint"] != old_fp:
                            raise PortError("validation_failed", "backup fingerprint mismatch",
                                            reason="backup_corrupt")
                        self._atomic_replace_data(rel, os.path.join(self.root, *rel.split("/")),
                                                  bdata, int(item.get("mode", cur["mode"])))
                        after = self.port.snapshot(rel)
                        if after["fingerprint"] != old_fp:
                            raise PortError("validation_failed", "recovery rollback readback mismatch",
                                            reason="rollback_mismatch")
                        items_status.append({"path": rel, "status": "rolled_back",
                                             "fingerprint": old_fp,
                                             "backupPath": item["backupPath"]})
                    except PortError as exc:
                        tx_conflicts.append({"path": rel, "reason": "rollback_failed",
                                             "detail": exc.reason,
                                             "backupPath": item.get("backupPath")})
                        items_status.append({"path": rel, "status": "rollback_failed"})
                elif cur["fingerprint"] == old_fp:
                    items_status.append({"path": rel, "status": "already_old",
                                         "fingerprint": old_fp})
                else:
                    tx_conflicts.append({"path": rel,
                                         "reason": "external_modified_after_crash",
                                         "currentFingerprint": cur["fingerprint"],
                                         "oldFingerprint": old_fp,
                                         "newFingerprint": new_fp,
                                         "backupPath": item.get("backupPath")})
                    items_status.append({"path": rel, "status": "external_conflict",
                                         "currentFingerprint": cur["fingerprint"]})
            if tx_conflicts:
                rec = {"txId": txid, "status": "needs_review", "items": items_status,
                       "conflicts": tx_conflicts}
                self.journal.append("conflict", rec)
                tx["terminal"] = "conflict"
                tx["terminalInfo"] = copy.deepcopy(rec)
                recovered.append(rec)
                conflicts_all.extend(tx_conflicts)
            else:
                rec = {"txId": txid, "status": "rolled_back", "items": items_status}
                self.journal.append("rollback", rec)
                tx["terminal"] = "rollback"
                tx["terminalInfo"] = copy.deepcopy(rec)
                recovered.append(rec)
        pending = sum(1 for tx in self.txs.values() if tx.get("terminal") is None)
        return ok(recovered=recovered, conflicts=conflicts_all, pending=pending)

    def _cleanup_temp_rel(self, temp_rel):
        if not isinstance(temp_rel, str) or not temp_rel:
            return
        try:
            rel = self.port.normalize_rel(temp_rel)
        except PortError:
            return
        full = os.path.join(self.root, *rel.split("/"))
        if os.path.lexists(full) and not os.path.islink(full) and os.path.isfile(full):
            try:
                os.unlink(full)
                fsync_dir(os.path.dirname(full))
            except OSError:
                pass
