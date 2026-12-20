"""RIS batch parser for MOD-J (stdlib only, no file I/O, no real library access).

Parses multiple records, preserves author order, reports malformed records explicitly
without silently dropping them.  Parsed records are plain dictionaries handed to the
references session for validation/import.
"""
from __future__ import annotations

import re

from .authors import parse_author_name

TAG_RE = re.compile(r"^([A-Z][A-Z0-9]{1,3})\s{1,2}-\s?(.*)$")
YEAR_RE = re.compile(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)")

RIS_TYPES = {
    "JOUR": "article-journal", "EJOUR": "article-journal", "MGZN": "article-journal",
    "CONF": "conference-paper", "CPAPER": "conference-paper",
    "BOOK": "book", "EBOOK": "book", "CHAP": "chapter", "ECHAP": "chapter",
    "THES": "thesis", "RPRT": "report", "ELEC": "webpage", "WEB": "webpage",
    "GEN": "misc", "MISC": "misc", "UNPB": "manuscript",
}


def map_entry_type(raw_type):
    key = str(raw_type or "").strip().upper()
    return RIS_TYPES.get(key, "misc")


def _year_from(raw):
    raw = str(raw or "").strip()
    m = YEAR_RE.search(raw)
    return m.group(1) if m else ""


def _parse_sn_values(values, entry_type):
    out = {"ISBN": [], "ISSN": []}
    for value in values:
        for part in re.split(r"[;,]\s*", str(value or "")):
            part = part.strip()
            if not part:
                continue
            compact = part.replace(" ", "")
            if re.match(r"^\d{4}-\d{3}[\dXx]$", compact):
                out["ISSN"].append(part)
            elif compact.upper().startswith(("978", "979")) or entry_type in (
                    "book", "chapter", "thesis", "report"):
                out["ISBN"].append(part)
            elif re.match(r"^\d{7,}[\dXx]?$", compact):
                out["ISSN"].append(part)
            else:
                out["ISBN"].append(part)
    return out


def _build_record(type_raw, tag_items, raw_text, record_index):
    values = {}
    for tag, value in tag_items:
        values.setdefault(tag, []).append(value)

    def first(*tags):
        for t in tags:
            for v in values.get(t, []):
                if str(v).strip():
                    return str(v).strip()
        return ""

    author_raw = []
    for tag, value in tag_items:
        if tag in ("AU", "A1"):
            text = str(value).strip()
            if text:
                author_raw.append(text)
    authors = [parse_author_name(a, wrapped=False, style="ris") for a in author_raw]
    title = first("TI", "T1")
    entry_type = map_entry_type(type_raw)
    year_raw = first("PY", "Y1", "DA")
    year = _year_from(year_raw)
    container = first("JO", "JF", "T2", "T3")
    volume = first("VL")
    issue = first("IS")
    sp = first("SP")
    ep = first("EP")
    if sp and ep:
        pages = sp if sp.endswith(ep) else "%s-%s" % (sp, ep)
    else:
        pages = sp or ep
    identifiers = {}
    doi = first("DO")
    if doi:
        identifiers["DOI"] = doi
    pmid = first("PMID")
    if pmid:
        identifiers["PMID"] = pmid
    accession = first("AN")
    if accession:
        identifiers["accession"] = accession
    sn = _parse_sn_values(values.get("SN", []), entry_type)
    if sn["ISBN"]:
        identifiers["ISBN"] = sn["ISBN"][0]
    if sn["ISSN"]:
        identifiers["ISSN"] = sn["ISSN"][0]
    url = first("UR")
    if url:
        identifiers["URL"] = url
    keywords = [str(v).strip() for v in values.get("KW", []) if str(v).strip()]
    fields = {
        "title": title,
        "authors": authors,
        "year": year,
        "yearRaw": year_raw,
        "entryType": entry_type,
        "entryTypeRaw": str(type_raw or "").strip(),
        "containerTitle": container,
        "volume": volume,
        "issue": issue,
        "pages": pages,
        "publisher": first("PB"),
        "place": first("CY"),
        "edition": first("ET"),
        "abstract": first("AB", "N2"),
        "language": first("LA"),
        "keywords": keywords,
        "identifiers": identifiers,
    }
    return {
        "recordIndex": record_index, "format": "ris", "recordKey": "",
        "fields": fields, "raw": raw_text,
    }


def parse_ris(text, source_name=""):
    if not isinstance(text, str):
        return {"format": "ris", "sourceName": source_name, "records": [],
                "errors": [{"reason": "invalid_text", "message": "RIS input must be text"}],
                "warnings": []}
    lines = text.splitlines()
    records = []
    global_errors = []
    warnings = []
    current = None

    def flush(reason_missing=None):
        nonlocal current
        if current is None:
            return
        rec = _build_record(current["type_raw"], current["tags"],
                            "\n".join(current["raw_lines"]), len(records) + 1)
        rec["errors"] = list(current["errors"])
        rec["warnings"] = list(current["warnings"])
        if reason_missing:
            rec["warnings"].append(reason_missing)
        records.append(rec)
        current = None

    for lineno, line in enumerate(lines, start=1):
        raw_line = line.rstrip("\r\n")
        stripped = raw_line.strip()
        if not stripped:
            if current is not None:
                current["raw_lines"].append(raw_line)
            continue
        if stripped.startswith("%"):
            continue
        m = TAG_RE.match(raw_line)
        if m:
            tag, value = m.group(1), m.group(2).strip()
            if tag == "TY":
                if current is not None:
                    flush("missing_er")
                current = {"type_raw": value, "tags": [], "raw_lines": [raw_line],
                           "errors": [], "warnings": []}
                continue
            if tag == "ER":
                if current is None:
                    global_errors.append({"reason": "stray_er", "line": lineno,
                                          "message": "ER tag without open record"})
                    continue
                current["raw_lines"].append(raw_line)
                flush(None)
                continue
            if current is None:
                current = {"type_raw": "", "tags": [], "raw_lines": [],
                           "errors": [{"reason": "missing_type",
                                       "line": lineno,
                                       "message": "RIS record missing TY tag"}],
                           "warnings": []}
            current["tags"].append((tag, value))
            current["raw_lines"].append(raw_line)
            continue
        # continuation line for previous tag?
        if raw_line[:1].isspace() and current is not None and current["tags"]:
            tag, prev = current["tags"][-1]
            current["tags"][-1] = (tag, (prev + " " + stripped).strip())
            current["raw_lines"].append(raw_line)
            continue
        if current is None:
            global_errors.append({"reason": "unexpected_line", "line": lineno,
                                  "text": stripped[:120],
                                  "message": "line outside any RIS record"})
        else:
            current["raw_lines"].append(raw_line)
            current["errors"].append({"reason": "malformed_line", "line": lineno,
                                      "text": stripped[:120],
                                      "message": "line does not match RIS tag format"})
    if current is not None:
        flush("missing_er")
    if not records and not global_errors:
        global_errors.append({"reason": "no_records", "message": "RIS input contained no records"})
    return {"format": "ris", "sourceName": source_name, "records": records,
            "errors": global_errors, "warnings": warnings}
