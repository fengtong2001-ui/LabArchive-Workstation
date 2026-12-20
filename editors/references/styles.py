"""Citation styles: numeric and author-year rendering for references (MOD-J).

Rendering is pure: it consumes entry dictionaries and citation anchors (entryId + page)
and returns display strings only; it never mutates entry metadata or attachments.
Rules:
- numeric: citations numbered by first appearance in document order; in-text "[n]"
  with optional locator "[n, p. 5]" / "[n, pp. 5-7]"; bibliography sorted by number.
- author-year: in-text "(Family, YEAR)" / "(Family & Other, YEAR)" /
  "(Family et al., YEAR)" with optional ", p. N"/", pp. N-M"; same first-author+year
  groups get suffixes a, b, ... in title/entryId order; bibliography sorted by
  first author, year, title, entryId.
"""
from __future__ import annotations

import re

from .authors import (entry_sort_key, first_author_sort, format_authors_bibliography,
                      format_authors_intext, title_sort)

STYLE_IDS = ("numeric", "author-year")
STYLE_SPECS = {
    "numeric": {
        "id": "numeric", "label": "数字序（numeric）",
        "citationOrder": "first-appearance document order",
        "inText": "[n] or [n, p. N] or [n, pp. N-M]",
        "bibliographySort": "citation number ascending",
        "pageRule": "single page -> p. N; range/list -> pp. N-M",
        "sameYearDisambiguation": "not applicable",
    },
    "author-year": {
        "id": "author-year", "label": "作者年份制（author-year）",
        "citationOrder": "document order; bibliography alphabetical",
        "inText": "(Family, YEAR) / (Family & Other, YEAR) / (Family et al., YEAR), "
                  "with year suffix a/b/... and optional page locator",
        "bibliographySort": "first author, year, title, entryId",
        "pageRule": "single page -> p. N; range/list -> pp. N-M",
        "sameYearDisambiguation": "suffix a, b, ... for same first-author+year, "
                                  "ordered by title then entryId",
    },
}


def normalize_page_locator(page):
    if page is None:
        return None
    if not isinstance(page, str):
        page = str(page)
    text = page.strip()
    if not text:
        return None
    text = re.sub(r"^(?:pp?\.?\s*)", "", text, flags=re.I).strip()
    text = text.replace("--", "-")
    text = re.sub(r"[–—−]", "-", text)
    text = re.sub(r"\s*-\s*", "-", text)
    text = re.sub(r"\s+", " ", text)
    if re.fullmatch(r"\d+", text):
        return "p. %s" % text
    if re.fullmatch(r"\d+-\d+", text):
        a, b = text.split("-", 1)
        return "pp. %s-%s" % (a, b)
    if re.fullmatch(r"[0-9,\s&\-]+", text) and re.search(r"\d", text):
        return "pp. %s" % text
    return "p. %s" % text


def _suffix(index):
    letters = "abcdefghijklmnopqrstuvwxyz"
    out = ""
    n = index
    while True:
        out = letters[n % 26] + out
        n = n // 26 - 1
        if n < 0:
            break
    return out


def disambiguate_author_year(cited_entries):
    groups = {}
    for entry in cited_entries:
        key = (first_author_sort(entry), str(entry.get("year") or ""))
        groups.setdefault(key, []).append(entry)
    suffixes = {}
    for key, items in groups.items():
        if len(items) <= 1:
            suffixes[items[0]["entryId"]] = ""
            continue
        ordered = sorted(items, key=lambda e: (title_sort(e), str(e.get("entryId") or "")))
        for i, entry in enumerate(ordered):
            suffixes[entry["entryId"]] = _suffix(i)
    return suffixes


def year_label(entry, suffix=""):
    return "%s%s" % (str(entry.get("year") or ""), suffix or "")


def render_citation_text(entry, style, page=None, suffix="", number=None):
    locator = normalize_page_locator(page)
    if style == "numeric":
        if number is None:
            raise ValueError("numeric style requires citation number")
        if locator:
            return "[%s, %s]" % (number, locator)
        return "[%s]" % number
    authors = format_authors_intext(entry)
    year = year_label(entry, suffix)
    if locator:
        return "(%s, %s, %s)" % (authors, year, locator)
    return "(%s, %s)" % (authors, year)


