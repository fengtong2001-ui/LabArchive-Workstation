"""EXT-F06 headless document references: block move, citations, bibliography, TOC and cross-references.

Pure standard-library + sibling envelope model; no filesystem, GUI, network, Word/WPS or
external adapter/process access.  F06 state is JSON-serializable and kept in an optional
session.f06 dict (snapshot key "documentRefs") so documents not using F06 keep old shapes.
"""
from __future__ import annotations

import copy
import re

REFS_SCHEMA = "doc.refs.v1"
MAX_ITEM_KEY_LENGTH = 64
MAX_AUTHOR_LENGTH = 80
MAX_TITLE_LENGTH = 300
MAX_JOURNAL_LENGTH = 200
MAX_TOC_TITLE_LENGTH = 200
MAX_TOC_LEVELS = (1, 2, 3)
MAX_ITEMS = 500
MAX_CITATIONS = 1000
MAX_TOKENS = 32
CITATION_STYLES = ("numeric", "author-year")
CROSS_REF_KINDS = ("number", "text", "page", "full")
HEADING_STYLES = {"Heading1": 1, "Heading2": 2, "Heading3": 3}
ITEM_KEYS = ("key", "authors", "year", "title", "journal")
ITEM_INPUT_KEYS = {"key", "id", "authors", "year", "title", "journal",
                   "container"}
CITATION_KEYS = ("citationId", "keys", "style", "blockId", "start", "end",
                 "displayText")
CROSS_REF_KEYS = ("refId", "blockId", "start", "end", "targetBlockId",
                  "targetRef", "kind", "displayText", "broken")
TOC_KEYS = ("tocId", "blockId", "levels", "title", "entries", "displayText")
TOC_ENTRY_KEYS = ("level", "text", "blockId", "bookmark", "page")
BIB_KEYS = ("bibId", "blockId", "title", "style", "entries", "displayText")
BIB_ENTRY_KEYS = ("key", "number", "authors", "year", "title", "journal", "text")
REFS_KEYS = ("schema", "items", "citations", "crossRefs", "tocs", "bibliographies")


class OutlineError(ValueError):
    def __init__(self, reason, message, details=None, code="validation_failed"):
        super().__init__(message)
        self.reason = reason
        self.message = message
        self.details = copy.deepcopy(details) if details is not None else {}
        self.code = code


def _error(reason, message, details=None, code="validation_failed"):
    raise OutlineError(reason, message, details, code)


