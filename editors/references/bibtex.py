"""BibTeX batch parser for MOD-J (stdlib only, no file I/O).

Handles multiple entries, braces/quotes/macros/concatenation, escaped characters,
LaTeX accents (converted to Unicode), brace-protected institutional authors, CJK
names, and explicit parse errors.  No third-party BibTeX library is used.
"""
from __future__ import annotations

import re

from .authors import parse_author_name

ACCENT_MAPS = {
    "'": dict(zip("aeiouycnszAEIOUYCNSZ",
                  "áéíóúýćńśźÁÉÍÓÚÝĆŃŚŹ")),
    "`": dict(zip("aeiouAEIOU", "àèìòùÀÈÌÒÙ")),
    "^": dict(zip("aeiouAEIOU", "âêîôûÂÊÎÔÛ")),
    '"': dict(zip("aeiouyAEIOUY", "äëïöüÿÄËÏÖÜŸ")),
    "~": dict(zip("anoANO", "ãñõÃÑÕ")),
    "=": dict(zip("aeiouAEIOU", "āēīōūĀĒĪŌŪ")),
    ".": dict(zip("zZ", "żŻ")),
}
LETTER_ACCENT_MAPS = {
    "c": dict(zip("cC", "çÇ")),
    "v": dict(zip("sczrSCZR", "ščžřŠČŽŘ")),
    "r": dict(zip("aAuU", "åÅůŮ")),
    "H": dict(zip("oOuU", "őŐűŰ")),
    "u": dict(zip("aegiuAEGIU", "ăĕğĭŭĂĔĞĬŬ")),
    "d": dict(zip("zZ", "żŻ")),
    "k": dict(zip("aA", "ąĄ")),
}
SPECIAL_COMMANDS = {
    "ss": "ß", "ae": "æ", "AE": "Æ", "oe": "œ", "OE": "Œ",
    "aa": "å", "AA": "Å", "o": "ø", "O": "Ø", "l": "ł", "L": "Ł",
    "i": "ı", "j": "ȷ",
}
ACCENT_RE = re.compile(r"\\([\x27`\x22^~=.])\s*\{?\s*([A-Za-z])(?:\s*\})?")
LETTER_ACCENT_RE = re.compile(r"\\([cvrHudk])\s*\{?\s*([A-Za-z])(?:\s*\})?")
SPECIAL_RE = re.compile(r"\\(ss|ae|AE|oe|OE|aa|AA|o|O|l|L|i|j)\b")

BIBTEX_TYPES = {
    "article": "article-journal",
    "inproceedings": "conference-paper",
    "conference": "conference-paper",
    "book": "book",
    "incollection": "chapter",
    "inbook": "chapter",
    "phdthesis": "thesis",
    "mastersthesis": "thesis",
    "techreport": "report",
    "report": "report",
    "online": "webpage",
    "electronic": "webpage",
    "misc": "misc",
    "unpublished": "manuscript",
}


def decode_latex(text):
    if text is None:
        return ""
    s = str(text)
    s = s.replace(r"\{", "\x01").replace(r"\}", "\x02")
    s = SPECIAL_RE.sub(lambda m: SPECIAL_COMMANDS.get(m.group(1), m.group(0)), s)

    def accent_repl(m):
        accent, letter = m.group(1), m.group(2)
        mapping = ACCENT_MAPS.get(accent, {})
        return mapping.get(letter, letter)

    s = ACCENT_RE.sub(accent_repl, s)

    def letter_accent_repl(m):
        cmd, letter = m.group(1), m.group(2)
        mapping = LETTER_ACCENT_MAPS.get(cmd, {})
        return mapping.get(letter, letter)

    s = LETTER_ACCENT_RE.sub(letter_accent_repl, s)
    replacements = {
        r"\&": "&", r"\%": "%", r"\_": "_", r"\#": "#", r"\$": "$",
        r"\\": " ", r"\ ": " ", r"\/": "", r"\-": "", r"\, ": " ",
        "~": " ",
    }
    for src, dst in replacements.items():
        s = s.replace(src, dst)
    s = s.replace("{", "").replace("}", "")
    s = s.replace("\x01", "{").replace("\x02", "}")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _skip_ws(text, i):
    n = len(text)
    while i < n and text[i].isspace():
        i += 1
    return i


def _read_balanced(text, i, open_ch="{", close_ch="}"):
    """i points at open_ch; return (inner, end_index_after_close) or raise ValueError."""
    depth = 0
    j = i
    n = len(text)
    while j < n:
        ch = text[j]
        if ch == "\\" and j + 1 < n:
            j += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[i + 1:j], j + 1
        j += 1
    raise ValueError("unbalanced %s...%s" % (open_ch, close_ch))