def render_bibliography_text(entry, style, number=None, suffix=""):
    authors = format_authors_bibliography(entry, style)
    year = year_label(entry, suffix)
    title = str(entry.get("title") or "").strip()
    venue_bits = []
    container = str(entry.get("containerTitle") or "").strip()
    if container:
        venue_bits.append(container)
    vol = str(entry.get("volume") or "").strip()
    issue = str(entry.get("issue") or "").strip()
    if vol and issue:
        venue_bits.append("%s(%s)" % (vol, issue))
    elif vol:
        venue_bits.append(vol)
    elif issue:
        venue_bits.append("(%s)" % issue)
    pages = str(entry.get("pages") or "").strip()
    if pages:
        venue_bits.append(pages)
    venue = ", ".join(venue_bits)
    ids = entry.get("identifiers") or {}
    doi = str(ids.get("DOI") or "").strip()
    url = str(ids.get("URL") or "").strip()
    link = ""
    if doi:
        link = doi if re.match(r"^https?://", doi, re.I) else "https://doi.org/" + doi
    elif url:
        link = url
    prefix = "[%s] " % number if style == "numeric" and number is not None else ""
    text = "%s%s (%s). %s" % (prefix, authors, year, title)
    if venue:
        text += ". " + venue
    if link:
        text += ". " + link
    text = re.sub(r"\s+", " ", text).strip()
    if not text.endswith("."):
        text += "."
    return text


def render(citations, entries_by_id, style="numeric"):
    """Render ordered citations + bibliography without mutating any entry.

    citations: ordered list of {"citationId", "entryId", "page"} where entryId is the
    canonical active entry id.  entries_by_id must contain all cited entries.
    """
    if style not in STYLE_IDS:
        raise ValueError("unknown citation style %r" % (style,))
    ordered = list(citations)
    unique_ids = []
    for c in ordered:
        eid = c["entryId"]
        if eid not in entries_by_id:
            raise ValueError("citation %r references unknown entry %r" % (c.get("citationId"), eid))
        if eid not in unique_ids:
            unique_ids.append(eid)
    cited_entries = [entries_by_id[eid] for eid in unique_ids]
    if style == "numeric":
        number_map = {eid: i + 1 for i, eid in enumerate(unique_ids)}
        suffixes = {eid: "" for eid in unique_ids}
        sorted_ids = list(unique_ids)
        citation_rows = []
        for idx, c in enumerate(ordered):
            eid = c["entryId"]
            entry = entries_by_id[eid]
            num = number_map[eid]
            citation_rows.append({
                "citationId": c["citationId"], "entryId": eid,
                "position": idx + 1, "number": num,
                "displayText": render_citation_text(entry, style, page=c.get("page"),
                                                    suffix="", number=num),
                "yearLabel": year_label(entry, ""), "suffix": "",
            })
        bibliography = []
        for num, eid in enumerate(sorted_ids, start=1):
            entry = entries_by_id[eid]
            bibliography.append({
                "entryId": eid, "number": num, "position": num,
                "text": render_bibliography_text(entry, style, number=num, suffix=""),
                "yearLabel": year_label(entry, ""), "suffix": "",
            })
    else:
        suffixes = disambiguate_author_year(cited_entries)
        sorted_ids = [e["entryId"] for e in sorted(cited_entries, key=entry_sort_key)]
        citation_rows = []
        for idx, c in enumerate(ordered):
            eid = c["entryId"]
            entry = entries_by_id[eid]
            suf = suffixes.get(eid, "")
            citation_rows.append({
                "citationId": c["citationId"], "entryId": eid,
                "position": idx + 1, "number": idx + 1,
                "displayText": render_citation_text(entry, style, page=c.get("page"),
                                                    suffix=suf, number=None),
                "yearLabel": year_label(entry, suf), "suffix": suf,
            })
        bibliography = []
        for idx, eid in enumerate(sorted_ids, start=1):
            entry = entries_by_id[eid]
            suf = suffixes.get(eid, "")
            bibliography.append({
                "entryId": eid, "number": None, "position": idx,
                "text": render_bibliography_text(entry, style, number=None, suffix=suf),
                "yearLabel": year_label(entry, suf), "suffix": suf,
            })
    return {
        "style": style, "styleSpec": dict(STYLE_SPECS[style]),
        "citations": citation_rows, "bibliography": bibliography,
        "disambiguation": suffixes,
        "numberMap": ({eid: i + 1 for i, eid in enumerate(unique_ids)}
                      if style == "numeric" else {}),
        "sortedEntryIds": sorted_ids,
    }