def _safe_detail(value):
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if value == value and value not in (float("inf"), float("-inf")):
            return value
        return repr(value)
    if isinstance(value, dict):
        return {str(k): _safe_detail(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe_detail(v) for v in value]
    return repr(value)


def ensure_refs_state(refs):
    if refs is not None:
        return refs
    return {"schema": REFS_SCHEMA, "items": [], "citations": [], "crossRefs": [],
            "tocs": [], "bibliographies": []}


def normalize_item_key(raw):
    if not isinstance(raw, str):
        _error("invalid_citation_key", "citation key must be a non-empty string",
               {"key": _safe_detail(raw)})
    key = raw.strip()
    if not key:
        _error("invalid_citation_key", "citation key must not be empty", {})
    if len(key) > MAX_ITEM_KEY_LENGTH:
        _error("citation_key_too_long", "citation key is too long",
               {"key": key, "maxLength": MAX_ITEM_KEY_LENGTH})
    if not re.match(r"^[^\s]+$", key):
        _error("invalid_citation_key", "citation key must not contain whitespace",
               {"key": key})
    return key


def normalize_citation_item(raw, index=0):
    if not isinstance(raw, dict):
        _error("invalid_citation_item", "citation item must be an object",
               {"index": index})
    unknown = sorted(set(raw) - ITEM_INPUT_KEYS)
    if unknown:
        _error("invalid_citation_item", "citation item has unsupported fields",
               {"index": index, "unknown": unknown})
    key_raw = raw.get("key")
    id_raw = raw.get("id")
    if key_raw is not None and id_raw is not None and str(key_raw).strip() != str(id_raw).strip():
        _error("invalid_citation_item", "citation item key and id disagree",
               {"index": index})
    key = normalize_item_key(key_raw if key_raw is not None else id_raw)
    authors = raw.get("authors")
    if not isinstance(authors, list) or not authors:
        _error("invalid_citation_item", "citation item authors must be a non-empty list",
               {"key": key})
    clean_authors = []
    for author in authors:
        if not isinstance(author, str) or not author.strip():
            _error("invalid_citation_item", "author must be a non-empty string",
                   {"key": key, "author": _safe_detail(author)})
        value = author.strip()
        if len(value) > MAX_AUTHOR_LENGTH:
            _error("author_too_long", "author is too long",
                   {"key": key, "length": len(value), "maxLength": MAX_AUTHOR_LENGTH})
        clean_authors.append(value)
    year = raw.get("year")
    if isinstance(year, bool) or not isinstance(year, int) or year < 1 or year > 9999:
        _error("invalid_citation_item", "citation year must be an integer 1..9999",
               {"key": key, "year": _safe_detail(year)})
    title = raw.get("title")
    if not isinstance(title, str) or not title.strip():
        _error("invalid_citation_item", "citation title must be a non-empty string",
               {"key": key, "title": _safe_detail(title)})
    title = title.strip()
    if len(title) > MAX_TITLE_LENGTH:
        _error("citation_title_too_long", "citation title is too long",
               {"key": key, "length": len(title), "maxLength": MAX_TITLE_LENGTH})
    journal = raw.get("journal")
    container = raw.get("container")
    if journal is not None and container is not None and str(journal) != str(container):
        _error("invalid_citation_item", "journal and container disagree", {"key": key})
    journal_raw = journal if journal is not None else container
    if journal_raw is None:
        journal = ""
    elif not isinstance(journal_raw, str):
        _error("invalid_citation_item", "journal/container must be a string",
               {"key": key, "journal": _safe_detail(journal_raw)})
    else:
        journal = journal_raw.strip()
        if len(journal) > MAX_JOURNAL_LENGTH:
            _error("journal_too_long", "journal is too long",
                   {"key": key, "length": len(journal), "maxLength": MAX_JOURNAL_LENGTH})
    return {"key": key, "authors": clean_authors, "year": year, "title": title,
            "journal": journal}


def normalize_citation_items(raw_items):
    if not isinstance(raw_items, list):
        _error("invalid_citation_item", "citation items must be a list", {})
    if len(raw_items) > MAX_ITEMS:
        _error("invalid_citation_item", "too many citation items",
               {"count": len(raw_items), "max": MAX_ITEMS})
    items = []
    seen = set()
    for idx, raw in enumerate(raw_items):
        item = normalize_citation_item(raw, idx)
        if item["key"] in seen:
            _error("duplicate_citation_key", f"duplicate citation key {item['key']!r}",
                   {"key": item["key"], "index": idx})
        seen.add(item["key"])
        items.append(item)
    return items


def normalize_citation_keys(raw_keys, items_by_key=None):
    if not isinstance(raw_keys, list) or not raw_keys:
        _error("invalid_citation_keys", "citation keys must be a non-empty list", {})
    if len(raw_keys) > MAX_TOKENS:
        _error("invalid_citation_keys", "too many citation keys in one citation",
               {"count": len(raw_keys), "max": MAX_TOKENS})
    keys = []
    seen = set()
    for raw in raw_keys:
        key = normalize_item_key(raw)
        if key in seen:
            _error("duplicate_citation_key", "duplicate key in one citation",
                   {"key": key})
        if items_by_key is not None and key not in items_by_key:
            _error("citation_key_not_found", f"citation key {key!r} not registered",
                   {"key": key}, code="not_found")
        seen.add(key)
        keys.append(key)
    return keys


def normalize_citation_style(style):
    if not isinstance(style, str) or style not in CITATION_STYLES:
        _error("invalid_citation_style", "citation style must be numeric or author-year",
               {"style": _safe_detail(style), "supported": list(CITATION_STYLES)})
    return style


def normalize_crossref_kind(kind):
    if not isinstance(kind, str) or kind not in CROSS_REF_KINDS:
        _error("invalid_cross_reference_kind",
               "cross-reference kind must be number, text, page or full",
               {"kind": _safe_detail(kind), "supported": list(CROSS_REF_KINDS)})
    return kind


def normalize_toc_levels(levels):
    if levels is None:
        return [1, 2, 3]
    if not isinstance(levels, list) or not levels:
        _error("invalid_toc_levels", "toc levels must be a non-empty list", {})
    clean = []
    for value in levels:
        if isinstance(value, bool) or not isinstance(value, int) or value not in MAX_TOC_LEVELS:
            _error("invalid_toc_levels", "toc levels must be 1, 2 and/or 3",
                   {"levels": _safe_detail(levels), "supported": list(MAX_TOC_LEVELS)})
        if value not in clean:
            clean.append(value)
    clean.sort()
    return clean


def normalize_title(raw, allow_empty=True, max_len=MAX_TOC_TITLE_LENGTH,
                    reason="invalid_title"):
    if not isinstance(raw, str):
        _error(reason, "title must be a string", {"title": _safe_detail(raw)})
    value = raw.strip()
    if not allow_empty and not value:
        _error(reason, "title must not be empty", {})
    if len(value) > max_len:
        _error(reason, "title is too long",
               {"length": len(value), "maxLength": max_len})
    return value


def surname(author):
    text = str(author or "").strip()
    if "," in text:
        return text.split(",", 1)[0].strip()
    parts = text.split()
    if len(parts) >= 2:
        return parts[-1]
    return text


def citation_author_label(item):
    names = [surname(a) for a in item.get("authors") or []]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} & {names[1]}"
    return f"{names[0]} et al."