def _split_top_level(text, sep_re):
    out = []
    depth = 0
    i = 0
    start = 0
    n = len(text)
    compiled = re.compile(sep_re, re.I)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "{":
            depth += 1
            i += 1
            continue
        if ch == "}":
            depth = max(0, depth - 1)
            i += 1
            continue
        if depth == 0:
            m = compiled.match(text, i)
            if m:
                out.append(text[start:i])
                i = m.end()
                start = i
                continue
        i += 1
    out.append(text[start:])
    return out


def _is_wrapped_braces(token):
    token = token.strip()
    if len(token) < 2 or token[0] != "{" or token[-1] != "}":
        return False
    try:
        inner, end = _read_balanced(token, 0)
        return end == len(token)
    except ValueError:
        return False


def parse_author_list(raw):
    if not raw or not str(raw).strip():
        return [], []
    tokens = _split_top_level(str(raw), r"\s+and\s+")
    authors = []
    warnings = []
    for token in tokens:
        token = token.strip()
        if not token:
            continue
        if _is_wrapped_braces(token):
            inner = token[1:-1]
            name = decode_latex(inner)
            authors.append({"family": name, "given": "", "literal": True, "raw": token})
        else:
            cleaned = decode_latex(token)
            if not cleaned:
                continue
            author = parse_author_name(cleaned, wrapped=False, style="bibtex")
            authors.append(author)
        if not authors:
            warnings.append("empty_author_token")
    return authors, warnings


def _parse_fields(content):
    fields = {}
    errors = []
    macros = {}
    i = 0
    n = len(content)
    while True:
        i = _skip_ws(content, i)
        while i < n and content[i] == ",":
            i += 1
            i = _skip_ws(content, i)
        if i >= n:
            break
        m = re.match(r"[A-Za-z][A-Za-z0-9_:\-]*", content[i:])
        if not m:
            snippet = content[i:i + 40].strip()
            errors.append({"reason": "malformed_field", "snippet": snippet})
            break
        name = m.group(0).lower()
        i += len(m.group(0))
        i = _skip_ws(content, i)
        if i >= n or content[i] != "=":
            errors.append({"reason": "missing_equals", "field": name})
            nxt = content.find(",", i)
            if nxt < 0:
                break
            i = nxt + 1
            continue
        i += 1
        parts = []
        while True:
            i = _skip_ws(content, i)
            if i >= n:
                errors.append({"reason": "missing_value", "field": name})
                break
            ch = content[i]
            if ch == "{":
                try:
                    inner, end = _read_balanced(content, i, "{", "}")
                except ValueError as exc:
                    errors.append({"reason": "unbalanced_braces", "field": name,
                                   "message": str(exc)})
                    i = n
                    break
                parts.append(inner)
                i = end
            elif ch == '"':
                j = i + 1
                buf = []
                closed = False
                while j < n:
                    if content[j] == "\\" and j + 1 < n:
                        buf.append(content[j:j + 2])
                        j += 2
                        continue
                    if content[j] == '"':
                        closed = True
                        j += 1
                        break
                    buf.append(content[j])
                    j += 1
                if not closed:
                    errors.append({"reason": "unterminated_quote", "field": name})
                    i = n
                    break
                parts.append("".join(buf))
                i = j
            elif ch.isdigit():
                m2 = re.match(r"\d+", content[i:])
                parts.append(m2.group(0))
                i += len(m2.group(0))
            else:
                m2 = re.match(r"[A-Za-z][A-Za-z0-9_:\-]*", content[i:])
                if not m2:
                    errors.append({"reason": "invalid_value", "field": name})
                    break
                macro = m2.group(0).lower()
                if macro in macros:
                    parts.append(macros[macro])
                else:
                    errors.append({"reason": "undefined_macro", "field": name,
                                   "macro": macro})
                i += len(m2.group(0))
            i = _skip_ws(content, i)
            if i < n and content[i] == "#":
                i += 1
                continue
            break
        if name in fields:
            errors.append({"reason": "duplicate_field", "field": name})
        fields[name] = "".join(parts)
        i = _skip_ws(content, i)
        if i < n and content[i] == ",":
            i += 1
            continue
        if i < n:
            errors.append({"reason": "unexpected_char", "field": name,
                           "char": content[i]})
            nxt = content.find(",", i)
            if nxt < 0:
                break
            i = nxt + 1
    return fields, errors


def _normalize_pages(raw):
    text = decode_latex(raw)
    text = text.replace("--", "-")
    text = re.sub(r"\s*-\s*", "-", text)
    return text.strip()


def _year_from(raw):
    text = decode_latex(raw).strip()
    m = re.search(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)", text)
    return m.group(1) if m else ""


