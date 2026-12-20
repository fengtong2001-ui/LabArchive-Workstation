"""Reference library session for MOD-J (EndNote/Zotero-style profiles, stdlib only).

Owns entries, ordered authors, identifiers, collections/tags, attachment metadata or
sandbox references, import provenance, duplicate detection, merge/undo aliases and
snapshots.  Two profiles share this single implementation and the same entry ID /
attachment / citation interfaces.  No filesystem, GUI, network or external library
access; citation display/anchor hosting is provided by citation_port.py.
"""
from __future__ import annotations

import copy
import json
import re

from .authors import parse_author_name
from .bibtex import parse_bibtex
from .envelope import canonical_json, error_response, ok, sha256_hex
from .profiles import profile_ids, profile_info
from .ris import parse_ris

REFERENCE_SCHEMA = "references.library.v1"
SCALAR_FILL_FIELDS = ("containerTitle", "volume", "issue", "pages", "publisher",
                      "place", "edition", "abstract", "language")


def _clean_text(value):
    return str(value or "").strip()


def _norm_doi(value):
    text = str(value or "").strip().lower()
    text = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", text)
    return text


def _norm_isbn(value):
    return re.sub(r"[^0-9Xx]", "", str(value or "")).upper()


def _norm_title(value):
    text = str(value or "").strip().lower()
    text = re.sub(r"[^\w\s]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def _first_family(entry):
    authors = entry.get("authors") or []
    if not authors:
        return ""
    return _clean_text(authors[0].get("family")).lower()


def duplicate_keys(entry):
    keys = []
    ids = entry.get("identifiers") or {}
    if ids.get("DOI"):
        keys.append("doi:" + _norm_doi(ids["DOI"]))
    if ids.get("PMID"):
        keys.append("pmid:" + _clean_text(ids["PMID"]).lower())
    if ids.get("ISBN"):
        keys.append("isbn:" + _norm_isbn(ids["ISBN"]))
    title_key = _norm_title(entry.get("title"))
    year = _clean_text(entry.get("year"))
    fam = _first_family(entry)
    if title_key and year and fam:
        keys.append("title-year-author:%s|%s|%s" % (title_key, year, fam))
    return keys


class ReferenceSession:
    def __init__(self, session_id="ref-session", profile="endnote", library_id="lib-s1"):
        if profile not in profile_ids():
            raise ValueError("unknown reference profile %r" % (profile,))
        self.session_id = session_id
        self.profile = profile
        self.profile_info = copy.deepcopy(profile_info(profile))
        self.library_id = library_id
        self.entries = {}
        self.aliases = {}
        self.attachments = {}
        self.collections = {}
        self.collection_order = []
        self.import_batches = {}
        self.merge_log = []
        self._id_seed = {"entry": 0, "attachment": 0, "collection": 0, "batch": 0,
                         "merge": 0}
        self.version_counter = 1
        self.library_version = "r1"
        self.undo_stack = []
        self.redo_stack = []
        self.trace_seq = 0

    # ---------------- envelopes / ids ----------------
    def _trace(self):
        self.trace_seq += 1
        return "ref-%04d" % self.trace_seq

    def _err(self, code, message, reason=None, details=None, recoverable=False,
             actions=("none",)):
        return error_response(code, message, reason=reason, details=details,
                              recoverable=recoverable, actions=actions,
                              trace_id=self._trace())

    def _new_id(self, kind):
        self._id_seed[kind] = self._id_seed.get(kind, 0) + 1
        prefixes = {"entry": "ref", "attachment": "att", "collection": "col",
                    "batch": "batch", "merge": "merge"}
        return "%s-%04d" % (prefixes[kind], self._id_seed[kind])

    # ---------------- state / history ----------------
    def _state(self):
        return {
            "entries": copy.deepcopy(self.entries),
            "aliases": copy.deepcopy(self.aliases),
            "attachments": copy.deepcopy(self.attachments),
            "collections": copy.deepcopy(self.collections),
            "collection_order": list(self.collection_order),
            "import_batches": copy.deepcopy(self.import_batches),
            "merge_log": copy.deepcopy(self.merge_log),
            "id_seed": copy.deepcopy(self._id_seed),
        }

    def _restore(self, state):
        self.entries = copy.deepcopy(state["entries"])
        self.aliases = copy.deepcopy(state["aliases"])
        self.attachments = copy.deepcopy(state["attachments"])
        self.collections = copy.deepcopy(state["collections"])
        self.collection_order = list(state["collection_order"])
        self.import_batches = copy.deepcopy(state["import_batches"])
        self.merge_log = copy.deepcopy(state["merge_log"])
        self._id_seed = copy.deepcopy(state["id_seed"])

    def _perform_change(self, description, mutate):
        before = self._state()
        try:
            result = mutate()
        except ValueError as exc:
            self._restore(before)
            return self._err("validation_failed", str(exc),
                             reason="invalid_reference_operation")
        after = self._state()
        if before == after:
            return ok(sessionId=self.session_id, noChange=True,
                      libraryVersion=self.library_version)
        self.undo_stack.append({"before": before, "after": after,
                                "description": description})
        self.redo_stack.clear()
        self.version_counter += 1
        self.library_version = "r%d" % self.version_counter
        return ok(sessionId=self.session_id, libraryVersion=self.library_version,
                  description=description, result=result)

    def undo(self):
        if not self.undo_stack:
            return self._err("invalid_command", "undo stack is empty",
                             reason="empty_undo_stack")
        entry = self.undo_stack.pop()
        self._restore(entry["before"])
        self.redo_stack.append(entry)
        self.version_counter += 1
        self.library_version = "r%d" % self.version_counter
        return ok(sessionId=self.session_id, undone=True,
                  description=entry["description"],
                  libraryVersion=self.library_version)

    def redo(self):
        if not self.redo_stack:
            return self._err("invalid_command", "redo stack is empty",
                             reason="empty_redo_stack")
        entry = self.redo_stack.pop()
        self._restore(entry["after"])
        self.undo_stack.append(entry)
        self.version_counter += 1
        self.library_version = "r%d" % self.version_counter
        return ok(sessionId=self.session_id, redone=True,
                  description=entry["description"],
                  libraryVersion=self.library_version)

    # ---------------- entry normalization / validation ----------------
    def _normalize_record(self, fields, format_name, source_name, batch_id,
                          record_index, record_key, raw_text):
        fields = fields if isinstance(fields, dict) else {}
        errors = []
        title = _clean_text(fields.get("title"))
        if not title:
            errors.append({"reason": "missing_title", "field": "title",
                           "message": "title is required"})
        year = _clean_text(fields.get("year"))
        if not re.fullmatch(r"\d{4}", year):
            errors.append({"reason": "invalid_year", "field": "year",
                           "message": "year must be a 4-digit year",
                           "value": fields.get("yearRaw") or fields.get("year") or ""})
        authors_in = fields.get("authors") or []
        authors = []
        if not isinstance(authors_in, list) or not authors_in:
            errors.append({"reason": "missing_authors", "field": "authors",
                           "message": "at least one author is required"})
        else:
            for i, a in enumerate(authors_in):
                if isinstance(a, str):
                    a = parse_author_name(_clean_text(a), style=format_name)
                if not isinstance(a, dict) or not _clean_text(a.get("family")):
                    errors.append({"reason": "invalid_author", "field": "authors",
                                   "index": i, "message": "author needs family/literal name"})
                    continue
                authors.append({
                    "family": _clean_text(a.get("family")),
                    "given": _clean_text(a.get("given")),
                    "literal": bool(a.get("literal")) or not _clean_text(a.get("given")),
                    "raw": _clean_text(a.get("raw")) or _clean_text(a.get("family")),
                })
        identifiers = {}
        ids_in = fields.get("identifiers") or {}
        if isinstance(ids_in, dict):
            for k, v in ids_in.items():
                key = str(k).strip().upper() if str(k).strip().upper() in (
                    "DOI", "PMID", "ISBN", "ISSN", "URL") else str(k).strip()
                val = _clean_text(v)
                if val:
                    identifiers[key] = val
        keywords = fields.get("keywords") or []
        if isinstance(keywords, str):
            keywords = [k.strip() for k in re.split(r"[;,]", keywords) if k.strip()]
        keywords = [_clean_text(k) for k in keywords if _clean_text(k)]
        tags = fields.get("tags") or []
        if isinstance(tags, str):
            tags = [tags]
        tags = [_clean_text(t) for t in tags if _clean_text(t)]
        entry = {
            "entryType": _clean_text(fields.get("entryType")) or "misc",
            "entryTypeRaw": _clean_text(fields.get("entryTypeRaw")),
            "title": title,
            "authors": authors,
            "year": year,
            "containerTitle": _clean_text(fields.get("containerTitle")),
            "volume": _clean_text(fields.get("volume")),
            "issue": _clean_text(fields.get("issue")),
            "pages": _clean_text(fields.get("pages")),
            "publisher": _clean_text(fields.get("publisher")),
            "place": _clean_text(fields.get("place")),
            "edition": _clean_text(fields.get("edition")),
            "identifiers": dict(sorted(identifiers.items())),
            "abstract": _clean_text(fields.get("abstract")),
            "language": _clean_text(fields.get("language")),
            "keywords": keywords,
            "tags": tags,
            "source": {
                "batchId": batch_id, "format": format_name,
                "sourceName": source_name, "recordIndex": record_index,
                "recordKey": _clean_text(record_key),
                "recordSha256": sha256_hex(raw_text or ""),
            },
        }
        return entry, errors

    def _index_entries(self):
        index = {}
        for eid, entry in self.entries.items():
            for key in duplicate_keys(entry):
                index.setdefault(key, []).append(eid)
        return index

    def _match_index(self, entry, index):
        matched = []
        reasons = []
        for key in duplicate_keys(entry):
            if key in index and index[key]:
                matched.extend(index[key])
                reasons.append(key)
        unique_matches = []
        for eid in matched:
            if eid not in unique_matches:
                unique_matches.append(eid)
        return unique_matches, reasons

    # ---------------- import (J01) ----------------
    def _import_parsed(self, format_name, parsed, source_name, on_duplicate):
        if on_duplicate not in ("skip", "import"):
            return self._err("invalid_request", "on_duplicate must be 'skip' or 'import'",
                             reason="invalid_duplicate_policy",
                             details={"onDuplicate": on_duplicate})

        def mutate():
            batch_id = self._new_id("batch")
            index = self._index_entries()
            imported = []
            duplicates = []
            invalid = []
            warnings = list(parsed.get("warnings") or [])
            for err in parsed.get("errors") or []:
                invalid.append({"recordIndex": None, "format": format_name,
                                "sourceName": source_name, "errors": [dict(err)]})
            for rec in parsed.get("records") or []:
                record_index = rec.get("recordIndex")
                fields = rec.get("fields") or {}
                entry, val_errors = self._normalize_record(
                    fields, format_name, source_name, batch_id, record_index,
                    rec.get("recordKey", ""), rec.get("raw", ""))
                parse_errors = list(rec.get("errors") or [])
                rec_warnings = list(rec.get("warnings") or [])
                warnings.extend([dict(w, recordIndex=record_index) if isinstance(w, dict)
                                 else {"recordIndex": record_index, "warning": w}
                                 for w in rec_warnings])
                errors = parse_errors + val_errors
                if errors:
                    invalid.append({
                        "recordIndex": record_index, "format": format_name,
                        "sourceName": source_name, "recordKey": rec.get("recordKey", ""),
                        "title": _clean_text(fields.get("title")),
                        "year": _clean_text(fields.get("year")),
                        "errors": copy.deepcopy(errors),
                        "rawSha256": sha256_hex(rec.get("raw", "")),
                    })
                    continue
                matched, reasons = self._match_index(entry, index)
                if matched:
                    item = {
                        "recordIndex": record_index, "format": format_name,
                        "sourceName": source_name, "recordKey": rec.get("recordKey", ""),
                        "reason": "duplicate_match", "matchKeys": reasons,
                        "matchedEntryIds": matched, "title": entry["title"],
                        "year": entry["year"], "identifiers": copy.deepcopy(entry["identifiers"]),
                    }
                    if on_duplicate == "skip":
                        item["action"] = "skipped"
                        duplicates.append(item)
                        continue
                    item["action"] = "imported"
                    duplicates.append(item)
                eid = self._new_id("entry")
                entry["entryId"] = eid
                if matched and on_duplicate == "import":
                    entry["source"]["duplicateImported"] = True
                    entry["duplicateOf"] = matched[0]
                self.entries[eid] = entry
                for key in duplicate_keys(entry):
                    index.setdefault(key, []).append(eid)
                imported.append(eid)
            batch = {
                "batchId": batch_id, "format": format_name,
                "sourceName": source_name, "profile": self.profile,
                "recordCount": len(parsed.get("records") or []),
                "importedCount": len(imported),
                "duplicateCount": len(duplicates),
                "invalidCount": len(invalid),
                "importedEntryIds": list(imported),
                "duplicates": copy.deepcopy(duplicates),
                "invalid": copy.deepcopy(invalid),
                "warnings": copy.deepcopy(warnings),
                "parseErrorCount": len(parsed.get("errors") or []),
            }
            self.import_batches[batch_id] = batch
            return copy.deepcopy(batch)

        res = self._perform_change("import " + format_name, mutate)
        if res.get("ok") and not res.get("noChange"):
            batch = res["result"]
            out = dict(res)
            out.update({
                "batchId": batch["batchId"], "format": batch["format"],
                "profile": batch["profile"], "sourceName": batch["sourceName"],
                "importedEntryIds": batch["importedEntryIds"],
                "duplicates": batch["duplicates"], "invalid": batch["invalid"],
                "warnings": batch["warnings"],
                "counts": {"records": batch["recordCount"],
                           "imported": batch["importedCount"],
                           "duplicates": batch["duplicateCount"],
                           "invalid": batch["invalidCount"]},
            })
            return out
        return res

    def import_ris(self, text, source_name="", on_duplicate="skip"):
        parsed = parse_ris(text, source_name=source_name)
        return self._import_parsed("ris", parsed, source_name, on_duplicate)

    def import_bibtex(self, text, source_name="", on_duplicate="skip"):
        parsed = parse_bibtex(text, source_name=source_name)
        return self._import_parsed("bibtex", parsed, source_name, on_duplicate)

    # ---------------- entry creation / lookup ----------------
    def add_entry(self, fields, source_name=""):
        if not isinstance(fields, dict):
            return self._err("invalid_request", "entry fields must be an object",
                             reason="invalid_entry")
        data = copy.deepcopy(fields)
        if "authors" in data and isinstance(data["authors"], list):
            pass
        if "identifiers" not in data and any(k in data for k in ("doi", "pmid")):
            ids = {}
            if data.get("doi"):
                ids["DOI"] = data["doi"]
            if data.get("pmid"):
                ids["PMID"] = data["pmid"]
            data["identifiers"] = ids

        def mutate():
            eid = self._new_id("entry")
            entry, errors = self._normalize_record(
                data, "manual", source_name, None, None, "", canonical_json(data))
            if errors:
                raise ValueError("; ".join(e["reason"] for e in errors))
            entry["entryId"] = eid
            self.entries[eid] = entry
            return {"entryId": eid, "entry": copy.deepcopy(entry), "errors": []}
        res = self._perform_change("add entry", mutate)
        if res.get("ok") and not res.get("noChange"):
            out = dict(res)
            out["entryId"] = res["result"]["entryId"]
            out["entry"] = res["result"]["entry"]
            return out
        return res

    def resolve_entry_id(self, entry_id):
        if not isinstance(entry_id, str) or not entry_id:
            return None
        seen = set()
        cur = entry_id
        while cur in self.aliases:
            if cur in seen:
                return None
            seen.add(cur)
            cur = self.aliases[cur]
        return cur if cur in self.entries else None

    def alias_chain(self, entry_id):
        chain = []
        seen = set()
        cur = entry_id
        while cur in self.aliases and cur not in seen:
            seen.add(cur)
            chain.append(cur)
            cur = self.aliases[cur]
        return chain

    def get_entry(self, entry_id, follow_alias=True):
        requested = entry_id
        if follow_alias:
            resolved = self.resolve_entry_id(entry_id)
            if resolved is None:
                return self._err("not_found", "entry %r not found" % (entry_id,),
                                 reason="entry_not_found",
                                 details={"entryId": entry_id})
            return ok(sessionId=self.session_id, requestedId=requested,
                      resolvedId=resolved, redirected=resolved != requested,
                      aliasChain=self.alias_chain(requested),
                      entry=copy.deepcopy(self.entries[resolved]))
        if entry_id not in self.entries:
            return self._err("not_found", "entry %r not found" % (entry_id,),
                             reason="entry_not_found",
                             details={"entryId": entry_id})
        return ok(sessionId=self.session_id, requestedId=requested,
                  resolvedId=entry_id, redirected=False, aliasChain=[],
                  entry=copy.deepcopy(self.entries[entry_id]))

    def list_entries(self):
        return [copy.deepcopy(self.entries[eid]) for eid in sorted(self.entries)]

    def entries_in_collection(self, collection_id):
        col = self.collections.get(collection_id)
        if col is None:
            return []
        out = []
        for eid in col["entryIds"]:
            resolved = self.resolve_entry_id(eid)
            if resolved and resolved not in out:
                out.append(resolved)
        return [copy.deepcopy(self.entries[eid]) for eid in out]

    def entries_with_tag(self, tag):
        out = []
        for eid in sorted(self.entries):
            if tag in (self.entries[eid].get("tags") or []):
                out.append(copy.deepcopy(self.entries[eid]))
        return out

    def search_entries(self, query="", collection_id=None, tag=None):
        q = _clean_text(query).lower()
        allowed = None
        if collection_id is not None:
            col = self.collections.get(collection_id)
            if col is None:
                return self._err("not_found", "collection %r not found" % (collection_id,),
                                 reason="collection_not_found")
            allowed = set(self.resolve_entry_id(e) for e in col["entryIds"])
        out = []
        for eid in sorted(self.entries):
            entry = self.entries[eid]
            if allowed is not None and eid not in allowed:
                continue
            if tag is not None and tag not in (entry.get("tags") or []):
                continue
            if q:
                hay = " ".join([
                    entry.get("title", ""), entry.get("containerTitle", ""),
                    entry.get("year", ""),
                    " ".join(a.get("family", "") + " " + a.get("given", "")
                             for a in entry.get("authors") or []),
                    " ".join("%s %s" % (k, v) for k, v in
                             (entry.get("identifiers") or {}).items()),
                ]).lower()
                if q not in hay:
                    continue
            out.append(copy.deepcopy(entry))
        return out

    # ---------------- collections / tags ----------------
    def create_collection(self, name, parent_id=None):
        if not isinstance(name, str) or not name.strip():
            return self._err("invalid_request", "collection name is required",
                             reason="invalid_collection_name")
        if parent_id is not None and parent_id not in self.collections:
            return self._err("not_found", "parent collection %r not found" % (parent_id,),
                             reason="collection_not_found")

        def mutate():
            cid = self._new_id("collection")
            self.collections[cid] = {"collectionId": cid, "name": name.strip(),
                                     "parentId": parent_id, "entryIds": []}
            self.collection_order.append(cid)
            return {"collectionId": cid, "name": name.strip(),
                    "parentId": parent_id, "entryIds": []}
        res = self._perform_change("create collection", mutate)
        if res.get("ok") and not res.get("noChange"):
            out = dict(res)
            out.update(res["result"])
            return out
        return res

    def delete_collection(self, collection_id):
        if collection_id not in self.collections:
            return self._err("not_found", "collection %r not found" % (collection_id,),
                             reason="collection_not_found")
        parent = self.collections[collection_id].get("parentId")

        def mutate():
            removed = self.collections.pop(collection_id)
            if collection_id in self.collection_order:
                self.collection_order.remove(collection_id)
            for col in self.collections.values():
                if col.get("parentId") == collection_id:
                    col["parentId"] = parent
            return {"collectionId": collection_id, "name": removed["name"],
                    "entriesRetained": list(removed["entryIds"]),
                    "entryCount": len(self.entries)}
        res = self._perform_change("delete collection", mutate)
        if res.get("ok") and not res.get("noChange"):
            out = dict(res)
            out.update(res["result"])
            return out
        return res

    def add_to_collection(self, collection_id, entry_id):
        if collection_id not in self.collections:
            return self._err("not_found", "collection %r not found" % (collection_id,),
                             reason="collection_not_found")
        resolved = self.resolve_entry_id(entry_id)
        if resolved is None:
            return self._err("not_found", "entry %r not found" % (entry_id,),
                             reason="entry_not_found")
        if resolved in self.collections[collection_id]["entryIds"]:
            return ok(sessionId=self.session_id, noChange=True,
                      libraryVersion=self.library_version)

        def mutate():
            self.collections[collection_id]["entryIds"].append(resolved)
            return {"collectionId": collection_id, "entryId": resolved,
                    "entryIds": list(self.collections[collection_id]["entryIds"])}
        return self._perform_change("add entry to collection", mutate)

    def remove_from_collection(self, collection_id, entry_id):
        if collection_id not in self.collections:
            return self._err("not_found", "collection %r not found" % (collection_id,),
                             reason="collection_not_found")
        resolved = self.resolve_entry_id(entry_id) or entry_id

        def mutate():
            col = self.collections[collection_id]
            if resolved not in col["entryIds"]:
                return {"collectionId": collection_id, "entryId": resolved,
                        "removed": False, "entryIds": list(col["entryIds"])}
            col["entryIds"] = [e for e in col["entryIds"] if e != resolved]
            return {"collectionId": collection_id, "entryId": resolved,
                    "removed": True, "entryIds": list(col["entryIds"])}
        return self._perform_change("remove entry from collection", mutate)

    def add_tag(self, entry_id, tag):
        resolved = self.resolve_entry_id(entry_id)
        if resolved is None:
            return self._err("not_found", "entry %r not found" % (entry_id,),
                             reason="entry_not_found")
        if not isinstance(tag, str) or not tag.strip():
            return self._err("invalid_request", "tag is required", reason="invalid_tag")
        tag = tag.strip()

        def mutate():
            tags = self.entries[resolved].setdefault("tags", [])
            if tag not in tags:
                tags.append(tag)
            return {"entryId": resolved, "tag": tag, "tags": list(tags)}
        return self._perform_change("add tag", mutate)

    def remove_tag(self, entry_id, tag):
        resolved = self.resolve_entry_id(entry_id)
        if resolved is None:
            return self._err("not_found", "entry %r not found" % (entry_id,),
                             reason="entry_not_found")

        def mutate():
            tags = self.entries[resolved].setdefault("tags", [])
            if tag in tags:
                tags.remove(tag)
            return {"entryId": resolved, "tag": tag, "tags": list(tags)}
        return self._perform_change("remove tag", mutate)

    # ---------------- attachments (metadata / sandbox-ref only) ----------------
    def add_attachment(self, entry_id, kind="metadata", label="", filename="",
                       mediaType="", sizeBytes=None, sha256="", sandboxRef="",
                       metadata=None):
        resolved = self.resolve_entry_id(entry_id)
        if resolved is None:
            return self._err("not_found", "entry %r not found" % (entry_id,),
                             reason="entry_not_found")
        if kind not in ("metadata", "sandbox-ref"):
            return self._err("invalid_request", "attachment kind must be metadata or sandbox-ref",
                             reason="invalid_attachment_kind",
                             details={"kind": kind})
        if kind == "sandbox-ref" and (not isinstance(sandboxRef, str) or not sandboxRef.strip()):
            return self._err("invalid_request", "sandbox-ref attachment requires sandboxRef",
                             reason="missing_sandbox_ref")
        if sizeBytes is not None and (isinstance(sizeBytes, bool) or not isinstance(sizeBytes, int)
                                      or sizeBytes < 0):
            return self._err("validation_failed", "sizeBytes must be a non-negative integer",
                             reason="invalid_attachment_size")
        if sha256 and (not isinstance(sha256, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", sha256)):
            return self._err("validation_failed", "sha256 must be 64 hex characters",
                             reason="invalid_attachment_sha256")
        label = _clean_text(label) or _clean_text(filename) or ("attachment" if kind == "metadata"
                                                                 else _clean_text(sandboxRef).split("/")[-1])
        mediaType = _clean_text(mediaType)
        if kind == "metadata" and not (_clean_text(filename) or label or mediaType):
            return self._err("validation_failed", "metadata attachment needs label/filename/mediaType",
                             reason="invalid_attachment")

        def mutate():
            aid = self._new_id("attachment")
            att = {
                "attachmentId": aid, "entryId": resolved, "kind": kind,
                "label": label, "filename": _clean_text(filename),
                "mediaType": mediaType, "sizeBytes": sizeBytes,
                "sha256": sha256.lower() if sha256 else "",
                "sandboxRef": _clean_text(sandboxRef),
                "metadata": copy.deepcopy(metadata) if isinstance(metadata, dict) else {},
            }
            self.attachments[aid] = att
            return copy.deepcopy(att)
        res = self._perform_change("add attachment", mutate)
        if res.get("ok") and not res.get("noChange"):
            out = dict(res)
            out["attachment"] = res["result"]
            out["attachmentId"] = res["result"]["attachmentId"]
            return out
        return res

    def attachments_for(self, entry_id, follow_alias=True):
        resolved = self.resolve_entry_id(entry_id) if follow_alias else entry_id
        if resolved is None:
            return []
        out = [copy.deepcopy(a) for aid, a in sorted(self.attachments.items())
               if a.get("entryId") == resolved]
        return out

    def get_attachment(self, attachment_id):
        att = self.attachments.get(attachment_id)
        if att is None:
            return self._err("not_found", "attachment %r not found" % (attachment_id,),
                             reason="attachment_not_found")
        return ok(attachment=copy.deepcopy(att))

    def locate_entry(self, entry_id):
        resolved = self.resolve_entry_id(entry_id)
        if resolved is None:
            return self._err("not_found", "entry %r not found" % (entry_id,),
                             reason="entry_not_found",
                             details={"entryId": entry_id})
        entry = self.entries[resolved]
        collection_ids = [cid for cid in self.collection_order
                          if cid in self.collections
                          and resolved in self.collections[cid]["entryIds"]]
        return ok(sessionId=self.session_id, requestedId=entry_id,
                  resolvedId=resolved, redirected=resolved != entry_id,
                  aliasChain=self.alias_chain(entry_id),
                  entry=copy.deepcopy(entry),
                  attachments=self.attachments_for(resolved),
                  collectionIds=collection_ids,
                  tags=list(entry.get("tags") or []),
                  profile=self.profile)

    # ---------------- duplicates / merge (J03) ----------------
    def find_duplicates(self):
        ids = sorted(self.entries)
        parent = {eid: eid for eid in ids}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)

        key_map = {}
        entry_keys = {}
        for eid in ids:
            keys = duplicate_keys(self.entries[eid])
            entry_keys[eid] = keys
            for key in keys:
                if key in key_map:
                    union(eid, key_map[key])
                else:
                    key_map[key] = eid
        groups = {}
        for eid in ids:
            groups.setdefault(find(eid), []).append(eid)
        out = []
        for root in sorted(groups):
            members = sorted(groups[root])
            if len(members) < 2:
                continue
            keys = set()
            reasons = []
            for eid in members:
                keys.update(entry_keys[eid])
            key_to_members = {}
            for eid in members:
                for key in entry_keys[eid]:
                    key_to_members.setdefault(key, []).append(eid)
            shared = sorted(k for k, v in key_to_members.items() if len(v) > 1)
            out.append({"entryIds": members, "matchKeys": shared,
                        "reason": "duplicate_match" if shared else "transitive_duplicate"})
        return ok(sessionId=self.session_id, groups=out, count=len(out),
                  libraryVersion=self.library_version)

    def merge_entries(self, primary_id, duplicate_id):
        if not isinstance(primary_id, str) or not isinstance(duplicate_id, str):
            return self._err("invalid_request", "primary_id and duplicate_id are required",
                             reason="invalid_merge_request")
        if duplicate_id in self.aliases:
            return self._err("validation_failed", "duplicate entry %r is already merged"
                             % (duplicate_id,), reason="already_merged",
                             details={"entryId": duplicate_id,
                                      "aliasTarget": self.aliases[duplicate_id]})
        if duplicate_id not in self.entries:
            return self._err("not_found", "duplicate entry %r not found" % (duplicate_id,),
                             reason="entry_not_found", details={"entryId": duplicate_id})
        primary = primary_id if primary_id in self.entries else self.resolve_entry_id(primary_id)
        if primary is None or primary not in self.entries:
            return self._err("not_found", "primary entry %r not found" % (primary_id,),
                             reason="entry_not_found", details={"entryId": primary_id})
        if primary == duplicate_id:
            return self._err("validation_failed", "cannot merge an entry into itself",
                             reason="same_entry", details={"entryId": primary_id})

        def mutate():
            merge_id = self._new_id("merge")
            p = self.entries[primary]
            d = self.entries.pop(duplicate_id)
            filled = []
            conflicts = []
            if not p.get("authors") and d.get("authors"):
                p["authors"] = copy.deepcopy(d["authors"])
                filled.append("authors")
            for field in ("entryType", "title", "year") + SCALAR_FILL_FIELDS:
                if not _clean_text(p.get(field)) and _clean_text(d.get(field)):
                    p[field] = d.get(field)
                    filled.append(field)
            p_ids = p.setdefault("identifiers", {})
            for key, value in (d.get("identifiers") or {}).items():
                if key not in p_ids or not p_ids[key]:
                    p_ids[key] = value
                    filled.append("identifiers." + key)
                elif p_ids[key] != value:
                    conflicts.append({"field": "identifiers." + key,
                                      "primary": p_ids[key], "duplicate": value})
            for field in ("keywords", "tags"):
                existing = p.setdefault(field, [])
                for item in d.get(field) or []:
                    if item not in existing:
                        existing.append(item)
            moved_attachments = []
            for aid, att in self.attachments.items():
                if att.get("entryId") == duplicate_id:
                    att["entryId"] = primary
                    att["mergedFromEntryId"] = duplicate_id
                    moved_attachments.append(aid)
            collections_changed = []
            for cid in self.collection_order:
                col = self.collections.get(cid)
                if not col:
                    continue
                if duplicate_id in col["entryIds"]:
                    new_ids = []
                    for eid in col["entryIds"]:
                        mapped = primary if eid == duplicate_id else eid
                        if mapped not in new_ids:
                            new_ids.append(mapped)
                    col["entryIds"] = new_ids
                    collections_changed.append(cid)
            self.aliases[duplicate_id] = primary
            record = {
                "mergeId": merge_id, "primaryId": primary,
                "duplicateId": duplicate_id, "alias": duplicate_id,
                "filledFields": filled, "identifierConflicts": conflicts,
                "movedAttachmentIds": moved_attachments,
                "collectionsChanged": collections_changed,
                "primaryAttachments": [a["attachmentId"] for a in
                                       self.attachments_for(primary)],
            }
            self.merge_log.append(record)
            return copy.deepcopy(record)

        res = self._perform_change("merge duplicate entries", mutate)
        if res.get("ok") and not res.get("noChange"):
            out = dict(res)
            out.update(res["result"])
            return out
        return res

    # ---------------- snapshots ----------------
    def to_snapshot(self):
        return {
            "schema": REFERENCE_SCHEMA,
            "sessionId": self.session_id,
            "libraryId": self.library_id,
            "profile": self.profile,
            "version": self.library_version,
            "entries": copy.deepcopy(self.entries),
            "aliases": copy.deepcopy(self.aliases),
            "attachments": copy.deepcopy(self.attachments),
            "collections": copy.deepcopy(self.collections),
            "collectionOrder": list(self.collection_order),
            "importBatches": copy.deepcopy(self.import_batches),
            "mergeLog": copy.deepcopy(self.merge_log),
            "idSeed": copy.deepcopy(self._id_seed),
        }

    def snapshot_json(self):
        return json.dumps(self.to_snapshot(), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    @classmethod
    def from_snapshot(cls, data, session_id=None):
        if not isinstance(data, dict) or data.get("schema") != REFERENCE_SCHEMA:
            raise ValueError("invalid references snapshot schema")
        profile = data.get("profile") or "endnote"
        if profile not in profile_ids():
            raise ValueError("unknown reference profile %r" % (profile,))
        sess = cls(session_id=session_id or data.get("sessionId") or "ref-session",
                   profile=profile, library_id=data.get("libraryId") or "lib-s1")
        sess.entries = copy.deepcopy(data.get("entries") or {})
        sess.aliases = copy.deepcopy(data.get("aliases") or {})
        sess.attachments = copy.deepcopy(data.get("attachments") or {})
        sess.collections = copy.deepcopy(data.get("collections") or {})
        sess.collection_order = list(data.get("collectionOrder") or [])
        sess.import_batches = copy.deepcopy(data.get("importBatches") or {})
        sess.merge_log = copy.deepcopy(data.get("mergeLog") or [])
        if isinstance(data.get("idSeed"), dict):
            for key in sess._id_seed:
                try:
                    sess._id_seed[key] = max(sess._id_seed.get(key, 0),
                                             int(data["idSeed"].get(key, 0)))
                except (TypeError, ValueError):
                    pass
        raw_version = data.get("version") or "r1"
        sess.library_version = raw_version
        version_seq = 1
        if isinstance(raw_version, str) and raw_version.startswith("r") \
                and raw_version[1:].isdigit():
            version_seq = max(1, int(raw_version[1:]))
        sess.version_counter = version_seq
        return sess