def format_citation(style, keys, number_map, items_by_key):
    if style == "numeric":
        numbers = sorted(number_map[k] for k in keys)
        return "[" + ",".join(str(n) for n in numbers) + "]"
    parts = []
    for key in keys:
        item = items_by_key[key]
        parts.append(f"{citation_author_label(item)}, {item['year']}")
    return "(" + "; ".join(parts) + ")"


def author_sort_key(item):
    names = [surname(a).casefold() for a in item.get("authors") or []]
    return (names[0] if names else "", len(names), names)


def format_bibliography_entry(item, number, style):
    authors = "; ".join(item["authors"])
    core = f"{authors} ({item['year']}). {item['title']}."
    if item.get("journal"):
        core += f" {item['journal']}."
    if style == "numeric":
        return f"[{number}] {core}"
    return core


def render_bibliography_text(title, entries):
    lines = []
    if title:
        lines.append(title)
    lines.extend(e["text"] for e in entries)
    return "\n".join(lines)


def render_toc_text(title, entries):
    lines = []
    if title:
        lines.append(title)
    for entry in entries:
        indent = "  " * max(0, int(entry["level"]) - 1)
        lines.append(f"{indent}{entry['text']} .... {entry['page']}")
    return "\n".join(lines)


def heading_number_label(level, counters):
    c1, c2, c3 = counters
    if level == 1:
        return f"第 {c1} 章"
    if level == 2:
        return f"第 {c1}.{c2} 节"
    return f"第 {c1}.{c2}.{c3} 节"


def resolve_target_block(target, blocks, find_block):
    if not isinstance(target, str) or not target.strip():
        _error("invalid_cross_reference_target", "target must be a non-empty string",
               {"target": _safe_detail(target)})
    target_ref = target.strip()
    _idx, block = find_block(target_ref)
    if block is None:
        for candidate in blocks:
            if candidate.get("bookmark") == target_ref:
                block = candidate
                break
    if block is None:
        _error("reference_target_not_found", f"reference target {target_ref!r} not found",
               {"target": target_ref}, code="not_found")
    btype = block.get("type")
    if btype in ("image", "table"):
        return target_ref, block["id"], btype
    if btype == "paragraph" and block.get("style") in HEADING_STYLES:
        return target_ref, block["id"], "heading"
    _error("invalid_cross_reference_target",
           "cross-reference target must be an image, table or Heading1/2/3 paragraph",
           {"target": target_ref, "blockId": block.get("id"), "blockType": btype,
            "style": block.get("style")})