def _build_entry(type_raw, cite_key, raw_fields, errors, raw_text, record_index):
    def clean(name):
        return decode_latex(raw_fields.get(name, ""))

    title = clean("title")
    type_lower = str(type_raw or "").strip().lower()
    entry_type = BIBTEX_TYPES.get(type_lower, "misc")
    warnings = []
    authors, aw = parse_author_list(raw_fields.get("author", ""))
    warnings.extend(aw)
    if not authors and raw_fields.get("editor"):
        authors, ew = parse_author_list(raw_fields.get("editor", ""))
        warnings.extend(ew)
        warnings.append("used_editor_as_author")
    year_field = raw_fields.get("year") or raw_fields.get("date") or ""
    year = _year_from(year_field)
    if type_lower in ("article",):
        container = clean("journal") or clean("journaltitle")
    else:
        container = clean("booktitle") or clean("journal") or clean("journaltitle")
    identifiers = {}
    for src, key in (("doi", "DOI"), ("pmid", "PMID"), ("isbn", "ISBN"),
                     ("issn", "ISSN"), ("url", "URL")):
        val = clean(src)
        if val:
            identifiers[key] = val
    keywords_raw = clean("keywords")
    keywords = [k.strip() for k in re.split(r"[;,]", keywords_raw) if k.strip()]
    fields = {
        "title": title,
        "authors": authors,
        "year": year,
        "yearRaw": decode_latex(year_field),
        "entryType": entry_type,
        "entryTypeRaw": type_lower,
        "containerTitle": container,
        "volume": clean("volume"),
        "issue": clean("number") or clean("issue"),
        "pages": _normalize_pages(raw_fields.get("pages", "")),
        "publisher": clean("publisher"),
        "place": clean("address") or clean("location"),
        "edition": clean("edition"),
        "abstract": clean("abstract"),
        "language": clean("language"),
        "keywords": keywords,
        "identifiers": identifiers,
    }
    return {
        "recordIndex": record_index, "format": "bibtex",
        "recordKey": str(cite_key or "").strip(),
        "fields": fields, "raw": raw_text, "errors": list(errors),
        "warnings": warnings,
    }


def parse_bibtex(text, source_name=""):
    if not isinstance(text, str):
        return {"format": "bibtex", "sourceName": source_name, "records": [],
                "errors": [{"reason": "invalid_text", "message": "BibTeX input must be text"}],
                "warnings": []}
    records = []
    global_errors = []
    warnings = []
    macros = {}
    i = 0
    n = len(text)
    while i < n:
        # skip whitespace and % comments
        while i < n:
            if text[i].isspace():
                i += 1
            elif text[i] == "%":
                nl = text.find("\n", i)
                i = n if nl < 0 else nl + 1
            else:
                break
        if i >= n:
            break
        if text[i] != "@":
            # stray text outside entries: report explicitly, skip to next @
            nxt = text.find("@", i)
            end = n if nxt < 0 else nxt
            snippet = text[i:end].strip()
            if snippet:
                global_errors.append({"reason": "unexpected_text",
                                      "text": snippet[:120],
                                      "message": "text outside BibTeX entries"})
            i = end
            continue
        start = i
        i += 1
        m = re.match(r"[A-Za-z]+", text[i:])
        if not m:
            global_errors.append({"reason": "malformed_entry", "offset": start,
                                  "message": "@ without entry type"})
            i += 1
            continue
        type_raw = m.group(0)
        i += len(type_raw)
        i = _skip_ws(text, i)
        if i >= n or text[i] not in "{(":
            global_errors.append({"reason": "malformed_entry", "type": type_raw.lower(),
                                  "message": "entry missing opening brace/paren"})
            continue
        open_ch = text[i]
        close_ch = "}" if open_ch == "{" else ")"
        try:
            if open_ch == "{":
                inner, end = _read_balanced(text, i, "{", "}")
            else:
                # parenthesis entry: balance braces and parens
                depth_p = 0
                depth_b = 0
                j = i
                end = None
                while j < n:
                    ch = text[j]
                    if ch == "\\" and j + 1 < n:
                        j += 2
                        continue
                    if ch == "{":
                        depth_b += 1
                    elif ch == "}":
                        depth_b = max(0, depth_b - 1)
                    elif depth_b == 0 and ch == "(":
                        depth_p += 1
                    elif depth_b == 0 and ch == ")":
                        depth_p -= 1
                        if depth_p == 0:
                            end = j + 1
                            break
                    j += 1
                if end is None:
                    raise ValueError("unbalanced (...) entry")
                inner = text[i + 1:end - 1]
        except ValueError as exc:
            global_errors.append({"reason": "unbalanced_entry",
                                  "type": type_raw.lower(), "message": str(exc)})
            i += 1
            continue
        raw_text = text[start:end]
        i = end
        kind = type_raw.lower()
        if kind in ("comment", "preamble"):
            continue
        if kind == "string":
            fields_part = inner.strip()
            if "=" in fields_part:
                name, val = fields_part.split("=", 1)
                val = val.strip()
                if _is_wrapped_braces(val):
                    val = val[1:-1]
                elif len(val) >= 2 and val[0] == '"' and val[-1] == '"':
                    val = val[1:-1]
                macros[name.strip().lower()] = val
            else:
                warnings.append("malformed_string_macro")
            continue
        # normal entry: citekey up to first top-level comma
        comma = -1
        depth = 0
        for k, ch in enumerate(inner):
            if ch == "\\" and k + 1 < len(inner):
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                comma = k
                break
        if comma < 0:
            cite_key = inner.strip()
            field_text = ""
            field_errors = [{"reason": "missing_fields_comma"}]
        else:
            cite_key = inner[:comma].strip()
            field_text = inner[comma + 1:]
            raw_fields, field_errors = _parse_fields(field_text)
        # merge @string macros into field parsing: parse_fields starts with empty macros;
        # re-run with global macros if undefined_macro errors exist and macros available
        if comma >= 0 and macros and any(e.get("reason") == "undefined_macro"
                                         for e in field_errors):
            raw_fields, field_errors = _parse_fields_with_macros(field_text, macros)
        rec = _build_entry(type_raw, cite_key, raw_fields, field_errors, raw_text,
                           len(records) + 1)
        records.append(rec)
    if not records and not global_errors:
        global_errors.append({"reason": "no_records", "message": "BibTeX input contained no records"})
    return {"format": "bibtex", "sourceName": source_name, "records": records,
            "errors": global_errors, "warnings": warnings}


