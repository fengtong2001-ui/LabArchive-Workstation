"""Append-only JSONL transaction log with checksum chain and torn-tail recovery."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .envelope import canonical_json, sha256_hex

GENESIS = "0" * 64
_REQUIRED_KEYS = ("seq", "txId", "type", "record", "prevHash", "checksum")


class TransactionLog:
    """Sandbox-local durable log.

    Each line: {seq, txId, type, record, prevHash, checksum}; checksum covers
    (prevHash + "|" + canonical_json(base_fields)). A torn/corrupt tail is quarantined
    to a sibling file (never silently discarded) and the log is truncated to the last
    valid complete record so replay is deterministic.
    """

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            with open(self.path, "wb") as fh:
                fh.flush()
                os.fsync(fh.fileno())
        self.entries = []
        self.torn_report = None
        self._recover()

    @staticmethod
    def _checksum(prev_hash: str, base: dict) -> str:
        return sha256_hex(prev_hash + "|" + canonical_json(base))

    def _recover(self):
        data = self.path.read_bytes()
        entries = []
        offset = 0
        valid_end = 0
        torn_offset = None
        prev_hash = GENESIS
        n = len(data)
        while offset < n:
            nl = data.find(b"\n", offset)
            if nl < 0:
                torn_offset = offset
                break
            raw_line = data[offset:nl]
            line_start = offset
            offset = nl + 1
            try:
                doc = json.loads(raw_line.decode("utf-8"))
            except Exception:
                torn_offset = line_start
                break
            if not isinstance(doc, dict) or any(k not in doc for k in _REQUIRED_KEYS):
                torn_offset = line_start
                break
            base = {k: doc[k] for k in ("seq", "txId", "type", "record", "prevHash")}
            expected_checksum = self._checksum(prev_hash, base)
            if (doc["seq"] != len(entries) + 1 or doc["prevHash"] != prev_hash
                    or doc["checksum"] != expected_checksum):
                torn_offset = line_start
                break
            entries.append(doc)
            prev_hash = doc["checksum"]
            valid_end = offset
        self.entries = entries
        if torn_offset is not None:
            torn_bytes = data[torn_offset:]
            qpath = self.path.with_name(self.path.name + ".torn." + str(torn_offset))
            if qpath.exists():
                i = 1
                while self.path.with_name(self.path.name + ".torn." + str(torn_offset) + "." + str(i)).exists():
                    i += 1
                qpath = self.path.with_name(self.path.name + ".torn." + str(torn_offset) + "." + str(i))
            with open(qpath, "wb") as qf:
                qf.write(torn_bytes)
                qf.flush()
                os.fsync(qf.fileno())
            with open(self.path, "wb") as fh:
                fh.write(data[:valid_end])
                fh.flush()
                os.fsync(fh.fileno())
            self.torn_report = {
                "offset": torn_offset,
                "bytes": len(torn_bytes),
                "validEntries": len(entries),
                "quarantineFile": qpath.name,
            }

    @property
    def last_seq(self) -> int:
        return self.entries[-1]["seq"] if self.entries else 0

    @property
    def last_checksum(self) -> str:
        return self.entries[-1]["checksum"] if self.entries else GENESIS

    def append(self, tx_id: str, record_type: str, record: dict) -> dict:
        seq = len(self.entries) + 1
        prev_hash = self.last_checksum
        base = {"seq": seq, "txId": tx_id, "type": record_type, "record": record,
                "prevHash": prev_hash}
        checksum = self._checksum(prev_hash, base)
        doc = dict(base, checksum=checksum)
        line = (json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        with open(self.path, "ab") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())
        self.entries.append(doc)
        return doc