def validate_anchor_fields(raw, keys, legacy_none_ok=False):
    """Validate anchor block/start/end/displayText structure (not block existence)."""
    if not isinstance(raw, dict) or set(raw) != set(keys):
        raise ValueError("invalid reference record fields")
    bid = raw.get("blockId")
    if not isinstance(bid, str) or not bid:
        raise ValueError("invalid reference blockId")
    start, end = raw.get("start"), raw.get("end")
    for value in (start, end):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError("invalid reference offsets")
    if start < 0 or end <= start:
        raise ValueError("invalid reference range")
    disp = raw.get("displayText")
    if not isinstance(disp, str) or not disp:
        raise ValueError("invalid reference displayText")
    if end - start != len(disp):
        raise ValueError("reference range/displayText length mismatch")


def validate_refs_snapshot(refs, blocks):
    if not isinstance(refs, dict) or refs.get("schema") != REFS_SCHEMA:
        raise ValueError("invalid documentRefs snapshot schema")
    if set(refs) != set(REFS_KEYS):
        raise ValueError("documentRefs snapshot has unexpected fields")
    if not isinstance(blocks, list):
        raise ValueError("documentRefs snapshot requires blocks list")
    block_map = {}
    for b in blocks:
        if not isinstance(b, dict) or not isinstance(b.get("id"), str):
            raise ValueError("invalid block in documentRefs snapshot")
        block_map[b["id"]] = b
    try:
        items = normalize_citation_items(refs.get("items"))
    except OutlineError as exc:
        raise ValueError("invalid documentRefs items: " + exc.message)
    items_by_key = {it["key"]: it for it in items}
    raw_citations = refs.get("citations")
    if not isinstance(raw_citations, list):
        raise ValueError("documentRefs citations must be a list")
    citations = []
    cited_ids = set()
    anchor_blocks = {}
    for raw in raw_citations:
        try:
            validate_anchor_fields(raw, CITATION_KEYS)
            cid = raw.get("citationId")
            if not isinstance(cid, str) or not cid or cid in cited_ids:
                _error("invalid_citation_id", "citationId invalid or duplicate", {})
            keys = normalize_citation_keys(raw.get("keys"), items_by_key)
            style = normalize_citation_style(raw.get("style"))
            bid = raw["blockId"]
            block = block_map.get(bid)
            if block is None or block.get("type") != "paragraph":
                _error("reference_block_not_found", "citation anchor block missing",
                       {"citationId": cid, "blockId": bid})
            if any(r.get("type") == "field" for r in block.get("runs") or []):
                _error("field_paragraph_not_editable",
                       "citation anchor cannot be in a field paragraph", {})
        except OutlineError as exc:
            raise ValueError("invalid documentRefs citation: " + exc.message)
        if block is None:
            raise ValueError("citation anchor block missing")
        text = paragraph_text(block)
        st, en = raw["start"], raw["end"]
        if en > len(text) or text[st:en] != raw["displayText"]:
            raise ValueError("citation range does not match block text")
        cited_ids.add(cid)
        anchor_blocks.setdefault(bid, []).append((st, en))
        citations.append(copy.deepcopy(raw))
    raw_refs = refs.get("crossRefs")
    if not isinstance(raw_refs, list):
        raise ValueError("documentRefs crossRefs must be a list")
    cross_refs = []
    ref_ids = set()
    for raw in raw_refs:
        try:
            validate_anchor_fields(raw, CROSS_REF_KEYS)
            rid = raw.get("refId")
            if not isinstance(rid, str) or not rid or rid in ref_ids:
                _error("invalid_reference_id", "refId invalid or duplicate", {})
            bid = raw["blockId"]
            block = block_map.get(bid)
            if block is None or block.get("type") != "paragraph":
                _error("reference_block_not_found", "cross-reference anchor block missing",
                       {"refId": rid, "blockId": bid})
            if any(r.get("type") == "field" for r in block.get("runs") or []):
                _error("field_paragraph_not_editable",
                       "cross-reference anchor cannot be in a field paragraph", {})
            target_id = raw.get("targetBlockId")
            target_ref = raw.get("targetRef")
            if not isinstance(target_id, str) or not target_id:
                _error("invalid_cross_reference_target", "targetBlockId invalid", {})
            if not isinstance(target_ref, str) or not target_ref:
                _error("invalid_cross_reference_target", "targetRef invalid", {})
            kind = normalize_crossref_kind(raw.get("kind"))
            broken = raw.get("broken")
            if not isinstance(broken, bool):
                _error("invalid_cross_reference_target", "broken must be bool", {})
            target = block_map.get(target_id)
            if broken:
                if target is not None:
                    ttype = target.get("type")
                    valid_target = (ttype in ("image", "table")
                                    or (ttype == "paragraph"
                                        and target.get("style") in HEADING_STYLES))
                    if valid_target:
                        _error("invalid_cross_reference_target",
                               "broken cross-reference target still exists and is valid", {})
            else:
                if target is None:
                    _error("reference_target_not_found",
                           "non-broken cross-reference target missing",
                           {"refId": rid, "targetBlockId": target_id}, code="not_found")
                ttype = target.get("type")
                if not (ttype in ("image", "table")
                        or (ttype == "paragraph"
                            and target.get("style") in HEADING_STYLES)):
                    _error("invalid_cross_reference_target",
                           "cross-reference target has invalid type", {})
        except OutlineError as exc:
            raise ValueError("invalid documentRefs crossRef: " + exc.message)
        text = paragraph_text(block)
        st, en = raw["start"], raw["end"]
        if en > len(text) or text[st:en] != raw["displayText"]:
            raise ValueError("cross-reference range does not match block text")
        ref_ids.add(rid)
        anchor_blocks.setdefault(raw["blockId"], []).append((st, en))
        cross_refs.append(copy.deepcopy(raw))
    for bid, spans in anchor_blocks.items():
        spans.sort()
        for i in range(1, len(spans)):
            if spans[i][0] < spans[i - 1][1]:
                raise ValueError("overlapping reference anchors in same paragraph")
    raw_tocs = refs.get("tocs")
    if not isinstance(raw_tocs, list):
        raise ValueError("documentRefs tocs must be a list")
    tocs = []
    toc_ids = set()
    managed_blocks = set()
    for raw in raw_tocs:
        if not isinstance(raw, dict) or set(raw) != set(TOC_KEYS):
            raise ValueError("invalid documentRefs toc fields")
        try:
            tid = raw.get("tocId")
            if not isinstance(tid, str) or not tid or tid in toc_ids:
                _error("invalid_toc_id", "tocId invalid or duplicate", {})
            bid = raw.get("blockId")
            block = block_map.get(bid)
            if block is None or block.get("type") != "paragraph":
                _error("reference_block_not_found", "toc block missing",
                       {"tocId": tid, "blockId": bid})
            levels = normalize_toc_levels(raw.get("levels"))
            title = normalize_title(raw.get("title"))
            entries = raw.get("entries")
            display = raw.get("displayText")
            if not isinstance(entries, list) or not isinstance(display, str):
                _error("invalid_toc_entries", "toc entries/displayText invalid", {})
            for e in entries:
                if not isinstance(e, dict) or set(e) != set(TOC_ENTRY_KEYS):
                    _error("invalid_toc_entries", "toc entry fields invalid", {})
                if e.get("level") not in levels:
                    _error("invalid_toc_entries", "toc entry level invalid", {})
                if not isinstance(e.get("text"), str):
                    _error("invalid_toc_entries", "toc entry text invalid", {})
                if not isinstance(e.get("bookmark"), (str, type(None))):
                    _error("invalid_toc_entries", "toc entry bookmark invalid", {})
                if isinstance(e.get("page"), bool) or not isinstance(e.get("page"), int) or e["page"] < 0:
                    _error("invalid_toc_entries", "toc entry page invalid", {})
                hb = block_map.get(e.get("blockId"))
                if hb is None or hb.get("type") != "paragraph" \
                        or hb.get("style") not in HEADING_STYLES:
                    _error("invalid_toc_entries", "toc entry heading missing", {})
                if e["level"] != HEADING_STYLES[hb["style"]]:
                    _error("invalid_toc_entries", "toc entry level mismatch", {})
        except OutlineError as exc:
            raise ValueError("invalid documentRefs toc: " + exc.message)
        if paragraph_text(block) != display or display != render_toc_text(title, entries):
            raise ValueError("toc block text does not match displayText")
        toc_ids.add(tid)
        managed_blocks.add(raw["blockId"])
        tocs.append(copy.deepcopy(raw))
    raw_bibs = refs.get("bibliographies")
    if not isinstance(raw_bibs, list):
        raise ValueError("documentRefs bibliographies must be a list")
    bibs = []
    bib_ids = set()
    for raw in raw_bibs:
        if not isinstance(raw, dict) or set(raw) != set(BIB_KEYS):
            raise ValueError("invalid documentRefs bibliography fields")
        try:
            bid_id = raw.get("bibId")
            if not isinstance(bid_id, str) or not bid_id or bid_id in bib_ids:
                _error("invalid_bibliography_id", "bibId invalid or duplicate", {})
            bid = raw.get("blockId")
            block = block_map.get(bid)
            if block is None or block.get("type") != "paragraph" or bid in managed_blocks:
                _error("reference_block_not_found", "bibliography block missing", {})
            title = normalize_title(raw.get("title"))
            style = normalize_citation_style(raw.get("style"))
            entries = raw.get("entries")
            display = raw.get("displayText")
            if not isinstance(entries, list) or not isinstance(display, str):
                _error("invalid_bibliography_entries",
                       "bibliography entries/displayText invalid", {})
            for e in entries:
                if not isinstance(e, dict) or set(e) != set(BIB_ENTRY_KEYS):
                    _error("invalid_bibliography_entries",
                           "bibliography entry fields invalid", {})
                key = e.get("key")
                if key not in items_by_key:
                    _error("invalid_bibliography_entries",
                           "bibliography entry key missing", {"key": key})
                if style == "numeric":
                    if isinstance(e.get("number"), bool) or not isinstance(e.get("number"), int) \
                            or e["number"] < 1:
                        _error("invalid_bibliography_entries",
                               "numeric bibliography entry number invalid", {})
                elif e.get("number") is not None:
                    _error("invalid_bibliography_entries",
                           "author-year bibliography entry number must be null", {})
                if not isinstance(e.get("text"), str) or not e["text"]:
                    _error("invalid_bibliography_entries",
                           "bibliography entry text invalid", {})
        except OutlineError as exc:
            raise ValueError("invalid documentRefs bibliography: " + exc.message)
        if paragraph_text(block) != display or display != render_bibliography_text(title, entries):
            raise ValueError("bibliography block text does not match displayText")
        bib_ids.add(bid_id)
        managed_blocks.add(raw["blockId"])
        bibs.append(copy.deepcopy(raw))
    return {"schema": REFS_SCHEMA, "items": items, "citations": citations,
            "crossRefs": cross_refs, "tocs": tocs, "bibliographies": bibs}


