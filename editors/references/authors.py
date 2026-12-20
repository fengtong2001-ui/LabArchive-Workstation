"""Author name parsing/formatting for references (stdlib only, no external data).

Author representation: {"family": str, "given": str, "literal": bool}.  Order in the
entry's authors list is always preserved.  Institutional authors and CJK names are kept
as literal display strings; comma-separated Western names become family/given pairs.
"""
from __future__ import annotations

import re

CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff]")
INSTITUTION_RE = re.compile(
    r"(?i)(?:university|institute|college|school|center|centre|organization|organisation|"
    r"association|society|ministry|department|agency|committee|laboratory|laboratories|"
    r"hospital|clinic|consortium|collaboration|foundation|federation|academy|"
    r"\bwho\b|\bcdc\b|\bnih\b|\bfda\b|\bunicef\b|\bunesco\b|\bworld bank\b|"
    r"大学|学院|研究所|研究院|研究中心|中心|学会|协会|委员会|医院|实验室|集团|公司|政府|"
    r"管理局|局|署|部|厅|办公室)")
ACRONYM_RE = re.compile(r"^[A-Z][A-Z0-9&.\-]{1,}$")


def _clean(text):
    return re.sub(r"\s+", " ", str(text or "").strip())


def parse_author_name(raw, wrapped=False, style=None):
    """Parse one author token; preserve literal institutions/CJK names verbatim."""
    text = _clean(raw)
    original = text
    if not text:
        return {"family": "", "given": "", "literal": True, "raw": original}
    if wrapped:
        return {"family": text, "given": "", "literal": True, "raw": original}
    if text.endswith(",") and text.count(",") == 1:
        # RIS trailing-comma corporate convention: "World Health Organization,"
        return {"family": text[:-1].strip(), "given": "", "literal": True, "raw": original}
    if "," in text:
        family, given = text.split(",", 1)
        family = family.strip()
        given = given.strip()
        if not given:
            return {"family": family, "given": "", "literal": True, "raw": original}
        return {"family": family, "given": given, "literal": False, "raw": original}
    if CJK_RE.search(text) or INSTITUTION_RE.search(text) or ACRONYM_RE.match(text):
        return {"family": text, "given": "", "literal": True, "raw": original}
    parts = text.split()
    if len(parts) == 1:
        return {"family": parts[0], "given": "", "literal": False, "raw": original}
    family = parts[-1]
    given = " ".join(parts[:-1])
    return {"family": family, "given": given, "literal": False, "raw": original}


def family_name(author):
    return str(author.get("family") or author.get("raw") or "")


def initials(given):
    given = _clean(given)
    if not given:
        return ""
    out = []
    for token in given.split():
        clean = token.strip(".,")
        if not clean:
            continue
        if "-" in clean:
            pieces = [p for p in clean.split("-") if p]
            out.append("-".join(p[0].upper() + "." for p in pieces))
        else:
            out.append(clean[0].upper() + ".")
    return " ".join(out)


def format_authors_intext(entry):
    authors = entry.get("authors") or []
    if not authors:
        return "Anon."
    first = family_name(authors[0]) or "Anon."
    if len(authors) == 1:
        return first
    if len(authors) == 2:
        return "%s & %s" % (first, family_name(authors[1]) or "Anon.")
    return "%s et al." % first


def format_authors_bibliography(entry, style="author-year"):
    authors = entry.get("authors") or []
    if not authors:
        return "Anonymous"
    if style == "numeric":
        parts = []
        for a in authors:
            if a.get("literal"):
                parts.append(family_name(a))
            else:
                ini = initials(a.get("given", ""))
                parts.append(("%s %s" % (family_name(a), ini)).strip())
        return ", ".join(p for p in parts if p)
    parts = []
    for a in authors:
        if a.get("literal"):
            parts.append(family_name(a))
        else:
            ini = initials(a.get("given", ""))
            parts.append(("%s, %s" % (family_name(a), ini)).strip(", "))
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + ", & " + parts[-1]


def first_author_sort(entry):
    authors = entry.get("authors") or []
    if not authors:
        return "~anon"
    return family_name(authors[0]).strip().lower()


def title_sort(entry):
    text = str(entry.get("title") or "").strip().lower()
    return re.sub(r"[^\w\s]", "", text)


def entry_sort_key(entry):
    return (first_author_sort(entry), str(entry.get("year") or ""),
            title_sort(entry), str(entry.get("entryId") or ""))
