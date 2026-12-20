"""STORE-01 project store (first version): transaction log + in-memory index.

Capabilities:
- project sandbox only (all files under <sandbox>/tx and <sandbox>/blobs)
- original document writes intentionally closed (ORIGINAL_WRITE_ENABLED=False)
- append-only checksummed transaction log with torn-tail quarantine/replay
- immutable project revisions + content-addressed blobs in sandbox
- per-session isolated drafts persisted as confirmed draft.edit records
- optimistic concurrency: stale baseRev rejected with PACT version_conflict,
  no state/log mutation; thread-safe with a re-entrant lock
- idempotency: draft commandId and commit idempotencyKey replay receipts without a
  second mutation; conflicting payload under the same key is rejected
- crash injection hooks at prepare / replace / log_confirm for T04 tests
"""
from __future__ import annotations

import copy
import datetime
import hashlib
import os
import tempfile
import threading
from pathlib import Path

from .envelope import CONTRACT_VERSION, canonical_json, error_response, ok, sha256_hex
from .log import TransactionLog

ORIGINAL_WRITE_ENABLED = False


class ProjectStoreError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


class SimulatedCrash(RuntimeError):
    def __init__(self, stage):
        super().__init__(f"simulated crash at {stage}")
        self.stage = stage


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class ProjectStore:
    ORIGINAL_WRITE_ENABLED = False

    def __init__(self, sandbox, project_id="proj:lab:001", clock=None):
        self.sandbox = Path(sandbox).resolve()
        if self.sandbox.exists() and not self.sandbox.is_dir():
            raise ProjectStoreError("invalid_request", "sandbox path is not a directory")
        self.sandbox.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.clock = clock or _utc_now_iso
        self.project = None
        self.assets = {}
        self.asset_order = []
        self.revisions = {}
        self.revision_order = {}
        self.current_rev = {}
        self.sessions = {}
        self.idempotency = {}
        self._session_counter = 0
        self._trace_seq = 0
        self._recovery_warnings = []
        self._blobs_dir().mkdir(parents=True, exist_ok=True)
        self._tx_dir().mkdir(parents=True, exist_ok=True)
        self.log = TransactionLog(self._path("tx", "log.jsonl"))
        if not self.log.entries:
            self._init_project(project_id)
        else:
            self._replay()

    # ---------------- sandbox/path helpers ----------------
    def _path(self, *parts) -> Path:
        target = self.sandbox.joinpath(*parts).resolve()
        if target != self.sandbox and self.sandbox not in target.parents:
            raise ProjectStoreError("invalid_request", f"path escapes project sandbox: {parts!r}")
        return target

    def _tx_dir(self) -> Path:
        return self._path("tx")

    def _blobs_dir(self) -> Path:
        return self._path("blobs")

    def _trace(self) -> str:
        self._trace_seq += 1
        return f"store-{self._trace_seq:04d}"

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    # ---------------- blob store ----------------
    def _write_blob(self, content: str) -> str:
        data = content.encode("utf-8")
        digest = hashlib.sha256(data).hexdigest()
        target = self._path("blobs", digest + ".utf8")
        if target.exists():
            if self._read_blob(digest) != content:
                raise ProjectStoreError("validation_failed", "blob hash collision/corruption")
            return digest
        fd, tmp = tempfile.mkstemp(prefix=".blob-", suffix=".tmp", dir=str(self._blobs_dir()))
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
        return digest

    def _read_blob(self, digest: str) -> str:
        if not isinstance(digest, str) or "/" in digest or "\\" in digest or ".." in digest:
            raise ProjectStoreError("invalid_request", "invalid blob hash")
        p = self._path("blobs", digest + ".utf8")
        if not p.is_file():
            raise ProjectStoreError("not_found", f"blob missing: {digest}")
        data = p.read_bytes()
        got = hashlib.sha256(data).hexdigest()
        if got != digest:
            raise ProjectStoreError("validation_failed", f"blob hash mismatch: {digest}")
        return data.decode("utf-8")

    def _verify_blob(self, digest: str) -> str:
        return self._read_blob(digest)

    def _revision_content(self, asset_id: str, revision_id: str) -> str:
        try:
            meta = self.revisions[asset_id][revision_id]
        except KeyError:
            raise ProjectStoreError("not_found", f"revision {asset_id}/{revision_id} not found")
        return self._read_blob(meta["hash"])

    # ---------------- log / apply ----------------
    def _commit_record(self, record_type: str, record: dict):
        tx_id = f"tx{len(self.log.entries) + 1}"
        entry = self.log.append(tx_id, record_type, record)
        self._apply_record(record_type, record)
        return entry

    def _init_project(self, project_id: str):
        project = {"projectId": project_id, "contractVersion": CONTRACT_VERSION,
                   "storeSchema": "store-01.v1", "createdAt": self.clock()}
        self._commit_record("project.init", {"project": project})

    def _replay(self):
        for entry in self.log.entries:
            self._apply_record(entry["type"], entry["record"])

    def _apply_operation_text(self, text: str, operation: dict):
        if not isinstance(operation, dict):
            return None, ("invalid_request", "operation must be an object", "invalid_operation")
        op = operation.get("op")
        if op == "appendText":
            value = operation.get("text")
            if not isinstance(value, str) or value == "":
                return None, ("invalid_request", "appendText requires non-empty text", "invalid_operation")
            return text + value, None
        if op == "setText":
            value = operation.get("text")
            if not isinstance(value, str):
                return None, ("invalid_request", "setText requires text string", "invalid_operation")
            return value, None
        return None, ("invalid_request", f"unsupported operation {op!r}", "unsupported_operation")

    def _apply_record(self, record_type: str, record: dict):
        if record_type == "project.init":
            self.project = copy.deepcopy(record["project"])
            return
        if record_type == "asset.register":
            asset = copy.deepcopy(record["asset"])
            revision = copy.deepcopy(record["revision"])
            content_hash = record["contentHash"]
            if revision["hash"] != content_hash:
                raise ProjectStoreError("validation_failed", "revision/content hash mismatch")
            self._verify_blob(content_hash)
            asset_id = asset["assetId"]
            self.assets[asset_id] = asset
            if asset_id not in self.asset_order:
                self.asset_order.append(asset_id)
            self.revisions[asset_id] = {revision["revisionId"]: revision}
            self.revision_order[asset_id] = [revision["revisionId"]]
            self.current_rev[asset_id] = revision["revisionId"]
            return
        if record_type == "session.open":
            sess = copy.deepcopy(record["session"])
            asset_id = sess["assetId"]
            if asset_id not in self.assets:
                raise ProjectStoreError("not_found", f"asset {asset_id!r} missing during replay")
            base_rev = sess["baseRev"]
            content = self._revision_content(asset_id, base_rev)
            sid = sess["sessionId"]
            self.sessions[sid] = {
                "sessionId": sid,
                "assetId": asset_id,
                "baseRev": base_rev,
                "readOnly": bool(sess.get("readOnly", False)),
                "openedAt": sess.get("openedAt"),
                "title": sess.get("title"),
                "draftText": content,
                "draftRev": 0,
                "draftCommands": {},
                "tentativeText": None,
                "disposed": False,
                "disposeReason": None,
            }
            n = 0
            if sid.startswith("sess-"):
                try:
                    n = int(sid.split("-", 1)[1])
                except ValueError:
                    n = 0
            self._session_counter = max(self._session_counter, n)
            return
        if record_type == "draft.edit":
            sid = record["sessionId"]
            sess = self.sessions.get(sid)
            if sess is None:
                raise ProjectStoreError("not_found", f"session {sid!r} missing during replay")
            text, err = self._apply_operation_text(sess["draftText"], record["operation"])
            if err:
                raise ProjectStoreError(err[0], err[1])
            if sha256_hex(text) != record["receipt"]["contentHash"]:
                raise ProjectStoreError("validation_failed", "draft edit replay hash mismatch")
            sess["draftText"] = text
            sess["draftRev"] = record["draftRev"]
            sess["tentativeText"] = None
            sess["draftCommands"][record["commandId"]] = {
                "payloadHash": record["payloadHash"],
                "receipt": copy.deepcopy(record["receipt"]),
            }
            return
        if record_type == "revision.commit":
            asset_id = record["assetId"]
            if asset_id not in self.assets:
                raise ProjectStoreError("not_found", f"asset {asset_id!r} missing during replay")
            revision = copy.deepcopy(record["revision"])
            content_hash = record["contentHash"]
            if revision["hash"] != content_hash:
                raise ProjectStoreError("validation_failed", "revision/content hash mismatch")
            content = self._verify_blob(content_hash)
            asset_revs = self.revisions[asset_id]
            rid = revision["revisionId"]
            if rid in asset_revs:
                raise ProjectStoreError("invalid_command", f"duplicate revision {rid}")
            asset_revs[rid] = revision
            self.revision_order[asset_id].append(rid)
            self.current_rev[asset_id] = rid
            sid = record.get("sessionId")
            sess = self.sessions.get(sid)
            if sess is not None:
                sess["baseRev"] = rid
                sess["draftText"] = content
                sess["draftRev"] = 0
                sess["draftCommands"] = {}
                sess["tentativeText"] = None
            key = record["idempotencyKey"]
            self.idempotency[key] = {
                "payloadHash": record["payloadHash"],
                "receipt": copy.deepcopy(record["receipt"]),
            }
            return
        if record_type == "session.dispose":
            sid = record["sessionId"]
            sess = self.sessions.get(sid)
            if sess is None:
                raise ProjectStoreError("not_found", f"session {sid!r} missing during replay")
            sess["disposed"] = True
            sess["disposeReason"] = record.get("reason")
            return
        raise ProjectStoreError("validation_failed", f"unknown log record type {record_type!r}")

    # ---------------- assets / revisions ----------------
    def register_asset(self, locator: str, content: str = "", format: str = "mock.text",
                       title=None, fingerprint=None, asset_id=None):
        with self._lock:
            if not isinstance(content, str) or not isinstance(locator, str) or not locator:
                return self._err("invalid_request", "register_asset requires locator and text content",
                                 reason="invalid_request")
            aid = asset_id or f"asset-{len(self.assets) + 1}"
            if not isinstance(aid, str) or "/" in aid or ".." in aid or " " in aid:
                return self._err("invalid_request", "invalid assetId", reason="invalid_asset_id")
            if aid in self.assets:
                return self._err("invalid_command", f"asset {aid!r} already exists",
                                 reason="duplicate_asset", details={"assetId": aid})
            content_hash = self._write_blob(content)
            timestamp = self.clock()
            rev = {"revisionId": "r1", "assetId": aid, "parent": None,
                   "hash": content_hash, "createdAt": timestamp, "frozen": False}
            asset = {"projectId": self.project["projectId"], "assetId": aid,
                     "locator": locator, "fingerprint": fingerprint or content_hash,
                     "format": format, "title": title or aid}
            self._commit_record("asset.register", {"asset": asset, "revision": rev,
                                                   "contentHash": content_hash})
            return ok(assetId=aid, asset=copy.deepcopy(asset), revision=copy.deepcopy(rev),
                      revisionId="r1", contentHash=content_hash)

    def get_asset(self, asset_id: str):
        with self._lock:
            asset = self.assets.get(asset_id)
            if asset is None:
                return self._err("not_found", f"asset {asset_id!r} not found",
                                 details={"assetId": asset_id})
            return ok(asset=copy.deepcopy(asset), currentRevision=self.current_rev[asset_id],
                      revisions=[copy.deepcopy(self.revisions[asset_id][r])
                                 for r in self.revision_order[asset_id]])

    def get_revision(self, asset_id: str, revision_id=None):
        with self._lock:
            if asset_id not in self.assets:
                return self._err("not_found", f"asset {asset_id!r} not found",
                                 details={"assetId": asset_id})
            rid = revision_id or self.current_rev[asset_id]
            if rid not in self.revisions[asset_id]:
                return self._err("not_found", f"revision {rid!r} not found",
                                 details={"assetId": asset_id, "revisionId": rid})
            meta = self.revisions[asset_id][rid]
            content = self._read_blob(meta["hash"])
            return ok(assetId=asset_id, revisionId=rid, revision=copy.deepcopy(meta),
                      content=content, contentHash=meta["hash"])

    # ---------------- sessions / drafts ----------------
    def open_session(self, asset_id: str, read_only: bool = False, title=None):
        with self._lock:
            if asset_id not in self.assets:
                return self._err("not_found", f"asset {asset_id!r} not found",
                                 details={"assetId": asset_id})
            self._session_counter += 1
            sid = f"sess-{self._session_counter}"
            while sid in self.sessions:
                self._session_counter += 1
                sid = f"sess-{self._session_counter}"
            base = self.current_rev[asset_id]
            sess_rec = {"sessionId": sid, "assetId": asset_id, "baseRev": base,
                        "readOnly": bool(read_only), "openedAt": self.clock(),
                        "title": title or asset_id}
            self._commit_record("session.open", {"session": sess_rec})
            sess = self.sessions[sid]
            return ok(sessionId=sid, assetId=asset_id, baseRev=base,
                      readOnly=bool(read_only), draftRev=0, draftText=sess["draftText"],
                      baseContentHash=self.revisions[asset_id][base]["hash"])

    def session_info(self, session_id: str):
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return self._err("not_found", f"session {session_id!r} not found",
                                 details={"sessionId": session_id})
            text = sess["tentativeText"] if sess["tentativeText"] is not None else sess["draftText"]
            return ok(sessionId=session_id, assetId=sess["assetId"], baseRev=sess["baseRev"],
                      readOnly=sess["readOnly"], disposed=sess["disposed"],
                      draftRev=sess["draftRev"], draftText=sess["draftText"],
                      draftContentHash=sha256_hex(sess["draftText"]),
                      tentative=sess["tentativeText"] is not None,
                      tentativeText=sess["tentativeText"], effectiveText=text)

    def list_sessions(self):
        with self._lock:
            out = []
            for sid in sorted(self.sessions):
                s = self.sessions[sid]
                out.append({"sessionId": sid, "assetId": s["assetId"],
                            "baseRev": s["baseRev"], "readOnly": s["readOnly"],
                            "draftRev": s["draftRev"], "disposed": s["disposed"],
                            "draftText": s["draftText"],
                            "tentative": s["tentativeText"] is not None})
            return ok(sessions=out)

    def apply_edit(self, session_id: str, base_rev: str, command_id: str, operation: dict,
                   actor: str = "user"):
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return self._err("not_found", f"session {session_id!r} not found",
                                 details={"sessionId": session_id})
            if sess["disposed"]:
                return self._err("session_disposed", f"session {session_id!r} was disposed",
                                 reason="session_disposed", recoverable=False,
                                 actions=["reconnect"], details={"sessionId": session_id})
            if sess["readOnly"]:
                return self._err("read_only", "session is read-only", reason="read_only",
                                 actions=["none"])
            if not isinstance(command_id, str) or not command_id:
                return self._err("invalid_request", "commandId is required", reason="invalid_command")
            if not isinstance(base_rev, str) or not base_rev:
                return self._err("invalid_request", "baseRev is required", reason="invalid_request")
            payload_hash = sha256_hex(canonical_json({
                "sessionId": session_id, "baseRev": base_rev, "operation": operation,
            }))
            existing = sess["draftCommands"].get(command_id)
            if existing is not None:
                if existing["payloadHash"] != payload_hash:
                    return self._err("idempotency_conflict",
                                     "commandId reused with a different payload",
                                     reason="idempotency_conflict", details={"commandId": command_id})
                replay = copy.deepcopy(existing["receipt"])
                replay["idempotentReplay"] = True
                return replay
            asset_id = sess["assetId"]
            current = self.current_rev[asset_id]
            if base_rev != current or sess["baseRev"] != current:
                return self._err(
                    "version_conflict",
                    f"baseRev {base_rev!r} / session base {sess['baseRev']!r} does not match current {current!r}",
                    reason="stale_base_revision", recoverable=True,
                    actions=["compare", "reload", "saveAs"],
                    details={"baseRev": base_rev, "sessionBaseRev": sess["baseRev"],
                             "currentRev": current, "sessionId": session_id})
            if self.revisions[asset_id].get(current, {}).get("frozen"):
                return self._err("frozen_target", "current revision is frozen",
                                 reason="frozen_target", details={"revisionId": current})
            new_text, err = self._apply_operation_text(sess["draftText"], operation)
            if err:
                return self._err(err[0], err[1], reason=err[2])
            draft_rev = sess["draftRev"] + 1
            content_hash = sha256_hex(new_text)
            receipt = ok(sessionId=session_id, assetId=asset_id, commandId=command_id,
                         baseRev=base_rev, draftRev=draft_rev, contentHash=content_hash,
                         text=new_text, idempotentReplay=False)
            record = {
                "sessionId": session_id, "commandId": command_id, "baseRev": base_rev,
                "draftRev": draft_rev, "operation": copy.deepcopy(operation), "actor": actor,
                "timestamp": self.clock(), "payloadHash": payload_hash,
                "receipt": copy.deepcopy(receipt),
            }
            self._commit_record("draft.edit", record)
            return copy.deepcopy(receipt)

    def stage_tentative_edit(self, session_id: str, operation: dict):
        """In-memory tentative draft edit (NOT logged); lost on crash unless confirmed."""
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return self._err("not_found", f"session {session_id!r} not found",
                                 details={"sessionId": session_id})
            if sess["disposed"]:
                return self._err("session_disposed", "session was disposed", actions=["reconnect"])
            if sess["readOnly"]:
                return self._err("read_only", "session is read-only", reason="read_only")
            new_text, err = self._apply_operation_text(sess["draftText"], operation)
            if err:
                return self._err(err[0], err[1], reason=err[2])
            sess["tentativeText"] = new_text
            return ok(sessionId=session_id, tentative=True, text=new_text,
                      confirmedDraftRev=sess["draftRev"],
                      confirmedDraftText=sess["draftText"])

    def discard_tentative(self, session_id: str):
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return self._err("not_found", f"session {session_id!r} not found")
            had = sess["tentativeText"] is not None
            sess["tentativeText"] = None
            return ok(sessionId=session_id, discarded=had)

    def commit_session(self, session_id: str, expected_base_rev: str, idempotency_key: str,
                       actor: str = "user", crash_at=None, crash_cb=None):
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return self._err("not_found", f"session {session_id!r} not found",
                                 details={"sessionId": session_id})
            if sess["disposed"]:
                return self._err("session_disposed", f"session {session_id!r} was disposed",
                                 actions=["reconnect"], details={"sessionId": session_id})
            if sess["readOnly"]:
                return self._err("read_only", "session is read-only", reason="read_only")
            if not isinstance(idempotency_key, str) or not idempotency_key:
                return self._err("invalid_request", "idempotencyKey is required",
                                 reason="invalid_idempotency_key")
            asset_id = sess["assetId"]
            content = sess["draftText"]
            content_hash = sha256_hex(content)
            payload_hash = sha256_hex(canonical_json({
                "sessionId": session_id, "assetId": asset_id,
                "expectedBaseRev": expected_base_rev, "contentHash": content_hash,
            }))
            existing = self.idempotency.get(idempotency_key)
            if existing is not None:
                if existing["payloadHash"] != payload_hash:
                    return self._err("idempotency_conflict",
                                     "idempotencyKey reused with a different request payload",
                                     reason="idempotency_conflict",
                                     details={"idempotencyKey": idempotency_key,
                                              "sessionId": session_id})
                replay = copy.deepcopy(existing["receipt"])
                replay["idempotentReplay"] = True
                return replay
            current = self.current_rev[asset_id]
            if expected_base_rev != current or sess["baseRev"] != current:
                return self._err(
                    "version_conflict",
                    f"expected base {expected_base_rev!r} / session base {sess['baseRev']!r} "
                    f"does not match current {current!r}",
                    reason="stale_base_revision", recoverable=True,
                    actions=["compare", "reload", "saveAs"],
                    details={"expectedBaseRev": expected_base_rev,
                             "sessionBaseRev": sess["baseRev"], "currentRev": current,
                             "sessionId": session_id})
            if self.revisions[asset_id].get(current, {}).get("frozen"):
                return self._err("frozen_target", "current revision is frozen",
                                 reason="frozen_target", details={"revisionId": current})
            tx_index = len(self.log.entries) + 1
            transaction_id = f"tx{tx_index}"
            new_rev_id = f"r{len(self.revisions[asset_id]) + 1}"
            revision_meta = {
                "revisionId": new_rev_id, "assetId": asset_id, "parent": current,
                "hash": content_hash, "createdAt": self.clock(), "frozen": False,
            }
            receipt = ok(sessionId=session_id, assetId=asset_id, revisionId=new_rev_id,
                         previousRevision=current, committedRevision=new_rev_id,
                         contentHash=content_hash, idempotencyKey=idempotency_key,
                         transactionId=transaction_id, revision=copy.deepcopy(revision_meta),
                         idempotentReplay=False)
            record = {
                "sessionId": session_id, "assetId": asset_id, "revision": revision_meta,
                "previousRevision": current, "contentHash": content_hash,
                "idempotencyKey": idempotency_key, "payloadHash": payload_hash,
                "actor": actor, "timestamp": self.clock(), "receipt": copy.deepcopy(receipt),
            }
            self._maybe_crash(crash_at, "prepare", crash_cb)
            written_hash = self._write_blob(content)
            if written_hash != content_hash:
                raise ProjectStoreError("validation_failed", "blob hash mismatch")
            self._maybe_crash(crash_at, "replace", crash_cb)
            self.log.append(transaction_id, "revision.commit", record)
            self._maybe_crash(crash_at, "log_confirm", crash_cb)
            self._apply_record("revision.commit", record)
            return copy.deepcopy(receipt)

    @staticmethod
    def _maybe_crash(crash_at, stage, crash_cb):
        if crash_at == stage:
            if crash_cb is not None:
                crash_cb(stage)
            else:
                raise SimulatedCrash(stage)

    def dispose_session(self, session_id: str, reason: str = "close"):
        with self._lock:
            sess = self.sessions.get(session_id)
            if sess is None:
                return self._err("not_found", f"session {session_id!r} not found",
                                 details={"sessionId": session_id})
            if sess["disposed"]:
                return self._err("session_disposed", "session already disposed",
                                 reason="already_disposed", actions=["reconnect"],
                                 details={"sessionId": session_id})
            self._commit_record("session.dispose", {"sessionId": session_id, "reason": reason,
                                                    "timestamp": self.clock()})
            return ok(sessionId=session_id, disposed=True, reason=reason)

    # ---------------- original write gate / recovery info ----------------
    def attempt_original_write(self, asset_id: str, data):
        with self._lock:
            if asset_id not in self.assets:
                return self._err("not_found", f"asset {asset_id!r} not found",
                                 details={"assetId": asset_id})
            return self._err("read_only", "original document writes are disabled in STORE-01",
                             reason="original_write_disabled", details={"assetId": asset_id},
                             actions=["none"], recoverable=False)

    def recovery_report(self):
        with self._lock:
            referenced = set()
            for aid, revs in self.revisions.items():
                for meta in revs.values():
                    referenced.add(meta["hash"])
            orphans = []
            blobs_dir = self._blobs_dir()
            if blobs_dir.is_dir():
                for fp in sorted(blobs_dir.iterdir()):
                    if fp.is_file():
                        name = fp.name
                        stem = name[:-5] if name.endswith(".utf8") else name
                        if stem not in referenced:
                            orphans.append(name)
            return ok(
                projectId=self.project["projectId"] if self.project else None,
                sandbox=str(self.sandbox),
                originalWriteEnabled=self.ORIGINAL_WRITE_ENABLED,
                logEntries=len(self.log.entries), lastSeq=self.log.last_seq,
                tornTail=copy.deepcopy(self.log.torn_report),
                recoveredSessions=sorted(self.sessions.keys()),
                activeSessions=[sid for sid, s in sorted(self.sessions.items()) if not s["disposed"]],
                orphanBlobs=orphans,
                currentRevisions={aid: self.current_rev[aid] for aid in self.asset_order},
                warnings=list(self._recovery_warnings),
            )

    def close(self):
        return None