def paragraph_text(block):
    pieces = []
    for run in block.get("runs") or []:
        if isinstance(run, dict) and run.get("type") == "text":
            pieces.append(str(run.get("text", "")))
    return "".join(pieces)


F06_PROFILE = {
    "profileId": "word-citations-toc-crossrefs-f06-headless",
    "label": "F06 Word 引文、图注、目录与交叉引用（内部无头扩展）",
    "referenceKind": "internal-headless-profile",
    "task": "EXT-F06",
    "catalogId": "F06",
    "gapCardId": "GAP-EXT-word-F06-macos-arm64",
    "notRealDesktopAcceptance": True,
}

F06_CAPABILITIES = [
    {
        "id": "f06_block_move_caption_bookmark_sync",
        "title": "确定性块移动与图注/表注/书签/节归属稳定",
        "status": "supported",
        "publicApi": ["DocumentSession.move_block"],
        "note": "Deterministic block reorder by after/before/index preserving block IDs, fields, comments/range anchors, tracked revisions and section membership boundaries; section_break blocks cannot be moved and a section break cannot become the first block; moving image/table/heading/paragraph updates captions, auto bookmarks, sections, citations, bibliography, cross-references and TOC atomically via sync.",
    },
    {
        "id": "f06_citations_bibliography_sync",
        "title": "引文条目注册、numeric/author-year 引文与参考文献表同步",
        "status": "supported",
        "publicApi": ["DocumentSession.set_citation_items",
                      "DocumentSession.list_citation_items",
                      "DocumentSession.insert_citation",
                      "DocumentSession.delete_citation",
                      "DocumentSession.insert_bibliography",
                      "DocumentSession.list_bibliographies",
                      "DocumentSession.update_fields"],
        "note": "Pure JSON citation items (key or id, authors, year, title, journal/container); exact single-paragraph Unicode offsets; numeric numbering by first document appearance with repeated keys sharing numbers, author-year formatting (1 author surname, 2 'A & B', 3+ 'A et al.', repeated same-author years per key), bibliography blocks for numeric or alphabetical author-year styles containing cited items only; insert/delete/move/library updates renumber citation displays and bibliography content atomically.",
    },
    {
        "id": "f06_cross_references_sync",
        "title": "图/表/标题交叉引用与页码/失效标记同步",
        "status": "supported",
        "publicApi": ["DocumentSession.insert_cross_reference",
                      "DocumentSession.delete_cross_reference",
                      "DocumentSession.list_cross_references",
                      "DocumentSession.get_cross_reference"],
        "note": "Cross-reference anchors at paragraph offsets target image/table blocks or Heading1/2/3 paragraphs by blockId or bookmark; kinds number/text/page/full; labels follow figureNumber/tableNumber/bookmark renumbering, heading numbering/text, F04 section-aware page plan pages; deleted targets become broken=true with explicit [失效交叉引用: ...] text instead of stale numbers; anchors never cross paragraphs.",
    },
    {
        "id": "f06_automatic_toc_page_numbers",
        "title": "多级自动目录、标题变更与节感知页码同步",
        "status": "supported",
        "publicApi": ["DocumentSession.insert_toc", "DocumentSession.get_toc",
                      "DocumentSession.list_tocs", "DocumentSession.update_fields"],
        "note": "TOC blocks generated from Heading1/Heading2/Heading3 paragraphs filtered by levels (1/2/3), excluding TOC/bibliography managed blocks, with structured entries (level/text/blockId/bookmark/page) and deterministic display text; moving/editing/restyling/deleting headings updates order/text/levels and F04 section-aware global page numbers; multiple TOCs supported, duplicate tocId rejected.",
    },
    {
        "id": "f06_refs_snapshot_undo_legacy_shape",
        "title": "可选 documentRefs 快照、严格校验、撤销与旧形状兼容",
        "status": "supported",
        "publicApi": ["DocumentSession.to_snapshot", "DocumentSession.from_snapshot",
                      "DocumentSession.undo", "DocumentSession.redo"],
        "note": "Optional top-level documentRefs key only when F06 state exists; legacy 14-key/comment/sections/review snapshots unchanged; strict validation of items/citations/crossRefs/tocs/bibliographies, anchor text slices, non-overlap, target broken consistency and managed block text; reopen reproduces citation/crossref text, bibliography/TOC entries/pages and continues editing/moving/undo; F06 mutations enter existing undo/redo.",
    },
    {
        "id": "f06_format_and_manuscript_scope_limits",
        "title": "纯文本格式/单一目录模板/结构限制与 DOCX 忽略新域",
        "status": "limited_degradation",
        "publicApi": None,
        "note": "Deterministic plain-text citation/bibliography/TOC formats only (no CSL styles, footnotes/endnotes, table of figures/tables, rich formatting, multiple citation styles per document beyond per-anchor style); TOC/bibliography blocks are generated paragraphs whose manual edits are overwritten on sync; inline F06 anchors cannot be inserted inside field paragraphs and generic text edits overlapping an anchor are rejected reference_anchor_conflict; moving section_break blocks is unsupported; cyclic cross-reference target text is not resolved; DOCX adapter unchanged exports rendered flat text only (no Word citation/TOC/crossref/SEQ fields, auto-update, or documentRefs).",
    },
    {
        "id": "f06_native_word_wps_fields_and_gui",
        "title": "原生 Word/WPS 引文/目录/交叉引用/SEQ 域与自动更新 GUI",
        "status": "unsupported",
        "publicApi": None,
        "note": "No native DOCX citation/bibliography/TOC/REF/PAGEREF/SEQ field write-back, no Word/WPS field cache/update behavior, no references library UI, no GUI editing, no Word citation style gallery or bibliography manager integration.",
    },
    {
        "id": "f06_real_word_wps_reopen_update_parity",
        "title": "真实 Word/WPS 重开与更新域/引文样式对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "Not compared against genuine Word/WPS reopen/update of citation fields, bibliography styles, TOC page numbers, cross-reference REF/SEQ labels or section-aware page fields; no external desktop software installed, launched or used on real documents.",
    },
    {
        "id": "f06_real_gui_visual_parity",
        "title": "真实目录/引文/交叉引用 GUI 与目视验收对拍",
        "status": "unverified_external",
        "publicApi": None,
        "note": "No GUI TOC/citation/bibliography/cross-reference layout, page preview, author-year typography, IME or visual acceptance verified; no real user documents/config touched.",
    },
]