def _parse_fields_with_macros(content, macros):
    # Like _parse_fields but starts with provided macros (kept separate for clarity)
    fields = {}
    errors = []
    local = dict(macros)
    i = 0
    n = len(content)
    while True:
        i = _skip_ws(content, i)
        while i < n and content[i] == ",":
            i += 1
            i = _skip_ws(content, i)
        if i >= n:
            break
        m = re.match(r"[A-Za-z][A-Za-z0-9_:\-]*", content[i:])
        if not m:
            errors.append({"reason": "malformed_field",
                           "snippet": content[i:i + 40].strip()})
            break
        name = m.group(0).lower()
        i += len(m.group(0))
        i = _skip_ws(content, i)
        if i >= n or content[i] != "=":
            errors.append({"reason": "missing_equals", "field": name})
            nxt = content.find(",", i)
            if nxt < 0:
                break
            i = nxt + 1
            continue
        i += 1
        parts = []
        while True:
            i = _skip_ws(content, i)
            if i >= n:
                errors.append({"reason": "missing_value", "field": name})
                break
            ch = content[i]
            if ch == "{":
                try:
                    inner, end = _read_balanced(content, i, "{", "}")
                except ValueError as exc:
                    errors.append({"reason": "unbalanced_braces", "field": name,
                                   "message": str(exc)})
                    i = n
                    break
                parts.append(inner)
                i = end
            elif ch == '"':
                j = i + 1
                buf = []
                closed = False
                while j < n:
                    if content[j] == "\\" and j + 1 < n:
                        buf.append(content[j:j + 2])
                        j += 2
                        continue
                    if content[j] == '"':
                        closed = True
                        j += 1
                        break
                    buf.append(content[j])
                    j += 1
                if not closed:
                    errors.append({"reason": "unterminated_quote", "field": name})
                    i = n
                    break
                parts.append("".join(buf))
                i = j
            elif ch.isdigit():
                m2 = re.match(r"\d+", content[i:])
                parts.append(m2.group(0))
                i += len(m2.group(0))
            else:
                m2 = re.match(r"[A-Za-z][A-Za-z0-9_:\-]*", content[i:])
                if not m2:
                    errors.append({"reason": "invalid_value", "field": name})
                    break
                macro = m2.group(0).lower()
                if macro in local:
                    parts.append(local[macro])
                else:
                    errors.append({"reason": "undefined_macro", "field": name,
                                   "macro": macro})
                i += len(m2.group(0))
            i = _skip_ws(content, i)
            if i < n and content[i] == "#":
                i += 1
                continue
            break
        if name in fields:
            errors.append({"reason": "duplicate_field", "field": name})
        fields[name] = "".join(parts)
        i = _skip_ws(content, i)
        if i < n and content[i] == ",":
            i += 1
            continue
        if i < n:
            errors.append({"reason": "unexpected_char", "field": name,
                           "char": content[i]})
            nxt = content.find(",", i)
            if nxt < 0:
                break
            i = nxt + 1
    return fields, errors