F06_UNVERIFIED_EXTERNAL = {
    "verified": False,
    "profileId": "word-citations-toc-crossrefs-f06-headless",
    "policy": "headless boundary: no Microsoft Word/WPS/LibreOffice/GUI launch; no download/install; no real user document/config read or write",
    "softwareStatement": "Microsoft Word, WPS Writer and LibreOffice Writer desktop software were not downloaded, installed or launched by this card; real Word/WPS reopen/update parity for citations/bibliography styles/TOC pages/cross-references and DOCX field parts were not compared",
    "nativeFormats": [".docx", ".doc", ".rtf", ".odt"],
    "features": {
        "wordWpsCitationFieldUpdateParity": False,
        "wordWpsBibliographyStyleFormattingParity": False,
        "wordWpsTOCPageNumberUpdateParity": False,
        "wordWpsCrossRefREFSEQUpdateParity": False,
        "nativeDocxCitationTOCQueryFieldsWriteBack": False,
        "citationManagerLibraryIntegrationParity": False,
        "guiLiteratureTOCInteraction": False,
        "visualAcceptance": False,
    },
    "requiredForVerification": "Owner-approved isolated machine with genuine Word/WPS desktop and synthetic fixtures; never download/install/launch from this card.",
    "noLaunchStatement": "This card did not launch, install, download or connect to Word, WPS, LibreOffice, any GUI toolkit, printer driver or any real user document/data/config.",
}


def f06_profile_info():
    return copy.deepcopy(F06_PROFILE)


def f06_capability_report():
    counts = {"supported": 0, "limited_degradation": 0,
              "unsupported": 0, "unverified_external": 0}
    for item in F06_CAPABILITIES:
        counts[item["status"]] += 1
    return {
        "profile": f06_profile_info(),
        "capabilities": copy.deepcopy(F06_CAPABILITIES),
        "summary": counts,
        "total": len(F06_CAPABILITIES),
        "unsupportedCodes": {
            "f06_native_word_wps_fields_and_gui": "unsupported",
            "f06_real_word_wps_reopen_update_parity": "unverified_external",
            "f06_real_gui_visual_parity": "unverified_external",
        },
        "disclaimer": "F06 supports only internal headless block moves, plain-text citation/bibliography numbering and formatting, figure/table/heading/page cross-references, generated TOC entries/pages sync, optional documentRefs snapshot and undo; real Word/WPS reopen/field update parity, native DOCX citation/TOC/cross-reference/SEQ fields and GUI/visual acceptance remain unverified or unsupported.",
    }


def f06_unverified_external_report():
    return copy.deepcopy(F06_UNVERIFIED_EXTERNAL)
